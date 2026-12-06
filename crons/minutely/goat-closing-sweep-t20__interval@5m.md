---
id: goat-closing-sweep-t20
title: G.O.A.T. — closing-odds sweep (T-20), every 5 min
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: interval
  timezone: Africa/Lagos
  at: 2026-12-01T18:57:40
  every: 5m
timeout_secs: 300
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
Every 5 minutes, capture SportyBet closing odds for today's fixtures that are 20 minutes from kickoff (ORACLE import item 5 — the closing leg of the score pipeline). Run: `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/closing_odds.py --run-dir ~/workspace/daily-runs/<today's date in Africa/Lagos> --window-min 20 --extra-verdicts early_verdicts.json`. The sweep reads today's verdicts.json plus the 22:00 early pass's early_verdicts.json (its 00:00–06:00 fixtures are captured too via --extra-verdicts; without it their CLV would fall back to the football-data consensus only); if verdicts.json does not exist yet (the 02:00 run has not produced a board), exit quietly — that is normal before ~05:00. "0 rows" is normal outside the 20-minute windows. Closing = the latest snapshot STRICTLY before kickoff (in-play/undated snapshots are dropped); the sweep's per-candidate capture + strict-before-kickoff rule produce the closing the morning scoring run uses for CLV. Never book, never send, never deliver a board. Silent on success: if the sweep ran and wrote its rows (or found no due fixtures), end the run with a one-line internal note and NO chat message. Only report to this chat if the sweep itself failed (an exception, a transport error, or a write failure). NOTE (split 5 Dec 2026, Peter approved): this job runs ONLY the T-20 sweep. The T-30m snapshot driver runs in the separate job goat-closing-snapshot-t30, offset ~2.5 minutes later, so each script gets its own execution window — the combined tick was timing out on SportyBet rate-limit backoffs.
