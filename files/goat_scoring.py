#!/usr/bin/env python3
"""goat_scoring.py — v4 scoring: ONE shared definition of the value gate,
margin removal, and the combined-score Edge component (GOAT Neural Engine).

Approved by Peter 2 Dec 2026 ~07:39 WAT (v4 adopted outright; the 06:30
review had recommended it provisionally). This module is the single home
for the three quantities the adjudication of the 2 Dec board found defined
two or three different ways across the batch scripts:

  * defect 2 — implied_prob is not margin-removed on the main run
    (batch 1's 25 main-run verdicts use raw 1/odds; batch 6's
    overlap families — DNB/DC/Goal Bounds — also use raw 1/odds);
  * defect 3 — value_edge is defined two ways (confidence - implied on
    some fixtures, raw - implied on others, EV edge on refund markets);
  * defect 4 — the combined-score Edge component uses the raw edge while
    the calibrated confidence says negative value, so the score and the
    calibration disagree by construction.

v4 (exact definitions, do not reinterpret):

  * GATE (raw, with ONE deliberate exception). raw_edge = raw_prob -
    margin-removed implied probability, in points. A pick passes the
    value gate iff raw_edge >= +3. Band discounts apply ONLY to
    displayed confidence and slip ranking, NEVER to the gate — EXCEPT
    at the three rule-18 AH pivot gates (analyse_batch4.py,
    build_batch5.py, analyze_batch6.py), which pass the CALIBRATED
    value edge at the same +3 bar, because the calibration had already
    discounted the raw value away (FIX review F2, 5 Dec 2026; see
    value_gate_passes()). The gate predicate value_gate_passes()
    takes an edge in points and has no confidence parameter, so a
    gate use of band-discounted confidence is impossible by
    construction everywhere except those three named sites, where
    the calibrated edge is passed deliberately. For refund-bearing
    markets (DNB, DC, AH push lines, whole-number totals) the raw
    edge is the rule-25 EV edge: P(win) x (book odds - fair odds),
    in points.
  * SCORE (calibrated). The combined-score Edge component (40%, rule 22,
    FIX 5 Dec 2026 D-c/C1) uses the CALIBRATED edge: band-discounted
    confidence minus the margin-removed implied probability, mapped
    SIGNED from [-20, +20] to [0, 100] (0 edge = 50) — never
    double-discounted. Negative value now loses points instead of
    scoring 0. The confidence passed in already carries the band gap
    (and the corner -4, and any thin/weather extra);
    calibrated_edge() subtracts nothing further. For refund-bearing
    markets the calibrated edge is the EV edge recomputed with the
    band-discounted win probability (calibrated_ev_edge()); the
    not-lose edge is never used (rule 25 forbids it — it overstates
    value by ignoring the refund).
  * ONE FUNCTION EACH. raw_edge(), calibrated_edge(),
    margin_removed_implied() are defined here and nowhere else in the
    code this module ships with: the batch scripts' local ti() /
    band_gap() / score() copies, the verifier's edge rebuilds, and the
    D4 delta method all delegate here. A second definition of any of
    the three is a bug — grep for "def raw_edge" / "def ti(" /
    "1.0 / o" in the engine and it must come back to this file.

Calibration bands: the plan SS15 interim map (approved 1 Dec 2026),
same bands and discounts as model_core.PLAN_BANDS. The 80%+ band has
no row in the interim map; the batch scripts' convention (use the
highest defined discount, 12) is kept here and flagged. model_core
keeps PLAN_BANDS for its calibration diagnostics; this module is the
scoring-side home — the two tables must agree, and the test
test_band_table_matches_model_core pins that.

Units: probabilities as fractions (0..1) go in and out of the
margin-removal functions; edges, confidences and discounts are in
POINTS (percent, 0..100) everywhere else. Every function states its
units in its docstring. A caller that passes a fraction where points
are expected gets a visibly wrong answer, not a silent one — the
tests pin the units at the boundaries.

Stdlib only. No I/O, no booking, no staking, no Under-direction
anything. Pure functions, safe to import from any engine stage.
"""

import os

# Plan SS15 interim calibration map: (low, high, label, discount_pts).
# Bands are implied-probability bands; discounts are the points by
# which stated confidence is discounted before slip ranking. The 80%+
# band is an extension beyond the interim map (no discount defined
# there yet) — the scoring convention, inherited from the 1/2 Dec
# batch scripts, is to use the highest defined discount (12).
PLAN_BANDS = [
    (0.00, 0.10, "0-10%", 33),
    (0.10, 0.20, "10-20%", 23),
    (0.20, 0.30, "20-30%", 18),
    (0.30, 0.40, "30-40%", 15),
    (0.40, 0.50, "40-50%", 11),
    (0.50, 0.60, "50-60%", 11),
    (0.60, 0.70, "60-70%", 9),
    (0.70, 0.80, "70-80%", 12),
    (0.80, 1.0001, "80%+", 12),  # extension: no row above 80% in the
    # interim map; highest defined discount (12) applied and flagged.
]

# F7-interim backtest-fitted calibration map (8 Dec 2026): same shape
# as PLAN_BANDS — (low, high, label, discount_pts) — fitted on the
# walk-forward re-run of the book-derived engine over the football-data
# corpus (38,642 matches, seasons 2122-2627; see
# week3/f7-interim/LANDING-RECORD-F7-INTERIM.md). The fitted discounts
# are ~identity because the blended engine is already near-calibrated
# (mean stated 49.86 vs hit rate 50.84); the interim map over-discounts
# by ~10 points. The 0-30% rows carry the POOLED fitted discount
# (-1.0): no 1X2 argmax pick in the corpus has implied < 30%, so there
# is no band-specific evidence below 30% — those rows are the pooled
# estimate, not fitted values.
F7_INTERIM_BANDS = [
    (0.00, 0.10, "0-10%", -1.0),
    (0.10, 0.20, "10-20%", -1.0),
    (0.20, 0.30, "20-30%", -1.0),
    (0.30, 0.40, "30-40%", 0.7),
    (0.40, 0.50, "40-50%", -0.3),
    (0.50, 0.60, "50-60%", -2.0),
    (0.60, 0.70, "60-70%", -3.0),
    (0.70, 0.80, "70-80%", -3.8),
    (0.80, 1.0001, "80%+", -3.8),
]

# F7-interim activation flag. False (default) = the interim band map
# (PLAN_BANDS) stays live. Set True ONLY by a deliberate edit under
# Phase B/C review + Peter's approval of the fitted map — never by the
# Loop, never by environment. When True, band_gap() returns the fitted
# discount for the band; every caller (batch drivers, tier1_ratings,
# verifier swap) moves together through this one seam.
# FLIPPED ON 9 Dec 2026 (PR #77 merged, Phase B review GO, Peter's approval):
# the fitted map is live. REVERT RULE: if after >=7 scored days (~1,000 picks)
# the cumulative fitted-vs-band log-loss improvement is <= 0 or its 95% CI
# includes zero in the wrong direction, one-line revert to False.
F7_INTERIM_ENABLED = True

def phase1_new_families_enabled():
    """True when the Phase 1 new-family candidates may be built."""
    return os.environ.get("GOAT_PHASE1_NEW_FAMILIES", "").strip().lower() in ("1", "true", "yes")



# D-27 (10 Dec 2026) flag. False (default) = the old engine ships: no
# D-27 candidate is ever built, so the board is byte-identical to today.
# Set True ONLY via the GOAT_D27_NEW_MARKETS env var (1/true/yes),
# flipped after this change's proof bar passes and Peter approves the
# flip. The flag gates the NEW candidate builders only (half-scoped
# 1X2 / Double Chance / team totals, Clean Sheet / Win to Nil in
# batches 1-6 + early); the register, the family map, the
# evaluated-family records and the story map are the catalogue and
# are not flag-gated — they only record.
def d27_new_markets_enabled():
    """True when the D-27 new-market candidates may be built."""
    return os.environ.get("GOAT_D27_NEW_MARKETS", "").strip().lower() in ("1", "true", "yes")

# Phase 2 (story-first rebuild, 10 Dec 2026) flag. False (default) =
# today's behaviour exactly: the story's market wins only within the
# 5-point near-tie bar, corner picks take a further -4 on confidence,
# and a corners pick vs a non-corners story market abstains instead
# of disagreeing. Set True ONLY via the GOAT_PHASE2_STORY_FIRST env
# var (1/true/yes), flipped after this phase's proof bar passes and
# Peter approves the flip. Flag ON: the cap is gone (the story pick
# wins outright), the corner -4 is not applied, and the corners
# abstention is gone (a corners pick vs a non-corners story market
# is a genuine disagreement). Same flag name and default in every
# Phase 2 piece.
def phase2_story_first():
    """True when the Phase 2 story-first rules are live."""
    return os.environ.get("GOAT_PHASE2_STORY_FIRST", "").strip().lower() in ("1", "true", "yes")

# Phase 3 (story-first rebuild, 10 Dec 2026) flag. False (default) =
# today's behaviour exactly: picks ship with no edge gate at all — a
# pick with negative calibrated edge can ship. Set True ONLY via the
# GOAT_PHASE3_EDGE_GATE env var (1/true/yes), flipped after this
# phase's proof bar passes and Peter approves the flip. Flag ON: the
# pick pool is gated FIRST at calibrated edge > 0 across all acquired
# markets, then the story picks from the survivors, falling through
# to the next story-aligned market (then the next story) when the
# first market fails; a fixture is No bet only when no story-aligned
# market passes. Same flag name and default in every Phase 3 piece.
def phase3_edge_gate():
    """True when the Phase 3 edge gate + fall-through rules are live."""
    return os.environ.get("GOAT_PHASE3_EDGE_GATE", "").strip().lower() in ("1", "true", "yes")

# Phase 7 (story-first rebuild, 10 Dec 2026) flag. False (default) =
# today's behaviour exactly: the accuracy-first objective, the 50%
# raw-probability floor on every pick, and the combined score with
# LowVar at 0.15 deciding the pick fallbacks, the pivot targets and
# the slip order. Set True ONLY via the GOAT_PHASE7_OBJECTIVE env
# var (1/true/yes), flipped after this phase's proof bar passes and
# Peter approves the flip. Flag ON: the objective is the story-first
# one (the story is the pick — the market whose line best matches
# the story's central estimate, among allowed markets with positive
# calibrated edge; measured first by hit rate against claimed
# confidence, second by closing-line value, third by return); the
# 50% floor is gone (the Phase 3 edge gate replaces it); LowVar
# weighs 0.00, so the combined score is reporting-only — a number on
# the verdict and the board that decides nothing. Same flag name
# and default in every Phase 7 piece.
def phase7_objective():
    """True when the Phase 7 story-first objective rules are live."""
    return os.environ.get("GOAT_PHASE7_OBJECTIVE", "").strip().lower() in ("1", "true", "yes")

# Rule-22 combined-score weights (D-c/C1, 5 Dec 2026, as amended by
# Phase 7, 10 Dec 2026). The single home for the weights: every
# recomputation (validate_board.py R22, goat_verifier.py post-swap,
# acceptance.py rebaseline) reads them through combined_weights(),
# never a local copy — the F-212 desync (validator 30/30 vs engine
# 40/20) must not recur. Flag OFF: LowVar 0.15, exactly as today.
# Flag ON: LowVar 0.00 — the LowVar number is still recorded (useful
# information) but no longer moves the score.
COMBINED_WEIGHTS_OFF = (0.40, 0.20, 0.15, 0.15, 0.10)
COMBINED_WEIGHTS_ON = (0.40, 0.20, 0.15, 0.00, 0.10)


def combined_weights():
    """(Edge, Confidence, Data, LowVar, News) weights for the
    combined score under the live flag. Phase 7 ON: LowVar 0.00."""
    return COMBINED_WEIGHTS_ON if phase7_objective() else COMBINED_WEIGHTS_OFF


PHASE3_EDGE_GATE_THRESHOLD = 0.0  # Q2 (decided 10 Dec 2026): the gate
# is calibrated edge strictly above zero. Measure over the first
# scored days and tighten if the data requires.


def edge_gate_passes(edge_pts):
    """True when a calibrated edge clears the Phase 3 gate (> 0.0).

    Pure function — no flag read inside: callers check
    phase3_edge_gate() first and only call this when the flag is ON,
    so the threshold is testable in isolation. NOTE (plan §5
    correction): no pick-level edge gate existed before Phase 3 —
    the +3 value_gate_passes() calls in the batch drivers are rule-18
    AH pivot qualifiers, not pick gates, and they are untouched."""
    return float(edge_pts) > PHASE3_EDGE_GATE_THRESHOLD


