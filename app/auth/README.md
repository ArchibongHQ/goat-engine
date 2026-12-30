# auth: Clerk

Local foundation, plus a live development instance proven through the
Backend API on 18 Dec 2026 (see the proof section below). No key value
lives in this repo.

- `principalFromClaims` maps Clerk session claims to `{id, tier, roles}`,
  fail-closed. Tier (`free_trial/jjc/obong_owo/odogwu`, matching `app/db`)
  and role (`viewer/operator/admin`, matching `app/admin`) read from
  server-set `publicMetadata` only, never client-writable `unsafeMetadata`.
- `createStubVerifier` gives admin/API the injected `verify(token)` interface.
- Webhook mock: Svix signature verification (Clerk's scheme), 5-minute
  replay window, dedupe by `svix-id`, `user.created/updated/deleted`
  dispatched to an injected store.

Live wiring still owed: publishable key value in local env,
`CLERK_WEBHOOK_SECRET` via Secure Vault, and the dashboard settings
below. Claims shape unchanged.

## Clerk session verification and Telegram link (16 Dec 2026)

`src/clerk-session.js` verifies Clerk session JWTs: RS256 against the
issuer JWKS with cache and one forced refresh on unknown kid, issuer,
expiry, not-before and authorized-party checks, org role mapping, and
admin refused without a verified second factor (Clerk `fva` claim).
Unconfigured fails closed with zero network. `authReadiness(env)` names
missing env slots only and states the MFA and passkey plan gate.

Live step, owner with coordinator: set `CLERK_ISSUER_URL` (or the
publishable key), `CLERK_AUTHORIZED_PARTIES`, and add the session token
claim below, because Clerk default session tokens do not carry public
metadata. Then verify one real sign-in, one admin MFA sign-in, and one
expired token. OTP pause rule applies to any browser sign-in during
that proof.

## Live proof and dashboard-only settings (18 Dec 2026)

Proven through the Backend API with the registered secret key, values
never printed: `GET /v1/users/count` 200, total 0; `GET /v1/instance`
200, development instance `ins_3NQXmLryys6pn8vxpeQppgSm4zV`, allowed
origins unset; `GET /v1/jwt_templates` 200, empty list;
`GET /v1/instance/organization_settings` 200, organizations disabled;
`GET /v1/oauth_applications` 200, empty. That last list is OAuth apps
this instance issues to other apps. It says nothing about social
sign-in providers.

The Backend API exposes none of the settings below, and the instance
response carries no publishable key. Each one is a dashboard step for
the owner, or a browser task acting for the owner:

1. Publishable key: Dashboard, API keys, Quick Copy. Put the value in
   local env only, as `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` in
   `app/apps/web/.env.local` and the app env file. The code side is
   already wired: `ClerkProvider` and `clerkMiddleware` in
   `app/apps/web`, env slots in `app/.env.example` and
   `app/apps/web/.env.example`, and issuer decoding from the
   publishable key in `src/clerk-session.js`. The publishable key is
   public by design. The secret key stays in the vault.
2. Social sign-in: Dashboard, SSO connections (older label: User &
   Authentication, Social Connections). Add Google, Apple, Facebook
   and X, each enabled for sign-up and sign-in. A development
   instance uses Clerk shared credentials, so no developer keys are
   needed yet. Production needs custom credentials for each.
3. Phone and username on, password and email code off (owner
   decision 18 Dec 2026, superseding social-only): Dashboard, User &
   Authentication, Email, phone, username. Keep phone number and
   username sign-in on. Turn off password sign-in and email
   verification code sign-in. Keep email address collection on,
   because social accounts supply it. No KYC at all, unchanged.
4. Session token claim: Dashboard, Sessions, Customize session token,
   Edit. Add `{"publicMetadata": "{{user.public_metadata}}"}` and
   save. This is not a named JWT template. The verifier reads the
   session token, so the claim belongs there. The empty JWT template
   list above is expected and needs no template.

After those four steps, read the Frontend API environment endpoint
derived from the publishable key to prove the enabled providers, then
run one real Google sign-in in the browser. OTP pause rule applies.

`src/telegram-link.js` issues single-use 10 minute link tokens, hashed
at rest, one Telegram id per account. The public app wires the same
flow over HTTP with the local store.

## Sign-in routes and env names

The web app has dedicated routes for browser proof: `/sign-in` and
`/sign-up` in `app/apps/web/app/`, wired through `ClerkProvider`
`signInUrl` and `signUpUrl` in the root layout. The provider and
middleware run only when Clerk is configured; unconfigured pages
render plainly and the routes refuse by missing slot name.
Env names, values in local env or the vault only: `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` and
`CLERK_SECRET_KEY` (required), `CLERK_WEBHOOK_SECRET` (webhooks),
`CLERK_ISSUER_URL` (optional when the publishable key is set, the
issuer host decodes from it), and `CLERK_AUTHORIZED_PARTIES` (comma
list of frontend origins; a token carrying `azp` fails closed when
this is unset). A new social, phone or username user has empty
`publicMetadata` until the server sets tier and role, so the session
claim then reads tier null and no roles. That is the fail-closed
default, not a sign-in failure.
