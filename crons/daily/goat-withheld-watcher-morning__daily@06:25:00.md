---
id: goat-withheld-watcher-morning
title: GOAT AI — WITHHELD watcher, 06:25 morning
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: daily
  timezone: Africa/Lagos
  time: 06:25:00
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
Q74 SEMANTIC WATCHDOG (18 Dec 2026, line 224): before anything else, run `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/pipeline_watchdog.py --semantic --run-dir ~/workspace/daily-runs/<today's date in Africa/Lagos>` so the timestamped record lands in watchdog_alerts/ by 06:30 WAT whether the board is healthy, withheld or missing. The script sends the Telegram alert itself on a failed check and records the message id, or the send error. Report the record status in your reply. A missing record is a defect to name, never silence.

WITHHELD watcher — morning window — for the GOAT AI daily pipeline (Peter's decision, 1 Dec 2026 ~18:03 WAT). Check today's run folder ~/workspace/daily-runs/<today's date in Africa/Lagos>/ for withheld_<today's date>.json. If no such file exists, or its status is already "fixed", end quietly with no message — nothing to do. If it exists with status "withheld", attempt the fix: read the failing_checks in the event file, fix each one against the run folder's files (correct the board data, the verdicts/slips, or the gate code — whichever the evidence names; never invent data, never place a bet, never mint a code, never log in), then re-run the gate: `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/tests/run_tests.py` (must pass), `validate_board.py` on the corrected verdicts + slips (must exit 0), and `run_checklist.py <run folder> --verdicts verdicts.json --slips slips.json --booking booking_<date>.json --codes codes.json --final` (must exit 0). Record every fix attempt in the event with `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/emit_withheld.py <run folder> --record-attempt "<what was tried>"`. If the gate clears: rebuild the report (re-run build_report.py), deliver the corrected board in this chat with a short correction note stating it supersedes the WITHHELD page (attach the report, give the codes), and mark the event fixed with `emit_withheld.py <run folder> --resolve --superseded-by "corrected board delivered <time>"`. Fixtures that have already kicked off are excluded per the normal 30-minute buffer rule, matching the booker. If the gate does NOT clear: record the attempt, leave the WITHHELD page standing, and report briefly in this chat what was tried and what still blocks (do not re-send the WITHHELD page). Do not loop: this watcher fires once per window; the evening window retries. If the run folder does not exist yet (the run hasn't finished), end quietly. WITHHELD PREVENTION (20 Dec 2026): before claiming a fix is underway, run `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/withheld_prevention.py <run folder> --record-dispatch --owner withheld-watcher --dispatch-id <this watcher run id>`; it separates root causes from downstream booking PENDINGs, names the owner lane, prevention guard and proof per cause, and fails closed (exit 3) when the WITHHELD event, page, ledger notice or fresh dispatch record is missing. Fix root causes in the printed order only, never downstream PENDINGs, and re-run it after every fix attempt; a changed cause fingerprint needs a new dispatch record.
