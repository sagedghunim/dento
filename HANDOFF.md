# HANDOFF

## Project
Dento / Hamada multi-clinic platform v2: Django 6.1 + PostgreSQL 18 (sharded, raw SQL via core.sql, RLS), plain JS front end, Arabic RTL first.

## State now
- Live on dento-jet: commit b7bc41f (several procedures per booking, walk-in doctor box, no-show refund).
- IN PROGRESS, uncommitted, NOT tested, NOT deployed (Saged tried walk-in on dento-jet 2026-11-28 and rejected it):
  1. Services as a tick list (memory `booking-procedures-checklist`):
     - every service in sight with a tick (صح), grouped, in a box that scrolls;
     - tick many; NO count and NO tooth at booking ("بلاش أعداد خالص… سيبها للدكتور هو يبقى يحددها بكره");
     - the first ticked consultation (else the first tick) is the main service, the rest go in `more` with qty 1.
     - Done in code:
       - new `web/templates/web/_service_ticks.html`;
       - `dialogs.js` `wireTicks` (replaces wireMore; showCount/countOf/COUNT_MAX removed);
       - `book.js` and `walkin.js` use it;
       - the old service chips/selects are kept hidden (they still drive quote/defaults);
       - `_more_procedures.html` and `_qty_field.html` deleted (git rm);
       - CSS `.tick-list/.tick/.tick-head` replace `.more-*`;
       - `scheduling/test_booking_count.py` now asserts no qty box and 2 `data-ticks`.
  2. Walk-in exactly like New booking ("عايزها زي بتاعت البوكينج بالظبط… مفيش مواعيد فيه بالدور بس"):
     - Done in code:
       - the doctor is now radio chips from config.doctors (`data-doctors`, `data-working` = today's working ids);
       - a doctor not working today shows the notice "{name} مش شغال النهارده." with a button "احجز يوم تاني" that closes walk-in and clicks [data-open-book];
       - nobody working shows the server's message;
       - submit is blocked while the notice shows.
     - Saged's rule: never list a non-working doctor as bookable; if the day is full/off say "دكتور فلان مكتمل" and book another day.
  3. The doctor box always shows in New booking and Walk-in, even when a doctor is picked at the top of Today ("عايز يبقى فيه اختيار دكتور وقت الحجز"): it prefills that doctor and stays changeable.
     - book.js: `doctorBox.hidden = false`. walkin.js: no longer hides it.
  - Strings: `not_working` added and `more_twice` removed in `_strings.html`. .po has "Services"/"Book another day"/"{name} doesn't work today."; .mo compiled with polib (no msgfmt on this laptop).
- BLOCKER for the local check: 127.0.0.1:8002 Today returns 500, "column a.extras" missing. `manage.py migrate` says nothing to apply, so a shard's migration is probably not applied locally (sharded DBs). Find how shards migrate (deploy script in memory `deploy-is-manual`), migrate them locally, then rerun the check.
- Browser check script (Playwright + Brave, logs in via the scratchpad login helper, never print the password file): scratchpad `walk2.py`. It opens both dialogs, ticks 2 procedures and prints ticks/doctor chips/fee.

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
- Fix the local shard migration.
- Run `walk2.py` (scratchpad) on both dialogs at 1280px. Check:
  - ticks with the consultation ticked by default;
  - 2 procedures give a fee line with the sum;
  - the doctor chips;
  - the not-working notice and its "احجز يوم تاني" button.
- Then run the full suite in the background, commit, deploy, and open dento-jet in Brave.
- Tell Saged in Arabic script, briefly; he is impatient about time.
- After that: B then A (memory `remind-feature-shortlist`, he said do both).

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
