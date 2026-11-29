"""The follow-ups dialog, redone (Saged, 2026-11-29): pick the procedure first from a list that filters as you type,
then rows "أول إجراء / الإجراء التاني…", each with its days (from the session before it) and its procedure. No visit
fee chips, no empty "session" box, no "after which procedure?"."""

from django.utils import translation

from clinical.testing import M2TestCase
from core.testing import call


class FollowUpsDialogTests(M2TestCase):
    def dialog(self):
        self.doc.cookies["django_language"] = "ar"
        with translation.override("ar"):
            html = self.doc.get("/prescriptions").content.decode()
        return html, html.split('id="recipe-dialog"')[1].split("</dialog>")[0]

    def test_the_dialog_picks_the_procedure_from_a_list_and_has_no_fee_or_empty_session(self):
        html, dialog = self.dialog()
        self.assertIn('class="combo-list"', dialog.split("data-recipe-pick")[1].split("</div>")[0])
        self.assertNotIn("<select", dialog)
        self.assertNotIn("بعد أنهي إجراء", dialog)
        self.assertIn("زوّد جلسة كمان", dialog)
        for gone in ("سعر الكشف في الجلسة دي", "من غير كشف", 'data-k="recipe_session"', 'data-k="vp_none"'):
            self.assertNotIn(gone, html)
        self.assertIn("أول إجراء", html)                       # the first row's title (strings for the script)
        self.assertIn("بعد كام يوم من اللي قبله", html)        # the next rows count from the one before

    def test_chained_sessions_are_stored_as_days_from_the_visit_with_their_procedures(self):
        # The script adds the rows' gaps (7, then 7 more) and sends 7 and 14; the procedure of each row goes with it.
        first = self.procedure("Composite filling, two surfaces")["id"]
        crown = self.procedure("Zirconia crown")["id"]
        recipe = [{"days": 7, "label": "جلسة تانية", "procedure_id": first},
                  {"days": 14, "label": "تاج زيركون", "procedure_id": crown}]
        r = call(self.owner, "PATCH", f"/api/v1/procedures/{first}", {"changes": {"follow_up": recipe}})
        self.assertEqual(r.status_code, 200, r.content)
        saved = r.json()["procedure"]["follow_up"]
        self.assertEqual([(s["days"], s["procedure_id"], s["visit_price"]) for s in saved],
                         [(7, first, "none"), (14, crown, "none")])
