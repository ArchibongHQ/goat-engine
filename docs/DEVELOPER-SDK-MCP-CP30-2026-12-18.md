# Developer SDK and MCP (CP-30), 18 December 2026

Built locally in `app/public-app/developer-sdk.mjs` over the CP-35
public API. This is built evidence only. Nothing is published,
nothing is sellable, and no count moves on the strict ledger.

## Why it is not live yet

CP-35 keys and idempotency records live in local memory until
durable deploy storage lands. A restart forgets both. Selling or
publishing an SDK against that would break the first outside
developer who tried it. Live proof with a real outside caller,
credits and limits clear in under 10 minutes from docs, is still
owed for AT-CP-30.

## What a developer gets locally

- A small JavaScript client with three calls: `capabilities()`,
  `bookmakers()` and `convert(payload, { idempotencyKey })`.
- The key goes in the `x-api-key` header only. A base URL with a
  query or credentials is refused, and plain http is refused
  outside localhost, so a key never crosses the wire in clear text
  or lands in a logged URL.
- Convert always sends an `idempotency-key`. The caller can pass a
  stable one per order; otherwise the client generates one. A
  retry replays the stored result and charges nothing twice.
- Errors come back as a typed `DeveloperApiError` with the status,
  code, message and request id from the CP-35 envelope. The key
  never appears in an error message.
- Replies carry the request id and the remaining rate limit, so a
  caller can quote one in support and pace itself with the other.

## What an agent gets locally

The same module exposes an MCP handler with three tools:
`capabilities`, `bookmakers` and `convert`. The convert tool takes
a stable idempotency key for the same retry reason. No tool mints
keys or touches account settings. The initialize reply states the
local, not live status in plain words, and tool errors return the
envelope code and request id without the key.

## Still owed

- Durable key and idempotency storage at deploy, from CP-35.
- A published package and a hosted MCP endpoint, after deploy.
- Live proof: an outside developer converts with a key in under
  10 minutes from docs, with credits, limits and the failed target
  no-charge rule shown working.

## Tests

`app/public-app/test/developer-sdk-cp30.test.mjs` covers header
only key and idempotency handling with a generated key when none
is passed, refusal of plain http off localhost and of keyless
convert, the typed error envelope with no key leak, and the MCP
initialize, tools list and tools call paths including unknown
tool and unknown method answers.
