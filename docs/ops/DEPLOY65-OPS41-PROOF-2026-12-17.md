# Deploy65 and Ops41 code-buildable proof, 17 Dec 2026 (WAT)

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Strict DONE governs. Everything below is localhost sub-evidence
under BUILT. Nothing was bought, deployed public, or sent.

## Real gaps found and fixed

- No .dockerignore. The build context is the repo root, so run data,
  env files and heavy trees could reach the builder. Now excluded.
- Rollback accepted any string as a digest, including a missing
  current digest. It now needs two different pinned sha256 digests,
  and the zero placeholder is refused.
- Unknown alert severity routed to digest. It now pages. A paging
  shape must fail loud.
- The board watchdog accepted a publish time in the future. A board
  dated ahead of now, beyond five minutes of clock skew, is sev2.
- DORA change failure rate printed 0 with zero deploys, and deploy
  frequency printed 0 with no measured window. Both now print not
  measured. No number is invented.
- ADR 0001 lacked all five template fields. ADR 0003 to 0007 had
  Context inline on the Status line. All eight now carry Status,
  Context, Decision, Consequences and Revisit trigger.
- One-command setup did not check the local Postgres compose shape,
  the synthetic seed rule, or the pre-commit scan. It now checks all
  three, then boots and proves health. The local compose binds
  localhost only and requires the password from the caller shell.

## Proof added

app/beta-ops/test/deploy-ops-proof.test.mjs, 9 tests: Docker and
Coolify config with refused mutations, backup restore temp
extraction with tamper and wrong key landing no plaintext, watchdog
and paging shapes, DORA and local status inventing no number,
rollback digest, ADR fields, Q46 rendering with fetch instrumented
to prove never-auto-fetch, one-command setup, CI baseline zero with
SHA-pinned actions and no deploy workflow.

deploy/validate-config.mjs proves config shape without a server.
app/beta-ops/scripts/status-local.mjs prints the honest local status
shape: not monitored yet, DORA not measured, times in WAT.

## Exact blockers left, Peter steps

Buy word for domain and Hetzner host. Docker image build on the
server, since this VM has no Docker. Public TLS, DNS, real phone
proof, Paystack and Telegram webhooks on the public URL. Admin hash
value. Vendor reconnects for the production flip. Real off-machine
restore with measured recovery time. Live paging channel values.
External status page host. Each holds its items in BUILT.
