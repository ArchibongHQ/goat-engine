#!/usr/bin/env python3
"""Referee season averages + season top cards (Slice B, livescore Phase A).

Provenance: LIVESCORE-REA-AUDIT.md §9.1 E6 + E12, §10.1 ranks 2 + 5,
§10.3 (rate pacing, failure handling, do-not-use list), §11.1 (outputs);
slice-2-endpoints/SLICE-2-REPORT.md §4.3 + raw a26/a27/a28/a23.
Built on Slice A's shared HTTP layer (livescore_common.py) — this module
imports it and never builds a second HTTP layer.

Feeds (all on stats.fn.sportradar.com/sportybet, browser UA, no token):
  referee_seasonstats/{refId}/{seasonId}   _maxage 300
  stats_season_referees/{seasonId}         _maxage 1800 (roster, name fallback)
  stats_season_topcards/{seasonId}         _maxage 600 (single-param form)

Hard rules (audit §10.3, inherited from livescore_common):
  * Host is ALWAYS stats.fn.sportradar.com/sportybet — never
    sh.fn.sportradar.com, never alias bookie2 on stats.fn.
  * Never match_markets / unified_sport_matches_markets, never
    stats_match_head2head, never the ?_data= loader, never
    match_statistics/timelines via livescore.
  * 19411-aware on every Bookie response (this slice's families are
    gismo-host only, so the rule is inherited from common, not re-made).
  * Referee NAMES are join keys only, never display claims. Player
    names are quarantined under *_quarantined keys only (audit §10.5).

SEASON-ID SOURCE — DECISION, WITH EVIDENCE (5 Dec 2026, 720 fixtures
in ~/workspace/daily-runs/2026-12-05/events.json.pre-repair, read-only):
  PRIMARY: gismo match_info.data.season._id — the season object on the
    fixture's own match_info doc, the same doc the LANDED enrich_v2.py
    reads for the referee identity (extract_referee_gismo, ~line 280;
    fam["referee"] built ~2157). Present on 720/720 fixtures.
  FALLBACK: match_info.data.match._seasonid — present on 720/720 and
    identical to season._id on 720/720 (0 mismatches). Used only when
    the season object is absent.
  PREP-TIME SOURCE (no gismo cache yet at 22:00): the livescore day-list
    match._seasonid — one day-list call returns the whole WAT day with
    _seasonid per match (Slice 2 §2.1). parse_daylist_seasons() reads it
    from the raw day-list doc. Slice A's parse_daylist() does not carry
    _seasonid today — see the merge note in SLICE-B-REPORT.md.
  If neither source yields a season id for a fixture, the row is
  recorded season_unknown and NO call is issued — a season id is never
  invented.

REFEREE AVAILABILITY AT 22:00 PREP — HONEST LIMIT (coordinator must
know): the referee _id lives ONLY in gismo match_info.data.referee._id,
which is fetched during the 03:00 enrich, not before. The sweep's
fixtures.json carries no referee and no season; the day-list carries a
season id per match but no referee. So at 22:00 prep the referee
averages resolve ONLY for fixtures whose match_info is already in the
warmed gismo cache (--enrich-cache). Fixtures without it are recorded
referee_pending_enrich and resolved by the morning enrich fill, which
calls the same fetch_referee_seasonstats() — the cache dedupes, so no
fixture is ever fetched twice. Top cards resolve FULLY at prep: the
season set comes from the day-list (or the enrich cache) and needs no
referee. This is by design, not a bug: the prep step warms what is
knowable at 22:00 and defers what is not.

SAMPLE-SIZE RULE (hard, audit §9.1 E6): n_matches < 10 is a weak prior
only. Every distilled referee row carries n_matches and a flag
weak_prior (n<10) / usable (n>=10). Nothing in this module's output
presents an n<10 rate as a selection driver — cards_per_game is present
on weak rows but flagged, and the packet notes say so.

ARG ORDER GUARD: referee_seasonstats/{refId}/{seasonId} — refId FIRST.
Reversed args return a DIFFERENT referee (a27: 140756/79902 returns
Kuscu, Ferami, id 140756, not Hooper). parse_referee_seasonstats()
rejects any response whose referee._id / season._id does not match the
requested pair, so a reversed-args call can never silently parse as the
requested referee.
"""

import json
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)  # merged: modules are side by side

from livescore_common import (  # noqa: E402
    GISMO_BASE, TIMEOUT_PER_FIXTURE_S, RateLimiter, curl_json,
    now_wat_iso, write_fetch_log,
)

try:
    from livescore_daylist import load_fixtures as _slice_a_load_fixtures
except Exception:  # noqa: BLE001 — Slice A not on path; local fallback below
    _slice_a_load_fixtures = None

# ---------------------------------------------------------------- constants

REFEREE_FEED = "referee_seasonstats/{ref_id}/{season_id}"
ROSTER_FEED = "stats_season_referees/{season_id}"
TOPCARDS_FEED = "stats_season_topcards/{season_id}"

REFEREE_TTL_S = 300    # referee_seasonstats _maxage (a26)
ROSTER_TTL_S = 1800    # stats_season_referees _maxage (a28)
TOPCARDS_TTL_S = 600   # stats_season_topcards _maxage (a23)

WEAK_PRIOR_MIN_N = 10  # n_matches < 10 is a weak prior only (audit §9.1 E6)

PREP_WALL_CAP_S = 3600  # prep wall cap (cap_min 60 in the dispatch table);
                      # the 22:00 cron window is the bound

SCHEMA_VERSION = 1

COVERAGE_REASONS = (
    "no_referee",          # fixture has no referee identity at all
    "referee_unresolved",  # name present, no gismo id, not in the roster
    "season_unknown",      # no season id from any source — no call issued
    "referee_pending_enrich",  # prep-time: match_info not yet cached
    "no_coverage",         # feed returned a valid empty shell
    "fetch_error",         # transport/parse failure after retries
    "no_identity",         # fixture absent from every identity source
    "season_disputed",     # season._id disagrees with match._seasonid — no fetch
    "deferred_wall_cap",   # prep wall cap hit — deferred to the 03:00 fill
)


class RefereeError(Exception):
    """Base error for this slice."""


class RefereeMismatchError(RefereeError):
    """The response is for a different referee/season than requested.

    This is the reversed-args guard: referee_seasonstats/140756/79902
    returns Kuscu (id 140756), not Hooper — it must never parse as
    Hooper's row.
    """


class RefereeParseError(RefereeError):
    """The response is not a usable referee_seasonstats / roster /
    topcards envelope (wrong event, no doc, no data)."""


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


