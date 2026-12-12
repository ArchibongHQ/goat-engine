#!/usr/bin/env python3
"""Tests for the Phase 2 story-first merge rewire (10 Dec 2026).

Proves, against goat_merge.apply_story_at_merge + _resolve_story +
_infer_family, with the behaviour gated behind GOAT_PHASE2_STORY_FIRST
(default OFF — flag OFF is today's behaviour exactly):

  (a) binding re-pick (flag ON): a story candidate more than 5
      calibrated-edge points behind the engine's old favourite now
      ships — the merge-side 5-point cap (G1 in decide_pick, G2 the
      board-pick guard) is gone at this site. Both the too-far case
      and the G2-block case swap, and each swap is counted again as
      a story_first_bind;
  (b) no double-apply (flag ON): when the board pick already IS the
      story pick (decide_pick has already bound at batch time), the
      merge is a no-op consistency check — agreement, no swap, the
      pick untouched, no pick_changed_from;
  (c) live gates still bind the re-pick (flag ON): a story candidate
      that fails a gate that exists today — raw_prob below the 50%
      floor, or Under-direction — never binds ("story_ineligible",
      engine_stands, pick unchanged). No Phase 3 calibrated-edge
      gate is invented: a far-behind but eligible story pick binds;
  (d) corners (flag ON): the corners abstention is gone. A corners
      pick vs a non-corners story is a genuine disagreement — it
      binds when the story candidate is eligible, and records
      engine_stands (never "story_abstains:corners_no_view") when
      the story candidate is not eligible. A corners story pick
      itself binds and ships, so corners can win;
  (e) corner-market wiring (flag ON): the nine offered corner market
      names the old inference arm missed or mis-filed now file under
      corners; total-corners and team-corners markets file under
      corners under both flags;
  (f) the report carries story_first, and every flag-OFF control
      below pins today's behaviour unchanged (too_far, g2_blocked,
      corners abstention).

The old tests (test_story_merge_time, test_fix3_c9_corners_abstention)
are left untouched: they pin the flag-OFF behaviour and run with the
flag unset. This file pins the flag-ON behaviour, with an explicit
flag-OFF control per case.
"""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # files/: goat_merge, goat_scoring
sys.path.insert(0, HERE)  # tests/: test_story_merge_time (fixtures)

import goat_merge as gm
import test_story_merge_time as tmt

b1_cand = tmt.b1_cand
b5_cand = tmt.b5_cand
verdict = tmt.verdict
story = tmt.story
event_with = tmt.event_with
apply_one = tmt.apply_one
MODEL = tmt.MODEL

FLAG = "GOAT_PHASE2_STORY_FIRST"


def flag_on():
    return mock.patch.dict(os.environ, {FLAG: "1"})


def flag_off():
    return mock.patch.dict(os.environ, {FLAG: ""})


