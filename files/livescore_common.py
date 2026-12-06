#!/usr/bin/env python3
"""Shared HTTP layer for the G.O.A.T. livescore fetcher (Phase A).

Provenance: LIVESCORE-REA-AUDIT.md §4.1 (working call), §10.3 (rate
pacing, failure handling, do-not-use list), §11.1 (script proposal).
Audit date: 5 Dec 2026.

Hard rules (audit §10.3, do-not-use list):
  * Host is ALWAYS https://stats.fn.sportradar.com/sportybet — never
    sh.fn.sportradar.com (403 in every combination tried), never the
    alias ``sportybet2`` on stats.fn (truncated invalid JSON).
  * Browser User-Agent only. No token, no Referer, no cookie.
  * Never call match_markets / unified_sport_matches_markets (proven
    empty), stats_match_head2head (proven empty shell), or the ?_data=
    loader route (returns HTML). Never fetch match_statistics /
    timelines via livescore — the fix round's gismo path owns them.

Transport rule (pipeline rule, from closing_odds.py): SportyBet calls
go through curl via subprocess, because urllib truncates/drops
responses on this egress path. For consistency the gismo host is also
fetched with curl here, even though urllib works for it — one
transport, one failure mode, one log shape.

Failure semantics (audit §10.3):
  * bizCode is checked on EVERY SportyBet response body. A 19411 body
    arrives as HTTP 200 valid JSON — it is a retry, never data, never
    cached as data.
  * An HTTP 200 with a valid-JSON empty shell is a VALID answer
    (``empty_no_coverage``) and is never retried.
  * A JSON parse failure is an error (retried, then recorded).
  * Timeouts: ONE retry after 8 s, then record and move on.
  * Other transport/HTTP errors: retry with backoff 2 s / 8 s / 30 s,
    max 3 attempts. (With the default max of 3 attempts only the 2 s
    and 8 s gaps occur; the 30 s gap applies if a caller raises the
    attempt count. The schedule is written out in full so the intent
    survives a max-attempts change.)

Rate pacing: a global token bucket, <=2 req/s by default, shared
across all calls in a run. The sustained rate above ~2 req/s is
UNPROVEN (Slice 2 only ran a 10-call burst) — do not raise it on the
basis of the burst.
"""

import json
import os
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

# ---------------------------------------------------------------- constants

GISMO_BASE = "https://stats.fn.sportradar.com/sportybet/en/Africa:Lagos/gismo/"
GISMO_TZ = "Africa:Lagos"

SPORTYBET_EVENT_URL = (
    "https://www.sportybet.com/api/ng/factsCenter/event"
    "?eventId={eid}&productId=3"
)

# Browser User-Agent only — the only header the gismo host needs.
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"

WAT = ZoneInfo("Africa/Lagos")

DEFAULT_RATE = 2.0          # req/s, global token bucket (audit §10.3)
MAX_ATTEMPTS = 3            # attempts per call, incl. the first try
BACKOFFS = (2.0, 8.0, 30.0)  # seconds between attempts 1->2, 2->3, 3->4
TIMEOUT_RETRY_AFTER_S = 8.0  # the single timeout retry waits this long

TIMEOUT_DAYLIST_S = 30      # audit §10.3 per-feed timeouts
TIMEOUT_PER_FIXTURE_S = 15
TIMEOUT_EVENT_RECHECK_S = 15

DAYLIST_TTL_S = 20          # day-list _maxage is 20 s (Slice 2 §1)
RECHECK_CAP = 20            # event re-checks per run (audit §8.2)
MIDDAY_RECHECK_CAP = 60    # midday pass: real diff is 391 ids, not the audit's "<20"
CROSSCHECK_WALL_CAP_S = 300  # audit §8.2: crosscheck budget 5 min (enforced)
MIDDAY_WALL_CAP_S = 300       # midday pass budget 5 min (enforced)

# bizCode values on the SportyBet event endpoint.
BIZ_OK = 10000
BIZ_NOT_OFFERED = 19000
BIZ_RATE_LIMITED = 19411


# ---------------------------------------------------------------- rate limit

