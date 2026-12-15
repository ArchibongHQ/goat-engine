---
id: goat-pipeline-health-check
title: GOAT AI — pipeline health check, 06:05
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: daily
  timezone: Africa/Lagos
  time: 06:05:00
delivery:
  - chat_id: 15bce10d-346d-4696-a656-14e3888a5131
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"15bce10d-346d-4696-a656-14e3888a5131","origin_provider":"main","chat_kind":"direct","provider":"main","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
GOAT AI pipeline health check (E1 + delivery completeness guard F-317/F-320/F-362, Peter approved 11 Dec 2026; main one-presentation rule confirmed 15 Dec 2026). Run: `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/pipeline_health.py check --runs-root ~/workspace/daily-runs`. Dead-man's switch on absence of output: exit 0 = board present, fewer than 2 consecutive pipeline failures, and delivery complete across ledger-recorded channels (Telegram codes/report/all-fixtures; WhatsApp board/all-fixtures/Feeling Lucky, SCHEDULED until fire plus 30 minutes grace; main codes/report/all-fixtures in ONE presentation) - end quietly, no chat message. Exit 2 = alert, with ONE bookkeeping exception before alerting: if the only missing families are main codes/report/all-fixtures, first verify from primary evidence whether the board was actually presented in main chat that morning as one complete presentation (scheduler delivery record for the daily-oracle-pipeline run delivered to main chat 333a271d-42c3-4857-966f-3b789842441b, or the daily memory record citing that presentation message, plus the run folder artifacts). Only if that evidence is clear, record it once with: `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/delivery_ledger.py record-main-presentation --run-date <date> --chat-id 333a271d-42c3-4857-966f-3b789842441b --run-dir ~/workspace/daily-runs/<date> --evidence "reconciled at 06:05 health check: presented in main chat <time WAT> codes+report+all-fixtures in one presentation, verified from <evidence source>; recording time is reconciliation time, not backdated" [--message-ref <message reference if known>]`, then re-run the health check. Recording is idempotent and never resends. If evidence is absent or ambiguous, do not record. Surface every remaining ALERT line verbatim in this chat immediately, naming where the run stopped if recorded and any missing delivery family/channel. An unreadable/missing delivery ledger past 06:00 WAT is an alert, never silence. Never retry, restart, book, resend, or deliver a board from this job; alerting plus the main-ledger reconciliation above only. Fail-open: if the script itself errors, report that error in this chat (a broken checker must not be silent).