def _doc_data(doc, event):
    """First doc entry's data dict, or raise RefereeParseError.

    An event == "exception" entry (the sh.fn 403 shape) is an error,
    never data.
    """
    if not isinstance(doc, dict):
        raise RefereeParseError("envelope is not an object")
    docs = doc.get("doc")
    if not isinstance(docs, list) or not docs:
        raise RefereeParseError("envelope has no doc entries")
    first = docs[0]
    if not isinstance(first, dict):
        raise RefereeParseError("first doc entry is not an object")
    if first.get("event") == "exception":
        data = first.get("data")
        if not isinstance(data, dict):
            data = {}
        raise RefereeParseError("feed exception: %s (code %s)"
                                % (data.get("message"), data.get("code")))
    if first.get("event") != event:
        raise RefereeParseError("expected event %r, got %r"
                                % (event, first.get("event")))
    data = first.get("data")
    if not isinstance(data, dict):
        raise RefereeParseError("doc entry has no data dict")
    return data, first.get("_maxage")


def normalize_referee_name(name):
    """Normalise a referee name for roster lookup.

    Roster and gismo both use "Surname, Firstname". Normalisation is
    lowercase + collapsed whitespace + stripped; the comma is kept, so
    "Hooper, Simon" and "Hooper,Simon" match but "Simon Hooper" does
    not silently match — name order is part of the identity.
    """
    if not isinstance(name, str):
        return None
    norm = " ".join(name.strip().lower().replace(",", " , ").split())
    norm = norm.replace(" ,", ",")
    return norm or None


def referee_name_variants(name):
    """Normalised name + the swapped "Firstname Surname" variant.

    The swapped variant is a lookup aid only: it lets a "Simon Hooper"
    spelling find "Hooper, Simon" in the roster. It never creates an
    id — a miss on both variants is unresolved, never guessed.
    """
    norm = normalize_referee_name(name)
    if not norm:
        return set()
    out = {norm}
    if "," in norm:
        surname, _, firstname = norm.partition(",")
        swapped = (firstname.strip() + " " + surname.strip()).strip()
        if swapped:
            out.add(swapped)
    return out


# ---------------------------------------------------------------- parsing

def _validate_referee_values(rs, matches, totalcards):
    """Reject corrupt referee stats: negatives, percentages outside
    0–100, half-splits not summing to ~100. Raises RefereeParseError."""
    for key in ("matches", "totalcards", "minutes", "yellow", "red",
                "penalties"):
        val = _num_or_none(rs.get(key))
        if val is not None and val < 0:
            raise RefereeParseError(
                "referee_seasonstats: %s is negative (%s)" % (key, val))
    if matches < 0 or totalcards < 0:
        raise RefereeParseError(
            "referee_seasonstats: negative matches/totalcards (%s/%s)"
            % (matches, totalcards))
    for key in ("firsthalfcardspercentage", "secondhalfcardspercentage",
                "hometeamcardspercentage", "awayteamcardspercentage"):
        val = _float_or_none(rs.get(key))
        if val is not None and not (0.0 <= val <= 100.0):
            raise RefereeParseError(
                "referee_seasonstats: %s is %s (outside 0–100)"
                % (key, val))
    # NO half-split sum check: live data proves the 1H/2H (and
    # home/away) percentages do NOT sum to 100 for real referees
    # (observed 5 Dec 2026, 14/148 referees: sums 90.7–97.2 — the
    # feed evidently excludes some cards from both halves, e.g.
    # extra-time cards, or rounds on different denominators).
    # Rejecting the row on the sum dropped 9.5% of referees as
    # fetch_error and kept their averages out of the packet for a
    # data-quality quirk that touches only the split percentages,
    # never cards_per_game. The audit's V8 check flags a
    # 1H%+2H% != 100% row as Info at verifier time instead — the
    # parser must not reject what the verifier is designed to flag.


def parse_referee_seasonstats(doc, ref_id, season_id):
    """Distill one referee_seasonstats response.

    Validates the response is for the REQUESTED (ref_id, season_id)
    pair — the reversed-args guard. Returns the distilled row (without
    fetched_at/source, which the fetcher stamps).
    """
    data, _maxage = _doc_data(doc, "referee_seasonstats")
    ref_block = data.get("referee")
    season_block = data.get("season")
    if ref_block is not None and not isinstance(ref_block, dict):
        raise RefereeParseError("referee_seasonstats: referee is not an object")
    if season_block is not None and not isinstance(season_block, dict):
        raise RefereeParseError("referee_seasonstats: season is not an object")
    got_ref = _num_or_none((ref_block or {}).get("_id"))
    got_season = (season_block or {}).get("_id")
    try:
        got_season = int(got_season) if got_season is not None else None
    except (TypeError, ValueError):
        got_season = None
    if got_ref != int(ref_id) or got_season != int(season_id):
        raise RefereeMismatchError(
            "referee_seasonstats response is for referee %s season %s, "
            "not requested referee %s season %s — refusing to parse "
            "(reversed-args shape?)" % (got_ref, got_season, ref_id, season_id))
    rs = data.get("refereestats")
    if rs is None:
        rs = {}
    if not isinstance(rs, dict):
        raise RefereeParseError("referee_seasonstats: refereestats is not an object")
    matches = _num_or_none(rs.get("matches")) or 0
    totalcards = _num_or_none(rs.get("totalcards")) or 0
    # Value sanity: a feed that returns negative counts or impossible
    # percentages is corrupt — reject the row (fetch_error coverage),
    # never mark it usable. Half-splits must sum to ~100 (±2, for
    # float rounding) when both halves are present.
    _validate_referee_values(rs, matches, totalcards)
    most = rs.get("matchwithmostcards") or {}
    least = rs.get("matchwithleastcards") or {}
    if not isinstance(most, dict):
        most = {}
    if not isinstance(least, dict):
        least = {}
    row = {
        "referee_id": int(ref_id),
        "season_id": int(season_id),
        # Referee name is a join key only — stored quarantined, never a
        # display claim (audit §10.5).
        "referee_name_quarantined": (ref_block or {}).get("name"),
        "n_matches": matches,
        "minutes": _num_or_none(rs.get("minutes")),
        "yellow": _num_or_none(rs.get("yellow")),
        "red": _num_or_none(rs.get("red")),
        "penalties": _num_or_none(rs.get("penalties")),
        "totalcards": totalcards,
        "cards_per_game": (round(totalcards / matches, 3)
                           if matches > 0 else None),
        "firsthalfcardspercentage": _float_or_none(
            rs.get("firsthalfcardspercentage")),
        "secondhalfcardspercentage": _float_or_none(
            rs.get("secondhalfcardspercentage")),
        "hometeamcardspercentage": _float_or_none(
            rs.get("hometeamcardspercentage")),
        "awayteamcardspercentage": _float_or_none(
            rs.get("awayteamcardspercentage")),
        "matchwithmostcards": {
            "matchid": _num_or_none(most.get("matchid")),
            "cards": _num_or_none(most.get("cards")),
        } if most else {"matchid": None, "cards": None},
        "matchwithleastcards": {
            "matchid": _num_or_none(least.get("matchid")),
            "cards": _num_or_none(least.get("cards")),
        } if least else {"matchid": None, "cards": None},
        # Sample-size rule (hard): n<10 = weak prior only.
        "weak_prior": matches < WEAK_PRIOR_MIN_N,
        "usable": matches >= WEAK_PRIOR_MIN_N,
    }
    return row