class RateLimiter:
    """Thread-safe token bucket. ``rate`` is req/s; rate <= 0 disables it.

    One instance is shared across every call in a run so the <=2 req/s
    ceiling is global, not per feed (audit §10.3).
    """

    def __init__(self, rate=DEFAULT_RATE):
        self.rate = float(rate)
        self._lock = threading.Lock()
        self._tokens = float(rate)  # start full: first burst is free
        self._updated = time.monotonic()

    def acquire(self):
        if self.rate <= 0:
            return
        with self._lock:
            now = time.monotonic()
            elapsed = now - self._updated
            self._updated = now
            self._tokens = min(self.rate, self._tokens + elapsed * self.rate)
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return
            wait = (1.0 - self._tokens) / self.rate
            self._tokens = 0.0
        time.sleep(wait)


class NullRateLimiter:
    """No pacing. Tests only — never used by a live run."""

    def acquire(self):
        return


# ---------------------------------------------------------------- fetch result

class FetchResult:
    """One HTTP call's outcome, in the vocabulary the log file uses."""

    def __init__(self, url, status=None, doc=None, raw_bytes=0,
                 error=None, outcome="error", attempts=1, seconds=0.0,
                 biz_code=None):
        self.url = url
        self.status = status          # HTTP status, or None on transport failure
        self.doc = doc                # parsed JSON dict, or None
        self.raw_bytes = raw_bytes
        self.error = error            # short error string, or None
        self.outcome = outcome        # ok | empty_no_coverage | timeout |
        #                             # rate_limited_unresolved | error
        self.attempts = attempts
        self.seconds = seconds
        self.biz_code = biz_code

    def log_entry(self, feed, ref=None):
        return {
            "feed": feed,
            "ref": ref,
            "url": self.url,
            "http_status": self.status,
            "bizCode": self.biz_code,
            "bytes": self.raw_bytes,
            "seconds": round(self.seconds, 2),
            "attempts": self.attempts,
            "outcome": self.outcome,
            "error": self.error,
        }


def _curl_once(url, timeout):
    """One curl invocation. Returns (http_status, body_bytes, error).

    ``error`` is "timeout" when curl exits 28 (or the subprocess times
    out), a short string for other curl failures, else None. The HTTP
    status is recovered with -w so a transport failure and an HTTP
    error are never confused.
    """
    cmd = ["curl", "-sS", "--max-time", str(timeout),
           "-H", "User-Agent: %s" % UA,
           "-H", "Accept: application/json",
           "-w", "\n%{http_code}", url]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout + 10)
    except subprocess.TimeoutExpired:
        return None, b"", "timeout"
    except OSError as exc:
        return None, b"", "curl_spawn: %s" % exc
    out = proc.stdout or b""
    if b"\n" in out:
        body, _, code = out.rpartition(b"\n")
    else:
        body, code = out, b""
    try:
        http_status = int(code.strip())
    except ValueError:
        http_status = None
    if proc.returncode == 28:
        return http_status, body, "timeout"
    if proc.returncode != 0:
        err = (proc.stderr or b"").decode("utf-8", "replace").strip()
        return http_status, body, "curl_exit_%d: %s" % (proc.returncode, err[:200])
    return http_status, body, None


