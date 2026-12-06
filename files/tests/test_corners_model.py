"""Focused tests for D4 / P6: game-state-adjusted count model.

Covers corners_model.py: state factors, per-match standardisation,
rate-level adjustment, graceful degradation with no state data, and the
30-day-gate estimator. Run from the staging dir:
    python3 -m unittest test_corners_model
"""

import unittest

from corners_model import (
    adjust_count_rate_for_game_state,
    fit_state_factors,
    standardise_match_count,
    standardise_rate,
    state_factor,
    state_factor_for_mix,
)


class TestStateFactor(unittest.TestCase):
    def test_baseline_is_exactly_one(self):
        self.assertEqual(state_factor(0, 0), 1.00)

    def test_trailing_produces_more(self):
        # Skripnikov's direction: the trailing team accumulates counts.
        self.assertGreater(state_factor(-1, 0), 1.0)
        self.assertGreater(state_factor(-2, 0), state_factor(-1, 0))

    def test_leading_produces_less(self):
        self.assertLess(state_factor(1, 0), 1.0)
        self.assertLess(state_factor(2, 0), state_factor(1, 0))

    def test_man_down_suppresses(self):
        self.assertLess(state_factor(0, -1), 1.0)
        self.assertGreater(state_factor(0, 1), 1.0)

    def test_deep_deficits_bucket(self):
        self.assertEqual(state_factor(-3, 0), state_factor(-2, 0))
        self.assertEqual(state_factor(5, 0), state_factor(2, 0))

    def test_combined_effects_multiply_and_clip(self):
        # Trailing by 2 AND a man down: 1.12 * 0.88 = 0.9856.
        self.assertAlmostEqual(state_factor(-2, -1), 1.12 * 0.88, places=4)
        self.assertGreaterEqual(state_factor(-5, 2), 0.75)
        self.assertLessEqual(state_factor(-5, 2), 1.25)


class TestStateFactorForMix(unittest.TestCase):
    def test_all_tied_is_one(self):
        self.assertEqual(state_factor_for_mix({"tied": 1.0}), 1.00)
        self.assertEqual(state_factor_for_mix({}), 1.00)
        self.assertEqual(state_factor_for_mix(None), 1.00)

    def test_trailing_heavy_mix_above_one(self):
        mix = {"trailing_1": 0.5, "trailing_2plus": 0.3, "tied": 0.2}
        self.assertGreater(state_factor_for_mix(mix), 1.0)

    def test_leading_heavy_mix_below_one(self):
        mix = {"leading_1": 0.5, "leading_2plus": 0.3, "tied": 0.2}
        self.assertLess(state_factor_for_mix(mix), 1.0)

    def test_unaccounted_share_is_tied(self):
        # Only half the minutes accounted for: the rest counts as tied.
        mix = {"trailing_1": 0.5}
        expected = 0.5 * 1.08 + 0.5 * 1.00
        self.assertAlmostEqual(state_factor_for_mix(mix), expected, places=6)


class TestStandardiseMatchCount(unittest.TestCase):
    def test_no_state_data_returns_count_unchanged(self):
        c, info = standardise_match_count(6, None)
        self.assertEqual(c, 6.0)
        self.assertFalse(info["adjusted"])
        c, info = standardise_match_count(6, [])
        self.assertEqual(c, 6.0)
        self.assertFalse(info["adjusted"])

    def test_trailing_match_standardises_down(self):
        # 6 corners earned in 90 min all trailing by 1: tied value 6/1.08.
        c, info = standardise_match_count(6, [(-1, 0, 90)])
        self.assertAlmostEqual(c, 6.0 / 1.08, places=6)
        self.assertTrue(info["adjusted"])
        self.assertAlmostEqual(info["state_factor"], 1.08, places=6)

    def test_leading_match_standardises_up(self):
        c, info = standardise_match_count(6, [(2, 0, 90)])
        self.assertAlmostEqual(c, 6.0 / 0.90, places=6)

    def test_mixed_minutes_weighted(self):
        # 45 min tied, 45 min trailing by 1: factor (1.00+1.08)/2.
        c, info = standardise_match_count(6, [(0, 0, 45), (-1, 0, 45)])
        self.assertAlmostEqual(c, 6.0 / 1.04, places=6)


