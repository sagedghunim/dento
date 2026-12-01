# HANDOFF

**Project:** Dento (Hamada v2): Django 6.1 + PostgreSQL multi-clinic dental platform. Live at dento-jet.vercel.app (deploy with deploy5.sh, see docs/OPS.md).

## State now (2026-12-01)
- Dental chart findings: a filling or caries can't close, move on or save without surfaces (server refuses too). The same finding again shows «على فكرة… هتتسجل تاني». Committed e0285bc, pushed, deployed, live JS checked. Saged has not tried it yet.
- Saged answered: expense-void alert stays under الدرج; build the overpay sentence; 0 payment shows in the owner's timeline; an empty unsent supplier order deletes itself; do the small items.
- «all» on the visit is the catalogue procedure «All-on-4 (فك)», not a select-all.
- Failing test (not ours): clinical.test_remove_procedure RemoveUnderDepositTests, no audit_access partition since the UTC month rolled to December.
- Tests run: clinical + web.test_teeth (148, only that one error). Full suite not run.
- BACKLOG.md and DECISIONS.md are updated, but not committed yet.

## Next step
Work the **NEXT SESSION queue** in BACKLOG item 5, in order:
1. The overpay sentence «اتاخد X زيادة واتحطوا رصيد للمريض».
2. A 0 payment in the owner's timeline.
3. An empty unsent supplier order deletes itself.
4. The small items (plan tags, booking hint, search any part of the name, installment re-check).
5. The chart «سليمة» rule (DECISIONS 2026-12-01): explain to Saged before building.
6. Fix the partition test.

One reviewer per change. Deploy after each. Commit the docs first.

## Open questions
- «All-on-4 (فك)»: rename to «فك كامل على 4 زرعات (All-on-4)» or remove?
- The surfaces rule on the chart's «تسجيل إجراء» part too?
- Which screen did Saged see not refreshing by itself (live refresh)?
- TodayTests recent-order tie
- Round 2 deferred items a, b, d (BACKLOG)
