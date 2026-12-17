# Deploy staging contract proof, 17 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was bought, deployed public,
reconnected or sent. No secret value was read or written.

## Real gap found and fixed

Staging counted as local. The first public deploy runs
GOAT_ENV=staging in test mode, and validateEnv returned mode local
for it. So on a public staging URL, with no vendor keys set yet,
three localhost stand-ins would have answered:

- The simulate-success route granted a paid pass to anyone who
  started a checkout and posted its reference. It closed only in
  production or once a Paystack key was wired.
- The payments, billing, Telegram and parity webhooks accepted
  placeholder secrets printed in this repo. A forged signed webhook
  would have granted entitlement, and a forged Telegram update
  would have been handled as real.
- The Telegram webhook read GOAT_TELEGRAM_WEBHOOK_SECRET only,
  while the deploy contract requires TELEGRAM_WEBHOOK_SECRET. The
  documented name would never have worked, and the placeholder
  would have covered for it in staging.

Two smaller shapes sat beside it. Billing webhooks verified both
rails with one secret, so a Paystack signature was the Bachs check
too, and an unknown provider name fell through to the Paystack
check. The compose validator accepted simulate, local-only env
names, a second GOAT_ENV line, privileged mode, host networking,
added capabilities and host bind mounts.

## Fix

- validateEnv names staging as its own mode. Staging boot refuses
  the simulate flag, every local and test only env name, a
  live-shaped Paystack, Clerk or Flutterwave key, and a placeholder
  webhook secret. Problems name the slot and reason, never a value.
  A production slot still wins over a staging slot.
- Vendor slots stay optional at staging boot, so health can prove
  the deploy before keys land. A route whose secret is unset
  refuses instead: simulate-success is absent in staging, and
  placeholder secrets never answer there. Localhost keeps both.
- Telegram reads TELEGRAM_WEBHOOK_SECRET first, the GOAT spelling
  as alias. Billing verifies each rail with its own secret in the
  server wiring (an explicit unset Bachs secret stays unset) and
  refuses unknown providers before any signature check. Confirm
  cards refuse when no confirm secret is configured.
- Health reports envMode beside the existing mode field.
- The compose validator refuses each staging regression above.
  The fresh-boot proof scrubs local-only names from the caller
  shell so it boots the real staging shape.

## Proof

node --test app/public-app/test/deploy-staging-contract.test.mjs

5 tests: staging env refusals with no value echo, a staging boot
where simulate is 404 and forged placeholder webhooks grant
nothing, the canonical Telegram secret name accepted and the
placeholder refused, per-provider billing secrets with cross-rail
signatures refused, compose mutations refused. Plus the deploy
proof files from the earlier slices and node
deploy/validate-config.mjs on the real files.

## Item mapping, all stay BUILT

Paystack test money items 17, 80, 102, 103, 111, 192: webhook
grant now fails closed in staging until the test secret is set.
Telegram items 41, 65, 144, 172, 203: canonical secret name wired,
placeholder closed. Deploy shape under the DEPLOY65 items: compose
validator covers the staging regressions. No item moves: each
still needs the public URL, real keys through Secure Vault, and a
live delivery to prove.

## Exact blockers left, unchanged

Buy word for the domain and the Hetzner host. Docker image build on
the server, since this VM has no Docker. Public TLS, DNS, real
phone proof, Paystack and Telegram webhooks on the public URL.
Vendor keys and reconnects through Secure Vault for the production
flip. Each holds its items in BUILT.
