"""Path pricing for goal-sequence markets: consecutive and early up.

Why this module exists: the full-time score grid is a table of final
scores, so it cannot price a run of goals in a row or a lead reached
at any time. The model under the grid can. Independent Poisson goal
processes with constant rates lh and la give an exact goal-order
law: one named order with h home goals and a away goals carries
probability exp(-(lh+la)) * lh**h * la**a / (h+a)!.

The dynamic program below walks goal sequences once, exactly, with
no simulation and no seed. State is home goals, away goals, last
scorer, current run length capped at 3, and the achieved flags the
offered spellings need. A home goal transition multiplies by
lh / (goals so far + 1) and an away goal by la / (goals so far + 1),
which is the order law above built step by step. Terminal states
multiply by exp(-(lh+la)).

Named model limit: constant rates assume scoring does not change
after a goal or a lead. Real matches show state dependence. That
limit travels in every result under the model key, and a fitted
state-dependent factor is a later refinement only where held-out
goal-sequence data proves it. Truncation at max_goals each side
matches the score grid, and the truncated tail mass is returned,
never silently dropped.

Hard bans: this module prices the Yes direction of consecutive
goals and of lead-by early up as selectable and the No direction
as priced but never selected, so a No story line pivots and
records instead of booking. It prices no Under shape and no
GG-No shape. Early payout shapes stay named unpriced until their
settlement semantics are proven from bookmaker rules or settled
replay, because the offered row proves identity, not settlement.
Unknown spellings and unexpected specifiers refuse by name, never
guessed. Supplied Oracle code is untouched and nothing here
imports it.
"""
import math

# Exact offered spellings, 28 December 2026 board census, lane 4381.
# Each spelling was offered on 50 of 82 fixtures with a blank name,
# the exact market name in desc, an empty specifier, Yes and No.
CONSECUTIVE_SPELLINGS = (
    "Any Team To Score 2 or More Goals in a Row",
    "Home Team To Score 2 or More Goals in a Row",
    "Away Team To Score 2 or More Goals in a Row",
    "Any Team To Score 3 or More Goals in a Row",
    "Home Team To Score 3 or More Goals in a Row",
    "Away Team To Score 3 or More Goals in a Row",
)

_SPELLING_KEY = {
    "Any Team To Score 2 or More Goals in a Row": ("any", 2),
    "Home Team To Score 2 or More Goals in a Row": ("home", 2),
    "Away Team To Score 2 or More Goals in a Row": ("away", 2),
    "Any Team To Score 3 or More Goals in a Row": ("any", 3),
    "Home Team To Score 3 or More Goals in a Row": ("home", 3),
    "Away Team To Score 3 or More Goals in a Row": ("away", 3),
}


# Exact offered lead-by spellings, 28 December 2026 board census,
# lane 4381, desc verified fresh in lane 4406. Each spelling was
# offered on 50 of 82 fixtures, blank name with the exact market
# name in desc, empty specifier, Yes and No. The desc words
# "at any time" prove settlement from the offered row itself, so
# these price selectable. Singular Goal at lead 1 is the offered
# spelling, kept exact for booking identity.
EARLY_UP_LEAD_SPELLINGS = (
    "Any Team to lead by 1 Goal at any time",
    "Home Team to lead by 1 Goal at any time",
    "Away Team to lead by 1 Goal at any time",
    "Any Team to lead by 2 Goals at any time",
    "Home Team to lead by 2 Goals at any time",
    "Away Team to lead by 2 Goals at any time",
    "Any Team to lead by 3 Goals at any time",
    "Home Team to lead by 3 Goals at any time",
    "Away Team to lead by 3 Goals at any time",
)

