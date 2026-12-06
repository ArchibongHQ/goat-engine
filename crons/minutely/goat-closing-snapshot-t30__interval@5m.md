---
id: goat-closing-snapshot-t30
title: G.O.A.T. — closing snapshot (T-30m), every 5 min
enabled: true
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
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
Every 5 minutes, snapshot SportyBet odds for today's fixtures that are 25–35 minutes from kickoff (E3, landed 2 Dec 2026). Run: `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/closing_snapshot_driver.py --run-dir ~/workspace/daily-runs/<today's date in Africa/Lagos> --extra-verdicts early_verdicts.json` — it snapshots fixtures 25–35 minutes from kickoff into closing_prices.json (scoring's preferred close path), so a close exists even when a tick's T-20 capture misses a fixture. The driver reads today's verdicts.json plus the 22:00 early pass's early_verdicts.json; if verdicts.json does not exist yet (the 02:00 run has not produced a board), exit quietly — that is normal before ~05:00. "0 entries" is normal outside the 25–35-minute windows. Never book, never send, never deliver a board. Silent on success: if the driver ran and wrote its entries (or found no due fixtures), end the run with a one-line internal note and NO chat message. Only report to this chat if the driver itself failed (an exception, a transport error, or a write failure). Known gap (not a blocker): the T-30m odds-only re-snapshot (closing_odds_snapshot.py) has no driver yet — the T-20 sweep's capture already yields a valid closing. NOTE (split 5 Dec 2026, Peter approved): this job runs ONLY the T-30m driver. The T-20 sweep runs in the separate job goat-closing-sweep-t20, offset ~2.5 minutes earlier, so each script gets its own execution window — the combined tick was timing out on SportyBet rate-limit backoffs.
