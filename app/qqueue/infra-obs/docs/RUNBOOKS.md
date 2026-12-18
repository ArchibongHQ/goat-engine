# Runbooks (Q82)

One runbook per alert rule in `src/observability.mjs`. Times are WAT
(Africa/Lagos). Severity routing: Sev-1 phone plus Telegram, Sev-2
Telegram, Sev-3 daily digest. Quiet hours 23:00 to 06:00 WAT, Sev-1
still pages.

## board-missing

Watchdog says missing or withheld, or the semantic check fails by
06:30 WAT. The check is pipeline_watchdog.py --semantic, run by the
06:25 WAT withheld watcher cron against the day run folder. It reads
codes.json, withheld_<date>.json, checklist.json and
bundle_ledger.jsonl, and writes one record per check to
watchdog_alerts/semantic_<date>_<time>.json in the run folder, OK
and alert alike, with checked_at_wat, deadline 06:30 WAT, the
semantic checks, board identity and this runbook route. Status ok
means every check passed and no alert was sent. Status alert means
a check failed and the alert went out on Telegram, with the message
id in the record, or alert_send_failed carries the send error. A
record checked after 06:30 WAT is late and says so; it is never
backdated. No record by 06:30 WAT means the watchdog did not fire.

Manual re-run: check fixtures acquired and selections assigned
first, then bundle publish state. Re-run the board only from the
engine runbook (the daily pipeline cron steps), then re-run
pipeline_watchdog.py --semantic --run-dir <run folder> and confirm
the new record reads ok. A withheld board ships the WITHHELD notice
and the credit path; never a fallback board. Record the cause.

## dead-letter

Jobs in the dead-letter state for over 15 minutes. Read the last error
per job, fix the cause, replay by idempotency key so nothing runs
twice. Never delete a dead letter silently.

## slo-burn

Error budget burn rate above 2 over one hour. Name the SLO, check the
matching component on the status model, and decide: fix forward or
roll back to the previous image digest (Q65).

## llm-cost

Daily LLM cost above cap. Check cost by route and model in the LLM
summary. The in-app circuit breaker is the real cap; lower it or pause
the assistant to templates. The board must not depend on the LLM.

## backup-stale

No successful backup in 26 hours. Check the backup job and R2 bucket
access, run a manual backup, then verify one object reads back. An
untested backup is not a backup; schedule a restore drill (Q75).

## finops

Monthly spend forecast above 80 percent of a category cap. Name the
category, the forecast and the trigger it approaches. Spend changes
need owner approval; this runbook only warns early.

## Game days (quarterly, Q82)

Host loss restore, board withheld, vendor outage, restore drill.
Record date, scenario, result against the success line in
`GAME_DAYS`, and one fix. A game day with no fix recorded did not
happen.
