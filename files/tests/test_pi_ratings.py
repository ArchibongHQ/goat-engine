#!/usr/bin/env python3
"""Tests for pi_ratings.py (D5). Unittest, stdlib only, standalone."""
import math
import unittest

from pi_ratings import (LAMBDA, GAMMA, PSI_C, attach_pi_ratings,
                        dampened_error, new_team_rating, pi_features_for_fixture,
                        ratings_from_results, shrink_rating, update_ratings)

RESULTS = [
    {"home": "Arsenal", "away": "Chelsea", "home_goals": 2, "away_goals": 0,
     "kickoff": "2026-08-15"},
    {"home": "Chelsea", "away": "Arsenal", "home_goals": 1, "away_goals": 1,
     "kickoff": "2026-09-20"},
    {"home": "Arsenal", "away": "Spurs", "home_goals": 3, "away_goals": 1,
     "kickoff": "2026-10-03"},
]


class TestDampenedError(unittest.TestCase):
    def test_zero_error_is_zero(self):
        self.assertEqual(dampened_error(2, 2), 0.0)

    def test_one_goal_surprise(self):
        self.assertAlmostEqual(dampened_error(1, 0), PSI_C * math.log10(2))

    def test_dampening_beats_linear(self):
        # A 5-goal surprise moves far less than 5x a 1-goal surprise.
        self.assertLess(dampened_error(5, 0), 5 * dampened_error(1, 0))
        self.assertAlmostEqual(dampened_error(5, 0), PSI_C * math.log10(6))

    def test_antisymmetric(self):
        self.assertAlmostEqual(dampened_error(0, 2), -dampened_error(2, 0))


class TestUpdate(unittest.TestCase):
    def test_first_match_moves_home_rating_up(self):
        ratings = {}
        out = update_ratings(ratings, "Arsenal", "Chelsea", 2, 0)
        self.assertAlmostEqual(out["expected_gd"], 0.0)
        self.assertAlmostEqual(out["psi"], PSI_C * math.log10(3))
        step = LAMBDA * PSI_C * math.log10(3)
        self.assertAlmostEqual(ratings["Arsenal"]["home"], step)
        self.assertAlmostEqual(ratings["Arsenal"]["away"], GAMMA * step)
        self.assertAlmostEqual(ratings["Chelsea"]["away"], -step)
        self.assertAlmostEqual(ratings["Chelsea"]["home"], -GAMMA * step)
        self.assertEqual(ratings["Arsenal"]["n_home"], 1)
        self.assertEqual(ratings["Chelsea"]["n_away"], 1)

    def test_draw_at_expected_gd_is_no_move(self):
        ratings = {}
        update_ratings(ratings, "A", "B", 1, 1)
        self.assertEqual(ratings["A"]["home"], 0.0)

    def test_rejects_negative_goals_and_self_match(self):
        with self.assertRaises(ValueError):
            update_ratings({}, "A", "B", -1, 0)
        with self.assertRaises(ValueError):
            update_ratings({}, "A", "A", 1, 0)
        with self.assertRaises(ValueError):
            update_ratings({}, "A", "B", 1.5, 0)


class TestRatingsFromResults(unittest.TestCase):
    def test_chronological_order_applied(self):
        shuffled = [RESULTS[2], RESULTS[0], RESULTS[1]]
        self.assertEqual(ratings_from_results(shuffled),
                         ratings_from_results(RESULTS))

    def test_sort_false_trusts_caller_order(self):
        self.assertEqual(ratings_from_results(RESULTS, sort=False),
                         ratings_from_results(RESULTS))

    def test_points_and_position_never_read(self):
        # D25: changing points/position on a result record cannot
        # change any rating.
        doctored = [dict(r, points=99, league_position=1, ppg=3.0)
                    for r in RESULTS]
        self.assertEqual(ratings_from_results(doctored),
                         ratings_from_results(RESULTS))

    def test_away_only_team_present_with_zero_home_matches(self):
        ratings = ratings_from_results(RESULTS)
        self.assertIn("Spurs", ratings)  # played once, away
        self.assertEqual(ratings["Spurs"]["n_home"], 0)
        self.assertEqual(ratings["Spurs"]["n_away"], 1)


class TestShrinkageAndFeatures(unittest.TestCase):
    def test_zero_matches_is_league_mean_exactly(self):
        self.assertEqual(shrink_rating(1.5, 0), 0.0)

    def test_large_n_returns_raw(self):
        # (1000*1.5 + 10*0) / 1010 — the prior still carries ~1%.
        self.assertAlmostEqual(shrink_rating(1.5, 1000), 1.4851, places=4)
        self.assertAlmostEqual(shrink_rating(1.5, 100000), 1.5, places=3)

    def test_fresh_team_block(self):
        block = pi_features_for_fixture({}, "Newly Promoted", "Arsenal",
                                        as_of="2026-12-03T00:00:00+00:00")
        self.assertEqual(block["pi_home"], 0.0)
        self.assertEqual(block["pi_away"], 0.0)  # Arsenal away rating? no:
        self.assertTrue(block["thin_data"])
        self.assertEqual(block["as_of"], "2026-12-03T00:00:00+00:00")
        self.assertEqual(block["params"]["lambda"], LAMBDA)
        self.assertEqual(block["params"]["gamma"], GAMMA)

    def test_feature_block_contract(self):
        ratings = ratings_from_results(RESULTS)
        block = pi_features_for_fixture(ratings, "Arsenal", "Chelsea",
                                        as_of="2026-12-03T00:00:00+00:00")
        for key in ("pi_home", "pi_away", "pi_diff", "pi_expected_gd",
                    "pi_home_raw", "pi_away_raw", "pi_n_home", "pi_n_away",
                    "thin_data", "as_of", "source", "params"):
            self.assertIn(key, block, key)
        self.assertAlmostEqual(block["pi_diff"],
                               block["pi_home"] - block["pi_away"])
        self.assertEqual(block["pi_n_home"], 2)  # Arsenal 2 home games
        self.assertEqual(block["pi_n_away"], 1)  # Chelsea 1 away game
        self.assertTrue(block["thin_data"])  # n < 10 on both sides

    def test_attach_pi_ratings(self):
        ratings = ratings_from_results(RESULTS)
        packet = {"eventId": "sr:match:1"}
        block = attach_pi_ratings(packet, ratings, "Arsenal", "Chelsea",
                                  as_of="2026-12-03T00:00:00+00:00")
        self.assertIs(packet["pi_ratings"], block)
        self.assertEqual(packet["eventId"], "sr:match:1")
        with self.assertRaises(ValueError):
            attach_pi_ratings([], ratings, "Arsenal", "Chelsea")


if __name__ == "__main__":
    unittest.main()