def curl_json(url, timeout, limiter=None, sleep_fn=time.sleep,
              max_attempts=MAX_ATTEMPTS):
    """GET ``url`` as JSON with the audit retry rules.

    Returns a FetchResult. A 200 with valid JSON is ``ok``; a 200 with
    valid JSON that carries no data (empty shell) is
    ``empty_no_coverage`` and is NOT retried; a parse failure, a
    timeout, or a transport/HTTP error is retried per the rules in the
    module docstring and ends as ``timeout`` or ``error``.
    """
    attempts = 0
    started = time.monotonic()
    timed_out_once = False
    while True:
        attempts += 1
        if limiter is not None:
            limiter.acquire()
        status, body, error = _curl_once(url, timeout)
        if error == "timeout" and not timed_out_once:
            # One retry after 8 s, then record and move on (audit §10.3).
            timed_out_once = True
            if attempts < max_attempts:
                sleep_fn(TIMEOUT_RETRY_AFTER_S)
                continue
        if error == "timeout" and timed_out_once:
            # Second timeout after the one permitted retry: return now
            # instead of falling through to the generic error branch
            # (which would retry it a second time).
            return FetchResult(url, status=status, raw_bytes=len(body),
                               error=error, outcome="timeout",
                               attempts=attempts,
                               seconds=time.monotonic() - started)
        if error is not None:
            if attempts < max_attempts:
                sleep_fn(BACKOFFS[min(attempts - 1, len(BACKOFFS) - 1)])
                continue
            return FetchResult(url, status=status, raw_bytes=len(body),
                               error=error,
                               outcome="timeout" if error == "timeout" else "error",
                               attempts=attempts,
                               seconds=time.monotonic() - started)
        if status != 200:
            if attempts < max_attempts:
                sleep_fn(BACKOFFS[min(attempts - 1, len(BACKOFFS) - 1)])
                continue
            return FetchResult(url, status=status, raw_bytes=len(body),
                               error="http_%s" % status, outcome="error",
                               attempts=attempts,
                               seconds=time.monotonic() - started)
        try:
            doc = json.loads(body.decode("utf-8") or "")
        except (ValueError, UnicodeDecodeError) as exc:
            if attempts < max_attempts:
                sleep_fn(BACKOFFS[min(attempts - 1, len(BACKOFFS) - 1)])
                continue
            return FetchResult(url, status=status, raw_bytes=len(body),
                               error="json_parse: %s" % exc, outcome="error",
                               attempts=attempts,
                               seconds=time.monotonic() - started)
        if not isinstance(doc, dict):
            # A non-object body is a parse failure, not a final
            # answer — retry it on the parse-failure schedule.
            if attempts < max_attempts:
                sleep_fn(BACKOFFS[min(attempts - 1, len(BACKOFFS) - 1)])
                continue
            return FetchResult(url, status=status, doc=None,
                               raw_bytes=len(body),
                               error="json_not_object", outcome="error",
                               attempts=attempts,
                               seconds=time.monotonic() - started)
        outcome = "empty_no_coverage" if _is_empty_doc(doc) else "ok"
        return FetchResult(url, status=status, doc=doc, raw_bytes=len(body),
                           outcome=outcome, attempts=attempts,
                           seconds=time.monotonic() - started)


def _is_empty_doc(doc):
    """True when a 200 JSON body carries no data at all.

    The gismo envelope is {"doc": [...]}; an empty shell is a doc list
    whose data sections hold nothing (e.g. no realcategories, no
    matches). A doc that parses but is structurally empty is a valid
    answer, never an error — but this generic check only fires for the
    unambiguous cases; feed parsers make the final empty call.
    """
    docs = doc.get("doc")
    if isinstance(docs, list) and not docs:
        return True
    return False


# ---------------------------------------------------------------- bizCode

def biz_code_of(doc):
    """bizCode from a SportyBet response body, or None if absent."""
    if not isinstance(doc, dict):
        return None
    biz = doc.get("bizCode")
    try:
        return int(biz)
    except (TypeError, ValueError):
        return None


def fetch_sportybet_event(event_id, timeout=TIMEOUT_EVENT_RECHECK_S,
                          limiter=None, sleep_fn=time.sleep,
                          max_attempts=MAX_ATTEMPTS):
    """One read-only SportyBet event-endpoint GET, 19411-aware.

    Returns (FetchResult, biz_code, data_dict_or_None). A 19411 body is
    retried (backoff 2 s / 8 s, max 3 attempts) and NEVER returned as
    data; after the attempts are spent the outcome is
    ``rate_limited_unresolved`` and data is None. Any other non-10000
    bizCode is returned with its data (19000 carries no data key) so
    the caller can classify it — the caller, not this function, decides
    the verdict. A 10000 body without a ``data`` dict is an error.
    """
    from urllib.parse import quote
    url = SPORTYBET_EVENT_URL.format(eid=quote(event_id, safe=""))
    attempts = 0
    started = time.monotonic()
    while True:
        attempts += 1
        result = curl_json(url, timeout, limiter=limiter,
                           sleep_fn=sleep_fn, max_attempts=1)
        result.attempts = attempts
        result.seconds = time.monotonic() - started
        biz = biz_code_of(result.doc)
        result.biz_code = biz
        if result.outcome == "empty_no_coverage":
            # A valid empty answer (no coverage), not an error —
            # the caller classifies it, never treats it as data.
            return result, None, None
        if result.outcome == "timeout":
            # Audit §10.3: one retry after 8 s, then record and move
            # on. (The inner curl_json runs max_attempts=1, so the
            # outer loop is the only retry: attempts==1 is the first
            # timeout, attempts==2 the second.)
            if attempts < 2:
                sleep_fn(TIMEOUT_RETRY_AFTER_S)
                continue
            return result, biz, None
        if result.outcome == "error":
            # Transport/parse failure on the re-check path: one call's
            # failure must not block the other re-checks; the caller
            # records event_check_failed. Retry here only within the
            # attempt budget, on the same backoff schedule.
            if attempts < max_attempts:
                sleep_fn(BACKOFFS[min(attempts - 1, len(BACKOFFS) - 1)])
                continue
            return result, biz, None
        if biz == BIZ_RATE_LIMITED:
            if attempts < max_attempts:
                sleep_fn(BACKOFFS[min(attempts - 1, len(BACKOFFS) - 1)])
                continue
            result.outcome = "rate_limited_unresolved"
            result.error = "bizCode 19411 persisted after %d attempts" % attempts
            return result, biz, None
        if biz is not None and biz != BIZ_OK:
            # 19000 (not offered) and any other bizCode: a real answer,
            # not data. Return it for the caller to classify.
            result.outcome = "ok"
            return result, biz, None
        data = (result.doc or {}).get("data")
        if not isinstance(data, dict):
            result.outcome = "error"
            result.error = "bizCode 10000 without a data dict"
            return result, biz, None
        result.outcome = "ok"
        return result, biz, data


