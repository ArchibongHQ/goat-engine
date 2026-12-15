---
id: goat-dropbox-backup
title: GOAT AI — daily off-machine backup to Dropbox, 11:00
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: daily
  timezone: Africa/Lagos
  time: 11:00:00
timeout_secs: 3600
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
DISABLED 15 Dec 2026. Peter correction: stop backing up to Dropbox, use R2 instead, not both. Superseded by goat-r2-backup (files/backup_to_r2.py). Do not run this job and do not re-enable it. Original body kept below as history.

GOAT AI daily off-machine backup to Dropbox (approved 7 Dec 2026).

Run (after the 10:00 compression job, so run folders are already gzipped in place):
`nice -n 10 ionice -c 3 python3 ~/workspace/goals/daily-oracle-report-pipeline/files/backup_to_dropbox.py`
with its defaults (xz -6; remote /G.O.A.T.-backup; budget ~1.6 GB).

What it does: archives each settled run day (strictly older than today, unmodified for 6+ hours) once as <date>.tar.xz under /G.O.A.T.-backup/runs/, plus a fresh compressed snapshot of goat_history.db (VACUUM INTO, then xz) overwritten at /G.O.A.T.-backup/goat_history.db.xz. Every upload is verified by comparing the remote size with the local size. When the remote total passes the 1.6 GB budget it prunes the oldest day archives first (remote only, never the DB snapshot). Local data is NEVER deleted.

Report briefly in this chat after each run: days uploaded, DB snapshot size, remote total, any failures (name them). If it exits 2, the Dropbox write scope (files.content.write) is not granted — say so plainly with the scope URL from the log; do NOT retry in a loop. If the script exits 1, say so plainly with the failing file names. Never touch today's run folder, never rebook, never edit the board.
