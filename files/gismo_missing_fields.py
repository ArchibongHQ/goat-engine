#!/usr/bin/env python3
"""Missing screenshot fields and the 13 gismo route rows (20 Dec 2026).

Plan sections 3 to 5 and section 9 step 4. Every route here is a
sibling on the same gismo host and prefix the engine already calls.
Nothing in this module prices a match. Every field is display or
shadow only until a promotion gate passes, and no pricing module
reads these keys.

Parsers accept only payload shapes verified in this repo or named in
the plan. An unknown shape returns an explicit unparsed state with
its top level keys. No field name is invented to fill a gap.
"""

ROUTE_ROWS = (
    {"name": "position_history", "scope": "season_team",
     "templates": ("stats_season_teampositionhistory/{season}/{uid}",),
     "purpose": "league position by round"},
    {"name": "scoring_conceding", "scope": "season_team",
     "templates": ("stats_season_teamscoringconceding/{season}/{uid}/10",),
     "purpose": "scoring and conceding splits"},
    {"name": "disciplinary", "scope": "season_team",
     "templates": ("stats_season_teamdisciplinary/{season}/{uid}",),
     "purpose": "cards by team and venue"},
    {"name": "league_summary", "scope": "season",
     "templates": ("stats_season_leaguesummary/{season}",),
     "purpose": "league baselines beside team values"},
    {"name": "form_table", "scope": "season",
     "templates": ("stats_formtable/{season}/2",),
     "purpose": "first half league table context"},
    {"name": "season_meta", "scope": "season",
     "templates": ("stats_season_meta/{season}",),
     "purpose": "season name and dates for labels"},
    {"name": "match_insights", "scope": "match",
     "templates": ("match_insights/{match}",),
     "purpose": "commentary fallback when funfacts are empty"},
    {"name": "match_player_stats", "scope": "played_match",
     "templates": ("stats_match_stats/{match}",),
     "purpose": "per player stats for a played match"},
    {"name": "goal_minutes", "scope": "played_match_and_season",
     "templates": ("stats_match_goalminutes/{match}",
                   "stats_season_goalminutes/{season}"),
     "purpose": "goal minute timing"},
    {"name": "match_lineup", "scope": "match",
     "templates": ("stats_match_lineup/{match}",),
     "purpose": "lineup fallback"},
    {"name": "team_squad", "scope": "team",
     "templates": ("stats_team_squad/{uid}",),
     "purpose": "squad list for the usual lineup fallback"},
    {"name": "transfers", "scope": "team",
     "templates": ("stats_team_transfers/{uid}",),
     "purpose": "transfer context"},
    {"name": "injuries", "scope": "team_and_season",
     "templates": ("stats_team_injuries/{uid}",
                   "stats_season_injurylist/{season}"),
     "purpose": "injury fallback"},
)
for _row in ROUTE_ROWS:
    _row["shadow_only"] = True
    _row["display_only"] = True
    _row["pricing_promotion"] = "none"

_ROWS_BY_NAME = {row["name"]: row for row in ROUTE_ROWS}

# Every route row name must reach a parser. The keys here are the
# route row names exactly as ROUTE_ROWS spells them, and the values
# are the stats_extras parser function names. Rows parsed locally in
# this module are named in LOCAL_PARSER_ROWS. A row in neither map
# must carry an explicit named summary reason in SUMMARY_ONLY_REASONS.
# The targeted test pins this, so a renamed row cannot silently fall
# through to a summary only record again (21 Dec 2026 verification:
# form_table, match_player_stats, goal_minutes, transfers and
# injuries fetched and cached data but never reached their parsers
# because the lookup keys used different spellings).
ROUTE_PARSERS = {
    "scoring_conceding": "parse_scoring_conceding",
    "disciplinary": "parse_team_disciplinary",
    "league_summary": "parse_league_summary",
    "form_table": "parse_formtable",
    "season_meta": "parse_season_meta",
    "match_player_stats": "parse_match_stats",
    "goal_minutes": "parse_goal_minutes",
    "match_lineup": "parse_match_lineup",
    "transfers": "parse_team_transfers",
    "injuries": "parse_injuries",
}
LOCAL_PARSER_ROWS = ("position_history", "match_insights", "team_squad")
SUMMARY_ONLY_REASONS = {}

