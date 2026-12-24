"""GOAT AI Phase 1 (D19) -- game-state priors for the halves story.

D19 (approved 3 Dec 2026) / Q8: Maia et al. 2023 (arXiv:2312.04338),
"Stochastic modelling of football matches". Events modelled as Cox
processes on eight years of Campeonato Brasileiro Serie A. Headline
numbers (from the abstract -- quoted, not fitted by GOAT AI):
  * a team that receives a red card sees its goal intensity fall by
    MORE THAN 30%;
  * a team's goal rate rises by 10% when losing by one goal and by 20%
    when losing by two;
  * when the goal difference at the end of the second half is one or
    less, stoppage time is on average MORE THAN ONE MINUTE longer than
    in matches with a two-goal difference.

What ships in Phase 1 (PRIORS -- re-fit per league at the 30-day gate;
Brasileirao numbers are not GOAT AI league numbers):
  * ``state_goal_multiplier`` -- the conditional, in-game intensity
    multiplier for a team at a given scoreline with/without a red card.
  * ``expected_half_multipliers`` -- the PRE-MATCH expectation: integrate
    the state multipliers over the half tensor's half-time scorelines,
    so the second-half rates reflect the mix of states the match is
    expected to visit (a match expected to be close spends more of its
    second half with a team chasing). Plus the stoppage-time uplift
    (close games run 1+ min longer: effective second half 46+ min, not
    45) and the pre-match red-card term (base rate only -- see below).
  * ``tilt_tensor_for_second_half`` -- impose the second-half multipliers
    on the half tensor by exponential tilting (P'(cell) proportional to
    P(cell) * m_h^h2 * m_a^a2, renormalised). For independent Poisson
    halves this is exact (tilting scales the mean); on the Dixon-Coles
    grid it is the standard mean-shift approximation, recorded as such.
  * ``state_adjusted_half_probs`` -- the one-call hook for the halves
    story: tensor in, adjusted half probabilities + provenance out.

What does NOT ship, and why (Q8's own limits):
  * The Cox-process machinery as a pre-match engine -- it is an
    in-game/event-time model and pre-match use is a stretch. Only the
    EFFECT SIZES come across, as priors for the halves story.
  * The red-card effect applied pre-match as if a card had happened.
    A red card has NOT happened yet. Pre-match it enters ONLY as the
    base rate of red cards per team (expected 2H intensity factor
    1 - 0.30 * P(card in 2H) * E[remaining share]) -- a different
    number from the -30% itself, and a tiny one (~0.5-1% at typical
    card rates). The -30% itself belongs in the halves story as a
    CONDITIONAL adjustment (if a red card occurs, the live lambda
    moves) -- ``state_goal_multiplier`` is that conditional form.
  * A leading-team effect. Maia reports only the CHASING side's uplift;
    the leader's response is unmeasured in the abstract, so leading
    teams keep multiplier 1.00 here (recorded, not assumed to be zero
    in reality -- the gate fit measures it).

SCOPE GUARDS: these priors adjust the HALVES story's second-half rates
only. The full-match grid (GOALS / 1X2 / BTTS / TEAM_GOALS) is untouched
-- D19's scope is the halves story, and a total-goals change would be a
different decision. A leg is never removed by this module. No
odds-derived criterion is used.
"""

import math

__all__ = [
    "MAIA_PROVENANCE",
    "RED_CARD_GOAL_MULT",
    "TRAILING_1_MULT",
    "TRAILING_2_MULT",
    "CLOSE_GAME_STOPPAGE_EXTRA_MIN",
    "SECOND_HALF_MINUTES",
    "state_goal_multiplier",
    "effective_second_half_minutes",
    "expected_half_multipliers",
    "tilt_tensor_for_second_half",
    "state_adjusted_half_probs",
    "state_adjusted_half_tensor",
]

MAIA_PROVENANCE = (
    "Maia et al. 2023 (arXiv:2312.04338), 8 years Brasileirao Serie A, "
    "Cox processes -- abstract headline numbers as PRIORS, re-fit per "
    "league at the 30-day gate. Red card: goal intensity -30%+; losing "
    "by 1: +10%; losing by 2: +20%; close games (|diff| <= 1 at end of "
    "2H): stoppage 1+ min longer."
)

# The abstract's headline numbers, used as priors (not fitted values).
RED_CARD_GOAL_MULT = 0.70    # -30% goal intensity for the carded team
TRAILING_1_MULT = 1.10        # +10% when losing by one
TRAILING_2_MULT = 1.20        # +20% when losing by two
CLOSE_GAME_STOPPAGE_EXTRA_MIN = 1.0  # close games run 1+ min longer
SECOND_HALF_MINUTES = 45.0    # nominal second half (before stoppage)


