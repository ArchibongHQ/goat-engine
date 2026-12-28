"""Failing-first tests for the which team to score candidate.

Slice 7d of the all-markets family order (lane 4374). The four
outcomes partition the full-time score grid. None is priced for
census and never selected, because it is the Under direction in
exact clothing. Offered equals considered by construction: one
row per offered outcome, priced or named unpriced.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from which_team_to_score_pricing import (
    candidate_rows, price_grid, settle)

# Rows are home goals, columns are away goals. Mass sums to one.
GRID = [[0.10, 0.10, 0.05],
        [0.10, 0.20, 0.10],
        [0.05, 0.10, 0.20]]
OFFERED = {"None": 9.0, "Only Home": 3.5,
           "Only Away": 4.0, "Both teams": 1.8}
MARKET = "Which Team To Score"


class WhichTeamToScorePricingTest(unittest.TestCase):
    def test_which_team_cells_partition_grid(self):
        priced = price_grid(GRID)
        self.assertAlmostEqual(priced["None"], 0.10)
        self.assertAlmostEqual(priced["Only Home"], 0.15)
        self.assertAlmostEqual(priced["Only Away"], 0.15)
        self.assertAlmostEqual(priced["Both teams"], 0.60)
        total = sum(priced[name] for name in OFFERED)
        self.assertAlmostEqual(total, priced["grid_mass"])
        self.assertAlmostEqual(priced["grid_mass"], 1.0)
        self.assertAlmostEqual(priced["partition_residual"], 0.0)

    def test_which_team_no_goal_priced_never_selected(self):
        rows = candidate_rows(MARKET, "", OFFERED, GRID)
        by_outcome = {row["outcome"]: row for row in rows}
        none_row = by_outcome["None"]
        self.assertAlmostEqual(none_row["p"], 0.10)
        self.assertTrue(none_row["banned_direction"])
        self.assertFalse(none_row["selectable"])
        for name in ("Only Home", "Only Away", "Both teams"):
            self.assertFalse(by_outcome[name]["banned_direction"],
                             name)
            self.assertTrue(by_outcome[name]["selectable"], name)

    def test_which_team_offered_equals_considered(self):
        offered = dict(OFFERED)
        offered["Home scores first"] = 2.0
        rows = candidate_rows(MARKET, "", offered, GRID)
        self.assertEqual(len(rows), len(offered))
        self.assertEqual({row["outcome"] for row in rows},
                         set(offered))

    def test_which_team_exact_triple_carried(self):
        rows = candidate_rows(MARKET, "variant=sr:which:1",
                              OFFERED, GRID)
        for row in rows:
            self.assertEqual(row["market"], MARKET)
            self.assertEqual(row["specifier"], "variant=sr:which:1")
            self.assertIn(row["outcome"], OFFERED)
            self.assertEqual(row["family"], "which_team_to_score")

    def test_which_team_missing_grid_named_not_invented(self):
        rows = candidate_rows(MARKET, "", OFFERED, None)
        for row in rows:
            self.assertIsNone(row["p"], row)
            self.assertFalse(row["selectable"], row)
            self.assertIn("not supplied", row["unpriced_reason"])

    def test_which_team_unknown_spelling_named_unpriced(self):
        rows = candidate_rows(MARKET, "",
                              {"Home scores first": 2.0}, GRID)
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["p"])
        self.assertFalse(rows[0]["selectable"])
        self.assertIn("semantics not proven",
                      rows[0]["unpriced_reason"])

    def test_which_team_bad_odds_named_not_selectable(self):
        for bad in (1.0, 0.5, True, "short", None):
            rows = candidate_rows(MARKET, "",
                                  {"Both teams": bad}, GRID)
            self.assertFalse(rows[0]["selectable"], bad)
            self.assertIn("bad offered odds",
                          rows[0]["unpriced_reason"], bad)
            self.assertAlmostEqual(rows[0]["p"], 0.60)

    def test_which_team_truncated_grid_residual_named_not_renormalised(self):
        priced = price_grid([[0.10, 0.10], [0.10, 0.20]])
        self.assertAlmostEqual(priced["grid_mass"], 0.50)
        self.assertAlmostEqual(priced["partition_residual"], 0.50)
        # Cell sums stay as measured. Renormalising would double
        # every probability and invent the missing tail.
        self.assertAlmostEqual(priced["Both teams"], 0.20)

    def test_which_team_invalid_grid_refused_by_name(self):
        for bad in ([], [[-0.1]], [[True]], [[float("nan")]],
                    [["x"]], None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                price_grid(bad)

    def test_which_team_settle_four_spellings(self):
        self.assertTrue(settle("None", 0, 0))
        self.assertFalse(settle("None", 1, 0))
        self.assertTrue(settle("Only Home", 2, 0))
        self.assertTrue(settle("Only Away", 0, 1))
        self.assertTrue(settle("Both teams", 1, 1))
        self.assertFalse(settle("Both teams", 1, 0))
        self.assertIsNone(settle("Home scores first", 1, 0))
        self.assertIsNone(settle("None", None, 0))


if __name__ == "__main__":
    unittest.main()