# Display fields that cannot be built from data already held, with
# the honest named reason recorded instead of an invented value.
DISPLAY_LIMITS = {
    "top_scorer_per_team": (
        "not publicly available per team: the season top goals "
        "payload carries no team identity per player, so season "
        "leaders are shown as season leaders only and never as a "
        "team top scorer"),
    "usual_lineup_most_started": (
        "not publicly available from data already held: recent "
        "match lineup entries per team are not held, so the usual "
        "lineup comes from the average squad record or the squad "
        "list fallback and is never labelled most started"),
    "kit_swatches": (
        "not publicly available from data already held: no held "
        "payload carries kit colours, so no swatch is drawn from "
        "an invented colour"),
}


def squad_averages_fallback(avg_squad_data, team_squad_value):
    """Squad averages when the average squad record is an empty shell.

    The average squad record is empty when it carries no players, no
    formation and no average starting eleven age. Only then does the
    team squad record supply mean age, height and weight, computed
    by the stats_extras squad averages parser from the squad list
    already fetched. Shadow and display only, with provenance named.
    Returns None when the average squad record has usable values or
    when the squad list carries nothing measurable.
    """
    if isinstance(avg_squad_data, dict) and (
            avg_squad_data.get("players")
            or avg_squad_data.get("formation")
            or avg_squad_data.get("averagestartingxiage") is not None):
        return None
    averages = None
    if isinstance(team_squad_value, dict):
        held = team_squad_value.get("squad_averages")
        if isinstance(held, dict) and held:
            averages = held
    if averages is None and team_squad_value is not None:
        try:
            import stats_extras as _se
            averages = _se.squad_averages(team_squad_value)
        except Exception:
            averages = None
    if not averages:
        return None
    return dict(averages,
                source="sportradar gismo stats_team_squad via "
                       "stats_extras.squad_averages",
                fallback_reason="average squad record empty, so squad "
                                "averages come from the team squad list",
                shadow_only=True, display_only=True)


def route_templates():
    """All route templates across the 13 rows, in plan order."""
    return [t for row in ROUTE_ROWS for t in row["templates"]]


def query_for(template, **params):
    return template.format(**params)


def _valid_id(value):
    return isinstance(value, int) and not isinstance(value, bool) \
        and value > 0


