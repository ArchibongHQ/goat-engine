#!/usr/bin/env python3
"""Targeted tests: fix round 3 follow-ups F1/F2/F3 (5 Dec 2026).

F1 — batch-6 pick-level implied_prob is recorded as a PERCENT (x100),
  matching batches 4/5 and every best_line record. The old fraction
  recording (0.41-0.83) was misread as percents by the old
  recorded_calibrated_edge consumer (errors up to +83pts); the
  consumer was fixed round 3 to tolerate both scales (_implied_pct),
  and this fix makes the recording uniform. No test pins the fraction
  recording: test_goal_verifier_evidence pins a fraction only on the
  2 Dec MORNING board (a static historical file, untouched here),
  and test_fix3_c1 pins the consumer tolerating both scales.
F2 — stale comment in goal_verifier_evidence.py: recorded_calibrated_
  edge no longer recomputes with "discount = raw_prob - confidence"
  for DC/DNB/AH (Slice A rewrite, goat_scoring.py:491-560). Comment-
  only fix, pinned by source text (tree precedent: review F10/F11/F12).
F3 — decide_pick() story-abstention flag: a corners pick vs a
  non-corners story market abstains (story_abstains=True,
  story_disagrees=False) instead of disagreeing; the merge records
  story_resolution from the flag, with family inference kept only as
  the fallback for verdicts recorded before the flag existed.

Run: python3 -m unittest tests.test_fix3_f1f2f3 -v (from impl/staging)
Stdlib only; synthetic verdicts throughout, except the proof-3 data
test, which reads the read-only proof-rerun3 files when present and
skips otherwise — no live files, no booking.
"""
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
IMPL = os.path.dirname(STAGE)
sys.path.insert(0, STAGE)

import goat_merge  # noqa: E402
import goat_scoring as gs  # noqa: E402

ABSTAIN = "story_abstains:corners_no_view"


def _read(name):
    # Phase 5: the verifier files moved into engine/.
    path = os.path.join(STAGE, "engine", name) \
        if name.startswith(("goal_verifier", "goat_verifier")) \
        else os.path.join(STAGE, name)
    with open(path) as f:
        return f.read()


def _cand(edge, raw_prob, market="Over/Under", outcome="Over 2.5",
          eligible=True, label=None):
    return {"edge": edge, "raw_prob": raw_prob, "eligible": eligible,
            "market": market, "outcome": outcome,
            "label": label or ("%s %s" % (market, outcome))}


CORNERS = ("Away Team Total Corners", "Over 3.5")
CORNERS_PICK = _cand(2.6, 63.0, *CORNERS)
GG_STORY = {"market": "GG/NG", "outcome": "Yes"}
CORNERS_STORY = {"market": "Away Team Total Corners", "outcome": "Over 4.5"}


# ---------------------------------------------------------------- F1
class TestF1Batch6ImpliedPercent(unittest.TestCase):
    def test_pick_recording_is_percent(self):
        src = _read("analyze_batch6.py")
        self.assertIn("'implied_prob': round(pick['imp'] * 100, 1)", src)

    def test_no_fraction_recording_remains(self):
        src = _read("analyze_batch6.py")
        self.assertNotIn("round(pick['imp'], 4)", src)

    def test_best_line_already_percent_untouched(self):
        # The best_line record was already percent (line 239); the
        # pick record now matches it.
        src = _read("analyze_batch6.py")
        self.assertIn('"implied_prob": round(c["imp"] * 100, 1)', src)


# ---------------------------------------------------------------- F2
class TestF2StaleDiscountComment(unittest.TestCase):
    def test_old_formula_claim_is_gone(self):
        src = _read("goal_verifier_evidence.py")
        self.assertNotIn("discount = raw_prob - confidence", src)

    def test_new_per_family_wording_present(self):
        src = _read("goal_verifier_evidence.py")
        self.assertIn("P(win) = raw_prob/100 x (1 - p_draw)", src)
        self.assertIn("band_gap(implied)", src)
        self.assertIn("AH returns None from recorded_calibrated_edge", src)