def state_goal_multiplier(goal_diff, red_carded=False):
    """Conditional in-game goal-intensity multiplier for one team.

    ``goal_diff``: the team's lead (negative = trailing). Trailing by 1
    -> 1.10, by 2+ -> 1.20; leading -> 1.00 (unmeasured in Maia -- the
    paper reports only the chasing side, so no leader effect is
    assumed). ``red_carded``: True multiplies by 0.70 (the carded
    team's intensity falls 30%+). The two effects multiply. Result is
    clipped to [0.30, 1.50]. This is the CONDITIONAL form: it describes
    a state that has happened, for live/in-game use and for the
    pre-match expectation -- never applied pre-match as if the state
    were certain.
    """
    if goal_diff is None:
        raise ValueError("goal_diff must be a number, got None")
    diff = float(goal_diff)
    if diff <= -2:
        mult = TRAILING_2_MULT
    elif diff == -1:
        mult = TRAILING_1_MULT
    else:
        mult = 1.00
    if red_carded:
        mult *= RED_CARD_GOAL_MULT
    return max(0.30, min(1.50, mult))


def effective_second_half_minutes(p_close, extra_min=None):
    """Effective second-half length given P(the game ends close).

    Maia: when |diff| <= 1 at the end of the second half, stoppage is on
    average 1+ min longer. Pre-match, the expected extra time is
    ``extra_min * p_close``. Returns (minutes, info). The first half is
    NOT extended (the paper's finding is about the end of the second
    half only).
    """
    extra = CLOSE_GAME_STOPPAGE_EXTRA_MIN if extra_min is None else float(extra_min)
    p = max(0.0, min(1.0, float(p_close)))
    minutes = SECOND_HALF_MINUTES + extra * p
    return minutes, {"p_close": round(p, 4),
                     "extra_min": round(extra * p, 3),
                     "nominal_min": SECOND_HALF_MINUTES}


def expected_half_multipliers(tensor, grid=None, red_card_rates=None):
    """Pre-match expected second-half multipliers from the half tensor.

    Integrates ``state_goal_multiplier`` over the tensor's half-time
    scorelines: for each (h1, a1, h2, a2) cell, the home team's second
    half is played at diff (h1 - a1) and the away team's at (a1 - h1).
    The expectation is the pre-match 2H multiplier for each side -- a
    match expected to be close at half-time spends more of its second
    half chasing, so the multiplier is > 1 for the side more likely to
    trail. Also computes p_close = P(|FT diff| <= 1) from the grid (or
    the tensor when no grid is given) for the stoppage uplift, and the
    pre-match red-card term from base rates (see module docstring).
    Returns ({"mult_h2_home", "mult_h2_away", ...}, info).
    """
    if not tensor:
        return ({"mult_h2_home": 1.0, "mult_h2_away": 1.0,
                 "stoppage_mult": 1.0, "p_close": None,
                 "red_card_mult_home": 1.0, "red_card_mult_away": 1.0},
                {"applied": False, "reason": "no half tensor"})
    mh = 0.0
    ma = 0.0
    tot = 0.0
    for (h1, a1, _h2, _a2), p in tensor.items():
        if p <= 0:
            continue
        mh += p * state_goal_multiplier(h1 - a1)
        ma += p * state_goal_multiplier(a1 - h1)
        tot += p
    if tot <= 0:
        return ({"mult_h2_home": 1.0, "mult_h2_away": 1.0,
                 "stoppage_mult": 1.0, "p_close": None,
                 "red_card_mult_home": 1.0, "red_card_mult_away": 1.0},
                {"applied": False, "reason": "empty half tensor"})
    mh /= tot
    ma /= tot
    # P(close at full time) from the grid when available, else the tensor.
    p_close = None
    if grid is not None:
        n = len(grid) - 1
        p_close = sum(grid[h][a] for h in range(n + 1)
                      for a in range(n + 1) if abs(h - a) <= 1)
    else:
        p_close = sum(p for (h1, a1, h2, a2), p in tensor.items()
                      if abs((h1 + h2) - (a1 + a2)) <= 1)
    minutes, stop_info = effective_second_half_minutes(p_close or 0.0)
    stoppage_mult = minutes / SECOND_HALF_MINUTES
    # Pre-match red-card term (base rate ONLY): expected 2H intensity
    # factor = 1 - 0.30 * P(card in 2H) * E[remaining share after the
    # card]. P(card in 2H) ~= rate/2 (half the match); the average card
    # lands mid-half, so the remaining share ~= 0.5. At a typical rate
    # of 0.10 cards/match this is 1 - 0.30*0.05*0.5 = 0.9925 -- tiny, as
    # it should be: a card that has not happened yet barely moves the
    # pre-match expectation. Absent base rates -> 1.00, flagged.
    def _rc_mult(rate):
        if rate is None:
            return 1.0, False
        try:
            r = float(rate)
        except (TypeError, ValueError):
            return 1.0, False
        if r < 0:
            return 1.0, False
        return 1.0 - (1.0 - RED_CARD_GOAL_MULT) * (r / 2.0) * 0.5, True
    rc_h, rc_h_known = (None, False)
    rc_a, rc_a_known = (None, False)
    if isinstance(red_card_rates, dict):
        rc_h, rc_h_known = _rc_mult(red_card_rates.get("home"))
        rc_a, rc_a_known = _rc_mult(red_card_rates.get("away"))
    else:
        rc_h, rc_a = 1.0, 1.0
    mult_h = mh * stoppage_mult * rc_h
    mult_a = ma * stoppage_mult * rc_a
    info = {"applied": True,
            "expected_state_mult_home": round(mh, 4),
            "expected_state_mult_away": round(ma, 4),
            "stoppage_mult": round(stoppage_mult, 4),
            "p_close": round(p_close, 4) if p_close is not None else None,
            "effective_2h_minutes": round(minutes, 2),
            "red_card_mult_home": round(rc_h, 4),
            "red_card_mult_away": round(rc_a, 4),
            "red_card_rates_known": bool(rc_h_known and rc_a_known),
            "provenance": MAIA_PROVENANCE}
    return ({"mult_h2_home": mult_h, "mult_h2_away": mult_a,
             "stoppage_mult": stoppage_mult, "p_close": p_close,
             "red_card_mult_home": rc_h, "red_card_mult_away": rc_a}, info)


