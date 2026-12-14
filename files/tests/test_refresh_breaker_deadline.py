"""Slice 1: shared 19411 breaker + deadline + candidate shedding
in refresh_selection_odds (14 Dec 2026).

Defaults pinned: cooldown 120s, deadline budget 300s, candidate
shed reserve 30s. Trip-on-exhaustion only; candidates shed before
selections; selections past deadline stay pending (fail closed).
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import refresh_selection_odds as r

PAY = {"bizCode": 10000, "data": {"markets": [
    {"id": "18", "specifier": "total=2.5", "outcomes": [
        {"desc": "Over 2.5", "odds": 1.9},
        {"desc": "Under 2.5", "odds": 1.9}]}]}}
LIMITED = {"bizCode": 19411}


def sel(**kw):
    v = dict(eventId="sr:match:1", verdict="SELECTION",
             market="Over/Under", outcome="Over 2.5", odds=2.0,
             confidence=60, implied_prob=50, value_edge=10,
             odds_age_hours=10,
             kickoff_wat="2026-12-14 18:00:00+01:00",
             odds_check={"book_odds": 2.0},
             bookAs={"market_id": "18", "market_name": "Over/Under",
                     "selection_desc": "Over 2.5",
                     "specifier": "total=2.5"})
    v.update(kw)
    return v


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


class Resp:
    def __init__(self, payload):
        self.body = json.dumps(payload).encode()

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


class DefaultsTest(unittest.TestCase):
    def test_defaults_pinned(self):
        self.assertEqual(r.RATE_LIMIT_COOLDOWN_S, 120.0)
        self.assertEqual(r.DEFAULT_DEADLINE_BUDGET_S, 300.0)
        self.assertEqual(r.CANDIDATE_SHED_RESERVE_S, 30.0)
        args = r.build_parser().parse_args(["--run-dir", "/tmp/x"])
        self.assertEqual(args.cooldown, 120.0)
        self.assertEqual(args.deadline_budget, 300.0)

    def test_breaker_block_expire(self):
        clock = Clock()
        b = r.RateLimitBreaker(clock_fn=clock)
        self.assertFalse(b.is_blocked())
        b.trip()
        self.assertTrue(b.tripped)
        clock.now += 119.0
        self.assertTrue(b.is_blocked())
        clock.now += 1.0
        self.assertFalse(b.is_blocked())
        self.assertTrue(b.tripped)  # history kept for reporting


class RefreshGuardTest(unittest.TestCase):
    def test_exhausted_19411_trips_and_sheds_candidates(self):
        clock = Clock()
        breaker = r.RateLimitBreaker(clock_fn=clock)
        needs = sel(eventId="sr:match:1", needs_odds_refresh=True)
        cand = sel(eventId="sr:match:2", verdict="NO_BET")
        cand2 = sel(eventId="sr:match:3", verdict="NO_BET")
        calls = []

        def fetch(eid):
            calls.append(eid)
            return LIMITED

        st = r.refresh([needs, cand, cand2], fetch, pace=0,
                       include_candidates=True, breaker=breaker,
                       deadline=clock.now + 300, clock_fn=clock)
        self.assertEqual(calls, ["sr:match:1"])  # candidates never fetched
        self.assertTrue(st["breaker_tripped"])
        self.assertEqual(st["candidates_shed"], 2)
        self.assertEqual(st["pending_needs"], 1)  # fail closed
        self.assertEqual(cand["verdict"], "NO_BET")
        self.assertIsNotNone(cand["market"])  # shed != gone

    def test_blocked_selection_skipped_then_resumes(self):
        clock = Clock()
        breaker = r.RateLimitBreaker(clock_fn=clock)
        breaker.trip()
        a = sel(eventId="sr:match:1", needs_odds_refresh=True)
        b = sel(eventId="sr:match:2", needs_odds_refresh=True,
                kickoff_wat="2026-12-14 19:00:00+01:00")
        calls = []

        def fetch(eid):
            calls.append(eid)
            return PAY

        st = r.refresh([a, b], fetch, pace=0, breaker=breaker,
                       clock_fn=clock)
        self.assertEqual(calls, [])
        self.assertEqual(st["breaker_skipped"], 2)
        self.assertEqual(st["pending_needs"], 2)
        clock.now += 121.0  # cooldown passed: fetching resumes
        st = r.refresh([a, b], fetch, pace=0, breaker=breaker,
                       clock_fn=clock)
        self.assertEqual(st["ok"], 2)
        self.assertEqual(st["pending_needs"], 0)

    def test_candidate_shed_into_tail_reserve_selection_kept(self):
        clock = Clock()
        needs = sel(eventId="sr:match:1", needs_odds_refresh=True)
        cand = sel(eventId="sr:match:2", verdict="NO_BET")
        calls = []
        # 20s left: inside the 30s candidate reserve, but the
        # selection still fetches (reserve sheds candidates only).
        st = r.refresh([needs, cand],
                       lambda eid: calls.append(eid) or PAY, pace=0,
                       include_candidates=True,
                       deadline=clock.now + 20, clock_fn=clock)
        self.assertEqual(calls, ["sr:match:1"])
        self.assertEqual((st["ok"], st["candidates_shed"]), (1, 1))
        self.assertFalse(st["deadline_hit"])

    def test_deadline_stops_queue_and_counts_tail(self):
        clock = Clock()
        a = sel(eventId="sr:match:1", needs_odds_refresh=True)
        b = sel(eventId="sr:match:2", needs_odds_refresh=True,
                kickoff_wat="2026-12-14 19:00:00+01:00")
        cand = sel(eventId="sr:match:3", verdict="NO_BET")

        def fetch(eid):
            clock.now += 400.0  # first fetch blows the budget
            return PAY

        st = r.refresh([a, b, cand], fetch, pace=0,
                       include_candidates=True,
                       deadline=1000.0 + 300, clock_fn=clock)
        self.assertTrue(st["deadline_hit"])
        self.assertEqual(st["deadline_skipped"], 1)
        self.assertEqual(st["candidates_shed"], 1)
        self.assertEqual(st["pending_needs"], 1)

    def test_no_breaker_no_deadline_legacy(self):
        cand = sel(eventId="sr:match:2", verdict="NO_BET")
        st = r.refresh([cand], lambda eid: PAY, pace=0,
                       include_candidates=True)
        self.assertEqual(st["ok"], 1)
        self.assertEqual(st["candidates_shed"], 0)
        self.assertFalse(st["breaker_tripped"])


class FetchEventGuardTest(unittest.TestCase):
    def test_blocked_skips_network_but_cache_still_serves(self):
        clock = Clock()
        breaker = r.RateLimitBreaker(clock_fn=clock)
        breaker.trip()
        with tempfile.TemporaryDirectory() as d:
            calls = []
            payload, _ = r.fetch_event(
                "sr:match:9", d, breaker=breaker, clock_fn=clock,
                urlopen_fn=lambda req, timeout=0: calls.append(1))
            self.assertIsNone(payload)
            self.assertEqual(calls, [])
            self.assertEqual(breaker.skipped, 1)
            r.atomic_write_json(os.path.join(d, "9.json"), PAY,
                                indent=None)
            payload, _ = r.fetch_event(
                "sr:match:9", d, breaker=breaker, clock_fn=clock,
                urlopen_fn=lambda req, timeout=0: calls.append(1))
            self.assertEqual(payload["bizCode"], 10000)
            self.assertEqual(calls, [])  # cache is not a network fetch

    def test_transient_19411_no_trip_exhausted_trips(self):
        clock = Clock()
        with tempfile.TemporaryDirectory() as d:
            seq = [LIMITED, PAY]
            breaker = r.RateLimitBreaker(clock_fn=clock)
            payload, _ = r.fetch_event(
                "sr:match:9", d, breaker=breaker, clock_fn=clock,
                sleep_fn=lambda s: None, max_attempts=2,
                urlopen_fn=lambda req, timeout=0: Resp(seq.pop(0)))
            self.assertEqual(payload["bizCode"], 10000)
            self.assertFalse(breaker.tripped)
            breaker2 = r.RateLimitBreaker(clock_fn=clock)
            payload, _ = r.fetch_event(
                "sr:match:8", d, breaker=breaker2, clock_fn=clock,
                sleep_fn=lambda s: None, max_attempts=2,
                urlopen_fn=lambda req, timeout=0: Resp(LIMITED))
            self.assertEqual(payload["bizCode"], 19411)
            self.assertTrue(breaker2.tripped)

    def test_deadline_caps_timeout_and_retry_sleep(self):
        clock = Clock()
        with tempfile.TemporaryDirectory() as d:
            timeouts, sleeps = [], []

            def urlopen(req, timeout=0):
                timeouts.append(timeout)
                return Resp(LIMITED)

            payload, _ = r.fetch_event(
                "sr:match:9", d, clock_fn=clock, deadline=1010.0,
                sleep_fn=sleeps.append, max_attempts=4,
                urlopen_fn=urlopen)
            self.assertEqual(timeouts, [10.0])  # shrunk to remaining
            self.assertEqual(sleeps, [])  # 10s backoff would cross
            self.assertEqual(payload["bizCode"], 19411)


class ListingGuardTest(unittest.TestCase):
    def test_listing_exhaustion_trips_shared_breaker(self):
        clock = Clock()
        breaker = r.RateLimitBreaker(clock_fn=clock)
        calls = []

        def urlopen(req, timeout=0):
            calls.append(1)
            return Resp(LIMITED)

        by, requests = r.fetch_listing_batch(
            ["18", "85", "59", "20", "90", "68", "14"],
            urlopen_fn=urlopen, sleep_fn=lambda s: None, pace=0,
            breaker=breaker, clock_fn=clock)
        self.assertEqual(by, {})
        self.assertEqual(requests, 4)  # one page ladder, then stop
        self.assertTrue(breaker.tripped)
        # Same breaker now sheds candidates in the per-event tier:
        cand = sel(eventId="sr:match:2", verdict="NO_BET")
        st = r.refresh([cand], lambda eid: PAY, pace=0,
                       include_candidates=True, breaker=breaker,
                       clock_fn=clock)
        self.assertEqual(st["candidates_shed"], 1)
        self.assertEqual(st["ok"], 0)

    def test_listing_deadline_stops_pages(self):
        clock = Clock()
        calls = []

        def urlopen(req, timeout=0):
            calls.append(1)
            clock.now += 400.0
            return Resp({"bizCode": 10000, "data": {
                "totalNum": 200,
                "tournaments": [{"events": [
                    {"eventId": "sr:match:1",
                     "markets": PAY["data"]["markets"]}]}]}})

        by, requests = r.fetch_listing_batch(
            ["18"], urlopen_fn=urlopen, sleep_fn=lambda s: None,
            pace=0, deadline=1300.0, clock_fn=clock)
        self.assertEqual(requests, 1)  # page 2 never starts
        self.assertIn("sr:match:1", by)


if __name__ == "__main__":
    unittest.main()
