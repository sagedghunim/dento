# HANDOFF

**Project:** Dento (Hamada v2): Django 6.1 + PostgreSQL multi-clinic dental platform. Live at dento-jet.vercel.app (deploy with deploy5.sh, see docs/OPS.md).

## State now (2026-11-30)
- «تعديل» round 2 is DONE, committed (dc4092a), pushed and deployed; Saged has not tried it yet.
  - Save keeps the dialog open and shows «تم الحفظ ✓» on the row; the file reloads when the dialog closes.
  - A payment fix that leaves a closed drawer less short cuts the shortage deduction, or voids it when nothing is short.
  - A plan closed as paid opens again when a fix leaves it short.
  - A payment fixed to 0 = «ما اتدفعتش»: he owes it again; staff never see the row.
  - Staff read the file clean. The owner sees an edit trail under each row (who, when, from → to, reason). Others need the new sub-switches «يشوف تفاصيل تعديلات الكشف / الحسابات» (default off, separate from editing).
  - Full panel: chief judge APPROVE. Migrations: billing 0015 (check NOT VALID), audit 0004 (partial index, concurrent).
- Full suite: 986 tests. The «Edited» string was removed after the run; one scheduling test (TodayTests recent order) failed once and passes alone, an ordering tie that is unrelated.
- Not committed (not this task): .claude/agents, CLAUDE.md, docs/BACKLOG.md, docs/DECISIONS.md, docs/OPS.md, docs/archive, _claude-setup.

## Next step
1. Ask Saged to try «تعديل» round 2 on dento-jet (desk SARA, owner HAMADA).
2. «خصم العيلة» on bill 1225 (patient علي ماهر حسام, 28 Nov): ask Saged before reading live data, then check the bill's discount on Neon.
3. Then remind him of BACKLOG item 5's list (B: stopped midway + wa.me, then A: plan on WhatsApp).

## Open questions
- «خصم العيلة» bill 1225 (BACKLOG)
- Timeline showing a 0 payment to the owner? (BACKLOG, round 2 deferred c)
- TodayTests recent-order tie: make the test order stable (unknown cause beyond the tie)