# ---------------------------------------------------------------- F3
class TestF3DecidePickAbstains(unittest.TestCase):
    def test_corners_pick_vs_non_corners_story_abstains(self):
        # Phase 2 (10 Dec 2026): the corners abstention is flag-gated.
        # OFF pins the old behaviour (abstain); ON the story pick
        # binds (no abstention, no cap).
        _prev = os.environ.get("GOAT_PHASE2_STORY_FIRST")
        try:
            os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            cands = [CORNERS_PICK,
                     _cand(-13.0, 70.0, "GG/NG", "Yes")]
            d = gs.decide_pick(cands, GG_STORY)
            self.assertIs(d["pick"], cands[0])
            self.assertTrue(d["story_abstains"])
            self.assertFalse(d["story_disagrees"])
            self.assertFalse(d["story_applied"])
            os.environ["GOAT_PHASE2_STORY_FIRST"] = "1"
            d = gs.decide_pick(cands, GG_STORY)
            self.assertEqual(d["pick"]["market"], "GG/NG")
            self.assertEqual(d["pick"]["outcome"], "Yes")
            self.assertFalse(d["story_abstains"])
            self.assertFalse(d["story_disagrees"])
            self.assertTrue(d["story_applied"])
        finally:
            if _prev is None:
                os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            else:
                os.environ["GOAT_PHASE2_STORY_FIRST"] = _prev

    def test_corners_pick_vs_corners_story_disagrees(self):
        # Story corners candidate too far behind to win the near-tie,
        # so the pick stands and the disagreement is genuine — flag
        # OFF. Flag ON the cap is gone and the story pick binds.
        _prev = os.environ.get("GOAT_PHASE2_STORY_FIRST")
        try:
            os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            cands = [CORNERS_PICK,
                     _cand(-20.0, 60.0, "Away Team Total Corners", "Over 4.5")]
            d = gs.decide_pick(cands, CORNERS_STORY)
            self.assertFalse(d["story_abstains"])
            self.assertTrue(d["story_disagrees"])
            self.assertFalse(d["story_applied"])
            os.environ["GOAT_PHASE2_STORY_FIRST"] = "1"
            d = gs.decide_pick(cands, CORNERS_STORY)
            self.assertEqual(d["pick"]["market"],
                             "Away Team Total Corners")
            self.assertEqual(d["pick"]["outcome"], "Over 4.5")
            self.assertFalse(d["story_abstains"])
            self.assertFalse(d["story_disagrees"])
            self.assertTrue(d["story_applied"])
        finally:
            if _prev is None:
                os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            else:
                os.environ["GOAT_PHASE2_STORY_FIRST"] = _prev

    def test_non_corners_pick_unaffected(self):
        cands = [_cand(4.0, 60.0, "Over/Under", "Over 2.5"),
                 _cand(8.0, 70.0, "1X2 & Over/Under", "Draw & Over 4.5")]
        story = {"market": "Over/Under", "outcome": "Over 2.5"}
        d = gs.decide_pick(cands, story)
        self.assertFalse(d["story_abstains"])
        self.assertTrue(d["story_applied"])
        self.assertFalse(d["story_disagrees"])

    def test_no_story_verdict_is_all_false(self):
        d = gs.decide_pick([CORNERS_PICK], None)
        self.assertFalse(d["story_abstains"])
        self.assertFalse(d["story_disagrees"])
        self.assertFalse(d["story_applied"])

    def test_empty_candidates_carry_the_flag(self):
        d = gs.decide_pick([])
        self.assertIn("story_abstains", d)
        self.assertFalse(d["story_abstains"])