class TestStandardiseRate(unittest.TestCase):
    def test_no_state_anywhere_returns_raw_mean(self):
        rate, info = standardise_rate([4, 6, 5, 7, 3], None)
        self.assertEqual(rate, 5.0)
        self.assertFalse(info["game_state_adjusted"])
        self.assertEqual(info["n_adjusted"], 0)

    def test_partial_coverage_adjusts_only_covered_matches(self):
        counts = [6, 6]
        states = [[(-1, 0, 90)], None]
        rate, info = standardise_rate(counts, states)
        self.assertTrue(info["game_state_adjusted"])
        self.assertEqual(info["n_adjusted"], 1)
        self.assertAlmostEqual(rate, (6 / 1.08 + 6) / 2, places=6)

    def test_empty_counts(self):
        rate, info = standardise_rate([], None)
        self.assertIsNone(rate)
        self.assertFalse(info["game_state_adjusted"])


class TestAdjustCountRate(unittest.TestCase):
    def test_p2_regression_trailing_vs_tied(self):
        # THE P2/P6 regression test: the same raw corner rate, earned in
        # different states, must NOT get the same lambda. Trailing-heavy
        # is pulled down; leading-heavy is pulled up; tied stands.
        raw = 6.0
        trailing, it = adjust_count_rate_for_game_state(
            raw, {"trailing_1": 0.6, "trailing_2plus": 0.2, "tied": 0.2})
        tied, itied = adjust_count_rate_for_game_state(raw, {"tied": 1.0})
        leading, il = adjust_count_rate_for_game_state(
            raw, {"leading_1": 0.6, "leading_2plus": 0.2, "tied": 0.2})
        self.assertLess(trailing, tied)
        self.assertGreater(leading, tied)
        self.assertEqual(tied, raw)
        self.assertTrue(it["game_state_adjusted"])
        self.assertTrue(itied["game_state_adjusted"])
        self.assertEqual(it["family"], "corners")

    def test_no_mix_returns_rate_unchanged(self):
        rate, info = adjust_count_rate_for_game_state(6.0, None)
        self.assertEqual(rate, 6.0)
        self.assertFalse(info["game_state_adjusted"])
        self.assertEqual(info["reason"], "no minute-level state data")

    def test_none_rate(self):
        rate, info = adjust_count_rate_for_game_state(None, {"tied": 1.0})
        self.assertIsNone(rate)


class TestFitStateFactors(unittest.TestCase):
    def _rows(self, trailing_rate, tied_rate, leading_rate, n_each=40):
        # Synthetic scored matches: 90 min in one state each, counts
        # drawn at the state's rate (deterministic: exact rate values).
        rows = []
        for _ in range(n_each):
            rows.append({"count": trailing_rate,
                         "minutes_by_state": [(-1, 0, 90)]})
            rows.append({"count": tied_rate,
                         "minutes_by_state": [(0, 0, 90)]})
            rows.append({"count": leading_rate,
                         "minutes_by_state": [(1, 0, 90)]})
        return rows

    def test_recovers_known_factors(self):
        rows = self._rows(6.48, 6.0, 5.64)  # ratios 1.08 / 1.00 / 0.94
        factors, report = fit_state_factors(rows)
        self.assertAlmostEqual(factors["goal_diff"][-1], 1.08, places=2)
        self.assertAlmostEqual(factors["goal_diff"][1], 0.94, places=2)
        self.assertIn((-1, 0), report["fitted_buckets"])
        self.assertIn((1, 0), report["fitted_buckets"])

    def test_thin_buckets_keep_prior(self):
        rows = [{"count": 9.0, "minutes_by_state": [(-2, 0, 10)]}]
        factors, report = fit_state_factors(rows)
        # < 30 minutes in the bucket AND no tied base: prior kept.
        self.assertEqual(factors["goal_diff"][-2], 1.12)
        self.assertIsNone(report["base_rate"])

    def test_no_data_keeps_all_priors(self):
        factors, report = fit_state_factors([])
        self.assertEqual(factors["goal_diff"][-1], 1.08)
        self.assertEqual(report["fitted_buckets"], [])


if __name__ == "__main__":
    unittest.main()
