#!/usr/bin/env python3
"""Tests for merge_main.is_under_direction on the Excluded Goals family.

Before this fix the gate returned False for the whole
excluded_number_of_goals family, so an Under-direction 'N+' outcome
(wins when the total is below N — P(win) = P(goals < N)) would have
passed the merge gate. Candidate-level exclusion
(book_excluded_prob returns None for 'N+') means no pick can carry
one today; this pins the gate as defence in depth.

Run from the files dir:
  python3 -m unittest tests.test_merge_main_under_direction -v
"""

import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_STAGING = os.path.dirname(_HERE)
if _STAGING not in sys.path:
    sys.path.insert(0, _STAGING)


def _staged_module(name, filename):
    # Load the STAGED module by file path: a plain import can resolve
    # to the live pipeline dir (test_goat_scoring_v4 inserts it at
    # sys.path[0]), which does not carry this fix yet.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(_STAGING, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


is_under_direction = _staged_module(
    "merge_main_staged", "merge_main.py").is_under_direction


def _v(family, market, outcome):
    return {"market_family": family, "market": market, "outcome": outcome}


class ExcludedGoalsDirectionTests(unittest.TestCase):
    def test_n_plus_is_under_direction(self):
        # '5+' wins when the total is <= 4; '3+' when <= 2.
        for outcome in ("5+", "3+", "4+"):
            self.assertTrue(
                is_under_direction(_v("excluded_number_of_goals",
                                      "Excluded Goals", outcome)),
                outcome)

    def test_plain_n_is_not_under_direction(self):
        # 'N' wins when the total is anything but N, including high
        # totals — not a low-goals outcome.
        for outcome in ("0", "1", "2", "3", "4", "5"):
            self.assertFalse(
                is_under_direction(_v("excluded_number_of_goals",
                                      "Excluded Goals", outcome)),
                outcome)

    def test_variant_markets_share_the_rule(self):
        # Home / Away / 1st Half variants carry the same outcomes.
        for market in ("Excluded Goals - Home", "Excluded Goals - Away",
                       "Excluded Goals - 1st Half",
                       "Excluded Number of Goals - Home"):
            self.assertTrue(
                is_under_direction(_v("excluded_number_of_goals",
                                      market, "5+")), market)
            self.assertFalse(
                is_under_direction(_v("excluded_number_of_goals",
                                      market, "2")), market)


class RegressionPinsTests(unittest.TestCase):
    def test_other_families_unchanged(self):
        self.assertTrue(is_under_direction(
            _v("totals", "Over/Under", "Under 2.5")))
        self.assertFalse(is_under_direction(
            _v("totals", "Over/Under", "Over 2.5")))
        self.assertTrue(is_under_direction(
            _v("btts", "GG/NG", "No")))
        self.assertFalse(is_under_direction(
            _v("btts", "GG/NG", "Yes")))
        self.assertTrue(is_under_direction(
            _v("goal_bounds", "Goal Bounds", "0-1")))
        self.assertFalse(is_under_direction(
            _v("goal_bounds", "Goal Bounds", "1-3")))
        self.assertFalse(is_under_direction(
            _v("corners", "Total Corners", "Over 4.5")))
        self.assertFalse(is_under_direction(
            _v("1x2", "1X2", "Home")))
        self.assertFalse(is_under_direction(
            _v("double_chance", "Double Chance", "Home or Draw")))


if __name__ == "__main__":
    unittest.main()
