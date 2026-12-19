#!/usr/bin/env python3
"""F1 tests: closing-odds sweep survivability under sustained 19411.

Covers the three F1 mechanisms the 154-test closing set never pinned
(testing-specialist review, 6 Dec 2026): the deadline-aware fetch
(fetch_event stops retrying past a shared tick deadline), the
most-urgent-first ordering (capture_due and the T-30 driver fetch the
fixtures closest to kickoff first), and the incremental writes (main()
appends each event's rows as they are captured, so a kill at the 300s
cron timeout leaves the rows captured so far on disk -- plus the
safety net that completes rows when the callback never ran).

The clock is virtual, never real sleeps: time.monotonic is a scripted
clock and time.sleep advances it, so a 19411 storm runs in
milliseconds. closing_odds and closing_snapshot_driver both do
`import time`, so patching time.monotonic once covers both.

Run:
    E3_MODULES_DIR=<dir with closing_odds.py>
    E3_DRIVER_DIR=<dir with closing_snapshot_driver.py>
    python3 tests/test_closing_odds_f1.py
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
DRIVER_DIR = os.environ.get("E3_DRIVER_DIR", MODULES_DIR)
sys.path.insert(0, MODULES_DIR)
sys.path.insert(0, DRIVER_DIR)

import closing_odds as co
import closing_snapshot_driver as drv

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


class TestFetchEventDeadline(unittest.TestCase):
    """fetch_event: the deadline bounds the retry ladder."""

    def _run(self, clock, run_side_effect, deadline):
        # Patch the shared time module (closing_odds does `import
        # time`, so co.time IS time) and subprocess.run.
        with mock.patch.object(co.time, "monotonic", clock.monotonic), \
             mock.patch.object(co.time, "sleep", clock.sleep), \
             mock.patch.object(co.subprocess, "run",
                               side_effect=run_side_effect) as run_mock:
            return co.fetch_event("sr:match:1", deadline=deadline), run_mock

    def test_past_deadline_makes_zero_curl_calls(self):
        clock = _Clock(start=2000.0)
        calls = []

        def fake_run(*a, **kw):
            calls.append(a)
            return _proc(_payload())

        out, _ = self._run(clock, fake_run, deadline=1000.0)
        self.assertIsNone(out)
        self.assertEqual(calls, [])

    def test_19411_storm_with_short_deadline_returns_in_zero_seconds(self):
        # The F1 bug: a 19411 storm used to burn 85s of sleeps per
        # event. With a 3s deadline the fetch gives up at once.
        clock = _Clock(start=1000.0)
        calls = []

        def fake_run(*a, **kw):
            calls.append(a)
            return _proc(_rate_limited_payload())

        out, _ = self._run(clock, fake_run, deadline=1003.0)
        self.assertIsNone(out)
        self.assertEqual(len(calls), 1)  # one attempt, then the 5s sleep is skipped
        self.assertEqual(clock.sleeps, [])  # no sleep taken at all
        self.assertAlmostEqual(clock.now, 1000.0)

    def test_sleep_crossing_deadline_is_skipped(self):
        # Deadline 1004: the first 19411's 5s sleep would cross it,
        # so the fetch stops after one attempt with no sleep.
        clock = _Clock(start=1000.0)

        def fake_run(*a, **kw):
            return _proc(_rate_limited_payload())

        out, _ = self._run(clock, fake_run, deadline=1004.0)
        self.assertIsNone(out)
        self.assertEqual(clock.sleeps, [])

    def test_curl_timeout_capped_near_deadline(self):
        # 5s left: --max-time must be 5 (not the 25s default), and the
        # subprocess backstop is eff_timeout + 2 (red-team R3), not +10.
        clock = _Clock(start=1000.0)
        seen = []

        def fake_run(cmd, capture_output=True, text=True, timeout=None):
            seen.append((cmd, timeout))
            return _proc(_payload())

        out, _ = self._run(clock, fake_run, deadline=1005.0)
        self.assertIsNotNone(out)
        cmd, timeout = seen[0]
        self.assertIn("--max-time", cmd)
        self.assertEqual(cmd[cmd.index("--max-time") + 1], "5")
        self.assertEqual(timeout, 7)

    def test_retry_ladder_unchanged_without_deadline(self):
        # No deadline: the proven 5/10/20/40s ladder + 10s pause still
        # runs (5 attempts). The sleeps are recorded, never taken.
        clock = _Clock(start=1000.0)

        def fake_run(*a, **kw):
            return _proc(_rate_limited_payload())

        out, run_mock = self._run(clock, fake_run, deadline=None)
        self.assertIsNone(out)
        self.assertEqual(run_mock.call_count, 5)
        self.assertEqual(clock.sleeps, [5, 10, 20, 40, 10])

    def test_non_19411_bizcode_returns_at_once(self):
        clock = _Clock(start=1000.0)

        def fake_run(*a, **kw):
            return _proc({"bizCode": 40001, "message": "bad event"})

        out, run_mock = self._run(clock, fake_run, deadline=None)
        self.assertIsNone(out)
        self.assertEqual(run_mock.call_count, 1)
        self.assertEqual(clock.sleeps, [])

    def test_transport_backoff_ladder(self):
        # A curl that fails (returncode != 0) backs off 2/4/6/8s.
        clock = _Clock(start=1000.0)

        def fake_run(*a, **kw):
            return _proc({}, returncode=7)

        out, run_mock = self._run(clock, fake_run, deadline=None)
        self.assertIsNone(out)
        self.assertEqual(run_mock.call_count, 5)
        self.assertEqual(clock.sleeps, [2, 4, 6, 8])

    def test_non_dict_body_retries_like_truncated_body(self):
        # A body that parses but is not a dict (null / bare string
        # from the egress path) retries with backoff, like a
        # ValueError -- it used to return None at once (red-team R13).
        clock = _Clock(start=1000.0)

        def fake_run(*a, **kw):
            return SimpleNamespace(returncode=0, stdout="null")

        out, run_mock = self._run(clock, fake_run, deadline=None)
        self.assertIsNone(out)
        self.assertEqual(run_mock.call_count, 5)
        self.assertEqual(clock.sleeps, [2, 4, 6, 8])

    def test_slow_fetch_past_deadline_is_dropped_not_parsed(self):
        # The curl itself ran past the deadline (simulated by the
        # mock advancing the clock 5s): the payload is dropped
        # without parsing, rather than spending more of the tick on it.
        clock = _Clock(start=1000.0)

        def fake_run(*a, **kw):
            clock.now += 5.0
            return _proc(_payload())

        out, _ = self._run(clock, fake_run, deadline=1002.0)
        self.assertIsNone(out)


class TestCaptureDueOrdering(unittest.TestCase):
    """capture_due: most-urgent-first, and the deadline stops the loop."""

    def test_fetches_most_urgent_first(self):
        # File order is 18, 5, 12 min; the fetch must go 5, 12, 18.
        verdicts = [_selection("sr:match:18", 18),
                    _selection("sr:match:5", 5),
                    _selection("sr:match:12", 12)]
        fetched = []
        callbacks = []

        def fake_fetch(event_id):
            fetched.append(event_id)
            return _payload()["data"]

        def on_rows(rows):
            callbacks.append([r["eventId"] for r in rows])

        rows = co.capture_due(verdicts, NOW, fetch=fake_fetch,
                              on_event_rows=on_rows)
        self.assertEqual(fetched, ["sr:match:5", "sr:match:12",
                                   "sr:match:18"])
        self.assertEqual([c[0] for c in callbacks],
                         ["sr:match:5", "sr:match:12", "sr:match:18"])
        self.assertEqual(len(callbacks), 3)  # one callback per event
        self.assertEqual([r["eventId"] for r in rows],
                         ["sr:match:5"] * 3 + ["sr:match:12"] * 3 +
                         ["sr:match:18"] * 3)

    def test_deadline_stops_fetch_loop(self):
        # Each fetch advances the clock 100s; deadline is start+150,
        # so only the two most urgent events are fetched.
        clock = _Clock(start=1000.0)
        verdicts = [_selection("sr:match:18", 18),
                    _selection("sr:match:5", 5),
                    _selection("sr:match:12", 12)]
        fetched = []

        def fake_fetch(event_id):
            fetched.append(event_id)
            clock.now += 100.0
            return _payload()["data"]

        with mock.patch.object(co.time, "monotonic", clock.monotonic):
            rows = co.capture_due(verdicts, NOW, fetch=fake_fetch,
                                  deadline=1150.0)
        self.assertEqual(fetched, ["sr:match:5", "sr:match:12"])
        self.assertEqual({r["eventId"] for r in rows},
                         {"sr:match:5", "sr:match:12"})

    def test_binds_deadline_into_real_fetch(self):
        # fetch IS co.fetch_event: the deadline must be bound in as a
        # kwarg (a partial), not silently dropped. The deadline is a
        # real monotonic timestamp (the live clock is far past any
        # small literal, so a literal would trip the loop at once).
        verdicts = [_selection("sr:match:5", 5)]
        calls = []
        deadline = co.time.monotonic() + 60.0

        def recording_fetch(event_id, deadline=None, breaker=None):
            calls.append((event_id, deadline))
            return _payload()["data"]

        with mock.patch.object(co, "fetch_event", recording_fetch):
            co.capture_due(verdicts, NOW, fetch=co.fetch_event,
                           deadline=deadline)
        self.assertEqual(calls, [("sr:match:5", deadline)])

    def test_callback_error_does_not_abort_tick(self):
        # Red-team R1: a write failure in on_event_rows must not kill
        # the fetch loop -- the remaining events are still fetched
        # and their rows still returned (the caller's safety net
        # completes the unwritten rows).
        verdicts = [_selection("sr:match:5", 5),
                    _selection("sr:match:12", 12),
                    _selection("sr:match:18", 18)]
        fetched = []

        def fake_fetch(event_id):
            fetched.append(event_id)
            return _payload()["data"]

        def failing_callback(rows):
            raise OSError("disk full (simulated)")

        with contextlib.redirect_stderr(io.StringIO()):
            rows = co.capture_due(verdicts, NOW, fetch=fake_fetch,
                                  on_event_rows=failing_callback)
        self.assertEqual(fetched, ["sr:match:5", "sr:match:12",
                                   "sr:match:18"])
        self.assertEqual(len(rows), 9)


class TestMainIncrementalWrite(unittest.TestCase):
    """main(): rows reach disk per event; the safety net completes them."""

    def _write_verdicts(self, run_dir, verdicts):
        with open(os.path.join(run_dir, "verdicts.json"), "w") as f:
            json.dump({"verdicts": verdicts}, f)

    def _out_path(self, run_dir):
        # main() names the jsonl after the run-dir basename.
        return os.path.join(run_dir, "closing_odds",
                            os.path.basename(os.path.normpath(run_dir))
                            + ".jsonl")

    def _rows_in_file(self, path):
        with open(path) as f:
            return [json.loads(line) for line in f if line.strip()]

    def test_kill_mid_tick_leaves_captured_rows_on_disk(self):
        # The 2nd fetch raises KeyboardInterrupt (a kill at the 300s
        # cap): the 1st event's rows must already be on disk, and the
        # tick must not have written the 2nd/3rd events' rows.
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        self._write_verdicts(run_dir, [_selection("sr:match:5", 5),
                                       _selection("sr:match:12", 12),
                                       _selection("sr:match:18", 18)])
        orig_capture = co.capture_due
        calls = [0]

        def fake_fetch(event_id):
            calls[0] += 1
            if calls[0] == 2:
                raise KeyboardInterrupt("simulated kill")
            return _payload()["data"]

        def capture_stub(verdicts, now, window_min=20.0, fetch=None,
                         deadline=None, on_event_rows=None, breaker=None, **kwargs):
            return orig_capture(verdicts, now, window_min,
                                fetch=fake_fetch, deadline=deadline, breaker=breaker,
                                on_event_rows=on_event_rows, **kwargs)

        argv = ["--run-dir", run_dir, "--now", "2026-12-02T11:40:00Z"]
        with mock.patch.object(co, "capture_due",
                               side_effect=capture_stub):
            with self.assertRaises(KeyboardInterrupt):
                with contextlib.redirect_stdout(io.StringIO()):
                    co.main(argv)
        rows = self._rows_in_file(self._out_path(run_dir))
        self.assertEqual(len(rows), 3)  # the 1st event's 3 outcomes
        self.assertEqual({r["eventId"] for r in rows}, {"sr:match:5"})

    def test_safety_net_writes_rows_when_callback_never_invoked(self):
        # capture_due returns rows without invoking on_event_rows
        # (a mocked capture_due, as in test_fix3_c7): main()'s
        # safety-net pass must still write them, exactly once.
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        self._write_verdicts(run_dir, [_selection("sr:match:5", 5),
                                       _selection("sr:match:12", 12)])
        orig_capture = co.capture_due

        def capture_stub(verdicts, now, window_min=20.0, fetch=None,
                         deadline=None, on_event_rows=None, breaker=None, **kwargs):
            # Deliberately never invokes on_event_rows.
            return orig_capture(verdicts, now, window_min,
                                fetch=lambda eid: _payload()["data"],
                                deadline=deadline, **kwargs)

        argv = ["--run-dir", run_dir, "--now", "2026-12-02T11:40:00Z"]
        with mock.patch.object(co, "capture_due",
                               side_effect=capture_stub):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = co.main(argv)
        self.assertEqual(rc, 0)
        rows = self._rows_in_file(self._out_path(run_dir))
        self.assertEqual(len(rows), 6)
        self.assertEqual({r["eventId"] for r in rows},
                         {"sr:match:5", "sr:match:12"})
        self.assertIn("6 rows", buf.getvalue())

    def test_callback_rows_not_duplicated_by_safety_net(self):
        # The normal path: the callback wrote every row, so the
        # safety-net pass is a no-op and no row is written twice.
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        self._write_verdicts(run_dir, [_selection("sr:match:5", 5)])
        argv = ["--run-dir", run_dir, "--now", "2026-12-02T11:40:00Z"]
        orig_capture = co.capture_due

        def capture_stub(verdicts, now, window_min=20.0, fetch=None,
                         deadline=None, on_event_rows=None, breaker=None, **kwargs):
            return orig_capture(verdicts, now, window_min,
                                fetch=lambda eid: _payload()["data"],
                                deadline=deadline, breaker=breaker,
                                on_event_rows=on_event_rows, **kwargs)

        with mock.patch.object(co, "capture_due",
                               side_effect=capture_stub):
            with contextlib.redirect_stdout(io.StringIO()):
                rc = co.main(argv)
        self.assertEqual(rc, 0)
        rows = self._rows_in_file(self._out_path(run_dir))
        self.assertEqual(len(rows), 3)

    def test_creates_no_file_when_nothing_new(self):
        # No due verdicts: the lazy open must not create the file.
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        self._write_verdicts(run_dir, [_selection("sr:match:5", 120)])
        argv = ["--run-dir", run_dir, "--now", "2026-12-02T11:40:00Z"]
        with contextlib.redirect_stdout(io.StringIO()):
            rc = co.main(argv)
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(self._out_path(run_dir)))

    def test_rerun_writes_no_duplicates(self):
        # A second tick with the same verdicts re-appends nothing:
        # every row is already in `seen`.
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        self._write_verdicts(run_dir, [_selection("sr:match:5", 5)])
        argv = ["--run-dir", run_dir, "--now", "2026-12-02T11:40:00Z"]
        orig_capture = co.capture_due

        def capture_stub(verdicts, now, window_min=20.0, fetch=None,
                         deadline=None, on_event_rows=None, breaker=None, **kwargs):
            return orig_capture(verdicts, now, window_min,
                                fetch=lambda eid: _payload()["data"],
                                deadline=deadline, breaker=breaker,
                                on_event_rows=on_event_rows, **kwargs)

        with mock.patch.object(co, "capture_due",
                               side_effect=capture_stub):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(co.main(argv), 0)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(co.main(argv), 0)
        rows = self._rows_in_file(self._out_path(run_dir))
        self.assertEqual(len(rows), 3)


class TestDriverOrdering(unittest.TestCase):
    """T-30 driver: most-urgent-first, deadline, attempted count."""

    def _write_verdicts(self, run_dir, verdicts):
        with open(os.path.join(run_dir, "verdicts.json"), "w") as f:
            json.dump({"verdicts": verdicts}, f)

    def test_fetches_most_urgent_first(self):
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        self._write_verdicts(run_dir, [_selection("sr:match:34", 34),
                                       _selection("sr:match:26", 26),
                                       _selection("sr:match:30", 30)])
        fetched = []

        def fake_fetch(event_id):
            fetched.append(event_id)
            return _payload()["data"]

        doc, n_events, n_entries, _absorbed = drv.run(
            run_dir, os.path.join(run_dir, "verdicts.json"), [],
            NOW, 25.0, 35.0, fetch=fake_fetch)
        self.assertEqual(fetched, ["sr:match:26", "sr:match:30",
                                   "sr:match:34"])
        self.assertEqual(n_events, 3)
        self.assertEqual(n_entries, 9)
        self.assertEqual(set(doc["prices"]), {"sr:match:26",
                                              "sr:match:30",
                                              "sr:match:34"})

    def test_deadline_stops_fetch_loop_and_counts_attempted(self):
        # Each fetch advances the clock 60s; deadline is start+100,
        # so 2 events are attempted and the 3rd is skipped -- and
        # n_events reports the 2 attempted, not the 3 due (red-team R8).
        clock = _Clock(start=1000.0)
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        self._write_verdicts(run_dir, [_selection("sr:match:34", 34),
                                       _selection("sr:match:26", 26),
                                       _selection("sr:match:30", 30)])
        fetched = []

        def fake_fetch(event_id):
            fetched.append(event_id)
            clock.now += 60.0
            return _payload()["data"]

        with mock.patch.object(drv.time, "monotonic", clock.monotonic):
            doc, n_events, n_entries, _absorbed = drv.run(
                run_dir, os.path.join(run_dir, "verdicts.json"), [],
                NOW, 25.0, 35.0, fetch=fake_fetch, deadline=1100.0)
        self.assertEqual(fetched, ["sr:match:26", "sr:match:30"])
        self.assertEqual(n_events, 2)
        self.assertEqual(n_entries, 6)
        self.assertEqual(set(doc["prices"]), {"sr:match:26",
                                              "sr:match:30"})


class TestTickDeadlinePin(unittest.TestCase):
    """The 180s tick deadline. The cron window is 300s, but the
    worker exec cap observed 19 Dec 2026 is 265s and load/write/
    finalize sit outside the fetch deadline, so 240s left too
    little headroom and the tick was killed after its tick record
    but before the prices write was proven."""

    def test_tick_deadline_is_180_seconds(self):
        self.assertEqual(co.TICK_DEADLINE_S, 180.0)


class TestAdversarialFixes(unittest.TestCase):
    """Fixes from the adversarial review (6 Dec 2026)."""

    def _write_verdicts(self, run_dir, verdicts):
        with open(os.path.join(run_dir, "verdicts.json"), "w") as f:
            json.dump({"verdicts": verdicts}, f)

    def _out_path(self, run_dir):
        return os.path.join(run_dir, "closing_odds",
                            os.path.basename(os.path.normpath(run_dir))
                            + ".jsonl")

    def test_lock_held_main_exits_quietly(self):
        # C3: a second T-20 tick must not append while the first holds
        # the lock -- it exits 0 quietly and writes nothing.
        import fcntl
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        self._write_verdicts(run_dir, [_selection("sr:match:5", 5)])
        fd = os.open(os.path.join(run_dir, ".t20.lock"),
                     os.O_CREAT | os.O_RDWR)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = co.main(["--run-dir", run_dir,
                              "--now", "2026-12-02T11:40:00Z"])
        finally:
            os.close(fd)
        self.assertEqual(rc, 0)
        self.assertIn("tick lock held", buf.getvalue())
        self.assertFalse(os.path.exists(self._out_path(run_dir)))

    def test_lock_held_skips_loads(self):
        # 19 Dec 2026: loads (verdicts + slim fixtures + dedupe scan)
        # measured ~40s under CPU load and sit inside the tick
        # deadline. A tick that will only skip on the lock must not
        # pay them first: lock first, loads after.
        import fcntl
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        self._write_verdicts(run_dir, [_selection("sr:match:5", 5)])
        fd = os.open(os.path.join(run_dir, ".t20.lock"),
                     os.O_CREAT | os.O_RDWR)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            with mock.patch.object(
                    co, "_existing_close_keys",
                    side_effect=AssertionError("dedupe scan ran")), \
                 mock.patch.object(
                    co, "_load_json_list",
                    side_effect=AssertionError("fixture load ran")):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = co.main(["--run-dir", run_dir,
                                  "--now", "2026-12-02T11:40:00Z"])
        finally:
            os.close(fd)
        self.assertEqual(rc, 0)
        self.assertIn("tick lock held", buf.getvalue())

    def test_existing_close_keys_exact(self):
        # Dedupe keys must match full JSON parsing exactly, including
        # escaped outcome text and numeric odds, and skip corrupt lines.
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        path = os.path.join(run_dir, "rows.jsonl")
        rows = [
            {"eventId": "sr:match:1", "market_id": "1", "specifier": "",
             "outcome": "Home", "odds_closing": 2.1},
            {"eventId": "sr:match:2", "market_id": 16,
             "specifier": "hcp=-1.0", "outcome": ' Over "2.5" \\ yes ',
             "odds_closing": 1.85},
            {"eventId": "sr:match:3", "outcome": "Draw",
             "odds_closing": None},
        ]
        with open(path, "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
            f.write("{corrupt\n\n")
        self.assertEqual(co._existing_close_keys(path), {
            ("sr:match:1", "1", "", "Home", 2.1),
            ("sr:match:2", "16", "hcp=-1.0", 'Over "2.5" \\ yes', 1.85),
            ("sr:match:3", "", "", "Draw", None),
        })

    def test_summary_reports_callback_and_safety_net_counts(self):
        # H4: the normal path logs callback=N, safety net=0; the
        # safety-net-only path logs callback=0, safety net=M plus a
        # stderr warning that the incremental path was dead.
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        self._write_verdicts(run_dir, [_selection("sr:match:5", 5)])
        orig_capture = co.capture_due
        argv = ["--run-dir", run_dir, "--now", "2026-12-02T11:40:00Z"]

        def capture_stub(verdicts, now, window_min=20.0, fetch=None,
                         deadline=None, on_event_rows=None, breaker=None, **kwargs):
            return orig_capture(verdicts, now, window_min,
                                fetch=lambda eid: _payload()["data"],
                                deadline=deadline, breaker=breaker,
                                on_event_rows=on_event_rows, **kwargs)

        with mock.patch.object(co, "capture_due",
                               side_effect=capture_stub):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(co.main(argv), 0)
        self.assertIn("[callback 3, safety net 0]", buf.getvalue())

        # Second run: the callback never fires (stub drops it), so the
        # safety net writes everything and warns loudly.
        run_dir2 = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir2, ignore_errors=True)
        self._write_verdicts(run_dir2, [_selection("sr:match:5", 5),
                                        _selection("sr:match:12", 12)])
        argv2 = ["--run-dir", run_dir2, "--now", "2026-12-02T11:40:00Z"]

        def capture_stub_no_cb(verdicts, now, window_min=20.0, fetch=None,
                               deadline=None, on_event_rows=None, breaker=None, **kwargs):
            return orig_capture(verdicts, now, window_min,
                                fetch=lambda eid: _payload()["data"],
                                deadline=deadline, **kwargs)

        with mock.patch.object(co, "capture_due",
                               side_effect=capture_stub_no_cb):
            buf = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(buf), \
                    contextlib.redirect_stderr(err):
                self.assertEqual(co.main(argv2), 0)
        self.assertIn("[callback 0, safety net 6]", buf.getvalue())
        self.assertIn("WARNING safety net wrote 6 rows", err.getvalue())

    def test_verdict_without_event_id_is_skipped(self):
        # M5: a malformed verdict with no eventId never reaches the
        # fetch -- it would burn the full ladder on a garbage id.
        bad = _selection("sr:match:99", 5)
        del bad["eventId"]
        verdicts = [_selection("sr:match:5", 5), bad,
                    _selection("sr:match:12", 12)]
        fetched = []

        def fake_fetch(event_id):
            fetched.append(event_id)
            return _payload()["data"]

        with contextlib.redirect_stderr(io.StringIO()):
            rows = co.capture_due(verdicts, NOW, fetch=fake_fetch)
        self.assertEqual(fetched, ["sr:match:5", "sr:match:12"])
        self.assertEqual({r["eventId"] for r in rows},
                         {"sr:match:5", "sr:match:12"})

    def test_driver_skips_verdict_without_event_id(self):
        # M5, T-30 side: due_picks drops the malformed verdict too.
        bad = _selection("sr:match:99", 30)
        del bad["eventId"]
        verdicts = [_selection("sr:match:26", 26), bad,
                    _selection("sr:match:30", 30)]
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        with open(os.path.join(run_dir, "verdicts.json"), "w") as f:
            json.dump({"verdicts": verdicts}, f)
        fetched = []

        def fake_fetch(event_id):
            fetched.append(event_id)
            return _payload()["data"]

        with contextlib.redirect_stderr(io.StringIO()):
            doc, n_events, n_entries, _absorbed = drv.run(
                run_dir, os.path.join(run_dir, "verdicts.json"), [],
                NOW, 25.0, 35.0, fetch=fake_fetch)
        self.assertEqual(fetched, ["sr:match:26", "sr:match:30"])
        self.assertEqual(n_events, 2)
        self.assertEqual(n_entries, 6)

    def test_patching_fetch_event_stubs_default_fetch(self):
        # H1: the default fetch is resolved at call time, so
        # mock.patch.object(co, "fetch_event") actually stubs it
        # (the old def-time binding silently hit the real network).
        verdicts = [_selection("sr:match:5", 5)]
        fetched = []

        def fake_fetch(event_id, deadline=None, breaker=None):
            fetched.append(event_id)
            return _payload()["data"]

        with mock.patch.object(co, "fetch_event", fake_fetch):
            rows = co.capture_due(verdicts, NOW)
        self.assertEqual(fetched, ["sr:match:5"])
        self.assertEqual(len(rows), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
