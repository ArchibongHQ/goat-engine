"""Refresh shipped selection odds from the book (F-340).

Repo-parameterised port of a one-off run-folder script: no run path
or date is baked in. For every SELECTION verdict, re-fetch the event
from the SportyBet Nigeria event endpoint (or a fresh-enough cached
copy under <run-dir>/raw/odds/), find the exact booked market /
specifier / outcome, and update the verdict odds in place. A shipped
market that is no longer offered is a pivot, not a no-bet (C-plus):
the best story-aligned / penalty-ranked replacement market still
offered in the fresh payload is assigned (board_gate
.assign_replacement, never Under, pivot recorded). Only when no
assignable replacement remains priced does the fixture become a
NO_BET, coded no_markets -- odds_check_gate is not a C-plus
exception and is never created (14 Dec 2026 board withheld).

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
import uuid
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
GONE_CODE = "no_markets"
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

_GONE_NULL_FIELDS = (
    "market", "outcome", "odds", "confidence", "value_edge",
    "raw_edge", "implied_prob", "combined_score", "bookAs",
    "market_id", "market_family", "p_fair_live", "edge_live_pts",
    "devig_method_live",
)


SNAPSHOT_WINDOW_SECONDS = 3600.0
PRICED_ARTEFACTS = ("slips.json", "early_slips.json",
                    "checklist.json", "report.html")


def _new_snapshot_id(now_fn=None):
    stamp = (now_fn or _now_iso)().replace("-", "").replace(":", "")
    return "snap-%s-%s" % (stamp, uuid.uuid4().hex[:8])


def _canonical_specifier(specifier):
    """(kind, line) with the hcp=X:Y dialect folded to X-Y."""
    text = str(specifier or "").strip()
    m = re.match(r"^hcp\s*=\s*(\d+)\s*:\s*(\d+)$", text)
    if m:
        return "hcp", float(int(m.group(1)) - int(m.group(2)))
    m = re.match(r"^(total|line|hcp)\s*=\s*(-?\d+(?:\.\d+)?)$", text)
    if m:
        return ("total" if m.group(1) in ("total", "line") else "hcp",
                float(m.group(2)))
    return (None, None) if text else ("", None)


def _specifier_matches(want, entry_specifier):
    if str(entry_specifier or "") == str(want or ""):
        return True
    want_kind, want_line = _canonical_specifier(want)
    entry_kind, entry_line = _canonical_specifier(entry_specifier)
    return (want_kind is not None and want_kind == entry_kind
            and want_line is not None and entry_line is not None
            and abs(want_line - entry_line) < 1e-9)


def _markets_of(payload):
    if isinstance(payload, dict):
        data = payload.get("data")
        return data.get("markets") or [] if isinstance(data, dict) else []
    return payload if isinstance(payload, list) else []


def _find_market(payload, book_as):
    """Inventory-exact market for a bookAs identity, or None.

    Tier 1: market_id + dialect-normalised specifier + outcome.
    Tier 2: the exact priced product (name + specifier + outcome)
    under a different id, unique -- 15 Dec Handicap 14/16, where
    the verdict carried market 16's Asian product under id 14 and
    exact-id matching dropped every such leg."""
    book_as = book_as or {}
    markets = [m for m in _markets_of(payload) if isinstance(m, dict)]
    desc = book_as.get("selection_desc")

    def has_outcome(m):
        return any(isinstance(o, dict) and o.get("desc") == desc
                   for o in m.get("outcomes") or [])

    for m in markets:
        if str(m.get("id")) == str(book_as.get("market_id")) \
                and _specifier_matches(book_as.get("specifier"),
                                       m.get("specifier")) \
                and has_outcome(m):
            return m
    if _canonical_specifier(book_as.get("specifier"))[0] != "hcp":
        return None
    exact = [m for m in markets
             if str(m.get("name") or "")
             == str(book_as.get("market_name") or "")
             and str(m.get("specifier") or "")
             == str(book_as.get("specifier") or "")
             and has_outcome(m)]
    return exact[0] if len(exact) == 1 else None


def _now_iso():
    return (datetime.now(timezone.utc)
            .isoformat(timespec="seconds").replace("+00:00", "Z"))


def find_price(payload, book_as):
    """Exact booked price from an event payload, or None if gone.

    The market is the inventory-exact product for the bookAs
    identity (see _find_market): dialect specifiers normalise
    (hcp=-1 == hcp=0:1) and a wrong market_id is repaired to the
    exact product, never to a same-line different-settlement
    market."""
    market = _find_market(payload, book_as)
    if market is None:
        return None
    for outcome in market.get("outcomes") or []:
        if isinstance(outcome, dict) and outcome.get("desc") == \
                (book_as or {}).get("selection_desc"):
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
    market = _find_market(payload, book_as)
    if market is not None:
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
        # Overlapping outcomes are not a partition: Double Chance
        # 1X/12/X2 inverse odds sum to ~2.17, Excluded Goals to ~5.
        # Proportional de-vig across them understates implied by
        # 2-5x and manufactures value edge (14 Dec 2026: Kampala
        # DC 12 @1.28 implied recorded 35.79%). A partition book
        # overround sits near 1.0-1.3; above that the implied is
        # not derivable this way -- return None and keep the
        # analysis-stage implied (coherence_gate repairs any
        # already-corrupted record from the best_line basis).
        # This is the non-partition fallback (metric_definitions):
        # never a fabricated fair price from overlapping outcomes.
        if total > 1.30:
            return None
        return round(100.0 * mine / total, 2) if mine and total else None
    return None


def mark_gone(verdict):
    """Turn a SELECTION whose shipped market vanished into a NO_BET.

    Last resort only: callers first try assign_replacement against
    the fresh payload. The original pick is kept under
    gated_original_pick for audit; the shipped fields are nulled so
    no stale market/odds/confidence can be booked or displayed.
    Code no_markets (a C-plus exception): no assignable market
    remains priced for this fixture."""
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
        "odds check and no assignable replacement market remains "
        "priced." % GONE_CODE)
    # Fresh-payload proof: events.json is the morning inventory
    # and still lists the markets; R21 must judge this no-bet on
    # the fresh check, not the stale packet (15 Dec Barrow).
    verdict["no_markets_proof"] = {
        "checked_at": _now_iso(), "source": "fresh_event_payload"}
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


def _apply_payload(verdict, payload, retrieved_at, source, now_fn,
                   snapshot_id=None):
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
    if snapshot_id:
        check["snapshot_id"] = snapshot_id
        verdict["odds_snapshot_id"] = snapshot_id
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
    # Odds/implied just moved: live de-vig fields must describe
    # this price, not the pre-refresh pick (14 Dec audit).
    if implied is not None:
        verdict["p_fair_live"] = round(implied / 100.0, 6)
        verdict["devig_method_live"] = "proportional_refresh"
        verdict["edge_live_pts"] = verdict.get("raw_edge")
        verdict.pop("devig_stale_cleared", None)
    elif isinstance(verdict.get("implied_prob"), (int, float)):
        # Non-partition refresh: analysis-stage implied kept (see
        # find_market_implied); live fields describe that basis.
        verdict["p_fair_live"] = round(
            verdict["implied_prob"] / 100.0, 6)
        verdict["devig_method_live"] = \
            "analysis_implied_kept_non_partition_refresh"
        verdict["edge_live_pts"] = verdict.get("raw_edge")
        verdict.pop("devig_stale_cleared", None)
    else:
        verdict["p_fair_live"] = None
        verdict["edge_live_pts"] = None
        verdict["devig_method_live"] = None
        verdict["devig_stale_cleared"] = \
            "refresh could not reprice implied"
    return "ok"


def _rescue_gone(verdict, payload, retrieved_at=None, source=None,
                 snapshot_id=None, now_fn=_now_iso):
    """Assign a replacement market still offered in the fresh
    payload; True when assigned. Board-gate import is lazy and
    defensive: a missing sibling falls back to mark_gone."""
    try:
        from board_gate import assign_replacement
    except Exception:
        return False

    def price_fn(cand):
        book_as = {"market_id": cand.get("market_id"),
                   "specifier": cand.get("specifier") or "",
                   "selection_desc": cand.get("outcome"),
                   "market_name": cand.get("market")}
        price = find_price(payload, book_as)
        if price is None:
            return None
        return price, find_market_implied(payload, book_as)

    try:
        # Slice 8: this path runs only because the shipped market
        # is gone from the fresh payload; price_fn is the live
        # booking-price check a runner-up promotion must pass.
        assigned = bool(assign_replacement(
            verdict, price_fn=price_fn, market_gone=True))
        if assigned:
            # The replacement was priced from this fresh payload:
            # stamp its odds check with this snapshot, never the
            # gone market's old checked_at (R32 span, 15 Dec).
            checked_at = retrieved_at or now_fn()
            check = verdict.get("odds_check")
            check = dict(check) if isinstance(check, dict) else {}
            check.update({
                "checked": True, "book_odds": verdict.get("odds"),
                "market": verdict.get("market"),
                "outcome": verdict.get("outcome"), "match": True,
                "odds_source": source or "book_fresh",
                "checked_at": checked_at})
            if snapshot_id:
                check["snapshot_id"] = snapshot_id
                verdict["odds_snapshot_id"] = snapshot_id
            verdict["odds_check"] = check
            verdict["odds_retrieved_at"] = checked_at
            verdict["odds_age_hours"] = _age_hours(checked_at,
                                                   now_fn())
            verdict.pop("needs_odds_refresh", None)
            verdict.pop("odds_snapshot_carried", None)
        return assigned
    except Exception:
        return False


def refresh(verdicts, fetch_fn, *, date=None, pace=0.0,
            sleep_fn=time.sleep, now_fn=_now_iso,
            include_candidates=False, max_candidates=0,
            candidate_pace=None, snapshot_id=None):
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
    # One fresh snapshot per refresh run (15 Dec withheld): every
    # repriced verdict carries the same snapshot_id, and a verdict
    # already stamped by this snapshot (batch tier) is not fetched
    # again. validate_board R32 fails a board whose selection
    # prices span more than the snapshot window.
    snapshot_id = snapshot_id or _new_snapshot_id(now_fn)
    sels = [v for v in verdicts if isinstance(v, dict)
            and v.get("verdict") == "SELECTION"
            and v.get("odds_snapshot_id") != snapshot_id]
    needs = sorted((v for v in sels if v.get("needs_odds_refresh")),
                   key=_queue_priority)
    # F-346: already-fresh selections (batch/inventory check inside
    # the 2h gate) are not re-fetched per-event.
    def _checked_age_hours(v):
        checked = (v.get("odds_check") or {}).get("checked_at")
        if not checked:
            return None
        try:
            return _age_hours(str(checked), now_fn())
        except Exception:
            return None

    # R32 (15 Dec final board): odds_age_hours is stamped when the
    # price was checked and then goes stale on the verdict; a
    # selection checked 18h ago still read age 0.5 and was carried
    # into the new snapshot without a fetch. Age is recomputed
    # from checked_at against now, every run.
    rest = sorted((v for v in sels if not v.get("needs_odds_refresh")
                   and ((_checked_age_hours(v) is None)
                        or _checked_age_hours(v)
                        > SNAPSHOT_WINDOW_SECONDS / 3600.0)),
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
    # Fresh selections skipped by the queue were priced inside the
    # snapshot window; carry them into this snapshot explicitly so
    # the board is one snapshot, not a partial stamp (R32).
    _queued = {id(v) for tier, _p in tiers for v in tier}
    for v in sels:
        if id(v) not in _queued:
            v["odds_snapshot_id"] = snapshot_id
            v["odds_snapshot_carried"] = True
    stats = {"selections": len(sels), "needs_odds_refresh": len(needs),
             "candidates": len(candidates), "ok": 0, "gone": 0,
             "candidate_gone": 0, "rescued": 0, "failed": 0,
             "rate_limited": 0,
             "pending_needs": 0, "order": [],
             "snapshot_id": snapshot_id}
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
        if retrieved_at and _payload_usable(payload) \
                and _age_hours(str(retrieved_at), now_fn()) \
                > SNAPSHOT_WINDOW_SECONDS / 3600.0:
            # A cached payload retrieved outside the snapshot
            # window would price this leg off an old snapshot
            # (R32 span). Fail closed: pending, never stale.
            payload = None
            stats["stale_cache"] = stats.get("stale_cache", 0) + 1
        if not _payload_usable(payload):
            stats["failed"] += 1
            if verdict.get("verdict") == "SELECTION":
                # A failed fetch must not leave a stale snapshot
                # stamp looking priced (R32 mixed snapshot, 15 Dec).
                verdict["needs_odds_refresh"] = True
                verdict.pop("odds_snapshot_id", None)
                verdict.pop("odds_snapshot_carried", None)
            if base_pace:
                current_pace = min(5.0, max(current_pace * 2,
                                            base_pace, 0.5))
        else:
            outcome = _apply_payload(verdict, payload, retrieved_at,
                                     source, now_fn,
                                     snapshot_id=snapshot_id)
            if outcome == "gone":
                if verdict.get("verdict") == "SELECTION":
                    stats["gone"] += 1
                    if _rescue_gone(verdict, payload,
                                    retrieved_at=retrieved_at,
                                    source=source,
                                    snapshot_id=snapshot_id,
                                    now_fn=now_fn):
                        stats["rescued"] += 1
                    else:
                        mark_gone(verdict)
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
                  snapshot_id=None):
    """Refresh the whole queue from listing pages; return stats.

    Unresolved verdicts keep needs_odds_refresh for the per-event
    fallback tier -- batch failure never ships stale odds."""
    queue = [v for v in verdicts if isinstance(v, dict)
             and _book_as(v) and (v.get("verdict") == "SELECTION"
                                  or include_candidates)]
    market_ids = [_book_as(v).get("market_id") for v in queue]
    by_event, requests = batch_fn(market_ids)
    source = "book_fresh_%s" % date if date else "book_fresh"
    snapshot_id = snapshot_id or _new_snapshot_id(now_fn)
    stats = {"batch_queue": len(queue), "batch_requests": requests,
             "batch_ok": 0, "batch_gone": 0, "batch_unresolved": 0,
             "snapshot_id": snapshot_id}
    for verdict in sorted(queue, key=_queue_priority):
        got = by_event.get(verdict.get("eventId"))
        if not got or not _payload_usable(got[0]):
            stats["batch_unresolved"] += 1
            continue
        outcome = _apply_payload(verdict, got[0], got[1], source, now_fn,
                                 snapshot_id=snapshot_id)
        if outcome == "ok":
            stats["batch_ok"] += 1
        elif verdict.get("verdict") == "SELECTION":
            stats["batch_gone"] += 1
            if _rescue_gone(verdict, got[0], retrieved_at=got[1],
                            source=source, snapshot_id=snapshot_id,
                            now_fn=now_fn):
                stats["batch_rescued"] = stats.get("batch_rescued", 0) + 1
            else:
                mark_gone(verdict)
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
    parser.add_argument("--regate", action=argparse.BooleanOptionalAction,
                        default=True,
                        help="re-apply board gate (no deferral) after "
                             "refresh so repriced picks are re-labelled "
                             "or fall through (15 Dec final board: "
                             "Zaragoza repriced into negative value "
                             "edge, unlabelled, validator FAIL). "
                             "--no-regate only for diagnostics.")
    parser.add_argument("--max-candidates", type=int, default=0)
    parser.add_argument("--pace", type=float, default=DEFAULT_PACE,
                        help="seconds to wait between selections")
    parser.add_argument("--invalidate-priced-board", action="store_true",
                        help="rename priced artefacts (slips/checklist/"
                             "report) aside before refreshing; without "
                             "it a refresh into a priced board is "
                             "refused (exit 4) so slips never price "
                             "off a stale snapshot")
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
    if not args.dry_run:
        booked = [n for n in os.listdir(run_dir)
                  if n == "codes.json"
                  or (n.startswith("booking_") and n.endswith(".json"))]
        priced = [n for n in PRICED_ARTEFACTS
                  if os.path.exists(os.path.join(run_dir, n))]
        if booked:
            print("refresh_selection_odds: refusing to refresh a "
                  "booked board (%s); reprice before booking, in "
                  "one snapshot, then validate" % ", ".join(booked),
                  file=sys.stderr)
            return 4
        if priced and not args.invalidate_priced_board:
            print("refresh_selection_odds: refusing to refresh into "
                  "a priced board (%s); rebuild slips after the "
                  "snapshot or pass --invalidate-priced-board"
                  % ", ".join(priced), file=sys.stderr)
            return 4
        if priced:
            stamp = _now_iso().replace("-", "").replace(":", "")
            for name in priced:
                os.replace(os.path.join(run_dir, name),
                           os.path.join(
                               run_dir,
                               "%s.pre-refresh-%s.bak" % (name, stamp)))
    snapshot_id = _new_snapshot_id()
    batch_stats = {}
    if args.batch and fetch_fn is None and not args.dry_run:
        batch_stats = batch_refresh(
            verdicts, date=args.date,
            include_candidates=args.candidates,
            snapshot_id=snapshot_id)
    if fetch_fn is None:
        # Cache reuse must stay inside the R32 snapshot window.
        fetch_fn = make_fetch_fn(
            run_dir,
            min(args.cache_max_age, SNAPSHOT_WINDOW_SECONDS - 300),
                                 dry_run=args.dry_run,
                                 max_attempts=args.max_attempts)
    stats = refresh(verdicts, fetch_fn, date=args.date, pace=args.pace,
                    include_candidates=args.candidates,
                    max_candidates=args.max_candidates,
                    candidate_pace=args.candidate_pace,
                    snapshot_id=snapshot_id)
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
          "rate_limited=%(rate_limited)d"
          "%(dry)s" % dict(stats, dry=" (dry-run)" if args.dry_run else ""),
          flush=True)
    return 3 if stats.get("pending_needs") else 0


if __name__ == "__main__":
    sys.exit(main())
