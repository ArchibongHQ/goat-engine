#!/usr/bin/env python3
"""F-238 late settlement: the morning fetch covers early-pass fixtures.

7 Dec 2026: the 01:00 sweep dropped 9 already-kicked-off fixtures from
events.json as "already kicked off (all 9 in early-pass verdicts,
early-pass owned)", so results_fetch.py never attempted them and their
legs stayed no_result forever (no mechanism had ever settled a no-result
leg afterwards). The fetch input is now events.json + early_events.json
merged by eventId (results_fetch --include-events, wired by
morning_scoring.results_fetch_argv), and re-running morning_scoring.py
--date for a prior day late-settles that day the same way.

Run: python3 tests/test_f238_late_settlement.py
  or: python3 tests/run_tests.py   (from the files dir)
"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import importlib.util

FILES_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES_DIR)


def _load_local_module(name):
    """Load <name>.py from THIS repo's files dir by path.

    The full suite loads test_e3_score_path.py first, which imports
    results_fetch from the LIVE pipeline dir (E3_MODULES_DIR defaults
    to live) — so a plain `import results_fetch` here would get the
    live copy, which has no merge_event_lists / --include-events, and
    these tests would error in the suite while passing standalone.
    Loading by path guarantees this file tests the repo code.
    """
    path = os.path.join(FILES_DIR, name + ".py")
    spec = importlib.util.spec_from_file_location(name + "_local", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


import morning_scoring as ms
import results_fetch as rf

if not hasattr(rf, "merge_event_lists"):
    rf = _load_local_module("results_fetch")
if not hasattr(ms, "results_fetch_argv"):
    ms = _load_local_module("morning_scoring")

TMPROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tmp")
os.makedirs(TMPROOT, exist_ok=True)


def ev(event_id, home, away, kickoff="2026-12-07T15:00:00Z"):
    return {"eventId": event_id, "home": home, "away": away,
            "league": "Test League", "kickoff_wat": kickoff}


def fake_resolved(evv, cache_dir, use_cache=True):
    """Stub _fetch_one_gismo: every fixture resolves 2-1 (home win)."""
    return ({"eventId": evv["eventId"], "home": evv.get("home"),
             "away": evv.get("away"), "home_score": 2, "away_score": 1,
             "ht_home": 1, "ht_away": 0, "status": "Ended", "winner": "home",
             "source": "gismo-lastx", "matched_by": "sr:match id",
             "counts": {}}, "resolved", None)


class TestMergeEventLists(unittest.TestCase):
    """merge_event_lists: extras only add fixtures the primary lacks."""

    def test_adds_missing_ids_primary_wins_on_clash(self):
        primary = [ev("sr:match:1", "A", "B"), ev("sr:match:2", "C", "D")]
        extra = [ev("sr:match:2", "C-CHANGED", "D"),  # clash: primary wins
                 ev("sr:match:3", "E", "F"),          # missing: added
                 {"home": "NoId", "away": "Team"}]     # no eventId: skipped
        merged, added = rf.merge_event_lists(primary, extra)
        self.assertEqual(added, 1)
        self.assertEqual([e["eventId"] for e in merged],
                         ["sr:match:1", "sr:match:2", "sr:match:3"])
        self.assertEqual(merged[1]["home"], "C")

    def test_empty_extras_is_identity(self):
        primary = [ev("sr:match:1", "A", "B")]
        merged, added = rf.merge_event_lists(primary, [], None)
        self.assertEqual(merged, primary)
        self.assertEqual(added, 0)

    def test_multiple_extras_dedupe_across_all(self):
        primary = [ev("sr:match:1", "A", "B")]
        merged, added = rf.merge_event_lists(
            primary,
            [ev("sr:match:2", "C", "D")],
            [ev("sr:match:2", "C", "D"), ev("sr:match:3", "E", "F")])
        self.assertEqual(added, 2)
        self.assertEqual([e["eventId"] for e in merged],
                         ["sr:match:1", "sr:match:2", "sr:match:3"])


class TestIncludeEventsEndToEnd(unittest.TestCase):
    """--include-events puts a dropped early-pass fixture into results.json."""

    def _write_run(self, main_events, early_events):
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        with open(os.path.join(run_dir, "events.json"), "w") as f:
            json.dump(main_events, f)
        early_path = os.path.join(run_dir, "early_events.json")
        with open(early_path, "w") as f:
            json.dump(early_events, f)
        return run_dir, early_path

    def test_early_pass_fixture_is_fetched_and_resolved(self):
        main_events = [ev("sr:match:100", "A", "B"),
                       ev("sr:match:101", "C", "D")]
        early_events = [ev("sr:match:102", "E", "F", "2026-12-07T00:30:00Z"),
                        ev("sr:match:100", "A", "B")]  # duplicate: not double-counted
        run_dir, early_path = self._write_run(main_events, early_events)
        with mock.patch.object(rf, "_fetch_one_gismo", side_effect=fake_resolved):
            rc = rf.main(["--run-dir", run_dir, "--date", "2026-12-07",
                          "--include-events", early_path, "--no-second-source"])
        self.assertEqual(rc, 0)
        with open(os.path.join(run_dir, "results.json")) as f:
            doc = json.load(f)
        self.assertEqual(doc["fixtures_total"], 3)
        self.assertEqual({r["eventId"] for r in doc["fixtures"]},
                         {"sr:match:100", "sr:match:101", "sr:match:102"})
        self.assertEqual(doc["missing_count"], 0)

    def test_without_include_the_early_fixture_never_appears(self):
        # The bug shape: events.json alone has no early-pass fixture, so
        # the fetch never attempts it -- it stays missing, never resolved.
        main_events = [ev("sr:match:100", "A", "B"),
                       ev("sr:match:101", "C", "D")]
        early_events = [ev("sr:match:102", "E", "F", "2026-12-07T00:30:00Z")]
        run_dir, _ = self._write_run(main_events, early_events)
        with mock.patch.object(rf, "_fetch_one_gismo", side_effect=fake_resolved):
            rc = rf.main(["--run-dir", run_dir, "--date", "2026-12-07",
                          "--no-second-source"])
        self.assertEqual(rc, 0)
        with open(os.path.join(run_dir, "results.json")) as f:
            doc = json.load(f)
        self.assertEqual(doc["fixtures_total"], 2)
        self.assertNotIn("sr:match:102",
                         {r["eventId"] for r in doc["fixtures"]})


class TestMorningScoringArgv(unittest.TestCase):
    """morning_scoring passes early_events.json into the fetch when present."""

    def test_argv_includes_early_events_when_present(self):
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        with open(os.path.join(run_dir, "early_events.json"), "w") as f:
            f.write("[]")
        argv = ms.results_fetch_argv(run_dir, "2026-12-07")
        self.assertIn("--include-events", argv)
        self.assertIn(os.path.join(run_dir, "early_events.json"), argv)
        self.assertIn("--run-dir", argv)
        self.assertIn("2026-12-07", argv)

    def test_argv_omits_include_when_absent(self):
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        argv = ms.results_fetch_argv(run_dir, "2026-12-07")
        self.assertNotIn("--include-events", argv)


if __name__ == "__main__":
    unittest.main(verbosity=2)
