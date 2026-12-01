# HANDOFF — 2026-12-01

**Project:** Dento (v2/, Django 6.1 + PostgreSQL), live at dento-jet.vercel.app. Deploy = deploy script (commit first), then open the site in Brave.

## State now
- All committed, pushed and LIVE (last commit acd9a7d):
  - Chart «سليمة» rule + «امسح اللي على السنة» (228709b).
  - Timeline shows a 0 payment («ما اتدفعتش») to the owner / see-the-edits switch (e4645f6).
  - Plan tags: 44px tap, «✓ تمّت», rename «إلغاء»/Esc/focus back, picked plan kept after rename (297e991).
  - Test DB gets the log's monthly sections for the frozen 2026 test dates (core/test_runner.py). The live site was never at risk: deploy + daily cron keep 6 months ahead.
- Full suite: 988 tests; the only failure was fixed (the «سليمة» text was split over two lines), and the rerun of the related modules was OK.
- PARKED: overpay sentence (%TEMP%/overpay-sentence.patch), waiting for Saged. Search on any part of the name (%TEMP%/search-any-word.patch): Saged said "سيبه دلوقتي، خليه معانا" (needs a column + index → full panel).

## Next step
Saged will pick which item to start with from this list (he asked to save it, in this order as shown to him):
1. Patients who stopped midway + a WhatsApp reminder button, then sending the treatment plan on WhatsApp (B then A; explain each first).
2. Phone: Inventory can't be reached on the phone; every section must be reachable. Later, a phone preview he can open from the chat.
3. Before/after photos in the patient file.
4. Live refresh: screens update by themselves when data comes in (asked him which screen he saw stale).
5. The «all» choice on AHMED's visit ("ده هبل"): not found in the code; waiting for his screenshot.
6. Alert "voided an expense": move it from the drawer group to its own group «المصاريف»?
7. The sentence «اتاخد 300 زيادة واتحطوا رصيد للمريض»: build it, or is the amber note enough?
8. «تسجيل إجراء» from the chart with no visit can record a filling with no surfaces: waiting for his answer.
- After these: suppliers/inventory (not now, by Saged), then the dental lab.

## Open questions
- Overpay sentence: yes or drop (item 7)
- Chart procedure surfaces (item 8)
- Which screen was stale (item 4)
- «all» screenshot (item 5)
- Expense alert group (item 6)

Details for each item: docs/BACKLOG.md item 5.
