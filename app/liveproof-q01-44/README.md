# Live-proof harnesses Q01 to Q44

Checklist Section E, Q01 to Q44 (direction, money, data). Local only:
no vendor calls, no secrets, no money, no Neon call. Each harness
proves the logic on fake fixtures and names the exact live gate
(counsel, keys, users, spend) that still blocks live proof.

Run: `node --test --test-concurrency=1 test/*.test.mjs` (14 tests).

Harnesses in `src/index.mjs`, reusing `app/qqueue/direction` and
`app/qqueue/money-data` primitives:

- Q01 country allowlist, fails closed at signup and checkout.
- Q05 DeepSeek fallback PII strip with proof log, residual fails closed.
- Q06 template routing log, hash chained, template share measured.
- Q07 and Q40 backup restore drill, encrypted snapshot round-trip in a
  temp folder, checksum and row counts verified, 25h age alert.
- Q09 claims policy checker for public copy.
- Q10 ledger fingerprint timing proof, publish before kickoff or refused.
- Q14 harm UI rules as a checkable spec.
- Q15 missed-board credit job, idempotent, audit plus message per credit.
- Q22 billing audit trail user view and cancellation proof.
- Q23 reconciliation poller logic on `fixtures/fake-payments.json`.
- Q35 RLS cross-user simulator plus generated `fixtures/rls.sql`.
- Q36 quota ledger atomicity and idempotency under concurrency.
- Q38 fixture lookup aliases, trigram match, entitlement inside query.

`Q01_44` in `src/index.mjs` is the registry: every item Q01 to Q44
with ready or gated status, the local proof, and the exact live gate.
Ready means the local harness proves the logic today. It does not mean
live. Live proof still needs the named gate opened by a human.
