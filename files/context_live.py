#!/usr/bin/env python3
"""Phase 2 context, live. Lawful context is consumed live.

Lawful routes only, per licence decisions L1 to L10 recorded
19 Dec 2026. This module makes no network call. Callers inject
held records or values fetched through an official API whose
licence record allows the exact use. Rejected sources are never
fetchable here. Weather and news context never push a pick toward
Under or GG No. Blocked sources read blocked_by_licence or
missing in the live packet, never invented, never shadow. A missing input reads missing, never invented.
"""
import copy
import hashlib
import json
import math
from datetime import date

REJECTED_SOURCES = frozenset({
    "betexplorer", "fbref", "clubelo", "understat",
    "open_meteo_free", "premier_league_articles",
})

STATUSES = frozenset({
    "present", "missing", "stale", "disagreement",
    "blocked_by_licence", "fetch_failed",
})

# Coverage bars locked before any trial, L8. Present over eligible.
COVERAGE_BARS = {
    "weather": 0.80,
    "own_elo": 0.70,
    "news_rss": 0.90,
    "referee": 0.90,
    "thesportsdb_results": 0.50,
    "xg_proxy": 0.80,
    "schedule": 0.80,
}

LICENCE_ROUTES = {
    "L1_weather": "official_api_free_terms_verified_or_held_forecast",
    "L2_elo": "own_elo_from_held_results",
    "L3_xg": "labelled_proxy_from_held_shots_or_lawful_official_api",
    "L4_results": "thesportsdb_internal_only_blocked_for_live_display",
    "L5_rejected": "betexplorer_and_fbref_never_scraped",
    "L6_schedule": "held_data_arithmetic_only",
    "L7_news_referee": "official_rss_per_feed_licence_and_held_referee_records",
    "L8_coverage": "bars_locked_before_trial",
    "L9_spend": "no_spend_free_terms_only",
    "L10_scope": "implement_every_feature_substitution_allowed",
}


MET_NORWAY_LICENCE = {
    "allowed": True, "commercial_use": True,
    "licence_id": "met-norway-cc-by-4.0",
    "attribution": "Weather data from MET Norway, CC BY 4.0",
    "terms": "accepted and contact configured in live runtime env",
}

def default_config():
    """Live config. Only lawful routes are live; the rest is explicit."""
    return {
        "mode": "live",
        "live_pick_effect": True,
        "sources": {
            "weather": {"mode": "live", "source": "met_norway",
                        "route": LICENCE_ROUTES["L1_weather"]},
            "own_elo": {"mode": "live",
                        "route": LICENCE_ROUTES["L2_elo"]},
            "xg_proxy": {"mode": "live",
                         "route": LICENCE_ROUTES["L3_xg"]},
            "thesportsdb_results": {"mode": "blocked_by_licence",
                                    "route": LICENCE_ROUTES["L4_results"]},
            "schedule": {"mode": "live",
                         "route": LICENCE_ROUTES["L6_schedule"]},
            "news_rss": {"mode": "blocked_by_licence",
                         "route": LICENCE_ROUTES["L7_news_referee"]},
            "referee": {"mode": "live",
                        "route": LICENCE_ROUTES["L7_news_referee"]},
        },
    }


def validate_config(cfg):
    if cfg.get("mode") != "live":
        raise ValueError("context pack mode must be live, no shadow")
    for name, src in (cfg.get("sources") or {}).items():
        if src.get("mode") not in ("live", "blocked_by_licence", "off"):
            raise ValueError("source %s mode not allowed: %s"
                             % (name, src.get("mode")))
    return True


def _licence_ok(record):
    return bool(record and record.get("allowed")
                and record.get("commercial_use"))


def fetch_guard(source_id, licence_record=None):
    """Gate every outside fetch. Rejected or unlicensed stays blocked."""
    if source_id in REJECTED_SOURCES or not _licence_ok(licence_record):
        return {"source_id": source_id, "status": "blocked_by_licence",
                "value": None}
    return {"source_id": source_id, "status": "present", "value": None,
            "attribution": licence_record.get("attribution", "")}


def weather_context(value, licence_record):
    """Held forecast substitute, or verified official API value only."""
    if not value:
        return {"status": "blocked_by_licence", "value": None,
                "provenance": None}
    if value.get("source") == "held_forecast":
        return {"status": "present", "value": value,
                "provenance": "held_forecast", "attribution": ""}
    guard = fetch_guard(value.get("source", ""), licence_record)
    if guard["status"] != "present":
        return {"status": "blocked_by_licence", "value": None,
                "provenance": value.get("source")}
    return {"status": "present", "value": value,
            "provenance": value.get("source"),
            "attribution": guard["attribution"]}


