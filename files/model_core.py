"""GOAT AI fitted-model foundation (ORACLE import item 8) — model_core.py.

PURE functions only: no I/O, no clock, no network, stdlib ``math`` only
(no numpy / scipy). This module is the FOUNDATION for the fitted model
layer described in plan SS15 ("What it is not yet"). It is NOT a live
selector and it does not ship any pick.

Sources / provenance
--------------------
- Bivariate Poisson: Karlis & Ntzoufras (2003), "Analysis of sports data
  by using bivariate Poisson models". X = X1 + X3, Y = X2 + X3 with
  X1 ~ Pois(lam1), X2 ~ Pois(lam2), X3 ~ Pois(lam3); the caller supplies
  the MARGINAL means lambda_home / lambda_away, so lam1 = lambda_home
  - lambda_3 and lam2 = lambda_away - lambda_3. lambda_3 = 0 reduces to
  independent Poisson.
- Dixon-Coles rho correction: Dixon & Coles (1997), "Modelling association
  football scores and inefficiencies in the football betting market".
  tau(0,0) = 1 - lam_h * lam_a * rho; tau(1,0) = 1 + lam_a * rho;
  tau(0,1) = 1 + lam_h * rho; tau(1,1) = 1 - rho; tau = 1 otherwise.
  Sign convention used here (and in the tests): rho < 0 INFLATES 0-0 and
  1-1 and DEFLATES 1-0 / 0-1. rho = 0 is independent Poisson. The four
  tau adjustments sum to zero, so a Dixon-Coles grid still sums to 1.
- Skellam distribution for goal difference (AH cross-check): the
  difference of two independent Poissons; pmf via the modified Bessel
  function of the first kind, evaluated by its power series (stdlib only).
- Shrinkage: ORACLE's load-bearing lesson — shrink TOWARD THE MARKET,
  never toward a coin flip (proposal item 8). ``shrink_probability``
  blends model and market only; 0.5 appears only if the market (or the
  model) itself is 0.5.
- Goals estimator: plan SS6 rule 20 — xG first, otherwise attack/defence
  strength relative to the league average, NEVER raw per-game averages
  alone. ``expected_goals_from_rates`` implements the backtest's corrected
  Dixon-Coles form: xgh = home_att * away_def / avg_home_goals and
  xga = away_att * home_def / avg_away_goals. The divisor is the trap:
  dividing the away side by avg_away_goals (instead of avg_home_goals)
  inflates home lambda by avg_home/avg_away (~1.16x) — see the
  regression test ``test_fh_lambda_scaling_divisor_trap`` in
  tests/test_item8_model.py, which fails on the swapped implementation.
- Calibration bands: plan SS15 interim map (football-data Phase 2
  backtest, approved 1 Dec 2026). Same bands, same discounts.
- Football-data league parameterisation (added 1 Dec 2026, uses 1/3/4
  of the football-data module — 21 divisions, NOT 22: E0 E1 E2 E3 SC0
  SC1 SC2 SC3 D1 D2 SP1 SP2 I1 I2 F1 F2 N1 B1 P1 T1 G1):
  (Use 1) league base rates from derived.json are the long-run
  calibration anchor — ``league_anchor`` takes a derived.json league
  entry and returns the home/draw/away and goals base rates; no base
  rate is hardcoded anywhere in this module. Confidence numbers
  currently anchor to nothing long-run except the 30-day tracker; the
  base rates are the anchor. (Use 3) proper shrinkage targets:
  ``league_means_from_derived`` exposes the true season-long league
  means (goals, corners, cards, shots, shots on target, fouls) and
  ``shrink_rate_to_league_mean`` / ``shrink_to_league_base`` shrink
  thin-sample estimates toward those means (10-match prior, as in the
  backtest), never toward a made-up prior. (Use 4) xG where lacking:
  ``lambdas_from_xg`` accepts HxG/AxG from football-data as the xG
  input where available, and ``lambdas_from_team_records`` falls back
  to league-relative attack/defence on goals (rule 20) when xG is
  absent — in the 1 Dec 2026 derived.json (season 2627) 18 of the 21
  leagues carry xG and SC1/SC2/SC3 carry none (xg_populated 0), so
  the fallback is exercised, not theoretical. xG coverage on the
  1 Dec board was only 26.7% without football-data. All of these
  functions take plain dicts (the derived.json entries) — this module
  does no file I/O, so the live wiring that loads derived.json into
  the daily run is pipeline work (item 4 / 2 Dec run), not done here.
- Significance gate: ORACLE import item 4 — minN 300, effect floor 0.002,
  95% CI, never auto-apply. ``evaluate_vs_market`` defers to it.

RULE 17 — ABSOLUTE (review finding L3, plan SS6 rule 17)
--------------------------------------------------------
P(Under 2.5) in this module is MODEL-INTERNAL ONLY. It feeds the draw /
AH maths and the low-scoring regime flag; it is NEVER a selectable
market and must never be presented as a selection. Every return dict
that carries it names the key ``p_under_2_5_internal``, carries the
flag ``under_2_5_is_internal_only: True`` and a note string containing
"MODEL-INTERNAL ONLY" and "rule 17". No function in this module returns
an Under-direction selection, and no function should ever be wired to
one. Under-direction markets are still PRICED in the checklist (rule 13)
so coverage stays honest — that pricing lives outside this module.

NO-FLIP GATE — READ BEFORE FITTING ANYTHING
--------------------------------------------
The FIT itself is NOT run until 30 scored days of GOAT AI's own picks
exist AND the entry-4 significance gate PASSES. ``evaluate_vs_market``
is a stub that enforces that: it returns "insufficient-data" below
minN 300, "no-flip" unless the model beats the market on BOTH Brier
score and log-loss on HELD-OUT data by at least the effect floor, and
"ship" only when all of those hold. NO-FLIP is a legitimate outcome —
ORACLE's own Phase 9 run ended in NO-FLIP (the fitted model lost to the
market and did not ship). The exact Phase 9 numbers were NOT located in
the files read (verification, 1 Dec 2026), so no figures are cited here;
the discipline — be prepared for the fitted model to lose to the price —
stands. Expect the same possibility here. The 95% CI / bootstrap half of the entry-4 gate is NOT computed
by this stub; the entry-4 harness owns it.

Recording rule (proposal item 8, "Start now"): from the 2 Dec run,
record outcome rows for EVERY candidate, picked or not — otherwise the
day-30 fit trains on selection-biased winners only.

Limits (stated plainly)
-----------------------
- 1X2 prices alone cannot identify lambda_3 or rho: ``fit_lambdas_from_1x2``
  fits lambda_home / lambda_away with lambda_3 = 0 and rho = 0.
  lambda_3 / rho are fitted per league from scorelines (``fit_rho``).
- The scoreline grid truncates at ``max_goals`` (default 10) per team.
  Raw cells keep their exact pmf meaning and sum to
  ``truncated_grid_total`` below 1. Derived probabilities in
  ``match_probabilities`` use a grown normalised grid that computes
  the tail explicitly, and the shortfall stays visible as
  ``truncated_grid_total`` plus ``tail_mass``. Tail mass never
  counts as Under.
- ``fit_rho`` is a SCAFFOLD: a grid search over rho on supplied matches
  with model lambdas attached. It needs >= 30 matches and is provisional
  until fitted on GOAT AI's own scored ledger after 30 days.
- Nothing here is calibrated on GOAT AI's live picks yet — there are
  none. The interim calibration map (SS15) remains the live map until
  the fitted layer clears the gate.
"""

import math

import xg_provenance

__all__ = [
    "MAX_GOALS",
    "FH_SHARE",
    "LOW_SCORING_TOTAL_THRESHOLD",
    "MIN_N_GATE",
    "EFFECT_FLOOR_BRIER",
    "PLAN_BANDS",
    "PLAN_BAND_DISCOUNTS",
    "poisson_pmf",
    "bivariate_pmf",
    "dixon_coles_tau",
    "dixon_coles_pmf",
    "scoreline_grid",
    "match_probabilities",
    "skellam_pmf",
    "skellam_distribution",
    "ah_probabilities_skellam",
    "ah_probabilities_grid",
    "expected_goals_from_rates",
    "first_half_lambdas",
    "second_half_lambdas",
    "margin_remove_1x2",
    "fit_lambdas_from_1x2",
    "shrink_probability",
    "shrink_1x2",
    "league_anchor",
    "league_means_from_derived",
    "shrink_rate_to_league_mean",
    "shrink_to_league_base",
    "gap_vs_anchor",
    "lambdas_from_xg",
    "lambdas_from_team_records",
    "fit_rho",
    "calibration_by_band",
    "brier_score",
    "log_loss",
    "evaluate_vs_market",
    "A_MARKET",
    "HFPTS_EDGE_CEIL",
    "HFPTS_REL_K",
    "hfpts_reliability",
    "hfpts_edge_ceiling",
    "hfpts_blend",
    "compare_candidates",
    "calibration_by_league",
    "fit_rho_by_league",
    "log_pool_weight",
    "fit_temperature",
    "apply_temperature",
    "apply_platt",
    "fit_platt",
    "apply_dirichlet",
    "fit_dirichlet",
    "apply_prior_shift",
    "fit_prior_shift_strength",
]

# ---------------------------------------------------------------- constants

MAX_GOALS = 10
# Measured first-half share of all goals, football-data Phase 2 backtest
# (36,064 matches, 2021/22-2025/26): 44.69%. Used ONLY to split a
# full-match lambda into half lambdas; never to invent half-level data.
FH_SHARE = 0.4469
# A fixture is flagged LOW_SCORING when its expected total goals fall
# below this. Regime descriptor only — never a selection, never a gate.
LOW_SCORING_TOTAL_THRESHOLD = 2.2
# Entry-4 significance gate thresholds (proposal item 4; review H4).
MIN_N_GATE = 300
EFFECT_FLOOR_BRIER = 0.002

# HFPTS blend constants (ORACLE tools/hfpts_selection_engine.py:91-92, 848-875;
# oracle_methodology_ingestion_features.md step 6; oracle_current_engine.md:80).
# A_MARKET: "the market carries the weight of about three solid sources".
A_MARKET = 3.0
# HFPTS_EDGE_CEIL: owner directive 2026-11-02 — a stats-over-market gap above
# 8 points is clipped, not trusted (ingestion_features.md step 5).
HFPTS_EDGE_CEIL = 0.08
# HFPTS_REL_K: rel(n) = n / (n + 8); CFG['rel_k'] = 8.0.
HFPTS_REL_K = 8.0

# Plan SS15 interim calibration map: (low, high, label, discount_pts).
# Bands are implied-probability bands; discounts are the points by which
# stated confidence is discounted before slip ranking. The 80%+ band is
# an extension beyond the interim map (no discount defined there yet).
PLAN_BANDS = [
    (0.00, 0.10, "0-10%", 33),
    (0.10, 0.20, "10-20%", 23),
    (0.20, 0.30, "20-30%", 18),
    (0.30, 0.40, "30-40%", 15),
    (0.40, 0.50, "40-50%", 11),
    (0.50, 0.60, "50-60%", 11),
    (0.60, 0.70, "60-70%", 9),
    (0.70, 0.80, "70-80%", 12),
    (0.80, 1.0001, "80%+", None),
]
PLAN_BAND_DISCOUNTS = {label: disc for (_, _, label, disc) in PLAN_BANDS}

_MIN_RHO = -0.5
_MAX_RHO = 0.5
_MIN_FIT_RHO_MATCHES = 30


# ---------------------------------------------------------------- validation

def _check_lambda(value, name):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError("%s must be a number, got %r" % (name, value))
    if not math.isfinite(value) or value <= 0:
        raise ValueError("%s must be positive and finite, got %r" % (name, value))
    return float(value)


def _check_prob(value, name):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError("%s must be a number, got %r" % (name, value))
    if not math.isfinite(value) or value < 0.0 or value > 1.0:
        raise ValueError("%s must be in [0, 1], got %r" % (name, value))
    return float(value)


def _check_lambda3(lambda_home, lambda_away, lambda_3):
    if not isinstance(lambda_3, (int, float)) or isinstance(lambda_3, bool):
        raise ValueError("lambda_3 must be a number, got %r" % (lambda_3,))
    if not math.isfinite(lambda_3) or lambda_3 < 0:
        raise ValueError("lambda_3 must be >= 0, got %r" % (lambda_3,))
    if lambda_3 >= min(lambda_home, lambda_away):
        raise ValueError(
            "lambda_3 (%r) must be < min(lambda_home, lambda_away) (%r); "
            "the marginal means are lambda_home/lambda_away and the "
            "independent components are lambda - lambda_3"
            % (lambda_3, min(lambda_home, lambda_away))
        )
    return float(lambda_3)


def _check_rho(rho):
    if not isinstance(rho, (int, float)) or isinstance(rho, bool):
        raise ValueError("rho must be a number, got %r" % (rho,))
    if not math.isfinite(rho) or rho < _MIN_RHO or rho > _MAX_RHO:
        raise ValueError(
            "rho must be in [%s, %s], got %r" % (_MIN_RHO, _MAX_RHO, rho)
        )
    return float(rho)


# ---------------------------------------------------------------- Poisson core

def poisson_pmf(k, lam):
    """P(X = k) for X ~ Poisson(lam).

    Inputs: k (int >= 0), lam (float > 0). Output: float in [0, 1].
    Limit: exact in floating point for the lambda range used here
    (0.05-4.5); computed as exp(-lam) * lam**k / k!.
    """
    if not isinstance(k, int) or isinstance(k, bool) or k < 0:
        raise ValueError("k must be an int >= 0, got %r" % (k,))
    lam = _check_lambda(lam, "lam")
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def bivariate_pmf(home_goals, away_goals, lambda_home, lambda_away, lambda_3=0.0):
    """Joint P(home = h, away = a) under the Karlis & Ntzoufras (2003)
    bivariate Poisson.

    Inputs: home_goals / away_goals (ints >= 0); lambda_home /
    lambda_away (marginal expected goals, floats > 0); lambda_3
    (covariance / shared-goals component, float >= 0 and
    < min(lambda_home, lambda_away)).
    Output: float in [0, 1].
    Method: X = X1 + X3, Y = X2 + X3 with X1 ~ Pois(lambda_home -
    lambda_3), X2 ~ Pois(lambda_away - lambda_3), X3 ~ Pois(lambda_3),
    summed over the shared count k = 0..min(h, a). lambda_3 = 0 is
    exactly independent Poisson. Larger lambda_3 raises P(draw) and
    P(0-0) at fixed marginals — that is the point: independent Poisson
    underfits draws.
    Limit: 1X2 prices alone cannot identify lambda_3; fit it per league
    from scorelines (see fit_rho / the day-30 fit), never from 1X2 odds.
    """
    if not isinstance(home_goals, int) or isinstance(home_goals, bool) or home_goals < 0:
        raise ValueError("home_goals must be an int >= 0, got %r" % (home_goals,))
    if not isinstance(away_goals, int) or isinstance(away_goals, bool) or away_goals < 0:
        raise ValueError("away_goals must be an int >= 0, got %r" % (away_goals,))
    lambda_home = _check_lambda(lambda_home, "lambda_home")
    lambda_away = _check_lambda(lambda_away, "lambda_away")
    lambda_3 = _check_lambda3(lambda_home, lambda_away, lambda_3)
    lam1 = lambda_home - lambda_3
    lam2 = lambda_away - lambda_3
    total = 0.0
    for k in range(min(home_goals, away_goals) + 1):
        total += (
            (lambda_3 ** k) / math.factorial(k)
            * (lam1 ** (home_goals - k)) / math.factorial(home_goals - k)
            * (lam2 ** (away_goals - k)) / math.factorial(away_goals - k)
        )
    return math.exp(-(lam1 + lam2 + lambda_3)) * total


