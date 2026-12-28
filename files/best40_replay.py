"""Best 40 replay proof, slice 5, Peter 28 Dec 2026.

Rebuilds the five Best 40 categories from a frozen arbiter
record exactly as recorded and returns the census lane 4659
bound: pools, agreement identities, combined refill outcome,
each category leg count and shortfall reason, and identical
leg set pairs. Replay books nothing: there is no booking call
in this module, no code is minted, and no link is built.

The frozen 28 December 2026 record predates slice 1, so its
Oracle cards carry odds and probability but no rank fields.
Those Oracle legs replay as unrankable and excluded with the
reason named, never ranked on probability. A later frozen
record carrying slice 1 engine legs, or rank fields on the
Oracle card core, replays ranked through the same path.
Nothing is invented for a missing field, and a malformed
frozen row counts as malformed in the builder census instead
of crashing or becoming a leg.
"""
import best40_builder

CATEGORIES = best40_builder.CATEGORIES
COMPARISONS = ("lottery_ticket", "stats_best_40")


def _is_number(value):
    return (isinstance(value, (int, float))
            and not isinstance(value, bool)
            and value == value and abs(float(value)) != float("inf"))


def _card_leg(card, fixture):
    """One engine leg from a frozen card, or None for no pick.

    Identity, odds and probability come from the card exactly
    as frozen. Oracle rank fields are read only where the
    frozen core actually carries them under their slice 1
    names; a string data tier such as full or thin is not the
    numeric rank tier and is never converted into one.
    """
    if not isinstance(card, dict) or card.get("decision") != "pick":
        return None
    leg = card.get("leg")
    if not isinstance(leg, dict) or not leg.get("market_name") \
            or not leg.get("outcome") or not fixture.get("event_id"):
        return None
    out = {
        "engine": card.get("engine"),
        "event_id": str(fixture.get("event_id")),
        "market": leg.get("market_name"),
        "specifier": leg.get("specifier") or "",
        "outcome": leg.get("outcome"),
        "odds": card.get("odds"),
        "probability": card.get("probability"),
        "kickoff": fixture.get("kickoff"),
        "booking_identity_fault": card.get("booking_identity_fault"),
    }
    if card.get("engine") == "oracle":
        core = card.get("core") if isinstance(card.get("core"), dict) \
            else {}
        rank = {
            "data_tier": core.get("oracle_data_tier"),
            "story_family": core.get("oracle_story_family")
            or core.get("story_code"),
            "story_strength": core.get("oracle_story_strength"),
            "p_stats": core.get("oracle_p_stats"),
            "delta_p": core.get("oracle_delta_p"),
        }
        # Only real recorded values travel. A missing field
        # stays missing so the builder names the leg
        # unrankable instead of ranking a guessed number.
        out.update({name: value for name, value in rank.items()
                    if value is not None
                    and (name == "story_family" or _is_number(value))})
    return out


def _fixture_legs(fixture):
    """Per fixture engine legs in the slice 3 builder shape.

    A slice 1 engine_legs record, where a later frozen board
    carries one, is used as recorded. Otherwise the frozen
    engine cards are read. Agreement stamped and strong flags
    come from the fixture record, never recomputed here.
    """
    persisted = fixture.get("engine_legs")
    if isinstance(persisted, dict) and (
            "goat" in persisted or "oracle" in persisted):
        return {
            "goat": persisted.get("goat"),
            "oracle": persisted.get("oracle"),
            "agreement": persisted.get("agreement")
            if isinstance(persisted.get("agreement"), dict) else {},
        }
    record = fixture.get("record") \
        if isinstance(fixture.get("record"), dict) else {}
    return {
        "goat": _card_leg(fixture.get("goat_card"), fixture),
        "oracle": _card_leg(fixture.get("oracle_card"), fixture),
        "agreement": {
            "stamped": record.get("agreement_case") is True,
            "strong": record.get("strong_agreement") is True,
        },
    }


def _identity_set(legs):
    """Leg identity set from leg dicts or identity rows."""
    identities = set()
    for leg in legs or []:
        if isinstance(leg, dict):
            event = leg.get("event_id") or leg.get("eventId")
            if event and leg.get("market") and leg.get("outcome"):
                identities.add((str(event), leg.get("market"),
                                leg.get("specifier") or "",
                                leg.get("outcome")))
        elif isinstance(leg, (list, tuple)) and len(leg) == 4:
            identities.add((str(leg[0]), leg[1], leg[2] or "", leg[3]))
    return identities


