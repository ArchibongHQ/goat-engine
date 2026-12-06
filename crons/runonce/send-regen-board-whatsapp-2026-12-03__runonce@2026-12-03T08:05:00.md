---
id: send-regen-board-whatsapp-2026-12-03
title: Send regen board to WhatsApp 2026-12-03
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: runonce
  timezone: Africa/Lagos
  at: 2026-12-03T08:05:00
delivery:
  - chat_id: 63900d8c-9e95-41f7-9cae-791f1141a763
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false}'
  presentation_locale: en-US
---
One-time delivery job: deliver the REGENERATED 3 Dec 2026 G.O.A.T. board (Phase 1 engine regen) to the WhatsApp side chat. This is a delivery only — do not re-book, re-render, or modify any file, and do not send to any other chat.

Files (read-only):
- Report: ~/workspace/daily-runs/2026-12-03/regen_phase1/report.html (7,214,287 bytes, md5 0dad9d87ccf1c598085097de361b0d95)
- Codes text: ~/workspace/daily-runs/2026-12-03/regen_phase1/telegram_codes_message.txt (2,178 chars)

In your final message (which is delivered to the WhatsApp side chat): attach the report.html file, and include the full codes text from telegram_codes_message.txt. State the correction plainly: the morning board's Lottery code J9RKFC is SUPERSEDED by XWYMVW (37/40 legs @1070.99 live-bound); the other 6 codes are UNCHANGED (JKJEBR, JQ0URZ, HW9WT7, JVB99P, JCTKZQ, JMCU84 — same tickets, re-bound at current odds); the Overnight code S4J5NU is UNCHANGED; 3 odds and Match result 10 have no codes (no qualifying selections). Also note the Lottery booked short at 37/40 (3 legs dropped on transient SportyBet fetch failures, all verified "Not start" on re-check) and the all-fixtures file stays WITHHELD (midday/news/team_news.json missing).

Do not re-book or mint any code. Do not touch either booking journal. The regen codes were already verified live via share READ (XWYMVW 37 selections, JKJEBR 27, JQ0URZ 28, HW9WT7 12) and the regen report codes were verified to match codes.json exactly.
