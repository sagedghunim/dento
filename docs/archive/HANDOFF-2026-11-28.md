# HANDOFF (2026-11-28, Saged resumes tomorrow)

## Project
- Dento (Hamada platform v2): a multi-clinic dental app. Django 6.1 on PostgreSQL 18 (sharded: default, shard_1, shard_2), plain JS front end, Arabic RTL first.
- Live at dento-jet.vercel.app (Neon). Laptop copy at 127.0.0.1:8002 (different data).
- Test logins: AHMED doctor, SARA desk, HAMADA owner. The password file is outside the repo (memory dento-test-logins.md).

## State now
- **Live: commit 69b495b.** Repo clean on main (d514f74 and later are handoff only).
- **Plans as chains are live and reviewed** (three seniors, judge, chief judge; all must-fixes done). **Saged has not tried them yet.**
  - What it does:
    - One plan = one treatment of different procedures on one tooth (e.g. عصب → وتد → تاج).
    - Patient file: each visit has a coloured tag "خطة ضرس 6 · 2 من 3"; a done plan's tag is faded. A line at the top lists the open plans.
    - Tapping a tag shows only that plan's visits. "كل الزيارات" brings back all. "غيّر الاسم" renames the plan; an empty name goes back to the made-up one.
    - Book and Walk-in: a "الخطة" select appears only when the patient has an open plan. Nothing is preselected; the desk chooses ("وهي تختار"). The default is "مش تبع خطة". A plan at 3 of 3 is gone, unless the doctor added sessions in the last session.
  - Migration 0011 ran on Neon: shard_1 went from 19 to 25 plans (6 mixed plans split into chains). The other databases have no plans.
  - Fixed before deploy:
    - 0011 runs per clinic (forced RLS would have made it a silent no-op) and groups by visit and tooth.
    - The chart's "add to plan" goes only to a chart plan, never into a chain.
    - Open plans read the newest 60 plans, whole.
    - Rename checks the assistant's sections.
    - Stale-reply guard in loadPlans; a failed load says so.
    - CSS class clash fixed (.plan-only-bar).
  - Tests: 938 in the full suite. One failure (a replay-test snapshot with no plan titles, already failing before) was fixed and re-run green.
  - Screens were not screenshotted this session (no browser tool); only the site's response was checked.
- **Later items from the plans review (not done):**
  - followups.add: lock the appointment row so two adds at the same moment can't make two plans (rare; it makes a duplicate, nothing is lost).
  - Plan tags: 28px → 44px tap target; pressed colour is white on #C27A0E (about 3.6:1 contrast); "done" is shown only by fading (add ✓ or "تمّت").
  - Rename: no Cancel and no Escape; focus doesn't return; `reload()` drops the filter.
  - walkin.js around line 254: the `else if (newBox…)` chain is fragile.
  - Chains split off by 0011 lost the old plan's title.
  - A visit in two plans shows only one tag.
  - A follow-up added with no tooth joins the visit's newest plan.

## Decisions
- No schema change for chains: Plan/PlanItem carry them; Plan.title is the editable name.
- Data migrations must run per clinic with `set_clinic_setting` (pattern in clinical/0006 and 0011). The prod role `hamada` does not bypass RLS.
- Finish-button hang: **CLOSED by Saged** ("شيله، خلاص انا ده تمام عندي"). Don't ask for a screenshot.
- Saged got angry when a session started on something he hadn't asked for. Follow his order below and say in one line what you're starting.
- Strings are added with polib; compile the .mo with `polib.save_as_mofile` (no msgfmt here).

## Key paths
- Chains: `v2/clinical/chains.py`, `clinical/migrations/0011_split_plans_into_chains.py`, `clinical/test_chains.py` (13 tests), `web/teeth.py` (chart_context open_plan), `clinical/services.py` (rename_plan), `web/static/js/dialogs.js` (loadPlans, planItemOf), `book.js`, `walkin.js`, `patients.js`, `templates/web/patient.html`, `_visit_rows.html`, `_dialog_book.html`, `_dialog_walkin.html`.
- Tests: `cd v2; export PATH=/c/work/pgsql/bin:$PATH PSYCOPG_IMPL=python; .venv/Scripts/python.exe manage.py test --noinput -v 1` (~13 min; never two runs at once; write to a log and grep `^(Ran|OK|FAILED)|^(FAIL|ERROR):`).
- Deploy: `deploy5.sh` in `C:/Users/TECHNO~1/AppData/Local/Temp/claude/6410da52230ccd69/bfcb25bc-00ac-4ab7-a0a9-231f41c76a0c/scratchpad/`. It archives **main** (commit first), runs `migrate_all` on Neon, then `vercel --prod`. Its key files sit next to it. Afterwards open dento-jet in **Brave** only.
- Neon plan counter (RLS hides plain counts): `plancount.sh` in this session's scratchpad (`.../e48d24e9-2b5f-41e8-8a38-af5075bd3d1b/scratchpad/`). It reads pg_stat_user_tables.
- Line endings: keep each file as in HEAD. CRLF: chains.py, services.py, selectors.py, test_chains.py, dialogs.js, patients.js, _dialog_walkin.html, scheduling/models.py, clinics/team.py. LF: 0011, teeth.py, app.css, patient.html, test_endpoints.py. services.py mixes both (rename_plan is LF). Edit through Python with `newline=''` (or the Edit tool), and check `git diff --stat` for whole-file churn. Git Bash `sed -i` strips CR.

