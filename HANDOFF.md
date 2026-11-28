# HANDOFF

## Project
- Dento (Hamada platform v2): a multi-clinic dental app. Django 6.1 on PostgreSQL 18 (sharded: default, shard_1, shard_2) with a plain JS front end.
- Live at dento-jet.vercel.app (Neon). The laptop copy runs at 127.0.0.1:8002.

## State now
- Live (commit 61b7727), unchanged this session.
- **Plans as chains: built and committed locally. NOT deployed, NOT reviewed, NOT seen by Saged.**
  - Data:
    - `followups.add` now joins the visit's own plan (`chains.plan_for_visit`). That is the plan this visit started or is a session of, for the same tooth.
    - Otherwise it opens a new plan. It no longer adds to the patient's latest plan.
    - Migration `clinical/0011_split_plans_into_chains` (data only) splits old plans into chains. Chart items with no visit stay in the plan they were in.
  - Logic in `clinical/chains.py`:
    - A plan's sessions are the visit that started it, then its items.
    - The name is the title, else "خطة <tooth medical name>", else "خطة <first service>".
    - A plan is open while a session is not done. It is done at 3 of 3, unless the doctor added sessions in the last session (they join the same plan).
  - Patient file:
    - Each visit gets a coloured tag "خطة … · 2 من 3"; a done plan's tag is faded.
    - A line at the top lists the open plans.
    - Tapping a tag shows only that plan's visits (visits with no plan hide). A bar then shows "كل الزيارات", plus "غيّر الاسم" for anyone with procedures.record.
    - Renaming uses `POST /api/v1/plans/<id>/name`; an empty name goes back to the made-up one.
  - Book and Walk-in:
    - The old "This visit / Continues" box is gone. In its place: "الخطة" select (`plan_item`), filled from `GET /api/v1/patients/<id>/open-plans`.
    - With no open plan, nothing shows.
    - With open plans, the soonest is picked first. There is a "مش تبع خطة" option, and the service follows the session's procedure.
    - The booking sends `follow_up_id` (walk-in now accepts it too). Booking from the follow-ups list keeps its own plan bar; the select is hidden there.
  - Backend `continues_id` / `/courses` are kept but no longer used by the UI.
  - New tests: `clinical/test_chains.py` (9 pass). Full suite: 934 tests, 4 failed (route lists, unused strings, a seed test that failed on Saturdays). All 4 fixed and re-run green (commit eed9d40).
  - Known edge: the seed overview test still fails on a Saturday that is the 1st of the month (test-only).
- Owed: the panel review (three seniors, judge, chief judge) of the earlier permission and settings changes, plus this plans change (it moves data).

## Decisions
- No schema change: the existing Plan/PlanItem rows carry chains. Plan.title is the editable name.
- The pick-list widgets were not touched (Saged: never break scroll or filter).
- The chart's "add to plan" still adds to the newest open plan of the section. That could be a chain plan: needs a decision later.
- Strings were added with polib (no msgfmt on this machine); the .mo was compiled with `polib.save_as_mofile`.

## Key paths
- `clinical/chains.py`, `clinical/migrations/0011_split_plans_into_chains.py`, `clinical/test_chains.py`
- `web/static/js/dialogs.js` (`loadPlans`, `planItemOf`, `planItemService`), `book.js`, `walkin.js`, `patients.js` (filter and rename at the end)
- `web/templates/web/_visit_rows.html`, `patient.html`, `_dialog_book.html`, `_dialog_walkin.html`; CSS `.plan-tag` at the end of `app.css`
- Tests: `cd v2; export PATH=/c/work/pgsql/bin:$PATH PSYCOPG_IMPL=python; .venv/Scripts/python.exe manage.py test --noinput -v 1` (~14 min; never two runs at once)
- Deploy: `deploy5.sh` in an old session's scratchpad. It archives main (commit first), migrates Neon, then runs `vercel --prod`.
- Keep each file's line endings as in HEAD (CRLF: scheduling/models.py, _dialog_walkin.html, clinics/team.py, patients.js and others). Edit through Python with `newline=''`.

## Next step
- Panel review of the plans change: the three seniors, the judge, then the chief judge. Give a short brief and `git show HEAD`. Fix what they find, check the screens on 127.0.0.1:8002 at 390px and 1280px (one screenshot each), deploy, then ask Saged to try it on dento-jet.

## Open questions (in Saged's order)
1. **Chronic diseases + medicines** (new, 2026-11-28; memory chronic-diseases-and-medicines.md). His words: "في الكشف… حتة… الامراض المزمنة… عايز اقسمها بالنص واكتب المرض وفي النص التاني اكتب الدواء اللي هو بياخده المريض… الكلام ده يبقى في البيشنت".
   - **APPROVED 2026-11-28.** In the visit screen, each row has the disease on one side and the medicine the patient takes on the other, plus "زوّد مرض".
   - **NO pick list at all** ("مش عايز يبقى فيه قايمة اصلا… الدكتور هو اللي يكتب"): plain boxes the doctor types into. An exception to pick-lists-everywhere.
   - **Allergies stay one box** as today.
   - Saved on the patient. On every later visit (2nd, 3rd, 4th, 5th…), all three (allergies, disease, medicine) fill themselves in from the patient's record, and the doctor edits them if needed.
   - Today these are plain text fields `allergies` and `chronic_conditions` (1000 chars). Rows need a new structure (e.g. a JSON list on the patient), and old `chronic_conditions` text must carry over.
   - Build in its own session, after the plans review and deploy (or before, if Saged prefers).
2. **Finish button hang** ("زرار done with the visit دايما بيعلق… عند حمادة او احمد سامي… حتى السكرتارية"; "مفيش أي رد"). Not reproduced. Ask him for a screenshot of the message that now shows above the button.
3. **Follow-ups section redesign** (memory ready-followups-dialog.md).
   - Remove the "سعر الكشف في الجلسة دي" chips, the empty "الجلسة" box, and "بعد أنهي إجراء".
   - New flow: pick the procedure (filterable list), then an "أول إجراء" row (after N days + that session's procedure).
   - "زوّد جلسة كمان" adds rows; each row's days count from the previous session; moving one date shifts the rest.
   - Every procedure gets a ready default plan: show him the list first. It must fit the chains.
4. **B:** patients who stopped midway, with a wa.me button. **Then A:** send the treatment plan on WhatsApp. Explain each first.
5. **Patients page finances:** payments, owed, refunds ("many problems"). Review the page, list the problems, explain.
6. **Phone navigation:** Inventory can't be reached on the phone. Later he wants a phone preview from the chat.
7. **Inventory and suppliers:** remind him.
8. **Before/after photos:** remind him.
9. **Alerts questions** (plain words, never "مسودة"): should "voided an expense" go to its own group "المصاريف"? Should an empty unsent supplier order delete itself?
10. **Booking polish:** an inline "picked twice" hint, and an aria-label on each row's ✕.
11. **Desk money:** a no-show who prepaid the whole next fee. Does the part over the deposit go back as "مردود"? To confirm.