def dixon_coles_tau(home_goals, away_goals, lambda_home, lambda_away, rho):
    """Dixon-Coles (1997) low-scoreline correction factor tau(h, a).

    Inputs: scoreline (h, a) ints >= 0; lambda_home / lambda_away
    (floats > 0); rho (float in [-0.5, 0.5]).
    Output: float multiplier applied to the independent-Poisson pmf.
    tau(0,0) = 1 - lam_h*lam_a*rho; tau(1,0) = 1 + lam_a*rho;
    tau(0,1) = 1 + lam_h*rho; tau(1,1) = 1 - rho; tau = 1 otherwise.
    With rho < 0 (the usual fitted sign) 0-0 and 1-1 are inflated and
    1-0 / 0-1 deflated. The four adjustments sum to zero, so a
    Dixon-Coles grid still sums to 1.
    Limit: raises ValueError if any tau <= 0 (rho too extreme for these
    lambdas). rho and lambda_3 are alternative correlation mechanisms —
    do not use both at once (scoreline_grid enforces this).
    """
    if not isinstance(home_goals, int) or isinstance(home_goals, bool) or home_goals < 0:
        raise ValueError("home_goals must be an int >= 0, got %r" % (home_goals,))
    if not isinstance(away_goals, int) or isinstance(away_goals, bool) or away_goals < 0:
        raise ValueError("away_goals must be an int >= 0, got %r" % (away_goals,))
    lambda_home = _check_lambda(lambda_home, "lambda_home")
    lambda_away = _check_lambda(lambda_away, "lambda_away")
    rho = _check_rho(rho)
    if home_goals == 0 and away_goals == 0:
        tau = 1.0 - lambda_home * lambda_away * rho
    elif home_goals == 1 and away_goals == 0:
        tau = 1.0 + lambda_away * rho
    elif home_goals == 0 and away_goals == 1:
        tau = 1.0 + lambda_home * rho
    elif home_goals == 1 and away_goals == 1:
        tau = 1.0 - rho
    else:
        return 1.0
    if tau <= 0:
        raise ValueError(
            "Dixon-Coles tau <= 0 (%.4f) for scoreline %d-%d with "
            "lambda_home=%.3f, lambda_away=%.3f, rho=%.3f — rho too "
            "extreme for these lambdas" % (tau, home_goals, away_goals,
                                            lambda_home, lambda_away, rho)
        )
    return tau


def dixon_coles_pmf(home_goals, away_goals, lambda_home, lambda_away, rho):
    """P(h, a) = independent-Poisson pmf * Dixon-Coles tau(h, a).

    Inputs / outputs as dixon_coles_tau; output float in [0, 1].
    rho = 0 returns the independent Poisson pmf exactly.
    """
    return (
        poisson_pmf(home_goals, lambda_home)
        * poisson_pmf(away_goals, lambda_away)
        * dixon_coles_tau(home_goals, away_goals, lambda_home, lambda_away, rho)
    )


def scoreline_grid(lambda_home, lambda_away, lambda_3=0.0, rho=0.0,
                   max_goals=MAX_GOALS, normalize=False):
    """Full scoreline grid {(h, a): P(h, a)} for h, a in 0..max_goals.

    Inputs: lambda_home / lambda_away (marginal expected goals);
    lambda_3 (bivariate-Poisson covariance, default 0); rho
    (Dixon-Coles correction, default 0); max_goals (default 10);
    normalize (default False).
    Output: dict with (max_goals+1)**2 entries. By default cells are
    raw pmf values and sum to the truncated grid total below 1, so
    exact cell contracts keep their meaning. With normalize=True
    every cell is divided by that raw total and the grid sums to 1.
    Derived probabilities must use the normalised grid, or the
    missing tail mass leaks into whichever outcome is computed as
    1 minus the rest.
    Limit: lambda_3 != 0 and rho != 0 together raise ValueError —
    pick one correlation mechanism. rho is applied on the independent
    base, lambda_3 on the bivariate base. A raw total of zero or a
    non-finite total raises ValueError when normalize=True, because
    no honest probability set exists to return.
    """
    lambda_home = _check_lambda(lambda_home, "lambda_home")
    lambda_away = _check_lambda(lambda_away, "lambda_away")
    lambda_3 = _check_lambda3(lambda_home, lambda_away, lambda_3)
    rho = _check_rho(rho)
    if lambda_3 != 0.0 and rho != 0.0:
        raise ValueError(
            "lambda_3 (%r) and rho (%r) are alternative correlation "
            "mechanisms — use one at a time" % (lambda_3, rho)
        )
    if not isinstance(max_goals, int) or isinstance(max_goals, bool) or max_goals < 0:
        raise ValueError("max_goals must be an int >= 0, got %r" % (max_goals,))
    grid = {}
    if lambda_3 != 0.0:
        for h in range(max_goals + 1):
            for a in range(max_goals + 1):
                grid[(h, a)] = bivariate_pmf(
                    h, a, lambda_home, lambda_away, lambda_3)
    else:
        # Precompute marginal pmfs once. Recomputing them per cell
        # made grown grids needlessly slow in the lambda fit loop,
        # with identical float values either way.
        home_pmf = [poisson_pmf(h, lambda_home)
                    for h in range(max_goals + 1)]
        away_pmf = [poisson_pmf(a, lambda_away)
                    for a in range(max_goals + 1)]
        for h in range(max_goals + 1):
            for a in range(max_goals + 1):
                cell = home_pmf[h] * away_pmf[a]
                if rho != 0.0 and h <= 1 and a <= 1:
                    # Tau differs from 1 only on the four low cells.
                    cell *= dixon_coles_tau(
                        h, a, lambda_home, lambda_away, rho)
                grid[(h, a)] = cell
    if normalize:
        # Normalise once, here, so every derived probability consumer
        # shares one mass convention instead of each caller patching
        # the truncated shortfall into a different outcome.
        raw_total = sum(grid.values())
        if not math.isfinite(raw_total) or raw_total <= 0.0:
            raise ValueError(
                "scoreline grid raw total must be finite and > 0 to "
                "normalize, got %r" % (raw_total,))
        grid = {cell: p / raw_total for cell, p in grid.items()}
    return grid


def _effective_max_goals(lambda_home, lambda_away, max_goals):
    """Grid bound that makes the truncated tail negligible.

    Inputs: marginal lambdas and the caller's minimum bound.
    Output: int bound at least max_goals, grown to mean plus seven
    standard deviations plus seven for the larger lambda. At that
    bound the Poisson tail beyond the grid is far below 1e-12 for
    football lambdas, so derived probabilities carry no truncation
    leak and low scoreline cells keep their exact values. Scaling a
    truncated grid up instead would distort every cell and still
    underweight high scoring outcomes.
    """
    lam = max(float(lambda_home), float(lambda_away))
    grown = int(math.ceil(lam + 7.0 * math.sqrt(lam + 1.0) + 7.0))
    return max(int(max_goals), grown)


def match_probabilities(lambda_home, lambda_away, lambda_3=0.0, rho=0.0,
                        max_goals=MAX_GOALS):
    """First-class match outputs from a scoreline grid.

    Inputs: lambda_home / lambda_away (marginal expected goals);
    lambda_3 / rho (one correlation mechanism, default neither);
    max_goals (default 10).
    Output: dict with
      p_home / p_draw / p_away (sum to 1 over the normalised grid),
      p_0_0 / p_1_0 / p_0_1 / p_1_1 (low scorelines, first-class),
      p_over_1_5 / p_over_2_5 (Over-direction totals — selectable
        families; Over is NOT banned by rule 17),
      p_btts_yes,
      p_home_win_or_draw / p_away_win_or_draw (Double Chance helpers,
        feed rule 25 arithmetic; note DC outcome probabilities sum to
        2 across 1X/12/X2, never normalised to 1),
      expected_home_goals / expected_away_goals / expected_total_goals,
      p_total_le_2, low_scoring (bool) + low_scoring_reason,
      grid_total (sum of the grid probabilities derive from; 1.0),
      truncated_grid_total (raw sum at the requested max_goals),
      tail_mass (1 - truncated_grid_total; the mass beyond the
        requested truncation, computed explicitly in the grown
        grid, never counted as Under),
      effective_max_goals (grown grid bound actually used),
      lambda_home / lambda_away / lambda_3 / rho (echoed),
      model ("bivariate-poisson" / "independent-poisson-dixon-coles" /
        "independent-poisson").
    RULE 17 — P(Under 2.5) is MODEL-INTERNAL ONLY: it is returned ONLY
    as ``p_under_2_5_internal`` with ``under_2_5_is_internal_only:
    True`` and the note "MODEL-INTERNAL ONLY — feeds draw/AH maths,
    never a selectable market (rule 17)". It must never be presented
    as a selection, in a slip, or in a report's selections list. The
    low_scoring flag is a regime descriptor, not a market.
    """
    truncated_grid = scoreline_grid(lambda_home, lambda_away, lambda_3,
                                    rho, max_goals)
    truncated_grid_total = sum(truncated_grid.values())
    if not math.isfinite(truncated_grid_total) or truncated_grid_total <= 0.0:
        raise ValueError(
            "scoreline grid raw total must be finite and > 0, got %r"
            % (truncated_grid_total,))
    # Derive every probability from a grown, normalised grid.
    # Computing any outcome as 1 minus the truncated rest would hand
    # it the missing tail mass, which is almost all high scoring
    # outcomes. Growing the grid computes that tail explicitly and
    # keeps low scoreline cells exact.
    effective_max_goals = _effective_max_goals(
        lambda_home, lambda_away, max_goals)
    grid = scoreline_grid(lambda_home, lambda_away, lambda_3, rho,
                          effective_max_goals, normalize=True)
    grid_total = sum(grid.values())
    p_home = p_draw = p_away = 0.0
    p_over_1_5 = p_over_2_5 = 0.0
    p_btts = 0.0
    p_total_le_2 = 0.0
    for (h, a), p in grid.items():
        if h > a:
            p_home += p
        elif h == a:
            p_draw += p
        else:
            p_away += p
        if h + a >= 2:
            p_over_1_5 += p
        if h + a >= 3:
            p_over_2_5 += p
        if h >= 1 and a >= 1:
            p_btts += p
        if h + a <= 2:
            p_total_le_2 += p
    expected_total = float(lambda_home) + float(lambda_away)
    low_scoring = expected_total < LOW_SCORING_TOTAL_THRESHOLD
    if low_scoring:
        reason = (
            "expected total goals %.2f < %.2f threshold"
            % (expected_total, LOW_SCORING_TOTAL_THRESHOLD)
        )
    else:
        reason = (
            "expected total goals %.2f >= %.2f threshold"
            % (expected_total, LOW_SCORING_TOTAL_THRESHOLD)
        )
    if lambda_3 != 0.0:
        model = "bivariate-poisson"
    elif rho != 0.0:
        model = "independent-poisson-dixon-coles"
    else:
        model = "independent-poisson"
    return {
        "lambda_home": float(lambda_home),
        "lambda_away": float(lambda_away),
        "lambda_3": float(lambda_3),
        "rho": float(rho),
        "model": model,
        "p_home": p_home,
        "p_draw": p_draw,
        "p_away": p_away,
        "p_0_0": grid.get((0, 0), 0.0),
        "p_1_0": grid.get((1, 0), 0.0),
        "p_0_1": grid.get((0, 1), 0.0),
        "p_1_1": grid.get((1, 1), 0.0),
        "p_over_1_5": p_over_1_5,
        "p_over_2_5": p_over_2_5,
        # RULE 17: MODEL-INTERNAL ONLY — never a selectable market.
        # Derived from normalised cells with total goals <= 2, the
        # same cells as p_total_le_2, so tail mass never counts here.
        "p_under_2_5_internal": p_total_le_2,
        "under_2_5_is_internal_only": True,
        "p_under_2_5_internal_note": (
            "MODEL-INTERNAL ONLY — feeds draw/AH maths, never a "
            "selectable market (rule 17)"
        ),
        "p_btts_yes": p_btts,
        "p_home_win_or_draw": p_home + p_draw,
        "p_away_win_or_draw": p_away + p_draw,
        "expected_home_goals": float(lambda_home),
        "expected_away_goals": float(lambda_away),
        "expected_total_goals": expected_total,
        "p_total_le_2": p_total_le_2,
        "low_scoring": low_scoring,
        "low_scoring_reason": reason,
        "grid_total": grid_total,
        "truncated_grid_total": truncated_grid_total,
        "tail_mass": 1.0 - truncated_grid_total,
        "effective_max_goals": effective_max_goals,
    }


# ---------------------------------------------------------------- Skellam (AH)

def _bessel_i(n, z):
    """Modified Bessel function of the first kind I_n(z), power series.

    Inputs: n (int >= 0), z (float >= 0). Output: float.
    Series: I_n(z) = sum_m (z/2)^(2m+n) / (m! * Gamma(m+n+1)).
    Limit: converges fast for the z used here (z = 2*sqrt(lam_h*lam_a)
    <= 9 at lam <= 4.5); loop caps at 500 terms with a 1e-16
    relative-convergence break.
    """
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        raise ValueError("n must be an int >= 0, got %r" % (n,))
    if z < 0:
        raise ValueError("z must be >= 0, got %r" % (z,))
    if z == 0:
        return 1.0 if n == 0 else 0.0
    total = 0.0
    half = z / 2.0
    for m in range(500):
        term = (half ** (2 * m + n)) / (
            math.factorial(m) * math.gamma(m + n + 1)
        )
        total += term
        if m > n and term < 1e-16 * max(1.0, abs(total)):
            break
    return total


def skellam_pmf(k, lambda_home, lambda_away):
    """P(goal difference = k) for independent Poissons.

    Inputs: k (int, any sign); lambda_home / lambda_away (floats > 0).
    Output: float in [0, 1].
    P(D=k) = exp(-(lam_h+lam_a)) * (lam_h/lam_a)^(k/2) *
    I_|k|(2*sqrt(lam_h*lam_a)). Cross-check: summing this over k must
    match the goal-difference distribution of scoreline_grid.
    """
    if not isinstance(k, int) or isinstance(k, bool):
        raise ValueError("k must be an int, got %r" % (k,))
    lambda_home = _check_lambda(lambda_home, "lambda_home")
    lambda_away = _check_lambda(lambda_away, "lambda_away")
    z = 2.0 * math.sqrt(lambda_home * lambda_away)
    return (
        math.exp(-(lambda_home + lambda_away))
        * (lambda_home / lambda_away) ** (k / 2.0)
        * _bessel_i(abs(k), z)
    )


