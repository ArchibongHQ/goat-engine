#!/usr/bin/env python3
"""D-14 tests: closing-odds sweep covers every scored candidate and
counts missing prices instead of hiding them.

Covers the three gaps the 9 Dec evidence showed:
  1. SELECTION-only due: a fixture analysed but without a shipped
     pick never became due, so it never got a close.
  2. Midnight boundary: a 00:00-00:35 kickoff's capture windows fall
     on the previous day, when the sweep reads this day's folder.
  3. Missing never counted: no tick or run artifact recorded which
     due candidates got no close.

Proof anchors (9 Dec 2026, verified on disk): 142 scored candidates,
4 with no close in either artifact (URA v Bul, AEL v Enosis, Bravos
v Wiliete, Universitario v Alianza Lima -- the last a 00:00 kickoff),
plus 2 acquired fixtures with no verdict at all.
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
sys.path.insert(0, HERE)
sys.path.insert(0, FILES_DIR)

# The suite runs every test module in one process and the older
# closing tests pin the LIVE copies of these modules in sys.modules.
# Load the REPO files by path under their real names so these tests
# exercise the D-14 code no matter which module imported first
# (the driver imports closing_odds as co_mod and calls the new
# due_fixtures, so the repo copy must win for all three).
# tearDownModule restores whatever was cached before, so later
# modules are unaffected.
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

# Restore the previously cached modules immediately: the repo objects
# above keep their own references (the driver bound co_mod and
# sweep_summary at import), but any other module that imports
# closing_odds / closing_snapshot_driver afterwards must get the
# copy it expects (the older tests pin the live copies). Restoring
# here -- rather than in tearDownModule -- matters because the suite
# imports every module before running any test, so a replacement left
# in place would leak into tests that run before this module's own.
for _name, _mod in _PREV_MODULES.items():
    if _mod is None:
        sys.modules.pop(_name, None)
    else:
        sys.modules[_name] = _mod

NOW_T20 = datetime(2026, 12, 2, 2, 30, tzinfo=timezone.utc)
NOW_T30 = datetime(2026, 12, 2, 2, 30, tzinfo=timezone.utc)
KO_T30 = "2026-12-02T03:00:00+00:00"  # 30 min after NOW_T30: T-25..35


def _book(event_id):
    """factsCenter event data: one 1X2 market, three outcomes."""
    return {"eventId": event_id, "matchStatus": "Not start",
            "estimateStartTime": 1796166000000,
            "markets": [{"id": "1", "name": "1X2", "specifier": "",
                         "outcomes": [{"desc": "Home", "odds": 1.5,
                                       "isActive": True},
                                      {"desc": "Draw", "odds": 4.0,
                                       "isActive": True},
                                      {"desc": "Away", "odds": 6.0,
                                       "isActive": True}]}]}


def _selection(event_id, mins, now=NOW_T20):
    ko = (now + timedelta(minutes=mins)).isoformat().replace("+00:00", "Z")
    return {"eventId": event_id, "verdict": "SELECTION",
            "kickoff_wat": ko, "market": "1X2", "market_family": "1x2",
            "market_id": "1", "specifier": "", "outcome": "Home",
            "odds": 1.5}


def _fixture(event_id, mins, now=NOW_T20):
    ko = (now + timedelta(minutes=mins)).isoformat().replace("+00:00", "Z")
    return {"eventId": event_id, "kickoff_wat": ko,
            "home": "A", "away": "B", "league": "Test League"}


class TestFixtureDrivenDueT20(unittest.TestCase):
    """T-20 sweep: a fixture with no verdict is still due."""

    def test_fixture_without_verdict_is_captured(self):
        fx = _fixture("sr:match:9", 15)
        rows = co.capture_due([], NOW_T20, fetch=lambda eid: _book(eid),
                              fixtures=[fx])
        self.assertEqual({r["eventId"] for r in rows}, {"sr:match:9"})
        self.assertEqual(len(rows), 3)  # full book: 1X2 trio
        self.assertTrue(all(r["odds_taken"] is None for r in rows))

    def test_fixture_with_verdict_carries_taken_odds(self):
        fx = _fixture("sr:match:9", 15)
        rows = co.capture_due([_selection("sr:match:9", 15)], NOW_T20,
                              fetch=lambda eid: _book(eid),
                              fixtures=[fx])
        home = [r for r in rows if r["outcome"] == "Home"]
        self.assertEqual(len(home), 1)
        self.assertEqual(home[0]["odds_taken"], 1.5)

    def test_verdicts_only_path_unchanged(self):
        # No fixtures given: the old behaviour -- only SELECTION
        # verdicts are due, a NO_BET verdict is not.
        no_bet = dict(_selection("sr:match:7", 15), verdict="NO_BET")
        rows = co.capture_due([_selection("sr:match:9", 15), no_bet],
                              NOW_T20, fetch=lambda eid: _book(eid))
        self.assertEqual({r["eventId"] for r in rows}, {"sr:match:9"})

    def test_due_fixtures_window(self):
        # (now, now+20]: 15 min out is due, 25 min out is not, and a
        # fixture already kicked off is not.
        due = co.due_fixtures([_fixture("sr:match:1", 15),
                               _fixture("sr:match:2", 25),
                               _fixture("sr:match:3", -5)],
                              NOW_T20, 0.0, 20.0)
        self.assertEqual([fx["eventId"] for fx, _ko, _m in due],
                         ["sr:match:1"])


class TestNextDayEarlyFiles(unittest.TestCase):
    """Midnight boundary: tomorrow's early files are visible tonight."""

    def test_load_next_day_early(self):
        with tempfile.TemporaryDirectory() as tmp:
            today = os.path.join(tmp, "2026-12-08")
            tomorrow = os.path.join(tmp, "2026-12-09")
            os.makedirs(today)
            os.makedirs(tomorrow)
            with open(os.path.join(tomorrow, "early_events.json"), "w") as f:
                json.dump({"events": [_fixture("sr:match:1", 5,
                                              now=datetime(2026, 12, 9, 0, 0,
                                                           tzinfo=timezone.utc))]}, f)
            with open(os.path.join(tomorrow, "early_verdicts.json"), "w") as f:
                json.dump({"verdicts": [_selection("sr:match:1", 5,
                                                   now=datetime(2026, 12, 9, 0, 0,
                                                                tzinfo=timezone.utc))]}, f)
            fixtures, verdicts = summ.load_next_day_early(today)
            self.assertEqual([fx["eventId"] for fx in fixtures],
                             ["sr:match:1"])
            self.assertEqual([v["eventId"] for v in verdicts],
                             ["sr:match:1"])

    def test_no_next_day_folder_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            today = os.path.join(tmp, "2026-12-08")
            os.makedirs(today)
            self.assertEqual(summ.load_next_day_early(today), ([], []))
            self.assertEqual(summ.load_next_day_early(tmp), ([], []))


