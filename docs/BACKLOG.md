# BACKLOG — Saged's open requests with his full words. Remove an item only when done (log it as DONE in DECISIONS.md). Read only the item you work on.

## Saged's order (Saged's order, set 2026-11-28)
5. **Later, not in his current order** (remind him after 1–4):
   - **From the 2026-11-30 reviews (not urgent):** (a) ANSWERED 2026-12-01 → build: when a desk takes more than he owes, tell her «اتاخد 300 زيادة واتحطوا رصيد للمريض» ("اعمل دي ماشي"); (b) more tests for collect overpay: day totals, next booking uses it, an installment plan bill; (c) PARKED by Saged 2026-12-01 ("سيبه دلوقتي، خليه معانا"): patient search in the other alphabet matches the name's start only ("ali" finds "Ali Hassan", not "Ahmed Ali"); a working patch is at %TEMP%/search-any-word.patch but it is too slow at 10,000 files: needs a stored words-sound column + index (data model → full panel); (d) clinical 0012 reads the live catalogue: freeze recipes before a later round; (e) the overpay counts in the doctor's day "collected".
   - **From the «تعديل» round 2 panel (2026-11-30, chief judge APPROVE; deferred, not urgent):** (a) clear seen_at when a shortage deduction is voided; (b) a later migration VALIDATE CONSTRAINT payment_amount_valid; (d) the trail arrow «←» in an English page.
   - **From the «تعديل» review (2026-11-30, chief judge REVISE → fixed; deferred, not urgent):** (a) the reason travels in the edit page's address (?reason=); send it by POST instead; (b) a fixed discount bigger than what is left can block a doctor removing a procedure (discount_exceeds); (c) «تعديل الحسابات» sits inside the doctor's «يشوف الأسعار» group in the permission screen; give it its own place; (d) merge the notes autosave alerts on the edit page (F7); (e) a fix to an auto-closed drawer's payment does not move the next drawer's opening float, and a closed drawer's shortage deduction is not re-counted (Saged: today's drawer stays untouched);
   - **B:** patients who stopped midway, with a wa.me reminder button. **Then A:** send the treatment plan on WhatsApp. He said "khls kolo" (build both, B first); explain each first.
   - **Phone navigation:** on the phone, Inventory (المخزون) can't be reached (no menu or slider). Fix navigation so every section is reachable. Later he wants a mobile preview he can open from the chat (e.g. a page at 390px).
   - **Inventory and suppliers:** remind him (decisions in memory supplier-orders-decisions.md).
     - One supplier per item, plus an optional backup.
     - Low stock → an order per supplier → the desk approves → WhatsApp via Confirmed EG (he integrates it himself; we give a hook). An auto-send switch exists, off by default.
     - Supplier and lab statements and payments are built with it.
     - **Simplify inventory/suppliers (Saged 2026-12-01, phase 1 DONE + live 2026-12-01 (removals, supplier buttons, stop button); LEFT: units pick list + box/uses number lists, no allow_negative + negative-stock alert (switch ON), fixed orders on tap with ticks, per-doctor consumption report with a switch; these change the data model = full panel first):** "الدنيا ملعبكة فيها شوية... عايز الموضوع يبقى بسيط وفي نفس الوقت بنعمل الهدف بتاعنا".
       - Item edit: «الوحدة» becomes a pick list with type-to-filter ("العلبة مثلا قطعة ولا علبة"). If the unit is a box, ask how many are inside ("لو الحاجه بالعلبه يظهر الكميه اللي جوه العلبه كام"), so a procedure uses one glove, not one box ("سي مثلا عندها 4 علب وكل واحده 20، يعني عندنا 80 حته... بيستخدم واحده من العلبه").
       - Item edit: remove the whole «الطلب من المورد» part ("من اول الطلب للمورد لتحت مش عايز ده"). «اسمح بالصرف حتى لو الرصيد صفر»: ANSWERED 2026-12-01, see DECISIONS (never refuse; a minus alerts the owner + desk to recount, naming who counted last).
       - Suppliers page = organise suppliers only. Each supplier name has an icon → all items registered with him, the short ones first. A second icon → shortages not added to any supplier; open the supplier, search the item, tick it (+ «اختار الكل») and add it to him, instead of setting a supplier next to each shortage. Backup supplier in the supplier edit: OK. Remove «صنف جديد» from Suppliers ("عايز ازود صنف جديد، افتح الاصناف"). Explain «لسه بنطلب من المورد ده».
       - Purchase orders = our orders only: no shortage list, no «صنف جديد». Keep «اطلب كل الناقص» (orders spread over several suppliers; he confirms each). Wants "اوردرات ثابتة" he can add or edit (not sure how to split it: "حاول تفهم قصدي").
       - Consumption: per doctor ("عايز اعرف استهلاك كل واحد"). Items used several times ("الحاجه دي بتستخدم 3 مرات، هو استخدمها مره، المره اللي بعدها..."): how to record it.
     - Dental lab right after: steps, a price list, alerts, redo with reason; an owner switch takes lab cost off the doctor's percentage; the employed doctor sees no lab prices.
   - **Before/after photos** in the patient file: remind him.
   - **Alerts questions** (plain words, never "مسودة"):
     - (a) Should the "voided an expense" alert move from the drawer group to its own group "المصاريف"? Show the alerts settings screen.
     - (b) ANSWERED 2026-12-01 → build: a supplier order not sent yet that loses every item deletes itself ("طبعا يتمسح").
   - **NEXT SESSION queue (Saged 2026-12-01, in this order):** (1) the overpay sentence «اتاخد X زيادة واتحطوا رصيد للمريض»; (3) a supplier order not sent yet that loses every item deletes itself; (1) is PARKED waiting for his answer (patch at %TEMP%/overpay-sentence.patch); (2), (4), (5), (6) DONE 2026-12-01; search on any word parked (see (c) above).
   - **Chart, procedure part:** the surfaces rule covers findings only; «تسجيل إجراء» on the chart outside a visit can still set a filling with no surfaces. Asked Saged, no answer yet.
   - **Live refresh (2026-12-01):** "عايزين نلاقي حل ان لما الداتا تخش على طول الحاجة ترفرش لوحدها". Today already polls; patient file, inventory, alerts don't. Asked which screen he saw stale; start there, then the rest.
   - **«all» on a visit (2026-12-01):** Saged saw an «all» choice on AHMED's visit that picks every procedure: "ده هبل", remove it. Not in the code; asked him for a screenshot.
   - **Booking polish:** extras rows not filtered by the doctor's data-off; error field more.N.qty; undo-no-show silent False.

