#!/usr/bin/env python3
"""stats_extras.py - pure parsers for the 13 gismo families GOAT never called.

Every function is stdlib-only, I/O-free and defensive: a doc whose shape is
not recognised returns None (or an empty list where "no rows for this team"
is a meaningful answer) - values are never fabricated.

Accepted inputs: the raw gismo envelope (`{"doc": [{"data": ...}]}`), the
inner `data` payload, or (for test fixtures) the unwrapped dict/list.

Families covered (20 Dec 2026 endpoint-gap patch):
  stats_season_teampositionhistory/{season}/{uid}
  stats_season_teamscoringconceding/{season}/{uid}/10
  stats_season_teamdisciplinary/{season}/{uid}
  stats_season_leaguesummary/{season}
  stats_formtable/{season}/2
  stats_season_meta/{season}
  match_insights/{mid}
  stats_match_stats/{mid}
  stats_match_goalminutes/{mid} + stats_season_goalminutes/{season}
  stats_match_lineup/{mid}
  stats_team_squad/{uid}
  stats_team_transfers/{uid}
  stats_team_injuries/{uid} + stats_season_injurylist/{season}
"""
from __future__ import annotations

import time

__all__ = [
    "unwrap", "parse_position_history", "conversion_pct",
    "conversion_pct_from_unique", "venue_result_splits", "highest_win",
    "parse_match_insights", "commentary_facts", "manager_country",
    "parse_match_squads", "parse_squad", "parse_team_squad",
    "squad_averages", "usual_lineup", "usual_lineup_from_lineups",
    "parse_match_lineup", "parse_match_stats",
    "parse_goal_minutes", "parse_season_goal_minutes",
    "parse_scoring_conceding", "parse_team_disciplinary",
    "parse_league_summary", "parse_formtable", "parse_season_meta",
    "parse_team_transfers", "parse_injuries",
    "parse_team_injuries", "parse_season_injurylist",
]


# ---------------------------------------------------------------- helpers
def unwrap(doc):
    """Return the payload behind a gismo envelope (or the doc itself).

    Envelope: {"doc": [{"data": ...}]} (list form) or {"doc": {...}}.
    Exception docs ("_doc": "exception") return None.
    """
    if doc is None:
        return None
    # Acquire stores the bare `doc` payload ([{_doc, data}]) in events.json;
    # accept that form alongside the full {"doc": [...]} envelope.
    if isinstance(doc, list) and doc and isinstance(doc[0], dict) and "data" in doc[0] \
            and ("_doc" in doc[0] or set(doc[0].keys()) <= {"data"}):
        first = doc[0]
        if first.get("_doc") == "exception":
            return None
        data = first.get("data")
        if isinstance(data, dict) and data.get("_doc") == "exception":
            return None
        return data if data is not None else None
    if isinstance(doc, dict) and "doc" in doc and "_doc" not in doc:
        d = doc.get("doc")
        if isinstance(d, list):
            if not d:
                return None
            first = d[0]
            if not isinstance(first, dict):
                return None
            if first.get("_doc") == "exception":
                return None
            data = first.get("data")
            if isinstance(data, dict) and data.get("_doc") == "exception":
                return None
            return data if data is not None else first
        if isinstance(d, dict):
            if d.get("_doc") == "exception":
                return None
            data = d.get("data")
            if isinstance(data, dict) and data.get("_doc") == "exception":
                return None
            return data if data is not None else d
        return d
    if isinstance(doc, dict) and doc.get("_doc") == "exception":
        return None
    if isinstance(doc, dict) and set(doc.keys()) == {"data"} and isinstance(doc.get("data"), (dict, list)):
        return doc.get("data")
    return doc


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        s = v.strip()
        try:
            return int(s) if s.lstrip("-").isdigit() else float(s)
        except ValueError:
            return None
    return None


def _int(v):
    n = _num(v)
    if n is None:
        return None
    try:
        return int(n)
    except (TypeError, ValueError):
        return None


def _round(v, nd=2):
    n = _num(v)
    return round(float(n), nd) if n is not None else None


def _clean(d):
    return {k: v for k, v in d.items() if v is not None} if isinstance(d, dict) else {}


def _venue_rec(block, key, venue="total"):
    """Read {total,home,away} record (or scalar / {average:...}) at venue.

    Falls back to 'total' when the requested split is absent.
    """
    if not isinstance(block, dict):
        return None
    rec = block.get(key)
    if isinstance(rec, dict):
        v = rec.get(venue)
        if v is None:
            v = rec.get("total")
        if isinstance(v, dict):
            v = v.get("value", v.get("average"))
        return _num(v)
    return _num(rec)


def _side_uid(value):
    if isinstance(value, dict):
        for k in ("uid", "_id", "id", "team_id"):
            if value.get(k) is not None:
                return _int(value.get(k))
        return None
    return _int(value)


