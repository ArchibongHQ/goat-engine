---
id: goat-backfill-watchdog
title: G.O.A.T. backfill watchdog — restart the results backfill if it died
enabled: true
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
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
G.O.A.T. SportyBet results backfill watchdog (Karpathy Loop Phase 1, Step 1). Peter ordered 3 Dec 2026 ~11:02 WAT: keep filling the historical database with retries, respecting platform limits, until everything is grabbed or all that can be got.

Staging: ~/workspace/scratch/karpathy-loop-phase1-2026-12-03/a-backfill/
Runner: ./run_backfill.sh (chains backfill_results.py list sweep, then backfill_e2.py --all). Both stages are resumable from state_results.json / state_e2.json and safe to re-run. Single-instance guard: flock on ~/workspace/scratch/karpathy-loop-phase1-2026-12-03/a-backfill/backfill.lock — NEVER start a second runner. The scripts already pace themselves (2.0 s between requests, 3.0 s in the 04:00–06:30 and 11:30–13:00 pipeline windows) and retry rate-limit (bizCode 19411) with escalating backoff. Do not change the pacing or the retry logic.

Each run:
1. Test the lock: `flock -n <lock> true`. If it FAILS, a runner is alive — finish with a one-line internal note and NO chat message.
2. If the lock is free, the runner is dead. First check whether the backfill is COMPLETE: tail runner.log for the final "runner: E2 sweep exited rc=0; done" line AND read state_e2.json (events_done == events_total, total > 0). If both hold, the backfill is finished — report completion to the main chat (dates covered, total events, E2 %, retention cutoff found) and disable this job with cron.update (enabled=false) so it stops firing. Do NOT restart the runner.
3. If not complete, restart the runner detached so it survives the session: `cd <a-backfill> && setsid nohup flock -n "$PWD/backfill.lock" ./run_backfill.sh >> runner.log 2>&1 < /dev/null &` — then verify within the same run that it is alive (ps shows backfill_results.py or backfill_e2.py, and the flock test now fails). If the restart fails, report the failure to the main chat with the error; do not retry in a loop.
4. Log restarts to the daily log ~/memory/YYYY-MM-DD.md. A restart is worth one short chat message; a quiet run is not.

Scope: this job ONLY watches and restarts the free SportyBet results backfill. It does not touch gismo (bulk use prohibited), Sportradar (trial gated on Peter's email), paid sources (D18 deferred), or Archangel (licence gate closed). It never books, never touches live files, never edits MEMORY.md.
