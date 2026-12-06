"""G.O.A.T. Phase 1 (D4) -- game-state-adjusted count model for corners/shots.

D4 (approved 3 Dec 2026): corners count model -- negative-binomial /
geometric-Poisson, game-state adjusted. The count LAW itself (NB pmf,
Polya-Aeppli geometric-Poisson pmf, variance-ratio fit, serial-correlation
term, market blend, scored comparison) already lives in ``story_selector.py``
(P2, Yip et al. 2021, arXiv:2112.13001 -- approved 1 Dec 2026) and is NOT
duplicated here. This module supplies the piece P2's own text says to
combine it with and the live code explicitly left unbuilt: the P6
game-state adjustment (Skripnikov, Cemek & Gillman 2025, arXiv:2508.04008).

P6 in one sentence: raw shots/corners mislead, because a team that spends
most of a match trailing accumulates attacking counts while the leader
cedes initiative; count-response GAMs (NB) with score differential, red-card
differential, minute and home/away project every team's totals onto a
standardised "tied home game, even men" denominator. The paper's worked
example is England v France, World Cup 2022 QF: England 16 shots / 5
corners to France's 8 / 2, yet France led in both while the game was tied
(7-5 shots, 2-0 corners in the 40 tied minutes) and ceded initiative once
ahead.

What this module implements (v1, Phase 1):
  * ``state_factor`` -- the expected count multiplier for a team playing
    at a given goal difference with a given red-card differential, as a
    small interim PRIOR table (directions from Skripnikov; magnitudes are
    shrunk priors, NOT fitted values -- the paper's abstract reports no
    effect sizes and the full-text GAM coefficients were not retrieved in
    this build; see ``STATE_PRIOR_PROVENANCE``). Fitted values replace
    them at the 30-day gate via ``fit_state_factors``.
  * ``standardise_match_count`` / ``standardise_rate`` -- project per-match
    counts (or a last-5 rate + its average state mix) onto the tied,
    even-men denominator.
  * ``adjust_count_rate_for_game_state`` -- the rate-level hook the story
    selector calls from ``build_features``.
  * ``fit_state_factors`` -- the gate fitting function: ratio-of-means
    estimates of the per-state multipliers from scored matches that carry
    minute-level state data. NOT run in Phase 1 (no such data in the
    packet yet); implemented now so the gate has a defined estimator.

DEGRADATION (P6's own requirement): the packet carries no minute-level
state data today (no per-match score-state timeline in ``last5``). When
``state_mix`` is absent every function returns the input unchanged and
records ``game_state_adjusted: False`` with the reason -- never a crash,
never an invented adjustment. The packet contract for the data is in
PATCHES.md (``ne2_packet_adapter.py``).

SCOPE GUARDS (standing rules, not negotiable):
  * This adjusts RATES (inputs), never odds and never a selection. A leg
    is never removed by this module. No odds-derived criterion is used.
  * The baseline denominator is a TIED HOME game at even men (the paper's
    standard). An away team's rate is standardised to the same denominator
    -- the home/away split stays in the venue-split rates, not in here.
  * The multipliers are symmetric-ish and small by design: the largest
    single-state move is +12% (trailing by 2+). Anything larger would be
    claiming a fitted effect we do not have.
"""

import math

__all__ = [
    "STATE_PRIOR_PROVENANCE",
    "STATE_PRIOR_FACTORS",
    "state_factor",
    "state_factor_for_mix",
    "standardise_match_count",
    "standardise_rate",
    "adjust_count_rate_for_game_state",
    "fit_state_factors",
]

