---
id: goat-feeling-lucky
title: GOAT AI — Feeling Lucky slip, on board delivery
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: interval
  timezone: Africa/Lagos
  at: 2026-12-09T06:34:58
  every: 30m
timeout_secs: 3600
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  tags: [cron:automatic-interval-anchor, cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
Daily "Feeling Lucky" slip (Peter approved 4 Dec 2026; plan: ~/workspace/your_files/daily-oracle-plan/feeling-lucky-plan-2026-12-04.md). Build one extra acca from the delivered board and book it; the code + per-leg rationale go SEPARATELY on WhatsApp only. Codes only — never log in, never stake money, never place a bet.

TRIGGER (Peter, 9 Dec 2026): tied to BOARD DELIVERY, not a clock time. This job checks every 30 minutes and runs once, at the first check after the day's board is delivered. It never runs twice in a day.

DONE-GUARD (run first): if feeling_lucky_message.txt already exists in today's run folder, the slip was already built and sent today — exit quietly, do nothing. Never mint a second code for the same day.

GUARD (run first, skip if it fails — book nothing, log the skip):
Work from today's run folder ~/workspace/daily-runs/<today's date, YYYY-MM-DD>/. The job runs ONLY if both boards are delivered: report.html AND all_fixtures_<date>.html AND codes.json all exist in the run folder, AND verdicts.json is the final merged board (date = today, run = main). If any is missing, or verdicts.json is a provisional/early-pass board, STOP and log the skip — do not build from a partial or superseded board.

STEPS (only if the guard passes):
1. Build: python3 ~/workspace/goals/daily-oracle-report-pipeline/files/build_feeling_lucky.py --run-dir <run folder>
   Selection (all must hold; thresholds approved by Peter 16 Dec 2026, permanent): supported-only (slip_builder.eligibility), calibrated edge (value_edge) >= +5, confidence >= 65, combined score >= 55 (flag on or off), point EV (ev_value) > 0, lb_ev >= -0.20 when stamped (missing stamp passes and is counted), no Under-direction market, kickoff > booking time + 10 min, not SRL. Up to 8 legs, never a quota.
2. Book (only if legs qualify): python3 ~/workspace/goals/daily-oracle-report-pipeline/files/book_feeling_lucky.py --run-dir <run folder>
   Same E3 share-code route as the main slips, own journal feeling_lucky_journal.json (a re-run never mints a duplicate). Legs whose market no longer exists or whose kickoff is inside 10 min are dropped; the slip books short. One paced retry on bizCode 19411 (180 s wait). Never create a zero-leg code. If the booking fails, record the error and still send the WhatsApp failure message (no silent failure).
3. Message: python3 ~/workspace/goals/daily-oracle-report-pipeline/files/send_feeling_lucky.py --run-dir <run folder>
   Writes feeling_lucky_message.txt (code + per-leg rationale, or the "no slip today" text if 0 legs qualified).
4. WhatsApp send (ledger route, B20 18 Dec 2026; never a hand-created bare runonce, which records no receipt): run python3 ~/workspace/goals/daily-oracle-report-pipeline/files/create_whatsapp_jobs.py --run-dir <run folder> --feeling-lucky-only --feeling-lucky-at <about 5 minutes out, Africa/Lagos>. Then register the goat-feeling-lucky-whatsapp-<date> spec from whatsapp_job_specs.json with cron.add (delivery to the WhatsApp side chat 63900d8c-9e95-41f7-9cae-791f1141a763) and confirm it in cron.list; the job file alone never fires. The job sends feeling_lucky_message.txt exactly and self-records the delivery in the delivery ledger (artifact feeling_lucky, source-file hash) before its final reply, then verifies completeness. Do this even when 0 legs qualified (the "no slip today" message) and even when booking failed (the failure message): Peter hears either way, and the ledger receipt is the proof.
5. Final reply to THIS chat (main chat): ONE line of status only — e.g. "Feeling Lucky: N legs booked, code sent to WhatsApp" or "Feeling Lucky: no slip today, message sent to WhatsApp" or "Feeling Lucky: booking failed, failure message sent to WhatsApp". NEVER include the booking code in this chat — the code goes to WhatsApp only.