def build_jobs(fixtures):
    """Unique fetch jobs for fixture descriptors.

    Each fixture: event_id, match_id, season_id, home_uid, away_uid,
    prev_match_ids. Jobs dedupe by query, so a season or team shared
    by many fixtures is fetched once. Invalid ids are skipped and
    counted, never guessed. Returns (jobs, skipped).
    """
    jobs = {}
    skipped = 0

    def add(row_name, template, **params):
        nonlocal skipped
        if not all(_valid_id(v) for v in params.values()):
            skipped += 1
            return
        query = query_for(template, **params)
        if query in jobs:
            return
        jobs[query] = {
            "row": row_name, "template": template, "query": query,
            "params": dict(params),
            "cache_kind": "missing_" + row_name,
            "cache_key": "_".join(str(params[k]) for k in sorted(params)),
            "shadow_only": True, "display_only": True,
            "pricing_promotion": "none",
        }

    for fx in fixtures or []:
        if not isinstance(fx, dict):
            skipped += 1
            continue
        season = fx.get("season_id")
        match = fx.get("match_id")
        uids = [fx.get("home_uid"), fx.get("away_uid")]
        for row in ROUTE_ROWS:
            name, scope = row["name"], row["scope"]
            for template in row["templates"]:
                if scope == "season_team":
                    for uid in uids:
                        add(name, template, season=season, uid=uid)
                elif scope == "season":
                    add(name, template, season=season)
                elif scope == "match":
                    add(name, template, match=match)
                elif scope == "team":
                    for uid in uids:
                        add(name, template, uid=uid)
                elif scope == "played_match":
                    for prev in fx.get("prev_match_ids") or []:
                        add(name, template, match=prev)
                elif scope == "played_match_and_season":
                    if "{match}" in template:
                        for prev in fx.get("prev_match_ids") or []:
                            add(name, template, match=prev)
                    else:
                        add(name, template, season=season)
                elif scope == "team_and_season":
                    if "{uid}" in template:
                        for uid in uids:
                            add(name, template, uid=uid)
                    else:
                        add(name, template, season=season)
    return [jobs[q] for q in sorted(jobs)], skipped


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def parse_position_history(data, uid=None):
    """Position by round.

    Verified live shape (Brighton, 20 Dec 2026): currentseason maps
    team uid to round and position rows, teamcount is the table
    size, previousseason carries the final position last season.
    The plan named rounds shape is also accepted. Anything else
    returns None. Nothing is inferred.
    """
    if not isinstance(data, dict):
        return None
    current = data.get("currentseason")
    if isinstance(current, dict) and current:
        rows = None
        if uid is not None:
            rows = current.get(str(uid)) or current.get(uid)
        elif len(current) == 1:
            rows = next(iter(current.values()))
        if isinstance(rows, list) and rows:
            pairs = []
            for entry in rows:
                if not isinstance(entry, dict):
                    return None
                rnd, pos = entry.get("round"), entry.get("position")
                if not _valid_id(rnd) or not _valid_id(pos):
                    return None
                pairs.append((rnd, pos))
            pairs.sort()
            positions = [pos for _, pos in pairs]
            previous = None
            prev = data.get("previousseason")
            if isinstance(prev, dict) and prev:
                prow = None
                if uid is not None:
                    prow = prev.get(str(uid)) or prev.get(uid)
                elif len(prev) == 1:
                    prow = next(iter(prev.values()))
                if isinstance(prow, dict) and _valid_id(
                        prow.get("position")):
                    previous = prow["position"]
            return {"current": positions[-1], "best": min(positions),
                    "worst": max(positions),
                    "trend": positions[-1] - positions[0],
                    "rounds": positions,
                    "round_numbers": [rnd for rnd, _ in pairs],
                    "table_size": data.get("teamcount")
                    if _valid_id(data.get("teamcount")) else None,
                    "previous_season_position": previous,
                    "shadow_only": True, "display_only": True}
        return None
    rounds = data.get("rounds")
    if rounds is None:
        rounds = data.get("positions")
    if not isinstance(rounds, list) or not rounds:
        return None
    pos = []
    for entry in rounds:
        value = entry.get("position") if isinstance(entry, dict) else entry
        if not isinstance(value, int) or isinstance(value, bool) \
                or value <= 0:
            return None
        pos.append(value)
    table_size = data.get("tableSize")
    if table_size is None:
        table_size = data.get("table_size")
    return {"current": pos[-1], "best": min(pos), "worst": max(pos),
            "trend": pos[-1] - pos[0], "rounds": pos,
            "table_size": table_size if _valid_id(table_size) else None,
            "shadow_only": True, "display_only": True}


def conversion_pct(unique_entry):
    """Goals per shot from season unique team stats, guarded.

    Denominator is shots on goal plus shots off goal plus shots
    blocked, the families this repo already reads. Totals win when
    present. Averages give the same ratio and totals stay None.
    The screenshot definition is not proven, so this stays shadow.
    """
    if not isinstance(unique_entry, dict):
        return None
    goals = unique_entry.get("goals_scored") or {}
    families = [unique_entry.get(k) or {} for k in
                ("shots_on_goal", "shots_off_goal", "shots_blocked")]
    if not isinstance(goals, dict) or not all(
            isinstance(f, dict) for f in families):
        return None
    matches = goals.get("matches")
    if _is_number(goals.get("total")) and all(
            _is_number(f.get("total")) for f in families):
        shots = sum(f["total"] for f in families)
        if shots <= 0:
            return None
        return {"pct": round(100.0 * goals["total"] / shots, 1),
                "goals": goals["total"], "shots": shots,
                "matches": matches, "shadow_only": True,
                "display_only": True,
                "note": "goals per shot; screenshot definition not "
                        "proven, shadow only"}
    if _is_number(goals.get("average")) and all(
            _is_number(f.get("average")) for f in families):
        shots_avg = sum(f["average"] for f in families)
        if shots_avg <= 0:
            return None
        return {"pct": round(100.0 * goals["average"] / shots_avg, 1),
                "goals": None, "shots": None, "matches": matches,
                "shadow_only": True, "display_only": True,
                "note": "goals per shot from season averages; totals "
                        "not stored, screenshot definition not proven, "
                        "shadow only"}
    return None


