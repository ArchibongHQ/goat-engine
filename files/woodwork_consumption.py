"""Woodwork season average consumption reader, lane 4438.

The shots_hit_woodwork family already arrives in enrichment: the
ignored uniqueteamstats families are distilled into
uniqueteamstats_extra with avg, total and matches per side. Arrival
was never consumption, because no pricing input read that block.
This reader is that consumer. It emits one lane 4430 pricing input
row per fixture where both sides carry a usable season average, and
a census proving present against consumed with every refusal named.

League mean and shrinkage are measured inputs owed elsewhere. They
stay None here so pricing refuses by name until they are measured.
Nothing in this module prices, selects or books anything.
"""

import math

SOURCE_PATH = "distill_additions.uniqueteamstats_extra.shots_hit_woodwork"
MIN_MATCHES = 5


def _side_value(event, side):
    """Read one side distilled woodwork block, or None when absent.

    Input is one enrichment event dict. Output is the raw block dict
    or None. Malformed shapes read as absent, never as a guessed zero.
    """
    try:
        extra = event["enrichment"]["distill_additions"][
            "uniqueteamstats_extra"]
        block = (extra.get(side) or {}).get("shots_hit_woodwork")
    except (KeyError, TypeError, AttributeError):
        return None
    return block if isinstance(block, dict) else None


def _side_refusal(side, block):
    """Name why one side cannot be consumed, or return None.

    Failure behaviour is refusal by name. A missing block, a boolean
    or non-numeric average, a non-finite or negative average, and a
    missing or non-integer match count each refuse separately.
    """
    if block is None:
        return side + "_not_publicly_available"
    avg = block.get("avg")
    if avg is None:
        return side + "_not_publicly_available"
    if isinstance(avg, bool) or not isinstance(avg, (int, float)):
        return side + "_avg_not_number"
    if not math.isfinite(avg):
        return side + "_avg_not_finite"
    if avg < 0:
        return side + "_avg_negative"
    matches = block.get("matches")
    if matches is None:
        return side + "_matches_missing"
    if isinstance(matches, bool) or not isinstance(matches, int):
        return side + "_matches_not_integer"
    if matches < 0:
        return side + "_matches_negative"
    return None


def extract_woodwork_inputs(events):
    """Extract pricing inputs and a consumption census from events.

    Input is a list of enrichment event dicts. Output carries inputs
    in the lane 4430 shape with league_mean and shrinkage_matches
    left None, refusals naming every non-consumed fixture by index,
    and census counts with the fixture denominator. Every fixture is
    accounted for exactly once across inputs and refusals.
    """
    inputs = []
    refusals = []
    home_present = 0
    away_present = 0
    both_present = 0
    for index, event in enumerate(events):
        home = _side_value(event, "home")
        away = _side_value(event, "away")
        if home is not None:
            home_present += 1
        if away is not None:
            away_present += 1
        if home is not None and away is not None:
            both_present += 1
        reason = _side_refusal("home", home) or _side_refusal("away", away)
        if reason is not None:
            refusals.append({"fixture_index": index, "reason": reason})
            continue
        inputs.append({
            "fixture_index": index,
            "home_avg": float(home["avg"]),
            "home_matches": home["matches"],
            "away_avg": float(away["avg"]),
            "away_matches": away["matches"],
            "league_mean": None,
            "shrinkage_matches": None,
            "provenance": SOURCE_PATH,
            "thin_sample": (home["matches"] < MIN_MATCHES
                            or away["matches"] < MIN_MATCHES),
        })
    return {
        "inputs": inputs,
        "refusals": refusals,
        "census": {
            "fixtures": len(events),
            "home_present": home_present,
            "away_present": away_present,
            "both_present": both_present,
            "consumed": len(inputs),
        },
    }
