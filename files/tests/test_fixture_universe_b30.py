#!/usr/bin/env python3
"""B30: the daily booker supplies the fixture universe in codes.json.

The live board read universe-not-supplied with 158 fixtures
accounted because verdicts.json had been rewritten without the
fixture_universe_event_ids key merge_main.py writes. The booker now
copies the universe into codes.json, deriving it from the run
folder batch assignments plus the early verdicts when verdicts.json
no longer carries it. Absent or partial sources supply nothing:
the audit stays universe-not-supplied instead of guessing.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import book_slips_api as booker  # noqa: E402


def _write(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f)


class TestFixtureUniverseB30(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def _assignments(self, batches, early):
        for i, ids in enumerate(batches, 1):
            _write({"batch": i, "eventIds": ids}, os.path.join(
                self.dir, "analysis_batches", "batch_%d.json" % i))
        _write({"verdicts": [{"eventId": e} for e in early]},
               os.path.join(self.dir, "early_verdicts.json"))

    def test_verdicts_universe_wins(self):
        _write({"fixture_universe_event_ids": ["sr:match:9"]},
               os.path.join(self.dir, "verdicts.json"))
        self.assertEqual(booker.fixture_universe(self.dir),
                         ["sr:match:9"])

    def test_assignments_supply_universe_when_verdicts_stripped(self):
        _write({"date": "2026-12-18", "verdicts": []},
               os.path.join(self.dir, "verdicts.json"))
        self._assignments(
            [["sr:match:1"], ["sr:match:2", "sr:match:1"],
             [], [], [], []],
            ["sr:match:3"])
        self.assertEqual(
            booker.fixture_universe(self.dir),
            ["sr:match:1", "sr:match:2", "sr:match:3"])

    def test_existing_codes_universe_kept(self):
        self.assertEqual(
            booker.fixture_universe(
                self.dir,
                {"fixture_universe_event_ids": ["sr:match:7"]}),
            ["sr:match:7"])

    def test_absent_sources_supply_nothing(self):
        self.assertIsNone(booker.fixture_universe(self.dir))

    def test_partial_assignments_supply_nothing(self):
        _write({"batch": 1, "eventIds": ["sr:match:1"]}, os.path.join(
            self.dir, "analysis_batches", "batch_1.json"))
        self.assertIsNone(booker.fixture_universe(self.dir))

    def test_corrupt_verdicts_do_not_abort(self):
        with open(os.path.join(self.dir, "verdicts.json"), "w") as f:
            f.write("{not json")
        self._assignments([["sr:match:1"], [], [], [], [], []], [])
        self.assertEqual(booker.fixture_universe(self.dir),
                         ["sr:match:1"])


if __name__ == "__main__":
    unittest.main()