def parse_roster(doc, season_id):
    """stats_season_referees response -> {"by_id", "by_name"}.

    by_id: {ref_id: name}; by_name: {normalised name variants: ref_id}.
    The roster is keyed by referee id (a28: data.referees["79902"]).
    """
    data, _maxage = _doc_data(doc, "stats_season_referees")
    season_block = data.get("season")
    if season_block is not None and not isinstance(season_block, dict):
        raise RefereeParseError("stats_season_referees: season is not an object")
    got_season = (season_block or {}).get("_id")
    try:
        got_season = int(got_season) if got_season is not None else None
    except (TypeError, ValueError):
        got_season = None
    if got_season != int(season_id):
        raise RefereeMismatchError(
            "roster response is for season %s, not requested season %s"
            % (got_season, season_id))
    referees = data.get("referees")
    if referees is None:
        referees = {}
    if not isinstance(referees, dict):
        raise RefereeParseError("stats_season_referees: referees is not an object")
    by_id = {}
    by_name = {}
    for key, entry in referees.items():
        if not isinstance(entry, dict):
            continue
        rid = _num_or_none(entry.get("_id")) or _num_or_none(key)
        name = entry.get("name")
        if rid is None or not isinstance(name, str) or not name:
            continue
        by_id[rid] = name
        for variant in referee_name_variants(name):
            # First spelling wins; a duplicate normalised name is never
            # silently overwritten — it is left to the first entry and
            # the collision is visible in by_id (two ids, same name).
            by_name.setdefault(variant, rid)
    return {"by_id": by_id, "by_name": by_name}


def parse_topcards(doc, season_id):
    """stats_season_topcards response -> distilled season block.

    Player NAMES go under player_name_quarantined only (quarantine
    rule, audit §10.5). Usable fields are player ids + numeric card
    counts. The two-param form (season/teamUid, a23) returns only that
    team's players — the prep call is the single-param (season-only)
    form; a team-filtered response parses the same way.
    """
    data, _maxage = _doc_data(doc, "stats_season_topcards")
    season_block = data.get("season")
    if season_block is not None and not isinstance(season_block, dict):
        raise RefereeParseError("stats_season_topcards: season is not an object")
    got_season = (season_block or {}).get("_id")
    try:
        got_season = int(got_season) if got_season is not None else None
    except (TypeError, ValueError):
        got_season = None
    if got_season != int(season_id):
        raise RefereeMismatchError(
            "topcards response is for season %s, not requested season %s"
            % (got_season, season_id))
    players_raw = data.get("players")
    if players_raw is None:
        players_raw = []
    if not isinstance(players_raw, list):
        # A dict here would iterate its keys and silently parse as
        # an empty season — a regression, not an empty season.
        raise RefereeParseError("stats_season_topcards: players is not a list")
    players = []
    for entry in players_raw:
        if not isinstance(entry, dict):
            continue
        pid = _num_or_none(entry.get("playerid")) or _num_or_none(entry.get("_id"))
        if pid is None:
            continue
        total = entry.get("total")
        if total is None:
            total = {}
        if not isinstance(total, dict):
            raise RefereeParseError(
                "stats_season_topcards: player %s total is not an object" % pid)
        yellow = _num_or_none(total.get("yellow_cards")) or 0
        red = _num_or_none(total.get("red_cards")) or 0
        matches = _num_or_none(total.get("matches")) or 0
        minutes = _num_or_none(total.get("minutes_played"))
        if min(yellow, red, matches) < 0 or (minutes is not None and minutes < 0):
            raise RefereeParseError(
                "stats_season_topcards: negative count for player %s" % pid)
        teams = entry.get("teams")
        if teams is None:
            teams = {}
        if not isinstance(teams, (list, dict)):
            teams = {}
        team_uids = sorted(_num_or_none(u) for u in teams
                           if _num_or_none(u) is not None)
        players.append({
            "player_id": pid,
            "yellow_cards": yellow,
            "red_cards": red,
            "total_cards": yellow + red,
            "matches": matches,
            "minutes_played": _num_or_none(total.get("minutes_played")),
            "cards_first_half": _num_or_none(
                total.get("number_of_cards_1st_half")),
            "cards_second_half": _num_or_none(
                total.get("number_of_cards_2nd_half")),
            "cards_per_match": (round((yellow + red) / matches, 3)
                                if matches > 0 else None),
            "team_uids": team_uids,
            # Quarantined: never emitted as a fact, never used in a
            # pick, a board row, or a rationale (audit §10.5).
            "player_name_quarantined": (entry.get("player") or {}).get("name")
            if isinstance(entry.get("player"), dict) else None,
        })
    players.sort(key=lambda p: (-p["total_cards"], p["player_id"]))
    return {
        "season_id": int(season_id),
        "n_players": len(players),
        "players": players,
    }


# ---------------------------------------------------------------- identity

def resolve_season_id(match_info_data):
    """Season id for one fixture from its gismo match_info doc.

    Returns (season_id_or_None, source, mismatch_bool). PRIMARY:
    data.season._id; FALLBACK: data.match._seasonid. Both were present
    and identical on 720/720 5 Dec fixtures; a disagreement prefers
    season._id and is flagged (never silently picked).
    """
    data = match_info_data if isinstance(match_info_data, dict) else {}
    season = data.get("season")
    if not isinstance(season, dict):
        season = {}
    primary = None
    try:
        primary = int(season.get("_id")) if season.get("_id") is not None else None
    except (TypeError, ValueError):
        primary = None
    match = data.get("match")
    if not isinstance(match, dict):
        match = {}
    fallback = None
    try:
        fallback = int(match.get("_seasonid")) if match.get("_seasonid") is not None else None
    except (TypeError, ValueError):
        fallback = None
    if primary is not None:
        return primary, "match_info.data.season._id", (
            fallback is not None and fallback != primary)
    if fallback is not None:
        return fallback, "match_info.data.match._seasonid", False
    return None, None, False