# ---------------------------------------------------------------- 5.1 position history
def parse_position_history(doc, uid=None):
    """{current,best,worst,trend,rounds,tableSize} from teampositionhistory.

    Real payload: data.currentseason is {uid_str: [{round, position}, ...]},
    data.teamcount is the league size.  Also accepts a flat data.rounds /
    data.positions list (plan shape) and rows given directly as a list.
    """
    data = unwrap(doc)
    if data is None:
        return None
    rows = None
    table_size = None
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        cs = data.get("currentseason")
        if isinstance(cs, dict):
            keys = [str(uid)] if uid is not None else list(cs.keys())
            for k in keys:
                rec = cs.get(k)
                if isinstance(rec, list) and rec:
                    rows = rec
                    break
        if rows is None:
            rows = data.get("rounds") or data.get("positions") or data.get("positionhistory") or data.get("history")
        ts = data.get("tableSize", data.get("table_size", data.get("teamcount")))
        if _int(ts) is not None and _int(ts) >= 2:
            table_size = _int(ts)
    if not isinstance(rows, list) or not rows:
        return None
    series = []
    for idx, entry in enumerate(rows):
        if isinstance(entry, dict):
            p = _int(entry.get("position", entry.get("pos")))
            r = _int(entry.get("round"))
        else:
            p = _int(entry)
            r = None
        if p is None:
            continue
        series.append((r if r is not None else idx + 1, p))
    if not series:
        return None
    series.sort(key=lambda t: t[0])
    positions = [p for _, p in series]
    out = {
        "current": positions[-1],
        "best": min(positions),
        "worst": max(positions),
        # plan stub convention: change across the stored series (last - first)
        "trend": positions[-1] - positions[0],
        # positive = climbed (lower position number is better)
        "trend_climbed": positions[0] - positions[-1],
        "rounds": positions,
        "series": [[r, p] for r, p in series],
        "n": len(positions),
        "tableSize": table_size,
    }
    if len(positions) >= 6:
        out["trend_last5_climbed"] = positions[-6] - positions[-1]
    return _clean(out)


# ---------------------------------------------------------------- 5.2 conversion
def conversion_pct(goals, shots_on, shots_off, shots_blocked):
    """Goals per shot, % - 'Average conversion rate'. Shots total = on+off+blocked."""
    total = sum(v for v in (shots_on, shots_off, shots_blocked)
                if isinstance(v, (int, float)) and not isinstance(v, bool))
    if not isinstance(goals, (int, float)) or isinstance(goals, bool) or total <= 0:
        return None
    return round(100.0 * goals / total, 1)


def _entry_avg(entry, key):
    if not isinstance(entry, dict):
        return None
    rec = entry.get(key)
    if isinstance(rec, dict):
        for k in ("average", "total"):
            v = _num(rec.get(k))
            if v is not None:
                return v
    return _num(rec)


def conversion_pct_from_unique(unique_entry):
    """Conversion % from one stats_season_uniqueteamstats team entry."""
    if not isinstance(unique_entry, dict):
        return None
    goals = _entry_avg(unique_entry, "goals_scored")
    on = _entry_avg(unique_entry, "shots_on_goal")
    off = _entry_avg(unique_entry, "shots_off_goal")
    blocked = _entry_avg(unique_entry, "shots_blocked")
    return conversion_pct(goals, on, off, blocked)


# ---------------------------------------------------------------- 5.3 venue result splits
def _played_rows(matches, team_uid, kickoff_uts=None):
    want = _int(team_uid)
    if want is None or not isinstance(matches, list):
        return []
    rows = []
    for m in matches:
        if not isinstance(m, dict):
            continue
        periods = m.get("periods") or {}
        ft = periods.get("ft") if isinstance(periods, dict) else None
        if not isinstance(ft, dict):
            continue
        fh, fa = _int(ft.get("home")), _int(ft.get("away"))
        if fh is None or fa is None:
            continue
        if kickoff_uts is not None:
            t = m.get("time") or {}
            uts = _num(t.get("uts")) if isinstance(t, dict) else None
            if uts is not None and uts >= kickoff_uts:
                continue
        teams = m.get("teams") or {}
        home = teams.get("home") or {}
        away = teams.get("away") or {}
        if _side_uid(home) == want:
            venue = "home"
            gf, ga = fh, fa
        elif _side_uid(away) == want:
            venue = "away"
            gf, ga = fa, fh
        else:
            continue
        p1 = periods.get("p1") if isinstance(periods, dict) else None
        ht_for = ht_against = None
        if isinstance(p1, dict):
            h1, a1 = _int(p1.get("home")), _int(p1.get("away"))
            if h1 is not None and a1 is not None:
                ht_for, ht_against = (h1, a1) if venue == "home" else (a1, h1)
        rows.append({"venue": venue, "goals_for": gf, "goals_against": ga,
                     "ht_for": ht_for, "ht_against": ht_against})
    return rows