def own_elo(results, before, k=20.0, base=1500.0):
    """Our Elo from held results dated before kickoff. Labelled ours."""
    ratings = {}
    used = 0
    for r in sorted(results, key=lambda x: x["date"]):
        if r["date"] >= before:
            continue
        home, away = r["home"], r["away"]
        rh = ratings.setdefault(home, base)
        ra = ratings.setdefault(away, base)
        expected = 1.0 / (1.0 + 10 ** ((ra - rh) / 400.0))
        if r["home_goals"] > r["away_goals"]:
            score = 1.0
        elif r["home_goals"] == r["away_goals"]:
            score = 0.5
        else:
            score = 0.0
        ratings[home] = rh + k * (score - expected)
        ratings[away] = ra + k * ((1 - score) - (1 - expected))
        used += 1
    return {"label": "own_elo_held_results", "ratings": ratings,
            "matches": used, "snapshot_before": before,
            "status": "present" if used else "missing"}


def xg_proxy(shot_records, team):
    """Labelled proxy from held shots. Never called real xG."""
    rows = [r for r in shot_records if r.get("team") == team]
    if not rows:
        return {"status": "missing", "kind": "proxy", "value": None,
                "sample_size": 0,
                "note": "Not publicly available"}
    per_match = []
    for r in rows:
        shots = r.get("shots") or 0
        on_target = r.get("shots_on_target") or 0
        off_target = max(shots - on_target, 0)
        per_match.append(0.30 * on_target + 0.05 * off_target)
    return {"status": "present", "kind": "proxy",
            "value": round(sum(per_match) / len(per_match), 3),
            "sample_size": len(rows),
            "provenance": "held_shots_goals_proxy"}


def _haversine_km(a, b):
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2)
         * math.sin((lon2 - lon1) / 2) ** 2)
    return round(6371.0 * 2 * math.asin(math.sqrt(h)), 1)


def schedule_context(kickoff, prior_dates, venue, prior_venue,
                     altitude_m, prior_altitude_m):
    """Rest, congestion, travel and altitude from held data only."""
    ko = date.fromisoformat(kickoff)
    priors = sorted(date.fromisoformat(d) for d in prior_dates if d < kickoff)
    return {
        "status": "present" if priors else "missing",
        "rest_days": (ko - priors[-1]).days if priors else None,
        "congestion_14d": sum(1 for d in priors if (ko - d).days <= 14),
        "travel_km": (_haversine_km(prior_venue, venue)
                      if venue and prior_venue else None),
        "altitude_delta_m": (altitude_m - prior_altitude_m
                             if altitude_m is not None
                             and prior_altitude_m is not None else None),
        "provenance": "held_schedule_and_venue_records",
    }


def news_record(item, licence_record):
    """Official RSS only, per feed licence, headline fields only."""
    if not _licence_ok(licence_record):
        return {"status": "blocked_by_licence", "value": None}
    value = {k: item.get(k) for k in
             ("headline", "link", "publisher", "published_at")}
    if not all(value.values()):
        return {"status": "missing", "value": None}
    return {"status": "present", "value": value,
            "attribution": licence_record.get("attribution", "")}


def referee_rate(records, referee, competition, minimum=10):
    """Card rate from held records, shown only with enough sample."""
    rows = [r for r in records
            if r.get("referee") == referee
            and r.get("competition") == competition]
    if len(rows) < minimum:
        return {"status": "missing", "sample_size": len(rows),
                "cards_per_match": None}
    return {"status": "present", "sample_size": len(rows),
            "cards_per_match": sum(r["cards"] for r in rows) / len(rows),
            "provenance": "held_match_records"}


def results_cross_check(core_result, cross_result):
    """Results cross check. Licence allows internal use only, so the
    live packet carries blocked_by_licence and the core result stands."""
    if not cross_result:
        return {"status": "missing", "result": core_result,
                "needs_human": False}
    agree = (core_result.get("home_goals") == cross_result.get("home_goals")
             and core_result.get("away_goals")
             == cross_result.get("away_goals"))
    return {"status": "present" if agree else "disagreement",
            "result": core_result, "needs_human": not agree,
            "provenance": "thesportsdb_blocked_by_licence_for_live"}