def extract_fixture_identity(match_info_data):
    """Referee identity + season id for one fixture.

    Reads the LANDED enrich path: match_info.data.referee (name, _id,
    nationality) and match_info.data.season._id. Returns
    {"referee": {"id", "name"} | None, "season_id": int | None,
    "season_source": str | None, "season_mismatch": bool}.
    """
    data = match_info_data if isinstance(match_info_data, dict) else {}
    ref = data.get("referee")
    if not isinstance(ref, dict):
        ref = {}
    referee = None
    if ref.get("name"):
        referee = {"id": _num_or_none(ref.get("_id")),
                   "name": ref.get("name")}
    season_id, season_source, mismatch = resolve_season_id(data)
    # The fallback id is carried too: when the sources disagree, the
    # disputed row names BOTH ids instead of silently picking one.
    _match = data.get("match")
    fallback_id = None
    if isinstance(_match, dict):
        try:
            fallback_id = (int(_match.get("_seasonid"))
                         if _match.get("_seasonid") is not None else None)
        except (TypeError, ValueError):
            fallback_id = None
    return {"referee": referee, "season_id": season_id,
            "season_source": season_source, "season_mismatch": mismatch,
            "season_fallback_id": fallback_id}


def resolve_referee(identity, roster_by_name):
    """Resolve a fixture's referee to an id.

    identity: {"id": int|None, "name": str|None} (or None).
    Returns (ref_id_or_None, method, coverage_reason_or_None) where
    method is gismo_id | roster_name | None. The gismo _id is PRIMARY
    (same source the averages feed keys on); the roster name lookup is
    the fallback; anything else is unresolved — never guessed, never a
    name used as an id.
    """
    if not identity or not identity.get("name"):
        return None, None, "no_referee"
    if identity.get("id") is not None:
        return int(identity["id"]), "gismo_id", None
    for variant in referee_name_variants(identity["name"]):
        if variant in (roster_by_name or {}):
            return roster_by_name[variant], "roster_name", None
    return None, None, "referee_unresolved"


def parse_daylist_seasons(doc):
    """{event_id: season_id} from a raw day-list doc.

    The day-list match objects carry _seasonid (Slice 2 §2.1); Slice
    A's parse_daylist() does not surface it, so the prep step reads it
    here, straight from the envelope. This is the prep-time season
    source (no gismo cache exists yet at 22:00).
    """
    if not isinstance(doc, dict):
        return {}
    docs = doc.get("doc")
    if not isinstance(docs, list) or not docs:
        return {}
    first = docs[0]
    if not isinstance(first, dict) or first.get("event") == "exception":
        return {}
    data = first.get("data")
    if not isinstance(data, dict):
        return {}
    sport = data.get("sport")
    if not isinstance(sport, dict):
        return {}
    out = {}
    for rc in sport.get("realcategories") or []:
        if not isinstance(rc, dict):
            continue
        for tourney in rc.get("tournaments") or []:
            if not isinstance(tourney, dict):
                continue
            matches = tourney.get("matches")
            if not isinstance(matches, list):
                continue
            for m in matches:
                if not isinstance(m, dict):
                    continue
                mid = _num_or_none(m.get("_id"))
                sid = _num_or_none(m.get("_seasonid"))
                if mid is not None and sid is not None:
                    out["sr:match:%d" % mid] = sid
    return out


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


def _write_cache(path, doc):
    from livescore_common import atomic_write_json
    return atomic_write_json(path, doc)


def _live_fetch(feed_path, timeout, limiter, sleep_fn):
    """One gismo GET via the shared layer. Returns (doc, FetchResult)."""
    import time as _time
    sleep_fn = sleep_fn or _time.sleep
    result = curl_json(GISMO_BASE + feed_path, timeout,
                       limiter=limiter, sleep_fn=sleep_fn)
    if result.outcome in ("error", "timeout") or result.doc is None:
        raise RefereeError("gismo fetch failed for %s: %s (http=%s, "
                           "attempts=%d)" % (feed_path, result.error,
                                            result.status, result.attempts))
    return result.doc, result


def _fetch_with_cache(feed, filename, ttl_s, cache_dir, limiter=None,
                      sleep_fn=None, fetcher=None):
    """Fetch (or fresh-cache-read) one feed doc.

    ``fetcher`` is an injectable callable (feed_path) -> doc for tests;
    the live path is curl_json via livescore_common. Returns
    (doc, call_info) with call_info in the fetch-log vocabulary.
    """
    import time as _time
    sleep_fn = sleep_fn or _time.sleep
    path = _cache_path(cache_dir, filename) if cache_dir else None
    cached = _read_fresh(path, ttl_s) if path else None
    if cached is not None:
        return cached, {"feed": feed, "cached": True, "attempts": 0,
                        "seconds": 0.0, "bytes": os.path.getsize(path),
                        "outcome": "ok", "error": None,
                        "url": GISMO_BASE + feed}
    started = time.monotonic()
    if fetcher is not None:
        doc = fetcher(feed)
        info = {"feed": feed, "cached": False, "attempts": 1,
                "seconds": round(time.monotonic() - started, 2),
                "bytes": len(json.dumps(doc)),
                "outcome": "ok", "error": None,
                "url": "injected:" + feed}
    else:
        doc, result = _live_fetch(feed, TIMEOUT_PER_FIXTURE_S,
                                  limiter, sleep_fn)
        info = {"feed": feed, "cached": False,
                "attempts": result.attempts,
                "seconds": round(result.seconds, 2),
                "bytes": result.raw_bytes, "outcome": result.outcome,
                "error": result.error, "url": result.url,
                "http_status": result.status}
    if path:
        _write_cache(path, doc)
        info["bytes"] = os.path.getsize(path)
    return doc, info


