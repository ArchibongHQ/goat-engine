---
id: goat-closing-retry-t10
title: GOAT AI closing retry queue (T-10), every 5 min
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: interval
  timezone: Africa/Lagos
  at: 2026-12-17T12:03:55
  every: 5m
timeout_secs: 300
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
---
Every 5 minutes, retry SportyBet closing odds for today's fixtures that are 5 to 15 minutes from kickoff and still have no close captured. Run: `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/closing_snapshot_driver.py --run-dir ~/workspace/daily-runs/<today's date in Africa/Lagos> --extra-verdicts early_verdicts.json --retry-missed --pace-seconds 1`. This is the T-10 retry queue (gap fix slice 4, Peter approved 17 Dec 2026): the T-30 snapshot covers 25 to 35 minutes out and the T-20 sweep covers 0 to 20 minutes out, and 16 Dec closing coverage was 140/143 (97.9%) with 3 missed fixtures named. The 5 to 15 minute window sits after the T-20 first-due band, so a fixture in it has already had a T-20 chance and a miss is known; the 5 minute floor leaves fetch and write margin before kickoff; 10 minutes wide at a 5 minute cadence gives two ticks per fixture. Only fixtures with no close in either artifact (closing_prices.json or the T-20 jsonl, strictly pre-kickoff stamps only) are fetched, so the queue never burns the shared SportyBet rate budget refetching a captured close. Shipped selections fetch first, requests paced --pace-seconds 1, the same bizCode 19411 breaker and a 180 second tick deadline apply, and a booking yield defers everything except a shipped selection inside 6 minutes of kickoff. Entries stamp the honest fetch time, so a fetch landing after kickoff writes nothing; a close is never invented or backdated. Entries carry source bookie:close:t10_retry, snapshot window T-5..15 and closing_source_tier sportybet, the same headline tier as the T-30 and T-20 captures, with provenance recorded per pick. Each tick appends a driver t10 record to closing_sweep_ticks.jsonl, and closing_sweep_summary.json carries the t10_retry counts, recovered ids and still-missed ids next to coverage_pct and the named missed fixtures. If verdicts.json does not exist yet, exit quietly; that is normal before about 05:00. "0 entries" is normal when nothing is missed. Never book, never send, never deliver a board. Silent on success: if the driver ran, end the run with a one-line internal note and NO chat message. Only report to this chat if the driver itself failed. Offset: this job starts at xx:x3:55, between the T-20 sweep (xx:x2:40) and the T-30 snapshot (xx:x0:10 and xx:x5:10), so each script gets its own execution window and the shared tick lock is not contended. Enable step: this repo copy ships enabled: false. After the pull request merges and the live files sync to the goal files folder, create the saved cron from this body with enabled: true (the saved-cron sync refuses repo-only bodies, so creation is the step, not a sync), then confirm the first ticks land in closing_sweep_ticks.jsonl with driver t10 before calling it live.