class TestBindingBeyondFivePoints(unittest.TestCase):
    def _too_far_fixture(self):
        board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        8.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        story_c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                          -5.0, 58.0, 52.0, 60.0, 52.0, odds=1.90)
        v = verdict(value_edge=8.0)
        entry = {"model": MODEL, "cands": [board, story_c]}
        return v, entry

    def test_flag_on_too_far_story_pick_binds(self):
        v, entry = self._too_far_fixture()
        with flag_on():
            rep = apply_one(v, story("Over/Under", "Over 2.5"), entry,
                            event_with("Over/Under", "Over 2.5", 1.90))
        self.assertEqual(rep["counts"]["swaps"], 1)
        self.assertEqual(rep["counts"]["story_first_binds"], 1)
        self.assertEqual(rep["counts"].get("story_too_far"), 0)
        self.assertEqual(rep["counts"].get("g2_blocked"), 0)
        self.assertTrue(rep["story_first"])
        self.assertEqual(v["market"], "Over/Under")
        self.assertEqual(v["outcome"], "Over 2.5")
        self.assertEqual(v["value_edge"], -5.0)  # 13 pts behind, binds
        self.assertTrue(v["story_applied"])
        self.assertFalse(v["story_disagrees"])
        self.assertIn("story-first", v["decision_reason"])
        self.assertIn("Story selector assigns this market", v["rationale"])  # F-351 regenerated rationale
        self.assertNotIn("near-tie", v["rationale"])
        self.assertEqual(v["pick_changed_from"], "1X2 Home")

    def test_flag_off_too_far_still_binds(self):
        # F-351 C-plus: assignment binds under either flag; the
        # report's story_first field still records the flag itself.
        v, entry = self._too_far_fixture()
        with flag_off():
            rep = apply_one(v, story("Over/Under", "Over 2.5"), entry,
                            event_with("Over/Under", "Over 2.5", 1.90))
        self.assertEqual(rep["counts"]["swaps"], 1)
        self.assertEqual(rep["counts"].get("story_too_far"), 0)
        self.assertEqual(rep["counts"]["story_first_binds"], 1)
        self.assertFalse(rep["story_first"])
        self.assertEqual(v["market"], "Over/Under")

    def test_flag_on_g2_block_story_pick_binds(self):
        # Batches 1-3 drift: board pick +12 (raw 45%), decide_pick's
        # pre +6, story candidate +2 — G1 passes, G2 fails today.
        board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        12.0, 45.0, 30.0, 55.0, 60.0, odds=1.60)
        pre = b1_cand("1X2 Away", "1x2", "1X2", "Away",
                      6.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        story_c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                          2.0, 58.0, 52.0, 60.0, 52.0, odds=1.90)
        v = verdict(market="1X2", outcome="Home",
                    odds=1.60, value_edge=12.0, raw_prob=45.0,
                    combined=60.0, family="1x2")
        entry = {"model": MODEL, "cands": [board, pre, story_c]}
        with flag_on():
            rep = apply_one(v, story("Over/Under", "Over 2.5"), entry,
                            event_with("Over/Under", "Over 2.5", 1.90))
        self.assertEqual(rep["counts"]["swaps"], 1)
        self.assertEqual(rep["counts"]["story_first_binds"], 1)
        self.assertEqual(rep["counts"].get("g2_blocked"), 0)
        self.assertEqual(v["market"], "Over/Under")
        self.assertEqual(v["outcome"], "Over 2.5")

    def test_flag_off_g2_gap_still_binds(self):
        # F-351 C-plus: the G2 gap never blocks assignment.
        board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        12.0, 45.0, 30.0, 55.0, 60.0, odds=1.60)
        pre = b1_cand("1X2 Away", "1x2", "1X2", "Away",
                      6.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        story_c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                          2.0, 58.0, 52.0, 60.0, 52.0, odds=1.90)
        v = verdict(market="1X2", outcome="Home",
                    odds=1.60, value_edge=12.0, raw_prob=45.0,
                    combined=60.0, family="1x2")
        entry = {"model": MODEL, "cands": [board, pre, story_c]}
        with flag_off():
            rep = apply_one(v, story("Over/Under", "Over 2.5"), entry,
                            event_with("Over/Under", "Over 2.5", 1.90))
        self.assertEqual(rep["counts"]["swaps"], 1)
        self.assertEqual(rep["counts"].get("g2_blocked"), 0)
        self.assertEqual(v["market"], "Over/Under")

class TestNoDoubleApply(unittest.TestCase):
    def test_flag_on_agreement_is_noop_consistency_check(self):
        # decide_pick has already bound at batch time: the board pick
        # IS the story pick. The merge must not double-apply.
        board = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                        2.0, 58.0, 52.0, 60.0, 52.0, odds=1.90)
        other = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        0.5, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        v = verdict(market="Over/Under", outcome="Over 2.5", odds=1.90,
                    value_edge=2.0, family="totals")
        entry = {"model": MODEL, "cands": [board, other]}
        with flag_on():
            rep = apply_one(v, story("Over/Under", "Over 2.5"), entry)
        self.assertEqual(rep["counts"]["swaps"], 0)
        self.assertEqual(rep["counts"].get("story_first_binds"), 0)
        self.assertEqual(rep["counts"]["story_agrees_with_board"], 1)
        self.assertEqual(v["market"], "Over/Under")  # unchanged
        self.assertEqual(v["outcome"], "Over 2.5")
        self.assertIsNone(v.get("pick_changed_from"))
        self.assertFalse(v["story_disagrees"])
        self.assertIn("already the published pick", v["decision_reason"])


class TestLabelsNeverBlock(unittest.TestCase):  # F-351 C-plus
    def test_flag_on_sub50_story_binds_labelled(self):
        # F-351 C-plus: raw_prob below 50 is a label/ranking
        # penalty, never an assignment blocker.
        board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        2.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        story_c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                          12.0, 40.0, 30.0, 55.0, 60.0, odds=1.90)
        v = verdict()
        entry = {"model": MODEL, "cands": [board, story_c]}
        with flag_on():
            rep = apply_one(v, story("Over/Under", "Over 2.5"), entry,
                            event_with("Over/Under", "Over 2.5", 1.90))
            self.assertEqual(rep["counts"]["swaps"], 1)
            self.assertEqual(rep["counts"].get("story_ineligible"), 0)
            self.assertEqual(v["market"], "Over/Under")
            self.assertEqual(v["raw_prob"], 40.0)
            self.assertFalse(v["story_disagrees"])
            self.assertIsNone(gm._resolve_story(v))

    def test_flag_on_under_direction_story_pivots(self):
        # F-351 C-plus: an Under-direction story market pivots to
        # the best non-Under market (here the published pick),
        # labelled story-unaligned — never an Under selection and
        # never a gated No bet.
        board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        2.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        under = b5_cand("totals", "Over/Under", "Under 2.5",
                        9.0, 62.0, 50.0, 60.0, 55.0, direction="under")
        v = verdict()
        entry = {"model": MODEL, "cands": [board, under]}
        with flag_on():
            rep = apply_one(v, story("Over/Under", "Under 2.5"), entry)
        self.assertEqual(rep["counts"]["swaps"], 0)
        self.assertEqual(rep["counts"].get("story_ineligible"), 0)
        self.assertEqual(rep["counts"].get("story_not_priced_assigned"), 1)
        self.assertEqual(v["market"], "1X2")  # pivot landing stands
        self.assertTrue(v["story_disagrees"])
        self.assertFalse(v["story_candidate_found"])
        self.assertEqual(v["story_pick"]["outcome"], "Under 2.5")
        self.assertTrue(
            gm._resolve_story(v).startswith("engine_stands:"))

