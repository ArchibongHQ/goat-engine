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
GOAT AI pipeline health check (E1 + delivery completeness guard F-317/F-320, Peter approved 11 Dec 2026). Run: `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/pipeline_health.py check --runs-root ~/workspace/daily-runs`. Dead-man's switch on absence of output: exit 0 = board present, fewer than 2 consecutive pipeline failures, and delivery complete across ledger-recorded channels (Telegram codes/report/all-fixtures; WhatsApp board/all-fixtures/Feeling Lucky — a scheduled self-recording WhatsApp job covers its family until fire time + 30m grace, F-361, since jobs fire 06:10/06:12/07:15 after this check; main codes/report/all-fixtures) — end quietly, no chat message. Exit 2 = alert: surface every ALERT line verbatim in this chat immediately, naming where the run stopped if recorded and any missing delivery family/channel. An unreadable/missing delivery ledger past 06:00 WAT is an alert, never silence. Never retry, restart, book, resend, or deliver a board from this job; alerting only. Fail-open: if the script itself errors, report that error in this chat (a broken checker must not be silent).
