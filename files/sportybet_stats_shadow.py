"""Record-only derivations for bookmaker Stats tab fields.

Shadow module. It is pure and has no live caller. It never changes
picks, confidence, ranking, slips or booking. Inputs are normalised packet
rows, not raw vendor payloads, so promotion can wire it behind the existing
packet adapter after review.
"""

from copy import deepcopy
from datetime import date


RECORD_ONLY = True
MIN_RATE_N = 5
SHRINKAGE_N = 5.0


def _num(value):
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out and out not in (float("inf"), float("-inf")) else None


def _rate(hits, n, league_rate=None):
    hits = _num(hits)
    n = _num(n)
    if hits is None or n is None or n <= 0 or hits < 0 or hits > n:
        return {"status": "not_publicly_available", "n": None}
    raw = hits / n
    league = _num(league_rate)
    shrunk = raw
    if league is not None and 0 <= league <= 1:
        shrunk = (hits + SHRINKAGE_N * league) / (n + SHRINKAGE_N)
    return {
        "status": "usable" if n >= MIN_RATE_N else "thin_sample",
        "hits": int(hits),
        "n": int(n),
        "rate": round(raw, 4),
        "shrunk_rate": round(shrunk, 4),
        "league_rate": league,
        "league_delta": round(shrunk - league, 4) if league is not None else None,
    }


def _venue_rates(team, league):
    out = {}
    for venue in ("home", "away", "total"):
        row = (team.get("venue_rates") or {}).get(venue) or {}
        league_row = (league.get("venue_rates") or {}).get(venue) or {}
        out[venue] = {}
        for field in (
            "btts", "over_1_5", "over_2_5", "clean_sheet",
            "failed_to_score", "ht_win", "ht_draw", "ht_loss",
        ):
            item = row.get(field) or {}
            out[venue][field] = _rate(
                item.get("hits"), item.get("n"), league_row.get(field)
            )
    return out


def _count_rates(team, league):
    out = {}
    for venue in ("home", "away", "total"):
        row = (team.get("count_rates") or {}).get(venue) or {}
        league_row = (league.get("count_rates") or {}).get(venue) or {}
        out[venue] = {}
        for field in ("corners_for", "corners_against", "cards_for", "cards_against"):
            item = row.get(field) or {}
            total = _num(item.get("total"))
            n = _num(item.get("n"))
            league_avg = _num(league_row.get(field))
            if total is None or n is None or n <= 0 or total < 0:
                out[venue][field] = {"status": "not_publicly_available", "n": None}
                continue
            raw = total / n
            shrunk = raw
            if league_avg is not None:
                shrunk = (total + SHRINKAGE_N * league_avg) / (n + SHRINKAGE_N)
            out[venue][field] = {
                "status": "usable" if n >= MIN_RATE_N else "thin_sample",
                "n": int(n),
                "average": round(raw, 4),
                "shrunk_average": round(shrunk, 4),
                "league_average": league_avg,
                "league_delta": round(shrunk - league_avg, 4)
                if league_avg is not None else None,
            }
    return out


def _trajectory(team):
    points = []
    for row in team.get("standings_trajectory") or []:
        if not isinstance(row, dict):
            continue
        rnd = _num(row.get("round"))
        pos = _num(row.get("position"))
        if rnd is not None and pos is not None and pos > 0:
            points.append((rnd, pos))
    points.sort()
    if len(points) < 3:
        return {"status": "not_publicly_available", "points": len(points)}
    first = points[0][1]
    last = points[-1][1]
    recent = points[-5:]
    return {
        "status": "usable",
        "points": len(points),
        "first_position": first,
        "current_position": last,
        "season_change": first - last,
        "recent_change": recent[0][1] - recent[-1][1],
        "best_position": min(p for _, p in points),
        "worst_position": max(p for _, p in points),
    }


