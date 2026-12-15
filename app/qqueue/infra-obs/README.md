# Infra and observability pack (Q64 to Q83)

Local, beta-ready placeholder pack for GOAT AI infrastructure and
observability. Plain Node, zero dependencies, no live calls.

Nothing here provisions a host, spends money, or holds a secret. Every
value that needs a host, an account, spend or a secret is the literal
string `PLACEHOLDER`, and `npm run check` lists those blockers by name.
Secrets, when the owner approves them, go through the Secure Vault flow
only.

## Run

```bash
npm test
npm run check
```

## Layout

- `src/spec.mjs` Q64 host spec, Q65 CI images and release model, Q66
  tunnel decision, Q70 preview environments, Q71 supply chain gates,
  Q72 edge checklist, beta blocker gate.
- `src/telegram-webhook.mjs` Q67 webhook placeholder handler, kill
  switch, fan-out plan.
- `src/queue.mjs` Q68 job queue contract (idempotency, backoff,
  dead-letter) plus the Postgres-first decision record.
- `src/read-models.mjs` Q69 per-tier read models fenced by release delay.
- `src/ops.mjs` Q73 R2 hygiene, Q74 board watchdog (slot and semantic),
  Q75 recovery targets, Q76 performance budget, Q77 vendor exit.
- `src/observability.mjs` Q78 tracing, Q79 LLM observability and
  allowlist logging, Q80 SLOs, Q81 status page model, Q82 alerting,
  canaries and game days, Q83 FinOps.
- `docs/DECISIONS.md` the Q64 to Q83 map, placeholder decisions, and
  what needs owner approval.
- `docs/RUNBOOKS.md` one runbook per alert rule.
- `status.html` static status placeholder. History begins when real
  measurement begins; no uptime is invented.

## Honest state

Built and tested locally. Not hosted, not live, not measured. The beta
gate is the blocker list from `npm run check`, and every item on it
needs the owner (hosting, money or secrets), not more code.
