# Handoff (2026-12-01)

**Project:** Dento clinic platform v2 (Django 6.1 + PostgreSQL in `v2/`, live at dento-jet.vercel.app).

## State now
- Inventory/suppliers simplify, phase 1 is DONE and live (commit 8253329, deployed):
  - The item edit has no supplier part.
  - The orders page shows orders only.
  - Each supplier row has «أصنافه» and «ضيف أصناف (n ناقصين)», with ticks, «اختار الكل» and a «ظاهر n · اخترت n» line.
  - «وقفنا التعامل معاه» / «رجّعه تاني» replace the active tick.
- Full suite: 988 tests OK on PostgreSQL. senior-frontend reviewed it; its two fixes are in.
- Saged has not tried phase 1 yet.
- The laptop copy (127.0.0.1:8002) has a test supplier «مورد تجربة» holding all 87 items. This is local only.

## Next step
Phase 2 of the inventory simplify. It changes the data model, so it needs the full panel first (three seniors + judge, then the chief judge). Saged's words are in BACKLOG ("Simplify inventory/suppliers"); the rules are in DECISIONS (grep `2026-12-01`).
1. «الوحدة» becomes a pick list. For a box, ask «العلبة فيها كام؟» and «الحتة بتتستخدم كام مرة؟», both as number pick lists. Stock is shown in «حتة» ("٤ علب (٨٠ حتة)"), and multi-use items are counted in uses.
2. Remove allow_negative and never refuse a use. When stock goes below zero, alert the owner and the desk to recount, naming who counted last. The switch is ON by default.
3. Fixed order only on tap: show the whole order plus what is short, with ticks that light up. The desk confirms every order.
4. Per-doctor consumption report, with an owner switch for who sees it.

## Open questions
- Side-bar count on «طلبات الشراء» still adds short items with no supplier (need_count), though that list moved to Suppliers. Keep or drop it? Ask Saged.
