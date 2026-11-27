# HANDOFF

## Project
Dento / Hamada multi-clinic platform v2: Django 6.1 + PostgreSQL 18 (sharded, raw SQL via core.sql, RLS), plain JS front end, Arabic RTL first.

## State now
- Live on dento-jet (2026-11-27, commit 4ac6601, not pushed to GitHub). Full suite 896 OK (one old test updated to the new rule).
  - Booked line: no ✕. Doctor records something else → it leaves the bill by itself (`billing.swap_rule`); back when that record goes; booked one recorded later → back at 0 (charged once). A record after the finish still alerts the owner.
  - "داخل على: <service>" pill next to the patient name. Only "عميل جديد" for a new patient (the "متابع" pill is gone).
  - Patient file: what the doctor did (no "اتغيّر من"). Owner alert: from→to + amount owed back; desk refunds via "مردود".
- Saged's open visit-screen complaints (not done yet):
  1. Prescription dialog: a chosen medicine/ready prescription has no ✕ (`visit.html` `data-rx-chosen`, room.js).
  2. Prescription pick lists (`#rx-ready-list`, `#rx-med-list`) don't scroll.
  3. Sessions: a picked session can't be removed; the numbers must shift down after a removal.
  4. Wording: only "متابعة", never "استكمال العلاج" (po ~3322).
  5. The visit-screen prescription list shows "روشتة 45". It should list the medicines, and the WhatsApp summary must send medicine names.
- Walk-in: only doctors with sessions today are listed; on Friday only "طبيب المركز", so `quote()` returns early (`walkin.js:201`).

## Decisions
- The booked line changes automatically from what the doctor records. A booked consultation keeps `consultation_free_with_procedure`.
- "Back to waiting" is allowed again while the line is off.
- A fixed discount bigger than what is left: the line silently stays (the desk lowers the discount).

## Key paths
- `v2/billing/services.py` (`swap_rule`, `_set_removed`, `tell_service_over`), `v2/clinical/services.py` (record/remove_procedure), `v2/billing/test_change_service.py`
- Arabic: `v2/locale/ar/LC_MESSAGES/django.po` (CRLF), then `manage.py compile_translations`
- Tests: `cd v2; export PATH=/c/work/pgsql/bin:$PATH PSYCOPG_IMPL=python; .venv/Scripts/python.exe manage.py test --noinput -v 1` (~8 min, background, never two at once)
- Deploy: the script in memory `deploy-is-manual` (archives main, so commit first); then open https://dento-jet.vercel.app in Brave.

## Next step
Fix Saged's 5 visit-screen complaints above (check each live, explain in plain Egyptian Arabic, then fix).

## Open questions
- Walk-in points, waiting for Saged's OK:
  1. Money line without a doctor.
  2. Price next to the service.
  3. Amount field empty.
  4. All doctors listed.
- Visit-summary WhatsApp button (approved, not built).
- Deferred:
  - The deposit stays 0 after an off/on cycle.
  - require_done's messages still say "bring it back".
  - The set_consult_only service_removed check is dead code.
