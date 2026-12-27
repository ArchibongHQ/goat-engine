#!/usr/bin/env python3
"""Lane 128: grading outcome suffix and lineup prefix guard.

Lane 124 required the side word to stand alone or be followed by
a plain space, but everything after that first space was still
unvalidated. An outcome such as Home Win on a draw-no-bet market,
Home (+0.5) extra on an Asian handicap market, or an Asian
handicap outcome whose written line disagrees with the home
handicap specifier still graded as the home proposition, which
guesses the booked proposition. The lineup rerun probability
reader also kept the old bare prefix read, so a boundaryless
outcome such as Homestead still named a side there.

The proven producer shapes are narrow. Draw-no-bet and half
draw-no-bet producers record only the bare side word, Home or
Away, with no suffix at all. Asian handicap producers record the
bare side word with the line in the specifier, or the side word,
one plain space, and the side's own signed line, in parentheses
in the real book spelling such as Home (-0.5) and Away (+0.5),
including the zero line as Home (0) and Away (0), or bare signed
in older packets such as Home -1.5 and Away +1.5. The specifier
is the home handicap, so a home outcome line must equal the
specifier value and an away outcome line must equal its negation.
The lineup reader lawfully sees bare side words, Asian handicap
line suffixes, and result-and-totals outcomes such as
Home & Over 2.5, so it receives the same word boundary guard as
grading and no suffix narrowing. No Oracle file is edited and no
outcome spelling is added.

Run: python3 -m unittest tests.test_lane128_outcome_suffix_lineup_guard_20261225
(from files/)
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import grading
import grading_preflight
import lineup_rerun


def _pick(family, market, outcome, specifier="", odds=1.50):
    return {"eventId": "sr:match:128", "market_family": family,
            "market": market, "outcome": outcome,
            "specifier": specifier, "odds": odds}


def _res(home, away, ht_home, ht_away):
    return {"home_score": home, "away_score": away,
            "ht_home": ht_home, "ht_away": ht_away,
            "source": "gismo:match_info"}


HOME_WIN = _res(2, 1, 1, 0)
AWAY_WIN = _res(1, 2, 0, 1)
DRAW = _res(1, 1, 1, 0)


class TestGradingOutcomeSuffix(unittest.TestCase):
    def test_lawful_suffix_shapes_still_grade(self):
        cases = (
            # Draw-no-bet and half draw-no-bet: bare word only.
            ("draw_no_bet", "Draw No Bet", "Home", "", HOME_WIN, "W"),
            ("draw_no_bet", "Draw No Bet", "Away", "", AWAY_WIN, "W"),
            ("halves", "1st Half - Draw No Bet", "Home", "",
             HOME_WIN, "W"),
            ("halves", "2nd Half - Draw No Bet", "Away", "",
             DRAW, "W"),
            # Asian handicap: bare word, line in the specifier.
            ("asian_handicap", "Asian Handicap", "Home",
             "hcp=-0.5", HOME_WIN, "W"),
            ("asian_handicap", "Asian Handicap", "Away",
             "hcp=-0.5", DRAW, "W"),
            # Asian handicap: parenthesised side line agreeing
            # with the home handicap specifier. A home line equals
            # the specifier and an away line equals its negation.
            ("asian_handicap", "Asian Handicap", "Home (-0.5)",
             "hcp=-0.5", HOME_WIN, "W"),
            ("asian_handicap", "Asian Handicap", "Away (+0.5)",
             "hcp=-0.5", DRAW, "W"),
            ("asian_handicap", "Asian Handicap", "Home (+1.5)",
             "hcp=1.5", DRAW, "W"),
            ("asian_handicap", "Asian Handicap", "Away (-1.5)",
             "hcp=1.5", AWAY_WIN, "L"),
            ("asian_handicap", "Asian Handicap", "Home (0)",
             "hcp=0", DRAW, "P"),
            ("asian_handicap", "Asian Handicap", "Away (0)",
             "hcp=0", AWAY_WIN, "W"),
            # Quarter lines half-settle on a draw: the home side
            # half-loses and the away side half-wins.
            ("asian_handicap", "Asian Handicap", "Home (-0.25)",
             "hcp=-0.25", DRAW, "U"),
            ("asian_handicap", "Asian Handicap", "Away (+0.25)",
             "hcp=-0.25", DRAW, "V"),
            # Asian handicap: older bare signed spelling agreeing
            # with the specifier on the same terms.
            ("asian_handicap", "Asian Handicap", "Home -0.5",
             "hcp=-0.5", HOME_WIN, "W"),
            ("asian_handicap", "Asian Handicap", "Away +0.5",
             "hcp=-0.5", DRAW, "W"),
            ("asian_handicap", "Asian Handicap", "Away -1",
             "hcp=1", AWAY_WIN, "P"),
            # Integer lines written with a trailing decimal zero
            # are a proven book spelling and compare numerically.
            ("asian_handicap", "Asian Handicap", "Home (-1.0)",
             "hcp=-1", HOME_WIN, "P"),
            ("asian_handicap", "Asian Handicap", "Away +1.0",
             "hcp=-1", HOME_WIN, "P"),
        )
        for family, market, outcome, spec, result, expected in cases:
            with self.subTest(market=market, outcome=outcome):
                got = grading.grade_goat_pick(
                    _pick(family, market, outcome, spec), result)
                self.assertEqual(got["outcome"], expected)

    def test_unproven_suffix_refuses(self):
        cases = (
            # Draw-no-bet carries no suffix in any producer shape,
            # so words or a line after the side refuse.
            ("draw_no_bet", "Draw No Bet", "Home Win", "",
             "unparseable DNB outcome"),
            ("draw_no_bet", "Draw No Bet", "Away Team", "",
             "unparseable DNB outcome"),
            ("draw_no_bet", "Draw No Bet", "Home (-0.5)", "",
             "unparseable DNB outcome"),
            ("draw_no_bet", "Draw No Bet", "Home or Draw", "",
             "unparseable DNB outcome"),
            ("halves", "1st Half - Draw No Bet", "Home Win", "",
             "unparseable half draw-no-bet outcome"),
            ("halves", "2nd Half - Draw No Bet", "Away (+0.5)", "",
             "unparseable half draw-no-bet outcome"),
            # Asian handicap suffix must be exactly the side line
            # in one proven spelling and nothing else.
            ("asian_handicap", "Asian Handicap", "Home Win",
             "hcp=-0.5", "unparseable AH outcome"),
            ("asian_handicap", "Asian Handicap", "Home (-0.5) extra",
             "hcp=-0.5", "unparseable AH outcome"),
            ("asian_handicap", "Asian Handicap", "Home  (-0.5)",
             "hcp=-0.5", "unparseable AH outcome"),
            ("asian_handicap", "Asian Handicap", "Home ( -0.5 )",
             "hcp=-0.5", "unparseable AH outcome"),
            ("asian_handicap", "Asian Handicap", "Home -0.5 extra",
             "hcp=-0.5", "unparseable AH outcome"),
            ("asian_handicap", "Asian Handicap", "Home 0.5",
             "hcp=0.5", "unparseable AH outcome"),
            ("asian_handicap", "Asian Handicap", "Away (0.5.5)",
             "hcp=-0.5", "unparseable AH outcome"),
            ("asian_handicap", "Asian Handicap", "Home (+)",
             "hcp=0", "unparseable AH outcome"),
        )
        for family, market, outcome, spec, reason in cases:
            with self.subTest(market=market, outcome=outcome):
                got = grading.grade_goat_pick(
                    _pick(family, market, outcome, spec), HOME_WIN)
                self.assertEqual(got["outcome"], "not_gradeable")
                self.assertIn(reason, got["reason"])

    def test_asian_outcome_line_must_agree_with_specifier(self):
        # The written side line and the home handicap specifier
        # name the same proposition only when a home line equals
        # the specifier and an away line equals its negation. A
        # disagreement means one of the two records is wrong, and
        # grading either one guesses which.
        cases = (
            ("Home (-1.5)", "hcp=-0.5"),
            ("Home (+0.5)", "hcp=-0.5"),
            ("Away (+1.5)", "hcp=-0.5"),
            ("Away (-0.5)", "hcp=-0.5"),
            ("Home -1.5", "hcp=-0.5"),
            ("Away +1.5", "hcp=-0.5"),
            ("Home (0)", "hcp=-0.5"),
            ("Away (0)", "hcp=0.5"),
        )
        for outcome, spec in cases:
            with self.subTest(outcome=outcome, specifier=spec):
                got = grading.grade_goat_pick(
                    _pick("asian_handicap", "Asian Handicap",
                          outcome, spec), HOME_WIN)
                self.assertEqual(got["outcome"], "not_gradeable")
                self.assertIn("unparseable AH outcome", got["reason"])
                self.assertIn("disagrees", got["reason"])

    def test_preflight_blocks_unproven_suffix(self):
        def verdict(family, market, outcome, specifier=""):
            return {"eventId": "sr:match:128", "verdict": "SELECTION",
                    "arbiter_final": True, "market": market,
                    "market_family": family, "outcome": outcome,
                    "specifier": specifier, "odds": 1.50}

        lawful = (
            verdict("draw_no_bet", "Draw No Bet", "Home"),
            verdict("asian_handicap", "Asian Handicap",
                    "Away (+0.5)", "hcp=-0.5"),
            verdict("halves", "1st Half - Draw No Bet", "Away"),
        )
        for row in lawful:
            with self.subTest(market=row["market"],
                              outcome=row["outcome"]):
                report = grading_preflight.assess_board(
                    verdicts=[row])
                self.assertEqual(report["counts"]["gradeable"], 1)
                self.assertTrue(report["booking_allowed_by_grading"])

        unproven = (
            verdict("draw_no_bet", "Draw No Bet", "Home Win"),
            verdict("asian_handicap", "Asian Handicap",
                    "Home (-1.5)", "hcp=-0.5"),
            verdict("halves", "1st Half - Draw No Bet",
                    "Away (+0.5)"),
        )
        for row in unproven:
            with self.subTest(market=row["market"],
                              outcome=row["outcome"]):
                report = grading_preflight.assess_board(
                    verdicts=[row])
                self.assertEqual(
                    report["counts"]["malformed_hard_incidents"], 1)
                self.assertFalse(report["booking_allowed_by_grading"])


class TestLineupOutcomeSideBoundary(unittest.TestCase):
    def _leg(self, family, market, outcome, specifier=""):
        return {"market_family": family, "market": market,
                "outcome": outcome, "specifier": specifier}

    def test_lawful_lineup_shapes_still_price(self):
        cases = (
            self._leg("1x2", "1X2", "Home"),
            self._leg("1x2", "1X2", "Away"),
            self._leg("draw_no_bet", "Draw No Bet", "Home"),
            self._leg("asian_handicap", "Handicap", "Home (-0.5)",
                      "hcp=-0.5"),
            self._leg("asian_handicap", "Handicap", "Away +0.5",
                      "hcp=-0.5"),
            # Result-and-totals outcomes lawfully carry words
            # after the side word, so the boundary guard must not
            # narrow this family.
            self._leg("result_and_totals", "1X2 & Over/Under",
                      "Home & Over 2.5", "total=2.5"),
            self._leg("result_and_totals", "1X2 & Over/Under",
                      "Away & Under 2.5", "total=2.5"),
            self._leg("result_and_totals", "1X2 & Over/Under",
                      "Draw & Over 2.5", "total=2.5"),
        )
        for leg in cases:
            with self.subTest(outcome=leg["outcome"]):
                prob, _detail = lineup_rerun.probability_for_leg(
                    1.6, 1.1, leg)
                self.assertIsNotNone(prob)
                self.assertGreater(prob, 0.0)
                self.assertLess(prob, 100.0)

    def test_boundaryless_lineup_outcome_refuses(self):
        cases = (
            self._leg("1x2", "1X2", "Homestead"),
            self._leg("1x2", "1X2", "Awayward"),
            self._leg("draw_no_bet", "Draw No Bet", "HomeWin"),
            self._leg("asian_handicap", "Handicap",
                      "Homestead (-0.5)", "hcp=-0.5"),
            self._leg("result_and_totals", "1X2 & Over/Under",
                      "Homestead & Over 2.5", "total=2.5"),
            # The draw side in the same branch must also stand as
            # its own word.
            self._leg("result_and_totals", "1X2 & Over/Under",
                      "Drawn & Over 2.5", "total=2.5"),
        )
        for leg in cases:
            with self.subTest(outcome=leg["outcome"]):
                prob, detail = lineup_rerun.probability_for_leg(
                    1.6, 1.1, leg)
                self.assertIsNone(prob)
                self.assertIn("unparseable", detail["reason"])


if __name__ == "__main__":
    unittest.main()
