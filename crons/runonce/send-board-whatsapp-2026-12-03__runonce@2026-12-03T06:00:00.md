---
id: send-board-whatsapp-2026-12-03
title: Send 3 Dec board to WhatsApp
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: runonce
  timezone: Africa/Lagos
  at: 2026-12-03T06:00:00
delivery:
  - chat_id: 63900d8c-9e95-41f7-9cae-791f1141a763
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false}'
  presentation_locale: en-US
---
Send the G.O.A.T. board for Thursday 3 Dec 2026 to Peter's WhatsApp chat. The board is already built, booked and delivered in the main chat and on Telegram — this job is only the WhatsApp copy.

Read the finished board from ~/workspace/daily-runs/2026-12-03/: codes.json (the 8 slip codes) and telegram_codes_message.txt (the summary text with the Strongest 5 and the notes). Your final message IS the delivery: write the board summary with every slip code, legs and combined odds (100 odds JKJEBR 27@163.18; 1000 odds JQ0URZ 28@256.19; Lottery ticket J9RKFC 33@529.24; 20,000 odds HW9WT7 12@22.38; Defensible 10 JVB99P 10@7.02; Halves 10 JCTKZQ 9@6.00; Corners 10 JMCU84 1@1.57; Overnight S4J5NU 11@50.87; no code for 3 odds or Match result 10), plus the honest notes (Lottery booked short 33/40 on a SportyBet rate-limit; 1000 odds reached only 256.19, pool exhausted; Overnight is S4J5NU, the early-pass slip), and attach the report file ~/workspace/daily-runs/2026-12-03/report.html as a file attachment using the sandbox link format on its own line.

Do NOT send the all-fixtures file — it is withheld (midday/news/team_news.json missing) and follows after the ~12:00 midday pass. Do not re-book, re-analyse or change anything. If report.html is missing, say so plainly and stop.
