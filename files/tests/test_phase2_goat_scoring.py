#!/usr/bin/env python3
"""Targeted tests: Phase 2 story-first — goat_scoring.py piece
(10 Dec 2026, IMPLEMENTATION-PLAN.md §4).

This piece removes, behind the GOAT_PHASE2_STORY_FIRST env flag
(default OFF), three things from goat_scoring.py only:

  1. the 5-point near-tie cap in decide_pick (cap site 2 of 3 —
     story_selector.py and goat_merge.py are other pieces);
  2. the corner -4 in confidence_from_raw (CORNER_DISCOUNT);
  3. the corners-specific abstention in _story_abstains
     (a corners pick vs a non-corners story market).

Flag OFF = today's behaviour exactly. Flag ON = cap gone, -4 not
applied, corners abstention gone. A missing story verdict still
never crashes and still counts as neither a disagreement nor an
abstention, under either flag (fail-closed for a genuinely absent
story). CORNER_DISCOUNT stays defined: goat_verifier_swap.py reads
gs.CORNER_DISCOUNT in its own re-derivation (Phase 5 territory);
only its APPLICATION here is gated.

The old tests that pin the flag-OFF behaviour are untouched
(test_goat_scoring_v4.test_d_corner_minus4_applies_once,
test_fix_dec5_engine.test_story_more_than_5_behind_loses,
test_fix3_f1f2f3.TestF3DecidePickAbstains) — they still run with
the flag unset and still pass. This file pins the flag-ON
behaviour and the flag-OFF behaviour side by side.

Run: python3 -m unittest tests.test_phase2_goat_scoring -v (from files/)
Stdlib only; synthetic candidates throughout.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
sys.path.insert(0, STAGE)

import goat_scoring as gs  # noqa: E402

FLAG = "GOAT_PHASE2_STORY_FIRST"


def _cand(edge, raw_prob, market="Over/Under", outcome="Over 2.5",
          eligible=True, label=None):
    return {"edge": edge, "raw_prob": raw_prob, "eligible": eligible,
            "market": market, "outcome": outcome,
            "label": label or ("%s %s" % (market, outcome))}


CORNERS_PICK = _cand(2.6, 63.0, "Away Team Total Corners", "Over 3.5")
GG_STORY = {"market": "GG/NG", "outcome": "Yes"}
CORNERS_STORY = {"market": "Away Team Total Corners", "outcome": "Over 4.5"}


class _FlagCase(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.get(FLAG)
        # Pin the interim band map (like test_goat_scoring_v4):
        # band_gap(61.7) = 9, so the corner arithmetic is
        # 70.6 - 9 - 4 = 57.6 flag OFF, 70.6 - 9 = 61.6 flag ON.
        self._saved_f7 = gs.F7_INTERIM_ENABLED
        gs.F7_INTERIM_ENABLED = False
        # Monotone map live by default (14 Dec 2026): pin the step
        # arithmetic under its kill switch.
        self._saved_mono = os.environ.get("GOAT_MONOTONE_BAND_MAP")
        os.environ["GOAT_MONOTONE_BAND_MAP"] = "0"

    def tearDown(self):
        if self._saved is None:
            os.environ.pop(FLAG, None)
        else:
            os.environ[FLAG] = self._saved
        gs.F7_INTERIM_ENABLED = self._saved_f7
        if self._saved_mono is None:
            os.environ.pop("GOAT_MONOTONE_BAND_MAP", None)
        else:
            os.environ["GOAT_MONOTONE_BAND_MAP"] = self._saved_mono

    def flag_off(self):
        os.environ.pop(FLAG, None)

    def flag_on(self):
        os.environ[FLAG] = "1"


class TestPhase2FlagHelper(_FlagCase):
    def test_default_off(self):
        self.flag_off()
        self.assertFalse(gs.phase2_story_first())

    def test_on_values(self):
        for v in ("1", "true", "yes", "True", " YES "):
            os.environ[FLAG] = v
            self.assertTrue(gs.phase2_story_first(), v)

    def test_off_values(self):
        for v in ("0", "false", "no", "", "maybe"):
            os.environ[FLAG] = v
            self.assertFalse(gs.phase2_story_first(), v)


class TestPhase2CapGone(_FlagCase):
    def _board(self):
        story = {"market": "Over/Under", "outcome": "Over 2.5",
                 "confidence": 60, "findings": [], "disagrees": True}
        cands = [_cand(12.0, 60.0, outcome="Over 3.5"),
                 _cand(6.0, 62.0)]  # story market, 6 pts behind
        return cands, story

    def test_flag_off_story_more_than_5_behind_still_binds(self):
        # F-351 C-plus: story assignment binds under either flag;
        # the 5-point cap never blocks assignment (labels rank).
        self.flag_off()
        cands, story = self._board()
        d = gs.decide_pick(cands, story)
        self.assertEqual(d["pick"]["outcome"], "Over 2.5")
        self.assertTrue(d["story_applied"])
        self.assertFalse(d["story_disagrees"])

    def test_flag_on_story_far_behind_wins_outright(self):
        self.flag_on()
        cands, story = self._board()
        d = gs.decide_pick(cands, story)
        self.assertEqual(d["pick"]["outcome"], "Over 2.5")
        self.assertTrue(d["story_applied"])
        self.assertFalse(d["story_disagrees"])
        self.assertIn("story selector assigns", d["reason"])  # F-351

    def test_flag_on_story_20_pts_behind_still_wins(self):
        self.flag_on()
        story = {"market": "Over/Under", "outcome": "Over 2.5",
                 "confidence": 60, "findings": [], "disagrees": True}
        cands = [_cand(25.0, 60.0, outcome="Over 3.5"),
                 _cand(5.0, 62.0)]
        d = gs.decide_pick(cands, story)
        self.assertEqual(d["pick"]["outcome"], "Over 2.5")
        self.assertTrue(d["story_applied"])

    def test_flag_on_ineligible_story_market_binds_labelled(self):
        # F-351 C-plus: eligibility is a label/ranking penalty,
        # never an assignment blocker — the story market binds
        # even when labelled ineligible (sub-50 raw probability).
        self.flag_on()
        story = {"market": "Over/Under", "outcome": "Over 2.5",
                 "confidence": 60, "findings": [], "disagrees": True}
        cands = [_cand(12.0, 60.0, outcome="Over 3.5"),
                 _cand(11.0, 40.0, eligible=False)]
        d = gs.decide_pick(cands, story)
        self.assertEqual(d["pick"]["outcome"], "Over 2.5")
        self.assertTrue(d["story_applied"])
        self.assertFalse(d["story_disagrees"])
        self.assertFalse(d["fallback_used"])


class TestPhase2CornerDiscountGone(_FlagCase):
    def test_flag_off_corner_minus4_applies(self):
        self.flag_off()
        # 70.6 - 9 (band 60-70) - 4 (corners) = 57.6.
        self.assertAlmostEqual(
            gs.confidence_from_raw(70.6, 61.7, corner=True), 57.6,
            places=9)

    def test_flag_on_corner_minus4_not_applied(self):
        self.flag_on()
        # Same inputs, no -4: 70.6 - 9 = 61.6 — identical to the
        # non-corner twin. Corners compete on the same terms.
        self.assertAlmostEqual(
            gs.confidence_from_raw(70.6, 61.7, corner=True), 61.6,
            places=9)
        self.assertAlmostEqual(
            gs.confidence_from_raw(70.6, 61.7, corner=True),
            gs.confidence_from_raw(70.6, 61.7, corner=False),
            places=9)

    def test_flag_on_thin_discount_untouched(self):
        # Only the corner -4 is removed; the thin-data -5 still
        # applies under either flag.
        self.flag_on()
        self.assertAlmostEqual(
            gs.confidence_from_raw(70.6, 61.7, corner=True, thin=True),
            56.6, places=9)

    def test_constant_stays_defined_for_verifier_swap(self):
        # goat_verifier_swap.py reads gs.CORNER_DISCOUNT in its own
        # re-derivation (Phase 5 territory); deleting the constant
        # would break that import. Only its application here is gated.
        self.assertEqual(gs.CORNER_DISCOUNT, 4.0)
        # Phase 5: the verifier files moved into engine/.
        with open(os.path.join(STAGE, "engine",
                               "goat_verifier_swap.py")) as f:
            src = f.read()
        self.assertIn("gs.CORNER_DISCOUNT", src)


class TestPhase2CornersAbstentionGone(_FlagCase):
    def test_flag_off_corners_pick_yields_to_story(self):
        # F-351 C-plus: no corners abstention and no cap under
        # either flag; the story market is assigned.
        self.flag_off()
        gg = _cand(-13.0, 70.0, "GG/NG", "Yes")
        d = gs.decide_pick([CORNERS_PICK, gg], GG_STORY)
        self.assertIs(d["pick"], gg)
        self.assertFalse(d["story_abstains"])
        self.assertFalse(d["story_disagrees"])
        self.assertTrue(d["story_applied"])

    def test_flag_on_ineligible_story_binds_over_corners(self):
        # F-351 C-plus: an ineligible (labelled) story market still
        # binds over the corners candidate; no abstention.
        self.flag_on()
        gg = _cand(-13.0, 40.0, "GG/NG", "Yes", eligible=False)
        d = gs.decide_pick([CORNERS_PICK, gg], GG_STORY)
        self.assertIs(d["pick"], gg)
        self.assertFalse(d["story_abstains"])
        self.assertFalse(d["story_disagrees"])

    def test_flag_on_final_story_flags_agree(self):
        self.flag_on()
        applied, disagrees, abstains = gs.final_story_flags(
            CORNERS_PICK, GG_STORY, story_applied_before=False,
            pivoted=False)
        self.assertFalse(applied)
        self.assertTrue(disagrees)
        self.assertFalse(abstains)

    def test_flag_off_final_story_flags_disagree(self):
        # F-351: corners vs a non-corners story is a truthful
        # disagreement under either flag (no abstention).
        self.flag_off()
        applied, disagrees, abstains = gs.final_story_flags(
            CORNERS_PICK, GG_STORY, story_applied_before=False,
            pivoted=False)
        self.assertFalse(applied)
        self.assertTrue(disagrees)
        self.assertFalse(abstains)

    def test_flag_on_corners_story_binds_labelled(self):
        # F-351 C-plus: the labelled story corners market binds;
        # assignment is never blocked by eligibility/edge labels.
        self.flag_on()
        story_c = _cand(-20.0, 40.0, "Away Team Total Corners",
                        "Over 4.5", eligible=False)
        d = gs.decide_pick([CORNERS_PICK, story_c], CORNERS_STORY)
        self.assertIs(d["pick"], story_c)
        self.assertFalse(d["story_abstains"])
        self.assertFalse(d["story_disagrees"])


class TestPhase2MissingStoryStillFailClosed(_FlagCase):
    def test_no_story_verdict_all_false_flag_off(self):
        self.flag_off()
        d = gs.decide_pick([CORNERS_PICK], None)
        self.assertFalse(d["story_abstains"])
        self.assertFalse(d["story_disagrees"])
        self.assertFalse(d["story_applied"])
        self.assertEqual(
            gs.final_story_flags(CORNERS_PICK, None,
                                 story_applied_before=True, pivoted=True),
            (False, False, False))

    def test_no_story_verdict_all_false_flag_on(self):
        self.flag_on()
        d = gs.decide_pick([CORNERS_PICK], None)
        self.assertFalse(d["story_abstains"])
        self.assertFalse(d["story_disagrees"])
        self.assertFalse(d["story_applied"])
        self.assertEqual(
            gs.final_story_flags(CORNERS_PICK, None,
                                 story_applied_before=True, pivoted=True),
            (False, False, False))

    def test_empty_candidates_carry_the_flag_both_modes(self):
        for on in (False, True):
            if on:
                self.flag_on()
            else:
                self.flag_off()
            d = gs.decide_pick([])
            self.assertIn("story_abstains", d)
            self.assertFalse(d["story_abstains"])
            self.assertFalse(d["story_disagrees"])


if __name__ == "__main__":
    unittest.main()
