"""Goal Verifier -- evidence audit (job b) for the GOAT Neural Engine.

Builder NE4. Staged; read-only on live files -- the coordinator wires this
module into the pipeline at integration.

audit_pick(verdict, enrichment) -> dict with:
    recomputed_prob : float | None   (percent, e.g. 61.3)
    delta_pts       : float | None   (abs(recomputed - claimed raw_prob))
    verdict         : "SUPPORTED" | "WEAKLY_SUPPORTED" | "NOT_SUPPORTED"
                      | "UNVERIFIABLE"
    flags           : [str]          (machine-readable check tags)
    evidence        : str            (human-checkable: the numbers used)
    stats           : {"news": {"home": {...}, "away": {...},
                                "status": "has_news" | "no_news",
                                "total_rows": int, "block_present": bool}}
                      (Slice C: the already-enriched news block as soft
                      context; a missing block degrades to no_news)
    livescore_flags : [8 records, V1..V8] (audit §9.7; each names the
                      flag, the fixture, the two disagreeing values
                      and which source each came from; a check whose
                      input is absent records input_available=False
                      and never fires — flags only, never a pick or
                      price change)

The audit reproduces the 2 Dec 2026 adjudication
(~/workspace/daily-runs/2026-12-02/adjudication/adjudication_report.md)
as a pipeline step: it recomputes each pick's probability from its own
cited data (the lambdas/rates named in the verdict's rationale and
evaluated_families, cross-checked against the enrichment packet) and
re-checks the arithmetic (implied prob, raw edge, value edge, confidence,
score breakdown, rule-25 DNB/DC EV) and the rule gates (rule-19 floor,
halves quarantine, pivot auditability).

Pricing primitives come from goat_pricing.py (builder NE7), imported from
its staging dir. All probabilities inside goat_pricing are fractions;
this module converts to the board's percents at the boundary. EV
functions return percentage points, matching the board's raw_edge field.

Conventions inherited from NE7 (see goat_pricing.py docstring):
  * ah_cover_prob returns (p_cover, p_push) with a whole-line push
    counted at 0.5 inside p_cover. The OUTRIGHT cover probability -- the
    number the adjudication quotes -- is p_cover - 0.5 * p_push.
  * halves_rate_shrunk returns (season_rate, quarantined=True) when n < 3:
    a quarantined halves rate contributes nothing; the season prior is
    used outright.
  * p_win is ALWAYS the selected side's win probability (home-win for a
    Home pick, away-win for an Away pick). Orientation is resolved from
    the pick's outcome and cross-checked against Skellam from the cited
    lambdas.
  * margin_removed_implied(odds, overround) = (1 / odds) / overround.

Thresholds (exact, per the build brief):
  * |delta| >= 10pts, cited source missing/empty, or an arithmetic error
    that flips the edge sign  -> NOT_SUPPORTED
  * |delta| 5-10pts              -> WEAKLY_SUPPORTED
  * |delta| < 5pts               -> SUPPORTED (subject to the WEAKLY-
    forcing flags below)
  * no computable basis at all  -> UNVERIFIABLE

WEAKLY-forcing flags (a SUPPORTED-by-delta pick is downgraded to WEAKLY):
  STRONG_NEGATIVE_EV (rule-25 EV <= -10),
  VALUE_EDGE_MISMATCH, RAW_EDGE_MISMATCH, CONF_FORMULA_MISMATCH,
  SCORE_EDGE_MISMATCH, SCORE_CONF_MISMATCH, SCORE_TOTAL_MISMATCH,
  EV_MISMATCH, THIN_DISCOUNT_INCONSISTENT (NE28/F4: a thin pick whose
  confidence does not carry the -5 thin discount is misstated by 5pts,
  so it can be at most WEAKLY_SUPPORTED).
Informational flags (recorded, never downgrade on their own):
  IMPLIED_NOT_MARGIN_REMOVED, IMPLIED_SCALE_FRACTION,
  MODEL_INCONSISTENT, PIVOT_NOT_AH, PIVOT_UNAUDITABLE, HALF_WIN_FIELDS_DISAGREE,
  HALVES_QUARANTINED, LAMBDA_NO_SOURCE, PHANTOM_FIXTURE, NEGATIVE_EV,
  FALLBACK_MODEL_FIELDS, AH_SPEC_MISMATCH, DNB_RAW_IS_WIN_PROB,
  DNB_RAW_IS_NOT_LOSE.
  Livescore cross-check flags V1–V8 (5 Dec 2026, LIVESCORE-REA-AUDIT
  §9.7; implemented in livescore_cross_checks below) are likewise
  informational ONLY: none is in FATAL_FLAGS or WEAKLY_FORCING, so a
  fired V flag can never change the audit verdict, the pick, or the
  price. A disagreement FLAGS — it never silently replaces a value.
  (Peter's routing decision, 5 Dec ~15:06 WAT: the verifier uses
  livescore as a cross-check only.)
  (HALVES_QUARANTINED is informational because quarantine already moves
  the recompute to the season prior; the delta carries the effect.)

Halves season prior: the full-match lambda is split across halves by
the board-empirical first-half share 44.3% / 55.7% (aggregate 1H vs 2H
goal lambdas across the 140 Dec 2 fixtures with halves data), not an
even split -- second halves have systematically more goals.

Judgement calls, documented here because the adjudication's own
numbers force them (see evidence_audit_report.md for the full reasoning):
  * Corners: the engine's stated convention is the mean of (team corners
    for, opponent corners against). A team-total corners Over pick is
    additionally required to be supported by the team's OWN corners-for
    rate: if Poisson from for_avg alone is >= 10pts below the claimed
    probability, the pick is NOT_SUPPORTED (CORNERS_FOR_CONTRADICTS).
    This is the adjudication's "the corner data contradicts the pick"
    finding on St Johnstone v St Mirren (for-only 56.7% vs claimed 81.1%).
  * Rule-19 floor + calibration contradiction: a 1X2 pick below the 65%
    raw floor, not pivoted, whose raw edge is >= +5pts while its own
    calibrated edge (confidence - implied) is <= -10pts, is NOT_SUPPORTED
    (CALIBRATION_CONTRADICTION). On the Dec 2 board this selects exactly
    Zemun v Radnicki (raw edge +7.0, calibrated edge -13.0) and none of
    the other eight sub-65% 1X2 picks.
  * Phantom 11111111 ids: five Dec 2 fixtures carry the prefix, but only
    three are unsupported -- the ones with an empty packet (data score 0)
    or a probability that just restates the market (|raw - implied| < 1pt).
    The other two have real preview/model signal and stay auditable.
  * "Lambda has no source" (a lambda attributed to 'gismo goal-timing
    halves' while the halves file has 0 matches) is informational, not
    fatal: seven Dec 2 picks carry that attribution yet recompute cleanly
    from the same lambda. The operative check is the delta.
  * Edge-sign flip is a recorded-field check: the recorded raw_edge has
    the opposite sign to (raw - implied), both material. DNB/DC/AH picks
    are excluded (their raw_edge IS the rule-25 EV, which legitimately
    differs in sign from raw - implied).
  * DNB raw_prob is the PUSH-ADJUSTED win probability p_win/(1-p_draw)
    (NE28/F3, rule 25). The Dec 2 board recorded P(not lose) on 13 of
    14 DNB picks and the win probability on Liverpool instead; the audit
    now verifies the push-adjusted value and flags a raw that matches
    not-lose instead (DNB_RAW_IS_NOT_LOSE) or the bare win probability
    (DNB_RAW_IS_WIN_PROB); the rule-25 EV is the separate value test.
  * Excluded Goals / 2nd Half Double Chance (6 Dec 2026, board-blocker
    fix): the two markets the verifier could not judge at all (180
    legs on the 6 Dec board). Excluded Goals N is 1 - Poisson_pmf
    (variant lambda, N) — "N+" is P(X <= N-1); the variant lambda is
    the match total, the team's lambda, or the half's total lambda
    (stated half lambdas first, else the season half split). 2H Double
    Chance is the DC union (1X / X2 / 12) of the second-half Skellam
    from _half_win_prob_from_lambdas, with the stated 2H split
    lambdas and the season split as fallbacks. Both spellings of each
    family key are accepted (canonical excluded_number_of_goals /
    halves per Peter's taxonomy ruling 6 Dec 2026; drifted
    excluded_goals / halves_double_chance as carried by the board).
    FIX 1 (6 Dec 2026, family-dominance bug): when the live event is
    threaded through audit_pick (event=...), Goal Bounds and Excluded
    Goals are re-derived off the BOOK's de-vigged exact-total
    partition instead of Poisson — the engine prices them that way
    now, so a Poisson recompute would flag every leg. Without an
    event (swap-target audits that do not pass one, legacy callers)
    the Poisson recompute below is kept as the fallback.
    The `halves` key is shared with other halves markets, so the 2H
    DC arm fires only on market name + outcome, never on the key
    alone. The two drivers record different Edge/edge definitions
    for 2H DC (see _v4_edge_candidates and _check_arithmetic); the
    audit accepts each driver's own definition, as it already does
    for DNB/DC/AH.
"""

import math
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_NE7_DIR = os.path.expanduser(
    "~/workspace/daily-runs/2026-12-02/builds/neural-engine/ne7-pricing"
)
# INTEGRATION: goat_pricing.py lives beside this module in the
# integrated tree (and in the pipeline files dir once landed). Only the
# module's own dir goes on sys.path: putting the NE7 staging dir on
# sys.path poisoned suite discovery, because it holds a
# test_goat_pricing.py that shadows the integrated test module. The
# staging dir is named only in the error message below.
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    from goat_pricing import (
        ah_cover_prob,
        dc_ev,
        dnb_ev,
        halves_rate_shrunk,
        margin_removed_implied,
        poisson_over,
        poisson_under,
        skellam_prob,
    )
except ImportError as exc:  # pragma: no cover - integration wiring error
    raise ImportError(
        "goal_verifier_evidence requires goat_pricing.py from the NE7 "
        "staging dir (%s)" % _NE7_DIR
    ) from exc

try:
    import goat_scoring  # NE17 (B14): the v4 Edge definition lives here.
    # goat_scoring is stdlib-only (no imports at all), so this cannot
    # create a circular import. It lives beside this module in the
    # integrated tree (and in the pipeline files dir once landed).
except ImportError as exc:  # pragma: no cover - integration wiring error
    raise ImportError(
        "goal_verifier_evidence requires goat_scoring.py beside it "
        "(the v4 calibrated-edge definitions)"
    ) from exc

__all__ = ["audit_pick", "audit_board", "audit_priced_lines",
           "audit_board_priced_lines", "parse_priced_lines",
           "recompute_result_and_totals", "recompute_handicap_3way",
           "BAND_DISCOUNTS", "SCORE_WEIGHTS"]

# ---------------------------------------------------------------- constants

# Interim calibration map (Peter-approved 1 Dec 2026, effective 2 Dec run):
# stated confidence is discounted by the band gap for the band the
# (margin-removed) implied probability falls in; corner picks take a
# further -4. Bands are keyed by the band floor in percent.
BAND_DISCOUNTS = {0: 33, 10: 23, 20: 18, 30: 15, 40: 11, 50: 11, 60: 9,
                  70: 12, 80: 12, 90: 12}

# Combined-score weights, reverse-engineered from the Dec 2 board and
# confirmed by NE7 (defect 14): total = .30*edge + .30*confidence
# + .15*data + .15*lowvar + .10*news. Fits 180/184 verdicts exactly;
# the 4 exceptions are the batch-3 DC double-count (see report).
SCORE_WEIGHTS = (0.30, 0.30, 0.15, 0.15, 0.10)

# FIX 5 Dec 2026 (D-c/C1): rule-22 weights changed to .40 Edge /
# .20 Confidence / .15 Data / .15 LowVar / .10 News. The total check
# below accepts a total matching EITHER weight set, so boards built
# before the fix and boards built after it both audit clean.
SCORE_WEIGHTS_NEW = (0.40, 0.20, 0.15, 0.15, 0.10)

# NE31 (2 Dec 2026): the rule-19 low-variance floor for 1X2 picks
# (RULE19_FLOOR = 65.0) is REMOVED ENTIRELY with the 65% bar — a
# sub-65% 1X2 pick is no longer flagged or downgraded on that basis.
# Board-empirical first-half share of goals: aggregate 1H vs 2H goal
# lambdas across the 140 Dec 2 fixtures with halves data give 1H 44.3%
# / 2H 55.7%. The season prior for a half lambda is the full-match
# lambda split by this share (not an even split: second halves have
# systematically more goals).
SEASON_FIRST_HALF_SHARE = 0.443
# Delta thresholds in points.
DELTA_NOT = 10.0
DELTA_WEAK = 5.0
# F4 (3 Dec 2026): corner home advantage, mirroring the engine.
# goat_scoring.py CORNER_HOME_ADVANTAGE = 0.95: the corner venue
# adjust (corner_venue_adjust) moves the split by +/-0.475 (half the
# advantage) between the home and away lambdas, leaving the total
# unchanged. The verifier is standalone (it does not import
# goat_scoring), so the value is defined here with this citation.
CORNER_HOME_ADVANTAGE = 0.95
# Arithmetic mismatch flag threshold in points.
ARITH_TOL = 2.0
# Halves shrinkage pseudo-count (contracted with NE7).
HALVES_K = 6

# Flags that downgrade a SUPPORTED-by-delta pick to WEAKLY_SUPPORTED.
# HALVES_QUARANTINED is deliberately NOT in this set: quarantine already
# moves the recompute to the season prior, so the delta carries the
# effect; downgrading again would double-count it.
WEAKLY_FORCING = frozenset({
    "STRONG_NEGATIVE_EV",
    "VALUE_EDGE_MISMATCH", "RAW_EDGE_MISMATCH", "CONF_FORMULA_MISMATCH",
    "SCORE_EDGE_MISMATCH", "SCORE_CONF_MISMATCH", "SCORE_TOTAL_MISMATCH",
    "EV_MISMATCH", "THIN_DISCOUNT_INCONSISTENT",
})

# Flags that force NOT_SUPPORTED outright. PHANTOM_FIXTURE on its own
# is NOT fatal (two Dec 2 fixtures carry the prefix yet have real
# preview/model signal); only PHANTOM_NO_RECORD is.
FATAL_FLAGS = frozenset({
    "PHANTOM_NO_RECORD", "EMPTY_PACKET",
    "CORNERS_FOR_CONTRADICTS", "CALIBRATION_CONTRADICTION",
    "EDGE_SIGN_FLIP",
})


# ------------------------------------------------------------------- parsing

def _norm_implied(implied):
    """Return (implied_percent, was_fraction).

    Batch 6 of the Dec 2 run stored implied_prob as a fraction (0.47)
    instead of a percent (47.0). Normalise; the caller flags it.
    """
    if implied is None:
        return None, False
    implied = float(implied)
    if implied < 1.0:
        return implied * 100.0, True
    return implied, False


