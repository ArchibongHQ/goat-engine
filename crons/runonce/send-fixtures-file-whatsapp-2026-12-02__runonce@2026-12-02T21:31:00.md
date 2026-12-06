---
id: send-fixtures-file-whatsapp-2026-12-02
title: Send today's fixtures file to WhatsApp
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: runonce
  timezone: Africa/Lagos
  at: 2026-12-02T21:31:00
delivery:
  - chat_id: 63900d8c-9e95-41f7-9cae-791f1141a763
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
Send the user today's G.O.A.T. all-fixtures file on WhatsApp. The verified file is at ~/workspace/daily-runs/2026-12-02/all_fixtures_2026-12-02.html (8,144,238 bytes, sha256 d36e0d15c888383606bff0cdc5cb2fac113cc8d671e3727fed0d60b0e529c2c3; all 9 verification checks passed on 2 Dec evening).

In your final reply, attach that file as a document and write one line: "Today's all-fixtures file — 2 Dec 2026, all 184 fixtures with the full record per fixture (stats, MSport odds comparison, xG & missing info, all markets). No booking data."

Do nothing else: do not rebuild the file, do not book, do not change any code, cron, journal, or ledger, do not send anything to any other chat.
