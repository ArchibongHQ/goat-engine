# API layer (local foundations)

One read path for web + Telegram over the signed bundle consumer
(`app/bundle-bridge/`). Local only: no live accounts, server, or keys.

- `src/service.js` — `createApi({getEnvelope, publicKeyPem, now})` →
  `today(auth)`, `fixture(auth, id)`, `slips(auth)`. Auth required;
  envelope verified before any read; tampered/missing bundle fails
  closed as `unavailable`; freshness (fresh/stale + user message)
  attached to every response.
- `src/web.js` — framework-free `GET /api/today|slips|fixture/:id`
  → `{statusCode, body}` (401/404/405/503). Mount in Next route
  handlers when live wiring lands (Clerk auth supplies `auth.userId`).
- `src/telegram.js` — `/today`, `/slips` plain-text over the same
  service. Bot billing gate stays in `app/bot/`.

Tests: `node --test api/test/` from `app/`.