def venue_result_splits(matches, team_uid, kickoff_uts=None):
    """Per-venue {n, ht_win_pct, failed_to_score_pct, clean_sheet_pct,
    ht_over05_pct} from stats_season_fixtures matches (played only).

    Accepts a raw list or a gismo doc/envelope.  None when no played matches.
    """
    if isinstance(matches, (dict,)) and "doc" in matches:
        data = unwrap(matches)
        matches = (data or {}).get("matches") if isinstance(data, dict) else data
    if isinstance(matches, dict):
        matches = matches.get("matches")

    def _bucket(rows):
        if not rows:
            return None
        n = len(rows)
        ht_rows = [r for r in rows if r.get("ht_for") is not None and r.get("ht_against") is not None]
        ht_win = sum(1 for r in ht_rows if r["ht_for"] > r["ht_against"])
        ht_o05 = sum(1 for r in ht_rows if r["ht_for"] + r["ht_against"] >= 1)
        fts = sum(1 for r in rows if r["goals_for"] == 0)
        cs = sum(1 for r in rows if r["goals_against"] == 0)
        return {
            "n": n,
            "n_ht": len(ht_rows),
            "ht_win_pct": round(100.0 * ht_win / len(ht_rows), 1) if ht_rows else None,
            "failed_to_score_pct": round(100.0 * fts / n, 1),
            "clean_sheet_pct": round(100.0 * cs / n, 1),
            "ht_over05_pct": round(100.0 * ht_o05 / len(ht_rows), 1) if ht_rows else None,
        }

    rows = _played_rows(matches, team_uid, kickoff_uts)
    if not rows:
        return None
    return {"all": _bucket(rows),
            "home": _bucket([r for r in rows if r["venue"] == "home"]),
            "away": _bucket([r for r in rows if r["venue"] == "away"])}


# ---------------------------------------------------------------- 5.4 highest win
def highest_win(h2h_matches, side_uid):
    """Largest winning margin (score 'gf:ga', date) for side_uid across H2H matches."""
    if isinstance(h2h_matches, dict):
        data = unwrap(h2h_matches)
        h2h_matches = (data or {}).get("matches") if isinstance(data, dict) else data
    want = _int(side_uid)
    if want is None or not isinstance(h2h_matches, list):
        return None
    best = None
    for m in h2h_matches:
        if not isinstance(m, dict):
            continue
        hu = _side_uid(m.get("home_uid", m.get("home_team_id", m.get("home_team"))))
        au = _side_uid(m.get("away_uid", m.get("away_team_id", m.get("away_team"))))
        if hu is None or au is None:
            teams = m.get("teams") if isinstance(m.get("teams"), dict) else {}
            hu = _side_uid(teams.get("home")) if hu is None else hu
            au = _side_uid(teams.get("away")) if au is None else au
        if hu == want:
            gf, ga = m.get("home_goals", m.get("home_score")), m.get("away_goals", m.get("away_score"))
        elif au == want:
            gf, ga = m.get("away_goals", m.get("away_score")), m.get("home_goals", m.get("home_score"))
        else:
            continue
        if gf is None and isinstance(m.get("periods"), dict):
            ft = (m.get("periods") or {}).get("ft") or {}
            gf, ga = ft.get("home"), ft.get("away")
            if hu != want:
                gf, ga = ga, gf
        gf, ga = _int(gf), _int(ga)
        if gf is None or ga is None or gf <= ga:
            continue
        margin = gf - ga
        if best is None or margin > best[0]:
            date = m.get("date")
            if date is None:
                t = m.get("time")
                date = t.get("date") if isinstance(t, dict) else m.get("kickoff_uts")
            best = (margin, f"{gf}:{ga}", date)
    return {"score": best[1], "date": best[2]} if best else None


# ---------------------------------------------------------------- 5.5 match insights
def _collect_texts(value, out):
    if isinstance(value, str):
        s = value.strip()
        if s:
            out.append(s)
    elif isinstance(value, list):
        for item in value:
            _collect_texts(item, out)
    elif isinstance(value, dict):
        for k in ("text", "insight", "description", "title", "value", "name", "commentary", "fact"):
            if k in value:
                _collect_texts(value.get(k), out)
                if out:
                    return
        for k in ("insights", "items", "facts", "data", "entries"):
            if k in value:
                _collect_texts(value.get(k), out)


def parse_match_insights(doc):
    """List of pre-match commentary strings from match_insights/{mid}, or None."""
    data = unwrap(doc)
    if data is None:
        return None
    out = []
    seen = set()
    if isinstance(data, dict):
        found = False
        for k in ("insights", "commentary", "insight", "facts", "funfacts", "text"):
            if k in data:
                _collect_texts(data.get(k), out)
                found = True
                break
        if not found:
            _collect_texts(data, out)
    else:
        _collect_texts(data, out)
    cleaned = []
    for t in out:
        t = " ".join(str(t).split())
        if t and t not in seen:
            seen.add(t)
            cleaned.append(t)
    return cleaned or None


def commentary_facts(doc):
    """Alias used by enrichment naming (commentary_facts from match_insights)."""
    return parse_match_insights(doc)


# ---------------------------------------------------------------- 5.6 manager country / squad / usual lineup
def manager_country(team_info_data):
    """Manager country name (or 2-letter code) from stats_team_info manager object."""
    data = unwrap(team_info_data)
    if not isinstance(data, dict):
        return None
    mgr = data.get("manager")
    if mgr is None:
        team = data.get("team")
        if isinstance(team, dict):
            mgr = team.get("manager")
    if isinstance(mgr, dict):
        nat = mgr.get("nationality") or mgr.get("country") or mgr.get("countrycode")
        if isinstance(nat, dict):
            for k in ("name", "a3", "a2", "ioc"):
                v = nat.get(k)
                if isinstance(v, str) and v.strip():
                    return v.strip().upper() if k == "a2" else v.strip()
        elif isinstance(nat, str) and nat.strip():
            return nat.strip()
        for k in ("country", "nationality_name", "countryname"):
            v = mgr.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
    elif isinstance(mgr, str) and mgr.strip():
        return None
    return None


