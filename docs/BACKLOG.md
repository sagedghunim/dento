# BACKLOG — Saged's open requests with his full words. Remove an item only when done (log it as DONE in DECISIONS.md). Read only the item you work on.

## Saged's order (Saged's order, set 2026-11-28)
5. **Later, not in his current order** (remind him after 1–4):
   - **From the 2026-11-30 reviews (not urgent):** (a) ANSWERED 2026-12-01 → build: when a desk takes more than he owes, tell her «اتاخد 300 زيادة واتحطوا رصيد للمريض» ("اعمل دي ماشي"); (b) more tests for collect overpay: day totals, next booking uses it, an installment plan bill; (c) patient search in the other alphabet matches the name's start only ("ali" finds "Ali Hassan", not "Ahmed Ali"); (d) clinical 0012 reads the live catalogue: freeze recipes before a later round; (e) the overpay counts in the doctor's day "collected".
   - **From the «تعديل» round 2 panel (2026-11-30, chief judge APPROVE; deferred, not urgent):** (a) clear seen_at when a shortage deduction is voided; (b) a later migration VALIDATE CONSTRAINT payment_amount_valid; (c) ask Saged: should the timeline show a 0 payment to the owner too (his payments list does, the timeline hides it); (d) the trail arrow «←» in an English page.
   - **From the «تعديل» review (2026-11-30, chief judge REVISE → fixed; deferred, not urgent):** (a) the reason travels in the edit page's address (?reason=); send it by POST instead; (b) a fixed discount bigger than what is left can block a doctor removing a procedure (discount_exceeds); (c) «تعديل الحسابات» sits inside the doctor's «يشوف الأسعار» group in the permission screen; give it its own place; (d) merge the notes autosave alerts on the edit page (F7); (e) a fix to an auto-closed drawer's payment does not move the next drawer's opening float, and a closed drawer's shortage deduction is not re-counted (Saged: today's drawer stays untouched); (f) an installment plan is not re-checked after a payment's amount changes.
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
     - (b) ANSWERED 2026-12-01 → build: a supplier order not sent yet that loses every item deletes itself ("طبعا يتمسح").
   - **NEXT SESSION queue (Saged 2026-12-01, in this order):** (1) the overpay sentence «اتاخد X زيادة واتحطوا رصيد للمريض»; (2) a 0 payment («ما اتدفعتش») shows to the owner in the timeline; (3) a supplier order not sent yet that loses every item deletes itself; (4) the small items: plan tags 28→44px tap + ✓/«تمّت» for done + Rename Cancel/Escape/focus back, booking «picked twice» hint + ✕ aria-label, patient search in the other alphabet matching any part of the name ("ali" finds "Ahmed Ali"), installment plan re-checked after a payment's amount changes; (5) chart «سليمة» rule (DECISIONS 2026-12-01); (6) fix the audit_access partition test.
   - **Chart, procedure part:** the surfaces rule covers findings only; «تسجيل إجراء» on the chart outside a visit can still set a filling with no surfaces. Asked Saged, no answer yet.
   - **Live refresh (2026-12-01):** "عايزين نلاقي حل ان لما الداتا تخش على طول الحاجة ترفرش لوحدها". Today already polls; patient file, inventory, alerts don't. Asked which screen he saw stale; start there, then the rest.
   - **«all» on a visit (2026-12-01):** Saged saw an «all» choice on AHMED's visit that picks every procedure: "ده هبل", remove it. Not in the code; asked him for a screenshot.
   - **Failing test:** clinical.test_remove_procedure RemoveUnderDepositTests: no audit_access partition (UTC month rollover 2026-12-01).
   - **Booking polish:** an inline "picked twice" hint; an aria-label on each row's ✕. Also: extras rows not filtered by the doctor's data-off; error field more.N.qty; undo-no-show silent False.

## From the no-show credit review (2026-11-29, chief judge APPROVE; not done)
- Backend: «تحصيل» on the just-out card when his credit alone covers all he owes: the card shows nothing to take and the credit is not moved onto the owing bills (nothing lost; it stays where it is).
- Booking ahead with no deposit and no old debt: the box does not show his credit (it is used when he comes in).
- **ANSWERED 2026-11-29 → build:** «تحصيل» on the just-out card must also accept more than he owes; the extra becomes his credit and shows in refunds (المردود); once it is refunded the credit is gone. His words: "زيادة بتتسجل له رصيد تمام، وبتبقى موجودة في المردود. طبعا أول ما يسحبوا مردود يبقى الرصيد ما عادش ليه".
- **ANSWERED 2026-11-29: no cap** on an overpay ("ما تحطش حد أكتر الزيادة ولا حاجة… زي ما احنا كده"). Keep the amber note only.
- The bill-level «credit» in billing/selectors summary is paid − total, so it includes a held deposit (patient-level credit is right).
- Migration billing/0014 imports the live settle_no_show: before the next change to settle_no_show, freeze a copy of it inside the migration.

## From the plans review (not done)
  - followups.add: lock the appointment row so two adds at the same moment can't make two plans (rare; it makes a duplicate, nothing is lost).
  - Plan tags: 28px → 44px tap target; pressed colour is white on #C27A0E (about 3.6:1 contrast); "done" is shown only by fading (add ✓ or "تمّت").
  - Rename: no Cancel and no Escape; focus doesn't return; `reload()` drops the filter.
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
