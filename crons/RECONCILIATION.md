# Cron reconciliation (F-351 slice C, 12 Dec 2026)

Repo cron bodies synced from the live goal `crons/` tree (read-only
source). Runonce bodies are one-off delivery jobs and are not synced;
they are excluded from this reconciliation.

## Differing bodies synced live -> repo (13)

- daily/daily-oracle-early-pass__daily@22:00:00.md
- daily/daily-oracle-midday-refresh__daily@12:00:00.md
- daily/daily-oracle-morning-scoring__daily@06:45:00.md
- daily/daily-oracle-nightly-scorecard__daily@23:59:00.md
- daily/daily-oracle-pipeline__daily@01:00:00.md
- daily/daily-oracle-prep__daily@22:00:00.md
- daily/goat-fotmob-xg-refresh__daily@02:00:00.md
- hourly/goat-backfill-per-minute-tracker__interval@1h.md
- minutely/goat-backfill-watchdog__interval@30m.md
- minutely/goat-closing-snapshot-t30__interval@5m.md
- minutely/goat-closing-sweep-t20__interval@5m.md
- minutely/goat-livescore-backfill-watchdog__interval@30m.md
- weekly/daily-oracle-weekly-review__weekly@Sun-09:26:03.md

After copying, stale pre-C-plus paragraphs were stripped from the
five board-decision bodies: the F-349 labelled-scoring paragraph and
the 11 Dec approved-method paragraph now state the C-plus rule
(labels plus ranking penalty, never block; headline = shipped slip
legs with clean/labelled split), and the rollout-flag exports no
longer set `GOAT_PHASE3_EDGE_GATE` or
`GOAT_D42_NON_SENIOR_EXCLUSION` (the upstream gate call is removed
from analyse_batch1/2/3.py; labels rank, never block).
`grep -r C-PLUS crons/daily` hits the five decision bodies.

## Live-only bodies added to repo (3)

- daily/goat-dropbox-backup__daily@11:00:00.md — depends on
  files/backup_to_dropbox.py, synced in the same slice.
- daily/goat-pipeline-health-check__daily@06:05:00.md
- minutely/goat-feeling-lucky__interval@30m.md — the live 30-minute
  job; supersedes the repo-only daily variant below.

## Repo-only bodies kept, not live (4)

Kept in the repo as history; none has a live counterpart, so
restoring crons from the repo must not recreate them without a
fresh decision:

- daily/goat-calibration-dashboard-refresh__daily@08:07:21_user_current.md
- daily/goat-feeling-lucky__daily@06:30:00.md — superseded live by
  the 30-minute goat-feeling-lucky job above.
- minutely/goat-30min-status-updates__interval@30m.md
- minutely/goat-pipeline-watchdog__interval@30m.md

## CI status route

`.github/workflows/ci.yml` runs `files/tests/run_tests.py` on push
and pull request to main (Python 3.12, LFS golden master fetched).
Check-run status could not be read from this environment (the
integration returns 403 on check-runs; no logged-in `gh`), so no
green/red claim is made. Workaround for whoever pushes: read the
Actions tab / `gh run list` with an authenticated session, or the
commit status on the PR page, before claiming CI evidence. Local
targeted-suite results are not CI evidence.
