# Handoff (2026-12-01, night)

**Project:** Dento clinic platform v2 (Django 6.1 + PostgreSQL in `v2/`, live at dento-jet.vercel.app).

## State now
- The big «أصنافه» screen (ticks, أساسي/احتياطي, «خليه الأساسي», API `backup_item_ids`) is live (1b2206f). Saged now wants it OUT of the UI but the code kept, so it can come back on request (memory: main-backup-screen-parked).
- Saged gave the "last change" for suppliers and settled every question. His full words and answers are in `docs/BACKLOG.md` → "Supplier row + order screen rework" (with a SETTLED line). Decisions: 3 lines dated 2026-12-01 in `docs/DECISIONS.md`.
- Laptop copy (8002) has a stopped test supplier «مورد احتياطي تجربة». Live data untouched.

## Next step
Build the rework (plan already OK'd by Saged, no need to ask again):
1. Supplier row: remove «أصنافه» (`data-supplier-items`) and «ضيف أصناف» (`data-supplier-add`) buttons (`v2/web/static/js/orders.js` ~lines 885-899). Keep the big-screen JS, template and API. Items are added/removed through «تعديل». «الحساب» unchanged.
2. New «اطلب الناقص» button: no screen; one-line confirm «هتبعت لـ <name> N أصناف؟» ابعت / لأ; then WhatsApp with his short items at the suggested quantities («اقتراح: اطلب N»).
3. «اطلب منه» screen (orders.js ~line 275, `[data-order-rows]`, `data-rows="short"/"rest"`; `_order_dialogs.html`): drop the two sections and the "30 صنف" line; everything open (fix: the rest of his items would not open); chips under the supplier's number «الكل» · «الناقص» · «متوفر» (opens on «الكل») + a search icon that opens a search bar; counter at the top far left «هتطلب من <name> · N أصناف».
4. New strings in `_strings.html` + django.po (polib, compile); CatalogueTests.
5. One reviewer (senior-frontend), full suite, commit, deploy (script in docs/OPS.md), check live as SARA, open dento-jet in Brave.

## Open questions
- «متوفر» as the third chip name (he said «المكتمل»/«الكامل»; confirm with him).
- Put «اختار الكل» back? (big screen, parked)
- Side-bar count on «طلبات الشراء» includes short items with no supplier: keep or drop?
- Supplier phone shows raw (201002345678): format it?
- Inventory phase 2 (data model) waits for the full panel.
