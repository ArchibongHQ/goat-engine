---
id: goat-history-loader-refresh
title: G.O.A.T. history DB refresh — re-run the loader as backfill lands
enabled: true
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
G.O.A.T. historical database refresh (Karpathy Loop Phase 1, Step 5). Peter ordered 3 Dec 2026 ~11:02 WAT: keep filling the database until everything is grabbed or all that can be got. The backfill lands new days continuously; this job folds them into the database.

Loader: ~/workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/c-database/load_goat_history.py — one idempotent script, full reload, ~4–6 min per run. Database: ~/workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/c-database/goat_history.db (LIVE — landed in live files at the Phase 1 exit review, 3 Dec ~23:49 WAT). The loader reads the backfill inbox from the staging dir (read-only input) and writes ONLY the live DB.

Each run:
1. Single-instance guard: run under flock on ~/workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/c-database/loader.lock. If the lock is held (a loader already running), exit quietly — never run two loaders concurrently (SQLite WAL, single writer).
2. Run: `cd ~/workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/c-database && flock -n loader.lock python3 load_goat_history.py` and append the output to ~/workspace/goals/daily-oracle-report-pipeline/hidden_files/goat_history_loader.log.
3. Read the final counts from the output (fixtures, results, backfill rows). On success, finish with a one-line internal note and NO chat message, and log the counts to the daily log ~/memory/YYYY-MM-DD.md. Report to the main chat ONLY if the loader fails (with the error) or if a run loads a large new batch (a full week of backfill dates at once) — a routine refresh is not a message.
4. Never import analyse_batch4.py or analyze_batch6.py (no __main__ guard — importing executes them). Never touch live files, never book, never edit MEMORY.md.