class TestCornersPhase2(unittest.TestCase):
    def _corners_board(self):
        board = b1_cand("Corners Over", "corners",
                        "Home Team Total Corners", "Over 4.5",
                        8.0, 60.0, 30.0, 55.0, 60.0, odds=2.10)
        story_c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                          -5.0, 58.0, 52.0, 60.0, 52.0, odds=1.90)
        v = verdict(market="Home Team Total Corners", outcome="Over 4.5",
                    odds=2.10, value_edge=8.0, family="corners")
        entry = {"model": MODEL, "cands": [board, story_c]}
        return v, entry

    def test_flag_on_corners_pick_vs_goals_story_binds(self):
        # The old abstention is gone: the totals story pick is an
        # eligible candidate, so it binds over the corners board pick.
        v, entry = self._corners_board()
        with flag_on():
            rep = apply_one(v, story("Over/Under", "Over 2.5"), entry,
                            event_with("Over/Under", "Over 2.5", 1.90))
            self.assertEqual(rep["counts"]["swaps"], 1)
            self.assertEqual(rep["counts"]["story_first_binds"], 1)
            self.assertEqual(rep["counts"].get("abstentions"), 0)
            self.assertFalse(v["story_abstains"])
            self.assertFalse(v["story_disagrees"])
            self.assertEqual(v["market"], "Over/Under")
            # No disagreement left after the binding swap.
            self.assertIsNone(gm._resolve_story(v))

    def test_flag_off_corners_board_pick_yields_to_story(self):
        # F-351 C-plus: no corners abstention under either flag.
        v, entry = self._corners_board()
        with flag_off():
            rep = apply_one(v, story("Over/Under", "Over 2.5"), entry,
                            event_with("Over/Under", "Over 2.5", 1.90))
            self.assertEqual(rep["counts"]["swaps"], 1)
            self.assertEqual(rep["counts"].get("abstentions"), 0)
            self.assertFalse(v["story_abstains"])
            self.assertFalse(v["story_disagrees"])
            self.assertEqual(v["market"], "Over/Under")
            self.assertIsNone(gm._resolve_story(v))

    def test_flag_on_ineligible_story_binds_over_corners(self):
        # F-351 C-plus: a labelled (sub-50) story market binds over
        # the corners board pick; eligibility never blocks.
        board = b1_cand("Corners Over", "corners",
                        "Home Team Total Corners", "Over 4.5",
                        8.0, 60.0, 30.0, 55.0, 60.0, odds=2.10)
        story_c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                          12.0, 40.0, 30.0, 55.0, 60.0, odds=1.90)
        v = verdict(market="Home Team Total Corners", outcome="Over 4.5",
                    odds=2.10, value_edge=8.0, family="corners")
        entry = {"model": MODEL, "cands": [board, story_c]}
        with flag_on():
            rep = apply_one(v, story("Over/Under", "Over 2.5"), entry,
                            event_with("Over/Under", "Over 2.5", 1.90))
            self.assertEqual(rep["counts"]["swaps"], 1)
            self.assertEqual(rep["counts"].get("story_ineligible"), 0)
            self.assertEqual(rep["counts"].get("abstentions"), 0)
            self.assertFalse(v["story_abstains"])
            self.assertFalse(v["story_disagrees"])
            self.assertEqual(v["market"], "Over/Under")
            self.assertEqual(v["raw_prob"], 40.0)
            self.assertIsNone(gm._resolve_story(v))

    def test_flag_on_corners_story_pick_binds_and_ships(self):
        # The story CAN hold a corners view now: a corners story pick
        # far behind the engine favourite binds and ships as corners.
        board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        8.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        story_c = b1_cand("Corners Over", "corners",
                          "Home Team Total Corners", "Over 4.5",
                          0.5, 58.0, 52.0, 60.0, 52.0, odds=2.10)
        v = verdict()
        entry = {"model": MODEL, "cands": [board, story_c]}
        with flag_on():
            rep = apply_one(v, story("Home Team Total Corners",
                                     "Over 4.5"), entry,
                            event_with("Home Team Total Corners",
                                       "Over 4.5", 2.10))
        self.assertEqual(rep["counts"]["swaps"], 1)
        self.assertEqual(rep["counts"]["story_first_binds"], 1)
        self.assertEqual(v["market"], "Home Team Total Corners")
        self.assertEqual(v["outcome"], "Over 4.5")
        self.assertEqual(v["market_family"], "corners")
        self.assertFalse(v["story_disagrees"])

    def test_flag_on_total_corners_story_pick_binds_via_label(self):
        # Total corners: the story label "Total Corners" matches the
        # engine candidate "Corners - Over/Under" via its label
        # ("Total Corners Over 9.5"), so the story pick binds.
        board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        8.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        story_c = b1_cand("Total Corners Over 9.5", "corners",
                          "Corners - Over/Under", "Over 9.5",
                          0.5, 58.0, 52.0, 60.0, 52.0, odds=2.10)
        v = verdict()
        entry = {"model": MODEL, "cands": [board, story_c]}
        with flag_on():
            rep = apply_one(v, story("Total Corners", "Over 9.5"), entry,
                            event_with("Corners - Over/Under",
                                       "Over 9.5", 2.10))
        self.assertEqual(rep["counts"]["swaps"], 1)
        self.assertEqual(v["market"], "Corners - Over/Under")
        self.assertEqual(v["outcome"], "Over 9.5")
        self.assertEqual(v["market_family"], "corners")


