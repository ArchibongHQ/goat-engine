"""Clean sheet must be considered, not evaluated-and-never-chosen.

16 Dec 2026 board: Home/Away Team Clean Sheet offered on 119/120 of
143 fixtures, yet evaluated_families clean_sheet best_line 0/143 and
chosen 0. Root causes pinned here: the D-27 rollout flag defaulted
off so batch drivers never built a candidate, the register called
the family shadow so a selected pick would contradict the ledger,
and doctrine story alignment had no clean_sheet group (and read the
side from the outcome only, where Yes carries no side).
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import doctrine
import goat_scoring as gs
import market_coverage as mc
import market_register as mr


class TestD27FlagDefaultOn(unittest.TestCase):
    def test_unset_is_on(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertTrue(gs.d27_new_markets_enabled())

    def test_explicit_on_values(self):
        for v in ("1", "true", "yes", "on"):
            with mock.patch.dict(os.environ,
                                 {"GOAT_D27_NEW_MARKETS": v}):
                self.assertTrue(gs.d27_new_markets_enabled(), v)

    def test_explicit_off_is_kill_switch(self):
        for v in ("0", "false", "no", "off"):
            with mock.patch.dict(os.environ,
                                 {"GOAT_D27_NEW_MARKETS": v}):
                self.assertFalse(gs.d27_new_markets_enabled(), v)


class TestRegisterSelectable(unittest.TestCase):
    def test_clean_sheet_and_win_to_nil_selectable(self):
        self.assertIn("clean_sheet", mr.SELECTABLE_FAMILIES)
        self.assertIn("win_to_nil", mr.SELECTABLE_FAMILIES)
        self.assertNotIn("clean_sheet", mr.SHADOW_FAMILIES)

    def test_coverage_stage_selectable(self):
        self.assertEqual(mc.FAMILY_REGISTER_STAGE["clean_sheet"],
                         "selectable")
        self.assertIn("clean_sheet", mc.SELECTABLE_FAMILIES)
        self.assertNotIn("clean_sheet", mc.SHADOW_FAMILIES)

    def test_coverage_names_all_priced_shapes(self):
        # Test-change-reason: lane 4420 split win_to_nil out of the
        # clean_sheet coverage row into its own row. Every priced
        # shape is still asserted, under the family that owns it;
        # no name was dropped from coverage.
        names = set(mc.FAMILY_MARKETS["clean_sheet"])
        for n in ("Home Team Clean Sheet", "Away Team Clean Sheet",
                  "Home Or Any Clean Sheet", "Draw Or Any Clean Sheet",
                  "Away Or Any Clean Sheet",
                  "1st Half - Home Clean Sheet",
                  "1st Half - Away Clean Sheet",
                  "2nd Half - Home Clean Sheet",
                  "2nd Half - Away Clean Sheet"):
            self.assertIn(n, names)
        win_to_nil = set(mc.FAMILY_MARKETS["win_to_nil"])
        for n in ("Home Team Win To Nil", "Away Team Win To Nil",
                  "HT Home to Win to Nil Yes/No",
                  "HT Away to Win to Nil Yes/No",
                  "2nd Half Home to Win to Nil Y/N",
                  "2nd Half Away to Win to Nil Y/N"):
            self.assertIn(n, win_to_nil)
            self.assertNotIn(n, names)


class TestStoryAlignment(unittest.TestCase):
    def _verdict(self, market, outcome, family):
        return {"story_pick": {"market": market, "outcome": outcome,
                               "family": family}}

    def test_home_clean_sheet_aligns_home_handicap_story(self):
        cand = {"family": "clean_sheet",
                "market": "Home Team Clean Sheet", "outcome": "Yes"}
        v = self._verdict("Handicap", "Home (-1)", "handicap_3way")
        self.assertTrue(doctrine.story_aligned(cand, v))

    def test_away_clean_sheet_not_aligned_home_story(self):
        cand = {"family": "clean_sheet",
                "market": "Away Team Clean Sheet", "outcome": "Yes"}
        v = self._verdict("Handicap", "Home (-1)", "handicap_3way")
        self.assertFalse(doctrine.story_aligned(cand, v))

    def test_win_to_nil_aligns_same_side_result_story(self):
        cand = {"family": "clean_sheet",
                "market": "Away Team Win To Nil", "outcome": "Yes"}
        v = self._verdict("1X2", "Away", "1x2")
        self.assertTrue(doctrine.story_aligned(cand, v))

    def test_clean_sheet_no_side_never_aligned(self):
        cand = {"family": "clean_sheet",
                "market": "Home Team Clean Sheet", "outcome": "No"}
        v = self._verdict("Handicap", "Home (-1)", "handicap_3way")
        self.assertFalse(doctrine.story_aligned(cand, v))

    def test_clean_sheet_not_aligned_goals_story(self):
        cand = {"family": "clean_sheet",
                "market": "Home Team Clean Sheet", "outcome": "Yes"}
        v = self._verdict("Over/Under", "Over 2.5", "totals")
        self.assertFalse(doctrine.story_aligned(cand, v))


if __name__ == "__main__":
    unittest.main()
