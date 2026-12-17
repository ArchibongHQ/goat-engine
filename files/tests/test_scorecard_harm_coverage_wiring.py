#!/usr/bin/env python3
"""Scorecard wiring: goals-rich harm + coverage reach the night board.

The nightly cron settles the paired harm feed and writes
goals_rich_harm_<date>.json before building the scorecard, and
acquisition writes coverage.json. The scorecard must surface both,
or the delivered board is blind to harm and usable coverage.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                ".."))
import build_scorecard as builder


def _run_dir(tmp, harm=None, coverage=None):
    run = os.path.join(tmp, "2026-12-17")
    os.makedirs(run)
    with open(os.path.join(run, "verdicts.json"), "w") as f:
        json.dump({"verdicts": []}, f)
    if harm is not None:
        with open(os.path.join(run, "goals_rich_harm_2026-12-17.json"),
                  "w") as f:
            json.dump(harm, f)
    if coverage is not None:
        with open(os.path.join(run, "coverage.json"), "w") as f:
            json.dump(coverage, f)
    return run


HARM = {
    "status": "INSUFFICIENT",
    "primary_pooled": {"n": 12, "status": "INSUFFICIENT",
                       "mean_diff_per_unit": -0.031,
                       "cs_lo": -0.42, "cs_hi": 0.35},
    "n_live_paired_units": 12,
    "n_reconstructed_paired_units": 40,
    "n_quarantined_synthetic": 2,
    "by_category": {
        "three_odds": {"n": 7, "status": "INSUFFICIENT"},
        "goal_rush": {"n": 5, "status": "INSUFFICIENT"},
    },
    "scored_days": 3,
    "kill_switch_current": False,
    "recommendation": "INSUFFICIENT paired units (n=12 < 30).",
}

COVERAGE = {
    "odds_present_share": 0.98,
    "stats_present_share": 0.90,
    "xg_share": 0.25,
    "weather_share": 0.80,
    "elo_share": 0.70,
    "leagues_total": 42,
    "payload_coverage": {
        "averagesquad": {"unit": "team", "nonempty": 339, "total": 1250,
                         "nonempty_share": 0.271, "present": 1250,
                         "present_share": 1.0, "empty_shell": 911},
        "form": {"unit": "fixture", "nonempty": 300, "total": 334,
                 "nonempty_share": 0.898, "present": 334,
                 "present_share": 1.0, "empty_shell": 34},
    },
}


class TestScorecardHarmCoverageWiring(unittest.TestCase):
    def test_harm_and_coverage_rendered(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run_dir(tmp, harm=HARM, coverage=COVERAGE)
            doc = builder.build(builder.gather(run, "main"))
        self.assertIn("Goals-rich harm", doc)
        self.assertIn("INSUFFICIENT", doc)
        self.assertIn("12/30", doc)
        self.assertIn("three_odds", doc)
        self.assertIn("goal_rush", doc)
        # Reconstructed rows stay labelled and excluded, never pooled.
        self.assertIn("40 reconstructed", doc)
        self.assertIn("excluded", doc)
        self.assertIn("Coverage", doc)
        self.assertIn("98%", doc)          # odds share
        self.assertIn("averagesquad", doc)  # worst payload family named
        self.assertIn("27.1%", doc)         # its usable share

    def test_missing_files_are_honest_not_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run_dir(tmp)
            doc = builder.build(builder.gather(run, "main"))
        self.assertIn("Goals-rich harm", doc)
        self.assertIn("not yet run", doc)
        self.assertIn("never read as OK", doc)
        self.assertIn("coverage.json", doc)

    def test_harm_flag_status_shown(self):
        harm = dict(HARM, status="HARM",
                    primary_pooled={"n": 44, "status": "HARM",
                                    "mean_diff_per_unit": -0.09,
                                    "cs_lo": -0.15, "cs_hi": -0.03},
                    n_live_paired_units=44)
        with tempfile.TemporaryDirectory() as tmp:
            run = _run_dir(tmp, harm=harm, coverage=COVERAGE)
            doc = builder.build(builder.gather(run, "main"))
        self.assertIn("HARM", doc)
        self.assertIn("44/30", doc)
        self.assertIn("kill switch", doc.lower())


    def test_hostile_file_values_escaped_and_typed(self):
        harm = dict(HARM, recommendation="<script>alert(1)</script>",
                    n_live_paired_units="12")
        coverage = dict(COVERAGE, odds_present_share="98",
                        payload_coverage={"x": {"nonempty_share": "bad"}})
        with tempfile.TemporaryDirectory() as tmp:
            run = _run_dir(tmp, harm=harm, coverage=coverage)
            doc = builder.build(builder.gather(run, "main"))
        self.assertNotIn("<script>alert(1)</script>", doc)
        self.assertIn("&lt;script&gt;", doc)
        self.assertIn("not recorded", doc)


if __name__ == "__main__":
    unittest.main()
