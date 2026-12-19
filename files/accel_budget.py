#!/usr/bin/env python3
"""Shared rate budget, priority lanes, global breaker, dedup.

Acceleration rollout 19 Dec 2026. Speed comes from batching and
dedup, never from a faster rate. Proven rates stay: SportyBet
listing 1 call per 2.0s, gismo 2 req/s aggregate. One budget per
host, priority lanes draw from it, first exhausted 19411 trips
the breaker for every lane. HTTP 429 is a hard stop.
"""
import math
import time
from dataclasses import dataclass, field

P0_CLOSING_BOOKING = 0
P1_ACQUIRE_REFRESH = 1
P2_LIVESCORE_LIVE = 2
P3_BACKFILL = 3

HOST_PACE = {
    "sportybet-listing": 2.0,
    "sportybet-event": 12.0,   # about 5 a minute sustained, proven ceiling
    "gismo": 0.5,              # 2 req/s aggregate, proven
}


@dataclass
class Unit:
    key: str
    host: str
    priority: int = P1_ACQUIRE_REFRESH
    payload: dict = field(default_factory=dict)


def dedup(units):
    """Fetch each identity once, share with every waiter."""
    seen, out = {}, []
    for u in units:
        if u.key in seen:
            seen[u.key].payload.setdefault("waiters", []).append(
                u.payload.get("waiter"))
        else:
            seen[u.key] = u
            out.append(u)
    return out


def listing_pages(n_events, market_ids, chunk=6, page_size=100):
    """pcUpcomingEvents pages: 100 events a page, market ids chunked
    by 6 because 23 ids gave HTTP 504 (measured, F-346)."""
    if n_events <= 0:
        return 0
    chunks = math.ceil(len(set(market_ids)) / chunk) if market_ids else 1
    return chunks * math.ceil(n_events / page_size)


def contract(doc):
    """bizCode 10000 or absent is data. 19411 is rate limited,
    never data, never an empty page. Anything else rejects."""
    if not isinstance(doc, dict):
        return "reject"
    biz = doc.get("bizCode")
    if biz is None or biz == 10000:
        return "data"
    if biz == 19411:
        return "rate_limited"
    return "reject"


class HardStop(Exception):
    """HTTP 429. Stop this host for the run, no retry."""


class Breaker:
    """Global per-host 19411 breaker, cooldown 10s doubling to 120s."""

    def __init__(self, base=10.0, cap=120.0):
        self.base, self.cap = base, cap
        self.until, self.trips = 0.0, 0

    def trip(self, now):
        self.trips += 1
        self.until = now + min(self.cap, self.base * (2 ** (self.trips - 1)))
        return self.until

    def blocked(self, now):
        return now < self.until

    def success(self):
        self.trips = 0


class Budget:
    """One aggregate pace per host. Lanes hide latency only, they
    never raise the rate. Priority decides who goes first when
    units queue; backfill yields to closing and booking."""

    def __init__(self, host, pace=None, clock=time.monotonic, sleep=time.sleep):
        self.host = host
        self.pace = HOST_PACE[host] if pace is None else pace
        self.clock, self.sleep = clock, sleep
        self.next_at = 0.0
        self.breaker = Breaker()
        self.calls = 0
        self.rate_limited = 0

    def wait_turn(self, deadline=None):
        now = self.clock()
        wait = max(0.0, self.next_at - now, self.breaker.until - now)
        if deadline is not None and now + wait > deadline:
            return False
        if wait > 0:
            self.sleep(wait)
        self.next_at = self.clock() + self.pace
        self.calls += 1
        return True

    def note(self, doc, http_status=None):
        if http_status == 429:
            raise HardStop(self.host)
        verdict = contract(doc)
        if verdict == "rate_limited":
            self.rate_limited += 1
            self.breaker.trip(self.clock())
        elif verdict == "data":
            self.breaker.success()
        return verdict


def order(units):
    """Priority first, stable inside a lane."""
    return sorted(units, key=lambda u: u.priority)
