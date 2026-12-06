---
id: goat-loop-research-trigger
title: G.O.A.T. Loop — weekly research trigger, Sundays 11:00
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: weekly
  timezone: Africa/Lagos
  time: 11:00:00
  dow: [Sun]
timeout_secs: 1800
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","provider":"main","event_kind":"message","require_mention":false,"device_id":"4b605817-1a42-4e53-8365-fcb533247bb7"}'
  presentation_locale: en-US
---
G.O.A.T. Karpathy Loop — weekly research-trigger run (audit recommendation #6). Run the stuck → research → propose path once, from ~/workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/d-evaluator-loop/: `python3 run_trigger.py --check-only` first; then `python3 run_trigger.py` (same directory; defaults read `experiment_log.jsonl`, `fixtures/refutations.json`, `evaluator_pin.json` and write to `proposals/`). If a trigger fires for a family with NO worked candidate, the driver prints its research brief and stages nothing: do the live web research yourself (calibration literature, real papers with author+year, each source stating what it claims AND why it applies to THIS component), build the candidate JSON (all fields in `research_trigger.REQUIRED_CANDIDATE_FIELDS`: id, family, component, trigger, kind, transform {name, params, definition, allow_listed}, expectation, falsifier, sources, status STAGED_FOR_REVIEW, evaluation_spec, provenance — a candidate without a falsifier or without sources is never emitted), and re-run with `python3 run_trigger.py --candidate <candidate.json>` to stage it. NO-AUTO-LANDING RULE (non-negotiable, program.md §1.5.1/§1.12): this path only ever PROPOSES. Staged proposals have status STAGED_FOR_REVIEW and are queue entries for the Sunday weekly review. Never land a proposal, never write a live engine file, never touch the evaluator, the checker, the gate, the DB, or program.md. The driver never writes to the experiment log or the DB (its only write is a new `proposals/H7-RTnn.json`); if it ever reports an error (non-zero exit), stop and report the error, do not work around it. Report a one-paragraph summary to the main thread (stuck? which trigger? proposal staged or none? — the driver's SUMMARY line). Do not edit MEMORY.md; observations go to ~/memory/YYYY-MM-DD.md.
