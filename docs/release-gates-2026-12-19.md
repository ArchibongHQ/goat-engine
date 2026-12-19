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

Outlier bounds, surface tolerances and Slip Score weights
in the config are provisional coordinator defaults and a
provisional design choice. They are not Peter approved
values. The config lists them under provisional, the
changelog says so, and Slip Score carries version
slip_score_v1.0. The config hash covers the weights and
tie breaks, so a silent change changes the hash.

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
- `release_gate(board)` runs five checks: reconciliation,
  cutoff, freshness, audit completeness, and zero
  threshold-violating slip legs. On failure it returns a
  WITHHELD page naming each failing check and its failures.
- `calibration_metrics(picks)` and
  `write_metrics_artifact(picks, path)` persist raw and
  interim probability on every graded pick and publish
  rolling Brier, log-loss, reliability by band and market,
  and CLV, with sample sizes and scored days. The basis
  line says interim confidence, not yet fitted calibration.

## Integration points for the coordinator

1. Board build: print `release_gates.board_config_line()`
   in the board header, beside build and delivery times.
2. Merge or checklist step: call
   `release_gates.release_gate(board)` with cards, slips
   and booking time. On failure, send the returned
   withheld page and do not send the board.
3. Slip builders: call `slip_leg_violations(category, leg,
   verdict=card)` before a leg enters any slip, Lottery
   included. An empty list means the leg may sit there.
4. Scoring: store `graded_pick_record(pick)` per graded
   pick, then write the metrics artifact with
   `write_metrics_artifact` where the board reads it.
5. Checker replay: load the config with
   `load_config_strict(path)` and pass it to
   `structured_artefact(board, cfg, picks)`. There is no
   fallback to the default config in a real replay. The
   artefact carries config version and hash, audit status
   and age per card, diagnostics, metrics, the five
   release gates and a withheld boolean.
6. Run folder sync already covers the module and config
   through `files/gate_modules_manifest.json`.

Existing gates stay in place. This module sits above them
as the release check and does not replace board_gate,
coherence_gate, leg_parity or the calibration diagnostics.
