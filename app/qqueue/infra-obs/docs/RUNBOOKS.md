# Runbooks (Q82)

One runbook per alert rule in `src/observability.mjs`. Times are WAT
(Africa/Lagos). Severity routing: Sev-1 phone plus Telegram, Sev-2
Telegram, Sev-3 daily digest. Quiet hours 23:00 to 06:00 WAT, Sev-1
still pages.

## board-missing

Watchdog says missing or withheld, or the semantic check fails by
06:30 WAT. Check fixtures acquired and selections assigned first, then
bundle publish state. A withheld board ships the WITHHELD notice and
the credit path; never a fallback board. Manual re-run only from the
engine runbook, then record the cause.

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
