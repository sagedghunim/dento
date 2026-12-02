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
17. Own servers and protection (Saged, 2026-12-02: "كل الحاجات دي ان احنا تبقى موجودة عندنا في الخطة قدام. وما ننساش الموضوع ده… تبقى دي اخر حاجة"):
   - Start with 3 small servers (about €8–10 each, ~€30/month total): app, database, standby copy. Grow only the server whose numbers show it needs it (usually the database: more RAM, an extra disk at ~€4–5 per 100 GB). Photos go to object storage (Cloudflare R2 / Hetzner Object Storage), not the server disk.
   - Cloudflare in front: DDoS protection, WAF, rate limiting (a bot trying passwords gets blocked after a few tries).
   - Load Balancer spreads users over the app servers; PgBouncer queues database connections.
   - Firewall: the database server is closed to the internet; only our app server reaches it.
   - Updates kept current, security scans, daily backups (with a tested restore).
   - Monitoring / optimizer: find the slow page or query first. If it gets slow (example: 20,000 doctors), in order: fix the slow query or add an index → bigger database server → more app servers + read replica → add a new shard and move some clinics.
   - Load test to find the real limit per shard (Instinct said ~40,000 max; ask him what that number is based on).

## Receive button on the supplier row after sending (Saged, 2026-12-01 late)
BUILT and live 2026-12-01 (7a67536, d0bae8b; see DECISIONS «orders»). What is left: tell Saged the «خازوق» check (live DB: the stock did NOT go up after sending; sending changes only the order status) and ask whether the short items should stay on the short list until received; answer his open question whether «استلام ما وصل» in the orders list should be blind too; the two «later» lines below.
Saged's words (voice): "انا عايز بقى زرار تاني بعد ما نأكد الاوردر او نبعت الرسالة الواتس... يجيلي الاستلام... الايكون الاستلام ده بعد ما ندوس على تأكيد الاوردر او اطلب الناقص وتدوس اوكي، وقوم محولنا على الواتساب... زرار الاستلام ده ينور... ولما ينور يبقى في برضو زرار اكس جنبه... لما ندوس على اكس الزرار ده ما ينورش... ده معناه ان احنا دوسنا على اطلب الناقص وتأكيد بالغلط، او مثلا في تراجع في الطلب اللي احنا طلبناه... لما ندوس استلام... نفس البتاع، القايمة بتاعت اطلب منه هي بس دي للاستلام. فالسكرتارية هتدخل هي استلمت ايه... يخش بقى على المخزون، يتعوض في المخزون."
- After «اطلب منه» → send, or «اطلب الناقص» → ابعت (WhatsApp opens): a «استلام» button lights up on that supplier's row, with an ✕ next to it.
- ✕ = sent by mistake or the order was taken back: the button goes dark (the order is cancelled).
- «استلام» opens the same list as «اطلب منه», for receiving: the desk enters what came; that goes into stock.
- 2026-12-01 later, his correction (voice): "زرار الاستلام يتفعل يبقى لونه اخضر" once she taps تأكيد on «هتبعتي رسالة لـ ...» (after «اطلب منه» or «اطلب الناقص»). ✕ shows only while استلام is lit: the supplier said "مش موجود" -> she taps ✕ and goes to the next supplier; or she confirmed but never sent the WhatsApp -> ✕ cancels. «استلام» does NOT show الكل/الناقص/متوفر: "هيظهر لها الطلبيه اللي هي بعتتها مش كل الحاجات اللي المورد بيشغل فيها" (e.g. she ordered 4 items -> those 4 only), each with a number box. "مش عايزين حتى يبان لها الرقم البديهي اللي هي كانت طالبه عليه... عشان اجبرها انها تعد وتكتب الرقم". What she types is what was received and goes into stock. He said "مبدئيا كمل شغل" (go ahead).
- Bug ("خازوق"), his words: "انا بس بعت الطلب وفتحت الواتساب... لقيت الحاجات اللي كنت بطلبها... كأن انا خلاص استلمتها وزودها لي في المخزون... عايزك تقلل لي المخزون اللي اتزود ده كله... رجعه تاني زي ما كان... الاصناف كلها اختفت من قائمة النقص... انا عايز الصنف حتى لو انا بعت الرسالة يبان عندي ان الصنف لسه ناقص." An item stays short (in the short list) until it is received, even after the order is sent.
- Later, do NOT build now ("خلي الجملة دي معاك... لا تعملش فيه حاجة دلوقتي"): "احتمالات تعدد الطلبات للموردين... لنفس المورد": several open orders to the same supplier.
- Also (later, "سيبك من كده دلوقتي"): a «انسخ الرابط» button for very long WhatsApp orders; "تقريبا لا... مش ازمة".

