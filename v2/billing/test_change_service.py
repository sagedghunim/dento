"""The visit was something else than was booked (Saged, 2026-11-27): the doctor records another procedure than the
booked one, and the booked line leaves the bill by itself; it comes back when that record goes. What was paid over
the bill is the patient's credit, the file says what the doctor did, and the owner gets an alert at the finish."""

from audit.models import AuditChange
from core.routing import clinic_transaction
from core.testing import call
from scheduling.test_price_list import PriceListCase


class BookedLineSwapTests(PriceListCase):
    def setUp(self):
        super().setUp()
        self.sees_money()  # the tests read the bill as the doctor (Saged, 2026-11-16)
        priced = sorted((p for p in self.catalogue() if p["is_active"] and p["price"] > 0), key=lambda p: p["price"])
        self.cheap, self.dear = priced[0], priced[-1]
        self.assertLess(self.cheap["price"], self.dear["price"])
        self.booked = self.mirrors()[self.dear["id"]]  # booked on the dearer procedure

    def visit(self, paid=True):
        visit = self.walk_in(self.booked.id)
        if paid:
            r = call(self.desk, "POST", f"/api/v1/appointments/{visit['id']}/payments",
                     {"amount": self.booked.price, "method": "cash"})
            self.assertEqual(r.status_code, 201, r.content)
        self.call_in(visit["id"])
        return visit

    def record(self, visit_id, procedure):
        r = call(self.doc, "POST", f"/api/v1/appointments/{visit_id}/procedures", {"procedure_id": procedure["id"]})
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def test_something_else_takes_the_booked_line_off_and_leaves_a_credit_and_an_alert(self):
        visit = self.visit()
        answer = self.record(visit["id"], self.cheap)
        self.assertTrue(answer["booked_off"])
        bill = answer["invoice"]
        self.assertEqual((bill["total"], bill["paid"]), (self.cheap["price"], self.booked.price))
        self.assertFalse([x for x in bill["lines"] if x["kind"] == "service"])
        self.assertEqual(self.act(visit["id"], "finish", "in_room", client=self.desk).status_code, 200)
        file = self.owner.get(f"/patients/{visit['patient']['id']}").content.decode()
        self.assertIn(self.cheap["name_ar"], file)
        self.assertNotIn("اتغيّر من", file)  # the file says what was done, not from and to
        page = self.owner.get("/alerts").content.decode()
        self.assertIn("الزيارة اتغيّرت وليه فلوس مردودة", page)
        self.assertIn(f"اتغيّر من {self.booked.name}", page)
        with clinic_transaction(self.a.id, self.a.shard):
            told = AuditChange.objects.filter(clinic_id=self.a.id, action="appointment.service_over").count()
        self.assertEqual(told, 1)

    def test_taking_that_off_brings_the_booked_line_back(self):
        visit = self.visit()
        answer = self.record(visit["id"], self.cheap)
        r = call(self.doc, "DELETE", f"/api/v1/appointments/{visit['id']}/procedures/{answer['procedure']['id']}", {})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertFalse(r.json()["booked_off"])
        self.assertEqual(r.json()["invoice"]["total"], self.booked.price)

    def test_the_booked_procedure_itself_keeps_the_line_and_charges_once(self):
        visit = self.visit()
        answer = self.record(visit["id"], self.dear)
        self.assertFalse(answer["booked_off"])
        self.assertEqual(answer["invoice"]["total"], self.booked.price)
        # Something more on top: the booked one is there, so nothing comes off.
        answer = self.record(visit["id"], self.cheap)
        self.assertFalse(answer["booked_off"])
        self.assertEqual(answer["invoice"]["total"], self.booked.price + self.cheap["price"])

    def test_something_else_then_the_booked_one_charges_each_once(self):
        visit = self.visit()
        self.assertTrue(self.record(visit["id"], self.cheap)["booked_off"])
        answer = self.record(visit["id"], self.dear)  # the booked one after all: the line is back at 0
        self.assertFalse(answer["booked_off"])
        self.assertEqual(answer["invoice"]["total"], self.dear["price"] + self.cheap["price"])

    def test_a_booked_consultation_stays_on_its_own_rule(self):
        # The owner's free-consultation switch off (on by default since 2026-11-28): the consultation stays charged.
        r = call(self.a.client("owner"), "PUT", "/api/v1/settings/clinic",
                 {"changes": {"consultation_free_with_procedure": False}, "expected": {}})
        self.assertEqual(r.status_code, 200, r.content)
        visit = self.in_room(service="consultation")
        answer = self.record(visit["id"], self.cheap)
        self.assertFalse(answer["booked_off"])
        self.assertTrue([x for x in answer["invoice"]["lines"] if x["kind"] == "service"])

    def test_back_to_waiting_still_works(self):
        visit = self.visit(paid=False)
        self.record(visit["id"], self.cheap)
        r = call(self.desk, "POST", f"/api/v1/appointments/{visit['id']}/undo-call", {"status": "in_room"})
        self.assertEqual(r.status_code, 200, r.content)

    def test_the_x_route_is_gone(self):
        visit = self.visit(paid=False)
        r = call(self.doc, "POST", f"/api/v1/appointments/{visit['id']}/service", {"removed": True})
        self.assertEqual(r.status_code, 404)

    def test_the_visit_screen_says_what_the_patient_came_for(self):
        visit = self.visit(paid=False)
        page = self.doc.get(f"/visits/{visit['id']}").content.decode()
        self.assertIn("داخل على:", page)
        self.assertNotIn("data-remove-booked", page)
