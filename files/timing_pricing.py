"""Timing market pricing from half goal rates only (lane 4400).

Why half rates only: goal_timing_halves gives a real first half and
second half goal rate per team, shrunk and anchored upstream. No
minute level goal time basis exists today, so a minute band price
would need an invented within half distribution. Invented numbers
are refused here by name, with the reason printed for the census.

Model: independent Poisson goal processes per team per half, rate
constant inside each half. That constant rate is the named limit.
First goal team uses the competing rates integral over the two
halves, so a team stronger after half time is priced for it.

No goal and every No side price for census and carry
never_selected, because they are the under direction. A story line
landing there pivots and records instead of booking. Hard bans
stand: never Under, never GG-No, Both Halves Under 1.5 Yes banned
and No allowed. This module prices no banned shape as selectable,
wires no caller, and moves no register stage. Landing is a
position 19 slot decision with board proof.
"""

import math

__all__ = ["price_timing", "census"]

_KEYS = ("home_first", "away_first", "home_second", "away_second")

# Spellings the half basis proves. Keys are normalised market names.
_PRICED = {
    "next goal": "next_goal",
    "1st goal": "next_goal",
    "first goal": "next_goal",
    "first goal half": "first_goal_half",
    "goal in 1st half": "goal_first_half",
    "goal in first half": "goal_first_half",
    "goal in 2nd half": "goal_second_half",
    "goal in second half": "goal_second_half",
    "goal in both halves": "goal_both_halves",
    "both halves goal": "goal_both_halves",
}

# Shapes that need a minute or sequence basis we do not have.
_REFUSED_HINTS = ("minute", "early goal", "last goal", "2nd goal",
                  "second goal", "3rd goal", "xth goal", "goal scored",
                  "1 15", "16 30", "31 45", "46 60", "61 75", "76 90")


def _normalise(name):
    """Lowercase market name with punctuation folded to spaces.

    Input: any value. Output: normalised string, empty when blank.
    """
    text = str(name or "").strip().lower()
    for ch in "-_/":
        text = text.replace(ch, " ")
    return " ".join(text.split())


def _lambdas(lambdas):
    """Validate the four half rates.

    Input: mapping with home_first, away_first, home_second,
    away_second. Output: tuple of four floats, or None when any
    rate is missing, not a number, negative, or not finite. A bad
    rate refuses the market instead of pricing a guess.
    """
    if not isinstance(lambdas, dict):
        return None
    values = []
    for key in _KEYS:
        value = lambdas.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        value = float(value)
        if not math.isfinite(value) or value < 0:
            return None
        values.append(value)
    return tuple(values)


def _row(outcome, probability, never_selected=False):
    """One priced outcome row for census and selection alike."""
    return {"outcome": outcome, "probability": probability,
            "never_selected": never_selected}


def _yes_no(yes):
    """Yes priced selectable, No priced for census, never selected."""
    return [_row("Yes", yes), _row("No", 1.0 - yes, True)]


def _outcomes(shape, lam):
    """Outcome rows for one proved shape.

    Input: shape key and the four half rates. Output: rows whose
    probabilities sum to one. First goal team integrates the
    competing rates half by half, which is exact for piecewise
    constant rates and needs no simulation.
    """
    home_first, away_first, home_second, away_second = lam
    first_total = home_first + away_first
    second_total = home_second + away_second
    no_goal = math.exp(-(first_total + second_total))
    goal_first = 1.0 - math.exp(-first_total)
    goal_second = 1.0 - math.exp(-second_total)
    if shape == "next_goal":
        def first_team(rate_first, rate_second):
            share_first = (rate_first / first_total
                           if first_total > 0 else 0.0)
            share_second = (rate_second / second_total
                            if second_total > 0 else 0.0)
            return (share_first * goal_first
                    + math.exp(-first_total) * share_second * goal_second)
        return [_row("Home", first_team(home_first, home_second)),
                _row("Away", first_team(away_first, away_second)),
                _row("No Goal", no_goal, True)]
    if shape == "first_goal_half":
        return [_row("1st Half", goal_first),
                _row("2nd Half", math.exp(-first_total) * goal_second),
                _row("No Goal", no_goal, True)]
    if shape == "goal_first_half":
        return _yes_no(goal_first)
    if shape == "goal_second_half":
        return _yes_no(goal_second)
    if shape == "goal_both_halves":
        return _yes_no(goal_first * goal_second)
    return None


def price_timing(market, specifier, lambdas):
    """Price one offered timing market, or refuse it by name.

    Inputs: exact offered market name, exact specifier, and the
    four half goal rates. Output: mapping with market and
    specifier carried unchanged for exact booking identity,
    status priced or refused, a named reason on refusal, and
    outcome rows on success. Unknown spellings, blank names, bad
    rates, and minute or sequence shapes refuse. Nothing is
    guessed and no outcome is silently dropped.
    """
    base = {"market": market, "specifier": specifier}
    name = _normalise(market)
    if not name:
        return {**base, "status": "refused", "outcomes": [],
                "reason": "blank market name, no exact identity"}
    lam = _lambdas(lambdas)
    if lam is None:
        return {**base, "status": "refused", "outcomes": [],
                "reason": "half goal rates missing or invalid"}
    shape = _PRICED.get(name)
    if shape is None:
        if any(hint in name for hint in _REFUSED_HINTS):
            reason = "no timing model for minute or sequence shape"
        else:
            reason = "unknown timing spelling, refused by name"
        return {**base, "status": "refused", "outcomes": [],
                "reason": reason}
    return {**base, "status": "priced", "reason": "",
            "outcomes": _outcomes(shape, lam)}


def census(offered, lambdas):
    """Count offered timing markets as priced plus refused.

    Input: iterable of (market, specifier) pairs and half rates.
    Output: counts and the per market results, so offered equals
    priced plus refused with zero silent drops.
    """
    results = [price_timing(market, specifier, lambdas)
               for market, specifier in offered]
    priced = sum(1 for row in results if row["status"] == "priced")
    return {"offered": len(results), "priced": priced,
            "refused": len(results) - priced, "results": results}
