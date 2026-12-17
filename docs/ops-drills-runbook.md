# Ops drills runbook: backup restore, rollback, incident, status

Local drills prove the steps work on this machine. They do not prove a
live host, a live database, or an off-machine backup. Each drill record
states its scope in plain words.

## Backup restore drill (monthly, and inside 30 days of beta exit)

1. Copy the backup to a scratch folder. Never restore over live data.
2. Record the SHA-256 checksum of the backup file and the start time.
3. Restore into a new file or database in scratch.
4. Check the checksum of the restored copy matches, open it, and count
   rows in one known table.
5. Record restore time, file size, row count, and checksum result with
   the date in WAT. File the record with the release evidence.
6. Delete the scratch copy. Restored plaintext never stays on disk.

Targets: RPO 1 hour for money tables, RTO 4 hours for beta. A local
synthetic restore time is not a live RTO. The live number exists only
after a restore from the real off-machine backup at deploy time.

## Rollback drill (every release candidate)

1. Keep the previous good bundle or image digest before deploying.
2. Deploy the new version to a scratch or staging target.
3. Roll back to the previous good bundle or digest.
4. Confirm the old version serves and one known record reads correctly.
5. Record both digests or bundle checksums, the rollback time, and the
   date in WAT. No previous good copy means no deploy.

## Incident tabletop (quarterly)

Run two scripts: payment webhook down at board time, and a leaked key
found in a log. For each one, write down the severity call, the time
the breach clock would start, the status page note in the incident
pack voice, and one fix filed as an issue. Names and paging routes
come from the secure vault at deploy time, never from this file.

## Status page

The status page is hosted outside the main host and fed by external
monitors, so it stays up when the main host is down. Until deploy it
shows not monitored yet for every component. Maintenance windows and
incident notes carry times in WAT.

## Board watchdog drill (localhost, then daily at deploy)

Run `node app/beta-ops/scripts/watchdog-drill.mjs`. Six synthetic
boards must pass: healthy ok; missing, stale over 26 hours, codeless
and ledger-mismatch boards Sev-2; thin board Sev-3 note, never
padded. At deploy the same check runs against the real bundle by
06:30 WAT: board present, codes loadable, ledger fingerprint matches
the bundle. A Sev-2 sends one message with the problem list and the
manual re-run step. No alert route is live until deploy wires it.