## From the no-show credit review (2026-11-29, chief judge APPROVE; not done)
- Backend: «تحصيل» on the just-out card when his credit alone covers all he owes: the card shows nothing to take and the credit is not moved onto the owing bills (nothing lost; it stays where it is).
- Booking ahead with no deposit and no old debt: the box does not show his credit (it is used when he comes in).
- **ANSWERED 2026-11-29 → build:** «تحصيل» on the just-out card must also accept more than he owes; the extra becomes his credit and shows in refunds (المردود); once it is refunded the credit is gone. His words: "زيادة بتتسجل له رصيد تمام، وبتبقى موجودة في المردود. طبعا أول ما يسحبوا مردود يبقى الرصيد ما عادش ليه".
- **ANSWERED 2026-11-29: no cap** on an overpay ("ما تحطش حد أكتر الزيادة ولا حاجة… زي ما احنا كده"). Keep the amber note only.
- The bill-level «credit» in billing/selectors summary is paid − total, so it includes a held deposit (patient-level credit is right).
- Migration billing/0014 imports the live settle_no_show: before the next change to settle_no_show, freeze a copy of it inside the migration.

## From the plans review (not done)
  - followups.add: lock the appointment row so two adds at the same moment can't make two plans (rare; it makes a duplicate, nothing is lost).
  - walkin.js around line 254: the `else if (newBox…)` chain is fragile.
  - Chains split off by 0011 lost the old plan's title.
  - A visit in two plans shows only one tag.
  - A follow-up added with no tooth joins the visit's newest plan.



## From the patients-money review (2026-11-29, chief judge APPROVE; not done)
- Database: hidden credit-refund rows still take places on a payments page (a "load more" page can look short); filter them out in SQL for the web view.
- Frontend: «اتخصم X من رصيده» sits in the Method column with «—» under Amount; check with Saged at 390px.
- Flaky test: scheduling.tests.TodayTests.test_queues_counts_and_money_only_with_finances_view failed once in the full suite (body["recent"][0] was the second booking: two rows with the same time); passed 3/3 alone. Add a tie-break to the "recent" order.
- Backend: the bill-lines subquery is written twice (billing/selectors.patient_credits and web/pages._with_payment_visits); merge into one helper.

## From the installments review (2026-11-29, chief judge APPROVE; not done)
- Speed: billing/installments.due() reads all running plans in pages of 200 on each Today load; cap it or store a "next due" day on the plan before big centers.
- Plans are tied to their bills by created_at, not stored bill ids (design cleanup).

