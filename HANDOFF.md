# Handoff (2026-12-01, night)

**Project:** Dento clinic platform v2 (Django 6.1 + PostgreSQL in `v2/`, live at dento-jet.vercel.app).

## State now
- **New order in one screen is live** (b239ae9 + review fixes 9a56bdd, deployed and checked on dento-jet as SARA). «طلب جديد» opens small with the supplier box; picking a supplier grows it. That supplier's unsent order opens if it has one. Rows: «الناقص عندك» on top, «باقي أصناف المورد» below, each with a tick, «عندك · الأدنى · الأقصى», «اقتراح: اطلب N» and a digits-only box. «احفظ وكمّل بعدين» saves and closes; «ابعت على واتساب» is in the same screen. The old new-order dialog is gone.
- One reviewer (senior-frontend) checked it; fixes made: re-check for an open order before making a new one, stale supplier loads dropped, warn again after new changes, 0 unticks, a note after «Try again».
- Tests: web.tests.CatalogueTests + web.test_back_office OK. The full suite was not run after the fixes (web + inventory ran before: only the unused-strings test failed, now fixed).
- Live data untouched: SAGEDshops's order (9 items, unsent) left as it was.

## Next step
Build **the supplier's items in one big screen** (BACKLOG: "Supplier's items: one big screen"; Saged agreed the plan, chose option 1): every item shown, no drop-down; the supplier's items ticked green with «أساسي»/«احتياطي»; search on top filters the same list; red «ناقص» mark; ticking an item that has a main supplier makes this one its backup; button «خليه الأساسي». Files: `v2/web/static/js/orders.js` (supplier-items dialog ~line 1045), `_order_dialogs.html`. One reviewer. Also: Saged should try the new order screen; run the full suite once.

## Open questions
- Show stock in boxes, not pieces, in the order screen (waits for phase 2: «العلبة فيها كام؟»).
- Side-bar count on «طلبات الشراء» still adds short items with no supplier: keep or drop?
- Not done from the review: the "have" numbers come from page load (old if the page stays open long).
- Supplier phone shows raw (201002345678) in the order screen: unknown if Saged wants it formatted.
- Inventory phase 2 (data model) still waits for the full panel.
