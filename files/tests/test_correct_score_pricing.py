"""Failing-first tests for correct score pricing, lane 4398.

The grid is a small hand-built distribution so every expected
probability is arithmetic a reader can check, never a number
copied out of the code under test.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from correct_score_pricing import (  # noqa: E402
    parse_correct_score_outcome, price_correct_score,
    price_offered_correct_scores)

# Mass sums to exactly 1.0 across the nine cells.
FT = {(0, 0): 0.10, (1, 0): 0.15, (2, 0): 0.08,
      (0, 1): 0.12, (1, 1): 0.14, (2, 1): 0.10,
      (0, 2): 0.06, (1, 2): 0.09, (2, 2): 0.16}
H1 = {(0, 0): 0.40, (1, 0): 0.25, (0, 1): 0.20, (1, 1): 0.15}
MARKET = "Correct Score"


class ParseTest(unittest.TestCase):
    def test_exact_and_combo_spellings(self):
        self.assertEqual(parse_correct_score_outcome("2:1"),
                         frozenset({(2, 1)}))
        self.assertEqual(parse_correct_score_outcome("2-1"),
                         frozenset({(2, 1)}))
        self.assertEqual(
            parse_correct_score_outcome("1:0, 2:0 or 3:0"),
            frozenset({(1, 0), (2, 0), (3, 0)}))
        self.assertEqual(parse_correct_score_outcome("Any Other "
                                                     "Score"),
                         "any_other")
        self.assertIsNone(parse_correct_score_outcome("Home win"))
        self.assertIsNone(parse_correct_score_outcome("1:0 or "
                                                      "banana"))


class PriceTest(unittest.TestCase):
    def test_exact_cell(self):
        row = price_correct_score(MARKET, "2:1", FT)
        self.assertTrue(row["priced"])
        self.assertAlmostEqual(row["probability"], 0.10)

    def test_multiscore_combo_sums_cells(self):
        row = price_correct_score("Multiscores", "1:0, 2:0", FT)
        self.assertTrue(row["priced"])
        self.assertAlmostEqual(row["probability"], 0.23)

    def test_any_other_is_the_complement(self):
        row = price_correct_score(
            MARKET, "Any Other Score", FT,
            offered_scores={(1, 0), (2, 1)})
        self.assertTrue(row["priced"])
        self.assertAlmostEqual(row["probability"], 0.75)

    def test_any_other_refuses_truncated_grid(self):
        cut = {score: prob * 0.9 for score, prob in FT.items()}
        row = price_correct_score(
            MARKET, "Any Other Score", cut,
            offered_scores={(1, 0)})
        self.assertFalse(row["priced"])
        self.assertEqual(row["reason"], "truncated_grid")

    def test_any_other_needs_named_scores(self):
        row = price_correct_score(MARKET, "Any Other Score", FT)
        self.assertEqual(row["reason"], "offered_scores_missing")

    def test_exact_zero_is_banned_but_combo_is_lawful(self):
        row = price_correct_score(MARKET, "0:0", FT)
        self.assertFalse(row["priced"])
        self.assertEqual(row["reason"], "banned_direction")
        combo = price_correct_score(MARKET, "0:0 or 1:1", FT)
        self.assertTrue(combo["priced"])
        self.assertAlmostEqual(combo["probability"], 0.24)

    def test_score_outside_grid_refuses_not_zero(self):
        row = price_correct_score(MARKET, "5:4", FT)
        self.assertFalse(row["priced"])
        self.assertEqual(row["reason"], "outside_grid")

    def test_half_markets_need_their_own_basis(self):
        row = price_correct_score("1st Half Correct Score",
                                  "1:0", FT, h1_grid=H1)
        self.assertTrue(row["priced"])
        self.assertAlmostEqual(row["probability"], 0.25)
        missing = price_correct_score("1st Half Correct Score",
                                      "1:0", FT)
        self.assertEqual(missing["reason"], "no_basis")
        second = price_correct_score("2nd Half Correct Score",
                                     "1:0", FT, h1_grid=H1)
        self.assertEqual(second["reason"], "no_basis")

    def test_corrupt_grid_refuses(self):
        row = price_correct_score(MARKET, "1:0",
                                  {(1, 0): float("nan")})
        self.assertEqual(row["reason"], "no_basis")

    def test_census_offered_equals_priced_plus_refused(self):
        result = price_offered_correct_scores(
            MARKET, ["1:0", "0:0", "Any Other Score", "9:9"], FT)
        self.assertEqual(result["offered"], 4)
        self.assertEqual(result["offered"],
                         result["priced"] + result["refused"])
        # Any Other Score also refuses here: the book names 9:9,
        # which the grid cannot cover, so the complement would
        # quietly absorb that unknown mass.
        self.assertEqual(result["priced"], 1)
        reasons = [row["reason"] for row in result["rows"]
                   if not row["priced"]]
        self.assertEqual(reasons, ["banned_direction",
                                   "outside_grid",
                                   "outside_grid"])


if __name__ == "__main__":
    unittest.main()
