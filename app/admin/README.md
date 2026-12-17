# GOAT AI admin skeleton (Phase 1 foundations, Slice C)

Zone-5 admin surface, local/staging only. No live auth provider, no accounts,
no spend, no subscriber data. `verify(token)` is injected (mock in tests;
Clerk + Headscale in Slice D). Destination: `app/admin/` in goat-engine.

- `src/handler.js` — auth + role check on **every** route, before route
  matching (no enumeration); viewer < operator < admin; CSRF on toggles;
  auth-failure rate limit; security headers; 4 KB body cap.
- `src/kill-switches.js` — registry (bundle/feature/provider/bookmaker).
  `publisherKillSwitch()` returns the live `{enabled}` object the Slice A
  publisher reads; `bundleServingAllowed()` gates serving. Unbuilt
  conversion/payments/LLM/provider surfaces default engaged (fail-closed).
- `src/costs.js` — cost-vs-cap dashboard stub, labelled `stub: true`,
  warn ≥80%, breach ≥100% + alert stub. No provider billing calls.
- `GET /admin/conversion/pairs` (operator) serves the CP-38 pair
  dashboard from injected `pairTelemetry` (the conversion ops summary):
  JSON by default, `?format=html` for the escaped HTML section. Auth and
  role checks run before it like every route. Unwired or throwing
  telemetry returns a plain 503, never a fake empty board or error text.
- `src/audit.js` — append-only audit stub; tokens/CSRF stripped by construction.

Tests: `node --test` (10/10). Every-route unauthenticated/bad-token/no-role
rejection is proven by iterating `ROUTES`.
