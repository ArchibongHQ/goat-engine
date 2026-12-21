#!/usr/bin/env python3
"""Claude audit recommendations twelve and thirteen, completion tests.

Recommendation twelve bars promotion on paired Brier and log-loss
against the de-vigged market on all candidate rows, with closing
line value secondary at a mean of at least zero and coverage of at
least eighty percent. Recommendation thirteen requires closing
line value per leg, chance-space closing line value for
refund-bearing markets, capture quality reported rather than
pooled away, and a sample-size-aware interval beside the mean.
These tests pin the additive fields and checks that complete both
recommendations without changing any selection behaviour.
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                ".."))

import clv  # noqa: E402
import promotion_bars as pb  # noqa: E402


class ChanceSpaceClvTest(unittest.TestCase):
    def test_push_adjusted_chance_move(self):
        # Pick time: win 0.45, push 0.25, lose 0.30, so the
        # conditional chance is 0.45 / 0.75 = 0.60. Close: win 0.52,
        # push 0.20, lose 0.28, so the conditional chance is
        # 0.52 / 0.80 = 0.65. The move is five percentage points.
        out = clv.chance_space_clv(0.45, 0.25, 0.52, 0.20)
        self.assertEqual(out["clv_chance_space"], "available")
        self.assertAlmostEqual(out["pick_conditional_chance"], 0.60)
        self.assertAlmostEqual(out["close_conditional_chance"], 0.65)
        self.assertAlmostEqual(out["chance_space_clv_pp"], 5.0)
        self.assertAlmostEqual(out["chance_space_clv_log"],
                               math.log(0.65 / 0.60), places=6)

    def test_no_push_reduces_to_plain_chance_move(self):
        out = clv.chance_space_clv(0.50, 0.0, 0.55, 0.0)
        self.assertAlmostEqual(out["chance_space_clv_pp"], 5.0)

    def test_impossible_inputs_are_named_not_invented(self):
        for args in [(0.80, 0.30, 0.50, 0.10),
                     (0.50, 1.00, 0.50, 0.10),
                     (None, 0.10, 0.50, 0.10),
                     (True, 0.10, 0.50, 0.10),
                     (0.0, 0.10, 0.50, 0.10),
                     (float("nan"), 0.10, 0.50, 0.10)]:
            out = clv.chance_space_clv(*args)
            self.assertEqual(out["clv_chance_space"], "not_available",
                             args)
            self.assertTrue(out["reason"], args)


class CaptureBucketTest(unittest.TestCase):
    def test_bucket_boundaries(self):
        self.assertEqual(clv.capture_bucket(None), "unknown")
        self.assertEqual(clv.capture_bucket("25"), "unknown")
        self.assertEqual(clv.capture_bucket(float("inf")), "unknown")
        self.assertEqual(clv.capture_bucket(0),
                         "at_or_after_kickoff")
        self.assertEqual(clv.capture_bucket(-5),
                         "at_or_after_kickoff")
        self.assertEqual(clv.capture_bucket(19.9),
                         "under_20_minutes")
        self.assertEqual(clv.capture_bucket(20), "20_to_30_minutes")
        self.assertEqual(clv.capture_bucket(30), "20_to_30_minutes")
        self.assertEqual(clv.capture_bucket(45), "30_to_60_minutes")
        self.assertEqual(clv.capture_bucket(120), "1_to_3_hours")
        self.assertEqual(clv.capture_bucket(600), "over_3_hours")

    def test_row_stamps_capture_minutes_and_bucket(self):
        pick = {"odds": 2.0, "kickoff_wat": "2026-12-20T18:00:00+01:00"}
        entry = {"odds": 1.9, "reference": "bookie_close",
                 "retrieved_at": "2026-12-20T17:35:00+01:00"}
        row = clv.clv_for_pick(pick, entry)
        self.assertEqual(row["capture_minutes_before_kickoff"], 25.0)
        self.assertEqual(row["capture_bucket"], "20_to_30_minutes")

    def test_missing_capture_time_stays_unknown(self):
        row = clv.clv_for_pick({"odds": 2.0},
                               {"odds": 1.9,
                                "reference": "bookie_close"})
        self.assertIsNone(row["capture_minutes_before_kickoff"])
        self.assertEqual(row["capture_bucket"], "unknown")


class MeanClvReportingTest(unittest.TestCase):
    def _rows(self):
        return [
            {"clv": "available", "usable": True, "clv_log": 0.10,
             "clv_pp": 2.0, "reference": "bookie_close",
             "capture_bucket": "20_to_30_minutes"},
            {"clv": "available", "usable": True, "clv_log": -0.02,
             "clv_pp": -0.5, "reference": "bookie_close",
             "capture_bucket": "over_3_hours"},
            {"clv": "available", "usable": True, "clv_log": 0.04,
             "clv_pp": 1.0, "reference": "bookie_close"},
            {"clv": "not_available", "reason": "no close"},
            {"clv": "available", "usable": False, "clv_log": 0.50,
             "reference": "bookie_close",
             "capture_bucket": "20_to_30_minutes"},
        ]

    def test_capture_buckets_and_gaps_are_counted(self):
        out = clv.mean_clv(self._rows())
        self.assertEqual(out["n_picks"], 5)
        self.assertEqual(out["n_without_close"], 1)
        self.assertEqual(out["n_available_but_unusable"], 1)
        buckets = out["by_capture_bucket"]
        self.assertEqual(buckets["20_to_30_minutes"]["n"], 1)
        self.assertEqual(buckets["over_3_hours"]["n"], 1)
        self.assertEqual(buckets["unknown"]["n"], 1)
        self.assertAlmostEqual(
            buckets["20_to_30_minutes"]["mean_clv_log"], 0.10)

    def test_headline_interval_is_sample_size_aware(self):
        out = clv.mean_clv(self._rows())
        self.assertAlmostEqual(out["mean_clv_log"], 0.04)
        low, high = out["headline_ci95_log"]
        self.assertLess(low, out["mean_clv_log"])
        self.assertGreater(high, out["mean_clv_log"])
        self.assertGreater(out["headline_standard_error"], 0)

    def test_single_leg_has_no_interval(self):
        out = clv.mean_clv([self._rows()[0]])
        self.assertIsNone(out["headline_ci95_log"])
        self.assertIsNone(out["headline_standard_error"])


class PromotionBarCompletionTest(unittest.TestCase):
    BAR = {"min_days": 7, "min_paired_picks": 3000,
           "max_family_share": 0.35, "clv_secondary": True,
           "doctrine_change": True}
    GOOD = {"days": 10, "paired_picks": 4000,
            "paired_ci_upper": -0.001, "family_share": 0.30,
            "clv_coverage": 0.90, "clv_mean": 0.01,
            "population": "all_candidate_rows",
            "owner_approved": True}

    def test_complete_result_passes(self):
        self.assertEqual(pb.evaluate(self.BAR, self.GOOD), (True, []))

    def test_negative_clv_mean_fails_beside_good_coverage(self):
        ok, reasons = pb.evaluate(
            self.BAR, {**self.GOOD, "clv_mean": -0.001})
        self.assertFalse(ok)
        self.assertTrue(any("mean of at least zero" in r
                            for r in reasons))

    def test_non_finite_clv_mean_fails(self):
        for bad in (None, float("nan"), float("inf"), True, "0.01"):
            ok, _reasons = pb.evaluate(
                self.BAR, {**self.GOOD, "clv_mean": bad})
            self.assertFalse(ok, bad)

    def test_booked_legs_only_population_fails(self):
        ok, reasons = pb.evaluate(
            self.BAR, {**self.GOOD, "population": "booked_legs"})
        self.assertFalse(ok)
        self.assertTrue(any("all candidate rows" in r
                            for r in reasons))

    def test_older_callers_without_new_fields_keep_behaviour(self):
        older = {k: v for k, v in self.GOOD.items()
                 if k not in ("clv_mean", "population")}
        self.assertEqual(pb.evaluate(self.BAR, older), (True, []))


if __name__ == "__main__":
    unittest.main()
