"""Refresh shipped selection odds from the book (F-340).

Repo-parameterised port of a one-off run-folder script: no run path
or date is baked in. For every SELECTION verdict, re-fetch the event
from the SportyBet Nigeria event endpoint (or a fresh-enough cached
copy under <run-dir>/raw/odds/), find the exact booked market /
specifier / outcome, and update the verdict odds in place. A shipped
market that is no longer offered becomes a NO_BET gated by
odds_check_gate in the no_value bucket: the pick had a market and
data, what failed is the fresh-odds check, so the reason says that.

The verdicts write is atomic (temp file in the same directory,
fsync, os.replace). Fetching uses urllib with a browser User-Agent;
bizCode 19411 (rate limited) is retried with capped backoff.

find_price / mark_gone / refresh are pure apart from the injected
fetch function, so they are unit-testable offline:

    stats = refresh(verdicts, fetch_fn)   # fetch_fn(event_id) -> dict | None

Usage:
    python3 refresh_selection_odds.py --run-dir <dir> [--date YYYY-MM-DD]
        [--verdicts verdicts.json] [--swapped swapped_verdicts_<date>.json]
        [--cache-max-age 3600] [--pace 0.4] [--dry-run]

--verdicts / --swapped relative paths resolve inside --run-dir.
--swapped, when given, restores that file's verdicts into the
verdicts envelope before refreshing. --date only labels the fresh
odds source (book_fresh_<date>); without it the label is book_fresh.
--dry-run fetches and reports counts but writes nothing (neither
verdicts nor odds cache).

Snapshot coherence (14 Dec 2026 an-verifier HARD withhold): the
refresh atomically writes events_fresh_<date>.json -- the exact
payload markets it priced from, merged over the base events.json --
and engine_selfcheck points --events at that snapshot, so D7/D8
and the D2/D3 live 1X2 read the same snapshot the verdict odds
came from. Kicked-off / inside-buffer selections become NO_BET
(kicked_off / buffer, bucket kicked_off) before any refresh,
validator or self-check, so dead legs never inflate the systemic
share denominator. HTTP 429 stops the refresh queue; fixtures
already refreshed keep their coherent snapshot entry and the rest
keep their prior coherent entry (reuse, never a mixed comparator).
"""
import argparse
import copy
import http.client
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
EVENT_URL = ("https://www.sportybet.com/api/ng/factsCenter/event"
             "?eventId={}&productId=3")
# F-346 batch listing: pcUpcomingEvents returns up to 100 events per
# page WITH the requested markets (verified live 12 Dec 2026: 6 market
# ids x 100 events = 1.74MB in 4.0s; 23 ids x 100 = HTTP 504, so ids
# are chunked). 451 per-event fetches become ~32 listing pages.
LISTING_URL = ("https://www.sportybet.com/api/ng/factsCenter/"
               "pcUpcomingEvents?sportId=sr%3Asport%3A1&marketId={}"
               "&pageSize={}&pageNum={}&todayGames=false&timeline=24")
LISTING_MARKET_CHUNK = 6
LISTING_PAGE_SIZE = 100
LISTING_PACE = 2.0  # 0.5s triggered 19411 on pages 2+ (6 Dec); 2s clean
GONE_CODE = "odds_check_gate"
GONE_BUCKET = "no_value"
RATE_LIMIT_BIZ_CODE = 19411
OK_BIZ_CODES = (None, 10000)
# F-346: reuse the acquire inventory cache (raw/odds/<match>.json)
# for up to just under the 2h odds-age gate; checked_at carries the
# cache file's real mtime, never 'now', so reuse stays truthful.
DEFAULT_CACHE_MAX_AGE = 6900.0
DEFAULT_PACE = 0.4
MAX_ATTEMPTS = 4
RETRY_BACKOFF_BASE = 10.0  # F-346: slice-E flares cleared at 10s cooldown; 60s base serialised the queue
RETRY_BACKOFF_CAP = 40.0
FETCH_TIMEOUT = 30
KICKOFF_BUFFER_MINUTES = 10
# D2/D3 recompute from the live 1X2, so a batch listing refresh
# always carries market 1 alongside the selection markets --
# otherwise the DC/DNB price would be fresh and its 1X2 stale.
SNAPSHOT_ALWAYS_MARKET_IDS = ("1",)

_GONE_NULL_FIELDS = (
    "market", "outcome", "odds", "confidence", "value_edge",
    "raw_edge", "implied_prob", "combined_score", "bookAs",
    "market_id", "market_family",
)


def _now_iso():
    return (datetime.now(timezone.utc)
            .isoformat(timespec="seconds").replace("+00:00", "Z"))


