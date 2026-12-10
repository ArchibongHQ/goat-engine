"""Phase 2 story-first tests for story_selector.py only (W1 piece).

Covers, behind GOAT_PHASE2_STORY_FIRST (default OFF):
  1. the 5-point cap in apply_story_verdict_to_candidates() is gone
     when the flag is ON (story market wins at any gap) and still
     applies when OFF;
  2. the CORNER_COMBINED_DISCOUNT -4 in combined_score() is gone when
     ON and still applies when OFF;
  3. the V-L1/V-L2 distance-line rule (_line_rules_selectable) does not
     apply to corner legs when ON and still applies when OFF (and still
     applies to non-corner legs when ON).

Run: python3 -m unittest tests.test_phase2_story_selector -v (from files/).
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ss = _load("story_selector_phase2", os.path.join(PARENT, "story_selector.py"))

FLAG = "GOAT_PHASE2_STORY_FIRST"


class _FlagCase(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.get(FLAG)

    def tearDown(self):
        if self._saved is None:
            os.environ.pop(FLAG, None)
        else:
            os.environ[FLAG] = self._saved

    def _set_flag(self, value):
        if value is None:
            os.environ.pop(FLAG, None)
        else:
            os.environ[FLAG] = value


class TestCapRemoved(_FlagCase):
    def test_six_point_gap_off_cap_applies(self):
        self._set_flag(None)
        cands = [
            {"market": "Over/Under", "outcome": "Over 2.5",
             "value_edge": 6.0, "raw_prob": 60.0},
            {"market": "Double Chance", "outcome": "Home or Draw",
             "value_edge": 0.0, "raw_prob": 85.0},
        ]
        winner, expl = ss.apply_story_verdict_to_candidates(
            cands, {"market": "Double Chance",
                    "outcome": "Home or Draw"})
        self.assertEqual(winner["market"], "Over/Under")
        self.assertEqual(expl["rule"], "max_edge")

    def test_six_point_gap_on_story_wins(self):
        self._set_flag("1")
        cands = [
            {"market": "Over/Under", "outcome": "Over 2.5",
             "value_edge": 6.0, "raw_prob": 60.0},
            {"market": "Double Chance", "outcome": "Home or Draw",
             "value_edge": 0.0, "raw_prob": 85.0},
        ]
        winner, expl = ss.apply_story_verdict_to_candidates(
            cands, {"market": "Double Chance",
                    "outcome": "Home or Draw"})
        self.assertEqual(winner["market"], "Double Chance")
        self.assertEqual(expl["rule"], "story_pick")
        self.assertAlmostEqual(expl["gap_pts"], 6.0, places=6)


class TestCornerDiscountRemoved(_FlagCase):
    def _scores(self):
        base = {"story": "GOALS", "odds": 1.50, "p_stats": 0.70,
                "final_p": 0.68, "p_fair": 0.60}
        corner = dict(base, story="CORNERS")
        return (ss.combined_score(base, {}),
                ss.combined_score(corner, {}))

    def test_corner_minus_four_off(self):
        self._set_flag(None)
        goals, corner = self._scores()
        self.assertAlmostEqual(
            corner["combined"], goals["combined"] - 4.0, places=6)
        self.assertAlmostEqual(corner["corner_discount"], 4.0, places=6)

    def test_corner_no_discount_on(self):
        self._set_flag("true")
        goals, corner = self._scores()
        self.assertAlmostEqual(
            corner["combined"], goals["combined"], places=6)
        self.assertAlmostEqual(corner["corner_discount"], 0.0, places=6)


class TestCornerDistanceLineRemoved(_FlagCase):
    def _far_below_leg(self, story):
        return {"story": story, "market": "Total Corners",
                "line": 2.5, "line_distance": 8.5,
                "line_selected": 2.5, "step_down_reason": None}

    def test_far_below_corner_excluded_off(self):
        self._set_flag(None)
        leg = self._far_below_leg("CORNERS")
        self.assertFalse(ss._line_rules_selectable(leg, [leg]))

    def test_far_below_corner_selectable_on(self):
        self._set_flag("yes")
        leg = self._far_below_leg("CORNERS")
        self.assertTrue(ss._line_rules_selectable(leg, [leg]))

    def test_far_below_non_corner_still_excluded_on(self):
        self._set_flag("1")
        leg = self._far_below_leg("GOALS")
        self.assertFalse(ss._line_rules_selectable(leg, [leg]))


if __name__ == "__main__":
    unittest.main()