def venue_result_splits(matches, uid, ko_uts=None):
    """Half time and venue splits from season fixture rows.

    Row shape verified in enrich_v2: teams home and away uid,
    periods ft and p1 home and away, time uts. Played matches only,
    before kickoff when ko_uts is given.
    """
    if not _valid_id(uid):
        return None
    rows = []
    for m in matches or []:
        if not isinstance(m, dict) or m.get("canceled") \
                or m.get("postponed"):
            continue
        teams = m.get("teams") or {}
        home_uid = (teams.get("home") or {}).get("uid")
        away_uid = (teams.get("away") or {}).get("uid")
        if uid not in (home_uid, away_uid):
            continue
        uts = (m.get("time") or {}).get("uts")
        if ko_uts is not None and (not _is_number(uts) or uts >= ko_uts):
            continue
        periods = m.get("periods") or {}
        ft, p1 = periods.get("ft") or {}, periods.get("p1") or {}
        if not all(_is_number(v) for v in
                   (ft.get("home"), ft.get("away"),
                    p1.get("home"), p1.get("away"))):
            continue
        is_home = home_uid == uid
        rows.append({
            "venue": "home" if is_home else "away",
            "goals_for": ft["home"] if is_home else ft["away"],
            "goals_against": ft["away"] if is_home else ft["home"],
            "ht_for": p1["home"] if is_home else p1["away"],
            "ht_against": p1["away"] if is_home else p1["home"],
        })
    if not rows:
        return None

    def bucket(subset):
        if not subset:
            return None
        n = len(subset)

        def pct(pred):
            return round(100.0 * sum(1 for r in subset if pred(r)) / n, 1)

        return {
            "n": n,
            "ht_win_pct": pct(lambda r: r["ht_for"] > r["ht_against"]),
            "ht_draw_pct": pct(lambda r: r["ht_for"] == r["ht_against"]),
            "ht_loss_pct": pct(lambda r: r["ht_for"] < r["ht_against"]),
            "failed_to_score_pct": pct(lambda r: r["goals_for"] == 0),
            "clean_sheet_pct": pct(lambda r: r["goals_against"] == 0),
            "ht_over05_pct": pct(
                lambda r: r["ht_for"] + r["ht_against"] >= 1),
            "ht_over15_pct": pct(
                lambda r: r["ht_for"] + r["ht_against"] >= 2),
            "btts_pct": pct(
                lambda r: r["goals_for"] > 0 and r["goals_against"] > 0),
        }

    return {"all": bucket(rows),
            "home": bucket([r for r in rows if r["venue"] == "home"]),
            "away": bucket([r for r in rows if r["venue"] == "away"]),
            "shadow_only": True, "display_only": True}


def highest_win(h2h_matches, uid):
    """Largest winning margin for uid across head to head matches.

    Accepts the raw versusrecent row shape and the stored list shape
    enrich_v2 writes. Returns score, date and margin, or None.
    """
    if not _valid_id(uid):
        return None
    best = None
    for m in h2h_matches or []:
        if not isinstance(m, dict):
            continue
        if "teams" in m and "periods" in m:
            teams = m.get("teams") or {}
            ft = (m.get("periods") or {}).get("ft") or {}
            home_uid = (teams.get("home") or {}).get("uid")
            away_uid = (teams.get("away") or {}).get("uid")
            gf = ft.get("home") if home_uid == uid else ft.get("away")
            ga = ft.get("away") if home_uid == uid else ft.get("home")
            if uid not in (home_uid, away_uid):
                continue
            date = (m.get("time") or {}).get("date")
        else:
            if m.get("home_uid") == uid:
                gf, ga = m.get("home_goals"), m.get("away_goals")
            elif m.get("away_uid") == uid:
                gf, ga = m.get("away_goals"), m.get("home_goals")
            else:
                continue
            date = m.get("date")
        if not _is_number(gf) or not _is_number(ga) or gf <= ga:
            continue
        margin = gf - ga
        if best is None or margin > best["margin"]:
            fmt = lambda v: int(v) if float(v).is_integer() else v
            best = {"score": "%s:%s" % (fmt(gf), fmt(ga)), "date": date,
                    "margin": margin, "shadow_only": True,
                    "display_only": True}
    return best


