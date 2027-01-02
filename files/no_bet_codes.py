#!/usr/bin/env python3
"""Single source of truth for NO_BET reason codes (F-332).

Every gate that turns a fixture into a NO_BET writes one of these
codes into ``no_bet_reason_code``: acquisition/story (kicked_off,
buffer, no_markets, srl, data_void), Phase 3 edge gate
(no_positive_edge), D-42 exclusion (d42_non_senior, d42_no_story),
Batch A board gate buckets/labels (no_data, no_value,
story_value_conflict, nonsenior_thin, longshot_watch,
edge_quarantine) and the F-326 coherence gate (coherence_gate).

F-332 root cause: board_gate emitted ``coherence_gate`` from
11 Dec 2026, but neither validate_board.NO_BET_CODES nor
merge_main.PERMITTED_NB_CODES listed it, so every coherence-blocked
NO_BET failed validator R21 / merge validation permanently. The
enum lived in two hand-copied literals and drifted from the
emitters. It now lives here only; consumers import it, and
tests/test_no_bet_codes_enum.py statically scans every emitter in
files/*.py and fails if a literal code is missing from this set
(or if a consumer enum / scorecard reason map drifts from it).
"""

NO_BET_CODES = frozenset({
    # Acquisition / story selector.
    "kicked_off", "buffer", "no_markets", "srl", "data_void",
    # Phantom placeholder identity (2 Jan 2027): never a real
    # Sportradar fixture, refused unconditionally downstream.
    "phantom_11111111",
    # Phase 3 edge gate: no story-aligned market with positive
    # calibrated edge.
    "no_positive_edge",
    # D-42 non-senior / no-story exclusion.
    "d42_non_senior", "d42_no_story",
    # Batch A board gate buckets + labels.
    "no_data", "no_value", "story_value_conflict",
    "nonsenior_thin", "longshot_watch", "edge_quarantine",
    # F-326 coherence gate: uplift-only / negative-EV /
    # evidence-contradicted / odds-implied-only picks never ship.
    "coherence_gate",
    # Batch C data-honesty gate (F-330): divergent/thin data score,
    # and mandatory fresh odds_check on the shipped market.
    "data_honesty_gate", "odds_check_gate",
    # Hard AI Mode enrichment gate (29 Dec 2026): the verifier
    # pick entry returns this code when no ready gate proof
    # exists, so no selector analysis runs at all.
    "hard_gate_withheld",
})