def _band_discount(implied_pct):
    """Calibration band discount for an implied probability (percent)."""
    if implied_pct is None:
        return 12.0
    band = int(implied_pct // 10) * 10
    return float(BAND_DISCOUNTS.get(band, 12))


_LAM_PATTERNS = [
    # "Model expected goals 3.18-0.67" / "Model expected goals 2.64-0.76"
    re.compile(r"expected goals\s*(\d+\.?\d*)\s*[-–]\s*(\d+\.?\d*)"),
    # "Model lambda H 1.06 / A 2.00" / "Model lambda H 1.46 / A 0.67"
    re.compile(r"[Ll]ambda\s+H\s*(\d+\.?\d*)\s*/\s*A\s*(\d+\.?\d*)"),
    # "Poisson λ 2.05/0.96" / "Model λ 1.65-1.15"
    re.compile(r"[λΛ]\s*(\d+\.?\d*)\s*[/–-]\s*(\d+\.?\d*)"),
    # "Model lam 1.30/1.51" / "Model lam 1.30-1.05" (early A/B rationale
    # format, Latin "lam", slash). Safe: "lam" + whitespace + digits
    # does not match "lambda_total", "lambda H/A" (matched earlier)
    # or "lam_book".
    re.compile(r"[Ll]am\s+(\d+\.?\d*)\s*[/\-–]\s*(\d+\.?\d*)"),
    # "lambda 2.05/0.96"
    re.compile(r"[Ll]ambda[^0-9]{0,15}?(\d+\.?\d*)\s*[/-]\s*(\d+\.?\d*)"),
    # "Poisson lambda_total 2.80 (home 1.30 / away 1.50, ...)"
    re.compile(r"home\s*(\d+\.?\d*)\s*/\s*away\s*(\d+\.?\d*)"),
]

_LAM_TOTAL_PATTERNS = [
    re.compile(r"[Ll]ambda_total\s*(\d+\.?\d*)"),
    re.compile(r"total\s*[λΛ]\s*(\d+\.?\d*)"),
]


def parse_lambda_pair(text):
    """Parse a (lambda_home, lambda_away) pair from verdict text.

    Returns (float, float) or None. Tries the rationale's citation
    formats in order; the first match wins.
    """
    if not text:
        return None
    for pat in _LAM_PATTERNS:
        m = pat.search(text)
        if m:
            try:
                return float(m.group(1)), float(m.group(2))
            except ValueError:
                continue
    return None


def parse_lambda_total(text):
    """Parse a total-goals lambda from verdict text, or None."""
    if not text:
        return None
    for pat in _LAM_TOTAL_PATTERNS:
        m = pat.search(text)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                continue
    return None


def _skellam_home_win(lam_h, lam_a):
    return skellam_prob(lam_h, lam_a, 0)


def _skellam_draw(lam_h, lam_a):
    return 1.0 - skellam_prob(lam_h, lam_a, 0) - skellam_prob(lam_a, lam_h, 0)


def solve_lambda_split(lambda_total, p_home_win):
    """Recover (lam_h, lam_a) from a total lambda and P(home win).

    Bisects lam_h in [0, total] until Skellam P(home win) matches.
    P(home win) is monotone increasing in lam_h at fixed total, so the
    bisection is well-defined. Returns None if p_home_win is outside
    the attainable range.
    """
    total = float(lambda_total)
    target = float(p_home_win)
    if not 0.0 < total or not 0.0 < target < 1.0:
        return None
    lo, hi = 0.0, total
    if _skellam_home_win(hi, 0.0) < target or _skellam_home_win(0.0, hi) > target:
        return None
    for _ in range(60):
        mid = (lo + hi) / 2.0
        if _skellam_home_win(mid, total - mid) < target:
            lo = mid
        else:
            hi = mid
    lam_h = (lo + hi) / 2.0
    return lam_h, total - lam_h


def _poisson_pmf(lam, k):
    """P(X == k) for X ~ Poisson(lam), via goat_pricing over/under."""
    if k < 0:
        return 0.0
    return 1.0 - poisson_over(lam, float(k)) - poisson_under(lam, float(k))


# ------------------------------------------------------------- family mapping

_MARKET_TO_FAMILY = {
    "1X2": "1x2",
    "Over/Under": "totals",
    "Over/Under - Early Goals": "totals",
    "Home O/U": "team_totals",
    "Away O/U": "team_totals",
    "Home Team Total Corners": "corners",
    "Away Team Total Corners": "corners",
    "Total Corners": "corners",
    "Draw No Bet": "draw_no_bet",
    "Double Chance": "double_chance",
    "GG/NG": "btts",
    "GG/NG 2+": "btts",
    "No Draw BTTS": "btts",
    "Handicap": "asian_handicap",
    "Goal Bounds": "goal_bounds",
    "Goal Bounds - Home": "goal_bounds",
    "Goal Bounds - Away": "goal_bounds",
    "Both Halves Under X.5": "both_halves",
    "1st Half - Over/Under": "halves",
    "2nd Half - Total": "halves",
    "Home To Win Either Half": "either_half",
    "Away To Win Either Half": "either_half",
    "1st Half - Home O/U": "halves",
    "2nd Half - Away Team Total": "halves",
    # 6 Dec 2026 (board-blocker fix): the two markets the verifier
    # could not judge at all. Canonical keys per Peter's taxonomy
    # ruling 6 Dec 2026 are excluded_number_of_goals and halves;
    # the drifted driver spellings (excluded_goals,
    # halves_double_chance) are accepted defensively too, so this
    # board — which carries the drifted keys — still audits.
    "Excluded Goals": "excluded_goals",
    "Excluded Goals - Home": "excluded_number_of_goals",
    "Excluded Goals - Away": "excluded_number_of_goals",
    "Excluded Goals - 1st Half": "excluded_number_of_goals",
    "Excluded Goals - 2nd Half": "excluded_number_of_goals",
    "2nd Half - Double Chance": "halves_double_chance",
    "1X2 & Over/Under": "result_and_totals",
    "Double Chance & Total": "result_and_totals",
    "1X2 & GG/NG": "result_and_totals",
    "Double Chance & GG/NG": "result_and_totals",
}


def normalise_family(verdict):
    """Map a verdict to an audit family key."""
    fam = (verdict.get("market_family") or "").strip().lower()
    if fam in ("1x2", "totals", "team_totals", "corners", "draw_no_bet",
               "double_chance", "asian_handicap", "goal_bounds",
               "both_halves", "halves", "btts", "result_and_totals",
               "handicap_3way",
               # 6 Dec 2026 (board-blocker fix): the two markets the
               # verifier could not judge. Both spellings of each are
               # accepted — the canonical keys (Peter's taxonomy
               # ruling 6 Dec 2026: excluded_number_of_goals,
               # halves) and the drifted driver keys
               # (excluded_goals, halves_double_chance) the 6 Dec
               # board actually carries. The arms are identical for
               # both spellings; see _recompute.
               "excluded_goals", "excluded_number_of_goals",
               "halves_double_chance"):
        return fam
    # D5 fix (3 Dec 2026): the OR-markets ("Home/Away/Draw Team Or
    # Over/Under X.5", "Or GG", "Or Any Clean Sheet") and the & Over
    # combos are result-or-goals combos — they map to
    # result_and_totals, never "unknown". (The audit still has no
    # independent recompute for this family — _recompute says so
    # explicitly — so these picks audit UNVERIFIABLE, not wrong.)
    market = verdict.get("market", "")
    if " Or " in market and ("Over" in market or "Under" in market
                             or "GG" in market or "Clean Sheet" in market):
        return "result_and_totals"
    if " & " in market:
        return "result_and_totals"
    # A 3-way handicap pick (outcome "Home (1:0)") is not an Asian
    # handicap pick (outcome "Home (+1.5)"): the colon form is the
    # 3-way market, priced off the Skellam margin.
    if re.search(r"\(\d+\s*:\s*\d+\)",
                 market + " " + (verdict.get("outcome") or "")):
        return "handicap_3way"
    return _MARKET_TO_FAMILY.get(verdict.get("market", ""), "unknown")


def _selected_side(verdict):
    """'home' / 'away' / 'draw' for the picked outcome, or None.

    NE28 (F3): the short Double Chance outcome forms ("1X", "X2",
    "12") now resolve too — "X2" used to return None, so the DC
    recompute defaulted to the home win probability and graded correct
    X2 picks as NOT_SUPPORTED (batch 6, 2 Dec 2026).
    """
    outcome = (verdict.get("outcome") or "").strip().lower()
    market = (verdict.get("market") or "").strip().lower()
    text = outcome + " " + market
    if outcome in ("x2", "draw or away", "x or 2"):
        return "away"
    if outcome in ("1x", "home or draw", "1 or x"):
        return "home"
    if outcome.startswith("home") or "home or" in outcome:
        return "home"
    if outcome.startswith("away") or "or away" in outcome:
        return "away"
    if outcome == "draw" or outcome.startswith("draw "):
        return "draw"
    if "home" in text and "away" not in text:
        return "home"
    if "away" in text and "home" not in text:
        return "away"
    return None


def _spec_line(verdict):
    """Parse the numeric line from the specifier, e.g. 'total=2.5'."""
    spec = verdict.get("specifier") or ""
    m = re.search(r"=\s*(-?\d+\.?\d*)", spec)
    if m:
        return float(m.group(1))
    return None


def _outcome_is_over(verdict):
    outcome = (verdict.get("outcome") or "").strip().lower()
    if outcome.startswith("over"):
        return True
    if outcome.startswith("under"):
        return False
    return None


_PRICED_LINE_RE = re.compile(
    r"(.+?)\s+@([\d.]+)\s+P\s+([\d.]+)%\s+imp\s+([\d.]+)%")
_BEST_RAW_RE = re.compile(r"best\s+(.+?)\s+raw\s+([\d.]+)%")


def parse_priced_lines(reason):
    """Parse 'Label @odds P x% imp y%' lines from a family reason.

    Returns a list of dicts {label, odds, claimed_pct, implied_pct,
    best_only}. 'best ... raw x%' lines (batch 5/6 record only the
    best line per family) are returned with odds None and
    best_only True. Segments are split on ';' so a label never
    swallows the previous segment's prose, and a leading 'Priced: '
    or sentence prefix is stripped from the label.
    """
    lines = []
    if not reason:
        return lines
    for seg in reason.split(";"):
        seg = seg.strip()
        m = _PRICED_LINE_RE.search(seg)
        if m:
            label = m.group(1).strip()
            if label.startswith("Priced:"):
                label = label[len("Priced:"):].strip()
            if ". " in label:
                label = label.rsplit(". ", 1)[-1].strip()
            try:
                lines.append({"label": label,
                              "odds": float(m.group(2)),
                              "claimed_pct": float(m.group(3)),
                              "implied_pct": float(m.group(4)),
                              "best_only": False})
            except ValueError:
                continue
            continue
        m = _BEST_RAW_RE.search(seg)
        if m:
            try:
                lines.append({"label": m.group(1).strip(),
                              "odds": None,
                              "claimed_pct": float(m.group(2)),
                              "implied_pct": None,
                              "best_only": True})
            except ValueError:
                continue
    return lines


def _parse_1x2_triple(verdict):
    """Blended model 1X2 (ph, pd, pa) as fractions, or None.

    From the 1x2 family reason: the 'Priced: 1X2 Home/Draw/Away'
    lines where present, else the 'Model H x% / D y% / A z%'
    header (early A/B). This is the BLENDED model 1X2 (book/preview
    blend), not pure Skellam -- it is the correct definitional basis
    for DNB/DC/handicap-3way priced-line checks.
    """
    fams = verdict.get("evaluated_families") or {}
    reason = (fams.get("1x2") or {}).get("reason") or ""
    by_label = {}
    for entry in parse_priced_lines(reason):
        by_label[entry["label"]] = entry["claimed_pct"] / 100.0
    if all(k in by_label for k in ("1X2 Home", "1X2 Draw", "1X2 Away")):
        return (by_label["1X2 Home"], by_label["1X2 Draw"],
                by_label["1X2 Away"], "priced 1X2 lines")
    m = re.search(r"Model\s+H\s*(\d+\.?\d*)\s*%\s*/\s*D\s*(\d+\.?\d*)\s*%"
                  r"\s*/\s*A\s*(\d+\.?\d*)\s*%", reason)
    if m:
        try:
            return (float(m.group(1)) / 100.0, float(m.group(2)) / 100.0,
                    float(m.group(3)) / 100.0, "Model H/D/A header")
        except ValueError:
            return None
    return None


# ------------------------------------------------------------ enrichment data

def _halves_block(enrichment):
    """Return the goal_timing_halves block, or None."""
    if not enrichment:
        return None
    block = enrichment.get("goal_timing_halves")
    return block if isinstance(block, dict) else None


def _halves_side(block, side):
    """(matches, avg_1h_for, avg_2h_for) for a side, Nones if missing."""
    if not block:
        return None, None, None
    entry = block.get(side)
    if not isinstance(entry, dict):
        return None, None, None
    return (entry.get("matches"),
            entry.get("avg_1h_goals_for"),
            entry.get("avg_2h_goals_for"))


def _corner_block(enrichment, side):
    """Non-goal rates block for a side ('home'/'away'), or None."""
    if not enrichment:
        return None
    rates = enrichment.get("non_goal_rates")
    if not isinstance(rates, dict):
        return None
    entry = rates.get(side)
    return entry if isinstance(entry, dict) else None


def _news_side_empty():
    """Empty per-side news result (no rows, no flags) — the shape a
    `no_news` side carries (PACKET-CONTRACT.md §2)."""
    return {"rows": [], "stale": 0, "unverified": 0, "conflicts": 0,
            "supports_recommendation": False, "conflict_entities": [],
            "stale_summaries": [], "unverified_summaries": [], "dropped": 0}


def _news_stats(enrichment):
    """The verifier packet's `stats.news` (ORACLE build_context model,
    probe §1.3; PACKET-CONTRACT.md §6): {home, away} per-side objects
    from the ALREADY-ENRICHED `news` block, plus status/total_rows.
    Soft context only — it never drives a price, a probability or a
    verdict. A missing block degrades to the `no_news` shape (never
    an error, never a negative).

    NOTE: the verifier NEVER fetches RSS itself and NEVER imports
    rss_news.py or rss_news_consumer.py — it reads only the block
    enrich_v2.py already attached to the packet."""
    block = (enrichment or {}).get("news") if isinstance(enrichment, dict) else None
    if not isinstance(block, dict):
        return {"home": _news_side_empty(), "away": _news_side_empty(),
                "status": "no_news", "total_rows": 0, "block_present": False}
    home = block.get("home") if isinstance(block.get("home"), dict) else {}
    away = block.get("away") if isinstance(block.get("away"), dict) else {}
    def _side(raw):
        out = _news_side_empty()
        for k in out:
            if k in raw:
                out[k] = raw[k]
        return out
    home_side, away_side = _side(home), _side(away)
    return {"home": home_side, "away": away_side,
            "status": block.get("status") or ("has_news" if (len(home_side["rows"]) + len(away_side["rows"])) > 0 else "no_news"),
            "total_rows": len(home_side["rows"]) + len(away_side["rows"]),
            "block_present": True}


# ------------------------------------------------- livescore flags V1--V8
# Verifier cross-checks (LIVESCORE-REA-AUDIT.md §9.7), implemented
# 5 Dec 2026 (overnight close-out, item D). Decided under the owner's
# delegation 5 Dec ~20:13 WAT: flags only — a disagreement
# FLAGS, never silently replaces a pick or a price, never changes the
# audit verdict, never blocks the board. Every V flag name below is
# informational: none appears in FATAL_FLAGS or WEAKLY_FORCING.
#
# INPUT CONTRACT. The verifier never fetches. It reads the `livescore`
# block the fetcher wrote into the packet (Phase A shape, per
# build_report._livescore_block: {source, retrieved_at, status,
# referee: {name, id}, teams: {home/away: {league_position:
# {position, of}, form_rating, form_last5: [{result, margin}]}},
# missing_fields, agreement: {...}}) plus the gismo counterparts
# already in the packet. Phase B fields (E3 formation, squads,
# E6 referee averages, E8 scorer comment, E10 live cards) are read
# from the tolerant candidate paths in the helpers below; the Phase B
# fetcher had not landed when these flags were written, so on a
# packet without them the check records input_available=False and
# does NOT fire — an absent input is never invented, never treated
# as a disagreement. On the 5 Dec board the packet carries no
# livescore block at all (0/720 records), so V1/V2/V5 report
# unavailable there and V3/V4/V6/V7/V8 likewise.
#
# Each check returns one record:
#   {"flag", "fixture", "severity" ("warn"|"info"), "fired" (bool),
#    "livescore_value", "gismo_value",
#    "livescore_source", "gismo_source", "detail",
#    "input_available" (bool), "unavailable_reason" (str|None)}
# livescore_cross_checks() always returns all eight records, in
# V1..V8 order, fired or not. audit_pick appends the fired flag
# names to `flags` and attaches the eight records as
# `livescore_flags` on the audit result.

LIVESCORE_FLAG_DEFS = (
    # (flag, severity, livescore source, gismo source, trigger)
    ("V1_REFEREE_MISMATCH", "warn",
     "livescore Overview referee name",
     "gismo match_info.data.referee (fixed read path)",
     "Names disagree after normalising 'Surname, Firstname' order"),
    ("V2_FORM_RATING_GROSS_DISAGREEMENT", "info",
     "livescore E1 form rating (0-100)",
     "fixed form_last5 (gismo stats_match_form)",
     "Gross directional disagreement only: rating >=70 with zero wins "
     "in last-5, or rating <=30 with zero losses in last-5"),
    ("V3_FORMATION_DIFFERS", "info",
     "livescore E3 match-day formation (match_squads)",
     "gismo stats_team_averagesquad formation",
     "Formations differ"),
    ("V4_LINEUP_COVERAGE_MISMATCH", "warn",
     "day-list coverage.lineup flag",
     "match_squads result",
     "Coverage says lineups exist but squads returns an empty shell, "
     "or vice versa"),
    ("V5_LEAGUE_POSITION_DIFFERS", "info",
     "livescore Overview league position",
     "gismo stats_season_tables position",
     "Positions disagree by more than 1 place, where the fetched_at "
     "values show timing cannot explain it"),
    ("V6_SCORER_COMMENT_MISMATCH", "warn",
     "livescore E8 scorer comment",
     "stats_match_timeline goal events (this fixture)",
     "Scorer name or minute disagrees (scoring-side, post-match; "
     "names are quarantined, so a disagreement flags the comment, "
     "not the timeline)"),
    ("V7_LIVE_CARDS_MISMATCH", "warn",
     "day-list live cards at FT",
     "match_statistics FT card totals",
     "Card counts disagree (scoring-side)"),
    ("V8_REFEREE_AVERAGES_SANITY", "info",
     "livescore E6 referee season averages",
     "E6 payload itself (sanity bounds)",
     "n_matches < 5, or cards/game outside 0-10, or 1H%+2H% != 100%"),
)
_LIVESCORE_SEVERITY = {d[0]: d[1] for d in LIVESCORE_FLAG_DEFS}
_LIVESCORE_SOURCES = {d[0]: (d[2], d[3]) for d in LIVESCORE_FLAG_DEFS}

# V5 timing rule (implemented interpretation of audit §9.7 "only
# flags disagreements timing cannot explain"): positions move when
# other matches finish, so a disagreement is flagged only when both
# fetched_at values are present and within 6 hours of each other.
# Wider apart, or either timestamp missing/unparseable, timing may
# explain it and the check records that instead of firing.
_V5_MAX_FETCH_GAP_HOURS = 6.0
# V8 half-split tolerance: 1H%+2H% within 1 point of 100% passes
# (rounding in the source payload).
_V8_HALF_SPLIT_TOL = 1.0


def _ls_block(enrichment):
    """The livescore block of one fixture's enrichment record, or None.

    Same tolerant homes as build_report._livescore_block: rec["livescore"]
    first, then enrichment/distill_additions. Absence is not an error —
    the checks record it as unavailable input."""
    if not isinstance(enrichment, dict):
        return None
    for loc in (enrichment.get("livescore"),
                (enrichment.get("enrichment") or {}).get("livescore"),
                (enrichment.get("distill_additions") or {}).get("livescore")):
        if isinstance(loc, dict):
            return loc
    return None


def _ls_first(*values):
    """First value that is not None (tolerant Phase B path lookup)."""
    for v in values:
        if v is not None:
            return v
    return None


def _norm_name(name):
    """Normalise a person name for comparison: lowercase, strip
    punctuation, and sort the tokens — so 'Surname, Firstname',
    'Firstname Surname' and 'SURNAME, FIRSTNAME' all compare equal."""
    if not isinstance(name, str):
        return ""
    cleaned = re.sub(r"[^a-z0-9 ]", " ", name.lower())
    return " ".join(sorted(cleaned.split()))


def _parse_ts(value):
    """Parse an ISO-ish timestamp to an aware datetime, or None."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        from datetime import datetime, timezone
        text = value.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, TypeError):
        return None


def _cell_value(enrichment, side, key):
    """Value of an enrichment.match_performance cell, or None.

    Cells are {value, source, retrieved_at, status}; tolerate a bare
    value too."""
    try:
        mp = (enrichment.get("enrichment") or {}).get("match_performance") or {}
        cell = (mp.get(side) or {}).get(key)
    except AttributeError:
        return None
    if isinstance(cell, dict):
        return cell.get("value")
    return cell


def _cell_ts(enrichment, side, key):
    """retrieved_at of an enrichment.match_performance cell, or None."""
    try:
        mp = (enrichment.get("enrichment") or {}).get("match_performance") or {}
        cell = (mp.get(side) or {}).get(key)
    except AttributeError:
        return None
    if isinstance(cell, dict):
        return cell.get("retrieved_at")
    return None


def _gismo_referee(enrichment):
    """Gismo referee identity as {"name", "id"} or None.

    Path: enrichment.referee.referee.value — a dict {name, _id/id} or
    a bare name string (see build_report._gismo_referee). Null on the
    5 Dec board (match_info carries no referee identity there)."""
    try:
        ref = ((enrichment.get("enrichment") or {}).get("referee") or {}).get("referee") or {}
        v = ref.get("value") if isinstance(ref, dict) else None
    except AttributeError:
        return None
    if isinstance(v, dict) and v.get("name"):
        return {"name": v.get("name"), "id": v.get("_id") or v.get("id")}
    if isinstance(v, str) and v:
        return {"name": v, "id": None}
    return None


def _squads_is_empty_shell(squads):
    """True when a match_squads payload carries no XI at all.

    An absent block counts as an empty shell (the fetcher wrote
    nothing); a populated startinglineup / players list counts as
    present. Only called when the livescore block itself exists."""
    if not isinstance(squads, dict) or not squads:
        return True
    lineup = squads.get("startinglineup")
    if isinstance(lineup, dict):
        players = lineup.get("players") or lineup.get("home") or lineup.get("away")
        if players:
            return False
        # A formation string alone, with no players, is still a shell.
        return True
    if isinstance(lineup, list):
        return len(lineup) == 0
    for key in ("players", "home_xi", "away_xi", "xi"):
        if squads.get(key):
            return False
    return True


def _parse_scorer_comment(text):
    """Parse a scorer comment into [{scorer, minute}] or None.

    Accepts 'Salah 23'', "23' Salah", 'Salah (23)' and comma-joined
    lists of those. Returns None when nothing parseable is found —
    an unparseable comment is unavailable input, not a disagreement."""
    if not isinstance(text, str) or not text.strip():
        return None
    out = []
    for chunk in text.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        m = re.search(r"([A-Za-z][A-Za-z'’\- ]+?)\s*\(?(\d{1,3})\s*['’]\s*\)?\s*$", chunk)
        if m is None:
            m = re.search(r"\(?(\d{1,3})\s*['’]\s*\)?\s*([A-Za-z][A-Za-z'’\- ]+?)\s*$", chunk)
            if m is None:
                continue
            out.append({"scorer": m.group(2).strip(), "minute": int(m.group(1))})
        else:
            out.append({"scorer": m.group(1).strip(), "minute": int(m.group(2))})
    return out or None


def _ls_record(flag, fixture, fired, ls_value, gismo_value,
               detail, input_available=True, unavailable_reason=None):
    ls_src, gismo_src = _LIVESCORE_SOURCES[flag]
    return {
        "flag": flag,
        "fixture": fixture,
        "severity": _LIVESCORE_SEVERITY[flag],
        "fired": bool(fired),
        "livescore_value": ls_value,
        "gismo_value": gismo_value,
        "livescore_source": ls_src,
        "gismo_source": gismo_src,
        "detail": detail,
        "input_available": bool(input_available),
        "unavailable_reason": unavailable_reason,
    }


def _check_v1(fixture, ls, enrichment):
    lref = (ls.get("referee") or {}) if isinstance(ls.get("referee"), dict) else {}
    lname, lid = lref.get("name"), lref.get("id")
    gref = _gismo_referee(enrichment)
    if not lname or not gref or not gref.get("name"):
        missing = []
        if not lname:
            missing.append("livescore referee name")
        if not gref or not gref.get("name"):
            missing.append("gismo referee identity")
        return _ls_record(
            "V1_REFEREE_MISMATCH", fixture, False, lname, (gref or {}).get("name"),
            "referee identity not comparable — %s missing" % " and ".join(missing),
            input_available=False,
            unavailable_reason="%s missing" % " and ".join(missing))
    if lid is not None and gref.get("id") is not None:
        agree = (lid == gref.get("id"))
    else:
        agree = (_norm_name(lname) == _norm_name(gref.get("name")))
    if agree:
        return _ls_record("V1_REFEREE_MISMATCH", fixture, False, lname,
                          gref.get("name"), "referee identities agree")
    return _ls_record(
        "V1_REFEREE_MISMATCH", fixture, True, lname, gref.get("name"),
        "referee identity disagrees: livescore %r vs gismo %r — at least "
        "one source is wrong about who refereed; E6 untrusted for this "
        "fixture" % (lname, gref.get("name")))


def _check_v2(fixture, ls, enrichment):
    teams = ls.get("teams") or {}
    fired_side = None
    detail_bits = []
    any_available = False
    for side in ("home", "away"):
        tside = teams.get(side) or {}
        rating = tside.get("form_rating")
        form = _cell_value(enrichment, side, "form_last5")
        if form is None:
            form = _cell_value(enrichment, side, "form_last5_all_comps")
        if rating is None or form is None:
            continue
        any_available = True
        form = str(form).strip().upper()
        wins = form.count("W")
        losses = form.count("L")
        if (isinstance(rating, (int, float)) and rating >= 70 and wins == 0):
            fired_side = side
            detail_bits.append(
                "%s: livescore form rating %s/100 (strong) but fixed "
                "last-5 is %s (no wins)" % (side, rating, form))
        elif (isinstance(rating, (int, float)) and rating <= 30 and losses == 0):
            fired_side = side
            detail_bits.append(
                "%s: livescore form rating %s/100 (weak) but fixed "
                "last-5 is %s (no losses)" % (side, rating, form))
    if not any_available:
        return _ls_record(
            "V2_FORM_RATING_GROSS_DISAGREEMENT", fixture, False, None, None,
            "form rating vs form_last5 not comparable — livescore E1 or "
            "fixed form_last5 missing",
            input_available=False,
            unavailable_reason="livescore E1 form rating or fixed form_last5 missing")
    if fired_side is not None:
        return _ls_record("V2_FORM_RATING_GROSS_DISAGREEMENT", fixture, True,
                          {s: (teams.get(s) or {}).get("form_rating") for s in ("home", "away")},
                          {s: _cell_value(enrichment, s, "form_last5") for s in ("home", "away")},
                          "; ".join(detail_bits) +
                          " — gross directional disagreement only; the "
                          "rating is a second opinion, never a correction")
    return _ls_record("V2_FORM_RATING_GROSS_DISAGREEMENT", fixture, False,
                      {s: (teams.get(s) or {}).get("form_rating") for s in ("home", "away")},
                      {s: _cell_value(enrichment, s, "form_last5") for s in ("home", "away")},
                      "no gross directional disagreement between form "
                      "rating and fixed form_last5")


def _check_v3(fixture, ls, enrichment):
    distill = (enrichment.get("distill_additions") or {}) if isinstance(enrichment, dict) else {}
    gismo_formation = distill.get("formation") or {}
    fired_side = None
    bits = []
    any_available = False
    for side in ("home", "away"):
        ls_form = _ls_first(
            (ls.get("formation") or {}).get(side) if isinstance(ls.get("formation"), dict) else None,
            (ls.get("teams") or {}).get(side, {}).get("formation") if isinstance((ls.get("teams") or {}).get(side), dict) else None,
            ((ls.get("match_squads") or {}).get("formation") or {}).get(side) if isinstance(ls.get("match_squads"), dict) else None,
            ((ls.get("squads") or {}).get(side) or {}).get("formation") if isinstance(ls.get("squads"), dict) else None,
        )
        g_form = gismo_formation.get(side) if isinstance(gismo_formation, dict) else None
        if ls_form is None or g_form is None:
            continue
        any_available = True
        norm = lambda s: str(s).replace(" ", "").upper()
        if norm(ls_form) != norm(g_form):
            fired_side = side
            bits.append("%s: match-day formation %s vs season-usual %s"
                        % (side, ls_form, g_form))
    if not any_available:
        return _ls_record(
            "V3_FORMATION_DIFFERS", fixture, False, None, None,
            "formation comparison not possible — livescore E3 "
            "(match_squads, Phase B) or gismo season-usual formation missing",
            input_available=False,
            unavailable_reason="livescore E3 formation or gismo season-usual formation missing")
    if fired_side is not None:
        return _ls_record(
            "V3_FORMATION_DIFFERS", fixture, True,
            {s: _ls_first(((ls.get("formation") or {}).get(s) if isinstance(ls.get("formation"), dict) else None),
                          ((ls.get("teams") or {}).get(s) or {}).get("formation")) for s in ("home", "away")},
            {s: (gismo_formation.get(s) if isinstance(gismo_formation, dict) else None) for s in ("home", "away")},
            "; ".join(bits) + " — formation change is a note in the "
            "rationale (Loop signal §9.6), never a pick driver")
    return _ls_record(
        "V3_FORMATION_DIFFERS", fixture, False,
        {s: _ls_first(((ls.get("formation") or {}).get(s) if isinstance(ls.get("formation"), dict) else None),
                      ((ls.get("teams") or {}).get(s) or {}).get("formation")) for s in ("home", "away")},
        {s: (gismo_formation.get(s) if isinstance(gismo_formation, dict) else None) for s in ("home", "away")},
        "match-day formation matches season-usual")


def _check_v4(fixture, ls, enrichment):
    coverage = _ls_first(
        (ls.get("coverage") or {}).get("lineup") if isinstance(ls.get("coverage"), dict) else None,
        (ls.get("daylist_coverage") or {}).get("lineup") if isinstance(ls.get("daylist_coverage"), dict) else None,
        ls.get("coverage_lineup"),
    )
    squads = _ls_first(ls.get("match_squads"), ls.get("squads"))
    if coverage is None:
        return _ls_record(
            "V4_LINEUP_COVERAGE_MISMATCH", fixture, False, None, None,
            "lineup coverage comparison not possible — day-list "
            "coverage.lineup flag missing (Phase B)",
            input_available=False,
            unavailable_reason="day-list coverage.lineup flag missing")
    coverage_says = bool(coverage) if not isinstance(coverage, (int, float)) else coverage > 0
    empty = _squads_is_empty_shell(squads)
    if coverage_says and empty:
        rec = _ls_record(
            "V4_LINEUP_COVERAGE_MISMATCH", fixture, True, coverage, None,
            "day-list coverage says lineups exist but match_squads "
            "returns an empty shell",
            input_available=True)
        # Audit §9.7: the packet records lineup_coverage_mismatch.
        rec["lineup_coverage_mismatch"] = True
        return rec
    if (not coverage_says) and (not empty):
        rec = _ls_record(
            "V4_LINEUP_COVERAGE_MISMATCH", fixture, True, coverage, "XI present",
            "day-list coverage says no lineups but match_squads "
            "returns a populated XI",
            input_available=True)
        rec["lineup_coverage_mismatch"] = True
        return rec
    return _ls_record(
        "V4_LINEUP_COVERAGE_MISMATCH", fixture, False, coverage,
        ("empty shell" if empty else "XI present"),
        "lineup coverage and match_squads agree")


def _check_v5(fixture, ls, enrichment):
    teams = ls.get("teams") or {}
    fired = []
    bits = []
    any_available = False
    ls_ts = _parse_ts(ls.get("retrieved_at") or ls.get("fetched_at"))
    for side in ("home", "away"):
        tside = teams.get(side) or {}
        lp = tside.get("league_position") or {}
        ls_pos = lp.get("position") if isinstance(lp, dict) else None
        g_pos = _cell_value(enrichment, side, "league_position")
        if ls_pos is None or g_pos is None:
            continue
        any_available = True
        try:
            diff = abs(int(ls_pos) - int(g_pos))
        except (TypeError, ValueError):
            continue
        if diff <= 1:
            continue
        g_ts = _parse_ts(_cell_ts(enrichment, side, "league_position"))
        if ls_ts is not None and g_ts is not None:
            gap_h = abs((ls_ts - g_ts).total_seconds()) / 3600.0
            if gap_h > _V5_MAX_FETCH_GAP_HOURS:
                bits.append(
                    "%s: livescore Pos %s vs table Pos %s (diff %d) but "
                    "fetches are %.1fh apart — timing may explain it, "
                    "not flagged" % (side, ls_pos, g_pos, diff, gap_h))
                continue
        fired.append(side)
        bits.append("%s: livescore Pos %s vs table Pos %s (diff %d)"
                    % (side, ls_pos, g_pos, diff))
    if not any_available:
        return _ls_record(
            "V5_LEAGUE_POSITION_DIFFERS", fixture, False, None, None,
            "league position comparison not possible — livescore "
            "Overview position or gismo season-table position missing",
            input_available=False,
            unavailable_reason="livescore Overview position or gismo season-table position missing")
    if fired:
        return _ls_record(
            "V5_LEAGUE_POSITION_DIFFERS", fixture, True,
            {s: ((teams.get(s) or {}).get("league_position") or {}).get("position") for s in ("home", "away")},
            {s: _cell_value(enrichment, s, "league_position") for s in ("home", "away")},
            "; ".join(bits) + " — positions disagree by more than 1 "
            "place and the fetched_at values show timing cannot explain it")
    return _ls_record(
        "V5_LEAGUE_POSITION_DIFFERS", fixture, False,
        {s: ((teams.get(s) or {}).get("league_position") or {}).get("position") for s in ("home", "away")},
        {s: _cell_value(enrichment, s, "league_position") for s in ("home", "away")},
        ("; ".join(bits) if bits else
         "league positions agree within 1 place"))


def _check_v6(fixture, ls, enrichment):
    comment = _ls_first(ls.get("scorer_comment"), ls.get("comment"),
                        ls.get("scorer_comment_text"))
    if isinstance(comment, dict):
        comment_text = comment.get("text") or comment.get("comment")
        comment_pairs = comment.get("scorers") or comment.get("goals")
        if isinstance(comment_pairs, list):
            parsed = [{"scorer": str(g.get("scorer") or g.get("name") or ""),
                       "minute": g.get("minute")} for g in comment_pairs
                      if isinstance(g, dict)]
        else:
            parsed = _parse_scorer_comment(comment_text)
    else:
        parsed = _parse_scorer_comment(comment)
    timeline = None
    if isinstance(enrichment, dict):
        for path in (enrichment.get("match_timeline"),
                     (enrichment.get("timeline") or {}).get("goals") if isinstance(enrichment.get("timeline"), dict) else None,
                     enrichment.get("stats_match_timeline"),
                     (enrichment.get("enrichment") or {}).get("match_timeline")):
            if path is not None:
                timeline = path
                break
    events = None
    if isinstance(timeline, dict):
        events = timeline.get("goal_events") or timeline.get("goals") or timeline.get("events")
    elif isinstance(timeline, list):
        events = timeline
    if parsed is None or not isinstance(events, list) or not events:
        missing = []
        if parsed is None:
            missing.append("livescore E8 scorer comment (parseable)")
        if not isinstance(events, list) or not events:
            missing.append("stats_match_timeline goal events for this fixture")
        return _ls_record(
            "V6_SCORER_COMMENT_MISMATCH", fixture, False, comment, None,
            "scorer comparison not possible — %s missing (Phase B "
            "post-match input)" % " and ".join(missing),
            input_available=False,
            unavailable_reason="%s missing" % " and ".join(missing))
    tl_pairs = []
    for ev in events:
        if not isinstance(ev, dict):
            continue
        scorer = ev.get("scorer") or ev.get("player") or ev.get("name")
        minute = ev.get("minute")
        if scorer is not None and minute is not None:
            tl_pairs.append({"scorer": str(scorer), "minute": minute})
    if not tl_pairs:
        return _ls_record(
            "V6_SCORER_COMMENT_MISMATCH", fixture, False, comment, None,
            "scorer comparison not possible — timeline goal events "
            "carry no scorer/minute pairs",
            input_available=False,
            unavailable_reason="timeline goal events carry no scorer/minute pairs")
    norm = lambda pairs: sorted((_norm_name(p["scorer"]), int(p["minute"])) for p in pairs
                                if p.get("minute") is not None)
    try:
        c_set, t_set = norm(parsed), norm(tl_pairs)
    except (TypeError, ValueError):
        return _ls_record(
            "V6_SCORER_COMMENT_MISMATCH", fixture, False, comment, None,
            "scorer comparison not possible — unparseable minutes",
            input_available=False,
            unavailable_reason="unparseable minutes in scorer data")
    if c_set == t_set:
        return _ls_record("V6_SCORER_COMMENT_MISMATCH", fixture, False,
                          parsed, tl_pairs, "scorer comment agrees with timeline goal events")
    return _ls_record(
        "V6_SCORER_COMMENT_MISMATCH", fixture, True, parsed, tl_pairs,
        "scorer name or minute disagrees between the E8 comment and "
        "the timeline goal events — flags the comment, not the "
        "timeline (names are quarantined)")


def _check_v7(fixture, ls, enrichment):
    live = _ls_first(ls.get("live_cards"), ls.get("cards_at_ft"),
                     (ls.get("live") or {}).get("cards") if isinstance(ls.get("live"), dict) else None)
    ft = None
    if isinstance(enrichment, dict):
        for path in (enrichment.get("ft_cards"),
                     enrichment.get("match_statistics"),
                     (enrichment.get("enrichment") or {}).get("match_statistics")):
            if path is not None:
                ft = path
                break
    if not isinstance(live, dict) or not isinstance(ft, dict):
        missing = []
        if not isinstance(live, dict):
            missing.append("day-list live cards at FT")
        if not isinstance(ft, dict):
            missing.append("match_statistics FT card totals")
        return _ls_record(
            "V7_LIVE_CARDS_MISMATCH", fixture, False, live, ft,
            "card comparison not possible — %s missing (scoring-side "
            "input)" % " and ".join(missing),
            input_available=False,
            unavailable_reason="%s missing" % " and ".join(missing))

    def _total(d):
        if d.get("total") is not None:
            return d.get("total")
        h, a = d.get("home"), d.get("away")
        if h is not None and a is not None:
            return h + a
        return None

    live_total, ft_total = _total(live), _total(ft)
    if live_total is None or ft_total is None:
        return _ls_record(
            "V7_LIVE_CARDS_MISMATCH", fixture, False, live, ft,
            "card comparison not possible — card totals not countable "
            "from the payloads",
            input_available=False,
            unavailable_reason="card totals not countable from the payloads")
    if live_total == ft_total:
        return _ls_record("V7_LIVE_CARDS_MISMATCH", fixture, False,
                          live_total, ft_total,
                          "live cards at FT agree with FT card totals")
    return _ls_record(
        "V7_LIVE_CARDS_MISMATCH", fixture, True, live_total, ft_total,
        "card counts disagree: day-list live cards at FT %s vs "
        "match_statistics FT total %s" % (live_total, ft_total))


def _check_v8(fixture, ls, enrichment):
    avgs = _ls_first(ls.get("referee_averages"),
                     (ls.get("referee") or {}).get("season_averages") if isinstance(ls.get("referee"), dict) else None,
                     ls.get("referee_seasonstats"))
    if not isinstance(avgs, dict):
        return _ls_record(
            "V8_REFEREE_AVERAGES_SANITY", fixture, False, None, None,
            "referee averages sanity check not possible — E6 payload "
            "missing (Phase B, 22:00 prep)",
            input_available=False,
            unavailable_reason="E6 referee averages payload missing")
    n = avgs.get("n_matches") or avgs.get("matches")
    cpg = avgs.get("cards_per_game")
    if cpg is None and avgs.get("total_cards") is not None and n:
        try:
            cpg = float(avgs["total_cards"]) / float(n)
        except (TypeError, ValueError, ZeroDivisionError):
            cpg = None
    h1 = avgs.get("first_half_pct") or avgs.get("h1_pct") or avgs.get("1h_pct")
    h2 = avgs.get("second_half_pct") or avgs.get("h2_pct") or avgs.get("2h_pct")
    problems = []
    if n is not None:
        try:
            if float(n) < 5:
                problems.append("n_matches %s < 5" % n)
        except (TypeError, ValueError):
            problems.append("n_matches %r unparseable" % (n,))
    if cpg is not None:
        try:
            if not (0 <= float(cpg) <= 10):
                problems.append("cards/game %s outside 0-10" % cpg)
        except (TypeError, ValueError):
            problems.append("cards/game %r unparseable" % (cpg,))
    if h1 is not None and h2 is not None:
        try:
            if abs(float(h1) + float(h2) - 100.0) > _V8_HALF_SPLIT_TOL:
                problems.append("1H%%+2H%% = %.1f%%, not 100%%" % (float(h1) + float(h2)))
        except (TypeError, ValueError):
            problems.append("half split %r/%r unparseable" % (h1, h2))
    if n is None and cpg is None and h1 is None and h2 is None:
        return _ls_record(
            "V8_REFEREE_AVERAGES_SANITY", fixture, False, avgs, None,
            "referee averages sanity check not possible — E6 payload "
            "carries none of n_matches, cards/game or half split",
            input_available=False,
            unavailable_reason="E6 payload carries no checkable field")
    if problems:
        return _ls_record(
            "V8_REFEREE_AVERAGES_SANITY", fixture, True, avgs, None,
            "; ".join(problems) + " — guards against a corrupt referee "
            "payload entering the cards prior")
    return _ls_record("V8_REFEREE_AVERAGES_SANITY", fixture, False, avgs, None,
                      "referee averages pass sanity bounds")


_LIVESCORE_CHECKS = (
    _check_v1, _check_v2, _check_v3, _check_v4,
    _check_v5, _check_v6, _check_v7, _check_v8,
)


def livescore_cross_checks(verdict, enrichment=None):
    """Run verifier flags V1–V8 (audit §9.7) on one fixture.

    verdict     : one entry from verdicts.json (dict); only home/away
                  are read, for the fixture label.
    enrichment  : the matching entry from enrichment_v2.json (dict),
                  or None.
    Returns a list of eight records (V1..V8 order), one per flag —
    fired or not, each naming the flag, the fixture, the two
    disagreeing values and which source each came from. A check whose
    defined input is absent records input_available=False and never
    fires. This function never raises on a malformed packet: a
    per-check failure is recorded as unavailable, never a crash.
    It never mutates the verdict or the enrichment."""
    fixture = "%s v %s" % ((verdict or {}).get("home"), (verdict or {}).get("away"))
    ls = _ls_block(enrichment)
    if ls is None:
        out = []
        for flag, _sev, ls_src, gismo_src, _trig in LIVESCORE_FLAG_DEFS:
            out.append({
                "flag": flag, "fixture": fixture,
                "severity": _LIVESCORE_SEVERITY[flag], "fired": False,
                "livescore_value": None, "gismo_value": None,
                "livescore_source": ls_src, "gismo_source": gismo_src,
                "detail": "livescore block absent from the packet — "
                          "cross-check input unavailable",
                "input_available": False,
                "unavailable_reason": "livescore block absent from packet",
            })
        return out
    out = []
    for idx, check in enumerate(_LIVESCORE_CHECKS):
        try:
            out.append(check(fixture, ls, enrichment))
        except Exception as exc:  # noqa: BLE001 — a broken check flags itself
            flag, _sev, ls_src, gismo_src, _trig = LIVESCORE_FLAG_DEFS[idx]
            out.append({
                "flag": flag, "fixture": fixture,
                "severity": _LIVESCORE_SEVERITY.get(flag, "info"), "fired": False,
                "livescore_value": None, "gismo_value": None,
                "livescore_source": ls_src, "gismo_source": gismo_src,
                "detail": "cross-check errored (%s: %s) — recorded, not crashed"
                          % (type(exc).__name__, exc),
                "input_available": False,
                "unavailable_reason": "check error: %s: %s" % (type(exc).__name__, exc),
            })
    return out


def _enrichment_is_empty(verdict, enrichment):
    """True when the enrichment packet carries no usable record at all."""
    if not enrichment:
        return True
    rates = enrichment.get("non_goal_rates")
    halves = _halves_block(enrichment)
    timing = enrichment.get("goal_timing")
    rates_empty = (not isinstance(rates, dict)
                   or (rates.get("home") is None and rates.get("away") is None))
    halves_empty = True
    if isinstance(halves, dict):
        for side in ("home", "away"):
            entry = halves.get(side)
            if isinstance(entry, dict) and (entry.get("matches") or 0) > 0:
                halves_empty = False
    timing_empty = True
    if isinstance(timing, dict):
        for side in ("home", "away"):
            if timing.get(side) is not None:
                timing_empty = False
    data_score = (verdict.get("score_breakdown") or {}).get("data")
    return rates_empty and halves_empty and timing_empty and data_score == 0


# ---------------------------------------------------------- lambda resolution

def resolve_lambdas(verdict):
    """Resolve (lam_h, lam_a, lambda_total, source, flags).

    Sources, in order: the rationale's cited lambda pair; the totals
    family's lambda_total plus a Skellam inversion of the recorded
    1X2 model probabilities; the lambda_total alone (split unknown).
    """
    flags = []
    rationale = verdict.get("rationale") or ""
    fams = verdict.get("evaluated_families") or {}
    totals_reason = (fams.get("totals") or {}).get("reason") or ""
    pair = parse_lambda_pair(rationale) or parse_lambda_pair(totals_reason)
    lam_total = parse_lambda_total(totals_reason) or parse_lambda_total(rationale)
    if pair is not None:
        lam_h, lam_a = pair
        total = lam_h + lam_a
        if lam_total is not None and abs(total - lam_total) > 0.05:
            flags.append("LAMBDA_TOTAL_MISMATCH")
        return lam_h, lam_a, total, "rationale lambda pair", flags
    if lam_total is not None:
        split = _solve_split_from_model(verdict, lam_total)
        if split is not None:
            lam_h, lam_a = split
            return lam_h, lam_a, lam_total, "lambda_total + Skellam inversion", flags
        return None, None, lam_total, "lambda_total only (split unknown)", flags
    return None, None, None, "no lambda cited", flags


def _solve_split_from_model(verdict, lam_total):
    """Invert the split from the recorded 1X2 model probabilities.

    p_win is the selected side's win probability (NE7 convention), so
    P(home win) is p_win for a home-oriented pick and
    1 - p_win - p_draw for an away-oriented one. The orientation is
    taken from the pick's side for result picks (1X2/DNB/DC/AH); for
    other families it is read off the 1X2 family's stated
    margin-removed book implieds when parseable, else p_win is taken
    as the home-win probability. The Skellam draw is symmetric under
    swapping the lambdas, so it cannot orient the split on its own
    (a naive draw-error tie-break picks the wrong orientation about
    half the time); it is used only as a sanity check (< 5pts).
    Returns (lam_h, lam_a) or None.
    """
    p_win = verdict.get("p_win")
    p_draw = verdict.get("p_draw")
    if p_win is None or p_draw is None:
        return None
    p_win = float(p_win)
    p_draw = float(p_draw)
    if not (0.0 < p_win < 1.0 and 0.0 <= p_draw < 1.0):
        return None
    family = normalise_family(verdict)
    side = _selected_side(verdict)
    if family in ("1x2", "draw_no_bet", "double_chance", "asian_handicap"):
        p_home = p_win if side != "away" else 1.0 - p_win - p_draw
    else:
        p_home = _book_oriented_p_home(verdict, p_win, p_draw)
    if not 0.0 < p_home < 1.0:
        return None
    split = solve_lambda_split(lam_total, p_home)
    if split is None:
        return None
    if abs(_skellam_draw(split[0], split[1]) - p_draw) * 100.0 > 5.0:
        # Sanity check failed: try the other orientation.
        alt = solve_lambda_split(lam_total, 1.0 - p_win - p_draw
                                 if p_home == p_win else p_win)
        if alt is not None and abs(_skellam_draw(alt[0], alt[1]) - p_draw) * 100.0 < 5.0:
            return alt
        return None
    return split


def _book_oriented_p_home(verdict, p_win, p_draw):
    """Orient p_win using the 1X2 family's stated book implieds.

    The 1x2 family reason states the margin-removed book implieds
    (e.g. "implied H 41.7% / D 29.4% / A 28.9%"). p_win belongs to
    whichever side's book implied it is closer to. Falls back to
    p_win as the home-win probability when the reason is unparseable.
    """
    fams = verdict.get("evaluated_families") or {}
    reason = (fams.get("1x2") or {}).get("reason") or ""
    m = re.search(r"[Hh]\s*(\d+\.?\d*)\s*%?\s*/\s*[Dd]\s*(\d+\.?\d*)\s*%?\s*/\s*[Aa]\s*(\d+\.?\d*)\s*%?",
                  reason)
    if m:
        try:
            book_h = float(m.group(1)) / 100.0
            book_a = float(m.group(3)) / 100.0
        except ValueError:
            return p_win
        if abs(p_win - book_a) < abs(p_win - book_h):
            return 1.0 - p_win - p_draw
    return p_win


def _oriented_model_probs(verdict, lam_h, lam_a):
    """Model 1X2 probabilities, oriented to the picked side.

    Returns (p_side_win, p_draw, p_other_win) as fractions, taken from
    the verdict's recorded p_win/p_draw fields where they are
    consistent with Skellam from the cited lambdas, else from Skellam.
    Also returns flags for any inconsistency.
    """
    flags = []
    p_win = verdict.get("p_win")
    p_draw = verdict.get("p_draw")
    side = _selected_side(verdict)
    if p_win is None or p_draw is None:
        if lam_h is None:
            return None, None, None, ["MODEL_FIELDS_MISSING"]
        p_home = _skellam_home_win(lam_h, lam_a)
        p_draw_s = _skellam_draw(lam_h, lam_a)
        p_away = 1.0 - p_home - p_draw_s
        if side == "away":
            return p_away, p_draw_s, p_home, ["FALLBACK_MODEL_FIELDS"]
        if side == "draw":
            return p_draw_s, p_draw_s, p_home, ["FALLBACK_MODEL_FIELDS"]
        return p_home, p_draw_s, p_away, ["FALLBACK_MODEL_FIELDS"]
    p_win = float(p_win)
    p_draw = float(p_draw)
    # p_win is the selected side's win probability (NE7 convention).
    if side == "away":
        p_side, p_other = p_win, 1.0 - p_win - p_draw
    elif side == "draw":
        p_side, p_other = p_draw, p_win
    else:
        p_side, p_other = p_win, 1.0 - p_win - p_draw
    if lam_h is not None:
        sk_home = _skellam_home_win(lam_h, lam_a)
        sk_draw = _skellam_draw(lam_h, lam_a)
        sk_away = 1.0 - sk_home - sk_draw
        sk_side = {"home": sk_home, "away": sk_away, "draw": sk_draw}.get(side, sk_home)
        if abs(sk_side - p_side) * 100.0 > 3.0 or abs(sk_draw - p_draw) * 100.0 > 3.0:
            flags.append("MODEL_INCONSISTENT")
    return p_side, p_draw, p_other, flags


# ------------------------------------------------------------- recompute core

def _poisson_range_prob(lam, lo, hi):
    """P(lo <= X <= hi) for X ~ Poisson(lam); hi None means open-ended."""
    if hi is None:
        return poisson_over(lam, lo - 0.5)
    return poisson_under(lam, hi + 1.0) - poisson_under(lam, float(lo))


def _over_under_value(lam, line, is_over):
    """Probability (fraction) of an Over/Under line, push at half value.

    Half lines have no push. Whole lines: value = P(win) + 0.5*P(push),
    with P(push) = 1 - P(over) - P(under) from goat_pricing.
    """
    if is_over:
        p_win = poisson_over(lam, line)
    else:
        p_win = poisson_under(lam, line)
    if abs(line - round(line)) < 1e-9:  # whole line: push possible
        p_push = 1.0 - poisson_over(lam, line) - poisson_under(lam, line)
        return p_win + 0.5 * p_push, p_push
    return p_win, 0.0


def recompute_totals(verdict, lam_total):
    """Over/Under on total goals. Returns (prob_pct, basis, flags)."""
    line = _spec_line(verdict)
    is_over = _outcome_is_over(verdict)
    if lam_total is None or line is None or is_over is None:
        return None, "totals: no lambda_total or line in record", ["NO_BASIS"]
    value, p_push = _over_under_value(lam_total, line, is_over)
    basis = ("totals %s %.1f: lambda_total %.2f, Poisson P=%s%.1f%%"
             % ("Over" if is_over else "Under", line, lam_total,
                ("(win %.1f%% + 0.5*push %.1f%%) " % (value * 100, p_push * 100))
                if p_push > 0 else "", value * 100))
    return value * 100.0, basis, []


def recompute_team_totals(verdict, lam_h, lam_a):
    """Home/Away team total goals."""
    line = _spec_line(verdict)
    is_over = _outcome_is_over(verdict)
    market = (verdict.get("market") or "").lower()
    if lam_h is None or line is None or is_over is None:
        return None, "team totals: no team lambda or line in record", ["NO_BASIS"]
    if "home" in market:
        lam, who = lam_h, "home lambda %.2f" % lam_h
    elif "away" in market:
        lam, who = lam_a, "away lambda %.2f" % lam_a
    else:
        return None, "team totals: cannot tell home/away from market", ["NO_BASIS"]
    value, p_push = _over_under_value(lam, line, is_over)
    basis = ("team totals %s %.1f: %s, Poisson P=%.1f%%"
             % ("Over" if is_over else "Under", line, who, value * 100))
    return value * 100.0, basis, []


def _find_market_by_name(event, name):
    """A market entry from the live inventory by exact name, or None."""
    for m in ((event or {}).get("odds") or {}).get("markets") or []:
        if isinstance(m, dict) and (m.get("name") or "") == (name or ""):
            return m
    return None


_EXCLUDED_TOTALS_MARKET = {
    "Excluded Goals": "Goal Bounds",
    "Excluded Goals - Home": "Goal Bounds - Home",
    "Excluded Goals - Away": "Goal Bounds - Away",
    "Excluded Goals - 1st Half": "Goal Bounds - 1st Half",
    "Excluded Goals - 2nd Half": "Goal Bounds - 2nd Half",
}


def recompute_goal_bounds(verdict, lam_h, lam_a, lam_total, event=None):
    """Goal Bounds: P(lo <= goals <= hi), total or one team's goals."""
    outcome = (verdict.get("outcome") or "").strip()
    market = (verdict.get("market") or "")
    if event is not None:
        # FIX 1 (6 Dec 2026): book-first — the engine prices Goal
        # Bounds ranges off the book's exact-total partition now, so
        # the audit re-derives the same number from the live market.
        # This also covers exact totals ("2") and open tails ("3+"),
        # which the Poisson regex below cannot parse. No market, or
        # no complete partition -> NO_BASIS (abstain, never Poisson).
        live = _find_market_by_name(event, market)
        if live is None:
            return None, ("goal bounds: no %r market in the live "
                           "inventory — book partition unavailable"
                           % market), ["NO_BASIS"]
        val = goat_scoring.book_range_prob(live.get("outcomes") or {}, outcome)
        if val is None:
            return None, ("goal bounds: range %r cannot be resolved off "
                           "the live exact-total partition" % outcome), ["NO_BASIS"]
        basis = ("goal bounds %s %s: book exact-total partition "
                 "P=%.1f%% (FIX 1 — no Poisson)"
                 % (market, outcome, val * 100))
        return val * 100.0, basis, []
    m = re.match(r"(\d+)\s*-\s*(\d+)\+?$", outcome)
    if not m:
        return None, "goal bounds: unparseable outcome %r" % outcome, ["NO_BASIS"]
    lo, hi = int(m.group(1)), int(m.group(2))
    open_ended = outcome.endswith("+")
    market = (verdict.get("market") or "")
    if "Home" in market:
        lam, who = lam_h, "home lambda %.2f" % lam_h if lam_h is not None else "?"
    elif "Away" in market:
        lam, who = lam_a, "away lambda %.2f" % lam_a if lam_a is not None else "?"
    else:
        lam, who = lam_total, "lambda_total %.2f" % lam_total if lam_total is not None else "?"
    if lam is None:
        return None, "goal bounds: no lambda in record", ["NO_BASIS"]
    value = _poisson_range_prob(lam, lo, None if open_ended else hi)
    basis = ("goal bounds %s: %s, Poisson P(%d-%s)=%.1f%%"
             % (outcome, who, lo, ("%d+" % hi) if open_ended else str(hi),
                value * 100))
    return value * 100.0, basis, []


_EXCLUDED_OUTCOME_RE = re.compile(r"^(\d+)\+?$")


def _excluded_variant_lambda(verdict, lam_h, lam_a, lam_total):
    """The Poisson lambda for an Excluded Goals variant.

    Returns (lam, variant_label) or (None, reason). The variant is
    read off the market name: plain "Excluded Goals" is the match
    total; "- Home" / "- Away" is that team's full-match lambda;
    "- 1st Half" / "- 2nd Half" is that half's total lambda — the
    engine's stated half lambdas from the halves family reason
    first (the same source recompute_halves uses), else the
    full-match total split by the season half share
    (SEASON_FIRST_HALF_SHARE). No new lambda source is built: every
    number here is one the module already resolves or states.
    """
    market = (verdict.get("market") or "").strip()
    if market == "Excluded Goals":
        if lam_total is None:
            return None, "no lambda_total in record"
        return lam_total, "lambda_total %.2f" % lam_total
    if market == "Excluded Goals - Home":
        if lam_h is None:
            return None, "no home lambda in record"
        return lam_h, "home lambda %.2f" % lam_h
    if market == "Excluded Goals - Away":
        if lam_a is None:
            return None, "no away lambda in record"
        return lam_a, "away lambda %.2f" % lam_a
    if market in ("Excluded Goals - 1st Half", "Excluded Goals - 2nd Half"):
        half = "1" if "1st Half" in market else "2"
        stated = _parse_stated_half_lambdas(verdict)
        if stated is not None:
            lam = stated[0] if half == "1" else stated[1]
            return lam, "%sH total lambda %.2f (stated)" % (half, lam)
        if lam_total is None:
            return None, "no lambda_total in record"
        share = (SEASON_FIRST_HALF_SHARE if half == "1"
                 else 1.0 - SEASON_FIRST_HALF_SHARE)
        return lam_total * share, ("%sH total lambda %.2f (lambda_total "
                                   "%.2f x season %sH share %.3f)"
                                   % (half, lam_total * share, lam_total,
                                      half, share))
    return None, "unrecognised Excluded Goals market %r" % market


def recompute_excluded_goals(verdict, lam_h, lam_a, lam_total, event=None):
    """Excluded Goals: the market wins when the goal count is NOT the
    excluded number. From the module's existing total-goals Poisson
    model, exactly as the engine prices it (see the family reason:
    "P(total != k) = 1 - P(total = k)"):
      * outcome "N" (exact): P(win) = 1 - Poisson_pmf(lambda, N).
      * outcome "N+" (e.g. "3+", "5+"): the excluded set is N or
        more, so P(win) = P(X <= N-1) — the Under side of the
        N-0.5 line, via the module's own _over_under_value.
    The lambda is the variant lambda (_excluded_variant_lambda).
    Fires for both family keys (excluded_goals and
    excluded_number_of_goals) and for every market spelling in
    _MARKET_TO_FAMILY. Returns (prob_pct, basis, flags); NO_BASIS
    when the variant lambda cannot be resolved or the outcome does
    not parse — never a guess.
    """
    outcome = (verdict.get("outcome") or "").strip()
    m = _EXCLUDED_OUTCOME_RE.match(outcome)
    if not m:
        return None, ("excluded goals: unparseable outcome %r"
                      % outcome), ["NO_BASIS"]
    n = int(m.group(1))
    market = (verdict.get("market") or "").strip()
    if event is not None:
        # FIX 1 (6 Dec 2026): book-first — the engine prices Excluded
        # Goals off the book's exact-total partition now (1 - q(N) off
        # the corresponding Goal Bounds market), so the audit re-derives
        # the same number. No totals market, or no complete partition
        # (the 1st/2nd Half totals markets are not offered) -> NO_BASIS
        # (abstain, never Poisson).
        totals_name = _EXCLUDED_TOTALS_MARKET.get(market)
        if totals_name is None:
            return None, ("excluded goals: unrecognised Excluded Goals "
                           "market %r" % market), ["NO_BASIS"]
        live = _find_market_by_name(event, totals_name)
        if live is None:
            return None, ("excluded goals: no %r market in the live "
                           "inventory — book partition unavailable"
                           % totals_name), ["NO_BASIS"]
        val = goat_scoring.book_excluded_prob(live.get("outcomes") or {}, outcome)
        if val is None:
            return None, ("excluded goals: outcome %r cannot be resolved "
                           "off the live exact-total partition" % outcome), ["NO_BASIS"]
        basis = ("excluded goals %s %s: book exact-total partition "
                 "P(win) = %.1f%% (FIX 1 — no Poisson)"
                 % (market, outcome, val * 100))
        return val * 100.0, basis, []
    lam, who = _excluded_variant_lambda(verdict, lam_h, lam_a, lam_total)
    if lam is None:
        return None, "excluded goals: %s" % who, ["NO_BASIS"]
    market = (verdict.get("market") or "").strip()
    if outcome.endswith("+"):
        # Excluded N+ wins when the count is at most N-1.
        value, _ = _over_under_value(lam, n - 0.5, False)
        basis = ("excluded goals %s %s: %s, Poisson P(X <= %d) = %.1f%%"
                 % (market, outcome, who, n - 1, value * 100))
    else:
        # NOTE: _poisson_pmf is defined twice in this module; the
        # live one (line ~1290) takes (k, lam). The earlier (lam, k)
        # definition is shadowed and has no callers.
        p_exact = _poisson_pmf(n, lam)
        value = 1.0 - p_exact
        basis = ("excluded goals %s %s: %s, Poisson P(X = %d) = %.1f%% -> "
                 "P(win) = %.1f%%"
                 % (market, outcome, who, n, p_exact * 100, value * 100))
    return value * 100.0, basis, []


def recompute_corners(verdict, enrichment):
    """Team-total corners: Poisson from the blended expected rate.

    Engine convention (verified on all 10 Dec 2 corners picks): the
    expected rate is the mean of the team's last-5 corners-for average
    and the opponent's last-5 corners-against average. The pick must
    additionally be supported by the team's own corners-for rate: if
    Poisson from for_avg alone is >= 10pts below the claimed
    probability, the corner data contradicts the pick (fatal).

    F4 (3 Dec 2026): mirror the engine's F1 venue shift
    (goat_scoring.py corner_venue_adjust, CORNER_HOME_ADVANTAGE
    0.95): the picked team's expected rate moves by +/-0.475
    (home +, away -). A total-corners pick is audited as a total --
    the sum of both teams' venue-adjusted rates, whose shifts cancel
    -- not as one team's total. The for-only floor is likewise
    venue-adjusted (team-total) or summed across both teams (total).
    """
    line = _spec_line(verdict)
    is_over = _outcome_is_over(verdict)
    market = (verdict.get("market") or "")
    is_total = ("total corners" in market.lower()
                and "team total" not in market.lower())
    if line is None or is_over is None:
        return None, "corners: no line in record", ["NO_BASIS"]
    home_block = _corner_block(enrichment, "home")
    away_block = _corner_block(enrichment, "away")
    if home_block is None or away_block is None:
        return None, "corners: no non-goal rates in enrichment packet", ["NO_BASIS"]
    shift = CORNER_HOME_ADVANTAGE / 2.0  # 0.475, per corner_venue_adjust
    if is_total:
        # Total corners: each team's total is its own for average
        # with the opponent's against average, venue-adjusted; the
        # shifts cancel in the sum, so the total is the plain mean of
        # the four rates. The for-only floor is the sum of both
        # teams' corners-for averages.
        h = home_block.get("corners") or {}
        a = away_block.get("corners") or {}
        h_for = h.get("for_avg")
        h_agn = h.get("against_avg")
        a_for = a.get("for_avg")
        a_agn = a.get("against_avg")
        if None in (h_for, h_agn, a_for, a_agn):
            return None, "corners: corners for/against averages missing", ["NO_BASIS"]
        home_exp = (float(h_for) + float(a_agn)) / 2.0 + shift
        away_exp = (float(a_for) + float(h_agn)) / 2.0 - shift
        expected = home_exp + away_exp
        for_only = float(h_for) + float(a_for)
        n_for = h.get("for_n") or home_block.get("matches_with_data")
        value, _ = _over_under_value(expected, line, is_over)
        flags = []
        basis = ("corners total %.1f: home %.2f (for %.1f + opp against %.1f, "
                 "venue %+.3f) + away %.2f (for %.1f + opp against %.1f, "
                 "venue %+.3f) -> expected %.2f, Poisson P=%.1f%%"
                 % (line, home_exp, h_for, a_agn, shift,
                    away_exp, a_for, h_agn, -shift,
                    expected, value * 100))
        if is_over:
            p_for_only, _ = _over_under_value(for_only, line, True)
            claimed = float(verdict.get("raw_prob") or 0)
            if (p_for_only * 100.0) < claimed - DELTA_NOT:
                flags.append("CORNERS_FOR_CONTRADICTS")
                basis += ("; both teams' for-only total gives %.1f%%, %.1fpts below "
                          "claimed %.1f%% -- corner data contradicts the pick"
                          % (p_for_only * 100, claimed - p_for_only * 100, claimed))
        return value * 100.0, basis, flags
    # Team-total corners.
    home_side = "Home" in market
    team = home_block if home_side else away_block
    opp = away_block if home_side else home_block
    corners = team.get("corners") or {}
    opp_corners = opp.get("corners") or {}
    for_avg = corners.get("for_avg")
    against_avg = opp_corners.get("against_avg")
    n_for = corners.get("for_n") or team.get("matches_with_data")
    if for_avg is None or against_avg is None:
        return None, "corners: corners for/against averages missing", ["NO_BASIS"]
    venue = shift if home_side else -shift
    expected = (float(for_avg) + float(against_avg)) / 2.0 + venue
    value, _ = _over_under_value(expected, line, is_over)
    flags = []
    basis = ("corners %s %.1f: team for_avg %.1f (n=%s) + opp against_avg %.1f "
             "-> expected %.2f (venue %+.3f), Poisson P=%.1f%%"
             % ("Over" if is_over else "Under", line, for_avg, n_for,
                against_avg, expected, venue, value * 100))
    if is_over:
        p_for_only, _ = _over_under_value(float(for_avg) + venue, line, True)
        claimed = float(verdict.get("raw_prob") or 0)
        if (p_for_only * 100.0) < claimed - DELTA_NOT:
            flags.append("CORNERS_FOR_CONTRADICTS")
            basis += ("; team's own for-only rate gives %.1f%%, %.1fpts below "
                      "claimed %.1f%% -- corner data contradicts the pick"
                      % (p_for_only * 100, claimed - p_for_only * 100, claimed))
    return value * 100.0, basis, flags


def recompute_ah(verdict, lam_h, lam_a):
    """Asian handicap: Skellam push-adjusted cover (p_cover).

    The engine records raw_prob as the push-adjusted value (p_win +
    0.5*p_push = p_cover), so the audit compares the claimed raw
    against p_cover, not the outright (p_cover - 0.5*p_push). For
    half-lines p_push is exactly 0, so the value is unchanged there.
    For a leg whose claimed raw is the engine's p_cover, the new
    comparator can only shrink the delta versus the outright one
    (it cannot flip a currently-SUPPORTED leg); a claimed value
    below the outright — impossible from the engine, possible only
    from inconsistent input — would see its delta grow instead.
    """
    outcome = (verdict.get("outcome") or "").strip()
    m = re.match(r"(Home|Away)\s*\(([+-]?\d+\.?\d*)\)", outcome)
    if not m:
        return None, "AH: unparseable outcome %r" % outcome, ["NO_BASIS"]
    side = m.group(1).lower()
    line = float(m.group(2))
    flags = []
    spec = verdict.get("specifier") or ""
    sm = re.search(r"hcp\s*=\s*(-?\d+\.?\d*)", spec)
    if sm:
        hcp = float(sm.group(1))
        spec_line = hcp if side == "home" else -hcp
        if abs(spec_line - line) > 1e-9:
            flags.append("AH_SPEC_MISMATCH")
    if lam_h is None:
        return None, "AH: no goal lambdas in record", ["NO_BASIS"]
    p_cover, p_push = ah_cover_prob(lam_h, lam_a, line, side)
    basis = ("AH %s (%+.1f): lambda %.2f/%.2f, Skellam p_cover %.1f%% "
             "p_push %.1f%% -> p_cover %.1f%% (push-adjusted, matches engine raw)"
             % (side, line, lam_h, lam_a, p_cover * 100, p_push * 100,
                p_cover * 100))
    return p_cover * 100.0, basis, flags


_HCAP3WAY_RES = [
    re.compile(r"(Home|Draw|Away)\s*\((\d+)\s*:\s*(\d+)\)"),
    re.compile(r"\((\d+)\s*:\s*(\d+)\)\s*(Home|Draw|Away)"),
    re.compile(r"Handicap\s+(\d+)\s*:\s*(\d+)\s+(Home|Draw|Away)"),
]


def _parse_handicap_3way(text):
    """Parse (side, shift) from a handicap-3way label.

    shift is the head start given to the home team: Home (1:0)
    means shift +1, Away (0:1) means shift -1. Returns
    (side, shift) with side in ('home', 'draw', 'away'), or None.
    """
    if not text:
        return None
    m = _HCAP3WAY_RES[0].search(text)
    if m:
        return m.group(1).lower(), int(m.group(2)) - int(m.group(3))
    m = _HCAP3WAY_RES[1].search(text)
    if m:
        return m.group(3).lower(), int(m.group(1)) - int(m.group(2))
    m = _HCAP3WAY_RES[2].search(text)
    if m:
        return m.group(3).lower(), int(m.group(1)) - int(m.group(2))
    return None


def _handicap_3way_probs(lam_h, lam_a, shift):
    """Skellam margin probabilities (home, draw, away) for a 3-way handicap.

    Home wins iff the home margin d + shift > 0, draws iff == 0.
    Grid over scorelines 0-12 each side, as in recompute_btts.
    """
    pmf_h = [_poisson_pmf(k, lam_h) for k in range(13)]
    pmf_a = [_poisson_pmf(k, lam_a) for k in range(13)]
    p_home = p_draw = p_away = 0.0
    for gh in range(13):
        for ga in range(13):
            d = gh - ga + shift
            p = pmf_h[gh] * pmf_a[ga]
            if d > 0:
                p_home += p
            elif d == 0:
                p_draw += p
            else:
                p_away += p
    return p_home, p_draw, p_away


def recompute_handicap_3way(verdict, lam_h, lam_a):
    """Handicap 3-way: Skellam margin probabilities for the stated shift.

    No recompute existed for this family: a 3-way line was never
    audited. The basis is the pure-Skellam margin (the basis the
    early-A/C drivers price off); a driver that prices the
    Home (1:0) / Away (0:1) payoff off the blended DC union instead
    (early-B) can sit up to ~6pts from this recompute -- that known
    basis difference is named in audit_priced_lines, not hidden.
    Returns (prob_pct, basis, flags); NO_BASIS when no lambdas are
    cited or the side/shift cannot be parsed.
    """
    if lam_h is None or lam_a is None:
        return None, "handicap_3way: no goal lambdas in record", ["NO_BASIS"]
    text = "%s %s" % (verdict.get("market") or "", verdict.get("outcome") or "")
    parsed = _parse_handicap_3way(text)
    if parsed is None:
        return None, ("handicap_3way: unparseable market/outcome %r"
                      % text.strip()), ["NO_BASIS"]
    side, shift = parsed
    p_home, p_draw, p_away = _handicap_3way_probs(lam_h, lam_a, shift)
    probs = {"home": p_home, "draw": p_draw, "away": p_away}
    value = probs[side]
    h, a = max(shift, 0), max(-shift, 0)
    basis = ("handicap_3way %s (%d:%d): lambda %.2f/%.2f, Skellam margin "
             "H %.1f%% / D %.1f%% / A %.1f%%"
             % (side, h, a, lam_h, lam_a, p_home * 100, p_draw * 100,
                p_away * 100))
    return value * 100.0, basis, []


def recompute_half_1x2(verdict, enrichment, lam_h, lam_a):
    """1st/2nd Half 1X2: P(side wins that half) from half-lambda Skellam.

    NE28 (F2): a half-time result pick was recomputed with FULL-match
    lambdas (Dundee v Celtic 1H Away: 62.7% vs the half-lambda ~46.9%),
    so a wrong pick looked merely weak. The half win probability comes
    from _half_win_prob_from_lambdas (observed half rates shrunk to
    the season half-lambda, quarantined to the season rate for n<3);
    a Draw outcome takes the half-draw probability.
    """
    market = verdict.get("market") or ""
    half = ("1" if ("1st Half" in market or "1H" in market) else
            "2" if ("2nd Half" in market or "2H" in market) else None)
    if half is None:
        return None, "half 1X2: cannot tell 1H/2H from market %r" % market, ["NO_BASIS"]
    block = _halves_block(enrichment)
    res = _half_win_prob_from_lambdas(block, lam_h, lam_a, half)
    if res is None:
        return None, "half 1X2: no halves data in packet", ["NO_BASIS"]
    p_home, p_away, n = res
    p_draw = 1.0 - p_home - p_away
    side = _selected_side(verdict)
    flags = ["HALVES_QUARANTINED"] if n < 3 else []
    basis = ("half 1X2 %s %sH: half Skellam H %.1f%% / D %.1f%% / A %.1f%% "
             "(n=%d%s)"
             % (side, half, p_home * 100, p_draw * 100, p_away * 100, n,
                ", quarantined" if n < 3 else ""))
    if side == "draw":
        return p_draw * 100.0, basis, flags
    if side == "away":
        return p_away * 100.0, basis, flags
    if side == "home":
        return p_home * 100.0, basis, flags
    return None, "half 1X2: cannot tell side from outcome", ["NO_BASIS"]


def recompute_1x2(verdict, lam_h, lam_a):
    """1X2 from Skellam on the cited lambdas (fallback: model fields)."""
    side = _selected_side(verdict)
    if lam_h is None:
        p_side, p_draw, _, mflags = _oriented_model_probs(verdict, None, None)
        if p_side is None:
            return None, "1X2: no lambdas and no model fields", ["NO_BASIS"]
        return (p_side * 100.0,
                "1X2 %s: no lambda cited; recorded model field %.1f%%"
                % (side, p_side * 100), ["FALLBACK_MODEL_FIELDS"] + mflags)
    sk_home = _skellam_home_win(lam_h, lam_a)
    sk_draw = _skellam_draw(lam_h, lam_a)
    sk_away = 1.0 - sk_home - sk_draw
    probs = {"home": sk_home, "away": sk_away, "draw": sk_draw}
    value = probs.get(side)
    if value is None:
        return None, "1X2: cannot tell side from outcome", ["NO_BASIS"]
    _, _, _, mflags = _oriented_model_probs(verdict, lam_h, lam_a)
    basis = ("1X2 %s: lambda %.2f/%.2f, Skellam H %.1f%% / D %.1f%% / A %.1f%%"
             % (side, lam_h, lam_a, sk_home * 100, sk_draw * 100,
                sk_away * 100))
    # A-F9: compare the full H/D/A triple from the family reason, not
    # only the selected side. The triple is the BLENDED model 1X2, so
    # a gap vs pure Skellam is the blend (informational,
    # MODEL_INCONSISTENT, as for the recorded fields); but the triple
    # must sum to 100 -- a sum failure is a definitional error in the
    # record itself and is flagged PRICED_1X2_SUM_MISMATCH.
    triple = _parse_1x2_triple(verdict)
    if triple is not None:
        ph, pd, pa, tsrc = triple
        total = (ph + pd + pa) * 100.0
        basis += ("; reason triple (%s) H %.1f%% / D %.1f%% / A %.1f%% "
                  "(sum %.1f%%)"
                  % (tsrc, ph * 100, pd * 100, pa * 100, total))
        if abs(total - 100.0) > 0.5:
            mflags.append("PRICED_1X2_SUM_MISMATCH")
        worst = max(abs(a - b) * 100.0
                    for a, b in zip((ph, pd, pa),
                                    (sk_home, sk_draw, sk_away)))
        if worst > 3.0 and "MODEL_INCONSISTENT" not in mflags:
            mflags.append("MODEL_INCONSISTENT")
    return value * 100.0, basis, mflags


def recompute_dnb_dc(verdict, lam_h, lam_a, family):
    """DNB / DC: probability from the record's own model fields.

    NE28 (F3): the old recompute verified the engine's recorded
    raw_prob against the SAME wrong definition the engine used (DNB =
    P(not lose) = p_win + p_draw), so it could never catch the error;
    and for DC X2 it added the home win probability instead of the
    away one (batch 6, 2 Dec 2026: Cailungo 42.2% vs true 80.7%).
    The recompute now verifies the DEFINITION arithmetic against the
    record's own stated model fields (p_win / p_draw):
      * DNB: p_side_win / (1 - p_draw) — the push-adjusted win
        probability required by rule 25. A recorded raw that matches
        P(not lose) or the bare win probability instead is flagged
        (DNB_RAW_IS_NOT_LOSE / DNB_RAW_IS_WIN_PROB).
      * DC: 1X = p_home + p_draw, X2 = p_draw + p_away, 12 = 1 - p_draw
        (p_win is the HOME win probability for DC, so
        p_away = 1 - p_win - p_draw; for DNB p_win is the SELECTED
        side's win probability).
    The Skellam value from the cited lambdas is the cross-check: a
    >3pt disagreement with the field-based value is flagged
    MODEL_INCONSISTENT. When no model fields are recorded, the
    Skellam value is the primary (flagged FALLBACK_MODEL_FIELDS).
    Convention note (2 Dec 2026): the CURRENT engine records DC
    p_win as the HOME win probability (NE7), but the 2 Dec MORNING
    board recorded it as the SELECTED side's win probability for X2
    picks (Cailungo p_win 0.578 = the away win prob; raw 80.7% =
    p_draw + p_win). For an X2 pick the convention is therefore
    disambiguated from the record's own raw_prob — the union raw
    matches is the convention in force (1X and 12 are unambiguous:
    the selected side is home / the union is 1 - p_draw). DNB is
    uniform: p_win is always the selected side's win probability
    (batch 4's rule-25 comment, all three batches).
    The rule-25 EV (dnb_ev / dc_ev) is checked separately as arithmetic.
    """
    mflags = []
    # Which DC leg this is (needed before the fields are oriented).
    leg = None
    if family != "draw_no_bet":
        outcome = (verdict.get("outcome") or "").strip().lower()
        leg = {"home or draw": "1X", "1x": "1X", "1 or x": "1X",
               "draw or away": "X2", "x2": "X2", "x or 2": "X2",
               "home or away": "12", "12": "12", "1 or 2": "12"}.get(outcome)
        if leg is None:
            return None, "DC: unparseable outcome %r" % verdict.get("outcome"), ["NO_BASIS"]
    # Skellam values from the cited lambdas (cross-check / fallback).
    sk = None
    if lam_h is not None and lam_a is not None:
        sk_home = _skellam_home_win(lam_h, lam_a)
        sk_draw = _skellam_draw(lam_h, lam_a)
        sk_away = 1.0 - sk_home - sk_draw
        sk = (sk_home, sk_draw, sk_away)
    # Primary: the recorded model fields.
    p_win = _fnum(verdict.get("p_win"))
    p_draw = _fnum(verdict.get("p_draw"))
    side = _selected_side(verdict)
    basis_src = "recorded model fields"
    if (p_win is not None and p_draw is not None
            and 0.0 <= p_win + p_draw <= 1.0):
        if family == "draw_no_bet":
            # p_win is the selected side's win probability.
            p_home = (1.0 - p_win - p_draw if side == "away" else p_win)
            p_away = 1.0 - p_home - p_draw
        elif leg == "X2":
            # X2: p_win may be the home win prob (current engine) or
            # the away win prob (2 Dec morning board). Disambiguate
            # from the record's own raw: the union raw matches is the
            # convention in force. Default (no raw): home.
            p_home = p_win
            p_away = 1.0 - p_win - p_draw
            raw = _fnum(verdict.get("raw_prob"))
            if raw is not None:
                u_sel = (p_draw + p_win) * 100.0
                u_home = (1.0 - p_win) * 100.0
                if abs(raw - u_sel) < abs(raw - u_home):
                    p_home, p_away = 1.0 - p_win - p_draw, p_win
                    basis_src = ("recorded model fields "
                                 "(p_win read as away win prob)")
        else:
            # DC 1X / 12: p_win is the HOME win probability (NE7).
            p_home = p_win
            p_away = 1.0 - p_win - p_draw
    elif sk is not None:
        p_home, p_draw, p_away = sk
        basis_src = ("Skellam lambdas H=%.2f A=%.2f" % (lam_h, lam_a))
        mflags.append("FALLBACK_MODEL_FIELDS")
    else:
        return None, "%s: no model fields and no lambdas" % family, ["NO_BASIS"]
    if p_draw >= 1.0:
        return None, "%s: p_draw %.3f leaves no win mass" % (family, p_draw), ["NO_BASIS"]
    if family == "draw_no_bet":
        p_side_win = p_away if side == "away" else p_home
        value = p_side_win / (1.0 - p_draw)
        basis = ("DNB %s: p_win %.1f%% / (1 - p_draw %.1f%%) = %.1f%% "
                 "(push-adjusted) [%s]"
                 % (side, p_side_win * 100, p_draw * 100, value * 100,
                    basis_src))
        # Flag a recorded raw that matches the OLD (wrong) bases.
        raw = _fnum(verdict.get("raw_prob"))
        if raw is not None:
            not_lose = (p_side_win + p_draw) * 100.0
            win_pct = p_side_win * 100.0
            if (abs(raw - not_lose) < 1.0
                    and abs(raw - value * 100.0) > 1.0):
                mflags.append("DNB_RAW_IS_NOT_LOSE")
                basis += (" recorded raw %.1f%% matches P(not lose) %.1f%%, "
                          "not the push-adjusted value." % (raw, not_lose))
            elif (abs(raw - win_pct) < 1.0
                    and abs(raw - value * 100.0) > 1.0):
                mflags.append("DNB_RAW_IS_WIN_PROB")
                basis += (" recorded raw %.1f%% matches the bare win "
                          "probability %.1f%%, not the push-adjusted value."
                          % (raw, win_pct))
        # Cross-check the field-based value against Skellam.
        if sk is not None:
            sk_side = sk[2] if side == "away" else sk[0]
            sk_value = sk_side / (1.0 - sk[1])
            if abs(sk_value - value) * 100.0 > 3.0:
                mflags.append("MODEL_INCONSISTENT")
    else:
        if leg == "1X":
            value = p_home + p_draw
            basis = ("DC %s (1X): p_home %.1f%% + p_draw %.1f%% = %.1f%% [%s]"
                     % (verdict.get("outcome"), p_home * 100, p_draw * 100,
                        value * 100, basis_src))
        elif leg == "X2":
            value = p_draw + p_away
            basis = ("DC %s (X2): p_draw %.1f%% + p_away %.1f%% = %.1f%% [%s]"
                     % (verdict.get("outcome"), p_draw * 100, p_away * 100,
                        value * 100, basis_src))
        else:
            value = 1.0 - p_draw
            basis = ("DC %s (12): 1 - p_draw %.1f%% = %.1f%% [%s]"
                     % (verdict.get("outcome"), p_draw * 100, value * 100,
                        basis_src))
        # Cross-check the field-based value against Skellam.
        if sk is not None:
            if leg == "1X":
                sk_value = sk[0] + sk[1]
            elif leg == "X2":
                sk_value = sk[1] + sk[2]
            else:
                sk_value = 1.0 - sk[1]
            if abs(sk_value - value) * 100.0 > 3.0:
                mflags.append("MODEL_INCONSISTENT")
    return value * 100.0, basis, mflags


def _poisson_pmf(k, lam):
    """P(X = k) for X ~ Poisson(lam). Local (goat_pricing exposes only
    the cumulative helpers); the 0..12 grid matches rederive's
    MAX_GOALS and truncates < 0.1pt of tail for lambdas <= 4."""
    if k < 0 or lam < 0:
        return 0.0
    return math.exp(-lam) * lam ** k / math.factorial(k)


def recompute_btts(verdict, lam_h, lam_a):
    """BTTS / GG-NG 2+ / No Draw BTTS: joint-Poisson probability.

    NE28 (F2): this family had NO audit recompute at all, so a GG/NG
    2+ pick priced with the plain-BTTS probability sailed through
    (Ouchy 94.8% vs ~19%, 2 Dec 2026). The line is parsed from the
    market/outcome ("2+" -> both teams score >= 2; default >= 1) and
    the no-draw condition (H != A) applied when the market says
    "No Draw". Outcome "Yes" takes P(both >= k [, H != A]); "No"
    takes its complement. Returns (prob_percent, basis, flags);
    NO_BASIS when no lambdas are cited.
    """
    if lam_h is None or lam_a is None:
        return None, "btts: no lambdas cited", ["NO_BASIS"]
    market = verdict.get("market") or ""
    outcome = (verdict.get("outcome") or "").strip()
    text = "%s %s" % (market, outcome)
    m_line = re.search(r"(\d+)\s*\+", text)
    threshold = int(m_line.group(1)) if m_line else 1
    no_draw = "no draw" in market.lower()
    pmf_h = [_poisson_pmf(k, lam_h) for k in range(13)]
    pmf_a = [_poisson_pmf(k, lam_a) for k in range(13)]
    p_both = 0.0
    for gh in range(13):
        for ga in range(13):
            if gh >= threshold and ga >= threshold:
                if no_draw and gh == ga:
                    continue
                p_both += pmf_h[gh] * pmf_a[ga]
    value = p_both if outcome.lower() in ("yes", "y", "gg") else 1.0 - p_both
    basis = ("btts %s %s: lambdas H=%.2f A=%.2f, both>=%d%s -> %.1f%%"
             % (market, outcome, lam_h, lam_a, threshold,
                ", no draw" if no_draw else "", value * 100))
    return value * 100.0, basis, []


def _rt_side_prob(lam_h, lam_a, side):
    """Skellam P(result side) for 'home'/'draw'/'away' (fraction)."""
    if side == "home":
        return _skellam_home_win(lam_h, lam_a)
    if side == "away":
        return _skellam_home_win(lam_a, lam_h)
    return _skellam_draw(lam_h, lam_a)


def _rt_grid_joint(lam_h, lam_a, sides, line, over):
    """Exact P(result in `sides` AND total over/under `line`).

    Small local grid sum over scorelines 0-12 each side -- the same
    exact grid as the engine's Fix 1. Whole lines count the push as
    a win for Under (total <= line) and a loss for Over, matching
    Fix 1.
    """
    pmf_h = [_poisson_pmf(k, lam_h) for k in range(13)]
    pmf_a = [_poisson_pmf(k, lam_a) for k in range(13)]
    tot = 0.0
    for gh in range(13):
        for ga in range(13):
            if gh > ga:
                s = "home"
            elif gh < ga:
                s = "away"
            else:
                s = "draw"
            if s not in sides:
                continue
            if over and gh + ga <= line:
                continue
            if not over and gh + ga > line:
                continue
            tot += pmf_h[gh] * pmf_a[ga]
    return tot


def _rt_grid_btts_joint(lam_h, lam_a, sides):
    """Exact P(result in `sides` AND both teams score >= 1)."""
    pmf_h = [_poisson_pmf(k, lam_h) for k in range(13)]
    pmf_a = [_poisson_pmf(k, lam_a) for k in range(13)]
    tot = 0.0
    for gh in range(13):
        for ga in range(13):
            if gh < 1 or ga < 1:
                continue
            if gh > ga:
                s = "home"
            elif gh < ga:
                s = "away"
            else:
                s = "draw"
            if s in sides:
                tot += pmf_h[gh] * pmf_a[ga]
    return tot


def _rt_total_prob(lam_h, lam_a, line, over):
    """P(total over/under `line`) from the same 0-12 grid."""
    pmf_h = [_poisson_pmf(k, lam_h) for k in range(13)]
    pmf_a = [_poisson_pmf(k, lam_a) for k in range(13)]
    tot = 0.0
    for gh in range(13):
        for ga in range(13):
            if over and gh + ga > line:
                tot += pmf_h[gh] * pmf_a[ga]
            if not over and gh + ga <= line:
                tot += pmf_h[gh] * pmf_a[ga]
    return tot


def recompute_result_and_totals(verdict, lam_h, lam_a):
    """Result & Total Goals joints and Result-or-Total unions.

    Independent recompute from the cited lambdas with the same exact
    0-12 Poisson grid as the engine's Fix 1 (a small local grid sum
    -- the engine is NOT imported). The union is computed entirely
    on the grid basis (Skellam side + grid total - exact grid joint)
    so the three terms share one distribution. Parses side + line +
    direction from the pick's market/outcome/specifier:
      * '&' joints: market '1X2 & Over/Under' / 'Double Chance &
        Total' / '1X2 & GG/NG', outcome 'Home & Over 2.5',
        'Home/Draw & Over 1.5', 'Home & yes' (GG) / 'Home & no' (NG).
      * 'or' unions: market 'Home/Away/Draw Team Or Over/Under X.5'
        (outcome Yes/No, specifier total=X) and '... Or GG'.
    Or-Clean-Sheet has no recompute yet (NO_BASIS, named). Keeps the
    NO_BASIS return when no lambdas are cited. No change to the
    delta thresholds: the existing >=10 NOT_SUPPORTED / >=5 WEAKLY
    bands apply to R&T legs for the first time.
    """
    if lam_h is None or lam_a is None:
        return None, "result_and_totals: no lambdas cited", ["NO_BASIS"]
    market = (verdict.get("market") or "").strip()
    outcome = (verdict.get("outcome") or "").strip()
    low_market = market.lower()
    low_outcome = outcome.lower()
    # ---- 'or' unions ------------------------------------------------
    if " or " in low_market:
        if "clean sheet" in low_market:
            return None, ("result_and_totals: no independent recompute "
                          "for Or Clean Sheet yet"), ["NO_BASIS"]
        if low_market.startswith("home"):
            side = "home"
        elif low_market.startswith("away"):
            side = "away"
        elif low_market.startswith("draw"):
            side = "draw"
        else:
            return None, ("result_and_totals: unparseable OR market %r"
                          % market), ["NO_BASIS"]
        p_side = _rt_side_prob(lam_h, lam_a, side)
        if "gg" in low_market:
            p_line = _rt_grid_btts_joint(lam_h, lam_a,
                                         ["home", "draw", "away"])
            p_joint = _rt_grid_btts_joint(lam_h, lam_a, [side])
            line_txt = "GG"
        else:
            line = _spec_line(verdict)
            if line is None:
                return None, ("result_and_totals: no total line in "
                              "specifier %r"
                              % (verdict.get("specifier") or "")), ["NO_BASIS"]
            over = "over" in low_market
            p_line = _rt_total_prob(lam_h, lam_a, line, over)
            p_joint = _rt_grid_joint(lam_h, lam_a, [side], line, over)
            line_txt = "%s %.1f" % ("Over" if over else "Under", line)
        union = p_side + p_line - p_joint
        if low_outcome in ("yes", "y"):
            value, which = union, "Yes"
        elif low_outcome in ("no", "n"):
            value, which = 1.0 - union, "No"
        else:
            return None, ("result_and_totals: unparseable OR outcome %r"
                          % outcome), ["NO_BASIS"]
        basis = ("result or totals %s or %s (%s): lambda %.2f/%.2f, "
                 "P(side) %.1f%% + P(line) %.1f%% - P(joint) %.1f%% -> %.1f%%"
                 % (side, line_txt, which, lam_h, lam_a, p_side * 100,
                    p_line * 100, p_joint * 100, value * 100))
        return value * 100.0, basis, []
    # ---- '&' joints ---------------------------------------------------
    if " & " in low_outcome:
        left, right = low_outcome.split(" & ", 1)
        sides = []
        for tok in left.split("/"):
            tok = tok.strip()
            if tok in ("home", "draw", "away"):
                sides.append(tok)
        if not sides:
            return None, ("result_and_totals: unparseable joint side %r"
                          % outcome), ["NO_BASIS"]
        right = right.strip()
        if right in ("gg", "yes", "y"):
            p_joint = _rt_grid_btts_joint(lam_h, lam_a, sides)
            basis = ("result and totals %s & GG: lambda %.2f/%.2f, exact "
                     "grid joint %.1f%%"
                     % ("/".join(sides), lam_h, lam_a, p_joint * 100))
            return p_joint * 100.0, basis, []
        if right in ("ng", "no", "n"):
            p_side = sum(_rt_side_prob(lam_h, lam_a, s) for s in sides)
            p_joint = p_side - _rt_grid_btts_joint(lam_h, lam_a, sides)
            basis = ("result and totals %s & NG: lambda %.2f/%.2f, exact "
                     "grid joint %.1f%%"
                     % ("/".join(sides), lam_h, lam_a, p_joint * 100))
            return p_joint * 100.0, basis, []
        m = re.match(r"(over|under)\s+(\d+\.?\d*)", right)
        if not m:
            return None, ("result_and_totals: unparseable joint line %r"
                          % outcome), ["NO_BASIS"]
        over = m.group(1) == "over"
        line = float(m.group(2))
        value = _rt_grid_joint(lam_h, lam_a, sides, line, over)
        basis = ("result and totals %s & %s %.1f: lambda %.2f/%.2f, exact "
                 "grid joint %.1f%%"
                 % ("/".join(sides), "Over" if over else "Under", line,
                    lam_h, lam_a, value * 100))
        return value * 100.0, basis, []
    return None, ("result_and_totals: unparseable market/outcome %r / %r"
                  % (market, outcome)), ["NO_BASIS"]


# ------------------------------------------------------------- halves markets

def _parse_stated_half_lambdas(verdict):
    """Parse 'Half lambdas 1H X / 2H Y (halves n=N)' from the halves
    family reason. Returns (lam_1h, lam_2h, n) or None."""
    fams = verdict.get("evaluated_families") or {}
    reason = (fams.get("halves") or {}).get("reason") or ""
    m = re.search(r"Half lambdas 1H\s*(\d+\.?\d*)\s*/\s*2H\s*(\d+\.?\d*)"
                  r"\s*\(halves n=(\d+)\)", reason)
    if not m:
        return None
    try:
        return float(m.group(1)), float(m.group(2)), int(m.group(3))
    except ValueError:
        return None


def _half_outcome_prob(lam_obs, lam_season, n, line, is_over):
    """Shrunk probability of a half-level Over/Under outcome.

    The observed rate is the Poisson probability of the outcome under
    the observed halves lambda; the season rate is the same probability
    under the season half-lambda. halves_rate_shrunk shrinks the
    observed rate to the season prior (k=6) and quarantines n < 3,
    returning the season rate outright. Returns (prob_pct, quarantined).
    """
    obs_rate, _ = _over_under_value(lam_obs, line, is_over)
    season_rate, _ = _over_under_value(lam_season, line, is_over)
    shrunk, quarantined = halves_rate_shrunk(obs_rate, n, season_rate,
                                              k=HALVES_K)
    return shrunk * 100.0, quarantined


_DC_LEG = {"home or draw": "1X", "1x": "1X", "1 or x": "1X",
           "draw or away": "X2", "x2": "X2", "x or 2": "X2",
           "home or away": "12", "12": "12", "1 or 2": "12"}

_STATED_2H_SPLIT_RE = re.compile(
    r"2H lambdas H\s*(\d+\.?\d*)\s*/\s*A\s*(\d+\.?\d*)")


def _is_2h_double_chance(verdict):
    """True only for a 2nd Half Double Chance pick itself.

    Identified by market name AND outcome, never by the family key
    alone: the `halves` key is also the canonical key for 1H/2H
    totals, half team totals, Win Either Half and Both Halves, so a
    key-only test would hijack those markets. A 1st Half Double
    Chance (not offered on this board) does not match either — the
    arm below is second-half only.
    """
    market = (verdict.get("market") or "").strip().lower()
    outcome = (verdict.get("outcome") or "").strip().lower()
    return ("2nd half" in market and "double chance" in market
            and outcome in _DC_LEG)


def _parse_stated_2h_split(verdict):
    """Parse '2H lambdas H x / A y' from the halves_double_chance
    family reason. Returns (lam_h_2h, lam_a_2h) or None."""
    fams = verdict.get("evaluated_families") or {}
    reason = (fams.get("halves_double_chance") or {}).get("reason") or ""
    m = _STATED_2H_SPLIT_RE.search(reason)
    if not m:
        return None
    try:
        return float(m.group(1)), float(m.group(2))
    except ValueError:
        return None


def _dc_union_from_half_probs(p_home, p_draw, p_away, leg):
    """Double Chance union (fraction) from half win/draw/away probs."""
    if leg == "1X":
        return p_home + p_draw
    if leg == "X2":
        return p_draw + p_away
    return 1.0 - p_draw  # 12


def recompute_halves_double_chance(verdict, enrichment, lam_h, lam_a):
    """2nd Half Double Chance: the DC union from the second-half
    Skellam distribution the module already has.

    The outcome (1X / X2 / 12) is a union of second-half results,
    so it follows from the second-half win/draw/away probabilities:
    1X = P(home wins 2H) + P(draw 2H), X2 = P(draw 2H) + P(away wins
    2H), 12 = 1 - P(draw 2H). The half probabilities come from the
    module's existing second-half goal model, in the same ladder
    order _recompute_both_halves uses (packet, then stated):
      1. primary: _half_win_prob_from_lambdas (the goal-timing
         halves rates shrunk to the season half-lambdas, quarantined
         to the season rate for n < 3) — the same derivation Win
         Either Half and the half 1X2 arm use;
      2. the engine's stated 2H split lambdas from the
         halves_double_chance family reason ("2H lambdas H x / A y"),
         direct Skellam, no shrinkage (they are already the
         engine's cited 2H rates);
      3. the season split of the full-match lambdas (2H share
         1 - SEASON_FIRST_HALF_SHARE), direct Skellam — last
         resort only; it is the weakest basis and is named as such.
    A > 5pt gap between the primary derivation and the stated-split
    Skellam (when both exist) is flagged HALF_DC_STATED_GAP —
    informational only, mirroring HALF_WIN_FIELDS_DISAGREE on Win
    Either Half: the stated lambdas are the unshrunk version of the
    same packet rates, so a gap is shrinkage by design, not an
    error. Returns (prob_pct, basis, flags); NO_BASIS only when no
    source at all is available.
    """
    outcome = (verdict.get("outcome") or "").strip().lower()
    leg = _DC_LEG.get(outcome)
    if leg is None:
        return None, ("2H double chance: unparseable outcome %r"
                      % verdict.get("outcome")), ["NO_BASIS"]
    flags = []
    block = _halves_block(enrichment)
    res = _half_win_prob_from_lambdas(block, lam_h, lam_a, "2")
    stated = _parse_stated_2h_split(verdict)
    if res is not None:
        p_home, p_away, n = res
        p_draw = 1.0 - p_home - p_away
        value = _dc_union_from_half_probs(p_home, p_draw, p_away, leg)
        if n < 3:
            flags.append("HALVES_QUARANTINED")
        basis = ("2H double chance %s (%s): halves lambdas give P(home "
                 "wins 2H) %.1f%% / P(draw 2H) %.1f%% / P(away wins 2H) "
                 "%.1f%% (n=%d%s) -> %.1f%%"
                 % (leg, verdict.get("outcome"), p_home * 100,
                    p_draw * 100, p_away * 100, n,
                    ", quarantined" if n < 3 else "", value * 100))
        if stated is not None:
            sk_home = _skellam_home_win(stated[0], stated[1])
            sk_draw = _skellam_draw(stated[0], stated[1])
            sk_away = 1.0 - sk_home - sk_draw
            sk_value = _dc_union_from_half_probs(sk_home, sk_draw, sk_away,
                                                 leg)
            basis += ("; stated 2H lambdas H %.2f / A %.2f give %.1f%%"
                      % (stated[0], stated[1], sk_value * 100))
            if abs(sk_value - value) * 100.0 > DELTA_WEAK:
                flags.append("HALF_DC_STATED_GAP")
        return value * 100.0, basis, flags
    if stated is not None:
        sk_home = _skellam_home_win(stated[0], stated[1])
        sk_draw = _skellam_draw(stated[0], stated[1])
        sk_away = 1.0 - sk_home - sk_draw
        value = _dc_union_from_half_probs(sk_home, sk_draw, sk_away, leg)
        basis = ("2H double chance %s (%s): fallback, stated 2H lambdas "
                 "H %.2f / A %.2f -> P(home wins 2H) %.1f%% / P(draw 2H) "
                 "%.1f%% / P(away wins 2H) %.1f%% -> %.1f%%"
                 % (leg, verdict.get("outcome"), stated[0], stated[1],
                    sk_home * 100, sk_draw * 100, sk_away * 100,
                    value * 100))
        return value * 100.0, basis, []
    if lam_h is not None and lam_a is not None:
        share = 1.0 - SEASON_FIRST_HALF_SHARE
        lh, la = lam_h * share, lam_a * share
        sk_home = _skellam_home_win(lh, la)
        sk_draw = _skellam_draw(lh, la)
        sk_away = 1.0 - sk_home - sk_draw
        value = _dc_union_from_half_probs(sk_home, sk_draw, sk_away, leg)
        basis = ("2H double chance %s (%s): fallback, season-split 2H "
                 "lambdas H %.2f / A %.2f (full-match %.2f/%.2f x 2H "
                 "share %.3f) -> P(home wins 2H) %.1f%% / P(draw 2H) "
                 "%.1f%% / P(away wins 2H) %.1f%% -> %.1f%%"
                 % (leg, verdict.get("outcome"), lh, la, lam_h, lam_a,
                    share, sk_home * 100, sk_draw * 100, sk_away * 100,
                    value * 100))
        return value * 100.0, basis, []
    return None, ("2H double chance: no halves data, no stated 2H "
                  "lambdas, no full-match lambdas to split"), ["NO_BASIS"]


def recompute_halves(verdict, enrichment, lam_h, lam_a, lam_total):
    """1H/2H totals, half team totals, Win Either Half, Both Halves.

    Halves lambdas come from goal_timing_halves (last-10 played
    matches); the season prior is the full-match lambda split evenly
    across halves. n < 3 quarantines the observed rate (season prior
    used outright, per the NE7 contract).
    """
    market = (verdict.get("market") or "")
    # 6 Dec 2026 (board-blocker fix): a 2nd Half Double Chance pick
    # keyed under the canonical `halves` family routes here, not to
    # the halves-totals path below (it has no line to price). The
    # test is market + outcome, never the key alone — see
    # _is_2h_double_chance.
    if _is_2h_double_chance(verdict):
        return recompute_halves_double_chance(verdict, enrichment,
                                              lam_h, lam_a)
    block = _halves_block(enrichment)
    flags = []
    is_either_half = "Either Half" in market
    is_both_halves = market.startswith("Both Halves")
    half = "1" if ("1st Half" in market or "1H" in market) else \
           "2" if ("2nd Half" in market or "2H" in market) else None

    if is_either_half:
        return _recompute_either_half(verdict, block, lam_h, lam_a)
    if is_both_halves:
        return _recompute_both_halves(verdict, block, lam_total)
    if half is None:
        return None, "halves: cannot tell 1H/2H from market %r" % market, ["NO_BASIS"]

    line = _spec_line(verdict)
    is_over = _outcome_is_over(verdict)
    if line is None or is_over is None:
        return None, "halves: no line/direction in record", ["NO_BASIS"]

    # Team-total halves (e.g. "1st Half - Home O/U", "2nd Half - Away
    # Team Total") use one team's halves lambda; match totals use both.
    team_side = None
    if "Home" in market:
        team_side = "home"
    elif "Away" in market:
        team_side = "away"
    if block is None:
        return None, "halves: no goal_timing_halves in packet", ["NO_BASIS"]

    if team_side is not None:
        matches, avg1, avg2 = _halves_side(block, team_side)
        lam_obs = avg1 if half == "1" else avg2
        lam_team = lam_h if team_side == "home" else lam_a
        share = SEASON_FIRST_HALF_SHARE if half == "1" else 1.0 - SEASON_FIRST_HALF_SHARE
        lam_season = (lam_team * share) if lam_team is not None else None
        who = "%s %sH lambda" % (team_side, half)
    else:
        mh, h1, h2 = _halves_side(block, "home")
        ma, a1, a2 = _halves_side(block, "away")
        if mh is None or ma is None:
            return None, "halves: halves matches missing", ["NO_BASIS"]
        matches = min(mh, ma)
        lam_obs = (h1 if half == "1" else h2) + (a1 if half == "1" else a2) \
            if (h1 is not None and a1 is not None and h2 is not None
                and a2 is not None) else None
        share = SEASON_FIRST_HALF_SHARE if half == "1" else 1.0 - SEASON_FIRST_HALF_SHARE
        lam_season = (lam_total * share) if lam_total is not None else None
        who = "%sH total lambda" % half
        # The engine states its own half lambdas in the halves family
        # reason ("Half lambdas 1H X / 2H Y (halves n=N)") on 30
        # fixtures. When present, the stated lambda is the cited
        # basis for the pick and is used as the observed lambda (with
        # its stated n); a material gap to the packet's halves
        # averages is flagged, not silently papered over.
        stated = _parse_stated_half_lambdas(verdict)
        if stated is not None:
            st_lam, st_n = stated[0] if half == "1" else stated[1], stated[2]
            if lam_obs is not None and abs(st_lam - lam_obs) > 0.3:
                flags.append("HALF_LAMBDA_PACKET_GAP")
            lam_obs = st_lam
            matches = st_n
            who = "%sH total lambda (stated)" % half
    if lam_obs is None or matches is None or lam_season is None:
        # D-F3(b): name the piece that is actually missing. The old
        # blanket "halves averages missing" misattributed the cause on
        # the 3 Dec board: the packet HAS the halves averages (n=5/10)
        # and it is lam_total resolution that fails.
        if matches is None:
            cause = "halves matches missing"
        elif lam_obs is None:
            cause = "halves averages missing (n=%s)" % (matches,)
        elif team_side is not None:
            cause = ("%s team lambda unresolvable (halves averages "
                     "present, n=%s)" % (team_side, matches))
        else:
            cause = ("lam_total unresolvable (halves averages present, "
                     "n=%s)" % (matches,))
        return None, "halves: %s" % cause, ["NO_BASIS"]
    value, quarantined = _half_outcome_prob(lam_obs, lam_season, matches,
                                            line, is_over)
    if quarantined:
        flags.append("HALVES_QUARANTINED")
    basis = ("%sH %s %.1f: observed %s %.2f (n=%d) -> rate %.1f%%; season "
             "half-lambda %.2f -> rate %.1f%%; shrunk %.1f%%%s"
             % (half, "Over" if is_over else "Under", line, who, lam_obs,
                matches, _over_under_value(lam_obs, line, is_over)[0] * 100,
                lam_season,
                _over_under_value(lam_season, line, is_over)[0] * 100,
                value, " (QUARANTINED n<3: season rate used)" if quarantined else ""))
    return value, basis, flags


def _half_win_prob_from_lambdas(block, lam_h, lam_a, half):
    """P(team wins a half) from halves goal lambdas, Skellam.

    Returns (p_home_win_half, p_away_win_half, n) or None.
    """
    if block is None or lam_h is None:
        return None
    mh, h1, h2 = _halves_side(block, "home")
    ma, a1, a2 = _halves_side(block, "away")
    if None in (mh, ma, h1, h2, a1, a2):
        return None
    if half == "1":
        lam_h_half, lam_a_half = h1, a1
        season_h, season_a = (lam_h * SEASON_FIRST_HALF_SHARE,
                              lam_a * SEASON_FIRST_HALF_SHARE)
    else:
        lam_h_half, lam_a_half = h2, a2
        season_h, season_a = (lam_h * (1.0 - SEASON_FIRST_HALF_SHARE),
                              lam_a * (1.0 - SEASON_FIRST_HALF_SHARE))
    n = min(mh, ma)
    # Shrink each team's half lambda toward its season half-lambda by
    # shrinking the corresponding win probability is not well-defined,
    # so shrink the lambdas directly with the same k=6 pseudo-count
    # weight, then take Skellam. Quarantine (n<3) uses season lambdas.
    if n < 3:
        lh, la = season_h, season_a
    else:
        w = HALVES_K / (n + HALVES_K)
        lh = (1 - w) * lam_h_half + w * season_h
        la = (1 - w) * lam_a_half + w * season_a
    p_home = skellam_prob(lh, la, 0)
    p_away = skellam_prob(la, lh, 0)
    return p_home, p_away, n


def _recompute_either_half(verdict, block, lam_h, lam_a):
    """Win Either Half: 1 - (1-p_h1)(1-p_h2).

    Primary basis is the halves-lambda derivation
    (_half_win_prob_from_lambdas): the half-win probabilities are
    re-derived from the goal-timing halves rates and the cited
    lambdas, the same half-rate derivation the engine uses. The
    verdict's recorded p_win_h1/p_win_h2 fields are a cross-check
    only: when they imply a materially different either-half
    probability (> 5pts) the pick is flagged
    HALF_WIN_FIELDS_DISAGREE, but the fields never drive the
    recompute -- the previous primary trusted the engine's own
    recorded fields and reproduced the claimed value by
    construction, so a wrong half-win split would have passed.
    When no halves-lambda derivation is available the pick is
    NO_BASIS even if the fields are present: fields alone cannot
    independently verify the pick.
    """
    side = _selected_side(verdict)
    flags = []
    h1 = _half_win_prob_from_lambdas(block, lam_h, lam_a, "1")
    h2 = _half_win_prob_from_lambdas(block, lam_h, lam_a, "2")
    if h1 is None or h2 is None:
        return None, ("win either half: no halves-lambda derivation "
                      "available (recorded p_win_h1/p_win_h2 fields "
                      "alone cannot verify the pick)"), ["NO_BASIS"]
    p1 = h1[0] if side == "home" else h1[1]
    p2 = h2[0] if side == "home" else h2[1]
    value = (1.0 - (1.0 - p1) * (1.0 - p2)) * 100.0
    n = min(h1[2], h2[2])
    if n < 3:
        flags.append("HALVES_QUARANTINED")
    basis = ("win either half (%s): halves lambdas give P(win H1) %.1f%%, "
             "P(win H2) %.1f%% (n=%d) -> %.1f%%"
             % (side, p1 * 100, p2 * 100, n, value))
    f1, f2 = verdict.get("p_win_h1"), verdict.get("p_win_h2")
    if f1 is not None and f2 is not None:
        field_value = (1.0 - (1.0 - float(f1)) * (1.0 - float(f2))) * 100.0
        if abs(field_value - value) > DELTA_WEAK:
            flags.append("HALF_WIN_FIELDS_DISAGREE")
            basis += ("; recorded fields imply %.1f%%" % field_value)
    return value, basis, flags


def _both_halves_line(verdict):
    """The Both Halves line (e.g. 1.5) for a pick.

    The specifier carries no line on this board (spec ''), and the
    market name carries the placeholder 'X.5' -- the line lives in
    the both_halves family reason ('Both Halves Under 1.5 - No').
    """
    line = _spec_line(verdict)
    if line is not None:
        return line
    fams = verdict.get("evaluated_families") or {}
    for key in ("both_halves", "halves"):
        reason = (fams.get(key) or {}).get("reason") or ""
        m = re.search(r"Both Halves (?:Under|Over)\s+(\d+\.?\d*)", reason)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                continue
    return None


def _invert_half_lambdas_from_halves_reason(verdict):
    """Invert half lambdas from the halves family's priced 1H/2H Over 0.5 lines.

    P(Over 0.5) = 1 - e^-lam, so lam = -ln(1 - p). Returns
    (lam_1h, lam_2h) or None when either line is absent. This is a
    stated-lambda source (the engine's own priced half totals), used
    only as a fallback when neither the packet half-rates nor the
    stated 'Half lambdas' string is available.
    """
    fams = verdict.get("evaluated_families") or {}
    reason = (fams.get("halves") or {}).get("reason") or ""
    m1 = re.search(r"1H Over 0\.5 @[\d.]+ P ([\d.]+)%", reason)
    m2 = re.search(r"2H Over 0\.5 @[\d.]+ P ([\d.]+)%", reason)
    if not m1 or not m2:
        return None
    try:
        p1, p2 = float(m1.group(1)) / 100.0, float(m2.group(1)) / 100.0
    except ValueError:
        return None
    if not (0.0 < p1 < 1.0 and 0.0 < p2 < 1.0):
        return None
    return -math.log(1.0 - p1), -math.log(1.0 - p2)


def _recompute_both_halves(verdict, block, lam_total):
    """Both Halves: product of the two half-level probabilities.

    Under X.5 - No is 1 - P(H1<=line) * P(H2<=line); Over X.5 - Yes
    is P(H1>line) * P(H2>line); the outcome Yes/No complements the
    market's direction. Primary basis is the goal-timing packet
    (half rates shrunk to the season prior from lam_total), as
    before. Fallbacks, in order, when the packet/lam_total basis is
    unavailable: the verdict's stated half lambdas
    ('Half lambdas 1H X / 2H Y'), then half lambdas inverted from
    the halves family's priced 1H/2H Over 0.5 lines. The fallbacks
    use the stated lambdas directly (they are already the engine's
    shrunk/anchored half rates); the basis names which source was
    used. NO_BASIS only when no source at all is available.
    """
    line = _both_halves_line(verdict)
    outcome = (verdict.get("outcome") or "").strip()
    market = (verdict.get("market") or "")
    if line is None:
        return None, ("both halves: no line in record (no specifier and "
                      "no Both Halves line in the family reason)"), ["NO_BASIS"]
    over = "Over" in market
    # ---- primary: packet half-rates shrunk to the season prior ----
    if block is not None and lam_total is not None:
        mh, h1, h2 = _halves_side(block, "home")
        ma, a1, a2 = _halves_side(block, "away")
        if None not in (mh, ma, h1, h2, a1, a2):
            n = min(mh, ma)
            flags = []
            parts = []
            p_both = 1.0
            for half, lam_obs in (("1", h1 + a1), ("2", h2 + a2)):
                share = (SEASON_FIRST_HALF_SHARE if half == "1"
                         else 1.0 - SEASON_FIRST_HALF_SHARE)
                lam_season = lam_total * share
                obs_rate, _ = _over_under_value(lam_obs, line, over)
                season_rate, _ = _over_under_value(lam_season, line, over)
                shrunk, quarantined = halves_rate_shrunk(obs_rate, n, season_rate,
                                                          k=HALVES_K)
                if quarantined:
                    flags.append("HALVES_QUARANTINED")
                p_both *= shrunk
                parts.append("%sH P(%s%.1f) %.1f%% (obs lam %.2f -> obs rate %.1f%%, "
                             "season lam %.2f -> %.1f%%, n=%d%s)"
                             % (half, ">" if over else "<=", line, shrunk * 100,
                                lam_obs, obs_rate * 100,
                                lam_season, season_rate * 100, n,
                                ", QUARANTINED: season rate used" if quarantined else ""))
            value = p_both * 100.0 if outcome.lower() == "yes" else (1.0 - p_both) * 100.0
            basis = ("both halves %s %.1f %s: %s -> P(both halves %s) %.1f%%"
                     % ("Over" if over else "Under", line, outcome.lower(),
                        "; ".join(parts),
                        "over" if over else "under", p_both * 100))
            return value, basis, flags
    # ---- fallback A: stated half lambdas --------------------------
    stated = _parse_stated_half_lambdas(verdict)
    if stated is not None:
        lam_1h, lam_2h, n = stated
        p1, _ = _over_under_value(lam_1h, line, over)
        p2, _ = _over_under_value(lam_2h, line, over)
        p_both = p1 * p2
        value = p_both * 100.0 if outcome.lower() == "yes" else (1.0 - p_both) * 100.0
        basis = ("both halves %s %.1f %s: fallback, stated half lambdas "
                 "1H %.2f / 2H %.2f (halves n=%d) -> P(H1 %s) %.1f%%, "
                 "P(H2 %s) %.1f%% -> P(both) %.1f%%"
                 % ("Over" if over else "Under", line, outcome.lower(),
                    lam_1h, lam_2h, n,
                    ">" if over else "<=", p1 * 100,
                    ">" if over else "<=", p2 * 100, p_both * 100))
        return value, basis, []
    # ---- fallback B: invert from priced 1H/2H Over 0.5 ------------
    inv = _invert_half_lambdas_from_halves_reason(verdict)
    if inv is not None:
        lam_1h, lam_2h = inv
        p1, _ = _over_under_value(lam_1h, line, over)
        p2, _ = _over_under_value(lam_2h, line, over)
        p_both = p1 * p2
        value = p_both * 100.0 if outcome.lower() == "yes" else (1.0 - p_both) * 100.0
        basis = ("both halves %s %.1f %s: fallback, half lambdas inverted "
                 "from stated 1H/2H Over 0.5 (1H %.2f / 2H %.2f) -> "
                 "P(H1 %s) %.1f%%, P(H2 %s) %.1f%% -> P(both) %.1f%%"
                 % ("Over" if over else "Under", line, outcome.lower(),
                    lam_1h, lam_2h,
                    ">" if over else "<=", p1 * 100,
                    ">" if over else "<=", p2 * 100, p_both * 100))
        return value, basis, []
    return None, ("both halves: no line/lambda/halves data (no packet "
                  "half-rates with lam_total, no stated half lambdas, "
                  "no priced 1H/2H Over 0.5 lines to invert)"), ["NO_BASIS"]


# --------------------------------------------------------- arithmetic checks

def _confidence_recompute(raw_prob, implied_pct, is_corners, thin):
    """Calibrated confidence under both thin-discount variants.

    Returns (with_thin, without_thin). NE28 (F4): the Dec 2 run
    applied the -5 thin-data discount inconsistently (26 thin picks
    got it, 49 did not). The audit now REQUIRES the with-thin variant
    when the pick is thin — see _check_arithmetic — because the
    engine's single confidence path (goat_scoring.confidence_from_raw)
    always applies it. The without-thin value is returned only so the
    flag can name which variant the pick actually matches.
    """
    band = _band_discount(implied_pct)
    corners = 4.0 if is_corners else 0.0
    base = raw_prob - band - corners
    return base - 5.0, base


def _fnum(value):
    """Float or None (verdict fields may be absent or non-numeric)."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _v4_edge_candidates(verdict, family, sb):
    """v4 Edge-component values the batches could have recorded for this
    verdict, each computed with goat_scoring's own functions from the
    verdict's recorded fields. Returns [(label, value)].

    NE17 (B14): v4 (NE1/NE13, Peter-approved) defines the Edge component
    as 5 x the CALIBRATED edge clipped to [0, 20] -- NOT 5 x the raw
    edge (the v3 definition this audit used to check, which is why the
    regen board collapsed: the recorded v4 Edge sits ~5 x the band
    discount below 5 x raw_edge on nearly every leg). The calibrated
    edge is:
      * non-EV families: confidence - margin-removed implied. The
        confidence already carries the band gap, the corners -4 and any
        extras -- nothing further is subtracted (calibrated_edge()).
      * DNB/DC: the rule-25 EV edge recomputed with the band-discounted
        win probability (calibrated_ev_edge()); the discount is the
        total actually applied to the confidence, taken off the
        recorded raw_prob. NE28 (F3): the recorded raw_prob is now the
        PUSH-ADJUSTED win probability p_win/(1-p_draw), so the discount
        basis is the push-adjusted probability. The not-lose variant
        below is a legacy tolerance for pre-NE28 boards (which recorded
        not-lose and computed the discount off it); it duplicates the
        base value on a post-NE28 board and is only added when it
        differs.
      * AH: the EV edge with kind="ah". The batches split P(win) /
        P(push) two ways -- batch 2 records raw as the outright win
        probability, batch 4/early record raw as the value incl. half
        push, so P(win) = raw - 0.5*P(push) -- so both readings are
        listed; they agree whenever P(push) is 0.
    The confidence is taken from the breakdown itself when present as
    well as from the top level: the batch computed the breakdown from
    its internal confidence, which the top-level confidence only equals
    up to rounding (two Dec 2 corners legs record a breakdown
    confidence 0.4-0.5pts from the top-level one, and their recorded
    Edge matches the breakdown-confidence variant exactly). A candidate
    is only listed when it differs from an earlier one by > 0.05, so
    the list stays short.
    """
    cands = []

    def _add(label, value):
        if value is None:
            return
        if all(abs(value - prev) > 0.05 for _, prev in cands):
            cands.append((label, value))

    conf_top = _fnum(verdict.get("confidence"))
    sb_conf = _fnum(sb.get("confidence")) if isinstance(sb, dict) else None
    confs = []
    for label, conf in (("confidence", conf_top),
                        ("breakdown-confidence", sb_conf)):
        if conf is not None and all(conf != prev for _, prev in confs):
            confs.append((label, conf))
    raw = _fnum(verdict.get("raw_prob"))
    odds = _fnum(verdict.get("odds"))

    def _add_both(label, ce):
        # FIX 5 Dec 2026 (D-c/C1): the engine's Edge mapping changed
        # from 5 x clip(ce, 0, 20) to the signed [−20, +20] -> [0, 100]
        # map (goat_scoring.edge_component). The audit is
        # definition-tolerant: a recorded Edge matches if it equals
        # EITHER mapping, so boards built before the fix (old mapping)
        # and boards built after it (signed mapping) both audit clean.
        # The legacy value is listed first so the note names it.
        _add("v4-legacy-" + label,
             max(0.0, min(100.0, 5.0 * float(ce))))
        _add("v4-" + label, goat_scoring.edge_component(ce))

    for clabel, conf in confs:
        probe = dict(verdict)
        probe["confidence"] = conf
        try:
            ce = goat_scoring.recorded_calibrated_edge(probe, family)
        except (ValueError, TypeError):
            ce = None
        if ce is not None:
            _add_both("calibrated[%s]" % clabel, ce)
        if family == "halves_double_chance":
            # 6 Dec 2026 (board-blocker fix): the
            # halves_double_chance driver records the score Edge off
            # the NON-EV calibrated edge (confidence - margin-removed
            # implied), not the rule-25 DC EV edge that
            # recorded_calibrated_edge returns for any market ending
            # in "double chance" (that EV definition is what the
            # `halves`-keyed 2H DC driver records — the two 6 Dec
            # legs under it match the EV edge exactly). The
            # definition-tolerant rule here is to accept any
            # definition the batches could have recorded, so the
            # non-EV calibrated edge is listed as a candidate for
            # this family only. (Verified 6 Dec: 49/49 recorded
            # Edges match it, 0/49 match the EV edge.)
            imp_ci, _was_frac = _norm_implied(verdict.get("implied_prob"))
            if imp_ci is not None:
                _add_both("calibrated-conf-imp[%s]" % clabel,
                          goat_scoring.calibrated_edge(conf, imp_ci))
        if family == "draw_no_bet" and odds is not None:
            p_win = _fnum(verdict.get("p_win"))
            p_draw = _fnum(verdict.get("p_draw"))
            if p_win is not None and p_draw is not None:
                try:
                    ce_nl = goat_scoring.calibrated_ev_edge(
                        p_win, odds, (p_win + p_draw) * 100.0 - conf,
                        p_draw=p_draw, kind="dnb")
                except (ValueError, TypeError):
                    ce_nl = None
                if ce_nl is not None:
                    _add_both("dnb-notlose[%s]" % clabel, ce_nl)
        if family == "asian_handicap" and raw is not None and odds is not None:
            p_push = _fnum(verdict.get("p_push")) or 0.0
            discount = raw - conf
            for plabel, p_win_ev in (
                    ("ah-outright", raw / 100.0),
                    ("ah-value", raw / 100.0 - 0.5 * p_push)):
                try:
                    ce_ah = goat_scoring.calibrated_ev_edge(
                        p_win_ev, odds, discount, p_push=p_push, kind="ah")
                except (ValueError, TypeError):
                    ce_ah = None
                if ce_ah is not None:
                    _add_both("%s[%s]" % (plabel, clabel), ce_ah)
    return cands


def _check_arithmetic(verdict, recomputed_prob, family, lam_h, lam_a):
    """Re-check implied prob, edges, confidence, score, rule-25 EV.

    Returns (flags, notes). `notes` are short human-readable lines for
    the evidence string. Only mismatches > ARITH_TOL (2pts) flag.
    """
    flags = []
    notes = []
    odds = verdict.get("odds")
    raw = float(verdict.get("raw_prob") or 0)
    conf = verdict.get("confidence")
    implied_raw = verdict.get("implied_prob")
    implied, was_fraction = _norm_implied(implied_raw)
    is_corners = family == "corners"
    thin = bool(verdict.get("thin_data"))

    if was_fraction:
        flags.append("IMPLIED_SCALE_FRACTION")
        notes.append("implied_prob stored as a fraction (%.4f); normalised to %.1f%%"
                     % (implied_raw, implied))
    if odds and implied is not None:
        raw_imp = 100.0 / float(odds)
        if abs(implied - raw_imp) <= 0.5:
            flags.append("IMPLIED_NOT_MARGIN_REMOVED")
            notes.append("implied %.1f%% equals raw 1/odds (%.1f%%); not margin-removed"
                         % (implied, raw_imp))
        else:
            overround = raw_imp / implied if implied > 0 else None
            if overround is not None and not 1.0 <= overround <= 1.15:
                flags.append("IMPLIED_IMPLAUSIBLE")
                notes.append("implied %.1f%% implies overround %.3f, outside 1.00-1.15"
                             % (implied, overround))

    if implied is not None:
        # value_edge is recorded under (at least) four definitions on
        # this board: (confidence - implied), (raw - implied),
        # (raw - raw 1/odds), and (raw - nominally de-vigged 1/odds);
        # DNB/DC picks additionally record the rule-25 EV. The audit
        # accepts any definition that reproduces the field within
        # tolerance; only a value matching none of them flags.
        ve = verdict.get("value_edge")
        raw_imp = 100.0 / float(odds) if odds else None
        candidates = []
        if conf is not None:
            candidates.append(("conf-implied", float(conf) - implied))
        candidates.append(("raw-implied", raw - implied))
        if raw_imp is not None:
            candidates.append(("raw-rawimp", raw - raw_imp))
            candidates.append(("raw-devigged", raw - raw_imp / 1.05))
        if family in ("draw_no_bet", "double_chance"):
            ev_now = _rule25_ev(verdict, family)
            if ev_now is not None:
                candidates.append(("rule25-ev", ev_now))
            # D2 fix (3 Dec 2026): the builders record value_edge as the
            # CALIBRATED rule-25 EV edge, and the merge now preserves it
            # — so the calibrated EV is an accepted definition too
            # (goat_scoring.recorded_calibrated_edge recomputes it from
            # the verdict's own fields, with the discount rebuilt PER
            # FAMILY, not as raw_prob - confidence: DNB recovers
            # P(win) = raw_prob/100 x (1 - p_draw) and discounts
            # P(win)x100 - confidence; DC rebuilds it as
            # band_gap(implied) + the thin-data -5, because the
            # confidence basis is the favoured side's P(win), which
            # the verdict does not record — the old raw-minus-
            # confidence discount counted the not-lose-to-win basis
            # change as a discount and overstated it by up to ~27pts.
            # AH returns None from recorded_calibrated_edge and is
            # accepted by the separate branch below instead).
            try:
                cal_ev = goat_scoring.recorded_calibrated_edge(verdict, family)
            except (ValueError, TypeError):
                cal_ev = None
            if cal_ev is not None:
                candidates.append(("calibrated-rule25-ev", cal_ev))
        if _is_2h_double_chance(verdict):
            # 6 Dec 2026 (board-blocker fix): the `halves`-keyed 2H
            # DC driver records value_edge as the CALIBRATED 2H DC
            # EV edge (discounted 2H outcome probability x odds - 1),
            # not conf-implied. recorded_calibrated_edge recomputes
            # exactly that for a market ending in "double chance"
            # (DC branch, discount rebuilt as band_gap + thin -5),
            # so it is listed as an accepted definition — for 2H DC
            # markets only. The raw (undiscounted) rule-25 EV is NOT
            # listed here: _rule25_ev works off the FULL-match
            # p_win/p_draw fields, which are the wrong basis for a
            # second-half outcome.
            try:
                cal_2h = goat_scoring.recorded_calibrated_edge(verdict, family)
            except (ValueError, TypeError):
                cal_2h = None
            if cal_2h is not None:
                candidates.append(("calibrated-2h-dc-ev", cal_2h))
        if family == "asian_handicap" and odds is not None and conf is not None:
            # D2 fix: the builders record value_edge as the calibrated AH
            # EV edge — accept it (both readings of raw, mirroring the
            # score-edge candidates above: outright win prob vs value
            # incl. half push; they agree whenever P(push) is 0).
            p_push = _fnum(verdict.get("p_push")) or 0.0
            discount = raw - conf
            for plabel, p_win_ev in (
                    ("ah-outright", raw / 100.0),
                    ("ah-value", raw / 100.0 - 0.5 * p_push)):
                try:
                    ce_ah = goat_scoring.calibrated_ev_edge(
                        p_win_ev, odds, discount, p_push=p_push, kind="ah")
                except (ValueError, TypeError):
                    ce_ah = None
                if ce_ah is not None:
                    candidates.append(("calibrated-ah-ev-%s" % plabel, ce_ah))
        if ve is not None:
            if all(abs(float(ve) - val) > ARITH_TOL for _, val in candidates):
                flags.append("VALUE_EDGE_MISMATCH")
                notes.append("value_edge %.1f matches none of %s"
                             % (ve, ", ".join("%s %.1f" % (k, v)
                                              for k, v in candidates)))
        # raw_edge field: (raw - implied) under the same de-vig
        # variants, or the rule-25 EV for DNB/DC picks.
        re_ = verdict.get("raw_edge")
        if re_ is not None:
            if family in ("draw_no_bet", "double_chance"):
                expected = _rule25_ev(verdict, family)
                expected_list = ([("rule25-ev", expected)] if expected is not None else [])
            else:
                expected_list = [("raw-implied", raw - implied)]
                if raw_imp is not None:
                    expected_list.append(("raw-rawimp", raw - raw_imp))
                    expected_list.append(("raw-devigged", raw - raw_imp / 1.05))
                if family == "asian_handicap" and odds is not None:
                    # D2 fix (3 Dec 2026): the builders record raw_edge
                    # as the rule-25 AH EV edge (P(win) x (odds - 1 /
                    # value)) — accept it, both readings of raw
                    # (outright win prob vs value incl. half push).
                    p_push = _fnum(verdict.get("p_push")) or 0.0
                    for plabel, (pw, val) in (
                            ("ah-ev-outright", (raw / 100.0, raw / 100.0 + 0.5 * p_push)),
                            ("ah-ev-value", (raw / 100.0 - 0.5 * p_push, raw / 100.0))):
                        if val > 0 and pw > 0:
                            expected_list.append(
                                (plabel, pw * (float(odds) - 1.0 / val) * 100))
                if _is_2h_double_chance(verdict) and odds is not None:
                    # 6 Dec 2026 (board-blocker fix): the `halves`-
                    # keyed 2H DC driver records raw_edge as the raw
                    # 2H DC EV edge (P(2H outcome) x odds - 1), not
                    # raw - implied. Accept it — for 2H DC markets
                    # only. (The halves_double_chance driver records
                    # raw - implied, which the list above already
                    # accepts.) The probability used is the claimed
                    # raw, i.e. the driver's own basis, exactly as
                    # the DNB/DC raw_edge check uses the recorded
                    # fields.
                    expected_list.append(
                        ("2h-dc-ev",
                         (raw / 100.0 * float(odds) - 1.0) * 100.0))
            if expected_list and all(abs(float(re_) - val) > ARITH_TOL
                                    for _, val in expected_list):
                flags.append("RAW_EDGE_MISMATCH")
                notes.append("raw_edge %.1f vs %s"
                             % (re_, ", ".join("%s %.1f" % (k, v)
                                              for k, v in expected_list)))

    # Confidence formula. NE28 (F4): when the pick is thin, the
    # confidence MUST match the with-thin variant — the engine applies
    # the -5 discount exactly once, in goat_scoring.confidence_from_raw.
    # A thin pick matching only the no-thin variant is flagged
    # THIN_DISCOUNT_INCONSISTENT (WEAKLY-forcing: its confidence is
    # misstated by 5pts, so it can be at most WEAKLY_SUPPORTED).
    if conf is not None and implied is not None:
        with_thin, without_thin = _confidence_recompute(raw, implied, is_corners, thin)
        best = min(abs(with_thin - float(conf)), abs(without_thin - float(conf)))
        if best > ARITH_TOL:
            flags.append("CONF_FORMULA_MISMATCH")
            notes.append("confidence %.1f vs formula %.1f (thin) / %.1f (no thin)"
                         % (conf, with_thin, without_thin))
        elif thin and abs(with_thin - float(conf)) > ARITH_TOL:
            flags.append("THIN_DISCOUNT_INCONSISTENT")
            notes.append("thin-data -5 discount not applied (confidence %.1f matches "
                         "the no-thin variant %.1f, not the with-thin %.1f)"
                         % (conf, without_thin, with_thin))

    # Score breakdown.
    sb = verdict.get("score_breakdown") or {}
    if sb:
        re_ = verdict.get("raw_edge")
        if re_ is not None and "edge" in sb:
            # NE17 (B14): the Edge component is definition-tolerant,
            # mirroring the value_edge philosophy above (accept any
            # definition that reproduces the field within tolerance).
            # v3: 5 x raw edge. v4 (NE1/NE13): 5 x the calibrated edge
            # clipped to [0, 20] -- the pre-5-Dec mapping, kept as the
            # legacy candidate. v4 signed (FIX 5 Dec 2026, D-c/C1):
            # the [−20, +20] -> [0, 100] map -- see
            # _v4_edge_candidates(). Flag only when the recorded Edge
            # matches NONE of the three definitions.
            recorded_edge = float(sb["edge"])
            edge_v3 = max(0.0, min(100.0, 5.0 * float(re_)))
            v4_cands = _v4_edge_candidates(verdict, family, sb)
            matched_v4 = [label for label, val in v4_cands
                          if abs(recorded_edge - val) <= ARITH_TOL]
            if abs(recorded_edge - edge_v3) > ARITH_TOL and not matched_v4:
                flags.append("SCORE_EDGE_MISMATCH")
                notes.append("score edge %.1f vs v3 5*raw_edge %.1f; v4 %s"
                             % (recorded_edge, edge_v3,
                                ", ".join("%s %.1f" % (k, v)
                                          for k, v in v4_cands)
                                or "no v4 value computable"))
            elif matched_v4 and abs(recorded_edge - edge_v3) > ARITH_TOL:
                notes.append("score edge %.1f matches v4 (%s), not v3 (%.1f)"
                             % (recorded_edge, ", ".join(matched_v4), edge_v3))
        if conf is not None and "confidence" in sb and implied is not None:
            with_thin, without_thin = _confidence_recompute(raw, implied, is_corners, thin)
            # NE28 (F4): a thin pick's breakdown confidence must match
            # the with-thin variant, like the top-level confidence.
            if thin:
                best = abs(with_thin - float(sb["confidence"]))
            else:
                best = min(abs(with_thin - float(sb["confidence"])),
                           abs(without_thin - float(sb["confidence"])))
            if best > ARITH_TOL:
                flags.append("SCORE_CONF_MISMATCH")
                notes.append("score confidence %.1f vs formula %.1f/%.1f"
                             % (sb["confidence"], with_thin, without_thin))
        if all(k in sb for k in ("edge", "confidence", "data", "lowvar", "news", "total")):
            # FIX 5 Dec 2026 (D-c/C1): the rule-22 weights changed.
            # Definition-tolerant, like the Edge check above: a total
            # matches if it equals the weighted sum under EITHER the
            # old weights (0.30/0.30) or the new ones (0.40/0.20).
            def _weighted(w):
                return (w[0] * float(sb["edge"]) + w[1] * float(sb["confidence"])
                        + w[2] * float(sb["data"]) + w[3] * float(sb["lowvar"])
                        + w[4] * float(sb["news"]))
            total_old = _weighted(SCORE_WEIGHTS)
            total_new = _weighted(SCORE_WEIGHTS_NEW)
            if (abs(float(sb["total"]) - total_old) > ARITH_TOL
                    and abs(float(sb["total"]) - total_new) > ARITH_TOL):
                flags.append("SCORE_TOTAL_MISMATCH")
                notes.append("score total %.2f vs weighted sum %.2f (old) / %.2f (new) (+%.2f)"
                             % (sb["total"], total_old, total_new,
                                float(sb["total"]) - total_old))

    # Rule-25 EV stated in the family reason vs recomputed EV.
    if family in ("draw_no_bet", "double_chance"):
        ev = _rule25_ev(verdict, family)
        if ev is not None:
            if ev <= -10.0:
                flags.append("STRONG_NEGATIVE_EV")
                notes.append("rule-25 EV %.1fpts (<= -10)" % ev)
            elif ev < 0:
                flags.append("NEGATIVE_EV")
            stated = _parse_stated_ev(verdict, family)
            if stated is not None and abs(stated - ev) > ARITH_TOL:
                flags.append("EV_MISMATCH")
                notes.append("stated EV %.1f vs recomputed rule-25 EV %.1f"
                             % (stated, ev))
    return flags, notes


def _rule25_ev(verdict, family):
    """Recomputed rule-25 EV in points, or None."""
    odds = verdict.get("odds")
    if odds is None:
        return None
    p_side, p_draw, _, _ = _oriented_model_probs(verdict, None, None)
    if p_side is None:
        return None
    try:
        if family == "draw_no_bet":
            return dnb_ev(p_side, p_draw, float(odds))
        outcome = (verdict.get("outcome") or "").strip()
        leg = {"Home or Draw": "1X", "Draw or Away": "X2",
               "Home or Away": "12"}.get(outcome)
        if leg is None:
            return None
        return dc_ev(p_side, p_draw, float(odds), leg)
    except ValueError:
        return None


def _parse_stated_ev(verdict, family):
    """EV stated in the selected family's reason, for the picked odds.

    The reason lists one EV per leg ('1X @1.32 EV -2.3'); the entry
    whose odds match the pick's odds is the stated EV. Returns None
    when the reason carries no parseable EV for this leg.
    """
    fams = verdict.get("evaluated_families") or {}
    reason = (fams.get(family) or {}).get("reason") or ""
    odds = verdict.get("odds")
    if not reason or odds is None:
        return None
    pairs = re.findall(r"@\s*(\d+\.?\d*)\s*[^0-9]{0,20}?EV\s*([+-]?\d+\.?\d*)", reason)
    for odds_s, ev_s in pairs:
        try:
            if abs(float(odds_s) - float(odds)) < 0.01:
                return float(ev_s)
        except ValueError:
            continue
    bare = re.findall(r"EV\s*([+-]?\d+\.?\d*)", reason)
    if len(bare) == 1:
        try:
            return float(bare[0])
        except ValueError:
            return None
    return None


# -------------------------------------------------------------- audit_pick

def audit_pick(verdict, enrichment=None, event=None):
    """Audit one selection against its own cited data.

    verdict     : one entry from verdicts.json (dict).
    enrichment  : the matching entry from enrichment_v2.json (dict),
                  or None if unavailable.
    event       : the live event packet (or None) — threaded to the
                  Goal Bounds / Excluded Goals arms only (FIX 1:
                  book-first re-derivation). Callers without the
                  event keep the Poisson fallback for those arms.
    Returns {"recomputed_prob", "delta_pts", "verdict", "flags",
             "evidence", "stats", "livescore_flags"} (stats carries
             stats.news, Slice C; livescore_flags carries the eight
             V1-V8 cross-check records, audit §9.7 — flags only, never
             a pick or price change).
    """
    flags = []
    notes = []
    family = normalise_family(verdict)
    raw = float(verdict.get("raw_prob") or 0)
    odds = verdict.get("odds")
    implied, was_fraction = _norm_implied(verdict.get("implied_prob"))
    event_id = verdict.get("eventId") or ""
    fixture = "%s v %s" % (verdict.get("home"), verdict.get("away"))

    # ---- RSS news packet (Slice C, soft context only) ---------------
    # stats.news carries the already-enriched news block (see
    # _news_stats). The verifier NEVER fetches RSS (see _news_stats).
    # NEWS_CONFLICT is INFORMATIONAL only: it is in neither
    # WEAKLY_FORCING nor FATAL_FLAGS, so it can never change the
    # audit verdict — it only flags, in the output, a pick where the
    # news contradicts the data. supports_recommendation is likewise
    # a note, never a confidence or edge change.
    stats = {"news": _news_stats(enrichment)}
    _news = stats["news"]
    if ((_news["home"].get("conflicts") or 0) > 0
            or (_news["away"].get("conflicts") or 0) > 0):
        flags.append("NEWS_CONFLICT")
        _ents = sorted(set((_news["home"].get("conflict_entities") or [])
                           + (_news["away"].get("conflict_entities") or [])))
        notes.append("RSS news conflict%s — flagged, never silently changed"
                     % (" (%s)" % ", ".join(_ents) if _ents else ""))
    elif (_news["home"].get("supports_recommendation")
          or _news["away"].get("supports_recommendation")):
        notes.append("RSS news supports recommendation (2+ fresh rows, "
                     "no conflict) — supporting context only")

    # ---- livescore cross-checks V1-V8 (audit §9.7, flags only) -------
    # Cross-check only, run before the fatal gates so the flags are
    # recorded even on an early-return path. A fired V flag is
    # INFORMATIONAL (in neither FATAL_FLAGS nor WEAKLY_FORCING): it
    # can never change the audit verdict, the pick, or the price.
    # The eight records ride on the result as `livescore_flags`.
    livescore_flags = livescore_cross_checks(verdict, enrichment)
    for _rec in livescore_flags:
        if _rec["fired"]:
            flags.append(_rec["flag"])
            notes.append("livescore %s: %s"
                         % (_rec["flag"], _rec["detail"]))


    # ---- fatal gates: identity / empty source -------------------------
    # Five Dec 2 fixtures carry 11111111-prefixed eventIds. Only three
    # are unsupported: the ones whose packet is empty (data score 0)
    # or whose probability just restates the market (|raw - implied|
    # < 1pt). The other two (HAL Bangalore, Grays Athletic) have real
    # preview/model signal behind the same prefix and stay auditable.
    if "11111111" in event_id:
        flags.append("PHANTOM_FIXTURE")
        data_score = (verdict.get("score_breakdown") or {}).get("data")
        restates_market = (implied is not None
                           and abs(raw - implied) < 1.0)
        if data_score == 0 or restates_market:
            flags.append("PHANTOM_NO_RECORD")
            evidence = ("%s: eventId %s is a phantom 11111111 id with no "
                        "Sportradar record (data score %s); the pick's "
                        "probability restates the market (raw %.1f%%, "
                        "implied %.1f%%)."
                        % (fixture, event_id, data_score, raw,
                           implied or 0))
            return _result(None, None, "NOT_SUPPORTED", flags, evidence, stats=stats, livescore_flags=livescore_flags)
    if _enrichment_is_empty(verdict, enrichment):
        flags.append("EMPTY_PACKET")
        evidence = ("%s: enrichment packet is empty (no season table, no "
                    "form, no halves, no non-goal rates; data score 0); "
                    "the cited model xG has no verifiable inputs."
                    % fixture)
        return _result(None, None, "NOT_SUPPORTED", flags, evidence, stats=stats, livescore_flags=livescore_flags)

    # ---- resolve lambdas ----------------------------------------------
    lam_h, lam_a, lam_total, lam_source, lam_flags = resolve_lambdas(verdict)
    flags.extend(lam_flags)
    rationale = verdict.get("rationale") or ""
    if lam_h is not None and "goal-timing halves" in rationale:
        # Informational only, NOT fatal: seven Dec 2 picks cite a
        # lambda "from gismo goal-timing halves" while the halves file
        # has 0 matches, yet their goal-bounds/1X2 recomputes from
        # that same lambda confirm the pick (delta < 5). The
        # attribution boilerplate is unreliable; the operative check
        # is the Skellam/Poisson delta, which catches Montenegro
        # (31.6pts) on its own.
        block = _halves_block(enrichment)
        matches = []
        if isinstance(block, dict):
            for side in ("home", "away"):
                entry = block.get(side)
                if isinstance(entry, dict):
                    matches.append(entry.get("matches") or 0)
        if matches and max(matches) == 0:
            flags.append("LAMBDA_NO_SOURCE")
            notes.append("cited lambda %.2f/%.2f is attributed to "
                         "'gismo goal-timing halves' but the halves data "
                         "is empty (0 matches)"
                         % (lam_h, lam_a))

    # ---- recompute the pick's probability ------------------------------
    prob, basis, recomp_flags = _recompute(verdict, enrichment, family,
                                           lam_h, lam_a, lam_total,
                                           event=event)
    flags.extend(recomp_flags)
    if any(f in FATAL_FLAGS for f in flags):
        delta = abs(prob - raw) if prob is not None else None
        evidence = "%s; %s" % (basis, _flags_sentence(flags))
        return _result(prob, delta, "NOT_SUPPORTED", flags, evidence, stats=stats, livescore_flags=livescore_flags)
    if prob is None:
        evidence = ("%s: %s; no computable basis in the record -- "
                    "claimed raw %.1f%% cannot be checked."
                    % (fixture, basis, raw))
        return _result(None, None, "UNVERIFIABLE", flags, evidence, stats=stats, livescore_flags=livescore_flags)
    delta = abs(prob - raw)

    # ---- arithmetic + rule checks --------------------------------------
    arith_flags, arith_notes = _check_arithmetic(verdict, prob, family,
                                                 lam_h, lam_a)
    flags.extend(arith_flags)
    notes.extend(arith_notes)

    # NE31: the rule-19 floor check is gone with the 65% bar (a sub-65%
    # 1X2 pick is no longer flagged RULE19_FLOOR and no longer
    # downgraded). The calibration-contradiction check is an
    # internal-consistency check, not the bar: it applies at any raw
    # level, so it is hoisted out of the old raw < 65 condition.
    if family == "1x2" and not verdict.get("pivoted"):
        raw_edge = raw - (implied or 0)
        conf = verdict.get("confidence")
        conf_edge = (float(conf) - implied) if (conf is not None and implied is not None) else None
        if (raw_edge >= 5.0 and conf_edge is not None and conf_edge <= -10.0):
            flags.append("CALIBRATION_CONTRADICTION")
            notes.append("raw edge %+.1fpts but calibrated edge %+.1fpts: the "
                         "selection survives only on pre-calibration optimism"
                         % (raw_edge, conf_edge))

    # Pivot auditability (informational: the adjudication found the pivot
    # boilerplate false on the Dec 2 board, but pivoted picks include
    # two STRONGLY SUPPORTED ones, so this never downgrades).
    if verdict.get("pivoted"):
        if family != "asian_handicap":
            flags.append("PIVOT_NOT_AH")
            notes.append("pivoted pick did not land on an AH line (rule 18 "
                         "pivot is to the dominant team's AH line)")
        if not verdict.get("original_under_market"):
            flags.append("PIVOT_UNAUDITABLE")
            notes.append("pivoted pick names no original Under market")

    # Edge-sign flip: the RECORDED raw_edge field has the opposite
    # sign to (raw - implied) with both magnitudes material. This is
    # the adjudication's defect 13 (batch-5 AH +1.5: recorded -5.6 to
    # -7.7 vs true +14 to +21). DNB/DC picks are excluded: their
    # raw_edge is defined as the rule-25 EV, which legitimately has
    # the opposite sign to (raw - implied). AH picks are excluded too
    # (D2 fix, 3 Dec 2026): their raw_edge is likewise the rule-25 EV
    # edge now, checked against its own recompute above.
    if family not in ("draw_no_bet", "double_chance", "asian_handicap") and implied is not None:
        recorded_edge = verdict.get("raw_edge")
        true_edge = raw - implied
        if (recorded_edge is not None
                and recorded_edge * true_edge < 0
                and abs(float(recorded_edge)) > ARITH_TOL
                and abs(true_edge) > ARITH_TOL):
            flags.append("EDGE_SIGN_FLIP")
            notes.append("recorded raw_edge %+.1fpts has the opposite sign "
                         "to raw-implied %+.1fpts"
                         % (recorded_edge, true_edge))

    # ---- determine the verdict -----------------------------------------
    if any(f in FATAL_FLAGS for f in flags):
        audit_verdict = "NOT_SUPPORTED"
    elif delta >= DELTA_NOT:
        audit_verdict = "NOT_SUPPORTED"
    elif delta >= DELTA_WEAK:
        audit_verdict = "WEAKLY_SUPPORTED"
    elif any(f in WEAKLY_FORCING for f in flags):
        audit_verdict = "WEAKLY_SUPPORTED"
    else:
        audit_verdict = "SUPPORTED"

    evidence_bits = [
        "%s: %s" % (fixture, basis),
        "claimed raw %.1f%%, recomputed %.1f%%, delta %.1fpts"
        % (raw, prob, delta),
    ]
    if implied is not None:
        evidence_bits.append("implied %.1f%% (odds %.2f)"
                             % (implied, float(odds)) if odds else
                             "implied %.1f%%" % implied)
    if notes:
        evidence_bits.append("; ".join(notes))
    if flags:
        evidence_bits.append("flags: %s" % ", ".join(sorted(set(flags))))
    evidence = ". ".join(evidence_bits) + "."
    return _result(prob, delta, audit_verdict, flags, evidence, stats=stats, livescore_flags=livescore_flags)


def _recompute(verdict, enrichment, family, lam_h, lam_a, lam_total,
             event=None):
    """Dispatch to the per-family recompute. Returns (prob, basis, flags).
    event: the live event packet (or None) — threaded to the Goal
    Bounds / Excluded Goals arms only (FIX 1: book-first re-derivation);
    every other arm ignores it."""
    if family == "totals":
        return recompute_totals(verdict, lam_total)
    if family == "team_totals":
        return recompute_team_totals(verdict, lam_h, lam_a)
    if family == "goal_bounds":
        return recompute_goal_bounds(verdict, lam_h, lam_a, lam_total,
                                     event=event)
    if family == "corners":
        return recompute_corners(verdict, enrichment)
    if family == "asian_handicap":
        return recompute_ah(verdict, lam_h, lam_a)
    if family == "1x2":
        # NE28 (F2): a half-time 1X2 is a halves market — recompute it
        # from half lambdas, never full-match lambdas.
        market = verdict.get("market") or ""
        if "1st Half" in market or "2nd Half" in market:
            return recompute_half_1x2(verdict, enrichment, lam_h, lam_a)
        return recompute_1x2(verdict, lam_h, lam_a)
    if family in ("draw_no_bet", "double_chance"):
        return recompute_dnb_dc(verdict, lam_h, lam_a, family)
    if family == "btts":
        return recompute_btts(verdict, lam_h, lam_a)
    if family in ("halves", "either_half", "both_halves"):
        return recompute_halves(verdict, enrichment, lam_h, lam_a, lam_total)
    if family == "halves_double_chance":
        # 6 Dec 2026 (board-blocker fix): the drifted driver key for
        # 2nd Half Double Chance. Same arm as the `halves`-keyed
        # legs, which recompute_halves routes by market + outcome.
        return recompute_halves_double_chance(verdict, enrichment,
                                              lam_h, lam_a)
    if family in ("excluded_goals", "excluded_number_of_goals"):
        # 6 Dec 2026 (board-blocker fix): Excluded Goals, both
        # spellings (canonical excluded_number_of_goals per Peter's
        # taxonomy ruling 6 Dec 2026; drifted excluded_goals as
        # carried by the 6 Dec board). Same arm for both keys.
        return recompute_excluded_goals(verdict, lam_h, lam_a, lam_total,
                                          event=event)
    if family == "handicap_3way":
        return recompute_handicap_3way(verdict, lam_h, lam_a)
    if family == "result_and_totals":
        # C-Fix 2 (3 Dec 2026 audit): independent R&T recompute from
        # the cited lambdas (exact Poisson grid) -- these picks no
        # longer audit UNVERIFIABLE by default.
        return recompute_result_and_totals(verdict, lam_h, lam_a)
    return None, "unknown market family %r" % family, ["NO_BASIS"]


def _flags_sentence(flags):
    if not flags:
        return "no flags."
    return "flags: %s." % ", ".join(sorted(set(flags)))


def _result(prob, delta, verdict, flags, evidence, stats=None,
            livescore_flags=None):
    out = {
        "recomputed_prob": (round(prob, 1) if prob is not None else None),
        "delta_pts": (round(delta, 1) if delta is not None else None),
        "verdict": verdict,
        "flags": sorted(set(flags)),
        "evidence": evidence,
    }
    if stats is not None:
        out["stats"] = stats
    if livescore_flags is not None:
        # V1-V8 cross-check records (audit §9.7): one record per flag,
        # fired or not, each naming the two disagreeing values and
        # which source each came from. Informational only.
        out["livescore_flags"] = livescore_flags
    return out


# -------------------------------------------------------------- audit_board

def audit_board(verdicts, enrichment_map=None):
    """Audit every verdict in a board list.

    verdicts        : list of verdict dicts (verdicts.json["verdicts"]).
    enrichment_map  : {eventId: enrichment dict} or None.
    Returns a list of per-fixture dicts (index, eventId, fixture,
    market, outcome, odds, claimed raw/implied/confidence, plus the
    audit_pick result).
    """
    enrichment_map = enrichment_map or {}
    results = []
    for index, verdict in enumerate(verdicts):
        enrichment = enrichment_map.get(verdict.get("eventId"))
        audit = audit_pick(verdict, enrichment)
        results.append({
            "index": index,
            "eventId": verdict.get("eventId"),
            "fixture": "%s v %s" % (verdict.get("home"), verdict.get("away")),
            "market": verdict.get("market"),
            "outcome": verdict.get("outcome"),
            "odds": verdict.get("odds"),
            "claimed_raw_prob": verdict.get("raw_prob"),
            "claimed_implied_prob": verdict.get("implied_prob"),
            "claimed_confidence": verdict.get("confidence"),
            **audit,
        })
    return results


def audit_priced_lines(verdict, lam_h=None, lam_a=None):
    """Audit the PRICED (non-selected) 1X2 / DNB / DC / handicap-3way lines.

    The selected-leg recomputes (recompute_1x2, recompute_dnb_dc,
    recompute_handicap_3way) only ever see the picked leg's raw_prob,
    so a wrong printed P in a non-selected family passes silently --
    exactly the batch 1-4 DNB text defect (reason text understated
    every DNB line by ~11pts while no DNB pick existed to audit).
    This check runs the same definitional recomputes over the
    reason-text P values instead:
      * 1X2: the three priced lines must sum to 100 (definitional);
        each line is also compared with pure Skellam from the cited
        lambdas, reported as an informational blend gap -- the model
        1X2 is a book/preview blend, so a Skellam gap is the blend,
        not an error.
      * DNB: claimed P vs the push-adjusted value p_side/(1-p_draw)
        from the BLENDED 1X2 triple (parsed from the 1x2 reason), so
        no blend noise; a claimed value matching the bare win prob
        or P(not lose) instead is flagged PRICED_DNB_IS_WIN_PROB /
        PRICED_DNB_IS_NOT_LOSE.
      * DC: claimed P vs the union from the blended triple.
      * handicap_3way: claimed P vs the Skellam margin recompute;
        a (1:0) Home / (0:1) Away line that matches the blended DC
        union instead is named as the known Finding-H1 basis
        difference, not flagged.
    A line whose family reason carries no P at all (early A/B print
    fair odds + EV only) yields no result, not a failure. A batch-5
    'best ... raw 0.0%' placeholder is reported NO_BASIS (unpriced),
    not a mismatch. Returns a list of per-line dicts {family,
    label, claimed_pct, recomputed_pct, delta_pts, flags, basis}.
    This does NOT feed the selected pick's audit verdict: a wrong
    printed P in another family is a board defect, not evidence
    about the picked leg.
    """
    results = []
    if lam_h is None or lam_a is None:
        lam_h, lam_a, _lt, _src, _fl = resolve_lambdas(verdict)
    triple = _parse_1x2_triple(verdict)
    fams = verdict.get("evaluated_families") or {}

    def _skellam_triple():
        if lam_h is None or lam_a is None:
            return None
        sk_h = _skellam_home_win(lam_h, lam_a)
        sk_d = _skellam_draw(lam_h, lam_a)
        return sk_h, sk_d, 1.0 - sk_h - sk_d

    def _blended_or_skellam():
        """(ph, pd, pa) fractions + basis source, or (None, None)."""
        if triple is not None:
            return triple[:3], "blended 1X2 triple"
        sk = _skellam_triple()
        if sk is not None:
            return sk, "Skellam lambdas (no blended triple in record)"
        return None, None

    # ---- 1X2: sum-to-1 + Skellam comparison (informational) -------
    if triple is not None:
        ph, pd, pa, tsrc = triple
        total = (ph + pd + pa) * 100.0
        flags = []
        if abs(total - 100.0) > 0.5:
            flags.append("PRICED_1X2_SUM_MISMATCH")
        sk = _skellam_triple()
        sk_txt = ""
        if sk is not None:
            worst = max(abs(a - b) * 100.0
                        for a, b in zip((ph, pd, pa), sk))
            sk_txt = ("; vs pure Skellam H %.1f%% / D %.1f%% / A %.1f%% "
                      "(worst %.1fpts -- informational blend gap)"
                      % (sk[0] * 100, sk[1] * 100, sk[2] * 100, worst))
        results.append({"family": "1x2", "label": "1X2 triple (sum check)",
                        "claimed_pct": round(total, 1),
                        "recomputed_pct": 100.0,
                        "delta_pts": round(abs(total - 100.0), 1),
                        "flags": flags,
                        "basis": ("1X2 priced triple (%s) H %.1f%% / D %.1f%% / "
                                  "A %.1f%%, sum %.1f%%%s"
                                  % (tsrc, ph * 100, pd * 100, pa * 100,
                                     total, sk_txt))})

    # ---- DNB: push-adjusted value from the blended triple ---------
    reason = (fams.get("draw_no_bet") or {}).get("reason") or ""
    for entry in parse_priced_lines(reason):
        label = entry["label"]
        side = None
        if label in ("DNB Home", "Draw No Bet Home"):
            side = "home"
        elif label in ("DNB Away", "Draw No Bet Away"):
            side = "away"
        if side is None:
            continue
        claimed = entry["claimed_pct"]
        probs, src = _blended_or_skellam()
        if probs is None:
            results.append({"family": "draw_no_bet", "label": label,
                            "claimed_pct": claimed, "recomputed_pct": None,
                            "delta_pts": None, "flags": ["NO_BASIS"],
                            "basis": ("DNB %s: no blended 1X2 triple and no "
                                      "lambdas in record" % side)})
            continue
        ph, pd, pa = probs
        p_side = ph if side == "home" else pa
        expected = p_side / (1.0 - pd) * 100.0 if pd < 1.0 else None
        if expected is None:
            results.append({"family": "draw_no_bet", "label": label,
                            "claimed_pct": claimed, "recomputed_pct": None,
                            "delta_pts": None, "flags": ["NO_BASIS"],
                            "basis": "DNB %s: p_draw leaves no win mass" % side})
            continue
        delta = claimed - expected
        flags = []
        if triple is None:
            flags.append("FALLBACK_MODEL_FIELDS")
        if abs(delta) >= DELTA_WEAK:
            flags.append("PRICED_LINE_MISMATCH")
        outright = p_side * 100.0
        not_lose = (p_side + pd) * 100.0
        if abs(claimed - outright) < 1.0 and abs(delta) > 1.0:
            flags.append("PRICED_DNB_IS_WIN_PROB")
        elif abs(claimed - not_lose) < 1.0 and abs(delta) > 1.0:
            flags.append("PRICED_DNB_IS_NOT_LOSE")
        results.append({"family": "draw_no_bet", "label": label,
                        "claimed_pct": claimed,
                        "recomputed_pct": round(expected, 1),
                        "delta_pts": round(delta, 1), "flags": flags,
                        "basis": ("DNB %s: p_win %.1f%% / (1 - p_draw %.1f%%) "
                                  "= %.1f%% (push-adjusted) [%s]"
                                  % (side, p_side * 100, pd * 100,
                                     expected, src))})

    # ---- DC: unions from the blended triple -----------------------
    reason = (fams.get("double_chance") or {}).get("reason") or ""
    for entry in parse_priced_lines(reason):
        label = entry["label"]
        leg = label
        for prefix in ("DC ", "Double Chance "):
            if leg.startswith(prefix):
                leg = leg[len(prefix):]
        if leg not in ("1X", "12", "X2"):
            continue
        claimed = entry["claimed_pct"]
        probs, src = _blended_or_skellam()
        if probs is None:
            results.append({"family": "double_chance", "label": label,
                            "claimed_pct": claimed, "recomputed_pct": None,
                            "delta_pts": None, "flags": ["NO_BASIS"],
                            "basis": ("DC %s: no blended 1X2 triple and no "
                                      "lambdas in record" % leg)})
            continue
        ph, pd, pa = probs
        expected = {"1X": ph + pd, "12": 1.0 - pd,
                    "X2": pd + pa}[leg] * 100.0
        delta = claimed - expected
        flags = []
        if triple is None:
            flags.append("FALLBACK_MODEL_FIELDS")
        if abs(delta) >= DELTA_WEAK:
            flags.append("PRICED_LINE_MISMATCH")
        results.append({"family": "double_chance", "label": label,
                        "claimed_pct": claimed,
                        "recomputed_pct": round(expected, 1),
                        "delta_pts": round(delta, 1), "flags": flags,
                        "basis": ("DC %s: union from %s = %.1f%%"
                                  % (leg, src, expected))})

    # ---- handicap_3way: Skellam margin (+ blended-DC cross-check) -
    reason = (fams.get("handicap_3way") or {}).get("reason") or ""
    for entry in parse_priced_lines(reason):
        label = entry["label"]
        parsed = _parse_handicap_3way(label)
        if parsed is None:
            continue
        side, shift = parsed
        claimed = entry["claimed_pct"]
        if entry["best_only"] and claimed == 0.0:
            results.append({"family": "handicap_3way", "label": label,
                            "claimed_pct": claimed, "recomputed_pct": None,
                            "delta_pts": None, "flags": ["NO_BASIS"],
                            "basis": ("handicap_3way %s: placeholder raw 0.0%% "
                                      "-- line unpriced, not checkable" % label)})
            continue
        if lam_h is None or lam_a is None:
            results.append({"family": "handicap_3way", "label": label,
                            "claimed_pct": claimed, "recomputed_pct": None,
                            "delta_pts": None, "flags": ["NO_BASIS"],
                            "basis": ("handicap_3way %s: no goal lambdas in "
                                      "record" % label)})
            continue
        p_home, p_draw, p_away = _handicap_3way_probs(lam_h, lam_a, shift)
        expected = {"home": p_home, "draw": p_draw,
                    "away": p_away}[side] * 100.0
        delta = claimed - expected
        flags = []
        note = ""
        # Finding H1: the (1:0) Home / (0:1) Away payoff duplicates a
        # DC union; a driver pricing it off the blended 1X2 (early-B)
        # matches the DC union, not the Skellam margin. Name it.
        if triple is not None and ((shift == 1 and side == "home") or
                                   (shift == -1 and side == "away")):
            ph, pd, pa = triple[:3]
            dc = (ph + pd) * 100.0 if side == "home" else (pd + pa) * 100.0
            if abs(claimed - dc) <= 0.5:
                note = ("; matches blended DC union %.1f%% (driver prices "
                        "this payoff off the blended 1X2 -- Finding-H1 "
                        "basis difference, not an error)" % dc)
        if not note and abs(delta) >= DELTA_WEAK:
            flags.append("PRICED_LINE_MISMATCH")
        results.append({"family": "handicap_3way", "label": label,
                        "claimed_pct": claimed,
                        "recomputed_pct": round(expected, 1),
                        "delta_pts": round(delta, 1), "flags": flags,
                        "basis": ("handicap_3way %s: Skellam margin "
                                  "H %.1f%% / D %.1f%% / A %.1f%% -> %.1f%%%s"
                                  % (label, p_home * 100, p_draw * 100,
                                     p_away * 100, expected, note))})
    return results


def audit_board_priced_lines(verdicts, enrichment_map=None):
    """Run audit_priced_lines over every verdict in a board list.

    Returns a list of per-fixture dicts (index, eventId, fixture,
    priced_lines). The enrichment map is accepted for signature
    symmetry with audit_board; the priced-line checks need only the
    verdict record itself.
    """
    _ = enrichment_map  # accepted for audit_board symmetry; unused
    out = []
    for index, verdict in enumerate(verdicts):
        out.append({
            "index": index,
            "eventId": verdict.get("eventId"),
            "fixture": "%s v %s" % (verdict.get("home"), verdict.get("away")),
            "priced_lines": audit_priced_lines(verdict),
        })
    return out
