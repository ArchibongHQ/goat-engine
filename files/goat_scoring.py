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

# Plan SS15 interim calibration map: (low, high, label, discount_pts).
# Bands are implied-probability bands; discounts are the points by
# which stated confidence is discounted before slip ranking. The 80%+
# band is an extension beyond the interim map (no discount defined
# there yet) — the scoring convention, inherited from the 1/2 Dec
# batch scripts, is to use 12 there.
# Weekly review 1–5 Dec 2026 (item 5, Peter-approved 6 Dec 2026):
# 70–80% 12 -> 7 (raw is calibrated at short odds, the discount
# over-corrected); 20–30% 18 -> 23; 30–40% 15 -> 20 (raw over-claims
# at long odds). All other bands unchanged. The 80%+ row stays 12.
PLAN_BANDS = [
    (0.00, 0.10, "0-10%", 33),
    (0.10, 0.20, "10-20%", 23),
    (0.20, 0.30, "20-30%", 23),
    (0.30, 0.40, "30-40%", 20),
    (0.40, 0.50, "40-50%", 11),
    (0.50, 0.60, "50-60%", 11),
    (0.60, 0.70, "60-70%", 9),
    (0.70, 0.80, "70-80%", 7),
    (0.80, 1.0001, "80%+", 12),  # extension: no row above 80% in the
    # interim map; 12 applied and flagged (unchanged by the weekly
    # review recalibration — it is no longer the highest defined
    # discount, just the standing convention for the 80%+ band).
]

VALUE_GATE_THRESHOLD = 3.0  # +3 bar for the value gate (v4); the three
# AH pivot gates pass a calibrated edge at this same bar — see
# value_gate_passes() for the deliberate exception.
PIVOT_FALLBACK_VALUE_FLOOR = -5.0  # rule-18 pivot fallback landing must
# clear this CALIBRATED value edge (FIX G1a, 5 Dec 2026): a fallback
# landing below it is refused and the decide_pick pick stands. This
# floor is part of the PIVOT rule, NOT slip eligibility — the weekly
# review (6 Dec 2026, item 2) moved the SLIP floor to 0.0 while this
# stays at -5.0 (item 12: pivot rule unchanged). Do not "align" the
# two floors; they are different rules that happen to have shared a
# value before 6 Dec 2026.
EDGE_CLIP = 20.0            # Edge component half-range: calibrated edge
                            # in [-20, +20] maps linearly to [0, 100]
                            # (FIX 5 Dec 2026 D-c/C1, signed — was [0, 20] x5)
CORNER_DISCOUNT = 4.0       # corner picks: a further -4 on confidence
THIN_DISCOUNT = 0.0         # NE28 (F4): data-thin fixtures USED to take
                            # a further -5 on confidence. Weekly review
                            # 1–5 Dec 2026 (item 6, Peter-approved
                            # 6 Dec 2026): thin and rich picks perform
                            # the same (ROI -4.8% vs -4.3%), so the
                            # discount is dropped — set to 0.0, term
                            # kept so every call site and the verifier's
                            # recompute stay in sync. The thin_data
                            # FLAG and all flag plumbing stay intact.
CUP_DISCOUNT = 5.0          # Weekly review item 4 (6 Dec 2026):
                            # -5 confidence on team-total and
                            # double-chance banker picks (odds < 1.30)
                            # in domestic-cup fixtures. Applied ONLY via
                            # confidence_from_raw(cup=True) — never inline.
CONFIDENCE_CAP = 80.0       # Weekly review item 5 (6 Dec 2026): stated
                            # confidence is capped at 80% until the
                            # fitted model lands — the 80%+ band
                            # over-claims by 10 points (ROI -10.7%).
CORNERS_MIN_RAW_EDGE = 8.0  # Weekly review item 1 (6 Dec 2026):
                            # corners lean-only — no corners pick is
                            # selected unless its RAW edge is >= +8.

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


