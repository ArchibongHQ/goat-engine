#!/usr/bin/env python3
"""T-10 retry queue tests (gap fix slice 4, 17 Dec 2026).

16 Dec closing coverage was 140/143 (97.9%) with 3 missed fixtures
named. The T-30 snapshot (25-35 min window) and the T-20 sweep
(0-20 min window) both run every 5 min, but a fixture missed by a
rate-limit storm, a deadline break or a booking yield has no
dedicated last chance: the next T-20 tick refetches everything due,
captured or not, and burns the shared SportyBet rate budget again.

The retry queue is one extra pass in a 5-15 min window: only
fixtures with no close in either artifact are fetched, shipped
selections first, paced, under the same 19411 breaker and tick
deadline. A close is never invented: an undated or post-kickoff
existing entry does not count as captured, and a retry fetch that
finishes after kickoff writes nothing.
"""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES_DIR = os.path.dirname(HERE)
REPO_DIR = os.path.dirname(FILES_DIR)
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

NOW = datetime(2026, 12, 16, 19, 50, tzinfo=timezone.utc)


def _book(event_id):
    return {"eventId": event_id, "matchStatus": "Not start",
            "markets": [{"id": "1", "name": "1X2", "specifier": "",
                         "outcomes": [{"desc": "Home", "odds": 1.5,
                                       "isActive": True},
                                      {"desc": "Draw", "odds": 4.0,
                                       "isActive": True},
                                      {"desc": "Away", "odds": 6.0,
                                       "isActive": True}]}]}


def _iso(mins, now=NOW):
    return (now + timedelta(minutes=mins)).isoformat().replace("+00:00", "Z")


def _fixture(event_id, mins):
    return {"eventId": event_id, "kickoff_wat": _iso(mins),
            "home": "A", "away": "B", "league": "Test League"}


def _selection(event_id, mins):
    return {"eventId": event_id, "verdict": "SELECTION",
            "kickoff_wat": _iso(mins), "market": "1X2",
            "market_family": "1x2", "market_id": "1", "specifier": "",
            "outcome": "Home", "odds": 1.5}


class RetryCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = os.path.join(self.tmp.name, "2026-12-16")
        os.makedirs(self.run_dir)
        self.verdicts_path = os.path.join(self.run_dir, "verdicts.json")
        self.fixtures_path = os.path.join(self.run_dir, "events.json")
        self.fetched = []

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, verdicts, fixtures):
        with open(self.verdicts_path, "w") as f:
            json.dump(verdicts, f)
        with open(self.fixtures_path, "w") as f:
            json.dump(fixtures, f)

    def _fetch(self, event_id):
        self.fetched.append(event_id)
        return _book(event_id)

    def _run_retry(self, **kw):
        tick = {}
        doc, n_attempted, n_entries, _absorbed = drv.run(
            self.run_dir, self.verdicts_path, [], NOW,
            drv.RETRY_WINDOW_MIN, drv.RETRY_WINDOW_MAX,
            fetch=kw.pop("fetch", self._fetch),
            fixtures_paths=[self.fixtures_path],
            tick_summary=tick, retry_only=True, **kw)
        return doc, n_attempted, n_entries, tick


class TestRetryWindow(RetryCase):
    def test_window_is_5_to_15_minutes(self):
        # After the T-20 first-due band (15-20) so a miss is known,
        # and a 5 min floor leaves fetch plus write margin before
        # kickoff. 10 min wide at a 5 min cadence gives two ticks.
        self.assertEqual(drv.RETRY_WINDOW_MIN, 5.0)
        self.assertEqual(drv.RETRY_WINDOW_MAX, 15.0)
        # 60s, not 180s: the tick starts at xx:x3:55 and the T-30
        # snapshot starts at xx:x5:10, 75s later. A 180s deadline
        # would hold the shared tick lock into the T-30 slot and
        # starve it; 60s leaves the final write its margin inside
        # the offset slot.
        self.assertEqual(drv.RETRY_TICK_DEADLINE_S, 60.0)

    def test_boundaries(self):
        fixtures = [_fixture("at5", 5), _fixture("at10", 10),
                    _fixture("at15", 15), _fixture("at16", 16),
                    _fixture("at4", 4)]
        self._write([], fixtures)
        _doc, _n, _e, tick = self._run_retry()
        self.assertEqual(sorted(self.fetched), ["at10", "at15"])
        self.assertEqual(tick["due_events"], 2)


