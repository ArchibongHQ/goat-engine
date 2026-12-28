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
of crashing or becoming a leg. A frozen record is one row
per fixture and one final per fixture, so duplicate rows
dedupe first row wins and count in the duplicates census.
Pool counts take only legs in the accepted pick shape the
builder applies, malformed legs named beside the pools, and
the stamped count covers every exact agreement so it
reconciles against exact above the category cap. A pick card
with an incomplete leg identity is malformed, never No bet.
The Arbiter finals pool takes the same accepted shape, and
one leg event identity per engine counts once however many
fixture rows carry it. Identity parts must be bounded text:
an unhashable or oversized market, outcome, specifier, or
event identity counts malformed and never echoes into the
census. Non dict fixture and final rows count malformed
beside the pools instead of dropping silently. An integer
event identity is refused by magnitude before any text
conversion, so a huge integer never raises in the bound
check. Odds, probability and rank numbers take the same
magnitude bound, so a huge integer number counts malformed
instead of raising on float conversion. An unhashable or oversized chosen_engine on a final
is dropped before the builder, never crashing census.
Only plain int, float, str, dict and list shapes read as lawful values, so a hostile
subclass counts malformed instead of raising or lying. Plain shape checks run before
any truthiness test on supplied data, so a value whose bool raises counts malformed
or empty instead of raising out of replay, lane 4887.
Output allowlist, lane 4913: a present market_id that is
not bounded non blank text or None is not accepted here
either, mirroring the builder identity_fault exclusion,
so replay pool counts never diverge from category legs.
Allowlist security fix, lane 4936: bounded text here also
refuses control, format and default ignorable shapes, and
accepted odds take the builder cap, mirroring leg cleaning
so pools never count a leg the builder excludes.
"""
import best40_builder

CATEGORIES = best40_builder.CATEGORIES
COMPARISONS = ("lottery_ticket", "stats_best_40")
# Longest lawful identity part. Real market, outcome, and
# event names sit far below this; anything longer is a
# hostile or corrupt record, counted malformed, not echoed.
MAX_IDENTITY_TEXT = 256


def _bounded_text(value, allow_empty=False):
    """True where value is text inside the identity bound."""
    return (type(value) is str
            and len(value) <= MAX_IDENTITY_TEXT
            and (allow_empty or bool(value))
            and best40_builder._clean_text(value))


def _event_key(event):
    """Bounded text key for an event identity, or None.

    Text inside the bound passes as itself. An integer is
    refused by magnitude first, because converting a huge
    integer to text raises before any length check can run.
    Bool, empty text, and every other shape read None.
    """
    if type(event) is str:
        return event if _bounded_text(event) else None
    if type(event) is not int:
        return None
    if abs(event) >= 10 ** MAX_IDENTITY_TEXT:
        return None
    return str(event)


def _identity_ok(leg):
    """True where every leg identity part is bounded text.

    Event identity may read as an integer, as frozen records
    carry both forms. Market and outcome must be non empty
    text, specifier text or absent. Unhashable or oversized
    parts fail here so replay never raises hashing them and
    never echoes them into a report surface.
    """
    if _event_key(leg.get("event_id")) is None:
        return False
    specifier = leg.get("specifier")
    return (_bounded_text(leg.get("market"))
            and _bounded_text(leg.get("outcome"))
            and (specifier is None
                 or _bounded_text(specifier, allow_empty=True)))


def _bound_leg(leg):
    """Leg unchanged, or a malformed marker with no echo.

    None stays None, the honest No bet. A non dict leg or a
    leg whose identity breaks the bound becomes a marker
    carrying only a bounded engine name, so pools count it
    malformed and the builder never sees supplied values.
    """
    if leg is None:
        return None
    if type(leg) is dict and _identity_ok(leg):
        return leg
    engine = leg.get("engine") if type(leg) is dict else None
    return {"engine": engine if _bounded_text(engine) else None,
            "malformed_identity": True}


def _fault_named(value):
    """True where a booking identity fault is named.

    Mirrors the builder rule: plain falsy shapes name no
    fault, every other shape fails closed, and truthiness
    is never tested on supplied data.
    """
    if value is None or value is False:
        return False
    if type(value) in (int, float, str) and not value:
        return False
    return True


def _is_number(value):
    """Finite number check that never converts a huge integer.

    Magnitude is refused first, mirroring the builder number
    guard, because float conversion of a huge integer raises
    OverflowError before any bound can refuse the value.
    """
    if type(value) is int:
        return abs(value) < 10 ** 308
    return (type(value) is float
            and value == value and abs(value) != float("inf"))


def _card_leg(card, fixture):
    """One engine leg from a frozen card, or None for no pick.

    Identity, odds and probability come from the card exactly
    as frozen. Oracle rank fields are read only where the
    frozen core actually carries them under their slice 1
    names; a string data tier such as full or thin is not the
    numeric rank tier and is never converted into one.
    """
    if type(card) is not dict \
            or type(card.get("decision")) is not str \
            or card.get("decision") != "pick":
        return None
    leg = card.get("leg")
    if type(leg) is not dict \
            or not _bounded_text(leg.get("market_name")) \
            or not _bounded_text(leg.get("outcome")) \
            or _event_key(fixture.get("event_id")) is None:
        # A pick was recorded but its identity is incomplete.
        # The marker counts malformed in the pools and is
        # refused by the builder, so it never reads as the
        # honest No bet a no pick card records.
        return {"engine": card.get("engine"),
                "malformed_pick_card": True}
    out = {
        "engine": card.get("engine"),
        "event_id": _event_key(fixture.get("event_id")),
        "market": leg.get("market_name"),
        "specifier": leg.get("specifier")
        if leg.get("specifier") is not None else "",
        "outcome": leg.get("outcome"),
        "odds": card.get("odds"),
        "probability": card.get("probability"),
        "kickoff": fixture.get("kickoff"),
        "booking_identity_fault": card.get("booking_identity_fault"),
    }
    if type(card.get("engine")) is str \
            and card.get("engine") == "oracle":
        core = card.get("core") if type(card.get("core")) is dict \
            else {}
        rank = {
            "data_tier": core.get("oracle_data_tier"),
            "story_family": core.get("oracle_story_family")
            if core.get("oracle_story_family") is not None
            else core.get("story_code"),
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
    if type(persisted) is dict and (
            "goat" in persisted or "oracle" in persisted):
        return {
            "goat": _bound_leg(persisted.get("goat")),
            "oracle": _bound_leg(persisted.get("oracle")),
            "agreement": persisted.get("agreement")
            if type(persisted.get("agreement")) is dict else {},
        }
    record = fixture.get("record") \
        if type(fixture.get("record")) is dict else {}
    return {
        "goat": _bound_leg(_card_leg(fixture.get("goat_card"),
                                     fixture)),
        "oracle": _bound_leg(_card_leg(fixture.get("oracle_card"),
                                       fixture)),
        "agreement": {
            "stamped": record.get("agreement_case") is True,
            "strong": record.get("strong_agreement") is True,
        },
    }


def _accepted(leg, engine):
    """True where the builder would take this leg as a pick.

    Same shape as the builder clean leg rule: a dict, origin
    reading exactly the pool engine, complete identity, no
    booking identity fault, a present market_id only as
    bounded non blank text or None, lane 4913, real odds
    above 1 and a real probability between 0 and 1. Pool
    counts use this so a malformed persisted leg never
    inflates the headline pool.
    """
    if type(leg) is not dict \
            or type(leg.get("engine")) is not str \
            or leg.get("engine") != engine:
        return False
    if not _identity_ok(leg):
        return False
    if _fault_named(leg.get("booking_identity_fault")):
        return False
    if "market_id" in leg:
        market_id = leg["market_id"]
        if market_id is not None and (
                not _bounded_text(market_id)
                or not market_id.strip()):
            return False
    odds, probability = leg.get("odds"), leg.get("probability")
    return (_is_number(odds) and 1.0 < odds
            <= best40_builder.MAX_ODDS
            and _is_number(probability) and 0.0 < probability < 1.0)


def _dedupe(rows):
    """First row per event identity wins, duplicates counted.

    Rows without an event identity are kept for the existing
    malformed path. They can never become a leg, and merging
    them would hide how many malformed rows were recorded.
    """
    seen = set()
    kept = []
    duplicates = 0
    for row in rows:
        key = _event_key(row.get("event_id"))
        if key is not None:
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
        kept.append(row)
    return kept, duplicates


def _accepted_final(pick):
    """True where the builder would take this Arbiter final.

    Same shape as the builder Arbiter rule: source reads
    arbiter_final and the leg, read as an Arbiter signed
    pick, holds complete identity, no booking fault, real
    odds above 1 and a real probability between 0 and 1.
    """
    return (type(pick) is dict
            and type(pick.get("source")) is str
            and pick.get("source") == "arbiter_final"
            and _accepted(dict(pick, engine="arbiter"),
                          "arbiter"))


def _dedupe_leg_events(engine_legs):
    """One leg event identity per engine, first row wins.

    A later fixture row carrying an accepted leg whose event
    identity an earlier row already carried for that engine
    drops the leg to a malformed marker and counts here, so
    category legs and pools never hold one event twice.
    """
    seen = {"goat": set(), "oracle": set()}
    duplicates = 0
    for row in engine_legs:
        for engine in ("goat", "oracle"):
            leg = row[engine]
            if not _accepted(leg, engine):
                continue
            key = str(leg["event_id"])
            if key in seen[engine]:
                row[engine] = {"engine": engine,
                               "duplicate_leg_event": True}
                duplicates += 1
            else:
                seen[engine].add(key)
    return duplicates


def _identity_set(legs):
    """Leg identity set from leg dicts or identity rows."""
    identities = set()
    for leg in legs if type(legs) in (list, tuple) else []:
        if type(leg) is dict:
            probe = {"event_id": leg.get("event_id")
                     if leg.get("event_id") is not None
                     else leg.get("eventId"),
                     "market": leg.get("market"),
                     "specifier": leg.get("specifier"),
                     "outcome": leg.get("outcome")}
            if _identity_ok(probe):
                identities.add((str(probe["event_id"]),
                                probe["market"],
                                probe["specifier"] or "",
                                probe["outcome"]))
        elif type(leg) in (list, tuple) and len(leg) == 4:
            probe = {"event_id": leg[0], "market": leg[1],
                     "specifier": leg[2], "outcome": leg[3]}
            if _identity_ok(probe):
                identities.add((str(leg[0]), leg[1],
                                leg[2] or "", leg[3]))
    return identities


def _comparison_sets(record, supplied):
    """Lottery and Stats leg sets, absent named never guessed.

    A supplied set wins. Otherwise a lottery_ticket slip in
    the frozen record supplies the Lottery set. Stats Best 40
    is an Oracle native category held outside this record, so
    without a supplied set it reads absent by name.
    """
    sets = {}
    supplied = supplied if type(supplied) is dict else {}
    for name in COMPARISONS:
        if name in supplied:
            sets[name] = _identity_set(supplied[name])
    if "lottery_ticket" not in sets:
        slips = record.get("slips")
        if type(slips) is list:
            for slip in slips:
                if type(slip) is dict \
                        and type(slip.get("key")) is str \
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
    record = record if type(record) is dict else {}

    def rows(name):
        """Dict rows plus a malformed count, never silent.

        A missing value reads empty. A non list container
        counts one malformed row and is never iterated by
        character or key. Non dict rows count malformed
        beside the pools so census never understates.
        """
        raw = record.get(name)
        if raw is None:
            return [], 0
        if type(raw) is not list:
            return [], 1
        kept = [row for row in raw if type(row) is dict]
        return kept, len(raw) - len(kept)

    fixture_rows, fixtures_malformed = rows("fixtures")
    final_rows, finals_malformed_rows = rows("final_picks")
    fixtures, duplicate_fixtures = _dedupe(fixture_rows)
    finals, duplicate_finals = _dedupe(final_rows)
    # Finals pass the same identity bound before the builder
    # can echo a supplied market or outcome.
    def bound_final(pick):
        """Final with identity bound and chosen_engine bounded.

        A final breaking the identity bound becomes a marker
        with no echo. A lawful final keeps its fields, except
        an unhashable or oversized chosen_engine drops here
        so builder census never hashes or echoes it.
        """
        if not _identity_ok(pick):
            return {"source": pick.get("source")
                    if _bounded_text(pick.get("source")) else None,
                    "malformed_identity": True}
        if _bounded_text(pick.get("chosen_engine")):
            return pick
        return {name: value for name, value in pick.items()
                if name != "chosen_engine"}

    finals = [bound_final(pick) for pick in finals]
    engine_legs = [_fixture_legs(fixture) for fixture in fixtures]
    duplicate_leg_events = _dedupe_leg_events(engine_legs)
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
    # Stamped covers every exact agreement, not only the
    # capped category legs, so it reconciles against exact.
    stamped = 0
    for row in engine_legs:
        goat, oracle = row["goat"], row["oracle"]
        if _accepted(goat, "goat") and _accepted(oracle, "oracle") \
                and (str(goat["event_id"]), goat["market"],
                     goat.get("specifier") or "", goat["outcome"]) \
                == (str(oracle["event_id"]), oracle["market"],
                    oracle.get("specifier") or "",
                    oracle["outcome"]) \
                and row["agreement"].get("stamped") is True:
            stamped += 1
    agreement = {
        "exact": built["agreement_best_40"]["census"]["exact"],
        "stamped": stamped,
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
        "duplicates": {"fixtures": duplicate_fixtures,
                       "finals": duplicate_finals,
                       "leg_events": duplicate_leg_events},
        "pools": {
            "goat": sum(1 for row in engine_legs
                        if _accepted(row["goat"], "goat")),
            "oracle": sum(1 for row in engine_legs
                          if _accepted(row["oracle"], "oracle")),
            "oracle_no_bet": sum(1 for row in engine_legs
                                 if row["oracle"] is None),
            "goat_malformed": sum(
                1 for row in engine_legs
                if row["goat"] is not None
                and not _accepted(row["goat"], "goat")),
            "oracle_malformed": sum(
                1 for row in engine_legs
                if row["oracle"] is not None
                and not _accepted(row["oracle"], "oracle")),
            "arbiter_finals": sum(
                1 for pick in finals if _accepted_final(pick)),
            "arbiter_finals_malformed": finals_malformed_rows + sum(
                1 for pick in finals
                if not _accepted_final(pick)),
            "fixtures_malformed": fixtures_malformed,
        },
        "agreement": agreement,
        "combined": built["oracle_goat_best_40"]["census"],
        "categories": categories,
        "comparisons": comparisons,
        "identical_pairs": identical_pairs,
        "codes_booked": 0,
    }