def band_gap(implied_pct):
    """Band discount (points) for a margin-removed implied probability
    in PERCENT (0..100). Single definition of the SS15 interim map.

    A fraction (0..1) passed by mistake lands in the 0-10% band and
    returns 33 — the tests pin the percent unit at the boundaries, so
    a unit error is caught, not silently absorbed.
    """
    imp = float(implied_pct)
    for low, high, _label, discount in PLAN_BANDS:
        if low * 100 <= imp < high * 100:
            return discount
    return PLAN_BANDS[-1][3]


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
    components — band_gap(implied) + the thin-data discount (0
    since the weekly-review fix round dropped it, item 5, 6 Dec
    2026) when the verdict is thin — because the confidence basis
    is P(win) of the favoured side, which the verdict does not
    record: the old discount (raw_prob - confidence) counted the
    not-lose-to-win basis change as a discount and overstated it
    by up to ~27pts (a real DC line at -19.8 recomputed as -53.5). The weather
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
        # Weekly review item 4 (6 Dec 2026): a DC cup banker was
        # discounted -5 by the driver, so the recompute must apply
        # it to the discount too, or a DC cup banker recomputes
        # 5pts high.
        if is_cup_banker_pick(verdict.get("league"),
                              verdict.get("market")
                              or verdict.get("market_name"),
                              odds):
            discount += CUP_DISCOUNT
        # Fix round (6 Dec 2026, review C2): the 80 cap (item 5) makes
        # the true discount raw_prob - 80 whenever the cap binds, which
        # is LARGER than the component sum above (the components
        # rebuild the discount the driver applied BEFORE the cap).
        # A capped DC pick recomputed +9.2pts high without this floor
        # (raw 95, imp 75, odds 1.15, conf 80: +1.2 vs the driver's
        # -8.0). The max binds only when the cap binds: below the cap,
        # raw_prob - 80 is below the component sum (the confidence is
        # above 80 only via the cap), so uncapped picks are untouched.
        discount = max(discount, raw_prob - CONFIDENCE_CAP)
        return calibrated_ev_edge(raw_prob / 100.0, odds,
                                  discount, kind="dc")
    if family == "asian_handicap":
        return None
    imp = _implied_pct(verdict.get("implied_prob"))
    if imp is None:
        return None
    return calibrated_edge(conf, imp)


# ── domestic-cup detector (weekly review item 4, 6 Dec 2026) ─────
# Six of the week's worst misses are domestic cups: favourites rest
# players, so "the favourite will score" is far less certain than
# league form implies. The detector is a small explicit keyword list
# over the normalised league name — not a heuristic. The seven named
# competitions are the review §8(a) evidence; the generic words cover
# other domestic cups named the same way (FA Cup, Turkiye Kupasi,
# League Cup, Coupe de France, EFL Trophy). International
# competitions whose names contain "cup" do NOT match — see
# INTERNATIONAL_CUP_MARKERS below (fix round, 6 Dec 2026, review M5).

DOMESTIC_CUP_KEYWORDS = (
    # Review §8(a) evidence, verbatim:
    "coppa italia", "copa del rey", "knvb beker", "czech cup",
    "dbu pokalen", "beker van belgie", "dfb pokal",
    # Generic domestic-cup naming:
    "fa cup", "league cup", "cup", "copa", "coppa", "pokal", "beker",
    "kupa", "cupa", "taça", "taca", "coupe", "trophy", "trophée",
)

# Fix round (6 Dec 2026, review M5): international competitions
# whose names contain "cup" are NOT domestic cups — they must not
# take the -5 (CAF Confederations Cup, CONCACAF Caribbean Cup, FIFA
# World Cup Women Qualification, U21 Premier League International
# Cup all matched the keyword list before this exclusion).
# Decision 5 (6 Dec 2026, review N2): the denylist was incomplete
# for future competitions — Copa Libertadores, Copa América, AFC Cup
# and UEFA Super Cup all false-positived as domestic cups, so they
# are named here, plus a confederation catch-all (any competition
# run by a continental body is international, never domestic).
INTERNATIONAL_CUP_MARKERS = (
    "caf confederations", "concacaf", "fifa", "world cup",
    "international cup",
    # Named international cups (Decision 5):
    "libertadores", "sudamericana",
    "copa américa", "copa america",
    "afc cup", "uefa super cup",
    # Catch-all: continental confederation competitions.
    "conmebol", "uefa", "caf", "afc", "ofc",
)

CUP_BANKER_MAX_ODDS = 1.30  # item 4 bites only on banker picks < 1.30.