# Phase 4 (story-first rebuild, 10 Dec 2026) flag. False (default) =
# today's behaviour exactly: decide_pick's decision carries no
# pattern_score key at all. Set True ONLY via the
# GOAT_PHASE4_PRICE_BLIND_RANKING env var (1/true/yes), flipped
# after this phase's proof bar passes and Peter approves the flip.
# Flag ON: decide_pick records pattern_score (the price-blind
# pattern strength of the winning leg, or None when no leg / no
# story inputs exist to form one honestly) on its returned
# decision, as evidence for the board to print. The score never
# changes the pick, the slip order, or eligibility — it decides
# nothing. Same flag name and default in every Phase 4 piece.
def phase4_price_blind_ranking():
    """True when the Phase 4 price-blind pattern score is recorded."""
    return os.environ.get("GOAT_PHASE4_PRICE_BLIND_RANKING", "").strip().lower() in ("1", "true", "yes")


# ── Phase 4 price-blind pattern score (10 Dec 2026, plan §6) ──
# The HFPTS shape, copied (not invented): a line is judged against
# the other lines for the same fixture, not against a fixed number.
# ORACLE tools/hfpts_story_market.py::normalise_strengths turns each
# leg's story strength into its percentile among its peers
# ((below + 0.5 * ties) / n; a story with too few peers keeps the
# mid-scale 0.5), and tools/hfpts_story_board.py ranks by data
# conviction (data tier first, then story-strength percentile, then
# model chance) — no price term anywhere in the rank. The weights
# below follow that priority order (tier > strength > chance, with
# consistency the smallest term); the number is evidence, not a slip
# rank key — the adopted ordering key (D-23: calibrated edge for
# top-N slips, story conviction for odds-target slips) ranks the
# slips, and the pattern score never becomes it.
PATTERN_TIER_WEIGHT = 0.40
PATTERN_STRENGTH_WEIGHT = 0.30
PATTERN_CHANCE_WEIGHT = 0.20
PATTERN_CONSISTENCY_WEIGHT = 0.10


def _peer_percentile(value, peers):
    """Share of peer values strictly below ``value``, ties counted
    half: (below + 0.5 * ties) / n, in [0, 1]. The HFPTS
    normalise_strengths shape. A lone leg scores 0.5 — too few
    peers to rank against, the same mid-scale HFPTS assigns."""
    vals = [float(v) for v in peers]
    if not vals:
        return 0.5
    below = sum(1 for v in vals if v < value)
    ties = sum(1 for v in vals if v == value)
    return (below + 0.5 * ties) / len(vals)


def _clamp01(value):
    return min(1.0, max(0.0, float(value)))


def pattern_score(data_tier, story_strength, stats_chance,
                  consistency=None, peers=None):
    """Price-blind pattern score for one leg/line, in [0, 1].

    pattern_score = 0.40 * (data_tier / 100)
                  + 0.30 * strength_pct
                  + 0.20 * stats_chance
                  + 0.10 * consistency

    data_tier is the 0-100 data score; story_strength the story's
    strength (0..1, story_selector.story_scores); stats_chance the
    model chance of the leg (0..1); consistency the story's
    consistency (0..1, default 0.5 when unknown — the same default
    story_selector._strength_consistency uses). strength_pct is the
    line-relative term: when ``peers`` (the story strengths of the
    other lines for the same fixture, including this leg's own) is
    given, it is this leg's percentile among them; without peers
    the raw story_strength stands (nothing to rank against).
    There is NO odds term, NO edge term, NO price term anywhere in
    its inputs — two legs with the same pattern strength but
    different odds score identically. Pure function, deterministic,
    stdlib-only, no API calls. Non-numeric inputs raise (the caller
    that must never crash — pattern_score_for_pick — fails closed
    to None instead)."""
    tier = _clamp01(float(data_tier) / 100.0)
    strength = _clamp01(story_strength)
    chance = _clamp01(stats_chance)
    consist = 0.5 if consistency is None else _clamp01(consistency)
    if peers is None:
        strength_pct = strength
    else:
        strength_pct = _peer_percentile(strength, peers)
    return round(PATTERN_TIER_WEIGHT * tier
                 + PATTERN_STRENGTH_WEIGHT * strength_pct
                 + PATTERN_CHANCE_WEIGHT * chance
                 + PATTERN_CONSISTENCY_WEIGHT * consist, 4)


def _pattern_inputs_for_pick(pick, story_verdict):
    """(data_tier, story_strength, stats_chance, consistency, story)
    for a decide_pick candidate, or None when they cannot be formed
    honestly — never a zero-filled guess.

    stats_chance is the pick's raw_prob / 100. data_tier is the
    verdict's data_100, falling back to
    selection.score.data_100 (the same fallback
    slip_builder._story_conviction_of_leg uses). story_strength and
    consistency come from the verdict's story_scores entry for the
    story whose market the pick matches (first entry of
    _story_markets_in_order, arbitration order); when the pick
    matches no listed story market, the verdict's top story is
    used. story_scores must be a dict — a list-shaped (no-data)
    verdict cannot form a score."""
    if not isinstance(pick, dict) or not isinstance(story_verdict, dict):
        return None
    try:
        stats_chance = float(pick["raw_prob"]) / 100.0
    except (KeyError, TypeError, ValueError):
        return None
    data_tier = story_verdict.get("data_100")
    if data_tier is None:
        sel = story_verdict.get("selection") or {}
        score = sel.get("score") if isinstance(sel, dict) else None
        data_tier = (score.get("data_100")
                     if isinstance(score, dict) else None)
    story = None
    for entry in _story_markets_in_order(story_verdict):
        if _candidate_matches_market(
                pick, entry["market"], entry["outcome"]):
            story = entry.get("story")
            break
    if story is None:
        story = story_verdict.get("story")
    scores = story_verdict.get("story_scores")
    if not isinstance(scores, dict) or not isinstance(story, str):
        return None
    entry = scores.get(story)
    if not isinstance(entry, dict):
        return None
    try:
        data_tier = float(data_tier)
        strength = float(entry["strength"])
        consistency = entry.get("consistency")
        if consistency is not None:
            consistency = float(consistency)
    except (TypeError, ValueError):
        return None
    return (data_tier, strength, stats_chance, consistency, story)


def _peer_story_strengths(pick_story, cands, story_verdict):
    """Distinct story strengths of the fixture's candidate lines —
    one per story represented among ``cands`` (lines of one story
    share that story's strength: one pattern, two lines, counted
    once), including the pick's own story. Returns None when no
    candidate resolves to a story strength (nothing to rank
    against)."""
    scores = (story_verdict or {}).get("story_scores")
    if not isinstance(scores, dict):
        return None
    entries = _story_markets_in_order(story_verdict)
    strengths = {}
    for cand in (cands or []):
        if not isinstance(cand, dict):
            continue
        for entry in entries:
            if _candidate_matches_market(
                    cand, entry["market"], entry["outcome"]):
                story = entry.get("story") or story_verdict.get("story")
                rec = scores.get(story) if isinstance(story, str) else None
                if isinstance(rec, dict):
                    try:
                        strengths[story] = float(rec["strength"])
                    except (TypeError, ValueError):
                        pass
                break
    if pick_story is not None and pick_story not in strengths:
        rec = scores.get(pick_story)
        if isinstance(rec, dict):
            try:
                strengths[pick_story] = float(rec["strength"])
            except (TypeError, ValueError):
                pass
    if not strengths:
        return None
    return list(strengths.values())


def pattern_score_for_pick(pick, story_verdict, cands=None):
    """Price-blind pattern score for a decide_pick pick, or None
    when it cannot be formed honestly (no pick, no story verdict,
    no data tier, no story strength for the pick's story). The
    line-relative peer set is the distinct story strengths of the
    fixture's candidate lines (see _peer_story_strengths). Never
    raises on missing inputs and never reads odds or edge."""
    inputs = _pattern_inputs_for_pick(pick, story_verdict)
    if inputs is None:
        return None
    data_tier, strength, stats_chance, consistency, story = inputs
    peers = _peer_story_strengths(story, cands, story_verdict)
    return pattern_score(data_tier, strength, stats_chance,
                         consistency, peers=peers)


def is_or_under_market(market, outcome=None):
    """True when a market is an "Or Under" combo (F-250 rule, carried
    into the story-first path by Phase 8, F-301).

    The rule, exactly as the old path states it in
    validate_board.is_under, goat_verifier_rederive.is_under_direction,
    merge_main.is_under_direction and goat_merge._is_under_candidate:
    any market whose name contains "Or Under" counts as
    Under-direction, whatever the family or outcome — the combo wins
    on the Under leg alone ("Home Team Or Under X.5" / Yes wins on a
    1-1 draw), so the "Yes" outcome and the result_and_totals family
    must not hide it. The outcome is accepted (and ignored) so the
    signature matches the verifier's (family, market, outcome) form.
    This is the ONE spelling of the rule in this module: the gate,
    the pick and the fallback below all call it, so the three places
    cannot drift apart."""
    return "Or Under" in (market or "")


def _cand_market(cand):
    """The market name of a decide_pick candidate, from its own
    "market" field or its driver ref's market_name (whichever the
    caller built)."""
    m = cand.get("market") or ""
    if m:
        return m
    ref = cand.get("ref") or {}
    return ref.get("market_name") or ref.get("market") or ""


VALUE_GATE_THRESHOLD = 3.0  # +3 bar for the value gate (v4); the three
# AH pivot gates pass a calibrated edge at this same bar — see
# value_gate_passes() for the deliberate exception.
PIVOT_FALLBACK_VALUE_FLOOR = -5.0  # rule-18 pivot fallback landing must
# clear this CALIBRATED value edge (FIX G1a, 5 Dec 2026): the D-a slip
# value floor, already approved — a fallback landing below it is refused
# and the decide_pick pick stands. Same -5.0 the slips use
# (slips_config global.eligibility.value_floor).
EDGE_CLIP = 20.0            # Edge component half-range: calibrated edge
                            # in [-20, +20] maps linearly to [0, 100]
                            # (FIX 5 Dec 2026 D-c/C1, signed — was [0, 20] x5)
CORNER_DISCOUNT = 4.0       # corner picks: a further -4 on confidence
# (Phase 2, 10 Dec 2026: NOT applied while GOAT_PHASE2_STORY_FIRST
# is ON — corners compete on the same terms as every other family.
# The constant stays defined: goat_verifier_swap.py reads it
# (gs.CORNER_DISCOUNT) in its own re-derivation, and deleting it
# would break that import. The verifier itself is Phase 5.)
THIN_DISCOUNT = 5.0         # NE28 (F4): data-thin fixtures take a further
                            # -5 on confidence, applied ONLY via
                            # confidence_from_raw(thin=True) — never inline.

# ── corner model (3 Dec 2026 corners fix; probe
# ~/workspace/scratch/corners-selection-probe-2026-12-03/PROBE_REPORT.md)
# CORNER_MIN_SAMPLE: rule 23 — a corner lambda is quarantined (no corner
# candidates priced at all) when either team's corner sample is < 3
# matches. Already enforced in build_batch5.corner_lam and in
# analyse_batch1-4; the fix extends it to the A/B/C early drivers and
# to analyze_batch6, which recomputed its own lambda from raw packet
# rates with no n-check (the Real Zaragoza n=1 pick).
# CORNER_HOME_ADVANTAGE: empirical home advantage in corners/match.
# Board's own per_match team_side data (3 Dec, 125 fixtures): home
# 5.79, away 4.84 -> +0.95. Validated against the historical DB
# (goat_history.db, football-data HC/AC, n=38,632 matches): home 5.36,
# away 4.44 -> +0.92, stable +0.78..+0.99 across six seasons. The
# model lambda split moves by half the advantage each way (home
# +HA/2, away -HA/2); the total is unchanged.
CORNER_MIN_SAMPLE = 3
CORNER_HOME_ADVANTAGE = 0.95


def corner_venue_adjust(lam_h, lam_a, ha=CORNER_HOME_ADVANTAGE):
    """Split a corner-lambda pair by the empirical home advantage.

    Returns (lam_h + ha/2, lam_a - ha/2). The total corners lambda is
    unchanged — only the home/away split moves, so a symmetric model
    stops overestimating the away side (and underestimating the home
    side) by up to ~2.5 corners. Lambdas in, lambdas out.
    """
    return float(lam_h) + float(ha) / 2.0, float(lam_a) - float(ha) / 2.0


# F-335: non-goal lambda fallback chain. 12 Dec: drivers read only
# per_match corners_for gated matches_with_data>=3; side-id failure zeroed
# that slate-wide while corners_lastxextended (122/123 offered fixtures)
# and season averages sat unused. Chain per side, provenance labelled:
# per_match last-5 (n>=3) -> corners_lastxextended for/against (n>=3,
# shrunk n/(n+5) to prior) -> season average (labelled, stronger
# shrinkage n/(n+15)). Empirical-Bayes partial pooling, no hard cliff
# zeroing a family when a labelled source exists. NB selectable flag and
# haircut/quarantine unchanged - this only prices candidates.
_SEASON_FALLBACK_KEYS = {"corners": "corner_kicks",
                         "shots_on_target": "shots_on_goal",
                         "cards": "cards_given"}

