"""Exact-identity gate for Oracle specials and all-markets legs.

Purpose: a selected special (shots, shots on target, player shots,
fouls, offsides, cards, correct score, combos) may book only when its
market name, specifier and outcome match exactly one offered leg.
Missing, ambiguous, incomplete or banned legs refuse by name, and a
combo with any refused leg refuses whole, never partially. This module
never swaps a leg and never edits supplied Oracle code; it is plumbing
between native slip legs and the existing booking journal identity.
"""
from oracle_native_slips import banned_direction

__all__ = ["resolve_special_leg", "resolve_special_slip"]


def _triple(row):
    """Return the exact identity triple for a leg or offered row.

    Inputs: dict with book_as, or flat market/specifier/outcome keys.
    Output: (market_name, specifier, selection_desc) strings, or None
    when market or outcome is absent. Specifier may lawfully be empty.
    """
    if not isinstance(row, dict):
        return None
    book = row.get("book_as") if isinstance(row.get("book_as"), dict) else row
    market = book.get("market_name") or book.get("market")
    outcome = book.get("selection_desc") or book.get("outcome")
    specifier = book.get("specifier") or ""
    if not market or not outcome:
        return None
    return (str(market), str(specifier), str(outcome))


def resolve_special_leg(leg, offered):
    """Resolve one selected leg against offered legs by exact triple.

    Inputs: selected leg dict, iterable of offered leg dicts.
    Output: dict ok True with identity, or ok False with named reason
    incomplete_identity, banned_direction, not_offered or ambiguous.
    Failure behaviour: refuses, never substitutes another leg.
    """
    identity = _triple(leg)
    if identity is None:
        return {"ok": False, "reason": "incomplete_identity", "leg": leg}
    market, specifier, outcome = identity
    if banned_direction(market, outcome, specifier):
        return {"ok": False, "reason": "banned_direction", "identity": identity}
    matches = [row for row in offered if _triple(row) == identity]
    if not matches:
        return {"ok": False, "reason": "not_offered", "identity": identity}
    if len(matches) > 1:
        return {"ok": False, "reason": "ambiguous", "identity": identity}
    return {"ok": True, "identity": identity}


def resolve_special_slip(legs, offered):
    """Resolve every leg of a specials slip, all or nothing.

    Inputs: selected legs, offered legs.
    Output: ok True with identities in leg order, or ok False with
    reason partial_combo_refused and one exception per refused leg.
    """
    offered = list(offered)
    results = [resolve_special_leg(leg, offered) for leg in legs]
    exceptions = [r for r in results if not r["ok"]]
    if exceptions:
        return {"ok": False, "reason": "partial_combo_refused",
                "exceptions": exceptions}
    return {"ok": True, "identities": [r["identity"] for r in results]}