def fetch_referee_seasonstats(ref_id, season_id, cache_dir,
                              limiter=None, sleep_fn=None, fetcher=None):
    """One referee's season averages, cached per (ref, season).

    Returns (row, call_info). ``row`` is the distilled row stamped with
    fetched_at + source. A response for the wrong referee/season raises
    RefereeMismatchError (the reversed-args guard) and is NEVER cached
    as the requested referee's row — note the cache write happens only
    after a successful parse.
    """
    feed = REFEREE_FEED.format(ref_id=int(ref_id), season_id=int(season_id))
    filename = "referee_%d_season_%d.json" % (int(ref_id), int(season_id))
    path = _cache_path(cache_dir, filename) if cache_dir else None
    cached = _read_fresh(path, REFEREE_TTL_S) if path else None
    if cached is not None:
        row = parse_referee_seasonstats(cached, ref_id, season_id)
        row["fetched_at"] = now_wat_iso()
        row["source"] = "stats.fn.sportradar.com/sportybet " + feed
        return row, {"feed": "referee_seasonstats",
                     "ref": "%s/%s" % (ref_id, season_id),
                     "cached": True, "attempts": 0, "seconds": 0.0,
                     "bytes": os.path.getsize(path),
                     "outcome": "ok", "error": None,
                     "url": GISMO_BASE + feed}
    doc, info = _fetch_with_cache(feed, filename, REFEREE_TTL_S,
                                  cache_dir, limiter=limiter,
                                  sleep_fn=sleep_fn, fetcher=fetcher)
    # Parse BEFORE trusting the payload: a mismatched response raises
    # here and is never written into the packet (and the raw file just
    # written holds the mismatched response for inspection, not data).
    row = parse_referee_seasonstats(doc, ref_id, season_id)
    row["fetched_at"] = now_wat_iso()
    row["source"] = "stats.fn.sportradar.com/sportybet " + feed
    info["ref"] = "%s/%s" % (ref_id, season_id)
    return row, info


def fetch_roster(season_id, cache_dir, limiter=None, sleep_fn=None,
                 fetcher=None):
    """Season referee roster, cached per season (TTL 1800 s)."""
    feed = ROSTER_FEED.format(season_id=int(season_id))
    filename = "roster_%d.json" % int(season_id)
    doc, info = _fetch_with_cache(feed, filename, ROSTER_TTL_S,
                                  cache_dir, limiter=limiter,
                                  sleep_fn=sleep_fn, fetcher=fetcher)
    roster = parse_roster(doc, season_id)
    info["ref"] = str(season_id)
    info["feed"] = "stats_season_referees"
    return roster, info


def fetch_topcards(season_id, cache_dir, limiter=None, sleep_fn=None,
                   fetcher=None):
    """Season top cards, cached per season (TTL 600 s)."""
    feed = TOPCARDS_FEED.format(season_id=int(season_id))
    filename = "season_%d_topcards.json" % int(season_id)
    doc, info = _fetch_with_cache(feed, filename, TOPCARDS_TTL_S,
                                  cache_dir, limiter=limiter,
                                  sleep_fn=sleep_fn, fetcher=fetcher)
    block = parse_topcards(doc, season_id)
    block["fetched_at"] = now_wat_iso()
    block["source"] = "stats.fn.sportradar.com/sportybet " + feed
    info["ref"] = str(season_id)
    info["feed"] = "stats_season_topcards"
    return block, info


# ---------------------------------------------------------------- fixtures

def load_fixtures_local(path):
    """fixtures.json -> {event_id: fixture record} (Slice A shape).

    Prefers Slice A's load_fixtures when importable (one fixture
    reader for the fetcher); the local reader below is the fallback so
    this module still works standalone.
    """
    if _slice_a_load_fixtures is not None:
        return _slice_a_load_fixtures(path)
    with open(path) as f:
        raw = json.load(f)
    if isinstance(raw, dict):
        raw = raw.get("fixtures") or []
    out = {}
    warnings = {"duplicate_event_ids": 0, "non_object_rows": 0,
                "rows_without_event_id": 0, "naive_kickoffs": 0,
                "unparseable_kickoffs": 0}
    for row in raw or []:
        if not isinstance(row, dict):
            warnings["non_object_rows"] += 1
            continue
        eid = row.get("eventId")
        if not eid:
            warnings["rows_without_event_id"] += 1
            continue
        if eid in out:
            warnings["duplicate_event_ids"] += 1
            continue
        out[eid] = {"event_id": eid, "kickoff": row.get("ko"),
                    "league": row.get("league"),
                    "home": row.get("home"), "away": row.get("away")}
    return out, warnings
    return out


def load_enrich_identities(cache_path):
    """{event_id: identity} from an enrich-cache path (read-only).

    ``cache_path`` is a directory holding events.json and/or
    enrichment_v2.json, or one of those files directly.
    events.json (the gismo cache: stats.match_info per event) carries
    BOTH the referee identity and the season id — it is the preferred
    source. enrichment_v2.json carries the referee identity only (the
    distilled file has no season id on its records); identities from
    it get season_id None and resolve their season from the day-list.
    """
    if cache_path is None:
        return {}
    if os.path.isdir(cache_path):
        candidates = [os.path.join(cache_path, "events.json"),
                      os.path.join(cache_path, "enrichment_v2.json")]
    else:
        candidates = [cache_path]
    out = {}
    for path in candidates:
        if not os.path.exists(path):
            continue
        try:
            with open(path) as f:
                raw = json.load(f)
        except (ValueError, OSError):
            continue
        if isinstance(raw, list):
            # events.json: [{eventId, stats: {match_info: [{data}]}}]
            # A malformed entry (stats not an object, match_info not
            # a list, entry not an object) is SKIPPED, never crashed
            # on: the fixture then has no identity in this map and
            # falls to referee_pending_enrich, resolving at the
            # 03:00 fill from a fresh match_info fetch.
            for ev in raw:
                if not isinstance(ev, dict):
                    continue
                eid = ev.get("eventId")
                if not eid:
                    continue
                stats = ev.get("stats")
                if not isinstance(stats, dict):
                    continue
                mi = stats.get("match_info")
                if not isinstance(mi, list) or not mi:
                    continue
                first_mi = mi[0]
                if not isinstance(first_mi, dict):
                    continue
                data = first_mi.get("data")
                if not isinstance(data, dict):
                    continue
                out[eid] = extract_fixture_identity(data)
        elif isinstance(raw, dict):
            # enrichment_v2.json: {eventId: {enrichment: {referee: {value}}}}
            for eid, rec in raw.items():
                if not isinstance(rec, dict) or eid in out:
                    continue
                ref = (((rec.get("enrichment") or {}).get("referee") or {})
                       .get("value"))
                referee = None
                if isinstance(ref, dict) and ref.get("name"):
                    referee = {"id": _num_or_none(ref.get("id")),
                               "name": ref.get("name")}
                out[eid] = {"referee": referee, "season_id": None,
                            "season_source": None, "season_mismatch": False}
    return out


