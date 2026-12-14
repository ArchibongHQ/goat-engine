#!/usr/bin/env python3
"""F-331 story gate tests."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import goat_scoring as gs  # noqa: E402
import story_gate  # noqa: E402


def cand(market, outcome, edge, raw=60.0):
    return {"market": market, "outcome": outcome, "label": outcome,
            "edge": edge, "raw_prob": raw, "eligible": True}


class DecidePickStoryGate(unittest.TestCase):
    def setUp(self):
        self._old = os.environ.get("GOAT_PHASE3_EDGE_GATE")
        os.environ["GOAT_PHASE3_EDGE_GATE"] = "1"

    def tearDown(self):
        if self._old is None:
            os.environ.pop("GOAT_PHASE3_EDGE_GATE", None)
        else:
            os.environ["GOAT_PHASE3_EDGE_GATE"] = self._old

    def test_story_market_negative_edge_assigned_labelled(self):
        # F-351 C-plus: the story selector assigns its market even
        # at negative edge; negative EV/value labels and
        # penalty-ranks downstream, never gates assignment to a
        # No bet. The positive-edge non-story market does not win.
        cands = [cand("1X2", "Home", 8.0),
                 cand("Both Teams To Score", "Yes", -2.0)]
        story = {"market": "Both Teams To Score", "outcome": "Yes",
                 "story": "goals"}
        d = gs.decide_pick(cands, story)
        self.assertEqual(
            (d["pick"]["market"], d["pick"]["outcome"]),
            ("Both Teams To Score", "Yes"))
        self.assertIsNone(d["no_bet_reason_code"])
        self.assertFalse(d["story_disagrees"])
        self.assertEqual(d["final_edge"], -2.0)

    def test_no_story_market_priced_assigns_best_labelled_unaligned(self):
        # F-351 C-plus: with no story market priced, the best
        # available non-Under market is assigned and the
        # disagreement recorded truthfully (story-unaligned label
        # downstream), never a No bet.
        cands = [cand("1X2", "Home", 8.0),
                 cand("Both Teams To Score", "Yes", -2.0)]
        story = {"market": "Corners", "outcome": "Over 9.5",
                 "story": "corners"}
        d = gs.decide_pick(cands, story)
        self.assertEqual(
            (d["pick"]["market"], d["pick"]["outcome"]),
            ("1X2", "Home"))
        self.assertIsNone(d["no_bet_reason_code"])
        self.assertTrue(d["story_disagrees"])
        self.assertTrue(d["fallback_used"])

    def test_story_aligned_fallthrough_ships(self):
        cands = [cand("1X2", "Home", 9.0),
                 cand("Double Chance", "Home or Draw", 4.0)]
        story = {"market": "Double Chance", "outcome": "Home or Draw",
                 "story": "home"}
        d = gs.decide_pick(cands, story)
        self.assertIsNotNone(d["pick"])
        self.assertEqual(d["pick"]["market"], "Double Chance")
        self.assertFalse(d["story_disagrees"])


class StoryGateViolations(unittest.TestCase):
    def sel(self, **kw):
        v = {"verdict": "SELECTION", "market": "1X2", "outcome": "Home",
             "story_pick": {"market": "1X2", "outcome": "Home"},
             "story_disagrees": False}
        v.update(kw)
        return v

    def test_exact_ok(self):
        self.assertEqual(story_gate.violations(self.sel()), [])

    def test_unaligned_and_untruthful(self):
        v = self.sel(market="Corners", outcome="Over 3.5")
        self.assertIn("story_unaligned", story_gate.violations(v))
        self.assertIn("story_disagrees_untruthful",
                      story_gate.violations(v))

    def test_aligned_fallthrough_ok(self):
        v = self.sel(market="Double Chance", outcome="Home or Draw",
                     story_fallthrough=[{
                         "market": "Double Chance",
                         "outcome": "Home or Draw",
                         "chosen": True, "matched": True}])
        self.assertEqual(story_gate.violations(v), [])

    def test_no_story_pick(self):
        v = self.sel(story_pick=None)
        self.assertIn("no_story_pick", story_gate.violations(v))

    def test_nested_story_verdict_pick_is_unaligned_not_missing(self):
        # 15 Dec 2026 early board: the story record rides nested as
        # story_verdict (no top-level story_pick); shipped Over 3.5
        # vs story Over 2.5 is story_unaligned, never no_story_pick.
        v = self.sel(
            story_pick=None, market="Away Team Total Corners",
            outcome="Over 3.5",
            story_verdict={"story_pick": {
                "market": "Away Team Total Corners",
                "outcome": "Over 2.5", "story": "CORNERS",
                "family": "corners"}})
        viols = story_gate.violations(v)
        self.assertIn("story_unaligned", viols)
        self.assertNotIn("no_story_pick", viols)

    def test_nested_story_verdict_exact_pick_ok(self):
        v = self.sel(story_pick=None, story_verdict={
            "story_pick": {"market": "1X2", "outcome": "Home"}})
        self.assertEqual(story_gate.violations(v), [])

    def test_odds_implied_only(self):
        v = self.sel(lambda_source="odds-implied")
        self.assertIn("odds_implied_only", story_gate.violations(v))

    def test_board_gate_fails_closed_without_story_gate(self):
        # A run folder missing story_gate.py must WITHHOLD, never
        # ship selections with story labels silently omitted.
        import board_gate
        old = board_gate.story_gate
        board_gate.story_gate = None
        try:
            with self.assertRaises(ImportError):
                board_gate.apply_board_gate([self.sel()])
        finally:
            board_gate.story_gate = old

    def test_rates(self):
        r = story_gate.board_rates([self.sel(), self.sel(
            market="Corners", outcome="Over 3.5")])
        self.assertEqual(r["story_exact_match"], 1)
        self.assertEqual(r["selections"], 2)


if __name__ == "__main__":
    unittest.main()