## Booked procedures: remove-all brings booked prices back (2026-12-02, confirm with Saged)
From b5917dd: the desk's booked procedures come into the doctor's «اللي اتعمل» list. If the doctor removes every one with ✕, the hidden booked extra rows come back with their booked prices. Ask Saged with a clinic example (desk books حشو 500 + تنضيف 300, doctor ✕ both: should the bill go back to 800?).

## «المشتريات» leftovers (Saged, 2026-12-01; the rename itself is DONE, these wait)
Saged's words: "انا شايف ان انت تشيل خالص الايكون بتاعك طلبات الشراء، تمام، وهتغير اسم ايكون الموردين هتخليها اسمها الموردين والاوردرات او حاول تلاقي اسم كويس يعني في نفس الوقت ما تاخدش اسم طويل كده... بس ده رأيي صراحة."
Context: asked because the orders list's old «استلام ما وصل» shows the ordered numbers pre-filled and prices, so the desk could receive 105 without counting. The plan sent to him: one section, short name proposed «المشتريات»; keep the history of received/cancelled orders and the items-with-no-supplier list inside it; the sidebar count moves to it.
- 2026-12-01 his correction: "مش عايزك تعمل قسم جديد... القسم... اللي متسمي باسم الموردين... كامل مش ناقصه اي حاجة. وانت هتمسح القسم... اللي اسمه طلبات الشراء... وهتغير اسم... الموردين" → rename الموردين to «المشتريات». "سجل الطلبات ده خليه موجود برضو في المشتريات... تحت". Items with no supplier: "خلي فيه ايكون برضو تحت. اسمها كده الاصناف اللي ملهاش مورد... اسم مختصر شوية". He did not understand the sidebar red-number point (explained again).
- 2026-12-01 his final word: "مش عايزك تزود السجل دلوقتي ولا تعمل اي حاجة، كل اللي انا طالبه منك ان انت تلغي بس الايكون اللي هي اسمها طلبات الشراء، وتسيب الموردين... وهتغير بس الاسم... تخليها المشتريات... واي حاجة تانية... زي السجل والحاجات دي، ضيفها في الحاجات اللي احنا لسه هنبقى نعملها." Waiting (not built):
  1. Order history (received/cancelled orders) at the bottom of «المشتريات». Today there is no screen showing past orders.
  2. A button at the bottom for short items with no supplier (short name, e.g. «أصناف من غير مورد»). Today they only show in the sidebar count.
  3. «اطلب كل الناقص» and «طلب جديد» left with «طلبات الشراء» (code kept in orders.js); ask if he wants them back.

## Visit: removing every procedure (Saged, 2026-12-02, FINAL, build it next session without asking again)
His rule, in short:
- Every row in «اللي اتعمل» has its ✕, including «كشف».
- He removes every procedure: the booked prices do NOT come back. The total can be 0, that's fine.
- When every procedure is gone, «كشف» shows by itself. As soon as he picks any procedure, «كشف» goes away by itself; he never removes it by hand.
- With nothing recorded he can't finish: the message under it says he must choose a procedure (the finish rule built 2026-12-02 stays).
- Whether the consultation is charged on top of a procedure is the owner's existing switch (HAMADA chooses with one click). Do NOT touch it or ask about it again; "it was set and working".
- He was angry that we asked again about something already settled: "انا بقيت بتعب منك بسبب ان احنا بنقعد نعيد ونزيد في نفس الحاجة... دي كانت متظبطة، انا معرفش انت بوظتها ليه".
His words: "الدكتور اكتشف جوه ان العميل كان حاجز غلط مع السكرتارية... فمسح، يعني عمل اكس داس على اكس في كل بروسيسور كانت متسجله، وسجل اللي هو عايزه. طب هو دلوقتي ما سجلش، مسح كله ولسه ما سجلش اي حاجه. هيظهر عنده الاجمالي بصفر عادي. وكده كده مش هيعرف يقفل الكشف اصلا. ليه؟ عشان لازم يكون عامل اي حاجه بروسيجر... طالما اختار بروسيجر على طول كلمة كشف دي تتشال... هو اول ما يختار اي بروسيجر تانية الكشف على طول تتشال لوحدها. واول ما يمسح كل بروسيجر يظهر كشف، وكل الحاجات دي جنبها علامة اكس. يعني عادي لو شال كل حاجة وبقى جنبها في صفر، الاجمالي توتال صفر... ولما يجي يقفل الكشف هيظهر له رسالة تحت تقول له لازم تختار بروسيجر."
Before building: grep DECISIONS for the owner's consultation-charge switch and the «كشف بس» / booked-line rules (2026-11-24..28) and keep them; change only what happens after the last ✕ (today the booked prices come back: billing booked_procedure_rule / _extras_rule).
