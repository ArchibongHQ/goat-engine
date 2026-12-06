---
id: goat-loop-experiment-cycle
title: G.O.A.T. Loop — nightly experiment cycle, daily 07:00
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: daily
  timezone: Africa/Lagos
  time: 07:00:00
timeout_secs: 6000
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
G.O.A.T. Karpathy Loop — nightly experiment cycle (audit recommendation #3). Run the next queued experiment specs (at most 3 per run) through the frozen evaluator, from ~/workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/d-evaluator-loop/: `python3 run_experiment.py <spec.json> [budget_seconds]` (default budget 1800s). Spec queue: the specs/ dir in the same folder plus any new specs the research trigger has proposed and staged for review. FIRST live run after the restart: re-test P2-002 (combined soften T=1.5 + shrink 0.5, the leading hypothesis) on the expanded v1.0.5 held-out (n=926 decisive) — a staging rehearsal (P2-201-R926, 6 Dec) already showed Δ −0.000958 DISCARD-noise on n=926, so expect the same; log it live either way. FIRST, before running any new spec (Decision 8, Peter approved 6 Dec 2026): re-validate existing keeps against the current held-out set — `python3 revalidate_keeps.py` — and log the outcome per keep (REVALIDATED or REVALIDATION FAILED — DISCARDED) in the experiment log. A keep that no longer beats the baseline on the expanded held-out set is discarded; report any failed re-validation in the run summary and continue with the new specs (never re-run a discarded keep as if it still stood). Every run logs to the live experiment_log.jsonl + experiment_log.md (no log entry, no experiment). A KEEP is no longer provisional on n grounds (gate MET at n=926) but still queues for the Sunday weekly review — never land a keep, never write a live engine file, never touch the evaluator, the checker, the gate, the DB, or program.md. If a new scored day has landed, the evaluator re-pins automatically (Decision 9, Peter approved 6 Dec 2026 — repin.py recomputes the baseline, updates evaluator_pin.json + baseline.json with backups, and logs it loudly); the cycle continues on the re-pinned baseline and the re-pin is reported in the run summary. Only STOP the cycle and report it if the re-pin itself fails loudly (IncompleteInputError — shrinkage or incomplete data, never growth); do not work around that guardrail. Report a one-paragraph summary per run to the main thread (specs run, Δ values, statuses). Do not edit MEMORY.md; observations go to ~/memory/YYYY-MM-DD.md.
