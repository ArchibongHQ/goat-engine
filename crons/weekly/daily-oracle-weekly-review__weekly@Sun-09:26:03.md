---
id: daily-oracle-weekly-review
title: GOAT AI — weekly review, Sundays 09:00
enabled: false
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: weekly
  timezone: Africa/Lagos
  time: 09:26:03
  dow: [Sun]
timeout_secs: 3600
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  tags: [cron:timing-window:3600s]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
Weekly ORACLE review. Compile the past week's daily runs from ~/workspace/daily-runs/ (verdicts, results, booking logs): hit rate and ROI by verdict, market type, league and odds band; closing-line value summary; the week's worst misses and what each one teaches; calibration drift (confidence vs actual hit rate by odds band); and league-gate recommendations (leagues to drop or downgrade to lean-only). Update the rolling 30-day calibration tracker. Deliver the weekly review to this chat with the key numbers and the recommended engine changes. Do not place any bet or book any code.

Karpathy Loop section (Peter's standing delegation, 3-4 Dec 2026): include the week's Loop experiments, keeps/discards, calibration and hit-rate deltas, and the current held-out pin. For gated keeps only (passed the frozen evaluator and gate), the agent approves and implements by default after verifying each keep (tests + review) before landing; the report lists everything approved/implemented so Peter can revert. Exceptions that still come to Peter first: any change to a standing rule he set (accuracy-first objective, SRL guard, 50-leg cap, no odds ceiling/floor deciding a selection), any touch of the evaluator/verifier, anything needing a paid source/credential/signup, and any keep whose mechanism cannot be explained plainly. General engine recommendations outside gated Loop keeps remain recommendations for Peter to approve, and any recommendation that would reintroduce an odds ceiling/floor or another standing-rule change must be flagged as a Peter decision, not implemented. State closing-odds/CLV coverage plainly where capture was degraded, with tiers kept separate.

Weekly Brier decomposition section: run the deterministic weekly report from the live checkout with the command python3 files/weekly_brier_report.py --daily-runs ~/workspace/daily-runs and include its printed text in the review exactly as produced. The report aggregates the scored picks of the last seven days and splits the mean Brier score into the miscalibration part, the discrimination part, and the uncertainty part for the week as a whole and for each market family. The publishing rule is part of the report. The headline decomposition needs at least one hundred decisive picks and each market family decomposition needs at least thirty decisive picks, and a smaller sample publishes its counts only with the numbers withheld. Never quote a withheld number, never recompute the decomposition by hand, and name every missing window date the report names.
