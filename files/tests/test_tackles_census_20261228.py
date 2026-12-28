"""Tests for the tackles census guard.

Purpose: prove every offered tackles row is considered with its exact
identity triple, stays unselectable with no probability, and names the
missing basis instead of inventing a rate. Lane 4443 found no Tackles
name in 4,780 cached gismo match_statistics files, so tackles are named
unpriced until a lawful source exists.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tackles_census import census_tackles_rows, guard_tackles_rows


def offered():
    """Three offered tackles rows in offered shape."""
    return [
        {"market": "Total Tackles", "specifier": "total=18.5",
         "outcome": "Over", "odds": 1.85},
        {"market": "Total Tackles", "specifier": "total=18.5",
         "outcome": "Under", "odds": 1.95},
        {"market": "Home Team Tackles", "specifier": "total=9.5",
         "outcome": "Over", "odds": 1.90},
    ]


class TacklesCensusTest(unittest.TestCase):
    """Census guard behaviour, one rule per test."""

    def test_offered_equals_considered_exact_triple(self):
        rows = census_tackles_rows(offered())
        self.assertEqual(len(rows), 3)
        triples = [(r["market"], r["specifier"], r["outcome"]) for r in rows]
        self.assertEqual(triples[0], ("Total Tackles", "total=18.5", "Over"))
        self.assertEqual(triples[2], ("Home Team Tackles", "total=9.5", "Over"))

    def test_selectable_false_probability_absent_every_row(self):
        for row in census_tackles_rows(offered()):
            self.assertIs(row["selectable"], False)
            self.assertIsNone(row["probability"])

    def test_missing_basis_named_no_proxy(self):
        for row in census_tackles_rows(offered()):
            self.assertIn("Not publicly available", row["reason"])
            self.assertIn("no tackles rate", row["reason"])
            self.assertNotIn("fouls rate", row["reason"].lower().replace(
                "never a proxy from fouls", ""))

    def test_unknown_spelling_refused_by_name(self):
        with self.assertRaises(ValueError) as ctx:
            census_tackles_rows([{"market": "Total Throw-ins",
                                  "specifier": "total=30.5",
                                  "outcome": "Over"}])
        self.assertIn("Total Throw-ins", str(ctx.exception))

    def test_incomplete_identity_kept_as_refusal(self):
        rows = census_tackles_rows([{"market": "Total Tackles",
                                     "specifier": "",
                                     "outcome": "Over"}])
        self.assertEqual(len(rows), 1)
        self.assertIs(rows[0]["selectable"], False)
        self.assertIn("incomplete identity", rows[0]["reason"])

    def test_under_and_no_named_banned_unselectable(self):
        rows = census_tackles_rows([
            {"market": "Total Tackles", "specifier": "total=18.5",
             "outcome": "Under"},
            {"market": "Player Tackles", "specifier": "total=2.5",
             "outcome": "No"},
        ])
        for row in rows:
            self.assertIs(row["selectable"], False)
            self.assertIn("banned direction", row["reason"])

    def test_guard_rejects_selectable_or_probability_claim(self):
        rows = census_tackles_rows(offered())
        guard_tackles_rows(rows)
        bad = [dict(rows[0], selectable=True)]
        with self.assertRaises(ValueError):
            guard_tackles_rows(bad)
        bad = [dict(rows[0], probability=0.55)]
        with self.assertRaises(ValueError):
            guard_tackles_rows(bad)


if __name__ == "__main__":
    unittest.main()
