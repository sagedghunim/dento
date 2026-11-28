"""Plans as chains (Saged, 2026-11-28): one plan per treatment of different procedures, a tag per visit in the
patient file, and the plan line in Book and Walk-in."""

import importlib

from clinical.models import Plan, PlanItem
from clinical.testing import M2TestCase
from core.routing import clinic_transaction
from core.testing import call

split_groups = importlib.import_module("clinical.migrations.0011_split_plans_into_chains").split_groups


class ChainTests(M2TestCase):
    def setUp(self):
        super().setUp()
        self.visit = self.in_room()
        self.patient = self.visit["patient"]["id"]
        self.root_canal = self.procedure("Root canal treatment, molar")

    def add(self, visit_id, body):
        r = call(self.doc, "POST", f"/api/v1/appointments/{visit_id}/follow-ups", body)
        self.assertEqual(r.status_code, 201, r.content)
        return [u["id"] for u in r.json()["upcoming"]]

    def plans(self):
        with clinic_transaction(self.a.id, self.a.shard):
            return {p: sorted(PlanItem.objects.filter(clinic_id=self.a.id, plan_id=p).values_list("id", flat=True))
                    for p in Plan.objects.filter(clinic_id=self.a.id, patient_id=self.patient).values_list("id", flat=True)}

    def open_plans(self, client=None):
        r = call(client or self.desk, "GET", f"/api/v1/patients/{self.patient}/open-plans")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()["items"]

    def walk_in_session(self, item_id):
        """The patient comes for a plan's session as a walk-in, and is called in."""
        self.act(self.visit["id"], "finish", "in_room", client=self.doc)
        r = call(self.desk, "POST", "/api/v1/appointments/walk-in", {
            "patient_id": self.patient, "doctor_id": self.a.membership("doctor").id,
            "service_id": self.services_a["procedure"].id, "follow_up_id": item_id})
        self.assertEqual(r.status_code, 201, r.content)
        visit = r.json()["appointment"]
        self.assertEqual(self.act(visit["id"], "call", "waiting", client=self.desk).status_code, 200)
        return visit

    def test_no_plan_offers_nothing(self):
        self.assertEqual(self.open_plans(), [])

    def test_a_recipe_is_one_plan_and_booking_offers_its_next_session(self):
        first, second = self.add(self.visit["id"], {"recipe_of": self.root_canal["id"], "tooth": 36})
        self.assertEqual(list(self.plans().values()), [[first, second]])
        [option] = self.open_plans()
        self.assertEqual((option["item_id"], option["n"], option["total"]), (first, 2, 3))
        self.assertIn(self.visit["id"], option["visits"])
        self.assertIn("(36)", option["name"])  # named after its tooth

    def test_another_tooth_in_the_same_visit_is_another_plan(self):
        self.add(self.visit["id"], {"recipe_of": self.root_canal["id"], "tooth": 36})
        self.add(self.visit["id"], {"recipe_of": self.root_canal["id"], "tooth": 46})
        self.assertEqual(len(self.plans()), 2)
        self.assertEqual(len(self.open_plans()), 2)

    def test_a_session_that_adds_sessions_keeps_the_plan_open(self):
        first, second = self.add(self.visit["id"], {"recipe_of": self.root_canal["id"], "tooth": 36})
        session = self.walk_in_session(first)  # Walk-in books the plan's session too
        with clinic_transaction(self.a.id, self.a.shard):
            self.assertEqual(PlanItem.objects.get(clinic_id=self.a.id, id=first).appointment_id, session["id"])
        [option] = self.open_plans()
        self.assertEqual((option["item_id"], option["n"], option["total"]), (second, 3, 3))
        crown = max(self.add(session["id"], {"items": [{"label": "تاج", "days": 30}]}))
        self.assertEqual(list(self.plans().values()), [[first, second, crown]])  # the same plan, now 4 sessions
        self.assertEqual(self.open_plans()[0]["total"], 4)
        plan = list(self.plans())[0]
        html = self.desk.get(f"/patients/{self.patient}").content.decode()
        for visit in (self.visit, session):  # both visits carry the plan's tag
            self.assertIn(f'data-id="{visit["id"]}" data-plan="{plan}"', html)

    def test_a_new_visit_starts_a_new_plan(self):
        self.add(self.visit["id"], {"items": [{"label": "متابعة", "days": 7}]})
        self.act(self.visit["id"], "finish", "in_room", client=self.doc)
        other = self.in_room(patient_id=self.patient)
        self.add(other["id"], {"items": [{"label": "تنظيف", "days": 7}]})
        self.assertEqual(len(self.plans()), 2)

    def test_a_done_plan_leaves_booking_and_stays_faded_in_the_file(self):
        [item] = self.add(self.visit["id"], {"items": [{"label": "متابعة", "days": 7}]})
        html = self.desk.get(f"/patients/{self.patient}").content.decode()
        self.assertIn('data-plan-line', html)
        self.assertIn(f'data-plan-filter="{list(self.plans())[0]}"', html)
        session = self.walk_in_session(item)
        self.assertEqual(self.act(session["id"], "finish", "in_room", client=self.doc).status_code, 200)
        self.assertEqual(self.open_plans(), [])  # 2 of 2: done, gone from booking
        html = self.desk.get(f"/patients/{self.patient}").content.decode()
        self.assertIn("plan-tag plan-c0 is-done", html)  # the visit keeps its tag, faded

    def test_the_doctor_renames_a_plan(self):
        self.add(self.visit["id"], {"items": [{"label": "متابعة", "days": 7}]})
        plan = list(self.plans())[0]
        url = f"/api/v1/plans/{plan}/name"
        self.assertEqual(call(self.doc, "POST", url, {"title": "تقويم"}).status_code, 200)
        self.assertEqual(self.open_plans()[0]["name"], "تقويم")
        self.assertEqual(call(self.doc, "POST", url, {"title": ""}).status_code, 200)  # back to the made-up name
        self.assertNotEqual(self.open_plans()[0]["name"], "تقويم")
        self.assertEqual(call(self.desk, "POST", url, {"title": "x"}).status_code, 403)  # procedures.record
        self.assertEqual(call(self.b.client("owner"), "POST", url, {"title": "x"}).status_code, 404)

    def test_another_places_patient_is_404(self):
        r = call(self.b.client("owner"), "GET", f"/api/v1/patients/{self.patient}/open-plans")
        self.assertEqual(r.status_code, 404)


    def test_another_doctors_patient_has_no_plans_for_the_doctor(self):
        from core.testing import new_patient

        owner = self.a.client("owner")
        theirs = self.book(new_patient=new_patient(full_name="Owner Patient", phone="01077777777")).json()["appointment"]
        self.assertEqual(self.act(theirs["id"], "arrive", "booked").status_code, 200)
        self.assertEqual(self.act(theirs["id"], "call", "waiting").status_code, 200)
        r = call(owner, "POST", f"/api/v1/appointments/{theirs['id']}/follow-ups", {"items": [{"label": "متابعة", "days": 7}]})
        self.assertEqual(r.status_code, 201, r.content)
        patient = theirs["patient"]["id"]
        with clinic_transaction(self.a.id, self.a.shard):
            plan = Plan.objects.get(clinic_id=self.a.id, patient_id=patient).id
        r = call(self.doc, "GET", f"/api/v1/patients/{patient}/open-plans")
        self.assertTrue(r.status_code == 404 or r.json()["items"] == [], r.content)
        self.assertEqual(call(self.doc, "POST", f"/api/v1/plans/{plan}/name", {"title": "x"}).status_code, 404)
        self.assertEqual(len(call(self.desk, "GET", f"/api/v1/patients/{patient}/open-plans").json()["items"]), 1)

    def test_an_item_from_the_chart_is_not_a_session_of_the_chain(self):
        self.add(self.visit["id"], {"recipe_of": self.root_canal["id"], "tooth": 36})
        [plan] = self.plans()
        r = call(self.doc, "POST", f"/api/v1/plans/{plan}/items",
                 {"items": [{"procedure_id": self.root_canal["id"], "tooth": 46}]})
        self.assertEqual(r.status_code, 200, r.content)
        [option] = self.open_plans()
        self.assertEqual((option["n"], option["total"]), (2, 3))  # the tooth-46 item is not counted
        self.assertIn("(36)", option["name"])


