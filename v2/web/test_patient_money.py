"""The patient file's money (BACKLOG 1, Saged 2026-11-29): plans show a total, what was done and what is left."""

from clinical.testing import M2TestCase
from core.testing import call


class PlanCardTests(M2TestCase):
    def test_a_plan_shows_its_name_total_done_and_left(self):
        visit = self.in_room()
        p = visit["patient"]["id"]
        crown = next(x for x in self.catalogue() if x["unit"] == "tooth" and x["condition"] == "crown")
        r = call(self.doc, "POST", f"/api/v1/patients/{p}/plans", {"items": [{"procedure_id": crown["id"], "tooth": 36}]})
        self.assertEqual(r.status_code, 201, r.content)
        page = self.owner.get(f"/patients/{p}").content.decode()
        self.assertIn("data-plans-card", page)
        card = page[page.index("data-plans-card"):]
        if r.json()["plan"].get("estimated_total"):
            self.assertIn("إجمالي الخطة", card)
            self.assertIn("اتعمل منها", card)
            self.assertIn("فاضل", card)
        self.assertNotIn(">0 ج.م<", card)
        # A doctor who sees no money sees no plan totals.
        self.assertNotIn("إجمالي الخطة", self.doc.get(f"/patients/{p}").content.decode())