def manager_country(team_info_data):
    """Manager country from team info, only when the payload has it."""
    if not isinstance(team_info_data, dict):
        return None
    manager = team_info_data.get("manager") or {}
    if not isinstance(manager, dict):
        return None
    for key in ("nationality", "country"):
        value = manager.get(key)
        if isinstance(value, dict) and value.get("name"):
            return value["name"]
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _player_rows(players):
    rows = []
    for p in players or []:
        if not isinstance(p, dict):
            continue
        name = p.get("fullname") or p.get("name") or p.get("playername")
        if not name:
            continue
        position = p.get("position")
        if isinstance(position, dict):
            position = position.get("shortname") or position.get("name")
        elif not isinstance(position, str):
            position = p.get("pos")
        number = p.get("shirtnumber")
        if number is None:
            number = p.get("number")
        if isinstance(number, str) and number.strip().isdigit():
            number = int(number.strip())
        rows.append({"name": name, "position": position,
                     "number": number if _is_number(number) else None})
    return rows


def usual_lineup(avg_squad_data, team_squad_data=None):
    """Usual eleven, never labelled confirmed.

    Average squad players first. Team squad players only when the
    average squad shell is empty. Eleven rows at most.
    """
    if isinstance(avg_squad_data, dict):
        rows = _player_rows(avg_squad_data.get("players"))
        if rows:
            return {"players": rows[:11],
                    "formation": avg_squad_data.get("formation"),
                    "state": "usual_not_confirmed",
                    "source": "sportradar gismo stats_team_averagesquad",
                    "shadow_only": True, "display_only": True}
    if isinstance(team_squad_data, dict):
        players = team_squad_data.get("players")
        if players is None:
            players = team_squad_data.get("squad")
        rows = _player_rows(players)
        if rows:
            return {"players": rows[:11], "formation": None,
                    "state": "squad_list_not_usual",
                    "source": "sportradar gismo stats_team_squad",
                    "shadow_only": True, "display_only": True}
    return None


def commentary_facts(funfacts, insights_data=None,
                     home_name=None, away_name=None):
    """Selected commentary facts, labelled as selected, not evidence."""
    facts = [f for f in (funfacts or []) if isinstance(f, str) and f.strip()]
    if facts:
        return {"facts": facts,
                "source": "sportradar gismo match_funfacts",
                "note": "selected facts, not balanced evidence",
                "shadow_only": True, "display_only": True}
    if isinstance(insights_data, dict):
        insights = insights_data.get("insights")
        ranked = []
        for entry in insights or []:
            if isinstance(entry, str) and entry.strip():
                ranked.append((0.0, entry.strip()))
            elif isinstance(entry, dict) and isinstance(
                    entry.get("message"), str) and entry["message"].strip():
                # Verified live shape: message markup with competitor
                # placeholders. Strip tags, fill names only when the
                # caller supplied them, rank by provider relevancy.
                text = entry["message"]
                for tag in ("[h1]", "[/h1]", "[b]", "[/b]"):
                    text = text.replace(tag, "")
                if home_name:
                    text = text.replace("{home_competitor}", home_name)
                if away_name:
                    text = text.replace("{away_competitor}", away_name)
                relevancy = entry.get("relevancy")
                ranked.append((relevancy if _is_number(relevancy) else 0.0,
                               text.strip()))
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        texts = [text for _, text in ranked[:5]]
        if texts:
            return {"facts": texts,
                    "source": "sportradar gismo match_insights",
                    "note": "selected facts, not balanced evidence",
                    "shadow_only": True, "display_only": True}
    return None


