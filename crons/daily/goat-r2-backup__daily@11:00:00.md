---
id: goat-r2-backup
title: GOAT AI, daily off-machine backup to R2, 11:00
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: daily
  timezone: Africa/Lagos
  time: 11:00:00
timeout_secs: 7200
---

GOAT AI daily off-machine backup to Cloudflare R2 bucket goat-ai-bundles
(Peter correction 15 Dec 2026: R2 only, Dropbox stopped, not both).
The goat-dropbox-backup job stays disabled. Never run the Dropbox
backup, never re-enable it.

Run (after the 10:00 compression job, so run folders are already
gzipped in place):
`nice -n 10 ionice -c 3 python3 ~/workspace/goals/daily-oracle-report-pipeline/files/backup_to_r2.py`
with its defaults.

What it does: archives each settled run day (strictly older than today
in Africa/Lagos time, unmodified for 6+ hours) once as
goat-backup/runs/<date>.tar.xz, plus a fresh compressed snapshot of
goat_history.db split into parts under goat-backup/goat_history.db.xz
with a manifest of sizes and sha256 hashes, plus a daily repo bundle
archive goat-backup/repo/<date>-<head>.tar.xz holding a git bundle of
all refs, the dirty tracked patch, untracked files minus secrets, and
small live pipeline state JSONs. Restore: download, untar, git clone
the bundle, checkout any past commit. Every upload is verified
against the R2 object list by size and etag. Nothing is pruned; at
8 GB of the 10 GB free tier the script logs a WARN line and the
retention call is Peter's.

Before running, check no backup_to_r2.py process is already active and
that r2_backup.log shows no run in progress. The script holds a flock
and mints short-lived upload tokens by rotating the worker secret, so
never start a second copy and never mint tokens outside the script.

Report briefly after each run: days uploaded, DB snapshot size, R2
object count and total bytes, any WARN line, any failures by name.
If the script exits nonzero, say so plainly with the failing names
from the log. Do not retry in a loop. Never touch today's run folder,
never rebook, never edit the board.