def skellam_distribution(lambda_home, lambda_away, k_min=-8, k_max=8):
    """{k: P(D = k)} for k in k_min..k_max (goal difference, home - away).

    Inputs: lambda_home / lambda_away (floats > 0); k range (ints).
    Output: dict summing to ~1 over a wide enough range (the tails
    beyond +-8 are negligible at typical lambdas).
    """
    lambda_home = _check_lambda(lambda_home, "lambda_home")
    lambda_away = _check_lambda(lambda_away, "lambda_away")
    if not isinstance(k_min, int) or not isinstance(k_max, int) or k_min > k_max:
        raise ValueError("need ints with k_min <= k_max, got %r, %r" % (k_min, k_max))
    return {k: skellam_pmf(k, lambda_home, lambda_away)
            for k in range(k_min, k_max + 1)}


def ah_probabilities_skellam(lambda_home, lambda_away, line):
    """Asian Handicap outcome probabilities from the Skellam distribution.

    Inputs: lambda_home / lambda_away (floats > 0); line (float, the
    HOME handicap in goals — e.g. -0.5 means home gives half a goal,
    +1.5 means home receives 1.5 goals).
    Output: dict {line, p_cover, p_push, p_lose} where the home side
    covers if (home_goals - away_goals) + line > 0, pushes if == 0,
    loses if < 0. Whole/half/quarter lines all work; quarter lines
    split cover/push/lose across the two half-lines only in the sense
    that the Skellam mass at the exact push difference is the push mass
    (for a quarter line the push mass is 0 in practice — the graded
    half-win / half-loss split is settlement's job, entry 5, not this
    function's). Cross-check against ah_probabilities_grid in the tests.
    """
    lambda_home = _check_lambda(lambda_home, "lambda_home")
    lambda_away = _check_lambda(lambda_away, "lambda_away")
    if not isinstance(line, (int, float)) or isinstance(line, bool):
        raise ValueError("line must be a number, got %r" % (line,))
    line = float(line)
    # Difference d = h - a needed: cover if d > -line, push if d == -line.
    threshold = -line
    # d is an integer; cover iff d >= floor(threshold)+1 when threshold
    # is integral, else d > threshold. Compute exactly via the pmf.
    p_cover = p_push = p_lose = 0.0
    for k in range(-30, 31):
        p = skellam_pmf(k, lambda_home, lambda_away)
        margin = k + line
        if margin > 0:
            p_cover += p
        elif margin == 0:
            p_push += p
        else:
            p_lose += p
    return {"line": line, "p_cover": p_cover, "p_push": p_push, "p_lose": p_lose}


def ah_probabilities_grid(lambda_home, lambda_away, line, lambda_3=0.0,
                          rho=0.0, max_goals=MAX_GOALS):
    """Same AH outcome probabilities, derived from the scoreline grid.

    Inputs: as ah_probabilities_skellam plus lambda_3 / rho / max_goals.
    Output: same {line, p_cover, p_push, p_lose} shape. This is the
    cross-check partner for the Skellam version: with lambda_3 = 0 and
    rho = 0 the two must agree to within grid truncation (tests assert
    this). With lambda_3 / rho set, the grid version carries the
    correlation and the Skellam version does not — the difference is
    the correlation's effect on AH, not an error.
    """
    grid = scoreline_grid(
        lambda_home, lambda_away, lambda_3, rho,
        _effective_max_goals(lambda_home, lambda_away, max_goals),
        normalize=True)
    p_cover = p_push = p_lose = 0.0
    for (h, a), p in grid.items():
        margin = (h - a) + float(line)
        if margin > 0:
            p_cover += p
        elif margin == 0:
            p_push += p
        else:
            p_lose += p
    return {"line": float(line), "p_cover": p_cover, "p_push": p_push,
            "p_lose": p_lose}


# ---------------------------------------------------------------- lambdas

def expected_goals_from_rates(home_att, away_def, away_att, home_def,
                              avg_home_goals, avg_away_goals):
    """Expected goals from attack/defence rates, league-relative
    (plan SS6 rule 20; backtest corrected formula).

    Inputs: home_att (home attack rate), away_def (away defence rate —
    goals the away side concedes on the road), away_att, home_def,
    avg_home_goals (league mean goals scored by home teams),
    avg_away_goals (league mean goals scored by away teams). All
    floats > 0.
    Output: (lambda_home, lambda_away) with
        lambda_home = home_att * away_def / avg_home_goals
        lambda_away = away_att * home_def / avg_away_goals
    THE DIVISOR IS THE TRAP: home_att and away_def both have league
    mean avg_home_goals (a home team scores what away teams concede);
    away_att and home_def both have mean avg_away_goals. Dividing the
    away side by avg_away_goals instead inflates lambda_home by
    avg_home/avg_away (~1.16x) and deflates lambda_away by the inverse
    — the backtest's bug 1 (+13pts home / -9pts away). The regression
    test test_fh_lambda_scaling_divisor_trap fails on the swapped
    version. Outputs are clamped to [0.05, 4.5] like the backtest.
    """
    for name, v in (("home_att", home_att), ("away_def", away_def),
                    ("away_att", away_att), ("home_def", home_def),
                    ("avg_home_goals", avg_home_goals),
                    ("avg_away_goals", avg_away_goals)):
        _check_lambda(v, name)
    lambda_home = home_att * away_def / avg_home_goals
    lambda_away = away_att * home_def / avg_away_goals
    return (max(0.05, min(4.5, lambda_home)),
            max(0.05, min(4.5, lambda_away)))


def first_half_lambdas(lambda_home, lambda_away, fh_share=FH_SHARE):
    """Split full-match lambdas into first-half lambdas.

    Inputs: lambda_home / lambda_away (floats > 0); fh_share (float in
    (0, 1), default FH_SHARE = 0.4469, the measured first-half goal
    share from the football-data backtest).
    Output: (lambda_home_first_half, lambda_away_first_half) =
    (lambda_home * fh_share, lambda_away * fh_share).
    THE SCALING IS THE TRAP (ORACLE FH lambda-scaling bug, review L2):
    the HOME share scales the HOME lambda and the AWAY share scales the
    AWAY lambda. Swapping them silently inverts the half — the
    regression test uses asymmetric lambdas (2.0 vs 0.5) so a swap
    changes the answer and fails. Second-half lambdas are the
    complement (1 - fh_share); see second_half_lambdas.
    """
    lambda_home = _check_lambda(lambda_home, "lambda_home")
    lambda_away = _check_lambda(lambda_away, "lambda_away")
    if not isinstance(fh_share, (int, float)) or isinstance(fh_share, bool):
        raise ValueError("fh_share must be a number, got %r" % (fh_share,))
    if not 0.0 < fh_share < 1.0:
        raise ValueError("fh_share must be in (0, 1), got %r" % (fh_share,))
    return (lambda_home * fh_share, lambda_away * fh_share)


def second_half_lambdas(lambda_home, lambda_away, fh_share=FH_SHARE):
    """Second-half lambdas: (lambda_home * (1 - fh_share),
    lambda_away * (1 - fh_share)). Same trap warning as
    first_half_lambdas — each team's own lambda is scaled."""
    lambda_home = _check_lambda(lambda_home, "lambda_home")
    lambda_away = _check_lambda(lambda_away, "lambda_away")
    if not isinstance(fh_share, (int, float)) or isinstance(fh_share, bool):
        raise ValueError("fh_share must be a number, got %r" % (fh_share,))
    if not 0.0 < fh_share < 1.0:
        raise ValueError("fh_share must be in (0, 1), got %r" % (fh_share,))
    return (lambda_home * (1.0 - fh_share), lambda_away * (1.0 - fh_share))


# ---------------------------------------------------------------- market fit

def margin_remove_1x2(home_odds, draw_odds, away_odds):
    """Margin-removed 1X2 probabilities from decimal odds.

    Inputs: three decimal odds (floats > 1). Output: dict
    {p_home, p_draw, p_away, margin} where the implied probabilities
    (1/odds) are normalised to sum to 1 and margin = sum(1/odds) - 1
    (the book's overround). Standard bookmaking arithmetic; the same
    de-vig the daily pipeline applies before any edge is computed.
    Limit: this is the simple normalisation de-vig. Ladder-aware
    de-vig (nested markets, booksum 2.29-3.28) is an honourable mention
    in the proposal, not implemented here.
    """
    for name, o in (("home_odds", home_odds), ("draw_odds", draw_odds),
                    ("away_odds", away_odds)):
        if not isinstance(o, (int, float)) or isinstance(o, bool):
            raise ValueError("%s must be a number, got %r" % (name, o))
        if not math.isfinite(o) or o <= 1.0:
            raise ValueError("%s must be > 1.0, got %r" % (name, o))
    inv = [1.0 / home_odds, 1.0 / draw_odds, 1.0 / away_odds]
    total = sum(inv)
    return {
        "p_home": inv[0] / total,
        "p_draw": inv[1] / total,
        "p_away": inv[2] / total,
        "margin": total - 1.0,
    }


def margin_remove_dc(odds_1x, odds_12, odds_x2):
    """Margin-removed Double Chance cover probabilities (A5/C4).

    DC covers overlap, so cover probabilities sum to 2, never 1.
    With q = 1/odds per cover, sum(q) = 2 * (1X2 booksum), so the
    fair cover is 2 * q_cover / sum(q). Pricing a DC pick from
    1/odds alone keeps the full margin in the implied; when the
    actual DC triple is unavailable the edge claim is suppressed
    instead (goat_pricing.repair_verdict_pricing). Same formula as
    goat_pricing.dc_margin_removed_implied; tests assert agreement.
    """
    for name, o in (("odds_1x", odds_1x), ("odds_12", odds_12),
                    ("odds_x2", odds_x2)):
        if not isinstance(o, (int, float)) or isinstance(o, bool):
            raise ValueError("%s must be a number, got %r" % (name, o))
        if not math.isfinite(o) or o <= 1.0:
            raise ValueError("%s must be > 1.0, got %r" % (name, o))
    q = [1.0 / odds_1x, 1.0 / odds_12, 1.0 / odds_x2]
    total = sum(q)
    p_1x, p_12, p_x2 = (2.0 * x / total for x in q)
    return {
        "p_1x": p_1x, "p_12": p_12, "p_x2": p_x2,
        "p_home": (p_1x + p_12 - p_x2) / 2.0,
        "p_draw": (p_1x + p_x2 - p_12) / 2.0,
        "p_away": (p_12 + p_x2 - p_1x) / 2.0,
        "margin": total / 2.0 - 1.0,
    }


def _model_1x2(lambda_home, lambda_away, max_goals=MAX_GOALS):
    grid = scoreline_grid(
        lambda_home, lambda_away, 0.0, 0.0,
        _effective_max_goals(lambda_home, lambda_away, max_goals),
        normalize=True)
    p_home = p_draw = p_away = 0.0
    for (h, a), p in grid.items():
        if h > a:
            p_home += p
        elif h == a:
            p_draw += p
        else:
            p_away += p
    return p_home, p_draw, p_away


def fit_lambdas_from_1x2(home_odds, draw_odds, away_odds):
    """Fit (lambda_home, lambda_away) so the model's 1X2 reproduces the
    MARGIN-REMOVED market 1X2.

    Inputs: three decimal odds (floats > 1).
    Output: dict {lambda_home, lambda_away, lambda_3: 0.0, rho: 0.0,
    target_p_home/draw/away, model_p_home/draw/away,
    max_abs_error, converged, iterations, method}.
    Method: deterministic coordinate descent on (log lambda_home,
    log lambda_away) minimising squared error on (p_home, p_draw)
    (p_away follows from the sum); step halves whenever no move
    improves, up to 500 iterations; lambdas clamped to [0.05, 4.5]
    like the backtest. No randomness, no I/O.
    Limits: 1X2 prices alone cannot identify lambda_3 or rho, so the
    fit assumes independent Poisson (lambda_3 = 0, rho = 0) — the
    fitted lambdas are the market-consistent marginals, not a
    scoreline fit. If the target sits outside the reachable range
    (extreme odds), converged is False and max_abs_error says by how
    much; callers must not silently use an unconverged fit.
    """
    target = margin_remove_1x2(home_odds, draw_odds, away_odds)
    t_home, t_draw = target["p_home"], target["p_draw"]

    def sse(lh, la):
        p_home, p_draw, _ = _model_1x2(lh, la)
        return (p_home - t_home) ** 2 + (p_draw - t_draw) ** 2

    x = [math.log(1.3), math.log(1.3)]
    best = sse(math.exp(x[0]), math.exp(x[1]))
    step = 0.5
    iterations = 0
    for iterations in range(1, 501):
        improved = False
        for i in (0, 1):
            for sign in (+1.0, -1.0):
                cand = list(x)
                cand[i] = min(math.log(4.5), max(math.log(0.05), cand[i] + sign * step))
                err = sse(math.exp(cand[0]), math.exp(cand[1]))
                if err < best - 1e-12:
                    x, best = cand, err
                    improved = True
        if not improved:
            step /= 2.0
            if step < 1e-7:
                break
    lambda_home = math.exp(x[0])
    lambda_away = math.exp(x[1])
    p_home, p_draw, p_away = _model_1x2(lambda_home, lambda_away)
    max_err = max(abs(p_home - t_home), abs(p_draw - t_draw),
                  abs(p_away - target["p_away"]))
    return {
        "lambda_home": lambda_home,
        "lambda_away": lambda_away,
        "lambda_3": 0.0,
        "rho": 0.0,
        "target_p_home": t_home,
        "target_p_draw": t_draw,
        "target_p_away": target["p_away"],
        "model_p_home": p_home,
        "model_p_draw": p_draw,
        "model_p_away": p_away,
        "max_abs_error": max_err,
        "converged": max_err < 0.01,
        "iterations": iterations,
        "method": (
            "deterministic coordinate descent on log-lambdas, "
            "independent Poisson (lambda_3=0, rho=0); 1X2 alone cannot "
            "identify lambda_3/rho"
        ),
    }


# ---------------------------------------------------------------- calibration

def shrink_probability(model_p, market_p, model_weight):
    """Blend a model probability toward the MARKET (never a coin flip).

    Inputs: model_p / market_p (floats in [0, 1]); model_weight (float
    in [0, 1] — the weight ON THE MODEL).
    Output: float = model_weight * model_p + (1 - model_weight) *
    market_p. model_weight = 0 returns the market exactly;
    model_weight = 1 returns the model exactly. 0.5 appears in the
    output only if the market or the model itself is 0.5 — the blend
    never pulls toward 0.5 on its own. This is ORACLE's load-bearing
    lesson (proposal item 8): shrinkage target is the market price,
    because the market is the best available prior, not a coin flip.
    Limit: a single probability only; use shrink_1x2 for a 1X2 triple
    (it blends each leg the same way; the triple still sums to 1
    because both inputs sum to 1).
    """
    model_p = _check_prob(model_p, "model_p")
    market_p = _check_prob(market_p, "market_p")
    if not isinstance(model_weight, (int, float)) or isinstance(model_weight, bool):
        raise ValueError("model_weight must be a number, got %r" % (model_weight,))
    if not 0.0 <= model_weight <= 1.0:
        raise ValueError("model_weight must be in [0, 1], got %r" % (model_weight,))
    return model_weight * model_p + (1.0 - model_weight) * market_p


