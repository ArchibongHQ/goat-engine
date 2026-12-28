"""Tests for the specials remainder census candidate, lane 4409.

Every offered specials name must end modelled by a named owner
slice, named unpriced with the specific missing basis, or put to
Peter. The bare register reason must never appear.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from specials_remainder_census import specials_remainder_census


def row(name, outcome="Yes", specifier="", **extra):
    base = {"name": name, "desc": "", "specifier": specifier,
            "outcome": outcome, "odds": 2.5, "fixture_id": "fx1"}
    base.update(extra)
    return base


class SpecialsRemainderCensusTest(unittest.TestCase):
    def test_offered_equals_considered_no_silent_drop(self):
        rows = [row("Penalty Awarded"), row("Match Penalty Scored"),
                row("Winning Method", "Home in overtime"),
                row("Mystery Special", "Yes")]
        result = specials_remainder_census(rows)
        self.assertEqual(result["offered"], 4)
        self.assertEqual(result["considered"], 4)
        self.assertTrue(result["complete"])

    def test_no_bare_no_data_basis_reason_anywhere(self):
        rows = [row("Penalty Awarded"), row("Penalty missed"),
                row("Own Goal"), row("Woodwork Hit"),
                row("Mystery Special")]
        result = specials_remainder_census(rows)
        for entry in result["rows"]:
            self.assertNotEqual(entry["reason"], "no data basis")
            self.assertGreater(len(entry["reason"]), 30)
            self.assertFalse(entry["selectable"])

    def test_penalty_awarded_named_unpriced_specific_basis(self):
        result = specials_remainder_census([row("Penalty Awarded")])
        entry = result["rows"][0]
        self.assertEqual(entry["state"], "named_unpriced")
        self.assertIn("penalty award", entry["reason"])
        self.assertIn("settlement", entry["reason"])

    def test_penalty_goals_route_to_timing_slice(self):
        result = specials_remainder_census(
            [row("Penalty Goals", "Over", "total=0.5")])
        entry = result["rows"][0]
        self.assertEqual(entry["state"], "owned_elsewhere")
        self.assertEqual(entry["owner_slice"], "timing_9")

    def test_winning_method_and_shootout_route_to_11a(self):
        rows = [row("Winning Method", "Away on penalties"),
                row("Penalty Shootout", "Home")]
        result = specials_remainder_census(rows)
        for entry in result["rows"]:
            self.assertEqual(entry["owner_slice"], "winning_method_11a")

    def test_precanned_without_player_routes_smart_combo(self):
        result = specials_remainder_census(
            [row("Pre-canned", "Home / Over 2.5 / GG")])
        entry = result["rows"][0]
        self.assertEqual(entry["owner_slice"], "smart_combo_13b")

    def test_precanned_with_player_routes_player_props(self):
        result = specials_remainder_census(
            [row("Pre-canned", "A. Striker to score / Home",
                 player_name="A. Striker")])
        entry = result["rows"][0]
        self.assertEqual(entry["owner_slice"], "player_props_12")

    def test_banned_direction_never_selectable(self):
        rows = [row("Penalty Goals", "Under", "total=0.5"),
                row("Both Halves Under 1.5", "Yes")]
        result = specials_remainder_census(rows)
        for entry in result["rows"]:
            self.assertEqual(entry["state"], "banned_direction")
            self.assertFalse(entry["selectable"])

    def test_both_halves_under_no_label_prints_line(self):
        result = specials_remainder_census(
            [row("Both Halves Under 1.5", "No")])
        entry = result["rows"][0]
        self.assertNotEqual(entry["state"], "banned_direction")
        self.assertIn("1.5", entry["label"])

    def test_exact_triple_and_incomplete_identity_named(self):
        rows = [row("Penalty Awarded", "Yes", "scope=match"),
                {"name": "", "desc": "", "specifier": "",
                 "outcome": "", "fixture_id": "fx2"}]
        result = specials_remainder_census(rows)
        first = result["rows"][0]
        self.assertEqual(
            (first["market_name"], first["specifier"],
             first["outcome"]),
            ("Penalty Awarded", "scope=match", "Yes"))
        self.assertFalse(result["complete"])
        self.assertIn("identity_incomplete", result["refusals"][0])

    def test_paid_data_need_is_peter_decision(self):
        result = specials_remainder_census(
            [row("Penalty Awarded", requires_paid_data=True)])
        entry = result["rows"][0]
        self.assertEqual(entry["state"], "peter_decision")
        self.assertIn("Peter", entry["reason"])

    def test_counts_by_state_and_owner_sum_to_offered(self):
        rows = [row("Penalty Awarded"), row("Penalty Goals", "Over"),
                row("Winning Method", "Draw")]
        result = specials_remainder_census(rows)
        self.assertEqual(sum(result["counts_by_state"].values()), 3)
        self.assertEqual(sum(result["counts_by_owner"].values()), 3)


if __name__ == "__main__":
    unittest.main()
