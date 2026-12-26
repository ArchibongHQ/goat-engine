#!/usr/bin/env python3
"""Held census: bare lean word, invented magnitude.

On ledger head 4f01a980 two sites give a bare lean word a
magnitude nobody recorded. Restored families map home, over,
yes and positive to raw lean 1.0 and away, under, no and
negative to raw lean minus 1.0, the maximum either way, so
one word earns the full family weight in the decision signal.
Decision sources vote a bare lean at probability 0.62 when no
lean_probability is recorded and no probs source suppresses
the lean vote. The census mirrors the live probability
parser exactly, including its percent reading where 71 reads
0.71, and names the huge integer overflow shape live code
crashes on. Percent voting itself stays Peter's rule
decision. A recorded score or recorded lean probability
governs where present, and a malformed numeric field blocks
the restored invented maximum. Recorded counts rows once;
recorded_readings keeps the per reading count beside it.
Only status present rows in the six decision families count,
mirroring live filtering. Other rows name filtered_status or
filtered_family and count no reading.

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
DECISION_FAMILIES = ("betfair_exchange", "live_odds_consensus",
                     "perplexity_platform_predictions",
                     "fixture_intel_panel", "google_ai_mode",
                     "gemini_odds_gap_fill")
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


def _live_prob(value):
    """Mirror decision_sources._prob, naming its overflow.

    Live code divides a number above 1 through 100 by 100, so
    71 and string 71 read 0.71. A huge integer raises
    OverflowError there because only TypeError and ValueError
    are caught. This census names that shape, never crashes.
    """
    try:
        number = float(value)
    except OverflowError:
        return None, True
    except (TypeError, ValueError):
        return None, False
    if number > 1.0 and number <= 100.0:
        number = number / 100.0
    if 0.0 < number < 1.0:
        return number, False
    return None, False


def _live_probs(value):
    """Mirror every live probs source that suppresses a lean.

    Returns the probs keys live code would hold and whether
    any source carries the huge integer overflow shape.
    """
    probs = {}
    overflow = False
    for key in ("fair_probs", "probabilities", "probs",
                "outcome_probs"):
        if isinstance(value.get(key), dict):
            probs.update(value[key])
    odds_map = value.get("odds_by_outcome") or value.get(
        "book_odds") or value.get("exchange_odds")
    if isinstance(odds_map, dict):
        inverse = {}
        for outcome, odds in odds_map.items():
            try:
                price = float(odds)
            except OverflowError:
                overflow = True
                continue
            except (TypeError, ValueError):
                continue
            if price > 1.0:
                inverse[str(outcome)] = 1.0 / price
        total = sum(inverse.values())
        if inverse and total > 0:
            probs.update(inverse)
    single, bad = _live_prob(value.get("probability", value.get(
        "prob", value.get("estimated_probability"))))
    overflow = overflow or bad
    if single is not None and value.get("outcome"):
        probs[str(value["outcome"])] = single
    estimate, bad = _live_prob(
        value.get("odds_estimate_probability"))
    overflow = overflow or bad
    if estimate is not None and value.get("outcome"):
        probs[str(value["outcome"])] = estimate
    for probability in list(probs.values()):
        _, bad = _live_prob(probability)
        overflow = overflow or bad
    return probs, overflow


def _bounded(value):
    text = value if isinstance(value, str) else ""
    return text[:64]


def evaluate(rows):
    report = {"total": 0, "restored_invented_maximum": 0,
              "decision_invented_default": 0,
              "decision_overflow": 0, "recorded": 0,
              "recorded_rows": 0, "recorded_readings": 0,
              "blocked_invalid_numeric": 0, "malformed": 0,
              "filtered": 0, "filtered_status": 0,
              "filtered_family": 0,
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
                 "decision_reading": "none",
                 "reading": "none"}
        if row.get("status") != "present":
            entry["filter"] = "filtered_status"
            report["filtered"] += 1
            report["filtered_status"] += 1
            report["rows"].append(entry)
            continue
        if row.get("family") not in DECISION_FAMILIES:
            entry["filter"] = "filtered_family"
            report["filtered"] += 1
            report["filtered_family"] += 1
            report["rows"].append(entry)
            continue
        recorded = None
        row_recorded = False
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
            report["recorded_readings"] += 1
            row_recorded = True
        elif invalid:
            entry["reading"] = "blocked_invalid_numeric"
            report["blocked_invalid_numeric"] += 1
        elif lean in POSITIVE or lean in NEGATIVE:
            entry["restored_raw_lean"] = (
                1.0 if lean in POSITIVE else -1.0)
            entry["reading"] = "invented_maximum"
            report["restored_invented_maximum"] += 1
        probability, lean_overflow = _live_prob(
            value.get("lean_probability"))
        probs, probs_overflow = _live_probs(value)
        if lean_overflow or probs_overflow:
            entry["decision_reading"] = "overflow"
            report["decision_overflow"] += 1
        elif lean in DECISION_LEANS and probs:
            entry["decision_reading"] = "suppressed_by_probs"
        elif lean in DECISION_LEANS:
            if probability is not None:
                entry["decision_probability"] = probability
                entry["decision_reading"] = "recorded"
                report["recorded_readings"] += 1
                row_recorded = True
                if entry["reading"] == "none":
                    entry["reading"] = "recorded"
            else:
                entry["decision_probability"] = 0.62
                entry["decision_reading"] = "invented_default"
                report["decision_invented_default"] += 1
        if row_recorded:
            report["recorded"] += 1
            report["recorded_rows"] += 1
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