_LEAD_SPELLING_KEY = {
    "Any Team to lead by 1 Goal at any time": ("any", 1),
    "Home Team to lead by 1 Goal at any time": ("home", 1),
    "Away Team to lead by 1 Goal at any time": ("away", 1),
    "Any Team to lead by 2 Goals at any time": ("any", 2),
    "Home Team to lead by 2 Goals at any time": ("home", 2),
    "Away Team to lead by 2 Goals at any time": ("away", 2),
    "Any Team to lead by 3 Goals at any time": ("any", 3),
    "Home Team to lead by 3 Goals at any time": ("home", 3),
    "Away Team to lead by 3 Goals at any time": ("away", 3),
}

# Early payout spellings offered the same day, each on 50 of 82
# fixtures. Their desc equals the name and proves identity only.
# Whether Draw settles on the final result or on never leading,
# and what Never Down pays on a draw after leading, cannot be
# read from the offered row, so every outcome stays named
# unpriced until semantics proof attaches. Outcomes below are
# the offered outcome spellings from the lane 4381 census.
EARLY_UP_PAYOUT_SPELLINGS = (
    "1X2 - 1UP",
    "1X2 - 2UP",
    "1X2 - Never Down",
    "Double Chance - 1UP",
)

_PAYOUT_OUTCOMES = {
    "1X2 - 1UP": ("Home", "Draw", "Away"),
    "1X2 - 2UP": ("Home", "Draw", "Away"),
    "1X2 - Never Down": ("Home", "Draw", "Away"),
    "Double Chance - 1UP": ("Home or Draw", "Draw or Away"),
}

# Achieved-flag bits. Lead flags ride the same walk so early up
# reuses this module without a second engine. Lead-by prices
# selectable on its offered desc semantics. Early payout shapes
# stay named unpriced until settlement semantics proof attaches.
_HOME_RUN2, _HOME_RUN3 = 1, 2
_AWAY_RUN2, _AWAY_RUN3 = 4, 8
_HOME_LEAD1, _HOME_LEAD2, _HOME_LEAD3 = 16, 32, 64
_AWAY_LEAD1, _AWAY_LEAD2, _AWAY_LEAD3 = 128, 256, 512

_MODEL_NOTE = ("independent Poisson goal processes, constant rates; "
               "scoring rate does not change after a goal or a lead")