def _schedule(team, kickoff):
    try:
        base = date.fromisoformat(str(kickoff)[:10])
    except ValueError:
        base = None
    upcoming = []
    for value in team.get("upcoming_dates") or []:
        try:
            upcoming.append(date.fromisoformat(str(value)[:10]))
        except ValueError:
            continue
    upcoming.sort()
    if base is None or not upcoming:
        return {"status": "not_publicly_available"}
    future = [d for d in upcoming if d > base]
    return {
        "status": "usable" if future else "not_publicly_available",
        "days_to_next": (future[0] - base).days if future else None,
        "matches_next_14_days": sum(1 for d in future if (d - base).days <= 14),
    }


def _availability(team):
    usual = team.get("usual_xi") or []
    missing = team.get("missing_usual_starters")
    top_goals = _num(team.get("top_scorer_goals"))
    team_goals = _num(team.get("team_goals"))
    share = None
    if top_goals is not None and team_goals and team_goals > 0:
        share = round(top_goals / team_goals, 4)
    return {
        "status": "usable" if usual else "not_publicly_available",
        "usual_xi_count": len(usual),
        "formation": team.get("formation"),
        "formation_confirmed": bool(team.get("formation_confirmed")),
        "missing_usual_starters": missing,
        "top_scorer_goal_share": share,
        "top_scorer_out": team.get("top_scorer_out"),
    }


def _h2h(rows, kickoff):
    try:
        base = date.fromisoformat(str(kickoff)[:10])
    except ValueError:
        base = None
    qualifying = []
    for row in rows or []:
        if not isinstance(row, dict) or not row.get("same_competition"):
            continue
        try:
            played = date.fromisoformat(str(row.get("date"))[:10])
        except ValueError:
            continue
        if base is None or played >= base or (base - played).days > 1095:
            continue
        home_goals = _num(row.get("home_goals"))
        away_goals = _num(row.get("away_goals"))
        if home_goals is None or away_goals is None:
            continue
        if home_goals < 0 or away_goals < 0:
            continue
        qualifying.append((home_goals, away_goals))
    if len(qualifying) < 3:
        return {
            "status": "thin_sample",
            "qualifying_meetings": len(qualifying),
            "max_total_move_pct": 10,
            "usable_for_total": False,
        }
    totals = [h + a for h, a in qualifying]
    return {
        "status": "usable",
        "qualifying_meetings": len(qualifying),
        "average_total_goals": round(sum(totals) / len(totals), 4),
        "btts_rate": round(sum(1 for h, a in qualifying if h > 0 and a > 0) / len(qualifying), 4),
        "over_2_5_rate": round(sum(1 for t in totals if t > 2.5) / len(totals), 4),
        "max_total_move_pct": 10,
        "usable_for_total": True,
    }


def derive_shadow_record(packet):
    """Return a record-only shadow row. The input is not mutated."""
    source = deepcopy(packet or {})
    league = source.get("league") or {}
    teams = {}
    for side in ("home", "away"):
        team = source.get(side) or {}
        teams[side] = {
            "venue_rates": _venue_rates(team, league),
            "count_rates": _count_rates(team, league),
            "standings_trajectory": _trajectory(team),
            "schedule": _schedule(team, source.get("kickoff")),
            "availability": _availability(team),
        }
    return {
        "record_only": True,
        "shadow_kind": "sportybet_stats_fields",
        "event_id": source.get("event_id"),
        "kickoff": source.get("kickoff"),
        "teams": teams,
        "h2h_d25": _h2h(source.get("h2h"), source.get("kickoff")),
        "quarantined": {
            "win_probability": "odds_derived_not_independent",
            "form_percent": "definition_not_proven",
            "conversion_rate": "definition_and_shot_quality_not_proven",
            "squad_demographics": "low_decision_value",
            "stadium_capacity": "low_decision_value",
            "commentary": "selected_facts_not_evidence",
        },
        "live_effect": "none",
    }
