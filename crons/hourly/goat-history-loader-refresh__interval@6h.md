---
id: goat-history-loader-refresh
title: GOAT AI history DB refresh: re-run the loader as backfill lands
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: interval
  timezone: Africa/Lagos
  at: 2026-12-03T11:32:16
  every: 6h
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  tags: [cron:automatic-interval-anchor]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","provider":"main","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
GOAT AI historical database refresh (Karpathy Loop Phase 1, Step 5). Peter ordered 3 Dec 2026 ~11:02 WAT: keep filling the database until everything is grabbed or all that can be got. The backfill lands new days continuously; this job folds them into the database.

Loader: ~/workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/c-database/load_goat_history.py: one idempotent script, incremental since 17 Dec 2026: unchanged sections (run days, backfill dates, external sources) skip by input fingerprint, so a killed run resumes where it stopped; GOAT_LOADER_FULL=1 forces a full reload. Database: ~/workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/c-database/goat_history.db (LIVE: landed in live files at the Phase 1 exit review, 3 Dec ~23:49 WAT). The loader reads the backfill inbox from the staging dir (read-only input) and writes ONLY the live DB.

Each run:
1. Single-instance guard: run under flock on ~/workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/c-database/loader.lock. If the lock is held (a loader already running), exit quietly: never run two loaders concurrently (SQLite WAL, single writer).
2. Run detached, never foreground: foreground dispatch timeouts killed three runs at 104, 60 and 92 minutes on 16 to 17 Dec 2026. First append a unique marker line to ~/workspace/goals/daily-oracle-report-pipeline/hidden_files/goat_history_loader.log (for example `=== loader run <WAT timestamp> ===`) and note the log byte offset after it. Then launch `cd ~/workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/c-database && nohup flock -n loader.lock python3 -u load_goat_history.py >> ~/workspace/goals/daily-oracle-report-pipeline/hidden_files/goat_history_loader.log 2>&1 &`. Poll only the log bytes past the marker for the DONE line and final counts: the log holds DONE lines from earlier runs, and reading one of those reports stale success. If nothing appears past the marker and no loader process is running, flock refused because a previous detached run still holds the lock; wait for that run and report its outcome from past its own marker, never from an older DONE.
3. Read the final counts from the output (fixtures, results, backfill rows). On success, finish with a one-line internal note and NO chat message, and log the counts to the daily log ~/memory/YYYY-MM-DD.md. Report to the main chat ONLY if the loader fails (with the error) or if a run loads a large new batch (a full week of backfill dates at once): a routine refresh is not a message.
4. Never import analyse_batch4.py or analyze_batch6.py (no __main__ guard: importing executes them). Never touch live files, never book, never edit MEMORY.md.