def _comparison_sets(record, supplied):
    """Lottery and Stats leg sets, absent named never guessed.

    A supplied set wins. Otherwise a lottery_ticket slip in
    the frozen record supplies the Lottery set. Stats Best 40
    is an Oracle native category held outside this record, so
    without a supplied set it reads absent by name.
    """
    sets = {}
    supplied = supplied if isinstance(supplied, dict) else {}
    for name in COMPARISONS:
        if name in supplied:
            sets[name] = _identity_set(supplied[name])
    if "lottery_ticket" not in sets:
        slips = record.get("slips")
        if isinstance(slips, list):
            for slip in slips:
                if isinstance(slip, dict) \
                        and slip.get("key") == "lottery_ticket":
                    sets["lottery_ticket"] = _identity_set(
                        slip.get("legs"))
                    break
    return sets


def replay_best40(record, comparison_sets=None):
    """Replay the five Best 40 categories on a frozen record.

    Inputs: the frozen arbiter record dict with fixtures and
    final_picks, and optional comparison leg sets keyed
    lottery_ticket and stats_best_40. Returns the census
    record described in the module header. Malformed input
    replays as empty categories with the census naming why;
    it never raises on shape and never books a code.
    """
    record = record if isinstance(record, dict) else {}
    fixtures = [row for row in record.get("fixtures") or []
                if isinstance(row, dict)]
    finals = [row for row in record.get("final_picks") or []
              if isinstance(row, dict)]
    engine_legs = [_fixture_legs(fixture) for fixture in fixtures]
    built = best40_builder.build_best40(engine_legs, finals)

    categories = {}
    for name in CATEGORIES:
        row = built[name]
        categories[name] = {
            "legs": len(row["legs"]),
            "qualified": row["qualified"],
            "census": row["census"],
            "shortfall": row["shortfall"],
            "notes": row["notes"],
            "leg_identities": [list(identity) for identity
                               in row["leg_identities"]],
        }

    agreement_legs = built["agreement_best_40"]["legs"]
    agreement = {
        "exact": built["agreement_best_40"]["census"]["exact"],
        "stamped": sum(1 for leg in agreement_legs
                       if leg.get("agreement_stamped")),
        "near_excluded": built["agreement_best_40"]["census"][
            "near_excluded"],
        "identities": [{
            "event_id": leg["event_id"],
            "market": leg["market"],
            "specifier": leg["specifier"],
            "outcome": leg["outcome"],
            "goat_probability": leg["goat_probability"],
            "oracle_probability": leg["oracle_probability"],
            "gap": leg["agreement_gap"],
            "stamped": leg["agreement_stamped"],
            "strong": leg["agreement_strong"],
        } for leg in agreement_legs],
    }

    sets = {name: set(built[name]["leg_identities"])
            for name in CATEGORIES}
    comparisons = {}
    identical_pairs = []
    names = list(CATEGORIES)
    for index, first in enumerate(names):
        for second in names[index + 1:]:
            if sets[first] and sets[first] == sets[second]:
                identical_pairs.append([first, second])
    supplied = _comparison_sets(record, comparison_sets)
    for name in COMPARISONS:
        if name not in supplied:
            comparisons[name] = {"state": "absent",
                                 "identical_to": [],
                                 "overlap": {}}
            continue
        identical_to = [category for category in CATEGORIES
                        if sets[category]
                        and sets[category] == supplied[name]]
        comparisons[name] = {
            "state": "compared",
            "identical": bool(identical_to),
            "identical_to": identical_to,
            "overlap": {category: len(sets[category] & supplied[name])
                        for category in CATEGORIES},
        }
        for category in identical_to:
            identical_pairs.append([category, name])

    return {
        "schema": "best40-replay-v1",
        "fixtures": len(fixtures),
        "pools": {
            "goat": sum(1 for row in engine_legs if row["goat"]),
            "oracle": sum(1 for row in engine_legs if row["oracle"]),
            "oracle_no_bet": sum(1 for row in engine_legs
                                 if not row["oracle"]),
            "arbiter_finals": len(finals),
        },
        "agreement": agreement,
        "combined": built["oracle_goat_best_40"]["census"],
        "categories": categories,
        "comparisons": comparisons,
        "identical_pairs": identical_pairs,
        "codes_booked": 0,
    }
