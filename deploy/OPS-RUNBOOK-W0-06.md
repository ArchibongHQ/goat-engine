# Operations runbook preparation, Wave 0 bundle W0-06

Written 23 December 2026. This file prepares the first deploy. It
buys nothing, provisions nothing, and captures no secret. Peter
decides the provider, the size, the exact total, the domain, the
Slack destination, and every credential step. Purchase pauses at
checkout for his total, login, one time code, and payment.

## Provider choice, still Peter's

Two options stay on the table for every sizing decision.

1. Euronodes Lisbon is the candidate. It needs a burn in of seven
   to fourteen days before it carries production board traffic.
2. Hetzner is the fallback. The earlier Helsinki sizing in
   `deploy/DEPLOY.md` is history until Peter chooses again on load
   figures and exact quotes.

Neither provider nor size is chosen by this runbook. Get exact
quotes for both, with backups and tax shown, then pause for Peter.

## Euronodes Lisbon burn in checklist

Run these on the candidate host before any production traffic.
Record each result with its date and time in Nigerian time.

1. Backup restore. Take a backup, restore it into a spare stack,
   and compare row counts and entitlement checks. A backup that
   has never restored is not a backup.
2. Nigeria latency. Measure round trip time from a Nigerian
   connection at board delivery hours, not only from the host.
3. Support response. Open one real support ticket and record the
   time to a useful human answer.
4. Disk performance under pipeline burst. Run the board pipeline
   write pattern at burst size and record write latency and any
   stall. Board work must not wait on a slow disk.
5. Coolify isolated stacks. Create two throwaway stacks and prove
   one cannot reach the other stack network, volume, database, or
   environment.

If any item fails, Hetzner fallback is the recorded path. Do not
argue a failed burn in into production.

## Isolated Docker stack specification

One server, one Docker stack per project. Each stack has its own
network, volumes, database, environment, secrets, resource
limits, and domain. The Defter stack in
`deploy/docker-compose.coolify.yml` is the worked example: its
own `defter-private` network, its own `app-data` volume, memory,
processor and process limits, a read only root filesystem, all
Linux capabilities dropped, no new privileges, rotating logs, and
a health check. Ports are exposed to Coolify only, never
published to the host.

Rules that hold for every stack on the host:

1. No stack joins another project network. No stack reaches
   another project database.
2. One shared private network joins only the God Mode server and
   the Paperclip server. No client stack joins it. The Paperclip
   interface stays private, and the God Mode tool endpoint is
   reachable only from the Paperclip stack, never publicly.
3. Admin never gets a public domain and never sits in a public
   compose file. Admin access is a private tunnel with identity
   check, or loopback only.
4. Secrets live in Coolify secrets or Secure Vault. A compose
   file names a secret, it never carries a value. No environment
   file rides from a workstation to the host.
5. Every stack sets resource limits before it serves traffic, so
   one stack cannot starve its neighbours.
6. Certificates come from the edge after DNS propagates. Prove
   the padlock on a real phone before calling the deploy done.

Check the shape before buy day with
`node deploy/validate-config.mjs --local-beta`. The public target
stays refused while the security contact is a placeholder. That
refusal is correct and stays until Peter provides a real
monitored mailbox on the bought domain.

## Deploy preparation

1. Build from the merged main commit only. Record the commit and
   the image digest. A floating tag is never a deploy record.
2. Set environment values in Coolify secrets by name from the
   contract in `deploy/DEPLOY.md`. Deployed mode means staging or
   production. In deployed mode the board feed reads the signed
   bundle only, placeholder register and login refuse, simulate
   payment does not exist, and admin sign in needs a per account
   credential plus an enrolled second factor.
3. Publish the signed board bundle into the board volume as
   `signed-bundle.json`, with the board date, the category
   version, the thirteen category rows, and the codes and
   verdicts documents inside the signed payload. The public key
   name is `BUNDLE_SIGNING_PUBLIC_KEY`, the key name is
   `BUNDLE_SIGNING_KEY_ID`, and `GOAT_BOARD_REQUIRE_SIGNED` stays
   on. A forged, stale, expired, or unsigned board reads unknown
   and serves no codes. Withheld publishes withheld state, never
   yesterday codes as today.
4. Prove on the real domain: health, register through the real
   identity provider, board loads with today date, test checkout,
   webhook in test mode, admin refused without the private
   tunnel, and the same checks on Peter phone.
5. Staged rollout: internal accounts first, a small invited
   cohort second, open signup third. Each stage needs its proof
   recorded before the next opens.

## Migration rehearsal

1. Rehearse on a staging branch or spare stack first, never first
   on production data.
2. Record counts before: users, entitlements, payments, board
   bundles, audit entries.
3. Run the migration once. Record counts after and compare. A
   count that moved without a named reason stops the rollout.
4. Prove sign in, entitlement, board read, and audit verify on
   the migrated copy.
5. Keep the pre migration backup until the rehearsal and the
   real run both pass.

## Backup and restore preparation

1. Server backups and app volume snapshots both exist. One kind
   alone is not the plan.
2. State files refuse to boot when torn or wrong shaped. Restore
   means stop, put the previous good copy back, boot, then check
   health and counts. Never delete the refused file before the
   good copy serves. It is the evidence of what the backup held.
3. Restore drill on a dated schedule, into a spare stack, with
   row counts and entitlement checks recorded and restore time
   measured. The measured time is the recovery claim, not a hope.
4. Money data target gap, named for Peter: backup today runs
   daily while the money recovery target is hourly. Either hourly
   money backup lands with the database, or Peter changes the
   target in writing. This runbook does not quietly pick one.
5. Backup archive closeout, named and not done here: four day
   folders were reported unuploaded in the audit. Closing that
   out needs proof each folder is settled and safe to archive,
   then an upload receipt per folder. Until that proof exists,
   the folders stay where they are and this item stays open.

## Rollback preparation

1. Rollback is the previous image digest in Coolify. The state
   volume is untouched by rollback.
2. The app drains in flight requests on stop. Compose grace
   covers the drain, and the drill proves the old container exits
   cleanly inside it.
3. Rollback triggers: payment webhook failure, board bundle
   signature failure, delivery failure, error rate breach, or a
   support queue breach.
4. Drill on buy day: roll back to the previous digest, health
   passes, board still reads today or unknown, never unsigned,
   then roll forward.
5. A rollback manifest names the current and previous digests,
   both pinned. `node deploy/validate-config.mjs` refuses a
   manifest with a floating or repeated digest.

## Alert preparation

1. Board blocking alerts raise at once, at any hour. They never
   wait for the morning sweep or the evening digest.
2. Export from admin raises a recorded alert through the
   notification router, and the audit log carries the export and
   the alert state.
3. Slack is the only active push channel. Its destination and
   credential are Peter capture steps through Secure Vault.
   Until capture, alerts record locally with a named dead letter.
   Nothing claims a phone was reached before that proof exists.
4. After capture, prove one board blocking alert reaches Peter
   phone, record the receipt, and only then call alerting live.
5. External uptime monitoring starts after deploy, on the public
   health address, with the same alert path.

## What stays blocked on Peter

Provider and size, exact total at checkout, domain purchase,
Slack capture, signing key custody, identity provider enrolment,
second factor enrolment, and the security contact mailbox. Each
is a pause point, not a step an agent works around.