# ------------------------------------------------------------------ priors
# Interim prior table. Directions: Skripnikov et al. 2025 (trailing teams
# produce more shots/corners; leading teams cede initiative; a red-card
# disadvantage suppresses production). Magnitudes: shrunk priors chosen
# for this build -- the abstract reports no numbers, the full-text GAM
# coefficients were not retrieved (the hosted full text returned 404 on
# 3 Dec 2026), and G.O.A.T. has no minute-level state data to fit on yet.
# Every value is therefore labelled PRIOR and is replaced by the fitted
# table from fit_state_factors() at the 30-day gate. The table is keyed by
# (goal_diff, red_diff) buckets; goal_diff is the SUBJECT team's lead
# (negative = trailing), red_diff is the subject team's man advantage
# (negative = a man down). Home/away and minute are NOT in this table:
# the venue split lives in the rates themselves, and the minute profile
# needs the full GAM -- out of scope for the v1 prior.
STATE_PRIOR_PROVENANCE = (
    "Skripnikov, Cemek & Gillman 2025 (arXiv:2508.04008) -- directions "
    "only; magnitudes are shrunk interim priors, NOT fitted values. "
    "Fitted per league at the 30-day gate from minute-level state data "
    "via fit_state_factors(). Full-text GAM coefficients not retrieved "
    "in this build."
)

# Multipliers by goal difference (subject team leading +, trailing -),
# at even men. Trailing by 1: +8%; trailing by 2+: +12%; leading by 1:
# -6%; leading by 2+: -10%. Capped so no single state moves a rate by
# more than 12% before the gate fit.
_GOAL_DIFF_PRIOR = {-2: 1.12, -1: 1.08, 0: 1.00, 1: 0.94, 2: 0.90}
# Red-card differential multiplier per man (subject team a man down:
# 0.88; a man up: 1.04). Smaller than the Maia et al. 2023 goal-intensity
# effect (-30% for the carded team, Q8) because counts respond less than
# goals to a sending-off -- recorded judgement, fitted at the gate.
_RED_DIFF_PRIOR = {-1: 0.88, 0: 1.00, 1: 1.04}

STATE_PRIOR_FACTORS = {
    "goal_diff": dict(_GOAL_DIFF_PRIOR),
    "red_diff": dict(_RED_DIFF_PRIOR),
    "provenance": STATE_PRIOR_PROVENANCE,
}

# Hard clip on any combined state factor (a state mix can never move a
# rate by more than 25% in v1 -- the priors are small and the clip is the
# backstop against a pathological mix).
_STATE_FACTOR_CLIP = (0.75, 1.25)


def _clip(x, lo, hi):
    return max(lo, min(hi, x))


def _bucket(diff, table):
    """Map an integer goal/red diff onto the nearest prior bucket."""
    if diff <= -2:
        return -2
    if diff >= 2:
        return 2
    return int(diff)


def state_factor(goal_diff, red_diff=0, factors=None):
    """Expected count multiplier for one game state.

    ``goal_diff``: subject team's lead (negative = trailing).
    ``red_diff``: subject team's man advantage (negative = a man down).
    ``factors``: optional fitted table in the STATE_PRIOR_FACTORS shape
    (``{"goal_diff": {...}, "red_diff": {...}}``); the prior table is
    the default. The two effects multiply; the result is clipped to
    [0.75, 1.25]. The baseline (tied, even men) is exactly 1.00.
    """
    f = factors or STATE_PRIOR_FACTORS
    gd = f["goal_diff"].get(_bucket(goal_diff, f["goal_diff"]),
                            1.00)
    rd = f["red_diff"].get(_bucket(red_diff, f["red_diff"]), 1.00)
    return _clip(gd * rd, *_STATE_FACTOR_CLIP)


