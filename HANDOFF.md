# HANDOFF

## Project
- Dento (Hamada platform v2): a multi-clinic dental app. Django 6.1 on PostgreSQL 18 (sharded: default, shard_1, shard_2) with a plain JS front end.
- Live at dento-jet.vercel.app (Neon). The laptop copy runs at 127.0.0.1:8002.

## State now
- Live, commit 61b7727:
  - Two owner switches: doctors see prices, and doctors can book. A doctor who may book gets the desk's Book dialog, with only themselves as the doctor. The old "اعمل خطة" form is gone.
  - The just-out card shows for every doctor.
  - An installment payment takes any amount up to what is left.
  - Booking a follow-up session picks the planned procedure (Root canal), not Consultation.
  - "This visit" lists only real treatments (never a consultation, x-ray or cleaning).
  - "Later" works on rows with more than 12 sessions.
  - The visit screen's finish button shows "جاري إنهاء الكشف…" and any error appears above it.
- Not yet checked by Saged on the live site: the follow-up booking and "Later".
- Owed: the panel review (three seniors, judge and chief judge) of the permission and settings changes.

## Decisions
- Doctor switches live in the clinic settings (DOCTOR_SWITCHES) and are applied by `effective_codes(..., clinic_settings)`.
- `team.codes_of(member, clinic_settings)`, because another place's member sits on another shard.
- Plan items map to a booking service through `clinics_service.procedure_id`. Rows carry `data-service`; book.js uses `planService()` and `planCourse()`.

## Key paths
- Tests: `cd v2; export PATH=/c/work/pgsql/bin:$PATH PSYCOPG_IMPL=python; .venv/Scripts/python.exe manage.py test --noinput -v 1`
  - The full run takes ~14 min. Never run two test runs at once.
- Deploy: `deploy5.sh` in an old session's scratchpad. It archives main (commit first), migrates Neon, then runs `vercel --prod`.
- Keep each file's line endings as in HEAD. CRLF files: scheduling/models.py, _dialog_walkin.html, clinics/team.py.

## Next step
- Build "plans as chains", after Saged's OK on the corrected design below (explain first). Memory: patient-file-treatment-chains.md and this-visit-box-confusing.md.
  - **Key correction (Saged, angry):** a chain is one PLAN of DIFFERENT procedures, e.g. root canal → post and core → crown. It is not one procedure repeated.
  - Patient file:
    - Visits stay in date order.
    - Each visit shows its own procedure, plus a coloured plan tag "خطة ضرس 6 · 2 من 3".
    - Tapping the tag filters to that plan.
    - A line at the top lists the open plans.
    - The plan's name is made from its tooth or first procedure; the doctor can edit it.
  - Booking and walk-in:
    - With no plan, NOTHING about "continuation" shows.
    - With a plan, show "الخطة: خطة ضرس 6 · الجلسة 2 من 3 (وتد)", choosable when there are several.
    - Never break the pick lists (scroll and type-to-filter).
  - His words: "لو مفيش بلان اصلا… ما يظهرش تاني دي تكملة للسيشن… لو كانت بلان… تظهر ان دي بلان فلان… ودي تكملة لايه… مش… تبوظ لي… السلايدر والفلتر".

## Open questions (in Saged's order)
1. **Finish button hang** ("زرار done with the visit دايما بيعلق… عند حمادة او احمد سامي… حتى السكرتارية"; the visit screen; "مفيش أي رد"). Not reproduced. Ask him for a screenshot of the message that now shows above the button. Memory: finish-button-never-silent.md.
2. **Follow-ups section redesign** (Prescriptions → "المتابعات بعد كل إجراء" → the "زوّد متابعات" dialog). Memory: ready-followups-dialog.md.
   - Remove:
     - the "سعر الكشف في الجلسة دي" chips (من غير كشف / سعر الإعادة / كشف كامل);
     - the empty "الجلسة" box;
     - "بعد أنهي إجراء".
   - New flow:
     - pick the procedure (pick list with filter);
     - a "أول إجراء" row: after how many days, plus a pick list for that session's procedure;
     - "زوّد جلسة كمان" adds rows; each row's days count from the previous session, not from today;
     - moving one date shifts the rest.
   - Default data: every existing procedure gets a ready follow-up plan. Show him the list of defaults first.
   - This must fit the chained-plan design above.
3. **B:** patients who stopped midway, with a wa.me reminder button. **Then A:** send the treatment plan on WhatsApp. Explain each first; he said "khls kolo".
4. **Patients page finances:** payments, what the patient owes, refunds. He says the page has many problems. Review the page, list the problems, then explain.
5. **Phone navigation:** he can't reach Inventory on the phone (no menu or slider). Later he wants a phone preview he can try from the chat.
6. **Inventory and suppliers:** remind him.
7. **Before/after photos** in the patient file: remind him.
8. **Alerts questions** (ask in plain words, never the word "مسودة"):
   - Should "voided an expense" move to its own group "المصاريف"?
   - Should an empty unsent supplier order delete itself?
9. **Booking polish:**
   - an inline "picked twice" hint;
   - an aria-label on each row's ✕.
10. **Desk money:** a no-show who prepaid the whole next fee. Should the part over the deposit go back as "مردود"? To confirm.
