# Release gates and calibration metrics, 19 Dec 2026

One versioned config now holds the approved gate values:
`files/gate_config.json`, read by `files/release_gates.py`.
The values are the standing ones. Bookable only when kickoff
is more than 10 minutes after booking. Slip legs with odds
over 4 hours old need a reprice. Clean slips admit
lower-bound EV to minus 21.8 percent, and below that a leg
is Lottery only. Bind drift over 25 percent blocks. A
coherence gap over 25 points blocks. A slip holds at most
50 legs. Under and GG-No never ship. Every config change
needs a version bump and a changelog entry in the same file.
The board prints `board_config_line()` so a reader can see
which config judged the board, by version and hash.

Bind drift of exactly 25.0 percent passes and is flagged.
Above that the leg drops, unless the drift is favourable
and the category band still passes at the bound price. The
50 leg maximum is global. Category caps are separate keys.
A swap is governed by probability gain over 2 points, and
the other gain keys name their own metric. UNVERIFIABLE is
audit-ineligible for every slip.

Peter approved FINAL-GOAT-V2-PLAN D1A to D34A with D13B on
19 Dec 2026 at 21:13 WAT. Gate config 1.4.0 folds the
gate values from that approval, with source and date in
the config changelog. Provisional labels came off only
where a decision confirms the value:

- D5: favourable bind drift over 25 percent is kept and
  flagged when the category band still passes at the bound
  price, with no backfill leg.
- D6: outlier bounds confirmed. Headline EV over 100
  percent, raw edge over 25 points, re-derivation mismatch
  over 5 points, and impossible probability values
  quarantine to diagnostics.
- D7: surface tolerances confirmed. Probability 0.1
  point, EV 0.2 point, joint hit probability 0.1 point or
  1 percent relative, whichever is larger, and odds exact
  to the printed 2 decimal places.
- D8: the checker is a release gate. It reads the D7
  values from this config, never hardcoded in checker code.
- D9: Slip Score slip_score_v1.0 weights 40, 25, 15, 10,
  10, with its mappings and tie breaks, are confirmed and
  frozen. Any later change bumps the Slip Score version
  and starts a new scored segment.
- D1: the Slip Score provisional label stays everywhere
  the score is shown or explained, board copy, slip
  metrics and docs, with the explanation that the weights
  are confirmed but the trial record does not yet prove
  the ranking. In the config, `slip_score.provisional`
  true carries that display label only. It no longer
  means the weights are unapproved, so `slip_score` is not
  in the top level provisional list.
- D11: no second fence dropping a leg on a 25 EV points
  fall is adopted, and no such key exists in the config.
  The 25 percent odds drift fence is the only bind fence.
- D12: `combined_odds_cap_p3_p6` is 1000. P3, P4, P5 and
  P6 carry that combined odds cap. Slice C slip builders
  own it: drop lowest ranked legs until the combined odds
  fit, and never ship one of those families over the cap.
- D13B: a family full on fewer than 8 of its first 14
  scored days gets no standing extension. Extension to 28
  scored days is case by case, only with Peter approval
  for that family at the time. No extension key exists,
  so no builder can extend a trial on its own.

Still provisional, because no D decision confirms them:
`probability_consistency_tolerance_points` and the checker
defaults `checker.audit_fresh_hours`,
`checker.legacy_strings`, `checker.doctrine_sentence`,
`checker.slip_criteria` and `checker.one_in_n_rel_tol`.
They stay listed under provisional, and the board config
line keeps its provisional marker while they remain. The
other D decisions have no gate config key in this slice
and are owned by their named slices. No dead key was
added for them. The config hash covers version,
thresholds, the provisional list, Slip Score and the
checker section, so this fold changes the hash printed on
the board. A board judged under 1.3.0 and a board judged
under 1.4.0 must not be read as judged by the same config.

## What the module does

- `reconcile_leg(card, other)` checks exact leg identity,
  market name plus specifier plus outcome, and matching odds
  and probability across card, verifier and slip. A mismatch
  withholds the card.
- `audit_disposition(card)` returns ok, watchlist or
  hard_block. A stale audit and NOT_SUPPORTED hard-block
  everywhere, Lottery included. UNVERIFIABLE and a missing
  audit are watchlist only and never enter a slip. A fresh
  audit on the exact final leg is mandatory for slip legs.
- `quarantine_check(card)` sends implausible edge, EV or
  probability claims to diagnostics. There is no odds
  ceiling. A consistent long price passes. A quarantined
  pick publishes only with a fresh audit and a manual
  review flag, and never enters a slip before that.
- `release_gate(board)` runs six checks: board content,
  reconciliation,
  cutoff, freshness, audit completeness, and zero
  threshold-violating slip legs. On failure it returns a
  WITHHELD page naming each failing check and its failures.