def shrink_1x2(model_probs, market_probs, model_weight):
    """Shrink a 1X2 triple toward the market triple.

    Inputs: model_probs / market_probs (dicts or 3-tuples with
    home/draw/away in [0, 1], each summing to ~1); model_weight
    (float in [0, 1]).
    Output: dict {p_home, p_draw, p_away} blended leg by leg. The
    output sums to 1 (up to float error) because both inputs do.
    """
    def _as_triple(probs, name):
        if isinstance(probs, dict):
            try:
                vals = (probs["p_home"], probs["p_draw"], probs["p_away"])
            except KeyError:
                vals = (probs["home"], probs["draw"], probs["away"])
        else:
            vals = tuple(probs)
        if len(vals) != 3:
            raise ValueError("%s must have 3 legs, got %r" % (name, probs))
        return [_check_prob(v, "%s leg" % name) for v in vals]

    model = _as_triple(model_probs, "model_probs")
    market = _as_triple(market_probs, "market_probs")
    blended = [shrink_probability(m, k, model_weight)
               for m, k in zip(model, market)]
    return {"p_home": blended[0], "p_draw": blended[1], "p_away": blended[2]}


def hfpts_reliability(n, rel_k=HFPTS_REL_K):
    """Reliability of one stats source: r = n / (n + rel_k).

    Inputs: n (int >= 0 — matches behind the source); rel_k (float > 0,
    default 8.0 — ORACLE CFG['rel_k']).
    Output: float in [0, 1). A source built on 0 matches has reliability
    0; on 8 matches, 0.5; on 24 matches, 0.75. A source's weight is
    w * r; W is the sum of the weights (see hfpts_blend).
    """
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        raise ValueError("n must be an int >= 0, got %r" % (n,))
    if not isinstance(rel_k, (int, float)) or isinstance(rel_k, bool):
        raise ValueError("rel_k must be a number, got %r" % (rel_k,))
    if not math.isfinite(rel_k) or rel_k <= 0:
        raise ValueError("rel_k must be > 0, got %r" % (rel_k,))
    return n / (n + float(rel_k))


def hfpts_edge_ceiling(p_stats, p_mkt, ceiling=HFPTS_EDGE_CEIL):
    """ORACLE owner directive 2026-11-02: clip p_stats to p_mkt + ceiling.

    Inputs: p_stats / p_mkt (floats in [0, 1]); ceiling (float >= 0,
    default 0.08).
    Output: min(p_stats, p_mkt + ceiling). The ceiling is applied to
    p_stats BEFORE the blend (ingestion_features.md step 5 before step
    6) — a stats-over-market gap above 8 points is clipped, not trusted.
    The raw p_stats is kept by the caller where the pattern qualifier
    needs it; this function returns the clipped value only.
    """
    p_stats = _check_prob(p_stats, "p_stats")
    p_mkt = _check_prob(p_mkt, "p_mkt")
    if not isinstance(ceiling, (int, float)) or isinstance(ceiling, bool):
        raise ValueError("ceiling must be a number, got %r" % (ceiling,))
    if not math.isfinite(ceiling) or ceiling < 0:
        raise ValueError("ceiling must be >= 0, got %r" % (ceiling,))
    return min(p_stats, p_mkt + ceiling)


def hfpts_blend(p_mkt, p_stats, w_stats, a_market=A_MARKET):
    """The HFPTS blend — the SECOND candidate model for the day-30 fit
    (plan correction P3): p_comb = (A*p_mkt + W*p_stats) / (A + W).

    Inputs: p_mkt (float in [0, 1] — the de-vigged market probability for
    the outcome); p_stats (float in [0, 1] — the reliability-weighted mean
    of the fixture's stats sources for that outcome, edge-ceilinged first
    — see hfpts_edge_ceiling); w_stats (float >= 0 — W, the summed
    reliability-weighted source weight, W = sum(w * n/(n+8)));
    a_market (float > 0, default 3.0 — ORACLE CFG['A_market']).
    Output: float in [0, 1]. W = 0 returns the market exactly; as W grows
    the blend tends to p_stats. This is a CANDIDATE, not the live path:
    the day-30 fit chooses between this blend and the directive grid on
    held-out data under the A4 gate (see compare_candidates). The blend
    never selects an Under-direction market — it is a probability for the
    outcome it is given, and rule 17 still bars Under-direction
    selections downstream.
    """
    p_mkt = _check_prob(p_mkt, "p_mkt")
    p_stats = _check_prob(p_stats, "p_stats")
    if not isinstance(w_stats, (int, float)) or isinstance(w_stats, bool):
        raise ValueError("w_stats must be a number, got %r" % (w_stats,))
    if not math.isfinite(w_stats) or w_stats < 0:
        raise ValueError("w_stats must be >= 0, got %r" % (w_stats,))
    if not isinstance(a_market, (int, float)) or isinstance(a_market, bool):
        raise ValueError("a_market must be a number, got %r" % (a_market,))
    if not math.isfinite(a_market) or a_market <= 0:
        raise ValueError("a_market must be > 0, got %r" % (a_market,))
    return (a_market * p_mkt + w_stats * p_stats) / (a_market + w_stats)


def fit_rho(league_matches):
    """Fit Dixon-Coles rho for one league — SCAFFOLD.

    Input schema (documented; a list of dicts, one per MATCHED match):
        {"home_goals": int, "away_goals": int,
         "lambda_home": float > 0, "lambda_away": float > 0}
    The lambdas are the model's marginal expected goals for THAT match
    (from expected_goals_from_rates / fit_lambdas_from_1x2 / the xG
    estimator — the same estimator used for the fixture). Home/away
    goals are the ACTUAL final scores. Matches without lambdas cannot
    be used: rho is a correction to a lambda pair, not a standalone
    rate.
    Output: dict {rho, log_likelihood, log_likelihood_rho0,
    improvement, n_matches, n_low_scorelines, min_matches, status,
    method, note}. Method: grid search rho in [-0.50, 0.50] step 0.01,
    maximising sum log P_DC(h, a | lam_h, lam_a, rho) over all matches.
    Status is "fitted" (>= 30 matches) or "insufficient-data" (< 30
    matches — returns rho 0.0, log_likelihood None). The 0-0 / 1-0 /
    0-1 / 1-1 matches are counted as n_low_scorelines because rho
    only moves those four cells.
    Limits: scaffold only. The production rho is fitted on GOAT AI's
    own scored ledger after 30 scored days (per-league, from outcome
    rows for every candidate), NOT on football-data history. A rho
    fitted on < 30 matches, or on a league whose lambda estimator
    differs from the live one, must not be used. Raises ValueError on
    a malformed match dict (missing key, negative goals, bad lambda).
    """
    matches = list(league_matches)
    n = len(matches)
    if n < _MIN_FIT_RHO_MATCHES:
        return {
            "rho": 0.0,
            "log_likelihood": None,
            "log_likelihood_rho0": None,
            "improvement": None,
            "n_matches": n,
            "n_low_scorelines": 0,
            "min_matches": _MIN_FIT_RHO_MATCHES,
            "status": "insufficient-data",
            "method": "grid search rho in [-0.50, 0.50] step 0.01, "
                      "max log-likelihood over Dixon-Coles pmf",
            "note": (
                "scaffold — needs >= %d matches with model lambdas; "
                "production rho is fitted per league on GOAT AI's own "
                "scored ledger after 30 scored days" % _MIN_FIT_RHO_MATCHES
            ),
        }
    parsed = []
    n_low = 0
    for i, m in enumerate(matches):
        if not isinstance(m, dict):
            raise ValueError("match %d must be a dict, got %r" % (i, m))
        for key in ("home_goals", "away_goals", "lambda_home", "lambda_away"):
            if key not in m:
                raise ValueError("match %d missing required key %r" % (i, key))
        h, a = m["home_goals"], m["away_goals"]
        if not isinstance(h, int) or isinstance(h, bool) or h < 0:
            raise ValueError("match %d: home_goals must be an int >= 0" % i)
        if not isinstance(a, int) or isinstance(a, bool) or a < 0:
            raise ValueError("match %d: away_goals must be an int >= 0" % i)
        lh = _check_lambda(m["lambda_home"], "match %d lambda_home" % i)
        la = _check_lambda(m["lambda_away"], "match %d lambda_away" % i)
        parsed.append((h, a, lh, la))
        if (h, a) in ((0, 0), (1, 0), (0, 1), (1, 1)):
            n_low += 1

    def _loglik(rho):
        total = 0.0
        for (h, a, lh, la) in parsed:
            try:
                p = dixon_coles_pmf(h, a, lh, la, rho)
            except ValueError:
                return None  # tau <= 0 for this rho/lambda pair
            total += math.log(max(p, 1e-300))
        return total

    best_rho, best_ll = 0.0, _loglik(0.0)
    for step in range(-50, 51):
        rho = round(step * 0.01, 2)
        ll = _loglik(rho)
        if ll is not None and ll > best_ll + 1e-12:
            best_rho, best_ll = rho, ll
    return {
        "rho": best_rho,
        "log_likelihood": best_ll,
        "log_likelihood_rho0": _loglik(0.0),
        "improvement": best_ll - _loglik(0.0),
        "n_matches": n,
        "n_low_scorelines": n_low,
        "min_matches": _MIN_FIT_RHO_MATCHES,
        "status": "fitted",
        "method": "grid search rho in [-0.50, 0.50] step 0.01, "
                  "max log-likelihood over Dixon-Coles pmf",
        "note": (
            "scaffold — provisional until fitted per league on "
            "GOAT AI's own scored ledger after 30 scored days"
        ),
    }


def fit_rho_by_league(matches_by_league):
    """Per-league rho: {league: fit_rho(matches)} for each league.

    Input: matches_by_league — dict league (str) -> list of match dicts
    in the fit_rho schema (home_goals, away_goals, lambda_home,
    lambda_away per match).
    Output: dict league -> fit_rho result dict. Leagues with < 30 matches
    return the "insufficient-data" scaffold result (rho 0.0) — never a
    fitted value from thin data. Raises ValueError if the input is not a
    dict or a league key is not a str.
    """
    if not isinstance(matches_by_league, dict):
        raise ValueError("matches_by_league must be a dict, got %r"
                         % (matches_by_league,))
    out = {}
    for league in sorted(matches_by_league):
        if not isinstance(league, str):
            raise ValueError("league keys must be str, got %r" % (league,))
        out[league] = fit_rho(matches_by_league[league])
    return out


def raw_calibration_factor(model_probs, outcomes):
    """Brier-optimal raw calibration factor f* = sum(mp*o)/sum(mp^2)
    (ORACLE compute_calibration.py). model_probs are the model's
    probabilities in [0, 1]; outcomes are 0/1. Returns None when the
    denominator is 0 (no signal to calibrate on)."""
    if len(model_probs) != len(outcomes):
        raise ValueError("model_probs and outcomes must have the same length")
    num = 0.0
    den = 0.0
    for p, o in zip(model_probs, outcomes):
        p = _check_prob(p, "model_prob")
        if o not in (0, 1, True, False):
            raise ValueError("outcome must be 0/1, got %r" % (o,))
        num += p * int(o)
        den += p * p
    if den == 0.0:
        return None
    return num / den


def shrunk_calibration_factor(f_star, n, n0=50.0):
    """Shrunk calibration factor (ORACLE compute_calibration.py):
    factor = 1.0 + (f* - 1.0) * n / (n + N0), N0 = 50.0. The shrink
    keeps a small sample from moving the factor far from 1.0."""
    if f_star is None:
        return None
    if n < 0 or n0 <= 0:
        raise ValueError("n must be >= 0 and n0 > 0")
    return 1.0 + (f_star - 1.0) * n / (n + n0)


def calibration_factor_accepted(factor, brier_before, brier_after):
    """The calibration acceptance gate (ORACLE compute_calibration.py,
    verified against HEAD 184ce80d): accepted = 0.7 <= factor <= 1.0
    AND brier_after < brier_before (Brier must improve). The Brier
    condition is the stricter half the proposal omitted (correction
    C13, 1 Dec 2026): a factor inside [0.7, 1.0] that does NOT improve
    Brier is REJECTED. brier_before / brier_after are the Brier scores
    of the scored rows before / after applying the factor. Returns
    (accepted, reason)."""
    if factor is None:
        return False, "no factor (no signal to calibrate on)"
    if not (0.7 <= factor <= 1.0):
        return False, "factor %.4f outside [0.7, 1.0]" % factor
    if brier_after >= brier_before:
        return False, ("Brier did not improve (before %.4f, after %.4f)"
                       % (brier_before, brier_after))
    return True, "factor %.4f in [0.7, 1.0] and Brier improved (%.4f -> %.4f)" % (
        factor, brier_before, brier_after)


def calibration_by_band(rows, band_on="model_prob"):
    """Reliability cells: calibration by probability band.

    Inputs: rows (list of dicts, each {"model_prob" or "prob": float
    in [0, 1], "outcome": 0/1}); band_on ("model_prob" — band the
    model's own probability — or "market_prob", banding the
    margin-removed market implied probability; the plan SS15 map bands
    are implied-probability bands, so pass market_prob rows to compare
    against the interim map directly).
    Output: list of dicts, one per PLAN_BANDS entry, each {band,
    band_low, band_high, n, mean_prob, actual_rate, gap_pts,
    brier, discount_pts}. mean_prob / actual_rate / gap_pts / brier
    are None for empty bands (n = 0); gap_pts = (mean_prob -
    actual_rate) * 100 (positive = overestimated); discount_pts is
    the plan SS15 interim discount for the band (None for 80%+,
    which has no interim discount yet).
    Limit: cells are descriptive, not a fitted map. The fitted
    calibration map replaces the interim one only after 30 scored
    days AND the entry-4 gate passes.
    """
    if band_on not in ("model_prob", "market_prob"):
        raise ValueError("band_on must be 'model_prob' or 'market_prob', "
                         "got %r" % (band_on,))
    parsed = []
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError("row %d must be a dict, got %r" % (i, row))
        if band_on == "model_prob":
            key = "model_prob" if "model_prob" in row else "prob"
        else:
            key = "market_prob"
        if key not in row:
            raise ValueError("row %d missing required key %r" % (i, key))
        if "outcome" not in row:
            raise ValueError("row %d missing required key 'outcome'" % i)
        p = _check_prob(row[key], "row %d %s" % (i, key))
        o = row["outcome"]
        if o not in (0, 1, True, False):
            raise ValueError("row %d: outcome must be 0/1, got %r" % (i, o))
        parsed.append((p, int(o)))
    cells = []
    for (low, high, label, discount) in PLAN_BANDS:
        members = [(p, o) for (p, o) in parsed if low <= p < high]
        n = len(members)
        if n == 0:
            cells.append({
                "band": label, "band_low": low, "band_high": high, "n": 0,
                "mean_prob": None, "actual_rate": None, "gap_pts": None,
                "brier": None, "discount_pts": discount,
            })
            continue
        mean_p = sum(p for p, _ in members) / n
        actual = sum(o for _, o in members) / n
        brier = sum((p - o) ** 2 for p, o in members) / n
        cells.append({
            "band": label, "band_low": low, "band_high": high, "n": n,
            "mean_prob": mean_p, "actual_rate": actual,
            "gap_pts": (mean_p - actual) * 100.0,
            "brier": brier, "discount_pts": discount,
        })
    return cells


