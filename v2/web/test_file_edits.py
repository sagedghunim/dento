"""The patient file's «تعديل» (Saged, 2026-11-30): one button, the choices the member holds, a reason every time.

- «تعديل الكشف» (visits.edit, the doctor's by default): a finished visit opened again on its screen, own visits only;
  its stock use can be put right (more comes off, less goes back).
- «تعديل الحسابات» (billing.edit, the desk's by default): a payment's amount and a bill's discount. A payment of a
  drawer already closed changes that drawer's report (Saged: "تقرير 28 يتغير").
- The owner's window (default a week) limits everyone but the owner; every change is logged, marked «اتعدّل» on the
  file and told to the owner.
"""

import datetime as dt

from audit.models import AuditChange
from billing.models import Invoice, Payment
from clinical.testing import M2TestCase, put
from core.routing import clinic_transaction
from core.testing import call
from finance.models import Shift
from inventory.models import Item
from scheduling.models import Appointment


class FileEditTests(M2TestCase):
    def setUp(self):
        super().setUp()
        self.visit = self.in_room()
        self.patient = self.visit["patient"]["id"]
        exam = self.procedure("Full examination")
        r = call(self.doc, "POST", f"/api/v1/appointments/{self.visit['id']}/procedures", {"procedure_id": exam["id"]})
        self.assertEqual(r.status_code, 201, r.content)

    # --- helpers ---
    def tx(self):
        return clinic_transaction(self.a.id, self.a.shard)

    def finish(self, uses=None):
        body = {"status": "in_room"} if uses is None else {"status": "in_room", "uses": uses}
        r = call(self.doc, "POST", f"/api/v1/appointments/{self.visit['id']}/finish", body)
        self.assertEqual(r.status_code, 200, r.content)

    def pay(self, amount=50000):
        r = call(self.desk, "POST", f"/api/v1/appointments/{self.visit['id']}/payments", {"amount": amount, "method": "cash"})
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()["payment"]["id"]

    def edit_pay(self, payment_id, amount, expected, reason="اتكتب غلط", client=None):
        body = {"amount": amount, "expected": expected}
        if reason is not None:
            body["reason"] = reason
        return call(client or self.desk, "PUT", f"/api/v1/payments/{payment_id}/amount", body)

    def payment_row(self, payment_id):
        with self.tx():
            return Payment.objects.get(clinic_id=self.a.id, id=payment_id)

    def paid(self):
        with self.tx():
            return Invoice.objects.get(clinic_id=self.a.id, appointment_id=self.visit["id"]).paid

    def age(self, days):
        """The visit and its payments as if they were `days` days ago."""
        with self.tx():
            day = Appointment.objects.get(clinic_id=self.a.id, id=self.visit["id"]).day - dt.timedelta(days=days)
            Appointment.objects.filter(clinic_id=self.a.id, id=self.visit["id"]).update(day=day)
            bill = Invoice.objects.filter(clinic_id=self.a.id, appointment_id=self.visit["id"]).values_list("id", flat=True)
            Payment.objects.filter(clinic_id=self.a.id, invoice_id__in=list(bill)).update(day=day)

    def edit_days(self, days):
        r = call(self.owner, "PUT", "/api/v1/settings/clinic", {"changes": {"edit_days": days}, "expected": {}})
        self.assertEqual(r.status_code, 200, r.content)

    # --- the money ---
    def test_the_desk_fixes_a_payments_amount_with_a_reason(self):
        self.finish()
        payment = self.pay(50000)
        before = self.paid()
        r = self.edit_pay(payment, 40000, 50000, reason=None)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (400, "reason_needed"))
        stale = self.edit_pay(payment, 40000, 45000)
        self.assertEqual((stale.status_code, stale.json()["error"]["code"]), (409, "stale"))
        r = self.edit_pay(payment, 40000, 50000)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((self.payment_row(payment).amount, self.paid()), (40000, before - 10000))
        self.assertEqual(self.edit_pay(payment, 40000, 50000).status_code, 200)  # the same again changes nothing
        self.assertEqual(self.paid(), before - 10000)
        with self.tx():
            change = AuditChange.objects.get(clinic_id=self.a.id, action="payment.edit", target_id=payment)
        self.assertEqual((change.details["reason"], change.details["before"], change.details["after"]),
                         ("اتكتب غلط", {"amount": 50000}, {"amount": 40000}))
        # The file marks it, and the owner is told with the reason.
        self.assertNotIn("data-edit-trail", self.desk.get(f"/patients/{self.patient}").content.decode())  # clean
        self.assertIn("data-edit-trail", self.owner.get(f"/patients/{self.patient}").content.decode())
        alerts = self.owner.get("/alerts").content.decode()
        self.assertIn("غيّر مبلغ دفعة", alerts)
        self.assertIn("اتكتب غلط", alerts)

    def test_a_doctor_cannot_touch_the_money(self):
        self.finish()
        payment = self.pay()
        self.assertEqual(self.edit_pay(payment, 100, 50000, client=self.doc).status_code, 403)

    def test_never_below_what_was_given_back(self):
        payment = self.pay(50000)
        with self.tx():  # 300 of it went back earlier (a refund happens before the patient goes in)
            Payment.objects.filter(clinic_id=self.a.id, id=payment).update(refunded=30000)
        r = self.edit_pay(payment, 20000, 50000)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "below_refunded"))

    def test_a_closed_drawers_report_moves_and_todays_is_untouched(self):
        self.finish()
        payment = self.pay(50000)
        shift_id = self.payment_row(payment).shift_id
        self.assertIsNotNone(shift_id)
        with self.tx():  # closed by hand: 500 expected, 500 counted
            Shift.objects.filter(clinic_id=self.a.id, id=shift_id).update(
                status="closed", closed_at=dt.datetime.now(dt.UTC), expected=50000, counted=50000, difference=0,
                auto_closed=False)
        self.assertEqual(self.edit_pay(payment, 40000, 50000).status_code, 200)
        with self.tx():
            shift = Shift.objects.get(clinic_id=self.a.id, id=shift_id)
        self.assertEqual((shift.expected, shift.counted, shift.difference), (40000, 50000, 10000))

    def test_the_window_holds_the_team_but_not_the_owner(self):
        self.finish()
        payment = self.pay(50000)
        self.age(10)  # a week by default
        r = self.edit_pay(payment, 40000, 50000)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "edit_closed"))
        self.assertEqual(self.edit_pay(payment, 40000, 50000, client=self.owner).status_code, 200)
        self.edit_days(0)  # no limit
        self.assertEqual(self.edit_pay(payment, 45000, 40000).status_code, 200)

    def test_a_discount_put_on_and_taken_off(self):
        self.finish()
        friends = call(self.owner, "POST", "/api/v1/discount-types", {"name": "Friends", "kind": "percent", "value": 10})
        self.assertEqual(friends.status_code, 201, friends.content)
        with self.tx():
            bill = Invoice.objects.get(clinic_id=self.a.id, appointment_id=self.visit["id"])
        url = f"/api/v1/invoices/{bill.id}/edit-discount"
        body = {"type_id": friends.json()["discount_type"]["id"], "expected_discount": 0}
        self.assertEqual(call(self.desk, "PUT", url, body).status_code, 400)  # no reason
        r = call(self.desk, "PUT", url, {**body, "reason": "نسيت الخصم"})
        self.assertEqual(r.status_code, 200, r.content)
        with self.tx():
            discount = Invoice.objects.get(clinic_id=self.a.id, id=bill.id).discount
        self.assertEqual(discount, bill.subtotal // 10)
        r = call(self.desk, "PUT", url, {"type_id": None, "expected_discount": discount, "reason": "غلط"})
        self.assertEqual(r.status_code, 200, r.content)
        with self.tx():
            self.assertEqual(Invoice.objects.get(clinic_id=self.a.id, id=bill.id).discount, 0)
            self.assertEqual(AuditChange.objects.filter(clinic_id=self.a.id, action="invoice.discount",
                                                        target_id=bill.id).count(), 2)

    # --- the visit ---
    def test_the_doctor_reopens_a_finished_visit_with_a_reason_inside_the_window(self):
        url = f"/visits/{self.visit['id']}/edit"
        self.assertEqual(self.doc.get(url + "?reason=x").status_code, 302)  # not finished yet
        self.finish()
        self.assertEqual(self.doc.get(url).status_code, 302)  # no reason
        page = self.doc.get(url + "?reason=" + "اتكتب غلط")
        self.assertEqual(page.status_code, 200)
        html = page.content.decode()
        self.assertIn("data-edit-done", html)
        self.assertIn('name="hamada-edit-reason"', html)
        self.assertEqual(self.desk.get(url + "?reason=x").status_code, 403)  # the desk has no «تعديل الكشف»
        # A changed note is logged as late with its reason and marks the visit on the file.
        note = f"/api/v1/appointments/{self.visit['id']}/note"
        r = put(self.doc, note, {"complaint": "ألم", "diagnosis": "تسوس", "notes": ""}, 0, reason="اتكتب غلط")
        self.assertEqual(r.status_code, 200, r.content)
        # Round 2 (Saged, 2026-11-30): the doctor reads his file clean; the owner sees the change, with its reason.
        self.assertNotIn("data-edit-trail", self.doc.get(f"/patients/{self.patient}").content.decode())
        owner_file = self.owner.get(f"/patients/{self.patient}").content.decode()
        self.assertIn("data-edit-trail", owner_file)
        self.assertIn("اتكتب غلط", owner_file)
        self.age(10)
        self.assertEqual(self.doc.get(url + "?reason=x").status_code, 302)  # too old for the doctor
        self.assertEqual(self.owner.get(url + "?reason=x").status_code, 200)  # the owner, any time

    def test_the_choices_are_what_the_member_holds(self):
        self.finish()
        self.pay(50000)
        url = f"/patients/{self.patient}/edit-choices"
        doctor = call(self.doc, "GET", url).content.decode()
        self.assertIn("data-edit-visit", doctor)
        self.assertNotIn("data-save-payment", doctor)
        desk = call(self.desk, "GET", url).content.decode()
        self.assertIn("data-save-payment", desk)
        self.assertIn("data-save-bill", desk)
        self.assertIn("data-bill-text", desk)  # file-edit.js rewrites it after a discount save (Saged, 2026-12-01)
        self.assertIn("data-discount-word", desk)
        self.assertNotIn("data-edit-visit", desk)
        self.assertEqual(call(self.desk, "GET", "/patients/999999/edit-choices").status_code, 404)

    # --- the stock it used ---
    def test_the_stock_a_finished_visit_used_is_put_right(self):
        composite = call(self.owner, "POST", "/api/v1/inventory/items",
                         {"name": "Composite", "quantity": 10, "threshold": 2, "unit_cost": 4000}).json()["item"]

        def left():
            with self.tx():
                return Item.objects.get(clinic_id=self.a.id, id=composite["id"]).quantity

        url = f"/api/v1/appointments/{self.visit['id']}/stock-use"
        early = call(self.doc, "PUT", url, {"lines": []}, reason="x")
        self.assertEqual((early.status_code, early.json()["error"]["code"]), (409, "visit_closed"), early.content)
        self.finish([{"item_id": composite["id"], "qty": 2}])
        self.assertEqual(left(), 8)
        self.assertEqual(call(self.doc, "PUT", url, {"lines": [{"item_id": composite["id"], "qty": 3}]}).status_code, 400)
        for qty, expected in ((3, 7), (1, 9)):
            r = call(self.doc, "PUT", url, {"lines": [{"item_id": composite["id"], "qty": qty}]}, reason="العدد غلط")
            self.assertEqual(r.status_code, 200, r.content)
            self.assertEqual(left(), expected)
        # A card built on an older state (it saw 3 when the visit now took 1) is refused, nothing moves.
        r = call(self.doc, "PUT", url, {"lines": [], "expected": [{"item_id": composite["id"], "qty": 3}]},
                 reason="ما استخدمش")
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "stale"), r.content)
        self.assertEqual(left(), 9)
        r = call(self.doc, "PUT", url, {"lines": [], "expected": [{"item_id": composite["id"], "qty": 1}]},
                 reason="ما استخدمش")
        self.assertEqual((r.status_code, r.json()["used"]), (200, []), r.content)
        self.assertEqual(left(), 10)
        # The desk has no «تعديل الكشف».
        r = call(self.desk, "PUT", url, {"lines": []}, reason="x")
        self.assertEqual(r.status_code, 403, r.content)

    # --- the edges (chief judge, 2026-11-30) ---
    def test_another_clinic_finds_nothing_to_edit(self):
        self.finish()
        payment = self.pay(50000)
        with self.tx():
            bill = Invoice.objects.get(clinic_id=self.a.id, appointment_id=self.visit["id"]).id
        other = self.b.client("assistant")
        r = self.edit_pay(payment, 40000, 50000, client=other)
        self.assertEqual(r.status_code, 404, r.content)
        r = call(other, "PUT", f"/api/v1/invoices/{bill}/edit-discount",
                 {"type_id": None, "expected_discount": 0, "reason": "x"})
        self.assertEqual(r.status_code, 404, r.content)
        r = call(self.b.client("doctor"), "PUT", f"/api/v1/appointments/{self.visit['id']}/stock-use",
                 {"lines": []}, reason="x")
        self.assertEqual(r.status_code, 404, r.content)
        self.assertEqual(self.payment_row(payment).amount, 50000)

    def test_a_deposits_amount_is_fixed_and_the_bill_follows(self):
        booked = self.booked("11:00")
        r = call(self.desk, "POST", f"/api/v1/appointments/{booked['id']}/payments",
                 {"amount": 20000, "method": "cash", "deposit": True})
        self.assertEqual(r.status_code, 201, r.content)
        payment = r.json()["payment"]["id"]
        r = self.edit_pay(payment, 15000, 20000)
        self.assertEqual(r.status_code, 200, r.content)
        with self.tx():
            bill = Invoice.objects.get(clinic_id=self.a.id, appointment_id=booked["id"])
        self.assertEqual((self.payment_row(payment).amount, bill.paid), (15000, 15000))

    # --- round 2 (Saged, 2026-11-30): 0 = «ما اتدفعتش», the shortage taken from pay and the installment plan follow
    # the fix, and only those the owner lets see the edits see them in the file ---

    def test_a_payment_set_to_zero_leaves_him_owing_it_and_the_staff_file_is_clean(self):
        self.finish()
        payment = self.pay(30000)
        before = self.paid()
        self.assertEqual(self.edit_pay(payment, 0, 30000, reason="ما دفعش").status_code, 200)
        self.assertEqual(self.payment_row(payment).amount, 0)
        self.assertEqual(self.paid(), before - 30000)
        r = self.edit_pay(payment, -1, 0)
        self.assertEqual(r.status_code, 400)
        # The desk (no see-the-edits switch) doesn't see it at all; the owner sees it crossed out, «ما اتدفعتش».
        desk_file = self.desk.get(f"/patients/{self.patient}").content.decode()
        self.assertNotIn("data-not-paid", desk_file)
        self.assertNotIn("data-edit-trail", desk_file)
        listed = call(self.desk, "GET", f"/api/v1/patients/{self.patient}/payments").json()["items"]
        self.assertNotIn(payment, [p["id"] for p in listed])  # nor in the API's list (review, 2026-11-30)
        owner_file = self.owner.get(f"/patients/{self.patient}").content.decode()
        self.assertIn("data-not-paid", owner_file)
        self.assertIn("ما اتدفعتش", owner_file)
        self.assertIn("ما دفعش", owner_file)
        # The timeline too (Saged, 2026-12-01: "خليها دفعة ب0 تظهر للمالك في الخط الزمني"); the desk's has none.
        timeline = f"/api/v1/patients/{self.patient}/timeline"
        seen = lambda client: [i["id"] for i in call(client, "GET", timeline).json()["items"] if i["type"] == "payment"]
        self.assertIn(payment, seen(self.owner))
        self.assertNotIn(payment, seen(self.desk))
        # The owner gives the desk the small switch: now she sees it too, without editing anything more.
        self.set_codes("assistant", granted=["billing.edit_details"])
        self.assertIn("data-not-paid", self.desk.get(f"/patients/{self.patient}").content.decode())
        self.assertIn(payment, seen(self.desk))
        # And it can be put back: he did pay after all.
        self.assertEqual(self.edit_pay(payment, 30000, 0).status_code, 200)
        self.assertEqual(self.paid(), before)

    def test_a_payment_with_a_refund_waiting_cannot_be_fixed(self):
        from finance.models import CashRequest

        self.finish()
        payment = self.pay(30000)
        with self.tx():
            CashRequest.objects.create(clinic_id=self.a.id, kind="refund", amount=10000, data={"payment_id": payment},
                                       requested_by_id=self.desk.membership_id)
        r = self.edit_pay(payment, 0, 30000)
        self.assertEqual(r.status_code, 409, r.content)
        self.assertEqual(self.payment_row(payment).amount, 30000)

    def test_the_see_details_switch_works_without_the_edit_one(self):
        self.finish()
        payment = self.pay(30000)
        self.assertEqual(self.edit_pay(payment, 20000, 30000).status_code, 200)
        self.set_codes("assistant", granted=["billing.edit_details"], revoked=["billing.edit"])
        self.assertIn("data-edit-trail", self.desk.get(f"/patients/{self.patient}").content.decode())
        self.assertEqual(self.edit_pay(payment, 25000, 20000).status_code, 403)

    def test_a_group_switch_leaves_the_see_details_switch_off(self):
        from clinics.permissions import group_state, wanted_codes

        codes = wanted_codes(set(), groups={"prices": True, "visit": True})
        self.assertIn("billing.edit", codes)
        self.assertNotIn("billing.edit_details", codes)
        self.assertNotIn("visits.edit_details", codes)
        self.assertEqual(group_state(codes, "prices"), "on")
        codes = wanted_codes(codes | {"billing.edit_details"}, groups={"prices": False})
        self.assertNotIn("billing.edit_details", codes)

    def close_short(self, payment, counted):
        shift_id = self.payment_row(payment).shift_id
        with self.tx():  # closed by hand, short
            Shift.objects.filter(clinic_id=self.a.id, id=shift_id).update(
                status="closed", closed_at=dt.datetime.now(dt.UTC), closed_by_id=self.desk.membership_id,
                expected=50000, counted=counted, difference=counted - 50000, auto_closed=False)
        return shift_id

    def deduction(self, shift_id):
        from finance.models import Deduction

        with self.tx():
            return Deduction.objects.filter(clinic_id=self.a.id, shift_id=shift_id).order_by("-id").first()

    def test_a_fix_that_shrinks_the_shortage_cuts_the_deduction(self):
        self.finish()
        payment = self.pay(50000)
        shift_id = self.close_short(payment, 30000)  # 200 short
        r = call(self.owner, "POST", f"/api/v1/register/shifts/{shift_id}/deduct", {"amount": 20000})
        self.assertEqual(r.status_code, 201, r.content)
        # Really 400 was taken: 100 short now, the deduction comes down to 100 and she sees it again.
        self.assertEqual(self.edit_pay(payment, 40000, 50000).status_code, 200)
        cut = self.deduction(shift_id)
        self.assertEqual((cut.amount, cut.voided_at, cut.seen_at), (10000, None, None))
        # Really 300: nothing short, the deduction goes.
        self.assertEqual(self.edit_pay(payment, 30000, 40000).status_code, 200)
        self.assertIsNotNone(self.deduction(shift_id).voided_at)
        # Bigger again: shorter, but a voided deduction stays voided (the owner decides).
        self.assertEqual(self.edit_pay(payment, 50000, 30000).status_code, 200)
        self.assertIsNotNone(self.deduction(shift_id).voided_at)

    def test_a_plan_closed_as_paid_opens_again_when_a_fix_leaves_it_short(self):
        from billing.models import InstallmentPlan

        self.finish()
        url = f"/api/v1/patients/{self.patient}/installments"
        owed = call(self.desk, "GET", f"/api/v1/appointments/{self.visit['id']}").json()["appointment"]["due"]
        day = dt.date.today() + dt.timedelta(days=7)
        r = call(self.desk, "POST", url, {"parts": [{"due_on": day.isoformat(), "amount": owed}]})
        self.assertEqual(r.status_code, 201, r.content)
        paid = call(self.desk, "POST", url + "/payments", {"amount": owed, "method": "cash"})
        self.assertEqual(paid.status_code, 201, paid.content)
        payment = paid.json()["payments"][0]
        with self.tx():
            plan = InstallmentPlan.objects.get(clinic_id=self.a.id, patient_id=self.patient)
        self.assertEqual(plan.status, "done")
        self.assertEqual(self.edit_pay(payment, owed - 10000, owed).status_code, 200)
        with self.tx():
            plan = InstallmentPlan.objects.get(clinic_id=self.a.id, id=plan.id)
        self.assertEqual((plan.status, plan.ended_at), ("active", None))
        # Put right again: covered, done again.
        self.assertEqual(self.edit_pay(payment, owed, owed - 10000).status_code, 200)
        with self.tx():
            plan = InstallmentPlan.objects.get(clinic_id=self.a.id, id=plan.id)
        self.assertEqual(plan.status, "done")
