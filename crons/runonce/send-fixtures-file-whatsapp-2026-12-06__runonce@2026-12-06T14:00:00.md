---
id: send-fixtures-file-whatsapp-2026-12-06
title: G.O.A.T. — send all-fixtures file on WhatsApp, 6 Dec 2026
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: runonce
  timezone: Africa/Lagos
  at: 2026-12-06T14:00:00
delivery:
  - chat_id: 63900d8c-9e95-41f7-9cae-791f1141a763
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","provider":"main","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
Send the user today's G.O.A.T. all-fixtures file on WhatsApp. The verified file is at ~/workspace/daily-runs/2026-12-06/all_fixtures_2026-12-06.html (24,541,306 bytes, sha256 49edda5278edcecd9ddaa7dca6b44c5449204813e7853434124cf056c2a52dee; verification: 9/9 checks passed; no booking data in the file — data file only, no slip codes, no 'stake' word).

Your final message IS the delivery: write the one line below and nothing else, and attach the file as a file attachment using the sandbox link on its own line at the end.

Today's all-fixtures file — 6 Dec 2026, all 648 fixtures with the full record per fixture (stats, MSport odds comparison, xG & missing info, all markets). No booking data.

sandbox://workspace/daily-runs/2026-12-06/all_fixtures_2026-12-06.html

Do nothing else: do not rebuild the file, do not book, do not change any code, cron, journal, or ledger, do not send anything to any other chat.
