#!/usr/bin/env python3
"""Unit tests for stats_extras.py - the 13 gismo endpoint parsers added 20 Dec 2026.

Pure, synthetic shapes mirror the live gismo payloads (and reuse the snapshot
fixtures for match_stats / match_squads where a real doc exists).
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stats_extras as se  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"


def _env(data):
    return {"doc": [{"_doc": "stats", "data": data}]}


# ---------------------------------------------------------------- 5.1 position_history
def test_position_history_plan_shape():
    doc = _env({"rounds": [{"position": 4}, {"position": 7},
                           {"position": 3}], "tableSize": 20})
    out = se.parse_position_history(doc)
    assert out["current"] == 3
    assert out["best"] == 3
    assert out["worst"] == 7
    assert out["trend"] == -1
    assert out["rounds"] == [4, 7, 3]
    assert out["tableSize"] == 20


def test_position_history_real_gismo_shape():
    data = {
        "teamcount": 12, "roundcount": 3,
        "currentseason": {
            "574741": [
                {"_doc": "seasonpos", "round": 3, "position": 5},
                {"_doc": "seasonpos", "round": 1, "position": 9},
                {"_doc": "seasonpos", "round": 2, "position": 7},
            ]
        },
    }
    out = se.parse_position_history(_env(data), uid=574741)
    assert out["current"] == 5
    assert out["best"] == 5
    assert out["worst"] == 9
    assert out["rounds"] == [9, 7, 5]
    assert out["trend_climbed"] == 4
    assert out["series"] == [[1, 9], [2, 7], [3, 5]]
    assert out["tableSize"] == 12
    assert se.parse_position_history(_env(data), uid=999) is None
    assert se.parse_position_history(None) is None
    assert se.parse_position_history({"doc": [{"_doc": "exception", "data": {}}]}) is None


# ---------------------------------------------------------------- 5.2 conversion_pct
def test_conversion_pct():
    assert se.conversion_pct(3, 4, 2, 4) == 30.0
    assert se.conversion_pct(0, 5, 1, 0) == 0.0
    assert se.conversion_pct(3, 0, 0, 0) is None
    assert se.conversion_pct(None, 1, 1, 1) is None
    assert se.conversion_pct(2, 1, None, 3) == 50.0
    uq = {"goals_scored": {"average": 1.5}, "shots_on_goal": {"average": 3.0},
          "shots_off_goal": {"average": 2.0}, "shots_blocked": {"average": 1.0}}
    assert se.conversion_pct_from_unique(uq) == 25.0
    assert se.conversion_pct_from_unique(None) is None


# ---------------------------------------------------------------- 5.3 venue_result_splits
def _m(mid, hu, au, fh, fa, h1=None, a1=None, uts=1000):
    m = {
        "_id": mid, "time": {"uts": uts},
        "periods": {"ft": {"home": fh, "away": fa}},
        "teams": {"home": {"uid": hu}, "away": {"uid": au}},
    }
    if h1 is not None:
        m["periods"]["p1"] = {"home": h1, "away": a1}
    return m


def test_venue_result_splits():
    matches = [
        _m(1, 10, 20, 2, 0, 1, 0, 100),   # home team 10: HT win, CS, over0.5
        _m(2, 30, 10, 1, 1, 0, 1, 200),   # away team 10: draw, scores, no CS
        _m(3, 10, 40, 0, 1, 0, 0, 300),   # home team 10: loss, FTS, no HT over
        _m(4, 10, 50, None, None, None, None, 400),  # not played
        _m(5, 10, 60, 3, 3, 2, 2, 900),   # future relative to kickoff 500
    ]
    out = se.venue_result_splits(matches, 10, kickoff_uts=500)
    assert out["all"]["n"] == 3
    assert out["all"]["ht_win_pct"] == 66.7
    assert out["all"]["failed_to_score_pct"] == 33.3
    assert out["all"]["clean_sheet_pct"] == 33.3
    assert out["all"]["ht_over05_pct"] == 66.7
    assert out["home"]["n"] == 2
    assert out["home"]["ht_win_pct"] == 50.0
    assert out["home"]["failed_to_score_pct"] == 50.0
    assert out["away"]["n"] == 1
    assert out["away"]["failed_to_score_pct"] == 0.0
    assert se.venue_result_splits([], 10) is None
    assert se.venue_result_splits(matches, 999) is None


# ---------------------------------------------------------------- 5.4 highest_win
def test_highest_win_stored_shape_and_plan_shape():
    stored = [
        {"home_uid": 10, "away_uid": 20, "home_goals": 3, "away_goals": 0, "date": "01/01/13"},
        {"home_uid": 30, "away_uid": 10, "home_goals": 1, "away_goals": 2, "date": "16/09/14"},
        {"home_uid": 10, "away_uid": 20, "home_goals": 1, "away_goals": 1, "date": "01/01/15"},
        {"home_uid": 10, "away_uid": 20, "home_goals": 0, "away_goals": 4, "date": "01/01/16"},
    ]
    assert se.highest_win(stored, 10) == {"score": "3:0", "date": "01/01/13"}
    assert se.highest_win(stored, 20) == {"score": "4:0", "date": "01/01/16"}
    assert se.highest_win(stored, 99) is None
    plan_shape = [{"home_team_id": 10, "away_team_id": 20, "home_goals": 2,
                   "away_goals": 0, "date": "2014-09-16"}]
    assert se.highest_win(plan_shape, 10) == {"score": "2:0", "date": "2014-09-16"}
    assert se.highest_win(_env({"matches": stored}), 10)["score"] == "3:0"


# ---------------------------------------------------------------- 5.5 match insights
def test_match_insights():
    doc = _env({"insights": [
        {"text": "A year ago the club was 8th with 23 points."},
        "Away record 1-1-6 in the last eight.",
        {"text": "A year ago the club was 8th with 23 points."},
        {"description": "No win in the last nine."},
    ]})
    out = se.parse_match_insights(doc)
    assert out == [
        "A year ago the club was 8th with 23 points.",
        "Away record 1-1-6 in the last eight.",
        "No win in the last nine.",
    ]
    assert se.commentary_facts(doc) == out
    assert se.parse_match_insights(_env({"insights": []})) is None
    assert se.parse_match_insights({"doc": [{"_doc": "exception"}]}) is None


# ---------------------------------------------------------------- 5.6 manager country / squad / usual lineup
def test_manager_country():
    ti = _env({"manager": {"name": "Borbely, Balazs",
                           "nationality": {"_id": 193, "a2": "sk", "name": "Slovakia"}}})
    assert se.manager_country(ti) == "Slovakia"
    assert se.manager_country(_env({"manager": {"country": "Germany"}})) == "Germany"
    assert se.manager_country(_env({"manager": {"name": "X"}})) is None
    assert se.manager_country(None) is None


def test_usual_lineup_and_squad_averages():
    squad = _env({"players": [
        {"_id": 1, "name": "Keeper, A", "shirtnumber": 1, "position": {"shortname": "GK"},
         "birthdate": {"uts": 946684800}, "height": 190, "weight": 85},
        {"_id": 2, "name": "Defender, B", "shirtnumber": 4, "position": {"shortname": "DEF"},
         "birthdate": {"uts": 946684800}, "height": 0, "weight": 80},
        {"_id": 3, "name": "Mid, C", "shirtnumber": 8, "position": {"shortname": "MID"},
         "birthdate": {"uts": 946684800}, "height": 180, "weight": 0},
        {"_id": 4, "name": "Forward, D", "shirtnumber": 9, "position": {"shortname": "FWD"},
         "birthdate": {"uts": 946684800}, "height": 185, "weight": 82},
    ]})
    players = se.parse_squad(squad)
    assert [p["name"] for p in players] == ["Keeper, A", "Defender, B", "Mid, C", "Forward, D"]
    av = se.squad_averages(players, now=946684800 + 20 * 31_557_600)
    assert av["avg_age"] == 20.0
    assert av["avg_height_cm"] == 185.0   # zero sentinel excluded
    assert av["avg_weight_kg"] == 82.3    # zero sentinel excluded
    lineup = [
        {"name": "Forward, D", "number": 9, "position": "FWD", "substitute": False},
        {"name": "Forward, D", "number": 9, "position": "FWD", "substitute": False},
        {"name": "Forward, D", "number": 9, "position": "FWD", "substitute": False},
        {"name": "Mid, C", "number": 8, "position": "MID", "substitute": False},
        {"name": "Mid, C", "number": 8, "position": "MID", "substitute": False},
        {"name": "Keeper, A", "number": 1, "position": "GK", "substitute": False},
        {"name": "Defender, B", "number": 4, "position": "DEF", "substitute": True},
        {"name": "Defender, B", "number": 4, "position": "DEF", "substitute": True},
    ]
    usual = se.usual_lineup(squad, lineup, limit=2)
    assert [r["name"] for r in usual] == ["Forward, D", "Mid, C"]
    assert usual[0] == {"name": "Forward, D", "number": 9, "position": "FWD"}
    fallback = se.usual_lineup(squad, None, limit=3)
    assert [r["name"] for r in fallback] == ["Keeper, A", "Defender, B", "Mid, C"]
    assert se.usual_lineup(None, None) is None


def test_parse_match_lineup_and_match_squads():
    lu = _env({
        "teams": {"home": {"_id": 1}, "away": {"_id": 2}},
        "players": {
            "home": [{"player": {"_id": 11, "name": "A One"}, "shirtnumber": 1,
                      "position": {"name": "Goalkeeper", "matchpos": "G"},
                      "substitute": False, "minutesplayed": 90}],
            "away": [{"player": {"_id": 21, "name": "B One"}, "shirtnumber": 9,
                      "position": {"name": "Forward", "matchpos": "F"},
                      "substitute": True, "minutesplayed": 20}],
        },
        "managers": {"home": {"name": "Coach H"}, "away": {"name": "Coach A"}},
    })
    out = se.parse_match_lineup(lu)
    assert out["home"][0] == {"name": "A One", "number": 1, "position": "Goalkeeper",
                              "formation_code": "G", "substitute": False, "minutes": 90.0}
    assert out["away"][0]["substitute"] is True
    assert out["managers"] == {"home": "Coach H", "away": "Coach A"}
    # real snapshot match_squads fixture
    raw = json.loads((FIX / "a07_match_squads.json").read_text(encoding="utf-8"))
    ms = se.parse_match_squads(raw)
    assert ms and ms["home"] and ms["home"][0]["number"] == 1
    assert ms["formation"]["home"]


# ---------------------------------------------------------------- match stats / goal minutes
def test_match_stats_fixture():
    raw = json.loads((FIX / "a03_stats_match_stats.json").read_text(encoding="utf-8"))
    out = se.parse_match_stats(raw)
    assert out and out.get("home")
    first = out["home"][0]
    assert first["name"] and isinstance(first.get("stats"), dict)
    assert "minutes" in first["stats"]
    assert se.parse_match_stats({"doc": [{"_doc": "exception"}]}) is None
    assert se.parse_match_stats(None) is None


def test_goal_minutes():
    doc = _env({"goalsminute": [
        {"minute": 12, "team": "home", "player": "A"},
        {"minute": "45+2", "team": "away", "player": "B"},
        {"minute": 78, "side": "home", "player": "C"},
    ]})
    out = se.parse_goal_minutes(doc)
    assert out["all"] == [12, 45, 78]
    assert out["home"] == [12, 78]
    assert out["away"] == [45]
    assert se.parse_goal_minutes(_env({"nothing": 1})) is None


# ---------------------------------------------------------------- scoring/conceding
def test_scoring_conceding():
    data = {
        "team": {"_id": 1925, "name": "Ferencvarosi"},
        "stats": {
            "totalmatches": {"total": 10, "home": 5, "away": 5},
            "scoring": {
                "goalsscoredaverage": {"total": 2.1, "home": 2.4, "away": 1.8},
                "bothteamsscoredaverage": {"total": 0.6, "home": 0.4, "away": 0.8},
                "failedtoscoreaverage": {"total": 0.0, "home": 0.0, "away": 0.0},
                "scoringathalftimeaverage": {"total": 0.7, "home": 0.6, "away": 0.8},
                "goalsscoredfirsthalfaverage": {"total": 0.9, "home": 0.8, "away": 1.0},
                "goalsbyminutes": {"46-60": {"total": 0.5, "home": 0.8, "away": 0.2},
                                   "61-75": {"total": 0.2, "home": 0.4, "away": 0},
                                   "76-90": {"total": 0.5, "home": 0.4, "away": 0.6}},
            },
            "conceding": {
                "goalsconcededaverage": {"total": 0.7, "home": 0.6, "away": 0.8},
                "cleansheetsaverage": {"total": 0.4, "home": 0.6, "away": 0.2},
                "goalsconcededfirsthalfaverage": {"total": 0.4, "home": 0.0, "away": 0.8},
                "goalsbyminutes": {"46-60": {"total": 0.0, "home": 0.0, "away": 0.0},
                                   "61-75": {"total": 0.0, "home": 0.0, "away": 0.0},
                                   "76-90": {"total": 0.3, "home": 0.6, "away": 0.0}},
            },
        },
    }
    out = se.parse_scoring_conceding(_env(data))
    assert out["scored_avg"] == 2.1
    assert out["conceded_avg"] == 0.7
    assert out["btts_pct"] == 60.0
    assert out["clean_sheet_pct"] == 40.0
    assert out["goals_2h_avg"] == 1.2
    assert out["home"]["scored_avg"] == 2.4
    assert out["away"]["btts_pct"] == 80.0
    assert out["team"] == "Ferencvarosi"
    assert se.parse_scoring_conceding({"stats": {}}) is None


def test_team_disciplinary():
    data = {"stats": {
        "totalmatches": {"total": 10, "home": 5, "away": 5},
        "yellowcardsaverage": {"total": 1.8, "home": 1.4, "away": 2.2},
        "yellowredcardsaverage": {"total": 0.0, "home": 0.0, "away": 0.0},
        "redcardsaverage": {"total": 0.1, "home": 0.2, "away": 0.0},
        "penaltiesawardedagainstaverage": {"total": 0.1, "home": 0.0, "away": 0.2},
    }}
    out = se.parse_team_disciplinary(_env(data))
    assert out["yellow_avg"] == 1.8
    assert out["red_avg"] == 0.1
    assert out["total_avg"] == 1.9
    assert out["penalties_against_avg"] == 0.1
    assert out["splits"]["home"]["yellow_avg"] == 1.4
    home = se.parse_team_disciplinary(_env(data), venue="home")
    assert home["yellow_avg"] == 1.4
    assert se.parse_team_disciplinary(_env({"stats": {}})) is None


# ---------------------------------------------------------------- league summary / formtable / meta / transfers / injuries
def test_league_summary():
    doc = _env({"stats": {
        "goalsscoredaverage": {"total": 2.81, "home": 3.0, "away": 2.6},
        "goalsconcededaverage": {"total": 2.81, "home": 2.6, "away": 3.0},
        "bothteamsscoredaverage": {"total": 0.55},
        "yellowcardsaverage": {"total": 4.6},
        "cornersaverage": {"total": 8.14},
        "matches": 120,
        "seasonid": 142776,
    }})
    out = se.parse_league_summary(doc)
    assert out["goalsscoredaverage"] == 2.81
    assert out["yellowcardsaverage"] == 4.6
    assert "seasonid" not in out
    assert se.parse_league_summary(None) is None


def test_formtable_season_meta_transfers_injuries():
    ft = _env({"tables": [{"tablerows": [
        {"pos": 1, "team": {"_id": 10, "name": "Alpha"}, "total": 15, "pointsTotal": 33},
        {"pos": 2, "team": {"_id": 20, "name": "Beta"}, "total": 15, "pointsTotal": 30},
    ]}]})
    rows = se.parse_formtable(ft)
    assert rows[0] == {"position": 1, "team": "Alpha", "uid": 10, "played": 15, "points": 33}
    assert se.parse_formtable({"doc": [{"_doc": "exception"}]}) is None

    meta = _env({"season": {"name": "Premier League 26/27",
                            "start": {"date": "15/08/26"}, "end": {"date": "24/05/27"}}})
    assert se.parse_season_meta(meta) == {
        "name": "Premier League 26/27", "start": "15/08/26", "end": "24/05/27"}

    tr = _env({"transfers": [
        {"player": {"name": "A Player"}, "from": {"name": "Club A"},
         "to": {"name": "Club B"}, "date": "01/07/26", "type": "transfer"},
    ]})
    assert se.parse_team_transfers(tr)[0]["player"] == "A Player"
    assert se.parse_team_transfers(tr)[0]["from"] == "Club A"
    assert se.parse_team_transfers(_env({"transfers": []})) is None

    inj = _env([
        {"uniqueteam": {"_id": 10}, "player": {"name": "P One"},
         "status": {"status": "Missing", "name": "Injured", "missing": 1,
                    "doubtful": 0, "start": {"date": "05/01/26"},
                    "end": {"date": "14/10/26"}, "comment": "knee"}},
        {"uniqueteam": {"_id": 20}, "player": {"name": "P Two"},
         "status": {"status": "Doubtful", "doubtful": 1}},
    ])
    out = se.parse_injuries(inj, team_uid=10)
    assert len(out) == 1 and out[0]["player"] == "P One"
    assert out[0]["end"] == "14/10/26"
    assert se.parse_injuries(inj, team_uid=30) == []
    assert se.parse_injuries(_env([])) is None
