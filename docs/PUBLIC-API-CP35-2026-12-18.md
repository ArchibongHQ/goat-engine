# Public API design (CP-35), 18 December 2026

Built locally in `app/public-app/public-api.mjs`, wired into the
public app server under `/api/v1`. Live proof is still owed. This
note is built evidence only, and no count moves on the strict
ledger.

## What a caller gets

- Versioned REST. Every route sits under `/api/v1`, so a future
  breaking change ships as a new version and never breaks a caller
  mid-flight.
- Key auth on the backend only. A signed-in user mints a key at
  `POST /api/v1/keys`. The secret is shown once and stored only as
  a SHA-256 hash. Callers send it in the `x-api-key` header. A key
  in a URL is refused, because URLs land in logs. Five live keys
  per user, each revocable by its owner only.
- Idempotency keys. `POST /api/v1/convert` requires an
  `idempotency-key` header. The same key with the same body
  replays the stored result and charges nothing twice. The same
  key with a different body is refused with a 409, never guessed.
  Replays expire after a day and the store is bounded.
- One error envelope. Every v1 error is
  `{ error: { code, message, requestId } }`, and every v1 reply
  carries the same id in the `x-request-id` header, so a caller
  can quote it in support.
- Catalogs. `GET /api/v1/capabilities` lists each capability with
  its method, path and auth, plus the auth, idempotency, rate
  limit and error rules. `GET /api/v1/bookmakers` serves the same
  coverage data as the bookmakers page, flags and proven wording
  included. Betway stays by link.
- OpenAPI. `GET /api/v1/openapi.json` serves an OpenAPI 3.1
  document for the v1 surface, with the apiKey security scheme and
  the error envelope schema. The routes also join the app route
  table, so the existing drift check covers them.
- Rate limit headers. V1 reads and writes count under one `api`
  policy, 120 a minute per address, account and key, hashed
  before storage. Replies carry `ratelimit-limit`,
  `ratelimit-remaining` and `ratelimit-reset`. A 429 carries
  `retry-after` and the error envelope.

Convert itself reuses the existing fan-out path, so tier rules,
quota and the local-shape honesty label stay exactly as they were.
No live bookmaker call runs and no code is minted. A pass that
cannot convert gets a 403 envelope, not a silent empty result.

## Still owed

- Durable key and idempotency storage at deploy. Both stores are
  local memory today, so a restart forgets keys and replays.
- The edge or shared rate counter at deploy, behind the same
  policy.
- Live proof with a real outside caller. CP-30, the developer
  offer with SDKs and MCP, builds on this surface next.

## Tests

`app/public-app/test/public-api-cp35.test.mjs` covers hashed-at-rest
keys with revoke and the per-user cap, session-only minting with
the secret shown once, both catalogs and the OpenAPI document with
rate headers, key and idempotency refusals in the envelope,
idempotent replay with reuse refused, and envelope answers for
unknown routes and wrong methods.
