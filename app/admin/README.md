# GOAT AI admin skeleton (Phase 1 foundations, Slice C)

> Stop-fix marker, 23 December 2026: this admin skeleton is not the admin surface. The canonical admin surface is `app/admin-ui/`, God Mode, under C-04 in `docs/canonical-decisions-2026-12-23.md`. Its pair dashboard route and kill switch registry shape port into God Mode, then this skeleton archives after the port check. Do not fix or prove operator actions here. Nothing is deleted by this marker.

Zone-5 admin surface, local/staging only. No live auth provider, no accounts,
no spend, no subscriber data. `verify(token)` is injected (mock in tests;
Clerk + Headscale in Slice D). Destination: `app/admin/` in goat-engine.

- `src/handler.js` — auth + role check on **every** route, before route
  matching (no enumeration); viewer < operator < admin; CSRF on toggles;
  auth-failure rate limit; security headers; 4 KB body cap.
- `src/kill-switches.js` — registry (bundle/feature/provider/bookmaker).
  `publisherKillSwitch()` returns the live `{enabled}` object the Slice A
  publisher reads; `bundleServingAllowed()` gates serving. Names and
  defaults come from `../support/src/kill-switches.mjs`; built surfaces
  default open and unknown names read engaged.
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
