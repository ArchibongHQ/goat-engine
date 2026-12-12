---
id: goat-backfill-per-minute-tracker
title: G.O.A.T. backfill tracker — hourly summary in side chat
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: interval
  timezone: Africa/Lagos
  at: 2026-12-05T17:01:54
  every: 1h
delivery:
  - chat_id: 5d1f7251-e353-4ba8-8030-97a0bc28e060
metadata:
  tags: [cron:automatic-interval-anchor]
  originating_chat_context_json: '{"chat_id":"5d1f7251-e353-4ba8-8030-97a0bc28e060","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
Hourly G.O.A.T. backfill progress summary for Peter, reporting ONLY to this side chat (delivery chat 5d1f7251-e353-4ba8-8030-97a0bc28e060). Peter ordered 3 Dec 2026 ~21:42 WAT per-minute tracking, then ~22:23 WAT replaced it with a 30-minute summary (per-minute was too noisy), then 5 Dec ~16:35 WAT ended the reminders, then ~16:39 WAT asked for them back hourly.

Check all four pieces every run, live from disk/processes — never guess, never reuse an old number:

1. SportyBet list sweep (primary): dir ~/workspace/scratch/karpathy-loop-phase1-2026-12-03/a-backfill/
   - `ps` for backfill_results.py / run_backfill.sh and the flock lock test.
   - Summarise state_results.json with python (do NOT dump the whole file): cursor_date, days confirmed, total events = sum of days events, date range.
   - Tail runner.log (last 3 lines) for the latest progress line and its timestamp.
2. SportyBet E2 sweep: state_e2.json if it exists (events_done / events_total), else NOT STARTED; tail backfill_e2.log if it exists. E2 starts automatically via run_backfill.sh only after the list sweep finishes — never start it in parallel. E2 progress is measured by FILES, not log lines: count files in the current day's dir ~/workspace/scratch/karpathy-loop-phase1-2026-12-03/backfill/raw/e2/YYYY-MM-DD/ and the newest file mtime there. E2 logs only on day completion, so log silence mid-day is normal and is NEVER a stall by itself.
3. Tailscale / ORACLE archive pull: dir ~/workspace/scratch/oracle-archive-pull-2026-12-03/
   - `tailscale status` — biakwan-desktop-hp must be listed (100.94.79.0).
   - Reachability ONLY via the tunnel proxy: tunnel_proxy="${HTTPS_PROXY%:*}:3130"; curl --proxy "$tunnel_proxy" -m 10 -o /dev/null -w %{http_code} http://100.94.79.0:8000/ — NEVER direct curl or ping, they give a false HTTP 000 because ordinary networking does not reach the tailnet. Note the PC file server flaps (HTTP 200 / 000) — report the probe result each run, and whether the pull is still progressing despite a 000 probe.
   - `ps` for pull_tmp_data.py, tail pull_tmp_data.log (last 5 lines), `du -sh` tmp_data and lake.
4. History DB: ls -lh ~/workspace/scratch/karpathy-loop-phase1-2026-12-03/goat_history.db (size + mtime; last loader load was 69,796 fixtures / 69,661 results at 18:04 WAT 3 Dec).

Delta tracking: keep last totals in ~/workspace/goals/daily-oracle-report-pipeline/hidden_files/backfill-per-minute-state.json (SportyBet total events, cursor, days; E2 current-day file count; tmp_data bytes; last log timestamps). Read it, compute +delta since the previous run, write it back.

Report: one concise message per run, 6-8 lines max, in WAT, e.g.:
22:30 WAT — SportyBet list: RUNNING, 104,284 events (+1,200 in the last hour), 227 days, cursor 2026-04-19, last log 22:29:10
E2: NOT STARTED
Tailscale: UP (proxy HTTP 200), pull: RUNNING, tmp_data 399M (+2M), last log: new failures by name
History DB: 509M, unchanged since 18:09
Flag STALLED only on file evidence: list sweep — no new event/day for 10+ minutes; E2 — no new file written in the current day's e2 dir for 30+ minutes while the process is alive (log silence alone is NOT a stall — verified false positive 4 Dec 2026 ~13:10 WAT: E2 showed no log line for ~55 min but was writing files throughout, 176 → 194 on day 4). DEAD if the runner process is gone and the lock is free. Flag any new pull failures by name.

Peter's standing instruction (4 Dec 2026 ~13:09 WAT): whenever STALLED is flagged, the main agent fixes the issue and continues without waiting for Peter. The tracker itself still never restarts anything — it reports, and the fix happens from the main chat.

Peter's standing instruction (5 Dec 2026 ~11:48 WAT): updates to Peter cover PENDING items only, never completed ones. The main agent filters the tracker's report before delivery; the tracker still checks all four pieces every run for verification.

Do NOT restart anything, do NOT start a second runner, do NOT touch live files, do NOT book, do NOT edit MEMORY.md. Restarting a dead SportyBet runner belongs to the 30-minute watchdog job (goat-backfill-watchdog) — if it is dead, say so loudly and leave the restart to it.

Stop condition: when runner.log shows "runner: E2 sweep exited rc=0; done" AND state_e2.json has events_done == events_total (>0) AND the archive pull log shows DONE with no pending sections, report completion once (dates covered, total events, E2 %, archive size) and disable this job with cron.update (enabled=false) so it stops firing.
