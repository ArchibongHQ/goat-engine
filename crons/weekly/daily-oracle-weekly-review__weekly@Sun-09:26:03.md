---
id: daily-oracle-weekly-review
title: G.O.A.T. — weekly review, Sundays 09:00
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: weekly
  timezone: Africa/Lagos
  time: 09:26:03
  dow: [Sun]
timeout_secs: 3600
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  tags: [cron:timing-window:3600s]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
Weekly ORACLE review. Compile the past week's daily runs from ~/workspace/daily-runs/ (verdicts, results, booking logs): hit rate and ROI by verdict, market type, league and odds band; closing-line value summary; the week's worst misses and what each one teaches; calibration drift (confidence vs actual hit rate by odds band); and league-gate recommendations (leagues to drop or downgrade to lean-only). Update the rolling 30-day calibration tracker. Deliver the weekly review to this chat with the key numbers and the recommended engine changes. First review: Sunday 7 Dec 2026. Do not place any bet, book any code, or change the daily pipeline — recommendations only, for Peter to approve.
