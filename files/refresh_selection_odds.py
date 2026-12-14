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

Rate-limit / deadline guard (slice 1, 14 Dec 2026): one shared
RateLimitBreaker (cooldown 120s, trip-on-exhaustion -- a transient
19411 that recovers mid-fetch never trips it, mirroring closing_odds
C1) and one shared deadline (conservative 300s budget) span BOTH the
batch listing sweep and the per-event fallback in main(), so a 19411
storm cannot burn the whole gate window retrying doomed fetches.
Candidates are the optional tier and shed first: when the breaker is
blocked, or only the 30s tail reserve remains before the deadline,
remaining candidates are shed (counted, never fetched, never
mark_gone-d). Selections are never shed for the reserve; past the
deadline they stop too and needs_odds_refresh stays set (pending,
exit 3) -- fail closed, never silently ship stale.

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
"""
import argparse
import http.client
import json
import os
import re
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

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
RATE_LIMIT_COOLDOWN_S = 120.0
DEFAULT_DEADLINE_BUDGET_S = 300.0
CANDIDATE_SHED_RESERVE_S = 30.0


class RateLimitBreaker:
    """Shared 19411 circuit breaker for one refresh run.

    trip() blocks new network fetches for cooldown_s. Cache hits are
    not network fetches and stay allowed. skipped counts fetch_event
    calls turned away while blocked. Not thread-safe: refresh is
    single-threaded. clock_fn is injectable for tests.
    """

    def __init__(self, cooldown_s=RATE_LIMIT_COOLDOWN_S,
                 clock_fn=time.monotonic):
        self.cooldown_s = cooldown_s
        self.clock_fn = clock_fn
        self.rate_limited_until = None
        self.skipped = 0

    def is_blocked(self, now=None):
        if self.rate_limited_until is None:
            return False
        return (self.clock_fn() if now is None else now) \
            < self.rate_limited_until

    def trip(self, now=None):
        start = self.clock_fn() if now is None else now
        self.rate_limited_until = start + self.cooldown_s

    @property
    def tripped(self):
        return self.rate_limited_until is not None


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
            candidate_pace=None, breaker=None, deadline=None,
            clock_fn=time.monotonic):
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
    sels = [v for v in verdicts if isinstance(v, dict)
            and v.get("verdict") == "SELECTION"]
    needs = sorted((v for v in sels if v.get("needs_odds_refresh")),
                   key=_queue_priority)
    # F-346: already-fresh selections (batch/inventory check inside
    # the 2h gate) are not re-fetched per-event.
    rest = sorted((v for v in sels if not v.get("needs_odds_refresh")
                   and ((v.get("odds_age_hours") or 99) > 2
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
    tiers = [(needs, pace, False), (rest, pace, False),
             (candidates, candidate_pace, True)]
    stats = {"selections": len(sels), "needs_odds_refresh": len(needs),
             "candidates": len(candidates), "ok": 0, "gone": 0,
             "candidate_gone": 0, "failed": 0, "rate_limited": 0,
             "pending_needs": 0, "order": [],
             "breaker_tripped": False, "breaker_skipped": 0,
             "candidates_shed": 0, "deadline_hit": False,
             "deadline_skipped": 0}
    source = "book_fresh_%s" % date if date else "book_fresh"
    queue = [(v, base, cand) for tier, base, cand in tiers for v in tier]
    current_pace = queue[0][1] if queue else pace
    for index, (verdict, base_pace, is_candidate) in enumerate(queue):
        now = clock_fn()
        remaining = None if deadline is None else deadline - now
        if remaining is not None and remaining <= 0:
            stats["deadline_hit"] = True
            tail = queue[index:]
            stats["candidates_shed"] += sum(1 for _, _, c in tail if c)
            stats["deadline_skipped"] += sum(
                1 for _, _, c in tail if not c)
            break
        if is_candidate and (
                (breaker is not None and breaker.is_blocked(now))
                or (remaining is not None
                    and remaining <= CANDIDATE_SHED_RESERVE_S)):
            # Candidates shed first; they are the queue tail, so the
            # rest of the queue is candidates only.
            stats["candidates_shed"] += len(queue) - index
            break
        if breaker is not None and breaker.is_blocked(now):
            # Selection while blocked: no fetch, no pace sleep, flag
            # stays set (pending). Cooldown expiry mid-queue resumes.
            stats["breaker_skipped"] += 1
            continue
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
            if breaker is not None:
                # fetch_fn already exhausted its retries: trip.
                breaker.trip(clock_fn())
        if not _payload_usable(payload):
            stats["failed"] += 1
            if base_pace:
                current_pace = min(5.0, max(current_pace * 2,
                                            base_pace, 0.5))
        else:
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
                if is_candidate:
                    verdict["odds_check"]["candidate_fresh"] = True
        if current_pace and index < len(queue) - 1:
            wait = current_pace
            if deadline is not None:
                wait = min(wait, max(0.0, deadline - clock_fn()))
            if wait:
                sleep_fn(wait)
    stats["pending_needs"] = sum(
        1 for v in verdicts if isinstance(v, dict)
        and v.get("verdict") == "SELECTION"
        and v.get("needs_odds_refresh"))
    stats["breaker_tripped"] = bool(breaker is not None
                                    and breaker.tripped)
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


def _fetch_once(event_id, urlopen_fn, timeout=FETCH_TIMEOUT):
    url = EVENT_URL.format(urllib.parse.quote(str(event_id), safe=""))
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    })
    try:
        with urlopen_fn(request, timeout=timeout) as response:
            body = response.read()
        if isinstance(body, bytes):
            body = body.decode("utf-8", "replace")
        payload = json.loads(body)
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return payload if isinstance(payload, dict) else None


def fetch_event(event_id, cache_dir, cache_max_age=DEFAULT_CACHE_MAX_AGE,
                *, dry_run=False, urlopen_fn=urllib.request.urlopen,
                sleep_fn=time.sleep, max_attempts=MAX_ATTEMPTS,
                backoff_base=RETRY_BACKOFF_BASE,
                backoff_cap=RETRY_BACKOFF_CAP, now_fn=time.time,
                breaker=None, deadline=None, clock_fn=time.monotonic):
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
    if breaker is not None and breaker.is_blocked(clock_fn()):
        breaker.skipped += 1
        return None, _now_iso()
    payload = None
    for attempt in range(max_attempts):
        timeout = FETCH_TIMEOUT
        if deadline is not None:
            remaining = deadline - clock_fn()
            if remaining <= 0:
                return None, _now_iso()
            timeout = min(timeout, remaining)
        payload = _fetch_once(event_id, urlopen_fn, timeout=timeout)
        if payload and payload.get("bizCode") == RATE_LIMIT_BIZ_CODE:
            if attempt < max_attempts - 1:
                wait = min(backoff_base * (attempt + 1), backoff_cap)
                if deadline is not None and \
                        clock_fn() + wait >= deadline:
                    break  # retry could not start before deadline
                sleep_fn(wait)
                continue
            if breaker is not None:
                breaker.trip(clock_fn())  # ladder exhausted on 19411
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
                        page_size=LISTING_PAGE_SIZE, now_fn=_now_iso,
                        breaker=None, deadline=None,
                        clock_fn=time.monotonic):
    """{eventId: (payload, retrieved_at)} from chunked listing pages.

    One page carries 100 events with every requested market in the
    chunk; chunks merge by eventId. 19411 retries the page at
    3/6/9s (book_slips_api evidence), never the 60-120s event
    backoff that serialised 385 fixtures into the gate."""
    by_event = {}
    requests = 0

    def stopped():
        now = clock_fn()
        return ((breaker is not None and breaker.is_blocked(now))
                or (deadline is not None and now >= deadline))
    ids = [str(m) for m in dict.fromkeys(market_ids) if m is not None]
    for start in range(0, len(ids), chunk):
        if stopped():
            break
        part = ids[start:start + chunk]
        page, seen = 1, 0
        while page <= 40:
            if stopped():
                break
            url = LISTING_URL.format(
                urllib.parse.quote(",".join(part), safe=""),
                page_size, page)
            request = urllib.request.Request(url, headers={
                "User-Agent": USER_AGENT, "Accept": "application/json",
                "Origin": "https://www.sportybet.com",
                "Referer": "https://www.sportybet.com/ng/"})
            payload = None
            for attempt in range(4):
                if deadline is not None and clock_fn() >= deadline:
                    break
                requests += 1
                try:
                    with urlopen_fn(request, timeout=60) as response:
                        payload = json.loads(response.read())
                except (OSError, ValueError, http.client.HTTPException):
                    payload = None
                if isinstance(payload, dict) and payload.get(
                        "bizCode") == RATE_LIMIT_BIZ_CODE:
                    if attempt < 3:
                        wait = 3.0 * (attempt + 1)
                        if deadline is not None and \
                                clock_fn() + wait >= deadline:
                            break
                        sleep_fn(wait)
                        continue
                    if breaker is not None:
                        breaker.trip(clock_fn())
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
            if pace and not stopped():
                sleep_fn(pace)
        if pace and start + chunk < len(ids) and not stopped():
            sleep_fn(pace)
    return by_event, requests


def batch_refresh(verdicts, *, date=None, include_candidates=False,
                  batch_fn=fetch_listing_batch, now_fn=_now_iso,
                  breaker=None, deadline=None,
                  clock_fn=time.monotonic):
    """Refresh the whole queue from listing pages; return stats.

    Unresolved verdicts keep needs_odds_refresh for the per-event
    fallback tier -- batch failure never ships stale odds."""
    queue = [v for v in verdicts if isinstance(v, dict)
             and _book_as(v) and (v.get("verdict") == "SELECTION"
                                  or include_candidates)]
    market_ids = [_book_as(v).get("market_id") for v in queue]
    if batch_fn is fetch_listing_batch:
        by_event, requests = batch_fn(
            market_ids, breaker=breaker, deadline=deadline,
            clock_fn=clock_fn)
    else:
        by_event, requests = batch_fn(market_ids)
    source = "book_fresh_%s" % date if date else "book_fresh"
    stats = {"batch_queue": len(queue), "batch_requests": requests,
             "batch_ok": 0, "batch_gone": 0, "batch_unresolved": 0,
             "batch_breaker_tripped": bool(
                 breaker is not None and breaker.tripped),
             "batch_deadline_hit": bool(
                 deadline is not None and clock_fn() >= deadline)}
    for verdict in sorted(queue, key=_queue_priority):
        got = by_event.get(verdict.get("eventId"))
        if not got or not _payload_usable(got[0]):
            stats["batch_unresolved"] += 1
            continue
        outcome = _apply_payload(verdict, got[0], got[1], source, now_fn)
        if outcome == "ok":
            stats["batch_ok"] += 1
        elif verdict.get("verdict") == "SELECTION":
            mark_gone(verdict)
            stats["batch_gone"] += 1
        else:
            stats["batch_unresolved"] += 1
    return stats


def make_fetch_fn(run_dir, cache_max_age=DEFAULT_CACHE_MAX_AGE,
                  dry_run=False, max_attempts=MAX_ATTEMPTS,
                  breaker=None, deadline=None):
    cache_dir = os.path.join(os.fspath(run_dir), "raw", "odds")

    def fetch_fn(event_id):
        return fetch_event(event_id, cache_dir, cache_max_age,
                           dry_run=dry_run, max_attempts=max_attempts,
                           breaker=breaker, deadline=deadline)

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
    parser.add_argument("--cooldown", type=float,
                        default=RATE_LIMIT_COOLDOWN_S,
                        help="shared 19411 breaker cooldown seconds "
                             "(0 disables the breaker)")
    parser.add_argument("--deadline-budget", type=float,
                        default=DEFAULT_DEADLINE_BUDGET_S,
                        help="shared batch+per-event deadline budget "
                             "seconds (0 disables the deadline); "
                             "candidates shed into the tail reserve")
    parser.add_argument("--dry-run", action="store_true",
                        help="fetch and report counts, write nothing")
    return parser


def main(argv=None, fetch_fn=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cache_max_age < 0 or args.pace < 0 or (
            args.candidate_pace is not None and args.candidate_pace < 0) \
            or args.cooldown < 0 or args.deadline_budget < 0:
        parser.error("--cache-max-age, --pace, --cooldown and "
                     "--deadline-budget must be >= 0")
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
    # One breaker + one deadline shared across batch and per-event.
    breaker = (RateLimitBreaker(args.cooldown)
               if args.cooldown > 0 else None)
    deadline = (time.monotonic() + args.deadline_budget
                if args.deadline_budget > 0 else None)
    batch_stats = {}
    if args.batch and fetch_fn is None and not args.dry_run:
        batch_stats = batch_refresh(
            verdicts, date=args.date,
            include_candidates=args.candidates,
            breaker=breaker, deadline=deadline)
    if fetch_fn is None:
        fetch_fn = make_fetch_fn(run_dir, args.cache_max_age,
                                 dry_run=args.dry_run,
                                 max_attempts=args.max_attempts,
                                 breaker=breaker, deadline=deadline)
    stats = refresh(verdicts, fetch_fn, date=args.date, pace=args.pace,
                    include_candidates=args.candidates,
                    max_candidates=args.max_candidates,
                    candidate_pace=args.candidate_pace,
                    breaker=breaker, deadline=deadline)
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
    print("selections %d batch %s" % (stats["selections"], batch_stats),
          flush=True)
    if not args.dry_run:
        atomic_write_json(verdicts_path, doc, indent=1)
    print("DONE refresh ok=%(ok)d gone=%(gone)d failed=%(failed)d "
          "needs=%(needs_odds_refresh)d pending=%(pending_needs)d "
          "rate_limited=%(rate_limited)d shed=%(candidates_shed)d "
          "breaker_skipped=%(breaker_skipped)d "
          "deadline_hit=%(deadline_hit)s"
          "%(dry)s" % dict(stats, dry=" (dry-run)" if args.dry_run else ""),
          flush=True)
    return 3 if stats.get("pending_needs") else 0


if __name__ == "__main__":
    sys.exit(main())
