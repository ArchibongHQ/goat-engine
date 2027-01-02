"""Oracle native chosen population producer. Plumbing only.

The imported Oracle pipeline already produces the native chosen
population: tools.hfpts_stats_story.analyse_fixture returns one
chosen leg per fixture plus every analysed leg, and
tools.hfpts_story_market.apply_to_analysis may replace that chosen
leg with the story-market leg. oracle_adapter runs that sequence
verbatim in the imported tree. This module only carries the result
across: it stamps fixture identity the native slip builders read
(eventId, fixture label, kickoff, senior class), applies GOAT hard
guards (simulated out, banned direction out, named), and returns
chosen, legs_all for the ladders, and a census. It scores, selects,
prices, ranks and books nothing. Chance on every leg is the native
stats story chance Oracle wrote, never mapped Arbiter confidence.
"""
import copy

import oracle_adapter
from oracle_native_slips import (
    NATIVE_CHANCE_PROVENANCE, banned_direction)
from market_register import is_simulated_fixture

SCHEMA = "oracle-native-chosen-v1"
PROVENANCE = NATIVE_CHANCE_PROVENANCE


def _fixture_id(fixture):
    return str(fixture.get("event_id") or fixture.get("eventId")
               or "").strip()


def _stamp(leg, fixture, result):
    """Copy one Oracle leg unchanged, identity fields filled only
    where Oracle left them absent. No figure is touched."""
    out = copy.deepcopy(leg)
    home, away = fixture.get("home"), fixture.get("away")
    out.setdefault("eventId", _fixture_id(fixture))
    if not out.get("eventId"):
        out["eventId"] = _fixture_id(fixture)
    out.setdefault("fixture", "%s v %s" % (home, away))
    out.setdefault("home", home)
    out.setdefault("away", away)
    out.setdefault("league", fixture.get("league"))
    if not out.get("ko"):
        out["ko"] = (fixture.get("kickoff_wat")
                     or fixture.get("kickoff"))
    fixture_class = result.get("fixture_class")
    out["fixture_class"] = fixture_class
    out["senior"] = fixture_class == "senior"
    out.setdefault("thin", False)
    out["chance_provenance"] = PROVENANCE
    return out


def _banned(leg):
    book = leg.get("book_as") or {}
    return banned_direction(
        book.get("market_name") or leg.get("market") or "",
        book.get("selection_desc") or leg.get("selection") or "",
        book.get("specifier") or "")


def produce(fixtures, now_ts, runner=None):
    """Run imported Oracle over fixtures, carry chosen population.

    Returns dict: chosen (senior+nonsenior native chosen legs),
    nonsenior_chosen, legs_all (every analysed leg, for ladders),
    live_stories as Oracle resolved them, excluded named, census.
    A fixture Oracle gives no pick for is named with Oracle reason.
    Duplicate event identity fails closed by name, never merged.
    """
    fixtures = list(fixtures or [])
    runner = runner or oracle_adapter.run_oracle_many
    results = runner(fixtures, now_ts) if fixtures else []
    chosen, legs_all, excluded, no_pick = [], [], [], []
    seen = set()
    live_stories = []
    for fixture, result in zip(fixtures, results):
        result = result or {}
        for story in result.get("live_stories") or []:
            if story not in live_stories:
                live_stories.append(story)
        event_id = _fixture_id(fixture)
        name = "%s v %s" % (fixture.get("home"), fixture.get("away"))
        if not event_id:
            excluded.append({"fixture": name,
                             "reason": "missing eventId; identity "
                                       "unproven, never collapsed"})
            continue
        if event_id in seen:
            excluded.append({"fixture": name, "eventId": event_id,
                             "reason": "duplicate eventId in "
                                       "population input; second "
                                       "copy refused, never merged"})
            continue
        seen.add(event_id)
        if is_simulated_fixture(fixture):
            excluded.append({"fixture": name, "eventId": event_id,
                             "reason": "simulated fixture banned; "
                                       "never slipped or booked"})
            continue
        for leg in result.get("legs") or []:
            if isinstance(leg, dict) and not _banned(leg):
                legs_all.append(_stamp(leg, fixture, result))
        pick = result.get("chosen")
        if not isinstance(pick, dict) or not pick:
            no_pick.append({
                "fixture": name, "eventId": event_id,
                "reason": result.get("no_bet_reason")
                or result.get("reason") or "Oracle returned no pick"})
            continue
        if _banned(pick):
            excluded.append({
                "fixture": name, "eventId": event_id,
                "reason": "banned direction in native chosen leg; "
                          "pivot owed upstream, never slipped"})
            continue
        if pick.get("p_stats") is None:
            excluded.append({
                "fixture": name, "eventId": event_id,
                "reason": "native chosen leg carries no p_stats; "
                          "chance unproven, never mapped"})
            continue
        chosen.append(_stamp(pick, fixture, result))
    nonsenior = [c for c in chosen if not c.get("senior")]
    return {
        "schema": SCHEMA,
        "chosen": chosen,
        "nonsenior_chosen": nonsenior,
        "legs_all": legs_all,
        "live_stories": live_stories,
        "excluded": excluded,
        "no_pick": no_pick,
        "census": {
            "fixtures": len(fixtures),
            "chosen": len(chosen),
            "senior_chosen": len(chosen) - len(nonsenior),
            "nonsenior_chosen": len(nonsenior),
            "legs_all": len(legs_all),
            "no_pick": len(no_pick),
            "excluded": len(excluded),
        },
        "provenance": PROVENANCE,
        "booking": "none; producer never books",
    }