def calibration_by_league(rows, band_on="model_prob"):
    """Per-league reliability cells: group rows by row["league"] and run
    calibration_by_band per league.

    Inputs: rows (list of dicts — the calibration_by_band row schema plus
    a "league" key, str); band_on (as calibration_by_band).
    Output: dict {league: cells} where cells is the calibration_by_band
    list for that league's rows. Leagues are returned sorted. Raises
    ValueError if a row lacks a "league" key — fail-closed: a row with no
    league cannot be attributed to any cell, and silently pooling it
    would hide a per-league miscalibration.
    """
    by_league = {}
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError("row %d must be a dict, got %r" % (i, row))
        if "league" not in row:
            raise ValueError("row %d missing required key 'league'" % i)
        league = row["league"]
        if not isinstance(league, str):
            raise ValueError("row %d: league must be a str, got %r"
                             % (i, league))
        by_league.setdefault(league, []).append(row)
    return {league: calibration_by_band(by_league[league], band_on)
            for league in sorted(by_league)}


# ------------------------------------------------- football-data league
# parameterisation (uses 1, 3, 4 — 21 divisions, NOT 22)
#
# All functions in this section take plain dicts copied from
# derived.json — this module does no file I/O. Schemas (exact, from
# ~/workspace/daily-runs/2026-12-01/football_data/derived.json,
# season 2627, run 2026-12-01):
#   League entry  derived["leagues"][CODE]: matches (int),
#     home_win_pct / draw_pct / away_win_pct (floats, sum to 1),
#     over_2_5_pct / over_1_5_pct / under_2_5_pct / btts_pct /
#     both_halves_under_1_5_pct / both_halves_under_1_5_no_pct,
#     avg_goals_per_match / avg_corners_per_match /
#     avg_cards_per_match / avg_shots_per_match /
#     avg_shots_on_target_per_match / avg_fouls_per_match (floats),
#     avg_home_xg / avg_away_xg (float or None — None in SC1/SC2/SC3),
#     xg_populated / referee_populated (ints).
#   Team entry  derived["teams"][CODE][NAME]: matches_home /
#     matches_away / matches (ints), goals_for_home /
#     goals_against_home / goals_for_away / goals_against_away
#     (floats), xg_for_home / xg_against_home / xg_for_away /
#     xg_against_away (float or None), corners_for_home /
#     corners_against_home / corners_for_away / corners_against_away,
#     shots_for_home / shots_for_away, shots_on_target_for_home /
#     shots_on_target_for_away, fouls_for_home / fouls_for_away,
#     cards_for_home / cards_for_away (floats).

_LEAGUE_ANCHOR_REQUIRED = (
    "home_win_pct", "draw_pct", "away_win_pct", "avg_goals_per_match",
    "matches",
)
_LEAGUE_MEANS_REQUIRED = (
    "avg_goals_per_match", "avg_corners_per_match", "avg_cards_per_match",
    "avg_shots_per_match", "avg_shots_on_target_per_match",
    "avg_fouls_per_match",
)
_TEAM_RECORD_REQUIRED = (
    "goals_for_home", "goals_against_home", "goals_for_away",
    "goals_against_away",
)
_TEAM_XG_KEYS = (
    "xg_for_home", "xg_against_home", "xg_for_away", "xg_against_away",
)


def _required_number(mapping, key, where):
    if not isinstance(mapping, dict) or key not in mapping:
        raise ValueError("%s missing required key %r" % (where, key))
    value = mapping[key]
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("%s key %r must be a number, got %r" % (where, key, value))
    if not math.isfinite(value):
        raise ValueError("%s key %r must be finite, got %r" % (where, key, value))
    return float(value)


def _optional_positive_number(mapping, key):
    """A derived.json xG value: float > 0, or None/absent (missing xG).

    Returns the float, or None when the value is None, absent, or
    <= 0 (a non-positive xG rate carries no information and is treated
    as missing, never as a zero lambda)."""
    if not isinstance(mapping, dict):
        return None
    value = mapping.get(key)
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return float(value)


def league_anchor(league_stats):
    """Long-run calibration anchor from a derived.json league entry.

    Input: league_stats — one derived.json league entry (see the schema
    comment above this section). Required keys: home_win_pct, draw_pct,
    away_win_pct, avg_goals_per_match, matches. Optional keys carried
    through when present: avg_home_xg, avg_away_xg, over_2_5_pct,
    over_1_5_pct, btts_pct, xg_populated.
    Output: dict {p_home_base, p_draw_base, p_away_base,
    avg_goals_per_match, avg_home_xg, avg_away_xg, over_2_5_pct,
    over_1_5_pct, btts_pct, matches, xg_populated, anchor_note}.
    The three base rates are the league's season-long outcome shares —
    the anchor every model probability is compared against
    (see gap_vs_anchor). No base rate is hardcoded: a different league
    entry returns different base rates, and the function raises if the
    three pcts do not sum to ~1 (within 0.02) or any required key is
    missing.
    Why this exists (Use 1): confidence numbers currently anchor to
    nothing long-run except the 30-day tracker; the base rates are the
    anchor. A model that says "home win 70%" in a league where home
    teams win 41.7% of the time is claiming a 28-point deviation from
    base rate — that claim must be earned by the fixture's data, and
    the gap is visible instead of invisible.
    """
    for key in _LEAGUE_ANCHOR_REQUIRED:
        _required_number(league_stats, key, "league_stats")
    p_home = float(league_stats["home_win_pct"])
    p_draw = float(league_stats["draw_pct"])
    p_away = float(league_stats["away_win_pct"])
    for name, p in (("home_win_pct", p_home), ("draw_pct", p_draw),
                    ("away_win_pct", p_away)):
        if not 0.0 <= p <= 1.0:
            raise ValueError("league_stats %s must be in [0, 1], got %r"
                             % (name, p))
    if abs(p_home + p_draw + p_away - 1.0) > 0.02:
        raise ValueError(
            "league base rates must sum to ~1, got %.4f (home %.4f, draw "
            "%.4f, away %.4f)" % (p_home + p_draw + p_away, p_home, p_draw, p_away))
    return {
        "p_home_base": p_home,
        "p_draw_base": p_draw,
        "p_away_base": p_away,
        "avg_goals_per_match": float(league_stats["avg_goals_per_match"]),
        "avg_home_xg": _optional_positive_number(league_stats, "avg_home_xg"),
        "avg_away_xg": _optional_positive_number(league_stats, "avg_away_xg"),
        "over_2_5_pct": league_stats.get("over_2_5_pct"),
        "over_1_5_pct": league_stats.get("over_1_5_pct"),
        "btts_pct": league_stats.get("btts_pct"),
        "matches": int(league_stats["matches"]),
        "xg_populated": league_stats.get("xg_populated"),
        "anchor_note": (
            "Long-run calibration anchor (football-data.co.uk "
            "derived.json league base rates, 21 divisions). Confidence "
            "numbers anchor to these base rates; the 30-day tracker is "
            "the short-run anchor only."
        ),
    }


def league_means_from_derived(league_stats):
    """True season-long league means from a derived.json league entry.

    Input: league_stats — one derived.json league entry (schema above).
    Required keys: avg_goals_per_match, avg_corners_per_match,
    avg_cards_per_match, avg_shots_per_match,
    avg_shots_on_target_per_match, avg_fouls_per_match (all > 0).
    Optional: avg_home_xg, avg_away_xg (float or None), matches.
    Output: dict with exactly those means (same key names), plus
    matches when present. Raises ValueError on a missing or
    non-positive required mean.
    Why this exists (Use 3): shrinkage targets must be the TRUE
    season-long league means, not thin-sample estimates. A team's
    corners rate from 6 home matches is shrunk toward
    avg_corners_per_match (per-team share where the caller splits it),
    a team's goals rate toward avg_goals_per_match / the xG means —
    the target is measured over the league's whole season to date,
    never invented and never a guess.
    Limit: derived.json league entries carry per-match totals (e.g.
    avg_corners_per_match counts BOTH teams). A per-team rate's target
    is half that total; the caller does the split explicitly — this
    function returns the totals as recorded, it does not silently halve.
    """
    means = {}
    for key in _LEAGUE_MEANS_REQUIRED:
        value = _required_number(league_stats, key, "league_stats")
        if value <= 0:
            raise ValueError("league_stats %r must be > 0, got %r" % (key, value))
        means[key] = value
    means["avg_home_xg"] = _optional_positive_number(league_stats, "avg_home_xg")
    means["avg_away_xg"] = _optional_positive_number(league_stats, "avg_away_xg")
    if isinstance(league_stats, dict) and "matches" in league_stats:
        means["matches"] = int(league_stats["matches"])
    return means


def shrink_rate_to_league_mean(observed_rate, league_mean, n, prior_n=10):
    """Shrink a thin-sample rate toward the true league mean.

    Inputs: observed_rate (float >= 0 — the team's measured rate),
    league_mean (float > 0 — from league_means_from_derived),
    n (int >= 0 — matches the observed rate is based on),
    prior_n (float > 0, default 10 — the backtest's 10-match prior:
    weight n/(n+10)).
    Output: float = (n * observed_rate + prior_n * league_mean) /
    (n + prior_n). n = 0 returns the league mean exactly; large n
    returns ~the observed rate. This is the backtest's shrinkage
    (the single biggest calibration win in Phase 2: removing it
    degraded Brier on every market). The target is the measured
    season-long league mean, never a made-up prior.
    """
    if not isinstance(observed_rate, (int, float)) or isinstance(observed_rate, bool):
        raise ValueError("observed_rate must be a number, got %r" % (observed_rate,))
    if not math.isfinite(observed_rate) or observed_rate < 0:
        raise ValueError("observed_rate must be >= 0, got %r" % (observed_rate,))
    league_mean = _check_lambda(league_mean, "league_mean")
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        raise ValueError("n must be an int >= 0, got %r" % (n,))
    if not isinstance(prior_n, (int, float)) or isinstance(prior_n, bool):
        raise ValueError("prior_n must be a number, got %r" % (prior_n,))
    if not math.isfinite(prior_n) or prior_n <= 0:
        raise ValueError("prior_n must be > 0, got %r" % (prior_n,))
    return (n * float(observed_rate) + prior_n * league_mean) / (n + prior_n)


def shrink_to_league_base(estimate, base_rate, n, prior_n=10):
    """Shrink a thin-sample probability toward the league base rate.

    Inputs: estimate / base_rate (floats in [0, 1] — the model's
    probability and the league base rate from league_anchor),
    n (int >= 0 — scored rows behind the estimate), prior_n (float
    > 0, default 10). Output: float, same formula as
    shrink_rate_to_league_mean. This is the probability twin of the
    rate function: a fixture-level estimate built on few matches is
    pulled toward the league's long-run base rate, with the pull
    fading as n grows. It is NOT shrink-toward-market
    (shrink_probability) — the base rate is the long-run anchor, the
    market is the short-run prior; the two shrinks answer different
    questions and must not be conflated.
    """
    estimate = _check_prob(estimate, "estimate")
    base_rate = _check_prob(base_rate, "base_rate")
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        raise ValueError("n must be an int >= 0, got %r" % (n,))
    if not isinstance(prior_n, (int, float)) or isinstance(prior_n, bool):
        raise ValueError("prior_n must be a number, got %r" % (prior_n,))
    if not math.isfinite(prior_n) or prior_n <= 0:
        raise ValueError("prior_n must be > 0, got %r" % (prior_n,))
    return (n * estimate + prior_n * base_rate) / (n + prior_n)


def gap_vs_anchor(model_probs, anchor):
    """Gap between model 1X2 probabilities and the league base rates.

    Inputs: model_probs (dict {p_home, p_draw, p_away} or a 3-tuple);
    anchor (dict from league_anchor).
    Output: dict {gap_home_pts, gap_draw_pts, gap_away_pts,
    max_abs_gap_pts, note}. Gaps are (model - base) * 100 in points;
    positive = the model claims more than base rate. A large gap is
    not an error — it is the claim the fixture's data must support —
    but an unexamined large gap is how the winner's curse enters: the
    backtest's selected picks were overestimated by 8-34pts, worst
    where the claimed edge was largest.
    """
    if isinstance(model_probs, dict):
        try:
            vals = (model_probs["p_home"], model_probs["p_draw"], model_probs["p_away"])
        except KeyError:
            vals = (model_probs["home"], model_probs["draw"], model_probs["away"])
    else:
        vals = tuple(model_probs)
    if len(vals) != 3:
        raise ValueError("model_probs must have 3 legs, got %r" % (model_probs,))
    model = [_check_prob(v, "model_probs leg") for v in vals]
    if not isinstance(anchor, dict):
        raise ValueError("anchor must be a dict from league_anchor, got %r"
                         % (anchor,))
    for key in ("p_home_base", "p_draw_base", "p_away_base"):
        if key not in anchor:
            raise ValueError("anchor missing required key %r" % key)
    gaps = [(m - anchor[k]) * 100.0 for m, k in zip(
        model, ("p_home_base", "p_draw_base", "p_away_base"))]
    return {
        "gap_home_pts": gaps[0],
        "gap_draw_pts": gaps[1],
        "gap_away_pts": gaps[2],
        "max_abs_gap_pts": max(abs(g) for g in gaps),
        "note": (
            "Model 1X2 minus league base rate (points). Positive = "
            "model claims above base rate; the fixture's data must earn "
            "a large gap."
        ),
    }


def lambdas_from_xg(home_xg_for, away_xg_against, away_xg_for, home_xg_against,
                    avg_home_xg, avg_away_xg):
    """Expected goals from football-data HxG/AxG (Use 4 — xG first).

    Inputs: home_xg_for (home team's xG for at home), away_xg_against
    (away team's xG conceded away), away_xg_for, home_xg_against,
    avg_home_xg / avg_away_xg (league mean xG for home / away teams).
    All floats > 0. Output: (lambda_home, lambda_away) via
    expected_goals_from_rates — same corrected Dixon-Coles form, with
    xG rates and xG league means as the inputs. This is the xG-first
    half of rule 20: where HxG/AxG exist, lambdas are built from them,
    not from goals. In the 1 Dec 2026 derived.json (season 2627) 18 of
    the 21 leagues carry xG and SC1/SC2/SC3 carry none (xg_populated
    0); xG coverage on the 1 Dec board was only 26.7% without
    football-data. Where any input is missing, do NOT call this —
    use lambdas_from_team_records, which falls back to goals.
    """
    return expected_goals_from_rates(
        home_xg_for, away_xg_against, away_xg_for, home_xg_against,
        avg_home_xg, avg_away_xg)


