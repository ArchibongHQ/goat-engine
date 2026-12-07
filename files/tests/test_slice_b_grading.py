#!/usr/bin/env python3
"""Slice B item 7 tests: halves grading routes + family canonicalisation.

Runs against the repo grading.py in files/ (never the live copy).
Usage: python3 tests/test_slice_b_grading.py
Exit 0 = all pass.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import grading  # noqa: E402


def result(hg, ag, hth=None, hta=None, counts=None):
    row = {"home_score": hg, "away_score": ag, "source": "test"}
    if hth is not None:
        row["ht_home"] = hth
        row["ht_away"] = hta
    if counts is not None:
        row["counts"] = counts
    return row


def pick(fam, market, outcome, spec="", odds=1.50):
    return {"market_family": fam, "market": market, "outcome": outcome,
            "specifier": spec, "odds": odds}


class TestDigitsLine(unittest.TestCase):
    def test_half_line_is_two_digits(self):
        self.assertEqual(grading._digits_line(0.5), "05")
        self.assertEqual(grading._digits_line(1.5), "15")
        self.assertEqual(grading._digits_line(2.5), "25")
        self.assertEqual(grading._digits_line(2.25), "225")


class TestHalvesTotals(unittest.TestCase):
    # FT 2-1, HT 1-1: 1H goals 2, 2H goals 1.
    R = result(2, 1, 1, 1)

    def test_1h_over_05_wins(self):
        g = grading.grade_goat_pick(
            pick("halves", "1st Half - Over/Under", "Over 0.5", "total=0.5"), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_2h_over_05_wins(self):
        g = grading.grade_goat_pick(
            pick("halves", "2nd Half - Total", "Over 0.5", "total=0.5"), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_2h_over_15_loses(self):
        g = grading.grade_goat_pick(
            pick("halves", "2nd Half - Total", "Over 1.5", "total=1.5"), self.R)
        self.assertEqual(g["outcome"], "L")

    def test_2h_under_15_wins(self):
        g = grading.grade_goat_pick(
            pick("halves", "2nd Half - Total", "Under 1.5", "total=1.5"), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_1h_team_total_home(self):
        # 1H home goals 1 -> Home Over 0.5 wins, Away Over 0.5 wins too (1H away 1).
        g = grading.grade_goat_pick(
            pick("halves", "1st Half - Home O/U", "Over 0.5", "total=0.5"), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_missing_ht_stays_not_gradeable(self):
        # FT 0-0 with no HT: a 2H Over 0.5 cannot be graded from FT.
        g = grading.grade_goat_pick(
            pick("halves", "2nd Half - Total", "Over 0.5", "total=0.5"),
            result(0, 0))
        self.assertEqual(g["outcome"], "not_gradeable")
        self.assertIn("half-time score absent", g["reason"])

    def test_2h_scoreless_loses(self):
        # FT 1-0, HT 1-0: 2H goals 0 -> Over 0.5 loses.
        g = grading.grade_goat_pick(
            pick("halves", "2nd Half - Total", "Over 0.5", "total=0.5"),
            result(1, 0, 1, 0))
        self.assertEqual(g["outcome"], "L")


class TestHalvesDCAndWEH(unittest.TestCase):
    # FT 2-1, HT 0-1: 1H home loses 0-1, 2H home wins 2-0.
    R = result(2, 1, 0, 1)

    def test_2h_dc_home_or_draw_wins(self):
        g = grading.grade_goat_pick(
            pick("halves", "2nd Half - Double Chance", "Home or Draw", ""), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_1h_dc_home_or_draw_loses(self):
        g = grading.grade_goat_pick(
            pick("halves", "1st Half - Double Chance", "Home or Draw", ""), self.R)
        self.assertEqual(g["outcome"], "L")

    def test_1h_dc_draw_or_away_wins(self):
        g = grading.grade_goat_pick(
            pick("halves", "1st Half - Double Chance", "Draw or Away", ""), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_weh_home_yes_wins_via_2h(self):
        # Home loses 1H 0-1 but outscores away 2-0 in 2H -> Yes wins.
        g = grading.grade_goat_pick(
            pick("halves", "Home To Win Either Half", "Yes", ""), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_weh_home_no_loses_when_yes_wins(self):
        g = grading.grade_goat_pick(
            pick("halves", "Home To Win Either Half", "No", ""), self.R)
        self.assertEqual(g["outcome"], "L")

    def test_weh_away_yes_wins_via_1h(self):
        # 1H 0-1: away outscored home in 1H -> Away Yes wins.
        g = grading.grade_goat_pick(
            pick("halves", "Away To Win Either Half", "Yes", ""), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_to_score_both_halves_home_no(self):
        # Home scores 0 in 1H -> "Home To Score In Both Halves" No wins.
        g = grading.grade_goat_pick(
            pick("halves", "Home To Score In Both Halves", "No", ""), self.R)
        self.assertEqual(g["outcome"], "W")
        g2 = grading.grade_goat_pick(
            pick("halves", "Home To Score In Both Halves", "Yes", ""), self.R)
        self.assertEqual(g2["outcome"], "L")


class TestBothHalvesAndExcluded(unittest.TestCase):
    # FT 2-1, HT 1-1: each half has 2 / 1 goals.
    R = result(2, 1, 1, 1)

    def test_both_halves_under_15_no_wins(self):
        # 1H has 2 goals (>= 1.5), so "Under 1.5 in both halves" is false -> No wins.
        g = grading.grade_goat_pick(
            pick("both_halves", "Both Halves Under X.5", "No", "total=1.5"), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_both_halves_line_from_market_name(self):
        g = grading.grade_goat_pick(
            pick("both_halves", "Both Halves Under 1.5", "No", ""), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_both_halves_placeholder_no_line_stays(self):
        g = grading.grade_goat_pick(
            pick("both_halves", "Both Halves Under X.5", "No", ""), self.R)
        self.assertEqual(g["outcome"], "not_gradeable")

    def test_excluded_goals_not_2_wins(self):
        # Total 3 != 2 -> wins.
        g = grading.grade_goat_pick(
            pick("excluded_number_of_goals", "Excluded Goals", "2", ""), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_excluded_goals_not_3_loses(self):
        g = grading.grade_goat_pick(
            pick("excluded_number_of_goals", "Excluded Goals", "3", ""), self.R)
        self.assertEqual(g["outcome"], "L")

    def test_excluded_goals_5plus_wins(self):
        # Total 3 <= 4 -> "5+" wins.
        g = grading.grade_goat_pick(
            pick("excluded_number_of_goals", "Excluded Goals", "5+", ""), self.R)
        self.assertEqual(g["outcome"], "W")


class TestFamilyInference(unittest.TestCase):
    R = result(2, 1, 1, 1)

    def test_alias_second_half_goals_maps_to_halves(self):
        g = grading.grade_goat_pick(
            pick("second_half_goals", "2nd Half - Total", "Over 0.5", "total=0.5"), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_alias_excluded_goals_maps(self):
        g = grading.grade_goat_pick(
            pick("excluded_goals", "Excluded Goals", "2", ""), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_family_none_halves_inferred(self):
        g = grading.grade_goat_pick(
            pick(None, "2nd Half - Total", "Over 0.5", "total=0.5"), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_family_none_weh_inferred(self):
        g = grading.grade_goat_pick(
            pick(None, "Home To Win Either Half", "Yes", ""), result(2, 1, 0, 1))
        self.assertEqual(g["outcome"], "W")

    def test_family_none_dc_inferred(self):
        g = grading.grade_goat_pick(
            pick(None, "Double Chance", "Home or Draw", ""), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_family_none_team_total_inferred(self):
        g = grading.grade_goat_pick(
            pick(None, "Home O/U", "Over 0.5", "total=0.5"), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_family_none_goal_bounds_inferred(self):
        g = grading.grade_goat_pick(
            pick(None, "Goal Bounds", "1-3", ""), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_family_none_ah_from_outcome_line(self):
        # Away (+1.5), FT 2-1: away +1.5 -> 2-2.5 -> win.
        g = grading.grade_goat_pick(
            pick(None, "Handicap", "Away (+1.5)", ""), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_family_none_ah_from_spec_hcp(self):
        g = grading.grade_goat_pick(
            pick(None, "Handicap", "Away (+1.5)", "hcp=-1.5"), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_family_none_corners_inferred_with_counts(self):
        counts = {"corners": {"home": 1, "away": 3}}
        g = grading.grade_goat_pick(
            pick(None, "Away Team Total Corners", "Over 3.5", "total=3.5"),
            result(2, 1, 1, 1, counts=counts))
        self.assertEqual(g["outcome"], "L")  # away corners 3 < 3.5

    def test_unknown_market_stays_not_gradeable(self):
        g = grading.grade_goat_pick(
            pick(None, "Something Entirely New", "Yes", ""), self.R)
        self.assertEqual(g["outcome"], "not_gradeable")


class TestResultAndTotalsUnion(unittest.TestCase):
    R = result(2, 1, 1, 1)  # home wins, total 3 > 2.5

    def test_home_or_over_yes_wins(self):
        g = grading.grade_goat_pick(
            pick("result_and_totals", "Home Team Or Over X.5", "Yes", "total=2.5"), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_draw_or_over_yes_wins_on_total(self):
        # Draw loses but total 3 > 2.5, so the OR wins.
        g = grading.grade_goat_pick(
            pick("result_and_totals", "Draw Or Over X.5", "Yes", "total=2.5"), self.R)
        self.assertEqual(g["outcome"], "W")

    def test_away_or_under_no_wins(self):
        # Away loses and total 3 is NOT under 2.5 -> OR false -> No wins.
        g = grading.grade_goat_pick(
            pick("result_and_totals", "Away Team Or Under X.5", "No", "total=2.5"), self.R)
        self.assertEqual(g["outcome"], "W")


if __name__ == "__main__":
    unittest.main(verbosity=2)
