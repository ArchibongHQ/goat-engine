#!/usr/bin/env python3
"""Held census: bare lean word, invented magnitude.

On ledger head 4f01a980 two sites give a bare lean word a
magnitude nobody recorded. Restored families map home, over,
yes and positive to raw lean 1.0 and away, under, no and
negative to raw lean minus 1.0, the maximum either way, so
one word earns the full family weight in the decision signal.
Decision sources vote a bare lean at probability 0.62 when no
lean_probability is recorded. A recorded score or recorded
lean probability governs where present, and a malformed
numeric field blocks the restored invented maximum.

This evaluator only names the shape. It changes no behaviour
and grants nothing. Whether a bare lean word should earn no
magnitude, a named smaller magnitude, or keep the maximum is
Peter's rule decision, named in every report and not taken.
"""
import json
import math
import sys

POSITIVE = ("home", "over", "yes", "positive")
NEGATIVE = ("away", "under", "no", "negative")
DECISION_LEANS = ("home", "away", "draw", "over", "under",
                  "yes", "btts_yes")
RULE = ("Peter rule decision: whether a bare lean word earns "
        "no magnitude, a named smaller magnitude, or keeps "
        "the invented maximum is Peter's to rule. "
        "Recommendation: earn nothing until a magnitude is "
        "recorded, because a word alone is direction, "
        "not strength.")


def _grants():
    return {"behaviour_change": False, "merge": False,
            "board": False, "booking": False,
            "delivery": False, "halt_lift": False,
            "closes_issue": False}


def _finite(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _bounded(value):
    text = value if isinstance(value, str) else ""
    return text[:64]


def evaluate(rows):
    report = {"total": 0, "restored_invented_maximum": 0,
              "decision_invented_default": 0, "recorded": 0,
              "blocked_invalid_numeric": 0, "malformed": 0,
              "rows": [], "rule_decision": RULE,
              "grants": _grants()}
    if not isinstance(rows, list):
        report["malformed"] = 1
        return report
    report["total"] = len(rows)
    for row in rows:
        if not isinstance(row, dict) or not isinstance(
                row.get("value"), dict):
            report["malformed"] += 1
            continue
        value = row["value"]
        lean = str(value.get("lean") or value.get(
            "direction") or "").lower()
        entry = {"family": _bounded(row.get("family")),
                 "lean": _bounded(lean),
                 "restored_raw_lean": None,
                 "decision_probability": None,
                 "reading": "none"}
        recorded = None
        invalid = False
        for field in ("score", "lean_score"):
            candidate = value.get(field)
            if candidate is None:
                continue
            number = _finite(candidate)
            if number is None:
                invalid = True
            elif recorded is None:
                recorded = max(-1.0, min(1.0, number))
        if recorded is not None:
            entry["restored_raw_lean"] = recorded
            entry["reading"] = "recorded"
            report["recorded"] += 1
        elif invalid:
            entry["reading"] = "blocked_invalid_numeric"
            report["blocked_invalid_numeric"] += 1
        elif lean in POSITIVE or lean in NEGATIVE:
            entry["restored_raw_lean"] = (
                1.0 if lean in POSITIVE else -1.0)
            entry["reading"] = "invented_maximum"
            report["restored_invented_maximum"] += 1
        if lean in DECISION_LEANS:
            probability = _finite(value.get("lean_probability"))
            if probability is not None and 0 < probability < 1:
                entry["decision_probability"] = probability
                report["recorded"] += 1
                if entry["reading"] == "none":
                    entry["reading"] = "recorded"
            elif not any(isinstance(value.get(key), dict)
                         and value.get(key) for key in (
                             "fair_probs", "probabilities",
                             "probs", "outcome_probs")):
                entry["decision_probability"] = 0.62
                report["decision_invented_default"] += 1
        report["rows"].append(entry)
    return report


def main(argv):
    if len(argv) != 2:
        print("usage: lean_word_held.py ROWS_JSON",
              file=sys.stderr)
        return 2
    try:
        rows = json.loads(argv[1])
    except ValueError:
        print("refused: bad json", file=sys.stderr)
        return 2
    print(json.dumps(evaluate(rows), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
