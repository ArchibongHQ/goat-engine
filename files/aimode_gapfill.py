#!/usr/bin/env python3
"""Missing and thin data gap engine (Lane C, 24 Dec 2026).

Peter's rule, implemented here as plumbing around the imported Oracle
AI Mode tools (Oracle code itself is never edited):

- AI Mode fills only fields Sportradar, gismo or SportyBet does not
  supply but analysis needs. A field already present from those
  sources is never queued and never overwritten.
- No caps. The queue is complete for the day's fixtures, thin-data
  and placeholder fixtures included, ordered by kickoff buffer,
  market count, missing severity and slip relevance. Work is chunked
  into same-page multi-query batches and parallel agent shards.
  Chunking is scheduling, not a limit: every queued entry is planned.
- Accepted data is used as data. Downstream records carry source
  "backfill" for traceability, "backfill_xg" for expected goals and no confidence penalty is applied
  anywhere in this module or its consumers.
- Stats answers pass a truth gate before consumption. Shape alone
  never proves truth: rows are checked against gismo season fixtures
  and the gismo form sequence, one conflict quarantines the whole
  team block, and unverifiable rows are eligible only as labelled
  context when at least five rows are confirmed with zero conflicts.
  Gismo rows always win over gap-fill rows on the same date.
- Unknown and none_reported stay distinct. Unknown injuries carry
  count None, never zero. None reported is never confirmed zero.

Consumption is proven, not asserted: apply_gapfill writes accepted
values into the bucket locations analysis already reads (event xg
pair and oracle_xg for Arbiter coverage, oracle_stats blocks,
event referee and injuries), stamp_verdict copies referee, injuries
and the expected-goals split onto the verdict, and
consumption_trace reports per field where the value landed.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import unicodedata
from datetime import datetime, timezone

from xg_provenance import BACKFILL_LABEL, BACKFILL_XG_LABEL

__all__ = [
    "FIELD_SPECS", "detect_gaps", "build_queue", "plan_batches",
    "GapfillCache", "judge_stats_block", "merge_stats_rows",
    "extract_gismo_matches",
    "apply_gapfill", "stamp_verdict", "consumption_trace",
    "report_line", "main",
]

SOURCE = BACKFILL_LABEL

# field -> (scope, severity, slip relevance, query kind)
# scope "side" queues once per team (deduped across fixtures),
# scope "fixture" queues once per fixture.
FIELD_SPECS = {
    "xg": ("side", 10, 10, "xg"),
    "referee": ("fixture", 6, 4, "referee_injuries"),
    "referee_card_avg": ("fixture", 5, 5, "referee_injuries"),
    "injuries": ("side", 9, 8, "referee_injuries"),
    "recent_results": ("side", 10, 9, "stats"),
    "corners_for_against": ("side", 7, 8, "team_stats"),
    # Lane 215: shots, shots on target and big chances had no gap
    # record, no query and no consumption path at all, so the board
    # could neither fill them nor name them unavailable per side.
    "shots_for_against": ("side", 7, 8, "team_stats"),
    "shots_on_target_for_against": ("side", 8, 9, "team_stats"),
    "big_chances_for_against": ("side", 8, 8, "team_stats"),
    "halves": ("side", 6, 7, "team_stats"),
    "clean_sheets": ("side", 5, 6, "team_stats"),
    "btts_rate": ("side", 5, 7, "team_stats"),
    "home_away_splits": ("side", 6, 6, "team_stats"),
    "rest_congestion": ("fixture", 4, 4, "fixture_context"),
    "lineups_availability": ("fixture", 7, 7, "fixture_context"),
}

_MARKET_BOOST = {
    "corners_for_against": ("corner",),
    "shots_for_against": ("shot",),
    "shots_on_target_for_against": ("shot on target", "shots on target"),
    "big_chances_for_against": ("big chance",),
    "halves": ("half", "halves"),
    "clean_sheets": ("clean sheet", "win to nil"),
    "btts_rate": ("both teams to score", "gg", "btts"),
    "xg": ("over", "total goals", "team goals"),
    "referee_card_avg": ("card", "booking"),
}


def _d(v):
    return v if isinstance(v, dict) else {}


def _num(v):
    """Float value of v, or None when v is not a usable number.

    A huge integer raises OverflowError inside float(), so it
    refuses here like any other unusable value instead of
    crashing the caller. Booleans still convert, so a caller
    that must refuse a flag as a measurement checks for bool
    before calling, as the expected-goals writer does.
    """
    try:
        return float(v)
    except (TypeError, ValueError, OverflowError):
        return None


def _meaningful(v):
    if v is None or v is False:
        return False
    if isinstance(v, (list, tuple, dict, str)):
        return len(v) > 0
    return True


def _get(obj, *keys):
    cur = obj
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _fold(name):
    s = unicodedata.normalize("NFKD", str(name or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]", " ", s.lower()).split()


def _team_key(name):
    drop = {"fc", "sc", "cf", "sk", "fk", "ac", "the", "club"}
    return " ".join(t for t in _fold(name) if t not in drop)


def _same_team(a, b):
    ka, kb = set(_team_key(a).split()), set(_team_key(b).split())
    if not ka or not kb:
        return False
    return ka <= kb or kb <= ka or len(ka & kb) >= max(1, min(len(ka), len(kb)) - 1)


# ---------------------------------------------------------------- presence
def _xg_present(event, enrich, side):
    row = _d(_get(event, "xg", side))
    if _num(row.get("xgf")) is not None and _num(row.get("xga")) is not None:
        return "present"
    fot = _d(_get(event, "external", "fotmob", "xg_" + side))
    if _num(fot.get("xgf")) is not None:
        return "present"
    fd = _d(_get(event, "football_data", "xg"))
    if _num(fd.get(side + "_season_xg_for")) is not None:
        return "present"
    if _num(_get(enrich, "xg", side)) is not None:
        return "present"
    if _get(event, "statscoverage", "xg_present"):
        return "partial"
    return "missing"


_UNKNOWN_REFEREE_NAMES = {
    "", "unknown", "none", "n a", "na", "tbc", "tbd",
    "not announced", "not publicly announced",
    "referee unknown", "referee not announced",
    "referee not publicly announced"}


def _known_referee_name(value):
    """A stated referee name, or None for an unknown placeholder."""
    if isinstance(value, dict):
        for key in ("name", "referee", "referee_livescore",
                    "referee_gismo", "value"):
            name = _known_referee_name(value.get(key))
            if name:
                return name
        return None
    if not isinstance(value, str):
        return None
    name = " ".join(value.strip().split())
    folded = " ".join(_fold(name))
    return name if folded not in _UNKNOWN_REFEREE_NAMES else None


def _referee_name(event, enrich):
    # Lane 6022: unknown and not publicly announced are missing
    # names, never present names. An average-only record queues
    # for the name in this producer and the shared producer.
    for cand in (_get(event, "referee", "name"),
                 _get(event, "referee"),
                 _get(enrich, "enrichment", "referee", "referee"),
                 _get(enrich, "enrichment", "referee"),
                 _get(enrich, "referee", "name"),
                 _get(enrich, "referee"),
                 _get(event, "stats", "match_info", "data", "referee", "name"),
                 _get(event, "stats", "match_info", "data", "referee"),
                 _get(enrich, "livescore", "referee", "name"),
                 _get(enrich, "livescore", "referee")):
        name = _known_referee_name(cand)
        if name:
            return name
    return None


def _referee_avg(event, enrich):
    # Lane 6012: a zero average is a placeholder, never a measured
    # card average. Unknown stays unknown and the field queues.
    for cand in (_get(event, "referee", "cards_per_match"),
                 _get(event, "referee", "cards_avg"),
                 _get(enrich, "livescore_prep", "referee_avg", "cards_per_match"),
                 _get(enrich, "livescore_prep", "referee_avg", "avg_cards"),
                 _get(enrich, "enrichment", "referee", "cards_per_match")):
        value = _num(cand)
        if value is not None and value > 0 and not isinstance(
                cand, bool):
            return value
    return None


def _injuries_state(event, enrich, side):
    for src in (_get(event, "injuries", side), _get(enrich, "injuries", side)):
        if isinstance(src, dict) and src.get("status") in (
                "listed", "found", "none_reported", "unknown"):
            return "present" if src["status"] != "unknown" else "partial"
        if isinstance(src, list) and src:
            return "present"
    if _meaningful(_get(event, "stats", "stats_season_injuries")):
        return "partial"  # season list, no match status per side
    return "missing"


def _recent_state(event, enrich, side):
    rows = _get(event, "oracle_stats", "recentMatchDetails", side)
    if isinstance(rows, list) and len(rows) >= 5:
        return "present"
    for key in ("recent_results", "form_results", "last10"):
        rows = _get(enrich, key, side)
        if isinstance(rows, list) and len(rows) >= 5:
            return "present"
    if _meaningful(_get(event, "stats", "form")) or (
            isinstance(rows, list) and rows):
        return "partial"  # form letters or short rows, no full scores
    return "missing"


def _sample_state(block):
    """A rate from one match is thin data, not a supplied field."""
    n = _num(_d(block).get("matches"))
    if n is None:
        return "present"
    return "present" if n >= 5 else "partial"


def _block_state(event, enrich, side, oracle_key, enrich_keys,
                 need_keys=()):
    block = _get(event, "oracle_stats", oracle_key, side)
    if isinstance(block, dict) and block:
        if need_keys and not all(_meaningful(block.get(k))
                                 for k in need_keys):
            return "partial"
        return _sample_state(block)
    if _num(block) is not None:
        # A bare average (corners for, no against) is partial.
        return "partial" if need_keys else "present"
    for key in enrich_keys:
        v = _get(enrich, key, side)
        if isinstance(v, dict) and v:
            if need_keys and not all(_meaningful(v.get(k))
                                     for k in need_keys):
                return "partial"
            return "present"
        if _num(v) is not None and not need_keys:
            return "present"
    return "missing"


def field_state(field, event, enrich, side=None):
    """present / partial / missing for one field on one fixture."""
    event, enrich = _d(event), _d(enrich)
    if field == "xg":
        return _xg_present(event, enrich, side)
    if field == "referee":
        return "present" if _referee_name(event, enrich) else "missing"
    if field == "referee_card_avg":
        if _referee_avg(event, enrich) is not None:
            return "present"
        return "partial" if _referee_name(event, enrich) else "missing"
    if field == "injuries":
        return _injuries_state(event, enrich, side)
    if field == "recent_results":
        return _recent_state(event, enrich, side)
    if field == "corners_for_against":
        ngr = _d(_get(enrich, "non_goal_rates", side))
        rows = [r for r in (ngr.get("per_match") or [])
                if isinstance(r, dict)
                and _num(r.get("corners_for")) is not None
                and _num(r.get("corners_against")) is not None]
        if len(rows) >= 5:
            return "present"
        st = _block_state(event, enrich, side, "recentCorners",
                          ("corners", "corners_for_against"),
                          need_keys=("for", "against"))
        return "partial" if rows and st == "missing" else st
    if field in ("shots_for_against", "shots_on_target_for_against",
                 "big_chances_for_against"):
        stem = field[:-len("_for_against")]
        ngr = _d(_get(enrich, "non_goal_rates", side))
        rows = [r for r in (ngr.get("per_match") or [])
                if isinstance(r, dict)
                and _num(r.get(stem + "_for")) is not None
                and _num(r.get(stem + "_against")) is not None]
        if len(rows) >= 5:
            return "present"
        block = _d(ngr.get(stem + "_lastxextended"))
        if (_num(block.get("for_avg")) is not None
                and _num(block.get("against_avg")) is not None):
            # Both sample counts must clear the floor. A side with
            # nine for matches and one against match is partial,
            # and gap detection must still query it (lane 224).
            return ("present" if (_num(block.get("for_n")) or 0) >= 5
                    and (_num(block.get("against_n")) or 0) >= 5
                    else "partial")
        st = _block_state(event, enrich, side,
                          "recent" + stem.replace("_", " ").title().replace(" ", ""),
                          (stem, field), need_keys=("for", "against"))
        return "partial" if rows and st == "missing" else st
    if field == "halves":
        gth = _d(_get(enrich, "goal_timing_halves", side))
        if _num(gth.get("avg_1h_goals_for")) is not None:
            return ("present" if (_num(gth.get("matches")) or 0) >= 5
                    else "partial")
        return _block_state(event, enrich, side, "seasonHalves",
                            ("halves", "season_halves"))
    if field == "clean_sheets":
        return _block_state(event, enrich, side, "scoringConceding",
                            ("clean_sheets",))
    if field == "btts_rate":
        st = _block_state(event, enrich, side, "overunder", ("btts",))
        if st == "missing":
            st = _block_state(event, enrich, side, "scoringConceding",
                              ("btts_rate",))
        return st
    if field == "home_away_splits":
        block = _d(_get(event, "oracle_stats", "scoringConceding", side))
        if any(k in block for k in ("home", "away", "venue", "splits")):
            return "present"
        if _meaningful(_get(enrich, "home_away_splits", side)):
            return "present"
        return "partial" if block else "missing"
    if field == "rest_congestion":
        if _meaningful(_get(event, "oracle_stats", "congestion")):
            return "present"
        if _num(_get(enrich, "rest_days", "home")) is not None:
            return "present"
        return "missing"
    if field == "lineups_availability":
        for cand in (event.get("lineups"), enrich.get("lineups"),
                     enrich.get("availability"),
                     _get(enrich, "squads", "published")):
            if _meaningful(cand):
                return "present"
        return "missing"
    return "missing"


# ------------------------------------------------------------------- queue
def _kickoff(event):
    raw = str(event.get("kickoff_wat") or event.get("kickoff") or "")
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _market_names(event):
    names = []
    for m in (_get(event, "odds", "markets") or []):
        if isinstance(m, dict):
            names.append(str(m.get("name") or m.get("desc") or "").lower())
    names += [str(x).lower() for x in (event.get("snapshot_fresh_markets")
                                       or [])]
    return names


def _query(field, event, side):
    home, away = event.get("home"), event.get("away")
    # Team figures are league scope even on a cup fixture:
    # a stated side league wins over the fixture competition.
    league = (event.get(str(side) + "_league")
              or event.get("data_league")
              or event.get("league_scope")
              or event.get("team_league")
              or event.get("league") or "")
    team = home if side == "home" else away
    date = str(event.get("kickoff_wat") or "")[:10]
    if field == "xg":
        import aimode_xg as _xg_lane
        return _xg_lane.QUERY_TEMPLATE.format(
            team=team, league=league or "their league")
    if field in ("referee", "referee_card_avg", "injuries"):
        return ("%s vs %s (%s) on %s: list each team's confirmed injured, "
                "suspended or doubtful players with status, and name the "
                "match referee with that referee's average yellow cards "
                "per match this season"
                % (home, away, league, date))
    if field == "recent_results":
        return ("%s (%s) football: list %s last 10 completed matches "
                "before %s, newest first. Reply JSON {\"team\": \"%s\", "
                "\"matches\": [{\"date\": \"YYYY-MM-DD\", \"opponent\": name, "
                "\"venue\": \"H\" or \"A\", \"goals_for\": n, "
                "\"goals_against\": n, \"ht_for\": n or null, "
                "\"ht_against\": n or null, \"source\": url}]}"
                % (team, league, team, date, team))
    if field in ("corners_for_against", "shots_for_against",
                 "shots_on_target_for_against",
                 "big_chances_for_against"):
        label = {"corners_for_against": "corners won",
                 "shots_for_against": "shots taken",
                 "shots_on_target_for_against":
                     "shots on target taken",
                 "big_chances_for_against": "big chances created"}[field]
        conceded = {"corners_for_against": "corners conceded",
                    "shots_for_against": "shots conceded",
                    "shots_on_target_for_against":
                        "shots on target conceded",
                    "big_chances_for_against":
                        "big chances conceded"}[field]
        # Atomic exact query: every proof field the validator needs
        # is demanded in the query itself. A prose answer with no
        # team, competition, season, sample, source page or as-of
        # quarantines for requery and never consumes.
        league = league or "their league"
        # Lane 262 Low 4: preferred domains have one source of
        # truth in the validator, so query wording cannot drift
        # from the fence it names.
        import aimode_validation as _val
        preferred = ", ".join(_val.PREFERRED_SOURCE_DOMAINS)
        return ("%s (%s) football: give %s %s per match and %s per "
                "match this season in %s. Reply with only a JSON "
                "object: {\"team\": \"%s\", \"competition\": "
                "competition name, \"season\": season label, "
                "\"matches_sample\": matches the rates cover, "
                "\"for_per_match\": number or null, "
                "\"against_per_match\": number or null, "
                "\"basis\": \"measured\" or \"unavailable\", "
                "\"as_of\": date the source data is current to, "
                "YYYY-MM-DD, \"source_urls\": [urls the figures "
                "come from]}. Use measured figures only, never "
                "estimate. Cite team pages on preferred source "
                "domains %s in "
                "source_urls, and no other addresses. If no such "
                "data exists for this team, set basis to "
                "\"unavailable\" and the rates to null."
                % (team, league, team, label, conceded, league, team,
                   preferred))
    if field == "halves":
        return ("%s (%s) football: give %s first half and second half "
                "goals scored and conceded per match this season, "
                "matches played and source as JSON." % (team, league, team))
    if field in ("clean_sheets", "btts_rate", "home_away_splits"):
        return ("%s (%s) football: give %s clean sheets, both teams to "
                "score rate, and home and away goals scored and conceded "
                "per match this season, matches played and source as JSON."
                % (team, league, team))
    return ("%s vs %s (%s) on %s: give days rest since each team's last "
            "match, matches in the last 14 days, confirmed lineups or "
            "squad availability news, with sources."
            % (home, away, league, date))


def detect_gaps(events, enrichment_by_id=None, verdicts_by_id=None,
                now=None):
    """Every missing or partial needed field, thin fixtures included."""
    enrichment_by_id = enrichment_by_id or {}
    verdicts_by_id = verdicts_by_id or {}
    now = now or datetime.now(timezone.utc)
    gaps = []
    for event in events or []:
        if not isinstance(event, dict):
            continue
        eid = event.get("eventId")
        enrich = _d(enrichment_by_id.get(eid)) or _d(event.get("enrichment"))
        if not isinstance(event.get("oracle_stats"), dict):
            try:
                import oracle_bucket_stats as _obs
                blocks, _missing, _src = _obs.derive_oracle_stats(event)
                if blocks:
                    event = dict(event, oracle_stats=blocks)
            except Exception:
                pass  # detector still reads raw shapes below
        verdict = _d(verdicts_by_id.get(eid))
        thin = bool(verdict.get("thin_data") or verdict.get("story_thin_data")
                    or event.get("thin_data"))
        stats_docs = [k for k, v in _d(event.get("stats")).items()
                      if _meaningful(v)]
        placeholder = bool(event.get("placeholder")
                           or len(stats_docs) <= 2)
        kickoff = _kickoff(event)
        mins = ((kickoff - now).total_seconds() / 60.0
                if kickoff else None)
        markets = event.get("marketCount_listing") or _get(
            event, "odds", "market_count") or 0
        names = _market_names(event)
        for field, (scope, severity, relevance, kind) in FIELD_SPECS.items():
            sides = ("home", "away") if scope == "side" else (None,)
            for side in sides:
                state = field_state(field, event, enrich, side)
                if state == "present":
                    continue
                boost = 0
                for token in _MARKET_BOOST.get(field, ()):
                    if any(token in n for n in names):
                        boost = 6
                        break
                if mins is None:
                    urgency = 0
                elif mins < 0:
                    urgency = -200  # retained, never dropped, runs last
                elif mins <= 360:
                    urgency = 20
                elif mins <= 720:
                    urgency = 12
                elif mins <= 1440:
                    urgency = 6
                else:
                    urgency = 2
                priority = (severity * 10 + relevance * 5 + boost
                            + min(float(markets or 0), 250) / 25.0
                            + urgency + (15 if thin else 0)
                            + (10 if placeholder else 0)
                            + (4 if state == "partial" else 8))
                team = (event.get("home") if side == "home"
                        else event.get("away") if side == "away" else None)
                data_league = (event.get(str(side) + "_league")
                               or event.get("data_league")
                               or event.get("league_scope")
                               or event.get("team_league"))
                gaps.append({
                    "field": field, "scope": scope, "side": side,
                    "team": team, "eventId": eid,
                    "home": event.get("home"), "away": event.get("away"),
                    "league": event.get("league"),
                    "data_league": data_league,
                    "competition": data_league or event.get("league"),
                    "season": event.get("season"),
                    "kickoff_wat": event.get("kickoff_wat"),
                    "state": state, "thin_data": thin,
                    "placeholder": placeholder,
                    "market_count": markets,
                    "minutes_to_kickoff": (round(mins, 1)
                                           if mins is not None else None),
                    "priority": round(priority, 2),
                    "query_kind": kind,
                    "query": _query(field, event, side),
                    "reason": ("%s %s from Sportradar/gismo/SportyBet "
                               "for %s" % (field, state,
                                           team or "fixture")),
                })
    gaps.sort(key=lambda g: (-g["priority"],
                             g["minutes_to_kickoff"] is None,
                             g["minutes_to_kickoff"] or 0))
    return gaps


def build_queue(gaps):
    """Dedupe team fields across fixtures; complete, no cap."""
    queue, seen = [], {}
    for gap in gaps or []:
        if gap["query_kind"] == "referee_injuries":
            # One shared query per fixture covers referee, card
            # average and both injury sides, the Oracle shape.
            key = "referee_injuries|%s" % gap["eventId"]
        elif gap["scope"] == "side":
            # Lane 315 Medium 4: rates are competition and season
            # figures. One deduped query must never serve a league
            # fixture and a cup fixture for the same team, because
            # the validator rightly quarantines the second scope
            # and the cup question was never asked.
            key = "%s|%s|%s|%s" % (
                gap["field"], _team_key(gap["team"]),
                " ".join(_fold(gap.get("competition")
                               or gap.get("league"))),
                " ".join(_fold(gap.get("season"))))
        else:
            key = "%s|%s" % (gap["field"], gap["eventId"])
        if key in seen:
            entry = seen[key]
            if gap["eventId"] not in entry["event_ids"]:
                entry["event_ids"].append(gap["eventId"])
            if gap["field"] not in entry["fields"]:
                entry["fields"].append(gap["field"])
            if gap.get("side") and gap["side"] not in entry["sides"]:
                entry["sides"].append(gap["side"])
            if gap.get("side") and gap.get("scope") == "side":
                # Lane 262 High 1: one deduped team query can serve
                # fixtures where the team is home in one and away
                # in another, so the side travels per event.
                entry.setdefault("event_sides", {})[
                    str(gap["eventId"])] = gap["side"]
            entry["priority"] = max(entry["priority"], gap["priority"])
            continue
        entry = dict(gap)
        entry["dedupe_key"] = key
        entry["event_ids"] = [gap["eventId"]]
        entry["fields"] = [gap["field"]]
        entry["sides"] = [gap["side"]] if gap.get("side") else []
        entry["event_sides"] = (
            {str(gap["eventId"]): gap["side"]}
            if gap.get("side") and gap.get("scope") == "side"
            else {})
        entry["status"] = "pending"
        seen[key] = entry
        queue.append(entry)
    queue.sort(key=lambda g: -g["priority"])
    for i, entry in enumerate(queue):
        entry["rank"] = i + 1
    return queue


def plan_batches(queue, batch_size=6, shards=4):
    """Same-page multi-query batches across parallel agent shards.

    batch_size and shards shape scheduling only. Every queue entry is
    planned exactly once, however large the queue is.
    """
    batch_size = max(1, int(batch_size))
    shards = max(1, int(shards))
    by_kind = {}
    for entry in queue or []:
        by_kind.setdefault(entry["query_kind"], []).append(entry)
    batches = []
    for kind in sorted(by_kind,
                       key=lambda k: -by_kind[k][0]["priority"]):
        rows = by_kind[kind]
        for i in range(0, len(rows), batch_size):
            chunk = rows[i:i + batch_size]
            batches.append({
                "batch": len(batches) + 1,
                "query_kind": kind,
                "shard": len(batches) % shards,
                "same_page": True,
                "queries": [{"dedupe_key": e["dedupe_key"],
                             "rank": e["rank"], "query": e["query"]}
                            for e in chunk],
            })
    planned = sum(len(b["queries"]) for b in batches)
    assert planned == len(queue or []), "batch plan dropped queue entries"
    return batches


class GapfillCache:
    """Resumable per-day cache. Accepted answers are never re-asked."""

    def __init__(self, path):
        self.path = path
        self.entries = {}
        if path and os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    self.entries = _d(json.load(fh).get("entries"))
            except (OSError, ValueError):
                self.entries = {}

    def save(self):
        if not self.path:
            return
        tmp = self.path + ".tmp"
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"entries": self.entries}, fh, ensure_ascii=False)
        os.replace(tmp, self.path)

    def record(self, dedupe_key, status, payload=None):
        prev = _d(self.entries.get(dedupe_key))
        self.entries[dedupe_key] = {
            "status": status, "payload": payload,
            "attempts": int(prev.get("attempts") or 0) + 1,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        self.save()

    def remaining(self, queue):
        """Entries still to ask. Accepted and answered entries resume
        from cache; unknown and quarantined entries stay recorded and
        are not re-asked in the same run."""
        out = []
        for entry in queue or []:
            cached = _d(self.entries.get(entry["dedupe_key"]))
            if cached.get("status") in ("accepted", "answered",
                                        "unknown", "quarantined",
                                        "none_reported"):
                continue
            out.append(entry)
        return out


# -------------------------------------------------------------- truth gate
def _row_result(row):
    gf, ga = _num(row.get("goals_for", row.get("gf"))), _num(
        row.get("goals_against", row.get("ga")))
    if gf is None or ga is None:
        return None
    return "W" if gf > ga else "L" if gf < ga else "D"


def _gismo_index(gismo_matches, team):
    """date -> {opponent, venue, gf, ga} for matches involving team."""
    index = {}
    for m in gismo_matches or []:
        if not isinstance(m, dict):
            continue
        date = str(m.get("date") or "")[:10]
        if not date:
            continue
        if _same_team(m.get("home"), team):
            index[date] = {"opponent": m.get("away"), "venue": "H",
                           "gf": _num(m.get("home_goals", m.get("gf"))),
                           "ga": _num(m.get("away_goals", m.get("ga")))}
        elif _same_team(m.get("away"), team):
            index[date] = {"opponent": m.get("home"), "venue": "A",
                           "gf": _num(m.get("away_goals", m.get("ga"))),
                           "ga": _num(m.get("home_goals", m.get("gf")))}
        elif _same_team(m.get("team"), team):
            index[date] = {"opponent": m.get("opponent"),
                           "venue": m.get("venue"),
                           "gf": _num(m.get("goals_for", m.get("gf"))),
                           "ga": _num(m.get("goals_against", m.get("ga")))}
    return index


def judge_stats_block(rows, team, gismo_matches=None, form_sequence=None):
    """Truth gate for one team stats block.

    Returns verdict accepted, quarantined or insufficient, per-row
    confirmed, conflict or unverifiable, and the rows cleared for
    consumption. One conflict quarantines the whole block. At least
    five confirmed rows with zero conflicts are required before
    unverifiable rows may be used, and then only as labelled context.
    """
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    index = _gismo_index(gismo_matches, team)
    form = [c for c in str(form_sequence or "").upper() if c in "WDL"]
    judged = []
    for i, row in enumerate(rows):
        date = str(row.get("date") or "")[:10]
        gf = _num(row.get("goals_for", row.get("gf")))
        ga = _num(row.get("goals_against", row.get("ga")))
        verdict, evidence = "unverifiable", "no gismo record for this row"
        hit = index.get(date)
        if hit:
            if (_same_team(hit["opponent"], row.get("opponent"))
                    and hit["gf"] == gf and hit["ga"] == ga
                    and (not row.get("venue")
                         or str(row["venue"]).upper()[:1] == hit["venue"])):
                verdict, evidence = "confirmed", "gismo exact match"
            else:
                verdict = "conflict"
                evidence = ("gismo %s: %s %s-%s" % (date, hit["opponent"],
                                                    hit["gf"], hit["ga"]))
        elif i < len(form) and _row_result(row) not in (None, form[i]):
            verdict = "conflict"
            evidence = ("form sequence position %d is %s, row is %s"
                        % (i + 1, form[i], _row_result(row)))
        judged.append(dict(row, truth=verdict, evidence=evidence))
    counts = {k: sum(1 for r in judged if r["truth"] == k)
              for k in ("confirmed", "conflict", "unverifiable")}
    if counts["conflict"]:
        verdict, usable = "quarantined", []
    elif counts["confirmed"] >= 5:
        verdict = "accepted"
        usable = [dict(r, context_only=(r["truth"] == "unverifiable"))
                  for r in judged]
    else:
        verdict, usable = "insufficient", []
    return {"team": team, "verdict": verdict, "counts": counts,
            "rows": judged, "usable_rows": usable,
            "rule": ("one conflict quarantines the block; five confirmed "
                     "with zero conflicts required before unverifiable "
                     "rows count even as labelled context")}


def extract_gismo_matches(events):
    """Played gismo season-fixture matches in truth-gate shape.

    Reads stats_season_fixtures documents already acquired on the
    events, deduplicates by match id, and returns date, home, away
    and full-time goals. Unplayed matches carry no result and are
    skipped. This is the evidence judge_stats_block checks against.
    """
    out, seen = [], set()
    for event in events or []:
        for m in _get(_d(event), "stats", "gismo_matches_index") or []:
            if isinstance(m, dict) and m.get("date") and m.get("home"):
                key = (m["date"], m["home"], m.get("away"))
                if key not in seen:
                    seen.add(key); out.append(dict(m))
        docs = _get(_d(event), "stats", "stats_season_fixtures") or []
        if isinstance(docs, dict):
            docs = [docs]
        for doc in docs:
            matches = _get(_d(doc), "data", "matches") or []
            for m in matches:
                if not isinstance(m, dict):
                    continue
                mid = m.get("_id")
                if mid in seen:
                    continue
                result = _d(m.get("result"))
                home = _get(m, "teams", "home", "name")
                away = _get(m, "teams", "away", "name")
                raw_date = str(_get(m, "time", "date") or "")
                try:
                    day, month, year = raw_date.split("/")
                    date = "20%s-%s-%s" % (year, month, day)
                except ValueError:
                    continue
                if not home or not away or result.get("home") is None:
                    continue
                seen.add(mid)
                out.append({"date": date, "home": home, "away": away,
                            "home_goals": _num(result.get("home")),
                            "away_goals": _num(result.get("away"))})
    return out


def merge_stats_rows(gismo_rows, usable_rows):
    """Gismo wins. Gap-fill rows fill only dates gismo does not hold."""
    merged = {}
    for row in usable_rows or []:
        merged[str(row.get("date") or "")[:10]] = dict(row, source=SOURCE)
    for row in gismo_rows or []:
        merged[str(row.get("date") or "")[:10]] = dict(row, source="gismo")
    return [merged[d] for d in sorted(merged, reverse=True) if d]


# ------------------------------------------------------------- consumption
def _ensure_oracle_stats(event):
    if not isinstance(event.get("oracle_stats"), dict):
        event["oracle_stats"] = {}
    return event["oracle_stats"]



def _rate_block_usable(block, field):
    """Present reader block: both rates in bounds, both counts
    at or above the present floor of five. Anything else is
    partial and an accepted proof block may replace it."""
    if not isinstance(block, dict):
        return False
    import aimode_validation as _val
    low, high = _val.RATE_FIELD_BOUNDS[field]
    fa, aa = _num(block.get("for_avg")), _num(block.get("against_avg"))
    return (fa is not None and aa is not None
            and low <= fa <= high and low <= aa <= high
            and (_num(block.get("for_n")) or 0) >= 5
            and (_num(block.get("against_n")) or 0) >= 5)


def _recent_block_usable(block, field):
    if not isinstance(block, dict):
        return False
    import aimode_validation as _val
    low, high = _val.RATE_FIELD_BOUNDS[field]
    fa, aa = _num(block.get("for")), _num(block.get("against"))
    return (fa is not None and aa is not None
            and low <= fa <= high and low <= aa <= high
            and (_num(block.get("matches")) or 0) >= 5)


def _lambda_per_match_source(ngr, stem):
    """True when the non-goal lambda picks per-match rows for this
    side, mirroring goat_scoring._ng_side_rates exactly: usable
    rows only, corners excluded-family rows never count, numeric
    for and against values, sample is the smaller of the for and
    against counts when against values are present, at least
    three, and a corners for or against average above 15
    quarantines that source and falls through. Writing a
    last-extended block beside a picked per-match source moves
    nothing, so it earns no consumed credit. Lane 354 Medium 1:
    five for values beside one against value is sample one in
    the lambda, never a governing structured source here."""
    rows = [r for r in (_d(ngr).get("per_match") or [])
            if isinstance(r, dict) and r.get("usable")
            and not (stem == "corners"
                     and "corners" in (r.get("excluded_families")
                                       or []))]
    def _avg(suffix):
        vals = [float(r[stem + suffix]) for r in rows
                if isinstance(r.get(stem + suffix), (int, float))]
        return (sum(vals) / len(vals), len(vals)) if vals else (None, 0)
    f, nf = _avg("_for")
    a, na = _avg("_against")
    n = min(nf, na) if a is not None else nf
    if stem == "corners" and f is not None and (
            f > 15.0 or (a is not None and a > 15.0)):
        return False
    return f is not None and n >= 3


def _write_reader_shapes(event, stats, field, side, value, reader_out=None):
    """Mirror accepted values into shapes story/Arbiter already read.

    Lane 315 High 1 and Low 8: consumed only when the accepted
    value is the source the named reader actually picks. A present
    usable structured source in either reader shape, per-match
    rows the lambda picks, the last-extended block, or the recent
    mirror, governs both readers and earns backfill no credit. An
    earlier own block with different rates updates to the accepted
    value. Shots and big chances have no lambda caller, so a
    landed block is joined, never consumed.
    """
    written = []
    enrich = event.setdefault("enrichment", {})
    if not isinstance(enrich, dict):
        enrich = event["enrichment"] = {}
    v = value if isinstance(value, dict) else {}

    def _out(shape, consumed, joined=None, governing_reader=None,
             reader_conflict=None):
        if reader_out is not None:
            reader_out["reader_shape"] = shape
            reader_out["consumed"] = bool(consumed)
            reader_out["joined"] = bool(consumed if joined is None
                                        else joined)
            if governing_reader:
                reader_out["governing_reader"] = governing_reader
            if reader_conflict:
                reader_out["structured_rate_conflict"] = \
                    reader_conflict

    if field in RATE_FIELDS and side:
        stem = field[:-len("_for_against")]
        n = int(_num(v.get("matches_sample") or v.get("matches")
                     or v.get("n")) or 0)
        block = {"for_avg": _num(v.get("for_per_match",
                                       v.get("for", v.get("for_avg")))),
                 "against_avg": _num(v.get("against_per_match",
                                           v.get("against",
                                                 v.get("against_avg")))),
                 "for_n": n, "against_n": n, "source": SOURCE}
        if block["for_avg"] is None or block["against_avg"] is None:
            _out("not_written", False, joined=False)
            return written
        ngr = enrich.setdefault("non_goal_rates", {}).setdefault(side, {})
        key = stem + "_lastxextended"
        existing = ngr.get(key)
        stats_key = ("recentCorners" if stem == "corners" else
                     "recent" + stem.replace("_", " ").title()
                     .replace(" ", ""))
        recent = stats.setdefault(stats_key, {})
        recent_side = recent.get(side)
        lambda_field = stem in ("corners", "shots_on_target")
        # The lambda picks usable per-match rows before any
        # last-extended block. Unusable or excluded rows are
        # discarded by the lambda and block nothing.
        if lambda_field and _lambda_per_match_source(ngr, stem):
            _out("already_present_structured", False, joined=False)
            return written
        # Recent mirror structured supply governs story and
        # Arbiter readers. Writing a different accepted value
        # into the lambda block would split the readers, so the
        # structured figure wins both and earns no credit, unless
        # it already equals the accepted value.
        if _recent_block_usable(recent_side, field) and \
                recent_side.get("source") != SOURCE and not (
                    _num(recent_side.get("for")) == block["for_avg"]
                    and _num(recent_side.get("against"))
                    == block["against_avg"]):
            _out("already_present_structured", False, joined=False)
            return written
        if _rate_block_usable(existing, field):
            own = existing.get("source") == SOURCE
            same = (_num(existing.get("for_avg")) == block["for_avg"]
                    and _num(existing.get("against_avg"))
                    == block["against_avg"])
            if not own and not same:
                _out("already_present_structured", False,
                     joined=False)
                return written
            if own and not same:
                # Earlier own block superseded by the newly
                # accepted value, so the reader actually moves.
                ngr[key] = block
                written.append(
                    "enrichment.non_goal_rates.%s.%s" % (side, key))
                if not _recent_block_usable(recent_side, field) or \
                        recent_side.get("source") == SOURCE:
                    recent[side] = {
                        "for": block["for_avg"],
                        "against": block["against_avg"],
                        "matches": n, "source": SOURCE}
                    written.append(
                        "oracle_stats.%s.%s" % (stats_key, side))
                _out("updated_own_gapfill", lambda_field,
                     joined=True)
                return written
            _out("already_usable_gapfill" if own
                 else "already_present_structured",
                 bool(own and lambda_field), joined=bool(own))
            return written
        replaced = existing is not None
        ngr[key] = block
        written.append("enrichment.non_goal_rates.%s.%s" % (side, key))
        if not _recent_block_usable(recent_side, field) or \
                recent_side.get("source") == SOURCE:
            recent[side] = {"for": block["for_avg"],
                            "against": block["against_avg"],
                            "matches": n, "source": SOURCE}
            written.append("oracle_stats.%s.%s" % (stats_key, side))
        if lambda_field:
            _out("replaced_partial" if replaced else "written", True)
        else:
            _out("joined_not_consumed_no_lambda_caller", False,
                 joined=True)
        return written
    if field == "halves" and side:
        block = dict(v, source=SOURCE)
        block.setdefault("matches", int(_num(v.get("n")) or 0))
        targets = ((enrich.setdefault("goal_timing_halves", {}),
                    "enrichment.goal_timing_halves." + side),
                   (stats.setdefault("seasonHalves", {}),
                    "oracle_stats.seasonHalves." + side))
        present = [(_d(bucket.get(side)), name)
                   for bucket, name in targets
                   if isinstance(bucket.get(side), dict)
                   and bucket[side]]
        structured = [b for b, _name in present
                      if b.get("source") != SOURCE]
        if structured:
            _out("already_present_structured", False, joined=False)
            return written
        own_same = present and all(
            _num(b.get("avg_1h_goals_for"))
            == _num(block.get("avg_1h_goals_for"))
            and _num(b.get("avg_1h_goals_against"))
            == _num(block.get("avg_1h_goals_against"))
            for b, _name in present)
        for bucket, name in targets:
            if bucket.get(side) != block:
                bucket[side] = dict(block)
                written.append(name)
        _out("already_usable_gapfill" if own_same and not written
             else "written", True)
        return written
    if field in ("clean_sheets", "btts_rate") and side:
        # Lane 354 Medium 2 and lane 380 Medium 1: a present
        # structured rate governs, so an accepted different
        # figure writes no matches key, no enrichment mirror
        # and no over-under split beside it, and earns no
        # consumed or joined credit. An earlier own mirror
        # holding a different rate is removed and named in
        # written_to, so readers do not stay split between the
        # old own figure and the governing structured figure.
        # Structured locations that disagree with each other
        # name the conflict and every location in the trace
        # instead of claiming one governing reader, and own
        # mirrors are removed there too. Only when no
        # structured rate governs do own or missing mirrors
        # update together to the accepted figure.
        rate_key = ("clean_sheet_rate" if field == "clean_sheets"
                    else "btts_rate")
        # Read governing locations without creating empty side
        # buckets beside a structured figure that blocks writes.
        scoring = _d(_d(stats.get("scoringConceding")).get(side))
        over = _d(_d(stats.get("overunder")).get(side))
        enrich_bucket = _d(enrich.get(field))
        enrich_side = enrich_bucket.get(side)
        if not isinstance(enrich_side, dict):
            enrich_side = {}
        locations = [
            (scoring,
             "oracle_stats.scoringConceding.%s.%s" % (side, rate_key))]
        if field == "btts_rate":
            locations.append(
                (over, "oracle_stats.overunder.%s.%s"
                 % (side, rate_key)))
        locations.append(
            (enrich_side, "enrichment.%s.%s.%s"
             % (field, side, rate_key)))
        structured = []
        for block, name in locations:
            rate = _num(block.get(rate_key))
            if rate is not None and 0 <= rate <= 1 \
                    and block.get("source") != SOURCE:
                structured.append((block, name, rate))
        if structured:
            conflict = len({rate for _block, _name, rate
                            in structured}) > 1
            governing_rate = None if conflict else structured[0][2]
            for block, name in locations:
                rate = _num(block.get(rate_key))
                if block.get("source") == SOURCE \
                        and rate is not None \
                        and (conflict or rate != governing_rate):
                    del block[rate_key]
                    written.append(name + ":own_mirror_removed")
            if conflict:
                _out("structured_rate_conflict", False,
                     joined=False,
                     reader_conflict=[
                         {"reader": name, "rate": rate}
                         for _block, name, rate in structured])
            else:
                _out("already_present_structured", False,
                     joined=False,
                     governing_reader=structured[0][1])
            return written
        accepted_rate = _num(v.get(rate_key))
        if accepted_rate is None or not 0 <= accepted_rate <= 1:
            _out("not_written", False, joined=False)
            return written
        matches = _num(v.get("matches", v.get("n")))
        scoring = stats.setdefault("scoringConceding", {}) \
            .setdefault(side, {})
        targets = [(scoring, "oracle_stats.scoringConceding." + side)]
        if field == "btts_rate":
            over = stats.setdefault("overunder", {}) \
                .setdefault(side, {})
            targets.append((over, "oracle_stats.overunder." + side))
        enrich_bucket = enrich.setdefault(field, {})
        if not isinstance(enrich_bucket.get(side), dict):
            enrich_bucket[side] = {}
        targets.append((enrich_bucket[side],
                        "enrichment.%s.%s" % (field, side)))
        changed = False
        for bucket, name in targets:
            bucket_changed = (
                _num(bucket.get(rate_key)) != accepted_rate
                or bucket.get("source") != SOURCE
                or (matches is not None
                    and _num(bucket.get("matches")) != matches))
            if bucket_changed:
                bucket[rate_key] = accepted_rate
                if matches is not None:
                    bucket["matches"] = int(matches) \
                        if int(matches) == matches else matches
                bucket["source"] = SOURCE
                written.append(name)
                changed = True
        _out("written" if changed else "already_usable_gapfill",
             True, joined=True)
        return written
    if field == "home_away_splits" and side:
        scoring = stats.setdefault("scoringConceding", {}) \
            .setdefault(side, {})
        over = stats.setdefault("overunder", {}).setdefault(side, {})
        enrich_side = enrich.setdefault(field, {}).get(side)
        # Present structured values govern. Only keys actually
        # missing land, and written_to names only real writes.
        changed = False
        for k, val in v.items():
            if k not in scoring:
                scoring[k] = val
                changed = True
            if k in ("btts_rate", "matches") and k not in over:
                over[k] = val
                changed = True
        if changed:
            scoring.setdefault("source", SOURCE)
            written.append("oracle_stats.scoringConceding." + side)
        if not isinstance(enrich_side, dict) or not enrich_side:
            enrich.setdefault(field, {})[side] = dict(v, source=SOURCE)
            written.append("enrichment.%s.%s" % (field, side))
            changed = True
        elif enrich_side.get("source") == SOURCE and \
                any(enrich_side.get(k) != val for k, val in v.items()):
            enrich[field][side] = dict(v, source=SOURCE)
            written.append("enrichment.%s.%s" % (field, side))
            changed = True
        own_same = isinstance(enrich_side, dict) and \
            enrich_side.get("source") == SOURCE and not changed
        _out("written" if changed else
             "already_usable_gapfill" if own_same else
             "already_present_structured",
             bool(changed or own_same),
             joined=bool(changed or own_same))
        return written
    if field == "rest_congestion":
        congestion = stats.setdefault("congestion", {})
        rest = enrich.setdefault("rest_days", {})
        for sd in ("home", "away"):
            blk = _d(v.get(sd)) or (v if side == sd else {})
            if blk:
                if sd not in congestion:
                    congestion[sd] = dict(blk, source=SOURCE)
                    written.append("oracle_stats.congestion." + sd)
                if _num(blk.get("rest_days")) is not None and \
                        sd not in rest:
                    rest[sd] = _num(blk["rest_days"])
        _out("written" if written else "already_present_structured",
             bool(written), joined=bool(written))
        return written
    if field == "lineups_availability":
        lineups = v.get("lineups") if isinstance(v.get("lineups"), dict) else v
        if isinstance(lineups, dict) and lineups:
            if "lineups" not in enrich:
                enrich["lineups"] = lineups
                written.append("enrichment.lineups")
            if "lineups" not in event:
                event["lineups"] = lineups
                written.append("event.lineups")
        if v.get("availability") is not None and \
                "availability" not in enrich:
            enrich["availability"] = v["availability"]
            written.append("enrichment.availability")
        _out("written" if written else "already_present_structured",
             bool(written), joined=bool(written))
        return written
    return written


def _canonical_hash(value):
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def _hex64(value):
    return (isinstance(value, str) and len(value) == 64
            and all(c in "0123456789abcdef" for c in value))


def _normalized_rate_payload(value, event=None, side=None):
    """Clean rate payload shape the C2 value hash binds.

    Source addresses never enter the hash. Rates and sample are
    numbers, so an answer record and the validator payload for
    the same figure hash the same."""
    v = value if isinstance(value, dict) else {}
    def _rate(*keys):
        for key in keys:
            if v.get(key) is not None:
                return _num(v.get(key))
        return None
    matches = _rate("matches_sample", "matches", "n")
    return {
        "team": v.get("team") or _d(event).get(side),
        "competition": v.get("competition"),
        "season": v.get("season"),
        "matches_sample": (int(matches) if matches is not None
                           and int(matches) == matches else matches),
        "for_per_match": _rate("for_per_match", "for", "for_avg"),
        "against_per_match": _rate(
            "against_per_match", "against", "against_avg"),
        "basis": v.get("basis"),
        "as_of": v.get("as_of") or v.get("data_as_of"),
    }


def equal_copy_requery_record(event_id, field, side, payload,
                              first_answer_hash,
                              repeat_answer_hash):
    """Bound C2 requery record, derived manifest shape.

    The audit flag alone is self-asserted text. This record binds
    the flag to the first answer hash, the repeat answer hash and
    a value hash over the exact fixture, field, side, team and
    clean payload, so apply can recompute every link. Named
    cache trust boundary: entry and record are both cache data
    and the answer texts are not persisted for recomputation, so
    cache-folder write access sits inside the trust boundary. A
    fully consistent self-authored record still passes and must
    never be described as proven requery provenance."""
    normalized = _normalized_rate_payload(payload)
    return {
        "kind": "equal_copy_requery",
        "first_answer_hash": first_answer_hash,
        "repeat_answer_hash": repeat_answer_hash,
        "value_hash": _canonical_hash({
            "eventId": str(event_id), "field": field, "side": side,
            "team": normalized.get("team"), "value": normalized,
            "first_answer_hash": first_answer_hash,
            "repeat_answer_hash": repeat_answer_hash}),
    }


_INVALID_EVENT_ID = object()


def event_identifier(record):
    """One shared event identifier reader, lane 412.

    Reads eventId and event_id by present key, so 0 and false
    count as real identifiers on entry and event alike. None
    and blank strings name no identifier. A whitespace-padded
    string, a non-scalar or non-finite value, or conflicting
    values under
    the two spellings are invalid and refuse. Returns the
    canonical string form the value hash binds, None when the
    record names no identifier, or _INVALID_EVENT_ID."""
    if not isinstance(record, dict):
        return _INVALID_EVENT_ID
    found = []
    for key in ("eventId", "event_id"):
        if key not in record:
            continue
        value = record[key]
        if value is None:
            continue
        if isinstance(value, str):
            if not value.strip():
                continue
            if value != value.strip():
                return _INVALID_EVENT_ID
            found.append(value)
        elif isinstance(value, float) and not (
                value == value and abs(value) != float("inf")):
            return _INVALID_EVENT_ID
        elif isinstance(value, (bool, int, float)):
            found.append(str(value))
        else:
            return _INVALID_EVENT_ID
    if not found:
        return None
    if len(set(found)) != 1:
        return _INVALID_EVENT_ID
    return found[0]


def _entry_event_matches(entry, event):
    """Lane 380 Low 2, lane 412: a bound entry names one fixture.

    The entry identifier must equal the event identifier, read
    through the shared present-key reader on both sides. The
    value hash alone only proves the entry is consistent with
    the fixture it names, so a bound entry copied to another
    fixture with the same team names must refuse here instead
    of consuming there. An event carrying no identifier, or an
    invalid or conflicting one, refuses too: the match cannot
    be shown, and 0 is a real identifier, never absent."""
    event_id = event_identifier(_d(event))
    entry_id = event_identifier(entry)
    if event_id is None or event_id is _INVALID_EVENT_ID:
        return False
    if entry_id is None or entry_id is _INVALID_EVENT_ID:
        return False
    return entry_id == event_id


def equal_copy_binding_ok(entry, event, value=None):
    """True only for a bound repeated-equal record, lane 354.

    Flag true, first hash present, repeat hash matching the
    audit answer hash, exact record shape and a recomputed
    value hash must all hold. A self-asserted flag, a flag with
    a first hash but no record, or a tampered value refuses.
    Lane 380 and 412: the entry must also name this event,
    read through the shared identifier reader so the event_id
    spelling and identifier 0 or false bind the same hash."""
    if not isinstance(entry, dict):
        return False
    if not _entry_event_matches(entry, event):
        return False
    audit = entry.get("audit")
    if not isinstance(audit, dict):
        return False
    if audit.get("equal_copy_requery_confirmed") is not True:
        return False
    record = audit.get("equal_copy_requery")
    if not isinstance(record, dict) or set(record) != {
            "kind", "first_answer_hash", "repeat_answer_hash",
            "value_hash"}:
        return False
    if record.get("kind") != "equal_copy_requery":
        return False
    first = record.get("first_answer_hash")
    repeat = record.get("repeat_answer_hash")
    if not _hex64(first) or not _hex64(repeat):
        return False
    if audit.get("equal_copy_first_answer_hash") != first:
        return False
    if audit.get("answer_hash") != repeat:
        return False
    field, side = entry.get("field"), entry.get("side")
    normalized = _normalized_rate_payload(
        value if value is not None else entry.get("value"),
        event, side)
    expected = _canonical_hash({
        "eventId": event_identifier(entry),
        "field": field, "side": side,
        "team": normalized.get("team"), "value": normalized,
        "first_answer_hash": first,
        "repeat_answer_hash": repeat})
    return record.get("value_hash") == expected


def _derived_binding_ok(entry, event, value):
    """Bound profile-derived record shape for an equal figure.

    Same derived manifest shape the apply gate checks against
    the evidence manifest in the production path: team identity,
    truth confirmed at least five with zero conflict, rows hash
    and a recomputed value hash. Named cache trust boundary as
    in equal_copy_requery_record: judged rows are not persisted
    here, so this stops unbound and mismatched entries, never
    proves rows were judged. Lane 380 and 412: the entry must
    also name this event through the shared identifier reader,
    as in equal_copy_binding_ok."""
    if not isinstance(entry, dict):
        return False
    if not _entry_event_matches(entry, event):
        return False
    field, side = entry.get("field"), entry.get("side")
    team = entry.get("team")
    if not _same_team(_d(event).get(side), team):
        return False
    truth = entry.get("truth")
    derived = entry.get("derived")
    if not isinstance(truth, dict) or not isinstance(derived, dict):
        return False
    if not (type(truth.get("confirmed")) is int
            and truth["confirmed"] >= 5
            and truth.get("conflict") == 0):
        return False
    if not (derived.get("kind") == "profile_truth_gate"
            and derived.get("confirmed") == truth["confirmed"]
            and derived.get("conflict") == 0
            and _hex64(derived.get("rows_hash"))):
        return False
    expected = _canonical_hash({
        "eventId": event_identifier(entry),
        "field": field, "side": side, "team": team,
        "value": value, "truth": truth,
        "rows_hash": derived["rows_hash"]})
    return derived.get("value_hash") == expected


RATE_FIELDS = ("corners_for_against", "shots_for_against",
               "shots_on_target_for_against",
               "big_chances_for_against")


def _clean_rate_value(event, field, side, value, run_date=None):
    clean, _reason = _clean_rate_value_reason(
        event, field, side, value, run_date=run_date)
    return clean


def _clean_rate_value_reason(event, field, side, value,
                             run_date=None, entry=None):
    """Writer defence for rate fields, lane 224 Medium 3.

    Status accepted alone never writes. A proof-shaped value, one
    carrying competition, season, as-of or source addresses, must
    pass the full rate validator against this fixture side. A
    legacy derived value from truth-gated profile rows carries no
    proof fields and must still clear bounds and the sample floor.
    Basis unavailable never writes. Source addresses are audit
    side only and are stripped from every stored shape. Returns
    the clean value, or None to refuse the write. Lane 354
    Medium 3: an equal for and against figure writes only with
    a bound requery record or a bound derived record on the
    entry. Legacy equal without binding and a self-asserted
    audit flag without the first hash and record quarantine as
    equal_for_against_binding_missing. Cache trust boundary is
    named in equal_copy_requery_record.
    """
    if not isinstance(value, dict) or not side:
        return None, "rate_value_not_object"
    if str(value.get("basis") or "").strip().lower() == "unavailable":
        return None, "basis_unavailable"
    team = event.get(side)
    proof_shaped = any(value.get(k) is not None for k in
                       ("competition", "season", "as_of",
                        "source_urls", "sources", "source"))
    if proof_shaped:
        import aimode_validation as _val
        kickoff = str(event.get("kickoff_wat")
                      or event.get("kickoff") or "")[:10] \
            or (str(run_date)[:10] if run_date else None)
        # Validate with the equal guard held open, then judge
        # the binding against the clean payload. Every other
        # validator check still runs on the repeated answer.
        # An equal figure with no bound record quarantines by
        # name here, whatever the audit flag claims.
        verdict = _val.validate_rate_record(
            value, field=field, expected_team=team,
            competition=event.get("league") or None,
            season=event.get("season") or None, kickoff=kickoff,
            equal_copy_requery_confirmed=True)
        if verdict["status"] == "accepted":
            payload = verdict["payload"]
            if payload["for_per_match"] == \
                    payload["against_per_match"] and not (
                    equal_copy_binding_ok(entry, event, payload)
                    or _derived_binding_ok(entry, event, value)):
                return None, "equal_for_against_binding_missing"
            return payload, None
        return None, (verdict["reasons"][0]
                      if verdict.get("reasons")
                      else "rate_validator_quarantined")
    if value.get("team") is not None and not _same_team(
            team, value.get("team")):
        return None, "team_mismatch"
    if value.get("basis") is not None and str(
            value["basis"]).strip().lower() != "measured":
        return None, "basis_not_measured"
    import aimode_validation as _val
    low, high = _val.RATE_FIELD_BOUNDS[field]
    rates = {}
    for label, keys in (("for", ("for_per_match", "for", "for_avg")),
                        ("against", ("against_per_match", "against",
                                     "against_avg"))):
        rates[label] = None
        for key in keys:
            if value.get(key) is not None:
                rates[label] = _num(value.get(key))
                break
        if rates[label] is None or not low <= rates[label] <= high:
            return None, "rate_out_of_bounds"
    n = _num(value.get("matches_sample", value.get(
        "matches", value.get("n"))))
    if n is None or n < _val.RATE_MIN_SAMPLE or int(n) != n:
        return None, "sample_below_floor_or_not_whole"
    if rates["for"] == 0 and rates["against"] == 0 and n >= 10:
        return None, "zero_rates_implausible_sample"
    if rates["for"] == rates["against"] and not (
            _derived_binding_ok(entry, event, value)
            or equal_copy_binding_ok(entry, event, {
                "team": team, "matches_sample": int(n),
                "for_per_match": rates["for"],
                "against_per_match": rates["against"],
                "basis": "measured"})):
        return None, "equal_for_against_binding_missing"
    return {"team": team, "matches_sample": int(n),
            "for_per_match": rates["for"],
            "against_per_match": rates["against"],
            "basis": "measured"}, None


def _clean_xg_value_reason(event, side, value, run_date=None):
    """Writer defence for expected goals, lane 3452.

    Status accepted alone never writes, the same rule rate
    fields already carry. A proof-shaped value, one carrying
    competition, season, as-of or source addresses, must pass
    the full expected-goals validator against this fixture
    side. A legacy parser or record shape without proof fields
    must still name this side team when it names one, clear
    the per-match and total bounds, and clear the sample
    floor. A boolean in any of the three figures refuses as
    not a measurement, since True would otherwise convert to
    a lawful looking 1.0. Basis unavailable never writes, and
    a goals basis never relabels as measured expected goals.
    Source addresses are audit side only and are stripped
    from the
    stored shape. Returns the clean record shape the xg
    consumer reads, or None with the refusal reason.
    """
    if not isinstance(value, dict) or side not in ("home", "away"):
        return None, "xg_value_not_object"
    basis = str(value.get("xg_basis") or value.get("basis")
                or value.get("metric_kind") or "").strip().lower()
    if basis == "unavailable":
        return None, "basis_unavailable"
    if basis and basis not in ("measured", "measured_xg",
                               "expected_goals", "expected_goal",
                               "xg"):
        return None, "basis_not_measured"
    team = event.get(side)
    if value.get("team") is not None and not _same_team(
            team, value.get("team")):
        return None, "team_mismatch"
    raw_xgf = value.get("xgf", value.get(
        "xg_for_per_match", value.get("xg_for")))
    raw_xga = value.get("xga", value.get(
        "xg_against_per_match", value.get("xg_against")))
    raw_n = value.get("n", value.get(
        "matches_sample", value.get("matches")))
    # Lane 3482: bool is a subclass of int, so True converts
    # to 1.0 and sits inside the lawful bounds. A flag is not
    # a measurement, so it refuses by name before conversion.
    if any(isinstance(raw, bool)
           for raw in (raw_xgf, raw_xga, raw_n)):
        return None, "xg_value_not_measurement"
    xgf = _num(raw_xgf)
    xga = _num(raw_xga)
    n = _num(raw_n)
    # Lane 3675 review: NaN and infinity parse as floats, from
    # JSON literals or strings, then int(n) crashes on them.
    # A non-finite figure is not a measurement, so it refuses
    # by the same name as a boolean, before any int() call in
    # either the proof shape or the legacy shape below.
    if any(v is not None and not math.isfinite(v)
           for v in (xgf, xga, n)):
        return None, "xg_value_not_measurement"
    proof_shaped = any(value.get(k) is not None for k in
                       ("competition", "season", "as_of",
                        "source_urls", "sources", "source"))
    import aimode_validation as _val
    if proof_shaped:
        kickoff = str(event.get("kickoff_wat")
                      or event.get("kickoff") or "")[:10] \
            or (str(run_date)[:10] if run_date else None)
        verdict = _val.validate_xg_record(
            {"team": value.get("team") or team,
             "competition": value.get("competition"),
             "season": value.get("season"),
             "matches": int(n) if n is not None and int(n) == n
             else n,
             "xg_for": xgf, "xg_against": xga,
             "xg_for_total": value.get("xg_for_total"),
             "xg_against_total": value.get("xg_against_total"),
             "source_urls": value.get("source_urls")
             or value.get("sources") or [],
             "source": value.get("source"),
             "as_of": value.get("as_of"),
             "metric_kind": "measured_xg"},
            expected_team=team,
            competition=event.get("league") or None,
            season=event.get("season") or None, kickoff=kickoff)
        if verdict["status"] != "accepted":
            return None, (verdict["reasons"][0]
                          if verdict.get("reasons")
                          else "xg_validator_quarantined")
        payload = verdict["payload"]
        return {"team": team, "xgf": payload["xg_for"],
                "xga": payload["xg_against"],
                "n": payload["matches"],
                "competition": payload["competition"],
                "season": payload["season"],
                "as_of": payload["as_of"]}, None
    for rate in (xgf, xga):
        if rate is None or not _val.MIN_XG_PER_MATCH <= rate \
                <= _val.MAX_XG_PER_MATCH:
            return None, "xg_out_of_bounds"
    if not _val.MIN_XG_TOTAL_PER_MATCH <= xgf + xga \
            <= _val.MAX_XG_TOTAL_PER_MATCH:
        return None, "xg_total_out_of_bounds"
    if n is None or int(n) != n \
            or not _val.MIN_SAMPLE_MATCHES <= n <= 80:
        return None, "sample_below_floor_or_not_whole"
    return {"team": team, "xgf": xgf, "xga": xga,
            "n": int(n)}, None


def apply_gapfill(event, entries, run_date=None):
    """Write accepted gap-fill values where analysis already reads.

    entries: list of {field, side, value, status}. Only accepted or
    found values write data. Unknown and none_reported write their
    status with count None, never zero. Existing structured values
    are never overwritten. Returns the consumption trace.
    """
    trace = []
    gapfill = event.setdefault("gapfill", {})
    stats = _ensure_oracle_stats(event)
    for entry in entries or []:
        field, side = entry.get("field"), entry.get("side")
        value, status = entry.get("value"), entry.get("status", "accepted")
        written = []
        if status in ("unknown", "none_reported") and field == "injuries":
            block = {"status": status, "players": None, "count": None}
            inj = event.setdefault("injuries", {})
            if side not in inj:
                inj[side] = block
                written.append("event.injuries." + str(side))
            live = stats.setdefault("liveInjuries", {})
            if side not in live:
                live[side] = block
                written.append("oracle_stats.liveInjuries." + str(side))
            gapfill.setdefault(field, {})[side] = block
            trace.append({"field": field, "side": side, "status": status,
                          "written_to": written, "source": BACKFILL_XG_LABEL if field == "xg" else SOURCE})
            continue
        if status not in ("accepted", "found", "listed") or value is None:
            trace.append({"field": field, "side": side, "status": status,
                          "written_to": [], "source": BACKFILL_XG_LABEL if field == "xg" else SOURCE})
            continue
        if field in RATE_FIELDS:
            value, _reason = _clean_rate_value_reason(
                event, field, side, value, run_date=run_date,
                entry=entry)
            if value is None:
                trace.append({"field": field, "side": side,
                              "status": "quarantined",
                              "quarantine_reasons": [_reason],
                              "written_to": [], "consumed": False,
                              "joined": False, "source": SOURCE})
                continue
        if field == "xg":
            # Lane 3452: expected goals carries the same writer
            # defence as rate fields. Accepted status alone
            # never writes an unvalidated figure.
            value, _reason = _clean_xg_value_reason(
                event, side, value, run_date=run_date)
            if value is None:
                trace.append({"field": field, "side": side,
                              "status": "quarantined",
                              "quarantine_reasons": [_reason],
                              "written_to": [], "consumed": False,
                              "joined": False,
                              "source": BACKFILL_XG_LABEL})
                continue
        _prior_gapfill = None
        _had_prior_gapfill = False
        if side:
            _bucket = gapfill.setdefault(field, {})
            if isinstance(_bucket, dict):
                _had_prior_gapfill = side in _bucket
                _prior_gapfill = _bucket.get(side)
                _bucket[side] = value
        else:
            _had_prior_gapfill = field in gapfill
            _prior_gapfill = gapfill.get(field)
            gapfill[field] = value
        written.append("event.gapfill." + field)
        if field == "xg" and side:
            # Lane 3675 review: a corrupt existing xg block, or a
            # present but unusable side, must not crash the
            # writer or count consumption for a value that
            # landed nowhere readable. The validated clean
            # value replaces the unusable shape. A side already
            # carrying an xgf figure is structured supply and
            # is never overwritten.
            xg = event.get("xg")
            if not isinstance(xg, dict):
                xg = {}
                event["xg"] = xg
            _existing_side = xg.get(side)
            if not (isinstance(_existing_side, dict)
                    and _existing_side.get("xgf") is not None):
                # Record shape and parser answer shape both land.
                xg[side] = {
                    "xgf": _num(value.get("xgf",
                                          value.get("xg_for_per_match"))),
                    "xga": _num(value.get("xga",
                                          value.get(
                                              "xg_against_per_match"))),
                    "n": int(_num(value.get(
                        "n", value.get("matches_sample"))) or 0),
                    "src": BACKFILL_XG_LABEL}
                written.append("event.xg." + side)
            # Lane 3675 review: presence is claimed only when
            # both sides carry usable figures. A junk, boolean,
            # or non-finite xgf or xga on either side must not
            # copy into oracle_xg or set xg_present, because
            # Arbiter and scoring readers trust that flag.
            def _usable_side(block):
                # _num returns None on a huge integer instead of
                # raising OverflowError inside math.isfinite.
                return isinstance(block, dict) and all(
                    isinstance(block.get(k), (int, float))
                    and not isinstance(block.get(k), bool)
                    and _num(block[k]) is not None
                    and math.isfinite(_num(block[k]))
                    for k in ("xgf", "xga"))
            if all(_usable_side(xg.get(s))
                   for s in ("home", "away")):
                event["oracle_xg"] = {s: dict(xg[s])
                                      for s in ("home", "away")}
                _coverage = event.get("statscoverage")
                if not isinstance(_coverage, dict):
                    _coverage = {}
                    event["statscoverage"] = _coverage
                _coverage["xg_present"] = True
                written += ["event.oracle_xg",
                            "event.statscoverage.xg_present"]
        elif field in ("referee", "referee_card_avg"):
            ref = event.setdefault("referee", {})
            if isinstance(value, dict):
                for k in ("name", "cards_per_match", "penalties_per_match"):
                    if value.get(k) is not None and ref.get(k) is None:
                        ref[k] = value[k]
            elif field == "referee" and not ref.get("name"):
                ref["name"] = value
            elif field == "referee_card_avg" and \
                    ref.get("cards_per_match") is None:
                ref["cards_per_match"] = _num(value)
            ref.setdefault("source", SOURCE)
            stats.setdefault("referee", dict(ref))
            written += ["event.referee", "oracle_stats.referee"]
        elif field == "injuries" and side:
            players = value.get("players") if isinstance(value, dict) \
                else value
            block = {"status": "listed", "players": players,
                     "count": len(players) if isinstance(players, list)
                     else None}
            inj = event.setdefault("injuries", {})
            if side not in inj:
                inj[side] = block
                written.append("event.injuries." + side)
            live = stats.setdefault("liveInjuries", {})
            if side not in live:
                live[side] = block
                written.append("oracle_stats.liveInjuries." + side)
        elif field == "recent_results" and side:
            rows = value.get("rows") if isinstance(value, dict) else value
            block = stats.setdefault("recentMatchDetails", {})
            existing = block.get(side) or []
            block[side] = merge_stats_rows(existing, rows or [])
            written.append("oracle_stats.recentMatchDetails." + side)
        elif field in RATE_FIELDS and side:
            # Reader shapes below write the clean recent block.
            # The raw value, source addresses included, never
            # mirrors into oracle_stats under the field name.
            pass
        elif field in ("halves", "clean_sheets", "btts_rate",
                       "home_away_splits") and side:
            # Reader shapes below own these writes, so a present
            # structured block is never claimed as written here.
            pass
        elif side:
            block = stats.setdefault(field, {})
            if isinstance(block, dict) and side not in block:
                block[side] = value
                written.append("oracle_stats.%s.%s" % (field, side))
        else:
            stats.setdefault(field, value)
            written.append("oracle_stats." + field)
        reader_out = {}
        written += _write_reader_shapes(
            event, stats, field, side, value, reader_out=reader_out)
        # Lane 262 High 2: consumed counts only when the reader
        # shape was written by this apply, or was already usable
        # from an earlier gap-fill write. A present structured
        # block keeps its value and earns backfill no credit, and
        # the gapfill store does not keep the unused value.
        consumed = reader_out.get("consumed", bool(written))
        joined = reader_out.get("joined", bool(consumed or written))
        if not joined:
            # The accepted value landed nowhere a reader picks,
            # so the gapfill store must not keep it as if used.
            written = [w for w in written
                       if not w.startswith("event.gapfill.")]
            if side and isinstance(gapfill.get(field), dict):
                if _had_prior_gapfill:
                    gapfill[field][side] = _prior_gapfill
                else:
                    gapfill[field].pop(side, None)
            elif not side and field in gapfill:
                if _had_prior_gapfill:
                    gapfill[field] = _prior_gapfill
                else:
                    gapfill.pop(field, None)
        row_trace = {"field": field, "side": side, "status": status,
                     "written_to": written, "consumed": bool(consumed),
                     "joined": bool(joined),
                     "source": BACKFILL_XG_LABEL if field == "xg" else SOURCE}
        if reader_out.get("reader_shape"):
            row_trace["reader_shape"] = reader_out["reader_shape"]
        if reader_out.get("governing_reader"):
            row_trace["governing_reader"] = \
                reader_out["governing_reader"]
        if reader_out.get("structured_rate_conflict"):
            row_trace["structured_rate_conflict"] = \
                reader_out["structured_rate_conflict"]
        trace.append(row_trace)
    event["gapfill_trace"] = trace
    return trace


def stamp_verdict(verdict, event):
    """Copy accepted bucket data onto the verdict analysis reads.

    Referee, injuries and the expected-goals split land on the
    verdict. A google_ai side stamps proxy kind at weight 0.5,
    never measured real.
    """
    ref = _d(event.get("referee"))
    if ref.get("name") or ref.get("cards_per_match") is not None:
        verdict["referee"] = {
            "name": ref.get("name"),
            "cards_per_match": ref.get("cards_per_match"),
            "present": True, "cards_sample": ref.get("cards_sample"),
            "cards_scope": ref.get("cards_scope"),
            "source": ref.get("source", SOURCE),
            "reason": None}
    inj = _d(event.get("injuries"))
    if inj:
        verdict["injuries"] = inj
    xg = _d(event.get("xg"))
    home, away = _d(xg.get("home")), _d(xg.get("away"))
    if home.get("xgf") is not None and away.get("xgf") is not None:
        mu_h = ((_num(home["xgf"]) or 0) + (_num(away.get("xga")) or 0)) / 2
        mu_a = ((_num(away["xgf"]) or 0) + (_num(home.get("xga")) or 0)) / 2
        _srcs = []
        for _block in (home, away):
            _src = str(_block.get("src") or _block.get("source")
                       or "").lower()
            _srcs.append(_src if _src in (
                "google_ai", "football-data", "fd_xg_season")
                else BACKFILL_XG_LABEL)
        _proxy = "google_ai" in _srcs
        verdict["expected_goals_split"] = {
            "home": round(mu_h, 2), "away": round(mu_a, 2),
            "total": round(mu_h + mu_a, 2),
            "kind": "proxy" if _proxy else "xg",
            "weight": 0.5 if _proxy else 1.0,
            "source": "+".join(dict.fromkeys(_srcs)),
            "reason": None}
        verdict["xg_present"] = True
    for field in ("corners_for_against", "shots_for_against",
                  "shots_on_target_for_against",
                  "big_chances_for_against", "halves", "clean_sheets",
                  "btts_rate", "home_away_splits", "rest_congestion",
                  "lineups_availability"):
        val = _get(event, "gapfill", field)
        if val is not None:
            verdict.setdefault("gapfill", {})[field] = val
    verdict["gapfill_consumption"] = consumption_trace(event, verdict)
    return verdict


def consumption_trace(event, verdict=None):
    """Per field: where the value sits for bucket, verdict, Arbiter
    and report. Presence in a consumer location is the proof."""
    verdict = verdict or {}
    stats = _d(event.get("oracle_stats"))
    trace = {}
    checks = {
        "xg": (bool(event.get("oracle_xg")),
               bool(verdict.get("expected_goals_split")),
               bool(event.get("oracle_xg")
                    or _get(event, "statscoverage", "xg_present"))),
        "referee": (bool(_d(event.get("referee")).get("name")
                         or stats.get("referee")),
                    bool(_d(verdict.get("referee")).get("name")),
                    bool(stats.get("referee"))),
        "injuries": (bool(stats.get("liveInjuries")),
                     bool(verdict.get("injuries")),
                     bool(stats.get("liveInjuries"))),
        "recent_results": (bool(stats.get("recentMatchDetails")),
                           bool(stats.get("recentMatchDetails")),
                           bool(stats.get("recentMatchDetails"))),
        "corners_for_against": (bool(stats.get("recentCorners")
                                     or _get(event, "enrichment", "non_goal_rates")),
                                bool(_get(verdict, "gapfill", "corners_for_against")
                                     or stats.get("recentCorners")),
                                bool(stats.get("recentCorners"))),
        "shots_for_against": (bool(stats.get("recentShots")),
                              bool(_get(verdict, "gapfill",
                                        "shots_for_against")
                                   or stats.get("recentShots")),
                              bool(stats.get("recentShots"))),
        "shots_on_target_for_against": (
            bool(stats.get("recentShotsOnTarget")),
            bool(_get(verdict, "gapfill",
                      "shots_on_target_for_against")
                 or stats.get("recentShotsOnTarget")),
            bool(stats.get("recentShotsOnTarget"))),
        "big_chances_for_against": (
            bool(stats.get("recentBigChances")),
            bool(_get(verdict, "gapfill", "big_chances_for_against")
                 or stats.get("recentBigChances")),
            bool(stats.get("recentBigChances"))),
        "halves": (bool(stats.get("seasonHalves")
                        or _get(event, "enrichment", "goal_timing_halves")),
                   bool(_get(verdict, "gapfill", "halves")
                        or stats.get("seasonHalves")),
                   bool(stats.get("seasonHalves"))),
        "clean_sheets": (bool(_get(stats, "scoringConceding", "home", "clean_sheet_rate") is not None
                              or _get(stats, "scoringConceding", "away", "clean_sheet_rate") is not None),
                         bool(_get(verdict, "gapfill", "clean_sheets")),
                         bool(stats.get("scoringConceding"))),
        "btts_rate": (bool(_get(stats, "overunder", "home", "btts_rate") is not None
                           or _get(stats, "overunder", "away", "btts_rate") is not None),
                      bool(_get(verdict, "gapfill", "btts_rate")),
                      bool(stats.get("overunder"))),
        "home_away_splits": (bool(_get(event, "enrichment", "home_away_splits")),
                             bool(_get(verdict, "gapfill", "home_away_splits")),
                             bool(stats.get("scoringConceding"))),
        "rest_congestion": (bool(stats.get("congestion")
                                 or _get(event, "enrichment", "rest_days")),
                            bool(_get(verdict, "gapfill", "rest_congestion")),
                            bool(stats.get("congestion"))),
        "lineups_availability": (bool(event.get("lineups")
                                      or _get(event, "enrichment", "lineups")
                                      or _get(event, "enrichment", "availability")),
                                 bool(_get(verdict, "gapfill", "lineups_availability")),
                                 bool(event.get("lineups"))),
    }
    for field, (bucket, verdict_ok, arbiter) in checks.items():
        trace[field] = {"bucket": bucket, "verdict": verdict_ok,
                        "arbiter": arbiter, "report": bucket or verdict_ok}
    return trace


def report_line(events, verdicts=None):
    """One plain board-face line with consumed counts per field."""
    events = [e for e in (events or []) if isinstance(e, dict)]
    verdicts = {v.get("eventId"): v for v in (verdicts or [])
                if isinstance(v, dict)}
    total = len(events)
    if not total:
        return "Gap-fill consumption: no fixtures to count."
    counts = {}
    for field in ("xg", "referee", "injuries", "recent_results",
                  "corners_for_against", "shots_for_against",
                  "shots_on_target_for_against",
                  "big_chances_for_against", "halves"):
        counts[field] = sum(
            1 for e in events
            if consumption_trace(e, verdicts.get(e.get("eventId")))
            [field]["bucket"])
    inj_status = {}
    for e in events:
        for side in ("home", "away"):
            st = _get(e, "injuries", side, "status")
            if st:
                inj_status[st] = inj_status.get(st, 0) + 1
    return ("Gap-fill consumption, counted where analysis reads it: "
            "expected goals pair %d of %d fixtures, referee %d of %d, "
            "injuries %d of %d (side status %s), recent results %d of "
            "%d, corners %d of %d, shots %d of %d, shots on target "
            "%d of %d, big chances %d of %d, halves %d of %d. "
            "Accepted gap-fill "
            "data carries no confidence penalty."
            % (counts["xg"], total, counts["referee"], total,
               counts["injuries"], total,
               ", ".join("%s %d" % kv for kv in sorted(inj_status.items()))
               or "none recorded",
               counts["recent_results"], total,
               counts["corners_for_against"], total,
               counts["shots_for_against"], total,
               counts["shots_on_target_for_against"], total,
               counts["big_chances_for_against"], total,
               counts["halves"], total))


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        description="Build the complete missing/thin data gap queue.")
    ap.add_argument("--events", required=True)
    ap.add_argument("--enrichment")
    ap.add_argument("--verdicts")
    ap.add_argument("--cache")
    ap.add_argument("--out", required=True)
    ap.add_argument("--batch-size", type=int, default=6)
    ap.add_argument("--shards", type=int, default=4)
    args = ap.parse_args(argv)

    def load(path, default):
        if not path:
            return default
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    events = load(args.events, [])
    if isinstance(events, dict):
        events = events.get("events") or []
    enrichment = load(args.enrichment, {})
    verdicts = load(args.verdicts, [])
    if isinstance(verdicts, dict):
        verdicts = verdicts.get("verdicts") or []
    gaps = detect_gaps(
        events, enrichment if isinstance(enrichment, dict) else {},
        {v.get("eventId"): v for v in verdicts if isinstance(v, dict)})
    queue = build_queue(gaps)
    cache = GapfillCache(args.cache)
    remaining = cache.remaining(queue)
    batches = plan_batches(remaining, args.batch_size, args.shards)
    payload = {"fixtures": len(events), "gaps": len(gaps),
               "queue": queue, "remaining": len(remaining),
               "batches": batches,
               "note": "complete queue, no cap; batches and shards are "
                       "scheduling only"}
    tmp = args.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
    os.replace(tmp, args.out)
    print("gapfill: %d fixtures, %d gaps, %d queued, %d remaining, "
          "%d batches" % (len(events), len(gaps), len(queue),
                          len(remaining), len(batches)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