def state_factor_for_mix(state_mix, factors=None):
    """Expected count multiplier for an average state MIX.

    ``state_mix``: dict of shares of minutes spent in each state, e.g.
    {"trailing_1": 0.30, "trailing_2plus": 0.10, "tied": 0.45,
    "leading_1": 0.10, "leading_2plus": 0.05,
    "man_down": 0.05, "man_up": 0.02}. Shares need not sum to 1 (missing
    mass is treated as tied/even). Returns the share-weighted mean factor.
    A mix that is entirely tied/even returns exactly 1.00.
    """
    if not state_mix:
        return 1.00
    f = factors or STATE_PRIOR_FACTORS
    gd = f["goal_diff"]
    rd = f["red_diff"]
    total = 0.0
    for key, share in state_mix.items():
        try:
            share = float(share)
        except (TypeError, ValueError):
            continue
        if share <= 0:
            continue
        if key == "trailing_1":
            total += share * gd.get(-1, 1.0)
        elif key == "trailing_2plus":
            total += share * gd.get(-2, 1.0)
        elif key == "tied":
            total += share * gd.get(0, 1.0)
        elif key == "leading_1":
            total += share * gd.get(1, 1.0)
        elif key == "leading_2plus":
            total += share * gd.get(2, 1.0)
        elif key == "man_down":
            total += share * rd.get(-1, 1.0)
        elif key == "man_up":
            total += share * rd.get(1, 1.0)
    # Unaccounted share is tied/even (factor 1.00).
    accounted = sum(float(v) for v in state_mix.values()
                    if isinstance(v, (int, float)) and v > 0)
    total += max(0.0, 1.0 - accounted) * 1.0
    return _clip(total, *_STATE_FACTOR_CLIP)


def standardise_match_count(count, minutes_by_state, factors=None):
    """Project ONE match's count onto the tied, even-men denominator.

    ``minutes_by_state``: list of (goal_diff, red_diff, minutes) tuples
    describing the states the subject team played in. The standardised
    count is count / (minutes-weighted mean state factor). When the
    state record is absent/empty the count is returned unchanged with
    ``adjusted: False`` -- the graceful-degradation path (P6).
    Returns (standardised_count, info).
    """
    if not minutes_by_state:
        return float(count), {"adjusted": False,
                              "reason": "no minute-level state data"}
    tot_min = 0.0
    weighted = 0.0
    for entry in minutes_by_state:
        try:
            gd, rd, mins = entry
            mins = float(mins)
        except (TypeError, ValueError):
            continue
        if mins <= 0:
            continue
        weighted += mins * state_factor(gd, rd, factors)
        tot_min += mins
    if tot_min <= 0:
        return float(count), {"adjusted": False,
                              "reason": "no minute-level state data"}
    factor = weighted / tot_min
    if factor <= 0:
        return float(count), {"adjusted": False,
                              "reason": "degenerate state factor"}
    return float(count) / factor, {"adjusted": True, "state_factor": factor,
                                   "minutes": tot_min}


def standardise_rate(counts, states_list, factors=None):
    """Standardise a per-match count sequence onto the tied denominator.

    ``counts``: per-match counts (e.g. last-5 corners_for).
    ``states_list``: parallel list of ``minutes_by_state`` records, one
    per match (None entries = that match has no state data and is used
    raw). Returns (rate, info) where rate is the mean standardised
    count and info records coverage: ``game_state_adjusted`` is True
    only when at least one match carried state data; ``n_adjusted`` /
    ``n_total`` give the coverage. A sequence with no state data at all
    returns the raw mean unchanged -- never an invented adjustment.
    """
    if not counts:
        return None, {"game_state_adjusted": False,
                      "reason": "no counts"}
    adj = []
    n_adjusted = 0
    for i, c in enumerate(counts):
        st = (states_list or [None] * len(counts))[i] \
            if states_list and i < len(states_list) else None
        sc, info = standardise_match_count(c, st, factors)
        adj.append(sc)
        if info.get("adjusted"):
            n_adjusted += 1
    rate = sum(adj) / len(adj)
    return rate, {"game_state_adjusted": n_adjusted > 0,
                  "n_adjusted": n_adjusted, "n_total": len(counts),
                  "reason": (None if n_adjusted else
                             "no minute-level state data")}


