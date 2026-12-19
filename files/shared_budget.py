#!/usr/bin/env python3
"""Shared rate budget, priority lanes, global breaker, dedup keys.

Staging copy only (19 Dec 2026). Nothing here is merged or live.
No network in this module: callers inject the fetch and the clock.

Rules carried from the measured evidence, never loosened here:
  - Listing pages: 1 call per 2.0s. 0.5s triggered bizCode 19411.
  - bizCode 19411 trips one breaker for every lane on the host.
    Cooldown 10s, doubling per trip, capped at 120s. A success
    resets the escalation. No lane retries inside a cooldown.
  - HTTP 429 is a hard stop for the run. No retry, no fallback
    fetch, no other lane. A new run builds a new budget.
  - Priority lanes share the one budget. Lanes order the queue.
    They never raise the rate: starts stay pace apart however
    many lanes are waiting.
  - Exact identity is market name + specifier + outcome.
    Market id alone is a group id and never identifies a leg.
"""
import heapq
import itertools
import re
import threading
import time
from dataclasses import dataclass, field
from enum import IntEnum

LISTING_PACE_S = 2.0        # proven clean; 0.5s tripped 19411
LISTING_PAGE_SIZE = 100     # events per pcUpcomingEvents page
LISTING_MARKET_CHUNK = 6    # 23 market ids gave HTTP 504
RATE_LIMIT_BIZ_CODE = 19411
OK_BIZ_CODES = (None, 10000)
BREAKER_BASE_S = 10.0
BREAKER_CAP_S = 120.0


class Priority(IntEnum):
    CLOSING_BOOKING = 0     # P0: closes die at kickoff, booking binds
    ACQUIRE_REFRESH = 1     # P1: board building
    LIVESCORE_LIVE = 2      # P2
    BACKFILL = 3            # P3: yields, pauses in pipeline windows


class HardStop429(Exception):
    """HTTP 429 seen. Stop every lane for this run."""


class DeadlineExceeded(Exception):
    """Next slot would start after the caller's deadline."""


def canonical_specifier(specifier):
    """Fold specifier dialects that name the same line.

    hcp=0:1 and hcp=-1 are the same handicap line (refresh code
    already folds them). total=2.5 and line=2.5 are the same total.
    Anything else stays exact, stripped. Empty stays empty.
    """
    text = str(specifier or "").strip()
    m = re.match(r"^hcp\s*=\s*(\d+)\s*:\s*(\d+)$", text)
    if m:
        return "hcp=%g" % (int(m.group(1)) - int(m.group(2)))
    m = re.match(r"^(total|line|hcp)\s*=\s*(-?\d+(?:\.\d+)?)$", text)
    if m:
        kind = "total" if m.group(1) in ("total", "line") else "hcp"
        return "%s=%g" % (kind, float(m.group(2)))
    return text


def exact_leg_key(event_id, market_name, specifier, outcome):
    """Identity of one booked leg. Fails closed on a missing part.

    Market id is deliberately absent: it is a group id (clean-sheet
    variants share one), so id + specifier + outcome can price the
    wrong product. Name + specifier + outcome is the product.
    """
    name = str(market_name or "").strip()
    desc = str(outcome or "").strip()
    if not event_id or not name or not desc:
        raise ValueError("exact leg identity needs event, market "
                         "name and outcome")
    return (str(event_id), name, canonical_specifier(specifier), desc)


def event_key(host, family, event_id):
    """Dedup key for one fetchable unit: host, family, identity."""
    if not host or not family or not event_id:
        raise ValueError("event key needs host, family and event id")
    return (str(host), str(family), str(event_id))


class GlobalBreaker:
    """One breaker per host. One 19411 stops every lane."""

    def __init__(self, base_s=BREAKER_BASE_S, cap_s=BREAKER_CAP_S):
        if base_s <= 0 or cap_s < base_s:
            raise ValueError("breaker needs 0 < base <= cap")
        self.base_s, self.cap_s = float(base_s), float(cap_s)
        self.trips = 0
        self.until = 0.0
        self.skipped = 0        # jobs deferred by the breaker
        self.hard_stopped = False

    def trip(self, now):
        """19411 seen at `now`. Returns the cooldown end time."""
        self.trips += 1
        cooldown = min(self.cap_s, self.base_s * (2 ** (self.trips - 1)))
        self.until = max(self.until, now + cooldown)
        return self.until

    def trip_429(self):
        self.hard_stopped = True

    def blocked(self, now):
        return now < self.until

    def remaining(self, now):
        return max(0.0, self.until - now)

    def success(self):
        """One clean response resets the escalation, not the clock:
        a cooldown already running still runs to its end."""
        self.trips = 0


@dataclass
class Job:
    key: tuple
    priority: Priority
    payload: object = None
    attempts: int = 0
    waiters: list = field(default_factory=list)


