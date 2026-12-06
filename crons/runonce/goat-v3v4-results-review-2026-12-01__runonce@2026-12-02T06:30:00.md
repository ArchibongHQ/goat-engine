---
id: goat-v3v4-results-review-2026-12-01
title: G.O.A.T. v3 vs v4 results review — 1 Dec
enabled: true
owner: goal:daily-oracle-report-pipeline
mode: task
schedule:
  kind: runonce
  timezone: Africa/Lagos
  at: 2026-12-02T06:30:00
delivery:
  - chat_id: 333a271d-42c3-4857-966f-3b789842441b
metadata:
  tags: [cron:exact-time]
  originating_chat_context_json: '{"chat_id":"333a271d-42c3-4857-966f-3b789842441b","origin_provider":"main","chat_kind":"direct","event_kind":"message","require_mention":false,"device_id":"604e8f1e-86fe-4df6-98b4-72d5e6b544d6"}'
  presentation_locale: en-US
---
Review the results of the 1 Dec 2026 boards and deliver a final recommendation to Peter in this chat. All 1 Dec fixtures have ended by now (last kickoffs 23:00 WAT on 1 Dec).

Work to do, in order:
1. Fetch the final results (full-time scores) for all 179 fixtures of 1 Dec 2026 from the run folder ~/workspace/daily-runs/2026-12-01/ and, where a result is missing, from FotMob or ESPN. Record every result in results.json in the run folder if it is not already there (do not overwrite an existing results.json — read it first and only fill gaps).
2. Score FOUR sets of picks at their quoted/booked odds (level stakes, 1 unit each; a push/refund counts as a push, not a win or loss):
   a. The v3 board: every SELECTION in verdicts_v3.json (62 selections) — use booking_v3.json for the booked odds where they differ from analysis odds.
   b. The v4 board: every SELECTION in verdicts_v4.json (corrected gate: raw probability, 3-point margin, band discounts only for displayed confidence and slip ranking) — use slips_v4.json leg lists and analysis odds (v4 codes were never booked, by design).
   c. The fallback "hit" picks in no_bet_fallback_picks.json (one low-variance, high-conviction pick per v4 no-bet fixture, chosen even though it had no value edge).
   d. The v5 Top 40 low-variance slip (booking_v5.json, code NU4BPM, 38 legs booked of 40 requested) — score each leg at its booked odds, plus the slip as a whole (won only if all 38 legs land).
   For each set compute: wins / losses / pushes, hit rate, ROI at quoted odds, and the same split by odds band (short <1.50, 1.50–2.00, 2.00–3.00, 3.00+). Also score the 8 raw-gate restorations and the 2 +3-margin additions separately (which of them won), and the 77 picks that flipped from selection in v2 to no-bet in v3 (how many would have won — this arbitrates whether the strict gate was right).
3. Write the full scoring tables to ~/workspace/daily-runs/2026-12-01/results_v3v4_review.json (per-pick outcomes for all four sets plus the aggregates above).
3b. Run the significance gate over the scored rows (ORACLE import item 4, built 1 Dec 2026): `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/significance_gate.py --results ~/workspace/daily-runs/2026-12-01/results_v3v4_review.json --out ~/workspace/daily-runs/2026-12-01/gate_2026-12-02.json` (add `--candidate-results <file>` only if a concrete candidate config is being tested; otherwise omit it). The gate is advisory-only and NEVER auto-applies a weight change. At the expected population (~263 scored rows) it will FAIL measurement-only (n < minN 300) and exit 1 — that exit is EXPECTED at this review, not a process error; record the gate's verdict verbatim in results_v3v4_review.json and in the recommendation. Per plan rule 26 (updated 1 Dec): this review is measurement/baseline only; NO weight moves happen at it, whatever the candidate. The first weight-move-capable review is the first whose scored population is ≥300 rows (3 Dec at the earliest, whole-board population only).
4. Deliver the final recommendation to Peter in this chat: which gate rule to implement going forward — the v3 rule (band discount applied at the gate, 5-point margin), the v4 rule (raw gate, 3-point margin, discount only for displayed confidence and slip ranking), or another variant the evidence supports — with the numbers behind it (hit rates, ROI, the restorations' record, the fallback picks' hit rate, and the v5 slip's leg hit rate). Be honest about sample size: this is one day, ~60–70 picks per board, so state the uncertainty plainly and say what would change the recommendation (e.g. what the next days' scoring should confirm). Do not re-book anything and do not deliver another board — scoring and the recommendation only.
