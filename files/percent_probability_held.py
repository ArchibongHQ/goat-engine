#!/usr/bin/env python3
"""Held census of probability scale shapes. Grants nothing.

The vote parser in decision_sources reads a fraction in (0, 1) as
itself and a number in (1, 100) as a percent, dividing by 100.
Strings parse the same way. So 71, "71" and 0.71 all vote at
0.71, while an odds-shaped 1.5 votes at 0.015 and "71%" refuses.
Whether percent and string shapes should keep voting, or only a
recorded fraction should vote, is Peter's rule decision. This
evaluator names each shape and changes no voting behaviour.
"""
import json
import sys

try:
    from decision_sources import _prob
except ImportError:  # package import shape
    from files.decision_sources import _prob


def _shape(value):
    if isinstance(value, bool) or value is None:
        return "refused"
    if isinstance(value, str):
        parsed = _prob(value)
        if parsed is None:
            return "refused"
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return "refused"
        return "string_percent" if number > 1.0 else "string_fraction"
    if isinstance(value, (int, float)):
        parsed = _prob(value)
        if parsed is None:
            return "refused"
        if value < 1.0:
            return "fraction"
        # A small number above 1 is odds-shaped as often as it is
        # a tiny percent. 1.5 votes at 0.015 today.
        if value <= 10.0:
            return "ambiguous_small_number"
        return "percent_number"
    return "refused"


def census_probability_shapes(rows):
    out = []
    counts = {}
    for row in rows or []:
        row = row if isinstance(row, dict) else {}
        value = row.get("value")
        shape = _shape(value)
        parsed = _prob(value) if shape != "refused" else None
        counts[shape] = counts.get(shape, 0) + 1
        out.append({
            "family": row.get("family"),
            "field": row.get("field"),
            "shape": shape,
            "parsed": parsed,
            "would_vote": parsed is not None,
        })
    return {
        "rows": out,
        "counts": counts,
        "rule_decision": (
            "Peter decides whether percent and string probability "
            "shapes keep voting beside recorded fractions, and "
            "whether a small number above 1 is a percent or a "
            "refused odds-shaped value."),
        "grants": {
            "behaviour_change": False,
            "merge": False,
            "board": False,
            "booking": False,
            "delivery": False,
            "halt_lift": False,
            "closes_issue": False,
        },
    }


if __name__ == "__main__":
    rows = json.load(open(sys.argv[1])) if len(sys.argv) > 1 else []
    print(json.dumps(census_probability_shapes(rows), indent=2))