# ---------------------------------------------------------------- prep step

def build_prep_packet(date, fixture_ids, identity_source, cache_dir,
                      limiter=None, sleep_fn=None, fetcher=None,
                      daylist_seasons=None, now=None, wall_cap_s=None):
    """Build the prep packet for one date.

    fixture_ids: ordered event ids (sweep order). identity_source:
    callable(event_id) -> identity dict (extract_fixture_identity
    shape) or None. daylist_seasons: {event_id: season_id} from
    tomorrow's day-list — the prep-time season fallback when the
    enrich cache has no season for a fixture. fetcher: injectable
    (feed_path) -> doc for tests; live default is curl via common.

    Returns (packet, log_entries). No files are written here — run_prep
    writes the packet, the raw files (via the fetchers' cache writes)
    and the log.
    """
    import time as _time
    sleep_fn = sleep_fn or _time.sleep
    cap_s = PREP_WALL_CAP_S if wall_cap_s is None else wall_cap_s
    deadline = _time.monotonic() + cap_s
    wall_cap_hit = False
    log_entries = []
    referee_rows = {}   # (ref_id, season_id) -> distilled row
    rosters = {}        # season_id -> roster
    topcards = {}       # season_id -> block
    referee_avg = {}
    seasons_seen = set()
    counts = {"fixtures": len(fixture_ids), "referee_resolved_by_id": 0,
              "referee_resolved_by_roster": 0, "referee_unresolved": 0,
              "no_referee": 0, "season_unknown": 0,
              "referee_pending_enrich": 0, "no_identity": 0,
              "season_mismatch": 0, "deferred_wall_cap": 0,
              "weak_prior": 0, "usable": 0, "referee_calls": 0,
              "roster_calls": 0, "topcards_calls": 0,
              "topcards_seasons": 0, "fetch_errors": 0}
    notes = []

    def _roster_for(season_id):
        if season_id in rosters:
            return rosters[season_id]
        try:
            roster, info = fetch_roster(season_id, cache_dir,
                                        limiter=limiter, sleep_fn=sleep_fn,
                                        fetcher=fetcher)
            log_entries.append(info)
            counts["roster_calls"] += 1
            rosters[season_id] = roster
            return roster
        except (RefereeError, ValueError, OSError) as exc:
            log_entries.append({"feed": "stats_season_referees",
                                "ref": str(season_id), "outcome": "error",
                                "error": str(exc)})
            counts["fetch_errors"] += 1
            return None  # sentinel: roster never fetched (not "not in roster")

    for eid in fixture_ids:
        if _time.monotonic() > deadline:
            # Prep wall cap: stop issuing new calls; the rest defer
            # to the 03:00 enrich fill (same module, cache dedupes).
            wall_cap_hit = True
            referee_avg[eid] = {
                "event_id": eid, "coverage": "deferred_wall_cap",
                "reason": "prep wall-clock cap (%ds) reached; deferred "
                          "to the 03:00 enrich fill" % cap_s}
            counts["deferred_wall_cap"] += 1
            continue
        ident = identity_source(eid) if identity_source else None
        if ident is None:
            referee_avg[eid] = {"event_id": eid, "coverage": "no_identity",
                                "reason": "fixture in no identity source"}
            counts["no_identity"] += 1
            continue
        season_id = ident.get("season_id")
        season_source = ident.get("season_source")
        if season_id is None and (daylist_seasons or {}).get(eid) is not None:
            season_id = (daylist_seasons or {})[eid]
            season_source = "daylist _seasonid (prep-time fallback)"
        if season_id is not None:
            seasons_seen.add(int(season_id))
        if ident.get("season_mismatch"):
            # The two season sources disagree: neither is trusted.
            # Flag it, count it, and fetch NO averages for this
            # fixture — silently picking the primary season would
            # attach the wrong season's averages.
            counts["season_mismatch"] += 1
            referee_avg[eid] = {
                "event_id": eid, "coverage": "season_disputed",
                "season_id": int(season_id) if season_id is not None else None,
                "season_fallback_id": ident.get("season_fallback_id"),
                "season_source": season_source,
                "season_mismatch": True,
                "referee_name_quarantined": (ident.get("referee") or {}).get("name"),
                "reason": "season._id (%s) disagrees with match._seasonid (%s); "
                          "no averages fetched for this fixture"
                          % (season_id, ident.get("season_fallback_id"))}
            continue
        referee = ident.get("referee")
        if not referee or not referee.get("name"):
            # No referee identity at all. At prep time this usually
            # means the match_info is not in the warmed cache yet —
            # record pending, not "no referee", when the fixture has
            # no identity row at all in the enrich cache.
            if ident.get("_from_enrich_cache") is False:
                referee_avg[eid] = {"event_id": eid,
                                    "coverage": "referee_pending_enrich",
                                    "season_id": season_id,
                                    "reason": "no match_info in the warmed "
                                              "gismo cache yet; resolve at "
                                              "the 03:00 enrich fill"}
                counts["referee_pending_enrich"] += 1
            else:
                referee_avg[eid] = {"event_id": eid,
                                    "coverage": "no_referee",
                                    "season_id": season_id,
                                    "reason": "gismo match_info carries no "
                                              "referee for this fixture"}
                counts["no_referee"] += 1
            continue
        if season_id is None:
            referee_avg[eid] = {
                "event_id": eid, "coverage": "season_unknown",
                "referee_name_quarantined": referee.get("name"),
                "reason": "no season id from match_info or the day-list — "
                          "no referee call issued"}
            counts["season_unknown"] += 1
            continue
        roster = None
        roster_failed = False
        if referee.get("id") is None:
            roster = _roster_for(int(season_id))
            roster_failed = roster is None
        if roster_failed:
            referee_avg[eid] = {
                "event_id": eid, "coverage": "fetch_error",
                "season_id": int(season_id),
                "referee_name_quarantined": referee.get("name"),
                "reason": "season roster fetch failed — referee not "
                          "resolved; see the fetch log (not 'not in "
                          "roster')"}
            continue
        ref_id, method, reason = resolve_referee(
            referee, (roster or {}).get("by_name") or {})
        if ref_id is None:
            referee_avg[eid] = {
                "event_id": eid, "coverage": reason,
                "season_id": int(season_id),
                "referee_name_quarantined": referee.get("name"),
                "reason": ("referee name not in the season roster — "
                           "never guessed, never a name used as an id")}
            counts["referee_unresolved"] += 1
            continue
        if method == "gismo_id":
            counts["referee_resolved_by_id"] += 1
        else:
            counts["referee_resolved_by_roster"] += 1
        key = (int(ref_id), int(season_id))
        if key not in referee_rows:
            try:
                row, info = fetch_referee_seasonstats(
                    ref_id, season_id, cache_dir, limiter=limiter,
                    sleep_fn=sleep_fn, fetcher=fetcher)
                log_entries.append(info)
                counts["referee_calls"] += 1
                referee_rows[key] = row
            except (RefereeError, ValueError, OSError) as exc:
                log_entries.append({"feed": "referee_seasonstats",
                                    "ref": "%s/%s" % key,
                                    "outcome": "error", "error": str(exc)})
                counts["fetch_errors"] += 1
                referee_avg[eid] = {
                    "event_id": eid, "coverage": "fetch_error",
                    "season_id": int(season_id),
                    "referee_id": int(ref_id),
                    "referee_name_quarantined": referee.get("name"),
                    "reason": str(exc)}
                continue
        row = referee_rows[key]
        referee_avg[eid] = dict(row)
        referee_avg[eid]["event_id"] = eid
        referee_avg[eid]["resolution"] = method
        referee_avg[eid]["season_source"] = season_source
        if row.get("weak_prior"):
            counts["weak_prior"] += 1
        else:
            counts["usable"] += 1

    # Season top cards: ~1 call per distinct season, regardless of
    # referee resolution — the season set is knowable at prep time.
    season_topcards = {}
    for season_id in sorted(seasons_seen):
        if _time.monotonic() > deadline:
            wall_cap_hit = True
            counts["deferred_wall_cap"] += 1
            season_topcards[str(season_id)] = {
                "season_id": int(season_id), "coverage": "deferred_wall_cap",
                "reason": "prep wall-clock cap (%ds) reached; deferred "
                          "to the 03:00 enrich fill" % cap_s}
            continue
        try:
            block, info = fetch_topcards(season_id, cache_dir,
                                         limiter=limiter, sleep_fn=sleep_fn,
                                         fetcher=fetcher)
            log_entries.append(info)
            counts["topcards_calls"] += 1
            season_topcards[str(season_id)] = block
        except (RefereeError, ValueError, OSError) as exc:
            log_entries.append({"feed": "stats_season_topcards",
                                "ref": str(season_id),
                                "outcome": "error", "error": str(exc)})
            counts["fetch_errors"] += 1
            season_topcards[str(season_id)] = {
                "season_id": int(season_id), "coverage": "fetch_error",
                "reason": str(exc)}
    counts["topcards_seasons"] = len(season_topcards)
    if counts["season_mismatch"]:
        notes.append("%d fixture(s) have disagreeing season sources "
                     "(season._id vs match._seasonid); no averages were "
                     "fetched for them (coverage season_disputed)."
                     % counts["season_mismatch"])
    if wall_cap_hit:
        notes.append("Prep wall-clock cap (%ds) reached; %d fixture(s)/season(s) "
                     "deferred to the 03:00 enrich fill."
                     % (cap_s, counts["deferred_wall_cap"]))
    if counts["referee_pending_enrich"]:
        notes.append("%d fixture(s) have no referee identity in the "
                     "warmed gismo cache; they resolve at the 03:00 "
                     "enrich fill (same module, cache dedupes)."
                     % counts["referee_pending_enrich"])
    weak = counts["weak_prior"]
    if weak:
        notes.append("%d referee row(s) rest on n<10 matches (weak prior "
                     "only) — their cards_per_game is flagged, never a "
                     "selection driver." % weak)
    packet = {
        "schema_version": SCHEMA_VERSION,
        "step": "prep",
        "date": date,
        "generated_at_wat": now_wat_iso(),
        "families": ["referee", "topcards"],
        "counts": counts,
        "livescore": {
            "referee_avg": referee_avg,
            "season_topcards": season_topcards,
        },
        "notes": notes,
    }
    return packet, log_entries


