#!/usr/bin/env python3
"""Lane 121: grading market side prefix word boundary guard.

The win-halves branch in files/grading.py read the market side with
a bare prefix check, so a market name that merely starts with the
letters Home or Away was read as naming that side. A name such as
Homestead Win Either Half, HomeWin Either Half or Awayward Win
Both Halves is not a proven producer shape, yet it graded as the
home or away proposition instead of refusing. Lane 118 review named
this as a non-blocking observation that already existed for the Yes
and No outcomes.

Every proven producer shape puts a space after the side word. The
canonical bookmaker shape is Home To Win Either Half and Away To Win
Both Halves, recorded across the batch drivers, the selector and
the booking alias tests. The recorded board shape is Home Win Either
Half with the side word as its outcome, and the golden master corpus
records Home Team to Win Either Half and Away Team to Win Both
Halves. Requiring the space therefore preserves every lawful shape
and refuses only names whose side is not proven, which is the same
guard the highest-scoring-half and score-in-both-halves branches in
the same file already use. No Oracle file is edited.

Run: python3 -m unittest tests.test_lane121_grading_side_boundary_20261225
(from files/)
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import grading
import grading_preflight


def _pick(market, outcome, odds=1.50):
    return {"market_family": "halves", "market": market,
            "outcome": outcome, "specifier": "", "odds": odds}


def _res(home, away, ht_home, ht_away):
    return {"home_score": home, "away_score": away,
            "ht_home": ht_home, "ht_away": ht_away,
            "source": "gismo:match_info"}


# Home loses the first half 0-1, wins the second half 1-0, and draws
# the match 1-1, so the home side won a half and the away side also
# won a half. Neither side won both halves.
EITHER = _res(1, 1, 0, 1)
# Away wins the first half 1-0 and the second half 1-0.
AWAY_BOTH = _res(0, 2, 0, 1)
# Home wins the first half 1-0 and the second half 1-0.
HOME_BOTH = _res(2, 0, 1, 0)


class TestMarketSideWordBoundary(unittest.TestCase):
    def test_lawful_producer_shapes_still_grade(self):
        cases = (
            # Recorded board shape, side word as the outcome.
            ("Home Win Either Half", "Home", EITHER, "W"),
            ("Away Win Either Half", "Away", EITHER, "W"),
            ("Home Win Both Halves", "Home", HOME_BOTH, "W"),
            ("Away Win Both Halves", "Away", AWAY_BOTH, "W"),
            # Canonical bookmaker shape, Yes and No outcomes.
            ("Home To Win Either Half", "Yes", EITHER, "W"),
            ("Away To Win Either Half", "Yes", EITHER, "W"),
            ("Home To Win Both Halves", "Yes", HOME_BOTH, "W"),
            ("Away To Win Both Halves", "Yes", AWAY_BOTH, "W"),
            ("Away To Win Both Halves", "No", HOME_BOTH, "W"),
            # Golden master corpus shape with the word Team.
            ("Home Team to Win Either Half", "Home", EITHER, "W"),
            ("Away Team to Win Either Half", "Yes", EITHER, "W"),
            ("Home Team to Win Both Halves", "Yes", HOME_BOTH, "W"),
            ("Away Team to Win Both Halves", "Away", AWAY_BOTH, "W"),
        )
        for market, outcome, result, expected in cases:
            with self.subTest(market=market, outcome=outcome):
                got = grading.grade_goat_pick(
                    _pick(market, outcome), result)
                self.assertEqual(got["outcome"], expected)

    def test_prefix_without_word_boundary_refuses(self):
        # Each name below starts with the letters Home or Away but
        # the side word is not a separate word, so no proven
        # producer shape names a side. Grading any of them would
        # guess the booked proposition. The Yes, No and side word
        # outcomes are all covered, because the guard that was
        # missing sits on the market name, not on the outcome.
        cases = (
            ("Homestead Win Either Half", "Yes"),
            ("Homestead Win Either Half", "Home"),
            ("Homely To Win Either Half", "No"),
            ("HomeWin Either Half", "Yes"),
            ("HomeWin Both Halves", "Home"),
            ("Awayward Win Either Half", "Yes"),
            ("Awayward Win Both Halves", "Away"),
            ("AwayWin Either Half", "No"),
            # A hyphen or a tab after the side word is also not a
            # proven producer shape. Every lawful shape recorded in
            # the codebase puts a plain space there, so these
            # refuse rather than widen the parser.
            ("Home-Win Either Half", "Yes"),
            ("Away\tWin Either Half", "Yes"),
            # The generic written form naming both sides at once is
            # explanatory prose, never a booked market. The old
            # bare prefix check misread it as naming the home side.
            ("Home/Away To Win Either Half", "Yes"),
            ("Home/Away To Win Both Halves", "No"),
        )
        for market, outcome in cases:
            with self.subTest(market=market, outcome=outcome):
                got = grading.grade_goat_pick(
                    _pick(market, outcome), EITHER)
                self.assertEqual(got["outcome"], "not_gradeable")
                self.assertIn("unparseable win-halves", got["reason"])

    def test_preflight_blocks_boundaryless_market(self):
        # The boundaryless name must reach the lane 115 preflight as
        # a malformed hard incident that blocks booking, while the
        # lawful shape beside it still resolves as gradeable. That
        # pair proves the guard fails closed before booking and did
        # not break the lawful board shape.
        def verdict(market, outcome):
            return {"eventId": "sr:match:121", "verdict": "SELECTION",
                    "arbiter_final": True, "market": market,
                    "market_family": "halves", "outcome": outcome,
                    "specifier": "", "odds": 1.50}

        report = grading_preflight.assess_board(
            verdicts=[verdict("Home Win Either Half", "Home")])
        self.assertEqual(report["counts"]["gradeable"], 1)
        self.assertTrue(report["booking_allowed_by_grading"])

        report = grading_preflight.assess_board(
            verdicts=[verdict("Homestead Win Either Half", "Yes")])
        self.assertEqual(
            report["counts"]["malformed_hard_incidents"], 1)
        self.assertFalse(report["booking_allowed_by_grading"])


if __name__ == "__main__":
    unittest.main()
