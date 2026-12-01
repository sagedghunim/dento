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
Saged tries it on dento-jet as SARA: «اطلب الناقص» on a supplier, and the chips, search and counter in «اطلب منه». Fix whatever he finds.

## Open questions
- «متوفر» as the third chip name (he said «المكتمل»/«الكامل»).
- A very big order (around 100 items) makes a very long WhatsApp link, which may not open. Add a "copy the message" button?
- Put «اختار الكل» back? (big screen, parked)
- The side-bar count on «طلبات الشراء» includes short items with no supplier: keep or drop?
- The supplier's phone shows raw (201002345678): format it?
- Inventory phase 2 (data model) waits for the full panel.
