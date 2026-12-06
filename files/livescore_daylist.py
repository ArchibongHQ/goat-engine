#!/usr/bin/env python3
"""Day-list fetch + diff + re-check (Slice A of the livescore fetcher).

Design: LIVESCORE-REA-AUDIT.md §8 (cross-check design, verdict
vocabulary, timetable fit), §10.3 (rate pacing, failure handling),
§11.1 (script proposal: CLI, outputs, caching).

Pipeline (audit §8.1, steps C1–C6):
  C1  Sweep first (authoritative fixture list) — read from --fixtures.
  C2  One day-list call: unified_sport_matches/1/<WAT-date>/0, Africa:Lagos.
  C3  Diff vs fixtures.json by sr:match: id + kickoff instant. NEVER by
      team/league name ("Premier League" labels 39 fixtures on 5 Dec,
      only 7 of them England's PL) and never by the SSR date label.
  C4  One read-only SportyBet event GET per livescore-only id.
  C5  Sweep-only ids recorded, no re-check call (sweep is authoritative).
  C6  Gate: pass | diff_flagged | daylist_failed_proceed.

Verdict vocabulary — exactly one verdict per CHECKED livescore-only id:
  sweep_miss_bookable, sweep_miss_next_day_wat_fixture, not_offered,
  event_check_rate_limited, event_check_failed.
Ids beyond the re-check cap (20/run) are NOT given a verdict; they go
in the separate ``queued_to_midday`` list with status queued_to_midday.

Kickoff for the next-day verdict comes from the DAY-LIST kickoff
instant (uts), which is the authoritative WAT-day boundary source.
The event payload's estimateStartTime (epoch ms, when present) is
recorded as a cross-check and a mismatch is noted — it never changes
the verdict, because the endpoint was 19411-gated at build time and
its kickoff field could not be verified live against a 10000 payload.

FAILURE FALLBACK (hard rule): if the day-list call fails after
retries, the diff file is written with daylist_call.status=failed and
EMPTY diff lists, the gate is daylist_failed_proceed, and the run
exits 0. The cross-check NEVER blocks the board and NEVER fails the run.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from livescore_common import (
    BIZ_NOT_OFFERED, BIZ_OK, BIZ_RATE_LIMITED, DAYLIST_TTL_S,
    CROSSCHECK_WALL_CAP_S, GISMO_BASE, MIDDAY_RECHECK_CAP,
    MIDDAY_WALL_CAP_S, RECHECK_CAP, TIMEOUT_DAYLIST_S,
    TIMEOUT_EVENT_RECHECK_S,
    RateLimiter, biz_code_of, curl_json, daylist_cache_path,
    fetch_sportybet_event, load_cached_daylist, now_wat_iso,
    uts_to_wat_iso, wat_day_bounds, write_fetch_log, WAT,
    atomic_write_json,
)

DAYLIST_FEED = "unified_sport_matches/1/{date}/0"

VERDICTS = (
    "sweep_miss_bookable",
    "sweep_miss_next_day_wat_fixture",
    "not_offered",
    "event_check_rate_limited",
    "event_check_failed",
)

SCHEMA_VERSION = 1


class DaylistError(Exception):
    """The day-list call returned no usable payload."""


# ---------------------------------------------------------------- parsing

def _status_name(status):
    """Status is a dict {'name': ...} in most rows, but the saved
    evidence shows it can also be a plain string or null — handle all
    three instead of assuming the dict shape."""
    if isinstance(status, dict):
        return status.get("name")
    if isinstance(status, str):
        return status
    return None


def _num_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _dict_field(container, key, what):
    """container[key] as a dict: missing/None -> {}; wrong type -> DaylistError.

    A wrong-typed container is a feed regression, not an empty day — it
    fails loudly (daylist_failed_proceed; the board proceeds on the
    sweep alone) instead of crashing the step with AttributeError.
    """
    value = container.get(key)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise DaylistError("%s: field %r is %s, not an object"
                           % (what, key, type(value).__name__))
    return value


def _list_field(container, key, what):
    """container[key] as a list: missing/None -> []; wrong type -> DaylistError.

    A dict where a list belongs is a regression, not an empty day: a
    dict iterates its keys, and each key would be silently skipped as a
    non-dict row — the feed would look empty when it is not.
    """
    value = container.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        raise DaylistError("%s: field %r is %s, not a list"
                           % (what, key, type(value).__name__))
    return value


def parse_daylist(doc):
    """Flatten the day-list envelope into one record per match.

    Envelope (proven by g02_daylist_lagos.json, 1,113 matches):
    doc[0].data.sport.realcategories[].tournaments[].matches[].
    A doc whose first entry is event == "exception" (the sh.fn 403
    shape) raises DaylistError — it is an error, not an empty day.
    An envelope with zero matches is a VALID empty answer (the caller
    records empty_no_coverage); it is not an exception.
    Every nested container is type-checked: a wrong-typed container is
    a feed regression and raises DaylistError (never an AttributeError
    that aborts the step with no diff file).
    """
    if not isinstance(doc, dict):
        raise DaylistError("day-list envelope is not an object")
    docs = doc.get("doc")
    if not isinstance(docs, list) or not docs:
        raise DaylistError("day-list envelope has no doc entries")
    first = docs[0]
    if not isinstance(first, dict):
        raise DaylistError("first doc entry is not an object")
    if first.get("event") == "exception":
        data = _dict_field(first, "data", "day-list exception entry")
        raise DaylistError("day-list exception: %s (code %s)"
                           % (data.get("message"), data.get("code")))
    sport = _dict_field(_dict_field(first, "data", "day-list"),
                        "sport", "day-list")
    out = []
    for rc in _list_field(sport, "realcategories", "day-list sport"):
        if not isinstance(rc, dict):
            raise DaylistError("day-list realcategory is not an object")
        cc = _dict_field(rc, "cc", "day-list realcategory")
        country = cc.get("name") or rc.get("name")
        for tourney in _list_field(rc, "tournaments", "day-list realcategory"):
            if not isinstance(tourney, dict):
                raise DaylistError("day-list tournament is not an object")
            for m in _list_field(tourney, "matches", "day-list tournament"):
                if not isinstance(m, dict):
                    continue
                mid = _num_or_none(m.get("_id"))
                if mid is None:
                    continue
                # Kickoff lives in _dt for _doctype "soccer" matches and
                # in "time" for _doctype "generic" matches (the 716
                # lower-league rows in the 5 Dec file) — same shape
                # {time, date, tz, tzoffset, uts}. Reading only _dt
                # drops the kickoff for 716/1,113 matches, including
                # 401 of the 720 sweep-overlapping ones. Verified
                # against fixtures.json (e.g. sr:match:77234936:
                # time.uts 1796475600 == ko 14:00 WAT Dec 5).
                dt = m.get("_dt") or m.get("time") or {}
                if not isinstance(dt, dict):
                    raise DaylistError("day-list match %d: _dt/time is %s, "
                                       "not an object"
                                       % (mid, type(dt).__name__))
                uts = _num_or_none(dt.get("uts"))
                timeinfo = _dict_field(m, "timeinfo", "day-list match")
                played_s = _num_or_none(timeinfo.get("played"))
                running = timeinfo.get("running") is True
                cards = _dict_field(m, "cards", "day-list match")
                cards_home = _dict_field(cards, "home", "day-list cards")
                cards_away = _dict_field(cards, "away", "day-list cards")
                teams = _dict_field(m, "teams", "day-list match")
                home = _dict_field(teams, "home", "day-list teams")
                away = _dict_field(teams, "away", "day-list teams")
                result = _dict_field(m, "result", "day-list match")
                out.append({
                    "event_id": "sr:match:%d" % mid,
                    "match_id": mid,
                    "season_id": _num_or_none(m.get("_seasonid")),
                    "kickoff_uts": uts,
                    "kickoff_wat": uts_to_wat_iso(uts) if uts is not None else None,
                    "status": _status_name(m.get("status")),
                    "matchstatus": m.get("matchstatus"),
                    "live_minute": (played_s // 60) if (running and played_s is not None) else None,
                    "played_seconds": played_s,
                    "cards": {
                        "home": {"yellow": _num_or_none(cards_home.get("yellow_count")),
                                 "red": _num_or_none(cards_home.get("red_count"))},
                        "away": {"yellow": _num_or_none(cards_away.get("yellow_count")),
                                 "red": _num_or_none(cards_away.get("red_count"))},
                    },
                    "coverage": _dict_field(m, "coverage", "day-list match"),
                    "statscoverage": _dict_field(m, "statscoverage", "day-list match"),
                    "tournament": tourney.get("name"),
                    "country": country,
                    "home": {"name": home.get("name"), "uid": home.get("uid"),
                             "abbr": home.get("abbr")},
                    "away": {"name": away.get("name"), "uid": away.get("uid"),
                             "abbr": away.get("abbr")},
                    "result": {"home": result.get("home"), "away": result.get("away")},
                    "weather": m.get("weather"),
                })
    return out


# ---------------------------------------------------------------- fixtures

def load_fixtures(path):
    """fixtures.json (the sweep) -> ({event_id: fixture record}, warnings).

    The sweep file is a list of {eventId, ko, league, home, away,
    markets, ...}. ``ko`` is "YYYY-MM-DD HH:MM:SS+01:00" (WAT). A dict
    wrapper {"fixtures": [...]} is accepted. Keyed by eventId only —
    never by team or league name.

    Nothing is silently lost: duplicate event ids (first wins),
    non-object rows and rows without an eventId are COUNTED in the
    warnings dict, and a naive kickoff (no offset) is read as WAT
    — the sweep writes WAT times, and interpreting a naive one in
    system-local time shifted it by +3600 s and made kickoff_match
    spuriously False.
    """
    with open(path) as f:
        raw = json.load(f)
    if isinstance(raw, dict):
        raw = raw.get("fixtures") or []
    from datetime import datetime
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
        ko = None
        ko_raw = row.get("ko")
        if isinstance(ko_raw, str):
            try:
                ko = datetime.fromisoformat(ko_raw)
            except ValueError:
                ko = None
                warnings["unparseable_kickoffs"] += 1
            if ko is not None and ko.tzinfo is None:
                # Naive kickoff: the sweep writes WAT; read it as WAT.
                ko = ko.replace(tzinfo=WAT)
                warnings["naive_kickoffs"] += 1
        out[eid] = {
            "event_id": eid,
            "kickoff": ko.isoformat(timespec="seconds") if ko is not None else None,
            "kickoff_uts": int(ko.timestamp()) if ko is not None else None,
            "ko_raw": ko_raw,
            "league": row.get("league"),
            "home": row.get("home"),
            "away": row.get("away"),
            "markets": row.get("markets"),
        }
    return out, warnings


# ---------------------------------------------------------------- diff

def diff_daylist_vs_sweep(matches, fixtures):
    """Diff day-list matches vs the sweep.

    Returns {"in_both", "livescore_only", "sweep_only"}:
      * in_both: ids in both, with a kickoff_match flag (True when the
        sweep kickoff instant equals the day-list uts; False on a
        mismatch — flagged, never silently dropped; None when either
        side lacks a kickoff).
      * livescore_only: full day-list records (re-check candidates).
      * sweep_only: sweep records with implication livescore_coverage_gap.
    """
    # A feed that repeats an id must not double-count it, double
    # re-check it, or spend the re-check cap twice: first wins.
    seen = set()
    deduped = []
    duplicate_match_ids = 0
    for m in matches:
        if m["event_id"] in seen:
            duplicate_match_ids += 1
            continue
        seen.add(m["event_id"])
        deduped.append(m)
    by_id = {m["event_id"]: m for m in deduped}
    in_both = []
    livescore_only = []
    for m in deduped:
        fx = fixtures.get(m["event_id"])
        if fx is None:
            livescore_only.append(m)
            continue
        fx_uts = fx.get("kickoff_uts")
        ko_match = None
        if m.get("kickoff_uts") is not None and fx_uts is not None:
            ko_match = (m["kickoff_uts"] == fx_uts)
        in_both.append({
            "event_id": m["event_id"],
            "kickoff_uts": m.get("kickoff_uts"),
            "kickoff_wat": m.get("kickoff_wat"),
            "fixture_kickoff": fx.get("kickoff"),
            "fixture_kickoff_uts": fx_uts,
            "kickoff_match": ko_match,
            "status": m.get("status"),
        })
    sweep_only = []
    for eid, fx in fixtures.items():
        if eid not in by_id:
            rec = dict(fx)
            if eid.startswith("sr:match:11111111"):
                rec["implication"] = "sportybet_internal_id"
            else:
                rec["implication"] = "livescore_coverage_gap"
            sweep_only.append(rec)
    return {"in_both": in_both, "livescore_only": livescore_only,
            "sweep_only": sweep_only,
            "duplicate_match_ids": duplicate_match_ids}


# ---------------------------------------------------------------- re-check

def _event_kickoff_uts(data):
    """Kickoff epoch seconds from an event payload, or None.

    The pipeline's own readers use estimateStartTime (epoch ms) on
    this payload (book_main_slips.py, t30m_snapshot_driver.py), with
    trueStartTime / startTime as fallbacks. Values may be ms or s —
    anything above 1e12 is treated as ms.
    """
    if not isinstance(data, dict):
        return None
    for key in ("estimateStartTime", "trueStartTime", "startTime"):
        val = _num_or_none(data.get(key))
        if val is None:
            continue
        if val > 10 ** 12:
            val //= 1000
        if val > 10 ** 9:
            return val
    return None


def classify_recheck(event_id, daylist_record, wat_date, biz, data,
                     result, attempts):
    """Verdict for one re-checked livescore-only id.

    ``biz``/``data`` come from fetch_sportybet_event; ``result`` is
    its FetchResult (outcome "error"/"timeout" means the call itself
    failed). Exactly one of the five verdicts is returned.
    """
    base = {"event_id": event_id, "kickoff_uts": daylist_record.get("kickoff_uts"),
            "kickoff_wat": daylist_record.get("kickoff_wat"),
            "status": daylist_record.get("status"),
            "tournament": daylist_record.get("tournament"),
            "home": (daylist_record.get("home") or {}).get("name"),
            "away": (daylist_record.get("away") or {}).get("name"),
            "checks": {"attempts": attempts, "outcome": result.outcome,
                       "seconds": round(getattr(result, "seconds", 0.0), 2),
                       "bizCode": biz, "error": result.error}}
    if result.outcome in ("error", "timeout"):
        base["verdict"] = "event_check_failed"
        base["verdict_detail"] = "transport/parse failure after retries: %s" % result.error
        return base
    if result.outcome == "rate_limited_unresolved" or biz == BIZ_RATE_LIMITED:
        base["verdict"] = "event_check_rate_limited"
        base["verdict_detail"] = "bizCode 19411 persisted after %d attempts" % attempts
        return base
    if result.outcome == "empty_no_coverage":
        # Valid empty answer from the event endpoint (no coverage),
        # not an error — but the check could not determine offer
        # status, so the verdict is failed, not bookable.
        base["verdict"] = "event_check_failed"
        base["verdict_detail"] = "event endpoint returned an empty body (no coverage)"
        return base
    if biz == BIZ_NOT_OFFERED:
        base["verdict"] = "not_offered"
        base["verdict_detail"] = "event endpoint returned bizCode 19000 (never offered)"
        return base
    if biz == BIZ_OK and isinstance(data, dict):
        markets = data.get("markets") or []
        base["market_count"] = len(markets) if isinstance(markets, list) else 0
        ev_uts = _event_kickoff_uts(data)
        base["event_kickoff_uts"] = ev_uts
        base["event_kickoff_wat"] = uts_to_wat_iso(ev_uts) if ev_uts is not None else None
        if ev_uts is not None and daylist_record.get("kickoff_uts") is not None \
                and ev_uts != daylist_record["kickoff_uts"]:
            base["kickoff_mismatch_noted"] = True
        if not isinstance(markets, list) or not markets:
            base["verdict"] = "event_check_failed"
            base["verdict_detail"] = "bizCode 10000 payload without a markets list"
            return base
        ko_uts = daylist_record.get("kickoff_uts")
        if ko_uts is None:
            base["verdict"] = "sweep_miss_bookable"
            base["verdict_detail"] = ("markets present (bizCode 10000); day-list "
                                      "kickoff unknown, treated as bookable")
            return base
        if not (0 < ko_uts < 4102444800):
            # Out-of-range kickoff (feed corruption): fromtimestamp
            # would raise ValueError and kill the step. The check
            # cannot place the fixture in the WAT day, so it failed.
            base["verdict"] = "event_check_failed"
            base["verdict_detail"] = ("day-list kickoff_uts %s out of range — "
                                      "cannot place in the WAT day" % ko_uts)
            return base
        try:
            start, end = wat_day_bounds(wat_date)
        except ValueError:
            base["verdict"] = "event_check_failed"
            base["verdict_detail"] = "bad date %r" % (wat_date,)
            return base
        from datetime import datetime, timezone as _tz
        ko = datetime.fromtimestamp(ko_uts, tz=_tz.utc)
        if start <= ko < end:
            base["verdict"] = "sweep_miss_bookable"
            base["verdict_detail"] = ("markets present (bizCode 10000), kickoff "
                                      "inside the WAT day — genuine sweep miss")
        else:
            base["verdict"] = "sweep_miss_next_day_wat_fixture"
            base["verdict_detail"] = ("markets present (bizCode 10000), kickoff "
                                      "outside the WAT day — belongs to the next run")
        return base
    base["verdict"] = "event_check_failed"
    base["verdict_detail"] = "unexpected event-endpoint outcome: bizCode=%s outcome=%s" % (biz, result.outcome)
    return base


def recheck_event(event_id, daylist_record, wat_date, limiter=None,
                  sleep_fn=None, event_transport=None):
    """Re-check one livescore-only id. Returns its verdict record.

    ``event_transport`` is an injectable callable
    (event_id) -> (result, biz, data) for tests; the live default is
    fetch_sportybet_event (curl, 19411-aware, max 3 attempts).
    """
    import time as _time
    sleep_fn = sleep_fn or _time.sleep
    if event_transport is not None:
        result, biz, data = event_transport(event_id)
        attempts = getattr(result, "attempts", 1)
        return classify_recheck(event_id, daylist_record, wat_date, biz, data,
                                result, attempts)
    result, biz, data = fetch_sportybet_event(
        event_id, timeout=TIMEOUT_EVENT_RECHECK_S, limiter=limiter,
        sleep_fn=sleep_fn)
    return classify_recheck(event_id, daylist_record, wat_date, biz, data,
                            result, result.attempts)


# ---------------------------------------------------------------- day-list fetch

def _daylist_exception(doc):
    """Describe a day-list exception payload, or None.

    The host answers some refused dates (e.g. more than 180 days back)
    with HTTP 200 and a doc whose first entry is
    {"event": "exception", "data": {"message": ..., "code": ...}}.
    That is an error, not a day-list — the same shape parse_daylist
    rejects. Detect it here, before the response is cached, so an
    error payload is never stored as the day-list (S4 finding, 6 Dec
    2026: 2025-12-07's 384-byte exception doc was written as
    daylist.json and would have poisoned resume — it parses as JSON,
    so resume would skip re-fetch and fail at parse again).
    """
    if not isinstance(doc, dict):
        return None
    docs = doc.get("doc")
    if not isinstance(docs, list) or not docs:
        return None
    first = docs[0]
    if not isinstance(first, dict) or first.get("event") != "exception":
        return None
    data = first.get("data")
    if isinstance(data, dict):
        return "%s (code %s)" % (data.get("message"), data.get("code"))
    return "exception payload (unparsable data)"


def fetch_daylist(date, run_dir, limiter=None, sleep_fn=None,
                  daylist_fetcher=None):
    """Fetch (or fresh-cache-read) the day-list doc for ``date``.

    Returns (doc, call_info). ``call_info`` records status/cached/
    attempts/seconds/bytes/error for the diff file. ``daylist_fetcher``
    is an injectable callable (date) -> doc for tests; the live path
    checks the 20 s cache first, then curls the gismo feed once.
    Cache rule: same-run re-read within 20 s is fine; a stale file
    from another run is never reused (see livescore_common).

    An exception payload is never cached and never returned: it raises
    DaylistError exactly like a transport failure, so the caller
    records the error and fails the date cleanly (backfill) or proceeds
    on the sweep alone (live cross-check).
    """
    import time as _time
    sleep_fn = sleep_fn or _time.sleep
    cache_path = daylist_cache_path(run_dir, date)
    if daylist_fetcher is None:
        cached = load_cached_daylist(cache_path, ttl_s=DAYLIST_TTL_S)
        if cached is not None:
            exc = _daylist_exception(cached)
            if exc is not None:
                raise DaylistError("day-list exception (cached): %s" % exc)
            return cached, {"status": "ok", "cached": True, "attempts": 0,
                            "seconds": 0.0, "bytes": os.path.getsize(cache_path),
                            "error": None,
                            "url": GISMO_BASE + DAYLIST_FEED.format(date=date)}
    else:
        return daylist_fetcher(date), {"status": "ok", "cached": False,
                                       "attempts": 1, "seconds": 0.0,
                                       "bytes": 0, "error": None,
                                       "url": "injected"}
    url = GISMO_BASE + DAYLIST_FEED.format(date=date)
    result = curl_json(url, TIMEOUT_DAYLIST_S, limiter=limiter,
                       sleep_fn=sleep_fn)
    info = {"status": result.outcome, "cached": False,
            "attempts": result.attempts, "seconds": round(result.seconds, 2),
            "bytes": result.raw_bytes, "error": result.error, "url": url,
            "http_status": result.status}
    if result.outcome == "error" or result.outcome == "timeout" or result.doc is None:
        raise DaylistError("day-list fetch failed: %s (http=%s, attempts=%d)"
                           % (result.error, result.status, result.attempts))
    exc = _daylist_exception(result.doc)
    if exc is not None:
        # Never cache an error payload as the day-list: raise like any
        # other fetch failure (no file is written). The caller records
        # the error and fails the date cleanly.
        raise DaylistError("day-list exception: %s" % exc)
    # Persist the raw response for the run (audit §11.1 output table),
    # atomically — a torn cache would be re-fetched, but a torn file
    # must never be served to a same-run re-read.
    atomic_write_json(cache_path, result.doc)
    info["bytes"] = os.path.getsize(cache_path)
    return result.doc, info


# ---------------------------------------------------------------- crosscheck

def _empty_diff(date, step, daylist_call, gate, notes):
    return {
        "schema_version": SCHEMA_VERSION,
        "step": step,
        "date": date,
        "generated_at_wat": now_wat_iso(),
        "gate": gate,
        "daylist_call": daylist_call,
        "counts": {"daylist_matches": 0, "sweep_fixtures": 0, "in_both": 0,
                   "livescore_only": 0, "sweep_only": 0,
                   "sweep_miss_bookable": 0,
                   "sweep_miss_next_day_wat_fixture": 0, "not_offered": 0,
                   "event_check_rate_limited": 0, "event_check_failed": 0,
                   "queued_to_midday": 0, "duplicate_match_ids": 0},
        "fixtures_warnings": {"duplicate_event_ids": 0, "non_object_rows": 0,
                              "rows_without_event_id": 0, "naive_kickoffs": 0,
                              "unparseable_kickoffs": 0},
        "in_both": [],
        "livescore_only": [],
        "sweep_only": [],
        "queued_to_midday": [],
        "notes": notes,
    }


def _write_diff(run_dir, date, diff, step):
    suffix = "" if step == "crosscheck" else "_midday"
    path = os.path.join(run_dir, "livescore_diff_%s%s.json" % (date, suffix))
    return atomic_write_json(path, diff)


def _warnings_note(warnings):
    """One diff note line for load_fixtures warnings, or None."""
    bad = {k: v for k, v in (warnings or {}).items() if v}
    if not bad:
        return None
    return ("fixtures.json warnings: %s"
            % ", ".join("%s=%d" % kv for kv in sorted(bad.items())))


def _safe_write_log(run_dir, date, entries, step, diff):
    """Write the fetch log; a log-write failure must not turn a
    successful diff into an exit 2. The diff file stays
    authoritative and the failure is recorded in its notes."""
    try:
        _write_log(run_dir, date, entries, step)
    except OSError as exc:
        print("livescore_daylist: fetch log write failed (%s); diff kept, exit stays 0"
              % exc, file=sys.stderr)
        diff.setdefault("notes", []).append(
            "Fetch log could not be written (%s); the diff file is authoritative." % exc)
        try:
            _write_diff(run_dir, date, diff, step)
        except OSError:
            pass


def run_crosscheck(date, run_dir, fixtures_path, limiter=None,
                   sleep_fn=None, daylist_fetcher=None,
                   event_transport=None, recheck_cap=RECHECK_CAP,
                   wall_cap_s=None):
    """Steps C2–C6 for one date. Returns (diff, gate, diff_path).

    On day-list failure: writes the diff with
    daylist_call.status=failed and EMPTY diff lists, gate
    daylist_failed_proceed — and the caller exits 0. The cross-check
    never blocks the board.
    """
    import time as _time
    sleep_fn = sleep_fn or _time.sleep
    log_entries = []
    fixtures, fx_warnings = load_fixtures(fixtures_path)
    cap_s = CROSSCHECK_WALL_CAP_S if wall_cap_s is None else wall_cap_s
    deadline = _time.monotonic() + cap_s
    wall_cap_hit = False
    try:
        doc, call_info = fetch_daylist(date, run_dir, limiter=limiter,
                                       sleep_fn=sleep_fn,
                                       daylist_fetcher=daylist_fetcher)
        log_entries.append({"feed": "unified_sport_matches", "ref": date,
                            **{k: v for k, v in call_info.items()
                               if k in ("http_status", "attempts", "seconds",
                                        "bytes", "outcome", "error")},
                            "outcome": call_info["status"],
                            "url": call_info["url"]})
        matches = parse_daylist(doc)
    except (DaylistError, ValueError, OSError, AttributeError, TypeError) as exc:
        call_info = {"status": "failed", "cached": False, "attempts": 0,
                     "seconds": 0.0, "bytes": 0, "error": str(exc),
                     "url": GISMO_BASE + DAYLIST_FEED.format(date=date)}
        notes = ["Day-list call failed after retries (%s). Board proceeds "
                 "on the sweep alone; diff retried at midday." % exc]
        wn = _warnings_note(fx_warnings)
        if wn:
            notes.append(wn)
        diff = _empty_diff(date, "crosscheck", call_info,
                           "daylist_failed_proceed", notes)
        diff["counts"]["sweep_fixtures"] = len(fixtures)
        diff["fixtures_warnings"] = fx_warnings
        # The failure is a real fetch-log entry too (outcome error,
        # so the log totals show failed: 1) — not a silent zero.
        log_entries.append({"feed": "unified_sport_matches", "ref": date,
                            "outcome": "error", "error": str(exc),
                            "attempts": 0, "seconds": 0.0, "bytes": 0,
                            "url": GISMO_BASE + DAYLIST_FEED.format(date=date)})
        path = _write_diff(run_dir, date, diff, "crosscheck")
        _safe_write_log(run_dir, date, log_entries, "crosscheck", diff)
        return diff, "daylist_failed_proceed", path

    diffed = diff_daylist_vs_sweep(matches, fixtures)
    livescore_only = diffed["livescore_only"]
    ordered = sorted(livescore_only,
                     key=lambda r: (r.get("kickoff_uts") is None,
                                    r.get("kickoff_uts") or 0))
    to_check = ordered[:recheck_cap]
    queued = ordered[recheck_cap:]
    # Wall-cap bound is cap_s PLUS one re-check: the cap is checked
    # only between re-checks, and a single re-check can overrun by
    # up to ~38 s (15 s timeout + 8 s backoff + 15 s). The cron
    # timeouts (3600 s) absorb that; the cap bounds the step, it
    # does not promise an exact wall time.
    checked = []
    for _i, rec in enumerate(to_check):
        if _time.monotonic() > deadline:
            queued.extend(to_check[_i:])
            wall_cap_hit = True
            break
        verdict = recheck_event(rec["event_id"], rec, date, limiter=limiter,
                                sleep_fn=sleep_fn,
                                event_transport=event_transport)
        checks = verdict.pop("checks")
        log_entries.append({"feed": "sportybet_event_recheck",
                            "ref": rec["event_id"],
                            "outcome": ("ok" if verdict["verdict"] in
                                        ("sweep_miss_bookable",
                                         "sweep_miss_next_day_wat_fixture",
                                         "not_offered")
                                        else verdict["verdict"]),
                            "bizCode": checks.get("bizCode"),
                            "attempts": checks.get("attempts"),
                            "seconds": checks.get("seconds"),
                            "error": checks.get("error")})
        checked.append(verdict)
    queued_recs = []
    for rec in queued:
        queued_recs.append({**rec, "status_queued": "queued_to_midday",
                            "verdict": None})

    counts = {"daylist_matches": len(diffed["in_both"]) + len(diffed["livescore_only"]),
              "duplicate_match_ids": diffed["duplicate_match_ids"],
              "sweep_fixtures": len(fixtures),
              "in_both": len(diffed["in_both"]),
              "livescore_only": len(livescore_only),
              "sweep_only": len(diffed["sweep_only"]),
              "sweep_miss_bookable": sum(1 for v in checked if v["verdict"] == "sweep_miss_bookable"),
              "sweep_miss_next_day_wat_fixture": sum(1 for v in checked if v["verdict"] == "sweep_miss_next_day_wat_fixture"),
              "not_offered": sum(1 for v in checked if v["verdict"] == "not_offered"),
              "event_check_rate_limited": sum(1 for v in checked if v["verdict"] == "event_check_rate_limited"),
              "event_check_failed": sum(1 for v in checked if v["verdict"] == "event_check_failed"),
              "queued_to_midday": len(queued_recs)}
    gate = "diff_flagged" if counts["sweep_miss_bookable"] else "pass"
    notes = []
    if counts["sweep_miss_bookable"]:
        notes.append("Cross-check found %d fixture(s) the sweep missed; "
                     "added to the enrichment target list (sweep repair, "
                     "not a livescore add)." % counts["sweep_miss_bookable"])
    unresolved = (counts["event_check_rate_limited"]
                  + counts["event_check_failed"])
    if unresolved and not counts["sweep_miss_bookable"]:
        # Gate stays "pass" (no sweep miss was confirmed), but a
        # step where every re-check was unresolved is not clean —
        # say so, so a downstream reader can tell the difference.
        notes.append("%d re-check(s) unresolved (rate-limited %d, failed %d); "
                     "no sweep miss was confirmed." % (unresolved,
                     counts["event_check_rate_limited"],
                     counts["event_check_failed"]))
    if diffed["duplicate_match_ids"]:
        notes.append("%d duplicate day-list match id(s) ignored (first occurrence kept)."
                     % diffed["duplicate_match_ids"])
    wn = _warnings_note(fx_warnings)
    if wn:
        notes.append(wn)
    if wall_cap_hit:
        notes.append("Wall-clock cap (%ds) reached during re-checks; "
                     "remaining ids left queued to midday." % cap_s)
    if queued_recs:
        notes.append("%d livescore-only id(s) beyond the %d re-check cap "
                     "queued to midday." % (len(queued_recs), recheck_cap))
    diff = {
        "schema_version": SCHEMA_VERSION,
        "step": "crosscheck",
        "date": date,
        "generated_at_wat": now_wat_iso(),
        "gate": gate,
        "daylist_call": call_info,
        "counts": counts,
        "fixtures_warnings": fx_warnings,
        "in_both": diffed["in_both"],
        "livescore_only": checked,
        "sweep_only": diffed["sweep_only"],
        "queued_to_midday": queued_recs,
        "notes": notes,
    }
    path = _write_diff(run_dir, date, diff, "crosscheck")
    _safe_write_log(run_dir, date, log_entries, "crosscheck", diff)
    return diff, gate, path


def _write_log(run_dir, date, entries, step):
    suffix = "" if step == "crosscheck" else "_midday"
    path = os.path.join(run_dir, "livescore_fetch_log_%s%s.json" % (date, suffix))
    return write_fetch_log(path, entries)


def run_midday(date, run_dir, fixtures_path, limiter=None, sleep_fn=None,
               daylist_fetcher=None, event_transport=None,
               recheck_cap=MIDDAY_RECHECK_CAP, wall_cap_s=None):
    """Midday pass (audit §8.2, M1–M2 + M5).

    Re-fetches the day-list and diffs again against the MORNING sweep:
    a fixture appearing midday but missing in the morning sweep is a
    re-check flag with the SAME verdict vocabulary — never an auto-add.
    If the morning day-list failed, this is the retry (M5); if it fails
    again, the day runs without a cross-check and the failure is
    recorded. ``new_since_morning`` marks livescore-only ids absent
    from the morning diff.
    """
    import time as _time
    sleep_fn = sleep_fn or _time.sleep
    log_entries = []
    fixtures, fx_warnings = load_fixtures(fixtures_path)
    cap_s = MIDDAY_WALL_CAP_S if wall_cap_s is None else wall_cap_s
    deadline = _time.monotonic() + cap_s
    wall_cap_hit = False
    morning_path = os.path.join(run_dir, "livescore_diff_%s.json" % date)
    morning_only_ids = set()
    morning_failed = False
    morning_read_ok = None  # None: no morning file; True: parsed; False: unreadable
    if os.path.exists(morning_path):
        try:
            with open(morning_path) as f:
                morning = json.load(f)
            morning_failed = (morning.get("daylist_call") or {}).get("status") == "failed"
            for v in morning.get("livescore_only") or []:
                morning_only_ids.add(v.get("event_id"))
            for q in morning.get("queued_to_midday") or []:
                morning_only_ids.add(q.get("event_id"))
            morning_read_ok = True
        except (ValueError, OSError):
            # A truncated morning diff must not misclassify ids as
            # new: new_since_morning is UNKNOWN (None), not True.
            morning_failed = False
            morning_read_ok = False
    try:
        # Midday is hours after the morning call, so the 20 s cache is
        # stale by construction; fetch fresh. (fetch_daylist enforces
        # the TTL itself — a same-run re-read inside 20 s is still OK.)
        doc, call_info = fetch_daylist(date, run_dir, limiter=limiter,
                                       sleep_fn=sleep_fn,
                                       daylist_fetcher=daylist_fetcher)
        log_entries.append({"feed": "unified_sport_matches", "ref": date,
                            **{k: v for k, v in call_info.items()
                               if k in ("http_status", "attempts", "seconds",
                                        "bytes", "outcome", "error")},
                            "outcome": call_info["status"],
                            "url": call_info["url"]})
        matches = parse_daylist(doc)
    except (DaylistError, ValueError, OSError, AttributeError, TypeError) as exc:
        call_info = {"status": "failed", "cached": False, "attempts": 0,
                     "seconds": 0.0, "bytes": 0, "error": str(exc),
                     "url": GISMO_BASE + DAYLIST_FEED.format(date=date)}
        notes = ["Midday day-list re-fetch failed (%s).%s"
                 % (exc, " Morning day-list had also failed; the day "
                    "runs without a cross-check." if morning_failed else "")]
        wn = _warnings_note(fx_warnings)
        if wn:
            notes.append(wn)
        diff = _empty_diff(date, "midday", call_info,
                           "daylist_failed_proceed", notes)
        diff["counts"]["sweep_fixtures"] = len(fixtures)
        diff["fixtures_warnings"] = fx_warnings
        log_entries.append({"feed": "unified_sport_matches", "ref": date,
                            "outcome": "error", "error": str(exc),
                            "attempts": 0, "seconds": 0.0, "bytes": 0,
                            "url": GISMO_BASE + DAYLIST_FEED.format(date=date)})
        path = _write_diff(run_dir, date, diff, "midday")
        _safe_write_log(run_dir, date, log_entries, "midday", diff)
        return diff, "daylist_failed_proceed", path

    diffed = diff_daylist_vs_sweep(matches, fixtures)
    livescore_only = diffed["livescore_only"]
    ordered = sorted(livescore_only,
                     key=lambda r: (r.get("kickoff_uts") is None,
                                    r.get("kickoff_uts") or 0))
    to_check = ordered[:recheck_cap]
    queued = ordered[recheck_cap:]
    # Wall-cap bound is cap_s PLUS one re-check (see the crosscheck
    # loop comment): a single re-check can overrun by up to ~38 s.
    checked = []
    for _i, rec in enumerate(to_check):
        if _time.monotonic() > deadline:
            queued.extend(to_check[_i:])
            wall_cap_hit = True
            break
        verdict = recheck_event(rec["event_id"], rec, date, limiter=limiter,
                                sleep_fn=sleep_fn,
                                event_transport=event_transport)
        verdict["new_since_morning"] = (
            None if morning_read_ok is False
            else rec["event_id"] not in morning_only_ids)
        checks = verdict.pop("checks")
        log_entries.append({"feed": "sportybet_event_recheck",
                            "ref": rec["event_id"],
                            "outcome": ("ok" if verdict["verdict"] in
                                        ("sweep_miss_bookable",
                                         "sweep_miss_next_day_wat_fixture",
                                         "not_offered")
                                        else verdict["verdict"]),
                            "bizCode": checks.get("bizCode"),
                            "attempts": checks.get("attempts"),
                            "seconds": checks.get("seconds"),
                            "error": checks.get("error")})
        checked.append(verdict)
    queued_recs = [{**rec, "status_queued": "queued_to_midday",
                    "verdict": None,
                    "new_since_morning": (
                        None if morning_read_ok is False
                        else rec["event_id"] not in morning_only_ids)}
                   for rec in queued]
    counts = {"daylist_matches": len(diffed["in_both"]) + len(diffed["livescore_only"]),
              "duplicate_match_ids": diffed["duplicate_match_ids"],
              "sweep_fixtures": len(fixtures),
              "in_both": len(diffed["in_both"]),
              "livescore_only": len(livescore_only),
              "sweep_only": len(diffed["sweep_only"]),
              "sweep_miss_bookable": sum(1 for v in checked if v["verdict"] == "sweep_miss_bookable"),
              "sweep_miss_next_day_wat_fixture": sum(1 for v in checked if v["verdict"] == "sweep_miss_next_day_wat_fixture"),
              "not_offered": sum(1 for v in checked if v["verdict"] == "not_offered"),
              "event_check_rate_limited": sum(1 for v in checked if v["verdict"] == "event_check_rate_limited"),
              "event_check_failed": sum(1 for v in checked if v["verdict"] == "event_check_failed"),
              "queued_to_midday": len(queued_recs)}
    gate = "diff_flagged" if counts["sweep_miss_bookable"] else "pass"
    notes = []
    if morning_failed:
        notes.append("Morning day-list had failed; this midday re-fetch is the retry (M5).")
    if morning_read_ok is False:
        notes.append("Morning diff file exists but is unreadable; "
                     "new_since_morning is unknown (null), not True.")
    unresolved = (counts["event_check_rate_limited"]
                  + counts["event_check_failed"])
    if unresolved and not counts["sweep_miss_bookable"]:
        notes.append("%d re-check(s) unresolved (rate-limited %d, failed %d); "
                     "no sweep miss was confirmed." % (unresolved,
                     counts["event_check_rate_limited"],
                     counts["event_check_failed"]))
    if diffed["duplicate_match_ids"]:
        notes.append("%d duplicate day-list match id(s) ignored (first occurrence kept)."
                     % diffed["duplicate_match_ids"])
    wn = _warnings_note(fx_warnings)
    if wn:
        notes.append(wn)
    new_flags = [v for v in checked if v.get("new_since_morning")
                 and v["verdict"] == "sweep_miss_bookable"]
    if wall_cap_hit:
        notes.append("Wall-clock cap (%ds) reached during re-checks; "
                     "remaining ids stay queued." % cap_s)
    if new_flags:
        notes.append("%d fixture(s) appeared midday but were missing in the "
                     "morning sweep — re-check flags, never auto-adds."
                     % len(new_flags))
    diff = {
        "schema_version": SCHEMA_VERSION,
        "step": "midday",
        "date": date,
        "generated_at_wat": now_wat_iso(),
        "gate": gate,
        "daylist_call": call_info,
        "counts": counts,
        "fixtures_warnings": fx_warnings,
        "in_both": diffed["in_both"],
        "livescore_only": checked,
        "sweep_only": diffed["sweep_only"],
        "queued_to_midday": queued_recs,
        "notes": notes,
    }
    path = _write_diff(run_dir, date, diff, "midday")
    _safe_write_log(run_dir, date, log_entries, "midday", diff)
    return diff, gate, path
