---
id: goat-daily-compression
title: G.O.A.T. — daily run-folder compression, 10:00
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: daily
  timezone: Africa/Lagos
  time: 10:00:00
timeout_secs: 3600
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
G.O.A.T. daily run-folder compression (Gap A storage fix, approved 6 Dec 2026).

Run: `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/compress_old_runs.py` with its defaults. It compresses big text files (JSON/HTML/CSV/log, >= 1 MiB) in run folders dated at least 2 days old — today and yesterday stay raw (morning scoring reads yesterday's folder, the pipeline reads today's). Each file is verified by round-trip decompress-check (byte count + sha256) BEFORE its original is removed; failures keep the original. Every compression is journalled to `~/workspace/goals/daily-oracle-report-pipeline/hidden_files/compression_manifest.jsonl`; runs log to `.../hidden_files/compression.log`.

Report briefly in this chat after each run: files compressed, bytes before -> after, bytes saved, any failures (name them — their originals were kept). If the script exits 1, say so plainly with the failing file names. Never compress, delete, or otherwise touch today's or yesterday's run folder — the script enforces this by date, and this job must not override it with flags. If a restore is ever needed, the script has `--restore <file.gz>` (verified against the manifest).
