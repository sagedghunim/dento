""""Collect" on the just-out card (Saged, 2026-11-28): the card says "take 500 from him"; the desk takes any amount up
to that right there. It pays his unpaid bills oldest first; more than he owes is his credit (Saged, 2026-11-29, no
cap), shown under refunds; a doctor without money cannot collect."""

import datetime as dt
import uuid

from django.db.models import F

from core.routing import clinic_transaction
from core.testing import call
from scheduling.testing import today

from clinical.testing import M2TestCase


class BalancePayTests(M2TestCase):
    def setUp(self):
        super().setUp()
        self.visit = self.in_room()
        exam = self.procedure("Full examination")
        self.assertEqual(call(self.doc, "POST", f"/api/v1/appointments/{self.visit['id']}/procedures",
                              {"procedure_id": exam["id"]}).status_code, 201)
        self.patient = self.visit["patient"]["id"]
        self.url = f"/api/v1/patients/{self.patient}/balance/payments"
        self.owed = call(self.desk, "GET", f"/api/v1/appointments/{self.visit['id']}").json()["appointment"]["due"]
        self.assertGreater(self.owed, 0)

    def due(self):
        return call(self.desk, "GET", f"/api/v1/appointments/{self.visit['id']}").json()["appointment"]["due"]

    def test_part_of_it_then_the_rest(self):
        r = call(self.desk, "POST", self.url, {"amount": 100, "method": "cash"})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["owes"], self.owed - 100)
        self.assertEqual(self.due(), self.owed - 100)
        r = call(self.desk, "POST", self.url, {"amount": self.owed - 100, "method": "cash"})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["owes"], 0)
        self.assertEqual(self.due(), 0)

    def test_more_than_he_owes_is_his_credit_and_can_go_back(self):
        r = call(self.desk, "POST", self.url, {"amount": self.owed + 20000, "method": "cash"})
        self.assertEqual((r.status_code, r.json()["owes"]), (201, 0), r.content)
        self.assertEqual(len(r.json()["payments"]), 2)  # the bill, then the extra as its own row
        self.assertEqual(self.due(), 0)
        bill = call(self.desk, "GET", f"/api/v1/appointments/{self.visit['id']}").json()["appointment"]["invoice"]
        self.assertEqual(bill["credit"], 20000)
        back = call(self.owner, "POST", f"/api/v1/payments/{r.json()['payments'][-1]}/refund", {"amount": 20000})
        self.assertIn(back.status_code, (200, 201), back.content)
        # Nothing owed and nothing held: nothing more to take here.
        again = call(self.desk, "POST", self.url, {"amount": 100, "method": "cash"})
        self.assertEqual((again.status_code, again.json()["error"]["code"]), (409, "over_balance"))

    def test_a_doctor_without_money_cannot_collect(self):
        r = call(self.doc, "POST", self.url, {"amount": 100, "method": "cash"})
        self.assertEqual(r.status_code, 403, r.content)
        self.assertEqual(self.due(), self.owed)

    def test_an_unknown_patient_is_not_found(self):
        r = call(self.desk, "POST", "/api/v1/patients/999999/balance/payments", {"amount": 100, "method": "cash"})
        self.assertEqual(r.status_code, 404, r.content)

    def test_the_same_request_twice_takes_the_money_once(self):
        key = str(uuid.uuid4())
        first = call(self.desk, "POST", self.url, {"amount": 100, "method": "cash"}, key=key)
        again = call(self.desk, "POST", self.url, {"amount": 100, "method": "cash"}, key=key)
        self.assertEqual((first.status_code, again.status_code), (201, 201), again.content)
        self.assertEqual(again.json()["owes"], self.owed - 100)
        self.assertEqual(self.due(), self.owed - 100)

    def test_paying_off_a_running_installment_plan_closes_it(self):
        self.sees_money()
        plans = f"/api/v1/patients/{self.patient}/installments"
        r = call(self.desk, "POST", plans, {"parts": [{"due_on": today(self.a).isoformat(), "amount": self.owed}]})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(call(self.desk, "POST", self.url, {"amount": self.owed, "method": "cash"}).status_code, 201)
        self.assertEqual(call(self.desk, "GET", plans).json()["plan"]["status"], "done")

    def test_on_installments_take_the_new_price_and_the_part_due_more_comes_off_them(self):
        # Saged, 2026-11-28: "take from him" is what he owes now (a new procedure's price + the part due), never the
        # installments not due yet; paid, the new bill is paid first, then the part due.
        self.sees_money()
        day = today(self.a)
        parts = [{"due_on": day.isoformat(), "amount": 1000},
                 {"due_on": (day + dt.timedelta(days=7)).isoformat(), "amount": self.owed - 1000}]
        plans = f"/api/v1/patients/{self.patient}/installments"
        self.assertEqual(call(self.desk, "POST", plans, {"parts": parts}).status_code, 201)
        self.assertEqual(self.act(self.visit["id"], "finish", "in_room", client=self.desk).status_code, 200)
        second = self.owed_visit(self.patient)
        new = call(self.desk, "GET", f"/api/v1/appointments/{second['id']}").json()["appointment"]["due"]
        self.assertGreater(new, 0)
        strip = self.desk.get("/today/queue", HTTP_X_MEMBERSHIP=str(self.desk.membership_id)).content.decode()
        self.assertIn(f'data-owes="{new + 1000}" data-max="{new + self.owed}"', strip)
        r = call(self.desk, "POST", self.url, {"amount": new + 1000, "method": "cash"})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(call(self.desk, "GET", f"/api/v1/appointments/{second['id']}").json()["appointment"]["due"], 0)
        plan = call(self.desk, "GET", plans).json()["plan"]
        self.assertEqual([p["state"] for p in plan["parts"]], ["paid", "ahead"])
        self.assertFalse(plan["broken"])

    def ahead_bill(self):
        """A visit booked for next week with its bill made: its fee is not owed yet (visit still ahead)."""
        day = today(self.a) + dt.timedelta(days=7)
        r = self.book(patient_id=self.patient, doctor_id=self.a.membership("doctor").id, day=day.isoformat(),
                      starts_at=self.slot_iso(self.a, day, "10:00"))
        ahead = r.json()["appointment"]["id"]
        made = call(self.desk, "POST", f"/api/v1/appointments/{ahead}/invoice")
        self.assertIn(made.status_code, (200, 201), made.content)
        return ahead, made.json()["invoice"]["id"]

    def test_a_visit_still_ahead_is_never_counted_nor_paid(self):
        ahead, _bill = self.ahead_bill()
        fee = call(self.desk, "GET", f"/api/v1/appointments/{ahead}").json()["appointment"]["due"]
        self.assertGreater(fee, 0)
        # One more than he owes is his credit (Saged, 2026-11-29), never a payment of the visit ahead.
        r = call(self.desk, "POST", self.url, {"amount": self.owed + 1, "method": "cash"})
        self.assertEqual((r.status_code, r.json()["owes"]), (201, 0), r.content)
        self.assertEqual(call(self.desk, "GET", f"/api/v1/appointments/{ahead}").json()["appointment"]["due"], fee)

    def test_the_credit_he_holds_comes_off_what_may_be_taken(self):
        ahead, bill = self.ahead_bill()
        credit = 5000
        fee = call(self.desk, "GET", f"/api/v1/appointments/{ahead}").json()["appointment"]["due"]
        paid = call(self.desk, "POST", f"/api/v1/appointments/{ahead}/payments", {"amount": fee, "method": "cash"})
        self.assertEqual(paid.status_code, 201, paid.content)
        off = call(self.owner, "PUT", f"/api/v1/invoices/{bill}/discount", {"discount": credit, "expected_discount": 0})
        self.assertEqual(off.status_code, 200, off.content)
        r = call(self.desk, "POST", self.url, {"amount": self.owed - credit, "method": "cash"})
        self.assertEqual((r.status_code, r.json()["owes"]), (201, 0), r.content)
        # The credit paid the bill (Saged, 2026-11-29: "ليه 200، خدي منه 200"): it owes nothing, he holds nothing.
        self.assertEqual(self.due(), 0)
        self.assertEqual(call(self.desk, "GET", f"/api/v1/appointments/{ahead}").json()["appointment"]["invoice"]["credit"], 0)
