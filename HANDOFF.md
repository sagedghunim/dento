# HANDOFF

## Project
- Dento (Hamada platform v2): multi-clinic dental app. Django 6.1 on PostgreSQL 18 (sharded: default, shard_1, shard_2), plain JS front end.
- Live at dento-jet.vercel.app (Neon). Laptop copy at 127.0.0.1:8002.

## State now
- **Live: commit 69b495b (2026-11-28).** Plans as chains are deployed and the panel review is done (three seniors, judge, chief judge; all must-fixes applied).
  - Migration 0011 ran on Neon: shard_1 went from 19 to 25 plans (6 mixed plans split). Other databases had no plans.
  - Full suite: 938 tests. The only failure was a replay-test snapshot with no plan titles (already failing before this session); fixed and green.
  - NOT seen by Saged yet. Screens not screenshotted this session (no browser tool).
- Later items from the review, not done:
  - Lock the appointment row in followups.add, so two adds at the same moment can't make two plans.
  - Plan tags: 44px tap target, pressed-colour contrast, a "done" mark that is more than fading.
  - Rename: Cancel and Escape; keep the filter after reload.
  - walkin.js else-if chain (around line 254) is fragile.
  - Chains split off by 0011 lost the old plan's title.
  - A visit in two plans shows only one tag.

## Decisions
- The chart's "add to plan" goes only to an open chart plan (no visit behind it), never into a treatment chain. Chain counts skip visit-less items.
- Booking and walk-in never preselect a plan; the desk chooses (Saged: "وهي تختار"). The default is "مش تبع خطة".
- Open plans read the newest 60 plans, whole.
- RLS: any data migration must run per clinic with `set_clinic_setting` (pattern in clinical/0006 and 0011). The prod role `hamada` does not bypass RLS.
- Finish-button hang: CLOSED by Saged ("شيله، خلاص انا ده تمام عندي").

## Key paths
- `clinical/chains.py`, `clinical/migrations/0011_split_plans_into_chains.py`, `clinical/test_chains.py`, `web/teeth.py` (chart_context open_plan), `web/static/js/dialogs.js` (loadPlans)
- Tests: `cd v2; export PATH=/c/work/pgsql/bin:$PATH PSYCOPG_IMPL=python; .venv/Scripts/python.exe manage.py test --noinput -v 1` (~13 min; never two runs at once)
- Deploy: `deploy5.sh` in an old session's scratchpad (`.../6410da52230ccd69/bfcb25bc-.../scratchpad/`). It archives main (commit first), runs migrate_all on Neon, then `vercel --prod`. Open the site in Brave after.
- Plan counter check on Neon (RLS hides plain counts): `plancount.sh` in this session's scratchpad reads pg_stat_user_tables.
- Line endings: keep each file as in HEAD. CRLF: chains.py, services.py, selectors.py, test_chains.py, dialogs.js, patients.js, _dialog_walkin.html and others. LF: 0011, teeth.py, app.css, patient.html. Some files mix both (services.py rename_plan is LF). Edit through Python with `newline=''` and check `git diff --stat`.

## Next step
- **Saged's order (2026-11-28): 1. Patients page finances.** Review the Patients page money (payments, owed, refunds, installments; he said it has "many problems"). List the problems in plain Egyptian Arabic, explain the fixes, wait for his OK, then build. Memory: remind-patients-page-finances.md, installments-keep-history.md.
- Also tell him in one line that plans are live on dento-jet and ask him to try them.

## Open questions (Saged's order)
1. **Patients page finances:** see Next step.
2. **Desk money, a no-show who prepaid the whole next fee:** does the part over the deposit go back as "مردود"? Confirm with him. (On 2026-11-27 he said for a no-show that prepaid more than the deposit: "ترجعلو مردود"; it's built for that case. Check whether the full-fee case is already covered before asking.)
3. **Chronic diseases + medicines** (APPROVED 2026-11-28; memory chronic-diseases-and-medicines.md). His words: "في الكشف… الامراض المزمنة… عايز اقسمها بالنص واكتب المرض وفي النص التاني اكتب الدواء اللي هو بياخده المريض… الكلام ده يبقى في البيشنت".
   - Visit screen: each row is disease | medicine the patient takes, plus "زوّد مرض".
   - **No pick list at all** ("مش عايز يبقى فيه قايمة اصلا… الدكتور هو اللي يكتب"): plain boxes. An exception to pick-lists-everywhere.
   - Allergies stay one box.
   - Saved on the patient; on every later visit (2nd, 3rd, 4th, 5th…) allergies, disease and medicine fill themselves in, and the doctor edits if needed.
   - Today: text fields `allergies` and `chronic_conditions` (1000 chars). Rows need a new structure (e.g. a JSON list on the patient); old `chronic_conditions` text must carry over. Data model change → full panel.
4. **Follow-ups section redesign** (memory ready-followups-dialog.md):
   - Remove the "سعر الكشف في الجلسة دي" chips, the empty "الجلسة" box, and "بعد أنهي إجراء".
   - New flow: pick the procedure (filterable list), then an "أول إجراء" row (after N days + that session's procedure).
   - "زوّد جلسة كمان" adds rows; each row's days count from the previous session; moving one date shifts the rest.
   - Every procedure gets a ready default plan: show him the list first. It must fit the chains.
5. Later, not in his current order (remind when these are done):
   - **B:** patients who stopped midway, with a wa.me button. **Then A:** send the treatment plan on WhatsApp. Explain each first.
   - **Phone navigation:** Inventory can't be reached on the phone. Later he wants a phone preview from the chat.
   - **Inventory and suppliers:** remind him.
   - **Before/after photos:** remind him.
   - **Alerts questions** (plain words, never "مسودة"): should "voided an expense" go to its own group "المصاريف"? Should an empty unsent supplier order delete itself?
   - **Booking polish:** an inline "picked twice" hint; an aria-label on each row's ✕.
