#!/usr/bin/env python3
"""Lane 124: grading outcome side prefix word boundary guard.

The shared outcome helper in files/grading.py read the side for
draw-no-bet, Asian handicap and half draw-no-bet outcomes with a
bare prefix check, so any outcome that merely starts with the
letters Home or Away was read as naming that side. An outcome such
as Homestead, HomeWin or Awayward is not a proven producer shape,
yet it graded as the home or away proposition instead of refusing.
Lane 121 review named this as the last bare Home and Away prefix
read in the grading adapter and asked for its own lane with
producer proof across the three families.

The proven producer shapes are narrow. Draw-no-bet producers record
the bare side word, Home or Away, in the batch drivers, the early
label map and the recorded board shapes. Half draw-no-bet records
the same bare side word on the 1st Half - Draw No Bet and 2nd Half
- Draw No Bet markets. Asian handicap book outcome keys carry the
line after a plain space, Home (-0.5) and Away (+0.5) in the real
book spelling, and Home -0.5 and Away +0.5 in older packets, while
the bare side word also appears with the line carried in the hcp
specifier. Every lawful shape therefore has the side word standing
alone or followed by a plain space. Requiring exactly that
preserves every lawful shape and refuses only outcomes whose side
is not proven. No Oracle file is edited and no outcome spelling is
added.

Run: python3 -m unittest tests.test_lane124_outcome_side_boundary_20261225
(from files/)
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import grading
import grading_preflight


def _pick(family, market, outcome, specifier="", odds=1.50):
    return {"eventId": "sr:match:124", "market_family": family,
            "market": market, "outcome": outcome,
            "specifier": specifier, "odds": odds}


def _res(home, away, ht_home, ht_away):
    return {"home_score": home, "away_score": away,
            "ht_home": ht_home, "ht_away": ht_away,
            "source": "gismo:match_info"}


# Home wins 2-1 after leading 1-0 at half-time.
HOME_WIN = _res(2, 1, 1, 0)
# Away wins 2-1 after leading 1-0 at half-time.
AWAY_WIN = _res(1, 2, 0, 1)
# A 1-1 draw, 1-0 to the home side at half-time, so the second
# half score is home 0, away 1.
DRAW = _res(1, 1, 1, 0)
# Home wins 3-1.
HOME_BIG = _res(3, 1, 2, 0)


class TestOutcomeSideWordBoundary(unittest.TestCase):
    def test_lawful_producer_shapes_still_grade(self):
        cases = (
            # Draw-no-bet: the bare side word, win, loss and push.
            ("draw_no_bet", "Draw No Bet", "Home", "", HOME_WIN, "W"),
            ("draw_no_bet", "Draw No Bet", "Away", "", AWAY_WIN, "W"),
            ("draw_no_bet", "Draw No Bet", "Away", "", HOME_WIN, "L"),
            ("draw_no_bet", "Draw No Bet", "Home", "", DRAW, "P"),
            # Asian handicap: the real book spelling carries the
            # line in parentheses after a plain space. The hcp
            # specifier is the home handicap.
            ("asian_handicap", "Asian Handicap", "Home (-0.5)",
             "hcp=-0.5", HOME_WIN, "W"),
            ("asian_handicap", "Asian Handicap", "Away (+0.5)",
             "hcp=-0.5", DRAW, "W"),
            ("asian_handicap", "Asian Handicap", "Home (+1.5)",
             "hcp=1.5", DRAW, "W"),
            ("asian_handicap", "Asian Handicap", "Away (-1.5)",
             "hcp=1.5", AWAY_WIN, "L"),
            # Asian handicap: the older packet spelling carries
            # the signed line after a plain space with no
            # parentheses.
            ("asian_handicap", "Asian Handicap", "Home -1.5",
             "hcp=-1.5", HOME_BIG, "W"),
            ("asian_handicap", "Asian Handicap", "Away +1.5",
             "hcp=-1.5", HOME_WIN, "W"),
            ("asian_handicap", "Asian Handicap", "Home -1",
             "hcp=-1", HOME_WIN, "P"),
            ("asian_handicap", "Asian Handicap", "Away -0.5",
             "hcp=0.5", AWAY_WIN, "W"),
            # Asian handicap: the bare side word with the line in
            # the specifier only.
            ("asian_handicap", "Asian Handicap", "Home",
             "hcp=-0.5", HOME_WIN, "W"),
            ("asian_handicap", "Asian Handicap", "Away",
             "hcp=0.5", AWAY_WIN, "W"),
            # Half draw-no-bet: the bare side word on each half
            # market, graded on that half score only.
            ("halves", "1st Half - Draw No Bet", "Home", "",
             HOME_WIN, "W"),
            ("halves", "1st Half - Draw No Bet", "Away", "",
             AWAY_WIN, "W"),
            ("halves", "2nd Half - Draw No Bet", "Away", "",
             DRAW, "W"),
            ("halves", "2nd Half - Draw No Bet", "Home", "",
             _res(2, 1, 1, 0), "P"),
        )
        for family, market, outcome, spec, result, expected in cases:
            with self.subTest(market=market, outcome=outcome):
                got = grading.grade_goat_pick(
                    _pick(family, market, outcome, spec), result)
                self.assertEqual(got["outcome"], expected)

    def test_prefix_without_word_boundary_refuses(self):
        # Each outcome below starts with the letters Home or Away
        # but the side word is not a separate word, so no proven
        # producer shape names a side. Grading any of them would
        # guess the booked proposition. All three families that
        # share the helper are covered.
        cases = (
            ("draw_no_bet", "Draw No Bet", "Homestead", "",
             "unparseable DNB outcome"),
            ("draw_no_bet", "Draw No Bet", "HomeWin", "",
             "unparseable DNB outcome"),
            ("draw_no_bet", "Draw No Bet", "Awayward", "",
             "unparseable DNB outcome"),
            ("draw_no_bet", "Draw No Bet", "AwayWin", "",
             "unparseable DNB outcome"),
            ("draw_no_bet", "Draw No Bet", "Home/Away", "",
             "unparseable DNB outcome"),
            ("asian_handicap", "Asian Handicap", "Homestead (-0.5)",
             "hcp=-0.5", "unparseable AH outcome"),
            ("asian_handicap", "Asian Handicap", "HomeWin (-0.5)",
             "hcp=-0.5", "unparseable AH outcome"),
            ("asian_handicap", "Asian Handicap", "Awayward (+0.5)",
             "hcp=-0.5", "unparseable AH outcome"),
            # No plain space after the side word is also not a
            # proven producer shape. The book spelling, the older
            # packet spelling and the bare word all separate the
            # side word, so these refuse rather than widen the
            # parser.
            ("asian_handicap", "Asian Handicap", "Home(-0.5)",
             "hcp=-0.5", "unparseable AH outcome"),
            ("asian_handicap", "Asian Handicap", "Home-0.5",
             "hcp=-0.5", "unparseable AH outcome"),
            ("asian_handicap", "Asian Handicap", "Away+0.5",
             "hcp=-0.5", "unparseable AH outcome"),
            ("asian_handicap", "Asian Handicap", "Home\t(-0.5)",
             "hcp=-0.5", "unparseable AH outcome"),
            ("halves", "1st Half - Draw No Bet", "Homestead", "",
             "unparseable half draw-no-bet outcome"),
            ("halves", "1st Half - Draw No Bet", "Awayward", "",
             "unparseable half draw-no-bet outcome"),
            ("halves", "2nd Half - Draw No Bet", "HomeWin", "",
             "unparseable half draw-no-bet outcome"),
        )
        for family, market, outcome, spec, reason in cases:
            with self.subTest(market=market, outcome=outcome):
                got = grading.grade_goat_pick(
                    _pick(family, market, outcome, spec), HOME_WIN)
                self.assertEqual(got["outcome"], "not_gradeable")
                self.assertIn(reason, got["reason"])

    def test_preflight_blocks_boundaryless_outcome(self):
        # The boundaryless outcome must reach the lane 115
        # preflight as a malformed hard incident that blocks
        # booking, while the lawful shapes beside it still resolve
        # as gradeable. That pair proves the guard fails closed
        # before booking and did not break the lawful board shapes
        # in any of the three families.
        def verdict(family, market, outcome, specifier=""):
            return {"eventId": "sr:match:124", "verdict": "SELECTION",
                    "arbiter_final": True, "market": market,
                    "market_family": family, "outcome": outcome,
                    "specifier": specifier, "odds": 1.50}

        lawful = (
            verdict("draw_no_bet", "Draw No Bet", "Home"),
            verdict("asian_handicap", "Asian Handicap",
                    "Home (-0.5)", "hcp=-0.5"),
            verdict("halves", "1st Half - Draw No Bet", "Away"),
        )
        for row in lawful:
            with self.subTest(market=row["market"],
                              outcome=row["outcome"]):
                report = grading_preflight.assess_board(
                    verdicts=[row])
                self.assertEqual(report["counts"]["gradeable"], 1)
                self.assertTrue(report["booking_allowed_by_grading"])

        boundaryless = (
            verdict("draw_no_bet", "Draw No Bet", "Homestead"),
            verdict("asian_handicap", "Asian Handicap",
                    "Homestead (-0.5)", "hcp=-0.5"),
            verdict("halves", "1st Half - Draw No Bet", "Awayward"),
        )
        for row in boundaryless:
            with self.subTest(market=row["market"],
                              outcome=row["outcome"]):
                report = grading_preflight.assess_board(
                    verdicts=[row])
                self.assertEqual(
                    report["counts"]["malformed_hard_incidents"], 1)
                self.assertFalse(report["booking_allowed_by_grading"])


if __name__ == "__main__":
    unittest.main()