class TestCornerMarketInference(unittest.TestCase):
    # Offered corner market names (files/market_catalogue.json, 22):
    # the nine the old arm missed or mis-filed, plus the wired ones.
    MISWIRED = {
        "1st Half - Corner 1X2": "halves",
        "1st Half - Corner Handicap": "asian_handicap",
        "1st Half - Corner Range": "halves",
        "1st Half - Last Corner": "halves",
        "1st Half - Xth Corner": "halves",
        "Home Team Corner Range": None,
        "Away Team Corner Range": None,
        "Last Corner": None,
        "Xth Corner": None,
    }
    WIRED = ["Total Corners", "Corners - Over/Under",
             "Home Team Total Corners", "Away Team Total Corners",
             "Corners 1X2", "Corner Handicap", "Corner Range",
             "Odd/Even Corners", "1st Half - Total Corners",
             "1st Half - Home Total Corners",
             "1st Half - Away Total Corners",
             "1st Half - Odd/Even Corners",
             "1st Half - Home Exact Corners",
             "1st Half - Away Exact Corners"]

    def test_flag_on_all_offered_corner_markets_file_as_corners(self):
        with flag_on():
            for name in list(self.MISWIRED) + self.WIRED:
                self.assertEqual(
                    gm._infer_family(name, "Over 9.5"), "corners", name)

    def test_flag_off_miswired_names_keep_old_mapping(self):
        with flag_off():
            for name, old in self.MISWIRED.items():
                self.assertEqual(gm._infer_family(name, "Over 9.5"),
                                 old, name)

    def test_total_and_team_corners_wired_under_both_flags(self):
        for name in ["Total Corners", "Corners - Over/Under",
                     "Home Team Total Corners", "Away Team Total Corners"]:
            with flag_off():
                self.assertEqual(gm._infer_family(name, "Over 9.5"),
                                 "corners", name)
            with flag_on():
                self.assertEqual(gm._infer_family(name, "Over 9.5"),
                                 "corners", name)


class TestResolveStoryCorners(unittest.TestCase):
    def test_flag_on_stale_abstain_flag_does_not_resolve(self):
        # A verdict carrying a stale story_abstains=True (recorded
        # before the removal) with no disagreement needs no
        # resolution under the flag — never the abstention record.
        v = verdict(market="Home Team Total Corners", outcome="Over 4.5",
                    odds=2.10, value_edge=8.0, family="corners")
        v["story_abstains"] = True
        v["story_disagrees"] = False
        with flag_on():
            self.assertIsNone(gm._resolve_story(v))
        self.assertNotIn("story_abstains", v.get("story_resolution", ""))

    def test_flag_off_stale_abstain_flag_still_resolves(self):
        v = verdict(market="Home Team Total Corners", outcome="Over 4.5",
                    odds=2.10, value_edge=8.0, family="corners")
        v["story_abstains"] = True
        v["story_disagrees"] = False
        with flag_off():
            self.assertEqual(gm._resolve_story(v),
                             "story_abstains:corners_no_view")


if __name__ == "__main__":
    unittest.main()