def lambdas_from_team_records(home_team, away_team, league,
                              avg_home_goals=None, avg_away_goals=None,
                              xg_kind=None, proxy_xg_mode=None):
    """Lambdas from derived.json team + league records, xG first.

    Inputs: home_team / away_team — derived.json team entries (schema
    above); league — a derived.json league entry; avg_home_goals /
    avg_away_goals (optional floats > 0 — the league's mean goals
    scored by home / away teams, from the match history).
    Output: dict {lambda_home, lambda_away, source, xg_available,
    fallback_reason, home_matches, away_matches}.
    Method (rule 20, xG first):
      - xG path (source "xg"): used when all four xG rates are present
        and > 0 (home xg_for_home, away xg_against_away, away
        xg_for_away, home xg_against_home) AND the league's
        avg_home_xg / avg_away_xg are present and > 0. Lambdas via
        lambdas_from_xg.
      - Goals path (source "goals"): otherwise — league-relative
        attack/defence on goals (goals_for_home, goals_against_away,
        goals_for_away, goals_against_home) via
        expected_goals_from_rates, with avg_home_goals /
        avg_away_goals as the divisors. NEVER raw per-game averages
        alone.
    Fallback rule: if xG is absent AND avg_home_goals / avg_away_goals
    were not supplied, raises ValueError — derived.json league entries
    carry no split goals means (only avg_goals_per_match and the xG
    means), so the caller must supply the split means from the match
    history instead of letting the function invent them. A missing xG
    value (None) or a non-positive one is treated as absent.

    Provenance weighting (D-26, E9 — ``xg_provenance``): the xG rates
    are weighted by their source before they touch the lambdas.
    ``xg_kind`` ("real" / "proxy" / "mirrored" / "none") defaults to
    "real" — the feed is football-data's published HxG/AxG, a measured
    model source — and may also be read from the team records'
    ``xg_kind`` fields (the weaker side wins). ``proxy_xg_mode``
    ("reduce" / "drop" / "full", default "reduce" from GOAT_PROXY_XG)
    sets what happens to weak xG. At weight 1.0 the lambdas are pure
    xG (today's behaviour); at 0 < weight < 1 each lambda is blended
    (1 - w) * goals + w * xG, which needs the split goals means (a
    ValueError names the missing input instead of inventing it); at
    weight 0.0 the xG is dropped and the goals path runs, with the
    drop recorded in ``xg_note``. The result always carries
    ``xg_weight``, ``xg_kind`` and ``xg_note`` (None when pure xG).
    """
    for name, team in (("home_team", home_team), ("away_team", away_team)):
        if not isinstance(team, dict):
            raise ValueError("%s must be a dict, got %r" % (name, team))
        for key in _TEAM_RECORD_REQUIRED:
            _required_number(team, key, name)
    hxg_for = _optional_positive_number(home_team, "xg_for_home")
    axg_against = _optional_positive_number(away_team, "xg_against_away")
    axg_for = _optional_positive_number(away_team, "xg_for_away")
    hxg_against = _optional_positive_number(home_team, "xg_against_home")
    league_hxg = _optional_positive_number(league, "avg_home_xg")
    league_axg = _optional_positive_number(league, "avg_away_xg")
    xg_available = all(v is not None for v in (
        hxg_for, axg_against, axg_for, hxg_against, league_hxg, league_axg))
    home_matches = home_team.get("matches")
    away_matches = away_team.get("matches")

    # D-26: resolve the xG provenance kind for this record set.
    # An explicit xg_kind wins; else the weaker of the two team
    # records' recorded kinds; else "real" (the feed is football-data
    # published HxG/AxG). An unknown kind resolves to "none" and is
    # dropped, never trusted blind.
    if xg_kind is not None:
        kind = xg_provenance.classify_xg(kind=xg_kind,
                                         mode=proxy_xg_mode)["kind"]
    else:
        recorded = [t.get("xg_kind") for t in (home_team, away_team)]
        recorded = [k for k in recorded if k is not None]
        if recorded:
            pair = xg_provenance.classify_xg_pair(
                recorded[0],
                recorded[1] if len(recorded) > 1 else recorded[0],
                mode=proxy_xg_mode)
            kind = pair["kind"]
        else:
            kind = "real"
    mode = xg_provenance.proxy_xg_mode(proxy_xg_mode)
    weight = xg_provenance.weight_for_kind(kind, mode)

    def _goals_lambdas():
        return expected_goals_from_rates(
            float(home_team["goals_for_home"]),
            float(away_team["goals_against_away"]),
            float(away_team["goals_for_away"]),
            float(home_team["goals_against_home"]),
            _check_lambda(avg_home_goals, "avg_home_goals"),
            _check_lambda(avg_away_goals, "avg_away_goals"))

    if xg_available:
        lam_h, lam_a = lambdas_from_xg(
            hxg_for, axg_against, axg_for, hxg_against, league_hxg, league_axg)
        if weight >= 1.0:
            return {
                "lambda_home": lam_h, "lambda_away": lam_a,
                "source": "xg", "xg_available": True,
                "fallback_reason": None,
                "home_matches": home_matches, "away_matches": away_matches,
                "xg_weight": 1.0, "xg_kind": kind, "xg_note": None,
            }
        if weight > 0.0:
            if avg_home_goals is None or avg_away_goals is None:
                raise ValueError(
                    "xG present but down-weighted (kind %r, weight %.2f, "
                    "mode %r): the blend needs the goals side too — "
                    "supply avg_home_goals / avg_away_goals from the "
                    "match history, the goals fallback cannot be "
                    "computed without them" % (kind, weight, mode))
            g_h, g_a = _goals_lambdas()
            return {
                "lambda_home": xg_provenance.blend(g_h, lam_h, weight),
                "lambda_away": xg_provenance.blend(g_a, lam_a, weight),
                "source": "xg", "xg_available": True,
                "fallback_reason": None,
                "home_matches": home_matches, "away_matches": away_matches,
                "xg_weight": weight, "xg_kind": kind,
                "xg_note": ("xG down-weighted: kind %r at weight %.2f "
                            "(mode %r); lambdas blended "
                            "(1 - w) * goals + w * xG"
                            % (kind, weight, mode)),
            }
        # weight 0.0: the xG is dropped (bad kind, or drop mode).
        note = ("xG dropped: kind %r at weight 0.0 (mode %r) — goals "
                "only" % (kind, mode))
        if avg_home_goals is None or avg_away_goals is None:
            raise ValueError(
                "xG dropped for this fixture (%s) and no "
                "avg_home_goals / avg_away_goals supplied: derived.json "
                "league entries carry no split goals means, so supply "
                "the split means from the match history — the goals "
                "fallback cannot be computed without them" % note)
        lam_h, lam_a = _goals_lambdas()
        return {
            "lambda_home": lam_h, "lambda_away": lam_a,
            "source": "goals", "xg_available": True,
            "fallback_reason": note,
            "home_matches": home_matches, "away_matches": away_matches,
            "xg_weight": 0.0, "xg_kind": kind, "xg_note": note,
        }
    if avg_home_goals is None or avg_away_goals is None:
        raise ValueError(
            "xG absent for this fixture (a required HxG/AxG value is None "
            "or <= 0, or the league carries no xG means) and no "
            "avg_home_goals / avg_away_goals supplied: derived.json "
            "league entries carry no split goals means, so supply the "
            "split means from the match history — the goals fallback "
            "cannot be computed without them")
    lam_h, lam_a = _goals_lambdas()
    return {
        "lambda_home": lam_h, "lambda_away": lam_a,
        "source": "goals", "xg_available": False,
        "fallback_reason": (
            "xG absent for this league/team — league-relative goals "
            "fallback per rule 20 (never raw per-game averages alone)"
        ),
        "home_matches": home_matches, "away_matches": away_matches,
        # No xG values exist to weigh, so the kind is "none" here even
        # when a kind was asserted — there is nothing to down-weight.
        "xg_weight": 0.0, "xg_kind": "none", "xg_note": None,
    }


# ---------------------------------------------------------------- scoring

def brier_score(probs, outcomes):
    """Mean squared error between probabilities and 0/1 outcomes.

    Inputs: probs (sequence of floats in [0, 1]); outcomes (sequence
    of 0/1, same length). Output: float in [0, 1]; lower is better.
    Raises ValueError on length mismatch or an empty input.
    """
    probs = [_check_prob(p, "prob") for p in probs]
    outcomes = list(outcomes)
    if len(probs) == 0 or len(probs) != len(outcomes):
        raise ValueError("probs/outcomes must be non-empty and equal length")
    for o in outcomes:
        if o not in (0, 1, True, False):
            raise ValueError("outcomes must be 0/1, got %r" % (o,))
    return sum((p - int(o)) ** 2 for p, o in zip(probs, outcomes)) / len(probs)


def log_loss(probs, outcomes):
    """Mean binary log-loss (natural log) between probabilities and
    0/1 outcomes. Inputs / validation as brier_score. Probabilities
    are clipped to [1e-6, 1-1e-6] so a single certain-and-wrong
    prediction cannot make the score infinite. Lower is better.
    """
    probs = [_check_prob(p, "prob") for p in probs]
    outcomes = list(outcomes)
    if len(probs) == 0 or len(probs) != len(outcomes):
        raise ValueError("probs/outcomes must be non-empty and equal length")
    for o in outcomes:
        if o not in (0, 1, True, False):
            raise ValueError("outcomes must be 0/1, got %r" % (o,))
    total = 0.0
    for p, o in zip(probs, outcomes):
        p = min(max(p, 1e-6), 1.0 - 1e-6)
        total += -(math.log(p) if int(o) == 1 else math.log(1.0 - p))
    return total / len(probs)


def evaluate_vs_market(model_probs, market_probs, scored_rows, outcomes=None,
                       held_out=False):
    """NO-FLIP gate stub: does the fitted model beat the market?

    Inputs: model_probs / market_probs (sequences of floats in [0, 1],
    same length — the model's and the margin-removed market's
    probability for the SAME outcome on each scored row);
    scored_rows — EITHER an int (the scored-row count) OR a sequence
    of outcome rows: a list of 0/1 outcomes, or a list of dicts each
    with an "outcome" key; outcomes (optional, sequence of 0/1) —
    used when scored_rows is an int count.
    held_out (bool, keyword-only in spirit): True only when the
    evaluation is on HELD-OUT data the model was not fitted on.
    Output: dict {verdict, ship, n, min_n, effect_floor_brier,
    model_brier, market_brier, brier_improvement, model_log_loss,
    market_log_loss, held_out, reason, gate}.
    Verdicts:
      "insufficient-data" — n < MIN_N_GATE (300, entry-4 gate) OR no
        outcomes were supplied to score against. ship = False.
      "ship" — n >= 300 AND held_out is True AND model Brier beats
        market Brier by >= EFFECT_FLOOR_BRIER (0.002) AND model
        log-loss beats market log-loss. ship = True.
      "no-flip" — everything else (model does not beat the market,
        or the evaluation is not held-out). ship = False. NO-FLIP is
        a legitimate outcome: ORACLE's Phase 9 run ended in NO-FLIP
        (the fitted model lost to the market and did not ship; the
        exact numbers were not located in the files read, so none are
        cited).
    The 95% CI / bootstrap half of the entry-4 gate is NOT computed
    here — the entry-4 harness owns it, and a "ship" from this stub
    still needs that harness's PASS before anything flips. The fit
    itself is NOT run until 30 scored days exist; this function only
    judges a fit that already exists, on held-out scored rows.
    """
    model_probs = [_check_prob(p, "model_prob") for p in model_probs]
    market_probs = [_check_prob(p, "market_prob") for p in market_probs]
    if len(model_probs) != len(market_probs):
        raise ValueError("model_probs and market_probs must be equal length")
    if len(model_probs) == 0:
        raise ValueError("model_probs and market_probs must be non-empty")

    resolved_outcomes = None
    n_from_arg = None
    if isinstance(scored_rows, int) and not isinstance(scored_rows, bool):
        n_from_arg = scored_rows
        if outcomes is not None:
            resolved_outcomes = list(outcomes)
    elif isinstance(scored_rows, (list, tuple)):
        if len(scored_rows) == 0:
            resolved_outcomes = []
        elif isinstance(scored_rows[0], dict):
            resolved_outcomes = [int(r["outcome"]) for r in scored_rows]
        else:
            resolved_outcomes = [int(v) for v in scored_rows]
        if outcomes is not None:
            resolved_outcomes = list(outcomes)
    else:
        raise ValueError("scored_rows must be an int count or a sequence "
                         "of outcomes / outcome rows, got %r" % (scored_rows,))

    base = {
        "min_n": MIN_N_GATE,
        "effect_floor_brier": EFFECT_FLOOR_BRIER,
        "held_out": bool(held_out),
        "model_brier": None,
        "market_brier": None,
        "brier_improvement": None,
        "model_log_loss": None,
        "market_log_loss": None,
        "gate": (
            "entry-4 significance gate: minN 300, effect floor 0.002, "
            "95% CI, never auto-apply. CI/bootstrap half is owned by "
            "the entry-4 harness, not this stub."
        ),
    }
    if resolved_outcomes is None:
        return dict(base, n=n_from_arg, verdict="insufficient-data",
                    ship=False,
                    reason="no outcomes supplied — scored_rows was a bare "
                           "count with no outcomes argument, so nothing "
                           "can be scored")
    n = len(resolved_outcomes)
    if n_from_arg is not None and n_from_arg != n:
        n_note = ("scored_rows count (%d) disagrees with outcomes length "
                  "(%d); n = outcomes length" % (n_from_arg, n))
    else:
        n_note = None
    if n < MIN_N_GATE:
        out = dict(base, n=n, verdict="insufficient-data", ship=False,
                   reason="n=%d below entry-4 minN %d — no weight or model "
                          "move is judged on this little data" % (n, MIN_N_GATE))
        if n_note:
            out["reason"] += "; " + n_note
        return out
    if len(resolved_outcomes) != len(model_probs):
        raise ValueError("outcomes length (%d) must match model_probs "
                         "length (%d)" % (len(resolved_outcomes), len(model_probs)))
    model_brier = brier_score(model_probs, resolved_outcomes)
    market_brier = brier_score(market_probs, resolved_outcomes)
    model_ll = log_loss(model_probs, resolved_outcomes)
    market_ll = log_loss(market_probs, resolved_outcomes)
    improvement = market_brier - model_brier
    base.update({
        "n": n, "model_brier": model_brier, "market_brier": market_brier,
        "brier_improvement": improvement,
        "model_log_loss": model_ll, "market_log_loss": market_ll,
    })
    if n_note:
        base["note"] = n_note
    if not held_out:
        return dict(base, verdict="no-flip", ship=False,
                    reason="model beats market on the numbers but the "
                           "evaluation is NOT on held-out data — ship "
                           "requires held-out data")
    if improvement >= EFFECT_FLOOR_BRIER and model_ll < market_ll:
        return dict(base, verdict="ship", ship=True,
                    reason="model beats market on Brier by %.4f (>= %.4f "
                           "floor) and on log-loss (%.4f vs %.4f) on "
                           "held-out data, n=%d — still needs the entry-4 "
                           "harness CI PASS before anything flips"
                           % (improvement, EFFECT_FLOOR_BRIER, model_ll,
                              market_ll, n))
    return dict(base, verdict="no-flip", ship=False,
                reason="model does not beat the market: Brier improvement "
                       "%.4f (need >= %.4f), log-loss model %.4f vs market "
                       "%.4f — NO-FLIP is a legitimate outcome"
                       % (improvement, EFFECT_FLOOR_BRIER, model_ll, market_ll))

# ---------------------------------------------------------------- candidate choice

