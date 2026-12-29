"""One Google AI Mode request per fixture for every missing field.

Purpose: Peter correction 29 Dec 2026. Instead of one query per
field, one bundle request carries every quarantined or missing
field for both teams plus fixture-level referee, injuries and
lineups. Accepted and unavailable evidence is retained upstream
and never re-asked; callers pass only pending items.

The reply is strict JSON keyed by the existing dedupe_key, so it
splits locally into the existing canonical field records and runs
through the existing validators unchanged. Expected goals scope
is the current league season only (2026/27 to date), team league
scope even for a cup fixture, sample and source required,
unavailable verbatim, never previous-season backfill.
"""
import json

SEASON = "2026/27"
RATE_FIELDS = ("shots_on_target_for_against", "big_chances_for_against",
               "shots_for_against", "corners_for_against")
PREFERRED = ("soccerway.com, playmakerstats.com, zerozero.pt, "
             "besoccer.com, futbol24.com, sofascore.com, "
             "flashscore.com, fotmob.com")

# Canonical record shape per field, identical to the shapes the
# existing per-field queries already request and validators read.
SCHEMAS = {
    "xg": {"team": "exact team name", "competition": "team league name",
           "season": SEASON, "matches_sample": "number or null",
           "xg_for_per_match": "number or null",
           "xg_against_per_match": "number or null",
           "xg_for_total": "number or null",
           "xg_against_total": "number or null",
           "xg_basis": "expected_goals or unavailable",
           "as_of": "YYYY-MM-DD", "source_urls": ["team page urls"]},
    "home_away_splits": {"team": "exact team name", "competition": "league",
           "season": SEASON, "matches_sample": "number or null",
           "home_goals_for_per_match": "number or null",
           "home_goals_against_per_match": "number or null",
           "away_goals_for_per_match": "number or null",
           "away_goals_against_per_match": "number or null",
           "clean_sheets": "number or null",
           "btts_rate": "number 0 to 1 or null",
           "basis": "measured or unavailable", "as_of": "YYYY-MM-DD",
           "source_urls": ["team page urls"]},
    "halves": {"team": "exact team name", "competition": "league",
           "season": SEASON, "matches_sample": "number or null",
           "first_half_goals_for_per_match": "number or null",
           "first_half_goals_against_per_match": "number or null",
           "second_half_goals_for_per_match": "number or null",
           "second_half_goals_against_per_match": "number or null",
           "basis": "measured or unavailable", "as_of": "YYYY-MM-DD",
           "source_urls": ["team page urls"]},
    "recent_results": {"team": "exact team name",
           "matches": [{"date": "YYYY-MM-DD", "opponent": "name",
                        "venue": "H or A", "goals_for": "number",
                        "goals_against": "number",
                        "ht_for": "number or null",
                        "ht_against": "number or null",
                        "source": "url"}],
           "status": "measured or unavailable",
           "source_urls": ["urls"]},
    "clean_sheets": None, "btts_rate": None,  # same shape as splits
    "injuries": {"status": "measured or unavailable",
           "referee": "name or null",
           "referee_yellow_cards_per_match": "number or null",
           "home_unavailable": [{"player": "name",
                                 "status": "injured, suspended or doubtful"}],
           "away_unavailable": [{"player": "name",
                                 "status": "injured, suspended or doubtful"}],
           "as_of": "YYYY-MM-DD", "source_urls": ["urls"]},
    "lineups_availability": {"status": "measured or unavailable",
           "home_days_rest": "number or null",
           "away_days_rest": "number or null",
           "home_matches_last_14_days": "number or null",
           "away_matches_last_14_days": "number or null",
           "home_lineup_news": "short text or null",
           "away_lineup_news": "short text or null",
           "as_of": "YYYY-MM-DD", "source_urls": ["urls"]},
    "rest_congestion": None,  # same shape as lineups_availability
}
for _f in RATE_FIELDS:
    SCHEMAS[_f] = {"team": "exact team name", "competition": "league",
                   "season": SEASON, "matches_sample": "number or null",
                   "for_per_match": "number or null",
                   "against_per_match": "number or null",
                   "basis": "measured or unavailable",
                   "as_of": "YYYY-MM-DD",
                   "source_urls": ["team page urls"]}