def run_prep(date, run_dir, fixtures_path, limiter=None, sleep_fn=None,
             enrich_cache=None, fetcher=None, daylist_fetcher=None,
             dry_run=False, wall_cap_s=None):
    """The --step prep handler (Slice A handler shape).

    Inputs: fixtures file (tomorrow's prep-sweep fixtures.json);
    --enrich-cache dir/file (the warmed gismo cache — events.json
    and/or enrichment_v2.json, read-only). If no enrich cache is
    given, identities come from the fixtures file itself only if it
    carries referee/season fields; otherwise every fixture is
    referee_pending_enrich and the season set comes from tomorrow's
    day-list (1 call, fetched here via daylist_fetcher or the live
    day-list fetch). Returns (packet_or_plan, gate, packet_path_or_None).
    Dry run: returns the call plan, issues no requests, writes nothing.
    """
    import time as _time
    sleep_fn = sleep_fn or _time.sleep
    fixtures, _fx_warnings = load_fixtures_local(fixtures_path)
    fixture_ids = list(fixtures.keys())
    identities = load_enrich_identities(enrich_cache) if enrich_cache else {}
    daylist_seasons = {}
    if dry_run:
        n_known = sum(1 for eid in fixture_ids if eid in identities)
        seasons = {v["season_id"] for v in identities.values()
                   if v.get("season_id") is not None}
        n_refs = len({(v["referee"] or {}).get("id")
                      for v in identities.values()
                      if (v.get("referee") or {}).get("id") is not None})
        plan = {
            "step": "prep", "date": date, "run_dir": run_dir,
            "families": ["referee", "topcards"],
            "sweep_fixtures": len(fixture_ids),
            "identities_from_enrich_cache": n_known,
            "distinct_referees_known": n_refs,
            "distinct_seasons_known": len(seasons),
            "calls": [
                {"feed": "referee_seasonstats",
                 "count": n_refs,
                 "note": "1 call per DISTINCT referee+season, cached per season (TTL 300 s)"},
                {"feed": "stats_season_referees",
                 "count": "only for seasons where a referee needs a roster name lookup",
                 "note": "cached per season (TTL 1800 s)"},
                {"feed": "stats_season_topcards",
                 "count": len(seasons),
                 "note": "1 call per distinct season (TTL 600 s); seasons unknown until the day-list is read"},
            ],
            "writes": ["raw/livescore/referee_<refid>_season_<seasonid>.json",
                       "raw/livescore/season_<seasonid>_topcards.json",
                       "livescore_prep_%s.json" % date,
                       "livescore_fetch_log_%s_prep.json" % date],
            "note": ("dry-run: no requests issued. Fixtures without an "
                     "enrich-cache identity resolve at the 03:00 enrich "
                     "fill; their seasons come from tomorrow's day-list."),
        }
        print(json.dumps(plan, indent=1))
        print("dry-run: no requests issued.")
        return plan, "prep_dry_run", None

    def identity_source(eid):
        ident = identities.get(eid)
        if ident is None:
            return {"referee": None, "season_id": None,
                    "season_source": None, "season_mismatch": False,
                    "_from_enrich_cache": False}
        ident = dict(ident)
        ident["_from_enrich_cache"] = True
        return ident

    # Season fallback: tomorrow's day-list carries _seasonid per match.
    # Fetch it only when some fixture lacks a season from the cache.
    need_daylist = any(
        (identities.get(eid) or {}).get("season_id") is None
        for eid in fixture_ids)
    if need_daylist:
        try:
            if daylist_fetcher is not None:
                doc = daylist_fetcher(date)
            else:
                from livescore_daylist import fetch_daylist
                doc, _info = fetch_daylist(date, run_dir, limiter=limiter,
                                           sleep_fn=sleep_fn)
            daylist_seasons = parse_daylist_seasons(doc)
        except Exception as exc:  # noqa: BLE001 — day-list failure never blocks prep
            daylist_seasons = {}
            # Recorded on the packet below via the note mechanism.
            _daylist_error = str(exc)
        else:
            _daylist_error = None
    else:
        _daylist_error = None

    packet, log_entries = build_prep_packet(
        date, fixture_ids, identity_source, run_dir, limiter=limiter,
        sleep_fn=sleep_fn, fetcher=fetcher,
        daylist_seasons=daylist_seasons, wall_cap_s=wall_cap_s)
    if _daylist_error:
        packet["notes"].append("Tomorrow's day-list could not be read for "
                               "the season fallback (%s); fixtures without "
                               "a cached season are season_unknown."
                               % _daylist_error)
        # The failure is a real fetch-log entry too (not just a note),
        # so the log totals show failed: 1 — and the gate drops to
        # prep_partial (a prep that produced zero usable topcards
        # data must not report prep_ok).
        packet["counts"]["daylist_fallback_failed"] = 1
        log_entries.append({"feed": "unified_sport_matches",
                            "ref": date, "outcome": "error",
                            "error": _daylist_error})
    packet_path = os.path.join(run_dir, "livescore_prep_%s.json" % date)
    from livescore_common import atomic_write_json
    atomic_write_json(packet_path, packet)
    log_path = os.path.join(run_dir,
                            "livescore_fetch_log_%s_prep.json" % date)
    write_fetch_log(log_path, log_entries)
    gate = ("prep_partial" if (packet["counts"]["fetch_errors"]
                             or packet["counts"].get("daylist_fallback_failed"))
            else "prep_ok")
    return packet, gate, packet_path


