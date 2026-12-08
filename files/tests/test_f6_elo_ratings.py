"""Tests for elo_ratings.py (F6 — Elo as the second ensemble member).

Elo ratings, Hvattum & Arntzen 2010 form: K=20, home advantage 100,
initial rating 1500. Every expectation is computed independently in
this file (the logistic expected score, the K-weighted update) — never
by calling the function under test for the reference value.

Run:  python3 -m unittest test_f6_elo_ratings -v   (from files/tests/)
"""
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import elo_ratings as elo  # noqa: E402


def _expected_score(rating_a, rating_b, hfa=100.0):
    """Independent reference: logistic expected score for the home side."""
    return 1.0 / (1.0 + 10.0 ** (-(rating_a + hfa - rating_b) / 400.0))


class TestExpectedScore(unittest.TestCase):
    def test_equal_ratings(self):
        # With no home advantage, equal ratings are a coin flip.
        self.assertAlmostEqual(
            elo.expected_score(1500, 1500, home_advantage=0.0),
            0.5, places=9)

    def test_100_point_gap_matches_logistic(self):
        # 100 Elo points (before HFA) -> 0.6401 at HFA=0.
        self.assertAlmostEqual(
            elo.expected_score(1600, 1500, home_advantage=0.0),
            1.0 / (1.0 + 10.0 ** (-100.0 / 400.0)), places=9)

    def test_home_advantage_lifts_home(self):
        # Default HFA is 100: equal ratings at home -> 0.6401.
        self.assertGreater(
            elo.expected_score(1500, 1500, home_advantage=100.0), 0.5)
        self.assertAlmostEqual(
            elo.expected_score(1500, 1500, home_advantage=100.0),
            _expected_score(1500, 1500, hfa=100.0), places=9)


class TestUpdateRatings(unittest.TestCase):
    def test_winner_gains_loser_loses_symmetrically(self):
        # Equal ratings at home, K=20, home win: home gains
        # K * (1 - E) with E = 0.6401 (default HFA 100); away loses
        # the same amount (zero-sum).
        e = _expected_score(1500.0, 1500.0)
        nh, na = elo.update_ratings(1500.0, 1500.0, 2, 0)
        self.assertAlmostEqual(nh, 1500.0 + 20.0 * (1.0 - e), places=9)
        self.assertAlmostEqual(na, 1500.0 - 20.0 * (1.0 - e), places=9)

    def test_draw_equal_ratings(self):
        # Draw at equal ratings: S=0.5 < E=0.6401, so the home side
        # loses K * (E - 0.5) and the away side gains it.
        e = _expected_score(1500.0, 1500.0)
        nh, na = elo.update_ratings(1500.0, 1500.0, 1, 1)
        self.assertAlmostEqual(nh, 1500.0 + 20.0 * (0.5 - e), places=9)
        self.assertAlmostEqual(na, 1500.0 - 20.0 * (0.5 - e), places=9)

    def test_underdog_win_gains_more(self):
        # Away side 200 points stronger at home loses: home gains a lot.
        nh, na = elo.update_ratings(1500.0, 1700.0, 1, 0)
        exp_h = _expected_score(1500.0, 1700.0)
        self.assertAlmostEqual(nh, 1500.0 + 20.0 * (1.0 - exp_h), places=9)
        self.assertGreater(nh - 1500.0, 10.0)

    def test_update_matches_reference(self):
        nh, na = elo.update_ratings(1620.0, 1480.0, 0, 2, k=20.0)
        exp_h = _expected_score(1620.0, 1480.0)
        self.assertAlmostEqual(nh, 1620.0 + 20.0 * (0.0 - exp_h), places=9)
        self.assertAlmostEqual(na, 1480.0 + 20.0 * (1.0 - (1.0 - exp_h)),
                               places=9)


class TestEloTable(unittest.TestCase):
    def test_rating_before_update_is_pre_match(self):
        table = elo.EloTable()
        self.assertEqual(table.rating("E1", "Chelsea"), 1500.0)
        table.update("E1", "Chelsea", "Arsenal", 2, 1)
        # After the win the rating moved; rating() now returns post-match.
        self.assertGreater(table.rating("E1", "Chelsea"), 1500.0)
        self.assertLess(table.rating("E1", "Arsenal"), 1500.0)

    def test_divisions_are_isolated(self):
        table = elo.EloTable()
        table.update("E1", "Chelsea", "Arsenal", 3, 0)
        # Same team name in another division is a different rating.
        self.assertEqual(table.rating("E2", "Chelsea"), 1500.0)

    def test_chronological_order_matters(self):
        # A win then a loss does not equal a loss then a win (the
        # second match's expected score depends on the first result).
        t1, t2 = elo.EloTable(), elo.EloTable()
        t1.update("E1", "A", "B", 1, 0)
        t1.update("E1", "A", "B", 0, 1)
        t2.update("E1", "A", "B", 0, 1)
        t2.update("E1", "A", "B", 1, 0)
        self.assertNotEqual(t1.rating("E1", "A"), t2.rating("E1", "A"))


class TestGoalDiffMap(unittest.TestCase):
    def test_fit_recovers_known_map(self):
        # Synthetic pairs: GD = 0.30 + 0.005 * elo_diff (no noise).
        pairs = [(d, 0.30 + 0.005 * d) for d in range(-200, 201, 5)]
        m = elo.fit_goal_diff_map(pairs)
        self.assertAlmostEqual(m["a"], 0.30, places=9)
        self.assertAlmostEqual(m["b"], 0.005, places=9)
        self.assertEqual(m["n"], len(pairs))
        self.assertIsNone(m["note"])

    def test_fit_small_n_returns_zero_map(self):
        pairs = [(d, 0.30 + 0.005 * d) for d in range(-50, 51, 10)]
        m = elo.fit_goal_diff_map(pairs)
        self.assertEqual(m["a"], 0.0)
        self.assertEqual(m["b"], 0.0)
        self.assertIsNotNone(m["note"])

    def test_expected_goal_diff_uses_map(self):
        m = {"a": 0.30, "b": 0.005, "n": 100}
        self.assertAlmostEqual(elo.expected_goal_diff(100, m), 0.80, places=9)
        self.assertAlmostEqual(elo.expected_goal_diff(-100, m), -0.20, places=9)


if __name__ == "__main__":
    unittest.main()
