"""Tests for the substitutions census guard (lane 4444).

Lane 4436 proved substitution offered on 0 of 82 fixtures, so this guard
censuses every row and keeps selectable false by construction. No test
here expects a probability, a selection, or a booking.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from substitutions_census_guard import census_substitution_rows, summarise


def row(name="Total Substitutions", specifier="total=4.5",
        outcome="Over 4.5", odds=1.85):
    return {"market_name": name, "specifier": specifier,
            "outcome": outcome, "odds": odds}


class CensusGuardTests(unittest.TestCase):
    def test_well_formed_over_still_not_selectable(self):
        [rec] = census_substitution_rows([row()], cap=5)
        self.assertFalse(rec["selectable"])
        self.assertFalse(rec["selected"])
        self.assertFalse(rec["booked"])
        self.assertIsNone(rec["probability"])
        self.assertEqual(rec["reason"], "offered_presence_unproven")

    def test_offered_equals_considered_and_triple_preserved(self):
        rows = [row(), row(outcome="Under 4.5"), row(name="Corners")]
        recs = census_substitution_rows(rows, cap=5)
        self.assertEqual(len(recs), 3)
        self.assertEqual(
            (recs[0]["market_name"], recs[0]["specifier"],
             recs[0]["outcome"]),
            ("Total Substitutions", "total=4.5", "Over 4.5"))
        summary = summarise(recs)
        self.assertEqual(summary["offered"], summary["considered"])
        self.assertEqual(summary["selectable"], 0)

    def test_under_and_no_never_selectable_named_banned(self):
        recs = census_substitution_rows(
            [row(outcome="Under 4.5"),
             row(name="Substitution Made", outcome="No")], cap=5)
        self.assertEqual([r["reason"] for r in recs],
                         ["banned_direction_under", "banned_direction_no"])
        self.assertTrue(all(not r["selectable"] for r in recs))

    def test_missing_and_invalid_cap_named(self):
        [missing] = census_substitution_rows([row()])
        self.assertEqual(missing["reason"], "missing_cap_provenance")
        for bad in (0, -1, 2.5, True, "5"):
            [rec] = census_substitution_rows([row()], cap=bad)
            self.assertEqual(rec["reason"], "invalid_cap_provenance")

    def test_incomplete_identity_kept_not_dropped(self):
        recs = census_substitution_rows(
            [{"market_name": "Total Substitutions"}, {}], cap=5)
        self.assertEqual(len(recs), 2)
        self.assertTrue(all(r["reason"] == "incomplete_identity"
                            for r in recs))

    def test_not_substitution_family_named(self):
        [rec] = census_substitution_rows([row(name="Total Corners")], cap=5)
        self.assertEqual(rec["reason"], "not_substitution_family")
        self.assertFalse(rec["selectable"])

    def test_unknown_outcome_spelling_named(self):
        [rec] = census_substitution_rows(
            [row(outcome="Maybe later")], cap=5)
        self.assertEqual(rec["reason"], "unknown_outcome_spelling")

    def test_invalid_odds_named_no_odds_gate(self):
        for bad in (None, 1.0, 0.5, float("nan"), "1.85"):
            [rec] = census_substitution_rows([row(odds=bad)], cap=5)
            self.assertEqual(rec["reason"], "invalid_odds")
            self.assertFalse(rec["selectable"])

    def test_empty_input_summary_zero(self):
        self.assertEqual(census_substitution_rows([], cap=5), [])
        summary = summarise([])
        self.assertEqual(summary["offered"], 0)
        self.assertEqual(summary["considered"], 0)
        self.assertEqual(summary["selectable"], 0)

    def test_non_dict_row_kept_as_incomplete(self):
        [rec] = census_substitution_rows(["junk"], cap=5)
        self.assertEqual(rec["reason"], "incomplete_identity")
        self.assertFalse(rec["selectable"])


if __name__ == "__main__":
    unittest.main()
