#!/usr/bin/env python3
"""Missed-event reason logging for the closing sweep (18 Dec 2026 audit).

The audit found 7 fixtures kicked off with no closing price and the
tick file could not say why: missed_event_ids named the events, but
fetch_event's failure reason went only to stderr. These tests pin the
fix: every missed event in a tick record carries a reason
(rate_limit / removed / network / empty_book and the tick-local
causes), and the strict counts are unchanged.
"""

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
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

NOW = datetime(2026, 12, 2, 2, 30, tzinfo=timezone.utc)


def _book(event_id):
    return {"eventId": event_id,
            "markets": [{"id": "1", "name": "1X2", "specifier": "",
                         "outcomes": [{"desc": "Home", "odds": 1.5,
                                       "isActive": True},
                                      {"desc": "Draw", "odds": 4.0,
                                       "isActive": True},
                                      {"desc": "Away", "odds": 6.0,
                                       "isActive": True}]}]}


def _fixture(event_id, mins, now=NOW):
    ko = (now + timedelta(minutes=mins)).isoformat().replace("+00:00", "Z")
    return {"eventId": event_id, "kickoff_wat": ko,
            "home": "A", "away": "B", "league": "Test League"}


def _proc(payload, returncode=0):
    return SimpleNamespace(returncode=returncode,
                           stdout=json.dumps(payload))


class TestFetchEventReasons(unittest.TestCase):
    """fetch_event records WHY it returned None, per event."""

    def _fetch(self, run_side_effect, breaker=None):
        reasons = {}
        clock = {"now": 1000.0}

        def _sleep(seconds):
            clock["now"] += seconds

        with mock.patch.object(co.time, "monotonic",
                               lambda: clock["now"]), \
             mock.patch.object(co.time, "sleep", _sleep), \
             mock.patch.object(co.subprocess, "run",
                               side_effect=run_side_effect), \
             contextlib.redirect_stderr(io.StringIO()):
            out = co.fetch_event("sr:match:1", breaker=breaker,
                                 reason_out=reasons)
        return out, reasons

    def test_rate_limit_reason(self):
        out, reasons = self._fetch(
            lambda *a, **kw: _proc({"bizCode": 19411,
                                    "message": "rate limit"}))
        self.assertIsNone(out)
        self.assertTrue(reasons["sr:match:1"].startswith("rate_limit"),
                        reasons)

    def test_removed_reason_other_bizcode(self):
        out, reasons = self._fetch(
            lambda *a, **kw: _proc({"bizCode": 19001,
                                    "message": "event not found"}))
        self.assertIsNone(out)
        self.assertTrue(reasons["sr:match:1"].startswith("removed"),
                        reasons)
        self.assertIn("19001", reasons["sr:match:1"])

    def test_network_reason_curl_failure(self):
        out, reasons = self._fetch(
            lambda *a, **kw: _proc({}, returncode=7))
        self.assertIsNone(out)
        self.assertTrue(reasons["sr:match:1"].startswith("network"),
                        reasons)

    def test_network_reason_transport_error(self):
        def boom(*a, **kw):
            raise OSError("no route")
        out, reasons = self._fetch(boom)
        self.assertIsNone(out)
        self.assertTrue(reasons["sr:match:1"].startswith("network"),
                        reasons)

    def test_empty_reason_no_data_dict(self):
        out, reasons = self._fetch(
            lambda *a, **kw: _proc({"bizCode": 10000}))
        self.assertIsNone(out)
        self.assertTrue(reasons["sr:match:1"].startswith("empty"),
                        reasons)

    def test_breaker_skip_reason_is_rate_limit(self):
        breaker = co.RateLimitBreaker()
        with mock.patch.object(co.time, "monotonic", lambda: 1000.0):
            breaker.trip()
        out, reasons = self._fetch(
            lambda *a, **kw: _proc({"bizCode": 10000, "data": {}}),
            breaker=breaker)
        self.assertIsNone(out)
        self.assertTrue(reasons["sr:match:1"].startswith("rate_limit"),
                        reasons)

    def test_success_records_no_reason(self):
        payload = {"bizCode": 10000, "data": _book("sr:match:1")}
        out, reasons = self._fetch(lambda *a, **kw: _proc(payload))
        self.assertIsNotNone(out)
        self.assertEqual(reasons, {})

    def test_empty_book_retries_within_tick_until_book_returns(self):
        # 23 Dec 2026 sr:match:77499746: empty book at T-35 and T-30,
        # full book minutes later. Empty is transient, not success.
        calls = {"n": 0}
        def side_effect(*a, **kw):
            calls["n"] += 1
            if calls["n"] < 3:
                return _proc({"bizCode": 10000, "data": {
                    "eventId": "sr:match:1", "markets": []}})
            return _proc({"bizCode": 10000,
                          "data": _book("sr:match:1")})
        out, reasons = self._fetch(side_effect)
        self.assertIsNotNone(out)
        self.assertEqual(calls["n"], 3)
        self.assertEqual(reasons, {})

    def test_empty_book_exhausted_returns_none_named(self):
        out, reasons = self._fetch(
            lambda *a, **kw: _proc({"bizCode": 10000, "data": {
                "eventId": "sr:match:1", "markets": []}}))
        self.assertIsNone(out)
        self.assertEqual(reasons["sr:match:1"], "empty_book")