# ---------------------------------------------------------------- day-list cache

def daylist_cache_path(run_dir, date):
    """raw/livescore/daylist_<date>.json under the run dir."""
    return os.path.join(run_dir, "raw", "livescore", "daylist_%s.json" % date)


def load_cached_daylist(path, ttl_s=DAYLIST_TTL_S, now=None):
    """Return the cached day-list doc, or None.

    TTL rule (audit §11.1: the feed's _maxage is 20 s): a file written
    within the last ``ttl_s`` seconds — i.e. by this same run, moments
    ago — may be re-read instead of re-fetching. A file from another
    run is stale by definition (its mtime is older than the TTL) and
    is NEVER reused; the caller fetches fresh. ``now`` is an epoch
    float, injectable for tests.
    """
    if not path or not os.path.exists(path):
        return None
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    now = time.time() if now is None else now
    if mtime > now or now - mtime > ttl_s:
        # A future mtime (clock set back, file copied from another
        # host) is stale by definition — never resurrect it.
        return None
    try:
        with open(path) as f:
            doc = json.load(f)
    except (ValueError, OSError):
        return None
    if not isinstance(doc, dict):
        return None
    return doc


# ---------------------------------------------------------------- time helpers

def wat_day_bounds(date_str):
    """(start, end) aware datetimes bounding the WAT calendar day."""
    day = datetime.strptime(date_str, "%Y-%m-%d").date()
    start = datetime(day.year, day.month, day.day, tzinfo=WAT)
    return start, start + timedelta(days=1)


def uts_to_wat_iso(uts):
    """Epoch seconds -> WAT ISO timestamp (seconds precision)."""
    try:
        return datetime.fromtimestamp(int(uts), tz=WAT).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def now_wat_iso():
    return datetime.now(WAT).isoformat(timespec="seconds")


# ---------------------------------------------------------------- fetch log

def atomic_write_json(path, obj, indent=1):
    """Write JSON atomically: temp file in the same directory +
    os.replace, so a reader never sees a truncated half-write.
    A torn diff once misclassified a midday id as new; a torn cache
    is re-fetched, but atomicity costs nothing here. Returns path.
    """
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=parent or ".")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(obj, f, indent=indent)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def write_fetch_log(path, entries, run_totals=None):
    """Write the per-call fetch log JSON (audit §11.1 schema)."""
    payload = {
        "generated_at_wat": now_wat_iso(),
        "calls": entries,
        "totals": run_totals or {
            "calls": len(entries),
            "ok": sum(1 for e in entries if e.get("outcome") == "ok"),
            "empty": sum(1 for e in entries if e.get("outcome") == "empty_no_coverage"),
            "failed": sum(1 for e in entries
                           if e.get("outcome") in ("error", "timeout",
                                                    "rate_limited_unresolved",
                                                    "event_check_rate_limited",
                                                    "event_check_failed")),
            "wall_clock_s": round(sum(e.get("seconds", 0) for e in entries), 2),
        },
    }
    return atomic_write_json(path, payload)
