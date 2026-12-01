# HANDOFF

**Project:** Dento (Hamada v2): Django 6.1 + PostgreSQL multi-clinic dental platform. Live at dento-jet.vercel.app (deploy with deploy5.sh, see docs/OPS.md).

## State now (2026-12-01)
- «تعديل» round 2 is confirmed working live. SARA changed bill 171's payment (patient Saged) 100 → 120 and back to 100. HAMADA (with Saged's 2FA code) sees both trail rows. SARA sees only «اتعدّل».
- «خصم العيلة» 1225 is closed. It was bill 174 (ali maher hossam, subtotal 1225); the 15% discount was saved correctly. The dialog row did not refresh after a save. That is fixed: the row rewrites total, discount and name. Committed d87138e, pushed and deployed; the live JS carries it. web.test_file_edits passes (17).
- Project memory and agent setup files committed (b91e1a9).
- Local PostgreSQL was started this session (pg.ps1 start).
- The full suite was not run this session (only web.test_file_edits).
- Vercel suggests Saged turn on 2FA on his Vercel account (told him).

## Next step
1. Remind Saged of BACKLOG item 5's list: B (patients who stopped midway + wa.me button) first, then A (plan on WhatsApp); explain each before building.
2. Optional: ask Saged to try a discount save in «تعديل» and see the row update.

## Open questions
- Timeline showing a 0 payment to the owner? (BACKLOG, round 2 deferred c)
- TodayTests recent-order tie: make the test order stable
- Round 2 deferred items a, b, d (BACKLOG)
