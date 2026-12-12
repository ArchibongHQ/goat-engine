---
id: goat-livescore-backfill-watchdog
title: G.O.A.T. livescore backfill watchdog — restart dead jobs (DISABLED until trial clears)
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: interval
  timezone: Africa/Lagos
  at: 2026-12-06T09:34:58
  every: 30m
metadata:
  tags: [cron:automatic-interval-anchor]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
G.O.A.T. Livescore deep-history backfill watchdog (S1 slice, built 6 Dec 2026). Keeps the 364-day backfill jobs alive until everything is grabbed or all that can be got.

**STATUS: created DISABLED. Do NOT enable until S4 clears the rate trial.** S4 enables it after the trial report is accepted. Never let this watchdog start the backfill before the trial is cleared.

Staging: ~/workspace/scratch/livescore-backfill-2026-12-06/s1-runner-pacer/
Data home: ~/workspace/scratch/livescore-backfill-2026-12-06/data/ (state/queue.json, state/STOP, logs/runner.log, logs/watchdog.log)
Runner: ./run_livescore_backfill.sh (per-job lock livescore_backfill.<job>.lock, jobs job1/job2/job3). Never start a second runner for the same job. Never launch without the flock wrapper.

Each run: execute exactly one watchdog tick and relay its result:
`python3 ~/workspace/scratch/livescore-backfill-2026-12-06/s1-runner-pacer/livescore_backfill_watchdog.py --data-dir ~/workspace/scratch/livescore-backfill-2026-12-06/data --staging-dir ~/workspace/scratch/livescore-backfill-2026-12-06/s1-runner-pacer --jobs job1,job2,job3`

The script enforces, per tick: (1) STOP present → no restarts, report once then quiet (STOP clearance is coordinator-only, never automatic); (2) completion check — len(days)==364 AND every day done+loaded AND dates_done==364 → report completion once, do NOT restart; (3) inside a pause window (02:00–06:30, 11:30–13:00, 21:45–23:15 WAT) → no restarts; (4) dead job → restart with the flock-wrapped, nice -n 10 + ionice -c 3 launch, verify alive in the same run; (5) flap guard — more than 3 restarts of the same job in an hour → stop and report, do not keep restarting.

Relay: if the tick prints WATCHDOG-REPORT lines, send them to the main chat as one short message. A WATCHDOG-OK line means a quiet tick — send nothing. If a BACKFILL COMPLETE report appears, report completion to the main chat (dates covered, calls, raw GB) and disable this job with cron.update (enabled=false) so it stops firing. Log restarts to ~/memory/YYYY-MM-DD.md. A restart is worth one short chat message; a quiet run is not.

Scope: this job ONLY watches and restarts the livescore deep-history backfill. It does not touch the SportyBet results backfill (goat-backfill-watchdog owns that), gismo, Sportradar, paid sources, or Archangel. It never books, never touches live run folders (never ~/workspace/daily-runs/2026-12-06/), never edits MEMORY.md, never clears STOP, never enables itself.
