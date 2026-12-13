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