def _check_rate(name, value):
    """Refuse a rate that cannot price, naming the field.

    Booleans refuse too: True is not a goal expectation, and letting
    it price as 1.0 would invent a rate nobody supplied.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("%s rate is not a number: %r" % (name, value))
    if not math.isfinite(value) or value < 0:
        raise ValueError("%s rate cannot price: %r" % (name, value))
    return float(value)


def path_probabilities(lh, la, max_goals=12):
    """Exact goal-sequence probabilities from goal expectations.

    Inputs: lh and la are home and away goal expectations from the
    same frozen bucket the score grid uses. max_goals truncates each
    side, matching the grid. Output: a dict of probabilities inside
    the truncated grid, plus grid_mass, tail_mass and the model
    note. Failure: ValueError naming the field when a rate is not a
    finite non-negative number or max_goals cannot hold a run of 3.
    """
    lh = _check_rate("home", lh)
    la = _check_rate("away", la)
    if isinstance(max_goals, bool) or not isinstance(max_goals, int) \
            or max_goals < 3:
        raise ValueError("max_goals cannot price: %r" % (max_goals,))

    # State: (home, away, last scorer 0 none 1 home 2 away,
    # current run capped at 3, achieved flags). Weight is the
    # partial order-law mass before the exp(-(lh+la)) terminal term.
    states = {(0, 0, 0, 0, 0): 1.0}
    terminal = {}
    while states:
        nxt = {}
        for (h, a, last, run, flags), weight in states.items():
            # Every state is also a possible final score, so record
            # it as terminal before extending the sequence.
            key = (h, a, flags)
            terminal[key] = terminal.get(key, 0.0) + weight
            step = h + a + 1
            if lh > 0 and h < max_goals:
                nrun = run + 1 if last == 1 else 1
                nflags = flags
                if nrun >= 2:
                    nflags |= _HOME_RUN2
                if nrun >= 3:
                    nflags |= _HOME_RUN3
                lead = (h + 1) - a
                if lead >= 1:
                    nflags |= _HOME_LEAD1
                if lead >= 2:
                    nflags |= _HOME_LEAD2
                if lead >= 3:
                    nflags |= _HOME_LEAD3
                skey = (h + 1, a, 1, min(nrun, 3), nflags)
                nxt[skey] = nxt.get(skey, 0.0) + weight * lh / step
            if la > 0 and a < max_goals:
                nrun = run + 1 if last == 2 else 1
                nflags = flags
                if nrun >= 2:
                    nflags |= _AWAY_RUN2
                if nrun >= 3:
                    nflags |= _AWAY_RUN3
                lead = (a + 1) - h
                if lead >= 1:
                    nflags |= _AWAY_LEAD1
                if lead >= 2:
                    nflags |= _AWAY_LEAD2
                if lead >= 3:
                    nflags |= _AWAY_LEAD3
                skey = (h, a + 1, 2, min(nrun, 3), nflags)
                nxt[skey] = nxt.get(skey, 0.0) + weight * la / step
        states = nxt

    scale = math.exp(-(lh + la))
    out = {name: 0.0 for name in (
        "grid_mass", "home_win", "draw", "away_win",
        "home_run2", "home_run3", "away_run2", "away_run3",
        "any_run2", "any_run3",
        "home_lead1", "home_lead2", "home_lead3",
        "away_lead1", "away_lead2", "away_lead3",
        "any_lead1", "any_lead2", "any_lead3")}
    flag_names = (
        (_HOME_RUN2, "home_run2"), (_HOME_RUN3, "home_run3"),
        (_AWAY_RUN2, "away_run2"), (_AWAY_RUN3, "away_run3"),
        (_HOME_LEAD1, "home_lead1"), (_HOME_LEAD2, "home_lead2"),
        (_HOME_LEAD3, "home_lead3"), (_AWAY_LEAD1, "away_lead1"),
        (_AWAY_LEAD2, "away_lead2"), (_AWAY_LEAD3, "away_lead3"))
    for (h, a, flags), weight in terminal.items():
        mass = weight * scale
        out["grid_mass"] += mass
        if h > a:
            out["home_win"] += mass
        elif h == a:
            out["draw"] += mass
        else:
            out["away_win"] += mass
        for bit, name in flag_names:
            if flags & bit:
                out[name] += mass
        # Any Team is the union flag test on the same terminal
        # state, so a match where both teams ran counts once.
        if flags & (_HOME_RUN2 | _AWAY_RUN2):
            out["any_run2"] += mass
        if flags & (_HOME_RUN3 | _AWAY_RUN3):
            out["any_run3"] += mass
        if flags & (_HOME_LEAD1 | _AWAY_LEAD1):
            out["any_lead1"] += mass
        if flags & (_HOME_LEAD2 | _AWAY_LEAD2):
            out["any_lead2"] += mass
        if flags & (_HOME_LEAD3 | _AWAY_LEAD3):
            out["any_lead3"] += mass
    out["tail_mass"] = max(0.0, 1.0 - out["grid_mass"])
    out["model"] = _MODEL_NOTE
    return out



def _offered_identity(market, family_label):
    """Exact offered identity from a spelling or a raw offered row.

    Blank name takes identity from desc, because blank name plus
    Yes or No is not a booking identity. A nonempty specifier is
    not an offered shape for these families, so it refuses by
    name instead of being guessed into the identity.
    """
    specifier = ""
    if isinstance(market, dict):
        specifier = str(market.get("specifier") or "").strip()
        name = ""
        for key in ("name", "market_name", "market", "desc"):
            value = str(market.get(key) or "").strip()
            if value:
                name = value
                break
    else:
        name = str(market or "").strip()
    if specifier:
        raise ValueError(
            "%s specifier not offered shape, refusing to guess: %r"
            % (family_label, specifier))
    return name


def price_consecutive_market(market, lh, la, max_goals=12):
    """Price one offered consecutive-goals spelling, Yes and No.

    Inputs: market is the exact offered spelling, or a raw offered
    row dict whose blank name takes its identity from desc. lh and
    la are the frozen goal expectations. Output: two row dicts,
    Yes then No, each with exact identity market, specifier and
    outcome, probability, selectable flag, reason, grid_mass and
    tail_mass. Yes is selectable. No is priced for census and
    marked never selected. Failure: ValueError naming the spelling
    or specifier when either is not an offered shape this module
    can price without guessing.
    """
    name = _offered_identity(market, "consecutive goals")
    if name not in _SPELLING_KEY:
        raise ValueError(
            "consecutive goals spelling not priced, refusing to "
            "guess: %r" % (name,))
    side, run = _SPELLING_KEY[name]
    probs = path_probabilities(lh, la, max_goals=max_goals)
    yes = probs["%s_run%d" % (side, run)]
    rows = []
    for outcome, probability, selectable, reason in (
            ("Yes", yes, True,
             "path priced, constant-rate Poisson order law"),
            ("No", probs["grid_mass"] - yes, False,
             "priced for census, never selected; a No story line "
             "pivots and records")):
        rows.append({
            "family": "consecutive_goals",
            "market": name,
            "specifier": "",
            "outcome": outcome,
            "probability": probability,
            "selectable": selectable,
            "reason": reason,
            "grid_mass": probs["grid_mass"],
            "tail_mass": probs["tail_mass"],
            "model": probs["model"],
        })
    return rows


def price_early_up_market(market, lh, la, max_goals=12):
    """Price one offered early-up spelling, or name it unpriced.

    Inputs: market is the exact offered spelling, or a raw offered
    row dict whose blank name takes its identity from desc. lh and
    la are the frozen goal expectations. Output: row dicts with
    exact identity market, specifier and outcome. Lead-by
    spellings return Yes then No: Yes selectable from the lead
    flag mass, No priced for census and marked never selected.
    Early payout spellings return one named unpriced row per
    offered outcome, probability None and selectable False,
    because settlement semantics are unproven from the offered
    row and pricing on a guessed rule would invent settlement.
    Failure: ValueError naming the spelling or specifier when
    either is not an offered shape this module can handle
    without guessing. Rates are still checked for payout shapes
    so a bad frozen bucket refuses by name on every row family.
    """
    name = _offered_identity(market, "early up")
    if name in _PAYOUT_OUTCOMES:
        # Check rates even though nothing prices: a corrupt bucket
        # must refuse here too, not pass because the shape is held.
        _check_rate("home", lh)
        _check_rate("away", la)
        return [{
            "family": "early_up",
            "market": name,
            "specifier": "",
            "outcome": outcome,
            "probability": None,
            "selectable": False,
            "reason": ("named unpriced, settlement semantics "
                       "unproven from offered row; bookmaker rules "
                       "or settled replay proof owed"),
            "grid_mass": None,
            "tail_mass": None,
            "model": _MODEL_NOTE,
        } for outcome in _PAYOUT_OUTCOMES[name]]
    if name not in _LEAD_SPELLING_KEY:
        raise ValueError(
            "early up spelling not priced, refusing to guess: %r"
            % (name,))
    side, lead = _LEAD_SPELLING_KEY[name]
    probs = path_probabilities(lh, la, max_goals=max_goals)
    yes = probs["%s_lead%d" % (side, lead)]
    rows = []
    for outcome, probability, selectable, reason in (
            ("Yes", yes, True,
             "path priced, lead reached at any time per offered "
             "desc, constant-rate Poisson order law"),
            ("No", probs["grid_mass"] - yes, False,
             "priced for census, never selected; a No story line "
             "pivots and records")):
        rows.append({
            "family": "early_up",
            "market": name,
            "specifier": "",
            "outcome": outcome,
            "probability": probability,
            "selectable": selectable,
            "reason": reason,
            "grid_mass": probs["grid_mass"],
            "tail_mass": probs["tail_mass"],
            "model": probs["model"],
        })
    return rows
