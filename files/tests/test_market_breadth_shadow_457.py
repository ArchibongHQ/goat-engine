#!/usr/bin/env python3
"""Issue 457: market breadth shadow pricing and pool parity.

Engine explored about 9 percent of offered outcomes on 16 Dec.
Shadow stage: report offered vs explored per fixture, name the
unindexed offered markets, and shadow-price grid-derived markets
(Odd/Even, exact total goals, GG 2+) from the scoreline grid.
Nothing here is selectable until grading keys and booking binds
are proven per market. GG-No stays banned; GG-Yes competes.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_breadth_shadow as mb


GRID = [[0.10, 0.10, 0.05],
        [0.10, 0.20, 0.10],
        [0.05, 0.10, 0.20]]  # sums to 1.0


class TestBreadthShadow457(unittest.TestCase):
    def test_pool_parity_report(self):
        offered = [{"name": "1X2", "specifier": "",
                    "outcomes": {"Home": 2.0, "Draw": 3.0, "Away": 4.0}},
                   {"name": "Odd/Even", "specifier": "",
                    "outcomes": {"Odd": 1.9, "Even": 1.9}},
                   {"name": "GG/NG", "specifier": "",
                    "outcomes": {"Yes": 1.8, "No": 2.0}}]
        explored = [{"market": "1X2", "outcome": "Home"},
                    {"market": "GG/NG", "outcome": "Yes"}]
        row = mb.pool_parity(offered, explored)
        self.assertEqual(row["offered_outcomes"], 7)
        self.assertEqual(row["explored_outcomes"], 2)
        self.assertIn("Odd/Even", row["unindexed_markets"])
        self.assertNotIn("GG/NG", row["unindexed_markets"])

    def test_odd_even_shadow_price(self):
        out = mb.shadow_price_grid(GRID)
        # Odd totals: (0,1)(1,0)(1,2)(2,1) = .10+.10+.10+.10 = .40
        self.assertAlmostEqual(out["odd_even"]["Odd"], 0.40, places=6)
        self.assertAlmostEqual(out["odd_even"]["Even"], 0.60, places=6)
        self.assertEqual(out["stage"], "shadow")
        self.assertFalse(out["selectable"])

    def test_exact_goals_and_gg2plus(self):
        out = mb.shadow_price_grid(GRID)
        self.assertAlmostEqual(out["exact_total_goals"][0], 0.10)
        self.assertAlmostEqual(out["exact_total_goals"][2],
                               0.05 + 0.20 + 0.05)
        # Both score at least... GG 2+ here: both teams score and
        # total >= 3 is not assumed; key names the exact event.
        self.assertIn("gg_yes", out)
        self.assertAlmostEqual(out["gg_yes"], 0.20 + 0.10 + 0.10 + 0.20)
        self.assertNotIn("gg_no", out)

    def test_grid_must_sum_to_one(self):
        with self.assertRaises(ValueError):
            mb.shadow_price_grid([[0.5, 0.5], [0.5, 0.5]])


class TestReviewerBreadth457(unittest.TestCase):
    """Separate reviewer checks from the issue acceptance text."""

    def test_shadow_never_selectable(self):
        out = mb.shadow_price_grid(GRID)
        self.assertFalse(out["selectable"])
        self.assertIn("grading", out["promotion_gate"].lower())


if __name__ == "__main__":
    unittest.main()
