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


ECHO_BOUND = 200


def _echo(record, name, value):
    if isinstance(value, str):
        if len(value) > ECHO_BOUND:
            record[name] = value[:ECHO_BOUND]
            record[name + "_full_length"] = len(value)
        else:
            record[name] = value
    elif value is None:
        record[name] = None
    else:
        record[name] = ""
        try:
            record[name + "_full_length"] = len(value)
        except TypeError:
            record[name + "_full_length"] = 0


def census_probability_shapes(rows):
    out = []
    counts = {}
    refused = None
    if isinstance(rows, str):
        refused = "rows_string"
    elif not isinstance(rows, list):
        refused = "rows_not_list"
    for row in rows if refused is None else []:
        row = row if isinstance(row, dict) else {}
        value = row.get("value")
        shape = _shape(value)
        parsed = _prob(value) if shape != "refused" else None
        counts[shape] = counts.get(shape, 0) + 1
        record = {}
        _echo(record, "family", row.get("family"))
        _echo(record, "field", row.get("field"))
        record.update({
            "shape": shape,
            "parsed": parsed,
            "would_vote": parsed is not None,
        })
        out.append(record)
    report = {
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
    if refused is not None:
        report["input_refused"] = refused
    return report


def main(argv):
    if len(argv) != 2:
        print("refused: usage percent_probability_held.py <rows.json>",
              file=sys.stderr)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as handle:
            rows = json.load(handle)
    except (OSError, UnicodeDecodeError):
        print("refused: unreadable_input", file=sys.stderr)
        return 2
    except json.JSONDecodeError:
        print("refused: invalid_json", file=sys.stderr)
        return 2
    report = census_probability_shapes(rows)
    if "input_refused" in report:
        print("refused: " + report["input_refused"], file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
