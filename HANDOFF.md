# HANDOFF

## Project
- Dento (Hamada platform v2): a multi-clinic dental app. Django 6.1 on PostgreSQL 18 (sharded: default, shard_1, shard_2) with a plain JS front end. Live at dento-jet.vercel.app (Neon). The laptop copy runs at 127.0.0.1:8002.

## State now
- Live (commit d052de8, deployed 2026-11-28):
  - Two owner switches in HAMADA's alerts and permissions: doctors see prices, and doctors can book.
  - A doctor who is allowed to book gets the desk's Book dialog, with only themselves as the doctor. The old "اعمل خطة" plan form is removed.
  - The just-out card shows for every doctor.
  - An installment payment takes any amount up to what is left. Migration billing 0013 fixes the back-dated demo plans.
  - Visit screen: the button shows "جاري إنهاء الكشف…" while it works. Any error is shown above the button.
- All affected test modules pass. The full suite was last run before the final test fixes: 919 tests, all 6 failures since fixed.
- Not done: the panel review (three seniors, judge and chief judge) of the permission and data-model changes in this batch.
- The "Done with the visit" hang: not reproduced (laptop finish 0.5 s, live API ~200 ms). Waiting for Saged's screenshot of the message that now appears.

## Decisions
- Doctor switches live in the clinic settings (DOCTOR_SWITCHES). `effective_codes(..., clinic_settings)` applies them. Reason: the owner controls rules by on/off switches.
- `team.codes_of(member, clinic_settings)` takes the settings explicitly, because the Clinic row of another place's member sits on another shard.
- A doctor books only for themselves: `clinic_config` filters the doctors list with `own_doctor(ctx)`.

## Key paths
- Tests: `cd v2; export PATH=/c/work/pgsql/bin:$PATH PSYCOPG_IMPL=python; .venv/Scripts/python.exe manage.py test --noinput -v 1`
  - The full run takes ~14 min.
  - Never run two test runs at once: they share the test databases.
- Deploy: `deploy5.sh` in an old session's scratchpad. It archives main (commit first), runs migrate_all on Neon, then `vercel --prod`.
- Files touched in this batch:
  - Settings and permissions: `v2/clinics/settings.py`, `v2/clinics/permissions.py`, `v2/clinics/team.py`, `v2/core/api.py`.
  - Alerts: `v2/web/alerts.py`, `v2/web/static/js/alerts.js`.
  - Pages: `v2/web/pages.py`.
  - Visit screen: `v2/web/static/js/room.js`, `v2/web/templates/web/visit.html`.
  - Booking pick lists: `v2/web/static/js/picks.js`, `v2/web/templates/web/_service_picks.html`.
- Keep each file's line endings as in HEAD. CRLF files: scheduling/models.py, _dialog_walkin.html, team.py.

## Next step
- Live since commit 61b7727 (not yet checked in a browser, ask Saged):
  - booking from a follow-up picks the planned procedure, not Consultation;
  - "This visit" lists only real treatments;
  - "Later" takes rows with more than 12 sessions (it used to fail with "item_ids must list 1 to 12 ids").
- Next: ask Saged whether the booking now shows Root canal and whether "Later" works. Then do the open questions below.
- The older notes, kept for context:
- Saged's screenshot (SARA, New booking opened from a follow-up "Session 1 of 2: Root canal treatment, two canals"):
  - The "This visit" box defaulted to "Continues: Consultation, started 2026-11-24 (this is visit 3)".
  - It lists many near-identical "Continues: Consultation/Cleaning…" lines.
  - The Service chip defaulted to Consultation.
- His words: "eh da 3lshan msh fahm" and "واحد مثلا كتبتله روت كانال… المفروض دي الكشف الجاي… لما يتفتح بقى الكشف مكتوب كونسلتيشن، هو اصلا مفيش كونسلتيشن اصلا. كاتب روت".
- Proposed fix (get his OK first):
  - A booking from a follow-up picks the planned procedure (Root canal) as the service and the treatment, never Consultation.
  - Consultations and cleanings never count as an open treatment.
  - The "This visit" box shows only when there is a real open treatment: one line per treatment, in plain Arabic.
- Memory: this-visit-box-confusing.md.

## Open questions
- Finish-button root cause: waiting for Saged's screenshot of the message above the button (memory finish-button-never-silent.md).
- Follow-ups recipes redesign plus a default plan for every procedure. Show him the defaults list first (memory ready-followups-dialog.md).
  - Remove: the fee chips, the empty "الجلسة" box, and "بعد أنهي إجراء".
  - New flow: pick the procedure, then a "أول إجراء" row (days plus a pick list), then "زوّد جلسة كمان" rows.
  - Rows are chained: each row's days count from the previous session.
- B (stopped midway plus a wa.me reminder), then A (plan on WhatsApp).
- Reminders: before/after photos, Patients page finances, the inventory system, phone navigation to Inventory.
- The panel review owed for the switches and permissions batch.

## Waiting for Saged's OK (2026-11-28, full details in memory)
- Patient file (memory patient-file-treatment-chains.md):
  - Visits stay in date order.
  - Each treatment visit gets a coloured tag: "روت كانال · ضرس 6 · 2 من 3".
  - Tapping a tag filters to that treatment.
  - A line at the top lists the open treatments.
- Booking and walk-in (memory this-visit-box-confusing.md):
  - With no plan, nothing about "continuation" shows.
  - With a plan, show "خطة روت كانال ضرس 6 · الجلسة 2 من 3", choosable.
  - Never break the pick lists (scroll and filter).