def _position_label(pos):
    if isinstance(pos, dict):
        for k in ("shortname", "name", "abbr", "_type"):
            v = pos.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
        return None
    if isinstance(pos, str) and pos.strip():
        return pos.strip()
    return None


def _parse_player_row(p):
    if not isinstance(p, dict):
        return None
    pobj = p.get("player") if isinstance(p.get("player"), dict) else p
    name = (pobj.get("fullname") or pobj.get("name") or pobj.get("playername")
            or p.get("playername") or p.get("name"))
    if not isinstance(name, str) or not name.strip():
        return None
    pid = _int(pobj.get("_id", pobj.get("playerid", p.get("playerid", p.get("id")))))
    num = _int(p.get("shirtnumber", p.get("number", pobj.get("shirtnumber"))))
    pos = _position_label(p.get("position") or p.get("pos") or pobj.get("position"))
    bd = pobj.get("birthdate") or p.get("birthdate")
    birth_uts = _num(bd.get("uts")) if isinstance(bd, dict) else _num(bd)
    row = {"name": name.strip(), "number": num, "position": pos,
           "player_id": pid, "birth_uts": birth_uts,
           "height_cm": _num(p.get("height", pobj.get("height"))),
           "weight_kg": _num(p.get("weight", pobj.get("weight")))}
    return _clean(row)


def parse_match_squads(doc):
    """Starting XI + formation from match_squads/{mid} (a07 shape)."""
    data = unwrap(doc)
    if not isinstance(data, dict):
        return None
    out = {"home": None, "away": None, "formation": {"home": None, "away": None}}
    any_found = False
    for side in ("home", "away"):
        block = data.get(side)
        if not isinstance(block, dict):
            continue
        lu = block.get("startinglineup") if isinstance(block.get("startinglineup"), dict) else block
        out["formation"][side] = lu.get("formation")
        players = []
        for p in lu.get("players") or []:
            row = _parse_player_row(p)
            if row:
                players.append({"name": row["name"], "number": row["number"],
                                "position": row.get("position")})
        if players:
            out[side] = players
            any_found = True
    return out if any_found else None


def parse_squad(doc):
    """Roster list from stats_team_squad/{uid}: [{name,number,position,birth_uts,height_cm,weight_kg}]."""
    data = unwrap(doc)
    if data is None:
        return None
    players = None
    if isinstance(data, dict):
        for k in ("players", "squad", "roster"):
            if isinstance(data.get(k), (list, dict)):
                players = data.get(k)
                break
        if players is None and isinstance(data.get("team"), dict):
            players = data["team"].get("players")
    elif isinstance(data, list):
        players = data
    if isinstance(players, dict):
        players = list(players.values())
    if not isinstance(players, list) or not players:
        return None
    out = []
    for p in players:
        row = _parse_player_row(p)
        if row:
            out.append(row)
    return out or None


parse_team_squad = parse_squad


def squad_averages(squad_doc, now=None):
    """Mean age/height/weight from stats_team_squad/{uid} (zero sentinels excluded)."""
    players = squad_doc if isinstance(squad_doc, list) else parse_squad(squad_doc)
    if not players:
        return None
    ref = float(now) if isinstance(now, (int, float)) and not isinstance(now, bool) else time.time()
    ages, heights, weights = [], [], []
    for p in players:
        if not isinstance(p, dict):
            continue
        uts = _num(p.get("birth_uts"))
        if uts and uts > 0:
            ages.append((ref - uts) / 31_557_600.0)
        h = _num(p.get("height_cm"))
        if h is not None and h > 0:
            heights.append(float(h))
        w = _num(p.get("weight_kg"))
        if w is not None and w > 0:
            weights.append(float(w))
    out = {}
    if ages:
        out["avg_age"] = round(sum(ages) / len(ages), 1)
    if heights:
        out["avg_height_cm"] = round(sum(heights) / len(heights), 1)
    if weights:
        out["avg_weight_kg"] = round(sum(weights) / len(weights), 1)
    return out or None


def _pos_group(pos):
    if not isinstance(pos, str):
        return 9
    s = pos.strip().upper()
    if s.startswith("G") or "GOAL" in s or s == "GK":
        return 0
    if s.startswith("D") or "DEF" in s or s == "BACK":
        return 1
    if s.startswith("M") or "MID" in s:
        return 2
    if s.startswith("F") or "FORW" in s or "ATT" in s or s == "ST":
        return 3
    return 4