class TestF3FinalStoryFlagsAbstains(unittest.TestCase):
    def test_corners_final_pick_abstains(self):
        # Phase 2 (10 Dec 2026): flag OFF pins the abstention; flag
        # ON it is gone, so the corners pick vs a non-corners story
        # market is a genuine disagreement.
        _prev = os.environ.get("GOAT_PHASE2_STORY_FIRST")
        try:
            os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            applied, disagrees, abstains = gs.final_story_flags(
                CORNERS_PICK, GG_STORY, story_applied_before=False,
                pivoted=False)
            self.assertFalse(applied)
            self.assertFalse(disagrees)
            self.assertTrue(abstains)
            os.environ["GOAT_PHASE2_STORY_FIRST"] = "1"
            applied, disagrees, abstains = gs.final_story_flags(
                CORNERS_PICK, GG_STORY, story_applied_before=False,
                pivoted=False)
            self.assertFalse(applied)
            self.assertTrue(disagrees)
            self.assertFalse(abstains)
        finally:
            if _prev is None:
                os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            else:
                os.environ["GOAT_PHASE2_STORY_FIRST"] = _prev

    def test_corners_abstention_survives_a_pivot(self):
        # The pivot replaced the pick but the FINAL pick is still
        # corners vs a non-corners story market: still an abstention
        # — flag OFF. Flag ON the abstention is gone (see above).
        _prev = os.environ.get("GOAT_PHASE2_STORY_FIRST")
        try:
            os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            applied, disagrees, abstains = gs.final_story_flags(
                CORNERS_PICK, GG_STORY, story_applied_before=True,
                pivoted=True)
            self.assertFalse(applied)
            self.assertFalse(disagrees)
            self.assertTrue(abstains)
            os.environ["GOAT_PHASE2_STORY_FIRST"] = "1"
            applied, disagrees, abstains = gs.final_story_flags(
                CORNERS_PICK, GG_STORY, story_applied_before=True,
                pivoted=True)
            self.assertFalse(applied)
            self.assertTrue(disagrees)
            self.assertFalse(abstains)
        finally:
            if _prev is None:
                os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            else:
                os.environ["GOAT_PHASE2_STORY_FIRST"] = _prev

    def test_corners_vs_corners_is_genuine_disagreement(self):
        applied, disagrees, abstains = gs.final_story_flags(
            CORNERS_PICK, CORNERS_STORY, story_applied_before=False,
            pivoted=False)
        self.assertFalse(applied)
        self.assertTrue(disagrees)
        self.assertFalse(abstains)

    def test_non_corners_pick_unaffected(self):
        pick = _cand(2.0, 60.0, "Over/Under", "Over 2.5")
        story = {"market": "Over/Under", "outcome": "Over 2.5"}
        applied, disagrees, abstains = gs.final_story_flags(
            pick, story, story_applied_before=True, pivoted=False)
        self.assertTrue(applied)
        self.assertFalse(disagrees)
        self.assertFalse(abstains)

    def test_no_story_verdict_is_all_false(self):
        self.assertEqual(
            gs.final_story_flags(CORNERS_PICK, None,
                                 story_applied_before=True, pivoted=True),
            (False, False, False))


class TestF3MergePrefersFlag(unittest.TestCase):
    # Phase 2 (story-first, 10 Dec 2026): the abstention-flag tests
    # below are flag-aware. Flag OFF pins the fix-round-3 behaviour
    # (the story_abstains flag is the authority and records the
    # abstention). Flag ON pins the removal (the flag is ignored; a
    # corners disagreement resolves like any other family's).
    FLAG = "GOAT_PHASE2_STORY_FIRST"

    def _corners(self, **kw):
        v = {"eventId": "sr:match:72723370",
             "market": "Away Team Total Corners", "outcome": "Over 3.5",
             "market_family": "corners", "story_disagrees": False,
             "story_abstains": True}
        v.update(kw)
        return v

    def test_flag_records_abstention_without_disagreement(self):
        with mock.patch.dict(os.environ, {self.FLAG: ""}):
            v = self._corners()
            self.assertEqual(goat_merge._resolve_story(v), ABSTAIN)
            self.assertEqual(v["story_resolution"], ABSTAIN)
        with mock.patch.dict(os.environ, {self.FLAG: "1"}):
            v = self._corners()
            self.assertIsNone(goat_merge._resolve_story(v))
            self.assertNotIn("story_resolution", v)

    def test_flag_wins_over_inconsistent_disagrees(self):
        # By construction the drivers never emit abstains + disagrees
        # together; if one ever arrives, the flag is the authority.
        # Flag ON: the flag is ignored, so the inconsistent pair is a
        # genuine unresolved disagreement like any other family's.
        with mock.patch.dict(os.environ, {self.FLAG: ""}):
            v = self._corners(story_disagrees=True)
            self.assertEqual(goat_merge._resolve_story(v), ABSTAIN)
        with mock.patch.dict(os.environ, {self.FLAG: "1"}):
            v = self._corners(story_disagrees=True)
            self.assertEqual(goat_merge._resolve_story(v), "unresolved")

    def test_flag_never_overwrites_existing_resolution(self):
        v = self._corners(story_resolution="engine_stands:already decided")
        self.assertEqual(goat_merge._resolve_story(v),
                         "engine_stands:already decided")

    def test_no_flag_no_disagreement_is_still_none(self):
        v = self._corners(story_abstains=False)
        self.assertIsNone(goat_merge._resolve_story(v))
        self.assertNotIn("story_resolution", v)

    def test_non_corners_without_flag_still_unresolved(self):
        v = {"eventId": "sr:match:1", "market": "Over/Under",
             "outcome": "Over 2.5", "market_family": "totals",
             "story_disagrees": True, "story_pick": None}
        self.assertEqual(goat_merge._resolve_story(v), "unresolved")


