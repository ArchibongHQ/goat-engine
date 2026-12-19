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

Every semantic run writes a dated result summary,
watchdog_alerts/summary_<date>_<time>.json, OK and alert alike. The
summary names the semantic state: board shipped, withheld or
missing, delivery ledger counts for the day (counts only, never chat
or message ids), and the pipeline health result with its reason. An
alert artifact, watchdog_alerts/alert_<date>_<time>.json, is written
only on semantic failure. A summary with no alert artifact means the
check ran and passed. No summary by 06:30 WAT means the watchdog did
not run, which is itself the defect to report.

Manual re-run, step by step:

1. Read the newest summary in watchdog_alerts/. Name the failed
   check and the health reason in plain words before touching
   anything. If there is no summary, say the watchdog did not run.
2. Check fixtures acquired and selections assigned first, then
   bundle publish state, then the delivery ledger counts in the
   summary. Never resend, re-book or mint a code to clear a check.
3. Re-run the board only from the engine runbook (the daily
   pipeline cron steps), and only when the evidence shows the board
   itself is missing or wrong. A withheld board ships the WITHHELD
   notice and the credit path; never a fallback board.
4. Re-run the watchdog by hand:
   python3 files/pipeline_watchdog.py --semantic --run-dir <run folder>
   It writes a fresh summary. Confirm the new summary reads ok, the
   board state reads shipped, and no new alert artifact appeared.
   A re-run never sends a second same-day alert: when an alert
   already went out, the summary records alert_deduped with the
   first message id instead of sending again. A re-run after a
   failed send still alerts.
5. Record the cause and the re-run time beside the summary. A late
   summary stays late; never backdate it.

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
