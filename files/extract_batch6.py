#!/usr/bin/env python3
"""Extract compact packets for batch 6 (28 fixtures) from the 2 Dec run files."""
import json, os, re

# F-242: GOAT_RUN_DIR-aware (was a hardcoded 2026-12-06 BASE, which the
# 9 Dec sync reintroduced and broke batch 6 until the run-folder copy
# was patched). Default is the current run date.
BASE = os.environ.get("GOAT_RUN_DIR", "/home/hatch/workspace/daily-runs/2026-12-09")
BATCH = json.load(open(os.path.join(BASE, "analysis_batches/batch_6.json")))
IDS = BATCH["eventIds"]

KEEP = {
 "1X2","Double Chance","Draw No Bet","Handicap","Over/Under","Home O/U","Away O/U",
 "GG/NG","Both Halves Over X.5","Both Halves Under X.5","Both Halves Over 0.5",
 "Home To Win Either Half","Away To Win Either Half","Home To Win Both Halves",
 "Away To Win Both Halves","Home To Score In Both Halves","Away To Score In Both Halves",
 "1st Half - Over/Under","1st Half - 1X2","1st Half - GG/NG","1st Half - Double Chance",
 "1st Half - Draw No Bet","2nd Half - Total","2nd Half - 1X2","2nd Half - GG/NG",
 "2nd Half - Double Chance","2nd Half - Draw No Bet","Goal Bounds","Goal Bounds - Home",
 "Goal Bounds - Away","1X2 & Over/Under","1X2 & GG/NG","Double Chance & Total",
 "Double Chance & GG/NG","Corners - Over/Under","Home Team Total Corners",
 "Away Team Total Corners","Corners 1X2","Corner Handicap","Bookings - Over/Under",
 "Home Team Total Bookings","Away Team Total Bookings","Fouls Over/Under",
 "Home Team Fouls Over/Under","Away Team Fouls Over/Under","Shots Over/Under",
 "Shots on Target Over/Under","Offsides Over/Under","Home Offsides Over/Under",
 "Away Offsides Over/Under","To Qualify","1st Half - Total Corners",
 "1st Half - Home Total Corners","1st Half - Away Total Corners","Total Corners",
 "Home Team Shots Over/Under","Away Team Shots Over/Under",
 "Home Team Shots on Target O/U","Away Team Shots on Target O/U",
 "Total Booking Points","Match Cards","Home Team Total Shots","Away Team Total Shots",
 "1st Half - Home O/U","1st Half - Away O/U","2nd Half - Home Team Total",
 "2nd Half - Away Team Total","Home Team Multigoals","Away Team Multigoals",
 # D-27: Clean Sheet / Win to Nil — the new family; without these the
 # packets drop the markets and batch 6 can never price the family.
 "Home Team Clean Sheet","Away Team Clean Sheet",
 "Home Team Win To Nil","Away Team Win To Nil",
 "Home Or Any Clean Sheet","Draw Or Any Clean Sheet","Away Or Any Clean Sheet",
 "1st Half - Home Clean Sheet","1st Half - Away Clean Sheet",
 "2nd Half - Home Clean Sheet","2nd Half - Away Clean Sheet",
 "HT Home to Win to Nil Yes/No","HT Away to Win to Nil Yes/No",
 "2nd Half Home to Win to Nil Y/N","2nd Half Away to Win to Nil Y/N",
 "Multigoals","Goal Range","1st Half - Multigoals","2nd Half - Multigoals",
 "Both Halves Over 1.5","Both Halves Under 1.5","Home Team Corner Range",
 "Away Team Corner Range","Corner Range","Total Bookings","1st Half - Total Bookings",
 "Shots 1X2","Shots on Target 1X2","Bookings 1X2","Bookings Handicap",
}

def val(d, *keys):
    cur = d
    for k in keys:
        if not isinstance(cur, dict) or k not in cur: return None
        cur = cur[k]
    if isinstance(cur, dict): return cur.get("value")
    return cur

events = json.load(open(os.path.join(BASE, "events.json")))
ev_by = {e["eventId"]: e for e in events}
enr = json.load(open(os.path.join(BASE, "enrichment_v2.json")))
fd = json.load(open(os.path.join(BASE, "football_data.json")))
ms = json.load(open(os.path.join(BASE, "msport_comparison.json")))
pi = json.load(open(os.path.join(BASE, "pi_ratings.json"))) if os.path.exists(os.path.join(BASE, "pi_ratings.json")) else {}

def fd_block(eid):
    if isinstance(fd, dict):
        return fd.get(eid)
    if isinstance(fd, list):
        for b in fd:
            if b.get("eventId") == eid: return b
    return None

def ms_block(eid):
    if isinstance(ms, dict): return ms.get(eid)
    if isinstance(ms, list):
        for b in ms:
            if b.get("eventId") == eid: return b
    return None

