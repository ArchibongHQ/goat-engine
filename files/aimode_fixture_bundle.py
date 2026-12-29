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
import re

SEASON = "2026/27"
RATE_FIELDS = ("shots_on_target_for_against", "big_chances_for_against",
               "shots_for_against", "corners_for_against")
# Team-field source allowlist, identical to the validator
# allowlist in aimode_validation.ALLOWED_SOURCE_DOMAINS. The
# prompt states the whole list as an only rule, never a
# preference, so a faithful reply cannot cite a domain the
# validator then quarantines. A test pins the two lists equal.
TEAM_SOURCE_DOMAINS = (
    "besoccer.com", "fbref.com", "flashscore.com",
    "footystats.org", "fotmob.com", "futbol24.com",
    "livescore.com", "playmakerstats.com", "soccerstats.com",
    "soccerway.com", "sofascore.com", "sportradar.com",
    "statbunker.com", "transfermarkt.co.uk", "transfermarkt.com",
    "understat.com", "whoscored.com", "worldfootball.net",
    "xg.football", "zerozero.pt")
PREFERRED = ", ".join(TEAM_SOURCE_DOMAINS)
# Staleness bar for a stated as_of, identical to the rate
# validator bar in aimode_validation.MAX_AS_OF_AGE_DAYS: data
# stated more than 14 days before kickoff is stale season data
# however fresh the fetch was, and quarantines for a re-ask.
MAX_AS_OF_AGE_DAYS = 14


def _strict_day(value):
    """Date from an exact YYYY-MM-DD string, or None.

    No slicing: a trailing junk suffix, a timestamp or a
    non-string never parses by its first ten characters.
    """
    from datetime import date
    if not isinstance(value, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _kickoff_day(value):
    """Kickoff date from a stated stamp, or None.

    Accepts an exact date or a date followed by a stated time
    (space or T separator, optional seconds and offset), the
    shapes the pack and owner produce. Anything else, junk
    suffix included, does not parse.
    """
    if not isinstance(value, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}"
            r"(?:[ T]\d{2}:\d{2}(?::\d{2})?"
            r"(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?", value):
        return None
    return _strict_day(value[:10])

