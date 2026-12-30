"""Confidence-honesty feed: claimed confidence recomputed per pick.

Lives in files/tests/ so the suite discovers it; the old copy in
files/ sat outside discovery and never ran in CI.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # files/: calibration_website_feed.py

import calibration_website_feed as f


def _day(d, picks):
    os.makedirs(os.path.join(d, "2026-12-16"))
    json.dump({"date": "2026-12-16",
               "summary": {"overall": {"n_graded": 3, "n_win": 2, "n_loss": 1},
                           "clv": {"n_picks": 4, "n_with_closing_price": 1,
                                   "mean_clv_pct": 2.0}},
               # Band midpoint would claim 60.0; per-pick mean must win.
               "by_confidence_band": [{"claimed": 0.6, "n_win": 2, "n_loss": 1}],
               "picks": picks},
              open(os.path.join(d, "2026-12-16", "scores.json"), "w"))


class CalibrationWebsiteFeedTest(unittest.TestCase):
    def test_interim_feed(self):
        with tempfile.TemporaryDirectory() as d:
            _day(d, [
                {"confidence": 70.0, "in_slip": True, "grade": {"outcome": "W"},
                 "clv": {"clv": "available", "usable": True, "clv_log": 0.02,
                         "closing_source_tier": "sportybet"}},
                {"confidence": 50.0, "in_slip": True, "grade": {"outcome": "W"},
                 "clv": {"clv": "not_available"}},
                # Unstamped decisive pick on a stamped day (B50): in
                # no denominator, though the summary counts its loss.
                {"confidence": 80.0, "grade": {"outcome": "L"}},
                # Board-only labelled pick and a push: neither counts
                # toward claimed confidence; the push is a headline
                # pick, so it stays in the CLV denominator (1 of 4).
                {"confidence": 10.0, "in_slip": False, "grade": {"outcome": "W"}},
                {"confidence": 10.0, "in_slip": True, "grade": {"outcome": "P"},
                 "clv": {"clv": "not_available"}},
                {"in_slip": True, "grade": {"outcome": "no_result"},
                 "clv": {"clv": "not_available"}},
            ])
            feed = f.build(d)
            self.assertEqual(feed["scored_days"], 1)
            self.assertEqual(feed["status"], "interim")
            # B50: headline rows only. The summary loss belongs to
            # the unstamped pick, so decisive is 2, not 3.
            self.assertEqual(feed["hit_rate_pct"], 100.0)
            self.assertEqual(feed["decisive_picks"], 2)
            self.assertEqual(feed["claimed_confidence_pct"], 60.0)
            self.assertEqual(feed["claimed_confidence_n"], 2)
            self.assertEqual(feed["denominators"]["clv_denominator"], 4)
            self.assertIn("decisive headline picks",
                          feed["claimed_confidence_denominator"])
            self.assertIn("band midpoint",
                          feed["claimed_confidence_denominator"])
            self.assertEqual(feed["clv_coverage_pct"], 25.0)
            self.assertIn("No proven edge", feed["claim"])
            # Regeneration must not drop the claims gate the site reads.
            self.assertIs(feed["claims_policy"]["publishable"], False)
            self.assertIn("1 scored day,", feed["claims_policy"]["reason"])
            self.assertIsNone(feed["per_bin_min_resolved"])
            self.assertIsNone(feed["hit_rate_ci"])

    def test_per_day_series_counts_reconcile_no_rates(self):
        with tempfile.TemporaryDirectory() as d:
            _day(d, [
                {"confidence": 70.0, "in_slip": True,
                 "grade": {"outcome": "W"}},
                {"confidence": 50.0, "in_slip": True,
                 "grade": {"outcome": "L"}},
                {"confidence": 10.0, "in_slip": True,
                 "grade": {"outcome": "P"}},
                {"confidence": 10.0, "in_slip": False,
                 "grade": {"outcome": "W"}},
            ])
            # Summary only day: counts come from the summary.
            os.makedirs(os.path.join(d, "2026-12-17"))
            json.dump({"date": "2026-12-17",
                       "summary": {"overall": {"n_graded": 5, "n_win": 3,
                                                "n_loss": 1, "n_push": 1},
                                   "clv": {"n_picks": 5}},
                       "picks": []},
                      open(os.path.join(d, "2026-12-17",
                                        "scores.json"), "w"))
            feed = f.build(d)
            series = feed["per_day"]
            self.assertEqual([row["date"] for row in series],
                             ["2026-12-16", "2026-12-17"])
            self.assertEqual(series[0], {
                "date": "2026-12-16", "wins": 1, "losses": 1,
                "pushes": 1, "decisive_picks": 2, "headline_picks": 3,
                "summary_fallback": False})
            self.assertEqual(series[1], {
                "date": "2026-12-17", "wins": 3, "losses": 1,
                "pushes": 1, "decisive_picks": 4, "headline_picks": 5,
                "summary_fallback": True})
            # Series sums to the aggregate, same headline population.
            self.assertEqual(sum(r["wins"] for r in series), feed["wins"])
            self.assertEqual(sum(r["losses"] for r in series),
                             feed["losses"])
            self.assertEqual(len(series), feed["scored_days"])
            # Counts only: no rate prints below the publishing bars.
            for row in series:
                self.assertNotIn("hit_rate_pct", row)
                self.assertNotIn("claimed_confidence_pct", row)

    def test_no_pick_records_claims_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            _day(d, [])
            feed = f.build(d)
            self.assertIsNone(feed["claimed_confidence_pct"])
            self.assertEqual(feed["claimed_confidence_n"], 0)
            self.assertIs(feed["claims_policy"]["publishable"], False)


if __name__ == "__main__":
    unittest.main()