- `calibration_metrics(picks)` and
  `write_metrics_artifact(picks, path)` persist raw and
  interim probability on every graded pick and publish
  rolling Brier, log-loss, reliability by band and market,
  and CLV, with sample sizes and scored days. The basis
  line says interim confidence, not yet fitted calibration.

## Wiring contract, owner slices and failure behaviour

Nothing here is live until the named caller lands. Merging
this module alone does not make the gates live.

1. Slice B, board header: print
   `release_gates.board_config_line(cfg)` in the board
   header, beside build and delivery times. The line carries
   version, hash and a provisional marker while provisional
   values remain. Failure: a missing or mistyped config key
   raises naming the key, and the board must not ship.
2. Slice B, release step: call
   `release_gates.release_gate(board, cfg)` with cards,
   slips and booking time before delivery. Failure: send
   the returned WITHHELD page naming each failing check,
   including an empty board, and do not send the board.
   A quarantined card fails unless diagnostics only. An
   UNVERIFIABLE card passes only labelled Watchlist and
   never enters a slip. Missing odds age fails freshness.
3. Slice C, slip builders: call
   `slip_leg_violations(category, leg, verdict=card, cfg=cfg)`
   before a leg enters any slip, Lottery included. An empty
   list means the leg may sit there. Failure: the leg is
   excluded with the named reasons, never padded around.
   This enforces audit ineligible verdicts, stale audit,
   the Lottery floor, confidence minimum and odds band, and
   never Under or GG-No, all read from config.
4. Slice D scoring follow-up: store
   `graded_pick_record(pick)` per graded pick, then write
   the metrics artifact with
   `write_metrics_artifact(picks, path, cfg=cfg)` where the
   board reads it. The artifact carries config version and
   hash. Failure: a bad config raises naming the key and no
   artifact is written from a guessed config.
5. Slice AN, checker replay: load the config with
   `load_config_strict(path)` and pass it to
   `structured_artefact(board, cfg, picks)`. There is no
   fallback to the default config in a real replay. A
   missing or mistyped key, checker keys included, is a
   hard stop naming the key, so replay reports NOT RUN.
   Slice AN must include the checker section in its
   canonical hash and accept checker provisional names, to
   match `config_hash` here, or Q18 fails on hash mismatch.
6. Run folder sync already covers the module and config
   through `files/gate_modules_manifest.json`.

No bet reason codes are the exact Q7 seven in
`checker.approved_reason_codes`: kicked_off, no_odds,
gate_blocked, audit_blocked, thin_data, market_unmodeled
and pivot_failed. Slice B must emit exactly these codes,
and no other code, for a No bet. It must pick the code
from the actual state of that fixture, for example
kicked_off only when the fixture has kicked off, and
audit_blocked only when the audit is what blocks it.
A free text reason can sit beside the code. It cannot
replace the code.

## Config key owners

No key is silently unread. Each key is enforced here or
owned by a named slice, and the hash covers all of them.

- Enforced in this module: audit ineligible verdicts, stale
  audit, bookable buffer, category and global leg caps,
  clean floor, coherence gap, Lottery band keys, never
  Under, never GG-No, odds age reprice, quarantine bounds,
  probability consistency tolerance, bind drift.
- Slice A, one-engine swap: swap_probability_gain_points
  governs, swap_pmm_gain_fraction and
  swap_score_gain_points name their own metrics. Failure
  there: no swap below the governing gain.
- Slice AN, checker surface: surface probability, EV and
  joint tolerances and surface odds decimal places, plus
  the checker section. Those tolerances are Peter approved
  under D7, and D8 makes the checker a release gate on
  them, read from config and never hardcoded. Failure
  there: Q3 or Q18 fails, or NOT RUN naming the missing
  key. The Q7 reason codes in
  checker.approved_reason_codes are approved and are not
  listed under provisional. The other checker values
  listed provisional are coordinator defaults no D
  decision confirms. allow_stale_date_copy false restates
  Q14.
- Slice C, Slip Score ranking and the D12 cap: the
  slip_score weights, tie breaks and spans, version
  slip_score_v1.0, confirmed under D9, plus
  combined_odds_cap_p3_p6 at 1000 for P3 to P6. Failure
  there: ranking must not fall back to invented weights
  when the config is missing or mistyped, no P3 to P6
  slip ships over the cap, and every surface showing Slip
  Score carries the D1 provisional label with its
  explanation.

Times must carry an offset. A naive datetime is rejected,
never read as UTC. A date-only value reads as that UTC
date, for metrics. Category lottery gets the Lottery
40 leg cap, same as lottery_ticket.

Existing gates stay in place. This module sits above them
as the release check and does not replace board_gate,
coherence_gate, leg_parity or the calibration diagnostics.