def tilt_tensor_for_second_half(tensor, mult_home, mult_away):
    """Impose second-half intensity multipliers on the half tensor.

    Exponential tilting: P'(h1,a1,h2,a2) proportional to
    P(h1,a1,h2,a2) * mult_home^h2 * mult_away^a2, renormalised. For
    independent Poisson halves this scales the 2H means exactly by the
    multipliers; on the Dixon-Coles grid it is the standard mean-shift
    approximation (recorded -- the grid's low-score dependence is kept
    in the untilted shape). A multiplier of 1.00 returns the tensor
    unchanged (up to renormalisation). Returns the tilted tensor.
    """
    if not tensor:
        return {}
    mh = float(mult_home)
    ma = float(mult_away)
    if mh <= 0 or ma <= 0:
        raise ValueError("multipliers must be > 0, got %r / %r" % (mh, ma))
    tilted = {}
    for key, p in tensor.items():
        if p <= 0:
            continue
        _h1, _a1, h2, a2 = key
        tilted[key] = p * (mh ** h2) * (ma ** a2)
    tot = sum(tilted.values())
    if tot <= 0:
        return dict(tensor)
    return {k: v / tot for k, v in tilted.items()}


def state_adjusted_half_tensor(tensor, grid=None, red_card_rates=None):
    """State-adjusted half probabilities, info and tilted tensor.

    Exact half-market pricing needs the same tilted distribution as
    the summary half probabilities. Returning only summaries would
    force exact variants onto the untilted tensor and create two
    different halves models inside one fixture.
    """
    if not tensor:
        return {}, {"applied": False, "reason": "no half tensor",
                    "provenance": MAIA_PROVENANCE}, {}
    mults, info = expected_half_multipliers(tensor, grid, red_card_rates)
    if not info.get("applied"):
        return {}, info, dict(tensor)
    tilted = tilt_tensor_for_second_half(tensor, mults["mult_h2_home"],
                                         mults["mult_h2_away"])
    out = {"p_h1_home": 0.0, "p_h1_draw": 0.0, "p_h1_away": 0.0,
           "p_h2_home": 0.0, "p_h2_draw": 0.0, "p_h2_away": 0.0,
           "p_weh_home": 0.0, "p_weh_away": 0.0,
           "p_1h_over05": 0.0, "p_2h_over05": 0.0, "p_bhu15_no": 0.0}
    for (h1, a1, h2, a2), p in tilted.items():
        if h1 > a1:
            out["p_h1_home"] += p
        elif h1 == a1:
            out["p_h1_draw"] += p
        else:
            out["p_h1_away"] += p
        if h2 > a2:
            out["p_h2_home"] += p
        elif h2 == a2:
            out["p_h2_draw"] += p
        else:
            out["p_h2_away"] += p
        if h1 > a1 or h2 > a2:
            out["p_weh_home"] += p
        if a1 > h1 or a2 > h2:
            out["p_weh_away"] += p
        if h1 + a1 >= 1:
            out["p_1h_over05"] += p
        if h2 + a2 >= 1:
            out["p_2h_over05"] += p
        if not (h1 + a1 < 1.5 and h2 + a2 < 1.5):
            out["p_bhu15_no"] += p
    info["mult_h2_home"] = round(mults["mult_h2_home"], 4)
    info["mult_h2_away"] = round(mults["mult_h2_away"], 4)
    return out, info, tilted


def state_adjusted_half_probs(tensor, grid=None, red_card_rates=None):
    """One-call D19 hook for the halves story.

    Takes the half tensor (and the grid for p_close, when available)
    and returns (half_probs, info) with the Maia state priors applied
    to the second half. Exact-market callers use
    ``state_adjusted_half_tensor`` so they price from the same tilted
    distribution. The full-match grid is never touched here.
    """
    probs, info, _tilted = state_adjusted_half_tensor(
        tensor, grid, red_card_rates)
    return probs, info
