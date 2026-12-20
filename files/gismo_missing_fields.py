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
        record["status"] = "ok"
        record["value"] = lineup
        return record
    if row_name in ("scoring_conceding", "disciplinary") and isinstance(
            data, dict) and isinstance(data.get("stats"), dict):
        # Verified live shape: provider stats dict with total, home
        # and away splits. Stored as returned, no semantics added.
        record["status"] = "ok"
        record["value"] = {"stats": data["stats"]}
        return record
    # Peter zip hybrid: broader stats_extras parsers for remaining rows.
    try:
        import stats_extras as _se
        _parsers = {
            "scoring_conceding": _se.parse_scoring_conceding,
            "disciplinary": _se.parse_team_disciplinary,
            "league_summary": _se.parse_league_summary,
            "formtable": _se.parse_formtable,
            "season_meta": _se.parse_season_meta,
            "match_stats": _se.parse_match_stats,
            "match_goalminutes": _se.parse_goal_minutes,
            "season_goalminutes": _se.parse_goal_minutes,
            "match_lineup": _se.parse_match_lineup,
            "team_transfers": _se.parse_team_transfers,
            "team_injuries": _se.parse_injuries,
            "season_injurylist": _se.parse_injuries,
        }
        _fn = _parsers.get(row_name)
        if _fn is not None:
            _value = _fn(data)
            if _value:
                record["status"] = "ok"
                record["value"] = _value
                record["parser"] = "stats_extras." + _fn.__name__
                return record
    except Exception as exc:
        record["status"] = "parser_error"
        record["parser_error"] = "%s: %s" % (type(exc).__name__, exc)
        return record
    # Other rows: shape not yet verified field by field, so the
    # honest record is the payload summary. No semantics invented.
    if isinstance(data, (dict, list)):
        record["status"] = "ok"
        record["value"] = {"summary_only": True}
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
