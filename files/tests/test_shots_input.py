"""Focused tests for D18 / Q7: off-target shots carry skill signal.

Covers shots_input.py: the split (never silently collapsed), the
combined attack rate (off-target included, shrunk), the bounded lambda
nudge, and the separately-recorded story signals.
Run from the staging dir:
    python3 -m unittest test_shots_input
"""

import unittest

from shots_input import (
    SHOTS_ATTACK_WEIGHT,
    SHOTS_ATTACK_WEIGHT_WITH_XG,
    attack_shots_rate,
    shots_attack_adjustment,
    shots_story_signals,
    split_shots,
)


class TestSplitShots(unittest.TestCase):
    def test_total_is_the_sum_of_components(self):
        s = split_shots(4.3, 6.2, 2.0)
        self.assertAlmostEqual(s["total"], 12.5)
        self.assertTrue(s["split_known"])
        self.assertEqual(s["components_present"],
                         ["on_target", "off_target", "blocked"])

    def test_missing_is_none_not_zero(self):
        # A missing off-target count is NOT zero shots off target.
        s = split_shots(4.3, None, None)
        self.assertIsNone(s["off_target"])
        self.assertIsNone(s["blocked"])
        self.assertEqual(s["total"], 4.3)
        self.assertFalse(s["split_known"])

    def test_all_missing(self):
        s = split_shots()
        self.assertIsNone(s["total"])
        self.assertEqual(s["components_present"], [])

    def test_negative_rejected(self):
        with self.assertRaises(ValueError):
            split_shots(-1, 2, 0)


class TestAttackShotsRate(unittest.TestCase):
    def test_includes_off_target(self):
        # Two-thirds of shots are off target (Baron et al.): a rate
        # built from on-target alone understates attacking volume.
        on_only, _ = attack_shots_rate(split_shots(4.3, None, None),
                                       5, 12.5)
        full, info = attack_shots_rate(split_shots(4.3, 6.2, 2.0),
                                       5, 12.5)
        self.assertGreater(full, on_only)
        self.assertTrue(info["off_target_included"])
        self.assertTrue(info["split_known"])

    def test_shrinks_toward_league_mean(self):
        high, _ = attack_shots_rate(split_shots(8.0, 12.0, 4.0), 5, 12.5)
        low_n, _ = attack_shots_rate(split_shots(8.0, 12.0, 4.0), 1, 12.5)
        # n=1 stays closer to the league mean than n=5.
        self.assertLess(abs(low_n - 12.5), abs(high - 12.5))
        self.assertGreater(high, 12.5)

    def test_no_data_returns_none(self):
        rate, info = attack_shots_rate(split_shots(), 5, 12.5)
        self.assertIsNone(rate)
        self.assertFalse(info["off_target_included"])

    def test_bare_total_accepted(self):
        rate, info = attack_shots_rate(15.0, 5, 12.5)
        self.assertIsNotNone(rate)
        self.assertGreater(rate, 12.5)


class TestShotsAttackAdjustment(unittest.TestCase):
    def test_high_shooting_team_gets_small_lift(self):
        adj, info = shots_attack_adjustment(1.40, 15.0, 12.5)
        self.assertGreater(adj, 1.40)
        self.assertTrue(info["applied"])
        self.assertEqual(info["weight"], SHOTS_ATTACK_WEIGHT)
        # Bounded: at most w * 0.40 = 4%.
        self.assertLessEqual(adj / 1.40, 1.04 + 1e-9)

    def test_low_shooting_team_gets_small_cut(self):
        adj, info = shots_attack_adjustment(1.40, 9.0, 12.5)
        self.assertLess(adj, 1.40)
        self.assertGreaterEqual(adj / 1.40, 1.0 - 0.10 * 0.30 - 1e-9)

    def test_league_average_shots_no_change(self):
        adj, info = shots_attack_adjustment(1.40, 12.5, 12.5)
        self.assertEqual(adj, 1.40)

    def test_xg_present_halves_the_weight(self):
        adj_no_xg, _ = shots_attack_adjustment(1.40, 15.0, 12.5,
                                               xg_present=False)
        adj_xg, info = shots_attack_adjustment(1.40, 15.0, 12.5,
                                               xg_present=True)
        self.assertEqual(info["weight"], SHOTS_ATTACK_WEIGHT_WITH_XG)
        self.assertLess(adj_xg - 1.40, adj_no_xg - 1.40)
        self.assertAlmostEqual(adj_xg - 1.40, (adj_no_xg - 1.40) / 2,
                               places=6)

    def test_extreme_ratio_is_clipped(self):
        # 30 shots vs a 12.5 mean: the deviation clips at +0.40.
        adj, info = shots_attack_adjustment(1.40, 30.0, 12.5)
        self.assertAlmostEqual(adj, 1.40 * 1.04, places=6)
        adj_low, _ = shots_attack_adjustment(1.40, 1.0, 12.5)
        self.assertAlmostEqual(adj_low, 1.40 * (1 - 0.10 * 0.30), places=6)

    def test_no_shot_data_leaves_lambda(self):
        adj, info = shots_attack_adjustment(1.40, None, 12.5)
        self.assertEqual(adj, 1.40)
        self.assertFalse(info["applied"])


class TestShotsStorySignals(unittest.TestCase):
    def test_records_on_and_off_target_separately(self):
        sig = shots_story_signals(split_shots(4.3, 6.2, 2.0),
                                  split_shots(4.0, 5.0, 1.5), 25.0)
        # Totals: 12.5 + 10.5 = 23.0 vs a 25.0 typical total.
        self.assertAlmostEqual(sig["shot_volume"], 23.0 / 25.0)
        self.assertIn("on_target_volume", sig)
        self.assertIn("off_target_volume", sig)
        # Off-target volume is the Q7 addition: it must be present and
        # positive when the split is known.
        self.assertGreater(sig["off_target_volume"], 0)

    def test_total_only_falls_back_to_volume(self):
        sig = shots_story_signals({"total": 12.0}, {"total": 13.0}, 25.0)
        self.assertEqual(sig, {"shot_volume": 1.0})

    def test_no_data_is_empty(self):
        self.assertEqual(shots_story_signals(split_shots(), split_shots(),
                                             25.0), {})


if __name__ == "__main__":
    unittest.main()
