# Conversion adapter framework (local stub)

Phase 1 foundations. No live bookmaker calls, no accounts, no spend,
no subscriber data. Live adapters are a later phase gated on
counsel/ToS clearance.

What is here:

- `src/mapping.js` — versioned equivalent-market mapping table.
  Exact/equivalent markets only, always flagged; a market with no
  equivalent is refused, never silently substituted.
- `src/adapter.js` — adapter registry. Foundations phase accepts
  only `local-stub`, `logged-out` adapters; credentials are refused
  at registration. Stub adapters never fabricate a booking code.
- `src/service.js` — conversion service. Quota charged on **any**
  attempt (complete, partial or failed), charged before the attempt;
  quota-exhausted refusal is the only uncharged path; idempotency
  key prevents double-charge on retry. Legs run sequentially with a
  minimum human-pace delay. Every result is flagged
  (`equivalent-market`, `odds-may-differ`, `market-unavailable`,
  `not-equivalent`, …) and `code` is always `null` in this phase.

- `src/spike.js` — offline conversion spike (Promise 5, 18, 24):
  synthetic pair fixtures with converted and skipped assertions,
  a pollable multi-book fan-out job with one quota charge and a
  per-target time budget, and bookmaker wall health derived only
  from canary records. Synthetic fixtures prove mapping logic, not
  a live route. Proven wording stays 8 bookies plus Betway by link.

- `src/ops.js` - short-life cache and pair telemetry (CP-37, CP-38).
  Same code inside 30 minutes books once and charges nothing, with
  odds age on the result. Failed results are never cached. Every
  direction attempt logs request id, pair, leg counts, skipped
  reasons, latency and failure class. The pair summary shows success
  rate per route, and three straight failures on one route fire the
  alert callback once per streak. Counts and flags only, no user
  ids, codes or legs in telemetry.

Design notes: `docs/DESIGN.md`. Tests: `node --test` (zero deps).
