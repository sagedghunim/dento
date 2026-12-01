# Handoff (2026-12-01, evening)

**Project:** Dento clinic platform v2 (Django 6.1 + PostgreSQL in `v2/`, live at dento-jet.vercel.app).

## State now
- Fixed and live (commit b7fa6d8, deployed and checked on dento-jet): the short notes (toast) and the red alert sat *behind* any open dialog, so Save in an order showed nothing. They now move into the open dialog (`v2/web/static/js/shell.js`, `lift()`). Web tests: 206 OK.
- Inventory phase 1 is live (8253329). Phase 2 (data model) still waits for the full panel.
- I can test the live site myself: headless Brave driver (see memory `dento-test-logins`). SARA's clinic is «مركز سمايلي لطب الأسنان». Its SAGEDshops order (9 items, unsent) was left as it was.

## Next step
Build **the new order in one screen** (BACKLOG: "New order in one screen"). Saged agreed to the plan:
- Pick the supplier and the dialog grows. If that supplier has an unsent order, open it and keep adding to it.
- On top: the short items with ticks. Below: all the supplier's items.
- Each row shows «عندك», «الأدنى» (where the alert fires) and «الأقصى», then «اقتراح: اطلب N» (max − have; 13 / 15 / 50 → 37).
- Quantity boxes take digits only. No «ابدأ الطلب»: send on WhatsApp from the same screen.
- Keep Save, renamed «احفظ وكمّل بعدين». It closes the screen and the order shows as «لسه ما اتبعتش».
- Files: `v2/web/static/js/orders.js` (new order dialog ~line 639, order dialog ~280), `v2/web/templates/web/_order_dialogs.html`. The item has `threshold` (min) and `max_qty` (0 = twice the min).
- One reviewer (senior-frontend). Try it on dento-jet as SARA after deploy.

## Open questions
- Show stock in boxes, not pieces, in the order screen (waits for phase 2: «العلبة فيها كام؟»).
- Side-bar count on «طلبات الشراء» still adds short items with no supplier: keep or drop?
- Small: an order line shows the unit twice («عندك 13 امبول امبول»); the new screen replaces it.