def _summary(data):
    if isinstance(data, dict):
        return {"keys": sorted(str(k) for k in data.keys()),
                "counts": {str(k): len(v) for k, v in data.items()
                           if isinstance(v, (list, dict))}}
    if isinstance(data, list):
        return {"keys": [], "counts": {"items": len(data)}}
    return {"keys": [], "counts": {}}


def parse_route_payload(row_name, data, params=None):
    """Parse one route payload into an explicit record.

    Statuses: ok, empty, unparsed_shape. Fetch failures are stamped
    by fetch_jobs as failed or exception. Raw payloads stay in the
    raw cache on disk. The packet carries the summary plus the
    named value where a verified parser exists.
    """
    row = _ROWS_BY_NAME.get(row_name) or {}
    record = {"row": row_name, "status": "empty", "value": None,
              "keys": [], "counts": {}, "shadow_only": True,
              "display_only": True, "pricing_promotion": "none",
              "purpose": row.get("purpose")}
    if data is None or data == {} or data == []:
        return record
    if isinstance(data, dict) and data.get("_doc") == "exception":
        # Verified live: some sibling routes answer with an exception
        # document inside data. That is an explicit exception, never
        # an ok summary.
        record["status"] = "exception"
        record["keys"] = sorted(str(k) for k in data.keys())
        record["exception_code"] = data.get("code")
        return record
    summary = _summary(data)
    record["keys"] = summary["keys"]
    record["counts"] = summary["counts"]
    if row_name == "position_history":
        value = parse_position_history(data, uid=(params or {}).get("uid"))
        if value is None:
            record["status"] = "unparsed_shape"
            return record
        record["status"] = "ok"
        record["value"] = value
        return record
    if row_name == "match_insights":
        facts = commentary_facts([], data)
        if facts is None:
            record["status"] = "unparsed_shape"
            return record
        record["status"] = "ok"
        record["value"] = facts
        return record
    if row_name == "team_squad":
        lineup = usual_lineup({}, data)
        if lineup is None:
            record["status"] = "unparsed_shape"
            return record
        # Keep the squad averages beside the lineup so enrichment can
        # use them as the fallback when the average squad record is
        # an empty shell. The raw squad list stays in the raw cache.
        try:
            import stats_extras as _se
            averages = _se.squad_averages(data)
        except Exception:
            averages = None
        if averages:
            lineup = dict(lineup, squad_averages=averages)
        record["status"] = "ok"
        record["value"] = lineup
        record["parser"] = "gismo_missing_fields.usual_lineup"
        return record
    if row_name in ("scoring_conceding", "disciplinary") and isinstance(
            data, dict) and isinstance(data.get("stats"), dict):
        # Verified live shape: provider stats dict with total, home
        # and away splits. Stored as returned, no semantics added.
        record["status"] = "ok"
        record["value"] = {"stats": data["stats"]}
        return record
    # Broader stats_extras parsers, keyed by the route row name
    # exactly as ROUTE_ROWS spells it through ROUTE_PARSERS.
    _parser_name = ROUTE_PARSERS.get(row_name)
    if _parser_name is not None:
        try:
            import stats_extras as _se
            _fn = getattr(_se, _parser_name)
            _value = _fn(data)
        except Exception as exc:
            record["status"] = "parser_error"
            record["parser_error"] = "%s: %s" % (type(exc).__name__, exc)
            return record
        if _value:
            record["status"] = "ok"
            record["value"] = _value
            record["parser"] = "stats_extras." + _fn.__name__
            return record
        record["status"] = "unparsed_shape"
        record["parser"] = "stats_extras." + _fn.__name__
        return record
    # A row with no parser is honest only with a named summary
    # reason. Anything else is an unparsed shape, never a silent
    # summary only record presented as usable data.
    _reason = SUMMARY_ONLY_REASONS.get(row_name)
    if _reason and isinstance(data, (dict, list)):
        record["status"] = "ok"
        record["value"] = {"summary_only": True,
                           "summary_reason": _reason}
        return record
    record["status"] = "unparsed_shape"
    return record


