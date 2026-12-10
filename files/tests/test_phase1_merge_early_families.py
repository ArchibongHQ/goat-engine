#!/usr/bin/env python3
"""Phase 1: the live-path family registers track the 22-key register.

Two registers outside the drivers still pinned the old cut list, and
both sit on the live path:

- merge_early.FAMILIES (22 keys, order matches build_early_analysis):
  the early-pass merge asserts evaluated_families keys == FAMILIES
  exactly, and stage_early_board reuses the same list (FAMILIES =
  ME.FAMILIES) for its contract assertions. A stale list crashes the
  early pass on Phase 1 output.
- slip_builder.CUT_FAMILIES (default): whitelist_check vetoes any leg
  whose family is cut. A stale default would veto asian_totals legs at
  slip time even though the register, the drivers and the merge all
  treat it as selectable.

Run: python3 -m unittest tests.test_phase1_merge_early_families (from files/)
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import merge_early
import slip_builder
import stage_early_board

TWENTY_TWO = ["1x2", "double_chance", "draw_no_bet", "asian_handicap",
              "handicap_3way", "totals", "team_totals", "btts",
              "both_halves", "halves", "result_and_totals",
              "goal_bounds", "to_qualify", "corners",
              "second_half_goals", "excluded_number_of_goals",
              "asian_totals", "anytime_goalscorer",
              "shots_on_target", "draw_or_btts", "clean_sheet",
              "cards_shots_fouls_offsides"]


def _verdict(family):
    ef = {k: {"selected": k == family, "reason": "r",
              "combined_score": 60.0 if k == family else 40.0}
          for k in TWENTY_TWO}
    return {"eventId": "sr:match:1", "home": "A", "away": "B",
            "market": "X", "market_family": family,
            "evaluated_families": ef}


class TestMergeEarlyFamilies(unittest.TestCase):
    def test_families_is_the_22_key_register(self):
        self.assertEqual(merge_early.FAMILIES, TWENTY_TWO)

    def test_stage_early_board_reuses_the_same_list(self):
        self.assertEqual(stage_early_board.FAMILIES, TWENTY_TWO)

    def test_leg_family_reads_a_phase1_selected_family(self):
        self.assertEqual(
            merge_early.leg_family(_verdict("shots_on_target")),
            "shots_on_target")
        self.assertEqual(
            merge_early.leg_family(_verdict("asian_totals")),
            "asian_totals")
        self.assertEqual(
            merge_early.leg_family(_verdict("draw_or_btts")),
            "draw_or_btts")

    def test_merge_assertion_shape_passes_on_22_key_verdicts(self):
        v = _verdict("shots_on_target")
        self.assertEqual(
            list((v.get("evaluated_families") or {}).keys()),
            merge_early.FAMILIES)


class TestSlipBuilderCutDefault(unittest.TestCase):
    def test_default_cut_is_cards_only(self):
        self.assertEqual(slip_builder.CUT_FAMILIES,
                         frozenset(("cards_shots_fouls_offsides",)))

    def test_asian_totals_leg_is_no_longer_vetoed(self):
        ok, reason = slip_builder.whitelist_check(
            {"market_family": "asian_totals", "market": "Asian Total",
             "outcome": "Over 2.5"})
        self.assertTrue(ok, reason)

    def test_cards_leg_is_still_vetoed(self):
        ok, reason = slip_builder.whitelist_check(
            {"market_family": "cards_shots_fouls_offsides",
             "market": "Total Cards", "outcome": "Over 2.5"})
        self.assertFalse(ok)
        self.assertEqual(reason, "cut_family:cards_shots_fouls_offsides")

    def test_config_still_overrides_the_default(self):
        cfg = {"global": {"eligibility": {
            "cut_families": ["asian_totals"]}}}
        self.assertEqual(slip_builder._cut_families_of(cfg),
                         frozenset(("asian_totals",)))


if __name__ == "__main__":
    unittest.main()
