---
id: goat-b3-settler
title: GOAT AI, B3 live measurement settler, 06:30
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: daily
  timezone: Africa/Lagos
  time: 06:30:00
timeout_secs: 1800
---

RECORD ONLY — this cron is NOT created yet. Do not create or enable
it until the B3 writer PR (#338), the settler/adapter/checker PR
(#339) and the B3 driver PR have all merged and been live-synced,
in that order. `enabled: false` above is deliberate; the delivery
chat is set by the coordinator at creation time, not here.

When activated, this job runs daily at 06:30 WAT, before the 06:45
morning scoring. It is record-only and fail-open: it decides,
books and sends nothing, and a driver crash must never touch the
board pipeline.

STEPS (once activated):
1. Catch-up first: if yesterday has no `daily_pass` line in
   `~/workspace/daily-runs/b3_clock_ledger.jsonl`, run
   `cd ~/workspace/goals/daily-oracle-report-pipeline/files && python3 -m engine.b3_driver daily --date <yesterday, YYYY-MM-DD WAT>`
   (ledger dedupe makes this safe; a late PASS still counts the
   shadow date). Report its verdict; NO_FILE/FAIL escalates, never
   silently skips.
2. Settle the day that is 48h old:
   `python3 -m engine.b3_driver settle --date <today-2, YYYY-MM-DD WAT>`
   The driver reads adjacent closing capture (D-1/D/D+1
   `closing_odds/<date>.jsonl[.gz]`), merged `closing_prices.json[.gz]`
   fallback and merged `results.json` (D/D+1/D+2), settles both
   halves of every counted row, and records the adapter report,
   settler report, checker verdict and first-real checks together
   in `b3_driver_report_<D>_settle.json` in the run dir.
3. Retry any earlier date that has a `daily_pass` ledger line but
   no `settled_pass` line, up to D+5. Settler re-runs are
   idempotent; conflicts are listed, never rewritten. After D+5,
   stop retrying and list the date for the coordinator
   (postponed/void-pending fixtures, grader-gap days).
4. Report ONE status line per date in chat: verdict (PASS_SETTLED
   / NOT_SETTLED / NO_FILE), counted rows, closing coverage and
   explicit-ok/miss. NOT_SETTLED after D+5 escalates. Goal Bounds /
   Excluded Goals (and team_totals/corners/both_halves) shipped
   legs stay pending and listed as ungradeable until grader
   coverage lands — never invented, never silently dropped; such a
   day cannot reach PASS_SETTLED until then, and that does not
   block the daily clock.

On PASS_SETTLED the driver appends one deduped `settled_pass`
ledger line with counted rows, closing coverage and
explicit-ok/miss, feeding the sample totals. Decision bar
unchanged: at least 28 counted days AND at least 300 settled
blocked swaps, plus the standing conditions (closing coverage
>=80% over the sample). Nothing here promotes, keeps, removes or
narrows any rule.