def fetch_jobs(jobs, fetch_one):
    """Fetch unique jobs with an in-process memo by query.

    fetch_one(job) returns (data, outcome) with outcome fetched,
    cache_hit, failed or exception. Every job gets an explicit
    record. Returns (results by query, counters by row, totals).
    """
    results = {}
    counters = {}
    totals = {"needed": 0, "fetched": 0, "cache_hit": 0,
              "failed": 0, "exception": 0}
    for job in jobs or []:
        query = job["query"]
        if query in results:
            continue
        data, outcome = fetch_one(job)
        if outcome not in ("fetched", "cache_hit", "failed", "exception"):
            outcome = "failed"
        record = parse_route_payload(job["row"], data, job.get("params"))
        record["query"] = query
        record["outcome"] = outcome
        record["source"] = "sportradar gismo " + job["template"]
        if outcome in ("failed", "exception"):
            record["status"] = outcome
            record["value"] = None
        results[query] = record
        row_counters = counters.setdefault(
            job["row"], {"needed": 0, "fetched": 0, "cache_hit": 0,
                         "failed": 0, "exception": 0})
        row_counters["needed"] += 1
        row_counters[outcome] += 1
        totals["needed"] += 1
        totals[outcome] += 1
    return results, counters, totals


# Normal enrichment display families (21 Dec 2026 archive
# partials). The archive record carried commentary, league
# context, match statistics, goal minutes, lineups and transfers
# as ordinary enrichment families. On the current record the same
# values are already held in the missing fields shadow block, in
# its route records, beside the commentary facts and the usual
# lineup per side. This builder re-emits them under the normal
# family names as display only cells. It derives nothing and
# invents nothing: a route record that is missing, failed, empty,
# unparsed or summary only becomes a not publicly available cell
# whose note names that exact limit.
DISPLAY_FAMILY_NAMES = (
    "commentary", "league_context", "match_stats", "goal_minutes",
    "lineups", "transfers",
)

_NOT_AVAILABLE = "Not publicly available"


def _route_value(mf_block, row_name):
    """First usable held value for a route row, with its limit.

    Returns the value and None when a route record for the row is
    in the ok state with a real parsed value. Otherwise returns
    None and a sentence naming the exact limit, so the display
    cell can carry the reason instead of an invented value.
    """
    routes = (mf_block or {}).get("routes") or {}
    records = routes.get(row_name) or []
    if not records:
        return None, (
            "No held route record for the %s row on this fixture, "
            "so no value is shown." % row_name)
    limits = []
    for record in records:
        if not isinstance(record, dict):
            continue
        value = record.get("value")
        if record.get("status") == "ok" and value not in (None, {}, []):
            if isinstance(value, dict) and value.get("summary_only"):
                limits.append(
                    "the held %s record is summary only, with no "
                    "parsed value to display" % row_name)
                continue
            return value, None
        limits.append(
            "the held %s record state is %s"
            % (row_name, record.get("status") or "unknown"))
    return None, (
        "Not shown because " + "; ".join(limits) + "."
        if limits else
        "No usable held route record for the %s row." % row_name)


def _route_values(mf_block, row_name):
    """Every usable held value for a route row, in held order."""
    routes = (mf_block or {}).get("routes") or {}
    out = []
    for record in routes.get(row_name) or []:
        if not isinstance(record, dict):
            continue
        value = record.get("value")
        if record.get("status") == "ok" \
                and value not in (None, {}, []) \
                and not (isinstance(value, dict)
                         and value.get("summary_only")):
            out.append(value)
    return out


def _display_cell(value, source, limit, retrieved_at):
    cell = {
        "value": value,
        "source": source,
        "retrieved_at": retrieved_at,
        "status": "Verified" if value not in (None, {}, [])
        else _NOT_AVAILABLE,
        "display_only": True,
        "pricing_promotion": "none",
    }
    if limit:
        cell["note"] = limit
    return cell