def usual_lineup_from_lineups(entries, limit=11):
    """Most-started players from a team's recent lineup entries.

    entries: [{name, number, position, substitute(bool), minutes}].  Starts
    (non-substitute) rank first, then total appearances, then shirt number.
    """
    if not isinstance(entries, list):
        return None
    agg = {}
    for e in entries:
        if not isinstance(e, dict):
            continue
        name = e.get("name") or e.get("player")
        if not isinstance(name, str) or not name.strip():
            continue
        key = name.strip()
        rec = agg.setdefault(key, {"name": key, "number": e.get("number"),
                                   "position": e.get("position"),
                                   "starts": 0, "apps": 0})
        if rec["number"] is None:
            rec["number"] = e.get("number")
        if rec["position"] is None:
            rec["position"] = e.get("position")
        rec["apps"] += 1
        if not e.get("substitute"):
            rec["starts"] += 1
    if not agg:
        return None
    rows = sorted(agg.values(),
                  key=lambda r: (-r["starts"], -r["apps"],
                                 r["number"] if isinstance(r["number"], int) else 999,
                                 r["name"]))
    return [{"name": r["name"], "number": r["number"], "position": r["position"]}
            for r in rows[:limit]]


def usual_lineup(squad_doc, lineup_entries=None, limit=11):
    """Projected usual XI: recent lineups first, else squad ordered GK->DEF->MID->FWD."""
    from_lu = usual_lineup_from_lineups(lineup_entries, limit=limit) if lineup_entries else None
    if from_lu:
        # enrich missing number/position from squad when available
        squad = parse_squad(squad_doc) if squad_doc is not None else None
        if squad:
            by_name = {p["name"]: p for p in squad if p.get("name")}
            for row in from_lu:
                s = by_name.get(row["name"])
                if s:
                    if row.get("number") is None:
                        row["number"] = s.get("number")
                    if row.get("position") is None:
                        row["position"] = s.get("position")
        return from_lu
    squad = parse_squad(squad_doc) if squad_doc is not None else None
    if not squad:
        return None
    rows = sorted(squad, key=lambda p: (_pos_group(p.get("position")),
                                        p.get("number") if isinstance(p.get("number"), int) else 999,
                                        p.get("name") or ""))
    return [{"name": r["name"], "number": r.get("number"),
             "position": r.get("position")} for r in rows[:limit]]


def _normalise_lineup_entry(e):
    if not isinstance(e, dict):
        return None
    p = e.get("player") if isinstance(e.get("player"), dict) else e
    name = (p.get("name") if isinstance(p, dict) else None) or e.get("name") or e.get("playername")
    if not isinstance(name, str) or not name.strip():
        return None
    pos = e.get("position")
    return {
        "name": name.strip(),
        "number": _int(e.get("shirtnumber", e.get("number"))),
        "position": _position_label(pos),
        "formation_code": pos.get("matchpos") if isinstance(pos, dict) else None,
        "substitute": bool(e.get("substitute", False)),
        "minutes": _num(e.get("minutesplayed", e.get("minutes"))),
    }


def parse_match_lineup(doc):
    """Confirmed lineup per side from stats_match_lineup/{mid} (and match_squads shape)."""
    data = unwrap(doc)
    if not isinstance(data, dict):
        return None
    out = {"home": [], "away": [], "managers": {"home": None, "away": None},
           "formations": {"home": None, "away": None}}
    any_found = False
    managers = data.get("managers") if isinstance(data.get("managers"), dict) else {}
    players = data.get("players") if isinstance(data.get("players"), dict) else None
    for side in ("home", "away"):
        rows = []
        source = None
        if players and isinstance(players.get(side), list):
            source = players.get(side)
        elif isinstance(data.get(side), dict):
            side_block = data[side]
            lu = side_block.get("startinglineup") if isinstance(side_block.get("startinglineup"), dict) else side_block
            source = lu.get("players") if isinstance(lu.get("players"), list) else None
            if lu.get("formation"):
                out["formations"][side] = lu.get("formation")
        for e in source or []:
            norm = _normalise_lineup_entry(e)
            if norm:
                rows.append(norm)
        out[side] = rows
        if rows:
            any_found = True
        m = managers.get(side)
        if isinstance(m, dict):
            out["managers"][side] = m.get("name")
        elif isinstance(m, str):
            out["managers"][side] = m
    return out if any_found else None


# ---------------------------------------------------------------- match stats / goal minutes
def parse_match_stats(doc):
    """Per-player match stats from stats_match_stats/{mid} -> {home:[{name,position,stats}]}."""
    data = unwrap(doc)
    if not isinstance(data, dict):
        return None
    match = data.get("match") if isinstance(data.get("match"), dict) else data
    teams = match.get("teams") if isinstance(match, dict) else None
    if not isinstance(teams, dict):
        return None
    out = {}
    for side in ("home", "away"):
        t = teams.get(side)
        if not isinstance(t, dict):
            continue
        players = t.get("players")
        if isinstance(players, dict):
            iterable = list(players.values())
        elif isinstance(players, list):
            iterable = players
        else:
            iterable = []
        rows = []
        for rec in iterable:
            if not isinstance(rec, dict):
                continue
            pobj = rec.get("player") if isinstance(rec.get("player"), dict) else rec
            name = pobj.get("name") or pobj.get("fullname") or rec.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            stats = {}
            raw_stats = rec.get("stats") if isinstance(rec.get("stats"), dict) else {}
            for k, branch in raw_stats.items():
                if isinstance(branch, dict):
                    v = branch.get("value")
                    if isinstance(v, dict):
                        v = v.get("total", v.get("value"))
                    n = _num(v)
                else:
                    n = _num(branch)
                if n is not None:
                    stats[k] = n
            row = {"name": name.strip(),
                   "position": _position_label(rec.get("position") or pobj.get("position"))}
            if stats:
                row["stats"] = stats
            rows.append(_clean(row))
        if rows:
            out[side] = rows
    return out or None