_TEAM_TOTAL_MARKETS = (
    "home o/u", "away o/u", "home team total", "away team total",
    "team total",
)


def _norm_text(value):
    return str(value or "").strip().lower()


def is_domestic_cup(league_name):
    """True when the league name is a domestic-cup competition.

    The verdict carries the league name (verdict["league"]); the
    batch drivers pass it through is_cup_banker_pick() at the
    confidence call site. Case-insensitive substring match on the
    keyword list above, EXCEPT leagues carrying an international
    marker (INTERNATIONAL_CUP_MARKERS) — a World Cup qualifier or a
    CAF/CONCACAF cup is not a domestic cup, even though its name
    contains "cup"."""
    league = _norm_text(league_name)
    if not league:
        return False
    if any(marker in league for marker in INTERNATIONAL_CUP_MARKERS):
        return False
    return any(kw in league for kw in DOMESTIC_CUP_KEYWORDS)


def _is_team_total_market(market):
    """Team-total goals market (Home/Away O/U, Team Total), excluding
    corners team totals ("Home Team Total Corners" is corners, not a
    goals team total — the corners check comes first, mirroring
    goat_merge._infer_family)."""
    m = _norm_text(market)
    if not m or "corner" in m:
        return False
    return any(t in m for t in _TEAM_TOTAL_MARKETS)


def _is_double_chance_market(market):
    # Fix round (6 Dec 2026, review M5): endswith, not substring —
    # "Double Chance & Total" is a result-and-totals combo priced as
    # a joint probability, not a DC banker, so it must not take the
    # cup discount.
    return _norm_text(market).endswith("double chance")


def is_cup_banker_pick(league_name, market, odds):
    """True when the pick takes the item-4 cup discount: a team-total
    or double-chance banker pick (odds < 1.30) in a domestic-cup
    fixture. The caller passes the result as cup=... to
    confidence_from_raw — the discount itself lives only there."""
    try:
        o = float(odds)
    except (TypeError, ValueError):
        return False
    if o >= CUP_BANKER_MAX_ODDS:
        return False
    if not is_domestic_cup(league_name):
        return False
    return (_is_team_total_market(market)
            or _is_double_chance_market(market))


# ── confidence: the discount is applied here, and only here ──────────

def confidence_from_raw(raw_pct, implied_pct, corner=False,
                        extra_discount_pts=0.0, thin=False, cup=False):
    """Band-discounted confidence (points) from a raw probability:
    raw - band_gap(implied) - (4 if corner) - (5 if thin) - extras.
    This is the ONE place the band gap, the corner -4 and the thin-data
    -5 are subtracted. NE28 (F4, 2 Dec 2026): the thin-data -5 discount
    used to be applied in some batch drivers and not others (the Dec 2
    board has 26 thin picks with it and 49 without), so every engine
    path must call this function with thin=... and never subtract 5
    inline. cup: True for a team-total / double-chance banker pick (odds
    < 1.30) in a domestic-cup fixture — the caller computes it with
    is_cup_banker_pick(league, market, odds) and passes it here.
    The 80 cap (weekly review item 5) applies last: stated
    confidence never exceeds 80 until the fitted model lands.
    calibrated_edge() takes this output and subtracts nothing
    further; value_gate_passes() never takes it as an argument — the
    gate takes an edge in points, and the three AH pivot gates are
    the one deliberate exception, passing the calibrated edge derived
    from this confidence (see value_gate_passes())."""
    conf = (float(raw_pct) - band_gap(implied_pct)
            - (CORNER_DISCOUNT if corner else 0.0)
            - (THIN_DISCOUNT if thin else 0.0)
            - (CUP_DISCOUNT if cup else 0.0)
            - float(extra_discount_pts))
    return min(conf, CONFIDENCE_CAP)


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
      LowVar = clamp(100 - penalty, 0, 100)

    Fix round (6 Dec 2026, review M4): the thin-data penalty is
    DROPPED here too — item 6 dropped the thin CONFIDENCE discount,
    and keeping a -5 LowVar penalty for thin picks (0.75 combined-
    score points) was the same discount by another name. The thin=
    parameter stays so every call site keeps passing it, but it
    subtracts nothing. PENDING Peter's decision 4: if he rules the
    0.75pt residual an approved exception to item 6 instead, restore
    it with a one-line revert (re-add "- (5.0 if thin else 0.0)" to
    both returns below).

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
            return 100.0
        return float(_lowvar_legacy(raw_pct))
    mean = sum(lams) / len(lams)
    spread = (max(lams) - min(lams)) / mean if mean > 0 else 0.0
    penalty = min(60.0, 100.0 * spread)
    return round(max(0.0, min(100.0, 100.0 - penalty)), 1)


