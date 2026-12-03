# Handoff (2026-12-03)

**Project:** Dento (Hamada) multi-clinic platform, v2 in `v2/`, live at https://dento-jet.vercel.app.

## State now
- Live: f56a799. Saged's final rule for the visit: once the desk's booked procedures came into the doctor's «اللي اتعمل» list (seeded), ✕ on every one never brings the booked prices back (total may be 0); a «كشف» row at 0 shows by itself when nothing is left and hides when any procedure is picked (no ✕ on it); can't finish without a procedure; owner's consultation switch untouched (a booked كشف still comes back at its price).
- New column `scheduling_appointment.booked_seeded` (migration 0014, backfilled); money no longer reads audit_change.
- A finished seeded visit edited from the file can't lose its last procedure (409 last_procedure).
- Panel + chief judge APPROVE. Full suite green.
- Earlier live and still untried by Saged: a569efa (alerts: one removal request per line), b5917dd (booked procedures come in as records).
- Local PostgreSQL was stopped; started with `v2\scripts\pg.ps1 start` (tests fail with "connection timeout" when it is down).

## Next step
- Ask Saged to try on dento-jet: SARA books braces + scaling → AHMED opens the visit (both listed, each with ✕) → ✕ both (total 0, «كشف» shows) → pick one (كشف goes, only its price). Also HAMADA approves two alerts in a row.
- Deferred tests (chief judge, earlier): main service that is a price-list procedure; duplicate procedure summed to qty 2; owner opening a doctor's visit (no seed); doctor without money.view sees the «كشف» row with no price.
- Then the receive-button leftovers in BACKLOG («خازوق» result, blind receive in the orders list).

## Open questions
- Receive-button leftovers (BACKLOG)
- WhatsApp packages through Kapso (BACKLOG, idea)
- scheduling TodayTests flaky once
