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
    wanted = [{"dedupe_key": i["dedupe_key"], "field": i["field"],
               "team": i.get("team")} for i in pending_items]
    shapes = {i["field"]: SCHEMAS[i["field"]] for i in pending_items}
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
        "Record shape per field:\n%s\nRecords wanted:\n%s"
        % (fixture["home"], fixture["away"], fixture["league"],
           fixture["kickoff_wat"], fixture["event_id"],
           fixture["event_id"], len(wanted), SEASON, PREFERRED,
           json.dumps(shapes, indent=1), json.dumps(wanted, indent=1)))


def _norm_team(name):
    """Team identity ignoring case, punctuation and club suffixes."""
    text = re.sub(r"[^a-z0-9 ]", " ", str(name or "").lower())
    words = [w for w in text.split()
             if w not in ("fc", "afc", "cf", "sc", "club")]
    return " ".join(words)


def _key_parts(key):
    """Field and identity token from any observed dedupe key shape."""
    parts = str(key).split("|")
    field = parts[0]
    token = parts[1] if len(parts) > 1 else ""
    return field, token


def split_bundle(bundle, pending_items):
    """Split a bundle reply into canonical records by dedupe_key.

    Key shapes observed live all match deterministically: exact
    key, trailing pipe dropped, fixture fields keyed |event or
    |sr:match:<id>, and team tokens differing only by club suffix
    (Norwich against Norwich City). Ambiguous or unmatched keys
    are named problems, never silently dropped or guessed.
    Returns (records keyed by pending dedupe_key, problems).
    """
    if isinstance(bundle, str):
        start, end = bundle.find("{"), bundle.rfind("}")
        try:
            bundle = json.loads(bundle[start:end + 1])
        except (ValueError, IndexError):
            return {}, ["bundle_not_json_object"]
    records = None
    if isinstance(bundle, dict):
        records = bundle.get("records")
        if not isinstance(records, dict):
            # Flat bundle: record keys beside event_id, no wrapper.
            records = {k: v for k, v in bundle.items()
                       if k != "event_id" and "|" in str(k)}
    if not isinstance(records, dict) or not records:
        return {}, ["bundle_records_missing"]
    by_exact = {i["dedupe_key"]: i for i in pending_items}
    matched, problems, used = {}, [], set()
    for key, value in records.items():
        item = by_exact.get(key)
        if item is None:
            field, token = _key_parts(key)
            candidates = []
            for pending in pending_items:
                pfield, ptoken = _key_parts(pending["dedupe_key"])
                if pfield != field:
                    continue
                if token in ("event",) or token.startswith("sr:"):
                    if ptoken in ("event",) or ptoken.startswith("sr:"):
                        candidates.append(pending)
                elif _norm_team(token) and (
                        _norm_team(ptoken).startswith(
                            _norm_team(token))
                        or _norm_team(token).startswith(
                            _norm_team(ptoken))
                        or _norm_team(pending.get("team")).startswith(
                            _norm_team(token))):
                    candidates.append(pending)
            candidates = [c for c in candidates
                          if c["dedupe_key"] not in matched]
            if len(candidates) == 1:
                item = candidates[0]
            elif len(candidates) > 1:
                problems.append("ambiguous:%s" % key)
                continue
        if item is None:
            problems.append("extra:%s" % key)
            continue
        if item["dedupe_key"] in matched:
            problems.append("duplicate:%s" % key)
            continue
        matched[item["dedupe_key"]] = value
        used.add(key)
    problems.extend("missing:%s" % i["dedupe_key"]
                    for i in pending_items
                    if i["dedupe_key"] not in matched)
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
        return entry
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
    else:
        status = "injured"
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