class TestRetryDedup(RetryCase):
    def test_skips_event_captured_in_prices_doc(self):
        self._write([_selection("done", 10), _selection("missed", 10)],
                    [_fixture("done", 10), _fixture("missed", 10)])
        with open(os.path.join(self.run_dir, "closing_prices.json"), "w") as f:
            json.dump({"date": "2026-12-16", "source": "bookie:close",
                       "prices": {"done": [{
                           "market_id": "1", "specifier": "",
                           "outcome": "Home", "odds": 1.5,
                           "retrieved_at": _iso(-20),
                           "kickoff_utc": _iso(10)}]}}, f)
        doc, _n, _e, tick = self._run_retry()
        self.assertEqual(self.fetched, ["missed"])
        self.assertEqual(tick["skipped_captured_event_ids"], ["done"])
        self.assertEqual(tick["missed_event_ids"], [])
        self.assertIn("missed", doc["prices"])

    def test_skips_event_captured_in_jsonl_only(self):
        self._write([], [_fixture("done", 10), _fixture("missed", 10)])
        os.makedirs(os.path.join(self.run_dir, "closing_odds"))
        with open(os.path.join(self.run_dir, "closing_odds",
                               "2026-12-16.jsonl"), "w") as f:
            f.write(json.dumps({
                "eventId": "done", "market_id": "1", "specifier": "",
                "outcome": "Home", "odds_closing": 1.5,
                "seen_at": _iso(-18), "kickoff_utc": _iso(10)}) + "\n")
        _doc, _n, _e, tick = self._run_retry()
        self.assertEqual(self.fetched, ["missed"])
        self.assertEqual(tick["skipped_captured_event_ids"], ["done"])

    def test_undated_or_post_kickoff_entry_is_not_captured(self):
        # Never invent a close, and never treat a bad stamp as one:
        # both events are still retried.
        self._write([], [_fixture("undated", 10), _fixture("late", 10)])
        with open(os.path.join(self.run_dir, "closing_prices.json"), "w") as f:
            json.dump({"prices": {
                "undated": [{"market_id": "1", "specifier": "",
                             "outcome": "Home", "odds": 1.5,
                             "kickoff_utc": _iso(10)}],
                "late": [{"market_id": "1", "specifier": "",
                          "outcome": "Home", "odds": 1.5,
                          "retrieved_at": _iso(11),
                          "kickoff_utc": _iso(10)}]}}, f)
        self._run_retry()
        self.assertEqual(sorted(self.fetched), ["late", "undated"])