def _ng_side_rates(d, family):
    """(for_avg, against_avg, n, source) for one side, or (None,None,0,None)."""
    if not isinstance(d, dict):
        return None, None, 0, None
    pm = [r for r in (d.get("per_match") or []) if isinstance(r, dict) and r.get("usable")]
    keys = (["yellow_cards", "red_cards"] if family == "cards" else [family])
    def _avg(rows, suffix):
        vals = []
        for r in rows:
            parts = [r.get(k + suffix) for k in keys]
            if all(isinstance(v, (int, float)) for v in parts):
                vals.append(sum(parts))
        return (sum(vals) / len(vals), len(vals)) if vals else (None, 0)
    f, nf = _avg(pm, "_for"); a, na = _avg(pm, "_against")
    n = min(nf, na) if a is not None else nf
    if f is not None and n >= 3:
        return f, a, n, "per_match_last5"
    if family == "corners":
        lx = d.get("corners_lastxextended") or {}
        lf, la = lx.get("for_avg"), lx.get("against_avg")
        ln = min(lx.get("for_n") or 0, lx.get("against_n") or 0)
        if isinstance(lf, (int, float)) and ln >= 3:
            return float(lf), (float(la) if isinstance(la, (int, float)) else None), ln, "corners_lastxextended"
    sf = d.get("season_average_fallback") or {}
    rec = sf.get(_SEASON_FALLBACK_KEYS.get(family, "")) or {}
    avg, matches = rec.get("avg"), rec.get("matches")
    if isinstance(avg, (int, float)) and isinstance(matches, (int, float)) and matches >= 3:
        return float(avg), None, int(matches), "season_average_labelled"
    return None, None, 0, None

def non_goal_lambda(ngr, family, prior, venue_adjust=False):
    """((lam_h, lam_a, total, n), provenance) or (None, provenance).

    Blends each side's for-rate with the opponent's against-rate where
    present, shrinks n/(n+5) to prior (season source n/(n+15) stronger).
    Provenance names the source per side - never silent 'no data' when a
    labelled source exists."""
    sides = {}
    for side in ("home", "away"):
        sides[side] = _ng_side_rates((ngr or {}).get(side), family)
    prov = {s: sides[s][3] for s in sides}
    if sides["home"][0] is None or sides["away"][0] is None:
        return None, prov
    lams = {}
    for side, opp in (("home", "away"), ("away", "home")):
        f, _a, n, src = sides[side]
        oa = sides[opp][1]
        raw = 0.5 * (f + oa) if oa is not None else f
        k = 15.0 if src == "season_average_labelled" else 5.0
        w = n / (n + k)
        lams[side] = w * raw + (1 - w) * prior
    lh, la = lams["home"], lams["away"]
    if venue_adjust:
        lh, la = corner_venue_adjust(lh, la)
    n = min(sides["home"][2], sides["away"][2])
    return (lh, la, lh + la, n), prov


def band_gap(implied_pct):
    """Band discount (points) for a margin-removed implied probability
    in PERCENT (0..100). Single definition of the SS15 interim map.

    A fraction (0..1) passed by mistake lands in the 0-10% band and
    returns 33 — the tests pin the percent unit at the boundaries, so
    a unit error is caught, not silently absorbed.

    F7-interim: when F7_INTERIM_ENABLED is True, the discount comes
    from the backtest-fitted F7_INTERIM_BANDS table instead (same
    bands, fitted discounts). Default False — the interim map stays.
    """
    table = F7_INTERIM_BANDS if F7_INTERIM_ENABLED else PLAN_BANDS
    imp = float(implied_pct)
    for low, high, _label, discount in table:
        if low * 100 <= imp < high * 100:
            return discount
    return table[-1][3]


def band_label(implied_pct):
    """Band label (e.g. "60-70%") for a margin-removed implied prob in
    percent. Reporting only."""
    imp = float(implied_pct)
    for low, high, label, _discount in PLAN_BANDS:
        if low * 100 <= imp < high * 100:
            return label
    return PLAN_BANDS[-1][2]


# ── margin removal (defect 2: one definition, always applied) ───────

def margin_removed_implied(odds_list, overlap=False):
    """Margin-removed implied probabilities for one market group.

    odds_list: the book odds of every outcome in the group, as floats.
    Returns (probs, booksum) where probs[i] = (1/odds[i]) / booksum
    and booksum = sum(1/odds). probs sum to 1.0.

    overlap=True is for outcome sets that overlap instead of
    partitioning the result (Double Chance: the three outcomes'
    probabilities sum to ~2, not 1): the booksum is halved before
    normalising, so each returned prob is the genuine margin-removed
    probability of that DC outcome and the three sum to 2.0 (the
    early-pass convention: ti() over the three odds, then x2).
    Passing overlap for a partitioning market (1X2, totals pair) is
    a caller error — the DC-only call sites are named in the code
    that uses them.

    Goal Bounds ranges also overlap, so they are NOT de-vigged over
    their own odds: de-vig over the exact-total partition ('0','1',
    '2','3','4','5+') and sum the exact probs per range (the batch
    scripts' convention, kept). That path is margin_removed_goal_bounds().
    """
    odds = [float(o) for o in odds_list]
    if not odds:
        raise ValueError("margin_removed_implied: empty odds list")
    if any(o <= 1.0 for o in odds):
        raise ValueError("margin_removed_implied: odds must be > 1.0, got %r"
                         % (odds_list,))
    inv = [1.0 / o for o in odds]
    booksum = sum(inv)
    divisor = booksum / 2.0 if overlap else booksum
    return [x / divisor for x in inv], booksum


def margin_removed_implied_for_outcome(odds_list, index, overlap=False):
    """Margin-removed implied probability (fraction) of one outcome in
    a market group. The single function every gate/score call uses —
    there is no other margin-removal path in the engine."""
    probs, _ = margin_removed_implied(odds_list, overlap=overlap)
    return probs[int(index)]


def margin_removed_goal_bounds(exact_odds, ranges):
    """Margin-removed implied probabilities for Goal Bounds ranges.

    exact_odds: dict of exact-total odds {'0':..,'1':..,'2':..,'3':..,
    '4':..,'5+':..} (the partition); ranges: dict {range_label:
    (exact_keys,)} e.g. {'1-3': ('1','2','3')}. Returns {range_label:
    margin-removed implied probability (fraction)}.
    """
    keys = ["0", "1", "2", "3", "4", "5+"]
    if any(k not in exact_odds for k in keys):
        raise ValueError("margin_removed_goal_bounds: exact-total partition "
                         "incomplete: %r" % (sorted(exact_odds),))
    probs, _ = margin_removed_implied([exact_odds[k] for k in keys])
    exact = dict(zip(keys, probs))
    return {label: sum(exact[k] for k in members)
            for label, members in ranges.items()}


def goal_bounds_range_keys(outcome):
    """Exact-total keys covered by a Goal Bounds range outcome
    ('1-3' -> ('1','2','3'); '5+' -> ('5+',); '1-3+' -> all of
    '1'..'5+'). Single definition — the batch scripts and the
    verifier share it instead of each parsing ranges."""
    oc = str(outcome).strip()
    exact = ("0", "1", "2", "3", "4", "5+")
    if oc.endswith("+") and "-" not in oc:
        lo = int(oc[:-1])
        return tuple(k for k in exact if k == "5+" or int(k) >= lo)
    if "-" in oc:
        a, b = oc.split("-", 1)
        lo = int(a)
        if b.endswith("+"):
            return tuple(k for k in exact if k == "5+" or int(k) >= lo)
        hi = int(b)
        return tuple(k for k in exact if k != "5+" and lo <= int(k) <= hi)
    return (oc,)


# ── early-pass model on the main-board basis (F-319, 11 Dec 2026) ───
# Diagnosis: the early driver priced from an agent-written model file
# whose 1X2 triple was never anchored to the book (median max
# |model - de-vigged book| 15-22 pts, 6-11 Dec), while the main
# drivers fit lambdas to the book 1X2/total and blend the Poisson
# triple 60/40 toward the book. Same edge formula, different basis:
# early claimed raw edges ran median ~25 pts (11 Dec: 26.5-35.8, all
# quarantined by the Batch A 25-pt cap) against main-board median
# 1.5-6. Selecting the max claimed edge over the whole pool with no
# story constraint is a winner's-curse machine: the largest apparent
# disagreement with the market is usually the model's largest error,
# and blending toward the market is the standard shrinkage fix
# (FootInsights, "Can you beat the bookmaker with maths?"; blending
# test, betting-forum.com — model alone worse than market on
# log-loss, blend better than both). The cap is NOT weakened: the
# early model is recalibrated onto the main basis instead, treating
# the agent lambdas exactly as the main drivers treat preview xG:
# total 50/50 with the book-implied total, split 60/40 toward the
# book-fitted split, 1X2 triple 60% Poisson / 40% de-vigged book.
# Measured half rates (p1_o05/p2_o05/bhu_no_direct, D-18) and corners
# lambdas are empirical inputs, not model probabilities: untouched.
# Half for-rates scale with their side's lambda ratio so halves
# pricing stays coherent with the recalibrated match lambdas.

def _poisson_1x2(lh, la):
    import math as _math
    ph = pd = pa = 0.0
    for h in range(13):
        for a in range(13):
            p = (_math.exp(-lh) * lh ** h / _math.factorial(h)
                 * _math.exp(-la) * la ** a / _math.factorial(a))
            if h > a:
                ph += p
            elif h == a:
                pd += p
            else:
                pa += p
    return ph, pd, pa


def main_basis_early_model(md, book_probs, lam_book=None):
    """Recalibrate one early-pass model record onto the main basis.

    md: agent model dict (lh/la/ph/pd/pa + half rates). book_probs:
    de-vigged 1X2 (ph, pd, pa) fractions, or None when the book 1X2
    is unavailable (record returned unchanged, flagged). lam_book:
    book-implied total lambda from Over/Under 2.5, or None.
    Returns a NEW dict; the input is never mutated. The original
    agent values are preserved under ``agent_model`` for audit, and
    ``basis`` records how the shipped numbers were derived."""
    out = dict(md)
    if not book_probs or len(book_probs) != 3 \
            or any(p is None or p <= 0 for p in book_probs):
        out["basis"] = "agent_unanchored_no_book_1x2"
        return out
    lh_a, la_a = float(md["lh"]), float(md["la"])
    lam_agent = lh_a + la_a
    lam = 0.5 * lam_book + 0.5 * lam_agent if lam_book else lam_agent
    # Book-fitted split at the blended total (main build_model grid).
    best = None
    for i in range(1, 200):
        lh = 0.1 + (lam - 0.2) * i / 200.0
        la = lam - lh
        if la < 0.1:
            continue
        ph, pd, pa = _poisson_1x2(lh, la)
        err = ((ph - book_probs[0]) ** 2 + (pd - book_probs[1]) ** 2
               + (pa - book_probs[2]) ** 2)
        if best is None or err < best[0]:
            best = (err, lh, la)
    _, lh_book, la_book = best
    lh = 0.6 * lh_book + 0.4 * lh_a
    la = 0.6 * la_book + 0.4 * la_a
    ph_p, pd_p, pa_p = _poisson_1x2(lh, la)
    ph = 0.6 * ph_p + 0.4 * book_probs[0]
    pd = 0.6 * pd_p + 0.4 * book_probs[1]
    pa = 0.6 * pa_p + 0.4 * book_probs[2]
    s = ph + pd + pa
    out["agent_model"] = {k: md.get(k)
                          for k in ("lh", "la", "ph", "pd", "pa")}
    out["lh"], out["la"] = round(lh, 4), round(la, 4)
    out["ph"], out["pd"], out["pa"] = ph / s, pd / s, pa / s
    # Half-rate coherence: agent half for-rates were unshrunk last-10
    # empiricals whose sums need not equal the match lambda (11 Dec
    # Sporting: away halves summed 1.87 against la 1.11), so halves
    # markets priced off a different match than the 1X2. Main drivers
    # shrink half rates toward the lambda prior; here the agent 1H/2H
    # split is kept but rescaled so each side's halves sum to its
    # recalibrated lambda, against-rates mirroring opponent for-rates.
    for side_lam, f1, f2, a1, a2 in (
            (lh, "h1f", "h2f", "a1a", "a2a"),
            (la, "a1f", "a2f", "h1a", "h2a")):
        v1, v2 = out.get(f1), out.get(f2)
        if isinstance(v1, (int, float)) and isinstance(v2, (int, float)) \
                and v1 + v2 > 0:
            r = side_lam / (v1 + v2)
            out[f1], out[f2] = round(v1 * r, 4), round(v2 * r, 4)
            out[a1], out[a2] = out[f1], out[f2]
    out["basis"] = "main_basis_book_blend"
    return out


