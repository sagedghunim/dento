# HANDOFF

## Project
Dento / Hamada multi-clinic platform v2: Django 6.1 + PostgreSQL 18 (sharded, raw SQL via core.sql, RLS), plain JS front end, Arabic RTL first.

## State now
- Live on dento-jet (2026-11-27, commit 7f41652, not pushed to GitHub). Full suite 898 OK.
- Done this session, verified in Brave at 1280px and 390px:
  - Every pick list scrolls and stays open while scrolling: procedures, plan, ready prescription, medicines, consumption. The fix was `mousedown` preventDefault on the list in `picker()` (room.js).
  - The chosen ready prescription shows its ✕ (the list closes after the pick).
  - A plan session can be removed (✕ on each row). The rows renumber and the count chip updates.
  - Plan wording: only "متابعة"; "استكمال العلاج" is gone.
  - The visit-screen prescription list shows the medicine names joined with " · ".
  - New button "ابعت ملخص الزيارة واتساب" (`/visits/<id>/whatsapp`, the doctor's own visit only). The message has what was done today, the medicines with their doses, and the coming sessions, with no prices.
  - Consumption card: name + unit only, never "فاضل N".
  - Teeth by name (`v2/web/tooth_names.py`):
    - Notes from the dental chart use the medical name + number, e.g. "الطاحن الأول السفلي الأيسر (36): …". The map is passed in the chart config as `tooth_names`.
    - Patient messages (WhatsApp summary and WhatsApp plan) use everyday words with no number, e.g. "الضرس الأول تحت شمال" or "الضرس الصغير الأول فوق يمين".
- Walk-in:
  - Only doctors with sessions today are listed.
  - On Friday only "طبيب المركز" shows, so `quote()` returns early (`walkin.js:201`).

## Decisions
- Booked line: it changes automatically from what the doctor records; no ✕.
- Tooth names:
  - Notes use medical terms + the Western-digit number.
  - The patient gets everyday Egyptian words, no number.
  - Milk teeth add "اللبني".
- The visit summary is sent from the doctor's screen. The desk and the owner can't open it (403/404). Each send is logged as an EXPORT access.

## Key paths
- `v2/web/visit_pages.py` (`summary_text`, `whatsapp_summary`)
- `v2/web/followup_pages.py` (`session_lines`)
- `v2/web/tooth_names.py`
- `v2/web/teeth.py` (`chart_context`)
- `v2/web/static/js/room.js`, `teeth.js`, `use.js`
- Arabic strings: `v2/locale/ar/LC_MESSAGES/django.po` (CRLF line endings), then run `manage.py compile_translations`. `web.tests.CatalogueTests` fails on any missing or unused string.
- Tests: `cd v2; export PATH=/c/work/pgsql/bin:$PATH PSYCOPG_IMPL=python; .venv/Scripts/python.exe manage.py test --noinput -v 1` (about 8 min; run it in the background, never two at once).
- Local server: 127.0.0.1:8002 runs with `--noreload`, so restart it after Python changes.
- Deploy: the script in memory `deploy-is-manual` (it archives main, so commit first). Then open https://dento-jet.vercel.app in Brave.

- Visit screen: the "ابعت الخطة واتساب" button is gone (commit after e9c25b3, live). The summary button already sends the plan. The follow-ups page keeps its own plan button.

## Next step
Desk money at checkout (memory `desk-collect-owed-plus-deposit`, full example there).
- Saged's example: the patient paid 300, the doctor did work for 1500, so he owes 1200.
- When he comes out of the room, the desk is told "خدي منه 1200".
- When Sara books his next session, she sees he owes 1200. She is told to collect the deposit (by the owner's deposit rule; 100 is just an example) plus the 1200.
- There is a box for what actually went into the drawer.
- First check what already exists: the owed balance, the booking deposit rule, the drawer. Then explain the plan to Saged in Egyptian Arabic A partial payment is already settled: the desk ticks ✓ on the deposit, writes everything that went into the drawer in one box, the deposit is taken first and the rest comes off the old balance (500 = 100 deposit + 400 → he still owes 800). It is a money change, so it goes to the full panel review.
- After that, remind Saged of `remind-feature-shortlist`.

## Open questions
- Walk-in points, waiting for Saged's OK:
  1. Money line without a doctor.
  2. Price next to the service.
  3. Amount field empty.
  4. All doctors listed.
- Deferred:
  - The deposit stays 0 after an off/on cycle.
  - require_done's messages still say "bring it back".
  - The set_consult_only service_removed check is dead code.
