---
id: goat-closing-snapshot-t30
title: GOAT AI — closing snapshot (T-30m), every 5 min
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: interval
  timezone: Africa/Lagos
  at: 2026-12-01T19:00:10
  every: 5m
timeout_secs: 300
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  originating_chat_context_json: '{"chat_id":"15bce10d-346d-4696-a656-14e3888a5131","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
Every 5 minutes, snapshot SportyBet odds for today's fixtures that are 25–35 minutes from kickoff (E3, landed 2 Dec 2026). Run: `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/closing_snapshot_driver.py --run-dir ~/workspace/daily-runs/<today's date in Africa/Lagos> --extra-verdicts early_verdicts.json --pace-seconds 1` — it snapshots fixtures 25–35 minutes from kickoff into closing_prices.json (scoring's preferred close path), so a close exists even when a tick's T-20 capture misses a fixture. The driver reads today's verdicts.json plus the 22:00 early pass's early_verdicts.json; if verdicts.json does not exist yet (the 02:00 run has not produced a board), exit quietly — that is normal before ~05:00. "0 entries" is normal outside the 25–35-minute windows. D-14 (10 Dec 2026): each tick appends a record to <run-dir>/closing_sweep_ticks.jsonl, and once the day's kickoffs have all passed the drivers write <run-dir>/closing_sweep_summary.json with explicit counts — scored candidates, with-close, and missing (a missing count of zero is a real number, not an absence of reporting). The snapshot now covers every scored candidate (fixture-driven due), including fixtures with no shipped pick, and consults the previous day's artifacts for 00:00–00:35 WAT kickoffs. Never book, never send, never deliver a board. Silent on success: if the driver ran and wrote its entries (or found no due fixtures), end the run with a one-line internal note and NO chat message. Only report to this chat if the driver itself failed (an exception, a transport error, or a write failure). Known gap (not a blocker): the T-30m odds-only re-snapshot driver (t30m_snapshot_driver.py) exists but is not wired into any cron (D-14 follow-up) — the T-20 sweep's capture already yields a valid closing. NOTE (split 5 Dec 2026, Peter approved): this job runs ONLY the T-30m driver. The T-20 sweep runs in the separate job goat-closing-sweep-t20, offset ~2.5 minutes earlier, so each script gets its own execution window — the combined tick was timing out on SportyBet rate-limit backoffs. E3 (11 Dec 2026, Peter approved): shipped selections fetch first, requests paced --pace-seconds 1 (drop to 0.5 if tick deadline hits rise); summary carries coverage_pct + named missed fixtures; closing source tier recorded per pick, tiers never pooled in headline CLV.