def display_families(mf_block, commentary=None, usual_by_side=None,
                     retrieved_at=None):
    """Normal display families from data already held.

    The mf_block argument is the missing fields shadow block of
    one fixture record. The commentary argument is the commentary
    facts value already held for the fixture, and usual_by_side
    maps each side to the usual lineup value already held. Every
    family is display only. Transfers are held per team in route
    order, home team first as the jobs were built, and the cell
    says so rather than guessing a side the record does not name.
    """
    mf = mf_block if isinstance(mf_block, dict) else {}
    usual = usual_by_side if isinstance(usual_by_side, dict) else {}
    insights, insights_limit = _route_value(mf, "match_insights")
    league_summary, league_limit = _route_value(mf, "league_summary")
    form_table, form_limit = _route_value(mf, "form_table")
    season_meta, meta_limit = _route_value(mf, "season_meta")
    match_stats = _route_values(mf, "match_player_stats")
    _unused, match_stats_limit = _route_value(
        mf, "match_player_stats")
    goal_minutes = _route_values(mf, "goal_minutes")
    _unused, goal_minutes_limit = _route_value(mf, "goal_minutes")
    lineup, lineup_limit = _route_value(mf, "match_lineup")
    transfer_values = _route_values(mf, "transfers")
    _unused, transfers_limit = _route_value(mf, "transfers")
    commentary_value = commentary if commentary else insights
    commentary_limit = None if commentary_value else (
        "No commentary facts are held for this fixture. "
        + (insights_limit or ""))
    families = {
        "commentary": {
            "commentary_facts": _display_cell(
                commentary_value,
                "sportradar gismo match_funfacts or match_insights, "
                "as already held on the record",
                commentary_limit, retrieved_at),
            "match_insights": _display_cell(
                insights, "sportradar gismo match_insights",
                insights_limit, retrieved_at),
        },
        "league_context": {
            "league_summary": _display_cell(
                league_summary,
                "sportradar gismo stats_season_leaguesummary",
                league_limit, retrieved_at),
            "first_half_table": _display_cell(
                form_table,
                "sportradar gismo stats_formtable, first half table",
                form_limit, retrieved_at),
            "season_meta": _display_cell(
                season_meta, "sportradar gismo stats_season_meta",
                meta_limit, retrieved_at),
        },
        "match_stats": _display_cell(
            match_stats or None,
            "sportradar gismo stats_match_stats, per player match "
            "statistics for a played match",
            None if match_stats else match_stats_limit,
            retrieved_at),
        "goal_minutes": _display_cell(
            goal_minutes or None,
            "sportradar gismo stats_match_goalminutes and "
            "stats_season_goalminutes, as already held",
            None if goal_minutes else goal_minutes_limit,
            retrieved_at),
        "lineups": {
            "confirmed": _display_cell(
                lineup, "sportradar gismo stats_match_lineup",
                lineup_limit, retrieved_at),
            "usual": {
                side: _display_cell(
                    usual.get(side),
                    "usual lineup already held on the record, "
                    "not a confirmed lineup",
                    None if usual.get(side) else
                    "No usual lineup is held for the %s side." % side,
                    retrieved_at)
                for side in ("home", "away")
            },
        },
        "transfers": _display_cell(
            transfer_values or None,
            "sportradar gismo stats_team_transfers, held per team "
            "in route order, home team first",
            None if transfer_values else transfers_limit,
            retrieved_at),
    }
    return families


def confirmed_lineup_by_side(mf_block, retrieved_at=None):
    """Confirmed lineup display cell per side, from held data.

    The held match lineup value names each side. A side with no
    held confirmed players is not publicly available with the
    exact limit named. The usual lineup is never relabelled as
    confirmed here.
    """
    lineup, limit = _route_value(mf_block, "match_lineup")
    out = {}
    for side in ("home", "away"):
        players = lineup.get(side) if isinstance(lineup, dict) \
            else None
        if players:
            out[side] = _display_cell(
                players, "sportradar gismo stats_match_lineup",
                None, retrieved_at)
        else:
            out[side] = _display_cell(
                None, "sportradar gismo stats_match_lineup",
                limit or (
                    "The held match lineup record names no "
                    "confirmed players for the %s side, so no "
                    "confirmed lineup is shown for that side."
                    % side),
                retrieved_at)
    return out