## Next step
- First, one line to Saged: plans are live on dento-jet; please try them (patient file tags, the plan select in Book/Walk-in).
- Then **task 1, Patients page finances.** Open the Patients page (patient file money: payments, what is owed, refunds, installments) on dento-jet as HAMADA and SARA. List every problem you find in plain Egyptian Arabic, explain the fixes, and **wait for his OK before building** (money → full panel review after building).
  - His words (2026-11-22): the Patients page "has many problems" and needs a full review of the patient's money.
  - Already built there: installments paid in full show no Cancel ("دي صفحة خلاص خلصت"); a new plan closes the old one and the old one stays visible under "تقسيط سابق" ("بس مش عايز يتمسح").
  - Rules: an employed doctor sees no money (no prices, totals, collecting or register; owner and desk only). Money is integer piastres.

## Open questions (Saged's order, set 2026-11-28)
1. **Patients page finances:** see Next step.
2. **No-show who prepaid the whole next fee.**
   - Background: on 2026-11-27 he said a no-show who prepaid more than the deposit gets the extra back as "مردود", and that was built (commit b7bc41f).
   - Older note (memory desk-collect-owed-plus-deposit.md): "today his non-deposit money stays on the bill, not refundable (his 2026-11-26 rule)".
   - First check in the code which rule is live for a patient who paid the **whole** next fee and didn't come. Then ask him: does everything over the deposit go back as "مردود"? Explain with an example (fee 500, deposit 100, paid 500, didn't come → 400 back?).
   - Related desk-money rules (built 2026-11-27): one "اللي دخل الدرج" box; the deposit comes first, then the old balance (oldest first), then the rest of the new visit's fee. While the deposit is ticked, the box can't take less than the deposit. The most allowed is old balance + the new visit's fee. "خد منه X" shows on the just-out card.
3. **Chronic diseases + medicines** (APPROVED 2026-11-28; memory chronic-diseases-and-medicines.md).
   - His words: "في الكشف… الامراض المزمنة… عايز اقسمها بالنص واكتب المرض وفي النص التاني اكتب الدواء اللي هو بياخده المريض… الكلام ده يبقى في البيشنت".
   - Visit screen: each row is disease | the medicine the patient takes, plus "زوّد مرض".
   - **No pick list at all** ("مش عايز يبقى فيه قايمة اصلا… الدكتور هو اللي يكتب"): plain boxes. An exception to pick-lists-everywhere.
   - **Allergies stay one box** as today.
   - Saved on the patient. On every later visit (2nd, 3rd, 4th, 5th…) allergies, disease and medicine fill themselves in automatically, and the doctor edits if needed.
   - Today these are text fields `allergies` and `chronic_conditions` (1000 chars). Rows need a new structure (e.g. a JSON list on the patient), and the old `chronic_conditions` text must carry over (per clinic, RLS). Data model → full panel.
4. **Follow-ups section redesign.** Screen: dento-jet /prescriptions?part=followups, the "زوّد متابعات" dialog (e.g. "المتابعات · تنظيف عميق (لكل ربع)"). He called it garbage: "إنت اللي مجوّده من عندك".
   - Remove:
     - the "سعر الكشف في الجلسة دي" chips (من غير كشف / سعر الإعادة / كشف كامل): "ما طلبتش منك تحط سعر الكشف في الجلسة دي";
     - the empty "الجلسة" box: "يعني إيه كلمة الجلسة وفاضية ما فيهاش أي حاجة؟";
     - "بعد أنهي إجراء" (he already chose the procedure, e.g. night guard);
     - the disordered wording.
   - Want:
     1. Every existing procedure gets a ready default follow-up plan ("داتا افتراضية لكل بروسيجر موجودة يبقى ليها خطة بعدها"). **Show him the list of defaults first.**
     2. "زوّد متابعات" → pick the procedure first (pick list that filters as you type and scrolls).
     3. Then a row "أول إجراء": after how many days, plus a filterable pick list for that session's procedure.
     4. "زوّد جلسة كمان" adds a row; its days count from the previous session, NOT from today.
     5. Sessions are chained: moving the first one's date shifts the rest.
   - It must fit the chains (each recipe = one plan). Explain first, build only what he listed. The visit's "Make a plan" rows (visit.html data-plan-*) already have the chained-gap pattern.
5. **Later, not in his current order** (remind him after 1–4):
   - **B:** patients who stopped midway, with a wa.me reminder button. **Then A:** send the treatment plan on WhatsApp. He said "khls kolo" (build both, B first); explain each first.
   - **Phone navigation:** on the phone, Inventory (المخزون) can't be reached (no menu or slider). Fix navigation so every section is reachable. Later he wants a mobile preview he can open from the chat (e.g. a page at 390px).
   - **Inventory and suppliers:** remind him (decisions in memory supplier-orders-decisions.md).
     - One supplier per item, plus an optional backup.
     - Low stock → an order per supplier → the desk approves → WhatsApp via Confirmed EG (he integrates it himself; we give a hook). An auto-send switch exists, off by default.
     - Supplier and lab statements and payments are built with it.
     - Dental lab right after: steps, a price list, alerts, redo with reason; an owner switch takes lab cost off the doctor's percentage; the employed doctor sees no lab prices.
   - **Before/after photos** in the patient file: remind him.
   - **Alerts questions** (plain words, never "مسودة"):
     - (a) Should the "voided an expense" alert move from the drawer group to its own group "المصاريف"? Show the alerts settings screen.
     - (b) When every item is removed from a supplier order not sent yet ("طلب البضاعة اللي لسه ما اتبعتش"), should the empty order delete itself?
   - **Booking polish:** an inline "picked twice" hint; an aria-label on each row's ✕. Also: extras rows not filtered by the doctor's data-off; error field more.N.qty; undo-no-show silent False.
