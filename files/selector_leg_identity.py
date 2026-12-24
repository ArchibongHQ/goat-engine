"""Selector leg identity helpers, extracted unchanged in stage eight.

This module carries the book specifier construction and the two
market identity checks that keep half total and both halves under
legs from being expressed through the wrong market. The story
selector loads this module beside itself by explicit path and
re-exports the same objects, so existing callers keep the same
behaviour. The module imports nothing.
"""


def specifier_for(market, line):
    """Book specifier for a leg, per the v3 convention (plan rule 24).

    The ``specifier`` key must be PRESENT on every verdict/selection --
    null/missing is a failure. Lined totals carry ``total=<line>``,
    handicaps carry ``hcp=<line>``, line-less markets carry ``""``.
    Lines render with %g so 1.0 -> "1" (matches the v6 corrected board:
    total=1, total=2.5, hcp=-0.5). The events.json inventory carries no
    specifier field, so it is constructed here from market + line.
    """
    if line is None:
        return ""
    # Goal Bounds lines are range labels ("1-3"), not numbers, they
    # carry no numeric specifier (the engine uses "" for Goal Bounds).
    try:
        line = float(line)
    except (TypeError, ValueError):
        return ""
    if line == 0:
        # Away level ball arrives as -0.0; the book specifier is
        # hcp=0, never hcp=-0.
        line = 0.0
    name = (market or "").lower()
    # Excluded Goals: the book specifier is "" and the excluded number
    # is the outcome itself, so "total=<k>" would break the exact
    # name + specifier + outcome booking identity. The same holds
    # for every exact-count market: Goal Bounds, Exact Goals,
    # Multigoals, Goal Range and Odd/Even carry the count in the
    # outcome. Exact Goals variants carry a variant specifier from
    # the book, which the leg builder stamps from the raw row; this
    # helper must never invent a total line for them.
    if any(word in name for word in (
            "excluded", "goal bounds", "exact goals", "multigoals",
            "goal range", "odd/even")):
        return ""
    if "handicap" in name or name == "ah":
        return "hcp=%g" % line
    return "total=%g" % line


def _is_half_total_market(name):
    """True only for a half-TOTAL goals market ("2nd Half - Total",
    "1st Half - Over/Under", ...).

    Option E (3 Dec 2026): the halves leg builder used to accept any
    market with "2nd half" in the name that also contained "total" --
    including "2nd Half - Home Team Total" / "2nd Half - Away Team
    Total" and count markets ("1st Half - Total Corners"). Each such
    market contributed an "H2 Over 0.5" leg priced at the TEAM (or
    count) total's odds but scored on the MATCH-half probability, so
    the team leg's fatter edge won the selection on 76/124 fixtures
    and the story's "2nd Half - Total" pick carried team-total odds
    (1.59-2.30) against the engine's 1.13-1.33 on the same market.
    Only a true half-total market may express H1/H2 Over 0.5 now.
    """
    n = (name or "").lower()
    if "total" not in n and "over/under" not in n:
        return False
    return not any(tok in n for tok in (
        "team", "home", "away", "corner", "booking", "card", "shot",
        "foul", "offside", "clean sheet", "sending off", "goal kick",
        "substitution", "throw-in"))


def _is_both_halves_under_market(name):
    """True only for the "Both Halves Under X.5" market.

    Same Option E mislabelling class as _is_half_total_market: the
    "both halves" bucket also holds "Home/Away To Score In Both
    Halves" and "Home/Away To Win Both Halves" (Yes/No markets whose
    "No" is a team outcome, not the both-halves-under outcome). Only
    the Under market may express "Both Halves Under 1.5 - No".
    """
    n = (name or "").lower()
    if "both halves" not in n or "under" not in n:
        return False
    return not any(tok in n for tok in (
        "team", "home", "away", "score", "win", "gg"))
