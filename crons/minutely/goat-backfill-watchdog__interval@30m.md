---
id: goat-backfill-watchdog
title: G.O.A.T. backfill watchdog — restart the results backfill if it died
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: interval
  timezone: Africa/Lagos
  at: 2026-12-03T11:34:58
  every: 30m
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  tags: [cron:automatic-interval-anchor]
  originating_chat_context_json: '{"chat_id":"5d1f7251-e353-4ba8-8030-97a0bc28e060","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
G.O.A.T. SportyBet results backfill watchdog (Karpathy Loop Phase 1, Step 1). Peter ordered 3 Dec 2026 ~11:02 WAT: keep filling the historical database with retries, respecting platform limits, until everything is grabbed or all that can be got.

Staging: ~/workspace/scratch/karpathy-loop-phase1-2026-12-03/a-backfill/
Runner: one day at a time — `python3 backfill_e2.py --dates <next day>` (never --all, never ./run_backfill.sh). The list sweep is complete (364 ids files in ids/); only the E2 sweep still advances, one day per tick, newest unfinished day first. Resumable from state_e2.json and the per-event files; safe to re-run. Single-instance guard: flock on ~/workspace/scratch/karpathy-loop-phase1-2026-12-03/a-backfill/backfill.lock — NEVER start a second runner. The scripts already pace themselves (2.0 s between requests, 3.0 s in the 04:00–06:30 and 11:30–13:00 pipeline windows) and retry rate-limit (bizCode 19411) with escalating backoff. Do not change the pacing or the retry logic.

Each run:
1. Test the lock: `flock -n <lock> true`. If it FAILS, a runner is alive — finish with a one-line internal note and NO chat message.
2. If the lock is free, the runner is dead. First check whether the backfill is COMPLETE. The test is: EVERY date with an ids file (ids/ids_YYYY-MM-DD.json, 364 dates) appears in state_e2.json "days" with done == total. Do NOT trust events_done == events_total alone — a day killed mid-day never enters state, so that test misreads as complete (it falsely read 7,169/7,169 on 6 Dec while 2026-11-16 was unfinished). If all 364 dates are done, the backfill is finished — report completion to the main chat (dates covered, total events, E2 %, retention cutoff found) and disable this job with cron.update (enabled=false) so it stops firing. Do NOT restart the runner.
3. If not complete, launch ONE day only — never --all, never ./run_backfill.sh. First determine the next day: read state_e2.json and list ids/ids_*.json; the next day is the NEWEST date with an ids file that is not fully done in state_e2.json (done < total, or absent from "days") — currently 2026-11-16, then 2026-11-15, and so on backwards. Before launching, check whether the board booker or pipeline is running: `ps aux | grep -E '[b]ook_main_slips.py|[a]cquire.py|[e]nrich_v2.py|[m]erge_main.py|[a]nalyse_batch' | grep -v grep`. If any match, SKIP this tick — finish with a one-line internal note and NO chat message; the box is saturated and the API is contended, and the next tick will retry. Otherwise launch the single day detached so it survives the session: `cd <a-backfill> && setsid nohup flock -n "$PWD/backfill.lock" python3 backfill_e2.py --dates <NEXT_DAY> >> runner.log 2>&1 < /dev/null &` — then verify within the same run that it is alive (ps shows backfill_e2.py, and the flock test now fails). A single day fits inside the ~2 h VM-restart interval; a 364-day --all sweep does not. backfill_e2.py checkpoints state every 10 events, so a kill mid-day leaves partial progress in state_e2.json (the day re-enters as done < total and resumes from its per-event files). If the launch fails, report the failure to the main chat with the error; do not retry in a loop.
4. Log restarts to the daily log ~/memory/YYYY-MM-DD.md. A restart is worth one short chat message; a quiet run is not.

Scope: this job ONLY watches and restarts the free SportyBet results backfill. It does not touch gismo (bulk use prohibited), Sportradar (trial gated on Peter's email), paid sources (D18 deferred), or Archangel (licence gate closed). It never books, never touches live files, never edits MEMORY.md.
