# Live-proof promises (checklist section D)

Local contracts for the 28 PRD promises, ready to prove live, none live-proven yet.
No live bookmaker calls, no booking, no invented data. Fixtures are synthetic.

- `promises.mjs`: typed tool contracts (build, split, swap, explain, convert,
  reshape, import, typed picks, multi-convert, research), confirm cards whose
  SHA-256 hash binds tool plus exact args (tamper, expiry and replay refused),
  quota charged on attempt before work including failures (schema refusal and
  quota-exhausted charge nothing, idempotency key stops double charge), honest
  deferral labels for live scores (7), strategy search (12) and community (20),
  and the `PROMISES` registry: ready or gated plus blocker per promise.
- `fixtures.json`: synthetic bundle legs, fixtures, mapping entries, ledger.
- `promises.test.mjs`: one test per promise plus the shared contract.

Run: `node --test --test-concurrency=1 promises.test.mjs`

Reuse: quota ledger and mapping table come from `app/conversion/src/`, not copied.
State is in memory; Neon tables and a signed server secret are the deploy upgrade.
