# HANDOFF

**Project:** Dento (Hamada v2): Django 6.1 + PostgreSQL multi-clinic platform in `v2/`, Arabic RTL; live at dento-jet.vercel.app.

## State now (2026-11-29)
- **Installments rework (BACKLOG 6 + 7's answer): LIVE 2026-11-29 (f9d3e0e, deployed, full suite 951 OK); Saged has not tried it yet.**
  - The desk sets each plan: down payment today with a tiny % toggle, «هتقسط على كام مرة», rows pre-filled left ÷ count (decimals, last row takes the leftover piastre, must add up), each row its own gap. Owner defaults removed.
  - The just-out card «خد منه» asks only what he owes now; he may pay more, up to all he owes. Bills outside the plan are paid first.
  - No automatic re-split. A half-paid coming part marks the plan "broken". The just-out card and the Today due list then show «جدول الأقساط من جديد», which links to the patient file (new PUT reschedule).
  - Details: DECISIONS.md, 2026-11-29 lines.
- Deploy: Saged allows it any time, never ask (memory deploy-always-allowed). deploy5.sh ran fine without an allow line.
- Lesson: reviewers must NOT run tests while a test run is going; one reviewer dropped the test databases mid-run.

## Next step
1. Check the dialog on 127.0.0.1:8002 in Brave (new plan, %, rows, reschedule, the card's collect); also at 390px.
2. Hear Saged on the two open questions.
3. Then BACKLOG item 1 (Patients page finances).

## Open questions (details in BACKLOG "From the installments review")
- «شهر» in a row = 30 days or a calendar month?
- In a reschedule, is the % taken of what is left or of the original amount?
- due() speed cap; a discount or void after the plan; plan↔bills by created_at.
