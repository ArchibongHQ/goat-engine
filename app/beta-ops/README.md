# beta-ops: local beta operations pack

Local only, no dependencies, no live calls, no secrets. Everything here is a
placeholder or skeleton that beta wiring replaces piece by piece. Nothing in
this folder proves a live service.

## What is inside

- `src/routes.mjs` plus `src/catalogue.mjs`: internal route list and the
  OpenAPI 3.1 shaped catalogue generated from it (Q109). Run
  `npm run catalogue
npm run scan
npm run drill
npm run setup` to regenerate `openapi.json`. Listing a route does not
  mean the route is live.
- `src/security-headers.mjs`: security response headers and a validator that
  fails a deploy missing any of them (Q56).
- `src/eval.mjs` plus `eval/pidgin-test-set.json`: eval harness skeleton with
  intent scoring, the 95 percent money-intent bar and numeric grounding
  checks (Q45). Seed set is 20 cases; target is 300+ reviewed cases.
- `src/scorecard.mjs`: beta exit scorecard generator (Q12). Missing metrics
  are unknown and block exit.
- `docs/INCIDENT-PACK.md`: severity levels, first-30-minutes steps, templates (Q62).
- `docs/RELEASE-CHECKLIST.md`: release gates and device matrix (Q108).
- `docs/VENDOR-EXIT-TABLE.md`: export path and swap candidate per vendor (Q77).
- `docs/DEFINITION-OF-DONE.md`: Ready and Done checklists (Q100).
- `src/ops-security.mjs`: ops and security pack, slice 7. Redaction,
  rate limit, queue lanes, encrypted backup drill, R2 presign, scans,
  metrics, SLO, DORA, registers. Map: `docs/OPS-SECURITY.md`.
- `docs/SECURITY-CHECKLIST-27.md`: 27-point evidence for the local build.
- `status.html`: static status page placeholder, hosted externally at deploy (Q81).

## Run

```bash
npm test
npm run catalogue
npm run scan
npm run drill
npm run setup
```

Node 20 or newer. Tests use the built-in node test runner only.
