---
id: goat-livescore-backfill-starter-2026-12-06
title: G.O.A.T. livescore backfill starter — tonight 22:45 (prep marker + trial clearance gate)
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: runonce
  timezone: Africa/Lagos
  at: 2026-12-06T22:45:00
timeout_secs: 3600
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
Livescore deep-history backfill — starter run for tonight (S4-armed 6 Dec 2026).

Run the starter exactly once:
`python3 ~/workspace/scratch/livescore-backfill-2026-12-06/s1-runner-pacer/livescore_backfill_starter.py`
(defaults are correct: date 2026-12-07, data-dir the staging data home, poll deadline 23:30 WAT).

What the starter does: it polls for the 7 Dec prep marker (`livescore_prep_2026-12-07.json` + `prep_2026-12-07.json` with `livescore_prep.gate` in {prep_ok, prep_partial} + the `_prep_phaseb` log) AND the coordinator's trial-clearance marker (`data/state/trial_cleared`). Only if BOTH are present does it initialise the queue and launch the FULL run (job1/job2/job3, queue-pull). If either is absent by 23:30 it reports and does NOT start.

Your job: run the starter, capture its STARTER-OK / STARTER-REPORT output verbatim, and relay the outcome (launched with which jobs, or refused and why) to the coordinator. Do NOT write `data/state/trial_cleared` yourself (coordinator-only). Do NOT enable the watchdog cron (`goat-livescore-backfill-watchdog` stays DISABLED until the coordinator clears it). Do NOT touch `~/workspace/daily-runs/2026-12-06/` or the other coordinators' staging dirs. If the starter reports a launch failure, report it and stop — do not retry the launch yourself.
