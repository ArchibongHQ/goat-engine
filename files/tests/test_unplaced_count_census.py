"""Tests for the unplaced count spellings census, lane 4423.

Slot 13f: throw-in, goal kick, tackle, save, posts and
crossbars, and substitution spellings each get a named census
row with a missing basis, never the lumped family name.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from unplaced_count_census import census_unplaced_counts  # noqa: E402


def leg(market, outcome="Over 20.5", specifier="total=20.5", odds=1.9):
    return {"market": market, "specifier": specifier,
            "outcome": outcome, "odds": odds}


class UnplacedCountCensusTest(unittest.TestCase):
    def test_each_spelling_named_family_missing_basis(self):
        rows = census_unplaced_counts([
            leg("Total Throw-Ins"), leg("Goal Kicks Over/Under"),
            leg("Home Team Tackles"), leg("Goalkeeper Saves"),
            leg("Posts and Crossbars"), leg("Total Substitutions"),
        ])
        self.assertEqual([r["family"] for r in rows], [
            "throw_ins", "goal_kicks", "tackles", "saves",
            "posts_crossbars", "substitutions"])
        for row in rows:
            self.assertFalse(row["priced"])
            self.assertFalse(row["selectable"])
            self.assertTrue(row["missing_basis"])
            self.assertNotEqual(row["family"],
                                "cards_shots_fouls_offsides")

    def test_offered_equals_considered_exact_triple(self):
        rows = census_unplaced_counts([leg("Total Throw-Ins")])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["market"], "Total Throw-Ins")
        self.assertEqual(rows[0]["specifier"], "total=20.5")
        self.assertEqual(rows[0]["outcome"], "Over 20.5")

    def test_under_named_banned_never_selectable(self):
        rows = census_unplaced_counts([
            leg("Total Throw-Ins", outcome="Under 20.5")])
        self.assertEqual(rows[0]["reason"], "banned_direction")
        self.assertFalse(rows[0]["selectable"])

    def test_unmatched_spelling_refused_by_name(self):
        rows = census_unplaced_counts([leg("Total Corners")])
        self.assertEqual(rows[0]["family"], None)
        self.assertEqual(rows[0]["reason"],
                         "not_an_unplaced_count_spelling")
        self.assertFalse(rows[0]["selectable"])

    def test_incomplete_triple_refused_by_name(self):
        rows = census_unplaced_counts([
            {"market": "Total Tackles", "outcome": "Over 15.5"}])
        self.assertEqual(rows[0]["reason"], "incomplete_identity")
        self.assertFalse(rows[0]["selectable"])

    def test_no_invented_probability_or_price(self):
        rows = census_unplaced_counts([leg("Goalkeeper Saves")])
        self.assertIsNone(rows[0]["probability"])
        self.assertEqual(rows[0]["evidence"],
                         "not_publicly_available")


if __name__ == "__main__":
    unittest.main()