def _minute_number(v):
    n = _num(v)
    if n is not None:
        return int(n)
    if isinstance(v, str):
        head = v.strip().split("+")[0].strip().rstrip("'")
        try:
            return int(head)
        except ValueError:
            return None
    return None


def _collect_goal_minutes(value, out_all, out_side, side_hint=None):
    if isinstance(value, list):
        for item in value:
            _collect_goal_minutes(item, out_all, out_side, side_hint)
        return
    if isinstance(value, dict):
        m = None
        for k in ("minute", "min", "minuteplayed", "time"):
            if k in value:
                m = _minute_number(value.get(k))
                if m is not None:
                    break
        side = None
        for sk in ("side", "team"):
            sv = value.get(sk)
            if isinstance(sv, str) and sv.strip().lower() in ("home", "away"):
                side = sv.strip().lower()
                break
            if isinstance(sv, dict):
                # gismo event team is usually {"_id":..,"name":..} or "home"/"away"
                nm = (sv.get("side") or sv.get("type") or "").lower()
                if nm in ("home", "away"):
                    side = nm
        if side is None:
            side = side_hint
        if m is not None:
            out_all.append(m)
            if side in ("home", "away"):
                out_side[side].append(m)
            return
        for k, v in value.items():
            sub_hint = k if k in ("home", "away") else side_hint
            _collect_goal_minutes(v, out_all, out_side, sub_hint)


def parse_goal_minutes(doc):
    """Goal minutes from stats_match_goalminutes/{mid} or stats_season_goalminutes.

    Returns {"all": [...], "home": [...], "away": [...]} (any side list may be
    empty) or None when no minute values are present.
    """
    data = unwrap(doc)
    if data is None or not isinstance(data, (dict, list)):
        return None
    out_all, out_side = [], {"home": [], "away": []}
    _collect_goal_minutes(data, out_all, out_side)
    if not out_all:
        return None
    return {"all": sorted(out_all),
            "home": sorted(out_side["home"]),
            "away": sorted(out_side["away"])}


parse_season_goal_minutes = parse_goal_minutes


# ---------------------------------------------------------------- scoring/conceding + disciplinary
def _scyc_block(stats, venue):
    total_matches = stats.get("totalmatches") or {}
    m = _num(total_matches.get(venue)) if isinstance(total_matches, dict) else None
    if m is None and isinstance(total_matches, (int, float)):
        m = _num(total_matches)
    if not m:
        return None
    scoring = stats.get("scoring") if isinstance(stats.get("scoring"), dict) else {}
    conceding = stats.get("conceding") if isinstance(stats.get("conceding"), dict) else {}

    def pct_of(key, field="total"):
        v = _venue_rec(scoring, key, field)
        return round(100.0 * v, 1) if v is not None else None

    out = {
        "matches": _int(m),
        "scored_avg": _round(_venue_rec(scoring, "goalsscoredaverage", venue)),
        "conceded_avg": _round(_venue_rec(conceding, "goalsconcededaverage", venue)),
        "btts_pct": pct_of("bothteamsscoredaverage", venue),
        "failed_to_score_pct": pct_of("failedtoscoreaverage", venue),
        "clean_sheet_pct": (round(100.0 * _venue_rec(conceding, "cleansheetsaverage", venue), 1)
                            if _venue_rec(conceding, "cleansheetsaverage", venue) is not None else None),
        "scoring_1h_pct": pct_of("scoringathalftimeaverage", venue),
        "goals_1h_avg": _round(_venue_rec(scoring, "goalsscoredfirsthalfaverage", venue)),
        "conceded_1h_avg": _round(_venue_rec(conceding, "goalsconcededfirsthalfaverage", venue)),
    }
    bm = scoring.get("goalsbyminutes")
    if isinstance(bm, dict):
        bands = []
        for b in ("46-60", "61-75", "76-90"):
            rec = bm.get(b)
            if isinstance(rec, dict):
                v = _num(rec.get(venue, rec.get("total")))
                if v is not None:
                    bands.append(v)
        if bands:
            out["goals_2h_avg"] = round(sum(bands), 2)
    cb = conceding.get("goalsbyminutes")
    if isinstance(cb, dict):
        bands = []
        for b in ("46-60", "61-75", "76-90"):
            rec = cb.get(b)
            if isinstance(rec, dict):
                v = _num(rec.get(venue, rec.get("total")))
                if v is not None:
                    bands.append(v)
        if bands:
            out["conceded_2h_avg"] = round(sum(bands), 2)
    return _clean(out)