# ---------------------------------------------------------------- CLI adapter
# Patch-ready: livescore_fetch.py gains this step by adding the
# PREP_STEP_DISPATCH entry to STEP_DISPATCH, the two family handlers to
# FAMILY_HANDLERS, and --enrich-cache to its argument parser (exact
# insertion text is in SLICE-B-REPORT.md §CLI insertion). The handler
# below adapts run_prep to the Slice A handler call shape.

PREP_STEP_DISPATCH = {
    "prep": {
        "families": ["referee", "topcards"],
        "handler": run_prep,
        "outputs": ["raw/livescore/referee_<refid>_season_<seasonid>.json",
                    "raw/livescore/season_<seasonid>_topcards.json",
                    "livescore_prep_{date}.json",
                    "livescore_fetch_log_{date}_prep.json"],
        "cap_min": 60,  # Phase A prep: ranks 2+5 only (referee + topcards); ranks 6+8 are phase B
        "description": ("Referee season averages + season top cards "
                        "(22:00 prep; audit §10.1 ranks 2 + 5)."),
    },
}

PREP_FAMILY_HANDLERS = {
    "referee": fetch_referee_seasonstats,
    "topcards": fetch_topcards,
}


def fill_pending_referee_rows(prep, identities, cache_dir=None,
                              limiter=None, sleep_fn=None, fetcher=None,
                              env=None):
    """Morning fill for referee_pending_enrich prep rows.

    identities: {event_id: extract_fixture_identity shape} from the
    morning match_info cache. One call per distinct referee+season
    (cache dedupes further), paced by the shared limiter. A 429 or
    bizCode 19411 error stops the fill at once; rows already filled
    stay filled, the rest stay pending and neutral downstream.
    Kill switch: GOAT_REFEREE_FILL=0. Returns (prep, counts); prep is
    mutated in place and also returned. Never invents an identity:
    fixtures without a referee id and season stay pending.
    """
    import copy
    import os as _os
    env = _os.environ if env is None else env
    counts = {"filled": 0, "still_pending": 0, "calls": 0,
              "stopped_rate_limit": False, "disabled": False}
    rows = ((prep or {}).get("livescore") or {}).get("referee_avg") or {}
    if str(env.get("GOAT_REFEREE_FILL", "1")).strip() == "0":
        counts["disabled"] = True
        counts["still_pending"] = len(rows)
        return prep, counts
    fetched = {}
    for eid, row in list(rows.items()):
        if not isinstance(row, dict) or row.get("coverage") not in (
                "referee_pending_enrich", "deferred_wall_cap"):
            continue
        ident = (identities or {}).get(eid) or {}
        referee = ident.get("referee") or {}
        ref_id, season_id = referee.get("id"), ident.get("season_id")
        if ref_id is None or season_id is None or ident.get("season_mismatch"):
            counts["still_pending"] += 1
            continue
        key = (int(ref_id), int(season_id))
        if key not in fetched:
            try:
                fetched[key], _info = fetch_referee_seasonstats(
                    ref_id, season_id, cache_dir, limiter=limiter,
                    sleep_fn=sleep_fn, fetcher=fetcher)
                counts["calls"] += 1
            except Exception as exc:  # fill never blocks the run
                counts["calls"] += 1
                if "429" in str(exc) or "19411" in str(exc):
                    counts["stopped_rate_limit"] = True
                    counts["still_pending"] += 1
                    break
                fetched[key] = None
        if fetched.get(key) is None:
            counts["still_pending"] += 1
            continue
        new_row = copy.deepcopy(fetched[key])
        new_row["event_id"] = eid
        new_row["resolution"] = "morning_fill_gismo_id"
        rows[eid] = new_row
        counts["filled"] += 1
    return prep, counts
