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

GOAT AI restore drill (Q07). Definition only: the disabled flag
above is deliberate. Installing this as a live cron, and enabling
it, is a separate step after Peter settles the cadence below. Syncing cron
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

Due check, before anything else: read the last passed drill from
`~/workspace/goals/daily-oracle-report-pipeline/hidden_files/restore_drill_evidence.jsonl`
(the last line with `"result": "pass"`; its `ts_wat` field, format
in step 8, is the last verified restore time). A missing evidence
file means the drill is due, and so does a file with no pass
record or no parseable `ts_wat` on the last pass. Never stop on
the missing file as an error. Compute `age_days` as whole days
from the last pass date to today, both in WAT. The drill is due
when `age_days >= restore_drill_every_days - 6`. The minus 6 is
the Saturday wake correction: this job wakes only every 7 days,
so a plain 30 day threshold would skip the wake at age 28 and
drill at age 35, past the 30 day limit. With the correction, a
30 day cadence drills at age 28, and a 7 day cadence drills at
age 7, exactly weekly. If not due, report one line (not due, last
verified restore date, next due threshold date as last pass date
plus `restore_drill_every_days - 6` days, and the next Saturday
wake on or after that date, which can fall up to 6 days later)
and stop. No approval ask, no download.

APPROVAL GATE: when due, stop and ask Peter for approval before
any Cloudflare or R2 access. Name exactly what will be downloaded:
bucket `goat-ai-bundles`, the manifest plus every part object that
manifest lists, and nothing else. The manifest key is
`goat-backup/goat_history.db.xz.manifest.json`. Every listed part
key must be either the base key `goat-backup/goat_history.db.xz`
(the single-part case, step 2) or under the prefix
`goat-backup/goat_history.db.xz.part` (`part000`, `part001`, and
so on). Approval covers the manifest plus either the
single-part base key or listed parts under that prefix, and
nothing else; that is the approved set. After the manifest
download, if any listed part key falls outside that approved
set, stop before downloading any part and ask Peter again; the
first approval never covers it. Do not download anything before
that approval, do not mint upload
tokens, do not rotate the worker secret, and do not run
backup_to_r2.py to fetch it; the download route is read only
through the Cloudflare connector. If approval does not come
during this run, append a `pending_approval` line to the same
evidence file and format as step 8 (failing_step
`approval_gate`, fields not yet known as null), report that
plainly, and stop. Pending is not a pass; the next Saturday wake
retries because the drill is still due.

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
   and it must carry whole-file `size` and `sha256` plus a
   non-empty `parts` list where each part has `key`, `size` and
   `sha256`. Accept exactly two shapes, matching backup_to_r2.py:
   single-part, exactly one part whose key is the base key
   `goat-backup/goat_history.db.xz` (an unsplit upload at or under
   the part size), or split, two or more parts whose keys are
   sequential from part000 with no gaps or duplicates. Reject a
   mixed base key and part keys list, a lone part000, and any key
   outside that approved set. A key outside that approved set
   also needs a fresh approval ask before any part download, per
   the approval gate. Validate that the part sizes sum
   to the whole-file size. Any mismatch fails the drill before
   parts download.
3. Disk check: free space on the work dir filesystem must exceed
   two times the whole-file size plus 1 GiB headroom (the parts
   plus the joined file; the decompressed size is checked again
   in step 6, since the manifest does not carry it). If not, stop
   and report; download nothing more.
4. Download each part, in manifest order, into the work dir,
   saving it under a local name by index (`part000`, `part001`,
   and so on) whatever its remote key is, so the single-part base
   key never collides with the joined file name in step 5.
   Verify every part: byte size equals the manifest size and
   `sha256sum` equals the manifest sha256 for that part. A single
   mismatch fails the drill; name the part. Do not re-download in
   a loop.
5. Join the parts in order into `goat_history.db.xz` in the work
   dir (`cat` the part files in manifest order). Verify the joined
   file: size equals the manifest whole-file size and sha256
   equals the manifest whole-file sha256.
6. Decompress in isolation: `xz -t` on the joined file first.
   Then read the uncompressed size with
   `xz -l --robot goat_history.db.xz` (the totals line, fifth
   field). If that size is unknown or not a number, fail before
   decompressing. Free space must exceed the uncompressed size
   plus 1 GiB headroom; if not, stop and report. Only then
   decompress with
   `nice -n 10 ionice -c 3 xz -dc goat_history.db.xz > goat_history.restore.db`
   inside the work dir only. The stdout redirect is deliberate:
   it names the restored file, where a keep-mode decompress would
   strip the suffix and write `goat_history.db`. Confirm the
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
   (create the parent directory first if it is missing) with
   exactly these fields: `ts_wat` (ISO 8601 in Africa/Lagos
   with offset, for example `2026-12-19T13:05:00+01:00`), `result`
   (pass, fail, or pending_approval), `manifest_key`,
   `part_count`, `whole_file_size`, `whole_file_sha256`,
   `uncompressed_size`, `integrity_result`, `table_count`,
   `total_rows`, `per_table_rows`, `duration_secs`,
   `failing_step`, and `reason`. A field not reached or not known
   is null, never omitted and never guessed; `failing_step` and
   `reason` are null on a pass. Only a pass updates the last
   verified restore date that the due check and the backup health
   check read. A fail or pending_approval line changes nothing
   about that date.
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