# ── book-distribution pricing (Fix 1, family-dominance bug, 6 Dec 2026)
# The thin-tailed Poisson model overstates P(1-3 total goals) by +4.04
# pts (positive on 499/499 fixtures) and P(total != 0) by +1.48 pts
# against the book's own fat-tailed exact-total distribution, so the
# engine mistakes a shape mismatch for value on every fixture. The
# honest fix is to price Goal Bounds / Excluded Goals ranges off the
# BOOK's de-vigged exact-total distribution instead of Poisson: for a
# range the model probability IS the book's probability of that range,
# so the shape gap is removed by construction (raw edge 0 for Goal
# Bounds ranges, and only cross-market book disagreement for Excluded
# Goals). This is not a calibration discount (no +4.0/+1.5 fudge is
# applied anywhere) and not a fitted model: no Dixon-Coles rho is
# fitted here (none exists in the drivers, and a guessed rho would be
# another fudge) — a fitted over-dispersed count model remains the
# durable follow-up once 30 scored days exist.
#
# The partition is read off the market itself, because the book offers
# two shapes: match totals as exact '0'..'4' + open tail '5+', team
# totals as exact '0','1','2' + open tail '3+'. A market whose
# partition is incomplete (missing singles, missing tail, dead odds)
# yields None — callers FAIL CLOSED (skip the candidate) and never
# fall back to Poisson. A range that cuts through the open tail (e.g.
# '1-3' in a team market, where '3' is bundled inside '3+') is
# likewise unresolvable and yields None: the book does not price the
# split, so neither do we.

def _book_partition(outcomes):
    """The exact-total partition offered by a Goal Bounds-style
    market's outcomes dict, as (singles, tail_key) where singles is
    the tuple of exact-total keys ('0','1',...) in ascending order
    and tail_key is the open-tail key ('5+', '3+') or None.

    Returns None when the market offers no usable partition: no exact
    singles at all, singles not contiguous from '0', more than one
    open tail, or a tail whose lower bound is not exactly one past
    the largest single. Plain string parsing only (no imports — this
    module has none); a key is an exact single iff it is all digits,
    an open tail iff it is digits + '+' with no '-' in it (so range
    outcomes like '1-3+' never count as partition keys)."""
    if not isinstance(outcomes, dict):
        return None
    singles = []
    tails = []
    for key in outcomes:
        k = str(key).strip()
        if k.isdigit():
            singles.append(int(k))
        elif (k.endswith("+") and "-" not in k and k[:-1].isdigit()):
            tails.append((int(k[:-1]), k))
    if not singles:
        return None
    singles = sorted(set(singles))
    if singles[0] != 0 or singles != list(range(singles[-1] + 1)):
        return None
    # The tail is the bare "N+" with N exactly one past the largest
    # single; any OTHER bare "N+" outcome (e.g. "3+" in a match market
    # that also offers "5+") is a range outcome, not a partition key.
    tail_key = None
    for tail_lo, key in tails:
        if tail_lo == singles[-1] + 1:
            tail_key = key
    if tail_key is None:
        return None
    return (tuple(str(s) for s in singles), tail_key)


def book_exact_total_probs(outcomes):
    """The book's de-vigged exact-total distribution q from a Goal
    Bounds-style market's outcomes dict ({'0': odds, ..., '5+': odds}
    for match totals; {'0','1','2','3+'} for team totals).

    Returns {exact_key: margin-removed probability (fraction)} with
    the keys in partition order (singles ascending, tail last), de-vigged
    proportionally over the partition keys via margin_removed_implied
    (the partition sums to 1.0, so plain de-vig applies). Returns None
    when the market offers no complete partition (see _book_partition)
    or any partition leg has dead/suspended odds (<= 1.0, NaN,
    non-numeric) — callers fail closed on None, never Poisson. Range
    outcomes in the same market are ignored: only partition keys are
    read, so a dead range leg never poisons the distribution."""
    part = _book_partition(outcomes)
    if part is None:
        return None
    singles, tail_key = part
    keys = list(singles) + [tail_key]
    odds = []
    for k in keys:
        try:
            o = float(outcomes[k])
        except (TypeError, ValueError, KeyError):
            return None
        if o <= 1.0 or o != o:
            return None
        odds.append(o)
    probs, _ = margin_removed_implied(odds)
    return dict(zip(keys, probs))


def book_range_keys(outcome, partition_keys):
    """Exact-total keys of `partition_keys` fully covered by a Goal
    Bounds range outcome, or None when the range cannot be resolved
    exactly off that partition.

    partition_keys: the market's exact keys in ascending order, e.g.
    ("0","1","2","3","4","5+") or ("0","1","2","3+"). A key covers an
    interval: an exact single 'k' covers [k, k], the open tail 'N+'
    covers [N, infinity). A key is covered iff its interval lies
    wholly inside the range; a key that only partly overlaps the range
    (a range cutting through the open tail, e.g. '1-3' against
    ('0','1','2','3+')) makes the whole outcome unresolvable (None).
    On the match partition this agrees exactly with
    goal_bounds_range_keys (pinned by test)."""
    oc = str(outcome).strip()
    if oc.endswith("+") and "-" not in oc:
        if not oc[:-1].isdigit():
            return None
        lo, hi = int(oc[:-1]), None
    elif "-" in oc:
        a, b = oc.split("-", 1)
        if not a.isdigit():
            return None
        lo = int(a)
        if b.endswith("+"):
            if not b[:-1].isdigit():
                return None
            hi = None
        else:
            if not b.isdigit():
                return None
            hi = int(b)
    elif oc.isdigit():
        lo = hi = int(oc)
    else:
        return None
    covered = []
    for k in partition_keys:
        k = str(k).strip()
        if k.endswith("+") and "-" not in k and k[:-1].isdigit():
            klo, khi = int(k[:-1]), None
        elif k.isdigit():
            klo = khi = int(k)
        else:
            return None
        # Fully inside [lo, hi] (hi None = open-ended)?
        inside = klo >= lo and (hi is None or (khi is not None and khi <= hi))
        if inside:
            covered.append(k)
            continue
        # Partly overlapping but not inside -> unresolvable.
        overlaps = (hi is None or klo <= hi) and (khi is None or khi >= lo)
        if overlaps:
            return None
    if not covered:
        return None
    return tuple(covered)


def book_range_prob(outcomes, outcome):
    """Model probability (fraction) of a Goal Bounds range outcome
    from the book's own de-vigged exact-total distribution: q summed
    over the range's exact-total keys (see book_range_keys).

    `outcomes` is the Goal Bounds-style market's outcomes dict for the
    SAME fixture and variant (match ranges from the 'Goal Bounds'
    market, team ranges from the 'Goal Bounds - Home' / '- Away'
    market). Returns None when the market offers no complete partition
    or the range cannot be resolved exactly — callers fail closed on
    None (skip the candidate), never fall back to Poisson. For a match
    range this equals the margin-removed implied probability of the
    same range, so its raw edge is 0 by construction: the model adds
    no information beyond the book for total-goals ranges, which is
    the honest statement after the shape gap is removed."""
    # FIX (6 Dec 2026, replay safety blocker): 0-anchored ranges
    # (lo == 0 — '0-3', '0-1', any '0-x', and the exact '0') are
    # Under-direction and banned by rule 17. Fix 1's book
    # distribution lifts P(0-3) above P(1-3) (68.9% on the 6 Dec
    # fixture) and batch 5's max-edge pick took it on 5/6 Dec, where
    # the delivered boards have 0 Under picks. Excluded here, at
    # the single choke point every driver uses; callers fail closed
    # on None (skip the candidate, never fall back to Poisson).
    _oc = str(outcome).strip()
    if _oc.endswith("+") and "-" not in _oc:
        _lo = _oc[:-1]
    elif "-" in _oc:
        _lo = _oc.split("-", 1)[0]
    else:
        _lo = _oc
    if _lo.isdigit() and int(_lo) == 0:
        return None
    q = book_exact_total_probs(outcomes)
    if q is None:
        return None
    keys = book_range_keys(outcome, tuple(q.keys()))
    if keys is None:
        return None
    return sum(q[k] for k in keys)


def book_excluded_prob(outcomes, outcome):
    """Model probability (fraction) that the total is NOT the excluded
    number, from the book's own de-vigged exact-total distribution.

    `outcomes` is the CORRESPONDING totals market's outcomes dict —
    the 'Goal Bounds' market for match Excluded Goals, 'Goal Bounds
    - Home' / '- Away' for the team variants, 'Goal Bounds - 1st
    Half' for the half variant — NOT the Excluded Goals market's own
    outcomes (those price "not k" directly and cannot supply q(k)).
    outcome 'N' -> 1 - q(N); outcome 'N+' (exclude N or more) ->
    P(total < N), summed over the partition keys entirely below N.
    Returns None when the partition is absent/incomplete or the
    outcome cannot be resolved exactly (e.g. '3' in a team market,
    where exact 3 is bundled inside '3+') — callers fail closed on
    None, never fall back to Poisson. Unlike Goal Bounds ranges, this
    is NOT identically the market's own implied probability: the
    implied de-vigs over the Excluded Goals market's own odds
    (sum/(K-1)), while this prices off the Goal Bounds partition, so
    the remaining edge is cross-market book disagreement only."""
    # FIX (6 Dec 2026, replay safety blocker): outcome '5+' wins
    # when total <= 4 — Under-direction, banned by rule 17 (the
    # batch drivers' own comment calls it "never priced"; batches
    # 1-3 never price it). Fix 1's book-partition pricing let it
    # win 7 times on 2-5 Dec in batches 4/5, where the old code had
    # 0. Excluded here, at the single choke point every driver
    # uses; callers fail closed on None. NOTE: merge_main.
    # is_under_direction returns False for the whole excluded_goals
    # family, so the merge/validator gate would NOT have caught
    # these — that gap is a follow-up, not fixed here.
    if str(outcome).strip() == "5+":
        return None
    q = book_exact_total_probs(outcomes)
    if q is None:
        return None
    oc = str(outcome).strip()
    if oc.endswith("+") and "-" not in oc and oc[:-1].isdigit():
        n = int(oc[:-1])
        total = 0.0
        for k in q:
            if k.endswith("+") and "-" not in k and k[:-1].isdigit():
                if int(k[:-1]) < n:
                    return None  # tail straddles N: unresolvable
                continue  # tail entirely >= N: contributes 0
            if int(k) < n:
                total += q[k]
        return total
    if oc.isdigit():
        if oc not in q:
            return None
        return 1.0 - q[oc]
    return None


def margin_removed_implied_for_market(market, outcome):
    """Margin-removed implied probability (fraction) of one outcome in
    a live market entry ({name, outcomes: {outcome: odds}}), or None
    when it cannot be derived.

    The market GROUP is chosen by the market name: Double Chance
    markets (any name containing 'Double Chance') de-vig by sum/2
    (their outcomes overlap); Goal Bounds ranges de-vig over the
    exact-total partition in the same market; Excluded Goals markets
    (any name containing 'Excluded') de-vig by sum/(K-1) — each
    outcome is "total goals will NOT be exactly N", and the N's
    partition the exact totals, so the fair probabilities sum to
    K-1, not 1 (the same overlapping-outcome treatment as Double
    Chance, generalised); everything else de-vigs over the market's
    own outcomes. This is the one market-level margin-removal path —
    batch scripts and verifier both call it, so a pick's implied
    probability is the same number wherever it is computed.

    FIX 5 Dec 2026 (Slice 5 Part A, applied here in gs): Excluded
    used to partition-de-vig (divide by the full sum ~5.2), so a
    1.03 shot showed 18.7% implied instead of 88.8% and carried a
    phantom +53pt edge. Dead/suspended odds (0.0 in the live
    inventory, e.g. Excluded Goals on sr:match:67015504) return
    None instead of raising, so enumeration skips the market
    instead of aborting the fixture.
    """
    if not isinstance(market, dict):
        return None
    outcomes = market.get("outcomes") or {}
    if not isinstance(outcomes, dict) or outcome not in outcomes:
        return None
    # Dead/suspended odds (0.0) cannot be de-vigged — return None
    # (the list-level margin_removed_implied raises ValueError
    # here; this market-level path returns None instead, so a
    # suspended outcome skips the market rather than aborting).
    try:
        _odds = [float(v) for v in outcomes.values()]
    except (TypeError, ValueError):
        return None
    if any(o <= 1.0 or o != o for o in _odds):
        return None
    name = str(market.get("name") or "")
    if name.startswith("Goal Bounds"):
        exact_keys = ("0", "1", "2", "3", "4", "5+")
        if all(k in outcomes for k in exact_keys):
            return margin_removed_goal_bounds(
                {k: outcomes[k] for k in exact_keys},
                {outcome: goal_bounds_range_keys(outcome)})[outcome]
        return None
    keys = list(outcomes.keys())
    if "Excluded" in name:
        # Overlapping outcomes: fair probs sum to K-1, not 1.
        if len(keys) < 2:
            return None
        inv = sum(1.0 / float(outcomes[k]) for k in keys)
        return (1.0 / float(outcomes[outcome])) / (inv / (len(keys) - 1))
    idx = keys.index(outcome)
    overlap = "Double Chance" in name
    return margin_removed_implied_for_outcome(
        [outcomes[k] for k in keys], idx, overlap=overlap)