class TestRetryCapture(RetryCase):
    def test_entries_record_tier_source_and_window(self):
        self._write([_selection("missed", 10)], [_fixture("missed", 10)])
        doc, _n, n_entries, tick = self._run_retry()
        self.assertEqual(n_entries, 3)
        for entry in doc["prices"]["missed"]:
            self.assertEqual(entry["source"], "bookie:close:t10_retry")
            self.assertEqual(entry["closing_source_tier"], "sportybet")
            self.assertEqual(entry["snapshot_window"], "T-5..15")
            self.assertEqual(entry["reference"], "bookie_close")
            self.assertLess(entry["retrieved_at"], entry["kickoff_utc"])
        self.assertEqual(tick["captured_events"], 1)

    def test_shipped_first_and_paced(self):
        # No-verdict fixture is more urgent; the shipped selection
        # still fetches first (headline CLV), paced 1s apart.
        self._write([_selection("shipped", 14)],
                    [_fixture("plain", 6), _fixture("shipped", 14)])
        sleeps = []
        self._run_retry(pace_seconds=1.0, sleep=sleeps.append)
        self.assertEqual(self.fetched, ["shipped", "plain"])
        self.assertEqual(sleeps, [1.0])

    def test_failed_fetch_is_named_missed_not_invented(self):
        self._write([_selection("missed", 10)], [_fixture("missed", 10)])
        doc, _n, n_entries, tick = self._run_retry(
            fetch=lambda eid: None)
        self.assertEqual(n_entries, 0)
        self.assertNotIn("missed", doc["prices"])
        self.assertEqual(tick["missed_event_ids"], ["missed"])

    def test_fetch_finishing_after_kickoff_writes_nothing(self):
        # The stamp is the honest fetch time, not tick start: a
        # fetch that lands after kickoff is an in-play price.
        self._write([], [_fixture("missed", 6)])
        clock = iter([1000.0, 1000.0 + 7 * 60])
        doc, _n, n_entries, tick = self._run_retry(
            monotonic=lambda: next(clock, 1000.0 + 7 * 60))
        self.assertEqual(n_entries, 0)
        self.assertNotIn("missed", doc["prices"])
        self.assertEqual(tick["missed_event_ids"], ["missed"])

    def test_deadline_stops_the_queue(self):
        self._write([], [_fixture("a", 10), _fixture("b", 12)])
        import time
        _doc, n_attempted, _e, tick = self._run_retry(
            deadline=time.monotonic() - 1)
        self.assertEqual(n_attempted, 0)
        self.assertEqual(self.fetched, [])
        self.assertTrue(tick["deadline_hit"])
        self.assertEqual(tick["missed_event_ids"], ["a", "b"])

    def test_tripped_breaker_skips_without_fetching(self):
        # 19411 storm: the shared breaker skips the queue with zero
        # network calls and the tick record says so.
        self._write([], [_fixture("a", 10)])
        breaker = co.RateLimitBreaker()
        breaker.trip()
        tick = {}
        _doc, _n, n_entries, _abs = drv.run(
            self.run_dir, self.verdicts_path, [], NOW,
            drv.RETRY_WINDOW_MIN, drv.RETRY_WINDOW_MAX,
            fixtures_paths=[self.fixtures_path], tick_summary=tick,
            retry_only=True, breaker=breaker)
        self.assertEqual(n_entries, 0)
        self.assertEqual(tick["breaker_skipped"], 1)
        self.assertEqual(tick["missed_event_ids"], ["a"])

    def _dedup_advancing_clock(self, clock, seconds):
        # The dedup scan reads both artifacts (the prices doc alone
        # is ~90 MB by end of day), so it can take real time. Advance
        # the fake monotonic clock inside it, then run the real scan.
        real = drv.sweep_summary.captured_close_events

        def slow_dedup(*args, **kw):
            clock[0] += seconds
            return real(*args, **kw)

        return mock.patch.object(drv.sweep_summary,
                                 "captured_close_events", slow_dedup)

    def test_load_and_dedup_time_counts_in_retrieved_at(self):
        # Reviewer, PR #544: the monotonic anchor sat after load and
        # dedup, so that time vanished and retrieved_at was stamped
        # earlier than the fetch really happened. Two minutes spent
        # in dedup must show up in the stamp.
        self._write([], [_fixture("missed", 10)])
        clock = [1000.0]
        with self._dedup_advancing_clock(clock, 120.0):
            doc, _n, n_entries, _tick = self._run_retry(
                monotonic=lambda: clock[0])
        self.assertEqual(n_entries, 3)
        for entry in doc["prices"]["missed"]:
            self.assertEqual(entry["retrieved_at"], _iso(2))

    def test_load_and_dedup_time_counts_in_effective_mins(self):
        # Same anchor, other consumer: a shipped selection 6.5 min
        # out is outside the 6 min booking-yield override at tick
        # start, but 60s of dedup puts it at 5.5 min, inside the
        # override, so it must fetch despite the booking yield.
        self._write([_selection("shipped", 6.5)],
                    [_fixture("shipped", 6.5)])
        clock = [1000.0]
        with self._dedup_advancing_clock(clock, 60.0):
            self._run_retry(monotonic=lambda: clock[0],
                            booking_check=lambda: True)
        self.assertEqual(self.fetched, ["shipped"])

    def test_kickoff_passing_during_dedup_writes_nothing(self):
        # 5.5 min out at tick start, 6 min spent in dedup: kickoff
        # has passed, so no fetch and no backdated close.
        self._write([], [_fixture("missed", 5.5)])
        clock = [1000.0]
        with self._dedup_advancing_clock(clock, 360.0):
            doc, _n, n_entries, tick = self._run_retry(
                monotonic=lambda: clock[0])
        self.assertEqual(self.fetched, [])
        self.assertEqual(n_entries, 0)
        self.assertNotIn("missed", doc["prices"])
        self.assertEqual(tick["missed_event_ids"], ["missed"])

    def test_tick_start_anchor_counts_time_before_run(self):
        # main() captures now and tick_start together, before the
        # lock and the load, and passes tick_start in: time spent
        # before run() entry counts too.
        self._write([], [_fixture("missed", 10)])
        doc, _n, n_entries, _tick = self._run_retry(
            monotonic=lambda: 1120.0, tick_start=1000.0)
        self.assertEqual(n_entries, 3)
        for entry in doc["prices"]["missed"]:
            self.assertEqual(entry["retrieved_at"], _iso(2))

    def test_booking_yield_with_urgent_shipped_override(self):
        # Booking holds the shared rate budget: plain fixtures defer,
        # a shipped selection inside 6 min fetches anyway (the T-20
        # rule), because its close is unrecoverable after kickoff.
        self._write([_selection("shipped", 6)],
                    [_fixture("plain", 10), _fixture("shipped", 6)])
        _doc, _n, _e, tick = self._run_retry(
            booking_check=lambda: True)
        self.assertEqual(self.fetched, ["shipped"])
        self.assertEqual(tick["deferred_booking_event_ids"], ["plain"])


