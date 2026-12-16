---
id: goat-backup-age-check
title: GOAT AI, backup age check, alert over 25h, 13:00
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: daily
  timezone: Africa/Lagos
  time: 13:00:00
timeout_secs: 300
---

GOAT AI backup age check. NOT LIVE: this definition ships disabled.
Do not install or enable it, and do not wire a real alert
destination, until Peter approves both. The 25h bar is the
backupFreshness maxAgeHours from app/beta-ops (ops-security); this
job is the missing wiring from that rule to the real last-success
record. It runs at 13:00 WAT, after the 11:00 goat-r2-backup job
and its 2h timeout window, so one missed or failed daily backup
crosses 25h and fires the same day.

When enabled, run:
`python3 ~/workspace/goals/daily-oracle-report-pipeline/files/backup_age_check.py`
with its defaults. It reads the last verified upload time from
hidden_files/r2_backup_manifest.jsonl, falling back to the last
clean done line in hidden_files/r2_backup.log. The script itself
sends nothing: an alert is a stdout ALERT line plus exit 2.

Exit 0: backup fresh, end quietly, no chat message. Exit 2: surface
the ALERT line verbatim in this chat at once, naming the last
success time in WAT and the age in hours, then dispatch a repair
agent in the same turn to find why the 11:00 backup missed or
failed; the repair agent never mints upload tokens outside
backup_to_r2.py and never starts a second backup copy. Exit 3:
surface the ERROR line verbatim; a missing or unreadable backup
record is an alert, never silence. If the script itself errors,
report that error in this chat. Never retry in a loop, never
rebook, never edit the board.

Proof before enabling, test destination only, no real message:
`python3 ~/workspace/goals/daily-oracle-report-pipeline/files/backup_age_check.py --synthetic stale --alert-file ~/workspace/goals/daily-oracle-report-pipeline/hidden_files/backup_age_alerts_test.log`
must exit 2 and append one ALERT line to that named test file, and
the same command with `--synthetic fresh` must exit 0 and append
nothing. Only after that proof and Peter approval may a real
destination replace the test file.
