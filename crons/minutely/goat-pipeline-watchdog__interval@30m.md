---
id: goat-pipeline-watchdog
title: G.O.A.T. pipeline watchdog — alert when a pipeline stage dies (alert-only)
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: interval
  timezone: Africa/Lagos
  at: 2026-12-06T02:00:00
  every: 30m
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  tags: [cron:automatic-interval-anchor]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
G.O.A.T. daily-pipeline watchdog — ALERT-ONLY (amended plan §D, CEO review).
DRAFT — do NOT enable. The coordinator lands this after the heartbeat +
stage-lock contract (docs/heartbeat_lock_contract.md) is in force
and the current day's board is delivered. `enabled: false` above is deliberate.

Model: cron `goat-backfill-watchdog` (`crons/minutely/goat-backfill-watchdog__interval@30m.md`)
— the flock test, the one-short-chat-message rule ("a restart is worth one
short chat message; a quiet run is not"), log to the daily log. This job
differs in one deliberate way: it NEVER restarts anything. Auto-restart is
deferred by design (see docs/heartbeat_lock_contract.md, "What must exist before auto-restart could ever be revisited").

Script (landed copy):
`files/pipeline_watchdog.py` in this repo (landed 7 Dec 2026).

Each run (every 30 min, WAT):
1. Run one tick against today's run folder:
   `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/pipeline_watchdog.py --run-dir ~/workspace/daily-runs/<today's date in Africa/Lagos>`
   The script holds its own flock (`pipeline_watchdog.lock` in the run folder)
   so two ticks never overlap; if the lock is held it exits quietly.
2. The script decides, from the clock + `coordinator_heartbeat.json` +
   the stage's flock + raw-output growth, whether the stage that should be
   running is dead AND the coordinator is dead too. If so it writes an alert
   record (`<run folder>/watchdog_alerts/alert_<date>_<stage>_<ts>.json`) and
   one alert line to the daily log (`~/memory/YYYY-MM-DD.md`).
3. If the script printed an ALERT line, pass it on as ONE short chat message
   (same rule as the backfill watchdog: an alert is worth one short message).
   A quiet tick gets NO chat message — the tick's one-line stdout note is
   enough, and the alert record is the durable evidence.
4. NEVER restart a stage from this job, NEVER touch booking stages (the
   watchdog does not observe 05:25–06:00 at all), NEVER book, NEVER touch
   verdicts / slips / codes, NEVER edit MEMORY.md (the daily log
   `~/memory/YYYY-MM-DD.md` is the log target, not the curated MEMORY.md).

Scope: this job ONLY watches the pre-booking pipeline stages (health, sweep,
odds, enrich, repair, analysis, verifier) of the current day's 01:00 run. It
does not touch the backfill, the early pass, or any other day's folder. If
today's run folder does not exist yet (before 01:00) the tick exits quietly.

Stage plan note (verified 7 Dec 2026): the script's stage table follows
the 01:00 schedule, which is the schedule live now (pipeline cron fires
daily@01:00:00; stage plan in its body matches the table exactly). The
older plan §J sequencing (land the watchdog first with a 02:00 table,
swap in the 01:00 table when the move lands) is spent -- the 01:00 move
already landed 6 Dec 2026. The table must always match the schedule
that is live at the time; check_start_move.py asserts table == cron
stage plan.
