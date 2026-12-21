"""Targeted tests for live Oracle methodology joining plumbing."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from oracle_methodology_joining import (  # noqa: E402
    apply_methodology_vote, corners_line_clears, corners_required_margin,
    daily_scoring_splits, discounted_confidence, market_ladder,
    ranking_orders, shrunk_corner_average)


def leg(market, outcome, odds, p_stats, p_fair, story, percentile):
    return {"market": market, "outcome": outcome, "odds": odds,
            "p_stats": p_stats, "p_fair": p_fair,
            "delta_p": p_stats - p_fair,
            "ev": odds * p_stats - 1.0, "story": story,
            "story_percentile": percentile, "direction": "over"}


class MethodologyJoiningTest(unittest.TestCase):
    def test_poor_price_moves_to_another_market_not_discard(self):
        strongest_poor = leg("Over/Under", "Over 2.5", 1.20, 0.55,
                             0.80, "HIGH_GOALS", 0.95)
        next_fair = leg("Win Either Half", "Home", 1.60, 0.68,
                        0.60, "WIN_EITHER_HALF", 0.80)
        result = market_ladder([strongest_poor, next_fair])
        self.assertFalse(result["no_bet"])
        self.assertEqual(result["chosen"]["market"], "Win Either Half")
        self.assertEqual(len(result["swaps"]), 1)
        self.assertEqual(result["swaps"][0]["passed_market"], "Over/Under")
        self.assertTrue(result["live"])
        self.assertFalse(result["shadow"])

    def test_no_bet_only_when_no_market_clears(self):
        poor = leg("Over/Under", "Over 2.5", 1.20, 0.55, 0.80,
                   "HIGH_GOALS", 0.95)
        result = market_ladder([poor])
        self.assertTrue(result["no_bet"])
        self.assertIn("value floor", result["no_bet_reason"])

    def test_banned_direction_never_chosen(self):
        banned = leg("Over/Under", "Under 2.5", 1.90, 0.70, 0.50,
                     "LOW_GOALS", 0.99)
        banned["direction"] = "under"
        fair = leg("AH", "Home +0.5", 1.70, 0.64, 0.56,
                   "PIVOT", 0.70)
        result = market_ladder([banned, fair])
        self.assertEqual(result["chosen"]["market"], "AH")

    def test_copied_story_changes_goat_decision(self):
        story_leg = leg("Over/Under", "Over 1.5", 1.50, 0.80, 0.64,
                        "HIGH_GOALS", 0.90)
        moved = apply_methodology_vote(0.60, story_leg)
        self.assertGreater(moved, 0.60)
        self.assertLess(moved, 0.80)

    def test_tier_discount_and_both_rankings_live(self):
        self.assertLess(discounted_confidence(0.80, 20),
                        discounted_confidence(0.80, 100))
        thin_strong = leg("A", "Home", 1.60, 0.68, 0.60, "S1", 0.95)
        thin_strong["data_100"] = 20
        rich_weak = leg("B", "Home", 1.60, 0.62, 0.60, "S2", 0.60)
        rich_weak["data_100"] = 100
        orders = ranking_orders([rich_weak, thin_strong])
        self.assertEqual(orders["tier_first"][0]["market"], "B")
        self.assertEqual(orders["strength_first"][0]["market"], "A")
        self.assertTrue(orders["live"])
        self.assertFalse(orders["shadow"])

    def test_corners_margin_widens_and_shrinks(self):
        self.assertGreater(corners_required_margin(10.5),
                           corners_required_margin(8.5))
        self.assertLess(shrunk_corner_average(13.0, 5), 13.0)
        high_line = {"market": "Total Corners", "story": "CORNERS",
                     "line": 10.5, "weaker_side_corner_average": 11.6,
                     "corner_sample_size": 5}
        self.assertFalse(corners_line_clears(high_line))
        low_line = {"market": "Total Corners", "story": "CORNERS",
                    "line": 8.5, "weaker_side_corner_average": 11.6,
                    "corner_sample_size": 20}
        self.assertTrue(corners_line_clears(low_line))

    def test_daily_scoring_splits_by_line_and_family(self):
        rows = [
            {"result": "win", "odds": 1.60, "confidence": 0.65,
             "family": "corners", "side": "home", "data_tier": "A",
             "pivot_origin": "none", "corners_line": 8.5,
             "ranking_order": "strength_first"},
            {"result": "loss", "odds": 1.80, "confidence": 0.60,
             "family": "corners", "side": "away", "data_tier": "B",
             "pivot_origin": "under", "corners_line": 10.5,
             "ranking_order": "tier_first"},
        ]
        splits = daily_scoring_splits(rows)
        self.assertIn("corners_line:8.5", splits)
        self.assertIn("family:corners", splits)
        self.assertEqual(splits["family:corners"]["legs"], 2)


if __name__ == "__main__":
    unittest.main()
