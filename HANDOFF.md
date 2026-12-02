# Handoff (2026-12-02)

**Project:** Dento (Hamada) multi-clinic platform, v2 in `v2/`, live at https://dento-jet.vercel.app.

## State now
- Live: a569efa (alerts approve works for every request: one removal request per line; finish message says what's missing) and b5917dd (booked procedures come into the doctor's «اللي اتعمل» list with ✕). Full suite 998 OK.
- b5917dd details: `clinical/services.py seed_booked`, called on the visit page when the visit's own doctor opens it in the room. Once per visit (audit row `visit.booked_seed`), all or nothing, list price, a package session is used (✕ returns it). Full panel approved.
- Saged has not tried these yet on dento-jet.

## Next step
- Ask Saged to try with AHMED: desk books a few procedures → doctor opens the visit → ✕ one → finish. And HAMADA approves two alerts in a row.
- Deferred tests (chief judge): main service that is a price-list procedure; duplicate procedure summed to qty 2; owner opening a doctor's visit (no seed).
- Then the receive-button leftovers in BACKLOG (the button itself is built and live; left: tell Saged the «خازوق» result, blind receive in the orders list?).

## Open questions
- Receive-button leftovers: «خازوق» answer + blind receive in the orders list (BACKLOG)
- Remove-all brings booked prices back: confirm with Saged it's wanted (BACKLOG)
- scheduling TodayTests flaky once (passed alone and in the last full run)