def compare_candidates(grid_probs, blend_probs, market_probs, outcomes,
                       held_out=False):
    """Held-out choice between the two day-30 candidate models (plan P3):
    the directive grid (the Dixon-Coles-type goals grid) and the HFPTS
    blend (hfpts_blend).

    Inputs: grid_probs / blend_probs / market_probs (sequences of floats
    in [0, 1], same length — the two candidates' and the margin-removed
    market's probability for the SAME outcome on each scored row);
    outcomes (sequence of 0/1, same length); held_out (bool) — True only
    when the evaluation is on HELD-OUT data neither candidate was fitted
    on.
    Output: dict {verdict, winner, n, min_n, effect_floor_brier,
    grid_brier, blend_brier, market_brier, grid_log_loss, blend_log_loss,
    market_log_loss, brier_gap_candidates, held_out, reason, gate}.
    Verdicts:
      "insufficient-data" — n < MIN_N_GATE (300, entry-4 gate).
      "grid" / "blend" — the winner beats the MARKET on Brier by >=
        EFFECT_FLOOR_BRIER (0.002) AND on log-loss, on held-out data,
        AND beats the other candidate on Brier by >= the same floor.
        winner is "grid" or "blend".
      "tie" — both candidates beat the market, but their Brier gap is
        below the floor: the difference is not established. winner is
        None and the incumbent (the directive grid) is kept.
      "no-flip" — neither candidate beats the market, or the evaluation
        is not held-out. NO-FLIP is a legitimate outcome.
    The 95% CI / bootstrap half of the entry-4 gate is NOT computed here
    — the entry-4 harness owns it, and a "grid"/"blend" verdict from this
    function still needs that harness's PASS plus Peter's approval before
    anything flips (never auto-apply). A "ship" from evaluate_vs_market
    and a winner here are both point-estimate verdicts; the harness is
    the significance verdict.
    """
    grid_probs = [_check_prob(p, "grid_prob") for p in grid_probs]
    blend_probs = [_check_prob(p, "blend_prob") for p in blend_probs]
    market_probs = [_check_prob(p, "market_prob") for p in market_probs]
    outcomes = list(outcomes)
    if not (len(grid_probs) == len(blend_probs) == len(market_probs)
            == len(outcomes)):
        raise ValueError("grid/blend/market probs and outcomes must be "
                         "equal length")
    if len(outcomes) == 0:
        raise ValueError("inputs must be non-empty")
    for o in outcomes:
        if o not in (0, 1, True, False):
            raise ValueError("outcomes must be 0/1, got %r" % (o,))
    outcomes = [int(o) for o in outcomes]
    n = len(outcomes)
    base = {
        "winner": None,
        "n": n,
        "min_n": MIN_N_GATE,
        "effect_floor_brier": EFFECT_FLOOR_BRIER,
        "held_out": bool(held_out),
        "grid_brier": None,
        "blend_brier": None,
        "market_brier": None,
        "grid_log_loss": None,
        "blend_log_loss": None,
        "market_log_loss": None,
        "brier_gap_candidates": None,
        "gate": (
            "entry-4 significance gate: minN 300, effect floor 0.002, "
            "95% CI, never auto-apply. CI/bootstrap half is owned by "
            "the entry-4 harness, not this function."
        ),
    }
    if n < MIN_N_GATE:
        return dict(base, verdict="insufficient-data",
                    reason="n=%d below entry-4 minN %d — no candidate "
                           "choice is judged on this little data"
                           % (n, MIN_N_GATE))
    grid_brier = brier_score(grid_probs, outcomes)
    blend_brier = brier_score(blend_probs, outcomes)
    market_brier = brier_score(market_probs, outcomes)
    grid_ll = log_loss(grid_probs, outcomes)
    blend_ll = log_loss(blend_probs, outcomes)
    market_ll = log_loss(market_probs, outcomes)
    base.update({
        "grid_brier": grid_brier,
        "blend_brier": blend_brier,
        "market_brier": market_brier,
        "grid_log_loss": grid_ll,
        "blend_log_loss": blend_ll,
        "market_log_loss": market_ll,
        "brier_gap_candidates": abs(grid_brier - blend_brier),
    })
    if not held_out:
        return dict(base, verdict="no-flip",
                    reason="a candidate wins on the numbers but the "
                           "evaluation is NOT on held-out data — the "
                           "choice requires held-out data")
    grid_beats_market = (
        market_brier - grid_brier >= EFFECT_FLOOR_BRIER
        and grid_ll < market_ll)
    blend_beats_market = (
        market_brier - blend_brier >= EFFECT_FLOOR_BRIER
        and blend_ll < market_ll)
    if grid_beats_market and blend_beats_market:
        gap = abs(grid_brier - blend_brier)
        if gap < EFFECT_FLOOR_BRIER:
            return dict(base, verdict="tie",
                        reason="both candidates beat the market, but "
                               "their Brier gap %.4f is below the %.4f "
                               "floor — the difference is not established; "
                               "the incumbent (directive grid) is kept"
                               % (gap, EFFECT_FLOOR_BRIER))
        winner = "grid" if grid_brier < blend_brier else "blend"
        return dict(base, verdict=winner, winner=winner,
                    reason="%s beats the market (Brier %.4f vs %.4f) and "
                           "beats the other candidate by %.4f (>= %.4f "
                           "floor) on held-out data, n=%d — still needs "
                           "the entry-4 harness CI PASS plus approval "
                           "before anything flips"
                           % (winner,
                              grid_brier if winner == "grid" else blend_brier,
                              market_brier, gap, EFFECT_FLOOR_BRIER, n))
    if grid_beats_market:
        return dict(base, verdict="grid", winner="grid",
                    reason="grid beats the market (Brier %.4f vs %.4f, "
                           "log-loss %.4f vs %.4f) and the blend does not, "
                           "on held-out data, n=%d — still needs the "
                           "entry-4 harness CI PASS plus approval"
                           % (grid_brier, market_brier, grid_ll, market_ll, n))
    if blend_beats_market:
        return dict(base, verdict="blend", winner="blend",
                    reason="blend beats the market (Brier %.4f vs %.4f, "
                           "log-loss %.4f vs %.4f) and the grid does not, "
                           "on held-out data, n=%d — still needs the "
                           "entry-4 harness CI PASS plus approval"
                           % (blend_brier, market_brier, blend_ll, market_ll, n))
    return dict(base, verdict="no-flip",
                reason="neither candidate beats the market: grid Brier "
                       "%.4f, blend Brier %.4f, market Brier %.4f — "
                       "NO-FLIP is a legitimate outcome"
                       % (grid_brier, blend_brier, market_brier))


def log_pool_weight(model_probs, market_probs, outcomes, step=0.01):
    """Log-opinion-pool weight of a model against the market (P1, approved
    1 Dec 2026 ~19:50 WAT; Pitcan 2026, arXiv:2608.11505).

    The pooled forecast is the geometric (logarithmic) opinion pool:
    for a binary outcome, p_pool(w) is proportional to
    p_model**w * p_market**(1-w), renormalised over the two outcomes.
    The weight w in [0, 1] is fitted by grid search to minimise mean
    log-loss on the supplied scored rows.
    Inputs: model_probs / market_probs (sequences of floats in [0, 1],
    same length — the candidate's and the margin-removed market's
    probability for the SAME binary outcome); outcomes (sequence of 0/1,
    same length); step (float > 0, default 0.01 — the grid step for w).
    Output: dict {weight, log_loss_pooled, log_loss_market,
    log_loss_model, improvement_vs_market, n, grid_step, method, note}.
    Reading the result: w = 0.000 means the model adds NOTHING to the
    market — the fitted pool is the market alone — however good the
    model's accuracy looks on its own. Pitcan (2026) found exactly 0.000
    for a tuned Dixon-Coles model against the Shin de-vigged close on
    7,220 Serie A matches (RPS 0.1972 vs market 0.1905). A candidate
    ships only if w > 0 with the A4 harness's paired-score CI excluding
    zero (the CI half is owned by the entry-4 harness, not this
    function). Ties in log-loss return the SMALLEST w achieving the
    minimum (the market is the default; the model must earn its weight).
    Limit: binary outcomes only — the fit evaluates per-candidate
    win/lose. For 1X2, evaluate each leg as a binary outcome, or use
    RPS through the A4 harness.
    """
    model_probs = [_check_prob(p, "model_prob") for p in model_probs]
    market_probs = [_check_prob(p, "market_prob") for p in market_probs]
    outcomes = list(outcomes)
    if not (len(model_probs) == len(market_probs) == len(outcomes)):
        raise ValueError("model/market probs and outcomes must be "
                         "equal length")
    if len(outcomes) == 0:
        raise ValueError("inputs must be non-empty")
    for o in outcomes:
        if o not in (0, 1, True, False):
            raise ValueError("outcomes must be 0/1, got %r" % (o,))
    outcomes = [int(o) for o in outcomes]
    if not isinstance(step, (int, float)) or isinstance(step, bool):
        raise ValueError("step must be a number, got %r" % (step,))
    if not math.isfinite(step) or step <= 0 or step > 1:
        raise ValueError("step must be in (0, 1], got %r" % (step,))

    def _pooled_log_loss(w):
        total = 0.0
        for pm, pk, o in zip(model_probs, market_probs, outcomes):
            pm = min(max(pm, 1e-6), 1.0 - 1e-6)
            pk = min(max(pk, 1e-6), 1.0 - 1e-6)
            # Geometric pool, renormalised: p = a / (a + b) with
            # a = pm**w * pk**(1-w), b = (1-pm)**w * (1-pk)**(1-w).
            a = (pm ** w) * (pk ** (1.0 - w))
            b = ((1.0 - pm) ** w) * ((1.0 - pk) ** (1.0 - w))
            p = a / (a + b)
            p = min(max(p, 1e-6), 1.0 - 1e-6)
            total += -(math.log(p) if o == 1 else math.log(1.0 - p))
        return total / len(outcomes)

    market_ll = log_loss(market_probs, outcomes)
    model_ll = log_loss(model_probs, outcomes)
    best_w, best_ll = 0.0, _pooled_log_loss(0.0)
    n_steps = int(round(1.0 / step))
    for i in range(1, n_steps + 1):
        w = round(i * step, 10)
        ll = _pooled_log_loss(w)
        if ll < best_ll - 1e-12:  # strict: ties keep the smaller w
            best_w, best_ll = w, ll
    return {
        "weight": best_w,
        "log_loss_pooled": best_ll,
        "log_loss_market": market_ll,
        "log_loss_model": model_ll,
        "improvement_vs_market": market_ll - best_ll,
        "n": len(outcomes),
        "grid_step": step,
        "method": (
            "logarithmic opinion pool, w in [0, 1] fitted by grid search "
            "minimising mean log-loss; ties return the smallest w"
        ),
        "note": (
            "w = 0.000 means the model adds nothing to the market "
            "(Pitcan 2026: tuned Dixon-Coles earned exactly 0.000 vs "
            "the close on 7,220 Serie A matches). A candidate ships "
            "only if w > 0 with the A4 harness CI excluding zero."
        ),
    }


def apply_temperature(p, temperature):
    """Temperature scaling on a binary probability (P5, approved 1 Dec
    2026 ~19:50 WAT; Guo et al. 2017, arXiv:1706.04599).

    p_cal = sigmoid(logit(p) / T). T > 1 softens (the forecaster was
    overconfident); T < 1 sharpens; T = 1 is the identity. Inputs: p
    (float in [0, 1]); temperature (float > 0). Output: float in (0, 1).
    Limit: temperature cannot move the base rate — it maps 0.5 to 0.5.
    If the scored rows show a base-rate bias, the remedy is a Platt
    intercept, fitted separately; do not stretch T to fix a bias it
    cannot express.
    """
    p = _check_prob(p, "p")
    if not isinstance(temperature, (int, float)) or isinstance(temperature, bool):
        raise ValueError("temperature must be a number, got %r" % (temperature,))
    if not math.isfinite(temperature) or temperature <= 0:
        raise ValueError("temperature must be > 0, got %r" % (temperature,))
    p = min(max(p, 1e-6), 1.0 - 1e-6)
    logit = math.log(p / (1.0 - p))
    scaled = logit / temperature
    # Sigmoid, overflow-safe for the scaled range used here.
    if scaled >= 0:
        return 1.0 / (1.0 + math.exp(-scaled))
    exp_scaled = math.exp(scaled)
    return exp_scaled / (1.0 + exp_scaled)


def fit_temperature(probs, outcomes, t_min=0.1, t_max=5.0, step=0.01):
    """Fit the temperature T by minimising mean log-loss on scored rows.

    Inputs: probs (sequence of floats in [0, 1] — the uncalibrated
    probabilities); outcomes (sequence of 0/1, same length); t_min /
    t_max (floats, 0 < t_min < t_max — the search range, default
    0.1–5.0); step (float > 0, default 0.01 — the grid step).
    Output: dict {temperature, log_loss_before, log_loss_after,
    improvement, n, grid, method, note}. Ties return the T CLOSEST TO
    1.0 achieving the minimum (the uncalibrated forecast is the default;
    the fit must earn its move away from 1.0). The fit is done on
    HELD-OUT rows only — fitting T on the rows it is judged on is
    in-sample calibration and proves nothing. The fitted map ships only
    if it improves held-out Brier AND log-loss vs the interim band map
    under the A4 gate.
    """
    probs = [_check_prob(p, "prob") for p in probs]
    outcomes = list(outcomes)
    if len(probs) != len(outcomes):
        raise ValueError("probs and outcomes must be equal length")
    if len(probs) == 0:
        raise ValueError("probs and outcomes must be non-empty")
    for o in outcomes:
        if o not in (0, 1, True, False):
            raise ValueError("outcomes must be 0/1, got %r" % (o,))
    outcomes = [int(o) for o in outcomes]
    for name, v in (("t_min", t_min), ("t_max", t_max), ("step", step)):
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            raise ValueError("%s must be a number, got %r" % (name, v))
        if not math.isfinite(v) or v <= 0:
            raise ValueError("%s must be > 0, got %r" % (name, v))
    if not t_min < t_max:
        raise ValueError("need t_min < t_max, got %r, %r" % (t_min, t_max))

    def _ll(t):
        return log_loss([apply_temperature(p, t) for p in probs], outcomes)

    ll_before = log_loss(probs, outcomes)
    # Grid from t_min to t_max; ties resolve toward T = 1.0 by searching
    # outward from 1.0: evaluate 1.0 first, then increasing |log T|.
    candidates = [1.0]
    n_steps = int(round((t_max - t_min) / step))
    grid = [round(t_min + i * step, 10) for i in range(n_steps + 1)]
    grid = sorted(grid, key=lambda t: (abs(math.log(t)), t))
    for t in grid:
        if t != 1.0:
            candidates.append(t)
    best_t, best_ll = 1.0, _ll(1.0)
    for t in candidates[1:]:
        ll = _ll(t)
        if ll < best_ll - 1e-12:  # strict: ties keep the T nearer 1.0
            best_t, best_ll = t, ll
    return {
        "temperature": best_t,
        "log_loss_before": ll_before,
        "log_loss_after": best_ll,
        "improvement": ll_before - best_ll,
        "n": len(probs),
        "grid": "T in [%.2f, %.2f] step %.2f, ties resolve toward 1.0"
                % (t_min, t_max, step),
        "method": (
            "1-parameter temperature scaling on logit(p), fitted by "
            "grid search minimising mean log-loss (Guo et al. 2017)"
        ),
        "note": (
            "Fit on HELD-OUT rows only. Temperature cannot fix a "
            "base-rate bias (maps 0.5 to 0.5); a Platt intercept is the "
            "remedy if a bias is shown. Ships only on held-out Brier "
            "AND log-loss improvement vs the interim band map."
        ),
    }