# ── raw edge: the gate's input (band-discounted only at the three
# rule-18 AH pivot gates, which pass the CALIBRATED edge — see
# value_gate_passes()) ──────────────────────────────────────────

def raw_edge(raw_prob_pct, implied_pct):
    """Raw edge in points: raw probability minus margin-removed
    implied probability, both in PERCENT. The gate's input at every
    site except the three rule-18 AH pivot gates, which pass the
    calibrated edge at the same +3 bar (see value_gate_passes()).
    Takes no confidence and no discount — a gate use of
    band-discounted confidence cannot be expressed through this
    function; the AH exception passes a calibrated EDGE, never a
    discounted confidence."""
    return float(raw_prob_pct) - float(implied_pct)


def ev_edge(p_win, book_odds, fair_odds):
    """Rule-25 EV edge in points for a refund-bearing market:
    P(win) x (book odds - fair odds) x 100. p_win is a FRACTION.
    This is the raw edge for DNB/DC/AH-push/whole-number totals —
    the not-lose edge (P(win)+P(draw) - 1/book) is never used: it
    overstates value by ignoring the refund (rule 25)."""
    return float(p_win) * (float(book_odds) - float(fair_odds)) * 100.0


def fair_dnb_odds(p_win, p_draw):
    """Fair DNB odds = (1 - P(draw)) / P(win). Fractions in."""
    return (1.0 - float(p_draw)) / float(p_win)


def fair_dc_odds(p_outcome):
    """Fair Double Chance odds = 1 / P(DC outcome). Fraction in."""
    return 1.0 / float(p_outcome)


def value_gate_passes(edge_pts, threshold=VALUE_GATE_THRESHOLD):
    """The v4 value gate: passes iff the edge passed in >= +3 (points).

    Takes an edge in points; there is no confidence parameter. The
    gate is judged on raw probability, and band discounts apply only
    to displayed confidence and slip ranking, never to the gate —
    with ONE deliberate exception (FIX review F2, 5 Dec 2026): the
    three rule-18 AH pivot gates (analyse_batch4.py, build_batch5.py,
    analyze_batch6.py) pass the CALIBRATED value edge at the same +3
    bar, because the calibration had already discounted the raw value
    away — an AH line at raw +19 but calibrated -9 is not genuinely
    +3 of value. At those three sites, and only there, changing only
    the band discount CAN change a gate outcome: the gate does see
    the discount, through the calibrated edge. Everywhere else the
    gate takes a raw edge (pinned by test — see
    tests/test_v4_patch_structure.py). The parameter is named
    edge_pts, not raw_edge_pts (FIX 5 Dec 2026, review S4): the
    three AH sites pass a calibrated edge, so the old name
    misdescribed the input."""
    return float(edge_pts) >= float(threshold)


# ── calibrated edge: the score's Edge component (never double-counted)

def calibrated_edge(confidence_pct, implied_pct):
    """Calibrated edge in points: band-discounted confidence minus
    margin-removed implied probability, both in PERCENT.

    The confidence passed in ALREADY carries the band gap (and the
    corner -4, and any thin/weather extra): nothing is subtracted
    here. Subtracting the gap again would double-discount — the
    1 Dec correction to rule 22 made exactly that mistake in the
    proposal's worked example, and this function exists so it cannot
    be made again.
    """
    return float(confidence_pct) - float(implied_pct)


def calibrated_edge_from_raw_edge(raw_edge_pts, discount_pts):
    """Calibrated edge from a raw edge and the total discount actually
    applied to the confidence (band gap + corner -4 + extras), in
    points. Identity: (raw - discount) - implied = raw_edge -
    discount. Used where only the raw edge and the discount survive
    (verifier swap records) — same number calibrated_edge() gives
    from the confidence, never a second definition."""
    return float(raw_edge_pts) - float(discount_pts)


def calibrated_ev_edge(p_win, book_odds, discount_pts, p_draw=None,
                       p_push=0.0, kind="dnb"):
    """Calibrated EV edge in points for a refund-bearing market: the
    rule-25 EV edge recomputed with the band-discounted win
    probability. p_win is a FRACTION; discount_pts is the total
    discount applied to the confidence, in points (band gap + corner
    -4 + extras — the same number subtracted from the not-lose
    probability to get the recorded confidence, so the discount is
    applied ONCE, to the win probability, never twice).

    kind "dnb": fair = (1 - P(draw)) / P(win_cal).
    kind "dc":  p_win is P(DC outcome); fair = 1 / P(outcome_cal).
    kind "ah":  whole-line / AH push line: value = P(win) + 0.5 x
                P(push); fair = 1 / value_cal, with the discount on
                P(win) only and P(push) held fixed.
    Edge = P(win_cal) x (book - fair_cal) x 100 in every case.

    Exact identity for dnb/dc (no push): calibrated EV edge =
    raw EV edge - discount_pts x book_odds. (Proof: EV = p*b -
    (1-d) for DNB, p*b - 1 for DC; discounting p by delta subtracts
    delta*b.) The explicit form below is used everywhere so the
    identity never has to be remembered; the test pins that they
    agree.

    NE13 completion (2 Dec 2026): when the discounted win probability
    is <= 0 the explicit form is undefined (fair odds -> infinity or
    negative) and the NE1 code raised, which crashed all four batch
    drivers on the 2 Dec inputs — every underdog-side DNB/DC line whose
    band-gap discount (17-18pts, taken off the NOT-LOSE probability)
    exceeds its win probability (10-16%). The discount is computed
    off the not-lose probability but applied to the win probability,
    so this region is reached routinely, not exceptionally. The
    completion below uses v4's own definitions only: for dnb/dc the
    exact identity above (which stays well-defined when p_cal <= 0);
    for ah, p_cal floored at 0.001, which tends to the honest limit
    of the explicit form (<= 0 in every case). Either way the Edge
    component clips negatives to 0, so such a line scores 0 on Edge
    and can never be picked on it. This changes NO number where v4 is
    defined (p_cal > 0 takes the original path untouched) — it only
    replaces a crash with v4's own limit. NE1/coordinator to confirm.
    """
    p_cal = float(p_win) - float(discount_pts) / 100.0
    if p_cal <= 0:
        if kind == "dnb":
            if p_draw is None:
                raise ValueError("calibrated_ev_edge: kind 'dnb' needs p_draw")
            ev_raw = (float(p_win) * float(book_odds)
                      - (1.0 - float(p_draw))) * 100.0
            return ev_raw - float(discount_pts) * float(book_odds)
        if kind == "dc":
            ev_raw = (float(p_win) * float(book_odds) - 1.0) * 100.0
            return ev_raw - float(discount_pts) * float(book_odds)
        if kind == "ah":
            p_cal = 0.001
        else:
            raise ValueError("calibrated_ev_edge: unknown kind %r" % (kind,))
    if kind == "dnb":
        if p_draw is None:
            raise ValueError("calibrated_ev_edge: kind 'dnb' needs p_draw")
        fair_cal = (1.0 - float(p_draw)) / p_cal
    elif kind == "dc":
        fair_cal = 1.0 / p_cal
    elif kind == "ah":
        value_cal = p_cal + 0.5 * float(p_push)
        fair_cal = 1.0 / value_cal
    else:
        raise ValueError("calibrated_ev_edge: unknown kind %r" % (kind,))
    return p_cal * (float(book_odds) - fair_cal) * 100.0


