"""Correct score and multiscore pricing from the score grid.

Peter directive, 28 December 2026: every offered market is
considered and, when selected and lawful, booked. Correct score
sat record-only, signal only, never a leg, even though it is
the plainest family to price honestly: an exact score is one
cell of the score grid the story selector already builds, a
multiscore combo is the sum of its named cells, and Any Other
Score is the complement of every named cell the book offers.

This module only prices. It does not select, build slips, or
book. Wiring into selection and exact-identity booking stays
with the position 17 and position 19 family slices.

No probability is invented. A score outside the grid refuses by
name instead of pricing as zero. Any Other Score refuses on a
truncated grid, because a complement needs the whole
probability mass and a cut grid has already lost its tail. A
second-half correct score refuses outright: the full-time grid
alone cannot price it without the joint half tensor, and
assuming independence between halves would invent a number.

Exact zero only, such as 0:0, is Under direction in exact
clothing and refuses, reusing the register judge so this
module can never disagree with it. A combo naming 0:0 beside
another score is not exact zero only and stays lawful, exactly
as the register already rules.
"""
import math
import re

from market_register import is_under_direction

__all__ = ["parse_correct_score_outcome", "price_correct_score",
           "price_offered_correct_scores"]

_ANY_OTHER = ("any other score", "any other", "other score")
_SCORE = re.compile(r"^(\d{1,2})\s*[:\-]\s*(\d{1,2})$")
_SEPARATOR = re.compile(r"\s*(?:,|/|\bor\b)\s*", re.IGNORECASE)
# A grid whose mass falls short of this has lost its tail to a
# goals cap, so a complement price would quietly absorb the
# missing tail into Any Other Score.
_FULL_MASS = 0.999


def parse_correct_score_outcome(outcome):
    """Parse one offered outcome into its exact scores.

    Returns a frozenset of (home, away) goal pairs for an exact
    score or a multiscore combo, the string "any_other" for an
    Any Other Score outcome, or None when the text does not
    parse as either. One unparseable part poisons the whole
    combo: pricing the parts that parsed would price a
    different market from the one offered.
    """
    label = " ".join(str(outcome or "").strip().lower().split())
    if not label:
        return None
    if label in _ANY_OTHER:
        return "any_other"
    scores = set()
    for part in _SEPARATOR.split(label):
        part = part.strip()
        if part in ("nil-nil", "nil nil"):
            scores.add((0, 0))
            continue
        match = _SCORE.match(part)
        if not match:
            return None
        scores.add((int(match.group(1)), int(match.group(2))))
    return frozenset(scores) if scores else None


def _grid_cells(grid):
    """Normalise a score grid to {(home, away): probability}.

    Accepts a mapping keyed by (home, away) pairs or nested
    sequences indexed [home][away]. Returns None when the grid
    is absent, empty, or carries a probability that is not a
    finite number in range, because pricing from a corrupt grid
    would launder the corruption into a pick.
    """
    if not grid:
        return None
    cells = {}
    try:
        if hasattr(grid, "items"):
            items = [(tuple(key), value) for key, value in grid.items()]
        else:
            items = [((home, away), value)
                     for home, row in enumerate(grid)
                     for away, value in enumerate(row)]
        for (home, away), value in items:
            prob = float(value)
            if not math.isfinite(prob) or prob < 0.0 or prob > 1.0:
                return None
            cells[(int(home), int(away))] = prob
    except (TypeError, ValueError):
        return None
    return cells or None


def _period(market):
    """Which score grid a correct score market settles on."""
    name = " ".join(str(market or "").strip().lower().split())
    if "2nd half" in name or "second half" in name:
        return "h2"
    if "1st half" in name or "first half" in name or \
            name.startswith("ht "):
        return "h1"
    return "ft"


def _refused(market, outcome, reason):
    """One named refusal row. A refusal is a result, not a drop."""
    return {"market": market, "outcome": outcome, "priced": False,
            "probability": None, "reason": reason, "scores": None}


def price_correct_score(market, outcome, ft_grid, h1_grid=None,
                        offered_scores=None):
    """Price one correct score or multiscore outcome.

    Inputs: the offered market and outcome text, the full-time
    score grid, the first-half grid when the market is a
    first-half market, and offered_scores, the set of exact
    scores the book names beside Any Other Score, which that
    outcome needs before its complement means anything.

    Returns a row dict. Priced rows carry the probability and
    the exact scores priced. Refused rows carry probability
    None and a named reason: banned_direction, unparseable,
    no_basis, outside_grid, truncated_grid, or
    offered_scores_missing. Nothing raises on bad input; a
    corrupt grid refuses as no_basis.
    """
    if is_under_direction(market, outcome):
        return _refused(market, outcome, "banned_direction")
    parsed = parse_correct_score_outcome(outcome)
    if parsed is None:
        return _refused(market, outcome, "unparseable")
    period = _period(market)
    if period == "h2":
        # Needs the joint half tensor, never the full-time grid.
        return _refused(market, outcome, "no_basis")
    cells = _grid_cells(h1_grid if period == "h1" else ft_grid)
    if cells is None:
        return _refused(market, outcome, "no_basis")
    if parsed == "any_other":
        if not offered_scores:
            return _refused(market, outcome,
                            "offered_scores_missing")
        if sum(cells.values()) < _FULL_MASS:
            return _refused(market, outcome, "truncated_grid")
        named = set()
        for score in offered_scores:
            pair = parse_correct_score_outcome(
                "%d:%d" % tuple(score)) \
                if not isinstance(score, str) \
                else parse_correct_score_outcome(score)
            if pair and pair != "any_other":
                named |= pair
        if any(score not in cells for score in named):
            return _refused(market, outcome, "outside_grid")
        probability = 1.0 - sum(cells[score] for score in named)
        return {"market": market, "outcome": outcome,
                "priced": True, "probability": probability,
                "reason": None, "scores": None}
    if any(score not in cells for score in parsed):
        return _refused(market, outcome, "outside_grid")
    return {"market": market, "outcome": outcome, "priced": True,
            "probability": sum(cells[score] for score in parsed),
            "reason": None, "scores": sorted(parsed)}


def price_offered_correct_scores(market, outcomes, ft_grid,
                                 h1_grid=None):
    """Price every offered outcome of one market, census kept.

    Returns {"rows": [...], "offered": n, "priced": n,
    "refused": n} with offered always equal to priced plus
    refused, so no offered outcome can drop silently. The
    exact scores named across the offered outcomes are derived
    here and handed to Any Other Score, which is the only
    outcome that needs them.
    """
    outcomes = list(outcomes or [])
    named = set()
    for outcome in outcomes:
        parsed = parse_correct_score_outcome(outcome)
        if parsed and parsed != "any_other":
            named |= parsed
    rows = [price_correct_score(market, outcome, ft_grid,
                                h1_grid=h1_grid,
                                offered_scores=named)
            for outcome in outcomes]
    priced = sum(1 for row in rows if row["priced"])
    return {"rows": rows, "offered": len(rows), "priced": priced,
            "refused": len(rows) - priced}
