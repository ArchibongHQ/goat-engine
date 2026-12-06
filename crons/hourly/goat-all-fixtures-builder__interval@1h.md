---
id: goat-all-fixtures-builder
title: G.O.A.T. — all-fixtures file builder (separate job)
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: interval
  timezone: Africa/Lagos
  at: 2026-12-06T14:01:54
  every: 1h
timeout_secs: 3600
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  tags: [cron:automatic-interval-anchor]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","provider":"main","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
Build and deliver the G.O.A.T. all-fixtures file for today, independent of the daily pipeline. This job exists because pipeline step 9B has no owner and has been skipped 4 of the last 5 days (F-223): the file was built only once (5 Dec, withheld), and on 6 Dec the pipeline blocked at verification, the recovery was manual and skipped step 9B, and the builder was never synced into the run folder. This job is the safety net that makes the second board happen without anyone remembering it.

Run every hour. For today's date in Africa/Lagos, let RUN = ~/workspace/daily-runs/<today's date>:
1. GUARD: if RUN/report.html AND RUN/codes.json do NOT both exist yet (the board is not ready), exit quietly — that is normal before the board delivers. If RUN/all_fixtures_<today's date>.html already exists, exit quietly — nothing to do.
2. GUARD (no retry loop): if RUN/all_fixtures_withheld_<today's date>.json exists (a build/verify already failed today and was recorded as WITHHELD), exit quietly — do not retry until tomorrow. A failed build is recorded once, not retried every hour.
3. SYNC: copy ~/workspace/goals/daily-oracle-report-pipeline/files/build_fixtures_file.py and verify_fixtures_file.py into RUN/ (overwrite the run-folder copies). These are the live canonical scripts; never edit them, only sync them.
4. BUILD: run `python3 RUN/build_fixtures_file.py --run-dir RUN --date <today's date>` to write RUN/all_fixtures_<today's date>.html — one block per fixture in fixtures.json, each with a 'Fixture data' dropdown (enriched stats; MSport 1X2 odds comparison ONLY — no OddsPapi, no OddsPortal; xG & missing info; all markets & odds). Spec: ~/workspace/your_files/daily-oracle-plan/goat-fixtures-html-plan-2026-12-02.md.
   OOM CAUTION (critical): the 6 Dec events.json is 877 MB. NEVER json.load it whole (it OOMs). Read build_fixtures_file.py's source FIRST (run-folder scripts execute on invocation — never run one with --help/-h/bare). If the builder does a full json.load of events.json, do NOT run it as-is. Stream events.json (ijson or line-by-line) or build from the smaller fixtures.json + verdicts.json + slips.json if the builder supports that path — but only without changing its output contract. If it cannot be built safely without OOM, do NOT force it: record a WITHHELD (step 6) with the evidence and stop. Do NOT delete files to free memory.
5. VERIFY: run `python3 RUN/verify_fixtures_file.py --run-dir RUN --html RUN/all_fixtures_<today's date>.html --codes-json RUN/codes.json`. All 9 checks must pass.
6. DELIVER (only if all 9 checks pass): deliver RUN/all_fixtures_<today's date>.html as a second document to all three channels, immediately after the board report: (a) this chat (attach the file); (b) Telegram to @goat_punter_bot, chat 1115144531 — TELEGRAM LEDGER TRAP (found 6 Dec): the pipeline's send_telegram.py send-document hardcodes the ledger artifact as report.html, which is already SENT for the day, so a plain send is REFUSED by the ledger. Do NOT use --ledger-override (it would mark the report delivery as SUPERSEDED). Instead send through a distinct-artifact path that reuses the pipeline's own transport (api_post_multipart) and ledger functions but records the send under the distinct artifact `all_fixtures` in the main ledger (on 6 Dec this was done via a thin wrapper; if that wrapper is gone, write a durable one in the goal files dir — never in /tmp, which vanishes on VM restart). A Telegram failure is recorded and never blocks the chat delivery; (c) WhatsApp via the established runonce-cron path (same as the board delivery — a runonce cron that sends the file to the WhatsApp side chat). Report the delivery (which channels got it, any failure) in this chat.
7. FAILURE RULE: the fixtures file must never block the board. If the build or any check fails, do NOT deliver a broken file. Write RUN/all_fixtures_withheld_<today's date>.json naming the failing check (same pattern as the board's WITHHELD page), report the failure in this chat with the failing check named, and stop for today (the marker file in step 2 prevents an hourly retry loop).
8. NEVER: rebook, mint codes, change codes.json/report.html/slips.json/verdicts.json, or touch the board. Never put a credential in chat, a file, a log, or a command argument. Never run a run-folder script with --help/-h/bare. Never import analyse_batch4.py / analyze_batch6.py (no __main__ guard — import executes them).
