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
GONE_CODE = "odds_check_gate"
GONE_BUCKET = "no_value"
RATE_LIMIT_BIZ_CODE = 19411
OK_BIZ_CODES = (None, 10000)
DEFAULT_CACHE_MAX_AGE = 3600.0
DEFAULT_PACE = 0.4
MAX_ATTEMPTS = 4
RETRY_BACKOFF_BASE = 60.0
RETRY_BACKOFF_CAP = 120.0
FETCH_TIMEOUT = 30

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


def refresh(verdicts, fetch_fn, *, date=None, pace=0.0,
            sleep_fn=time.sleep, now_fn=_now_iso,
            include_candidates=False, max_candidates=0):
    """Refresh SELECTION odds in place; return ok/gone/failed counts.

    fetch_fn(event_id) returns the event payload dict or None. A
    fetch failure (exception, missing payload, non-OK bizCode, no
    markets) leaves the verdict untouched and counts as failed: a
    network problem must never gate a pick. Only a usable payload
    in which the exact booked market/outcome is absent gates it."""
    selections = [v for v in verdicts
                  if isinstance(v, dict) and v.get("verdict") == "SELECTION"]
    candidates = []
    if include_candidates:
        candidates = [v for v in verdicts if isinstance(v, dict)
                      and v.get("verdict") != "SELECTION"
                      and (v.get("bookAs") or v.get("story_pick"))
                      and (v.get("odds_age_hours") or 0) > 2]
        candidates.sort(key=_candidate_priority)
        if max_candidates:
            candidates = candidates[:max_candidates]
    queue = selections + candidates
    stats = {"selections": len(selections), "candidates": len(candidates),
             "ok": 0, "gone": 0, "failed": 0, "order": []}
    current_pace = pace
    source = "book_fresh_%s" % date if date else "book_fresh"
    for index, verdict in enumerate(queue):
        stats["order"].append(verdict.get("eventId"))
        event_id = verdict.get("eventId")
        payload = None
        if event_id:
            try:
                payload = fetch_fn(event_id)
            except Exception:
                payload = None
        if not _payload_usable(payload):
            stats["failed"] += 1
            current_pace = min(5.0, max(current_pace * 2, pace, 0.5)) if pace else current_pace
        else:
            price = find_price(payload, verdict.get("bookAs") or {})
            if price is None:
                mark_gone(verdict)
                stats["gone"] += 1
            else:
                verdict["odds"] = price
                check = verdict.get("odds_check")
                check = dict(check) if isinstance(check, dict) else {}
                check.update({
                    "checked": True,
                    "book_odds": price,
                    "story_odds": check.get("story_odds") or price,
                    "match": True,
                    "odds_source": source,
                })
                verdict["odds_check"] = check
                verdict["odds_retrieved_at"] = now_fn()
                verdict["odds_age_hours"] = 0.0
                stats["ok"] += 1
                current_pace = pace
                if verdict in candidates:
                    check["candidate_fresh"] = True
                    verdict["odds_check"] = check
        if current_pace and index < len(queue) - 1:
            sleep_fn(current_pace)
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
                return cached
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
    return payload


def make_fetch_fn(run_dir, cache_max_age=DEFAULT_CACHE_MAX_AGE,
                  dry_run=False):
    cache_dir = os.path.join(os.fspath(run_dir), "raw", "odds")

    def fetch_fn(event_id):
        return fetch_event(event_id, cache_dir, cache_max_age,
                           dry_run=dry_run)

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
    parser.add_argument("--max-candidates", type=int, default=0)
    parser.add_argument("--pace", type=float, default=DEFAULT_PACE,
                        help="seconds to wait between selections")
    parser.add_argument("--dry-run", action="store_true",
                        help="fetch and report counts, write nothing")
    return parser


def main(argv=None, fetch_fn=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cache_max_age < 0 or args.pace < 0:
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
    if fetch_fn is None:
        fetch_fn = make_fetch_fn(run_dir, args.cache_max_age,
                                 dry_run=args.dry_run)
    stats = refresh(verdicts, fetch_fn, date=args.date, pace=args.pace, include_candidates=args.candidates, max_candidates=args.max_candidates)
    print("selections %d" % stats["selections"], flush=True)
    if not args.dry_run:
        atomic_write_json(verdicts_path, doc, indent=1)
    print("DONE refresh ok=%(ok)d gone=%(gone)d failed=%(failed)d"
          "%(dry)s" % dict(stats, dry=" (dry-run)" if args.dry_run else ""),
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
