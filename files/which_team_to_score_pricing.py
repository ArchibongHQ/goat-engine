"""Which team to score pricing candidate, slice 7d.

Purpose: price the four offered outcomes of the Which Team To
Score market from the full-time score grid the story selector
already builds, and emit one candidate row per offered outcome
so offered equals considered by construction.

The four outcomes partition the grid: None is 0-0 only, Only
Home is home scored and away blank, Only Away is the mirror,
Both teams is both scored. None is priced for census and never
selectable, because it is the Under direction in exact clothing
and the ban judge in market_register already rules it banned.
Only Home and Only Away are lawful: each needs one side blank,
which is not GG-No, because GG-No also wins when both sides
blank. Both teams is the GG-Yes side.

A truncated grid keeps its shortfall visible as partition
residual. Probabilities are never renormalised, because
renormalising would invent where the missing tail mass sits.
Unknown outcome spellings and bad offered odds are named on
the row and never selectable. No odds ceiling, floor or
odds-derived selection lives here: a lawful priced row is
selectable whatever its price, and losing the story competition
later is evaluated not selected, not exclusion.

This module wires nothing into the selector by itself. Register
stage, coverage family and selector wiring move together at
the slice 7d landing slot, after slice 7c, inside position 19.
"""
import math

from market_register import is_under_direction

__all__ = ["OUTCOMES", "price_grid", "candidate_rows", "settle"]

OUTCOMES = ("None", "Only Home", "Only Away", "Both teams")

_FAMILY = "which_team_to_score"


def _cell_wins(outcome, home, away):
    """True or False for one outcome at one score, else None.

    Inputs: outcome spelling as offered, home and away goals.
    Output: bool for the four known spellings, None for any
    other spelling, because its semantics are not proven here.
    """
    label = (outcome or "").strip().lower()
    return {"none": home == 0 and away == 0,
            "only home": home > 0 and away == 0,
            "only away": away > 0 and home == 0,
            "both teams": home > 0 and away > 0}.get(label)


def price_grid(grid):
    """Outcome probabilities as grid cell sums, plus grid mass.

    Input: grid rows indexed by home goals, cells by away
    goals, each cell a probability. Output: dict with the four
    outcome probabilities, grid_mass and partition_residual.
    Failure: ValueError naming the defect for an absent, empty,
    non-numeric, boolean, negative or non-finite grid, because
    pricing from a corrupt grid would invent probabilities.
    """
    if not grid:
        raise ValueError("score grid not supplied")
    totals = {name: 0.0 for name in OUTCOMES}
    mass = 0.0
    for home, row in enumerate(grid):
        if not row:
            raise ValueError("score grid row %d is empty" % home)
        for away, cell in enumerate(row):
            if isinstance(cell, bool) \
                    or not isinstance(cell, (int, float)) \
                    or not math.isfinite(cell) or cell < 0:
                raise ValueError(
                    "score grid cell (%d, %d) is not a lawful "
                    "probability: %r" % (home, away, cell))
            mass += cell
            for name in OUTCOMES:
                if _cell_wins(name, home, away):
                    totals[name] += cell
    totals["grid_mass"] = mass
    totals["partition_residual"] = 1.0 - mass
    return totals


def candidate_rows(market, specifier, offered, grid):
    """One candidate row per offered outcome, priced or named.

    Inputs: market name and specifier exactly as offered,
    offered mapping outcome spelling to offered odds, and the
    full-time score grid or None. Output: list of rows carrying
    the exact triple, family, model probability or named
    unpriced reason, banned direction flag and selectable.
    Failure behaviour: nothing raises for bad offered data;
    every defect is named on its row and selectable stays
    False, so no offered outcome is silently dropped.
    """
    try:
        priced = price_grid(grid)
        grid_reason = None
    except ValueError as exc:
        priced = None
        grid_reason = "full-time score grid not supplied: %s" % exc
    rows = []
    for outcome, odds in (offered or {}).items():
        outcome = str(outcome).strip()
        known = _cell_wins(outcome, 1, 1) is not None
        banned = is_under_direction(market, outcome, _FAMILY)
        p = None
        reason = None
        if not known:
            reason = ("outcome semantics not proven for exact "
                      "variant %r; named unpriced, never guessed"
                      % outcome)
        elif priced is None:
            reason = grid_reason
        else:
            canonical = {name.lower(): name for name in OUTCOMES}
            p = priced[canonical[outcome.lower()]]
        if isinstance(odds, bool) \
                or not isinstance(odds, (int, float)) \
                or not math.isfinite(odds) or odds <= 1.0:
            # Bad price never hides the model probability, and
            # never makes a row selectable.
            reason = reason or "bad offered odds: %r" % (odds,)
            selectable = False
        else:
            selectable = p is not None and not banned
        rows.append({
            "market": market,
            "specifier": specifier or "",
            "outcome": outcome,
            "family": _FAMILY,
            "odds": odds,
            "p": round(p, 6) if p is not None else None,
            "banned_direction": banned,
            "selectable": selectable,
            "unpriced_reason": reason,
            "grid_mass": (round(priced["grid_mass"], 6)
                          if priced is not None else None),
            "partition_residual": (
                round(priced["partition_residual"], 6)
                if priced is not None else None),
        })
    return rows


def settle(outcome, ft_home, ft_away):
    """Grade one outcome from the full-time score.

    Output: True or False for the four known spellings, None
    for an unknown spelling or an absent score, never a
    guessed grade.
    """
    if ft_home is None or ft_away is None:
        return None
    return _cell_wins(outcome, ft_home, ft_away)
