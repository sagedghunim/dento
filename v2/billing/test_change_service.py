"""The visit was something else than was booked (Saged, 2026-11-27): the doctor takes the booked line off the bill
with ✕ and records what was done; it can't finish with nothing in its place; what was paid over the bill is the
patient's credit, the file says what it changed from and to, and the owner gets an alert at the finish."""

from audit.models import AuditChange
from billing.test_deposit import CONSULT, SCALING, DepositTestCase
from clinical.testing import M2TestCase
from core.routing import clinic_transaction
from core.testing import call


class RemoveBookedLineTests(M2TestCase):
    def setUp(self):
        super().setUp()
        self.sees_money()  # the tests read the bill as the doctor (Saged, 2026-11-16)

    def remove(self, visit_id, removed=True, client=None):
        return call(client or self.doc, "POST", f"/api/v1/appointments/{visit_id}/service", {"removed": removed})

    def paid_visit(self):
        visit = self.in_room()
        fee = self.services_a["procedure"].price
        self.assertGreater(fee, 0)
        r = call(self.desk, "POST", f"/api/v1/appointments/{visit['id']}/payments", {"amount": fee, "method": "cash"})
        self.assertEqual(r.status_code, 201, r.content)
        return visit, fee

    def test_off_the_bill_then_something_cheaper_leaves_a_credit_and_an_alert(self):
        visit, fee = self.paid_visit()
        r = self.remove(visit["id"])
        self.assertEqual(r.status_code, 200, r.content)
        invoice = r.json()["invoice"]
        self.assertEqual((invoice["total"], invoice["paid"]), (0, fee))
        self.assertFalse([x for x in invoice["lines"] if x["kind"] == "service"])
        # A repeat is harmless.
        self.assertEqual(self.remove(visit["id"]).json()["invoice"]["total"], 0)
        # Nothing recorded in its place: no finish, from the visit screen or the desk.
        for client, body in ((self.doc, {"check_record": True}), (self.desk, {})):
            r = call(client, "POST", f"/api/v1/appointments/{visit['id']}/finish", {"status": "in_room", **body})
            self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "record_needed"), r.content)
        # Nor is it a consultation only.
        r = call(self.doc, "POST", f"/api/v1/appointments/{visit['id']}/consult-only", {"on": True})
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "service_removed"))
        cheaper = next(p for p in self.catalogue() if 0 < p["price"] < fee)
        self.record_proc(visit["id"], cheaper)
        self.assertEqual(self.act(visit["id"], "finish", "in_room", client=self.desk).status_code, 200)
        over = fee - cheaper["price"]
        changed = f"اتغيّر من {self.services_a['procedure'].name} لـ {cheaper['name_ar']}"
        self.assertIn(changed, self.owner.get(f"/patients/{visit['patient']['id']}").content.decode())
        page = self.owner.get("/alerts").content.decode()
        self.assertIn("الزيارة اتغيّرت وليه فلوس مردودة", page)
        self.assertIn(changed, page)
        self.assertEqual(over, invoice_after(self, visit)["paid"] - invoice_after(self, visit)["total"])

    def test_bring_it_back_charges_the_booking_again(self):
        visit, fee = self.paid_visit()
        self.assertEqual(self.remove(visit["id"]).status_code, 200)
        r = self.remove(visit["id"], removed=False)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["invoice"]["total"], fee)
        self.assertEqual(self.act(visit["id"], "finish", "in_room", client=self.desk).status_code, 200)
        self.assertNotIn("اتغيّر من", self.owner.get(f"/patients/{visit['patient']['id']}").content.decode())

    def test_only_the_doctor_and_only_in_the_room(self):
        visit = self.in_room()
        r = self.remove(visit["id"], client=self.desk)
        self.assertEqual(r.status_code, 403, r.content)
        self.assertEqual(self.act(visit["id"], "finish", "in_room", client=self.desk).status_code, 200)
        r = self.remove(visit["id"])
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "status_changed"))

    def test_a_repeated_finish_tells_the_owner_once(self):
        visit, fee = self.paid_visit()
        self.assertEqual(self.remove(visit["id"]).status_code, 200)
        self.record_proc(visit["id"], next(p for p in self.catalogue() if 0 < p["price"] < fee))
        for _ in range(2):
            self.assertIn(self.act(visit["id"], "finish", "in_room", client=self.desk).status_code, (200, 409))
        with clinic_transaction(self.a.id, self.a.shard):
            told = AuditChange.objects.filter(clinic_id=self.a.id, action="appointment.service_over").count()
        self.assertEqual(told, 1)

    def test_the_desk_is_told_to_ask_the_doctor(self):
        visit = self.in_room()
        self.assertEqual(self.remove(visit["id"]).status_code, 200)
        r = self.act(visit["id"], "finish", "in_room", client=self.desk)
        self.assertEqual(r.status_code, 409)
        self.assertIn("ارجع للدكتور", r.json()["error"]["message"])

    def test_no_bill_for_a_doctor_without_money(self):
        self.set_codes("doctor")  # the template's own codes: no money.view
        visit = self.in_room()
        r = self.remove(visit["id"])
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIsNone(r.json()["invoice"])

    def test_no_undo_call_while_the_line_is_off(self):
        visit = self.in_room()
        self.assertEqual(self.remove(visit["id"]).status_code, 200)
        r = call(self.desk, "POST", f"/api/v1/appointments/{visit['id']}/undo-call", {"status": "in_room"})
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "service_removed"), r.content)
        self.assertEqual(self.remove(visit["id"], removed=False).status_code, 200)
        r = call(self.desk, "POST", f"/api/v1/appointments/{visit['id']}/undo-call", {"status": "in_room"})
        self.assertEqual(r.status_code, 200, r.content)

    def test_a_service_line_the_desk_added_stays_and_nothing_is_charged_twice(self):
        visit, fee = self.paid_visit()
        bill = invoice_after(self, visit)
        extra = self.services_a["consultation"]
        r = call(self.desk, "POST", f"/api/v1/invoices/{bill['id']}/lines", {"kind": "service", "service_id": extra.id})
        self.assertEqual(r.status_code, 201, r.content)
        added = r.json()["invoice"]["total"] - fee
        r = self.remove(visit["id"])
        self.assertEqual(r.json()["invoice"]["total"], added)
        self.assertEqual([x["service_id"] for x in r.json()["invoice"]["lines"] if x["kind"] == "service"], [extra.id])
        r = self.remove(visit["id"], removed=False)
        self.assertEqual(r.json()["invoice"]["total"], added + fee)

    def record_proc(self, visit_id, procedure):
        r = call(self.doc, "POST", f"/api/v1/appointments/{visit_id}/procedures", {"procedure_id": procedure["id"]})
        self.assertEqual(r.status_code, 201, r.content)