def parse_scoring_conceding(doc, venue=None):
    """Team scoring/conceding profile from stats_season_teamscoringconceding/{season}/{uid}/10.

    Returns flat keys for `venue` (default total) plus `total`/`home`/`away`
    sub-blocks.  Percentage keys are 0-100 rounded to 1 dp; averages 2 dp.
    """
    data = unwrap(doc)
    if not isinstance(data, dict):
        return None
    stats = data.get("stats") if isinstance(data.get("stats"), dict) else data
    if not isinstance(stats, dict):
        return None
    blocks = {}
    for name in ("total", "home", "away"):
        b = _scyc_block(stats, name)
        if b:
            blocks[name] = b
    if not blocks:
        return None
    chosen = venue if venue in blocks else ("total" if "total" in blocks else next(iter(blocks)))
    out = dict(blocks[chosen])
    for name in ("total", "home", "away"):
        if name in blocks:
            out[name] = blocks[name]
    # team identity (optional)
    team = data.get("team")
    if isinstance(team, dict) and team.get("name"):
        out["team"] = team.get("name")
    return _clean(out)


def parse_team_disciplinary(doc, venue=None):
    """Cards per team per venue from stats_season_teamdisciplinary/{season}/{uid}."""
    data = unwrap(doc)
    if not isinstance(data, dict):
        return None
    stats = data.get("stats") if isinstance(data.get("stats"), dict) else data
    if not isinstance(stats, dict):
        return None

    def avg(key):
        rec = stats.get(key)
        if isinstance(rec, dict):
            v = rec.get(venue) if venue in ("home", "away") else None
            if v is None:
                v = rec.get("total")
            return _round(v)
        return _round(rec)

    out = {
        "yellow_avg": avg("yellowcardsaverage"),
        "red_avg": avg("redcardsaverage"),
        "yellowred_avg": avg("yellowredcardsaverage"),
        "penalties_against_avg": avg("penaltiesawardedagainstaverage"),
    }
    if out["yellow_avg"] is not None:
        out["total_avg"] = round(out["yellow_avg"] + (out["red_avg"] or 0.0), 2)
    cleaned = _clean(out)
    if not cleaned:
        return None
    # optional by-venue blocks (home/away) when the doc has them
    splits = {}
    for v in ("home", "away"):
        b = {}
        for key, outk in (("yellowcardsaverage", "yellow_avg"),
                          ("redcardsaverage", "red_avg"),
                          ("yellowredcardsaverage", "yellowred_avg"),
                          ("penaltiesawardedagainstaverage", "penalties_against_avg")):
            rec = stats.get(key)
            if isinstance(rec, dict) and _round(rec.get(v)) is not None:
                b[outk] = _round(rec.get(v))
        if b:
            splits[v] = b
    if splits:
        cleaned["splits"] = splits
    return cleaned


# ---------------------------------------------------------------- league summary / formtable / season meta
_LEAGUE_KEYS = ("goal", "btts", "both", "card", "corner", "over", "under",
                "failed", "clean", "match", "win", "draw", "loss", "shot")


def parse_league_summary(doc):
    """League baselines from stats_season_leaguesummary/{season}.

    Flattens numeric leaves whose key looks like a league average/baseline;
    nested {total,home,away} records keep the total (or average) value.
    Returns {key: number} or None.
    """
    data = unwrap(doc)
    if data is None:
        return None
    if isinstance(data, list):
        data = data[0] if data and isinstance(data[0], dict) else None
    if not isinstance(data, dict):
        return None
    root = data.get("stats") if isinstance(data.get("stats"), dict) else data
    if isinstance(root.get("league"), dict) and not any(
            k in root for k in ("goalsscored", "matches", "stats")):
        root = root["league"]
    out = {}

    def walk(prefix, value, depth=0):
        if depth > 3 or len(out) > 120:
            return
        if isinstance(value, dict):
            if any(k in value for k in ("total", "average", "home", "away")):
                v = value.get("average", value.get("total"))
                n = _num(v)
                if n is not None:
                    out[prefix] = _round(n, 3)
                    return
            for k, v in value.items():
                if not isinstance(k, str):
                    continue
                kl = k.lower()
                if any(tok in kl for tok in _LEAGUE_KEYS) or depth == 0:
                    walk(f"{prefix}.{kl}" if prefix else kl, v, depth + 1)
                elif isinstance(v, dict):
                    walk(f"{prefix}.{kl}" if prefix else kl, v, depth + 1)
        else:
            n = _num(value)
            if n is not None and prefix:
                out[prefix] = _round(n, 3)

    walk("", root)
    # drop non-signal metadata keys
    out = {k: v for k, v in out.items()
           if not k.endswith(".totalmatches") and not k.startswith("seasonid")}
    return out or None


def parse_formtable(doc):
    """First-half league table rows from stats_formtable/{season}/2.

    Returns [{position, team, uid, played, points, ...numeric}] or None.
    """
    data = unwrap(doc)
    if data is None:
        return None
    rows = None
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        for k in ("tablerows", "rows", "table", "tables", "standings", "formtable", "teams"):
            v = data.get(k)
            if isinstance(v, list) and v:
                if isinstance(v[0], dict) and isinstance(v[0].get("tablerows"), list):
                    rows = v[0]["tablerows"]
                else:
                    rows = v
                break
    if not isinstance(rows, list) or not rows:
        return None
    out = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        team = r.get("team")
        team_name = team.get("name") if isinstance(team, dict) else (team if isinstance(team, str) else None)
        uid = _side_uid(team) if isinstance(team, dict) else None
        row = {
            "position": _int(r.get("position", r.get("pos", r.get("rank")))),
            "team": team_name or r.get("name") or r.get("team_name"),
            "uid": uid if uid is not None else _int(r.get("uid")),
            "played": _int(r.get("played", r.get("total", r.get("matches")))),
            "points": _int(r.get("points", r.get("pointsTotal", r.get("pts")))),
        }
        for k in ("wins", "draws", "losses", "goals_for", "goals_against",
                  "goal_diff", "winTotal", "drawTotal", "lossTotal",
                  "goalsForTotal", "goalsAgainstTotal", "goalDiffTotal"):
            if k in r:
                row[k] = _int(r.get(k))
        if row["position"] is not None or row["team"]:
            out.append(_clean(row))
    return out or None