def combined_score(calibrated_edge_pts, confidence_pct, data, lowvar,
                   news):
    """Rule-22 combined score (0..100) under v4 + FIX 5 Dec 2026 (D-c/C1).

    calibrated_edge_pts: the CALIBRATED edge in points (from
    calibrated_edge() or calibrated_ev_edge()) — NOT the raw edge.
    confidence_pct: the band-discounted confidence (points).
    data/lowvar/news: the other components (0..100 each).
    Weights (D-c/C1, changed 5 Dec 2026): 0.40 Edge + 0.20 Confidence +
    0.15 Data + 0.15 LowVar + 0.10 News. Edge is signed (see
    edge_component); LowVar is estimate-uncertainty (see
    lowvar_component). The combined score is kept for reporting, slip
    ranking and the Best Value 5 pool — it no longer decides the pick
    (the pick is max calibrated Edge among raw_prob >= 50% lines).
    Returns (total, breakdown) with breakdown keys edge/confidence/
    data/lowvar/news/total, matching the verdict schema.
    """
    e = edge_component(calibrated_edge_pts)
    total = (0.40 * e + 0.20 * float(confidence_pct)
             + 0.15 * float(data) + 0.15 * float(lowvar)
             + 0.10 * float(news))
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
# lines with raw_prob >= 50%, EXCEPT a story market within
# STORY_NEAR_TIE_PTS calibrated-edge points of the max-EDGE candidate
# wins the pick (the story breaks value-near-ties; the 5-point bar
# matches the verifier swap rule's bar). The story market must itself
# be pick-eligible (raw_prob >= 50%, non-Under) to win; a story
# market outside the eligible pool cannot win and is recorded as a
# surviving disagreement.
# STORY_DISAGREES (reconciled with D-d flag-only, unchanged): fires
# when the FINAL pick differs from the story market AFTER the engine
# has consumed the story input. It blocks booking until a re-pick is
# recorded (handled downstream, not here). EXCEPTION (fix round 3,
# F3/C9): a corners pick vs a non-corners story market is an
# ABSTENTION, not a disagreement — the story has no view on corners,
# so story_disagrees stays False and story_abstains is True (see
# _story_abstains). A corners pick vs a corners story market is a
# genuine disagreement and still fires.
STORY_NEAR_TIE_PTS = 5.0
PICK_RAW_PROB_FLOOR = 50.0


def _norm_key(s):
    return " ".join(str(s or "").strip().lower().split())


