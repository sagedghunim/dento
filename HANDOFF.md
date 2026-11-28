# HANDOFF

## Project
Dento / Hamada multi-clinic platform v2: Django 6.1 + PostgreSQL 18 (sharded, raw SQL via core.sql, RLS), plain JS front end, Arabic RTL first.

## State now
- Live on dento-jet (2026-11-27, commit b7bc41f, not pushed to GitHub). Full suite: 919 OK. Prod migrations applied (billing 0012, scheduling 0012).
- Done and deployed:
  - Several procedures in one booking, in New booking AND Walk-in: "+ إجراء كمان" rows (procedure + count + ✕, at most 10). Fee line shows the sum. Deposit (fixed or percent) and collect are on the total. One invoice line per procedure. A no-show charges none of them, and undo brings them back. Once the doctor records any procedure, the booked extra lines cost 0 (the record charges what was done), so nothing is charged twice.
  - Walk-in doctor box: doctors' names only.
  - No-show refund: the part paid beyond the deposit can be refunded. The deposit goes back only by the owner's switch.
  - "خد منه" shows as text (it was raw HTML).
- Full panel reviewed (3 seniors + judge + chief judge). All must-fixes done.
- Not checked by eye on dento-jet yet: the booking and walk-in dialogs with extra procedures, as SARA (desk) at 1280px.

## Decisions
- `Appointment.extras` JSONB [{service_id,name,qty,amount}], with a CHECK (array, ≤10) added NOT VALID. Chosen over a child table, accepted by the panel.
- `appointment.fee` = the total. The main line = fee − sum(extras).
- Booked extra lines are tagged `billing_invoice_line.booked_n` (1..N), never matched by service_id. A line the desk adds by hand for the same service is never touched.
- A fixed discount bigger than what's left after extras go to 0: it comes down (audited), and the doctor's record is never refused.
- Raw SQL returns jsonb as text: parse with `scheduling.rules.as_extras` / `billing.booked_extras_of`.
- The API payload's extras carry no amounts. The quote's `more_fees` is hidden without money.view.

## Key paths
- `v2/scheduling/rules.py` (`booked_extras`, `as_extras`, `extras_total`, `MAX_EXTRAS`), `scheduling/services.py` (book, walk_in, undo_no_show), `scheduling/views.py` (`_more`, `_more_param`)
- `v2/billing/services.py` (`create_invoice`, `set_visit_line`, `_booked_lines`, `settle_no_show`, `_extras_rule`)
- `v2/web/templates/web/_more_procedures.html`, `web/static/js/dialogs.js` (`wireMore`, `feeSum`), `book.js`, `walkin.js`, `room.js` (`showBooked` hides `[data-booked-extra]`)
- Tests: `v2/billing/test_more_procedures.py`. Full suite: `cd v2; export PATH=/c/work/pgsql/bin:$PATH PSYCOPG_IMPL=python; .venv/Scripts/python.exe manage.py test --noinput -v 1` (about 11 min, in the background; never two runs at once).
- Deploy: the script in memory `deploy-is-manual` (it archives main, so commit first). Then open https://dento-jet.vercel.app in Brave.

## Next step
Saged (2026-11-28, "khls kolo") wants BOTH: B first, then A. Start B: look at the code, then explain B's plan in Egyptian Arabic (Arabic script) in a few lines and wait for his OK before building (memory `explain-before-design-work`). B = a list of patients who stopped midway through treatment (planned procedures not done, no upcoming booking), each with a wa.me reminder button. A = send the treatment plan to the patient on WhatsApp (never prices to the patient unless he says so; tooth names, not numbers, per memory). Each gets its own session.

## Open questions
- Polish left from the panel (not blocking):
  - inline "picked twice" hint before submit;
  - a ✕ aria-label per row with the procedure's name;
  - the extras selects not filtered by the doctor's data-off;
  - the error field should be more.N.qty;
  - undo-no-show silently returns False when it can't restore;
  - no check that the doctor works in each extra's section;
  - the main line is still matched with ORDER BY id LIMIT 1 (older issue).
- Walk-in points still waiting for his OK: the money line without a doctor; the price next to the service; the amount field empty.
- Deferred:
  - the deposit stays 0 after an off/on cycle;
  - require_done's messages;
  - the dead set_consult_only check;
  - a fixed deposit bigger than the fee overpays the bill.
- Reminders pending: before/after photos (`remind-before-after`), the Patients page money rework (`remind-patients-page-finances`), inventory (`remind-inventory-system`), phone nav (`remind-mobile-prototype`).
