# Handoff (2026-12-01, late night)

**Project:** Dento clinic platform v2 (Django 6.1 + PostgreSQL in `v2/`, live at dento-jet.vercel.app).

## State now
- **Supplier's items: one big screen is live** (1b2206f, deployed, opened on dento-jet as SARA without saving). «أصنافه» lists EVERY item (his first, short first), search filters the same list, red «ناقص», green «أساسي» / amber «احتياطي», one «حفظ». «ضيف أصناف (n ناقصين)» opens the same screen with the cursor in search.
- Ticking an item with another active main supplier makes this one its backup («الأساسي: X» + «خليه الأساسي»); «خليه الأساسي» makes it main and X the backup. A new backup for an item its main didn't have puts the waiting quantity on its draft. API: PATCH supplier `backup_item_ids`.
- «اختار الكل» was removed from this screen (every item is listed; one tap could move all). Tell Saged; put back if he wants.
- One reviewer (senior-frontend): no bugs; its need_qty point was fixed.
- Tests: full suite 989 OK (before the need_qty fix); inventory + CatalogueTests 63 OK after it.
- Laptop copy (8002): restarted (it was serving old code). A test supplier «مورد احتياطي تجربة» exists there, stopped, with no items. Live data untouched.

## Next step
Saged tries the new screen and the one-screen new order on dento-jet (e.g. tick Articaine at el waly → it shows «احتياطي»). Then the remind list: inventory phase 2 (full panel), feature shortlist reminders in memory.

## Open questions
- Put «اختار الكل» back?
- An item with main A + backup C ticked at B: C is replaced (one backup only). OK?
- Show stock in boxes in the order screen (phase 2: «العلبة فيها كام؟»).
- Side-bar count on «طلبات الشراء» still adds short items with no supplier: keep or drop?
- Order screen "have" numbers come from page load.
- Supplier phone shows raw (201002345678): format it?
- Inventory phase 2 (data model) waits for the full panel.
