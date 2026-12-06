#!/usr/bin/env python3
"""Tests for lineup_shrinkage.py (D20) and home_advantage.py (D24).
Unittest, stdlib only."""
import unittest

from lineup_shrinkage import (LINEUP_KEEP_FRACTION, apply_lineup_news,
                              keeper_lambda_shift,
                              shrink_lineup_adjustment,
                              shrink_lineup_adjustments)
from home_advantage import (crowd_regime_for_date, home_advantage_goals,
                            home_advantage_for_fixture, referee_bias_flag)


class TestLineupShrinkage(unittest.TestCase):
    def test_nominal_adjustment_kept_at_ten_percent(self):
        self.assertAlmostEqual(shrink_lineup_adjustment(0.30), 0.03)
        self.assertAlmostEqual(shrink_lineup_adjustment(-0.50), -0.05)
        self.assertEqual(shrink_lineup_adjustment(0.0), 0.0)

    def test_keep_fraction_is_the_documented_prior(self):
        self.assertEqual(LINEUP_KEEP_FRACTION, 0.10)

    def test_dict_shrinkage_carries_the_rule(self):
        out = shrink_lineup_adjustments({"new striker": 0.4, "suspension": -0.2})
        self.assertAlmostEqual(out["new striker"], 0.04)
        self.assertAlmostEqual(out["suspension"], -0.02)
        self.assertAlmostEqual(out["_lineup_shrinkage"]["keep_fraction"], 0.10)
        self.assertIn("D20", out["_lineup_shrinkage"]["rule"])

    def test_empty_adjustments_invent_nothing(self):
        out = shrink_lineup_adjustments({})
        self.assertEqual(set(out), {"_lineup_shrinkage"})
        self.assertIn("D20", out["_lineup_shrinkage"]["rule"])

    def test_rejects_non_numeric(self):
        with self.assertRaises(ValueError):
            shrink_lineup_adjustment("big")


class TestKeeperQuality(unittest.TestCase):
    def test_good_keeper_cuts_opponent_lambda(self):
        # Conceded 10 vs 15 xG faced over 10 matches: prevented 0.5/match,
        # shrunk 10/(10+10) = 0.5 -> 0.25, scale 0.5 -> -0.125.
        self.assertAlmostEqual(
            keeper_lambda_shift(10, 15, 10), -0.125)

    def test_bad_keeper_raises_opponent_lambda(self):
        self.assertAlmostEqual(
            keeper_lambda_shift(15, 10, 10), 0.125)

    def test_capped(self):
        self.assertEqual(keeper_lambda_shift(0, 30, 10), -0.15)

    def test_missing_data_is_none_never_invented(self):
        self.assertIsNone(keeper_lambda_shift(None, 15, 10))
        self.assertIsNone(keeper_lambda_shift(10, None, 10))
        self.assertIsNone(keeper_lambda_shift(10, 15, None))

    def test_small_sample_is_none(self):
        self.assertIsNone(keeper_lambda_shift(4, 6, 4))

    def test_rejects_negative_inputs(self):
        with self.assertRaises(ValueError):
            keeper_lambda_shift(-1, 15, 10)


class TestApplyLineupNews(unittest.TestCase):
    def test_lineup_shrunk_keeper_not(self):
        lh, la, report = apply_lineup_news(
            1.50, 1.20, lineup_shift_home=0.30, lineup_shift_away=-0.20,
            keeper_shift_home=-0.10, keeper_shift_away=0.05)
        # Home: 1.50 + 0.03 (shrunk lineup) + 0.05 (away keeper) = 1.58
        # Away: 1.20 - 0.02 (shrunk lineup) - 0.10 (home keeper) = 1.08
        self.assertAlmostEqual(lh, 1.58)
        self.assertAlmostEqual(la, 1.08)
        self.assertEqual(report["rule"], "D20/Q11")

    def test_lambdas_floored(self):
        lh, la, _ = apply_lineup_news(0.06, 0.06, lineup_shift_home=-1.0)
        self.assertEqual(lh, 0.05)


class TestCrowdRegime(unittest.TestCase):
    def test_normal_dates_are_crowd(self):
        self.assertEqual(crowd_regime_for_date("2019-09-01"), "crowd")
        self.assertEqual(crowd_regime_for_date("2026-12-03"), "crowd")

    def test_behind_closed_doors_window(self):
        self.assertEqual(crowd_regime_for_date("2020-06-17"), "no_crowd")
        self.assertEqual(crowd_regime_for_date("2021-01-01"), "no_crowd")

    def test_league_specific_override(self):
        from datetime import date
        periods = [(date(2020, 3, 1), date(2020, 6, 30))]
        self.assertEqual(crowd_regime_for_date("2020-09-01", periods), "crowd")
        self.assertEqual(crowd_regime_for_date("2020-05-01", periods), "no_crowd")

    def test_rejects_bad_date(self):
        with self.assertRaises(ValueError):
            crowd_regime_for_date(20200617)


