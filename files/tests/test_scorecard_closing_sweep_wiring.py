#!/usr/bin/env python3
"""Scorecard wiring: closing-sweep summary reaches the night board.

closing_sweep_summary.py (D-14) writes closing_sweep_summary.json
with explicit counts, including a missing count of zero. The night
board must surface it, or the delivered scorecard hides how much of
the closing-line value rests on a biased subset of fixtures.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                ".."))
import build_scorecard as builder


def _run_dir(tmp, summary=None):
    run = os.path.join(tmp, "2026-12-17")
    os.makedirs(run)
    with open(os.path.join(run, "verdicts.json"), "w") as f:
        json.dump({"verdicts": []}, f)
    if summary is not None:
        with open(os.path.join(run, "closing_sweep_summary.json"), "w") as f:
            json.dump(summary, f)
    return run


SUMMARY = {
    "date": "2026-12-17",
    "final": True,
    "scored_candidates": 120,
    "scored_with_close": 114,
    "scored_due": 120,
    "scored_due_with_close": 114,
    "coverage_pct": 95.0,
    "scored_missing": 6,
    "scored_missing_events": [
        {"eventId": "sr:match:11", "kickoff_utc": "2026-12-17T18:00:00Z",
         "market": "Over/Under", "outcome": "Over 2.5",
         "home": "Alpha", "away": "Beta"},
        {"eventId": "sr:match:12", "kickoff_utc": "2026-12-17T20:00:00Z",
         "market": "Both Teams To Score", "outcome": "Yes",
         "home": "Gamma", "away": "Delta"},
    ],
    "acquired_fixtures": 200,
    "acquired_no_verdict": 80,
    "acquired_no_verdict_with_close": 40,
    "tick_records": 9,
    "t10_retry": {"ticks": 3, "captured_events": 4,
                  "skipped_captured_events": 2,
                  "still_missed_event_ids": ["sr:match:11"]},
    "prev_day_artifacts_consulted": False,
}


class TestScorecardClosingSweepWiring(unittest.TestCase):
    def test_summary_rendered_with_missed_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, SUMMARY), "main"))
        self.assertIn("Closing sweep", doc)
        self.assertIn("95.0%", doc)
        self.assertIn("114", doc)
        self.assertIn("120", doc)
        self.assertIn("Alpha", doc)        # missed fixture named
        self.assertIn("sr:match:11", doc)
        self.assertIn("4 recovered", doc)  # T-10 retry aggregate

    def test_missing_file_is_honest_not_full_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(_run_dir(tmp), "main"))
        self.assertIn("Closing sweep", doc)
        self.assertIn("not available", doc)
        self.assertIn("never read as full closing coverage", doc)

    def test_coverage_derived_not_trusted(self):
        # A summary claiming 100 percent at 114 of 120 due must
        # still read 95.0 percent: coverage comes from the counts.
        summary = dict(SUMMARY, coverage_pct=100.0)
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, summary), "main"))
        self.assertIn("95.0%", doc)
        self.assertNotIn("100.0%", doc)

    def test_none_due_and_not_final_read_plainly(self):
        summary = dict(SUMMARY, final=False, scored_due=0,
                       scored_due_with_close=0, coverage_pct=None,
                       scored_missing=0, scored_missing_events=[])
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, summary), "main"))
        self.assertIn("none due yet", doc)
        self.assertIn("not final", doc)
        self.assertIn("missed closing fixtures: none", doc)

    def test_hostile_values_escaped_and_typed(self):
        summary = dict(
            SUMMARY, scored_due="120", scored_due_with_close=114,
            scored_missing_events=[
                {"eventId": "<script>alert(1)</script>",
                 "home": "<b>Alpha</b>", "away": "Beta",
                 "market": "M", "outcome": "O",
                 "kickoff_utc": "2026-12-17T18:00:00Z"}])
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, summary), "main"))
        self.assertNotIn("<script>alert(1)</script>", doc)
        self.assertIn("&lt;script&gt;", doc)
        self.assertIn("not recorded", doc)


if __name__ == "__main__":
    unittest.main()
