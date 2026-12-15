# Platform stubs

Pure JS ESM, deterministic, no dependencies. Run tests with `node --test`.

These are local stubs only. Nothing here touches a network, a real
credential, a bookmaker login, or a stake.

- `src/auth.js` - in-memory session stub. Deterministic `stub-session-<n>`
  tokens, expiry exclusive, revoke supported. Credential-shaped fields
  (password, secret, token, api key) are rejected, never stored. Tiers:
  `free_trial`, `jjc`, `obong_owo`, `odogwu`.
- `src/billing.js` - entitlement stub with webhook-only success. Starting
  checkout and any client-side "paid" claim grant nothing. Only a
  signature-verified `charge.success` webhook matching the pending
  checkout on reference, amount, and currency grants entitlement.
  Signature verification is injected and fails closed by default.
  Webhook replays are idempotent.
- `src/quota.js` - synchronous check-and-charge counter per user.
- `src/conversion.js` - equivalent-only conversion, always flagged.
  Quota is charged before validation, so any attempt that starts counts,
  success or failure; an exhausted quota starts no attempt and charges
  nothing. A leg with no mapping, or a mapping not marked equivalent,
  is flagged per leg and blocks the result. Nothing is silently
  substituted. Success returns a deterministic `STUB-` share code with
  `status: stub_not_booked`, `network: false`, `login: false`,
  `stakePlaced: false`. Stake and credential fields are rejected.
- `src/tool-policy.js` - typed tool policy guardrails. Deny by default:
  only registered tools, only declared fields, only declared types
  (`string`, `number`, `boolean`, `string[]`). `money`, `stake`, and
  `external` effects are never authorised. Credential-shaped fields
  cannot be declared. Write tools need a principal; `minTier` gates by
  tier.

Time is always injected (`now`, `occurredAt`); there is no wall clock or
randomness, so every result is reproducible in tests.
