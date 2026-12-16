---
id: goat-restore-drill
title: GOAT AI, restore drill from R2 backup, Saturdays 13:00 WAT wake
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: weekly
  timezone: Africa/Lagos
  time: 13:00:00
  dow: [Sat]
timeout_secs: 7200
---

GOAT AI restore drill (Q07). Definition only: `enabled: false` above
is deliberate. Installing this as a live cron, and enabling it, is a
separate step after Peter settles the cadence below. Syncing cron
bodies from this repo must not enable it before that decision.

Why this job exists: the daily goat-r2-backup job uploads to
Cloudflare R2, but no job ever downloads and restores, so the backup
is unproven. A backup that was never restored counts as no backup.

Cadence conflict, recorded 16 Dec 2026: Q07 says a weekly restore.
The money-data backup policy says `restoreDrillEveryDays: 30`
(app/qqueue/money-data/src/index.mjs), the beta exit scorecard
allows a restore drill age up to 30 days
(app/beta-ops/src/scorecard.mjs), and the beta exit checklist wants
a restore test dated inside 30 days of beta exit. No weekly restore
job existed. This definition wakes weekly and gates on one
parameter, so either answer is a one-line change:

restore_drill_every_days: 30

PENDING Peter decision: weekly versus 30 days. The default above
matches the existing 30 day policy. If Peter picks weekly, change
that one line to `restore_drill_every_days: 7` and nothing else;
the Saturday wake already supports it. Do not change the line
without Peter's decision.

Due check, before anything else: read the last passed drill date
from
`~/workspace/goals/daily-oracle-report-pipeline/hidden_files/restore_drill_evidence.jsonl`
(the last line with `"result": "pass"`). If that pass is younger
than `restore_drill_every_days`, report one line (not due, last
verified restore date, next due date) and stop. No approval ask,
no download. If there is no pass record, the drill is due.

APPROVAL GATE: when due, stop and ask Peter for approval before
any Cloudflare or R2 access. Name exactly what will be downloaded:
bucket `goat-ai-bundles`, key
`goat-backup/goat_history.db.xz.manifest.json`, then every part key
that manifest lists (`goat-backup/goat_history.db.xz.part000`,
`part001`, and so on). Do not download anything before that
approval, do not mint upload tokens, do not rotate the worker
secret, and do not run backup_to_r2.py to fetch it; the download
route is read only through the Cloudflare connector. If approval
does not come during this run, record the drill as pending
approval, report that plainly, and stop. Pending is not a pass;
the next Saturday wake retries because the drill is still due.

Scope: the goat_history.db snapshot only. The run-day
`goat-backup/runs/<date>.tar.xz` archives are not drilled by this
job; say so in every report so the proof is never overstated.

Drill steps, in order, after approval:

1. Preflight: confirm no backup_to_r2.py process is active and
   r2_backup.log shows no run in progress. Create an isolated
   work dir with `mktemp -d ~/workspace/scratch/restore-drill-XXXXXX`,
   `chmod 700` it, and set a cleanup trap that removes it on every
   exit path. Everything below happens inside that dir. Never
   overwrite the live goat_history.db, never write into the live
   database folder, never touch a run folder.
2. Download the manifest object
   `goat-backup/goat_history.db.xz.manifest.json` into the work
   dir. Parse it: `key` must be `goat-backup/goat_history.db.xz`,
   and it must carry whole-file `size` and `sha256` plus a `parts`
   list where each part has `key`, `size` and `sha256`. Validate
   the part keys are sequential from part000 with no gaps or
   duplicates, and that the part sizes sum to the whole-file size.
   Any mismatch fails the drill before parts download.
3. Disk check: free space on the work dir filesystem must exceed
   four times the whole-file size (parts, joined file, and the
   decompressed database). If not, stop and report; download
   nothing more.
4. Download each part, in manifest order, into the work dir.
   Verify every part: byte size equals the manifest size and
   `sha256sum` equals the manifest sha256 for that part. A single
   mismatch fails the drill; name the part. Do not re-download in
   a loop.
5. Join the parts in order into `goat_history.db.xz` in the work
   dir (`cat` the part files in manifest order). Verify the joined
   file: size equals the manifest whole-file size and sha256
   equals the manifest whole-file sha256.
6. Decompress in isolation: `xz -t` on the joined file first,
   then `nice -n 10 ionice -c 3 xz -dk` to
   `goat_history.restore.db` inside the work dir only. Confirm the
   restored path is not the live database path before opening it.
7. Integrity and counts, read only: open the restored file with
   sqlite3 in read-only mode (`mode=ro`). `PRAGMA integrity_check`
   must return exactly `ok`. `PRAGMA foreign_key_check` must
   return no rows. Count the tables in sqlite_master and the row
   counts of every table; fail if there are zero tables or zero
   total rows. Record table count, total rows, and per-table row
   counts in the evidence line.
8. Evidence: append one JSON line to
   `~/workspace/goals/daily-oracle-report-pipeline/hidden_files/restore_drill_evidence.jsonl`
   with the WAT date and time, result pass or fail, manifest key,
   part count, whole-file size and sha256, integrity result,
   table count, total rows, drill duration, and the failing step
   and reason on failure. Only a pass updates the last verified
   restore date that the due check and the backup health check
   read. A fail changes nothing about that date.
9. Cleanup: remove the isolated work dir (parts, joined file,
   restored database) on pass and on fail, then verify it is
   gone. The evidence line is the only thing the drill keeps.

Report briefly after each wake: due or not due; on a drill, pass
or fail, part count, whole-file size, checksum match, integrity
result, table count, total rows, duration, cleanup verified, and
the last verified restore date. On failure say so plainly with the
failing step; do not retry in a loop and do not mark a pass. Never
send an alert from this job beyond its normal run report, never
book, never edit the board.
