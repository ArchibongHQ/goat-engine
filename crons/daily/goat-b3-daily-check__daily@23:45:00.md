---
id: goat-b3-daily-check
title: GOAT AI, B3 live measurement daily check, 23:45
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: daily
  timezone: Africa/Lagos
  time: 23:45:00
timeout_secs: 1800
---

RECORD ONLY — this cron is NOT created yet. Do not create or enable
it until the B3 writer PR (#338), the settler/adapter/checker PR
(#339) and the B3 driver PR have all merged and been live-synced,
in that order. `enabled: false` above is deliberate; the delivery
chat is set by the coordinator at creation time, not here.

When activated, this job runs daily at 23:45 WAT, after the day's
last verifier run and before date rollover. It is record-only and
fail-open: it decides, books and sends nothing, and a driver crash
must never touch the board pipeline.

STEPS (once activated):
1. Run: `cd ~/workspace/goals/daily-oracle-report-pipeline/files && python3 -m engine.b3_driver daily --date <today, YYYY-MM-DD WAT>`
   The main file `~/workspace/daily-runs/<today>/b3_shadow_<today>.jsonl`
   is clock-authoritative; an `early_` file is checked and reported
   but never counts a day on its own.
2. On PASS the driver appends one deduped `daily_pass` line to
   `~/workspace/daily-runs/b3_clock_ledger.jsonl` — that line is
   the only thing that counts a sample day — and writes
   `b3_driver_report_<today>_daily.json` in the run dir, including
   the first-real checks (grader-gap families, Double Chance
   naming, KEEP shipped implied_prob).
3. Report ONE status line in chat: verdict (PASS / FAIL / NO_FILE),
   counted rows, and whether the clock day counted. NO_FILE or
   FAIL escalates to the coordinator the same night: NO_FILE proves
   nothing (the writer writes nothing when zero blocked or the kill
   switch is off) and must never be called a zero day without proof
   a post-merge verifier ran. `/1` rows/files never count.
4. Catch-up: if this run is missed, the 06:30 settler job re-runs
   the daily check for yesterday when no ledger line exists; the
   ledger dedupe makes a late PASS safe and it still counts the
   shadow date.

The sample clock starts on the first main-file daily PASS after
activation, with the first-real checks reviewed before day 2
counts. Decision bar unchanged: at least 28 counted days AND at
least 300 settled blocked swaps, plus the standing conditions
(closing coverage >=80% over the sample). Nothing here promotes,
keeps, removes or narrows any rule.