class TestF3DriverPassThrough(unittest.TestCase):
    # Static pins: the abstention flag rides the same pass-through as
    # the other two story flags in all three batch drivers.
    def test_batch4_passes_abstains(self):
        src = _read("analyse_batch4.py")
        self.assertIn(
            "story_applied, story_disagrees, story_abstains = "
            "gs.final_story_flags(", src)
        self.assertIn("story_abstains=story_abstains,", src)

    def test_batch5_passes_abstains(self):
        src = _read("build_batch5.py")
        self.assertIn("_sa, _sd, _sab = gs.final_story_flags(", src)
        self.assertIn("story_abstains=_sab", src)
        self.assertIn('story_abstains=bool(decision["story_abstains"]),',
                      src)

    def test_batch6_passes_abstains(self):
        src = _read("analyze_batch6.py")
        self.assertIn(
            "story_applied, story_disagrees, story_abstains = "
            "gs.final_story_flags(", src)
        self.assertIn("'story_abstains': story_abstains,", src)


# ------------------------------------------------- proof-3 data check
PROOF3 = os.path.join(IMPL, "proof-rerun3")
PROOF3_CORNERS = {
    "sr:match:72796152", "sr:match:72723370", "sr:match:72514030",
    "sr:match:72345614", "sr:match:73093196", "sr:match:71945446",
    "sr:match:72036342",
}


@unittest.skipUnless(
    os.path.isfile(os.path.join(PROOF3, "story_out", "story_verdicts.json")),
    "proof-rerun3 story output not present")
class TestF3Proof3CornersClassify(unittest.TestCase):
    """Recompute the story flags from the proof-3 board itself: the 7
    corners picks (PROOF3.md) must abstain, every other pick must be
    unchanged (same story_disagrees as recorded, abstains False)."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(PROOF3, "story_out",
                               "story_verdicts.json")) as f:
            raw = json.load(f)["verdicts"]
        cls.story = {v["eventId"]: v.get("story_verdict", v)
                     for v in raw if "eventId" in v}
        cls.verdicts = []
        for name in ("batch_4.json", "batch_5.json", "batch_6.json"):
            with open(os.path.join(PROOF3, "analysis_results",
                                   name)) as f:
                cls.verdicts.extend(json.load(f)["verdicts"])

    def test_seven_corners_abstain_and_nothing_else(self):
        abstaining = set()
        changed_disagrees = []
        for v in self.verdicts:
            if v.get("verdict") != "SELECTION":
                continue
            eid = v["eventId"]
            sv = self.story.get(eid)
            if sv is None:
                continue
            applied, disagrees, abstains = gs.final_story_flags(
                {"market": v["market"], "outcome": v["outcome"],
                 "label": "%s %s" % (v["market"], v["outcome"])},
                sv, story_applied_before=False, pivoted=False)
            if abstains:
                abstaining.add(eid)
            if disagrees != bool(v.get("story_disagrees")):
                changed_disagrees.append(eid)
        self.assertEqual(abstaining, PROOF3_CORNERS)
        # The only disagrees flips are the 7 abstaining corners picks
        # (recorded True, now False because the story abstains).
        self.assertEqual(set(changed_disagrees), PROOF3_CORNERS)


if __name__ == "__main__":
    unittest.main()
