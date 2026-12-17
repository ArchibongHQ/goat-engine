#!/usr/bin/env python3
"""Scorecard wiring: scored-share census reaches the night board.

The morning board writes scored_share.json (D-20: share of offered
markets actually scored, 95 percent floor, logged-only residue).
The night board must surface it, or the delivered scorecard hides
how much of the offered market set was never priced.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                ".."))
import build_scorecard as builder


def _run_dir(tmp, census=None):
    run = os.path.join(tmp, "2026-12-17")
    os.makedirs(run)
    with open(os.path.join(run, "verdicts.json"), "w") as f:
        json.dump({"verdicts": []}, f)
    if census is not None:
        with open(os.path.join(run, "scored_share.json"), "w") as f:
            json.dump(census, f)
    return run


CENSUS = {
    "decision": "D-20",
    "floor": 0.95,
    "unavailable": None,
    "fixtures_analysed": 334,
    "fixtures_with_payload": 330,
    "fixtures_without_payload": ["sr:match:1", "sr:match:2"],
    "candidate_files": 6,
    "markets_offered": 31089,
    "markets_scored": 3206,
    "markets_logged_only": 27883,
    "scored_share": 3206 / 31089,
    "below_floor": True,
    "residue": [
        {"market": "Correct Score", "offered": 334, "logged_only": 334},
        {"market": "Asian Corners", "offered": 300, "logged_only": 290},
    ],
}


class TestScorecardScoredShareWiring(unittest.TestCase):
    def test_census_rendered_below_floor(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, CENSUS), "main"))
        self.assertIn("Scored share", doc)
        self.assertIn("10.3%", doc)
        self.assertIn("3206", doc)
        self.assertIn("31089", doc)
        self.assertIn("27883", doc)
        self.assertIn("BELOW", doc)
        self.assertIn("95%", doc)
        self.assertIn("Correct Score", doc)   # biggest residue named
        self.assertIn("2 fixtures", doc)      # without payload counted

    def test_missing_file_is_honest_not_at_floor(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(_run_dir(tmp), "main"))
        self.assertIn("Scored share", doc)
        self.assertIn("not available", doc)
        self.assertIn("never read as meeting the floor", doc)

    def test_unavailable_census_shows_reason_no_share(self):
        census = dict(CENSUS, unavailable="FileNotFoundError: no batch "
                      "candidate files", scored_share=None,
                      below_floor=None)
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, census), "main"))
        self.assertIn("unavailable", doc)
        self.assertIn("no batch candidate files", doc)
        self.assertNotIn("10.3%", doc)

    def test_below_floor_derived_not_trusted(self):
        # A census claiming below_floor false at 10.3 percent must
        # still read BELOW: the flag is derived from share and floor.
        census = dict(CENSUS, below_floor=False)
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, census), "main"))
        self.assertIn("BELOW", doc)

    def test_hostile_values_escaped_and_typed(self):
        census = dict(CENSUS, scored_share="10.3",
                      residue=[{"market": "<script>alert(1)</script>",
                                "offered": "x", "logged_only": 1}])
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, census), "main"))
        self.assertNotIn("<script>alert(1)</script>", doc)
        self.assertIn("&lt;script&gt;", doc)
        self.assertIn("not recorded", doc)


if __name__ == "__main__":
    unittest.main()
