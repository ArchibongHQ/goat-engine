#!/usr/bin/env python3
"""Lane 118: Win Either Half outcome parser repair.

The item five grading test carries the discriminating case for the
imported Oracle definition. The home team loses the first half by
one goal to nil, wins the second half by one goal to nil, and draws
the match by one goal each. That pick is a win, because the home
team outscored the away team in the second half. On the lane 104
base the adapter returned not gradeable for that pick, because the
pick names its outcome with the side word Home while the adapter
only accepted the outcome words Yes and No. The market grade key
already recognised the shape, so the rule existed and only the
outcome parser refused a spelling the board itself records.

The repair accepts the side word as the Yes proposition only when
it names the same side the market names. The opposite side word,
a market with no side, and every other outcome word still refuse
as not gradeable, so the preflight keeps failing closed on shapes
whose meaning is not proven. No Oracle file is edited. The Oracle
leg still settles the proposition.

Run: python3 -m unittest tests.test_lane118_win_either_half_grading_20261225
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


class TestWinEitherHalfSideOutcome(unittest.TestCase):
    def test_home_side_outcome_uses_oracle_definition(self):
        # Home loses the first half 0-1, wins the second half 1-0,
        # and draws the match 1-1. The legacy led at half time or
        # full time rule would call this a loss. The Oracle rule
        # calls it a win, because the home team won a half.
        got = grading.grade_goat_pick(
            _pick("Home Win Either Half", "Home"), _res(1, 1, 0, 1))
        self.assertEqual(got["outcome"], "W")
        self.assertEqual(got["outcome_word"], "win")
        self.assertEqual(got["profit_fraction"], 1.0)

    def test_away_side_outcome_uses_oracle_definition(self):
        # Away loses the first half 0-1, wins the second half 1-0,
        # and draws the match 1-1, so the away pick wins a half.
        got = grading.grade_goat_pick(
            _pick("Away Win Either Half", "Away"), _res(1, 1, 1, 0))
        self.assertEqual(got["outcome"], "W")

    def test_side_outcome_loses_when_side_wins_neither_half(self):
        # Both halves are drawn, so neither side won a half and the
        # side outcome loses. The No outcome is the exact complement
        # and wins on the same result, which proves the side word
        # was read as the Yes proposition and not as a free pass.
        result = _res(1, 1, 0, 0)
        self.assertEqual(grading.grade_goat_pick(
            _pick("Home Win Either Half", "Home"), result)["outcome"],
            "L")
        self.assertEqual(grading.grade_goat_pick(
            _pick("Home Win Either Half", "No"), result)["outcome"],
            "W")

    def test_canonical_yes_outcome_still_grades(self):
        result = _res(1, 1, 0, 1)
        self.assertEqual(grading.grade_goat_pick(
            _pick("Home To Win Either Half", "Yes"), result)["outcome"],
            "W")
        self.assertEqual(grading.grade_goat_pick(
            _pick("Home Team to Win Either Half", "Home"),
            result)["outcome"], "W")

    def test_win_both_halves_side_outcome(self):
        # The same parser branch settles Win Both Halves, so the
        # same side spelling must grade there too. Home wins the
        # first half 1-0 and the second half 1-0.
        self.assertEqual(grading.grade_goat_pick(
            _pick("Home Win Both Halves", "Home"),
            _res(2, 0, 1, 0))["outcome"], "W")
        # Winning only the first half loses Win Both Halves.
        self.assertEqual(grading.grade_goat_pick(
            _pick("Home Win Both Halves", "Home"),
            _res(1, 1, 1, 0))["outcome"], "L")

    def test_unproven_shapes_still_refuse(self):
        result = _res(1, 1, 0, 1)
        for market, outcome in (
                # The outcome names the opposite side to the market,
                # so the proposition is contradictory.
                ("Home Win Either Half", "Away"),
                ("Away Win Either Half", "Home"),
                # The market names no side, so a side outcome alone
                # does not prove which proposition was booked.
                ("Win Either Half", "Home"),
                ("Win Either Half", "Yes"),
                # Any other outcome word stays unparseable.
                ("Home Win Either Half", "Maybe"),
                ("Home Win Either Half", "Draw")):
            with self.subTest(market=market, outcome=outcome):
                got = grading.grade_goat_pick(
                    _pick(market, outcome), result)
                self.assertEqual(got["outcome"], "not_gradeable")
                self.assertIn("unparseable win-halves", got["reason"])

    def test_preflight_resolves_side_outcome_and_still_blocks(self):
        # The repaired shape must resolve as gradeable through the
        # lane 115 preflight, while the contradictory opposite side
        # shape must still block booking as a malformed record.
        # That pair proves the repair widened one proven spelling
        # and did not weaken the preflight.
        def verdict(market, outcome):
            return {"eventId": "sr:match:118", "verdict": "SELECTION",
                    "arbiter_final": True, "market": market,
                    "market_family": "halves", "outcome": outcome,
                    "specifier": "", "odds": 1.50}

        report = grading_preflight.assess_board(
            verdicts=[verdict("Home Win Either Half", "Home")])
        self.assertEqual(report["counts"]["gradeable"], 1)
        self.assertTrue(report["booking_allowed_by_grading"])

        report = grading_preflight.assess_board(
            verdicts=[verdict("Home Win Either Half", "Away")])
        self.assertEqual(
            report["counts"]["malformed_hard_incidents"], 1)
        self.assertFalse(report["booking_allowed_by_grading"])


if __name__ == "__main__":
    unittest.main()