class TestCaptureDueReasons(unittest.TestCase):
    """capture_due fills failures_out for every event with no rows."""

    def test_fetch_none_and_empty_book_reasons(self):
        fixtures = [_fixture("sr:match:1", 15),
                    _fixture("sr:match:2", 15),
                    _fixture("sr:match:3", 15)]
        books = {"sr:match:1": _book("sr:match:1"),
                 "sr:match:2": {"eventId": "sr:match:2", "markets": []},
                 "sr:match:3": None}
        failures = {}
        rows = co.capture_due([], NOW,
                              fetch=lambda eid: books[eid],
                              fixtures=fixtures,
                              failures_out=failures)
        self.assertEqual({r["eventId"] for r in rows}, {"sr:match:1"})
        self.assertEqual(failures["sr:match:2"], "empty_book")
        self.assertEqual(failures["sr:match:3"], "fetch_failed")
        self.assertNotIn("sr:match:1", failures)

    def test_patched_fetch_without_reason_out_still_works(self):
        # Existing tests patch fetch_event with fakes that take only
        # (event_id, deadline, breaker). Reason logging must never
        # break the fetch itself.
        def fake_fetch(event_id, deadline=None, breaker=None):
            return None
        failures = {}
        with mock.patch.object(co, "fetch_event", fake_fetch):
            rows = co.capture_due(
                [], NOW, fixtures=[_fixture("sr:match:1", 15)],
                failures_out=failures)
        self.assertEqual(rows, [])
        self.assertEqual(failures["sr:match:1"], "fetch_failed")

    def test_deferred_booking_reason(self):
        failures = {}
        deferred = []
        rows = co.capture_due([], NOW, fetch=lambda eid: _book(eid),
                              fixtures=[_fixture("sr:match:1", 15)],
                              booking_check=lambda: True,
                              deferred_out=deferred,
                              failures_out=failures)
        self.assertEqual(rows, [])
        self.assertEqual(deferred, ["sr:match:1"])
        self.assertEqual(failures["sr:match:1"], "deferred_booking")


class TestDriverTickReasons(unittest.TestCase):
    """The T-30/T-10 tick summary names a reason per missed event."""

    def test_missed_event_reasons_in_tick_summary(self):
        with tempfile.TemporaryDirectory() as run_dir:
            fx_path = os.path.join(run_dir, "events.json")
            with open(fx_path, "w") as f:
                json.dump({"events": [_fixture("sr:match:1", 30),
                                      _fixture("sr:match:2", 30),
                                      _fixture("sr:match:3", 30)]}, f)
            books = {"sr:match:1": _book("sr:match:1"),
                     "sr:match:2": None,
                     "sr:match:3": {"eventId": "sr:match:3",
                                    "markets": []}}
            tick = {}
            drv.run(run_dir, os.path.join(run_dir, "verdicts.json"), [],
                    NOW, 25.0, 35.0, fetch=lambda eid: books[eid],
                    fixtures_paths=[fx_path], tick_summary=tick)
            # Strict counts unchanged.
            self.assertEqual(tick["due_events"], 3)
            self.assertEqual(tick["attempted_events"], 3)
            self.assertEqual(tick["captured_events"], 1)
            self.assertEqual(tick["missed_event_ids"],
                             ["sr:match:2", "sr:match:3"])
            self.assertEqual(tick["missed_event_reasons"],
                             {"sr:match:2": "fetch_failed",
                              "sr:match:3": "empty_book"})


if __name__ == "__main__":
    unittest.main()
