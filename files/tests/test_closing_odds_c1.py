#!/usr/bin/env python3
"""C1 tests: the shared 19411 circuit breaker in closing_odds.py.

Covers the C1 mechanism landed 6 Dec 2026 (trip-on-exhaustion
decided 6 Dec 2026): after a fetch whose retry ladder is exhausted
with 19411 as the final outcome, the shared RateLimitBreaker skips
new fetch attempts until the 120s cooldown passes, so one rate-limit
storm cannot burn the whole tick's budget on retry ladders. A
transient 19411 that recovers mid-event does not trip it. The breaker
is per-tick state (a fresh instance per capture_due / main() call); a
new tick starts fresh. The ladder itself is unchanged for an event
that IS attempted.

These tests go through closing_odds.py ONLY (fetch_event,
capture_due, RateLimitBreaker, main) -- closing_snapshot_driver is
never imported here.

The clock is virtual, never real sleeps: time.monotonic is a scripted
clock and time.sleep advances it, so a 19411 storm runs in
milliseconds. closing_odds does `import time`, so patching
time.monotonic once covers it.

Run (from the files dir):
    python3 -m unittest tests.test_closing_odds_c1
"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

LIVE_DIR = "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files"
MODULES_DIR = os.environ.get("E3_MODULES_DIR", LIVE_DIR)
sys.path.insert(0, MODULES_DIR)

import closing_odds as co

TMPROOT = os.environ.get("E3_TMPDIR") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "tmp")
os.makedirs(TMPROOT, exist_ok=True)

NOW = datetime(2026, 12, 2, 11, 40, tzinfo=timezone.utc)


def _payload():
    return {"bizCode": 10000,
            "data": {"markets": [{"id": "1", "name": "1X2", "specifier": "",
                                  "outcomes": [{"desc": "Home", "odds": 2.44,
                                                "isActive": True},
                                               {"desc": "Draw", "odds": 3.59,
                                                "isActive": True},
                                               {"desc": "Away", "odds": 3.03,
                                                "isActive": True}]}]}}


def _rate_limited_payload():
    return {"bizCode": 19411, "message": "rate limit"}


def _selection(event_id, mins, now=NOW):
    ko = (now + timedelta(minutes=mins)).isoformat().replace("+00:00", "Z")
    return {"eventId": event_id, "home": "A", "away": "B",
            "league": "Test League", "kickoff_wat": ko,
            "verdict": "SELECTION", "market": "1X2", "market_family": "1x2",
            "market_id": "1", "specifier": "", "outcome": "Home",
            "odds": 2.44, "confidence": 70, "raw_prob": 70.0,
            "raw_edge": 5.0, "combined_score": 70}


class _Clock:
    """Virtual clock: monotonic() returns .now; sleep() advances it."""

    def __init__(self, start=1000.0):
        self.now = start
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def _proc(payload, returncode=0):
    return SimpleNamespace(returncode=returncode,
                           stdout=json.dumps(payload))


class TestRateLimitBreaker(unittest.TestCase):
    """The breaker itself: defaults, trip, blocked window, skipped."""

    def test_defaults(self):
        breaker = co.RateLimitBreaker()
        self.assertEqual(breaker.cooldown_s, co.RATE_LIMIT_COOLDOWN_S)
        self.assertEqual(co.RATE_LIMIT_COOLDOWN_S, 120.0)
        self.assertFalse(breaker.tripped)
        self.assertFalse(breaker.is_blocked())
        self.assertEqual(breaker.skipped, 0)

    def test_trip_blocks_until_cooldown_then_unblocks(self):
        clock = _Clock(start=1000.0)
        breaker = co.RateLimitBreaker()
        with mock.patch.object(co.time, "monotonic", clock.monotonic):
            breaker.trip()
            self.assertTrue(breaker.tripped)
            self.assertTrue(breaker.is_blocked())
            # One second short of the cooldown: still blocked.
            clock.now = 1000.0 + co.RATE_LIMIT_COOLDOWN_S - 1.0
            self.assertTrue(breaker.is_blocked())
            # Past the cooldown: unblocked (tripped stays True -- it
            # records that a 19411 was seen this tick, not that the
            # breaker is currently blocking).
            clock.now = 1000.0 + co.RATE_LIMIT_COOLDOWN_S + 1.0
            self.assertFalse(breaker.is_blocked())
            self.assertTrue(breaker.tripped)


class TestFetchEventBreaker(unittest.TestCase):
    """fetch_event: the breaker gates attempts, never the ladder."""

    def _run(self, clock, run_side_effect, breaker, deadline=None):
        # Patch the shared time module (closing_odds does `import
        # time`, so co.time IS time) and subprocess.run.
        with mock.patch.object(co.time, "monotonic", clock.monotonic), \
             mock.patch.object(co.time, "sleep", clock.sleep), \
             mock.patch.object(co.subprocess, "run",
                               side_effect=run_side_effect) as run_mock, \
             contextlib.redirect_stderr(io.StringIO()):
            return (co.fetch_event("sr:match:1", deadline=deadline,
                                   breaker=breaker), run_mock)

    def test_first_19411_trips_breaker_second_fetch_skipped(self):
        # (a) After one fetch whose ladder ends in 19411 (all 5
        # attempts rate-limited), the breaker skips subsequent
        # fetches. The mock returns 19411 every time, so this fetch
        # ENDS in 19411 -- the trip-on-exhaustion rule.
        clock = _Clock(start=1000.0)
        breaker = co.RateLimitBreaker()
        deadline = 1000.0 + co.TICK_DEADLINE_S

        def fake_run(*a, **kw):
            return _proc(_rate_limited_payload())

        out, run_mock = self._run(clock, fake_run, breaker,
                                  deadline=deadline)
        self.assertIsNone(out)
        self.assertEqual(run_mock.call_count, 5)  # full ladder, once
        self.assertTrue(breaker.tripped)
        self.assertEqual(breaker.skipped, 0)  # nothing skipped yet

        out2, run_mock2 = self._run(clock, fake_run, breaker,
                                    deadline=deadline)
        self.assertIsNone(out2)
        # A fresh mock per _run call, so this counts only the second
        # invocation: 0 additional curl calls (the skip is free).
        self.assertEqual(run_mock2.call_count, 0)
        self.assertEqual(breaker.skipped, 1)
        self.assertTrue(breaker.tripped)

    def test_transient_19411_does_not_trip_breaker(self):
        # Trip-on-exhaustion (Peter-decided 6 Dec 2026): a 19411 on
        # an intermediate attempt that is followed by a successful
        # retry does NOT trip the breaker -- the tick continues and
        # the next event is attempted, not skipped.
        clock = _Clock(start=1000.0)
        breaker = co.RateLimitBreaker()
        calls = {"n": 0}

        def fake_run(*a, **kw):
            calls["n"] += 1
            if calls["n"] <= 2:
                return _proc(_rate_limited_payload())
            return _proc(_payload())

        out, run_mock = self._run(clock, fake_run, breaker)
        self.assertIsNotNone(out)
        self.assertEqual(run_mock.call_count, 3)  # 2x 19411, then success
        self.assertEqual(clock.sleeps, [5, 10])
        self.assertFalse(breaker.tripped)
        self.assertEqual(breaker.skipped, 0)

        # The next event is attempted, not skipped.
        out2, run_mock2 = self._run(clock, fake_run, breaker)
        self.assertIsNotNone(out2)
        self.assertEqual(run_mock2.call_count, 1)
        self.assertFalse(breaker.tripped)
        self.assertEqual(breaker.skipped, 0)

    def test_fetch_ending_in_19411_trips_breaker(self):
        # Trip-on-exhaustion: the trip is keyed to the fetch's FINAL
        # outcome, not to any 19411 seen along the way. Here attempts
        # 0-3 fail on transport (not 19411) and only the last
        # attempt returns 19411 -- the fetch ends in 19411, so the
        # breaker trips and the next event is skipped with 0 curl
        # calls.
        clock = _Clock(start=1000.0)
        breaker = co.RateLimitBreaker()
        deadline = 1000.0 + co.TICK_DEADLINE_S
        calls = {"n": 0}

        def fake_run(*a, **kw):
            calls["n"] += 1
            if calls["n"] < 5:
                return SimpleNamespace(returncode=7, stdout="")
            return _proc(_rate_limited_payload())

        out, run_mock = self._run(clock, fake_run, breaker,
                                  deadline=deadline)
        self.assertIsNone(out)
        self.assertEqual(run_mock.call_count, 5)
        self.assertEqual(clock.sleeps, [2, 4, 6, 8, 10])
        self.assertTrue(breaker.tripped)
        self.assertEqual(breaker.skipped, 0)

        out2, run_mock2 = self._run(clock, fake_run, breaker,
                                    deadline=deadline)
        self.assertIsNone(out2)
        self.assertEqual(run_mock2.call_count, 0)
        self.assertEqual(breaker.skipped, 1)
        self.assertTrue(breaker.tripped)

    def test_transient_19411_then_other_failure_does_not_trip(self):
        # A 19411 on intermediate attempts does not trip the breaker
        # even when the fetch then fails on something else: the trip
        # is keyed to the fetch ENDING in 19411, not to any 19411
        # seen along the way.
        clock = _Clock(start=1000.0)
        breaker = co.RateLimitBreaker()
        calls = {"n": 0}

        def fake_run(*a, **kw):
            calls["n"] += 1
            if calls["n"] <= 2:
                return _proc(_rate_limited_payload())
            return _proc({"bizCode": 19003, "message": "bad event"})

        out, run_mock = self._run(clock, fake_run, breaker)
        self.assertIsNone(out)
        self.assertEqual(run_mock.call_count, 3)
        self.assertFalse(breaker.tripped)
        self.assertEqual(breaker.skipped, 0)

    def test_success_does_not_trip_breaker(self):
        # (c) The breaker does NOT skip when the first fetch succeeds.
        clock = _Clock(start=1000.0)
        breaker = co.RateLimitBreaker()

        def fake_run(*a, **kw):
            return _proc(_payload())

        out, run_mock = self._run(clock, fake_run, breaker)
        self.assertIsNotNone(out)
        self.assertEqual(run_mock.call_count, 1)
        out2, run_mock2 = self._run(clock, fake_run, breaker)
        self.assertIsNotNone(out2)
        # Fresh mock per _run call: 1 curl call in this invocation.
        self.assertEqual(run_mock2.call_count, 1)
        self.assertFalse(breaker.tripped)
        self.assertEqual(breaker.skipped, 0)

    def test_non_19411_bizcode_does_not_trip_breaker(self):
        # (d) A non-19411 bizCode does NOT trip the breaker.
        clock = _Clock(start=1000.0)
        breaker = co.RateLimitBreaker()

        def fake_run(*a, **kw):
            return _proc({"bizCode": 19003, "message": "bad event"})

        out, run_mock = self._run(clock, fake_run, breaker)
        self.assertIsNone(out)
        self.assertEqual(run_mock.call_count, 1)  # returns at once
        self.assertFalse(breaker.tripped)
        self.assertEqual(breaker.skipped, 0)

        out2, run_mock2 = self._run(clock, fake_run, breaker)
        self.assertIsNone(out2)
        # Fresh mock per _run call: 1 curl call in this invocation.
        self.assertEqual(run_mock2.call_count, 1)
        self.assertFalse(breaker.tripped)

    def test_cooldown_expiry_resumes_fetching(self):
        # (e) Cooldown expiry resumes fetching.
        clock = _Clock(start=1000.0)
        breaker = co.RateLimitBreaker()

        def storm_run(*a, **kw):
            return _proc(_rate_limited_payload())

        def ok_run(*a, **kw):
            return _proc(_payload())

        out, run_mock = self._run(clock, storm_run, breaker)
        self.assertIsNone(out)
        self.assertEqual(run_mock.call_count, 5)
        # is_blocked() reads time.monotonic(), so check it under the
        # virtual clock (outside _run the real clock is far past the
        # 120s window). The last trip lands at 1075 (after the
        # 5/10/20/40 ladder), so the breaker blocks until 1195.
        with mock.patch.object(co.time, "monotonic", clock.monotonic):
            self.assertTrue(breaker.is_blocked())
            # Advance past the cooldown: the breaker unblocks.
            clock.now += co.RATE_LIMIT_COOLDOWN_S + 1.0
            self.assertFalse(breaker.is_blocked())
        # The next fetch is attempted (curl calls happen, data returns).
        out2, run_mock2 = self._run(clock, ok_run, breaker)
        self.assertIsNotNone(out2)
        self.assertEqual(run_mock2.call_count, 1)
        self.assertEqual(breaker.skipped, 0)

    def test_ladder_unchanged_for_attempted_event(self):
        # (g) Ladder unchanged for an attempted event: 19411 mock,
        # breaker, no deadline -- 5 curl calls, sleeps [5,10,20,40,10].
        clock = _Clock(start=1000.0)
        breaker = co.RateLimitBreaker()

        def fake_run(*a, **kw):
            return _proc(_rate_limited_payload())

        out, run_mock = self._run(clock, fake_run, breaker)
        self.assertIsNone(out)
        self.assertEqual(run_mock.call_count, 5)
        self.assertEqual(clock.sleeps, [5, 10, 20, 40, 10])
        self.assertTrue(breaker.tripped)

    def test_breaker_none_is_old_behaviour(self):
        # breaker=None means no breaker: two storms both burn the
        # full ladder, nothing is skipped.
        clock = _Clock(start=1000.0)

        def fake_run(*a, **kw):
            return _proc(_rate_limited_payload())

        with mock.patch.object(co.time, "monotonic", clock.monotonic), \
             mock.patch.object(co.time, "sleep", clock.sleep), \
             mock.patch.object(co.subprocess, "run",
                               side_effect=fake_run) as run_mock, \
             contextlib.redirect_stderr(io.StringIO()):
            self.assertIsNone(co.fetch_event("sr:match:1"))
            self.assertIsNone(co.fetch_event("sr:match:2"))
        self.assertEqual(run_mock.call_count, 10)
        self.assertEqual(clock.sleeps, [5, 10, 20, 40, 10] * 2)


class TestCaptureDueBreaker(unittest.TestCase):
    """capture_due: a fresh breaker per call; a shared one per tick."""

    def test_fresh_breaker_per_call(self):
        # (b) The breaker resets on a new tick: two separate
        # capture_due calls (breaker=None creates one per call) with
        # a 19411 mock; the second call still attempts its first
        # event instead of skipping everything.
        clock = _Clock(start=1000.0)
        verdicts = [_selection("sr:match:5", 5)]

        def fake_run(*a, **kw):
            return _proc(_rate_limited_payload())

        with mock.patch.object(co.time, "monotonic", clock.monotonic), \
             mock.patch.object(co.time, "sleep", clock.sleep), \
             mock.patch.object(co.subprocess, "run",
                               side_effect=fake_run) as run_mock, \
             contextlib.redirect_stderr(io.StringIO()):
            rows1 = co.capture_due(verdicts, NOW)
            calls_after_first = run_mock.call_count
            rows2 = co.capture_due(verdicts, NOW)
            calls_after_second = run_mock.call_count
        self.assertEqual(rows1, [])
        self.assertEqual(rows2, [])
        self.assertEqual(calls_after_first, 5)   # first tick attempts
        self.assertEqual(calls_after_second, 10)  # second tick attempts too

    def test_shared_breaker_skips_rest_of_tick(self):
        # (f) capture_due end-to-end under a storm: 3 due verdicts,
        # 19411 mock, one shared breaker passed in; only the first
        # event is attempted (5 curl calls), the other two are
        # skipped (skipped == 2), and capture_due returns [] rows.
        # The breaker passed in is the one used -- capture_due does
        # not replace an explicitly passed breaker.
        clock = _Clock(start=1000.0)
        breaker = co.RateLimitBreaker()
        verdicts = [_selection("sr:match:18", 18),
                    _selection("sr:match:5", 5),
                    _selection("sr:match:12", 12)]

        def fake_run(*a, **kw):
            return _proc(_rate_limited_payload())

        with mock.patch.object(co.time, "monotonic", clock.monotonic), \
             mock.patch.object(co.time, "sleep", clock.sleep), \
             mock.patch.object(co.subprocess, "run",
                               side_effect=fake_run) as run_mock, \
             contextlib.redirect_stderr(io.StringIO()):
            rows = co.capture_due(verdicts, NOW, fetch=co.fetch_event,
                                  breaker=breaker)
        self.assertEqual(rows, [])
        self.assertEqual(run_mock.call_count, 5)  # only the 1st event
        self.assertTrue(breaker.tripped)
        self.assertEqual(breaker.skipped, 2)  # the other two, on MY breaker
        self.assertEqual(clock.sleeps, [5, 10, 20, 40, 10])  # one ladder

    def test_transient_19411_tick_continues(self):
        # Trip-on-exhaustion at the tick level: the first event hits
        # a transient 19411 then succeeds, and the second event is
        # still fetched (not skipped) -- the tick continues and both
        # events capture rows.
        clock = _Clock(start=1000.0)
        breaker = co.RateLimitBreaker()
        verdicts = [_selection("sr:match:5", 5),
                    _selection("sr:match:12", 12)]
        calls = {"n": 0}

        def fake_run(*a, **kw):
            calls["n"] += 1
            if calls["n"] <= 2:
                return _proc(_rate_limited_payload())
            return _proc(_payload())

        with mock.patch.object(co.time, "monotonic", clock.monotonic), \
             mock.patch.object(co.time, "sleep", clock.sleep), \
             mock.patch.object(co.subprocess, "run",
                               side_effect=fake_run) as run_mock, \
             contextlib.redirect_stderr(io.StringIO()):
            rows = co.capture_due(verdicts, NOW, fetch=co.fetch_event,
                                  breaker=breaker)
        # Event 5: 2x 19411 then success (3 calls); event 12: success
        # at once (1 call). Both attempted, neither skipped.
        self.assertEqual(run_mock.call_count, 4)
        self.assertFalse(breaker.tripped)
        self.assertEqual(breaker.skipped, 0)
        self.assertEqual({r["eventId"] for r in rows},
                         {"sr:match:5", "sr:match:12"})

    def test_fake_fetch_never_sees_breaker(self):
        # An explicitly passed fake fetch never takes the partial
        # branch, so the breaker is not bound into it -- the fake is
        # called for every due event even under a "storm" the fake
        # itself reports (it returns None, not a 19411 payload).
        verdicts = [_selection("sr:match:5", 5),
                    _selection("sr:match:12", 12)]
        breaker = co.RateLimitBreaker()
        fetched = []

        def fake_fetch(event_id):
            fetched.append(event_id)
            return None

        with contextlib.redirect_stderr(io.StringIO()):
            rows = co.capture_due(verdicts, NOW, fetch=fake_fetch,
                                  breaker=breaker)
        self.assertEqual(rows, [])
        self.assertEqual(fetched, ["sr:match:5", "sr:match:12"])
        self.assertFalse(breaker.tripped)
        self.assertEqual(breaker.skipped, 0)


class TestMainBreakerReport(unittest.TestCase):
    """main(): the tick summary reports a tripped breaker."""

    def _write_verdicts(self, run_dir, verdicts):
        with open(os.path.join(run_dir, "verdicts.json"), "w") as f:
            json.dump({"verdicts": verdicts}, f)

    def _out_path(self, run_dir):
        # main() names the jsonl after the run-dir basename.
        return os.path.join(run_dir, "closing_odds",
                            os.path.basename(os.path.normpath(run_dir))
                            + ".jsonl")

    def test_main_reports_tripped_breaker_and_writes_nothing(self):
        # (h) main() on a temp run dir with verdicts and a patched
        # fetch_event returning 19411 (via subprocess.run): the
        # stdout summary contains "breaker tripped" and the jsonl is
        # not created (0 rows captured).
        clock = _Clock(start=1000.0)
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        self._write_verdicts(run_dir, [_selection("sr:match:5", 5),
                                       _selection("sr:match:12", 12),
                                       _selection("sr:match:18", 18)])
        argv = ["--run-dir", run_dir, "--now", "2026-12-02T11:40:00Z"]

        def fake_run(*a, **kw):
            return _proc(_rate_limited_payload())

        with mock.patch.object(co.time, "monotonic", clock.monotonic), \
             mock.patch.object(co.time, "sleep", clock.sleep), \
             mock.patch.object(co.subprocess, "run",
                               side_effect=fake_run) as run_mock, \
             contextlib.redirect_stderr(io.StringIO()):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = co.main(argv)
        self.assertEqual(rc, 0)
        self.assertIn("breaker tripped", buf.getvalue())
        self.assertIn("skipped 2", buf.getvalue())
        self.assertIn("0 rows", buf.getvalue())
        self.assertEqual(run_mock.call_count, 5)  # only the 1st event
        self.assertFalse(os.path.exists(self._out_path(run_dir)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
