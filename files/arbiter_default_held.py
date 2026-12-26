"""Held census of Arbiter card picks with no recorded confidence.

The producer card path defaults a missing confidence to a probability
of one half. This held evaluator only names that state on supplied
rows. It never invents a probability, changes Arbiter behaviour, or
grants anything. Whether Arbiter should refuse, name missing, or keep
a default is the owner rule decision.
"""

import json
import math
import sys


def _recorded_probability(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number):
        return None
    if number > 1:
        number /= 100.0
    if not 0 < number < 1:
        return None
    return round(number, 6)


ECHO_LIMIT = 200


def _bound_echo(row, field, value):
    if isinstance(value, str) and len(value) > ECHO_LIMIT:
        row[field] = value[:ECHO_LIMIT]
        row[field + "_full_length"] = len(value)
    elif isinstance(value, (list, dict, tuple)):
        row[field] = None
        row[field + "_full_length"] = len(value)
    else:
        row[field] = value


def _pick_row(event_id, source, pick):
    probability = _recorded_probability(pick.get("confidence"))
    row = {}
    _bound_echo(row, "event_id", event_id)
    row["source"] = source
    _bound_echo(row, "market", pick.get("market"))
    _bound_echo(row, "outcome", pick.get("outcome"))
    row["confidence_state"] = "recorded" if probability is not None \
        else "missing"
    row["probability"] = probability
    row["would_default_to_half"] = probability is None
    return row


def evaluate_rows(rows):
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        event_id = row.get("eventId")
        if row.get("market") and row.get("outcome") and row.get("odds"):
            out.append(_pick_row(event_id, "row", row))
        story = row.get("story_pick")
        if isinstance(story, dict) and story.get("market") \
                and story.get("outcome") and story.get("odds"):
            out.append(_pick_row(event_id, "story_pick", story))
    return {
        "picks": len(out),
        "defaulted": sum(1 for r in out if r["would_default_to_half"]),
        "rows": out,
        "grants": {
            "arbiter_behaviour_change": False,
            "merge": False,
            "board": False,
            "booking": False,
            "delivery": False,
            "halt_lift": False,
            "closes_issue": False,
        },
    }


def main(argv):
    if len(argv) != 2:
        print("usage: arbiter_default_held.py ROWS.json")
        return 2
    with open(argv[1], encoding="utf-8") as handle:
        rows = json.load(handle)
    print(json.dumps(evaluate_rows(rows), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