def find_price(payload, book_as):
    """Exact booked price from an event payload, or None if gone.

    `payload` is the full event response dict (data.markets) or a
    bare markets list. The market must match book_as market_id and
    specifier exactly, and the outcome desc exactly; anything else
    is a different market, not a price for this pick."""
    book_as = book_as or {}
    if isinstance(payload, dict):
        data = payload.get("data")
        markets = data.get("markets") or [] if isinstance(data, dict) else []
    elif isinstance(payload, list):
        markets = payload
    else:
        return None
    for market in markets:
        if not isinstance(market, dict):
            continue
        if str(market.get("id")) != str(book_as.get("market_id")):
            continue
        if (market.get("specifier") or "") != (book_as.get("specifier") or ""):
            continue
        for outcome in market.get("outcomes") or []:
            if not isinstance(outcome, dict):
                continue
            if outcome.get("desc") != book_as.get("selection_desc"):
                continue
            try:
                return float(outcome["odds"])
            except (KeyError, TypeError, ValueError):
                return None
    return None



def find_market_implied(payload, book_as):
    """Margin-removed implied % for exact outcome, or None.

    Proportional de-vig across the exact market/specifier outcomes:
    (1/odds) / sum(1/odds_i). Refreshing odds without recomputing
    implied left value/EV judged at the stale price (F-345)."""
    book_as = book_as or {}
    if isinstance(payload, dict):
        data = payload.get("data")
        markets = data.get("markets") or [] if isinstance(data, dict) else []
    elif isinstance(payload, list):
        markets = payload
    else:
        return None
    for market in markets:
        if not isinstance(market, dict):
            continue
        if str(market.get("id")) != str(book_as.get("market_id")):
            continue
        if (market.get("specifier") or "") != (book_as.get("specifier") or ""):
            continue
        inv = {}
        for outcome in market.get("outcomes") or []:
            if not isinstance(outcome, dict):
                continue
            try:
                odds = float(outcome["odds"])
            except (KeyError, TypeError, ValueError):
                continue
            if odds > 1:
                inv[outcome.get("desc")] = 1.0 / odds
        total = sum(inv.values())
        mine = inv.get(book_as.get("selection_desc"))
        return round(100.0 * mine / total, 2) if mine and total else None
    return None


def mark_gone(verdict):
    """Turn a SELECTION whose shipped market vanished into a NO_BET.

    The original pick is kept under gated_original_pick for audit;
    the shipped fields are nulled so no stale market/odds/confidence
    can be booked or displayed. Truthful gate labelling: the fresh
    odds check is what failed, so code odds_check_gate, bucket
    no_value."""
    verdict["gated_original_pick"] = {
        "market": verdict.get("market"),
        "outcome": verdict.get("outcome"),
        "odds": verdict.get("odds"),
    }
    verdict["verdict"] = "NO_BET"
    for key in _GONE_NULL_FIELDS:
        verdict[key] = None
    verdict["specifier"] = ""
    verdict["no_bet_reason_code"] = GONE_CODE
    verdict["no_bet_bucket"] = GONE_BUCKET
    verdict["no_bet_reason"] = (
        "No bet (%s): shipped market no longer offered at fresh "
        "odds check." % GONE_CODE)
    evaluated = verdict.get("evaluated_families") or {}
    if isinstance(evaluated, dict):
        for family in evaluated.values():
            if isinstance(family, dict):
                family["selected"] = False
    return verdict