class TestRetrySummary(RetryCase):
    def test_summary_counts_t10_recovery_and_names_still_missing(self):
        self._write([_selection("recovered", 10),
                     _selection("still-missed", 10)],
                    [_fixture("recovered", 10),
                     _fixture("still-missed", 10)])
        summ.append_tick_record(self.run_dir, {
            "driver": "t10", "window_min": 5.0, "window_max": 15.0,
            "due_events": 2, "attempted_events": 2,
            "captured_events": 1, "captured_event_ids": ["recovered"],
            "missed_event_ids": ["still-missed"],
            "skipped_captured_event_ids": [],
            "breaker_skipped": 0, "deadline_hit": False,
            "deferred_booking_event_ids": []})
        with open(os.path.join(self.run_dir, "closing_prices.json"), "w") as f:
            json.dump({"prices": {"recovered": [{
                "market_id": "1", "specifier": "", "outcome": "Home",
                "odds": 1.5, "retrieved_at": _iso(0),
                "kickoff_utc": _iso(10),
                "source": "bookie:close:t10_retry",
                "closing_source_tier": "sportybet",
                "snapshot_window": "T-5..15"}]}}, f)
        summary = summ.compute_summary(
            self.run_dir, now=NOW + timedelta(minutes=30))
        self.assertEqual(summary["coverage_pct"], 50.0)
        self.assertEqual(
            [m["eventId"] for m in summary["scored_missing_events"]],
            ["still-missed"])
        self.assertEqual(summary["t10_retry"]["ticks"], 1)
        self.assertEqual(summary["t10_retry"]["captured_events"], 1)
        self.assertEqual(summary["t10_retry"]["recovered_event_ids"],
                         ["recovered"])
        self.assertEqual(summary["t10_retry"]["still_missed_event_ids"],
                         ["still-missed"])
        lines = "\n".join(summ.format_summary_lines(summary))
        self.assertIn("T-10 retry", lines)
        self.assertIn("still-missed", lines)


class TestRetryCron(unittest.TestCase):
    def test_cron_file_disabled_record_and_offset(self):
        path = os.path.join(
            REPO_DIR, "crons", "minutely",
            "goat-closing-retry-t10__interval@5m.md")
        with open(path) as f:
            text = f.read()
        frontmatter = text.split("---", 2)[1]
        # Test-change-reason: enabled in the repo on 23 Dec 2026
        # after closing coverage was zero, then all three closing
        # jobs were disabled live on 25 Dec 2026 after that date
        # closing summary was final. They restore only for a
        # later authorised board date closing window, then
        # disable again. The repo record reconciled to live
        # state on 29 Dec 2026 must say disabled, so cron sync
        # refuses drift instead of hiding it.
        self.assertIn("\nenabled: false\n", frontmatter)
        self.assertIn("id: goat-closing-retry-t10", frontmatter)
        # Offset from T-20 (xx:x2:40) and T-30 (xx:x0:10 / xx:x5:10).
        self.assertIn("at: 2026-12-17T12:03:55", frontmatter)
        self.assertIn("--retry-missed", text)
        self.assertIn("--pace-seconds 1", text)
        self.assertIn("60 second tick deadline", text)
        self.assertIn("Never book, never send, never deliver", text)


if __name__ == "__main__":
    unittest.main()
