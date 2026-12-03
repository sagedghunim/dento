"""Several procedures in one booking (Saged, 2026-11-27).

"وخليه فيه option كمان وقت الحجز إنك تحط كذا procedure": Book and Walk-in take more procedures after the first
service, each with its count. The visit's fee is their total, the deposit and "collect" go on it, each procedure is
its own line on the one bill, and a visit that didn't happen charges none of them. Once the doctor records what was
done, the record charges it, so the booked lines cost 0 (never twice).
"""

from django.utils import timezone

from billing.tests import MoneyInvariantTests
from clinics.models import Membership, Service
from core.routing import clinic_transaction
from core.testing import call, new_patient
from scheduling.models import Appointment

from .test_deposit import BRACES, CONSULT, DAY, DEPOSIT, SCALING, DepositTestCase


class MoreProceduresTests(DepositTestCase):
    def mirror(self, procedure):
        with clinic_transaction(self.a.id, self.a.shard):
            return Service.objects.get(clinic_id=self.a.id, procedure_id=procedure["id"]).id

    def lines(self, visit_id):
        return [line["amount"] for line in self.bill(visit_id)["lines"]]

    def test_a_booking_bills_a_line_each_charges_their_total_and_a_no_show_charges_none(self):
        with self.on(0):
            braces, scaling = self.prices()
            more = [{"service_id": self.mirror(braces), "qty": 1}, {"service_id": self.mirror(scaling), "qty": 1}]
            total = CONSULT + BRACES + SCALING
            q = call(self.desk, "GET", f"/api/v1/appointments/quote?doctor={self.owner_id}&service="
                                       f"{self.services_a['consultation'].id}&day={DAY.isoformat()}"
                                       f"&more={more[0]['service_id']}:1,{more[1]['service_id']}:1")
            self.assertEqual(q.status_code, 200, q.content)
            self.assertEqual((q.json()["fee"], q.json()["more_fees"]), (CONSULT, [BRACES, SCALING]))
            self.deposit_on()
            r = self.book(payment=self.deposit(), doctor_id=self.owner_id, more=more)
            visit = r.json()["appointment"]
            self.assertEqual(visit["fee"], total)
            self.assertEqual([(e["service_id"], e["qty"]) for e in visit["extras"]], [(m["service_id"], 1) for m in more])
            self.assertEqual(self.lines(visit["id"]), [CONSULT, BRACES, SCALING])
            self.assertEqual(self.figures(visit["id"]), {"total": total, "paid": DEPOSIT, "due": total - DEPOSIT,
                                                         "credit": 0, "deposit": DEPOSIT})
            # The replay of the booking is what a GET answers (extras with names and counts, no amounts).
            got = call(self.desk, "GET", f"/api/v1/appointments/{visit['id']}").json()["appointment"]
            self.assertEqual(got["extras"], visit["extras"])
            # A visit that didn't happen charges none of them; undoing it brings each price back.
            self.assertEqual(self.act(visit["id"], "no-show", "booked").status_code, 200)
            self.assertEqual(self.lines(visit["id"]), [0, 0, 0])
            self.assertEqual(self.figures(visit["id"]), {"total": 0, "paid": DEPOSIT, "due": 0, "credit": DEPOSIT,
                                                         "deposit": DEPOSIT})
            self.assertEqual(self.act(visit["id"], "undo-no-show", "no_show").status_code, 200)
            self.assertEqual(self.lines(visit["id"]), [CONSULT, BRACES, SCALING])
            self.assertEqual(self.figures(visit["id"])["total"], total)
        MoneyInvariantTests.check_invariants(self, [DAY])

    def test_a_no_show_that_paid_more_than_the_deposit_keeps_only_that(self):
        with self.on(0):
            braces, scaling = self.prices()
            self.deposit_on()
            more = [{"service_id": self.mirror(scaling), "qty": 1}]
            payment = {**self.deposit(), "amount": DEPOSIT + 250_00, "deposit_amount": DEPOSIT}
            visit = self.book(payment=payment, doctor_id=self.owner_id, more=more).json()["appointment"]
            self.assertEqual(self.figures(visit["id"])["paid"], DEPOSIT + 250_00)
            self.assertEqual(self.act(visit["id"], "no-show", "booked").status_code, 200)
            # Both lines go to 0; what is paid beyond the deposit is his credit (Saged, 2026-11-29).
            self.assertEqual(self.lines(visit["id"]), [0, 0])
            self.assertEqual(self.figures(visit["id"])["due"], 0)
            paid = [p for p in self.bill(visit["id"])["payments"] if not p["deposit"]]
            self.assertEqual(self.refund(paid[0]["id"], 250_00).status_code, 201)
            self.assertEqual(self.figures(visit["id"]), {"total": 0, "paid": DEPOSIT, "due": 0, "credit": DEPOSIT,
                                                         "deposit": DEPOSIT})
        MoneyInvariantTests.check_invariants(self, [DAY])

    def test_a_percent_deposit_is_of_the_total(self):
        with self.on(0):
            braces, scaling = self.prices()
            r = call(self.owner, "PUT", "/api/v1/settings/clinic",
                     {"changes": {"booking_deposit": True, "booking_deposit_percent": 10}, "expected": {}})
            self.assertEqual(r.status_code, 200, r.content)
            more = [{"service_id": self.mirror(braces), "qty": 1}]
            deposit = (CONSULT + BRACES) // 10
            r = self.book(payment=self.deposit(CONSULT // 10), doctor_id=self.owner_id, more=more, expect=409)
            self.assertEqual((r.json()["error"]["code"], r.json()["error"]["amount"]), ("deposit_changed", deposit))
            visit = self.book(payment=self.deposit(deposit), doctor_id=self.owner_id, more=more).json()["appointment"]
            self.assertEqual(self.figures(visit["id"])["deposit"], deposit)

    def test_a_walk_in_collects_the_total_and_the_record_charges_what_was_done_once(self):
        with self.on(0):
            braces, scaling = self.prices()
            body = {"new_patient": new_patient(), "doctor_id": self.doctor_id,
                    "service_id": self.services_a["consultation"].id,
                    "more": [{"service_id": self.mirror(scaling), "qty": 1}],
                    "payment": {"amount": CONSULT + SCALING, "method": "cash"}}
            r = call(self.desk, "POST", "/api/v1/appointments/walk-in", body)
            self.assertEqual(r.status_code, 201, r.content)
            visit = r.json()["appointment"]
            self.assertEqual(self.figures(visit["id"]), {"total": CONSULT + SCALING, "paid": CONSULT + SCALING,
                                                         "due": 0, "credit": 0, "deposit": 0})
            self.assertEqual(self.act(visit["id"], "call", "waiting").status_code, 200)
            # The doctor records the scaling: the record charges it, the booked line costs 0, never twice.
            record = self.record(visit["id"], scaling)["procedure"]
            self.assertEqual(self.figures(visit["id"])["total"], CONSULT + SCALING)
            self.assertEqual(sorted(self.lines(visit["id"])), [0, SCALING, CONSULT])
            # Gone again: the booked line's price is back.
            r = call(self.doc, "DELETE", f"/api/v1/appointments/{visit['id']}/procedures/{record['id']}")
            self.assertEqual(r.status_code, 200, r.content)
            self.assertEqual(self.lines(visit["id"]), [CONSULT, SCALING])
        MoneyInvariantTests.check_invariants(self, [DAY])

    def test_refusals(self):
        with self.on(0):
            braces, scaling = self.prices()
            sid = self.mirror(scaling)
            consult = self.services_a["consultation"].id
            for more, code, field in (
                    ([{"service_id": sid, "qty": 1}, {"service_id": sid, "qty": 1}], 400, "more.1.service_id"),
                    ([{"service_id": consult, "qty": 1}], 404, None),  # a consultation is no extra procedure
                    ([{"service_id": 999_999_999, "qty": 1}], 404, None),
                    ([{"service_id": sid, "qty": 99}], 400, "qty"),
                    ("x", 400, "more"),
                    ([{"service_id": sid, "qty": 1}] * 11, 400, "more")):
                r = self.book(doctor_id=self.owner_id, more=more, expect=code)
                if field:
                    self.assertIn(field, r.json()["error"]["fields"], r.content)
            # The first service again.
            r = self.book(doctor_id=self.owner_id, service_id=sid, more=[{"service_id": sid, "qty": 1}], expect=400)
            self.assertIn("مرتين", r.json()["error"]["message"])
            with clinic_transaction(self.a.id, self.a.shard):
                self.assertFalse(Appointment.objects.filter(clinic_id=self.a.id).exclude(extras=[]).exists())

    def booked_with_scaling(self, deposit=False):
        braces, scaling = self.prices()
        if deposit:
            self.deposit_on()
        more = [{"service_id": self.mirror(scaling), "qty": 1}]
        r = self.book(payment=self.deposit() if deposit else None, more=more, **self.slot(0))
        return scaling, r.json()["appointment"]

    def test_a_no_show_with_the_visit_line_taken_off_still_charges_none_of_them(self):
        with self.on(0):
            _scaling, visit = self.booked_with_scaling(deposit=True)
            bill = self.bill(visit["id"])
            r = call(self.desk, "DELETE", f"/api/v1/invoices/{bill['id']}/lines/{bill['lines'][0]['id']}")
            self.assertEqual(r.status_code, 200, r.content)
            self.assertEqual(self.lines(visit["id"]), [SCALING])
            self.assertEqual(self.act(visit["id"], "no-show", "booked").status_code, 200)
            self.assertEqual(self.lines(visit["id"]), [0])
            self.assertEqual(self.figures(visit["id"])["total"], 0)
        MoneyInvariantTests.check_invariants(self, [DAY])

    def test_a_line_the_desk_adds_for_the_same_service_is_never_the_booked_one(self):
        with self.on(0):
            scaling, visit = self.booked_with_scaling(deposit=True)
            bill = self.bill(visit["id"])
            booked = bill["lines"][1]
            r = call(self.desk, "DELETE", f"/api/v1/invoices/{bill['id']}/lines/{booked['id']}")
            self.assertEqual(r.status_code, 200, r.content)
            r = call(self.desk, "POST", f"/api/v1/invoices/{bill['id']}/lines",
                     {"kind": "procedure", "service_id": self.mirror(scaling)})
            self.assertEqual(r.status_code, 201, r.content)
            self.to_the_room(visit["id"])
            # The doctor records something: the booked line (gone) can't go to 0, the desk's own line stays.
            self.record(visit["id"], scaling)
            self.assertIn(SCALING, self.lines(visit["id"])[1:2])
        MoneyInvariantTests.check_invariants(self, [DAY])

    def test_a_fixed_discount_bigger_than_what_is_left_comes_down_never_charging_twice(self):
        with self.on(0):
            scaling, visit = self.booked_with_scaling(deposit=True)
            bill = self.bill(visit["id"])
            discount = CONSULT + 100_00  # more than the consultation alone
            r = call(self.owner, "PUT", f"/api/v1/invoices/{bill['id']}/discount",
                     {"discount": discount, "expected_discount": 0})
            self.assertEqual(r.status_code, 200, r.content)
            self.to_the_room(visit["id"])
            # Recording the scaling: the booked scaling line costs 0, the record charges it, the discount fits.
            self.record(visit["id"], scaling)
            bill = self.bill(visit["id"])
            self.assertEqual(sorted(line["amount"] for line in bill["lines"]), [0, SCALING, CONSULT])
            self.assertEqual(bill["total"], CONSULT + SCALING - discount)
        MoneyInvariantTests.check_invariants(self, [DAY])

    def test_a_member_without_money_sees_no_amounts(self):
        with self.on(0):
            scaling, visit = self.booked_with_scaling()  # his own patient
            sid = self.mirror(scaling)
            with clinic_transaction(self.a.id, self.a.shard):  # the doctor as employed: no money.view
                Membership.objects.filter(clinic_id=self.a.id, id=self.doctor_id).update(granted=[])
            self.doc = self.a.client("doctor")
            q = call(self.doc, "GET", f"/api/v1/appointments/quote?doctor={self.owner_id}&service="
                                      f"{self.services_a['consultation'].id}&day={DAY.isoformat()}&more={sid}:1")
            self.assertEqual(q.status_code, 200, q.content)
            self.assertIsNone(q.json().get("more_fees"))
            got = call(self.doc, "GET", f"/api/v1/appointments/{visit['id']}").json()["appointment"]
            self.assertEqual(got["extras"], [{"service_id": sid, "name": got["extras"][0]["name"], "qty": 1}])
            self.assertNotIn("amount", str(got["extras"]))


class BookedComeInChosenTests(DepositTestCase):
    """Saged, 2026-12-02: "احنا سايبين ان هو ممكن يلغي حاجة او يزود حاجة". The procedures the desk booked come into
    the doctor's visit as chosen, each with its X: the doctor takes off what wasn't done. Once per visit."""

    def mirror(self, procedure):
        with clinic_transaction(self.a.id, self.a.shard):
            return Service.objects.get(clinic_id=self.a.id, procedure_id=procedure["id"]).id

    def records(self, visit_id):
        with clinic_transaction(self.a.id, self.a.shard):
            from clinical.models import VisitProcedure

            return sorted(VisitProcedure.objects.filter(clinic_id=self.a.id, appointment_id=visit_id)
                          .values_list("procedure_id", flat=True))

    def test_booked_procedures_come_in_as_records_once_and_each_can_go(self):
        with self.on(0):
            braces, scaling = self.prices()
            body = {"new_patient": new_patient(), "doctor_id": self.doctor_id,
                    "service_id": self.services_a["consultation"].id,
                    "more": [{"service_id": self.mirror(braces), "qty": 1}, {"service_id": self.mirror(scaling), "qty": 1}],
                    "payment": {"amount": CONSULT, "method": "cash"}}
            visit = call(self.desk, "POST", "/api/v1/appointments/walk-in", body).json()["appointment"]
            total = self.figures(visit["id"])["total"]
            self.assertEqual(self.act(visit["id"], "call", "waiting").status_code, 200)
            self.assertEqual(self.records(visit["id"]), [])  # nothing until the doctor opens the visit
            page = self.doc.get(f"/visits/{visit['id']}")
            self.assertEqual(page.status_code, 200)
            self.assertEqual(self.records(visit["id"]), sorted([braces["id"], scaling["id"]]))
            html = page.content.decode()
            self.assertEqual(html.count("data-remove-record"), 2)  # each with its X
            self.assertEqual(html.count("data-booked-extra hidden"), 2)  # not shown twice; back if all go
            self.assertEqual(self.figures(visit["id"])["total"], total)  # the same money, never twice
            # Braces weren't done: its X takes it off the bill.
            got = call(self.doc, "GET", f"/api/v1/appointments/{visit['id']}/record").json()
            braces_record = next(p for p in got["procedures"] if p["procedure_id"] == braces["id"])
            r = call(self.doc, "DELETE", f"/api/v1/appointments/{visit['id']}/procedures/{braces_record['id']}")
            self.assertEqual(r.status_code, 200, r.content)
            self.assertEqual(self.figures(visit["id"])["total"], total - BRACES)
            # Opening the visit again brings nothing back.
            self.assertEqual(self.doc.get(f"/visits/{visit['id']}").status_code, 200)
            self.assertEqual(self.records(visit["id"]), [scaling["id"]])
        MoneyInvariantTests.check_invariants(self, [DAY])

    def test_a_more_line_that_cant_be_recorded_leaves_the_visit_as_booked(self):
        """Review 2026-12-02: once anything is recorded every more line costs 0, so one that can't be recorded (here
        taken off the price list after the booking) would drop off the bill unseen. Then nothing comes in at all."""
        with self.on(0):
            braces, scaling = self.prices()
            body = {"new_patient": new_patient(), "doctor_id": self.doctor_id,
                    "service_id": self.services_a["consultation"].id,
                    "more": [{"service_id": self.mirror(braces), "qty": 1}, {"service_id": self.mirror(scaling), "qty": 1}],
                    "payment": {"amount": CONSULT, "method": "cash"}}
            visit = call(self.desk, "POST", "/api/v1/appointments/walk-in", body).json()["appointment"]
            total = self.figures(visit["id"])["total"]
            self.assertEqual(self.act(visit["id"], "call", "waiting").status_code, 200)
            with clinic_transaction(self.a.id, self.a.shard):
                from clinical.models import Procedure

                Procedure.objects.filter(clinic_id=self.a.id, id=scaling["id"]).update(is_active=False)
            self.assertEqual(self.doc.get(f"/visits/{visit['id']}").status_code, 200)
            self.assertEqual(self.records(visit["id"]), [])
            self.assertEqual(self.figures(visit["id"])["total"], total)
        MoneyInvariantTests.check_invariants(self, [DAY])

    def remove_all(self, visit_id):
        got = call(self.doc, "GET", f"/api/v1/appointments/{visit_id}/record").json()
        for p in got["procedures"]:
            r = call(self.doc, "DELETE", f"/api/v1/appointments/{visit_id}/procedures/{p['id']}")
            self.assertEqual(r.status_code, 200, r.content)

    def test_removing_every_seeded_procedure_never_brings_the_booked_prices_back(self):
        """Saged, 2026-12-02 (final): "مسح كله ولسه ما سجلش اي حاجه. هيظهر عنده الاجمالي بصفر عادي". The visit was
        booked on braces with scaling more; the doctor takes both off: the total is 0 and «كشف» shows by itself."""
        with self.on(0):
            braces, scaling = self.prices()
            body = {"new_patient": new_patient(), "doctor_id": self.doctor_id, "service_id": self.mirror(braces),
                    "more": [{"service_id": self.mirror(scaling), "qty": 1}]}
            visit = call(self.desk, "POST", "/api/v1/appointments/walk-in", body).json()["appointment"]
            self.assertEqual(self.act(visit["id"], "call", "waiting").status_code, 200)
            self.assertEqual(self.doc.get(f"/visits/{visit['id']}").status_code, 200)
            self.assertEqual(self.records(visit["id"]), sorted([braces["id"], scaling["id"]]))
            self.remove_all(visit["id"])
            self.assertEqual(self.figures(visit["id"])["total"], 0)
            html = self.doc.get(f"/visits/{visit['id']}").content.decode()
            self.assertEqual(self.records(visit["id"]), [])  # opening again brings nothing back
            self.assertIn("data-consult-row>", html)  # «كشف» shows by itself
            # A procedure picked again: charged once at its price, «كشف» goes (the screen hides it).
            r = call(self.doc, "POST", f"/api/v1/appointments/{visit['id']}/procedures", {
                "procedure_id": scaling["id"], "tooth": None, "surfaces": [], "area": "", "qty": 1,
                "unit_price": None, "plan_item_id": None, "note": ""})
            self.assertEqual(r.status_code, 201, r.content)
            self.assertEqual(self.figures(visit["id"])["total"], SCALING)
            self.assertIn("data-consult-row hidden", self.doc.get(f"/visits/{visit['id']}").content.decode())
        MoneyInvariantTests.check_invariants(self, [DAY])

    def test_removing_every_seeded_more_leaves_the_booked_consultation_charged(self):
        """The consultation keeps the owner's switch (settled 2026-11-28): with every procedure gone it costs its
        price again; the more procedures stay off the bill."""
        with self.on(0):
            braces, scaling = self.prices()
            body = {"new_patient": new_patient(), "doctor_id": self.doctor_id,
                    "service_id": self.services_a["consultation"].id,
                    "more": [{"service_id": self.mirror(braces), "qty": 1}, {"service_id": self.mirror(scaling), "qty": 1}],
                    "payment": {"amount": CONSULT, "method": "cash"}}
            visit = call(self.desk, "POST", "/api/v1/appointments/walk-in", body).json()["appointment"]
            self.assertEqual(self.act(visit["id"], "call", "waiting").status_code, 200)
            self.assertEqual(self.doc.get(f"/visits/{visit['id']}").status_code, 200)
            self.remove_all(visit["id"])
            self.assertEqual(self.figures(visit["id"])["total"], CONSULT)
            html = self.doc.get(f"/visits/{visit['id']}").content.decode()
            self.assertEqual(html.count("data-booked-extra hidden"), 2)
            self.assertIn("data-consult-row hidden", html)  # the booked كشف line itself shows instead
        MoneyInvariantTests.check_invariants(self, [DAY])

    def test_a_finished_seeded_visit_keeps_its_last_procedure(self):
        """Review 2026-12-02: with the booked prices off for good, the file's «تعديل» can't take a finished visit's
        last procedure off (it would end at 0 with nothing done); one of two still goes."""
        with self.on(0):
            braces, scaling = self.prices()
            body = {"new_patient": new_patient(), "doctor_id": self.doctor_id, "service_id": self.mirror(braces),
                    "more": [{"service_id": self.mirror(scaling), "qty": 1}]}
            visit = call(self.desk, "POST", "/api/v1/appointments/walk-in", body).json()["appointment"]
            self.assertEqual(self.act(visit["id"], "call", "waiting").status_code, 200)
            self.assertEqual(self.doc.get(f"/visits/{visit['id']}").status_code, 200)
            with clinic_transaction(self.a.id, self.a.shard):
                Appointment.objects.filter(clinic_id=self.a.id, id=visit["id"]).update(status="done", called_at=timezone.now(), finished_at=timezone.now())
            got = call(self.doc, "GET", f"/api/v1/appointments/{visit['id']}/record").json()["procedures"]
            url = f"/api/v1/appointments/{visit['id']}/procedures/"
            self.assertEqual(call(self.doc, "DELETE", url + str(got[0]["id"]), reason="غلط").status_code, 200)
            r = call(self.doc, "DELETE", url + str(got[1]["id"]), reason="غلط")
            self.assertEqual(r.status_code, 409, r.content)
            self.assertEqual(r.json()["error"]["code"], "last_procedure")
            self.assertEqual(len(self.records(visit["id"])), 1)

    def test_an_unseeded_visit_still_brings_the_booked_prices_back(self):
        """The rule is for seeded visits only: the doctor picking by hand (here, nothing seeded because the owner,
        recorded before the page opened) still sees the booked extras come back when his last record goes."""
        with self.on(0):
            braces, scaling = self.prices()
            body = {"new_patient": new_patient(), "doctor_id": self.doctor_id,
                    "service_id": self.services_a["consultation"].id,
                    "more": [{"service_id": self.mirror(braces), "qty": 1}],
                    "payment": {"amount": CONSULT, "method": "cash"}}
            visit = call(self.desk, "POST", "/api/v1/appointments/walk-in", body).json()["appointment"]
            total = self.figures(visit["id"])["total"]
            self.assertEqual(self.act(visit["id"], "call", "waiting").status_code, 200)
            r = call(self.doc, "POST", f"/api/v1/appointments/{visit['id']}/procedures", {
                "procedure_id": scaling["id"], "tooth": None, "surfaces": [], "area": "", "qty": 1,
                "unit_price": None, "plan_item_id": None, "note": ""})  # recorded before the page: nothing seeded
            self.assertEqual(r.status_code, 201, r.content)
            self.remove_all(visit["id"])
            self.assertEqual(self.figures(visit["id"])["total"], total)  # the booked braces are charged again
        MoneyInvariantTests.check_invariants(self, [DAY])