class TestE3TickSummary(unittest.TestCase):
    """T-30 driver: the tick reports due/attempted/captured/missed."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run_dir = self.tmp.name

    def _fixtures_file(self, events):
        path = os.path.join(self.run_dir, "events.json")
        with open(path, "w") as f:
            json.dump({"events": events}, f)
        return path

    def test_missed_event_is_reported(self):
        fx1 = _fixture("sr:match:1", 30, now=NOW_T30)
        fx2 = _fixture("sr:match:2", 30, now=NOW_T30)
        fx_path = self._fixtures_file([fx1, fx2])

        def fake_fetch(event_id):
            if event_id == "sr:match:2":
                return None  # fetch fails all attempts
            return _book(event_id)

        tick_summary = {}
        doc, n_events, n_entries, _abs = drv.run(
            self.run_dir, os.path.join(self.run_dir, "verdicts.json"),
            [], NOW_T30, 25.0, 35.0, fetch=fake_fetch,
            fixtures_paths=[fx_path], tick_summary=tick_summary)
        self.assertEqual(tick_summary["due_events"], 2)
        self.assertEqual(tick_summary["attempted_events"], 2)
        self.assertEqual(tick_summary["captured_events"], 1)
        self.assertEqual(tick_summary["missed_event_ids"], ["sr:match:2"])
        self.assertEqual(set(doc["prices"]), {"sr:match:1"})

    def test_fixture_without_verdict_gets_entries(self):
        fx = _fixture("sr:match:1", 30, now=NOW_T30)
        fx_path = self._fixtures_file([fx])
        tick_summary = {}
        doc, n_events, n_entries, _abs = drv.run(
            self.run_dir, os.path.join(self.run_dir, "verdicts.json"),
            [], NOW_T30, 25.0, 35.0,
            fetch=lambda eid: _book(eid),
            fixtures_paths=[fx_path], tick_summary=tick_summary)
        self.assertEqual(n_events, 1)
        self.assertEqual(n_entries, 3)  # full book, no verdict needed
        self.assertEqual(tick_summary["missed_event_ids"], [])

    def test_snapshot_event_with_fixture_ko_and_no_picks(self):
        entries = drv.snapshot_event(
            "sr:match:1", [], NOW_T30,
            fetch=lambda eid: _book(eid),
            ko=datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc))
        self.assertEqual(len(entries), 3)

    def test_snapshot_event_without_ko_or_picks_returns_none(self):
        entries = drv.snapshot_event(
            "sr:match:1", [], NOW_T30, fetch=lambda eid: _book(eid))
        self.assertEqual(entries, [])


class TestSweepSummary(unittest.TestCase):
    """The per-run summary counts missing explicitly (0 is a number)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run_dir = os.path.join(self.tmp.name, "2026-12-09")
        os.makedirs(self.run_dir)
        self.now = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)

    def _verdict(self, event_id, ko_hour):
        return {"eventId": event_id, "verdict": "SELECTION",
                "kickoff_wat": f"2026-12-09T{ko_hour:02d}:00:00+01:00",
                "market": "1X2", "outcome": "Home", "odds": 1.5}

    def _write_run(self, verdicts, jsonl_rows, prices_entries):
        with open(os.path.join(self.run_dir, "verdicts.json"), "w") as f:
            json.dump({"verdicts": verdicts}, f)
        with open(os.path.join(self.run_dir, "events.json"), "w") as f:
            json.dump({"events": [
                {"eventId": v["eventId"], "kickoff_wat": v["kickoff_wat"]}
                for v in verdicts]}, f)
        os.makedirs(os.path.join(self.run_dir, "closing_odds"),
                    exist_ok=True)
        with open(os.path.join(self.run_dir, "closing_odds",
                               "2026-12-09.jsonl"), "w") as f:
            for r in jsonl_rows:
                f.write(json.dumps(r) + "\n")
        with open(os.path.join(self.run_dir, "closing_prices.json"), "w") as f:
            json.dump({"date": "2026-12-09", "source": "bookie:close",
                       "prices": prices_entries}, f)

    def test_finalize_counts_missing(self):
        # A: close in the jsonl only. B: close in closing_prices only.
        # C: no close anywhere -> missing.
        verdicts = [self._verdict("sr:match:A", 18),
                    self._verdict("sr:match:B", 18),
                    self._verdict("sr:match:C", 18)]
        self._write_run(
            verdicts,
            [{"eventId": "sr:match:A", "seen_at": "2026-12-09T16:30:00Z",
              "kickoff_utc": "2026-12-09T17:00:00Z"}],
            {"sr:match:B": [{"retrieved_at": "2026-12-09T16:30:00Z",
                             "kickoff_utc": "2026-12-09T17:00:00Z",
                             "odds": 1.5}]})
        s = summ.compute_summary(self.run_dir, now=self.now)
        self.assertEqual(s["scored_candidates"], 3)
        self.assertEqual(s["scored_with_close"], 2)
        self.assertEqual(s["scored_missing"], 1)
        self.assertEqual([e["eventId"] for e in s["scored_missing_events"]],
                         ["sr:match:C"])
        self.assertTrue(s["final"])

    def test_midnight_wat_close_in_prev_day_artifacts_counts(self):
        # 9 Dec proof anchor: Universitario kicked off 00:00 WAT
        # (23:00 UTC 8 Dec), so a UTC-hour test would miss it. Its
        # close can only live in the previous day's artifacts.
        verdicts = [self._verdict("sr:match:MID", 0)]
        self._write_run(verdicts, [], {})
        prev_dir = os.path.join(self.tmp.name, "2026-12-08")
        os.makedirs(prev_dir)
        with open(os.path.join(prev_dir, "closing_prices.json"), "w") as f:
            json.dump({"date": "2026-12-08", "source": "bookie:close",
                       "prices": {"sr:match:MID": [
                           {"retrieved_at": "2026-12-08T22:30:00Z",
                            "kickoff_utc": "2026-12-08T23:00:00Z",
                            "odds": 1.5}]}}, f)
        s = summ.compute_summary(self.run_dir, now=self.now)
        self.assertTrue(s["prev_day_artifacts_consulted"])
        self.assertEqual(s["scored_with_close"], 1)
        self.assertEqual(s["scored_missing"], 0)

    def test_zero_missing_is_a_number(self):
        verdicts = [self._verdict("sr:match:A", 18)]
        self._write_run(
            verdicts,
            [{"eventId": "sr:match:A", "seen_at": "2026-12-09T16:30:00Z",
              "kickoff_utc": "2026-12-09T17:00:00Z"}],
            {})
        s = summ.compute_summary(self.run_dir, now=self.now)
        self.assertIn("scored_missing", s)
        self.assertEqual(s["scored_missing"], 0)
        self.assertEqual(s["scored_missing_events"], [])

    def test_post_kickoff_row_does_not_count_as_close(self):
        verdicts = [self._verdict("sr:match:A", 18)]
        self._write_run(
            verdicts,
            [{"eventId": "sr:match:A", "seen_at": "2026-12-09T17:30:00Z",
              "kickoff_utc": "2026-12-09T17:00:00Z"}],
            {})
        s = summ.compute_summary(self.run_dir, now=self.now)
        self.assertEqual(s["scored_missing"], 1)

    def test_event_not_yet_kicked_off_is_not_missing(self):
        verdicts = [self._verdict("sr:match:A", 18)]
        self._write_run(verdicts, [], {})
        midday = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
        s = summ.compute_summary(self.run_dir, now=midday)
        self.assertEqual(s["scored_missing"], 0)
        self.assertFalse(s["final"])

    def test_maybe_finalize_skips_when_kickoffs_pending(self):
        verdicts = [self._verdict("sr:match:A", 18)]
        self._write_run(verdicts, [], {})
        midday = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
        self.assertIsNone(summ.maybe_finalize(self.run_dir, now=midday))
        self.assertFalse(os.path.exists(
            os.path.join(self.run_dir, "closing_sweep_summary.json")))

    def test_maybe_finalize_known_kickoffs_skips_reload(self):
        # 19 Dec 2026: maybe_finalize reloaded verdicts + fixtures
        # every tick (~20s under load) only to learn kickoffs were
        # still pending. Callers that already hold the rows pass
        # their kickoffs; pending kickoffs return None with no reload
        # (this run dir is empty, so a reload would find no kickoffs
        # and also return None -- the pin is that known future
        # kickoffs short-circuit before any file read).
        midday = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
        future = datetime(2026, 12, 9, 18, 0, tzinfo=timezone.utc)
        with mock.patch.object(summ, "_load_json_list",
                               side_effect=AssertionError("reloaded")):
            self.assertIsNone(summ.maybe_finalize(
                self.run_dir, now=midday, kickoffs=[future]))

    def test_finalize_writes_summary_and_is_idempotent(self):
        verdicts = [self._verdict("sr:match:A", 18)]
        self._write_run(
            verdicts,
            [{"eventId": "sr:match:A", "seen_at": "2026-12-09T16:30:00Z",
              "kickoff_utc": "2026-12-09T17:00:00Z"}],
            {})
        first = summ.maybe_finalize(self.run_dir, now=self.now)
        self.assertIsNotNone(first)
        self.assertEqual(first["scored_missing"], 0)
        path = os.path.join(self.run_dir, "closing_sweep_summary.json")
        self.assertTrue(os.path.exists(path))
        # Second call: inputs unchanged, nothing rewritten.
        self.assertIsNone(summ.maybe_finalize(self.run_dir, now=self.now))

    def test_tick_record_round_trips(self):
        summ.append_tick_record(self.run_dir, {
            "driver": "t20", "due_events": 2, "attempted_events": 2,
            "captured_events": 1, "missed_event_ids": ["sr:match:X"],
            "breaker_skipped": 0, "deadline_hit": False})
        records = summ.load_tick_records(self.run_dir)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["missed_event_ids"], ["sr:match:X"])
        self.assertEqual(records[0]["driver"], "t20")


if __name__ == "__main__":
    unittest.main()
