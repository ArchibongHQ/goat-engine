---
id: send-regen-v2-fixtures-whatsapp-2026-12-03
title: G.O.A.T. — send v2 all-fixtures file on WhatsApp, 3 Dec 2026
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: runonce
  timezone: Africa/Lagos
  at: 2026-12-03T11:46:00
delivery:
  - chat_id: 63900d8c-9e95-41f7-9cae-791f1141a763
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
Send the user today's G.O.A.T. all-fixtures file (v2 regen board) on WhatsApp. The verified file is at ~/workspace/daily-runs/2026-12-03/regen_phase1_v2/all_fixtures_2026-12-03.html (7,611,040 bytes, sha256 4f05731dfbb97d9a05e0d7367ce1e309fe4cdcb85fd18ae94019295c271d95a8; verification: 9/9 checks passed, byte-identical across two builds; no booking data in the file). In your final reply, attach that file as a document and write one line: "Today's all-fixtures file — 3 Dec 2026 (v2 regen board), all 132 fixtures with the full record per fixture (stats, MSport odds comparison, xG & missing info, all markets). No booking data." Do nothing else: do not rebuild the file, do not book, do not change any code, cron, journal, or ledger, do not send anything to any other chat.
