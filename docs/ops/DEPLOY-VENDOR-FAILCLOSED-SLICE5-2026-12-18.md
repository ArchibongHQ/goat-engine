# Deploy and vendor readiness, slice 5, 18 Dec 2026

No spend, no login, no buy. Domain and host purchase stay held
until the owner says buy. This note records what was checked
without buying, what was fixed, and what still needs the owner.

## Checked, already sound

- Image and compose: non-root user, staging default, read-only
  root filesystem, app-data volume, healthcheck on /health,
  stop grace covers the drain, admin never a public service,
  no secret values in either file. The config validator passes
  for local-beta and refuses a public target while security.txt
  carries the placeholder contact. That refusal is correct: a
  real monitored mailbox needs the bought domain.
- Env inventory: every env name read by shipped app source (68
  names) is listed in deploy/DEPLOY.md, names only. Production
  boot refuses when a required slot is missing or placeholder
  shaped. Staging refuses simulate, local-only names and live
  shaped keys.
- Health: localhost app answers /health ok true, local-beta
  mode, money false. Admin stays down without its password
  hash. Down is the safe state.
- Supervisor: scripts/localhost-supervisor.sh restarts the app
  3 seconds after a crash and keeps retrying admin only when a
  hash is present. It was running at check time.
- Backup: daily R2 backup job exists for run data and repo
  bundle. App state backup to R2 and the restore drill on the
  host are buy-day wiring, listed in deploy/DEPLOY.md.
- Fresh-boot proof: node deploy/proof-local.mjs passed end to
  end, including backup, restore, torn copy refused at boot,
  rollback to the previous good copy, and clean SIGTERM exits.
- Keys absent, probed one vendor at a time with a failing
  network stub: Resend, Upstash, Sentry, R2, Umami, Clerk,
  Neon and Paystack all settle as placeholder or refused
  shapes with zero network. Malformed values (bad DSN, bad
  endpoint, bad URL) settle as malformed_configuration.

## Fixed in this slice

Three configured-vendor paths broke the shared contract that a
vendor failure settles as a vendor-error shape, never a throw,
and that every vendor call is time bounded:

1. AI chat, direct Gemini and DeepSeek routes, threw on network
   failure, vendor HTTP errors and empty replies. The helper
   route already returned a shape. Now all routes settle the
   same way, status kept, client errors still unmasked, the
   DeepSeek fallback still only on vendor-side failure.
2. Neon client had no timeout and threw on HTTP failure. Now
   bounded at 10 seconds and settles vendor-error. Callers
   already treat ok false as a hard failure, so nothing looks
   saved when it was not.
3. Flutterwave second rail had no timeout and threw on network
   failure. Now bounded at 15 seconds like the other rails.
   Initialize settles failed; verify settles unknown so the
   poller retries instead of marking a paid checkout failed.

Tests: new deploy-vendor-failclosed-slice5 test file, one new
Neon timeout test, and two existing tests updated where they
asserted the old throw contract, each with the reason recorded.

## Not proven, needs buy day or owner keys

Docker image build (no Docker on this VM), container on the
host, public TLS, DNS, real phone, Paystack and Telegram
webhooks from the public URL, live vendor calls with real
keys, app state dump to R2 from the host volume, rollback
drill in Coolify. None of these can pass before purchase and
key entry, and none is claimed here.
