---
id: goat-temp-guard
title: GOAT temp guard, alert before the system temp fills
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: interval
  timezone: Africa/Lagos
  every: 5m
metadata:
  tags: [cron:automatic-interval-anchor]
---

GOAT temp guard (19 Dec 2026). The system temp is a 512 MB tmpfs. Another
project's document conversions filled it to 100% more than once that day,
at about 8 to 10 new folders a minute, about 2.2 MB each. GOAT heavy jobs
must not depend on it.

Each run (every 5 minutes, WAT):

1. Run `python3 ~/workspace/goat-engine/files/temp_guard.py --cleanup`.
   It removes only GOAT's own stale temp dirs (goat- and acceptance_
   prefixes, older than 30 minutes, nothing held open) and then prints
   the verdict. It never deletes another project's files.
2. Exit 0: quiet, no message.
3. Exit 2: the system temp is at or past 70% full. Send one short alert
   naming the percent and free MB from the output, before it reaches
   80%. Say GOAT itself writes to its own TMPDIR under the workspace
   scratch area and is not blocked. Do not delete the other project's
   active files. Stale folders from that project, older than 10 minutes
   with nothing held open, may be removed to keep headroom, and the
   count and space freed go in the alert.
4. Exit 3: GOAT's own TMPDIR is short of room. Alert at once. Heavy jobs
   must not start until space is freed or GOAT_TMPDIR points elsewhere.

Heavy jobs get the folder with
`export TMPDIR=$(python3 ~/workspace/goat-engine/files/temp_guard.py --print-tmpdir)`
in every shell that runs pipeline scripts. Preflight check (l) enforces
the same verdict before acquisition.

This file is the repo record. Enabling the live cron is the coordinator's
step; `enabled: false` above is deliberate until then.
