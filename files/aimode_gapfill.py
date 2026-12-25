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

import json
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
    try:
        return float(v)
    except (TypeError, ValueError):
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


def _referee_name(event, enrich):
    for cand in (_get(event, "referee", "name"),
                 _get(enrich, "enrichment", "referee", "referee"),
                 _get(enrich, "referee", "name"),
                 _get(event, "stats", "match_info", "data", "referee", "name"),
                 _get(enrich, "livescore", "referee", "name")):
        if isinstance(cand, dict):
            cand = cand.get("name") or cand.get("value")
        if cand:
            return cand
    return None


def _referee_avg(event, enrich):
    for cand in (_get(event, "referee", "cards_per_match"),
                 _get(enrich, "livescore_prep", "referee_avg", "cards_per_match"),
                 _get(enrich, "livescore_prep", "referee_avg", "avg_cards"),
                 _get(enrich, "enrichment", "referee", "cards_per_match")):
        if _num(cand) is not None:
            return _num(cand)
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
    league = event.get("league") or ""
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
                gaps.append({
                    "field": field, "scope": scope, "side": side,
                    "team": team, "eventId": eid,
                    "home": event.get("home"), "away": event.get("away"),
                    "league": event.get("league"),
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
            key = "%s|%s" % (gap["field"], _team_key(gap["team"]))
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


def _write_reader_shapes(event, stats, field, side, value, reader_out=None):
    """Mirror accepted values into shapes story/Arbiter already read."""
    written = []
    enrich = event.setdefault("enrichment", {})
    if not isinstance(enrich, dict):
        enrich = event["enrichment"] = {}
    v = value if isinstance(value, dict) else {}
    if field in RATE_FIELDS and side:
        # Lane 262 High 2: a partial block, counts below five or
        # rates missing or out of bounds, is replaced by the
        # accepted proof block so the lambda reads the accepted
        # value. A present usable block is never overwritten:
        # structured supply wins and backfill claims no consumed
        # credit for it. A usable block this writer wrote earlier
        # is idempotent and still counts consumed.
        stem = field[:-len("_for_against")]
        n = int(_num(v.get("matches_sample") or v.get("matches")
                     or v.get("n")) or 0)
        block = {"for_avg": _num(v.get("for_per_match",
                                       v.get("for", v.get("for_avg")))),
                 "against_avg": _num(v.get("against_per_match",
                                           v.get("against",
                                                 v.get("against_avg")))),
                 "for_n": n, "against_n": n, "source": SOURCE}
        if block["for_avg"] is not None and block["against_avg"] is not None:
            ngr = enrich.setdefault("non_goal_rates", {}).setdefault(side, {})
            key = stem + "_lastxextended"
            existing = ngr.get(key)
            per_match = [r for r in (ngr.get("per_match") or [])
                         if isinstance(r, dict)
                         and _num(r.get(stem + "_for")) is not None
                         and _num(r.get(stem + "_against")) is not None]
            if _rate_block_usable(existing, field):
                if reader_out is not None:
                    own = existing.get("source") == SOURCE
                    reader_out["reader_shape"] = (
                        "already_usable_gapfill" if own
                        else "already_present_structured")
                    reader_out["consumed"] = bool(own)
            elif len(per_match) >= 5 and existing is None:
                if reader_out is not None:
                    reader_out["reader_shape"] = \
                        "already_present_structured"
                    reader_out["consumed"] = False
            else:
                replaced = existing is not None
                ngr[key] = block
                written.append(
                    "enrichment.non_goal_rates.%s.%s" % (side, key))
                stats_key = ("recentCorners" if stem == "corners" else
                             "recent" + stem.replace("_", " ").title()
                             .replace(" ", ""))
                recent = stats.setdefault(stats_key, {})
                if not _recent_block_usable(recent.get(side), field):
                    recent[side] = {
                        "for": block["for_avg"],
                        "against": block["against_avg"],
                        "matches": n, "source": SOURCE}
                    written.append(
                        "oracle_stats.%s.%s" % (stats_key, side))
                if reader_out is not None:
                    reader_out["reader_shape"] = (
                        "replaced_partial" if replaced else "written")
                    reader_out["consumed"] = True
    elif field == "halves" and side:
        block = dict(v, source=SOURCE)
        block.setdefault("matches", int(_num(v.get("n")) or 0))
        enrich.setdefault("goal_timing_halves", {}).setdefault(side, block)
        stats.setdefault("seasonHalves", {}).setdefault(side, block)
        written += ["enrichment.goal_timing_halves." + side,
                    "oracle_stats.seasonHalves." + side]
    elif field in ("clean_sheets", "btts_rate", "home_away_splits") and side:
        scoring = stats.setdefault("scoringConceding", {}).setdefault(side, {})
        over = stats.setdefault("overunder", {}).setdefault(side, {})
        for k, val in v.items():
            scoring.setdefault(k, val)
            if k in ("btts_rate", "matches"):
                over.setdefault(k, val)
        scoring.setdefault("source", SOURCE)
        enrich.setdefault(field, {}).setdefault(side, dict(v, source=SOURCE))
        written += ["oracle_stats.scoringConceding." + side,
                    "enrichment.%s.%s" % (field, side)]
    elif field == "rest_congestion":
        congestion = stats.setdefault("congestion", {})
        rest = enrich.setdefault("rest_days", {})
        for sd in ("home", "away"):
            blk = _d(v.get(sd)) or (v if side == sd else {})
            if blk:
                congestion.setdefault(sd, dict(blk, source=SOURCE))
                if _num(blk.get("rest_days")) is not None:
                    rest.setdefault(sd, _num(blk["rest_days"]))
                written.append("oracle_stats.congestion." + sd)
    elif field == "lineups_availability":
        lineups = v.get("lineups") if isinstance(v.get("lineups"), dict) else v
        if isinstance(lineups, dict) and lineups:
            enrich.setdefault("lineups", lineups)
            event.setdefault("lineups", lineups)
            written += ["enrichment.lineups", "event.lineups"]
        if v.get("availability") is not None:
            enrich.setdefault("availability", v["availability"])
            written.append("enrichment.availability")
    return written



RATE_FIELDS = ("corners_for_against", "shots_for_against",
               "shots_on_target_for_against",
               "big_chances_for_against")


def _clean_rate_value(event, field, side, value):
    """Writer defence for rate fields, lane 224 Medium 3.

    Status accepted alone never writes. A proof-shaped value, one
    carrying competition, season, as-of or source addresses, must
    pass the full rate validator against this fixture side. A
    legacy derived value from truth-gated profile rows carries no
    proof fields and must still clear bounds and the sample floor.
    Basis unavailable never writes. Source addresses are audit
    side only and are stripped from every stored shape. Returns
    the clean value, or None to refuse the write.
    """
    if not isinstance(value, dict) or not side:
        return None
    if str(value.get("basis") or "").strip().lower() == "unavailable":
        return None
    team = event.get(side)
    proof_shaped = any(value.get(k) is not None for k in
                       ("competition", "season", "as_of",
                        "source_urls", "sources", "source"))
    if proof_shaped:
        import aimode_validation as _val
        kickoff = str(event.get("kickoff_wat")
                      or event.get("kickoff") or "")[:10] or None
        verdict = _val.validate_rate_record(
            value, field=field, expected_team=team,
            competition=event.get("league") or None,
            season=event.get("season") or None, kickoff=kickoff)
        return verdict["payload"] if verdict["status"] == "accepted" \
            else None
    if value.get("team") is not None and not _same_team(
            team, value.get("team")):
        return None
    if value.get("basis") is not None and str(
            value["basis"]).strip().lower() != "measured":
        return None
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
            return None
    n = _num(value.get("matches_sample", value.get(
        "matches", value.get("n"))))
    if n is None or n < _val.RATE_MIN_SAMPLE or int(n) != n:
        return None
    if rates["for"] == 0 and rates["against"] == 0 and n >= 10:
        return None
    return {"team": team, "matches_sample": int(n),
            "for_per_match": rates["for"],
            "against_per_match": rates["against"],
            "basis": "measured"}


def apply_gapfill(event, entries):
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
            value = _clean_rate_value(event, field, side, value)
            if value is None:
                trace.append({"field": field, "side": side,
                              "status": "quarantined",
                              "written_to": [], "source": SOURCE})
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
            gapfill[field] = value
        written.append("event.gapfill." + field)
        if field == "xg" and side:
            xg = event.setdefault("xg", {})
            if side not in xg:
                xg[side] = {"xgf": _num(value.get("xgf")),
                            "xga": _num(value.get("xga")),
                            "n": int(_num(value.get("n")) or 0),
                            "src": BACKFILL_XG_LABEL}
                written.append("event.xg." + side)
            if all(isinstance(xg.get(s), dict)
                   and xg[s].get("xgf") is not None
                   for s in ("home", "away")):
                event["oracle_xg"] = {s: dict(xg[s])
                                      for s in ("home", "away")}
                event.setdefault("statscoverage", {})["xg_present"] = True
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
        elif field == "halves" and side:
            block = stats.setdefault("seasonHalves", {})
            if side not in block:
                block[side] = value
                written.append("oracle_stats.seasonHalves." + side)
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
        if field in RATE_FIELDS and not consumed:
            written = [w for w in written
                       if not w.startswith("event.gapfill.")]
            if side and isinstance(gapfill.get(field), dict):
                if _had_prior_gapfill:
                    gapfill[field][side] = _prior_gapfill
                else:
                    gapfill[field].pop(side, None)
        row_trace = {"field": field, "side": side, "status": status,
                     "written_to": written, "consumed": bool(consumed),
                     "source": BACKFILL_XG_LABEL if field == "xg" else SOURCE}
        if reader_out.get("reader_shape"):
            row_trace["reader_shape"] = reader_out["reader_shape"]
        trace.append(row_trace)
    event["gapfill_trace"] = trace
    return trace


def stamp_verdict(verdict, event):
    """Copy accepted bucket data onto the verdict analysis reads.

    Referee, injuries and the expected-goals split land on the
    verdict. Confidence fields are never touched: accepted data is
    used, not penalised.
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
        verdict["expected_goals_split"] = {
            "home": round(mu_h, 2), "away": round(mu_a, 2),
            "total": round(mu_h + mu_a, 2), "kind": "xg",
            "source": BACKFILL_XG_LABEL
            if home.get("src") in (BACKFILL_XG_LABEL, "gapfill",
                                   "backfill", "xg_gapfill")
            else home.get("src") or BACKFILL_XG_LABEL,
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
