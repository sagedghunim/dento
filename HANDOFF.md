# Handoff (2026-12-01, late)

**Project:** Dento clinic platform v2 (Django 6.1 + PostgreSQL in `v2/`, live at dento-jet.vercel.app).

## State now
- Supplier row + order screen rework is LIVE (926a1c8, deployed):
  - «أصنافه» / «ضيف أصناف» are off the supplier row; the big tick screen's code (showSupplierItems, template, API) is kept to bring back on request.
  - New «اطلب الناقص»: shown when the supplier has a short item that is not waiting for a backup. Asks «هتبعت لـ X N أصناف؟» ابعت / لأ, then sends his draft with his short items at the suggestion on WhatsApp. API: GET `suppliers/<id>/short`, POST `suppliers/<id>/order-short` (`inventory/orders.py` order_short).
  - «اطلب منه» is one open list: chips «الكل» · «الناقص» · «متوفر», a search icon, and a counter «هتطلب من X · N أصناف» at the far left.
  - There is no 30-item limit per order any more (server guard 500). That limit was the cause of "the rest won't open".
- Tests: the full suite ran with 2 failures (a route table and unused strings). Both are fixed, and those modules pass (70 tests). The full suite was not run again after the fix.
- Live check: the new JS and endpoint are served. Not clicked through as SARA (there was no browser tool this session).

## Next step
1. Saged's new request (his words in `docs/BACKLOG.md` → "Receive button on the supplier row after sending"). Explain the plan to him and wait for his OK before building. The plan as understood:
   - After a send from «اطلب منه», or «اطلب الناقص» → ابعت, a lit «استلام» button appears on that supplier's row, with an ✕ next to it.
   - ✕ = sent by mistake or taken back: the order is cancelled (the existing cancel) and the button goes dark.
   - «استلام» opens the same list as «اطلب منه» (chips, search), for receiving. The desk enters what came and it goes into stock (the existing receive).
2. Ask him what the «خازوق» is: after sending, something looked "filled" before he received anything. What screen, and what did he see? Unknown; nothing has been checked yet. `send()` in `inventory/orders.py` changes only the status, not the stock.
3. Later («سيبك منه دلوقتي»): a «انسخ الرابط» button for very long WhatsApp orders.
4. Saged has not tried the live rework (926a1c8) yet.

## Open questions
- «متوفر» as the third chip name (he said «المكتمل»/«الكامل»).
- Put «اختار الكل» back? (big screen, parked)
- The side-bar count on «طلبات الشراء» includes short items with no supplier: keep or drop?
- The supplier's phone shows raw (201002345678): format it?
- Inventory phase 2 (data model) waits for the full panel.
