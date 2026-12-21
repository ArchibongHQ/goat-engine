# Live-proof harness, public app core (Section B)

Local fake-vendor HTTP stubs plus the real integration points they
exercise, so each Section B core item can go live by swapping env
values only. No real keys, calls or money. A non-loopback vendor call
is refused unless `GOAT_ALLOW_LIVE_VENDORS=1` is set on purpose.

Run: `node --test --test-concurrency=1 test/*.test.mjs` (23 tests)

- `liveproof.mjs`: production env validation (fail closed), vendor
  clients with env base URLs (Clerk, Neon, Paystack, Bachs, Gemini
  with DeepSeek fallback, Telegram), webhook signature verification
  (Paystack HMAC SHA512, Bachs HMAC SHA256 assumed, Clerk Svix,
  Telegram secret token), replay-guarded webhook processor that
  grants entitlement once, Telegram link tokens and parity snapshot.
- `session-auth.mjs`: session-auth guard for the Challenge, Code Hub
  and Rewards write routes. Identity comes from the verified session
  only; a body identity field that disagrees rejects 403, no or broken
  session rejects 401 or 503, handler never runs on rejection. Proven
  in `test/session-auth.test.mjs`, including through the real Clerk
  client against the fake vendor. Coordinator wiring is still pending:
  in each guarded route call `guard.authorizeWrite({ method, path,
  headers, body })`, return its status and error when not ok, and pass
  `auth.body` downstream instead of the raw body.
- `fake-vendors.mjs`: loopback HTTP stubs in vendor shapes. Refuses
  any credential that does not look fake. Emits signed webhooks.
- `test/e2e.test.mjs`: real public app server end to end. Register
  18+, sign in and out, checkout, signed webhook, entitlement, chat
  gate, Challenge, Code Hub, Rewards, board tier fence.

## Exact live gate per item

| Item | State | Exact live gate |
| --- | --- | --- |
| Home, prices, delays, quotas | ready | None in code. Deploy host plus domain only. Prices are the decided set, served from `PRICES` and tier policy. |
| Register 18+ | gated | Clerk live keys in Secure Vault, publishable key in the page, `assertEnv` called at server start, local auth route retired or kept behind a non-production flag. |
| Sign in and out | gated | Clerk session verification wired into `server.mjs` auth check (client and revoke proven here against the stub), Svix webhook secret set for user events. |
| Payments placeholder | gated | Paystack live secret plus webhook URL registered in the Paystack dashboard, webhook processor wired to the entitlement store, simulate-success route removed or hard-disabled in production. Bachs additionally needs its checkout and webhook contract confirmed from account docs; the SHA256 header shape here is assumed, not confirmed. |
| Local DB | gated | Neon project, migration applied, RLS proven with a non-owner role, `DATABASE_URL` with `sslmode=require` in Secure Vault. Neon SQL-over-HTTP client proven here; schema and RLS are not in this slice. |
| Challenge | gated | Guard built and proven in `session-auth.mjs`; coordinator must wire it into submit so userId comes from the verified session. Until wired, submit takes `userId` from the request body and entries are spoofable. Prize fulfilment stays behind its budget gate. |
| Code Hub | gated | Same guard covers submit and report; coordinator wiring pending, submitterId and reporterId come from the body until then. Moderation queue wiring is a later slice. |
| Rewards | gated | Same guard covers earn; coordinator wiring pending, userId comes from the body until then. Redeem fulfilment and expiry policy need owner sign-off before live balances exist. |
| Chat billing before AI | gated | Gemini key in Secure Vault, DeepSeek fallback key, quota metering persisted in Neon. Billing-before-AI and delay gates proven here with zero vendor calls when unentitled. |
| Board feed wiring | ready locally, gated live | Signed bundle consumer (Q43) or a read-only board directory on the deploy host, refreshed by the daily run. Tier fence proven: anonymous reads get no code, a Free Trial account gets the 3 odds slip code one time only, and every other code needs paid entitlement, missing board is honest empty. |
| Telegram parity | gated | Bot token and webhook secret in Secure Vault, webhook URL registered with Telegram, link token store persisted in Neon, bot process deployed. Link, secret check, parity snapshot and send shape proven here against the stub. |

## Known wiring gaps this harness does not hide

- `app/public-app/server.mjs` does not yet call `assertEnv`, the
  clients in `liveproof.mjs`, or the webhook processor. Its vendor
  adapters hardcode vendor hosts with no base URL override. Swapping
  them for these clients is the deploy wiring step, outside this
  slice ownership.
- `POST /api/payments/simulate-success` is unauthenticated locally by
  design. It must not exist in production; `validateEnv` refuses the
  simulate flag in production, but the route itself still needs the
  production guard in `server.mjs`.
- Challenge, Code Hub and Rewards write routes are unauthenticated
  locally until the coordinator wires `session-auth.mjs` into the
  shared server (see table). The guard is proven standalone; it is not
  live in the server yet. Do not expose the routes publicly as they
  stand.
