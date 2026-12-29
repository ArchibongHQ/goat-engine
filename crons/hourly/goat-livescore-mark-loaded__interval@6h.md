---
id: goat-livescore-mark-loaded
title: Livescore backfill — mark loaded + promote bank (post-refresh)
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: interval
  timezone: Africa/Lagos
  at: 2026-12-06T17:47:00
  every: 6h
timeout_secs: 1800
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
Livescore backfill post-refresh step (C1 wiring, 6 Dec 2026). Runs ~15 min after each 6-hourly history-DB refresh (refresh at ~11:32 / 17:32 / 23:32 / 05:32 WAT; this job at ~11:47 / 17:47 / 23:47 / 05:47 WAT). Two local, idempotent, fail-closed commands — no fetches, no booking, no live-file edits except the queue and the bank:

1. Mark loaded: `cd /home/hatch/workspace/scratch/livescore-backfill-2026-12-06 && nice -n 10 python3 s3-loader-bank/livescore_backfill_loader.py mark-loaded --all --data-dir /home/hatch/workspace/scratch/livescore-backfill-2026-12-06/data`
   Marks a queue day loaded=True only after a verified load (packet exists AND every packet fixture has a livescore row in the DB). Refuses unverified dates (fail-closed).
2. Promote bank: `nice -n 10 python3 s3-loader-bank/livescore_backfill_loader.py promote`
   Merges staged player-bank rows (data/bank-stage/) into the goal-dir player bank (already-promoted files are skipped).

Run both in order. Read the JSON output (marked / not_verified / errors; promoted / already_present / skipped). Log the counts to the daily log ~/memory/YYYY-MM-DD.md. Routine runs are SILENT (no chat message). Report to the main chat ONLY if a command fails (non-zero exit or an errors entry) or if a large batch is marked/promoted at once (a full week of backfill dates). Never touch live files, never book, never edit MEMORY.md, never import analyse_batch4.py or analyze_batch6.py.
