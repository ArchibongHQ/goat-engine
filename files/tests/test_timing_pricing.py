"""Timing pricing candidate tests (lane 4400).

Half lambdas are the only basis. Minute shapes refuse by name.
No goal prices for census and is never selected.
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from timing_pricing import census, price_timing  # noqa: E402

LAM = {"home_first": 0.7, "away_first": 0.5,
       "home_second": 0.9, "away_second": 0.6}


def outcomes(result):
    return {row["outcome"]: row for row in result["outcomes"]}


class TimingPricingTests(unittest.TestCase):
    def test_next_goal_team_sums_to_one_and_matches_integral(self):
        result = price_timing("Next Goal", "", LAM)
        rows = outcomes(result)
        self.assertAlmostEqual(
            sum(r["probability"] for r in rows.values()), 1.0, places=12)
        l1, l2 = 1.2, 1.5
        home = (0.7 / l1) * (1 - math.exp(-l1)) + math.exp(-l1) * (
            0.9 / l2) * (1 - math.exp(-l2))
        self.assertAlmostEqual(rows["Home"]["probability"], home, places=12)
        self.assertAlmostEqual(rows["No Goal"]["probability"],
                               math.exp(-2.7), places=12)
        self.assertTrue(rows["No Goal"]["never_selected"])
        self.assertFalse(rows["Home"]["never_selected"])

    def test_first_goal_half(self):
        rows = outcomes(price_timing("First Goal Half", "", LAM))
        self.assertAlmostEqual(rows["1st Half"]["probability"],
                               1 - math.exp(-1.2), places=12)
        self.assertAlmostEqual(rows["2nd Half"]["probability"],
                               math.exp(-1.2) * (1 - math.exp(-1.5)),
                               places=12)
        self.assertTrue(rows["No Goal"]["never_selected"])

    def test_goal_in_both_halves_yes_and_no_census(self):
        rows = outcomes(price_timing("Goal in Both Halves", "", LAM))
        yes = (1 - math.exp(-1.2)) * (1 - math.exp(-1.5))
        self.assertAlmostEqual(rows["Yes"]["probability"], yes, places=12)
        self.assertAlmostEqual(rows["No"]["probability"], 1 - yes, places=12)
        self.assertTrue(rows["No"]["never_selected"])

    def test_goal_in_first_and_second_half(self):
        first = outcomes(price_timing("Goal in 1st Half", "", LAM))
        second = outcomes(price_timing("Goal in 2nd Half", "", LAM))
        self.assertAlmostEqual(first["Yes"]["probability"],
                               1 - math.exp(-1.2), places=12)
        self.assertAlmostEqual(second["Yes"]["probability"],
                               1 - math.exp(-1.5), places=12)

    def test_minute_band_refuses_by_name_no_guess(self):
        for name in ("Goal in First 15 Minutes", "Early Goals",
                     "Goal Scored 1-15", "Last Goal", "2nd Goal"):
            result = price_timing(name, "", LAM)
            self.assertEqual(result["status"], "refused", name)
            self.assertIn("no timing model", result["reason"], name)
            self.assertEqual(result["outcomes"], [], name)

    def test_unknown_and_blank_refuse(self):
        self.assertEqual(price_timing("Banana Timing", "", LAM)["status"],
                         "refused")
        self.assertEqual(price_timing("", "", LAM)["status"], "refused")
        self.assertEqual(price_timing("Next Goal", "", {})["status"],
                         "refused")

    def test_exact_identity_carried(self):
        result = price_timing("Next Goal", "spec-1", LAM)
        self.assertEqual(result["market"], "Next Goal")
        self.assertEqual(result["specifier"], "spec-1")

    def test_census_offered_equals_priced_plus_refused(self):
        offered = [("Next Goal", ""), ("Goal in First 15 Minutes", ""),
                   ("Goal in Both Halves", "")]
        result = census(offered, LAM)
        self.assertEqual(result["offered"], 3)
        self.assertEqual(result["priced"] + result["refused"], 3)
        self.assertEqual(result["refused"], 1)


if __name__ == "__main__":
    unittest.main()
