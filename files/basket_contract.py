"""Basket subentry, link and denominator contract.

Purpose: one source for Singles Basket subentry identity, caps,
primary states and board denominators. Inputs are plain leg dicts
and counts. Outputs are plain dicts for emit, booking, dashboard
and frozen receipt. Failure raises ValueError naming row and cap.
Alias subentries count toward cap, expanded denominator and link
instances, and add zero to scoring denominator and booking calls.
"""
from copy import deepcopy
import re

FEATURED_BASKET_ROW = "featured12_singles_basket"
ADOPTED_BASKET_ROW = "singles_basket"
FEATURED_CAP = 8
ADOPTED_CAP = 10
ROW_DENOMINATOR = 63


def _canon_text(value):
    if value is None:
        return None
    return " ".join(str(value).split()).lower()


def _canon_specifier(value):
    text = _canon_text(value)
    if not text:
        return ""
    raw = text.rsplit("=", 1)[-1].strip()
    if not re.fullmatch(r"[+-]?\d+(\.\d+)?", raw):
        return text
    try:
        from decimal import Decimal
        number = Decimal(raw)
    except Exception:
        return text
    if not number.is_finite():
        return None
    return "0" if number == 0 else format(number.normalize(), "f")


def canonical_identity_tuple(values):
    """Canonical (event, market, specifier, outcome) tuple."""
    vals = list(values or [])
    vals += [""] * (4 - len(vals))
    return (_canon_text(vals[0]), _canon_text(vals[1]),
            _canon_specifier(vals[2]), _canon_text(vals[3]))


def leg_identity(leg):
    """Booking identity tuple for one leg, never id alone.

    Alias spellings must agree after trim and case fold. A
    malformed or conflicting part makes the identity incomplete,
    which callers refuse rather than stringify into a new leg.
    """
    leg = leg if isinstance(leg, dict) else {}
    def part(*fields):
        values = []
        for field in fields:
            if field not in leg or leg.get(field) in (None, ""):
                continue
            value = leg.get(field)
            if not isinstance(value, (str, int, float)) or isinstance(value, bool):
                return None
            text = " ".join(str(value).split()).lower()
            if text:
                values.append(text)
        if not values:
            return ""
        return values[0] if all(x == values[0] for x in values) else None
    event = part("event_id", "eventId") if ("event_id" in leg or "eventId" in leg) else part("fixture", "game")
    market = part("market", "market_name", "marketName")
    outcome = part("outcome", "selection")
    specifier = _canon_specifier(part("specifier"))
    if not event or not market or not outcome or specifier is None:
        return ("", "", "", "")
    return (event, market, specifier, outcome)


def _cap_name(row_id):
    return "featured" if str(row_id).startswith("featured") else "adopted"


def subentries(row_id, legs, cap, state="bookable"):
    """Subentry records for one basket row, refusing above cap."""
    legs = list(legs or [])
    if len(legs) > cap:
        raise ValueError(
            "%s basket cap %d exceeded: %d subentries for %s"
            % (_cap_name(row_id), cap, len(legs), row_id))
    out = []
    seen_indexes = set()
    seen_legs = set()
    for pos, leg in enumerate(legs, 1):
        if not isinstance(leg, dict):
            raise ValueError("basket leg must be an object")
        index = leg.get("subentry_index")
        if index is None:
            index = leg.get("subentryIndex")
        if index is None:
            index = pos
        if isinstance(index, bool) or not isinstance(index, int) \
                or index < 1 or index > cap:
            raise ValueError("basket subentry index invalid: %r" % (index,))
        if index in seen_indexes:
            raise ValueError("basket duplicate subentry index: %d" % index)
        seen_indexes.add(index)
        identity = leg_identity(leg)
        if not any(identity):
            raise ValueError("basket leg identity incomplete")
        if identity in seen_legs:
            raise ValueError("basket duplicate leg identity")
        seen_legs.add(identity)
        out.append({
            "row_id": row_id,
            "subentry_id": "%s:%02d" % (row_id, index),
            "subentry_index": index,
            "state": state,
            "legs": [deepcopy(leg)],
            "leg_identity": list(leg_identity(leg)),
            "code": None,
            "sportybet_link": None,
            "alias_target": None,
            "reason": None,
        })
    return out


def denominators(featured_count, adopted_count, booked_claims=0,
                 verified_aliases=0, featured_aliases=0,
                 adopted_aliases=0, featured_exceptions=0,
                 adopted_exceptions=0):
    """Three denominators, never blended, caps enforced."""
    if featured_count > FEATURED_CAP:
        raise ValueError("featured basket cap 8 exceeded: %d"
                         % featured_count)
    if adopted_count > ADOPTED_CAP:
        raise ValueError("adopted basket cap 10 exceeded: %d"
                         % adopted_count)
    if min(featured_count, adopted_count, booked_claims,
           verified_aliases, featured_aliases, adopted_aliases,
           featured_exceptions, adopted_exceptions) < 0:
        raise ValueError("basket denominator count below zero")
    if featured_aliases + featured_exceptions > featured_count \
            or adopted_aliases + adopted_exceptions > adopted_count:
        raise ValueError("basket alias count above subentry count")
    if verified_aliases != featured_aliases + adopted_aliases:
        raise ValueError("basket verified aliases must equal allocated aliases")
    if booked_claims > featured_count + adopted_count \
            - verified_aliases - featured_exceptions - adopted_exceptions:
        raise ValueError("basket booked claims above claim slots")
    if booked_claims + verified_aliases > featured_count + adopted_count:
        raise ValueError("basket link eligible above subentry count")
    return {
        "row_denominator": ROW_DENOMINATOR,
        "expanded_denominator": 61 + max(1, featured_count)
        + max(1, adopted_count),
        "link_eligible_denominator": booked_claims + verified_aliases,
        "featured_subentries": featured_count,
        "adopted_subentries": adopted_count,
        "scoring_denominator_featured": featured_count
        - featured_aliases - featured_exceptions,
        "scoring_denominator_adopted": adopted_count
        - adopted_aliases - adopted_exceptions,
    }


def scoring_denominator(entries):
    """Unique shipped singles only, alias entries excluded."""
    seen = set()
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        state = entry.get("state")
        status = entry.get("status")
        if (state is not None and (not isinstance(state, str)
                or state.strip().lower() != "bookable")) \
                or (status is not None and (not isinstance(status, str)
                or status.strip().lower() not in
                ("booked", "short", "short_shipped"))) \
                or any(entry.get(field) is not None for field in
                       ("alias_target", "alias_of", "aliasTarget",
                        "aliasOf")):
            continue
        code = entry.get("code")
        if isinstance(code, str) \
                and re.fullmatch(r"[A-Z0-9]{6}", code):
            seen.add(code)
    return len(seen)
