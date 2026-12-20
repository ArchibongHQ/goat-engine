#!/usr/bin/env python3
"""Tests for the weekly Brier decomposition report.

The report must publish the Murphy decomposition for a large enough
weekly sample, must withhold every number whose sample is too small
to judge, must name missing window days, and must keep the identity
that miscalibration minus discrimination plus uncertainty equals
the mean Brier score.
"""
import datetime
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
import weekly_brier_report as weekly


def make_picks(count, family="goals", start=0):
    """Build decisive scored rows with a spread of claimed chances."""
    rows = []
    for index in range(start, start + count):
        chance = 55 + (index % 40)
        won = (index % 10) < 7
        rows.append({
            "market_family": family,
            "raw_prob": chance,
            "confidence": chance - 5,
            "odds": round(100.0 / chance, 3),
            "grade": {"outcome": "W" if won else "L"},
        })
    return rows


class TestWeeklyBrierReport(unittest.TestCase):
    def test_large_week_publishes_decomposition_and_identity(self):
        end = datetime.date(2026, 12, 20)
        picks_by_date = {
            "2026-12-19": make_picks(180),
            "2026-12-20": make_picks(180, start=180),
        }
        report = weekly.weekly_report(picks_by_date, end)
        headline = report["headline"]
        self.assertEqual(headline["n_decisive"], 360)
        self.assertEqual(headline["status"], "ok")
        self.assertIsNotNone(headline["brier"])
        identity = headline["mcb"] - headline["dsc"] + headline["unc"]
        self.assertAlmostEqual(identity, headline["brier"], places=3)
        text = weekly.render_text(report)
        self.assertIn("miscalibration part", text)
        self.assertIn("discrimination part", text)
        self.assertIn("uncertainty part", text)
        self.assertIn("not margin removed", text)

    def test_small_week_withholds_numbers_and_publishes_counts(self):
        end = datetime.date(2026, 12, 20)
        report = weekly.weekly_report(
            {"2026-12-20": make_picks(40)}, end)
        headline = report["headline"]
        self.assertEqual(headline["status"], "withheld_small_sample")
        self.assertEqual(headline["n_decisive"], 40)
        self.assertIsNone(headline["brier"])
        self.assertIsNone(headline["mcb"])
        self.assertIsNone(headline["dsc"])
        self.assertIsNone(headline["unc"])
        text = weekly.render_text(report)
        self.assertIn("below the publishing minimum", text)
        headline_line = [line for line in text.splitlines()
                         if line.startswith("The headline weekly")][0]
        self.assertNotIn("mean Brier score is", headline_line)

    def test_small_family_withheld_while_headline_publishes(self):
        end = datetime.date(2026, 12, 20)
        picks = make_picks(200, family="goals")
        picks += make_picks(12, family="corners", start=500)
        report = weekly.weekly_report({"2026-12-20": picks}, end)
        self.assertIsNotNone(report["headline"]["brier"])
        corners = report["families"]["corners"]
        self.assertEqual(corners["status"], "withheld_small_sample")
        self.assertIsNone(corners["brier"])
        goals = report["families"]["goals"]
        self.assertIsNotNone(goals["brier"])

    def test_thin_headline_is_labelled_thin(self):
        end = datetime.date(2026, 12, 20)
        report = weekly.weekly_report(
            {"2026-12-20": make_picks(150)}, end)
        self.assertEqual(report["headline"]["status"], "thin")
        self.assertIn("indicative only",
                      weekly.render_text(report))

    def test_missing_days_are_named(self):
        end = datetime.date(2026, 12, 20)
        report = weekly.weekly_report(
            {"2026-12-20": make_picks(150)}, end)
        self.assertIn("2026-12-14", report["missing_days"])
        self.assertIn("2026-12-19", report["missing_days"])
        self.assertNotIn("2026-12-20", report["missing_days"])
        self.assertIn("named rather than skipped silently",
                      weekly.render_text(report))

    def test_pushes_are_excluded_and_counted(self):
        end = datetime.date(2026, 12, 20)
        picks = make_picks(150)
        picks.append({
            "market_family": "goals", "raw_prob": 70,
            "confidence": 65, "odds": 1.43,
            "grade": {"outcome": "P"},
        })
        report = weekly.weekly_report({"2026-12-20": picks}, end)
        self.assertEqual(report["headline"]["n_decisive"], 150)
        self.assertEqual(
            report["headline"]["skipped"]["push_or_half"], 1)

    def test_load_scores_reads_run_folders(self):
        end = datetime.date(2026, 12, 20)
        with tempfile.TemporaryDirectory() as folder:
            day_dir = os.path.join(folder, "2026-12-20")
            os.makedirs(day_dir)
            with open(os.path.join(day_dir, "scores.json"),
                      "w") as handle:
                json.dump({"picks": make_picks(5)}, handle)
            loaded = weekly.load_scores(folder, end)
        self.assertEqual(len(loaded["2026-12-20"]), 5)
        self.assertNotIn("2026-12-19", loaded)

    def test_window_length_must_be_positive(self):
        with self.assertRaises(ValueError):
            weekly.weekly_report({}, datetime.date(2026, 12, 20),
                                 days=0)


if __name__ == "__main__":
    unittest.main()