## الثغرات الأمنية والتطوير العالمي (Saged, 2026-12-01). LAST: only after the whole project is finished, and not before Thursday 2026-12-03 ("بعد الخميس الجاي")
Saged's words: "حطهم كلهم تحت عنوان الثغرات الامنيه او التطوير العالمي... تبقى اخر حاجه، يعني بعد ما نخلص البروجكت خالص نعمل الحوار ده." He agreed to all items below ("كلهم تمام").
Security scans (open-source; dento-jet data is test data, so scans may run on the live site and break its data, at a reasonable speed for Vercel/Neon limits):
1. `manage.py check --deploy`.
2. Libraries with known holes: pip-audit or OSV-Scanner.
3. Leaked keys or passwords in the code and git history: gitleaks.
4. Python code scan: Bandit and Semgrep (Django rules) on `v2/`; sort real findings from false alarms.
5. Live-site attack scan: OWASP ZAP and Nuclei.
6. Headers and HTTPS: Mozilla Observatory, SSL Labs.
7. The Django production review (security, data integrity, speed). Any link people post is read first before it runs.
8. Before real clinics: tested backup restore, uptime alerts, error tracking. Later, one paid scan by a real security firm.
9. Load test (M5): fill dento-jet with fake doctors step by step to find the real limit. Check the Vercel plan: Hobby is non-commercial; move to Pro before any clinic pays.
Global growth (from the v2 design review; v2 already has shards, directory, RLS, HA, staged growth):
10. Currency per clinic; money in that currency's smallest unit (KWD has 3 decimals, JPY 0). Replaces "integer piastres". Cheap now, very costly later.
11. Send record ids to the browser as strings: the design allows only 32 shards before ids pass JavaScript's safe number. Cheap now.
12. Data stays in its country: directory maps clinic → country/region → shard (Saudi, EU, Egypt rules). Wait for the lawyer's data-protection review.
13. Tax and e-invoice per country (Egypt ETA, Saudi ZATCA): the invoice becomes a per-country template. Wait for the lawyer too.
14. Maintenance window and peak per region, not only Cairo time (clinic moves 04:00–09:00 Cairo today).
15. Phone numbers stored in international form (+20...), also for WhatsApp in any country.
16. Written plan from today's Vercel + Neon to the design's own servers (PgBouncer, HA standby, containers), with the exact triggers (law, cost, background jobs).

## Supplier row + order screen rework (Saged, 2026-12-01 late night; "ده اخر تعديل"; plan sent, waits for his OK)
Saged's words (Egyptian Arabic, voice): "هتشيل لي خالص الايكون بتاع ضيف اصناف والايكون بتاعت اصنافه عشان هما فعلا ملهمش لازمه... في حته التعديل انت بتقدر تضيف وتشيل الحاجات اللي انت عايزها للمورد ده... الحساب سيبك منه دلوقتي... اطلب منه انت مقسمهم لي 2: الناقص عندك وباقي اصناف المورد... الحاجه بتاعت باقي اصناف المورد لو انا عايز اطلب حاجه زياده مش راضي يتفتح... شيل لي حوار 30 صنف ده شيله خالص... سيبها مفتوحه... عايز كاونتر فوق يقول لك انت كده هتطلب من ساجد شوبس... ايكون تحت الرقم بتاعي تلاتة: المكتمل والناقص والكل... ويبقى في ايكون سيرش بار اعرف ادوس عليها تجيب لي الحاجه اللي انا بدور عليها... كاونتر فوق جنبها خالص على الشمال يقول لي انت كده ضفت كام طلب... عايز اعدل اضيف صنف او اقلل صنف من عنده هخش على تعديل. عايز اطلب منه هختار اللي انا هطلبه منه... ايكون تانية: اطلب الناقص... مش هتفتح حاجة، على طول رسالة واتس على الراجل... كأنك دوست على زرار الناقص قام جايب لك الحاجات والاقتراحات وهيطلب الاقتراحات على طول."
- Supplier row: remove «أصنافه» and «ضيف أصناف (n ناقصين)». Keep «تعديل» (add/remove his items there), «الحساب» (leave as is), «اطلب منه». Add «اطلب الناقص».
- «اطلب الناقص»: no screen; sends WhatsApp to that supplier at once with his short items at the suggested quantities.
- «اطلب منه» screen: drop the two sections («الناقص عندك» / «باقي أصناف المورد»); bug: «باقي أصناف المورد» does not open to order extra; remove the "30 صنف" line; everything open. Under the supplier's number: three chips «الناقص» «المكتمل» «الكل» + a search icon that opens a search bar. A counter at the top far left: "هتطلب من SAGED shops · N أصناف".
- SETTLED 2026-12-01 (Saged): (1) the big أساسي/احتياطي tick screen (1b2206f) comes OUT of the UI, but keep it saved: "شيلها وخلاص... بس خليك حافظها... عشان لو قلت لك زودها ما تقعدش تشتغل تاني من الاول". Remove only the way in (the «أصنافه» button); keep the JS/template/API in the code (or restore from 1b2206f) and tell him it can come back. (2) «اطلب الناقص» asks one line first: «هتبعت لـ SAGED shops ٧ أصناف؟» ابعت / لأ. Quantities = the suggestion already shown («اقتراح: اطلب N»). (3) Chips in this order: «الكل» · «الناقص» · third for items not short (he said «المكتمل»/«الكامل», "شوف ايه المسمى الصح"; use «متوفر» unless he says otherwise). Opens on «الكل».