class TestHomeAdvantageGoals(unittest.TestCase):
    def test_no_crowd_is_about_half_of_crowd(self):
        crowd = home_advantage_goals("crowd")
        no_crowd = home_advantage_goals("no_crowd")
        self.assertAlmostEqual(crowd, 0.25)
        self.assertAlmostEqual(no_crowd, 0.12)
        self.assertLess(no_crowd, crowd * 0.55)

    def test_partial_between(self):
        self.assertGreater(home_advantage_goals("partial"),
                           home_advantage_goals("no_crowd"))
        self.assertLess(home_advantage_goals("partial"),
                        home_advantage_goals("crowd"))

    def test_league_override_scales_ratios(self):
        self.assertAlmostEqual(home_advantage_goals("no_crowd", 0.50), 0.24)

    def test_rejects_unknown_regime(self):
        with self.assertRaises(ValueError):
            home_advantage_goals("empty")


class TestNoTeamSpecificHFA(unittest.TestCase):
    def test_team_arguments_refused(self):
        for kwargs in ({"home_team": "Arsenal"},
                       {"away_team": "Chelsea"},
                       {"team_hfa": 0.5},
                       {"home_hfa": 0.5},
                       {"team": "Arsenal"}):
            with self.assertRaises(ValueError, msg=str(kwargs)):
                home_advantage_for_fixture("crowd", **kwargs)

    def test_fixture_record_shape(self):
        rec = home_advantage_for_fixture("no_crowd", league="EPL")
        self.assertEqual(rec["regime"], "no_crowd")
        self.assertEqual(rec["league"], "EPL")
        self.assertAlmostEqual(rec["hfa_goals"], 0.12)
        # Differential vs crowd baseline: the amount a pooled-history
        # lambda would be corrected by.
        self.assertAlmostEqual(rec["lambda_adjustment_goals"], -0.13)
        rec2 = home_advantage_for_fixture("crowd", league="EPL")
        self.assertEqual(rec2["lambda_adjustment_goals"], 0.0)


class TestRefereeBiasFlag(unittest.TestCase):
    def test_no_history_is_no_flag(self):
        out = referee_bias_flag(None)
        self.assertFalse(out["flag"])
        self.assertEqual(out["lambda_adjustment_goals"], 0.0)

    def test_small_sample_is_no_flag(self):
        hist = {"matches": 10, "home_penalty_rate": 0.5,
                "away_penalty_rate": 0.0, "home_yellow_rate": 3.0,
                "away_yellow_rate": 1.0}
        self.assertFalse(referee_bias_flag(hist)["flag"])

    def test_flagged_on_penalty_tilt(self):
        hist = {"matches": 40, "home_penalty_rate": 0.20,
                "away_penalty_rate": 0.10, "home_yellow_rate": 2.0,
                "away_yellow_rate": 2.0}
        out = referee_bias_flag(hist)
        self.assertTrue(out["flag"])
        self.assertAlmostEqual(out["tilt"]["penalties"], 0.10)
        # Flag only: the 1X2 lambda adjustment stays 0.0 by design.
        self.assertEqual(out["lambda_adjustment_goals"], 0.0)

    def test_unflagged_referee(self):
        hist = {"matches": 50, "home_penalty_rate": 0.12,
                "away_penalty_rate": 0.11, "home_yellow_rate": 2.1,
                "away_yellow_rate": 2.0}
        self.assertFalse(referee_bias_flag(hist)["flag"])

    def test_baseline_relative_tilt(self):
        hist = {"matches": 40, "home_penalty_rate": 0.20,
                "away_penalty_rate": 0.10}
        base = {"home_penalty_rate": 0.15, "away_penalty_rate": 0.10}
        # Raw tilt 0.10, baseline tilt 0.05 -> relative tilt 0.05: flagged.
        self.assertTrue(referee_bias_flag(hist, base)["flag"])
        base2 = {"home_penalty_rate": 0.20, "away_penalty_rate": 0.10}
        # Relative tilt 0.0: not flagged.
        self.assertFalse(referee_bias_flag(hist, base2)["flag"])


if __name__ == "__main__":
    unittest.main()
