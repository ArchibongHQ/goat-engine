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

TRIGGER (Peter, 9 Dec 2026): tied to BOARD DELIVERY, not a clock time. This job checks every 30 minutes and runs once, at the first check after the day's board is delivered. If that board is later replaced, it runs once more for the revised slip (board fingerprint rule below).

DONE-GUARD (run first, board fingerprint, 18 Dec 2026): done means a Feeling Lucky message was already sent for the CURRENT board. The builder stamps each slip with the board fingerprint (hash of date, run and every verdict's fixture, verdict, market, outcome and specifier) and itself refuses to rebuild when the existing message matches the current board fingerprint: if build_feeling_lucky.py prints already built for this board fingerprint, exit quietly, do nothing. If the board was replaced, the fingerprint differs (or the old slip has none), the builder rebuilds and stamps the new slip revised, recording what it supersedes; book, message and send then follow the revised path in steps 2 to 4. Never mint a second code for the same board fingerprint. One-day exception: on 2026-12-18 only, an existing feeling_lucky_message.txt means done regardless of fingerprint, no revised slip that day (Peter instruction 18 Dec 2026; the revised path starts with the next board replacement).

GUARD (run first, skip if it fails — book nothing, log the skip):
Work from today's run folder ~/workspace/daily-runs/<today's date, YYYY-MM-DD>/. The job runs ONLY if both boards are delivered: report.html AND all_fixtures_<date>.html AND codes.json all exist in the run folder, AND verdicts.json is the final merged board (date = today, run = main). If any is missing, or verdicts.json is a provisional/early-pass board, STOP and log the skip — do not build from a partial or superseded board.

STEPS (only if the guard passes):
1. Build: python3 ~/workspace/goals/daily-oracle-report-pipeline/files/build_feeling_lucky.py --run-dir <run folder>
   Selection (all must hold; thresholds approved by Peter 16 Dec 2026, permanent): supported-only (slip_builder.eligibility), calibrated edge (value_edge) >= +5, confidence >= 65, combined score >= 55 (flag on or off), point EV (ev_value) > 0, lb_ev >= -0.20 when stamped (missing stamp passes and is counted), no Under-direction market, kickoff > booking time + 10 min, not SRL. Up to 8 legs, never a quota.
2. Book (only if legs qualify): python3 ~/workspace/goals/daily-oracle-report-pipeline/files/book_feeling_lucky.py --run-dir <run folder>
   Same E3 share-code route as the main slips, own journal feeling_lucky_journal.json (a re-run for the same board fingerprint never mints a duplicate; a changed board books the revised slip and archives the old journal entry as superseded). Legs whose market no longer exists or whose kickoff is inside 10 min are dropped; the slip books short. One paced retry on bizCode 19411 (180 s wait). Never create a zero-leg code. If the booking fails, record the error and still send the WhatsApp failure message (no silent failure).
3. Message: python3 ~/workspace/goals/daily-oracle-report-pipeline/files/send_feeling_lucky.py --run-dir <run folder>
   Writes feeling_lucky_message.txt (code + per-leg rationale, or the "no slip today" text if 0 legs qualified). A slip stamped revised is labelled REVISED automatically.
4. WhatsApp send (ledger route, B20 18 Dec 2026; never a hand-created bare runonce, which records no receipt): run python3 ~/workspace/goals/daily-oracle-report-pipeline/files/create_whatsapp_jobs.py --run-dir <run folder> --feeling-lucky-only [--feeling-lucky-revised when the slip is stamped revised] --feeling-lucky-at <about 5 minutes out, Africa/Lagos>. Then register the goat-feeling-lucky-whatsapp-<date> spec (goat-feeling-lucky-whatsapp-<date>-revised for a revised slip, a distinct job that still self-records under artifact feeling_lucky) from whatsapp_job_specs.json with cron.add (delivery to the WhatsApp side chat 63900d8c-9e95-41f7-9cae-791f1141a763) and confirm it in cron.list; the job file alone never fires. The job sends feeling_lucky_message.txt exactly and self-records the delivery in the delivery ledger (artifact feeling_lucky, source-file hash) before its final reply, then verifies completeness. Do this even when 0 legs qualified (the "no slip today" message) and even when booking failed (the failure message): Peter hears either way, and the ledger receipt is the proof.
5. Final reply to THIS chat (main chat): ONE line of status only — e.g. "Feeling Lucky: N legs booked, code sent to WhatsApp" or "Feeling Lucky: no slip today, message sent to WhatsApp" or "Feeling Lucky: booking failed, failure message sent to WhatsApp". NEVER include the booking code in this chat — the code goes to WhatsApp only.
