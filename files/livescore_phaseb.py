#!/usr/bin/env python3
"""Livescore fetcher, Phase B — squads, player stats, H2H, match-get.

Provenance: LIVESCORE-REA-AUDIT.md §9.1 E3/E4/E7/E8/E9, §10.1 ranks 3/4/6/8,
§10.2 schedule, §10.3 (rate pacing, failure handling, do-not-use list),
§10.4 (M2 player-history bank), §10.5 (quarantine), §11.1 (outputs).
Built on Phase A (livescore_common.py, livescore_daylist.py,
livescore_referee.py) — this module imports the shared HTTP layer and the
day-list reader and never builds a second HTTP layer.

Feeds (all on stats.fn.sportradar.com/sportybet, browser UA, no token):
  match_squads/{matchId}                     _maxage 10800 (a07)
  stats_match_stats/{matchId}                _maxage 60    (a03)
  stats_h2h_versus/{uidLo}/{uidHi}/{matchId} _maxage 60    (g01)
  stats_match_get/{matchId}                  _maxage 3600  (a09)

Hard rules (audit §10.3, inherited from livescore_common):
  * Host is ALWAYS stats.fn.sportradar.com/sportybet — never
    sh.fn.sportradar.com, never alias bookie2 on stats.fn.
  * Never match_markets / unified_sport_matches_markets, never
    stats_match_head2head (proven empty shell — use stats_h2h_versus),
    never the ?_data= loader, never match_statistics/timelines via
    livescore (duplicates — the fix round's gismo path owns them).
  * Player / manager / scorer NAMES are stored under *_quarantined keys
    only, never used in a pick, a board row, or a rationale until
    cross-checked against a second source (audit §10.5). Structural
    fields — formation, shirt numbers, positions, minutes, numeric
    stats — are usable directly.

Coverage gating (audit §10.1): squads + player-stats are fetched ONLY
where the day-list says coverage.lineup > 0 (~112/720 fixtures, 15.6%).
Every other fixture is recorded no_lineup_coverage with the flag value —
never silently sampled, never fetched as an empty shell. Lineups publish
~1h before kickoff, so the MIDDAY fill is the live path for squads, not
the morning attempt: a morning attempt that finds an empty shell records
not_yet_published (kickoff in the future) and the midday fill re-attempts
it; a played fixture with an empty shell is no_coverage, not retried.

H2H uids are sorted ascending (uidLo/uidHi) — Slice 2 report §4.3:
stats_h2h_versus/38/44/72221462 (Chelsea uid 38, Liverpool uid 44).

Steps (audit §10.2):
  prep    (Phase B extension, inside --step prep): H2H + match-get
          pre-match part (prev/next ids) for every fixture; merged into
          livescore_prep_<date>.json. ~1,500 calls, 30-min wall cap.
  morning (--step morning, 03:00 enrich window): day-list re-fetch for
          fresh coverage + squads attempt on gated fixtures only.
          20-min hard cap (audit §10.3).
  midday  (Phase B extension, inside --step midday, after the diff):
          main squads fetch + prev-match player stats (2 calls per gated
          fixture) + M2 bank append. 15-min wall cap.

Packet file: livescore_packet_<date>.json — the distilled `livescore`
block per fixture (squads, player_stats_prev, h2h, match_get), each row
stamped fetched_at + source, empty fields recorded with a coverage
reason, never silently omitted. Morning / prep / midday all merge into
the same file (read-modify-atomic-write); a step never overwrites
another step's rows. Referee averages + top cards stay in
livescore_prep_<date>.json (Phase A); the enrich join
(livescore_join.py) reads both files.
"""

import json
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)  # modules are side by side

from livescore_common import (  # noqa: E402
    GISMO_BASE, TIMEOUT_PER_FIXTURE_S, RateLimiter, atomic_write_json,
    curl_json, daylist_cache_path, now_wat_iso, write_fetch_log,
)
from livescore_daylist import (  # noqa: E402
    fetch_daylist, load_fixtures, parse_daylist,
)

# ---------------------------------------------------------------- constants

SQUADS_FEED = "match_squads/{match_id}"
PLAYER_STATS_FEED = "stats_match_stats/{match_id}"
H2H_FEED = "stats_h2h_versus/{uid_lo}/{uid_hi}/{match_id}"
MATCH_GET_FEED = "stats_match_get/{match_id}"

SQUADS_TTL_S = 10800    # match_squads _maxage (a07)
PLAYER_STATS_TTL_S = 60  # stats_match_stats _maxage (a03)
H2H_TTL_S = 60           # stats_h2h_versus _maxage (g01)
MATCH_GET_TTL_S = 3600   # stats_match_get _maxage (a09)

MORNING_WALL_CAP_S = 1200       # audit §10.3 morning hard cap: 20 min
MIDDAY_FILL_WALL_CAP_S = 900    # midday squads + prev-stats fill: 15 min
PREP_PHASEB_WALL_CAP_S = 1800   # prep H2H + match-get: 30 min

SCHEMA_VERSION = 1

COVERAGE_REASONS = (
    "no_lineup_coverage",   # day-list coverage.lineup is 0/absent
    "not_yet_published",    # gated, empty shell, kickoff in the future
    "no_coverage",          # feed returned a valid empty shell
    "no_h2h_first_meeting",  # teams have never met — no H2H anywhere
    "no_team_uids",         # home/away uid unknown — no H2H call issued
    "no_prev_match",        # teamhistory has no previous match id
    "fetch_error",          # transport/parse failure after retries
    "deferred_wall_cap",    # wall cap hit — deferred to the next step
)


class PhaseBError(Exception):
    """Base error for this module."""


class PhaseBParseError(PhaseBError):
    """The response is not a usable envelope for the requested feed."""


class PhaseBMismatchError(PhaseBError):
    """The response is for a different match than requested."""


# ---------------------------------------------------------------- helpers

