"""Lane 4377 candidate tests: exact goals, odd or even and
winning margin shadow rows become competition rows only when
priced, lawful direction and exact identity complete. Every
input row stays in the census with a named refusal reason."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import exact_odd_margin_candidates as cand

GRID = [[0.10, 0.20, 0.05],
        [0.15, 0.20, 0.05],
        [0.05, 0.10, 0.10]]


def event():
    return {"eventId": "fx1", "odds": {"markets": [
        {"name": "Exact Goals", "specifier": "",
         "outcomes": {"0": 9.0, "1": 3.0, "2": 3.2, "3+": 4.0}},
        {"name": "Total Odd/Even", "specifier": "",
         "outcomes": {"Odd": 1.9, "Even": 1.9}},
        {"name": "Winning Margin", "specifier": "",
         "outcomes": {"Home by 1": 3.5, "Home by 2+": 5.0,
                      "Draw": 3.4, "Away by 1": 4.0}},
        {"name": "Which Team To Score", "specifier": "",
         "outcomes": {"Only Home": 4.0, "None": 9.0}},
    ]}}


def find(rows, market, outcome):
    return next(r for r in rows if r["market"] == market
                and r["outcome"] == outcome)


class CompetitionRowsTest(unittest.TestCase):
    def rows(self):
        return cand.build_competition_rows(event(), ft_grid=GRID)

    def test_offered_equals_considered_no_silent_drop(self):
        rows = self.rows()
        self.assertEqual(len(rows), 12)
        for row in rows:
            self.assertTrue(row["competition_selectable"]
                            or row["refusal_reason"])

    def test_exact_goals_zero_banned_two_selectable(self):
        rows = self.rows()
        zero = find(rows, "Exact Goals", "0")
        self.assertFalse(zero["competition_selectable"])
        self.assertIn("banned", zero["refusal_reason"])
        two = find(rows, "Exact Goals", "2")
        self.assertTrue(two["competition_selectable"])
        self.assertAlmostEqual(two["p"], 0.30)
        self.assertEqual(two["promotion_bar"], "exact-goals")

    def test_odd_even_partition_and_zero_inside_even(self):
        rows = self.rows()
        odd = find(rows, "Total Odd/Even", "Odd")
        even = find(rows, "Total Odd/Even", "Even")
        self.assertTrue(odd["competition_selectable"])
        self.assertTrue(even["competition_selectable"])
        self.assertAlmostEqual(odd["p"] + even["p"], 1.0)
        # Even includes the 0-0 cell, priced honestly.
        self.assertGreaterEqual(even["p"], GRID[0][0])

    def test_winning_margin_exact_at_least_and_draw(self):
        rows = self.rows()
        for outcome in ("Home by 1", "Home by 2+", "Draw",
                        "Away by 1"):
            row = find(rows, "Winning Margin", outcome)
            self.assertTrue(row["competition_selectable"], outcome)
            self.assertEqual(row["promotion_bar"],
                             "winning-margin")

    def test_other_shadow_family_refused_by_name(self):
        rows = self.rows()
        row = find(rows, "Which Team To Score", "Only Home")
        self.assertFalse(row["competition_selectable"])
        self.assertIn("which_team_to_score",
                      row["refusal_reason"])

    def test_unpriced_and_bad_identity_refused_not_invented(self):
        rows = cand.competition_rows([
            {"market": "Exact Goals", "specifier": "",
             "outcome": "2", "family": "exact_goals", "odds": 3.0,
             "p": None, "unpriced_reason": "grid not supplied",
             "banned_direction": False},
            {"market": "Exact Goals", "outcome": "2",
             "family": "exact_goals", "odds": 3.0, "p": 0.3,
             "banned_direction": False},
            {"market": "Winning Margin", "specifier": "",
             "outcome": "Draw", "family": "winning_margin",
             "odds": 1.0, "p": 0.3, "banned_direction": False},
        ])
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(not r["competition_selectable"]
                            for r in rows))
        self.assertIn("grid not supplied",
                      rows[0]["refusal_reason"])
        self.assertIn("identity", rows[1]["refusal_reason"])
        self.assertIn("odds", rows[2]["refusal_reason"])

    def test_selectable_rows_helper_filters_only(self):
        rows = self.rows()
        picked = cand.selectable_rows(rows)
        self.assertTrue(picked)
        self.assertTrue(all(r["competition_selectable"]
                            for r in picked))
        self.assertLess(len(picked), len(rows))


if __name__ == "__main__":
    unittest.main()
