"""Competition candidate arm for exact goals, odd or even and
winning margin (lane 4377, position 19 slices 7a to 7c).

These three families already price in shadow from the score
grid in shadow_market_pricing. This module adds no second
pricing model. It takes shadow rows and marks each one
competition selectable or refused with a named reason, so
offered equals considered and no row drops silently.

A row is selectable only when it belongs to one of the three
families, carries a priced probability in the open unit
interval, valid offered odds above one, a complete exact
identity triple of market name, specifier and outcome, and a
lawful direction. Banned direction is recomputed through
market_register.is_under_direction, never trusted from the
row flag alone, so exact zero goals stays priced for census
and never selectable while exact two goals competes.

The family proof bar rides on the row as promoted label and
calibration tracking only. It does not block a lawful
selected leg from booking, following the corners precedent
of 16 December 2026 and the all-markets order of 28 December
2026. Register stage move, coverage move and selector wiring
land at each position 19 slot, one family per slot. Until
then nothing here is wired into selection or booking.
"""
import math

from market_register import is_under_direction
import shadow_market_pricing

__all__ = ["FAMILIES", "competition_rows", "selectable_rows",
           "build_competition_rows"]

FAMILIES = ("exact_goals", "odd_even", "winning_margin")


def _refusal(row):
    """Named refusal reason for one shadow row, or None when
    the row may compete. Checks run cheapest first and every
    failure names itself; nothing is guessed or repaired."""
    family = row.get("family")
    if family not in FAMILIES:
        return ("family %r is not in this candidate arm; it "
                "stays with its own position 19 slice"
                % (family,))
    market = row.get("market")
    outcome = row.get("outcome")
    if not isinstance(market, str) or not market.strip() \
            or not isinstance(outcome, str) \
            or not outcome.strip() \
            or not isinstance(row.get("specifier"), str):
        return ("exact identity triple incomplete: market "
                "name, specifier and outcome are all required "
                "before a leg can book reload exact")
    if row.get("banned_direction") or is_under_direction(
            market, outcome, family):
        return ("banned direction: priced for census, never "
                "selectable, pivot and record")
    p = row.get("p")
    if isinstance(p, bool) or not isinstance(p, (int, float)) \
            or not math.isfinite(p) or not 0.0 < p < 1.0:
        return row.get("unpriced_reason") or (
            "no priced probability in the open unit interval; "
            "named unpriced, never invented")
    odds = row.get("odds")
    if isinstance(odds, bool) \
            or not isinstance(odds, (int, float)) \
            or not math.isfinite(odds) or odds <= 1.0:
        return "offered odds missing or not above one"
    return None


def competition_rows(shadow_rows):
    """One census row per input shadow row, in input order.

    Each output row copies the shadow row and adds
    competition_selectable and refusal_reason. Selectable rows
    keep their exact identity triple, probability, odds and
    promotion bar for the selector competition and booking
    reload. Refused rows keep the named reason for the board
    census. Input rows are never mutated or dropped.
    """
    rows = []
    for shadow in shadow_rows or []:
        row = dict(shadow or {})
        reason = _refusal(row)
        row["competition_selectable"] = reason is None
        row["refusal_reason"] = reason
        rows.append(row)
    return rows


def selectable_rows(rows):
    """Only the competition selectable rows from a census."""
    return [r for r in rows or []
            if r.get("competition_selectable")]


def build_competition_rows(event, ft_grid=None, h1_grid=None,
                           h2_grid=None, tensor=None, date=None):
    """Price one fixture shadow rows, then mark competition.

    Pricing stays entirely in shadow_market_pricing, exact
    variant by exact variant. Other shadow families on the
    fixture stay in the census refused by name, so the board
    can prove offered equals considered per fixture.
    """
    shadow = shadow_market_pricing.build_shadow_rows(
        event, ft_grid=ft_grid, h1_grid=h1_grid,
        h2_grid=h2_grid, tensor=tensor, date=date)
    return competition_rows(shadow)
