# HANDOFF

**Project:** Dento (Hamada v2): Django 6.1 + PostgreSQL multi-clinic platform in `v2/`, Arabic RTL; live at dento-jet.vercel.app.

## State now (2026-11-29)
- **Installments rework (BACKLOG 6 + 7's answer): BUILT, panel APPROVED (chief judge), NOT committed, NOT deployed, NOT tried in a browser.**
  - The desk sets each plan: down payment today with a tiny % toggle, «هتقسط على كام مرة», rows pre-filled left ÷ count (decimals, last row takes the leftover piastre, must add up), each row its own gap. Owner defaults removed.
  - The just-out card «خد منه» asks only what he owes now; he may pay more, up to all he owes. Bills outside the plan are paid first.
  - No automatic re-split. A half-paid coming part marks the plan "broken". The just-out card and the Today due list then show «جدول الأقساط من جديد», which links to the patient file (new PUT reschedule).
  - Details: DECISIONS.md, 2026-11-29 lines.
- Tests: billing + web + clinics + clinical.test_followups, 491 OK; after the last fix the changed modules ran, 77 OK. The full suite (~13 min) has not run on the final code.
- The earlier collect button on the just-out card (2180b02) is committed but not deployed.
- Deploy is blocked: Saged must add the allow line for the deploy5.sh script (see memory deploy-is-manual).
- Lesson: reviewers must NOT run tests while a test run is going; one reviewer dropped the test databases mid-run.

## Next step
1. Run the full suite once: `cd v2; export PATH=/c/work/pgsql/bin:$PATH PSYCOPG_IMPL=python; .venv/Scripts/python.exe manage.py test --noinput -v 1 > /tmp/full.log 2>&1`, then grep for `^(Ran|OK|FAILED)|^(FAIL|ERROR):`.
2. Check the dialog on 127.0.0.1:8002 in Brave (new plan, %, rows, reschedule, the card's collect); also at 390px.
3. Ask Saged to commit, then deploy once the permission is added.
4. Then BACKLOG item 1 (Patients page finances).

## Open questions (details in BACKLOG "From the installments review")
- «شهر» in a row = 30 days or a calendar month?
- In a reschedule, is the % taken of what is left or of the original amount?
- due() speed cap; a discount or void after the plan; plan↔bills by created_at.