def adjust_count_rate_for_game_state(rate, state_mix, family="corners",
                                     factors=None):
    """Rate-level P6 hook used by the story selector.

    ``rate``: a last-5 count rate (corners or shots per match).
    ``state_mix``: the average state mix the rate was earned in (same
    shape as ``state_factor_for_mix`` input), or None. Returns
    (adjusted_rate, info). With no state mix the rate is returned
    unchanged with ``game_state_adjusted: False``. With a mix, the rate
    is divided by the mix's expected factor, so a rate earned mostly
    while trailing is pulled DOWN toward its tied-game value and a rate
    earned mostly while leading is pulled UP -- the two fixtures in the
    P2 regression test (same raw corner rate, different state mix) get
    different lambdas. ``family`` is recorded for provenance only; the
    prior table is shared across count families in v1 (fitted per
    family at the gate).
    """
    if rate is None:
        return None, {"game_state_adjusted": False, "reason": "no rate"}
    if not state_mix:
        return float(rate), {"game_state_adjusted": False,
                             "reason": "no minute-level state data",
                             "family": family}
    factor = state_factor_for_mix(state_mix, factors)
    if factor <= 0:
        return float(rate), {"game_state_adjusted": False,
                             "reason": "degenerate state factor",
                             "family": family}
    return float(rate) / factor, {"game_state_adjusted": True,
                                  "state_factor": round(factor, 4),
                                  "family": family,
                                  "prior": True,
                                  "provenance": STATE_PRIOR_PROVENANCE}


def fit_state_factors(scored_matches, factors_shape=None):
    """Gate estimator: fit per-state multipliers from scored matches.

    ``scored_matches``: iterable of {"count": float, "minutes_by_state":
    [(goal_diff, red_diff, minutes), ...]}. Estimator is ratio-of-means:
    for each state bucket, (total count earned in the bucket / total
    minutes in the bucket) divided by the tied/even-men bucket's rate.
    Buckets with < 30 minutes of exposure keep the prior value (never
    fit on noise) and are flagged in ``fitted_buckets``. Returns
    (factors, report) in the STATE_PRIOR_FACTORS shape. NOT run in
    Phase 1 -- the packet carries no minute-level state data yet, and
    the gate needs scored matches first. Implemented now so the 30-day
    gate has a defined, testable estimator instead of a blank.
    """
    prior = factors_shape or STATE_PRIOR_FACTORS
    # Accumulate count-minutes per bucket. Counts are match totals, so
    # attribute each match's count to its states pro-rata by minutes
    # (the only attribution available without event-level data).
    buckets = {}
    for row in scored_matches or []:
        count = row.get("count")
        states = row.get("minutes_by_state") or []
        if count is None or not states:
            continue
        tot_min = sum(float(s[2]) for s in states
                      if len(s) == 3 and float(s[2]) > 0)
        if tot_min <= 0:
            continue
        for gd, rd, mins in states:
            key = (_bucket(gd, prior["goal_diff"]),
                   _bucket(rd, prior["red_diff"]))
            c_share = float(count) * float(mins) / tot_min
            cm, mm = buckets.get(key, (0.0, 0.0))
            buckets[key] = (cm + c_share, mm + float(mins))
    base = buckets.get((0, 0))
    fitted = {"goal_diff": dict(prior["goal_diff"]),
              "red_diff": dict(prior["red_diff"]),
              "provenance": "fitted by fit_state_factors at the 30-day gate"}
    report = {"fitted_buckets": [], "prior_kept": [], "base_rate": None,
              "base_minutes": 0.0}
    if not base or base[1] < 30:
        report["prior_kept"] = sorted(buckets)
        return fitted, report
    base_rate = base[0] / base[1]
    report["base_rate"] = base_rate
    report["base_minutes"] = base[1]
    for (gd, rd), (c, m) in sorted(buckets.items()):
        if (gd, rd) == (0, 0):
            continue
        if m < 30:
            report["prior_kept"].append((gd, rd))
            continue
        rate = (c / m) / base_rate if base_rate > 0 else 1.0
        rate = _clip(rate, *_STATE_FACTOR_CLIP)
        if rd == 0:
            fitted["goal_diff"][gd] = rate
        elif gd == 0:
            fitted["red_diff"][rd] = rate
        report["fitted_buckets"].append((gd, rd))
    return fitted, report