def _story_matches(cand, story_verdict):
    """True when a candidate is the story verdict's market: match on
    (market, outcome), on the candidate label, or on "market outcome"
    as one string — all normalised (case/whitespace-insensitive).
    The story slice's `market` is the canonical live market NAME, so
    the (market, outcome) form is the primary match; the label forms
    cover story markets expressed as a pick label ("Over 2.5")."""
    if not story_verdict:
        return False
    # FIX (review F5, 5 Dec 2026): the story says "BTTS", the engine's
    # candidate market is "GG/NG" (Bookie's name). Normalise the
    # story name to the engine name before comparing, so a BTTS story
    # pick can match its candidate in every driver — not only in batch
    # 4, where it matched by accident through the "BTTS Yes" label
    # fallback. The map in story_selector.ENGINE_MARKET_FOR_STORY now
    # emits "GG/NG" too; this alias covers verdicts recorded before
    # that change.
    _STORY_MARKET_ALIASES = {"btts": "gg/ng"}
    sm, so = _norm_key(story_verdict.get("market")), _norm_key(story_verdict.get("outcome"))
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
    unchanged)."""
    if not pick or not story_verdict:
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


def _candidate_raw_edge(cand):
    """A decide_pick candidate's RAW edge in points, or None when it
    cannot be determined. The candidate contract carries the
    calibrated edge as ``edge``; the raw edge arrives either as an
    explicit ``raw_edge`` key (preferred — drivers should pass it)
    or via ref, the driver's own candidate dict: batch1–4 / batch6 /
    early drivers record the raw edge as ref["edge"], batch5 as
    ref["raw_edge"]."""
    if cand.get("raw_edge") is not None:
        try:
            return float(cand["raw_edge"])
        except (TypeError, ValueError):
            return None
    ref = cand.get("ref")
    if isinstance(ref, dict):
        for key in ("raw_edge", "edge"):
            if ref.get(key) is not None:
                try:
                    return float(ref[key])
                except (TypeError, ValueError):
                    return None
    return None


def _is_corners_candidate(cand):
    """True when a decide_pick candidate is a corners pick. Checked
    on the candidate's market and label, and on ref's family/market
    (the early driver passes market=None, so the label is the only
    signal there)."""
    for text in (cand.get("market"), cand.get("label")):
        if text and "corner" in str(text).lower():
            return True
    ref = cand.get("ref")
    if isinstance(ref, dict):
        if str(ref.get("family") or "").strip().lower() == "corners":
            return True
        for text in (ref.get("market"), ref.get("market_name")):
            if text and "corner" in str(text).lower():
                return True
    return False


def _corners_gate(cands, reasons=None):
    """Weekly review item 1 (6 Dec 2026): corners lean-only. A corners
    candidate survives only when its RAW edge is >= +8
    (CORNERS_MIN_RAW_EDGE). Fix round (6 Dec 2026, review I9): a
    corners candidate with no determinable raw edge is GATED OUT, not
    kept — the old fail-open keep was silent (no reason recorded when
    an unknown-raw-edge corners pick won). Every gated-out candidate
    appends one line to `reasons` when the caller passes a list, so
    the drop is visible, never silent. `reasons` is None by default
    so existing callers keep working; decide_pick always passes one.
    Non-corners candidates are never touched by this gate."""
    kept = []
    for cand in cands:
        if not _is_corners_candidate(cand):
            kept.append(cand)
            continue
        raw_edge = _candidate_raw_edge(cand)
        label = (cand.get("label") or cand.get("market") or "corners")
        if raw_edge is None:
            if reasons is not None:
                reasons.append(
                    "corners pick %s gated out: raw edge unknown, "
                    "lean-only gate cannot verify >= +8" % label)
            continue
        if raw_edge >= CORNERS_MIN_RAW_EDGE:
            kept.append(cand)
        elif reasons is not None:
            reasons.append(
                "corners pick %s gated out: raw edge %+.1f < +8"
                % (label, raw_edge))
    return kept


def decide_pick(cands, story_verdict=None):
    """Final engine decision (A1). cands: scored candidates, each a
    dict with edge (calibrated edge, points), raw_prob (percent),
    eligible (bool: raw_prob >= 50% and non-Under-direction and not
    an OR-market "No" complement), plus market/outcome/label for
    story matching, and ref (the driver's own candidate dict, carried
    through untouched). A candidate may also carry raw_edge (its raw
    edge in points; the corners lean-only gate reads it, falling back
    to ref — see _candidate_raw_edge). story_verdict: the A1 handoff
    dict or None.
    Weekly review item 1 (6 Dec 2026): corners are lean-only — a
    corners candidate is selected only when its raw edge is >= +8.
    The gate applies to the eligible pool AND to the rule-21 fallback
    pool; when every candidate is a gated-out corners line the pick
    is None (the driver records NO_BET), never a weak corners pick.
    Returns a dict: pick (the winning candidate dict), pre_story_pick
    (the max-EDGE eligible candidate before the story input),
    pre_story_edge, final_edge, story_applied (the story changed the
    pick), story_candidate_found (the story market was an eligible
    candidate), story_disagrees (final pick != story market, after
    consumption — False when the story abstains, see below),
    story_abstains (fix round 3, F3: True when the pick is corners
    and the story market is not corners — the story has no view on
    corners, so there is no disagreement to record), fallback_used
    (no candidate cleared the 50% floor, so the pick is the max-EDGE
    line over all candidates — rule 21), reason (one line, auditable),
    corners_gated_out (the gate's reason lines, one per gated-out
    corners candidate — fix round, review I9/M6), corners_gate_emptied_pool
    (True when the pick is None BECAUSE the gate emptied the pool, so
    the driver can record no_bet_reason_code corners_lean_only instead
    of no_markets/data_void — fix round, review M6).
    The combined score plays no part here: it is kept for reporting,
    slip ranking and the Best Value 5 pool only."""
    if not cands:
        return {"pick": None, "pre_story_pick": None, "pre_story_edge": None,
                "final_edge": None, "story_applied": False,
                "story_candidate_found": False, "story_disagrees": False,
                "story_abstains": False,
                "fallback_used": False, "reason": "no candidates priced",
                "corners_gated_out": [],
                "corners_gate_emptied_pool": False}
    gate_reasons = []
    pool = _corners_gate([c for c in cands if c.get("eligible")],
                         reasons=gate_reasons)
    fallback_used = False
    if not pool:
        fb_reasons = []
        pool = _corners_gate(list(cands), reasons=fb_reasons)
        gate_reasons.extend(r for r in fb_reasons
                            if r not in gate_reasons)
        fallback_used = True
    if not pool:
        return {"pick": None, "pre_story_pick": None,
                "pre_story_edge": None, "final_edge": None,
                "story_applied": False, "story_candidate_found": False,
                "story_disagrees": False, "story_abstains": False,
                "fallback_used": fallback_used,
                "reason": ("no candidate survives the corners lean-only "
                           "gate (raw edge < +8); no pick"),
                "corners_gated_out": gate_reasons,
                "corners_gate_emptied_pool": bool(gate_reasons)}
    pre = max(pool, key=lambda c: (float(c["edge"]), float(c["raw_prob"])))
    pick = pre
    story_candidate = None
    story_applied = False
    if story_verdict:
        for c in pool:
            if _story_matches(c, story_verdict):
                story_candidate = c
                break
        if story_candidate is not None and float(story_candidate["edge"]) >= float(pre["edge"]) - STORY_NEAR_TIE_PTS:
            pick = story_candidate
            story_applied = (pick is not pre)
    if story_verdict:
        story_disagrees = not _story_matches(pick, story_verdict)
        # FIX (fix round 3, F3): a corners pick vs a non-corners story
        # market is an abstention, not a disagreement — the story has
        # no view on corners, so story_disagrees must not fire.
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
        reason = ("story market %s %s within %.1f pts of max-EDGE "
                  "(edge %+.1f vs %+.1f); story breaks the near-tie"
                  % (story_verdict.get("market"), story_verdict.get("outcome"),
                     STORY_NEAR_TIE_PTS, float(pick["edge"]), float(pre["edge"])))
    elif story_verdict:
        reason = ("story market within %.1f pts not met or story market "
                  "is the max-EDGE pick; max-EDGE pick stands"
                  % STORY_NEAR_TIE_PTS)
    elif fallback_used:
        reason = "no candidate cleared the 50% raw-probability floor; max-EDGE over all candidates (rule 21)"
    else:
        reason = "max-EDGE among raw_prob >= 50% (no story input)"
    return {"pick": pick, "pre_story_pick": pre,
            "pre_story_edge": round(float(pre["edge"]), 1),
            "final_edge": round(float(pick["edge"]), 1),
            "story_applied": story_applied,
            "story_candidate_found": story_candidate is not None,
            "story_disagrees": story_disagrees,
            "story_abstains": story_abstains,
            "fallback_used": fallback_used, "reason": reason,
            "corners_gated_out": gate_reasons,
            "corners_gate_emptied_pool": False}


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
    market — EXCEPT the corners abstention (fix round 3, F3): when
    the final pick is corners and the story market is not corners,
    the story abstains, so story_disagrees is False and the third
    return value, ``story_abstains``, is True. A corners pick vs a
    corners story market is a genuine disagreement and still fires.
    ``story_applied`` stays True only when the story actually
    drove the final pick: the final pick is the story market AND the
    story won it via the near-tie rule in ``decide_pick`` AND no pivot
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
