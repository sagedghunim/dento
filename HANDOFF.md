# HANDOFF

## Project
Dento / Hamada multi-clinic platform v2: Django 6.1 + PostgreSQL 18 (sharded, raw SQL via core.sql, RLS), plain JS front end, Arabic RTL first.

## State now
- Live on dento-jet (2026-11-27, commit 5aec6b8, not pushed to GitHub). Full suite: 907 OK.
- Desk money ahead (done, full panel reviewed):
  - In the booking dialog, the deposit box (for "collect" permission) shows one field, "اللي دخل الدرج (جنيه)", prefilled with the deposit + what he owes. The line above it reads "المطلوب: العربون X + Y اللي عليه = Z", or "عليه Y من قبل، خدها منه".
  - Order: the deposit first (fixed; less is refused while it's ticked), then the old balance oldest first, then the rest of the next visit's fee. More than that is refused (409 over_balance), never kept as credit. Unticked, it all goes to the old balance.
  - A booked visit today or later is not an old debt (`billing.owing_bills`, `selectors.balances`).
  - "Here now" still pays today's visit first.
  - Today's just-out card: "خد منه X" (red) for members who collect. It shows only for patients with unbooked follow-ups.
- Not yet checked by eye on dento-jet: the booking dialog as SARA (desk) at 1280px.

## Decisions
- The deposit is part of the next visit's total, not extra money.
- The booking answer has no `collected` field (the replay must equal GET), so the client shows the amount it sent.
- A no-show that paid more than the deposit keeps its bill (Saged's 11-26 rule, and the test that covers it).

## Key paths
- `v2/billing/services.py` (`patient_money`, `owing_bills`, `plan_ahead_money`, `pay_booking`), `v2/billing/selectors.py` (`balances`)
- `v2/scheduling/services.py` (`book`), `v2/web/static/js/book.js`, `v2/web/templates/web/_dialog_book.html`, `_when.html` (the doctor chips from `config.doctors`, built in `clinics/views.py:47` / `web/pages.py:174`)
- Strings: `v2/locale/ar/LC_MESSAGES/django.po` (CRLF line endings), then run `manage.py compile_translations`. CatalogueTests doesn't scan blocktranslate.
- Tests: `cd v2; export PATH=/c/work/pgsql/bin:$PATH PSYCOPG_IMPL=python; .venv/Scripts/python.exe manage.py test --noinput -v 1` (about 8 min, in the background).
- Deploy: the script in memory `deploy-is-manual` (it archives main, so commit first). Then open https://dento-jet.vercel.app in Brave.

## Next step
Saged's two new requests (memory `booking-doctor-box-and-many-procedures`); his words: "خلي خانة طبيب فيها أسامي الدكاترة بس" + "وخليه فيه option كمان وقت الحجز إنك تحط كذا procedure", then "خلص كل دول وارفع".
1. Get his answers to the open questions below, explain the plan in Egyptian Arabic, and wait for his OK.
2. Build. Several procedures is a money + data model change, so it goes to the full panel review. Then deploy.
- After that, remind him of `remind-feature-shortlist`.

## Open questions
- Doctor box: the booking dialog already has a doctor box with doctors only. Which screen does he mean? (Ask for a screenshot.)
- Several procedures per booking: one bill with a line for each? Fee and deposit = the sum? Does each procedure add to the visit's length?
- No-show that prepaid more than the deposit: should the extra go back by "مردود"? Today it stays.
- Walk-in points, waiting for his OK: the money line without a doctor; the price next to the service; the amount field empty; all doctors listed.
- Deferred: the deposit stays 0 after an off/on cycle; require_done's messages; the dead set_consult_only check; a fixed deposit bigger than the fee overpays the bill.
