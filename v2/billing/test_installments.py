"""Installments (Saged, 2026-11-19; set by the desk, 2026-11-28): what a patient owes, split into parts on set days.

The desk sends the parts as she set them (the down payment a part due today); they add up to what is owed; payments on the plan's bills cover them in order; a part past its day and not
covered is late; one running plan per patient; the desk with money makes and cancels them, the doctor without
money cannot.
"""

import datetime as dt

from core.testing import call

from billing import installments
from clinical.testing import M2TestCase
from core.routing import clinic_transaction
from scheduling.testing import today


def week_parts(start, owed, amount, down=0):
    """The parts the dialog sends: the down payment today, then `amount` a week apart, the last smaller."""
    parts = [{"due_on": start.isoformat(), "amount": down}] if down else []
    rest, n = owed - down, 1
    while rest > 0:
        parts.append({"due_on": (start + dt.timedelta(days=7 * n)).isoformat(), "amount": min(amount, rest)})
        rest -= parts[-1]["amount"]
        n += 1
    return parts


class InstallmentTests(M2TestCase):
    def setUp(self):
        super().setUp()
        self.sees_money()
        self.visit = self.in_room()
        exam = self.procedure("Full examination")
        self.assertEqual(call(self.doc, "POST", f"/api/v1/appointments/{self.visit['id']}/procedures",
                              {"procedure_id": exam["id"]}).status_code, 201)
        self.patient = self.visit["patient"]["id"]
        self.url = f"/api/v1/patients/{self.patient}/installments"
        visit = call(self.desk, "GET", f"/api/v1/appointments/{self.visit['id']}").json()["appointment"]
        self.owed = visit["due"]
        self.assertGreater(self.owed, 0)

    def make(self, client=None, down=0, amount=10000, parts=None):
        parts = parts if parts is not None else week_parts(today(self.a), self.owed, amount, down)
        return call(client or self.desk, "POST", self.url, {"parts": parts})

    def test_the_parts_cover_what_is_owed_and_payments_cover_them_in_order(self):
        r = self.make(down=0, amount=self.owed // 2 + 100)
        self.assertEqual(r.status_code, 201, r.content)
        plan = r.json()["plan"]
        self.assertEqual(sum(p["amount"] for p in plan["parts"]), self.owed)
        self.assertEqual(plan["total"], self.owed)
        self.assertEqual([p["state"] for p in plan["parts"]], ["ahead", "ahead"])
        first = plan["parts"][0]["amount"]
        pay = call(self.desk, "POST", f"/api/v1/appointments/{self.visit['id']}/payments", {"amount": first, "method": "cash"})
        self.assertEqual(pay.status_code, 201, pay.content)
        plan = call(self.desk, "GET", self.url).json()["plan"]
        self.assertEqual([p["state"] for p in plan["parts"]], ["paid", "ahead"])
        self.assertEqual(plan["left"], self.owed - first)

    def test_a_part_past_its_day_is_late_and_shows_on_today(self):
        self.assertEqual(self.make(down=0, amount=self.owed).status_code, 201)
        with clinic_transaction(self.a.id, self.a.shard):
            from billing.models import Installment

            Installment.objects.filter(clinic_id=self.a.id, patient_id=self.patient).update(
                due_on=today(self.a) - dt.timedelta(days=2))
        plan = call(self.desk, "GET", self.url).json()["plan"]
        self.assertEqual((plan["parts"][0]["state"], plan["late"]), ("late", self.owed))
        self.assertIn(f'href="/patients/{self.patient}"', self.desk.get("/").content.decode())

    def test_a_plan_dated_before_its_bills_takes_any_amount_after_the_fix(self):
        # Saged, 2026-11-28: 370 left, 199 refused as "more than what is owed". The demo plan was back-dated, so it
        # saw none of its bills; the data fix (billing 0013) moves it to its latest bill and any amount up to it pays.
        import importlib

        from django.db import connections

        self.assertEqual(self.make(down=0, amount=self.owed).status_code, 201)
        with connections[self.a.shard].cursor() as cursor:
            cursor.execute("UPDATE \"billing_installment_plan\" SET created_at = created_at - interval '10 days' "
                           "WHERE clinic_id = %s AND patient_id = %s", [self.a.id, self.patient])
        pay = lambda amount: call(self.desk, "POST", self.url + "/payments", {"amount": amount, "method": "cash"})
        self.assertEqual(pay(100).status_code, 409)  # what Saged saw
        fix = importlib.import_module("billing.migrations.0013_seeded_plans_see_their_bills").FIX
        with connections[self.a.shard].cursor() as cursor:
            cursor.execute(fix)
        r = pay(100)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["plan"]["left"], self.owed - 100)

    def test_one_plan_cancel_and_the_rules(self):
        day = today(self.a)
        off = [{"due_on": day.isoformat(), "amount": self.owed - 1}]
        self.assertEqual(self.make(parts=off).json()["error"]["fields"], {"parts": "sum"})  # must add up
        past = [{"due_on": (day - dt.timedelta(days=1)).isoformat(), "amount": self.owed}]
        self.assertEqual(self.make(parts=past).json()["error"]["fields"], {"parts": "past"})
        self.assertEqual(self.make(parts=[]).status_code, 400)
        self.assertEqual(self.make(amount=-(-self.owed // 61)).json()["error"]["code"], "invalid")  # too many parts
        self.assertEqual(self.make().status_code, 201)
        self.assertEqual(self.make().json()["error"]["code"], "plan_exists")
        r = call(self.desk, "DELETE", self.url)
        self.assertEqual((r.status_code, r.json()["plan"]["status"]), (200, "cancelled"))
        self.assertEqual(self.make().status_code, 201)

    def test_the_doctor_without_money_cannot(self):
        self.set_codes("doctor")  # the money switch off again
        self.assertEqual(self.make(client=self.doc).status_code, 403)
        self.assertEqual(call(self.doc, "GET", self.url).status_code, 403)

    def test_the_desk_sets_uneven_parts_with_their_own_days(self):
        # Saged, 2026-11-28: 100 over 3 shows 33.33 + 33.33 + 33.34; any days she sets, chained.
        day = today(self.a)
        down = self.owed // 10
        rest = self.owed - down
        each = rest // 3
        amounts = [each, each, rest - 2 * each]
        days = [day + dt.timedelta(days=n) for n in (10, 40, 45)]
        parts = [{"due_on": day.isoformat(), "amount": down}] + [
            {"due_on": d.isoformat(), "amount": a} for d, a in zip(days, amounts)]
        r = self.make(parts=parts)
        self.assertEqual(r.status_code, 201, r.content)
        plan = r.json()["plan"]
        self.assertEqual([p["amount"] for p in plan["parts"]], [down, *amounts])
        self.assertEqual([p["due_on"] for p in plan["parts"]], [day.isoformat(), *(d.isoformat() for d in days)])
        self.assertEqual([p["state"] for p in plan["parts"]], ["today", "ahead", "ahead", "ahead"])

    def test_reschedule_needs_a_running_plan_and_the_doctor_without_money_cannot(self):
        week = [{"due_on": today(self.a).isoformat(), "amount": self.owed}]
        self.assertEqual(call(self.desk, "PUT", self.url, {"parts": week}).status_code, 404)
        self.assertEqual(self.make().status_code, 201)
        self.set_codes("doctor")
        self.assertEqual(call(self.doc, "PUT", self.url, {"parts": week}).status_code, 403)
        r = call(self.desk, "PUT", self.url, {"parts": week})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([p["amount"] for p in r.json()["plan"]["parts"]], [self.owed])

    def test_with_credit_he_holds_the_dialog_starts_from_what_the_server_checks(self):
        # Judge, 2026-11-29: the statement's balance takes off credit he holds; the plan must cover the open bills.
        import json
        import re

        from django.db.models import F

        from billing.models import Invoice

        day = today(self.a) + dt.timedelta(days=7)
        r = self.book(patient_id=self.patient, doctor_id=self.a.membership("doctor").id, day=day.isoformat(),
                      starts_at=self.slot_iso(self.a, day, "10:00"))
        made = call(self.desk, "POST", f"/api/v1/appointments/{r.json()['appointment']['id']}/invoice")
        self.assertIn(made.status_code, (200, 201), made.content)
        with clinic_transaction(self.a.id, self.a.shard):
            Invoice.objects.filter(clinic_id=self.a.id, id=made.json()["invoice"]["id"]).update(paid=F("total") + 5000)
        page = self.desk.get(f"/patients/{self.patient}", HTTP_X_MEMBERSHIP=str(self.desk.membership_id)).content.decode()
        found = re.search(r'<script id="inst-defaults" type="application/json">(.*?)</script>', page)
        owed = json.loads(found.group(1))["owed"]
        self.assertEqual(owed, self.owed)  # the credit (5000) is not taken off
        r = self.make(parts=[{"due_on": today(self.a).isoformat(), "amount": owed}])
        self.assertEqual(r.status_code, 201, r.content)

    def test_a_bill_that_drops_after_the_plan_never_leaves_a_payment_refused(self):
        # Saged, 2026-11-29: plan "370 left", paying 197.34 refused as "more than what is owed": a bill of the plan
        # came down after it was made (discount, procedure taken off, void). What came off covers the parts in order.
        from django.db.models import F

        from billing.models import Invoice

        self.assertEqual(self.make(parts=[{"due_on": today(self.a).isoformat(), "amount": self.owed}]).status_code, 201)
        cut = self.owed // 2
        with clinic_transaction(self.a.id, self.a.shard):
            Invoice.objects.filter(clinic_id=self.a.id, patient_id=self.patient).update(discount=F("discount") + cut, total=F("total") - cut)
        plan = call(self.desk, "GET", self.url).json()["plan"]
        self.assertEqual(plan["left"], self.owed - cut)
        r = call(self.desk, "POST", self.url + "/payments", {"amount": self.owed - cut, "method": "cash"})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(call(self.desk, "GET", self.url).json()["plan"]["status"], "done")

    def test_another_clinic_never_reaches_the_plan(self):
        self.assertEqual(self.make().status_code, 201)
        before = call(self.desk, "GET", self.url).json()["plan"]["parts"]
        theirs = self.b.client("assistant")
        week = [{"due_on": today(self.a).isoformat(), "amount": self.owed}]
        for method, url, body in (("PUT", self.url, {"parts": week}), ("POST", self.url, {"parts": week}),
                                  ("POST", f"{self.url}/payments", {"amount": 100, "method": "cash"}),
                                  ("DELETE", self.url, None)):
            self.assertEqual(call(theirs, method, url, body).status_code, 404, (method, url))
        self.assertEqual(call(self.desk, "GET", self.url).json()["plan"]["parts"], before)
