"""Substitutions census guard: consider every row, select none.

Lane 4436 counted substitution offered on 0 of 82 fixtures on the
28 December 2026 board, with no usage rate in the engine and the name
lumped into cards_shots_fouls_offsides as record_only. Until one board
day offers the spelling and a bounded count basis is proven, pricing
must not ship. This guard is the interim contract: every offered row is
censused exactly once with its market name, specifier, and outcome
triple preserved, a named reason on every row, and selectable false by
construction. It invents no probability, rate, cap, or spelling.
"""

import math

FAMILY = "substitutions"

# Outcome shapes the guard recognises by name. Recognition is census
# bookkeeping only; it never makes a row selectable.
_KNOWN_OUTCOME_HEADS = ("over", "under", "yes", "no", "exactly")


def _is_valid_cap(cap):
    """A cap is proven only as a positive whole number of substitutions.

    Booleans are refused even though bool is an int subclass, because a
    flag is not a competition rule. No upper bound is assumed here; the
    cap in force is a competition input with provenance, lane 4436.
    """
    return isinstance(cap, int) and not isinstance(cap, bool) and cap > 0


def _is_valid_odds(odds):
    """Offered odds must be a finite number above one to be recorded.

    This is identity hygiene, not an odds gate: valid odds never make a
    guard row selectable, and no floor or ceiling is applied.
    """
    return (isinstance(odds, (int, float))
            and not isinstance(odds, bool)
            and math.isfinite(odds) and odds > 1.0)


def _reason(row, cap):
    """Return the single named census reason for one row.

    Order matters: identity first, then family, then banned direction,
    then spelling, odds, and cap, so the most basic defect is the one
    named. A row passing every check still stops at offered presence
    unproven, which is the guard itself.
    """
    if not isinstance(row, dict):
        return "incomplete_identity"
    name = row.get("market_name")
    outcome = row.get("outcome")
    if not isinstance(name, str) or not name.strip():
        return "incomplete_identity"
    if not isinstance(outcome, str) or not outcome.strip():
        return "incomplete_identity"
    if "specifier" not in row:
        return "incomplete_identity"
    if "substitution" not in name.lower():
        return "not_substitution_family"
    head = outcome.strip().lower().split()[0]
    if head == "under":
        return "banned_direction_under"
    if head == "no":
        return "banned_direction_no"
    if head not in _KNOWN_OUTCOME_HEADS and not head.isdigit():
        return "unknown_outcome_spelling"
    if not _is_valid_odds(row.get("odds")):
        return "invalid_odds"
    if cap is None:
        return "missing_cap_provenance"
    if not _is_valid_cap(cap):
        return "invalid_cap_provenance"
    return "offered_presence_unproven"


def census_substitution_rows(rows, cap=None):
    """Census every row once; selectable is false on every record.

    Inputs: an iterable of offered row dicts carrying market_name,
    specifier, and outcome, plus the competition substitution cap when
    its provenance is proven. Output: one record per input row, in
    input order, exact triple preserved, probability always None.
    Failure behaviour: malformed rows are kept as named refusals, never
    dropped, so offered always equals considered.
    """
    records = []
    for row in rows or []:
        source = row if isinstance(row, dict) else {}
        records.append({
            "family": FAMILY,
            "market_name": source.get("market_name"),
            "specifier": source.get("specifier"),
            "outcome": source.get("outcome"),
            "odds": source.get("odds"),
            "cap": cap if _is_valid_cap(cap) else None,
            "reason": _reason(row, cap),
            "probability": None,
            "selectable": False,
            "selected": False,
            "booked": False,
        })
    return records


def summarise(records):
    """Count a census so offered equals considered is checkable.

    Returns offered, considered, selectable counts and a per-reason
    tally. Selectable is counted from the records, never assumed, so a
    future pricing slice that flips a row shows up here at once.
    """
    by_reason = {}
    for record in records:
        by_reason[record["reason"]] = by_reason.get(record["reason"], 0) + 1
    return {
        "offered": len(records),
        "considered": len(records),
        "selectable": sum(1 for r in records if r["selectable"]),
        "by_reason": by_reason,
    }
