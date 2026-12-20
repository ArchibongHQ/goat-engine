#!/usr/bin/env python3
"""Closing capacity at 40+ due events (19 Dec 2026).

Ticks with 42 to 53 due fixtures hit the 180s deadline after
12 to 29 attempts: sequential fetches overlap no latency, so one
slow curl stalls every event behind it. The fix is bounded
parallel fetches behind one start gate. Starts stay at the proven
booking interval (1.0s, doubling to 2.0s on bizCode 19411), at
most 4 fetches run at once, the shared breaker and the tick
deadline stop new starts, and exact identity (market name plus
specifier plus outcome) is unchanged because the payload and the
row builder are unchanged. No faster rate is introduced.
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES_DIR = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, FILES_DIR)

_PREV_MODULES = {name: sys.modules.get(name) for name in (
    "closing_sweep_summary", "closing_odds", "closing_snapshot_driver")}


def _load_repo_module(name):
    path = os.path.join(FILES_DIR, name + ".py")
    sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


summ = _load_repo_module("closing_sweep_summary")
co = _load_repo_module("closing_odds")
drv = _load_repo_module("closing_snapshot_driver")

for _name, _mod in _PREV_MODULES.items():
    if _mod is None:
        sys.modules.pop(_name, None)
    else:
        sys.modules[_name] = _mod

NOW = datetime(2026, 12, 19, 13, 0, tzinfo=timezone.utc)


def _book(event_id):
    return {"eventId": event_id,
            "markets": [{"id": "1", "name": "1X2", "specifier": "",
                         "outcomes": [{"desc": "Home", "odds": 1.5,
                                       "isActive": True},
                                      {"desc": "Draw", "odds": 4.0,
                                       "isActive": True},
                                      {"desc": "Away", "odds": 6.0,
                                       "isActive": True}]}]}


def _verdicts(n, mins=15):
    ko = (NOW + timedelta(minutes=mins)).isoformat().replace("+00:00", "Z")
    return [{"verdict": "SELECTION", "eventId": "sr:match:%d" % i,
             "kickoff_wat": ko, "market": "1X2", "market_id": "1",
             "specifier": "", "outcome": "Home", "odds": 1.6}
            for i in range(n)]


class _FakeClock:
    def __init__(self):
        self.t = 1000.0
        self._lock = threading.Lock()

    def monotonic(self):
        with self._lock:
            return self.t

    def sleep(self, seconds):
        with self._lock:
            self.t += max(0.0, seconds)


class _FakeFetch:
    """fetch_event stand-in that honours the start gate."""

    def __init__(self, trip_breaker=False):
        self.calls = []
        self.starts = None
        self.active = 0
        self.max_active = 0
        self._lock = threading.Lock()
        self.trip_breaker = trip_breaker
        self._batch_full = threading.Event()
        self._pair_active = threading.Event()
        self._tripped = threading.Event()

    def __call__(self, event_id, deadline=None, breaker=None,
                 reason_out=None, start_gate=None,
                 rate_limit_hook=None):
        if start_gate is not None:
            self.starts = start_gate.starts
            why = start_gate()
            if why:
                if reason_out is not None:
                    reason_out.setdefault(event_id, why)
                return None
        with self._lock:
            self.calls.append(event_id)
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            first = len(self.calls) == 1
            if self.active >= 2:
                self._pair_active.set()
            if self.active >= 4:
                self._batch_full.set()
        if self.trip_breaker:
            # Hold the first batch in flight until all 4 workers have
            # started, trip the breaker, and only then release the
            # rest of the batch. Without this the fake clock admits
            # replacement starts before the first fetch trips.
            self._batch_full.wait(timeout=5)
            if first:
                if breaker is not None:
                    breaker.trip()
                if reason_out is not None:
                    reason_out[event_id] = "rate_limit:bizCode=19411"
                self._tripped.set()
                with self._lock:
                    self.active -= 1
                return None
            self._tripped.wait(timeout=5)
        else:
            # Hold the first fetch until a second is active. The
            # start gate paces on the fake clock (instant), so real
            # overlap otherwise depends on thread scheduling: under
            # load the first 0.02s fetch ended before the second
            # thread ran and max_active read 1. If production ever
            # goes sequential this times out and the max_active
            # assertion still fails, as it should.
            self._pair_active.wait(timeout=5)
        time.sleep(0.02)
        with self._lock:
            self.active -= 1
        return _book(event_id)


class TestClosingCapacityParallel(unittest.TestCase):
    def test_46_due_captured_paced_bounded_exact_identity(self):
        clock = _FakeClock()
        fake = _FakeFetch()
        attempted, failures = [], {}
        with mock.patch.object(co, "fetch_event", fake), \
                contextlib.redirect_stderr(io.StringIO()):
            rows = co.capture_due(
                _verdicts(46), NOW, window_min=20,
                deadline=clock.t + co.TICK_DEADLINE_S,
                attempted_out=attempted, failures_out=failures,
                pace_seconds=0.5, sleep=clock.sleep,
                monotonic=clock.monotonic)
        self.assertEqual(len(attempted), 46)
        self.assertEqual(failures, {})
        self.assertEqual(len({r["eventId"] for r in rows}), 46)
        # Exact identity: name + specifier + outcome, never id alone.
        self.assertIn(("1X2", "", "Home"),
                      {(r["market"], r["specifier"], r["outcome"])
                       for r in rows})
        # Bounded parallel: latency overlapped, never over the cap.
        self.assertGreaterEqual(fake.max_active, 2)
        self.assertLessEqual(fake.max_active, co.CAPACITY_MAX_WORKERS)
        # Starts paced at the proven interval, never faster.
        starts = sorted(fake.starts)
        self.assertEqual(len(starts), 46)
        gaps = [b - a for a, b in zip(starts, starts[1:])]
        self.assertTrue(all(g >= co.EVENT_START_MIN_INTERVAL_S - 1e-9
                            for g in gaps), gaps)
        self.assertLessEqual(starts[-1] - starts[0], 46.0)

    def test_breaker_trip_stops_new_starts(self):
        clock = _FakeClock()
        fake = _FakeFetch(trip_breaker=True)
        attempted, failures = [], {}
        with mock.patch.object(co, "fetch_event", fake), \
                contextlib.redirect_stderr(io.StringIO()):
            co.capture_due(
                _verdicts(24), NOW, window_min=20,
                deadline=clock.t + co.TICK_DEADLINE_S,
                attempted_out=attempted, failures_out=failures,
                pace_seconds=0.5, sleep=clock.sleep,
                monotonic=clock.monotonic)
        # Only the first worker batch can have started; the rest
        # are breaker-skipped with a named reason, never fetched.
        self.assertLessEqual(len(fake.calls), co.CAPACITY_MAX_WORKERS)
        self.assertLessEqual(len(attempted), co.CAPACITY_MAX_WORKERS)
        skipped = [r for r in failures.values()
                   if "breaker_skipped" in r]
        self.assertGreaterEqual(len(skipped), 24 - co.CAPACITY_MAX_WORKERS)

    def test_start_gate_interval_doubles_on_19411_capped(self):
        clock = _FakeClock()
        gate = co.StartGate(pace_seconds=0.5, sleep=clock.sleep,
                            monotonic=clock.monotonic)
        self.assertEqual(gate.interval, co.EVENT_START_MIN_INTERVAL_S)
        gate.note_rate_limited()
        self.assertEqual(gate.interval, co.EVENT_START_MAX_INTERVAL_S)
        gate.note_rate_limited()
        self.assertEqual(gate.interval, co.EVENT_START_MAX_INTERVAL_S)

    def test_breaker_counts_skips_under_parallel_workers(self):
        # Capacity mode shares one breaker across 4 workers, so the
        # skipped count and the trip latch must survive concurrency.
        breaker = co.RateLimitBreaker()

        def _skip_many():
            for _ in range(250):
                breaker.note_skipped()

        threads = [threading.Thread(target=_skip_many)
                   for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(breaker.skipped, 2000)
        breaker.trip()
        self.assertTrue(breaker.is_blocked())
        self.assertTrue(breaker.tripped)

    def test_snapshot_driver_46_due_captured(self):
        clock = _FakeClock()
        fake = _FakeFetch()
        with tempfile.TemporaryDirectory() as run_dir:
            verdicts_path = os.path.join(run_dir, "verdicts.json")
            with open(verdicts_path, "w") as f:
                json.dump({"verdicts": _verdicts(46, mins=30)}, f)
            summary = {}
            with mock.patch.object(co, "fetch_event", fake), \
                    contextlib.redirect_stderr(io.StringIO()), \
                    contextlib.redirect_stdout(io.StringIO()):
                doc, n_attempted, n_entries, _absorbed = drv.run(
                    run_dir, verdicts_path, [], NOW, 25.0, 35.0,
                    deadline=clock.t + co.TICK_DEADLINE_S,
                    tick_summary=summary, pace_seconds=1.0,
                    sleep=clock.sleep, monotonic=clock.monotonic,
                    tick_start=clock.t)
        self.assertEqual(summary["due_events"], 46)
        self.assertEqual(summary["attempted_events"], 46)
        self.assertEqual(summary["captured_events"], 46)
        self.assertFalse(summary["deadline_hit"])
        self.assertEqual(n_attempted, 46)
        self.assertGreater(n_entries, 0)
        starts = sorted(fake.starts)
        gaps = [b - a for a, b in zip(starts, starts[1:])]
        self.assertTrue(all(g >= co.EVENT_START_MIN_INTERVAL_S - 1e-9
                            for g in gaps), gaps)


if __name__ == "__main__":
    unittest.main()