# ---------------------------------------------------------------- Platt / Dirichlet / prior-shift null

def apply_platt(p, a, b):
    """Platt scaling on a binary probability: q = sigmoid(a * logit(p) + b).

    Inputs: p (float in [0, 1]); a (slope, float — 1.0 is the identity
    slope); b (intercept, float — 0.0 is the identity intercept).
    Output: float in (0, 1). The intercept b is what moves the base rate:
    temperature scaling (apply_temperature) cannot do that (it maps 0.5
    to 0.5), so a shown base-rate bias is remedied here, fitted
    separately from T (see fit_platt). Platt is used ONLY if a base-rate
    bias is shown on scored rows — never by default, and never fitted on
    the rows it is judged on.
    """
    p = _check_prob(p, "p")
    for name, v in (("a", a), ("b", b)):
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            raise ValueError("%s must be a number, got %r" % (name, v))
        if not math.isfinite(v):
            raise ValueError("%s must be finite, got %r" % (name, v))
    p = min(max(p, 1e-6), 1.0 - 1e-6)
    z = a * math.log(p / (1.0 - p)) + b
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def fit_platt(probs, outcomes, max_evals=400):
    """Fit Platt (a, b) by minimising mean log-loss on scored rows.

    Inputs: probs (sequence of floats in [0, 1]); outcomes (sequence of
    0/1, same length); max_evals (int > 0, default 400 — the evaluation
    budget for the deterministic coordinate descent).
    Output: dict {a, b, log_loss_before, log_loss_after, improvement, n,
    evals_used, method, note}. The search starts at the identity (1, 0)
    and moves only on strict log-loss improvement, so a fit that cannot
    improve returns (1.0, 0.0) — the uncalibrated forecast. Fit on
    HELD-OUT rows only. The Platt map ships only if a base-rate bias was
    shown AND it improves held-out Brier AND log-loss vs the interim band
    map under the A4 gate (Manokhin & Gronhaug 2026: Platt improved
    log-loss in only 49.8% of runs — a Platt fit is a candidate, not a
    default).
    """
    probs = [_check_prob(p, "prob") for p in probs]
    outcomes = list(outcomes)
    if len(probs) != len(outcomes):
        raise ValueError("probs and outcomes must be equal length")
    if len(probs) == 0:
        raise ValueError("probs and outcomes must be non-empty")
    for o in outcomes:
        if o not in (0, 1, True, False):
            raise ValueError("outcomes must be 0/1, got %r" % (o,))
    outcomes = [int(o) for o in outcomes]
    if not isinstance(max_evals, int) or isinstance(max_evals, bool) or max_evals <= 0:
        raise ValueError("max_evals must be an int > 0, got %r" % (max_evals,))
    ll_before = log_loss(probs, outcomes)
    evals = [0]

    def _ll(a, b):
        evals[0] += 1
        return log_loss([apply_platt(p, a, b) for p in probs], outcomes)

    a, b = 1.0, 0.0
    best = _ll(a, b)
    step_a, step_b = 0.5, 0.5
    while evals[0] < max_evals and (step_a > 1e-4 or step_b > 1e-4):
        improved = False
        for which in (0, 1):
            for sign in (+1.0, -1.0):
                if evals[0] >= max_evals:
                    break
                ca, cb = a, b
                if which == 0:
                    ca = a + sign * step_a
                else:
                    cb = b + sign * step_b
                ll = _ll(ca, cb)
                if ll < best - 1e-12:
                    a, b, best = ca, cb, ll
                    improved = True
        if not improved:
            step_a /= 2.0
            step_b /= 2.0
    return {
        "a": a,
        "b": b,
        "log_loss_before": ll_before,
        "log_loss_after": best,
        "improvement": ll_before - best,
        "n": len(probs),
        "evals_used": evals[0],
        "method": (
            "Platt scaling q = sigmoid(a*logit(p) + b), (a, b) by "
            "deterministic coordinate descent minimising mean log-loss, "
            "starting at the identity (1, 0)"
        ),
        "note": (
            "Use ONLY if a base-rate bias is shown. Ships only on "
            "held-out Brier AND log-loss improvement vs the interim "
            "band map under the A4 gate."
        ),
    }


def _dirichlet_apply_one(log_p, W, b):
    z = []
    for k in range(3):
        z.append(sum(W[k][j] * log_p[j] for j in range(3)) + b[k])
    m = max(z)
    exps = [math.exp(v - m) for v in z]
    total = sum(exps)
    return [e / total for e in exps]


def apply_dirichlet(triple, W, b):
    """Dirichlet calibration for a 1X2 triple (Kull et al. 2019,
    arXiv:1910.12656) — the correct multiclass successor to binary
    temperature/Platt for 3-class 1X2.

    Inputs: triple (dict {p_home, p_draw, p_away} or 3-tuple of floats in
    [0, 1] summing to ~1); W (3x3 matrix of floats); b (3-vector of
    floats). Output: [q_home, q_draw, q_away] with
    q_k proportional to exp(sum_j W[k][j] * ln p_j + b[k]).
    W = identity and b = 0 is the identity map. Inputs are clipped to
    [1e-6, 1-1e-6] before taking logs.
    """
    if isinstance(triple, dict):
        try:
            vals = (triple["p_home"], triple["p_draw"], triple["p_away"])
        except KeyError:
            vals = (triple["home"], triple["draw"], triple["away"])
    else:
        vals = tuple(triple)
    if len(vals) != 3:
        raise ValueError("triple must have 3 legs, got %r" % (triple,))
    probs = [_check_prob(v, "triple leg") for v in vals]
    if not isinstance(W, (list, tuple)) or len(W) != 3:
        raise ValueError("W must be a 3x3 matrix, got %r" % (W,))
    for row in W:
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            raise ValueError("W must be a 3x3 matrix, got %r" % (W,))
        for v in row:
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v):
                raise ValueError("W entries must be finite numbers, got %r" % (v,))
    if not isinstance(b, (list, tuple)) or len(b) != 3:
        raise ValueError("b must be a 3-vector, got %r" % (b,))
    for v in b:
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v):
            raise ValueError("b entries must be finite numbers, got %r" % (v,))
    log_p = [math.log(min(max(p, 1e-6), 1.0 - 1e-6)) for p in probs]
    return _dirichlet_apply_one(log_p, [[float(v) for v in row] for row in W],
                                [float(v) for v in b])


def fit_dirichlet(triples, outcomes, l2=1.0, max_evals=400):
    """Fit Dirichlet calibration (W, b) for 1X2 by minimising mean
    multi-class log-loss plus an L2 pull toward the identity map.

    Inputs: triples (sequence of 1X2 triples — dicts or 3-tuples, as in
    apply_dirichlet); outcomes (sequence of class indices 0 = home, 1 =
    draw, 2 = away, same length); l2 (float >= 0, default 1.0 — the
    regularisation strength pulling W toward identity and b toward 0,
    per scored row); max_evals (int > 0, default 400 — the evaluation
    budget for the deterministic coordinate descent).
    Output: dict {W, b, log_loss_before, log_loss_after, improvement, n,
    evals_used, l2, method, note}. The search starts at the identity and
    moves only on strict improvement of (log-loss + l2 * penalty / n), so
    a fit that cannot improve returns the identity map. Fit on HELD-OUT
    rows only; ships only on held-out Brier AND log-loss improvement vs
    the interim band map under the A4 gate. This runs OFF the daily path
    (the day-30 fit job), never in the 06:00 run.
    """
    parsed = []
    for i, t in enumerate(triples):
        if isinstance(t, dict):
            try:
                vals = (t["p_home"], t["p_draw"], t["p_away"])
            except KeyError:
                vals = (t["home"], t["draw"], t["away"])
        else:
            vals = tuple(t)
        if len(vals) != 3:
            raise ValueError("triple %d must have 3 legs, got %r" % (i, t))
        parsed.append([_check_prob(v, "triple %d leg" % i) for v in vals])
    outcomes = list(outcomes)
    if len(parsed) != len(outcomes):
        raise ValueError("triples and outcomes must be equal length")
    if len(parsed) == 0:
        raise ValueError("triples and outcomes must be non-empty")
    for o in outcomes:
        if o not in (0, 1, 2):
            raise ValueError("outcomes must be class indices 0/1/2, got %r" % (o,))
    if not isinstance(l2, (int, float)) or isinstance(l2, bool):
        raise ValueError("l2 must be a number, got %r" % (l2,))
    if not math.isfinite(l2) or l2 < 0:
        raise ValueError("l2 must be >= 0, got %r" % (l2,))
    if not isinstance(max_evals, int) or isinstance(max_evals, bool) or max_evals <= 0:
        raise ValueError("max_evals must be an int > 0, got %r" % (max_evals,))
    n = len(parsed)
    log_ps = [[math.log(min(max(p, 1e-6), 1.0 - 1e-6)) for p in t]
              for t in parsed]
    evals = [0]

    def _penalty(W, b):
        pen = 0.0
        for k in range(3):
            for j in range(3):
                target = 1.0 if k == j else 0.0
                pen += (W[k][j] - target) ** 2
            pen += b[k] ** 2
        return pen

    def _objective(W, b):
        evals[0] += 1
        total = 0.0
        for log_p, o in zip(log_ps, outcomes):
            q = _dirichlet_apply_one(log_p, W, b)
            total += -math.log(max(q[o], 1e-12))
        return total / n + l2 * _penalty(W, b) / n

    def _log_loss(W, b):
        total = 0.0
        for log_p, o in zip(log_ps, outcomes):
            q = _dirichlet_apply_one(log_p, W, b)
            total += -math.log(max(q[o], 1e-12))
        return total / n

    W = [[1.0 if k == j else 0.0 for j in range(3)] for k in range(3)]
    b = [0.0, 0.0, 0.0]
    ll_before = _log_loss(W, b)
    best = _objective(W, b)
    step = 0.25
    # Coordinate descent over the 12 parameters (W 3x3 + b 3).
    while evals[0] < max_evals and step > 1e-4:
        improved = False
        for k in range(3):
            for j in range(3):
                for sign in (+1.0, -1.0):
                    if evals[0] >= max_evals:
                        break
                    cand = [row[:] for row in W]
                    cand[k][j] += sign * step
                    obj = _objective(cand, b)
                    if obj < best - 1e-12:
                        W, best = cand, obj
                        improved = True
            for sign in (+1.0, -1.0):
                if evals[0] >= max_evals:
                    break
                cand_b = list(b)
                cand_b[k] += sign * step
                obj = _objective(W, cand_b)
                if obj < best - 1e-12:
                    b, best = cand_b, obj
                    improved = True
        if not improved:
            step /= 2.0
    ll_after = _log_loss(W, b)
    return {
        "W": W,
        "b": b,
        "log_loss_before": ll_before,
        "log_loss_after": ll_after,
        "improvement": ll_before - ll_after,
        "n": n,
        "evals_used": evals[0],
        "l2": l2,
        "method": (
            "Dirichlet calibration (Kull et al. 2019): q_k proportional "
            "to exp(sum_j W[k][j] ln p_j + b[k]), (W, b) by deterministic "
            "coordinate descent minimising log-loss + L2 pull to identity"
        ),
        "note": (
            "3-class 1X2 only; binary markets use temperature/Platt. "
            "Fit on HELD-OUT rows only; ships only on held-out Brier "
            "AND log-loss improvement vs the interim band map."
        ),
    }


def apply_prior_shift(p, base_rate, strength):
    """Prior-shift toward a base rate: p' = (1 - s) * p + s * base_rate.

    Inputs: p (float in [0, 1] — the forecast probability); base_rate
    (float in [0, 1] — the historical base rate for the outcome, e.g. a
    league's long-run outcome share from league_anchor); strength
    (float in [0, 1] — 0 returns p unchanged, 1 returns the base rate).
    Output: float in [0, 1].
    BENCHMARK ONLY — NOT A CALIBRATION MAP. This function exists so the
    day-30 fit can compute the prior-shift NULL that the fitted map must
    beat on held-out Brier AND log-loss (P5; Zajac & Dyrek 2026 report a
    prior shift cutting ECE 0.10 to 0.015). The question of SHIPPING any
    prior-shift calibration — including before the 30-day gate — is NOT
    approved and is NOT built: this function must never be wired into a
    live calibration path, and no fitted strength from it ships. See the
    findings-register entry.
    """
    p = _check_prob(p, "p")
    base_rate = _check_prob(base_rate, "base_rate")
    if not isinstance(strength, (int, float)) or isinstance(strength, bool):
        raise ValueError("strength must be a number, got %r" % (strength,))
    if not math.isfinite(strength) or not 0.0 <= strength <= 1.0:
        raise ValueError("strength must be in [0, 1], got %r" % (strength,))
    return (1.0 - strength) * p + strength * base_rate


def fit_prior_shift_strength(probs, outcomes, base_rate, step=0.01):
    """Fit the prior-shift strength s by minimising mean log-loss — for
    the NULL benchmark only (see apply_prior_shift).

    Inputs: probs (sequence of floats in [0, 1]); outcomes (sequence of
    0/1, same length); base_rate (float in [0, 1]); step (float in
    (0, 1], default 0.01 — the grid step for s).
    Output: dict {strength, log_loss_before, log_loss_after, improvement,
    n, method, note}. The strength is fitted on TRAINING rows and the
    null is evaluated on HELD-OUT rows; the fitted map must beat the null
    there. This returns a benchmark number, never a shipped parameter.
    """
    probs = [_check_prob(p, "prob") for p in probs]
    outcomes = list(outcomes)
    if len(probs) != len(outcomes):
        raise ValueError("probs and outcomes must be equal length")
    if len(probs) == 0:
        raise ValueError("probs and outcomes must be non-empty")
    for o in outcomes:
        if o not in (0, 1, True, False):
            raise ValueError("outcomes must be 0/1, got %r" % (o,))
    outcomes = [int(o) for o in outcomes]
    base_rate = _check_prob(base_rate, "base_rate")
    if not isinstance(step, (int, float)) or isinstance(step, bool):
        raise ValueError("step must be a number, got %r" % (step,))
    if not math.isfinite(step) or step <= 0 or step > 1:
        raise ValueError("step must be in (0, 1], got %r" % (step,))
    ll_before = log_loss(probs, outcomes)
    best_s, best_ll = 0.0, ll_before
    n_steps = int(round(1.0 / step))
    for i in range(1, n_steps + 1):
        s = round(i * step, 10)
        ll = log_loss([apply_prior_shift(p, base_rate, s) for p in probs],
                      outcomes)
        if ll < best_ll - 1e-12:  # strict: ties keep the smaller strength
            best_s, best_ll = s, ll
    return {
        "strength": best_s,
        "log_loss_before": ll_before,
        "log_loss_after": best_ll,
        "improvement": ll_before - best_ll,
        "n": len(probs),
        "method": (
            "prior shift p' = (1-s)p + s*base_rate, s in [0, 1] by grid "
            "search minimising mean log-loss; ties keep the smaller s"
        ),
        "note": (
            "NULL BENCHMARK ONLY. The fitted calibration map must beat "
            "this null on held-out Brier AND log-loss. Shipping any "
            "prior-shift calibration is NOT approved."
        ),
    }
