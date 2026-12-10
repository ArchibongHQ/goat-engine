#!/usr/bin/env python3
"""Phase 1 grading rules: the four new families grade (D-12).

A new market family wired in without a grading rule fails scoring
loudly — the run exits 2 with a loud message and writes nothing
(D-12). So the Phase 1 families' rules land in this same change:

- shots_on_target: graded on the result feed's counts.sot pair via
  the oracle's sot count legs (same construction as the cut count
  branch); a fixture with no SoT count stays not_gradeable.
- draw_or_btts: graded mechanically from the FT scoreline — Yes is
  the union (draw OR both teams score), No is its complement.
- asian_totals: already covered by D-12 (key + totals branch); this
  file only pins that coverage so a later edit cannot drop it.
- anytime_goalscorer: never priced/selected, so no pick can reach
  grading — but the rule exists anyway and refuses with the reason
  (no player-level scorer data), like to_qualify.

Run: python3 -m unittest tests.test_phase1_grading_rules (from files/)
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import grading


def _pick(market_family, market, outcome, specifier="", odds=1.50,
          eventId="sr:match:1"):
    return {"eventId": eventId, "market_family": market_family,
            "market": market, "outcome": outcome,
            "specifier": specifier, "odds": odds}


def _res(home=2, away=1, ht_home=1, ht_away=0, sot=None):
    row = {"home_score": home, "away_score": away,
           "ht_home": ht_home, "ht_away": ht_away,
           "source": "gismo:match_info"}
    if sot is not None:
        row["counts"] = {"sot": {"home": sot[0], "away": sot[1]}}
    return row


class TestPhase1GradeKeys(unittest.TestCase):
    def test_new_families_have_keys(self):
        self.assertEqual(
            grading.market_grade_key(_pick(
                "shots_on_target", "Shots on Target Over/Under",
                "Over 8.5", "total=8.5")),
            "shots_on_target")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "draw_or_btts", "Draw Or GG/NG", "Yes")),
            "draw_or_btts")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "anytime_goalscorer", "Anytime Goalscorer", "Some Player")),
            "anytime_goalscorer")

    def test_asian_totals_key_is_still_the_family(self):
        self.assertEqual(
            grading.market_grade_key(_pick(
                "asian_totals", "Asian Total", "Over 2.5", "total=2.5")),
            "asian_totals")


class TestShotsOnTargetGrading(unittest.TestCase):
    def test_match_total_over_wins_and_loses(self):
        pick = _pick("shots_on_target", "Shots on Target Over/Under",
                     "Over 8.5", "total=8.5")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(sot=(5, 4)))["outcome"], "W")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(sot=(4, 4)))["outcome"], "L")

    def test_team_scope_uses_that_sides_count(self):
        home = _pick("shots_on_target", "Home Team Shots on Target O/U",
                     "Over 3.5", "total=3.5")
        away = _pick("shots_on_target", "Away Team Shots on Target O/U",
                     "Over 3.5", "total=3.5")
        # Home 5 / Away 3: home Over 3.5 wins, away Over 3.5 loses.
        self.assertEqual(
            grading.grade_goat_pick(home, _res(sot=(5, 3)))["outcome"], "W")
        self.assertEqual(
            grading.grade_goat_pick(away, _res(sot=(5, 3)))["outcome"], "L")

    def test_under_grades_too(self):
        pick = _pick("shots_on_target", "Shots on Target Over/Under",
                     "Under 9.5", "total=9.5")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(sot=(5, 4)))["outcome"], "W")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(sot=(6, 4)))["outcome"], "L")

    def test_whole_line_pushes(self):
        pick = _pick("shots_on_target", "Shots on Target Over/Under",
                     "Over 8.0", "total=8.0")
        g = grading.grade_goat_pick(pick, _res(sot=(5, 3)))
        self.assertEqual(g["outcome"], "P")
        self.assertEqual(g["profit_fraction"], 0.0)

    def test_line_from_outcome_when_specifier_is_empty(self):
        pick = _pick("shots_on_target", "Shots on Target Over/Under",
                     "Over 8.5", "")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(sot=(5, 4)))["outcome"], "W")

    def test_no_sot_count_is_not_gradeable_not_a_guess(self):
        pick = _pick("shots_on_target", "Shots on Target Over/Under",
                     "Over 8.5", "total=8.5")
        g = grading.grade_goat_pick(pick, _res(sot=None))
        self.assertEqual(g["outcome"], "not_gradeable")
        self.assertIn("shots-on-target", g["reason"])

    def test_no_line_is_not_gradeable(self):
        pick = _pick("shots_on_target", "Shots on Target Over/Under",
                     "Over", "")
        g = grading.grade_goat_pick(pick, _res(sot=(5, 4)))
        self.assertEqual(g["outcome"], "not_gradeable")


class TestDrawOrBttsGrading(unittest.TestCase):
    def test_yes_wins_on_draw_and_on_btts(self):
        pick = _pick("draw_or_btts", "Draw Or GG/NG", "Yes")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(home=1, away=1))["outcome"], "W")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(home=2, away=1))["outcome"], "W")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(home=0, away=0))["outcome"], "W")

    def test_yes_loses_when_neither_draw_nor_btts(self):
        pick = _pick("draw_or_btts", "Draw Or GG/NG", "Yes")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(home=2, away=0))["outcome"], "L")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(home=0, away=1))["outcome"], "L")

    def test_no_is_the_complement(self):
        pick = _pick("draw_or_btts", "Draw Or GG/NG", "No")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(home=1, away=1))["outcome"], "L")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(home=2, away=0))["outcome"], "W")

    def test_garbage_outcome_is_not_gradeable(self):
        pick = _pick("draw_or_btts", "Draw Or GG/NG", "Maybe")
        g = grading.grade_goat_pick(pick, _res(home=1, away=1))
        self.assertEqual(g["outcome"], "not_gradeable")


class TestAnytimeAndAsianTotalsGrading(unittest.TestCase):
    def test_anytime_is_not_gradeable_with_the_scorer_reason(self):
        pick = _pick("anytime_goalscorer", "Anytime Goalscorer",
                     "Some Player")
        g = grading.grade_goat_pick(pick, _res())
        self.assertEqual(g["outcome"], "not_gradeable")
        self.assertIn("scorer", g["reason"])

    def test_asian_totals_still_grades(self):
        pick = _pick("asian_totals", "Asian Total", "Over 2.5",
                     "total=2.5")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(home=2, away=1))["outcome"], "W")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(home=1, away=0))["outcome"], "L")

    def test_no_new_family_pick_raises_no_grading_rule(self):
        picks = [
            _pick("shots_on_target", "Shots on Target Over/Under",
                  "Over 8.5", "total=8.5"),
            _pick("shots_on_target", "Home Team Shots on Target O/U",
                  "Over 3.5", "total=3.5"),
            _pick("draw_or_btts", "Draw Or GG/NG", "Yes"),
            _pick("asian_totals", "Asian Total", "Over 2.5", "total=2.5"),
            _pick("anytime_goalscorer", "Anytime Goalscorer", "Some Player"),
        ]
        for pick in picks:
            with self.subTest(family=pick["market_family"]):
                try:
                    grading.grade_goat_pick(pick, _res(sot=(5, 4)))
                except grading.NoGradingRuleError as exc:
                    self.fail("Phase 1 family raised NoGradingRuleError: %s"
                              % (exc,))


if __name__ == "__main__":
    unittest.main()