class SharedBudget:
    """One pace for one host family, priority-ordered queue.

    pace_s is the minimum gap between request starts across ALL
    lanes. Listing budgets refuse a pace under 2.0s at build time,
    so no caller can quietly speed the listing up.
    """

    def __init__(self, host, family, pace_s, *, min_pace_s=0.0,
                 breaker=None, now_fn=time.monotonic,
                 sleep_fn=time.sleep):
        if pace_s < min_pace_s:
            raise ValueError(
                "%s pace %.3fs is faster than the proven %.3fs floor"
                % (family, pace_s, min_pace_s))
        self.host, self.family = str(host), str(family)
        self.pace_s = float(pace_s)
        self.breaker = breaker or GlobalBreaker()
        self.now_fn, self.sleep_fn = now_fn, sleep_fn
        self._next_slot = 0.0
        self._queue = []        # heap of (priority, seq, job)
        self._seq = itertools.count()
        self._lock = threading.Lock()
        self.starts = []        # request start times, for proof

    @classmethod
    def listing(cls, host="sportybet.com", pace_s=LISTING_PACE_S,
                **kw):
        return cls(host, "listing", pace_s,
                   min_pace_s=LISTING_PACE_S, **kw)

    # -- single-slot reservation (sequential callers) -------------
    def acquire(self, priority=Priority.ACQUIRE_REFRESH,
                deadline=None):
        """Reserve the next start time. Sleeps until it arrives.

        Raises HardStop429 after a 429, DeadlineExceeded when the
        slot (pace or breaker cooldown) lands past the deadline.
        The caller reports the outcome with note_result().
        """
        with self._lock:
            if self.breaker.hard_stopped:
                raise HardStop429("HTTP 429 hard stop: %s %s"
                                  % (self.host, self.family))
            now = self.now_fn()
            start = max(now, self._next_slot, self.breaker.until)
            if deadline is not None and start > deadline:
                self.breaker.skipped += 1
                raise DeadlineExceeded(
                    "next %s slot %.1fs is past deadline %.1fs"
                    % (self.family, start, deadline))
            self._next_slot = start + self.pace_s
            self.starts.append(start)
        wait = start - self.now_fn()
        if wait > 0:
            self.sleep_fn(wait)
        return start

    def note_result(self, *, biz_code=None, http_status=None):
        """Feed one response back into the breaker."""
        if http_status == 429:
            self.breaker.trip_429()
            raise HardStop429("HTTP 429 hard stop: %s %s"
                              % (self.host, self.family))
        if biz_code == RATE_LIMIT_BIZ_CODE:
            return self.breaker.trip(self.now_fn())
        if biz_code in OK_BIZ_CODES and (http_status is None
                                         or http_status < 400):
            self.breaker.success()
        return None

    # -- priority queue (competing lanes) -------------------------
    def submit(self, job):
        """Queue a job. Same key already queued: join as a waiter,
        spend no second slot. Returns True when newly queued."""
        with self._lock:
            for _prio, _seq, queued in self._queue:
                if queued.key == job.key:
                    queued.waiters.extend(job.waiters or [job.payload])
                    # A closing waiter lifts the whole unit to P0.
                    if job.priority < queued.priority:
                        queued.priority = job.priority
                        heapq.heapify(self._queue)
                    return False
            heapq.heappush(self._queue,
                           (int(job.priority), next(self._seq), job))
            return True

    def run_queue(self, execute_fn, *, deadline=None,
                  max_attempts=4):
        """Drain the queue in priority order through the one pace.

        execute_fn(job) returns (status, value) with status one of
        "ok", "rate_limited" (19411), "http_429", "failed".
        A 19411 job is requeued behind the breaker cooldown and
        retried up to max_attempts, then reported failed. A 429
        cancels everything still queued. Jobs whose slot lands
        past the deadline are deferred, lowest priority first in
        practice because P0 drains first.
        Returns dict: done {key: value}, failed [key],
        deferred [key], cancelled_429 [key], requests int.
        """
        result = {"done": {}, "failed": [], "deferred": [],
                  "cancelled_429": [], "requests": 0}
        while True:
            with self._lock:
                if not self._queue:
                    return result
                # Re-sort: a waiter's priority lift may have moved
                # a job after its heap entry was pushed.
                self._queue.sort(key=lambda e: (int(e[2].priority),
                                                e[1]))
                _prio, _seq, job = heapq.heappop(self._queue)
            try:
                self.acquire(job.priority, deadline=deadline)
            except DeadlineExceeded:
                result["deferred"].append(job.key)
                with self._lock:
                    rest = [e[2] for e in self._queue]
                    self._queue.clear()
                result["deferred"].extend(j.key for j in rest)
                return result
            except HardStop429:
                result["cancelled_429"].append(job.key)
                with self._lock:
                    rest = [e[2] for e in self._queue]
                    self._queue.clear()
                result["cancelled_429"].extend(j.key for j in rest)
                return result
            job.attempts += 1
            result["requests"] += 1
            status, value = execute_fn(job)
            if status == "http_429":
                self.breaker.trip_429()
                result["cancelled_429"].append(job.key)
                with self._lock:
                    rest = [e[2] for e in self._queue]
                    self._queue.clear()
                result["cancelled_429"].extend(j.key for j in rest)
                return result
            if status == "rate_limited":
                self.breaker.trip(self.now_fn())
                if job.attempts < max_attempts:
                    with self._lock:
                        heapq.heappush(
                            self._queue,
                            (int(job.priority), next(self._seq), job))
                else:
                    result["failed"].append(job.key)
                continue
            if status == "ok":
                self.breaker.success()
                result["done"][job.key] = value
            else:
                result["failed"].append(job.key)


class SingleFlight:
    """Fetch each key once per run; every waiter shares the result.

    Failures are not cached: a later caller may retry. A 429
    result is never cached and never shared as data.
    """

    def __init__(self):
        self._cache = {}
        self.calls = 0
        self.shared = 0

    def get_or_call(self, key, fn):
        if key in self._cache:
            self.shared += 1
            return self._cache[key]
        self.calls += 1
        value = fn()
        if isinstance(value, dict) and value.get("http_status") == 429:
            raise HardStop429("HTTP 429 hard stop")
        if value is not None:
            self._cache[key] = value
        return value