SCHEMAS["clean_sheets"] = SCHEMAS["btts_rate"] = SCHEMAS["home_away_splits"]
SCHEMAS["rest_congestion"] = SCHEMAS["lineups_availability"]


def build_bundle_prompt(fixture, pending_items):
    """Exact ready-to-send prompt for one fixture.

    fixture: dict with event_id, home, away, league, kickoff_wat.
    pending_items: queue rows (dedupe_key, field, team or None)
    already filtered to quarantined or missing only.
    """
    wanted = []
    for item in pending_items:
        wanted.append({"dedupe_key": item["dedupe_key"],
                       "field": item["field"],
                       "team": item.get("team"),
                       "record_shape": SCHEMAS[item["field"]]})
    return (
        "Football data request for one fixture. Reply with only one "
        "JSON object, no prose, no markdown fences.\n"
        "Fixture: %s vs %s, %s, kickoff %s Nigerian time, event %s.\n"
        "Return exactly this shape: {\"event_id\": \"%s\", \"records\": "
        "{\"<dedupe_key>\": <record>, ...}} with exactly the %d "
        "dedupe_keys listed below, no extra keys, none omitted.\n"
        "Rules for every record: current season %s only, to date. "
        "Never use a previous season, never estimate, never use "
        "goals scored as expected goals. Expected goals and rate "
        "figures are each team's own league scope this season, "
        "even if this fixture is a cup match, and must state "
        "matches_sample and source_urls. Cite team pages, "
        "preferring %s. If a figure does not exist or cannot be "
        "sourced, return that record with basis or status "
        "\"unavailable\" and every figure null. Do not invent.\n"
        "Records wanted:\n%s"
        % (fixture["home"], fixture["away"], fixture["league"],
           fixture["kickoff_wat"], fixture["event_id"],
           fixture["event_id"], len(wanted), SEASON, PREFERRED,
           json.dumps(wanted, indent=1)))


def split_bundle(bundle, pending_items):
    """Split a bundle reply into canonical records by dedupe_key.

    Returns (records, problems). Missing or extra keys are named
    problems, never silently dropped or accepted.
    """
    if isinstance(bundle, str):
        start, end = bundle.find("{"), bundle.rfind("}")
        try:
            bundle = json.loads(bundle[start:end + 1])
        except (ValueError, IndexError):
            return {}, ["bundle_not_json_object"]
    records = bundle.get("records") if isinstance(bundle, dict) else None
    if not isinstance(records, dict):
        return {}, ["bundle_records_missing"]
    wanted = {i["dedupe_key"] for i in pending_items}
    problems = (["missing:%s" % k for k in sorted(wanted - set(records))]
                + ["extra:%s" % k for k in sorted(set(records) - wanted)])
    return {k: records[k] for k in sorted(wanted & set(records))}, problems


def validate_split(records, pending_items):
    """Run split records through the existing validators.

    Expected goals through aimode_xg.parse_answer, rate fields
    through aimode_validation.parse_rate_answer, other fields
    structural only (measured or unavailable named, source list),
    which is the same honesty bar the owner applies today.
    Returns {dedupe_key: status} with accepted, unavailable or
    quarantined. Answered is not consumed; consumption stays with
    the existing owner apply route.
    """
    from aimode_validation import parse_rate_answer
    from aimode_xg import parse_answer
    out = {}
    for item in pending_items:
        key, field = item["dedupe_key"], item["field"]
        record = records.get(key)
        if record is None:
            out[key] = "quarantined"
        elif field == "xg":
            parsed, reasons = parse_answer(record, item.get("team"))
            out[key] = ("accepted" if parsed else
                        "unavailable" if any("unavailable" in r
                                             for r in reasons)
                        else "quarantined")
        elif field in RATE_FIELDS:
            out[key] = parse_rate_answer(
                record, field=field, expected_team=item.get("team"),
                competition=item.get("league"), season=SEASON,
                kickoff=(item.get("kickoff_wat") or "")[:10] or None
            )["status"]
        elif isinstance(record, dict) and record.get("status") in (
                "unavailable", "unknown", "none_reported"):
            out[key] = "unavailable"
        elif isinstance(record, dict) and record.get("status") == "measured" \
                and isinstance(record.get("source_urls"), list) \
                and record["source_urls"]:
            out[key] = "accepted"
        else:
            out[key] = "quarantined"
    return out