def invoice_after(test, visit):
    found = call(test.desk, "GET", f"/api/v1/appointments/{visit['id']}").json()["appointment"]["invoice"]
    return call(test.desk, "GET", f"/api/v1/invoices/{found['id']}").json()["invoice"]


class DepositOverTheChangedVisitTests(DepositTestCase):
    def test_the_deposit_over_a_cheaper_visit_goes_back(self):
        # Booked a consultation with its whole fee as the deposit; the doctor did a cheaper scaling instead.
        with self.on(0):
            self.deposit_on(CONSULT)
            _braces, scaling = self.prices()
            visit = self.book(payment=self.deposit(CONSULT), doctor_id=self.owner_id).json()["appointment"]
            self.assertEqual(self.act(visit["id"], "arrive", "booked").status_code, 200)
            self.assertEqual(self.act(visit["id"], "call", "waiting").status_code, 200)
            r = call(self.owner, "POST", f"/api/v1/appointments/{visit['id']}/service", {"removed": True})
            self.assertEqual(r.status_code, 200, r.content)
            r = call(self.owner, "POST", f"/api/v1/appointments/{visit['id']}/procedures", {"procedure_id": scaling["id"]})
            self.assertEqual(r.status_code, 201, r.content)
            self.assertEqual(self.act(visit["id"], "finish", "in_room").status_code, 200)
            bill = self.bill(visit["id"])
            self.assertEqual((bill["total"], bill["paid"], bill["deposit"]), (SCALING, CONSULT, 0))
            r = call(self.owner, "POST", f"/api/v1/invoices/{bill['id']}/give-back", {"method": "cash"})
            self.assertEqual(r.status_code, 201, r.content)
            self.assertEqual(self.figures(visit["id"])["paid"], SCALING)