def _num_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float_or_none(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _match_no(event_id):
    """Numeric match id from an sr:match: id, or None."""
    if not isinstance(event_id, str):
        return None
    if not event_id.startswith("sr:match:"):
        return None
    return _num_or_none(event_id[len("sr:match:"):]) or None


def _envelope_data(doc, event):
    """First doc entry's data dict for ``event``, or raise PhaseBParseError.

    An event == "exception" entry (the sh.fn 403 shape) is an error,
    never data. Mirrors livescore_referee._doc_data.
    """
    if not isinstance(doc, dict):
        raise PhaseBParseError("envelope is not an object")
    docs = doc.get("doc")
    if not isinstance(docs, list) or not docs:
        raise PhaseBParseError("envelope has no doc entries")
    first = docs[0]
    if not isinstance(first, dict):
        raise PhaseBParseError("first doc entry is not an object")
    if first.get("event") == "exception":
        data = first.get("data")
        if not isinstance(data, dict):
            data = {}
        raise PhaseBParseError("feed exception: %s (code %s)"
                               % (data.get("message"), data.get("code")))
    if first.get("event") != event:
        raise PhaseBParseError("expected event %r, got %r"
                               % (event, first.get("event")))
    data = first.get("data")
    if not isinstance(data, dict):
        raise PhaseBParseError("doc entry has no data dict")
    return data


def _dict_or_empty(value, what):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise PhaseBParseError("%s is %s, not an object"
                               % (what, type(value).__name__))
    return value


def _list_or_empty(value, what):
    if value is None:
        return []
    if not isinstance(value, list):
        raise PhaseBParseError("%s is %s, not a list"
                               % (what, type(value).__name__))
    return value


def lineup_gate(daylist_record):
    """True when the day-list says this fixture has lineup coverage.

    Gate: coverage.lineup > 0 (audit §10.1 rank 3). The coverage object
    is parsed into each day-list record by parse_daylist; a missing or
    non-numeric lineup flag is 0 — never treated as coverage.
    """
    coverage = (daylist_record or {}).get("coverage")
    if not isinstance(coverage, dict):
        return False
    return (_num_or_none(coverage.get("lineup")) or 0) > 0


# ---------------------------------------------------------------- parsing: squads

def _parse_squad_side(side_doc, side):
    """One side of a match_squads response -> distilled dict.

    Structural fields only, plus quarantined names. The startinglineup
    player entry carries _type (1 = starter role), name (role name,
    e.g. "Goalie" — structural), order, matchpos, playerid, playername
    (QUARANTINED), pos, shirtnumber.
    """
    if not isinstance(side_doc, dict):
        return {"formation": None, "xi": [], "substitutes": [],
                "manager_id": None, "manager_name_quarantined": None,
                "substitutions": []}
    lineup = _dict_or_empty(side_doc.get("startinglineup"),
                            "match_squads %s.startinglineup" % side)
    xi = []
    for p in _list_or_empty(lineup.get("players"),
                            "match_squads %s.startinglineup.players" % side):
        if not isinstance(p, dict):
            continue
        pid = _num_or_none(p.get("playerid"))
        if pid is None:
            continue
        xi.append({
            "player_id": pid,
            "pos": p.get("pos"),
            "matchpos": p.get("matchpos"),
            "shirtnumber": p.get("shirtnumber"),
            "role": p.get("name"),
            "order": _num_or_none(p.get("order")),
            # Quarantined (audit §10.5): the feed's names are
            # contaminated (Chelsea's XI lists Martinez and Welbeck).
            "player_name_quarantined": p.get("playername"),
        })
    subs = []
    for p in _list_or_empty(side_doc.get("substitutes"),
                            "match_squads %s.substitutes" % side):
        if not isinstance(p, dict):
            continue
        pid = _num_or_none(p.get("playerid"))
        if pid is None:
            continue
        subs.append({
            "player_id": pid,
            "pos": p.get("pos"),
            "shirtnumber": p.get("shirtnumber"),
            "player_name_quarantined": p.get("playername"),
        })
    manager = _dict_or_empty(side_doc.get("manager"),
                             "match_squads %s.manager" % side)
    substitutions = []
    for s in _list_or_empty(side_doc.get("substitutions"),
                            "match_squads %s.substitutions" % side):
        if not isinstance(s, dict):
            continue
        substitutions.append({
            "player_in": _num_or_none(s.get("playerin")),
            "player_out": _num_or_none(s.get("playerout")),
            "minute": _num_or_none(s.get("time")),
        })
    return {
        "formation": lineup.get("formation"),
        "xi": xi,
        "substitutes": subs,
        "manager_id": _num_or_none(manager.get("_id")),
        # Quarantined: "Alonso, Xabi" for Chelsea, "Iraola, Andoni"
        # for Liverpool — wrong in both gismo and livescore.
        "manager_name_quarantined": manager.get("name"),
        "substitutions": substitutions,
    }


def _parse_squad_card_events(events_doc):
    """Per-player card events from the squads `events` map.

    events is {playerid: [event, ...]}; card events carry type "card",
    time (minute), seconds, and a card-type field. Only the structural
    facts are kept (minute, count); any player name in the event is
    dropped, not quarantined — the player id is the key.
    """
    out = {}
    if not isinstance(events_doc, dict):
        return out
    for pid_key, ev_list in events_doc.items():
        pid = _num_or_none(pid_key)
        if pid is None:
            continue
        cards = []
        for ev in _list_or_empty(ev_list, "match_squads events"):
            if not isinstance(ev, dict):
                continue
            if ev.get("type") != "card":
                continue
            cards.append({
                "minute": _num_or_none(ev.get("time")),
                "seconds": _num_or_none(ev.get("seconds")),
                "card": ev.get("cardtype") or ev.get("card"),
            })
        if cards:
            out[pid] = cards
    return out


def parse_match_squads(doc, match_id):
    """Distill one match_squads response.

    Returns the distilled row (without fetched_at/source, which the
    fetcher stamps). An empty shell — no XI players on either side and
    no substitutes — is a valid answer: the row carries
    coverage "no_coverage" and empty sides, never an error. A response
    for a different match id raises PhaseBMismatchError.
    """
    data = _envelope_data(doc, "match_squads")
    match = _dict_or_empty(data.get("match"), "match_squads match")
    got = _num_or_none(match.get("_id"))
    if got is not None and got != int(match_id):
        raise PhaseBMismatchError(
            "match_squads response is for match %s, not requested %s"
            % (got, match_id))
    home = _parse_squad_side(data.get("home"), "home")
    away = _parse_squad_side(data.get("away"), "away")
    coverage = _dict_or_empty(match.get("coverage"),
                              "match_squads match.coverage")
    empty = (not home["xi"] and not away["xi"]
             and not home["substitutes"] and not away["substitutes"])
    return {
        "match_id": int(match_id),
        "season_id": _num_or_none(match.get("_seasonid")),
        "coverage_lineup": _num_or_none(coverage.get("lineup")),
        "home": home,
        "away": away,
        "card_events": _parse_squad_card_events(data.get("events")),
        "coverage": "no_coverage" if empty else None,
        "status": "empty_no_coverage" if empty else "ok",
    }


# ---------------------------------------------------------------- parsing: player stats

_STAT_KEYS = (
    # (feed stat key, distilled key)
    ("minutes", "minutes"),
    ("starting", "starting"),
    ("goals", "goals"),
    ("assists", "assists"),
    ("shots_on_goal", "shots_on_goal"),
    ("shots_off_goal", "shots_off_goal"),
    ("yellow_cards", "yellow_cards"),
    ("saves", "saves"),
    ("goaltending_total_saves_percentage", "save_pct"),
    ("goaltending_total_goals_against", "goals_against"),
)


def _parse_player_stat_entry(entry):
    """One player entry from stats_match_stats -> distilled row.

    Stats live under player.stats.<key>.value.total (strings, e.g.
    "61"). Only numeric stats are kept; the name is quarantined.
    """
    pid = _num_or_none(entry.get("_id"))
    if pid is None:
        return None
    stats = _dict_or_empty(entry.get("stats"),
                           "stats_match_stats player.stats")
    row = {"player_id": pid,
           "player_name_quarantined": entry.get("name")}
    position = _dict_or_empty(entry.get("position"),
                              "stats_match_stats player.position")
    row["pos"] = position.get("abbr")
    for feed_key, out_key in _STAT_KEYS:
        block = stats.get(feed_key)
        val = None
        if isinstance(block, dict):
            inner = block.get("value")
            if isinstance(inner, dict):
                val = inner.get("total")
        if out_key == "save_pct":
            row[out_key] = _float_or_none(val)
        else:
            row[out_key] = _num_or_none(val)
    return row


def parse_match_stats(doc, match_id):
    """Distill one stats_match_stats response.

    Per-side per-player rows under match.teams.{home,away}.players
    (dict keyed by player id). A response with no players on either
    side is a valid empty shell (coverage "no_coverage") — for a
    pre-match fixture the feed returns nothing, which is why this
    family is fetched against PREVIOUS matches for analysis (§9.1 E9)
    and against the fixture itself only post-match (scoring).
    """
    data = _envelope_data(doc, "stats_match_stats")
    match = _dict_or_empty(data.get("match"), "stats_match_stats match")
    got = _num_or_none(match.get("_id"))
    if got is not None and got != int(match_id):
        raise PhaseBMismatchError(
            "stats_match_stats response is for match %s, not requested %s"
            % (got, match_id))
    teams = _dict_or_empty(match.get("teams"), "stats_match_stats teams")
    out = {"match_id": int(match_id),
           "season_id": _num_or_none(match.get("_seasonid")),
           "comment_quarantined": match.get("comment")}
    empty = True
    for side in ("home", "away"):
        team = _dict_or_empty(teams.get(side),
                              "stats_match_stats teams.%s" % side)
        players = _dict_or_empty(team.get("players"),
                                 "stats_match_stats teams.%s.players" % side)
        rows = []
        for _pid, entry in players.items():
            if not isinstance(entry, dict):
                continue
            row = _parse_player_stat_entry(entry)
            if row is not None:
                rows.append(row)
        if rows:
            empty = False
        out[side] = {"uid": _num_or_none(team.get("uid")),
                     "players": sorted(rows, key=lambda r: r["player_id"])}
    out["coverage"] = "no_coverage" if empty else None
    out["status"] = "empty_no_coverage" if empty else "ok"
    return out


# ---------------------------------------------------------------- parsing: H2H

def _h2h_totals(block):
    """One versusmatchstats per-uid block -> distilled totals."""
    if not isinstance(block, dict):
        return {}
    def _triple(key):
        v = block.get(key)
        if not isinstance(v, dict):
            return {"total": None, "home": None, "away": None}
        return {"total": _num_or_none(v.get("total")),
                "home": _num_or_none(v.get("home")),
                "away": _num_or_none(v.get("away"))}
    def _num(key):
        v = block.get(key)
        if not isinstance(v, dict):
            return None
        return _num_or_none(v.get("total"))
    def _avg(key):
        v = block.get(key)
        if not isinstance(v, dict):
            return None
        return _float_or_none(v.get("total"))
    return {
        "total_matches": _triple("totalmatches"),
        "team_wins": _triple("teamwins"),
        "team_loses": _triple("teamloses"),
        "team_draws": _triple("teamdraws"),
        "total_goals": _triple("totalgoals"),
        "average_goals": {"total": _avg("averagegoals")},
        "leading_at_halftime": _num("leadingathalftime"),
        "drawing_at_halftime": _num("drawingathalftime"),
        "losing_at_halftime": _num("losingathalftime"),
        "oldest_match_date": block.get("oldestmatchdate"),
    }


def _h2h_match_list(entries):
    """Distill a lastmatches* list to id/uts/result rows."""
    out = []
    for m in _list_or_empty(entries, "stats_h2h_versus match list"):
        if not isinstance(m, dict):
            continue
        mid = _num_or_none(m.get("_id"))
        if mid is None:
            continue
        t = _dict_or_empty(m.get("time"), "h2h match time")
        result = _dict_or_empty(m.get("result"), "h2h match result")
        out.append({
            "match_id": mid,
            "kickoff_uts": _num_or_none(t.get("uts")),
            "home_uid": _num_or_none(m.get("homeuniqueteamid")),
            "away_uid": _num_or_none(m.get("awayuniqueteamid")),
            "result": {"home": _num_or_none(result.get("home")),
                       "away": _num_or_none(result.get("away")),
                       "winner": result.get("winner")},
        })
    return out


def parse_h2h_versus(doc, match_id, home_uid, away_uid):
    """Distill one stats_h2h_versus response.

    Returns venue-split lists + versus totals. A first meeting has no
    H2H anywhere: empty lists + empty totals is a valid answer with
    coverage "no_h2h_first_meeting", never an error. The uid pair in
    the response is not re-validated (the feed keys versusmatchstats
    by the two uids as given); the match id is validated.
    """
    data = _envelope_data(doc, "stats_h2h_versus")
    match = _dict_or_empty(data.get("match"), "stats_h2h_versus match")
    got = _num_or_none(match.get("_id"))
    if got is not None and got != int(match_id):
        raise PhaseBMismatchError(
            "stats_h2h_versus response is for match %s, not requested %s"
            % (got, match_id))
    between = _h2h_match_list(data.get("lastmatchesbetweenteams"))
    on_venue = _h2h_match_list(data.get("lastmatchesbetweenteamsonvenue"))
    versus = _dict_or_empty(data.get("versusmatchstats"),
                            "stats_h2h_versus versusmatchstats")
    totals = {}
    for uid_key in (str(home_uid), str(away_uid)):
        if uid_key in versus:
            totals[uid_key] = _h2h_totals(versus[uid_key])
    empty = not between and not on_venue and not totals
    return {
        "match_id": int(match_id),
        "home_uid": home_uid,
        "away_uid": away_uid,
        "last_matches_between_teams": between,
        "last_matches_between_teams_on_venue": on_venue,
        "versus_totals": totals,
        "coverage": "no_h2h_first_meeting" if empty else None,
        "status": "empty_no_coverage" if empty else "ok",
    }


# ---------------------------------------------------------------- parsing: match-get

def parse_match_get(doc, match_id):
    """Distill one stats_match_get response.

    Pre-match part (the join keys rank 4 needs): history.previous/next
    + teamhistory per uid (previous/next match ids). Post-match part:
    the scorer comment line — stored whole under
    comment_quarantined (names inside it are quarantined as a unit,
    audit §10.5). Referee ids are structural (identity, not a name
    claim); manager names are quarantined.
    """
    data = _envelope_data(doc, "stats_match_get")
    got = _num_or_none(data.get("_id"))
    if got is not None and got != int(match_id):
        raise PhaseBMismatchError(
            "stats_match_get response is for match %s, not requested %s"
            % (got, match_id))
    history = _dict_or_empty(data.get("history"), "stats_match_get history")
    teamhistory = _dict_or_empty(data.get("teamhistory"),
                                 "stats_match_get teamhistory")
    prev_next = {}
    for uid_key, th in teamhistory.items():
        if not isinstance(th, dict):
            continue
        prev_next[uid_key] = {
            "previous": _num_or_none(th.get("previous")),
            "next": _num_or_none(th.get("next")),
        }
    managers = _dict_or_empty(data.get("manager"), "stats_match_get manager")
    manager_names = {}
    for side in ("home", "away"):
        m = managers.get(side)
        if isinstance(m, dict):
            manager_names[side] = m.get("name")
    referees = []
    for r in _list_or_empty(data.get("referee"), "stats_match_get referee"):
        if isinstance(r, dict) and _num_or_none(r.get("_id")) is not None:
            referees.append(_num_or_none(r.get("_id")))
    teams = _dict_or_empty(data.get("teams"), "stats_match_get teams")
    team_uids = {}
    for side in ("home", "away"):
        t = teams.get(side)
        if isinstance(t, dict):
            team_uids[side] = _num_or_none(t.get("uid"))
    empty = not prev_next and not history
    return {
        "match_id": int(match_id),
        "season_id": _num_or_none(data.get("_seasonid")),
        "comment_quarantined": data.get("comment"),
        "history": {"previous": _num_or_none(history.get("previous")),
                    "next": _num_or_none(history.get("next"))},
        "teamhistory": prev_next,
        "team_uids": team_uids,
        "referee_ids": referees,
        "manager_name_quarantined": manager_names,
        "statscoverage": _dict_or_empty(data.get("statscoverage"),
                                        "stats_match_get statscoverage"),
        "coverage": "no_coverage" if empty else None,
        "status": "empty_no_coverage" if empty else "ok",
    }


# ---------------------------------------------------------------- cache + fetch

def _cache_path(cache_dir, filename):
    return os.path.join(cache_dir, "raw", "livescore", filename)


def _read_fresh(path, ttl_s, now=None):
    """Cached doc if the file exists and its mtime is within ttl_s."""
    if not path or not os.path.exists(path):
        return None
    now = time.time() if now is None else now
    try:
        mtime = os.path.getmtime(path)
        if mtime > now or now - mtime > ttl_s:
            return None
        with open(path) as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _fetch_feed(feed_path, filename, ttl_s, cache_dir, limiter=None,
                sleep_fn=None, fetcher=None):
    """Fetch (or fresh-cache-read) one gismo feed doc.

    ``fetcher`` is an injectable callable (feed_path) -> doc for tests;
    the live path is curl_json via livescore_common. Returns
    (doc, call_info) with call_info in the fetch-log vocabulary.
    Mirrors livescore_referee._fetch_with_cache.
    """
    import time as _time
    sleep_fn = sleep_fn or _time.sleep
    path = _cache_path(cache_dir, filename) if cache_dir else None
    cached = _read_fresh(path, ttl_s) if path else None
    if cached is not None:
        return cached, {"feed": feed_path, "cached": True, "attempts": 0,
                        "seconds": 0.0, "bytes": os.path.getsize(path),
                        "outcome": "ok", "error": None,
                        "url": GISMO_BASE + feed_path}
    started = time.monotonic()
    if fetcher is not None:
        doc = fetcher(feed_path)
        info = {"feed": feed_path, "cached": False, "attempts": 1,
                "seconds": round(time.monotonic() - started, 2),
                "bytes": len(json.dumps(doc)),
                "outcome": "ok", "error": None,
                "url": "injected:" + feed_path}
    else:
        result = curl_json(GISMO_BASE + feed_path, TIMEOUT_PER_FIXTURE_S,
                           limiter=limiter, sleep_fn=sleep_fn)
        if result.outcome in ("error", "timeout") or result.doc is None:
            raise PhaseBError("gismo fetch failed for %s: %s (http=%s, "
                              "attempts=%d)" % (feed_path, result.error,
                                               result.status,
                                               result.attempts))
        doc = result.doc
        info = {"feed": feed_path, "cached": False,
                "attempts": result.attempts,
                "seconds": round(result.seconds, 2),
                "bytes": result.raw_bytes, "outcome": result.outcome,
                "error": result.error, "url": result.url,
                "http_status": result.status}
    if path:
        atomic_write_json(path, doc)
        info["bytes"] = os.path.getsize(path)
    return doc, info


def fetch_match_squads(match_id, cache_dir, limiter=None, sleep_fn=None,
                       fetcher=None):
    """One fixture's match-day squads, cached (TTL 10800 s)."""
    feed = SQUADS_FEED.format(match_id=int(match_id))
    filename = "squads_%d.json" % int(match_id)
    doc, info = _fetch_feed(feed, filename, SQUADS_TTL_S, cache_dir,
                            limiter=limiter, sleep_fn=sleep_fn,
                            fetcher=fetcher)
    row = parse_match_squads(doc, match_id)
    row["fetched_at"] = now_wat_iso()
    row["source"] = "stats.fn.sportradar.com/sportybet " + feed
    info["ref"] = str(match_id)
    info["feed"] = "match_squads"
    return row, info


def fetch_match_stats(match_id, cache_dir, limiter=None, sleep_fn=None,
                      fetcher=None):
    """One match's per-player stats, cached (TTL 60 s)."""
    feed = PLAYER_STATS_FEED.format(match_id=int(match_id))
    filename = "playerstats_%d.json" % int(match_id)
    doc, info = _fetch_feed(feed, filename, PLAYER_STATS_TTL_S, cache_dir,
                            limiter=limiter, sleep_fn=sleep_fn,
                            fetcher=fetcher)
    row = parse_match_stats(doc, match_id)
    row["fetched_at"] = now_wat_iso()
    row["source"] = "stats.fn.sportradar.com/sportybet " + feed
    info["ref"] = str(match_id)
    info["feed"] = "stats_match_stats"
    return row, info


def fetch_h2h_versus(home_uid, away_uid, match_id, cache_dir,
                     limiter=None, sleep_fn=None, fetcher=None):
    """One fixture's H2H, cached (TTL 60 s). Uids sorted ascending."""
    lo, hi = sorted((int(home_uid), int(away_uid)))
    feed = H2H_FEED.format(uid_lo=lo, uid_hi=hi, match_id=int(match_id))
    filename = "h2h_%d_%d_%d.json" % (lo, hi, int(match_id))
    doc, info = _fetch_feed(feed, filename, H2H_TTL_S, cache_dir,
                            limiter=limiter, sleep_fn=sleep_fn,
                            fetcher=fetcher)
    row = parse_h2h_versus(doc, match_id, home_uid, away_uid)
    row["fetched_at"] = now_wat_iso()
    row["source"] = "stats.fn.sportradar.com/sportybet " + feed
    info["ref"] = str(match_id)
    info["feed"] = "stats_h2h_versus"
    return row, info


def fetch_match_get(match_id, cache_dir, limiter=None, sleep_fn=None,
                    fetcher=None):
    """One fixture's match-get row, cached (TTL 3600 s)."""
    feed = MATCH_GET_FEED.format(match_id=int(match_id))
    filename = "matchget_%d.json" % int(match_id)
    doc, info = _fetch_feed(feed, filename, MATCH_GET_TTL_S, cache_dir,
                            limiter=limiter, sleep_fn=sleep_fn,
                            fetcher=fetcher)
    row = parse_match_get(doc, match_id)
    row["fetched_at"] = now_wat_iso()
    row["source"] = "stats.fn.sportradar.com/sportybet " + feed
    info["ref"] = str(match_id)
    info["feed"] = "stats_match_get"
    return row, info


# ---------------------------------------------------------------- packet file

def packet_path(run_dir, date):
    return os.path.join(run_dir, "livescore_packet_%s.json" % date)


def load_packet(run_dir, date):
    """Existing packet file, or an empty packet shell. Never raises."""
    path = packet_path(run_dir, date)
    shell = {"schema_version": SCHEMA_VERSION, "step": "packet",
             "date": date, "generated_at_wat": now_wat_iso(),
             "families": ["squads", "player_stats", "h2h", "match_get"],
             "counts": {}, "livescore": {}, "notes": []}
    if not os.path.exists(path):
        return shell
    try:
        with open(path) as f:
            doc = json.load(f)
    except (ValueError, OSError):
        return shell
    if not isinstance(doc, dict) or not isinstance(doc.get("livescore"), dict):
        return shell
    return doc


def save_packet(run_dir, date, packet):
    packet["generated_at_wat"] = now_wat_iso()
    return atomic_write_json(packet_path(run_dir, date), packet)


def _packet_row(packet, event_id):
    rows = packet.setdefault("livescore", {})
    row = rows.get(event_id)
    if not isinstance(row, dict):
        row = {"event_id": event_id}
        rows[event_id] = row
    return row


# ---------------------------------------------------------------- M2 bank

def bank_append(bank_dir, player_rows, match_id, date):
    """Append one match's per-player rows to the M2 bank (audit §10.4).

    bank_dir holds bank/player_<id>.json; each file is a list of rows
    {match_id, date, minutes, shots_on_goal, shots_off_goal, goals,
    assists, yellow_cards}. A row for the same (player, match) is never
    appended twice (first-write-wins on match_id). Returns
    {player_id: n_matches_banked} for the players appended.
    """
    os.makedirs(os.path.join(bank_dir), exist_ok=True)
    out = {}
    for prow in player_rows or []:
        pid = prow.get("player_id")
        if pid is None:
            continue
        path = os.path.join(bank_dir, "player_%d.json" % pid)
        rows = []
        if os.path.exists(path):
            try:
                with open(path) as f:
                    rows = json.load(f)
            except (ValueError, OSError):
                rows = []
        if not isinstance(rows, list):
            rows = []
        if any(isinstance(r, dict) and r.get("match_id") == int(match_id)
               for r in rows):
            out[pid] = len(rows)
            continue
        rows.append({
            "match_id": int(match_id),
            "date": date,
            "minutes": prow.get("minutes"),
            "shots_on_goal": prow.get("shots_on_goal"),
            "shots_off_goal": prow.get("shots_off_goal"),
            "goals": prow.get("goals"),
            "assists": prow.get("assists"),
            "yellow_cards": prow.get("yellow_cards"),
        })
        atomic_write_json(path, rows)
        out[pid] = len(rows)
    return out


# ---------------------------------------------------------------- prep extension (ranks 6 + 8)

def _phase_a_gate(packet):
    """Phase A prep gate recorded in a prep packet (issue #6).

    The "gate" field when Phase A wrote it; derived from the packet's
    counts the way run_prep computes it for a pre-fix packet (Phase A
    families present, no gate field); None when the packet carries no
    Phase A run at all.
    """
    gate = (packet or {}).get("gate")
    if gate in ("prep_ok", "prep_partial"):
        return gate
    fams = (packet or {}).get("families") or []
    if "referee" not in fams and "topcards" not in fams:
        return None
    counts = (packet or {}).get("counts") or {}
    return ("prep_partial" if (counts.get("fetch_errors")
                               or counts.get("daylist_fallback_failed"))
            else "prep_ok")


def run_prep_phaseb(date, run_dir, fixtures_path, limiter=None,
                    sleep_fn=None, fetcher=None, daylist_fetcher=None,
                    wall_cap_s=None):
    """Phase B prep: H2H + match-get (pre-match part) for every fixture.

    Reads the Phase A livescore_prep_<date>.json written by --step prep
    and merges livescore.h2h + livescore.match_get into it (families
    extended to referee/topcards/h2h/match_get). Team uids come from
    one day-list fetch (the same call Phase A uses as its season
    fallback). If no prep file exists, writes a standalone packet with
    families ["h2h", "match_get"] and a note. Never raises: failures
    are recorded per fixture and in the log; the gate is prep_ok or
    prep_partial. Returns (packet, gate, packet_path) — the returned
    gate is the Phase B gate; the packet's "gate" field is the
    COMBINED Phase A + Phase B gate (issue #6), which is what the
    starter polls.
    """
    import time as _time
    sleep_fn = sleep_fn or _time.sleep
    cap_s = PREP_PHASEB_WALL_CAP_S if wall_cap_s is None else wall_cap_s
    deadline = _time.monotonic() + cap_s
    wall_cap_hit = False
    log_entries = []
    fixtures, _fx_warnings = load_fixtures(fixtures_path)
    fixture_ids = list(fixtures.keys())

    # Team uids + seasons from one day-list fetch.
    uids = {}   # event_id -> (home_uid, away_uid)
    try:
        if daylist_fetcher is not None:
            doc = daylist_fetcher(date)
        else:
            doc, _info = fetch_daylist(date, run_dir, limiter=limiter,
                                       sleep_fn=sleep_fn)
        for m in parse_daylist(doc):
            home = (m.get("home") or {}).get("uid")
            away = (m.get("away") or {}).get("uid")
            if home is not None and away is not None:
                uids[m["event_id"]] = (home, away)
    except Exception as exc:  # noqa: BLE001 — day-list failure never blocks prep
        uids = {}
        _daylist_error = str(exc)
    else:
        _daylist_error = None

    prep_path = os.path.join(run_dir, "livescore_prep_%s.json" % date)
    packet = None
    if os.path.exists(prep_path):
        try:
            with open(prep_path) as f:
                packet = json.load(f)
        except (ValueError, OSError):
            packet = None
    if not isinstance(packet, dict):
        packet = {"schema_version": SCHEMA_VERSION, "step": "prep",
                  "date": date, "generated_at_wat": now_wat_iso(),
                  "families": [], "counts": {},
                  "livescore": {}, "notes": []}
        packet["notes"].append(
            "No Phase A prep file existed; this packet carries Phase B "
            "families only (h2h, match_get).")
    livescore = packet.setdefault("livescore", {})
    h2h_rows = livescore.setdefault("h2h", {})
    mg_rows = livescore.setdefault("match_get", {})
    fams = packet.setdefault("families", [])
    for fam in ("h2h", "match_get"):
        if fam not in fams:
            fams.append(fam)
    counts = packet.setdefault("counts", {})
    counts.update({"h2h_fixtures": 0, "h2h_ok": 0, "h2h_no_coverage": 0,
                   "h2h_no_uids": 0, "match_get_fixtures": 0,
                   "match_get_ok": 0, "match_get_no_coverage": 0,
                   "phaseb_fetch_errors": 0, "phaseb_deferred_wall_cap": 0})

    for eid in fixture_ids:
        if _time.monotonic() > deadline:
            wall_cap_hit = True
            h2h_rows[eid] = {"event_id": eid, "coverage": "deferred_wall_cap",
                             "reason": "prep wall-clock cap (%ds) reached" % cap_s}
            mg_rows[eid] = {"event_id": eid, "coverage": "deferred_wall_cap",
                            "reason": "prep wall-clock cap (%ds) reached" % cap_s}
            counts["phaseb_deferred_wall_cap"] += 1
            continue
        mid = _match_no(eid)
        if mid is None:
            h2h_rows[eid] = {"event_id": eid, "coverage": "no_team_uids",
                             "reason": "event id is not an sr:match: id"}
            mg_rows[eid] = {"event_id": eid, "coverage": "no_team_uids",
                            "reason": "event id is not an sr:match: id"}
            counts["h2h_no_uids"] += 1
            continue
        # H2H — needs both team uids.
        counts["h2h_fixtures"] += 1
        pair = uids.get(eid)
        if pair is None:
            h2h_rows[eid] = {"event_id": eid, "coverage": "no_team_uids",
                             "reason": "home/away uid not in the day-list"}
            counts["h2h_no_uids"] += 1
        else:
            try:
                row, info = fetch_h2h_versus(pair[0], pair[1], mid, run_dir,
                                             limiter=limiter,
                                             sleep_fn=sleep_fn,
                                             fetcher=fetcher)
                log_entries.append(info)
                row["event_id"] = eid
                h2h_rows[eid] = row
                if row.get("coverage"):
                    counts["h2h_no_coverage"] += 1
                else:
                    counts["h2h_ok"] += 1
            except (PhaseBError, ValueError, OSError) as exc:
                log_entries.append({"feed": "stats_h2h_versus", "ref": eid,
                                    "outcome": "error", "error": str(exc)})
                counts["phaseb_fetch_errors"] += 1
                h2h_rows[eid] = {"event_id": eid, "coverage": "fetch_error",
                                 "reason": str(exc)}
        # match-get — pre-match part (prev/next ids).
        counts["match_get_fixtures"] += 1
        try:
            row, info = fetch_match_get(mid, run_dir, limiter=limiter,
                                        sleep_fn=sleep_fn, fetcher=fetcher)
            log_entries.append(info)
            row["event_id"] = eid
            mg_rows[eid] = row
            if row.get("coverage"):
                counts["match_get_no_coverage"] += 1
            else:
                counts["match_get_ok"] += 1
        except (PhaseBError, ValueError, OSError) as exc:
            log_entries.append({"feed": "stats_match_get", "ref": eid,
                                "outcome": "error", "error": str(exc)})
            counts["phaseb_fetch_errors"] += 1
            mg_rows[eid] = {"event_id": eid, "coverage": "fetch_error",
                            "reason": str(exc)}

    if _daylist_error:
        packet["notes"].append(
            "Day-list uid fetch failed (%s); fixtures without uids are "
            "no_team_uids for H2H." % _daylist_error)
        counts["daylist_uid_fetch_failed"] = 1
    if wall_cap_hit:
        packet["notes"].append(
            "Phase B prep wall-clock cap (%ds) reached; %d fixture(s) "
            "deferred." % (cap_s, counts["phaseb_deferred_wall_cap"]))
    gate = ("prep_partial" if (counts["phaseb_fetch_errors"]
                               or counts.get("daylist_uid_fetch_failed"))
            else "prep_ok")
    # Issue #6: write the COMBINED gate onto the prep file — the
    # starter polls livescore_prep.gate, and neither phase's gate
    # alone describes the file. Partial if either phase is partial;
    # a packet with no Phase A run at all is partial by construction.
    # The return value stays the Phase B gate (unchanged contract).
    phase_a_gate = _phase_a_gate(packet)
    combined = ("prep_partial" if (phase_a_gate is None
                                   or phase_a_gate == "prep_partial"
                                   or gate == "prep_partial")
                else "prep_ok")
    packet["gate"] = combined
    packet["notes"].append(
        "Phase B prep: H2H venue-split + versus totals and match-get "
        "prev/next ids merged into this prep file (audit §10.1 ranks "
        "6 + 8). Player/manager/scorer names are quarantined (§10.5).")
    packet["notes"].append(
        "Combined prep gate %s (phase A %s, phase B %s)."
        % (combined, phase_a_gate or "absent", gate))
    atomic_write_json(prep_path, packet)
    log_path = os.path.join(run_dir,
                            "livescore_fetch_log_%s_prep_phaseb.json" % date)
    write_fetch_log(log_path, log_entries)
    return packet, gate, prep_path


# ---------------------------------------------------------------- morning step (rank 3 attempt)

def run_morning(date, run_dir, fixtures_path, limiter=None, sleep_fn=None,
                daylist_fetcher=None, fetcher=None, wall_cap_s=None):
    """Morning squads attempt (03:00 enrich window, audit §10.2).

    Day-list re-fetch for fresh coverage, then match_squads for gated
    fixtures only. A gated fixture whose shell is still empty records
    not_yet_published when its kickoff is in the future (the midday
    fill re-attempts it), no_coverage when it is already played.
    Writes/merges livescore_packet_<date>.json. Never raises: failures
    are recorded per fixture; the gate is morning_ok or morning_partial.
    Returns (packet, gate, packet_path).
    """
    import time as _time
    from datetime import datetime, timezone as _tz
    sleep_fn = sleep_fn or _time.sleep
    cap_s = MORNING_WALL_CAP_S if wall_cap_s is None else wall_cap_s
    deadline = _time.monotonic() + cap_s
    wall_cap_hit = False
    log_entries = []
    fixtures, fx_warnings = load_fixtures(fixtures_path)
    now_uts = int(_time.time())
    packet = load_packet(run_dir, date)
    counts = {"fixtures": len(fixtures), "gated": 0, "squads_ok": 0,
              "squads_not_yet_published": 0, "squads_no_coverage": 0,
              "squads_no_lineup_coverage": 0, "fetch_errors": 0,
              "deferred_wall_cap": 0}
    try:
        if daylist_fetcher is not None:
            doc = daylist_fetcher(date)
        else:
            doc, _info = fetch_daylist(date, run_dir, limiter=limiter,
                                       sleep_fn=sleep_fn)
        daylist = {m["event_id"]: m for m in parse_daylist(doc)}
    except Exception as exc:  # noqa: BLE001 — day-list failure: morning attempt is skipped, never blocking
        packet["notes"].append(
            "Morning squads attempt skipped: day-list fetch failed (%s). "
            "Midday fill is the live path for squads." % exc)
        log_entries.append({"feed": "unified_sport_matches", "ref": date,
                            "outcome": "error", "error": str(exc)})
        save_packet(run_dir, date, packet)
        log_path = os.path.join(
            run_dir, "livescore_fetch_log_%s_morning.json" % date)
        write_fetch_log(log_path, log_entries)
        return packet, "morning_partial", packet_path(run_dir, date)

    for eid in fixtures:
        if _time.monotonic() > deadline:
            wall_cap_hit = True
            row = _packet_row(packet, eid)
            row["squads"] = {"event_id": eid,
                             "coverage": "deferred_wall_cap",
                             "reason": "morning wall-clock cap (%ds) reached; "
                                       "midday fill re-attempts" % cap_s}
            counts["deferred_wall_cap"] += 1
            continue
        rec = daylist.get(eid)
        if rec is None or not lineup_gate(rec):
            row = _packet_row(packet, eid)
            row["squads"] = {"event_id": eid,
                             "coverage": "no_lineup_coverage",
                             "coverage_lineup": ((rec or {}).get("coverage") or {}).get("lineup"),
                             "reason": "day-list coverage.lineup is 0/absent"}
            counts["squads_no_lineup_coverage"] += 1
            continue
        counts["gated"] += 1
        mid = _match_no(eid)
        if mid is None:
            continue
        try:
            sq, info = fetch_match_squads(mid, run_dir, limiter=limiter,
                                          sleep_fn=sleep_fn, fetcher=fetcher)
            log_entries.append(info)
        except (PhaseBError, ValueError, OSError) as exc:
            log_entries.append({"feed": "match_squads", "ref": eid,
                                "outcome": "error", "error": str(exc)})
            counts["fetch_errors"] += 1
            row = _packet_row(packet, eid)
            row["squads"] = {"event_id": eid, "coverage": "fetch_error",
                             "reason": str(exc)}
            continue
        sq["event_id"] = eid
        if sq.get("coverage") == "no_coverage":
            # Empty shell: published yet? Kickoff in the future means
            # not yet published (midday re-attempts); already played
            # means genuinely no coverage.
            ko = (rec or {}).get("kickoff_uts")
            if ko is not None and ko > now_uts:
                sq["coverage"] = "not_yet_published"
                sq["reason"] = ("lineups not published yet (kickoff %s); "
                                "midday fill re-attempts"
                                % (rec or {}).get("kickoff_wat"))
                counts["squads_not_yet_published"] += 1
            else:
                counts["squads_no_coverage"] += 1
        else:
            counts["squads_ok"] += 1
        _packet_row(packet, eid)["squads"] = sq

    packet["counts"]["morning"] = counts
    if wall_cap_hit:
        packet["notes"].append(
            "Morning squads wall-clock cap (%ds) reached; %d fixture(s) "
            "deferred to the midday fill." % (cap_s,
                                              counts["deferred_wall_cap"]))
    save_packet(run_dir, date, packet)
    log_path = os.path.join(run_dir,
                            "livescore_fetch_log_%s_morning.json" % date)
    write_fetch_log(log_path, log_entries)
    gate = "morning_partial" if (counts["fetch_errors"] or wall_cap_hit) else "morning_ok"
    return packet, gate, packet_path(run_dir, date)


# ---------------------------------------------------------------- midday fill (ranks 3 + 4)

def run_midday_fill(date, run_dir, fixtures_path, limiter=None,
                    sleep_fn=None, fetcher=None, bank_dir=None,
                    wall_cap_s=None):
    """Midday squads + prev-match player-stats fill (audit §8.2 M3/M4).

    Runs after the midday diff (same --step midday call). Re-reads the
    midday day-list for coverage; for each gated fixture: squads
    (skipped when the packet already holds a squads row with data),
    match-get when the packet lacks prev ids, then stats_match_stats
    for each team's PREVIOUS match (2 calls per gated fixture) with
    M2 bank append. Writes/merges livescore_packet_<date>.json. Never
    raises: failures are recorded per fixture; the gate is
    midday_fill_ok or midday_fill_partial. Returns
    (packet, gate, packet_path).
    """
    import time as _time
    sleep_fn = sleep_fn or _time.sleep
    cap_s = MIDDAY_FILL_WALL_CAP_S if wall_cap_s is None else wall_cap_s
    deadline = _time.monotonic() + cap_s
    wall_cap_hit = False
    log_entries = []
    fixtures, _fx_warnings = load_fixtures(fixtures_path)
    packet = load_packet(run_dir, date)
    bank_dir = bank_dir or os.path.join(run_dir, "bank")
    counts = {"fixtures": len(fixtures), "gated": 0, "squads_ok": 0,
              "squads_skipped_have_data": 0, "squads_not_yet_published": 0,
              "squads_no_coverage": 0, "player_stats_prev_ok": 0,
              "player_stats_prev_no_coverage": 0,
              "player_stats_prev_no_prev_match": 0,
              "bank_players_appended": 0, "fetch_errors": 0,
              "deferred_wall_cap": 0}

    # Midday day-list: re-read the file the diff step just wrote; fetch
    # fresh only if it is absent (the diff step always writes it).
    daylist = {}
    dl_path = daylist_cache_path(run_dir, date)
    try:
        if os.path.exists(dl_path):
            with open(dl_path) as f:
                daylist = {m["event_id"]: m
                           for m in parse_daylist(json.load(f))}
        else:
            doc, _info = fetch_daylist(date, run_dir, limiter=limiter,
                                       sleep_fn=sleep_fn)
            daylist = {m["event_id"]: m for m in parse_daylist(doc)}
    except Exception as exc:  # noqa: BLE001 — no day-list, no gating: fill is skipped, never blocking
        packet["notes"].append(
            "Midday fill skipped: day-list unreadable (%s)." % exc)
        log_entries.append({"feed": "unified_sport_matches", "ref": date,
                            "outcome": "error", "error": str(exc)})
        save_packet(run_dir, date, packet)
        write_fetch_log(os.path.join(
            run_dir, "livescore_fetch_log_%s_midday_fill.json" % date),
            log_entries)
        return packet, "midday_fill_partial", packet_path(run_dir, date)

    for eid in fixtures:
        if _time.monotonic() > deadline:
            wall_cap_hit = True
            _packet_row(packet, eid)["squads"] = {
                "event_id": eid, "coverage": "deferred_wall_cap",
                "reason": "midday fill wall-clock cap (%ds) reached" % cap_s}
            counts["deferred_wall_cap"] += 1
            continue
        rec = daylist.get(eid)
        if rec is None or not lineup_gate(rec):
            continue
        counts["gated"] += 1
        mid = _match_no(eid)
        if mid is None:
            continue
        row = _packet_row(packet, eid)
        # Squads: skip when the packet already holds data (morning).
        have_squads = isinstance(row.get("squads"), dict) and \
            row["squads"].get("status") == "ok"
        if not have_squads:
            try:
                sq, info = fetch_match_squads(mid, run_dir, limiter=limiter,
                                              sleep_fn=sleep_fn,
                                              fetcher=fetcher)
                log_entries.append(info)
                sq["event_id"] = eid
                if sq.get("coverage") == "no_coverage":
                    sq["coverage"] = "not_yet_published"
                    sq["reason"] = ("lineups not published yet at midday; "
                                    "closing fill may still catch late ones")
                    counts["squads_not_yet_published"] += 1
                else:
                    counts["squads_ok"] += 1
                row["squads"] = sq
            except (PhaseBError, ValueError, OSError) as exc:
                log_entries.append({"feed": "match_squads", "ref": eid,
                                    "outcome": "error", "error": str(exc)})
                counts["fetch_errors"] += 1
                row["squads"] = {"event_id": eid, "coverage": "fetch_error",
                                 "reason": str(exc)}
        else:
            counts["squads_skipped_have_data"] += 1
        # Prev-match ids: from the prep match-get row if present,
        # else fetch match-get now (cached, TTL 3600 s).
        mg = row.get("match_get")
        if not isinstance(mg, dict) or mg.get("coverage"):
            try:
                mg, info = fetch_match_get(mid, run_dir, limiter=limiter,
                                           sleep_fn=sleep_fn,
                                           fetcher=fetcher)
                log_entries.append(info)
                mg["event_id"] = eid
                row["match_get"] = mg
            except (PhaseBError, ValueError, OSError) as exc:
                log_entries.append({"feed": "stats_match_get", "ref": eid,
                                    "outcome": "error", "error": str(exc)})
                counts["fetch_errors"] += 1
                row["match_get"] = {"event_id": eid,
                                    "coverage": "fetch_error",
                                    "reason": str(exc)}
                mg = row["match_get"]
        teamhistory = (mg or {}).get("teamhistory") or {}
        team_uids = (mg or {}).get("team_uids") or {}
        prev = {}
        for side in ("home", "away"):
            uid = team_uids.get(side)
            th = teamhistory.get(str(uid)) if uid is not None else None
            prev[side] = (th or {}).get("previous") if isinstance(th, dict) else None
        prev_rows = {}
        for side in ("home", "away"):
            prev_id = prev.get(side)
            if prev_id is None:
                prev_rows[side] = {"coverage": "no_prev_match",
                                   "reason": "teamhistory has no previous "
                                             "match id for this side"}
                counts["player_stats_prev_no_prev_match"] += 1
                continue
            try:
                prow, info = fetch_match_stats(prev_id, run_dir,
                                               limiter=limiter,
                                               sleep_fn=sleep_fn,
                                               fetcher=fetcher)
                log_entries.append(info)
                prow["prev_match_id"] = prev_id
                prow["side"] = side
                prev_rows[side] = prow
                if prow.get("coverage"):
                    counts["player_stats_prev_no_coverage"] += 1
                else:
                    counts["player_stats_prev_ok"] += 1
                    # M2 bank: one row per player with minutes, from
                    # BOTH sides of the prev match (the team may have
                    # been home or away in it — the bank is per-player,
                    # not per-fixture-side).
                    players = []
                    for _s in ("home", "away"):
                        players.extend(
                            ((prow.get(_s) or {}).get("players") or []))
                    banked = bank_append(bank_dir, players, prev_id, date)
                    counts["bank_players_appended"] += len(banked)
                    prow["m2_bank_n"] = {
                        str(pid): n for pid, n in banked.items()}
            except (PhaseBError, ValueError, OSError) as exc:
                log_entries.append({"feed": "stats_match_stats",
                                    "ref": "%s/prev-%s" % (eid, side),
                                    "outcome": "error", "error": str(exc)})
                counts["fetch_errors"] += 1
                prev_rows[side] = {"coverage": "fetch_error",
                                   "reason": str(exc)}
        row["player_stats_prev"] = prev_rows

    packet["counts"]["midday_fill"] = counts
    if wall_cap_hit:
        packet["notes"].append(
            "Midday fill wall-clock cap (%ds) reached; %d fixture(s) "
            "deferred." % (cap_s, counts["deferred_wall_cap"]))
    save_packet(run_dir, date, packet)
    write_fetch_log(os.path.join(
        run_dir, "livescore_fetch_log_%s_midday_fill.json" % date),
        log_entries)
    gate = ("midday_fill_partial"
            if (counts["fetch_errors"] or wall_cap_hit)
            else "midday_fill_ok")
    return packet, gate, packet_path(run_dir, date)


# ---------------------------------------------------------------- CLI helpers

def phaseb_prep_plan(n_fixtures):
    """Call-plan lines for the Phase B prep extension (dry-run)."""
    return [
        {"feed": "unified_sport_matches", "count": 1,
         "note": "day-list re-fetch for team uids (1 call, whole WAT day)"},
        {"feed": "stats_h2h_versus", "count": n_fixtures,
         "note": "1 call per fixture with known team uids (uids sorted ascending)"},
        {"feed": "stats_match_get", "count": n_fixtures,
         "note": "1 call per fixture (prev/next ids; scorer comment is post-match only)"},
    ]


def phaseb_morning_plan(n_fixtures, n_gated):
    """Call-plan lines for the --step morning dry-run."""
    return [
        {"feed": "unified_sport_matches", "count": 1,
         "note": "day-list re-fetch for fresh coverage.lineup gates"},
        {"feed": "match_squads",
         "count": n_gated if n_gated is not None else "up to ~112",
         "note": ("gated fixtures only (coverage.lineup > 0); ~112/720 on "
                  "the 5 Dec census" if n_gated is None else
                  "gated fixtures from the fresh cached day-list")},
    ]


def phaseb_midday_fill_plan(n_gated):
    """Call-plan lines for the midday fill (dry-run)."""
    return [
        {"feed": "match_squads",
         "count": n_gated if n_gated is not None else "up to ~112",
         "note": "gated fixtures without a squads row already in the packet"},
        {"feed": "stats_match_stats",
         "count": (2 * n_gated) if n_gated is not None else "up to ~224",
         "note": "2 prev-match calls per gated fixture (one per team) + M2 bank append"},
    ]