def normalise_record(field, record, item=None):
    """Canonicalise one bundle record, problems named not hidden.

    Deterministic unwrap of every shape observed live: null
    unavailable, sample/source/status/data wrappers, source
    string, list or null, nested splits, recent arrays, halves
    variants, count and rate, rate aliases, injury strings,
    team suffix aliases. Raw record preserved under _raw.
    Conflicting canonical and alias values quarantine, never a
    silent pick. A measured record whose every source is a bare
    domain quarantines: a domain alone does not prove the team
    page. Referee unavailable null lists stay null, meaning
    unknown, never empty meaning none reported.
    Returns (record, problems); input is never mutated.
    """
    item = item or {}
    if record is None:
        return {"status": "unavailable", "basis": "unavailable",
                "team": item.get("team"),
                "competition": item.get("league"),
                "season": SEASON, "matches_sample": None,
                "for_per_match": None, "against_per_match": None,
                "xg_basis": "unavailable",
                "as_of": item.get("as_of"),
                "source_urls": [], "_raw": None}, []
    if not isinstance(record, dict):
        return record, ["record_not_object"]
    out = dict(record)
    out["_raw"] = record
    problems = []
    # data wrapper: dict merges, list is recent matches, null with
    # unavailable status stays unavailable.
    data = out.pop("data", None)
    if isinstance(data, dict):
        for key, value in data.items():
            _merge(out, key, value, problems)
    elif isinstance(data, list):
        _merge(out, "matches", data, problems)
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
        out["basis_text"] = basis
        out["basis"] = status if status in (
            "measured", "unavailable", "partial") else "measured"
    if status in ("measured", "unavailable", "partial") \
            and out.get("basis") is None:
        out["basis"] = status
    # Identity from the pending item when the record omits it or
    # differs only by club suffix; a real mismatch stays for the
    # validator to quarantine as wrong team.
    expected_team = item.get("team")
    if expected_team:
        if not out.get("team") or _norm_team(out.get("team")) in (
                _norm_team(expected_team),) or _norm_team(
                expected_team).startswith(_norm_team(out.get("team"))):
            out["team"] = expected_team
    if item.get("league") and not out.get("competition"):
        out["competition"] = item["league"]
    out.setdefault("season", SEASON)
    if item.get("as_of") and not out.get("as_of"):
        out["as_of"] = item["as_of"]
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
            out["xg_basis"] = ("unavailable" if marker == "unavailable"
                               else "expected_goals")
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
            if marker is None:
                out["status"] = out["basis"] = "measured"
    if field in ("injuries", "referee_injuries"):
        groups = out.get("injuries_suspensions") or \
            out.get("injuries_by_team") or {}
        home, away = item.get("home"), item.get("away")
        for team_name, players in groups.items() if isinstance(
                groups, dict) else []:
            side = None
            if home and _norm_team(team_name) in (
                    _norm_team(home),) or home and _norm_team(
                    home).startswith(_norm_team(team_name)):
                side = "home"
            elif away and _norm_team(team_name) in (
                    _norm_team(away),) or away and _norm_team(
                    away).startswith(_norm_team(team_name)):
                side = "away"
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
                    side = ("home" if home and _norm_team(
                        home).startswith(_norm_team(token)) else
                        "away" if away and _norm_team(
                            away).startswith(_norm_team(token))
                        else None)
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
                side = ("home" if home and _norm_team(home).startswith(
                    _norm_team(team_name)) else
                    "away" if away and _norm_team(away).startswith(
                        _norm_team(team_name)) else None)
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
            side = ("home" if home and _norm_team(home).startswith(
                _norm_team(team_name)) else
                "away" if away and _norm_team(away).startswith(
                    _norm_team(team_name)) else None)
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
                side = ("home" if _norm_team(home).startswith(
                    _norm_team(token)) else
                    "away" if _norm_team(away).startswith(
                        _norm_team(token)) else None)
                if side and len(value) > 20:
                    _merge(out, "%s_lineup_news" % side, value,
                           problems)
        if marker in ("measured", "probable") and (
                out.get("home_days_rest") is not None
                or out.get("home_lineup_news")):
            out["status"] = "partial"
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


def _structural_status(field, record):
    """Measured or unavailable from basis or status, both read."""
    if not isinstance(record, dict):
        return "quarantined", []
    marker = record.get("basis") or record.get("status")
    if marker in ("unavailable", "unknown", "none_reported"):
        return "unavailable", []
    if field in ("lineups_availability", "rest_congestion"):
        numeric = [record.get(k) for k in (
            "home_days_rest", "away_days_rest",
            "home_matches_last_14_days",
            "away_matches_last_14_days")]
        sources = record.get("source_urls")
        if marker in ("measured", "partial", "probable") and (
                any(isinstance(v, (int, float)) for v in numeric)
                or record.get("home_lineup_news")
                or record.get("away_lineup_news")) \
                and isinstance(sources, list) and sources:
            missing = [k for k in ("home_lineup_news",
                                   "away_lineup_news")
                       if record.get(k) is None]
            return "accepted", ["unavailable_subfield:%s" % k
                                for k in missing]
        return "quarantined", []
    if field in ("injuries", "referee_injuries"):
        if marker == "measured" and record.get("source_urls"):
            return "accepted", []
        return "quarantined", []
    if marker == "measured" and isinstance(
            record.get("source_urls"), list) and record["source_urls"]:
        return "accepted", []
    return "quarantined", []


def validate_split_detail(records, pending_items):
    """Status plus named problems per dedupe_key, adapter applied."""
    from aimode_validation import parse_rate_answer
    from aimode_xg import parse_answer
    out = {}
    for item in pending_items:
        key, field = item["dedupe_key"], item["field"]
        record, problems = normalise_record(field, records.get(key), item)
        if key not in records:
            status = "quarantined"
        elif problems:
            status = "quarantined"
        elif field == "xg":
            parsed, reasons = parse_answer(record, item.get("team"))
            status = ("accepted" if parsed else
                      "unavailable" if any("unavailable" in r
                                           for r in reasons)
                      else "quarantined")
            problems = list(reasons)
        elif field in RATE_FIELDS:
            verdict = parse_rate_answer(
                record, field=field, expected_team=item.get("team"),
                competition=item.get("league"), season=SEASON,
                kickoff=(item.get("kickoff_wat") or "")[:10] or None)
            status, problems = verdict["status"], verdict["reasons"]
        else:
            status, extra = _structural_status(field, record)
            problems = problems + extra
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
