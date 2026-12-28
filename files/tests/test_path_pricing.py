"""Path pricing proof for consecutive goals markets, lane 4394.

Offered spellings and coverage come from the 28 December 2026 board
census in lane 4381: six spellings, each on 50 of 82 fixtures, blank
name with the exact market name in desc, empty specifier, outcomes
Yes and No. The maths is the exact goal-order dynamic program from
that design: independent Poisson goal processes, constant rates
named as the model limit, no simulation and no seed.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import path_pricing as pp  # noqa: E402


class TestPathProbabilities(unittest.TestCase):
    def test_consecutive_sequence_probabilities_sum_to_grid_mass(self):
        out = pp.path_probabilities(1.6, 1.1)
        self.assertAlmostEqual(
            out["home_win"] + out["draw"] + out["away_win"],
            out["grid_mass"], places=12)
        self.assertAlmostEqual(out["grid_mass"] + out["tail_mass"],
                               1.0, places=12)
        self.assertGreater(out["tail_mass"], 0.0)
        self.assertLess(out["tail_mass"], 0.001)

    def test_consecutive_run3_never_exceeds_run2(self):
        out = pp.path_probabilities(2.2, 0.7)
        self.assertLessEqual(out["home_run3"], out["home_run2"])
        self.assertLessEqual(out["away_run3"], out["away_run2"])
        self.assertLessEqual(out["any_run3"], out["any_run2"])
        self.assertGreater(out["home_run2"], out["away_run2"])

    def test_consecutive_any_team_union_no_double_count(self):
        out = pp.path_probabilities(1.4, 1.4)
        # Union sits between the larger team mass and the plain sum.
        self.assertGreaterEqual(out["any_run2"],
                                max(out["home_run2"], out["away_run2"]))
        self.assertLessEqual(out["any_run2"],
                             out["home_run2"] + out["away_run2"])
        # Both teams can run in one match, so the union is strictly
        # below the sum here. Equality would mean double counting
        # was hidden by an impossible overlap.
        self.assertLess(out["any_run2"],
                        out["home_run2"] + out["away_run2"])

    def test_early_up_lead1_bounds_final_win(self):
        out = pp.path_probabilities(1.6, 1.1)
        self.assertGreaterEqual(out["home_lead1"], out["home_win"])
        self.assertGreaterEqual(out["away_lead1"], out["away_win"])
        self.assertLessEqual(out["home_lead3"], out["home_lead2"])
        self.assertLessEqual(out["home_lead2"], out["home_lead1"])

    def test_zero_rates_price_zero_not_invented(self):
        out = pp.path_probabilities(0.0, 0.0)
        self.assertEqual(out["any_run2"], 0.0)
        self.assertAlmostEqual(out["draw"], 1.0, places=12)

    def test_bad_rates_refuse_by_name(self):
        for lh, la in ((-1.0, 1.0), (1.0, float("nan")), (True, 1.0)):
            with self.assertRaises(ValueError):
                pp.path_probabilities(lh, la)


class TestConsecutivePricing(unittest.TestCase):
    def test_consecutive_blank_name_identity_from_desc(self):
        rows = pp.price_consecutive_market(
            {"name": "", "desc": "Home Team To Score 2 or More "
             "Goals in a Row", "specifier": ""}, 1.6, 1.1)
        self.assertEqual([r["outcome"] for r in rows], ["Yes", "No"])
        for row in rows:
            self.assertEqual(
                row["market"],
                "Home Team To Score 2 or More Goals in a Row")
            self.assertEqual(row["specifier"], "")
            self.assertEqual(row["family"], "consecutive_goals")
        total = sum(r["probability"] for r in rows)
        self.assertAlmostEqual(total, rows[0]["grid_mass"], places=12)

    def test_consecutive_no_priced_never_selected(self):
        for spelling in pp.CONSECUTIVE_SPELLINGS:
            rows = pp.price_consecutive_market(spelling, 1.5, 1.2)
            yes, no = rows
            self.assertTrue(yes["selectable"], spelling)
            self.assertFalse(no["selectable"], spelling)
            self.assertIn("never selected", no["reason"])
            self.assertGreater(yes["probability"], 0.0, spelling)

    def test_unknown_spelling_refuses_by_name(self):
        with self.assertRaises(ValueError) as caught:
            pp.price_consecutive_market(
                "Home Team To Score 4 or More Goals in a Row",
                1.5, 1.2)
        self.assertIn("4 or More", str(caught.exception))

    def test_nonempty_specifier_refuses_not_guessed(self):
        with self.assertRaises(ValueError):
            pp.price_consecutive_market(
                {"name": "", "desc": "Any Team To Score 3 or More "
                 "Goals in a Row", "specifier": "total=3"}, 1.5, 1.2)


if __name__ == "__main__":
    unittest.main()