# Canonical record shape per field, identical to the shapes the
# existing per-field queries already request and validators read.
SCHEMAS = {
    "xg": {"team": "exact team name", "competition": "team league name",
           "scope": "team league name",
           "season": SEASON, "matches_sample": "number or null",
           "xg_for_per_match": "number or null",
           "xg_against_per_match": "number or null",
           "xg_for_total": "number or null",
           "xg_against_total": "number or null",
           "xg_basis": "expected_goals or unavailable",
           "as_of": "YYYY-MM-DD", "source_urls": ["team page urls"]},
    "home_away_splits": {"team": "exact team name", "competition": "league", "scope": "team league name",
           "season": SEASON, "matches_sample": "number or null",
           "home_goals_for_per_match": "number or null",
           "home_goals_against_per_match": "number or null",
           "away_goals_for_per_match": "number or null",
           "away_goals_against_per_match": "number or null",
           "clean_sheets": "number or null",
           "btts_rate": "number 0 to 1 or null",
           "basis": "measured or unavailable", "as_of": "YYYY-MM-DD",
           "source_urls": ["team page urls"]},
    "halves": {"team": "exact team name", "competition": "league", "scope": "team league name",
           "season": SEASON, "matches_sample": "number or null",
           "first_half_goals_for_per_match": "number or null",
           "first_half_goals_against_per_match": "number or null",
           "second_half_goals_for_per_match": "number or null",
           "second_half_goals_against_per_match": "number or null",
           "basis": "measured or unavailable", "as_of": "YYYY-MM-DD",
           "source_urls": ["team page urls"]},
    "recent_results": {"team": "exact team name",
           "competition": "league", "scope": "team league name", "season": SEASON,
           "matches_sample": "number of matches listed",
           "matches": [{"date": "YYYY-MM-DD", "opponent": "name",
                        "venue": "H or A", "goals_for": "number",
                        "goals_against": "number",
                        "ht_for": "number or null",
                        "ht_against": "number or null",
                        "source": "url"}],
           "status": "measured or unavailable",
           "as_of": "YYYY-MM-DD", "source_urls": ["urls"]},
    # Own shapes: the validator requires count beside rate, so
    # the prompt must ask for both. Aliasing these to the
    # splits shape guaranteed a faithful reply quarantined.
    "clean_sheets": {"team": "exact team name",
           "competition": "league", "scope": "team league name", "season": SEASON,
           "matches_sample": "number or null",
           "clean_sheets": "number or null",
           "clean_sheet_rate": "number 0 to 1 or null",
           "basis": "measured or unavailable",
           "as_of": "YYYY-MM-DD",
           "source_urls": ["team page urls"]},
    "btts_rate": {"team": "exact team name",
           "competition": "league", "scope": "team league name", "season": SEASON,
           "matches_sample": "number or null",
           "btts_count": "number or null",
           "btts_rate": "number 0 to 1 or null",
           "basis": "measured or unavailable",
           "as_of": "YYYY-MM-DD",
           "source_urls": ["team page urls"]},
    "injuries": {"status": "measured or unavailable",
           "season": SEASON,
           "referee": "name or null",
           "referee_yellow_cards_per_match": "number or null",
           "home_unavailable": [{"player": "name",
                                 "status": "injured, suspended or doubtful"}],
           "away_unavailable": [{"player": "name",
                                 "status": "injured, suspended or doubtful"}],
           "as_of": "YYYY-MM-DD", "source_urls": ["urls"]},
    "lineups_availability": {"status": "measured or unavailable",
           "season": SEASON,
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
    SCHEMAS[_f] = {"team": "exact team name", "competition": "league", "scope": "team league name",
                   "season": SEASON, "matches_sample": "number or null",
                   "for_per_match": "number or null",
                   "against_per_match": "number or null",
                   "basis": "measured or unavailable",
                   "as_of": "YYYY-MM-DD",
                   "source_urls": ["team page urls"]}
SCHEMAS["rest_congestion"] = SCHEMAS["lineups_availability"]


def _cutoff_as_of(fixture, pending_items):
    """Exact as_of date every record must state, or None.

    Data must sit before kickoff and exclude this fixture. A
    date alone cannot separate before kickoff from after it on
    the kickoff day, so when kickoff falls on or before the
    board date the cutoff is the day before kickoff. When
    kickoff is after the board date, the board date itself is
    before kickoff and is the cutoff. With no board date, the
    day before kickoff is used. With neither date stated, no
    exact cutoff can be named and the prompt says so by rule
    instead of inventing a date.
    """
    from datetime import timedelta
    board = _strict_day(fixture.get("board_date")
                        or fixture.get("as_of"))
    if board is None:
        for item in pending_items:
            board = _strict_day(item.get("board_date")
                                or item.get("as_of"))
            if board is not None:
                break
    kickoff = _kickoff_day(fixture.get("kickoff_wat")
                           or fixture.get("kickoff"))
    if kickoff is None:
        for item in pending_items:
            kickoff = _kickoff_day(item.get("kickoff_wat")
                                   or item.get("kickoff"))
            if kickoff is not None:
                break
    if kickoff is not None and (board is None or kickoff <= board):
        return (kickoff - timedelta(days=1)).isoformat()
    if board is not None:
        return board.isoformat()
    return None


def build_bundle_prompt(fixture, pending_items):
    """Exact ready-to-send prompt for one fixture.

    fixture: dict with event_id, home, away, league,
    kickoff_wat and board_date. pending_items: queue rows
    (dedupe_key, field, team or None) already filtered to
    quarantined or missing only.

    The prompt states the validator bars exactly, so a
    faithful reply accepts: team fields cite only https team
    pages on the allowlisted domains with the team named in
    the path; event fields (injuries, lineups, rest) cite any
    https page; every record states season and the exact
    cutoff as_of, data before kickoff excluding this fixture.
    """
    wanted = [{"dedupe_key": i["dedupe_key"], "field": i["field"],
               "team": i.get("team"),
               "data_league": _data_league(i)} for i in pending_items]
    shapes = {i["field"]: SCHEMAS[i["field"]] for i in pending_items}
    cutoff = _cutoff_as_of(fixture, pending_items)
    if cutoff is not None:
        # State the exact date in every shape, not a placeholder
        # the model must guess.
        shapes = {field: dict(shape, as_of=cutoff)
                  if isinstance(shape, dict) and "as_of" in shape
                  else shape
                  for field, shape in shapes.items()}
        as_of_rule = (
            'Every record must state "as_of": "%s" exactly. '
            "All figures are as of that date, before kickoff, "
            "and must exclude this fixture and every match "
            "played on or after kickoff. Sample counts count "
            "pre-kickoff matches only. " % cutoff)
    else:
        as_of_rule = (
            "Every record must state as_of as a YYYY-MM-DD date "
            "before kickoff, and all figures must exclude this "
            "fixture and every match played on or after "
            "kickoff. ")
    return (
        "Football data request for one fixture. Reply with only one "
        "JSON object, no prose, no markdown fences.\n"
        "Fixture: %s vs %s, %s, kickoff %s Nigerian time, event %s.\n"
        "Return exactly this shape: {\"event_id\": \"%s\", \"records\": "
        "{\"<dedupe_key>\": <record>, ...}} with exactly the %d "
        "dedupe_keys listed below, no extra keys, none omitted.\n"
        "Rules for every record: current season %s only, and "
        "every record states \"season\": \"%s\". "
        "Never use a previous season, never estimate, never use "
        "goals scored as expected goals. Expected goals and rate "
        "figures are each team's own league scope this season, "
        "even if this fixture is a cup match, and must state "
        "matches_sample and source_urls. Every team record "
        "states \"scope\" as that team's league name and "
        "\"competition\" as the same league name, never the "
        "fixture cup name and never cup figures. When a wanted "
        "record lists data_league, scope and competition must "
        "state that exact league. "
        "%s"
        "Source rule for team fields (expected goals, rates, "
        "splits, halves, clean sheets, both-teams-to-score, "
        "recent results): source_urls must be only https team "
        "pages on these domains only: %s. The URL path must "
        "name that exact team. A bare domain, a generic page, "
        "the wrong team's page, an http address or any other "
        "domain is not acceptable. "
        "Source rule for event fields (injuries, lineups, "
        "rest): source_urls may be any https page naming the "
        "fixture, referee or teams, never a bare domain. "
        "If a figure does not exist or cannot be "
        "sourced, return that record with basis or status "
        "\"unavailable\" and every figure null. Do not invent.\n"
        "Record shape per field:\n%s\nRecords wanted:\n%s"
        % (fixture["home"], fixture["away"], fixture["league"],
           fixture["kickoff_wat"], fixture["event_id"],
           fixture["event_id"], len(wanted), SEASON, SEASON,
           as_of_rule, PREFERRED,
           json.dumps(shapes, indent=1), json.dumps(wanted, indent=1)))


def _norm_team(name):
    """Team identity ignoring case, punctuation and club suffixes."""
    text = re.sub(r"[^a-z0-9 ]", " ", str(name or "").lower())
    words = [w for w in text.split()
             if w not in ("fc", "afc", "cf", "sc", "club")]
    return " ".join(words)


def _data_league(item):
    """Team league scope stated on the item, or None.

    The fixture league and the data league are different facts
    on a cup fixture: Bashundhara Kings v Pwd SC is a
    Federation Cup fixture whose team figures are Bangladesh
    Football League scope. Item league keeps the fixture
    competition for dedupe identity; data_league, when the
    pack states it, is the only competition team figures may
    claim. Nothing is invented when it is absent.
    """
    item = item or {}
    for key in ("data_league", "league_scope", "team_league"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _expected_competition(item, record=None):
    """Competition team figures must claim for this item.

    A stated data league wins. On a cup fixture with no data
    league on the item, the record stated scope is the league
    claim, provided it is not the cup itself; identity checks
    quarantine a missing or cup scope separately. Otherwise
    the fixture league is the scope, as before.
    """
    data_league = _data_league(item)
    if data_league:
        return data_league
    scope = (record or {}).get("scope")
    if _is_cup_competition((item or {}).get("league")) \
            and isinstance(scope, str) and scope.strip() \
            and _norm_team(scope) != _norm_team(
                (item or {}).get("league")):
        return scope.strip()
    return (item or {}).get("league")


def _is_cup_competition(name):
    """True when a fixture competition names a cup."""
    return "cup" in _norm_team(name).split()


def _key_parts(key):
    """Field and identity token from any observed dedupe key shape."""
    parts = str(key).split("|")
    field = parts[0]
    token = parts[1] if len(parts) > 1 else ""
    return field, token


# Wave2 reply shapes, observed live 29 Dec 2026: a records list
# with alias field names and per-team injuries, lineups and rest
# entries, and a flat data map with a separate sources map.
# Normalisation transcribes only what the reply states. Team,
# competition, season and as_of come from the entry or the reply
# envelope, never from the pending item, so a reply that states
# no identity still quarantines. A summary claiming completion
# carries no records and never terminalises.
WAVE2_FIELD_ALIASES = {
    "recent_form": "recent_results",
    "shots_on_target": "shots_on_target_for_against",
    "shots": "shots_for_against",
    "big_chances": "big_chances_for_against",
    "corners": "corners_for_against",
    "splits": "home_away_splits",
    "btts": "btts_rate",
    "lineups": "lineups_availability",
    "rest": "rest_congestion",
    "rest_days": "rest_congestion",
}
WAVE2_EVENT_FIELDS = ("injuries", "referee",
                      "lineups_availability", "rest_congestion")
# Per-team event entry groups. Alias and canonical spellings
# merge into one group so duplicate detection cannot be
# dodged by spelling the same entry two ways.
WAVE2_EVENT_GROUPS = {
    "injuries": "injuries",
    "referee": "referee",
    "lineups": "lineups",
    "lineups_availability": "lineups",
    "rest": "rest",
    "rest_days": "rest",
    "rest_congestion": "rest",
}


def _wave2_sample(value):
    """Stated sample count from a number or an n= sample string."""
    if isinstance(value, (int, float)) \
            and not isinstance(value, bool):
        return value
    match = re.search(r"\bn\s*=\s*(\d+)", str(value or ""))
    return int(match.group(1)) if match else None


def _wave2_sources(value):
    """Source urls exactly as stated, bare domains kept named.

    A bare domain stays in source_urls so the validator names
    it bare or generic instead of the adapter silently dropping
    it into a missing-source problem.
    """
    if value is None:
        return []
    if isinstance(value, list):
        urls = []
        for entry in value:
            urls.extend(_wave2_sources(entry))
        return urls
    text = str(value).strip()
    found = re.findall(r"https?://[^\s;,]+", text)
    if found:
        # A bare domain stated beside a url stays named: one
        # bad source quarantines beside a good one, so the
        # adapter never drops it into a clean source list.
        rest = text
        for url in found:
            rest = rest.replace(url, " ")
        bare = [token.strip(";,()[]")
                for token in re.split(r"[\s;,]+", rest)
                if re.fullmatch(
                    r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+"
                    r"(/[^\s]*)?",
                    token.strip(";,()[]"))]
        return bare + found
    return [text] if text else []


WAVE2_MARKERS = ("measured", "unavailable", "partial",
                 "probable", "predicted", "none_reported")
WAVE2_BAD_MARKERS = ("available", "estimated", "estimate",
                     "approximate", "forecast", "projected")


def _wave2_marker(value):
    """Normalised stated marker, synonyms transcribed.

    Not-available wordings are unavailable answers, never
    dropped into measured. Available and estimated are not
    measured: they stay named so the value is judged
    against them instead of upgraded.
    """
    if not isinstance(value, str):
        return None
    text = re.sub(r"[^a-z]+", "_", value.strip().lower()).strip("_")
    if text in ("not_available", "unavailable_named", "no_data",
                "not_found", "none_available"):
        return "unavailable"
    return text or None


def _wave2_markers(stated, envelope=False):
    """Markers and conflicts from status and basis fields.

    Stated is a list of (kind, value) pairs. An unknown
    entry status quarantines by name; a descriptive basis
    beside a recognised status is provenance wording, as in
    the canonical normaliser, but an estimated or available
    basis never upgrades to measured. Envelope status only
    judges when it states a marker: completed and similar
    envelope wording is not a record marker.
    """
    markers, conflicts, recognised = set(), [], False
    parsed = [(kind, _wave2_marker(value), value)
              for kind, value in stated if value is not None]
    for _kind, marker, _value in parsed:
        if marker in WAVE2_MARKERS:
            recognised = True
    for kind, marker, value in parsed:
        if marker is None:
            if isinstance(value, str) and value.strip():
                conflicts.append("marker_unrecognised:%s" % value)
            continue
        if marker in WAVE2_MARKERS or marker in WAVE2_BAD_MARKERS:
            markers.add(marker)
        elif marker in ("expected_goals",):
            continue
        elif kind == "status" and not envelope:
            conflicts.append("marker_unrecognised:%s" % value)
        elif kind == "basis" and not recognised:
            conflicts.append("marker_unrecognised:%s" % value)
    return markers, conflicts


def _wave2_entry_record(field, entry, envelope):
    """Canonical team record from one wave2 entry, stated only.

    Identity, season, as_of, sample, source and marker facts
    may be stated on the entry, in the reply envelope or
    inside a value dict. Two different stated values for one
    fact quarantine by name; the adapter never picks a winner
    silently and never fills a fact from the pending item.
    """
    record, conflicts = {}, []
    value = entry.get("value")
    stated = value if isinstance(value, dict) else {}
    identity = envelope.get("identity") \
        if isinstance(envelope.get("identity"), dict) else {}
    key_parts = str(entry.get("key") or "").split("|")
    if len(key_parts) > 1 and key_parts[0]:
        key_field = WAVE2_FIELD_ALIASES.get(
            key_parts[0], key_parts[0])
        if key_field != field:
            conflicts.append("key_field_conflict:%s" % key_parts[0])
    key_team = key_parts[1] if len(key_parts) > 1 else None
    if key_team and (key_team.lower() in ("both", "event")
                     or key_team.startswith("sr:")):
        key_team = None
    key_league = key_parts[2] if len(key_parts) > 2 else None
    key_season = key_parts[3] if len(key_parts) > 3 else None

    def claim(key, values, normalise=None):
        """Transcribe one stated fact, conflict when they differ."""
        seen = []
        for item in values:
            if item is None or item == "":
                continue
            token = normalise(item) if normalise else str(item)
            if token not in [seen_token for seen_token, _ in seen]:
                seen.append((token, item))
        if len(seen) > 1:
            conflicts.append("%s_conflict:%s" % (
                key, ",".join(str(item) for _t, item in seen)))
        if seen:
            record[key] = seen[0][1]
        return record.get(key)

    team = entry.get("team")
    if team and str(team).lower() == "both":
        team = None
    claim("team", [team, stated.get("team"), key_team],
          _norm_team)
    # Every league spelling stated for the figures is the
    # team league claim: entry competition, entry league,
    # value competition, value league and the key league.
    # Two different claims quarantine; neither wins silently.
    # The envelope league is the fixture competition, which
    # on a cup fixture differs from the data league by
    # design, so it only fills an unstated competition and
    # is judged against the fixture in _wave2_records.
    claim("competition",
          [entry.get("competition"), entry.get("league"),
           stated.get("competition"), stated.get("league"),
           key_league], _norm_team)
    if not record.get("competition") and envelope.get("league"):
        record["competition"] = envelope["league"]
    claim("scope", [entry.get("scope"), stated.get("scope"),
                    envelope.get("scope"), identity.get("scope")],
          _norm_team)
    claim("season", [entry.get("season"), envelope.get("season"),
                     stated.get("season"), key_season,
                     identity.get("season")])
    claim("as_of", [entry.get("as_of"), envelope.get("as_of"),
                    stated.get("as_of"), identity.get("as_of")])
    envelope_sample = envelope.get("sample") \
        if not isinstance(envelope.get("sample"), dict) else None
    samples = [_wave2_sample(entry.get("sample")),
               _wave2_sample(entry.get("matches_sample")),
               _wave2_sample(stated.get("sample")),
               _wave2_sample(stated.get("matches_sample")),
               _wave2_sample(envelope_sample)]
    claim("matches_sample", samples,
          lambda item: str(float(item)))
    sources = []
    for source in (entry.get("source"), entry.get("source_urls"),
                   stated.get("source"), stated.get("source_urls"),
                   envelope.get("source"),
                   envelope.get("source_urls")):
        for url in _wave2_sources(source):
            if url not in sources:
                sources.append(url)
    record["source_urls"] = sources
    markers, marker_conflicts = _wave2_markers([
        ("status", entry.get("status")),
        ("basis", entry.get("basis")),
        ("status", stated.get("status")),
        ("basis", stated.get("basis"))])
    envelope_markers, _ignored = _wave2_markers([
        ("status", envelope.get("status")),
        ("basis", envelope.get("basis"))], envelope=True)
    markers |= envelope_markers
    conflicts.extend(marker_conflicts)
    xg_basis = entry.get("xg_basis") or stated.get("xg_basis")
    if entry.get("xg_basis") and stated.get("xg_basis") and \
            entry["xg_basis"] != stated["xg_basis"]:
        conflicts.append("xg_basis_conflict:%s,%s" % (
            entry["xg_basis"], stated["xg_basis"]))
    if "measured" in markers and markers & {
            "partial", "probable", "predicted", "none_reported"}:
        conflicts.append("marker_conflict:measured_partial")
    if markers & set(WAVE2_BAD_MARKERS):
        conflicts.append("marker_conflict:%s" % ",".join(
            sorted(markers & set(WAVE2_BAD_MARKERS))))
    if value is None:
        # A stated null beside stated identity is an unavailable
        # answer. Figures stay null; nothing is estimated. A
        # stated measured marker beside the null contradicts
        # it and quarantines instead of terminalising.
        if markers & {"measured", "partial", "probable",
                      "predicted", "none_reported"}:
            conflicts.append("marker_conflict:measured_null_value")
        if field == "xg" and xg_basis not in (None, "unavailable"):
            conflicts.append("xg_basis_conflict:%s" % xg_basis)
        if entry.get("figures") or entry.get("matches") or any(
                entry.get(key) is not None
                for key in FIGURE_KEYS.get(field, ())):
            conflicts.append("unavailable_with_figures")
        record["basis"] = "unavailable"
        record["status"] = "unavailable"
        if field == "xg":
            record["xg_basis"] = "unavailable"
        for key in FIGURE_KEYS.get(field, ()):
            record.setdefault(key, None)
        if field == "recent_results":
            record["matches"] = None
    else:
        if "unavailable" in markers:
            conflicts.append(
                "marker_conflict:unavailable_with_value")
        # A stated partial, probable or none-reported marker
        # transcribes as stated; upgrading it to measured
        # would accept figures the reply only partly claimed.
        marker = markers.pop() if len(markers) == 1 and \
            markers <= {"partial", "probable", "predicted",
                        "none_reported"} else "measured"
        record["basis"] = marker
        record["status"] = marker
        if field == "xg" and xg_basis:
            # Stated basis transcribes; unstated basis is never
            # invented here and quarantines in the validator.
            record["xg_basis"] = xg_basis
        if isinstance(value, dict):
            identity_keys = {
                "team", "competition", "league", "scope",
                "season", "as_of", "sample", "matches_sample",
                "source", "source_urls", "status", "xg_basis",
                "_wave2_conflicts", "_duplicate_wave2",
                "_reply_key", "_raw"}
            for key, item in value.items():
                if key in identity_keys:
                    continue
                if key == "basis":
                    # A value-dict basis naming the expected
                    # goals basis transcribes as xg_basis; any
                    # other basis wording was judged as a marker
                    # above and never overwrites measured.
                    if field == "xg" and item in (
                            "expected_goals", "unavailable"):
                        if record.get("xg_basis") and \
                                record["xg_basis"] != item:
                            conflicts.append(
                                "xg_basis_conflict:%s,%s" % (
                                    record["xg_basis"], item))
                        elif not record.get("xg_basis"):
                            record["xg_basis"] = item
                    continue
                if key in record and record[key] != item:
                    conflicts.append("value_conflict:%s" % key)
                    continue
                record[key] = item
            if field == "halves":
                for short, canonical in (
                        ("1h_gf", "first_half_goals_for"),
                        ("1h_ga", "first_half_goals_against"),
                        ("2h_gf", "second_half_goals_for"),
                        ("2h_ga", "second_half_goals_against")):
                    if short in record:
                        record.setdefault(
                            canonical, record.pop(short))
        elif field == "clean_sheets" and isinstance(
                value, (int, float)) \
                and not isinstance(value, bool):
            record["clean_sheets"] = value
        elif field == "btts_rate" and isinstance(
                value, (int, float)) \
                and not isinstance(value, bool):
            record["btts_count"] = value
        elif field == "recent_results" and isinstance(value, list):
            record["matches"] = value
        else:
            # Scalar rate, xg or form-string values do not state
            # for/against, per-match or dated matches. Keep the
            # stated value named and let figures-missing
            # quarantine it; never guess the missing half.
            record["stated_value"] = value
    if conflicts:
        record["_wave2_conflicts"] = sorted(set(conflicts))
    return record


def _wave2_rest_days(value):
    """Stated days rest from a rest entry value, else None."""
    if isinstance(value, dict):
        return value.get("rest_days", value.get("days_rest"))
    if isinstance(value, (int, float)) \
            and not isinstance(value, bool):
        return value
    return None


def _wave2_matches14(value):
    """Stated matches in the last 14 days, else None."""
    if isinstance(value, dict):
        for key in ("matches_last_14_days",
                    "league_matches_last_14_days",
                    "matches_prior_14_days"):
            if value.get(key) is not None:
                return value[key]
    return None


def _wave2_records(bundle, pending_items):
    """Canonical records dict from wave2 list or data-map reply.

    Returns None when the reply carries neither shape, so a
    summary-only return stays bundle_records_missing. Per-team
    injuries, lineups and rest entries merge into the fixture
    event records; rest values enrich a stated lineups record
    and fill the rest record, because the canonical shape for
    both carries days rest, but rest alone never creates a
    lineups answer. Duplicate entries for one task are kept
    as a list marker the split then blocks by name, never
    first-wins. Duplicate, wrong-team or season-conflicting
    event entries quarantine the merged event record by name,
    never last-wins and never silently dropped.
    """
    if not isinstance(bundle, dict):
        return None
    entries, malformed = [], 0
    listed = bundle.get("records")
    if isinstance(listed, list):
        for entry in listed:
            if isinstance(entry, dict):
                entries.append(entry)
            else:
                malformed += 1
    data = bundle.get("data")
    if isinstance(data, dict):
        sources = bundle.get("sources") \
            if isinstance(bundle.get("sources"), dict) else {}
        sample_map = bundle.get("sample") \
            if isinstance(bundle.get("sample"), dict) else {}
        for key, value in data.items():
            parts = str(key).split("|")
            if len(parts) < 2 or len(parts) > 4 or not parts[0]:
                malformed += 1
                continue
            team = parts[1]
            side = _side_for(team, bundle.get("home"),
                             bundle.get("away"))
            sample = None
            if side and isinstance(sample_map.get(side), dict):
                sample = sample_map[side].get("matches")
            entries.append({
                "key": key, "field": parts[0], "team": team,
                "league": parts[2] if len(parts) > 2 else None,
                "season": parts[3] if len(parts) > 3 else None,
                "value": value, "sample": sample,
                "source": sources.get(key)})
    if not entries:
        return None
    pending_home = pending_away = None
    for item in pending_items:
        pending_home = pending_home or item.get("home")
        pending_away = pending_away or item.get("away")
    home = pending_home or bundle.get("home")
    away = pending_away or bundle.get("away")
    # A reply envelope naming different sides than the fixture
    # contradicts the fixture identity: every record it
    # produced quarantines by name, and per-team entries merge
    # onto the fixture sides, never the envelope sides.
    global_conflicts = []
    identity = bundle.get("identity")
    if identity is not None and not isinstance(identity, dict):
        global_conflicts.append("envelope_identity_malformed")
        identity = {}
    identity = identity or {}
    for side, stated_side, pending_side in (
            ("home", bundle.get("home"), pending_home),
            ("away", bundle.get("away"), pending_away),
            ("home", identity.get("home"), pending_home),
            ("away", identity.get("away"), pending_away)):
        if stated_side and pending_side and _norm_team(
                stated_side) != _norm_team(pending_side):
            global_conflicts.append(
                "envelope_side_conflict:%s:%s" % (side, stated_side))
    pending_leagues = {_norm_team(i.get("league"))
                       for i in pending_items if i.get("league")}
    pending_leagues |= {_norm_team(_data_league(i))
                        for i in pending_items if _data_league(i)}
    for stated_league in (bundle.get("league"),
                          identity.get("league")):
        if stated_league and pending_leagues and _norm_team(
                stated_league) not in pending_leagues:
            global_conflicts.append(
                "envelope_league_conflict:%s" % stated_league)
    pending_event = next(
        (str(i["event_id"]) for i in pending_items
         if i.get("event_id")), None)
    for stated_event in (identity.get("event_id"),):
        if stated_event and pending_event and str(
                stated_event) != pending_event:
            global_conflicts.append(
                "envelope_event_id_conflict:%s" % stated_event)
    if isinstance(listed, list) and listed and isinstance(
            data, dict) and data:
        global_conflicts.append("envelope_records_data_conflict")
    if any("|" in str(k) for k in bundle):
        global_conflicts.append("envelope_flat_records_conflict")
    if isinstance(data, dict) and isinstance(
            bundle.get("sources"), dict) and set(
                bundle["sources"]) - set(data):
        global_conflicts.append("envelope_sources_conflict")
    if malformed:
        global_conflicts.append(
            "malformed_wave2_entry:%d" % malformed)
    pending_fields = {i["field"] for i in pending_items}
    records, event_parts = {}, {}

    def put(key, record):
        if key in records:
            records[key] = {"_duplicate_wave2": True}
        else:
            records[key] = record

    for entry in entries:
        raw_field = str(entry.get("field") or "")
        if not raw_field and entry.get("key"):
            raw_field = str(entry["key"]).split("|")[0]
        field = WAVE2_FIELD_ALIASES.get(raw_field, raw_field)
        team = entry.get("team")
        if not team and isinstance(entry.get("value"), dict):
            team = entry["value"].get("team")
        if not team and entry.get("key"):
            parts = str(entry["key"]).split("|")
            team = parts[1] if len(parts) > 1 else None
            entry = dict(entry, team=team,
                         league=entry.get("league")
                         or (parts[2] if len(parts) > 2 else None))
        group = WAVE2_EVENT_GROUPS.get(raw_field) \
            or WAVE2_EVENT_GROUPS.get(field)
        if group:
            event_parts.setdefault(group, []).append(
                (group, team, entry))
            continue
        record = _wave2_entry_record(field, entry, bundle)
        league = record.get("competition") or ""
        put("%s|%s|%s|" % (
            field, _norm_team(record.get("team") or team),
            _norm_team(league)), record)

    def event_record(parts):
        """Merged event record identity from the reply envelope.

        Conflicting stated seasons or as_of dates, duplicate
        per-team entries and named third-team entries are
        carried as named conflicts for the validator; the
        merge never picks a winner and never drops an entry.
        """
        record = {"season": bundle.get("season"),
                  "as_of": bundle.get("as_of"),
                  "source_urls": []}
        conflicts = []
        envelope_identity = bundle.get("identity") \
            if isinstance(bundle.get("identity"), dict) else {}
        for stamp in ("season", "as_of"):
            stated_values = {
                str(entry[stamp]) for _g, _t, entry in parts
                if entry.get(stamp)}
            stated_values |= {
                str(entry["value"][stamp])
                for _g, _t, entry in parts
                if isinstance(entry.get("value"), dict)
                and entry["value"].get(stamp)}
            stated_values |= {
                str(entry["key"]).split("|")[3]
                for _g, _t, entry in parts
                if stamp == "season" and entry.get("key")
                and len(str(entry["key"]).split("|")) > 3
                and str(entry["key"]).split("|")[3]}
            if bundle.get(stamp):
                stated_values.add(str(bundle[stamp]))
            if envelope_identity.get(stamp):
                stated_values.add(str(envelope_identity[stamp]))
            stated = sorted(stated_values)
            if len(stated) > 1:
                conflicts.append("%s_conflict:%s"
                                 % (stamp, ",".join(stated)))
            elif stated:
                record[stamp] = stated[0]
        referee_names = {
            _norm_team(entry["value"] if isinstance(
                entry.get("value"), str) else
                entry["value"].get("name"))
            for group, _t, entry in parts if group == "referee"
            and (isinstance(entry.get("value"), str)
                 or (isinstance(entry.get("value"), dict)
                     and entry["value"].get("name")))}
        referee_names.discard("")
        if len(referee_names) > 1:
            conflicts.append("referee_conflict:%s"
                             % ",".join(sorted(referee_names)))
        seen = set()
        for group, team, entry in parts:
            # Referee entries stated per side are one fact:
            # distinct names conflict above, the same or a
            # null name beside a stated name merges.
            if group != "referee":
                identity = (group, _norm_team(team) or "both")
                if identity in seen:
                    conflicts.append("duplicate_wave2_event:%s:%s"
                                     % (group, team))
                seen.add(identity)
            side = _side_for(team, home, away)
            if team and str(team).lower() != "both" and not side:
                conflicts.append("wrong_team_event_entry:%s:%s"
                                 % (group, team))
            value = entry.get("value")
            stated_value = value if isinstance(value, dict) else {}
            key_parts = str(entry.get("key") or "").split("|")
            if len(key_parts) > 1 and key_parts[0]:
                key_group = WAVE2_EVENT_GROUPS.get(
                    key_parts[0]) or WAVE2_EVENT_GROUPS.get(
                        WAVE2_FIELD_ALIASES.get(
                            key_parts[0], key_parts[0]))
                if key_group != group:
                    conflicts.append(
                        "key_field_conflict:%s" % key_parts[0])
                key_team = key_parts[1]
                if key_team and team and _norm_team(
                        key_team) != _norm_team(team):
                    conflicts.append(
                        "key_team_conflict:%s" % key_team)
            for stated_league in (
                    entry.get("league"), entry.get("competition"),
                    stated_value.get("league"),
                    stated_value.get("competition"),
                    key_parts[2] if len(key_parts) > 2 else None):
                if stated_league and pending_leagues and \
                        _norm_team(stated_league) not in \
                        pending_leagues:
                    conflicts.append("league_conflict:%s:%s"
                                     % (group, stated_league))
            if stated_value.get("team") and team and _norm_team(
                    stated_value["team"]) != _norm_team(team):
                conflicts.append("value_team_conflict:%s"
                                 % stated_value["team"])
            entry_markers, marker_conflicts = _wave2_markers([
                ("status", entry.get("status")),
                ("basis", entry.get("basis")),
                ("status", stated_value.get("status")),
                ("basis", stated_value.get("basis"))])
            envelope_markers, _ignored = _wave2_markers([
                ("status", bundle.get("status")),
                ("basis", bundle.get("basis"))], envelope=True)
            entry_markers |= envelope_markers
            conflicts.extend(marker_conflicts)
            content = (
                isinstance(value, list) if group == "injuries"
                else bool(value.get("name")) if group == "referee"
                and isinstance(value, dict)
                else bool(value) if group == "referee"
                else _wave2_rest_days(value) is not None
                if group == "rest"
                else bool(value.get("players"))
                if isinstance(value, dict)
                else bool(value))
            if "unavailable" in entry_markers and content:
                conflicts.append(
                    "marker_conflict:unavailable_with_value:%s"
                    % group)
            if "measured" in entry_markers and value is None:
                conflicts.append(
                    "marker_conflict:measured_null_value:%s" % group)
            if "partial" in entry_markers:
                conflicts.append(
                    "marker_conflict:partial:%s" % group)
            if entry_markers & {"probable", "predicted"} \
                    and group != "lineups":
                conflicts.append(
                    "marker_conflict:probable:%s" % group)
            if "none_reported" in entry_markers and not (
                    group == "injuries"
                    and isinstance(value, list) and not value):
                conflicts.append(
                    "marker_conflict:none_reported:%s" % group)
            if entry_markers & set(WAVE2_BAD_MARKERS):
                conflicts.append("marker_conflict:%s:%s" % (
                    group, ",".join(sorted(
                        entry_markers & set(WAVE2_BAD_MARKERS)))))
            if group in ("injuries", "lineups", "rest") \
                    and not side and (
                        not team
                        or str(team).lower() == "both"):
                # Per-team content with no stated side cannot
                # merge onto either team; dropping it would
                # terminalise the task on content never read.
                conflicts.append("event_team_missing:%s" % group)
            if group == "injuries" and value is not None \
                    and not isinstance(value, list):
                conflicts.append(
                    "untranscribable_wave2_event:injuries:%s" % team)
            if group == "lineups" and value is not None and not (
                    (isinstance(value, list) and value)
                    or (isinstance(value, str) and value.strip())
                    or (isinstance(value, dict) and isinstance(
                        value.get("players"), list)
                        and value["players"])):
                conflicts.append(
                    "untranscribable_wave2_event:lineups:%s" % team)
            if group == "rest" and value is not None \
                    and _wave2_rest_days(value) is None:
                conflicts.append(
                    "untranscribable_wave2_event:rest:%s" % team)
            if group == "referee" and value is not None and not (
                    (isinstance(value, str) and value.strip())
                    or (isinstance(value, dict)
                        and value.get("name"))):
                conflicts.append(
                    "untranscribable_wave2_event:referee:%s" % team)
            for source in (entry.get("source"),
                           entry.get("source_urls"),
                           stated_value.get("source"),
                           stated_value.get("source_urls"),
                           bundle.get("source"),
                           bundle.get("source_urls")):
                for url in _wave2_sources(source):
                    if url not in record["source_urls"]:
                        record["source_urls"].append(url)
        if conflicts:
            record["_wave2_conflicts"] = sorted(set(conflicts))
        return {k: v for k, v in record.items() if v is not None}

    injuries = event_parts.get("injuries", [])
    referee = event_parts.get("referee", [])
    if injuries or referee:
        record = event_record(injuries + referee)
        stated = False
        for _group, team, entry in referee:
            if entry.get("value"):
                record["referee"] = entry["value"] \
                    if isinstance(entry["value"], str) else \
                    entry["value"].get("name") \
                    if isinstance(entry["value"], dict) else None
                stated = stated or bool(record["referee"])
        for _group, team, entry in injuries:
            side = _side_for(team, home, away)
            value = entry.get("value")
            if side and isinstance(value, list):
                record["%s_unavailable" % side] = value
                # An empty list states none reported for that
                # side: measured content needing its source,
                # never an unavailable terminal.
                stated = True
            elif side and value is None:
                record.setdefault("%s_unavailable" % side, None)
        record.setdefault("referee", None)
        record.setdefault("home_unavailable", None)
        record.setdefault("away_unavailable", None)
        record["status"] = "measured" if stated else "unavailable"
        if not stated:
            record["source_urls"] = []
        put("referee_injuries|event", record)
    lineups = event_parts.get("lineups", [])
    rest = event_parts.get("rest", [])
    if lineups or rest:
        # Each target answers only from its own entries: rest
        # enriches a lineups record that states lineup news,
        # but null lineups beside rest stays unavailable and
        # lineups alone never manufactures a rest answer.
        # Sources likewise prove only their own target.
        wanted = []
        if lineups:
            wanted.append("lineups_availability")
        if rest:
            wanted.append("rest_congestion")
        targets = [f for f in wanted if f in pending_fields] \
            or wanted[:1]
        for target in targets:
            if target == "lineups_availability":
                # Rest enriches only a lineups record that
                # states lineup news, and the enriching rest
                # entries are then judged with it: identity,
                # season, as_of, league, markers and sources
                # all travel, so a conflicting rest fact can
                # never launder into an accepted lineups
                # record while the rest target quarantines.
                # Null lineups beside rest answers from its
                # own entries alone and stays unavailable.
                stated_news = any(
                    _side_for(team, home, away) and (
                        (isinstance(entry.get("value"), dict)
                         and entry["value"].get("players"))
                        or (isinstance(entry.get("value"), list)
                            and entry["value"])
                        or (isinstance(entry.get("value"), str)
                            and entry["value"].strip()))
                    for _group, team, entry in lineups)
                parts = lineups + rest if stated_news else lineups
            else:
                parts = rest
            record = event_record(parts)
            conflicts = list(record.get("_wave2_conflicts") or [])
            stated = False
            if target == "lineups_availability":
                own_figures = {}
                for _group, team, entry in lineups:
                    side = _side_for(team, home, away)
                    value = entry.get("value")
                    if not side or not value:
                        continue
                    if isinstance(value, dict) \
                            and isinstance(
                                value.get("players"), list):
                        record["%s_lineup_news" % side] = \
                            ", ".join(
                                str(p) for p in value["players"])
                    elif isinstance(value, list):
                        record["%s_lineup_news" % side] = \
                            ", ".join(str(p) for p in value)
                    elif isinstance(value, str):
                        record["%s_lineup_news" % side] = value
                    stated = stated or bool(
                        record.get("%s_lineup_news" % side))
                    # A rest figure stated inside the lineups
                    # value is transcribed, never silently
                    # replaced by the rest entry beside it.
                    for figure, stated_figure in (
                            ("days_rest",
                             _wave2_rest_days(value)),
                            ("matches_last_14_days",
                             _wave2_matches14(value))):
                        if stated_figure is not None:
                            record["%s_%s" % (side, figure)] = \
                                stated_figure
                            own_figures[(side, figure)] = \
                                stated_figure
                if stated:
                    for _group, team, entry in rest:
                        side = _side_for(team, home, away)
                        if not side:
                            continue
                        for figure, stated_figure in (
                                ("days_rest", _wave2_rest_days(
                                    entry.get("value"))),
                                ("matches_last_14_days",
                                 _wave2_matches14(
                                     entry.get("value")))):
                            if stated_figure is None:
                                continue
                            own = own_figures.get((side, figure))
                            if own is not None and \
                                    own != stated_figure:
                                conflicts.append(
                                    "%s_conflict:%s:%s,%s" % (
                                        figure, side, own,
                                        stated_figure))
                            else:
                                record["%s_%s" % (
                                    side, figure)] = stated_figure
            else:
                for _group, team, entry in rest:
                    side = _side_for(team, home, away)
                    if not side:
                        continue
                    days = _wave2_rest_days(entry.get("value"))
                    if days is not None:
                        record["%s_days_rest" % side] = days
                        stated = True
                    matches14 = _wave2_matches14(
                        entry.get("value"))
                    if matches14 is not None:
                        record["%s_matches_last_14_days"
                               % side] = matches14
                        stated = True
            if conflicts:
                record["_wave2_conflicts"] = sorted(set(conflicts))
            record["status"] = "measured" if stated \
                else "unavailable"
            record["basis"] = record["status"]
            if not stated:
                record["source_urls"] = []
            put("%s|event" % target, record)
    if global_conflicts:
        for record in records.values():
            if isinstance(record, dict) and not record.get(
                    "_duplicate_wave2"):
                record["_wave2_conflicts"] = sorted(set(
                    record.get("_wave2_conflicts") or [])
                    | set(global_conflicts))
    return records


def split_bundle(bundle, pending_items, expected_event_id=None):
    """Split a bundle reply into canonical records by dedupe_key.

    The reply is bound to its fixture: a stated event_id that
    differs from the expected fixture refuses the whole bundle.
    Key shapes observed live match only deterministically: exact
    key, trailing pipe dropped, fixture fields keyed |event or
    |sr:match:<id>, and team tokens equal after club suffixes
    are removed (Hull City FC against Hull City). A bare prefix
    never matches. Duplicate, ambiguous or extra records for a
    task quarantine that task: its record is removed and the
    problem names the dedupe_key, never first-wins and never
    silently dropped. Extra records for no pending task are
    named extra and retained in problems only.
    Returns (records keyed by pending dedupe_key, problems).
    """
    if isinstance(bundle, str):
        start, end = bundle.find("{"), bundle.rfind("}")
        try:
            bundle = json.loads(bundle[start:end + 1])
        except (ValueError, IndexError):
            return {}, ["bundle_not_json_object"]
    if expected_event_id is None:
        for item in pending_items:
            if item.get("event_id"):
                expected_event_id = str(item["event_id"])
                break
            _field, token = _key_parts(item["dedupe_key"])
            if token.startswith("sr:"):
                expected_event_id = token
                break
    stated_event = bundle.get("event_id") if isinstance(
        bundle, dict) else None
    nested_identity = bundle.get("identity") if isinstance(
        bundle, dict) else None
    if stated_event is None and isinstance(
            nested_identity, dict):
        stated_event = nested_identity.get("event_id")
    if stated_event is not None and expected_event_id is not None \
            and str(stated_event) != str(expected_event_id):
        problems = ["event_id_mismatch:stated_%s_expected_%s"
                    % (stated_event, expected_event_id)]
        problems.extend("missing:%s" % i["dedupe_key"]
                        for i in pending_items)
        return {}, problems
    records = None
    if isinstance(bundle, dict):
        records = bundle.get("records")
        if isinstance(records, dict) and records and (
                (isinstance(bundle.get("data"), dict)
                 and bundle["data"])
                or any("|" in str(k) for k in bundle)):
            # Two reply shapes in one envelope: neither wins
            # silently, every record quarantines by name.
            records = {
                k: dict(v, _wave2_conflicts=sorted(set(
                    (v.get("_wave2_conflicts") or [])
                    + ["envelope_records_data_conflict"])))
                if isinstance(v, dict) else v
                for k, v in records.items()}
        if not isinstance(records, dict):
            # Wave2 records list or data map, normalised first.
            records = _wave2_records(bundle, pending_items)
        if not isinstance(records, dict):
            # Flat bundle: record keys beside event_id, no wrapper.
            records = {k: v for k, v in bundle.items()
                       if k != "event_id" and "|" in str(k)}
    if not isinstance(records, dict) or not records:
        return {}, ["bundle_records_missing"]
    by_exact = {i["dedupe_key"]: i for i in pending_items}
    matched, problems, blocked = {}, [], set()

    def block(item, problem):
        blocked.add(item["dedupe_key"])
        matched.pop(item["dedupe_key"], None)
        problems.append(problem)

    for key, value in records.items():
        item = by_exact.get(key)
        if item is not None and isinstance(value, dict) \
                and value.get("_duplicate_wave2"):
            block(item, "duplicate:%s:%s"
                  % (item["dedupe_key"], key))
            continue
        if item is not None:
            if item["dedupe_key"] in matched or \
                    item["dedupe_key"] in blocked:
                block(item, "duplicate:%s:%s"
                      % (item["dedupe_key"], key))
            else:
                matched[item["dedupe_key"]] = dict(
                    value, _reply_key=key) \
                    if isinstance(value, dict) else value
            continue
        field, token = _key_parts(key)
        parts = str(key).split("|")
        league_token = parts[2] if len(parts) > 2 else ""
        candidates, related = [], []
        for pending in pending_items:
            pfield, ptoken = _key_parts(pending["dedupe_key"])
            if pfield != field:
                continue
            if token in ("event",) or token.startswith("sr:"):
                if ptoken in ("event",) or ptoken.startswith("sr:"):
                    if token.startswith("sr:") and \
                            expected_event_id is not None and \
                            token != str(expected_event_id):
                        related.append(pending)
                    else:
                        candidates.append(pending)
                continue
            team_match = bool(_norm_team(token)) and (
                _norm_team(token) == _norm_team(ptoken)
                or _norm_team(token)
                == _norm_team(pending.get("team")))
            if not team_match:
                continue
            league = pending.get("league")
            if league_token and league and _norm_team(
                    league_token) not in (
                        _norm_team(league),
                        _norm_team(_data_league(pending))):
                related.append(pending)
            else:
                candidates.append(pending)
        if len(candidates) == 1:
            item = candidates[0]
            if isinstance(value, dict) \
                    and value.get("_duplicate_wave2"):
                block(item, "duplicate:%s:%s"
                      % (item["dedupe_key"], key))
                continue
            if item["dedupe_key"] in matched or \
                    item["dedupe_key"] in blocked:
                block(item, "duplicate:%s:%s"
                      % (item["dedupe_key"], key))
            else:
                matched[item["dedupe_key"]] = dict(
                    value, _reply_key=key) \
                    if isinstance(value, dict) else value
        elif len(candidates) > 1:
            for candidate in candidates:
                block(candidate, "ambiguous:%s:%s"
                      % (candidate["dedupe_key"], key))
        elif len(related) == 1:
            # One field and team match with a differing league
            # token is that task's answer: the validator names
            # competition_mismatch instead of the split hiding
            # it as extra plus missing. A second record for the
            # same task still blocks as duplicate.
            item = related[0]
            if isinstance(value, dict) \
                    and value.get("_duplicate_wave2"):
                block(item, "duplicate:%s:%s"
                      % (item["dedupe_key"], key))
            elif item["dedupe_key"] in matched or \
                    item["dedupe_key"] in blocked:
                block(item, "duplicate:%s:%s"
                      % (item["dedupe_key"], key))
            else:
                matched[item["dedupe_key"]] = dict(
                    value, _reply_key=key) \
                    if isinstance(value, dict) else value
        elif related:
            for candidate in related:
                block(candidate, "extra:%s:%s"
                      % (candidate["dedupe_key"], key))
        else:
            problems.append("extra:%s" % key)
    problems.extend("missing:%s" % i["dedupe_key"]
                    for i in pending_items
                    if i["dedupe_key"] not in matched
                    and i["dedupe_key"] not in blocked)
    return matched, problems


RATE_ALIASES = {
    "shots_on_target_for_against": "shots_on_target",
    "big_chances_for_against": "big_chances",
    "shots_for_against": "shots",
    "corners_for_against": "corners",
}
STRUCTURAL_FIELDS = ("home_away_splits", "halves", "clean_sheets",
                     "btts_rate", "recent_results")


def _is_bare_domain(url):
    """True when a source names a site but no team or page path."""
    text = str(url or "").strip()
    rest = text.split("://", 1)[-1]
    path = rest.split("/", 1)[1] if "/" in rest else ""
    return not path.strip("/")


def _source_urls(value):
    """Urls from source string, list or null, order preserved."""
    if value is None:
        return []
    if isinstance(value, list):
        urls = []
        for entry in value:
            urls.extend(_source_urls(entry))
        return urls
    return re.findall(r"https?://[^\s;,]+", str(value))


def _merge(out, key, value, problems):
    """Set canonical key, conflict named never silently picked."""
    if value is None:
        out.setdefault(key, None)
    elif key not in out or out[key] is None:
        out[key] = value
    elif out[key] != value:
        problems.append("alias_conflict:%s" % key)


def _player(entry):
    """Player object from object or 'Name (out - reason)' string."""
    if isinstance(entry, dict):
        player = dict(entry)
        if isinstance(player.get("status"), str):
            player["status"] = player["status"].strip().lower()
        return player
    text = str(entry)
    match = re.match(r"(.+?)\s*\(([^)]*)\)\s*$", text)
    if match:
        name, note = match.group(1).strip(), match.group(2).lower()
    elif ":" in text:
        name, note = [part.strip() for part in text.split(":", 1)]
        note = note.lower()
    else:
        name, note = text.strip(), ""
    if "suspend" in note:
        status = "suspended"
    elif "doubt" in note:
        status = "doubtful"
    elif note:
        status = "injured"
    else:
        status = "unknown"
    return {"player": name, "status": status}


def _split_side(value):
    """Played, goals for and against from nested split shapes."""
    if isinstance(value, dict):
        played = value.get("played")
        if played is None:
            parts = [value.get(k) for k in
                     ("won", "W", "drawn", "D", "lost", "L")]
            wins = value.get("won", value.get("W"))
            draws = value.get("drawn", value.get("D"))
            losses = value.get("lost", value.get("L"))
            if None not in (wins, draws, losses):
                played = wins + draws + losses
        return (played,
                value.get("goals_for", value.get("GF")),
                value.get("goals_against", value.get("GA")))
    match = re.match(
        r"(\d+)-(\d+)-(\d+)\s+GF(\d+)\s+GA(\d+)",
        str(value or ""))
    if match:
        wins, draws, losses, gf, ga = (
            int(match.group(i)) for i in range(1, 6))
        return wins + draws + losses, gf, ga
    return None, None, None


def _side_for(token, home, away):
    """Home or away only on full normalised team equality.

    Club suffixes are removed by _norm_team, so Hull City FC
    matches Hull City. A bare prefix such as Norwich against
    Norwich City never matches and the record quarantines.
    """
    norm = _norm_team(token)
    if not norm:
        return None
    if home and norm == _norm_team(home):
        return "home"
    if away and norm == _norm_team(away):
        return "away"
    return None


def normalise_record(field, record, item=None):
    """Canonicalise one bundle record, problems named not hidden.

    Deterministic unwrap of every shape observed live:
    sample/source/status/data wrappers, source
    string, list or null, nested splits, recent arrays, halves
    variants, count and rate, rate aliases, injury strings,
    team suffix aliases. Identity, competition, season and
    basis are never filled from the pending item; missing or
    unrecognised values quarantine for a re-ask. Raw record
    preserved under _raw.
    Conflicting canonical and alias values quarantine, never a
    silent pick. A measured record whose every source is a bare
    domain quarantines: a domain alone does not prove the team
    page. Referee unavailable null lists stay null, meaning
    unknown, never empty meaning none reported.
    Returns (record, problems); input is never mutated.
    """
    item = item or {}
    if record is None:
        # A bare null states no team, season or basis. Identity
        # is never filled from the pending item, so the task
        # quarantines and is re-asked in the exact shape.
        return {"_raw": None}, ["record_null_identity_missing"]
    if not isinstance(record, dict):
        return record, ["record_not_object"]
    out = dict(record)
    out["_raw"] = record
    problems = []
    # Wave2 merge conflicts (duplicate, wrong-team or
    # season-conflicting event entries) quarantine by name.
    for conflict in out.pop("_wave2_conflicts", None) or []:
        problems.append(str(conflict))
    # data wrapper: dict merges, list is recent matches, null with
    # unavailable status stays unavailable.
    data = out.pop("data", None)
    if isinstance(data, dict):
        for key, value in data.items():
            _merge(out, key, value, problems)
    elif isinstance(data, list):
        _merge(out, "matches", data, problems)
    # figures wrapper: dict merges, null beside unavailable
    # status stays unavailable with every figure null.
    figures = out.pop("figures", None)
    if isinstance(figures, dict):
        for key, value in figures.items():
            _merge(out, key, value, problems)
    # Identity stated in the reply key itself transcribes;
    # identity is still never filled from the pending item.
    reply_key = out.get("_reply_key")
    if reply_key:
        parts = str(reply_key).split("|")
        if len(parts) > 1 and parts[1] and not parts[1].startswith(
                "sr:") and parts[1] != "event":
            out.setdefault("team", parts[1])
        if len(parts) > 2 and parts[2]:
            out.setdefault("competition", parts[2])
    # sample and source wrappers.
    if "sample" in out:
        _merge(out, "matches_sample", out.pop("sample"), problems)
    if "source" in out:
        urls = _source_urls(out.pop("source"))
        _merge(out, "source_urls", urls or None, problems)
        if not urls and out.get("source_urls") is None:
            out["source_urls"] = []
    # status and basis: long basis text beside measured status.
    status, basis = out.get("status"), out.get("basis")
    if basis not in ("measured", "unavailable", None):
        # Long basis text is provenance wording, never proof of
        # measured. Only a stated measured, unavailable or
        # partial status transcribes; otherwise quarantine.
        out["basis_text"] = basis
        if status in ("measured", "unavailable", "partial"):
            out["basis"] = status
        else:
            out["basis"] = None
            problems.append("basis_unrecognised")
    if status in ("measured", "unavailable", "partial") \
            and out.get("basis") is None:
        out["basis"] = status
    # Identity, competition, season and as-of are never filled
    # from the pending item. A stated team differing only by a
    # club suffix stays as stated in the record and _raw; the
    # validator same-team rule judges it. Missing or wrong
    # identity quarantines for a re-ask, never completed here.
    # Cup fixture, league scope: a record may state the
    # fixture cup as competition beside scope as the team
    # league (the dispatch packet shape). Canonical
    # competition becomes the stated scope so every validator
    # judges league figures against the league, never the cup.
    # Raw reply stays under _raw and the cup name is kept as
    # fixture_competition. Scope is stated, never filled.
    scope = out.get("scope")
    if isinstance(scope, str) and scope.strip():
        out["scope"] = scope.strip()
        competition = out.get("competition")
        if not competition:
            out["competition"] = out["scope"]
        elif _norm_team(competition) != _norm_team(out["scope"]) \
                and item.get("league") and _norm_team(
                    competition) == _norm_team(item["league"]):
            out["fixture_competition"] = competition
            out["competition"] = out["scope"]
    marker = out.get("basis") or out.get("status")
    if field == "xg":
        for alias, canonical in (
                ("for_per_match", "xg_for_per_match"),
                ("against_per_match", "xg_against_per_match"),
                ("for_total", "xg_for_total"),
                ("against_total", "xg_against_total")):
            if alias in out:
                _merge(out, canonical, out[alias], problems)
        if out.get("xg_basis") not in ("expected_goals",
                                       "unavailable"):
            if marker == "unavailable":
                out["xg_basis"] = "unavailable"
            else:
                problems.append("xg_basis_missing_or_unrecognised")
    prefix = RATE_ALIASES.get(field)
    if prefix:
        for side in ("for", "against"):
            alias = "%s_%s_per_match" % (prefix, side)
            if alias in out:
                _merge(out, "%s_per_match" % side, out[alias],
                       problems)
    if field == "halves":
        for half in ("first", "second"):
            for side in ("for", "against"):
                alias = "%s_half_%s_per_match" % (half, side)
                if alias in out:
                    _merge(out, "%s_half_goals_%s_per_match"
                           % (half, side), out[alias], problems)
    if field in ("home_away_splits", "clean_sheets", "btts_rate"):
        for side in ("home", "away"):
            if side in out and not isinstance(
                    out.get("%s_goals_for_per_match" % side),
                    (int, float)):
                played, gf, ga = _split_side(out[side])
                if played:
                    _merge(out, "%s_goals_for_per_match" % side,
                           round(gf / played, 4) if gf is not None
                           else None, problems)
                    _merge(out, "%s_goals_against_per_match" % side,
                           round(ga / played, 4) if ga is not None
                           else None, problems)
        if "count" in out:
            _merge(out, "clean_sheets" if field == "clean_sheets"
                   else "btts_count", out["count"], problems)
        if "rate" in out:
            _merge(out, "clean_sheet_rate" if field == "clean_sheets"
                   else "btts_rate", out["rate"], problems)
    if field == "recent_results":
        matches = out.get("matches") or out.get("results") or \
            out.get("last_10_results")
        if isinstance(matches, list):
            normalised = []
            for match in matches:
                if not isinstance(match, dict):
                    normalised.append(match)
                    continue
                entry = dict(match)
                score = re.match(r"(\d+)\s*-\s*(\d+)",
                                 str(entry.get("score") or ""))
                if score:
                    entry.setdefault("goals_for", int(score.group(1)))
                    entry.setdefault("goals_against",
                                     int(score.group(2)))
                venue = str(entry.get("venue") or "").lower()
                if venue in ("home", "away"):
                    entry["venue"] = "H" if venue == "home" else "A"
                normalised.append(entry)
            out["matches"] = normalised
    if field in ("injuries", "referee_injuries"):
        groups = out.get("injuries_suspensions") or \
            out.get("injuries_by_team") or {}
        home, away = item.get("home"), item.get("away")
        for team_name, players in groups.items() if isinstance(
                groups, dict) else []:
            side = _side_for(team_name, home, away)
            if side and isinstance(players, list):
                _merge(out, "%s_unavailable" % side,
                       [_player(p) for p in players], problems)
        home, away = item.get("home"), item.get("away")
        for key, players in list(out.items()):
            if not isinstance(players, list):
                continue
            for suffix in ("_out", "_doubtful"):
                if key.endswith(suffix):
                    token = key[:-len(suffix)].replace("_", " ")
                    side = _side_for(token, home, away)
                    if side:
                        existing = out.get("%s_unavailable" % side) or []
                        out["%s_unavailable" % side] = existing + [
                            _player(p) for p in players]
        for side in ("home", "away"):
            players = out.get("%s_unavailable" % side)
            if isinstance(players, list):
                out["%s_unavailable" % side] = [
                    _player(p) for p in players]
        if marker == "measured" and out.get("status") is None:
            out["status"] = "measured"
    if field in ("lineups_availability", "rest_congestion"):
        home, away = item.get("home"), item.get("away")
        lineups = out.get("probable_lineups") or {}
        if isinstance(lineups, dict):
            for team_name, players in lineups.items():
                side = _side_for(team_name, home, away)
                if side and players:
                    _merge(out, "%s_lineup_news" % side,
                           ", ".join(str(p) for p in players)
                           if isinstance(players, list)
                           else str(players), problems)
        by_team = out.get("by_team") or {}
        groups = dict(by_team) if isinstance(by_team, dict) else {}
        for key, value in list(out.items()):
            if isinstance(value, dict) and "days_rest" in value:
                groups[key] = value
        for team_name, values in groups.items():
            if not isinstance(values, dict):
                continue
            side = _side_for(team_name, home, away)
            if not side:
                continue
            _merge(out, "%s_days_rest" % side,
                   values.get("days_rest"), problems)
            _merge(out, "%s_matches_last_14_days" % side,
                   values.get("matches_last_14_days",
                              values.get("league_matches_last_14_days",
                                         values.get(
                                             "matches_prior_14_days"))),
                   problems)
        for key, value in list(out.items()):
            if isinstance(value, str) and home and away:
                token = key.replace("_", " ")
                side = _side_for(token, home, away)
                if side and len(value) > 20:
                    _merge(out, "%s_lineup_news" % side, value,
                           problems)
    # Deterministic derivations from stated count and sample:
    # rate is count over sample, halves per-match is total over
    # sample, splits sample is home played plus away played.
    # Nothing is derived when count, total or sample is unstated.
    sample = out.get("matches_sample")
    if field in ("home_away_splits", "clean_sheets", "btts_rate") \
            and not _is_number(sample):
        played = []
        for side in ("home", "away"):
            side_played, _gf, _ga = _split_side(out.get(side))
            played.append(side_played)
        if all(_is_number(p) for p in played):
            out["matches_sample"] = sample = sum(played)
    if _is_number(sample) and sample > 0:
        for count_key, rate_key in (
                ("clean_sheets", "clean_sheet_rate"),
                ("btts_count", "btts_rate")):
            if _is_number(out.get(count_key)) \
                    and not _is_number(out.get(rate_key)):
                out[rate_key] = round(out[count_key] / sample, 4)
        if field == "halves":
            for half in ("first", "second"):
                for side in ("for", "against"):
                    total = out.get(
                        "%s_half_goals_%s" % (half, side))
                    per_match = "%s_half_goals_%s_per_match" % (
                        half, side)
                    if _is_number(total) and not _is_number(
                            out.get(per_match)):
                        out[per_match] = round(total / sample, 4)
    urls = out.get("source_urls")
    if isinstance(urls, list):
        seen, deduped = set(), []
        for url in urls:
            if url not in seen:
                seen.add(url)
                deduped.append(url)
        out["source_urls"] = deduped
    if marker == "measured" and isinstance(out.get("source_urls"), list) \
            and out["source_urls"] and all(
                _is_bare_domain(u) for u in out["source_urls"]):
        problems.append("bare_domain_source_only")
    return out, problems


FIGURE_KEYS = {
    "xg": ("xg_for_per_match", "xg_against_per_match",
           "xg_for_total", "xg_against_total",
           "for_per_match", "against_per_match"),
    "halves": ("first_half_goals_for_per_match",
               "first_half_goals_against_per_match",
               "second_half_goals_for_per_match",
               "second_half_goals_against_per_match"),
    "home_away_splits": ("home_goals_for_per_match",
                         "home_goals_against_per_match",
                         "away_goals_for_per_match",
                         "away_goals_against_per_match"),
    "clean_sheets": ("clean_sheets", "clean_sheet_rate", "count",
                     "rate"),
    "btts_rate": ("btts_count", "btts_rate", "count", "rate"),
}
for _f in RATE_FIELDS:
    FIGURE_KEYS[_f] = ("for_per_match", "against_per_match")
TEAM_FIELDS = frozenset(FIGURE_KEYS) | {"recent_results"}


def _is_number(value):
    """Finite stated number, never a boolean or a string."""
    return isinstance(value, (int, float)) \
        and not isinstance(value, bool) \
        and value == value and abs(value) != float("inf")


def _marker(record):
    """Stated measured or unavailable marker, conflicts named."""
    markers = {record.get(k) for k in ("basis", "status")
               if record.get(k) in ("measured", "unavailable",
                                    "partial", "probable",
                                    "none_reported")}
    if record.get("xg_basis") == "unavailable":
        markers.add("unavailable")
    if "measured" in markers and "unavailable" in markers:
        return "conflict"
    if "unavailable" in markers:
        return "unavailable"
    if markers:
        return sorted(markers)[0]
    return None


def _identity_problems(field, record, item):
    """Stated team, competition and season judged, never filled."""
    from aimode_validation import _competition_matches, same_team
    problems = []
    if field in TEAM_FIELDS:
        if not record.get("team"):
            problems.append("team_missing")
        elif item.get("team") and not same_team(
                item["team"], record.get("team")):
            problems.append("wrong_team")
        data_league = _data_league(item)
        expected = _expected_competition(item, record)
        if not record.get("competition"):
            problems.append("competition_missing")
        elif expected and not _competition_matches(
                expected, record.get("competition")):
            problems.append("competition_mismatch")
        scope = record.get("scope")
        if data_league:
            if scope and not _competition_matches(
                    data_league, scope):
                problems.append("scope_mismatch")
        elif _is_cup_competition(item.get("league")):
            # No data league stated on the item: the record
            # must still state its league scope, and cup-scope
            # figures quarantine. Accepting the cup name here
            # inverted the prompt rule for Bashundhara.
            if not scope:
                problems.append("scope_missing")
            elif _competition_matches(item["league"], scope):
                problems.append("scope_is_fixture_cup")
    if not record.get("season"):
        problems.append("season_missing")
    elif str(record.get("season")).strip() != SEASON:
        problems.append("season_mismatch")
    return problems


def _source_problems(record, item, allow_bare=False):
    """Allowlisted team-page source, same bar as rate fields."""
    from aimode_validation import validate_source_url
    urls = record.get("source_urls")
    if not isinstance(urls, list) or not urls:
        return ["source_url_missing"]
    problems = []
    checks = [validate_source_url(u) for u in urls]
    for check in checks:
        if not check["ok"]:
            if allow_bare and check["reason"] == \
                    "generic_source_url_no_team_page":
                continue
            problems.append(check["reason"])
    if problems:
        return sorted(set(problems))
    team_tokens = set(_norm_team(item.get("team")).split())
    team_tokens |= set(_norm_team(record.get("team")).split())
    competition_tokens = {
        t for t in _norm_team(record.get("competition")).split()
        if t not in ("the", "league", "cup", "division")}
    for url in urls:
        path = str(url).split("://", 1)[-1]
        path = path.split("/", 1)[1] if "/" in path else ""
        path_tokens = set(_norm_team(path).split())
        # Every team token must name the page: a shared generic
        # token such as city never proves the right team page.
        if team_tokens and team_tokens <= path_tokens:
            return []
        if competition_tokens and len(
                competition_tokens & path_tokens) >= min(
                    2, len(competition_tokens)):
            return []
    return ["source_identity_mismatch"]


def _https_source_problems(record):
    """Stated https page source for event fields."""
    urls = record.get("source_urls")
    if not isinstance(urls, list) or not urls:
        return ["source_url_missing"]
    for url in urls:
        text = str(url or "")
        if not text.startswith("https://") or _is_bare_domain(text):
            return ["source_url_not_https_page"]
    return []


def _figures_present(field, record):
    """Any stated figure beside an unavailable marker."""
    if any(record.get(k) is not None
           for k in FIGURE_KEYS.get(field, ())):
        return True
    if field == "recent_results":
        return bool(record.get("matches"))
    if field in ("injuries", "referee_injuries"):
        return bool(record.get("referee")) or bool(
            record.get("home_unavailable")) or bool(
            record.get("away_unavailable")) or record.get(
            "referee_yellow_cards_per_match") is not None
    if field in ("lineups_availability", "rest_congestion"):
        return any(record.get(k) is not None for k in (
            "home_days_rest", "away_days_rest",
            "home_matches_last_14_days",
            "away_matches_last_14_days", "home_lineup_news",
            "away_lineup_news"))
    return False


def _unavailable_problems(field, record, item):
    """Unavailable terminal only after identity and null checks."""
    problems = _identity_problems(field, record, item)
    if _figures_present(field, record):
        problems.append("unavailable_with_figures")
    urls = record.get("source_urls")
    if isinstance(urls, list) and urls:
        problems.extend(_source_problems(
            record, item, allow_bare=True)
            if field in TEAM_FIELDS else
            _https_source_problems(record))
    elif urls not in (None, []):
        problems.append("source_urls_not_list")
    return sorted(set(problems))


# Plausible bounds for structural figures. A season sample above
# 80 matches is implausible, the same bound the rate validator
# applies. A team averaging above 10 goals for or against per
# match over a season sample does not exist; 20 goals in one
# match is beyond any league result in scope. Figures outside
# these bounds quarantine for a re-ask, never clamped.
MAX_SAMPLE_MATCHES = 80
MAX_GOALS_PER_MATCH = 10
MAX_GOALS_ONE_MATCH = 20
# The 2026/27 season starts 1 July 2026. A recent match dated
# before that is previous-season data, which never merges into
# current-season recent form, however coherent its goals look.
SEASON_WINDOW = ((2026, 7, 1), (2027, 6, 30))
# Rates are stated to one, two or four decimal places live, so
# count over sample may differ by one-decimal rounding (0.05).
RATE_ROUNDING_TOLERANCE = 0.051


def _is_count(value):
    """Whole-number count stated as a number, never a boolean."""
    return _is_number(value) and float(value).is_integer()


def _count_rate_problems(record, sample, count_key, rate_keys):
    """Count inside sample and rate coherent with count/sample."""
    problems = []
    count = record.get(count_key)
    if count is not None:
        if not _is_count(count) or count < 0 or (
                _is_count(sample) and count > sample):
            problems.append("count_out_of_range:%s" % count_key)
    for rate_key in rate_keys:
        rate = record.get(rate_key)
        if rate is None:
            continue
        if not _is_number(rate) or rate < 0 or rate > 1:
            problems.append("rate_out_of_range:%s" % rate_key)
        elif _is_count(count) and _is_count(sample) and sample > 0 \
                and abs(rate - count / sample) > \
                RATE_ROUNDING_TOLERANCE:
            problems.append("rate_incoherent:%s" % rate_key)
    return problems


def _per_match_problems(record, keys):
    """Per-match goal figures non-negative and plausible."""
    problems = []
    for key in keys:
        value = record.get(key)
        if value is not None and (not _is_number(value)
                                  or value < 0
                                  or value > MAX_GOALS_PER_MATCH):
            problems.append("per_match_out_of_range:%s" % key)
    return problems


def _recent_problems(record, sample, item):
    """Recent matches coherent in sample, dates and goals.

    The sample is the listed count or the wider season sample
    the list is drawn from, so it must cover every listed
    match and stay inside the plausible season bound. Dates
    must fall in the 2026/27 season window (from 1 July 2026)
    and before kickoff (or on or before the stated as-of
    date), never a previous season or a future result. Goals
    are whole numbers inside a plausible one-match bound,
    half-time never above full time. Win, draw and loss counts
    summed must not pass the sample, and aggregate goals must
    sit inside sample times the one-match bound; both checks
    run whether or not a match list is stated, so an
    impossible aggregate cannot hide behind a missing list.
    Nothing is clamped or repaired.
    """
    from datetime import date
    problems = []
    matches = record.get("matches")
    if not isinstance(matches, list):
        matches = []
    if _is_count(sample) and sample < len(matches):
        problems.append("recent_sample_below_listed")
    if len(matches) > 20:
        problems.append("recent_list_implausible")
    kickoff = str(item.get("kickoff_wat") or "")[:10]
    as_of = str(item.get("as_of") or record.get("as_of") or "")[:10]
    for match in matches:
        if not isinstance(match, dict):
            continue
        for key in ("goals_for", "goals_against"):
            value = match.get(key)
            if not _is_count(value) or value < 0 \
                    or value > MAX_GOALS_ONE_MATCH:
                problems.append("recent_goals_out_of_range")
        for ht_key, ft_key in (("ht_for", "goals_for"),
                               ("ht_against", "goals_against")):
            ht = match.get(ht_key)
            if ht is not None and (not _is_count(ht) or ht < 0
                                   or (_is_count(match.get(ft_key))
                                       and ht > match[ft_key])):
                problems.append("recent_goals_out_of_range")
        text = str(match.get("date") or "")[:10]
        try:
            day = date.fromisoformat(text)
        except ValueError:
            problems.append("recent_date_invalid")
            continue
        if day < date(*SEASON_WINDOW[0]) \
                or day > date(*SEASON_WINDOW[1]):
            problems.append("recent_date_outside_season")
        if kickoff and text >= kickoff:
            problems.append("recent_date_not_before_kickoff")
        elif not kickoff and as_of and text > as_of:
            problems.append("recent_date_after_as_of")
    for key in ("wins", "draws", "losses", "W", "D", "L"):
        value = record.get(key)
        if value is not None and (not _is_count(value) or value < 0
                                  or (_is_count(sample)
                                      and value > sample)):
            problems.append("recent_count_out_of_range:%s" % key)
    # Each stated alias set is summed on its own: six results
    # on a two-match sample quarantine even though every count
    # alone sits inside the sample, and a coherent long-name
    # set cannot mask an impossible short-name set beside it.
    for keys in (("wins", "draws", "losses"), ("W", "D", "L")):
        stated = [record.get(key) for key in keys
                  if _is_count(record.get(key))]
        if stated and _is_count(sample) \
                and sum(stated) > sample:
            problems.append("recent_wdl_above_sample")
    for key in ("goals_for", "goals_against"):
        value = record.get(key)
        if value is not None and (not _is_count(value) or value < 0
                                  or (_is_count(sample)
                                      and value > sample
                                      * MAX_GOALS_ONE_MATCH)):
            problems.append(
                "recent_aggregate_goals_out_of_range:%s" % key)
    return problems


def _structural_figure_problems(field, record, sample, item):
    """Range and coherence of every stated structural figure.

    Applies to the field figures and to any sibling figures the
    record also states (splits records carry clean sheets and
    BTTS rate in the shared schema), so an impossible value
    cannot ride in beside a coherent one and reach consumed.
    """
    problems = []
    if not _is_count(sample) or sample <= 0 \
            or sample > MAX_SAMPLE_MATCHES:
        problems.append("sample_size_implausible")
    problems.extend(_count_rate_problems(
        record, sample, "clean_sheets", ("clean_sheet_rate",)))
    problems.extend(_count_rate_problems(
        record, sample, "btts_count", ("btts_rate",)))
    problems.extend(_per_match_problems(
        record, FIGURE_KEYS["home_away_splits"]
        + FIGURE_KEYS["halves"]))
    for half in ("first", "second"):
        for side in ("for", "against"):
            total = record.get("%s_half_goals_%s" % (half, side))
            if total is None:
                continue
            if not _is_number(total) or total < 0 or (
                    _is_count(sample)
                    and total > sample * MAX_GOALS_PER_MATCH):
                problems.append(
                    "halves_total_out_of_range:%s_%s" % (half, side))
                continue
            per_match = record.get(
                "%s_half_goals_%s_per_match" % (half, side))
            if _is_number(per_match) and _is_count(sample) \
                    and sample > 0 and abs(
                        total / sample - per_match) > max(
                            0.06, 1.0 / sample):
                problems.append(
                    "halves_total_incoherent:%s_%s" % (half, side))
    if field == "recent_results":
        problems.extend(_recent_problems(record, sample, item))
    return problems


def _structural_status(field, record, item=None):
    """Structural verdict with figures, identity and source proof.

    Measured halves, splits, clean sheets, BTTS rate and recent
    results need stated figures, sample, season, team identity
    and an allowlisted team-page source, the same bar as rate
    fields. Stated figures must also sit inside plausible
    ranges and cohere: counts inside the sample, rates 0 to 1
    matching count over sample within rounding, per-match
    goals non-negative and plausible, recent dates inside the
    season and before kickoff with plausible goals. An empty
    or impossible measured record quarantines, never clamped.
    Injuries measured needs a referee, named
    unavailable players with a stated status, or an explicit
    none-reported statement, each with a stated source.
    Unavailable needs identity stated and every figure null.
    """
    item = item or {}
    if not isinstance(record, dict):
        return "quarantined", ["record_not_object"]
    marker = _marker(record)
    if marker == "conflict":
        return "quarantined", ["marker_conflict"]
    if marker == "unavailable":
        problems = _unavailable_problems(field, record, item)
        return ("unavailable", []) if not problems else (
            "quarantined", problems)
    if field in ("lineups_availability", "rest_congestion"):
        problems = _identity_problems(field, record, item)
        problems.extend(_https_source_problems(record))
        numeric = [record.get(k) for k in (
            "home_days_rest", "away_days_rest",
            "home_matches_last_14_days",
            "away_matches_last_14_days")]
        if marker not in ("measured", "partial", "probable"):
            problems.append("basis_not_measured")
        if not any(_is_number(v) for v in numeric) and not (
                record.get("home_lineup_news")
                or record.get("away_lineup_news")):
            problems.append("lineups_content_missing")
        for side in ("home", "away"):
            rest = record.get("%s_days_rest" % side)
            if rest is not None and (not _is_number(rest)
                                     or rest < 0 or rest > 60):
                problems.append("days_rest_out_of_range:%s" % side)
            played = record.get("%s_matches_last_14_days" % side)
            if played is not None and (not _is_count(played)
                                       or played < 0 or played > 14):
                problems.append(
                    "matches_last_14_days_out_of_range:%s" % side)
        if problems:
            return "quarantined", sorted(set(problems))
        missing = [k for k in ("home_lineup_news",
                               "away_lineup_news")
                   if record.get(k) is None]
        return "accepted", ["unavailable_subfield:%s" % k
                            for k in missing]
    if field in ("injuries", "referee_injuries"):
        problems = _identity_problems(field, record, item)
        problems.extend(_https_source_problems(record))
        named = []
        for side in ("home", "away"):
            players = record.get("%s_unavailable" % side)
            if isinstance(players, list):
                named.extend(players)
            elif players is not None:
                problems.append("unavailable_list_not_list")
        valid_named = [p for p in named if isinstance(p, dict)
                       and p.get("player") and p.get("status") in (
                           "injured", "suspended", "doubtful")]
        if len(valid_named) != len(named):
            problems.append("named_player_status_missing")
        none_reported = marker == "none_reported" or \
            record.get("none_reported") is True
        if marker not in ("measured", "none_reported"):
            problems.append("basis_not_measured")
        if not record.get("referee") and not valid_named \
                and not none_reported:
            problems.append("injuries_content_missing")
        for key in ("referee_yellow_cards_per_match",
                    "referee_red_cards_per_match"):
            value = record.get(key)
            if value is not None and (not _is_number(value)
                                      or value < 0 or value > 10):
                problems.append("referee_cards_out_of_range:%s" % key)
        if problems:
            return "quarantined", sorted(set(problems))
        return "accepted", []
    problems = _identity_problems(field, record, item)
    if marker != "measured":
        problems.append("basis_not_measured")
    sample = record.get("matches_sample")
    if not _is_number(sample) or sample <= 0:
        problems.append("sample_size_missing")
    if field == "recent_results":
        matches = record.get("matches")
        if not isinstance(matches, list) or not matches or any(
                not isinstance(m, dict)
                or not _is_number(m.get("goals_for"))
                or not _is_number(m.get("goals_against"))
                or not m.get("date") or not m.get("opponent")
                for m in matches):
            problems.append("recent_matches_missing")
    elif field == "clean_sheets":
        if not _is_number(record.get("clean_sheets")) or not (
                _is_number(record.get("clean_sheet_rate"))
                or _is_number(record.get("rate"))):
            problems.append("figures_missing")
    elif field == "btts_rate":
        if not _is_number(record.get("btts_count")) or not (
                _is_number(record.get("btts_rate"))
                or _is_number(record.get("rate"))):
            problems.append("figures_missing")
    elif any(not _is_number(record.get(k))
             for k in FIGURE_KEYS.get(field, ())):
        problems.append("figures_missing")
    problems.extend(_structural_figure_problems(
        field, record, sample, item))
    problems.extend(_source_problems(record, item))
    if problems:
        return "quarantined", sorted(set(problems))
    return "accepted", []


def _as_of_problems(record, item):
    """As-of fence for every field, structural and event too.

    Every record must state an exact YYYY-MM-DD as_of inside
    the 2026/27 season window, no more than the rate-field
    staleness bar before kickoff, before the kickoff date and
    on or before the board date. A date on the kickoff day
    cannot prove the figures exclude this fixture, so
    kickoff-day and later dates quarantine for a re-ask with
    the prompt cutoff (the day before kickoff, or the board
    date when kickoff is after it). A pre-season or stale
    date is previous-season or old data labelled current and
    quarantines the same way. Parsing is strict full-date,
    never slicing. Kickoff and board date fail closed: when
    either is missing or unparseable, freshness cannot be
    judged and the record quarantines by name instead of
    accepting by omission. Nothing is filled or repaired.
    """
    from datetime import date
    if not isinstance(record, dict):
        return []
    raw = record.get("as_of") or record.get("data_as_of")
    if not raw:
        return ["as_of_missing"]
    as_of = _strict_day(raw)
    if as_of is None:
        return ["as_of_invalid"]
    problems = []
    if as_of < date(*SEASON_WINDOW[0]):
        problems.append("as_of_before_season_window")
    if as_of > date(*SEASON_WINDOW[1]):
        problems.append("as_of_after_season_window")
    kickoff_raw = item.get("kickoff_wat") or item.get("kickoff")
    if not kickoff_raw:
        problems.append("kickoff_missing")
        kickoff = None
    else:
        kickoff = _kickoff_day(kickoff_raw)
        if kickoff is None:
            problems.append("kickoff_invalid")
    if kickoff is not None:
        if as_of >= kickoff:
            problems.append("as_of_not_before_kickoff")
        elif (kickoff - as_of).days > MAX_AS_OF_AGE_DAYS:
            problems.append("as_of_stale")
    board_raw = item.get("board_date") or item.get("as_of")
    if not board_raw:
        problems.append("board_date_missing")
        board = None
    else:
        board = _strict_day(board_raw)
        if board is None:
            problems.append("board_date_invalid")
    if board is not None and as_of > board:
        problems.append("as_of_after_board_date")
    return problems


def validate_split_detail(records, pending_items):
    """Status plus named problems per dedupe_key, adapter applied.

    Unavailable is terminal only from this validator verdict,
    after stated identity, figure-null and source rules pass.
    A contradictory unavailable answer quarantines for a
    re-ask. Measured expected goals also needs stated season,
    competition and an allowlisted team-page source here, so
    an unsourced or wrong-source figure never reaches the
    owner as accepted.
    """
    from aimode_validation import parse_rate_answer
    from aimode_xg import parse_answer
    out = {}
    for item in pending_items:
        key, field = item["dedupe_key"], item["field"]
        record, problems = normalise_record(field, records.get(key), item)
        if key not in records:
            status = "quarantined"
            problems = problems or ["missing_record"]
        elif problems:
            status = "quarantined"
        elif isinstance(record, dict) and _marker(record) in (
                "unavailable", "conflict"):
            if _marker(record) == "conflict":
                status, problems = "quarantined", ["marker_conflict"]
            else:
                problems = _unavailable_problems(field, record, item)
                status = "unavailable" if not problems else \
                    "quarantined"
        elif field == "xg":
            parsed, reasons = parse_answer(record, item.get("team"))
            extra = _identity_problems(field, record, item)
            extra.extend(_source_problems(record, item))
            if parsed and not extra:
                status, problems = "accepted", []
            else:
                status = "quarantined"
                problems = sorted(set(list(reasons) + extra))
        elif field in RATE_FIELDS:
            verdict = parse_rate_answer(
                record, field=field, expected_team=item.get("team"),
                competition=_expected_competition(item, record),
                season=SEASON,
                kickoff=(item.get("kickoff_wat") or "")[:10] or None)
            status, problems = verdict["status"], verdict["reasons"]
            if status == "unavailable":
                # Rate validator unavailable is rechecked against
                # identity and figure-null rules before terminal.
                extra = _unavailable_problems(field, record, item)
                if extra:
                    status, problems = "quarantined", extra
        else:
            status, extra = _structural_status(field, record, item)
            problems = problems + extra
        if key in records:
            fence = _as_of_problems(record, item)
            if fence:
                problems = sorted(set(list(problems) + fence))
                status = "quarantined"
        out[key] = {"status": status, "problems": problems,
                    "record": record}
    return out


def validate_split(records, pending_items):
    """Status per dedupe_key through the existing validators.

    Answered is not consumed; consumption stays with the existing
    owner apply route. Detail and problems live in
    validate_split_detail.
    """
    return {key: verdict["status"] for key, verdict in
            validate_split_detail(records, pending_items).items()}