def _validate_population(population):
    """Refuse any population the producer did not stamp.

    Shape alone grants nothing: schema, population provenance
    and every leg chance provenance must match the producer
    stamps exactly. A mapped Arbiter population handed here
    raises instead of coming out labelled native. The reason
    is fixed text, never population content.
    """
    if not isinstance(population, dict) \
            or population.get("schema") != SCHEMA \
            or population.get("provenance") != PROVENANCE:
        raise ValueError(
            "native population refused: schema or provenance "
            "is not the producer stamp")
    for key in ("chosen", "nonsenior_chosen", "legs_all"):
        legs = population.get(key)
        if not isinstance(legs, list) or any(
                not isinstance(leg, dict)
                or leg.get("chance_provenance") != PROVENANCE
                for leg in legs):
            raise ValueError(
                "native population refused: leg chance "
                "provenance is not the producer stamp")
    if any(leg.get("p_stats") is None
           for leg in population["chosen"]):
        raise ValueError(
            "native population refused: chosen leg carries "
            "no native chance")


def build_artefact(population, generation_id=None):
    """Native categories artefact for one board generation.

    Categories are built by the imported native builders from
    the producer population verbatim. The generation stamp is
    carried exactly as supplied, never invented or normalised:
    a missing stamp stays missing so the booking caller holds.
    Booking stays off in the artefact; journal and reload proof
    belong to the booking caller, not board generation.
    """
    import oracle_native_slips
    _validate_population(population)
    entries = oracle_native_slips.build_native_categories(
        population.get("chosen") or [],
        live_stories=population.get("live_stories") or [],
        legs_all=population.get("legs_all") or [],
        nonsenior_chosen=population.get("nonsenior_chosen") or [],
        population_provenance=PROVENANCE)
    for entry in entries:
        # Families 1 and 2 emit built with one state, Peter
        # 1 Jan 2027. A bookable family row stays eligible in
        # the artefact; the booking caller still owns journal
        # and exact reload proof before any code prints.
        if entry.get("state") == "bookable" or (
                entry.get("primary_state") == "bookable"
                and entry.get("legs")):
            # Family 3 to 5 bookable rows carry primary
            # state only; stamp them eligible like family
            # 1 and 2 bookable rows, 2 Jan 2027 review.
            entry["booking_eligible"] = True
        else:
            entry["booked_surface"] = False
            entry["booking_eligible"] = False
        entry["held_status"] = (
            "native artefact row state %s; booking needs its "
            "own journal and reload path"
            % (entry.get("state") or "unwired"))
    chosen_ids = {str(c.get("eventId"))
                  for c in population.get("chosen") or []}
    covered_ids = {str(leg.get("eventId"))
                   for entry in entries
                   for leg in entry.get("legs") or []}
    return {
        "schema": "oracle-native-categories-v1",
        "generation_id": generation_id,
        "status": ("native Oracle categories from imported chosen "
                   "population; families 1 and 2 emit built with "
                   "one state each, generation stamp exact, "
                   "booking caller decides journal and reload"),
        "population_provenance": PROVENANCE,
        "chance_provenance": PROVENANCE,
        "booked_surface": False,
        "booking_eligible": False,
        "categories": entries,
        "census": population.get("census") or {},
        "excluded": population.get("excluded") or [],
        "no_pick": population.get("no_pick") or [],
        "live_stories": population.get("live_stories") or [],
        "chosen_fixtures": len(chosen_ids),
        "covered_fixtures": len(chosen_ids & covered_ids),
        "uncovered_fixtures": sorted(chosen_ids - covered_ids),
    }