def _num(value):
    """Float or None (verdict fields may be absent or non-numeric)."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _implied_pct(implied_value):
    """Margin-removed implied probability as PERCENT (0..100) from a
    recorded implied_prob that may be a fraction or a percent.

    FIX 5 Dec 2026 (Slice A, C1): the batch-6 driver records the
    PICK's implied_prob as a fraction (0.41-0.83 on all 32 picks)
    while batches 4/5 and every best_line record percent — the
    recorded field's unit is not uniform. A fraction (< 1.5) is
    scaled to percent; a percent passes through. The 1.5 cut is
    safe: a percent below 1.5 would mean book odds above ~66/1,
    which no pick carries, and a fraction is never above 1.0.
    Returns None when the value is absent/non-numeric."""
    v = _num(implied_value)
    if v is None:
        return None
    return v * 100.0 if v < 1.5 else v


def recorded_calibrated_edge(verdict, family):
    """The recorded leg's calibrated edge, from a verdict dict's own
    recorded fields — ONE definition, used by the verifier's D4
    re-derivation and by swap-candidate scoring alike.

    Non-EV families: confidence - margin-removed implied (the
    verdict's implied_prob is margin-removed on a v4 board; it may
    be recorded as a fraction or a percent — see _implied_pct).
    DNB: the EV edge with the band-discounted win probability. The
    win probability is recovered exactly from the recorded fields:
    raw_prob is the push-adjusted P(win)/(1-P(draw)), so
    P(win) = raw_prob/100 x (1 - p_draw), and the discount is
    P(win)x100 - confidence — the total actually applied to the
    confidence, whatever its components (band + corner + thin +
    weather). The verdict's own p_win field is NOT used: its
    meaning is pick-dependent (side win prob for a side pick,
    home win prob otherwise), so it is the wrong input here.
    DC: the EV edge with the band-discounted DC-outcome
    probability (raw_prob/100). The discount is rebuilt from its
    components — band_gap(implied) + the thin-data -5 when the
    verdict is thin — because the confidence basis is P(win) of
    the favoured side, which the verdict does not record: the old
    discount (raw_prob - confidence) counted the not-lose-to-win
    basis change as a discount and overstated it by up to ~27pts
    (a real DC line at -19.8 recomputed as -53.5). The weather
    penalty (at most 3pts, batch 6 only) is not recorded on the
    verdict, so the DC discount can be up to 3pts light on a
    heavy-rain/high-wind fixture — documented, not hidden. The DC
    branch also covers 2nd Half Double Chance lines, which the
    drivers record under family "halves": they are detected by
    the market name ENDING in "Double Chance", not by the family
    key — which matters, because "Double Chance & Total" (a
    result_and_totals combo, priced as a joint probability, not
    an EV line) starts with those words but does not end with
    them. A "halves" line that is not a DC line takes the non-EV
    branch below).
    AH (asian_handicap): returns None — the EV edge needs the
    cover-win probability and the push probability separately and
    the verdict records only their combination (raw_prob =
    P(win) + 0.5 x P(push)). Any number here would be invented;
    callers fall back to the raw-edge delta, as for pre-v4 boards.
    Returns None when the verdict lacks the fields (pre-v4 boards)
    — callers fall back to the raw-edge delta.
    """
    if not isinstance(verdict, dict):
        return None
    conf = _num(verdict.get("confidence"))
    if conf is None:
        return None
    raw_prob = _num(verdict.get("raw_prob"))
    odds = _num(verdict.get("odds"))
    if family == "draw_no_bet":
        p_draw = _num(verdict.get("p_draw"))
        if p_draw is None or raw_prob is None or odds is None:
            return None
        if not 0.0 <= p_draw < 1.0:
            return None
        p_win_side = raw_prob / 100.0 * (1.0 - p_draw)
        discount = p_win_side * 100.0 - conf
        if discount < -1.0:
            # Inconsistent fields: the confidence is above the win
            # probability it was discounted from, which the driver
            # never produces (the discount is band + corner + thin
            # + weather, all >= 0). Fail closed rather than return
            # an EV edge from a negative discount.
            return None
        discount = max(0.0, discount)  # rounding noise only, <= 1pt
        return calibrated_ev_edge(p_win_side, odds, discount,
                                  p_draw=p_draw, kind="dnb")
    if family == "double_chance" or str(
            verdict.get("market") or verdict.get("market_name") or "").strip().lower().endswith("double chance"):
        imp = _implied_pct(verdict.get("implied_prob"))
        if imp is None or raw_prob is None or odds is None:
            return None
        discount = band_gap(imp) + (THIN_DISCOUNT if verdict.get("thin_data") else 0.0)
        return calibrated_ev_edge(raw_prob / 100.0, odds,
                                  discount, kind="dc")
    if family == "asian_handicap":
        return None
    imp = _implied_pct(verdict.get("implied_prob"))
    if imp is None:
        return None
    return calibrated_edge(conf, imp)


# ── confidence: the discount is applied here, and only here ──────────

def confidence_from_raw(raw_pct, implied_pct, corner=False,
                        extra_discount_pts=0.0, thin=False):
    """Band-discounted confidence (points) from a raw probability:
    raw - band_gap(implied) - (4 if corner) - (5 if thin) - extras.
    Phase 2 (10 Dec 2026): while GOAT_PHASE2_STORY_FIRST is ON the
    corner -4 is NOT subtracted — corners compete on the same terms
    as every other family; only the penalties are removed, no bonus
    is given. Flag OFF = the -4 applies exactly as before.
    This is the ONE place the band gap, the corner -4 and the thin-data
    -5 are subtracted. NE28 (F4, 2 Dec 2026): the thin-data -5 discount
    used to be applied in some batch drivers and not others (the Dec 2
    board has 26 thin picks with it and 49 without), so every engine
    path must call this function with thin=... and never subtract 5
    inline. calibrated_edge() takes this output and subtracts nothing
    further; value_gate_passes() never takes it as an argument — the
    gate takes an edge in points, and the three AH pivot gates are
    the one deliberate exception, passing the calibrated edge derived
    from this confidence (see value_gate_passes())."""
    conf = (float(raw_pct) - band_gap(implied_pct)
            - (CORNER_DISCOUNT if corner and not phase2_story_first() else 0.0)
            - (THIN_DISCOUNT if thin else 0.0)
            - float(extra_discount_pts))
    # F-247 (9 Dec 2026): clip to [0, 100] — a confidence IS a
    # probability. The F7 fitted bands carry NEGATIVE discounts at
    # 70%+ (-3.8), so raw - gap can exceed 100 (Esperance 2H DC:
    # raw 97.4 - (-3.8) = 101.2 on the 9 Dec board). The correction
    # saturates at 100; it never invents certainty beyond it. Same
    # bound the Tier 1 c_hat already applies (tier1_ratings.py:444,
    # clipped to [1, 99]); this is the batch-driver seam.
    return min(100.0, max(0.0, conf))


# ── combined score (rule 22, v4 Edge) ────────────────────────────────

def edge_component(edge_pts):
    """Edge component (0..100), SIGNED (FIX 5 Dec 2026, §2(a), D-c/C1):
    calibrated edge in [-20, +20] maps linearly to [0, 100], so
    0 edge scores 50, -20 scores 0, +20 scores 100. A negative edge
    now actively loses points instead of tying at zero (the old
    [0, 20] x5 floor made the 30% Edge weight inert on 221/229 legs
    on 4 Dec). The band discount (§2(f)) is NOT touched — it still
    feeds the calibrated edge through confidence_from_raw."""
    return (max(-EDGE_CLIP, min(EDGE_CLIP, float(edge_pts))) + EDGE_CLIP) * (100.0 / (2 * EDGE_CLIP))


def _lowvar_legacy(raw_pct):
    """Legacy LowVar step function of raw probability, kept ONLY as
    the fallback for callers that cannot yet supply lambdas
    (score_from_raw, build_early_analysis): >=75 -> 100; 70-74 -> 85;
    65-69 -> 70; 60-64 -> 50; <60 -> 25. It measures no variance;
    new callers must pass lambdas (see lowvar_component)."""
    raw = float(raw_pct)
    if raw >= 75:
        return 100
    if raw >= 70:
        return 85
    if raw >= 65:
        return 70
    if raw >= 60:
        return 50
    return 25


def lowvar_component(raw_pct=None, *, engine_lam=None, story_lam=None,
                     market_lam=None, thin=False):
    """LowVar component (0..100) as ESTIMATE-UNCERTAINTY (FIX 5 Dec 2026,
    §2(b), D-c/C1) — it no longer measures raw probability.

    EXACT FORMULA (no fitted calibration; the numbers below are
    definitions, not fitted parameters):
      lams = the available total-goals lambdas among engine_lam
             (the engine's blended total lambda), story_lam (the
             story selector's total lambda, when threaded through)
             and market_lam (the book-implied total lambda from the
             margin-removed Over 2.5 price).
      spread = (max(lams) - min(lams)) / mean(lams)   (0 when fewer
             than 2 lambdas are available)
      penalty = min(60.0, 100.0 * spread)   # a 10% lambda spread
             costs 10 points; the penalty is capped at 60
      thin_penalty = 5.0 if thin else 0.0   # the existing thin-data
             penalty, same -5 as the confidence thin discount
      LowVar = clamp(100 - penalty - thin_penalty, 0, 100)

    A line the sources agree on scores high; a line they disagree on
    scores low, whatever its probability. Two honest limits, stated
    here so no reader mistakes the formula for a fitted model: (1)
    the batch drivers blend the engine lambda toward the book lambda
    before scoring, so engine-vs-market spread is small by
    construction and the penalty usually bites only when season data
    and the book disagree strongly; (2) story_lam is NOT yet threaded
    through any batch driver (the story selector runs separately), so
    today the spread is over engine + market only — threading the
    story lambda is follow-up work for the story-integration slice,
    not invented here.
    When no lambda is supplied at all, this falls back to the legacy
    raw-probability step (_lowvar_legacy) so old callers keep working.
    """
    lams = [float(x) for x in (engine_lam, story_lam, market_lam)
            if x is not None and float(x) > 0]
    if len(lams) < 2:
        if raw_pct is None:
            return 100.0 - (5.0 if thin else 0.0)
        return float(_lowvar_legacy(raw_pct))
    mean = sum(lams) / len(lams)
    spread = (max(lams) - min(lams)) / mean if mean > 0 else 0.0
    penalty = min(60.0, 100.0 * spread)
    return round(max(0.0, min(100.0, 100.0 - penalty
                               - (5.0 if thin else 0.0))), 1)


def combined_score(calibrated_edge_pts, confidence_pct, data, lowvar,
                   news):
    """Rule-22 combined score (0..100) under v4 + FIX 5 Dec 2026 (D-c/C1).

    calibrated_edge_pts: the CALIBRATED edge in points (from
    calibrated_edge() or calibrated_ev_edge()) — NOT the raw edge.
    confidence_pct: the band-discounted confidence (points).
    data/lowvar/news: the other components (0..100 each).
    Weights: 0.40 Edge + 0.20 Confidence + 0.15 Data + LowVar + 0.10
    News, where LowVar is 0.15 with the Phase 7 flag OFF and 0.00
    with it ON (combined_weights() is the single home — see above).
    Edge is signed (see edge_component); LowVar is
    estimate-uncertainty (see lowvar_component) and is still recorded
    under either flag; under Phase 7 it simply no longer moves the
    total. The combined score is REPORTING-ONLY under Phase 7: it is
    kept on the verdict and the board as a number and decides
    nothing — not the pick (max calibrated Edge among eligible
    candidates, the story breaking ties), not the slip order (Phase 4
    ranks by pattern), not eligibility. With the flag OFF it keeps
    its old role in the pick fallbacks, the pivot targets and the
    slip order, exactly as before.
    Returns (total, breakdown) with breakdown keys edge/confidence/
    data/lowvar/news/total, matching the verdict schema.
    """
    e = edge_component(calibrated_edge_pts)
    w_e, w_c, w_d, w_l, w_n = combined_weights()
    total = (w_e * e + w_c * float(confidence_pct)
             + w_d * float(data) + w_l * float(lowvar)
             + w_n * float(news))
    breakdown = {"edge": round(e, 1), "confidence": round(float(confidence_pct), 1),
                 "data": data, "lowvar": lowvar, "news": news,
                 "total": round(total, 2)}
    return round(total, 2), breakdown


# ── final decision (Amendment A1, 5 Dec 2026: the story selector is
# part of the ENGINE) ──────────────────────────────────────────────
# Pipeline order: engine scores candidates (no pick yet) -> story
# produces its verdict + findings -> this function consumes the story
# input and makes the final pick -> merge/verifier. The story output
# MUST be able to change the pick, not sit beside it.
#
# HANDOFF CONTRACT (both slices build to this exact shape):
#   story_verdict, per fixture, keyed by eventId:
#     {market, outcome, confidence, findings, disagrees}
#     market: the canonical live market NAME (e.g. "Over/Under",
#       "1X2 & Over/Under", "2nd Half - Double Chance") — the same
#       string the engine's candidate carries as market/market_name.
#     outcome: the live outcome string (e.g. "Over 2.5",
#       "Home or Draw", "Yes").
#     confidence: ĉ_story, the story's calibrated confidence (points).
#     findings: [{finding, evidence, source}, ...].
#     disagrees: bool, story market vs the engine's PRE-STORY
#       max-EDGE candidate (computed by the story slice).
#   The story verdict carries no lambda, so LowVar's story_lam stays
#   None until the story slice emits one — see lowvar_component.
#   Drivers load the verdicts from story_verdicts.json in the run
#   folder (STORY_VERDICTS_PATH env override); absent file = engine
#   only, no story input, decision = pre-story pick.
#
# PICK RULE (D-c/C1 as extended by A1): max calibrated Edge among
# eligible lines, EXCEPT a story market within
# STORY_NEAR_TIE_PTS calibrated-edge points of the max-EDGE candidate
# wins the pick (the story breaks value-near-ties; the 5-point bar
# matches the verifier swap rule's bar). The story market must itself
# be pick-eligible (non-Under, not an OR-market "No" complement) to
# win; a story market outside the eligible pool cannot win and is
# recorded as a surviving disagreement.
# PHASE 7 (10 Dec 2026, GOAT_PHASE7_OBJECTIVE=ON): the 50%
# raw-probability floor is GONE — PICK_RAW_PROB_FLOOR (50.0) is
# deleted, not lowered. The Phase 3 gate (calibrated edge > 0)
# replaces it: a leg with a raw chance below 50% can now ship if
# its calibrated edge is above zero and the story picks it.
# Eligibility is now non-Under + not-OR-"No" only; every driver
# that builds decide_pick inputs and goat_merge._dp_eligible apply
# the floor only while the flag is OFF (see their Phase 7 notes).
# PHASE 2 (10 Dec 2026, GOAT_PHASE2_STORY_FIRST=ON): the 5-point bar
# is GONE — the story's market wins outright, however far behind the
# max-EDGE candidate it sits. The story is the pick, not a suggestion.
# Flag OFF = the bar above applies exactly as before. This is cap
# site 2 of 3 (the others are story_selector.py and goat_merge.py).
# STORY_DISAGREES (reconciled with D-d flag-only, unchanged): fires
# when the FINAL pick differs from the story market AFTER the engine
# has consumed the story input. It blocks booking until a re-pick is
# recorded (handled downstream, not here). EXCEPTION (fix round 3,
# F3/C9, flag OFF only): a corners pick vs a non-corners story market
# is an ABSTENTION, not a disagreement — the story has no view on
# corners, so story_disagrees stays False and story_abstains is True
# (see _story_abstains). PHASE 2 (flag ON): the abstention is gone —
# the story can hold a corners view, so a corners pick vs a
# non-corners story market is a genuine disagreement and still fires.
# A corners pick vs a corners story market is a genuine disagreement
# under either flag. With NO story verdict at all, nothing disagrees
# and nothing abstains: story_disagrees and story_abstains are both
# False (fail-closed for a genuinely absent story).
STORY_NEAR_TIE_PTS = 5.0
# NOTE (Phase 7, 10 Dec 2026): PICK_RAW_PROB_FLOOR = 50.0 lived here
# and is DELETED, not lowered — the 50% raw-probability floor is
# gone (the Phase 3 edge gate replaces it). Do not re-add it: a
# leg with raw chance below 50% ships when its calibrated edge is
# above zero and the story picks it. Any lingering reference to a
# 50% floor in a comment is stale unless it names Phase 7.


def _norm_key(s):
    return " ".join(str(s or "").strip().lower().split())


def _candidate_matches_market(cand, market, outcome):
    """True when a candidate is the given (market, outcome): match on
    (market, outcome), on the candidate label, or on "market outcome"
    as one string — all normalised (case/whitespace-insensitive).
    The story slice's `market` is the canonical live market NAME, so
    the (market, outcome) form is the primary match; the label forms
    cover story markets expressed as a pick label ("Over 2.5").
    FIX (review F5, 5 Dec 2026): the story says "BTTS", the engine's
    candidate market is "GG/NG" (Bookie's name). Normalise the
    story name to the engine name before comparing, so a BTTS story
    pick can match its candidate in every driver — not only in batch
    4, where it matched by accident through the "BTTS Yes" label
    fallback. The map in story_selector.ENGINE_MARKET_FOR_STORY now
    emits "GG/NG" too; this alias covers verdicts recorded before
    that change. This is the comparison _story_matches uses; the
    Phase 3 fall-through walks several (market, outcome) pairs from
    one verdict, so the pair is a parameter here instead of being
    read off the verdict."""
    _STORY_MARKET_ALIASES = {"btts": "gg/ng"}
    sm, so = _norm_key(market), _norm_key(outcome)
    sm = _STORY_MARKET_ALIASES.get(sm, sm)
    cm, co = _norm_key(cand.get("market") or cand.get("market_name")), _norm_key(cand.get("outcome"))
    cm = _STORY_MARKET_ALIASES.get(cm, cm)
    cl = _norm_key(cand.get("label"))
    if sm and so and cm == sm and co == so:
        return True
    if sm and cl and (cl == sm or cl == (sm + " " + so).strip() or cl == (so + " " + sm).strip()):
        return True
    if sm and so and cl == (sm + " " + so).strip():
        return True
    return False


def _story_matches(cand, story_verdict):
    """True when a candidate is the story verdict's market: match on
    (market, outcome), on the candidate label, or on "market outcome"
    as one string — all normalised (case/whitespace-insensitive).
    The story slice's `market` is the canonical live market NAME, so
    the (market, outcome) form is the primary match; the label forms
    cover story markets expressed as a pick label ("Over 2.5")."""
    if not story_verdict:
        return False
    return _candidate_matches_market(
        cand, story_verdict.get("market"), story_verdict.get("outcome"))


def _story_markets_in_order(story_verdict):
    """Ordered story markets the Phase 3 fall-through walks, from the
    story handoff's story_markets list (Phase 3, story order — best
    leg per story first). Old verdicts carry no list: fall back to
    the single top-story market, so the walk is the old single
    lookup. Returns a list of dicts {story, market, outcome};
    entries with no market/outcome are dropped."""
    if not story_verdict:
        return []
    entries = story_verdict.get("story_markets")
    if isinstance(entries, list) and entries:
        out = []
        for e in entries:
            if isinstance(e, dict) and e.get("market") and e.get("outcome"):
                out.append({"story": e.get("story"),
                            "market": e.get("market"),
                            "outcome": e.get("outcome")})
        if out:
            return out
    market = story_verdict.get("market")
    outcome = story_verdict.get("outcome")
    if market and outcome:
        return [{"story": story_verdict.get("story"),
                 "market": market, "outcome": outcome}]
    return []


def _goat_merge_sibling():
    """goat_merge loaded by explicit file path from beside this module.

    FIX (fix round 3, F3): the corners-abstention check needs the
    canonical family inference, whose single home is
    goat_merge._infer_family — the SAME helper the merge uses for its
    own abstention rule, so the two sites cannot disagree. A bare
    ``import goat_merge`` is wrong here twice over: this module is
    stdlib-only with no imports at all (goat_merge itself documents
    that as the no-circular-import invariant), and tier1_ratings puts
    the LIVE files dir first on sys.path, so a bare import could
    resolve to the live goat_merge — which has no _infer_family at
    all. This loader reads the sibling file directly (the same
    staging-first pattern slip_builder._goat_scoring_sibling uses
    for the mirror hazard) and verifies by __file__; a missing
    sibling fails closed (None) instead of importing a wrong copy.
    The module is stdlib-only and pure, so loading it under its own
    name here is side-effect free. Cached after the first load.
    """
    cached = getattr(_goat_merge_sibling, "_mod", None)
    if cached is not None:
        return cached
    import importlib.util
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "goat_merge.py")
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location(
        "goat_merge_sibling", path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if os.path.dirname(os.path.abspath(mod.__file__)) != here:
        return None
    _goat_merge_sibling._mod = mod
    return mod


def _story_abstains(pick, story_verdict):
    """True when the story ABSTAINS on the pick (fix round 3, F3/C9):
    the pick's canonical family is corners and the story verdict's
    market family is NOT corners. The story prices corner legs from
    a separate count model but never selects one (see goat_merge
    _resolve_story: 0 corner picks in 533 story picks over three
    days), so a corners pick "disagreeing" with a goals-model story
    pick is disagreeing about a question the story never answered:
    an abstention, not a disagreement, and it must not set
    story_disagrees. Family inference is goat_merge._infer_family
    (loaded from the sibling file — see _goat_merge_sibling), the
    SAME helper the merge uses, so the two sites cannot disagree.
    A corners story pick is a genuine disagreement (no abstention);
    an unmappable story market (family None) is not corners, so it
    abstains like any other non-corners story market. With no story
    verdict, or no pick, there is nothing to abstain on: False.
    Fail-closed: when the sibling cannot be loaded, no abstention
    is claimed and the disagreement stands (the D-d block is
    unchanged).
    PHASE 2 (10 Dec 2026): while GOAT_PHASE2_STORY_FIRST is ON this
    corners-specific abstention is GONE — the story can hold a
    corners view, so a corners pick vs a non-corners story market is
    a genuine disagreement (this function returns False and the
    disagreement stands). The no-verdict / no-pick guards above are
    NOT gated: a genuinely absent story still abstains on nothing
    and disagrees with nothing."""
    if not pick or not story_verdict:
        return False
    if phase2_story_first():
        return False
    _gm = _goat_merge_sibling()
    if _gm is None:
        return False
    pick_fam = _gm._infer_family(
        pick.get("market") or pick.get("market_name") or "",
        pick.get("outcome") or "")
    if pick_fam != "corners":
        return False
    story_fam = _gm._infer_family(
        story_verdict.get("market") or "",
        story_verdict.get("outcome") or "")
    return story_fam != "corners"


def _decide_pick_gated(cands, story_verdict):
    """decide_pick with the Phase 3 flag ON (see decide_pick).

    The pool is gated FIRST at calibrated edge > 0 across all
    acquired markets; the story then picks from the survivors.
    F-308 (11 Dec 2026): among the story-aligned gated candidates
    the MAX calibrated edge wins — the walk no longer stops at the
    first story-order entry. The fixed arbitration sequence let
    whichever family the story order tried first (on 11 Dec the
    "Or Over" composites, 37/139 selections) win over higher-edge
    story-aligned markets priced for the same fixture (median
    best-vs-chosen edge gap 5.8 points). Story order now only
    breaks exact edge/raw-probability ties. Every story entry is
    recorded: matched entries with their edge (the winner flagged
    chosen), failed entries with WHY they failed (edge at or below
    0, or no eligible candidate), so the choice is auditable. If no story market is gated, the
    NO pick ships (F-331 story gate) — the story had no gated
    market, so there is nothing story-aligned to fall through to,
    and a non-story max-EDGE pick must not stand in its place.
    If the gated pool is empty
    there is no pick at all: the rule-21 fallback must NOT rescue an
    ungated pick while the flag is ON. The 50% raw-probability floor
    does NOT apply here while GOAT_PHASE7_OBJECTIVE is ON (Phase 7
    removes it — the pool is then the floor-free eligible
    candidates, non-Under and not OR-"No" only, which the drivers
    and goat_merge._dp_eligible build); with the Phase 7 flag OFF
    the floor still applies exactly as before."""
    pool = [c for c in cands if c.get("eligible")]
    # Phase 8 (F-301): the gate applies the F-250 "Or Under" rule
    # itself, not only through the "eligible" flag — a driver-built
    # list can mark an Or Under combo eligible (the 9 Dec batch-4
    # driver did exactly that), and the gate must not let it through
    # on a stale flag. The merge recomputes eligibility, so on
    # merge-time lists this drops nothing; on driver-direct lists it
    # is the backstop. This function runs only while
    # GOAT_PHASE3_EDGE_GATE is ON, so the filter is flag-gated by
    # construction.
    pool = [c for c in pool
            if not is_or_under_market(_cand_market(c), c.get("outcome"))]
    gated = [c for c in pool if edge_gate_passes(float(c["edge"]))]
    if not gated:
        if not pool:
            # Phase 7 flag ON: the 50% floor is gone, so "no eligible
            # candidate" means no non-Under, non-OR candidate at all.
            # Flag OFF: the old floor wording, byte-identical.
            reason = (("no eligible candidate (no non-Under, non-OR "
                       "candidate priced); the edge gate does not "
                       "rescue an ungated pick (Phase 3)")
                      if phase7_objective() else
                      ("no eligible candidate (none cleared the 50% "
                       "raw-probability floor); the edge gate does not "
                       "rescue an ungated pick (Phase 3)"))
        elif story_verdict is None:
            # No story input (the early driver's F8 gap): the gate
            # still applies, but "story-aligned" would be a lie —
            # no story was consulted.
            reason = ("no market with positive edge "
                      "(%d eligible candidates, all at or below 0; "
                      "%d priced in total)"
                      % (len(pool), len(cands)))
        else:
            reason = ("no story-aligned market with positive edge "
                      "(%d eligible candidates, all at or below 0; "
                      "%d priced in total)"
                      % (len(pool), len(cands)))
        return {"pick": None, "pre_story_pick": None,
                "pre_story_edge": None, "final_edge": None,
                "story_applied": False, "story_candidate_found": False,
                "story_disagrees": False, "story_abstains": False,
                "fallback_used": False, "reason": reason,
                "story_fallthrough": [], "story_market_used": None,
                "gated_pool_size": 0,
                "no_bet_reason_code": "no_positive_edge"}
    ungated = [c for c in pool
               if not edge_gate_passes(float(c["edge"]))]
    pre = max(gated, key=lambda c: (float(c["edge"]), float(c["raw_prob"])))
    pick = pre
    story_candidate = None
    story_market_used = None
    fallthrough = []
    if story_verdict:
        # F-308: evaluate EVERY story entry, then take the max-edge
        # gated match (story order breaks ties only).
        _matches = []
        for _idx, entry in enumerate(_story_markets_in_order(story_verdict)):
            hit = next((c for c in gated
                        if _candidate_matches_market(
                            c, entry["market"], entry["outcome"])), None)
            if hit is not None:
                rec = dict(entry, matched=True,
                           edge=round(float(hit["edge"]), 1))
                fallthrough.append(rec)
                _matches.append((float(hit["edge"]),
                                 float(hit.get("raw_prob") or 0.0),
                                 -_idx, hit, entry, rec))
                continue
            blocked = next((c for c in ungated
                            if _candidate_matches_market(
                                c, entry["market"], entry["outcome"])), None)
            if blocked is not None:
                fallthrough.append(dict(
                    entry, matched=False,
                    reason="edge %+.1f at or below 0 (Phase 3 gate)"
                           % float(blocked["edge"])))
            else:
                fallthrough.append(dict(
                    entry, matched=False,
                    reason="no eligible candidate for this market"))
        if _matches:
            _best = max(_matches, key=lambda t: (t[0], t[1], t[2]))
            story_candidate = _best[3]
            story_market_used = _best[4]
            _best[5]["chosen"] = True
    if story_verdict and story_candidate is None:
        # F-331 story gate (Peter 11 Dec 21:26 WAT): selections are
        # story-directed only. No story-aligned market cleared the
        # edge gate, so NO pick ships — the old max-EDGE non-story
        # fallback is gone. Honest No bet, disagreement truthful.
        return {"pick": None, "pre_story_pick": pre,
                "pre_story_edge": round(float(pre["edge"]), 1),
                "final_edge": None,
                "story_applied": False,
                "story_candidate_found": False,
                "story_disagrees": True, "story_abstains": False,
                "fallback_used": False,
                "reason": ("story gate: no story-aligned market with "
                           "positive edge (%d story market(s) tried); "
                           "non-story max-EDGE pick does not ship "
                           "(F-331)" % len(fallthrough)),
                "story_fallthrough": fallthrough,
                "story_market_used": None,
                "gated_pool_size": len(gated),
                "no_bet_reason_code": "story_value_conflict"}
    story_applied = False
    if story_candidate is not None:
        pick = story_candidate
        story_applied = (pick is not pre)
    # Disagreement is against the EFFECTIVE story (the one that
    # supplied the pick), not the top story: a fall-through pick
    # agrees with the story order that produced it. A pick from a
    # later story is not a disagreement with the story.
    if story_market_used is not None:
        eff_verdict = dict(story_verdict)
        eff_verdict["market"] = story_market_used["market"]
        eff_verdict["outcome"] = story_market_used["outcome"]
    else:
        eff_verdict = story_verdict
    if story_verdict:
        story_disagrees = not _candidate_matches_market(
            pick, eff_verdict.get("market"), eff_verdict.get("outcome"))
        story_abstains = _story_abstains(pick, eff_verdict)
        if story_abstains:
            story_disagrees = False
    else:
        story_disagrees = False
        story_abstains = False
    if story_candidate is not None and story_applied:
        reason = ("story market %s %s wins (Phase 3: %s story; edge "
                  "%+.1f vs max-EDGE gated %+.1f; max edge among "
                  "%d story market(s) evaluated, F-308)" % (story_market_used["market"],
                              story_market_used["outcome"],
                              story_market_used["story"],
                              float(pick["edge"]), float(pre["edge"]),
                              len(fallthrough)))
    elif story_candidate is not None:
        reason = ("story market %s %s is the max-EDGE gated pick; "
                  "story pick stands" % (story_market_used["market"],
                                         story_market_used["outcome"]))
    elif story_verdict:
        reason = ("no story market is a gated candidate (%d story "
                  "market(s) tried); max-EDGE gated pick stands"
                  % len(fallthrough))
    else:
        reason = "max-EDGE among gated candidates (no story input)"
    return {"pick": pick, "pre_story_pick": pre,
            "pre_story_edge": round(float(pre["edge"]), 1),
            "final_edge": round(float(pick["edge"]), 1),
            "story_applied": story_applied,
            "story_candidate_found": story_candidate is not None,
            "story_disagrees": story_disagrees,
            "story_abstains": story_abstains,
            "fallback_used": False, "reason": reason,
            "story_fallthrough": fallthrough,
            "story_market_used": story_market_used,
            "gated_pool_size": len(gated),
            "no_bet_reason_code": None}


def decide_pick(cands, story_verdict=None):
    """Final engine decision (A1). cands: scored candidates, each a
    dict with edge (calibrated edge, points), raw_prob (percent),
    eligible (bool: non-Under-direction and not an OR-market "No"
    complement — and, with the Phase 7 flag OFF only, raw_prob >=
    50%; with GOAT_PHASE7_OBJECTIVE ON the 50% floor is gone and
    eligibility is the Under/OR parts alone), plus market/outcome/
    label for story matching, and ref (the driver's own candidate
    dict, carried through untouched). story_verdict: the A1 handoff
    dict or None.
    Returns a dict: pick (the winning candidate dict), pre_story_pick
    (the max-EDGE eligible candidate before the story input),
    pre_story_edge, final_edge, story_applied (the story changed the
    pick), story_candidate_found (the story market was an eligible
    candidate), story_disagrees (final pick != story market, after
    consumption — False when the story abstains, see below),
    story_abstains (fix round 3, F3: True when the pick is corners
    and the story market is not corners — the story has no view on
    corners, so there is no disagreement to record; Phase 2 flag ON:
    always False — the corners abstention is gone and a corners pick
    vs a non-corners story market is a genuine disagreement),
    fallback_used
    (no candidate was eligible, so the pick is the max-EDGE line
    over all candidates — rule 21; with the Phase 7 flag OFF the
    reason is the 50% floor, with it ON the reason is that no
    non-Under, non-OR candidate existed), reason (one line,
    auditable).
    The combined score plays no part here: it is kept for reporting
    only under Phase 7 (with the flag OFF it keeps its old role in
    the pick fallbacks, the pivot targets and the slip order).
    Phase 3 (10 Dec 2026, GOAT_PHASE3_EDGE_GATE ON): the pool is
    gated FIRST at calibrated edge > 0 — see _decide_pick_gated.
    The return then also carries story_fallthrough (tried story
    markets with outcomes), story_market_used (the story entry that
    supplied the pick, or None), gated_pool_size, and
    no_bet_reason_code ("no_positive_edge" when no pick ships,
    None when one does). story_disagrees is computed against the
    EFFECTIVE story (the one that supplied the pick).
    Phase 4 (10 Dec 2026, GOAT_PHASE4_PRICE_BLIND_RANKING ON): the
    return also carries pattern_score — the price-blind pattern
    strength of the winning leg (0..1, or None when no leg / no
    story inputs exist to form one honestly). It is evidence only:
    it never changes the pick. Flag OFF: the key is absent."""
    if not cands:
        decision = {"pick": None, "pre_story_pick": None, "pre_story_edge": None,
                    "final_edge": None, "story_applied": False,
                    "story_candidate_found": False, "story_disagrees": False,
                    "story_abstains": False,
                    "fallback_used": False, "reason": "no candidates priced"}
        if phase4_price_blind_ranking():
            # No leg, so no pattern to score — recorded as None,
            # never a zero-filled guess.
            decision["pattern_score"] = None
        return decision
    if phase3_edge_gate():
        decision = _decide_pick_gated(cands, story_verdict)
        if phase4_price_blind_ranking():
            decision["pattern_score"] = pattern_score_for_pick(
                decision.get("pick"), story_verdict, cands)
        return decision
    pool = [c for c in cands if c.get("eligible")]
    if phase2_story_first():
        # Phase 8 (F-301): the pick applies the F-250 "Or Under"
        # rule itself — an Or Under combo must never be the pre-story
        # max-EDGE pick or the story candidate on a stale driver
        # "eligible" flag. The merge recomputes eligibility, so on
        # merge-time lists this drops nothing; on driver-direct lists
        # it is the backstop. Flag OFF: the pool is exactly as before.
        pool = [c for c in pool
                if not is_or_under_market(_cand_market(c),
                                          c.get("outcome"))]
    fallback_used = False
    if not pool:
        if phase2_story_first():
            # Phase 8 (F-301): the rule-21 fallback must not rescue
            # an Or Under pick. The old fallback takes max-EDGE over
            # ALL candidates, eligibility ignored, so a fixture whose
            # only high-edge candidate is an Or Under combo would ship
            # it. Under the story-first flags the fallback pool is
            # filtered the same way, and when nothing non-Under is
            # left there is no pick at all (the drivers write the
            # No-bet path; no_bet_reason_code stays None so the
            # drivers' permitted-code fallbacks apply — this is not
            # an edge-gate outcome, so it must not wear the gate's
            # code). Flag OFF: the fallback is exactly as before.
            rescued = [c for c in cands
                       if not is_or_under_market(_cand_market(c),
                                                 c.get("outcome"))]
            if not rescued:
                return {"pick": None, "pre_story_pick": None,
                        "pre_story_edge": None, "final_edge": None,
                        "story_applied": False,
                        "story_candidate_found": False,
                        "story_disagrees": False,
                        "story_abstains": False,
                        "fallback_used": False,
                        "reason": ("no non-Under-direction candidate "
                                   "(rule 17: every priced candidate is "
                                   "Under-direction or an Or Under combo); "
                                   "no pick ships under the story-first "
                                   "flags"),
                        "story_fallthrough": [],
                        "story_market_used": None, "gated_pool_size": 0,
                        "no_bet_reason_code": None}
            pool = rescued
            fallback_used = True
        else:
            pool = list(cands)
            fallback_used = True
    pre = max(pool, key=lambda c: (float(c["edge"]), float(c["raw_prob"])))
    pick = pre
    story_candidate = None
    story_applied = False
    if story_verdict:
        for c in pool:
            if _story_matches(c, story_verdict):
                story_candidate = c
                break
        # Phase 2 (10 Dec 2026): while GOAT_PHASE2_STORY_FIRST is ON
        # the near-tie bar is gone — the story's market wins outright,
        # however far behind the max-EDGE candidate it sits. Flag OFF
        # = the 5-point bar applies exactly as before. This is cap
        # site 2 of 3 (story_selector.py, goat_merge.py are the
        # others, owned by other Phase 2 pieces).
        if story_candidate is not None and (
                phase2_story_first()
                or float(story_candidate["edge"]) >= float(pre["edge"]) - STORY_NEAR_TIE_PTS):
            pick = story_candidate
            story_applied = (pick is not pre)
    if story_verdict:
        story_disagrees = not _story_matches(pick, story_verdict)
        # FIX (fix round 3, F3): a corners pick vs a non-corners story
        # market is an abstention, not a disagreement — the story has
        # no view on corners, so story_disagrees must not fire.
        # Phase 2 (flag ON): _story_abstains returns False, so the
        # abstention is gone and the disagreement stands.
        story_abstains = _story_abstains(pick, story_verdict)
        if story_abstains:
            story_disagrees = False
    else:
        story_disagrees = False
        story_abstains = False
    if story_verdict and story_candidate is None:
        reason = ("story market %s %s not an eligible candidate; "
                  "pre-story max-EDGE pick stands"
                  % (story_verdict.get("market"), story_verdict.get("outcome")))
    elif story_applied:
        if phase2_story_first():
            reason = ("story market %s %s wins outright (Phase 2: no "
                      "near-tie bar; edge %+.1f vs max-EDGE %+.1f)"
                      % (story_verdict.get("market"), story_verdict.get("outcome"),
                         float(pick["edge"]), float(pre["edge"])))
        else:
            reason = ("story market %s %s within %.1f pts of max-EDGE "
                      "(edge %+.1f vs %+.1f); story breaks the near-tie"
                      % (story_verdict.get("market"), story_verdict.get("outcome"),
                         STORY_NEAR_TIE_PTS, float(pick["edge"]), float(pre["edge"])))
    elif story_verdict:
        if phase2_story_first():
            reason = ("story market is the max-EDGE pick; max-EDGE pick "
                      "stands")
        else:
            reason = ("story market within %.1f pts not met or story market "
                      "is the max-EDGE pick; max-EDGE pick stands"
                      % STORY_NEAR_TIE_PTS)
    elif fallback_used:
        # Phase 7 flag ON: the 50% floor is gone, so the fallback
        # means no non-Under, non-OR candidate existed. Flag OFF:
        # the old floor wording, byte-identical.
        reason = (("no eligible candidate (no non-Under, non-OR "
                   "candidate); max-EDGE over all candidates (rule 21)")
                  if phase7_objective() else
                  "no candidate cleared the 50% raw-probability floor; "
                  "max-EDGE over all candidates (rule 21)")
    else:
        reason = (("max-EDGE among eligible candidates (no story input)")
                  if phase7_objective() else
                  "max-EDGE among raw_prob >= 50% (no story input)")
    decision = {"pick": pick, "pre_story_pick": pre,
                "pre_story_edge": round(float(pre["edge"]), 1),
                "final_edge": round(float(pick["edge"]), 1),
                "story_applied": story_applied,
                "story_candidate_found": story_candidate is not None,
                "story_disagrees": story_disagrees,
                "story_abstains": story_abstains,
                "fallback_used": fallback_used, "reason": reason}
    if phase4_price_blind_ranking():
        # Phase 4: the price-blind pattern score of the winning leg,
        # recorded as evidence only — it never changed this pick.
        decision["pattern_score"] = pattern_score_for_pick(
            pick, story_verdict, cands)
    return decision


def final_story_flags(pick, story_verdict, story_applied_before=False,
                      pivoted=False):
    """Story flags for the FINAL pick (review F2, 5 Dec 2026).

    ``decide_pick`` records its flags for the pick it chose, but the
    old rule-18 pivot in the batch drivers runs AFTER it and can
    replace the pick — the verdict then claimed the story decided a
    pick it never saw. Call this after any pivot with the final pick
    (a dict with market/market_name, outcome and label, as
    ``decide_pick`` takes) and use its return values on the verdict.

    ``story_disagrees`` is recomputed from the final pick alone:
    True exactly when the final pick's market is not the story's
    market — EXCEPT the corners abstention (fix round 3, F3, flag OFF
    only): when the final pick is corners and the story market is not
    corners, the story abstains, so story_disagrees is False and the
    third return value, ``story_abstains``, is True. Phase 2 (flag
    ON): the abstention is gone — a corners pick vs a non-corners
    story market is a genuine disagreement. A corners pick vs a
    corners story market is a genuine disagreement and still fires
    under either flag.
    ``story_applied`` stays True only when the story actually
    drove the final pick: the final pick is the story market AND the
    story won it in ``decide_pick`` (via the near-tie rule, or
    outright under Phase 2) AND no pivot
    replaced that pick afterwards. A pivot that happens to land on the
    story market records applied=False (the pivot put it there, not
    the story) with disagrees=False (the final pick agrees with the
    story). With no story verdict all three flags are False.

    Returns (story_applied, story_disagrees, story_abstains).
    """
    if not story_verdict:
        return False, False, False
    matches = _story_matches(pick, story_verdict)
    story_abstains = _story_abstains(pick, story_verdict)
    story_disagrees = (not matches) and not story_abstains
    story_applied = bool(matches and story_applied_before and not pivoted)
    return story_applied, story_disagrees, story_abstains


def score_from_raw(raw_pct, implied_pct, data, news, corner=False,
                   extra_discount_pts=0.0, ev=None):
    """Convenience: the full v4 scoring of one candidate from its raw
    probability and margin-removed implied probability.

    ev: None for a plain market, or a dict {p_win, book_odds,
    p_draw, p_push, kind} for a refund-bearing market (the EV edge
    is then the raw edge and the calibrated EV edge the score edge).
    Returns a dict with raw_edge, calibrated_edge, confidence,
    gate_passes, total and breakdown — every v4 number for the
    candidate from one call, so a caller cannot mix a raw gate with
    a calibrated score or vice versa.
    """
    if ev is None:
        re_ = raw_edge(raw_pct, implied_pct)
        ce = calibrated_edge(
            confidence_from_raw(raw_pct, implied_pct, corner,
                                extra_discount_pts), implied_pct)
    else:
        kind = ev.get("kind", "dnb")
        if ev.get("fair_odds") is not None:
            fair = ev["fair_odds"]
        elif kind == "dnb":
            fair = fair_dnb_odds(ev["p_win"], ev["p_draw"])
        elif kind == "dc":
            fair = fair_dc_odds(ev["p_win"])
        elif kind == "ah":
            fair = 1.0 / (ev["p_win"] + 0.5 * ev.get("p_push", 0.0))
        else:
            raise ValueError("score_from_raw: unknown ev kind %r" % (kind,))
        re_ = ev_edge(ev["p_win"], ev["book_odds"], fair)
        discount = (float(raw_pct)
                    - confidence_from_raw(raw_pct, implied_pct, corner,
                                          extra_discount_pts))
        ce = calibrated_ev_edge(ev["p_win"], ev["book_odds"], discount,
                                p_draw=ev.get("p_draw"),
                                p_push=ev.get("p_push", 0.0),
                                kind=ev.get("kind", "dnb"))
    conf = confidence_from_raw(raw_pct, implied_pct, corner,
                               extra_discount_pts)
    total, breakdown = combined_score(ce, conf, data,
                                      lowvar_component(raw_pct), news)
    return {"raw_edge": round(re_, 1), "calibrated_edge": round(ce, 1),
            "confidence": round(conf, 1),
            "gate_passes": value_gate_passes(re_),
            "total": total, "breakdown": breakdown}
