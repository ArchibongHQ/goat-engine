---
id: goat-football-charts-refresh
title: GOAT AI — Football Charts weekly refresh, Sundays 05:00
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: weekly
  timezone: Africa/Lagos
  time: 05:00:00
  dow: [Sun]
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","provider":"main","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
Weekly refresh of the Football Charts database (D2, landed 2 Dec 2026). Run, in order:
1. `python3 ~/workspace/daily-runs/databases/football_charts/fetch.py --out-dir ~/workspace/daily-runs/databases/football_charts`
2. `python3 ~/workspace/daily-runs/databases/football_charts/derive.py --fc-dir ~/workspace/daily-runs/databases/football_charts`

The fetch refuses (exit 2) on row-count/checksum/version mismatch — that is a deliberate gate, not a crash. On ANY failure (fetch exit 2, checksum/version mismatch, derive failure), report to this chat immediately with the error and the refusal reason — NEVER silently keep a stale file. On success, end with a one-line note (rows/divisions refreshed, derived file rewritten) and no further message. A newer published version changes VERSION_PIN in fetch.py + derive.py together and re-runs the league-list verification against a fresh board (the 12-fixture gain must be re-measured, not assumed). Never book, never send, never deliver a board. This cron is NOT part of the 04:15 pipeline.
