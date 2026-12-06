---
id: goat-whatsapp-corrected-board-2026-12-04
title: G.O.A.T. — corrected board to WhatsApp, 4 Dec 2026
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: runonce
  timezone: Africa/Lagos
  at: 2026-12-04T13:15:00
delivery:
  - chat_id: 63900d8c-9e95-41f7-9cae-791f1141a763
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
Deliver the CORRECTED G.O.A.T. board for Friday 4 Dec 2026 to the WhatsApp side chat (this job's delivery target). This board supersedes the morning board (delivered ~10:29 WAT with short codes).

Read the codes text from /home/hatch/workspace/daily-runs/2026-12-04/telegram_codes_message.txt and send it as your message to the WhatsApp side chat — it carries all 10 corrected codes (3 odds NBEU9E 5/5 @2.59, 100 odds GJE4TK 27/30 @59.62, 1000 odds T8GJ2L 34/38 @593.91, Lottery W504CN 37/40 @333.91, 20,000 odds L60BSK 10/11 @24.15, Defensible 10 XRFSJE 9/10 @15.89, Match result 10 WVGBCX 10/10 @2.00, Halves 10 H0XSW0 8/10 @6.43, Corners 10 NX0KW9 3/3 @4.02, Overnight ZU18G8 4/6 @1.89). Total on slips: 147 of 163 intended legs (11 lost to kickoff, 3 to a dead market, 2 Overnight legs correctly excluded; 0 lost to the rate limit).

Also send the two files as documents to the same WhatsApp side chat:
- Report: /home/hatch/workspace/daily-runs/2026-12-04/G.O.A.T. Punter Report - Friday - 4-12-2026.html (md5 cfd78c7464ea6f5b79cb8947adb028c6)
- Fixtures: /home/hatch/workspace/daily-runs/2026-12-04/all_fixtures_2026-12-04.html

Do NOT re-book anything. Do NOT send to any other chat. If a send cannot be confirmed in-run, say so plainly in your result (the morning's job reported "failed" only because it could not confirm in-run, while the message had in fact arrived — so report what you actually did, and do not re-send a duplicate if the first send succeeded).
