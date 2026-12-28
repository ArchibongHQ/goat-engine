"""Tests for the variance estimator readings bound in lane 4446 slice 2.

Synthetic rows prove arithmetic and refusal behaviour only. No ratio for
any real family is quoted from these numbers.
"""

import math
import os
import sys
import unittest

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), "..")
)

from variance_estimator import estimate_variance, shrink_league_ratio

STAMP = dict(
    family="throw_ins",
    scope="match_total",
    conditioning="pre_match_shrunk_rates",
    training_days=["2026-12-01", "2026-12-02"],
)


def rows(pairs):
    return [{"y": y, "mu": mu} for y, mu in pairs]


class VarianceEstimatorTest(unittest.TestCase):
    def test_raw_and_conditional_differ_with_mixed_averages(self):
        # Two average levels, counts tight around each level. Raw ratio
        # mixes the level spread in; conditional ratio does not.
        pairs = [(9, 10.0), (11, 10.0)] * 15 + [(29, 30.0), (31, 30.0)] * 15
        out = estimate_variance(rows(pairs), **STAMP)
        self.assertGreater(out["raw_ratio"], out["conditional_ratio"])
        self.assertLess(out["conditional_ratio"], 0.2)

    def test_conditional_below_one_reported_never_clamped(self):
        pairs = [(19, 20.0), (21, 20.0)] * 20
        out = estimate_variance(rows(pairs), **STAMP)
        self.assertLess(out["conditional_ratio"], 1.0)
        self.assertTrue(out["conditional_below_one"])
        self.assertFalse(out["clamp_applied"])
        self.assertTrue(out["arm5_underdispersed_law_required"])

    def test_alpha_shape_and_mu_bins_climb(self):
        # Spread built as variance = mu + 0.2 * mu^2, alternating sides.
        pairs = []
        for mu in (2.0, 5.0, 10.0, 20.0):
            sd = math.sqrt(mu + 0.2 * mu * mu)
            for i in range(20):
                pairs.append((mu + sd if i % 2 == 0 else mu - sd, mu))
        out = estimate_variance(rows(pairs), **STAMP)
        self.assertAlmostEqual(out["alpha"], 0.2, places=6)
        bins = out["mu_bins"]
        self.assertGreaterEqual(len(bins), 2)
        self.assertLess(bins[0]["pearson_ratio"], bins[-1]["pearson_ratio"])
        self.assertEqual(out["shape_hint"], "alpha")

    def test_per_league_refusal_below_30_keeps_pooled(self):
        out = shrink_league_ratio(2.0, 29, 1.4)
        self.assertEqual(out["value"], 1.4)
        self.assertEqual(out["refusal"], "league_training_matches_below_30")
        self.assertEqual(out["weight"], 0.0)

    def test_per_league_shrinkage_weight(self):
        out = shrink_league_ratio(2.0, 45, 1.4)
        self.assertAlmostEqual(out["weight"], 45 / 60)
        self.assertAlmostEqual(out["value"], 0.75 * 2.0 + 0.25 * 1.4)
        self.assertIsNone(out["refusal"])

    def test_underpowered_refuses_fitted_stamp(self):
        pairs = [(9, 10.0), (11, 10.0)] * 20
        out = estimate_variance(
            rows(pairs), heldout_fixtures=169, heldout_days=9, **STAMP
        )
        self.assertFalse(out["fitted_stamp_allowed"])
        self.assertEqual(out["stamp_status"], "underpowered_no_fitted_stamp")

    def test_size_bar_met_still_decision_owed(self):
        pairs = [(9, 10.0), (11, 10.0)] * 20
        out = estimate_variance(
            rows(pairs), heldout_fixtures=170, heldout_days=7, **STAMP
        )
        self.assertTrue(out["fitted_stamp_allowed"])
        self.assertEqual(out["stamp_status"], "size_bar_met_decision_owed")
        self.assertTrue(out["decision_owed"])

    def test_under_30_usable_rows_refuses_every_reading(self):
        out = estimate_variance(rows([(5, 5.0)] * 29), **STAMP)
        self.assertIsNone(out["raw_ratio"])
        self.assertIsNone(out["conditional_ratio"])
        self.assertIsNone(out["alpha"])
        self.assertEqual(out["refusal"], "usable_rows_below_30")

    def test_missing_count_stays_missing_never_zero(self):
        pairs = [(9, 10.0), (11, 10.0)] * 20
        data = rows(pairs) + [{"y": None, "mu": 10.0}, {"mu": 10.0}]
        out = estimate_variance(data, **STAMP)
        self.assertEqual(out["n_usable"], 40)
        self.assertEqual(out["excluded"]["missing_count"], 2)

    def test_invalid_mu_excluded_by_name(self):
        pairs = [(9, 10.0), (11, 10.0)] * 20
        data = rows(pairs) + [
            {"y": 3, "mu": 0.0},
            {"y": 3, "mu": float("nan")},
            {"y": -1, "mu": 5.0},
        ]
        out = estimate_variance(data, **STAMP)
        self.assertEqual(out["n_usable"], 40)
        self.assertEqual(out["excluded"]["invalid_mu"], 2)
        self.assertEqual(out["excluded"]["invalid_count"], 1)

    def test_stamps_carry_scope_conditioning_days_counts(self):
        pairs = [(9, 10.0), (11, 10.0)] * 20
        out = estimate_variance(rows(pairs), fitted_params=2, **STAMP)
        self.assertEqual(out["family"], "throw_ins")
        self.assertEqual(out["scope"], "match_total")
        self.assertEqual(out["conditioning"], "pre_match_shrunk_rates")
        self.assertEqual(out["training_days"], ["2026-12-01", "2026-12-02"])
        self.assertEqual(out["n_usable"], 40)
        self.assertEqual(out["fitted_params"], 2)

    def test_empty_stamp_raises(self):
        with self.assertRaises(ValueError):
            estimate_variance(
                rows([(5, 5.0)] * 40),
                family="",
                scope="match_total",
                conditioning="pre_match_shrunk_rates",
                training_days=["2026-12-01"],
            )


if __name__ == "__main__":
    unittest.main()