class SplitMigrationTests(M2TestCase):
    def test_a_plan_splits_into_its_chains(self):
        # (id, position, visit_id, appointment_id, done_appointment_id, tooth)
        items = [(1, 1, 100, 200, None, 36), (2, 2, 100, None, None, 36),  # visit 100 added two; 1 was booked as 200
                 (3, 3, 200, None, None, 36),                              # visit 200 (a session of 1) added one: same chain
                 (4, 4, 300, None, None, None),                            # another visit: another chain
                 (5, 5, None, None, None, 36)]                             # from the chart: stays where it was
        self.assertEqual(split_groups(items), [[1, 2, 3], [4]])

    def test_two_teeth_in_one_visit_are_two_chains(self):
        items = [(1, 1, 100, None, None, 36), (2, 2, 100, None, None, 46), (3, 3, 100, None, None, None),
                 (4, 4, 200, None, None, 46)]
        self.assertEqual(split_groups(items), [[1, 3], [2], [4]])

    def test_split_runs_on_the_database(self):
        """The migration under forced row-level security: an old merged plan becomes its chains, the chart item
        and the title stay on the old plan, nothing is lost."""
        from types import SimpleNamespace

        from django.db import connections

        from core.testing import new_patient

        split = importlib.import_module("clinical.migrations.0011_split_plans_into_chains").split
        visit = self.in_room()
        patient = visit["patient"]["id"]
        rc = self.procedure("Root canal treatment, molar")
        for tooth in (36, 46):
            r = call(self.doc, "POST", f"/api/v1/appointments/{visit['id']}/follow-ups", {"recipe_of": rc["id"], "tooth": tooth})
            self.assertEqual(r.status_code, 201, r.content)
        with clinic_transaction(self.a.id, self.a.shard):
            first, second = Plan.objects.filter(clinic_id=self.a.id, patient_id=patient).order_by("id").values_list("id", flat=True)
            for item in PlanItem.objects.filter(clinic_id=self.a.id, plan_id=second):  # merge, as before chains
                PlanItem.objects.filter(clinic_id=self.a.id, id=item.id).update(plan_id=first, position=item.position + 50)
            with connections[self.a.shard].cursor() as cursor:
                cursor.execute('DELETE FROM "clinical_plan" WHERE clinic_id = %s AND id = %s', [self.a.id, second])
            Plan.objects.filter(clinic_id=self.a.id, id=first).update(title="قديمة")
            chart = PlanItem.objects.filter(clinic_id=self.a.id, plan_id=first).first()
            PlanItem.objects.create(clinic_id=self.a.id, plan_id=first, position=99, label="من الشارت", tooth=11,
                                    price=chart.price, status="planned")
            before = sorted(PlanItem.objects.filter(clinic_id=self.a.id, plan_id__in=Plan.objects.filter(clinic_id=self.a.id, patient_id=patient).values("id")).values_list("id", flat=True))
        alias = self.a.shard
        split(None, SimpleNamespace(connection=connections[alias]))
        with clinic_transaction(self.a.id, self.a.shard):
            plans = {p: sorted(PlanItem.objects.filter(clinic_id=self.a.id, plan_id=p).values_list("tooth", flat=True))
                     for p in Plan.objects.filter(clinic_id=self.a.id, patient_id=patient).values_list("id", flat=True)}
            after = sorted(PlanItem.objects.filter(clinic_id=self.a.id, plan_id__in=Plan.objects.filter(clinic_id=self.a.id, patient_id=patient).values("id")).values_list("id", flat=True))
            self.assertEqual(Plan.objects.get(clinic_id=self.a.id, id=first).title, "قديمة")
        self.assertEqual(before, after)
        self.assertEqual(plans[first], [11])  # the chart item stays; both chains moved out
        self.assertEqual(sorted(v for k, v in plans.items() if k != first), [[36, 36], [46, 46]])