def parse_season_meta(doc):
    """Season name/dates from stats_season_meta/{season}."""
    data = unwrap(doc)
    if isinstance(data, list):
        data = data[0] if data and isinstance(data[0], dict) else None
    if not isinstance(data, dict):
        return None
    season = data.get("season") if isinstance(data.get("season"), dict) else data

    def _date(v):
        if isinstance(v, dict):
            return v.get("date") or v.get("uts")
        return v

    out = {
        "name": season.get("name") or season.get("seasonname") or data.get("name"),
        "start": _date(season.get("start") or data.get("start")),
        "end": _date(season.get("end") or data.get("end")),
        "season_id": _int(season.get("_id", season.get("seasonid", data.get("seasonid")))),
    }
    return _clean(out) or None


# ---------------------------------------------------------------- transfers / injuries
def parse_team_transfers(doc):
    """Normalised transfer moves from stats_team_transfers/{uid}."""
    data = unwrap(doc)
    if data is None:
        return None
    rows = None
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        for k in ("transfers", "transfersin", "transfersout", "moves", "items"):
            if isinstance(data.get(k), list):
                rows = data[k]
                break
    if not isinstance(rows, list) or not rows:
        return None

    def _team_name(v):
        if isinstance(v, dict):
            return v.get("name") or v.get("mediumname")
        return v if isinstance(v, str) else None

    out = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        p = r.get("player") if isinstance(r.get("player"), dict) else {}
        name = p.get("name") or p.get("fullname") or r.get("player") or r.get("name")
        if not isinstance(name, str) or not name.strip():
            name = None
        t = r.get("time") if isinstance(r.get("time"), dict) else {}
        row = {
            "player": name.strip() if isinstance(name, str) else None,
            "from": _team_name(r.get("from") or r.get("fromteam") or r.get("from_team")),
            "to": _team_name(r.get("to") or r.get("toteam") or r.get("to_team")),
            "date": r.get("date") or t.get("date") or (r.get("time") if isinstance(r.get("time"), str) else None),
            "type": r.get("type") or r.get("transfertype") or r.get("direction"),
            "fee": r.get("fee") or r.get("amount"),
        }
        cleaned = _clean(row)
        if cleaned.get("player") or cleaned.get("from") or cleaned.get("to"):
            out.append(cleaned)
    return out or None


def _inj_date(v):
    if isinstance(v, dict):
        return v.get("date") or v.get("uts")
    return v


def parse_injuries(doc, team_uid=None):
    """Injury/suspension list from stats_team_injuries/{uid} or injurylist/{season}.

    When team_uid is given, rows are filtered on uniqueteam._id / team.uid.
    Returns list (possibly empty when doc had rows but none matched team_uid),
    or None when the document carries no usable rows at all.
    """
    data = unwrap(doc)
    if data is None:
        return None
    rows = None
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        for k in ("injuries", "players", "playerstatus", "rows", "items", "list"):
            if isinstance(data.get(k), list):
                rows = data[k]
                break
        if rows is None and (data.get("player") or data.get("name")):
            rows = [data]
    if not isinstance(rows, list) or not rows:
        return None
    want = _int(team_uid)
    out = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        ut = r.get("uniqueteam") or r.get("team") or {}
        rid = _side_uid(ut) if isinstance(ut, dict) else _int(ut)
        if want is not None and rid is not None and rid != want:
            continue
        p = r.get("player") if isinstance(r.get("player"), dict) else {}
        name = p.get("fullname") or p.get("name") or (r.get("player") if isinstance(r.get("player"), str) else r.get("name"))
        if not isinstance(name, str) or not name.strip():
            continue
        st = r.get("status")
        if isinstance(st, dict):
            status = st.get("status") or st.get("name")
            missing = st.get("missing")
            doubtful = st.get("doubtful")
            start = _inj_date(st.get("start"))
            end = _inj_date(st.get("end"))
            comment = st.get("comment") or None
        else:
            status = st if isinstance(st, str) else r.get("type")
            missing = r.get("missing")
            doubtful = r.get("doubtful")
            start = _inj_date(r.get("start"))
            end = _inj_date(r.get("end"))
            comment = r.get("comment") or None
        row = {
            "player": name.strip(),
            "position": _position_label(p.get("position")) if isinstance(p, dict) else None,
            "status": status,
            "missing": missing,
            "doubtful": doubtful,
            "start": start,
            "end": end,
            "comment": comment,
            "team_uid": rid,
        }
        out.append(_clean(row))
    if not out and want is not None and rows and any(isinstance(r, dict) for r in rows):
        return []
    return out or None


parse_team_injuries = parse_injuries
parse_season_injurylist = parse_injuries
