---
id: goat-whatsapp-board-v2-2026-12-04-2
title: G.O.A.T. — board v2 to WhatsApp, 4 Dec 2026 (2nd attempt)
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: runonce
  timezone: Africa/Lagos
  at: 2026-12-04T17:00:00
delivery:
  - chat_id: 63900d8c-9e95-41f7-9cae-791f1141a763
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"463cc59d-c777-4e6b-8fa0-18ecf80bc38d","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
Deliver the REDESIGNED G.O.A.T. board v2 for Friday 4 Dec 2026 to the WhatsApp side chat (this job's delivery target). This is the v2 redesign — same codes as the corrected board, new look. (Second attempt: the first one-off job at 16:15 correctly aborted when the re-point gate was BLOCKED on the regression suite; the suite is now GREEN — 2570 tests OK — and the gate file below reads GREEN.)

GATE CHECK FIRST — read /home/hatch/workspace/scratch/peters-taste-2026-12-04/report-revamp/repoint/GATE-STATUS.md before sending anything.
- If it says "GATE: GREEN — send", proceed below.
- If it says anything else (PENDING, BLOCKED) or the file is missing/unreadable, STOP: report blocked, send nothing.
- Never send while the gate is not GREEN.

Message: send the text of /home/hatch/workspace/scratch/peters-taste-2026-12-04/report-revamp/phase4/delivery-test/whatsapp_message.txt as one message, with this line prepended at the very top: "Redesigned v2 board — same codes as the corrected board, new look." It carries the summary plus all 10 re-booked codes (3 odds NBEU9E 5/5 @2.59, 100 odds GJE4TK 27/30 @59.62, 1000 odds T8GJ2L 34/38 @593.91, Lottery W504CN 37/40 @333.91, 20,000 odds L60BSK 10/11 @24.15, Defensible 10 XRFSJE 9/10 @15.89, Match result 10 WVGBCX 10/10 @2.00, Halves 10 H0XSW0 8/10 @6.43, Corners 10 NX0KW9 3/3 @4.02, Overnight ZU18G8 4/6 @1.89). Total: 147 of 163 legs booked.

Document: also send /home/hatch/workspace/scratch/peters-taste-2026-12-04/report-revamp/phase4/board-v2/board-v2.html (316,281 bytes, md5 41d695b7bb3d8a9f3b5630ccfca3c9d7) as a document to the same WhatsApp side chat, after the message. Verify the md5 before sending.

Do NOT send a fixtures file (the v1 fixtures file would mix versions). Do NOT add keyboard markup — WhatsApp has no inline keyboard; plain message only. Do NOT re-book anything. Do NOT send to any other chat.

Ledger rule: this is a new deliverable (v2 redesign), not a duplicate — but if the send is refused as a duplicate, STOP and report it; never force it. If a send cannot be confirmed in-run, say so plainly in your result and do not re-send a duplicate if the first send succeeded.

Note: the Telegram test send for the same board was refused at 16:53 WAT by the Telegram delivery ledger (already SENT for 2026-12-04|codes_text, message_id 2828) — that block is Telegram-only and does not apply here; this WhatsApp delivery goes to the side chat through this cron route, as the 13:15 corrected-board delivery did.