def _parse_kickoff(text):
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def convert_dead_to_no_bet(verdicts, now=None,
                           buffer_minutes=KICKOFF_BUFFER_MINUTES):
    """SELECTIONs kicked off / inside the booking buffer -> NO_BET.

    Fixture retained, selection removed, original pick kept under
    gated_original_pick. Past kickoff codes kicked_off; a future
    kickoff inside the buffer codes buffer (validator R21 fails a
    future kicked_off); both carry bucket kicked_off. Returns the
    converted eventIds. Idempotent: NO_BETs are untouched."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    converted = []
    for verdict in verdicts:
        if not isinstance(verdict, dict) \
                or verdict.get("verdict") != "SELECTION":
            continue
        kickoff = _parse_kickoff(verdict.get("kickoff_wat"))
        if kickoff is None:
            continue
        if kickoff > now + timedelta(minutes=buffer_minutes):
            continue
        code = "kicked_off" if kickoff <= now else "buffer"
        verdict["gated_original_pick"] = {
            "market": verdict.get("market"),
            "outcome": verdict.get("outcome"),
            "odds": verdict.get("odds"),
            "bookAs": verdict.get("bookAs"),
        }
        verdict["verdict"] = "NO_BET"
        for key in _GONE_NULL_FIELDS:
            verdict[key] = None
        verdict["specifier"] = ""
        verdict["no_bet_reason_code"] = code
        verdict["no_bet_bucket"] = "kicked_off"
        verdict["no_bet_reason"] = (
            "No bet (%s): kickoff %s is %s at revised-board "
            "assembly; fixture retained, selection removed before "
            "validator/self-check." % (
                code, verdict.get("kickoff_wat"),
                "already passed" if code == "kicked_off"
                else "inside the %d-minute booking buffer"
                % buffer_minutes))
        evaluated = verdict.get("evaluated_families") or {}
        if isinstance(evaluated, dict):
            for family in evaluated.values():
                if isinstance(family, dict):
                    family["selected"] = False
        converted.append(verdict.get("eventId"))
    return converted


def _snapshot_market(market):
    """One fetched market in events.json shape, prices verbatim.

    The event endpoint carries outcomes as a list of
    {desc, odds, probability}; events.json carries a desc->odds
    dict. Conversion changes representation only -- id, name,
    desc, specifier and every price are copied exactly."""
    out = {k: copy.deepcopy(v) for k, v in market.items()
           if k != "outcomes"}
    outcomes = {}
    probability = {}
    inactive = []
    raw = market.get("outcomes")
    if isinstance(raw, dict):
        for desc, odds in raw.items():
            try:
                outcomes[desc] = float(odds)
            except (TypeError, ValueError):
                continue
    elif isinstance(raw, list):
        for outcome in raw:
            if not isinstance(outcome, dict) \
                    or outcome.get("desc") is None:
                continue
            try:
                outcomes[outcome["desc"]] = float(outcome["odds"])
            except (KeyError, TypeError, ValueError):
                continue
            try:
                probability[outcome["desc"]] = float(
                    outcome["probability"])
            except (KeyError, TypeError, ValueError):
                pass
            if outcome.get("isActive") in (0, False):
                inactive.append(outcome["desc"])
    out["outcomes"] = outcomes
    if probability:
        out["outcomes_probability"] = probability
    out.setdefault("specifier", market.get("specifier") or "")
    if inactive:
        out["outcomes_inactive"] = inactive
    return out


def build_fresh_snapshot(base_events, payloads, verdicts=None):
    """Events-format snapshot from the exact payloads priced from.

    base_events: the run's events.json list (may be empty).
    payloads: {eventId: (payload, retrieved_at_iso)} collected by
    refresh/batch_refresh -- only usable payloads actually applied.
    Each fetched market replaces the base market with the same
    (id, specifier) verbatim; unfetched markets/fixtures keep their
    base entry and its original retrieved_at, so every fixture's
    snapshot timestamp truthfully matches the odds_check.checked_at
    of the price taken from it. Fixtures with a payload but no base
    entry are synthesised from the verdict identity fields."""
    by_id = {}
    order = []
    for event in base_events or []:
        if isinstance(event, dict) and event.get("eventId"):
            by_id[event["eventId"]] = copy.deepcopy(event)
            order.append(event["eventId"])
    verdict_by_id = {v.get("eventId"): v for v in verdicts or []
                     if isinstance(v, dict) and v.get("eventId")}
    for event_id, (payload, retrieved_at) in (payloads or {}).items():
        data = payload.get("data") if isinstance(payload, dict) else None
        markets = data.get("markets") if isinstance(data, dict) else None
        if not markets:
            continue
        event = by_id.get(event_id)
        if event is None:
            verdict = verdict_by_id.get(event_id) or {}
            event = {"eventId": event_id,
                     "home": verdict.get("home"),
                     "away": verdict.get("away"),
                     "league": verdict.get("league"),
                     "kickoff_wat": verdict.get("kickoff_wat"),
                     "odds": {"markets": []}}
            by_id[event_id] = event
            order.append(event_id)
        odds = event.get("odds")
        if not isinstance(odds, dict):
            odds = {}
            event["odds"] = odds
        merged = {}
        merged_order = []
        for market in odds.get("markets") or []:
            if not isinstance(market, dict):
                continue
            key = (str(market.get("id")), market.get("specifier") or "")
            if key not in merged:
                merged_order.append(key)
            merged[key] = market
        fresh_keys = []
        for market in markets:
            if not isinstance(market, dict) or market.get("id") is None:
                continue
            converted = _snapshot_market(market)
            key = (str(converted.get("id")),
                   converted.get("specifier") or "")
            if key not in merged:
                merged_order.append(key)
            merged[key] = converted
            fresh_keys.append("%s|%s" % key)
        odds["markets"] = [merged[key] for key in merged_order]
        odds["market_count"] = len(odds["markets"])
        odds["retrieved_at"] = retrieved_at
        odds["source"] = "book_fresh_snapshot"
        event["snapshot_retrieved_at"] = retrieved_at
        event["snapshot_fresh_markets"] = sorted(set(fresh_keys))
    return [by_id[event_id] for event_id in order]



def _payload_usable(payload):
    if not isinstance(payload, dict) \
            or payload.get("bizCode") not in OK_BIZ_CODES:
        return False
    data = payload.get("data")
    return isinstance(data, dict) and bool(data.get("markets"))


def _candidate_priority(v):
    edge = v.get("value_edge")
    edge = edge if isinstance(edge, (int, float)) else -999
    conf = v.get("confidence")
    conf = conf if isinstance(conf, (int, float)) else 0
    return (-edge, -conf, str(v.get("kickoff_wat") or ""))


def _book_as(verdict):
    """Exact booking identity, wherever the gate left it.

    Gated picks have top-level bookAs nulled; the identity survives
    under gated_original_pick.bookAs (F-346: candidate refresh used
    {} and counted every gated candidate 'gone')."""
    for src in (verdict, verdict.get("gated_original_pick") or {},
                verdict.get("story_pick") or {}):
        if isinstance(src, dict) and isinstance(src.get("bookAs"), dict) \
                and src["bookAs"].get("market_id") is not None:
            return src["bookAs"]
    return {}


def _queue_priority(v):
    """Kickoff first (soonest dies first), then edge, then confidence."""
    edge = v.get("value_edge")
    edge = edge if isinstance(edge, (int, float)) else -999
    conf = v.get("confidence")
    conf = conf if isinstance(conf, (int, float)) else 0
    return (str(v.get("kickoff_wat") or "9999"), -edge, -conf)


def _age_hours(retrieved_iso, now_iso):
    try:
        a = datetime.fromisoformat(retrieved_iso.replace("Z", "+00:00"))
        b = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
        return round(max(0.0, (b - a).total_seconds()) / 3600.0, 2)
    except (AttributeError, ValueError):
        return 0.0


def _apply_payload(verdict, payload, retrieved_at, source, now_fn):
    """Apply one usable payload; return 'ok' or 'gone'."""
    book_as = _book_as(verdict)
    price = find_price(payload, book_as)
    if price is None:
        return "gone"
    verdict["odds"] = price
    implied = find_market_implied(payload, book_as)
    if implied is not None:
        verdict["implied_prob"] = implied
    check = verdict.get("odds_check")
    check = dict(check) if isinstance(check, dict) else {}
    checked_at = retrieved_at or now_fn()
    check.update({
        "checked": True, "book_odds": price,
        "market": book_as.get("market_name") or verdict.get("market"),
        "outcome": book_as.get("selection_desc") or verdict.get("outcome"),
        "story_odds": check.get("story_odds") or price,
        "match": True, "odds_source": source,
        "checked_at": checked_at})
    verdict["odds_check"] = check
    verdict["odds_retrieved_at"] = checked_at
    # Truthful age: cache/listing retrieval time, not application time.
    verdict["odds_age_hours"] = _age_hours(checked_at, now_fn())
    verdict.pop("needs_odds_refresh", None)
    try:
        import coherence_gate
        coherence_gate.normalise(verdict)
    except Exception:
        pass
    return "ok"


def refresh(verdicts, fetch_fn, *, date=None, pace=0.0,
            sleep_fn=time.sleep, now_fn=_now_iso,
            include_candidates=False, max_candidates=0,
            candidate_pace=None, force_all=False, snapshot=None,
            skip_event_ids=None):
    """Refresh odds in priority tiers; return counts.

    Tier 1: SELECTION with needs_odds_refresh (post-gate provisional
    picks, F-345) -- these block slips/booking until refreshed and
    re-gated. Tier 2: other SELECTIONs. Tier 3 (opt-in): stale
    candidates, paced at candidate_pace (default max(pace, 1.0)s,
    the T-30 closing pace; SportyBet 19411 rate-limits faster
    candidate sweeps) with adaptive backoff on failure and decay
    back toward base pace on success. A candidate whose market is
    gone is counted, never mark_gone-d: it was never a selection.
    Success clears needs_odds_refresh, recomputes de-vigged implied
    and coherence value/EV at the fresh price. Failure leaves the
    flag set (pending) -- fail closed, never silently ship stale."""
    skip = set(skip_event_ids or ())
    sels = [v for v in verdicts if isinstance(v, dict)
            and v.get("verdict") == "SELECTION"
            and v.get("eventId") not in skip]
    needs = sorted((v for v in sels if v.get("needs_odds_refresh")),
                   key=_queue_priority)
    # F-346: already-fresh selections (batch/inventory check inside
    # the 2h gate) are not re-fetched per-event.
    rest = sorted((v for v in sels if not v.get("needs_odds_refresh")
                   and (force_all
                        or (v.get("odds_age_hours") or 99) > 2
                        or not (v.get("odds_check") or {}).get(
                            "checked_at"))),
                  key=_queue_priority)
    candidates = []
    if include_candidates:
        candidates = [v for v in verdicts if isinstance(v, dict)
                      and v.get("verdict") != "SELECTION"
                      and _book_as(v)
                      and ((v.get("odds_age_hours") or 0) > 2
                           or v.get("needs_odds_refresh"))]
        candidates.sort(key=_candidate_priority)
        if max_candidates:
            candidates = candidates[:max_candidates]
    if candidate_pace is None:
        candidate_pace = max(pace, 1.0)
    tiers = [(needs, pace), (rest, pace), (candidates, candidate_pace)]
    stats = {"selections": len(sels), "needs_odds_refresh": len(needs),
             "candidates": len(candidates), "ok": 0, "gone": 0,
             "candidate_gone": 0, "failed": 0, "rate_limited": 0,
             "http_429": 0, "stopped_429": False,
             "pending_needs": 0, "order": []}
    source = "book_fresh_%s" % date if date else "book_fresh"
    queue = [(v, base) for tier, base in tiers for v in tier]
    current_pace = queue[0][1] if queue else pace
    for index, (verdict, base_pace) in enumerate(queue):
        if base_pace > current_pace:
            current_pace = base_pace
        stats["order"].append(verdict.get("eventId"))
        payload = None
        retrieved_at = None
        if verdict.get("eventId"):
            try:
                got = fetch_fn(verdict.get("eventId"))
            except Exception:
                got = None
            if isinstance(got, tuple):  # (payload, retrieved_at_iso)
                payload, retrieved_at = got
            else:
                payload = got
        if isinstance(payload, dict) and payload.get(
                "bizCode") == RATE_LIMIT_BIZ_CODE:
            stats["rate_limited"] += 1
        if isinstance(payload, dict) and payload.get("http_status") == 429:
            # Hard stop: no more requests to this provider in this
            # run. Already-refreshed fixtures keep their coherent
            # snapshot entry; the rest keep their prior entry.
            stats["http_429"] += 1
            stats["rate_limited"] += 1
            stats["stopped_429"] = True
            stats["failed"] += 1
            break
        if not _payload_usable(payload):
            stats["failed"] += 1
            if base_pace:
                current_pace = min(5.0, max(current_pace * 2,
                                            base_pace, 0.5))
        else:
            if snapshot is not None and verdict.get("eventId"):
                snapshot[verdict["eventId"]] = (
                    payload, retrieved_at or now_fn())
            outcome = _apply_payload(verdict, payload, retrieved_at,
                                     source, now_fn)
            if outcome == "gone":
                if verdict.get("verdict") == "SELECTION":
                    mark_gone(verdict)
                    stats["gone"] += 1
                else:
                    stats["candidate_gone"] += 1
            else:
                stats["ok"] += 1
                current_pace = base_pace
                if verdict in candidates:
                    verdict["odds_check"]["candidate_fresh"] = True
        if current_pace and index < len(queue) - 1:
            sleep_fn(current_pace)
    stats["pending_needs"] = sum(
        1 for v in verdicts if isinstance(v, dict)
        and v.get("verdict") == "SELECTION"
        and v.get("needs_odds_refresh"))
    return stats


def atomic_write_json(path, doc, indent=1):
    """Write JSON atomically: temp file beside target, fsync, replace."""
    path = os.fspath(path)
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=directory, prefix=".refresh-odds-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=indent, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _cache_path(cache_dir, event_id):
    name = re.sub(r"[^A-Za-z0-9_-]", "_", str(event_id).split(":")[-1])
    return os.path.join(cache_dir, name + ".json")


def _fetch_once(event_id, urlopen_fn):
    url = EVENT_URL.format(urllib.parse.quote(str(event_id), safe=""))
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    })
    try:
        with urlopen_fn(request, timeout=FETCH_TIMEOUT) as response:
            body = response.read()
        if isinstance(body, bytes):
            body = body.decode("utf-8", "replace")
        payload = json.loads(body)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            return {"http_status": 429, "bizCode": RATE_LIMIT_BIZ_CODE}
        return None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return payload if isinstance(payload, dict) else None


def fetch_event(event_id, cache_dir, cache_max_age=DEFAULT_CACHE_MAX_AGE,
                *, dry_run=False, urlopen_fn=urllib.request.urlopen,
                sleep_fn=time.sleep, max_attempts=MAX_ATTEMPTS,
                backoff_base=RETRY_BACKOFF_BASE,
                backoff_cap=RETRY_BACKOFF_CAP, now_fn=time.time):
    """Event payload from fresh cache or the book, or None.

    A cache copy younger than cache_max_age seconds is used as-is.
    Otherwise the event endpoint is fetched; bizCode 19411 retries
    up to max_attempts with backoff_base * (attempt + 1) seconds,
    capped at backoff_cap, and no sleep after the final attempt.
    A usable fresh payload is cached atomically unless dry_run."""
    cache_path = _cache_path(cache_dir, event_id)
    try:
        if now_fn() - os.path.getmtime(cache_path) < cache_max_age:
            with open(cache_path, encoding="utf-8") as f:
                cached = json.load(f)
            if _payload_usable(cached):
                mtime = os.path.getmtime(cache_path)
                return cached, datetime.fromtimestamp(
                    mtime, timezone.utc).isoformat(
                        timespec="seconds").replace("+00:00", "Z")
    except (OSError, ValueError):
        pass
    payload = None
    for attempt in range(max_attempts):
        payload = _fetch_once(event_id, urlopen_fn)
        if payload and payload.get("http_status") == 429:
            return payload, _now_iso()
        if payload and payload.get("bizCode") == RATE_LIMIT_BIZ_CODE:
            if attempt < max_attempts - 1:
                sleep_fn(min(backoff_base * (attempt + 1), backoff_cap))
            continue
        break
    if _payload_usable(payload) and not dry_run:
        try:
            atomic_write_json(cache_path, payload, indent=None)
        except OSError:
            pass
    return payload, _now_iso()


def _listing_events(payload):
    data = payload.get("data") or {}
    events = []
    for tourney in data.get("tournaments") or []:
        events.extend((tourney or {}).get("events") or [])
    events.extend(data.get("events") or [])
    return [e for e in events if isinstance(e, dict)], data.get("totalNum")


def fetch_listing_batch(market_ids, *, urlopen_fn=urllib.request.urlopen,
                        sleep_fn=time.sleep, pace=LISTING_PACE,
                        chunk=LISTING_MARKET_CHUNK,
                        page_size=LISTING_PAGE_SIZE, now_fn=_now_iso):
    """{eventId: (payload, retrieved_at)} from chunked listing pages.

    One page carries 100 events with every requested market in the
    chunk; chunks merge by eventId. 19411 retries the page at
    3/6/9s (book_slips_api evidence), never the 60-120s event
    backoff that serialised 385 fixtures into the gate."""
    by_event = {}
    requests = 0
    ids = [str(m) for m in dict.fromkeys(market_ids) if m is not None]
    for start in range(0, len(ids), chunk):
        part = ids[start:start + chunk]
        page, seen = 1, 0
        while page <= 40:
            url = LISTING_URL.format(
                urllib.parse.quote(",".join(part), safe=""),
                page_size, page)
            request = urllib.request.Request(url, headers={
                "User-Agent": USER_AGENT, "Accept": "application/json",
                "Origin": "https://www.sportybet.com",
                "Referer": "https://www.sportybet.com/ng/"})
            payload = None
            for attempt in range(4):
                requests += 1
                try:
                    with urlopen_fn(request, timeout=60) as response:
                        payload = json.loads(response.read())
                except (OSError, ValueError, http.client.HTTPException):
                    payload = None
                if isinstance(payload, dict) and payload.get(
                        "bizCode") == RATE_LIMIT_BIZ_CODE:
                    if attempt < 3:
                        sleep_fn(3.0 * (attempt + 1))
                    continue
                break
            if not isinstance(payload, dict) or payload.get(
                    "bizCode") not in OK_BIZ_CODES:
                break
            retrieved_at = now_fn()
            events, total = _listing_events(payload)
            if not events:
                break
            for event in events:
                eid = event.get("eventId")
                if not eid:
                    continue
                seen += 1
                prior = by_event.get(eid)
                markets = list((prior[0]["data"]["markets"]
                                if prior else []))
                markets.extend(event.get("markets") or [])
                by_event[eid] = ({"bizCode": 10000, "data": {
                    "markets": markets}}, retrieved_at)
            if total and seen >= total:
                break
            page += 1
            if pace:
                sleep_fn(pace)
        if pace and start + chunk < len(ids):
            sleep_fn(pace)
    return by_event, requests


def batch_refresh(verdicts, *, date=None, include_candidates=False,
                  batch_fn=fetch_listing_batch, now_fn=_now_iso,
                  snapshot=None):
    """Refresh the whole queue from listing pages; return stats.

    Unresolved verdicts keep needs_odds_refresh for the per-event
    fallback tier -- batch failure never ships stale odds."""
    queue = [v for v in verdicts if isinstance(v, dict)
             and _book_as(v) and (v.get("verdict") == "SELECTION"
                                  or include_candidates)]
    market_ids = (list(SNAPSHOT_ALWAYS_MARKET_IDS)
                  + [_book_as(v).get("market_id") for v in queue])
    by_event, requests = batch_fn(market_ids)
    source = "book_fresh_%s" % date if date else "book_fresh"
    stats = {"batch_queue": len(queue), "batch_requests": requests,
             "batch_ok": 0, "batch_gone": 0, "batch_unresolved": 0,
             "batch_ok_ids": []}
    for verdict in sorted(queue, key=_queue_priority):
        got = by_event.get(verdict.get("eventId"))
        if not got or not _payload_usable(got[0]):
            stats["batch_unresolved"] += 1
            continue
        if snapshot is not None and verdict.get("eventId"):
            snapshot[verdict["eventId"]] = got
        outcome = _apply_payload(verdict, got[0], got[1], source, now_fn)
        if outcome == "ok":
            stats["batch_ok"] += 1
            stats["batch_ok_ids"].append(verdict.get("eventId"))
        elif verdict.get("verdict") == "SELECTION":
            mark_gone(verdict)
            stats["batch_gone"] += 1
        else:
            stats["batch_unresolved"] += 1
    return stats


def make_fetch_fn(run_dir, cache_max_age=DEFAULT_CACHE_MAX_AGE,
                  dry_run=False, max_attempts=MAX_ATTEMPTS):
    cache_dir = os.path.join(os.fspath(run_dir), "raw", "odds")

    def fetch_fn(event_id):
        return fetch_event(event_id, cache_dir, cache_max_age,
                           dry_run=dry_run, max_attempts=max_attempts)

    return fetch_fn


def _resolve(run_dir, path):
    path = os.fspath(path)
    return path if os.path.isabs(path) else os.path.join(run_dir, path)


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _verdicts_of(doc, path):
    verdicts = doc.get("verdicts") if isinstance(doc, dict) else doc
    if not isinstance(verdicts, list):
        raise ValueError("no verdicts list in %s" % path)
    return verdicts


def build_parser():
    parser = argparse.ArgumentParser(
        description="Refresh shipped selection odds from the book.")
    parser.add_argument("--run-dir", required=True,
                        help="run folder holding verdicts and raw/odds cache")
    parser.add_argument("--date", default=None,
                        help="run date label for the fresh odds source "
                             "(book_fresh_<date>)")
    parser.add_argument("--verdicts", default="verdicts.json",
                        help="verdicts file (relative paths resolve "
                             "inside --run-dir)")
    parser.add_argument("--swapped", default=None,
                        help="swapped verdicts file to restore into the "
                             "verdicts envelope before refreshing "
                             "(relative paths resolve inside --run-dir)")
    parser.add_argument("--cache-max-age", type=float,
                        default=DEFAULT_CACHE_MAX_AGE,
                        help="seconds a cached event payload stays fresh")
    parser.add_argument("--candidates", action="store_true")
    parser.add_argument("--batch", action=argparse.BooleanOptionalAction,
                        default=True,
                        help="chunked pcUpcomingEvents listing sweep "
                             "before per-event fallback (F-346)")
    parser.add_argument("--candidate-pace", type=float, default=None,
                        help="seconds between candidate fetches "
                             "(default max(pace, 1.0))")
    parser.add_argument("--max-attempts", type=int, default=MAX_ATTEMPTS,
                        help="19411 retry attempts per event")
    parser.add_argument("--regate", action="store_true",
                        help="re-apply board gate (no deferral) after "
                             "refresh so pending provisional picks "
                             "become truthful NO_BETs")
    parser.add_argument("--max-candidates", type=int, default=0)
    parser.add_argument("--pace", type=float, default=DEFAULT_PACE,
                        help="seconds to wait between selections")
    parser.add_argument("--force-all", action="store_true",
                        help="refresh every live SELECTION regardless "
                             "of odds age (revised/midday board)")
    parser.add_argument("--snapshot-out", default=None,
                        help="fresh snapshot path (relative paths "
                             "resolve inside --run-dir; default "
                             "events_fresh_<date>.json when --date "
                             "is given)")
    parser.add_argument("--events-in", default="events.json",
                        help="base events file the snapshot merges "
                             "over (relative paths resolve inside "
                             "--run-dir)")
    parser.add_argument("--no-snapshot", action="store_true",
                        help="do not write the fresh snapshot")
    parser.add_argument("--no-dead-conversion", action="store_true",
                        help="keep kicked-off/buffer selections "
                             "(default: convert to NO_BET first)")
    parser.add_argument("--buffer-minutes", type=float,
                        default=KICKOFF_BUFFER_MINUTES,
                        help="kickoff booking buffer for dead-leg "
                             "conversion (default 10)")
    parser.add_argument("--now", default=None,
                        help="ISO timestamp for dead-leg conversion "
                             "(default: now; tests/repro only)")
    parser.add_argument("--dry-run", action="store_true",
                        help="fetch and report counts, write nothing")
    return parser


def main(argv=None, fetch_fn=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cache_max_age < 0 or args.pace < 0 or (
            args.candidate_pace is not None and args.candidate_pace < 0):
        parser.error("--cache-max-age and --pace must be >= 0")
    run_dir = os.fspath(args.run_dir)
    verdicts_path = _resolve(run_dir, args.verdicts)
    try:
        doc = _load_json(verdicts_path)
        verdicts = _verdicts_of(doc, verdicts_path)
        if args.swapped:
            swapped_path = _resolve(run_dir, args.swapped)
            verdicts = _verdicts_of(_load_json(swapped_path), swapped_path)
            if isinstance(doc, dict):
                doc["verdicts"] = verdicts
            else:
                doc = verdicts
    except (OSError, ValueError) as exc:
        print("refresh_selection_odds: %s" % exc, file=sys.stderr)
        return 2
    dead_converted = []
    if not args.no_dead_conversion:
        now = _parse_kickoff(args.now) if args.now else None
        dead_converted = convert_dead_to_no_bet(
            verdicts, now=now, buffer_minutes=args.buffer_minutes)
        if dead_converted:
            print("dead-leg conversion: %d kicked-off/buffer "
                  "selection(s) -> NO_BET (%s)"
                  % (len(dead_converted),
                     ", ".join(str(e) for e in dead_converted[:5])),
                  flush=True)
    snapshot_payloads = {}
    batch_stats = {}
    if args.batch and fetch_fn is None and not args.dry_run:
        batch_stats = batch_refresh(
            verdicts, date=args.date,
            include_candidates=args.candidates,
            snapshot=snapshot_payloads)
    if fetch_fn is None:
        fetch_fn = make_fetch_fn(run_dir, args.cache_max_age,
                                 dry_run=args.dry_run,
                                 max_attempts=args.max_attempts)
    stats = refresh(verdicts, fetch_fn, date=args.date, pace=args.pace,
                    include_candidates=args.candidates,
                    max_candidates=args.max_candidates,
                    candidate_pace=args.candidate_pace,
                    force_all=args.force_all,
                    snapshot=snapshot_payloads,
                    skip_event_ids=batch_stats.get("batch_ok_ids"))
    if args.regate and not args.dry_run:
        from board_gate import apply_board_gate
        report = apply_board_gate(verdicts, {}, {},
                                  defer_odds_refresh=False)
        stats["regated_selections"] = report["counts"].get(
            "selections_after", 0)
        stats["pending_needs"] = sum(
            1 for v in verdicts if isinstance(v, dict)
            and v.get("verdict") == "SELECTION"
            and v.get("needs_odds_refresh"))
    stats.update(batch_stats)
    stats["dead_converted"] = len(dead_converted)
    stats["snapshot_fixtures"] = len(snapshot_payloads)
    print("selections %d batch %s" % (stats["selections"], batch_stats),
          flush=True)
    if not args.dry_run:
        # Snapshot first, then verdicts: a crash between the two
        # leaves fresh prices in the snapshot with older verdicts
        # (coherence check fails closed), never fresh verdict
        # prices checked against a stale comparator.
        snapshot_path = None
        if not args.no_snapshot:
            if args.snapshot_out:
                snapshot_path = _resolve(run_dir, args.snapshot_out)
            elif args.date:
                snapshot_path = os.path.join(
                    run_dir, "events_fresh_%s.json" % args.date)
        if snapshot_path:
            base_events = []
            try:
                base_doc = _load_json(_resolve(run_dir, args.events_in))
                base_events = (base_doc.get("events")
                               if isinstance(base_doc, dict)
                               else base_doc) or []
            except (OSError, ValueError):
                base_events = []
            snapshot_doc = build_fresh_snapshot(
                base_events, snapshot_payloads, verdicts)
            atomic_write_json(snapshot_path, snapshot_doc, indent=None)
            print("fresh snapshot: %s (%d fixtures, %d refreshed)"
                  % (snapshot_path, len(snapshot_doc),
                     len(snapshot_payloads)), flush=True)
        atomic_write_json(verdicts_path, doc, indent=1)
    print("DONE refresh ok=%(ok)d gone=%(gone)d failed=%(failed)d "
          "needs=%(needs_odds_refresh)d pending=%(pending_needs)d "
          "rate_limited=%(rate_limited)d dead=%(dead_converted)d "
          "snapshot=%(snapshot_fixtures)d"
          "%(dry)s" % dict(stats, dry=" (dry-run)" if args.dry_run else ""),
          flush=True)
    return 3 if stats.get("pending_needs") else 0


if __name__ == "__main__":
    sys.exit(main())