def pi_block(eid):
    if isinstance(pi, dict): return pi.get(eid)
    return None

out = {}
for eid in IDS:
    ev = ev_by[eid]
    p = enr.get(eid, {})
    e = p.get("enrichment", {}) if isinstance(p, dict) else {}
    ng = p.get("non_goal_rates", {}) if isinstance(p, dict) else {}
    gth = p.get("goal_timing_halves", {}) if isinstance(p, dict) else {}
    gt = p.get("goal_timing", {}) if isinstance(p, dict) else {}
    # H2H hunt
    h2h = None
    for cand in (p.get("distill_additions", {}), e.get("match_context", {})):
        if isinstance(cand, dict):
            for k, v in cand.items():
                if "h2h" in k.lower() or "head" in k.lower():
                    h2h = {k: v}
    markets = []
    for m in ev.get("odds", {}).get("markets", []):
        if m.get("name") in KEEP:
            markets.append({"id": m["id"], "name": m["name"], "desc": m.get("desc"), "outcomes": m["outcomes"]})
    def team(side):
        return {
            "ppg": val(e, "match_performance", side, "ppg"),
            "pos": val(e, "match_performance", side, "league_position"),
            "form": val(e, "match_performance", side, "form_last5"),
            "gf": val(e, "attacking", side, "goals_scored_per_match"),
            "ga": val(e, "defensive", side, "goals_conceded_per_match"),
            "xg": val(e, "attacking", side, "xg"),
            "xga": val(e, "defensive", side, "xga"),
            "rest": val(e, "match_performance", side, "rest_days"),
            "elo": val(e, "elo", side),
            "poss": val(e, "tactical", side, "possession_pct"),
            "formation": val(e, "tactical", side, "formation"),
            "manager": val(e, "tactical", side, "manager"),
            "inj": val(e, "squad_availability", side, "confirmed_injuries_gismo"),
            "shots": val(e, "attacking", side, "shots_per_match"),
            "sot": val(e, "attacking", side, "shots_on_target_per_match"),
            "corners_season": val(e, "attacking", side, "corners_per_match"),
        }
    def ngr(side):
        s = ng.get(side, {}) if isinstance(ng, dict) else {}
        if not isinstance(s, dict): return {}
        r = {}
        for k in ("corners","shots_on_target","shots_off_target","goal_attempts","fouls","offsides","yellow_cards","red_cards","possession"):
            d = s.get(k)
            if isinstance(d, dict):
                r[k] = {"for": d.get("for_avg"), "against": d.get("against_avg"), "n": d.get("for_n")}
        r["combined_expected_corners"] = s.get("combined_expected_corners")
        r["total_corners_hit_rates"] = s.get("total_corners_hit_rates")
        r["total_corners_avg"] = s.get("total_corners_avg")
        r["total_cards_for_avg"] = s.get("total_cards_for_avg")
        r["total_shots_for_avg"] = s.get("total_shots_for_avg")
        r["matches_with_data"] = s.get("matches_with_data")
        r["status"] = s.get("status")
        return r
    out[eid] = {
        "eventId": eid, "home": ev["home"], "away": ev["away"], "league": ev["league"],
        "kickoff_wat": ev["kickoff_wat"],
        "retrieved_at": ev.get("odds", {}).get("retrieved_at"),
        "market_names": sorted(set(str(m["name"]) for m in ev.get("odds", {}).get("markets", []))),
        "markets": markets,
        "home": team("home"), "away": team("away"),
        "ng_home": ngr("home"), "ng_away": ngr("away"),
        "halves_home": gth.get("home"), "halves_away": gth.get("away"),
        "goal_timing_home": (gt.get("home") or {}).get("goals_scored_by_band") if isinstance(gt, dict) else None,
        "weather": val(e, "match_context", "weather"),
        "venue": val(e, "match_context", "venue"),
        "h2h": h2h,
        "margin": val(e, "betting_market", "market_margin_vig_pct"),
        "msport": ms_block(eid),
        "football_data": fd_block(eid),
        "pi": pi_block(eid),
        "enr_retrieved": p.get("retrieved_at") if isinstance(p, dict) else None,
        "sources": p.get("sources_used") if isinstance(p, dict) else None,
    }

os.makedirs(os.path.join(BASE, "analysis_results"), exist_ok=True)
with open(os.path.join(BASE, "analysis_results/batch_6_packets.json"), "w") as f:
    json.dump(out, f)
print("wrote packets for", len(out), "fixtures")
for eid, p in out.items():
    print(eid, p["home"], "v", p["away"], "| markets kept:", len(p["markets"]), "| names:", len(p["market_names"]), "| fd:", "yes" if p["football_data"] else "no", "| ms:", "yes" if p["msport"] else "no")
