# auth — Clerk local stub

No live Clerk account, keys, or network calls. Local-only foundation:

- `principalFromClaims` maps Clerk session claims to `{id, tier, roles}`,
  fail-closed. Tier (`free_trial/jjc/obong_owo/odogwu`, matching `app/db`)
  and role (`viewer/operator/admin`, matching `app/admin`) read from
  server-set `publicMetadata` only — never client-writable `unsafeMetadata`.
- `createStubVerifier` gives admin/API the injected `verify(token)` interface.
- Webhook mock: Svix signature verification (Clerk's scheme), 5-minute
  replay window, dedupe by `svix-id`, `user.created/updated/deleted`
  dispatched to an injected store.

Live wiring later: Clerk account + JWKS verification + `CLERK_WEBHOOK_SECRET`
via Secure Vault. Claims shape unchanged.

## Clerk session verification and Telegram link (16 Dec 2026)

`src/clerk-session.js` verifies Clerk session JWTs: RS256 against the
issuer JWKS with cache and one forced refresh on unknown kid, issuer,
expiry, not-before and authorized-party checks, org role mapping, and
admin refused without a verified second factor (Clerk `fva` claim).
Unconfigured fails closed with zero network. `authReadiness(env)` names
missing env slots only and states the MFA and passkey plan gate.

Live step, owner with coordinator: set `CLERK_ISSUER_URL` (or the
publishable key), `CLERK_AUTHORIZED_PARTIES`, and add a Clerk JWT
template claim mapping public metadata to `publicMetadata`, because
Clerk default session tokens do not carry it. Then verify one real
sign-in, one admin MFA sign-in, and one expired token. OTP pause rule
applies to any browser sign-in during that proof.

`src/telegram-link.js` issues single-use 10 minute link tokens, hashed
at rest, one Telegram id per account. The public app wires the same
flow over HTTP with the local store.
