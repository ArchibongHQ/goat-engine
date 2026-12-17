# Deploy and vendor offline proof, second slice, 17 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was bought, deployed public,
reconnected or sent. No secret value was read or written.

## Real gaps found and fixed

- The env contract test scanned four top folders, one level deep.
  The image copies all of app, so nine env names read in shipped
  source sat outside the contract: CLERK_ISSUER_URL,
  CLERK_AUTHORIZED_PARTIES, FLUTTERWAVE_SECRET_KEY,
  FLUTTERWAVE_WEBHOOK_HASH, GOAT_ALERT_TELEGRAM_WEBHOOK,
  GOAT_ALERT_PHONE_WEBHOOK, GOAT_ALERT_DIGEST_WEBHOOK,
  NEXT_PUBLIC_POSTHOG_KEY and GOAT_ADMIN_STATE_DIR. All nine are now
  named in deploy/DEPLOY.md with their gate. Flutterwave stays test
  keys only, live keys refused in code. Alert webhook values are
  secret URLs. PostHog stays consent gated. The scan now walks all
  shipped app source recursively, test folders excluded.
- The Coolify compose file had no container hardening. It now runs
  read only with a tmpfs /tmp, all Linux capabilities dropped,
  no-new-privileges set, and log rotation capped. State still lives
  on the app-data volume at /data, the only writable path the app
  needs. The config validator refuses each hardening regression.
- The secret check in the validator missed two shapes: a hardcoded
  value hidden as an interpolation default, and a credential inside
  a URL such as a database connection string. Both are refused now.
  Plain pass-through interpolation with no default stays allowed,
  because Coolify secrets are the intended route.
- The dockerignore excluded env files at the repo root only. A
  nested env file under app would have entered the build context
  and the image. Nested patterns now exclude them, and the
  validator requires those patterns.

## Proof

node --test app/public-app/test/deploy-vendor-offline2.test.mjs
app/public-app/test/deploy-proof.test.mjs
app/beta-ops/test/deploy-ops-proof.test.mjs

18 tests pass. Mutations prove the refusals: each hardening line
removed in turn, each hidden secret shape inserted in turn, nested
dockerignore patterns stripped. node deploy/validate-config.mjs
passes on the real files.

## Exact blockers left, unchanged

Buy word for the domain and the Hetzner host. Docker image build on
the server, since this VM has no Docker, so read-only and tmpfs
behaviour is proven as config shape only, not as a running
container. Public TLS, DNS, real phone proof, Paystack and Telegram
webhooks on the public URL. Vendor keys and reconnects through
Secure Vault for the production flip. Each holds its items in BUILT.