def provenance_row(event_id, source_id, licence_id, fetched_at_wat,
                   valid_for, eligible, status, join_method,
                   sample_size, value, attribution, consumer,
                   prev_hash=""):
    """One append only row. Incomplete provenance is refused."""
    if status not in STATUSES:
        raise ValueError("bad status: %s" % status)
    required = {"event_id": event_id, "source_id": source_id,
                "licence_id": licence_id,
                "fetched_at_wat": fetched_at_wat,
                "valid_for": valid_for, "join_method": join_method,
                "consumer": consumer}
    missing = [k for k, v in required.items() if not v]
    if missing:
        raise ValueError("provenance incomplete: %s" % ",".join(missing))
    row = dict(required)
    row.update({"eligible": bool(eligible), "status": status,
                "sample_size": sample_size, "value": value,
                "attribution": attribution or "",
                "live_pick_effect": "decision_context",
                "prev_hash": prev_hash})
    payload = json.dumps(row, sort_keys=True, default=str)
    row["row_hash"] = hashlib.sha256(payload.encode()).hexdigest()
    return row


def coverage_manifest(rows):
    """Present over eligible per source, against the locked bar."""
    out = {}
    for row in rows:
        entry = out.setdefault(row["source_id"],
                               {"eligible": 0, "present": 0})
        if row.get("eligible"):
            entry["eligible"] += 1
            if row.get("status") == "present":
                entry["present"] += 1
    for source_id, entry in out.items():
        entry["coverage"] = (entry["present"] / entry["eligible"]
                             if entry["eligible"] else None)
        bar = COVERAGE_BARS.get(source_id)
        entry["bar"] = bar
        entry["passes_bar"] = bool(
            bar is not None and entry["coverage"] is not None
            and entry["coverage"] >= bar)
    return out


def build_live_context(weather=None, schedule=None, elo=None,
                       xg=None, referee=None, news=None):
    """One live packet. Every family present, missing, or blocked.

    xg carries its kind label: proxy, apwin_labelled, real, or
    missing. APWin and proxy values are never relabelled real.
    """
    def fam(v, blocked=False):
        if v is None:
            return {"status": "blocked_by_licence" if blocked else "missing",
                    "value": None}
        if isinstance(v, dict) and "status" in v:
            return v
        return {"status": "present", "value": v}
    packet = {
        "mode": "live",
        "weather": fam(weather),
        "schedule": fam(schedule),
        "own_elo": fam(elo),
        "xg": fam(xg),
        "referee": fam(referee),
        "news_rss": fam(news, blocked=True),
        "results_cross_check": {"status": "blocked_by_licence",
                                "value": None,
                                "reason": "internal use licence only"},
    }
    packet["present_families"] = [k for k, v in packet.items()
                                  if isinstance(v, dict)
                                  and v.get("status") == "present"]
    packet["missing_families"] = [k for k, v in packet.items()
                                  if isinstance(v, dict)
                                  and v.get("status") != "present"]
    return packet


def apply_live(picks, packet):
    """Consume live context in the decision, bounded and labelled.

    Rest edge and own Elo edge move confidence by at most 0.02 in
    total. This is a live decision input, not a proven accuracy claim.
    Context never pushes a pick toward Under or GG No: such picks
    are returned unchanged and counted.
    """
    sched = (packet.get("schedule") or {}).get("value") or {}
    elo = (packet.get("own_elo") or {}).get("value") or {}
    delta = 0.0
    reasons = []
    rest = sched.get("rest_edge_days")
    if isinstance(rest, (int, float)) and rest:
        d = max(-0.01, min(0.01, 0.002 * rest))
        delta += d
        reasons.append("rest edge %s days" % rest)
    elo_edge = elo.get("edge") if isinstance(elo, dict) else None
    if isinstance(elo_edge, (int, float)) and elo_edge:
        d = max(-0.01, min(0.01, elo_edge / 20000.0))
        delta += d
        reasons.append("own Elo edge %s" % elo_edge)
    delta = max(-0.02, min(0.02, delta))
    out, blocked, changed = [], 0, 0
    for pick in picks:
        p = copy.deepcopy(pick)
        label = str(p.get("market", "")).lower()
        if label.startswith("under") or "gg no" in label:
            blocked += 1
            out.append(p)
            continue
        if delta and isinstance(p.get("confidence"), (int, float)):
            p["confidence"] = round(
                min(0.99, max(0.01, p["confidence"] + delta)), 4)
            p["context_delta"] = round(delta, 4)
            p["context_reasons"] = list(reasons)
            changed += 1
        out.append(p)
    return {"picks": out, "live_pick_changes": changed,
            "blocked_under_pushes": blocked, "mode": "live",
            "delta": round(delta, 4), "reasons": reasons}
