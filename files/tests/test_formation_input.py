"""Focused tests for D17 / Q4: formation as a quantified lambda input.

Covers formation_input.py: parsing, classification, the priors (corners
term real, goals term shrunk hard, parking-the-bus prior enforced in
code), the missing-formation fallback, and the predicted-XI half weight.
Run from the staging dir:
    python3 -m unittest test_formation_input
"""

import unittest

from formation_input import (
    FORMATION_CORNERS_PRIOR,
    FORMATION_GOALS_PRIOR,
    classify_formation,
    formation_adjustments,
    formation_from_lineups,
    parse_formation,
)


class TestParseFormation(unittest.TestCase):
    def test_three_part(self):
        self.assertEqual(parse_formation("4-3-3"), (4, 3, 3))
        self.assertEqual(parse_formation("3-5-2"), (3, 5, 2))
        self.assertEqual(parse_formation("5-3-2"), (5, 3, 2))

    def test_four_part_splits_midfield(self):
        self.assertEqual(parse_formation("4-2-3-1"), (4, 5, 1))
        self.assertEqual(parse_formation("4-1-4-1"), (4, 5, 1))
        self.assertEqual(parse_formation("3-4-1-2"), (3, 5, 2))

    def test_rejects_garbage(self):
        for bad in (None, "", "unknown", "4-4-2-1-1", "4-3",
                    "11-0-0", "4-3-3-3", "four-three-three", 433):
            self.assertIsNone(parse_formation(bad), bad)

    def test_rejects_wrong_outfield_total(self):
        self.assertIsNone(parse_formation("4-4-3"))  # sums to 11
        self.assertIsNone(parse_formation("3-3-3"))  # sums to 9


class TestClassifyFormation(unittest.TestCase):
    def test_offensive(self):
        for f in ("4-3-3", "4-2-3-1", "3-4-3", "4-2-4", "3-4-1-2",
                  "4-3-1-2", "4-1-4-1"):
            self.assertEqual(classify_formation(f), "offensive", f)

    def test_defensive(self):
        for f in ("5-3-2", "5-4-1", "4-5-1"):
            self.assertEqual(classify_formation(f), "defensive", f)

    def test_balanced(self):
        for f in ("4-4-2", "3-5-2", "4-4-1-1"):
            self.assertEqual(classify_formation(f), "balanced", f)

    def test_unknown(self):
        self.assertEqual(classify_formation(None), "unknown")
        self.assertEqual(classify_formation("n/a"), "unknown")


class TestPriors(unittest.TestCase):
    def test_corners_term_is_real_and_larger_than_goals(self):
        # The corners term is the directly usable Q4 finding; the goals
        # term is shrunk hard toward zero.
        off_c = abs(FORMATION_CORNERS_PRIOR["offensive"] - 1.0)
        off_g = abs(FORMATION_GOALS_PRIOR["offensive"] - 1.0)
        self.assertGreater(off_c, off_g)
        self.assertEqual(FORMATION_CORNERS_PRIOR["offensive"], 1.04)
        self.assertEqual(FORMATION_GOALS_PRIOR["offensive"], 1.01)
        self.assertEqual(FORMATION_GOALS_PRIOR["defensive"], 0.99)

    def test_balanced_and_unknown_are_neutral(self):
        self.assertEqual(FORMATION_CORNERS_PRIOR["balanced"], 1.00)
        self.assertEqual(FORMATION_GOALS_PRIOR["balanced"], 1.00)
        self.assertEqual(FORMATION_CORNERS_PRIOR["unknown"], 1.00)
        self.assertEqual(FORMATION_GOALS_PRIOR["unknown"], 1.00)


class TestFormationAdjustments(unittest.TestCase):
    def test_offensive_home_gets_corners_term(self):
        out = formation_adjustments("4-3-3", "4-4-2")
        self.assertEqual(out["home"]["category"], "offensive")
        self.assertEqual(out["home"]["corners_mult"], 1.04)
        self.assertEqual(out["home"]["goals_mult"], 1.01)
        self.assertEqual(out["away"]["category"], "balanced")
        self.assertEqual(out["away"]["corners_mult"], 1.00)
        self.assertFalse(out["fitted"])  # priors, not fitted values
        self.assertIn("2602.16830", out["provenance"])

    def test_parking_the_bus_never_raises_own_goals(self):
        # The Q4 null as a prior enforced in code: a defensive side's
        # goals multiplier is capped at <= 1.00 -- formation alone can
        # never make a defensive side MORE likely to score/win.
        for f in ("5-3-2", "5-4-1", "4-5-1"):
            out = formation_adjustments(f, "4-4-2")
            self.assertLessEqual(out["home"]["goals_mult"], 1.00, f)
            self.assertEqual(out["home"]["corners_mult"], 0.97, f)

    def test_missing_formation_falls_back_to_league_mean(self):
        out = formation_adjustments(None, "4-3-3")
        self.assertTrue(out["home"]["missing"])
        self.assertEqual(out["home"]["corners_mult"], 1.00)
        self.assertEqual(out["home"]["goals_mult"], 1.00)
        self.assertEqual(out["home"]["category"], "unknown")
        self.assertFalse(out["away"]["missing"])

    def test_predicted_xi_gets_half_the_prior(self):
        out = formation_adjustments("4-3-3", "4-4-2",
                                    home_confirmed=False)
        # Half of +4% corners, half of +1% goals.
        self.assertEqual(out["home"]["corners_mult"], 1.02)
        self.assertAlmostEqual(out["home"]["goals_mult"], 1.005, places=4)
        self.assertFalse(out["home"]["confirmed"])


class TestFormationFromLineups(unittest.TestCase):
    def test_extracts_both_sides(self):
        out = formation_from_lineups({
            "home": {"formation": "4-2-3-1", "confirmed": True,
                     "source": "fotmob"},
            "away": {"formation": "5-4-1", "confirmed": True,
                     "source": "fotmob"},
        })
        self.assertEqual(out["home"]["category"], "offensive")
        self.assertEqual(out["away"]["category"], "defensive")

    def test_partial_coverage_home_only(self):
        out = formation_from_lineups({
            "home": {"formation": "4-3-3", "confirmed": True},
        })
        self.assertFalse(out["home"]["missing"])
        self.assertTrue(out["away"]["missing"])
        self.assertEqual(out["away"]["corners_mult"], 1.00)

    def test_no_block_is_all_missing(self):
        for blk in (None, {}, {"home": {}}, {"home": {"formation": None}}):
            out = formation_from_lineups(blk)
            self.assertTrue(out["home"]["missing"], blk)
            self.assertTrue(out["away"]["missing"], blk)

    def test_status_string_counts_as_confirmed(self):
        out = formation_from_lineups({
            "home": {"formation": "4-3-3", "status": "confirmed"},
            "away": {"formation": "4-4-2", "status": "predicted"},
        })
        self.assertTrue(out["home"]["confirmed"])
        self.assertFalse(out["away"]["confirmed"])


if __name__ == "__main__":
    unittest.main()
