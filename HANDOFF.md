# HANDOFF

## Project
Dento / Hamada multi-clinic platform v2: Django 6.1 + PostgreSQL 18 (sharded, raw SQL via core.sql, RLS), plain JS front end, Arabic RTL first.

## State now
- Live on dento-jet (2026-11-27, commit ee51785, not pushed to GitHub): the doctor's ✕ on the booked line in the visit screen takes it off the bill, and "رجّعها" brings it back. Full panel + chief judge approved; full suite 897 OK.
- Saged's complaints on the live visit screen (2026-11-27). These are NOT from ee51785, which only touched the booked line. Check each on the live site first:
  1. Prescription dialog: a chosen medicine/ready prescription has no ✕ to remove it (`visit.html:247` `data-rx-chosen`, room.js).
  2. Prescription pick lists (`combo-list` `#rx-ready-list`, `#rx-med-list`) don't scroll; can't reach lower items.
  3. Sessions (next visits / plan): a picked session can't be removed; after removing, the session numbers must shift down.
  5. After saving, the visit screen's prescription list shows "روشتة 45 / روشتة 49" (`visit.html:197`). Saged wants the medicines themselves listed (a ready prescription expands to its medicines), and the WhatsApp visit summary must send those medicine names, never "روشتة 49".
  4. Wording: both "متابعة" and "استكمال العلاج" appear (po line ~3322). Saged wants only "متابعة".
- Walk-in dialog (`_dialog_walkin.html`, `walkin.js`, `credit.js`): the doctor list shows only doctors with sessions today (`{% if g.sessions %}`). On a Friday only "طبيب المركز" shows, so `quote()` returns early (`walkin.js:201`): no price and no "عليه من قبل" money line.

## Decisions
- Changing the booked line is doctor-only (needs procedures.record). The desk sees the result as credit and is told "ارجع للدكتور".
- "Back to waiting" is refused while the booked line is off. Saged didn't ask for this; offer to remove it if he objects.

## Key paths
- Booked line: `v2/billing/services.py` (`remove_service`, `give_back`, `refund`), `v2/scheduling/services.py` (change_status finish, `undo`), `v2/clinical/services.py` (`require_done`), `v2/billing/test_change_service.py`
- Quote: `v2/scheduling/selectors.py:393` (`quote`, needs a doctor)
- Arabic: `v2/locale/ar/LC_MESSAGES/django.po` (CRLF), then `manage.py compile_translations`
- Tests: `cd v2; export PATH=/c/work/pgsql/bin:$PATH PSYCOPG_IMPL=python; .venv/Scripts/python.exe manage.py test --noinput --failfast -v 1` (~10 min, run in background)
- Deploy: the deploy script named in memory `deploy-is-manual`; then open https://dento-jet.vercel.app in Brave.

## Next step
0. FIRST, Saged's redesign of the booked line (2026-11-27, money → full panel), once he confirms the plan:
   - Remove the ✕ / "رجّعها" on the booked line (visit.html booked `<li>`, room.js `[data-booked]` block, `remove_service` route).
   - Automatic instead: the doctor records a procedure other than the booked one → the booked line drops off the bill. All procedures removed → it comes back. A booked consultation keeps the existing `consultation_free_with_procedure` switch.
   - Top of the visit screen next to the name: "داخل على: <booked service>".
   - The "متابع" pill (`visit.html:14`, msgid "Returning") means "came before, not new": Saged finds it unclear. Reword or drop it, as he decides.
   - Patient file: show what the doctor did, with no "اتغيّر من X لـ Y" sentence.
1. Then fix Saged's 4 visit-screen complaints above (check each live first, explain in plain Egyptian Arabic, then fix). Then do the walk-in points once he says OK (asked, no answer yet):
1. The money line ("عليه من قبل 240 + الكشف 300 = خدي 540") shows as soon as a patient is picked, even with no doctor.
2. The service price shows next to the service when picked.
3. The amount field stays empty; the secretary types it (today it autofills).
4. The walk-in doctor list shows all doctors, even off their hours.

## Open questions
- Redesign: keep the owner's alert when money is owed back after a change? unknown
- Walk-in points 1-4: waiting for Saged's OK.
- Visit-summary WhatsApp button (approved, not built): remove the "ابعت الخطة واتساب" icon; add "ابعت ملخص الزيارة للمريض" at the end of the visit screen → wa.me with what was done today, the prescription and the plan, names only.
- Chief judge follow-ups: store the booked name at removal; block removing the last procedure after the finish while the line is off; use pick() for names; add a test for give_back on a bill whose deposit was fully refunded.
- Small deferred items: "خليها 0"; over sentence shown twice; a credit-only booking opening the cash shift.
- Fixed deposit = the smaller of the fixed amount and the fee? unknown
