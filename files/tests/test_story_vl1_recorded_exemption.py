"""Regression: V-L1/V-L2 corners exemption is recorded, not ambient.

14 Dec 2026: sr:match:72225484 / sr:match:77702232 story legs
(Team Corners Over 2.5, distance line 4.5, no step-down reason)
were WARN at checklist closeout (GOAT_PHASE2_STORY_FIRST in env)
and FAIL on a post-delivery rerun (flag absent) -- same evidence,
severity decided by caller env. Fix: selector stamps
phase2_corners_exempt + step_down_reason at selection time;
validator honours only the recorded stamp. Unstamped legs FAIL
even with the flag in env (no gate weakening).

Run: python3 -m unittest tests.test_story_vl1_recorded_exemption -v
(from files/).
"""
import copy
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


ss = _load("story_selector_vl1", os.path.join(PARENT, "story_selector.py"))
sv = _load("story_validator_vl1", os.path.join(PARENT, "story_validator.py"))
FLAG = "GOAT_PHASE2_STORY_FIRST"


def _verdict(stamped):
    sel = {"story": "CORNERS", "market": "Team Home Corners",
           "line": 2.5, "line_selected": 2.5, "line_distance": 4.5,
           "odds": 1.2, "direction": "over", "eligible": True,
           "step_down_reason": None}
    if stamped:
        sel["phase2_corners_exempt"] = True
        sel["step_down_reason"] = (
            "Phase 2 story-first corners exemption "
            "(GOAT_PHASE2_STORY_FIRST on at selection): selected line "
            "2.5 vs distance line 4.5")
    legs = [dict(sel, line=l, line_selected=l)
            for l in (2.5, 3.5, 4.5, 5.5)]
    return [{"eventId": "sr:match:72225484", "story": "CORNERS",
             "selection": sel, "legs": legs, "no_bet": False,
             "thin_data": False, "data_100": 65}]


class _FlagCase(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.get(FLAG)

    def tearDown(self):
        if self._saved is None:
            os.environ.pop(FLAG, None)
        else:
            os.environ[FLAG] = self._saved


class TestValidatorRecordedExemption(_FlagCase):
    def test_stamped_leg_warns_with_flag_absent(self):
        os.environ.pop(FLAG, None)
        fails, warns = sv.check_story_rules(_verdict(stamped=True))
        self.assertFalse([f for f in fails if f.startswith(("V-L1", "V-L2"))], fails)
        self.assertTrue(any(w.startswith("V-L1") for w in warns), warns)

    def test_stamped_leg_warns_with_flag_present(self):
        os.environ[FLAG] = "1"
        fails, warns = sv.check_story_rules(_verdict(stamped=True))
        self.assertFalse([f for f in fails if f.startswith(("V-L1", "V-L2"))], fails)
        self.assertTrue(any(w.startswith("V-L1") for w in warns), warns)

    def test_unstamped_leg_fails_even_with_flag_present(self):
        # The 14 Dec evidence shape: ambient env must not rescue it.
        os.environ[FLAG] = "1"
        fails, _warns = sv.check_story_rules(_verdict(stamped=False))
        self.assertTrue(any(f.startswith("V-L1") for f in fails), fails)
        self.assertTrue(any(f.startswith("V-L2") for f in fails), fails)

    def test_stamp_without_reason_fails(self):
        os.environ.pop(FLAG, None)
        vs = _verdict(stamped=True)
        vs[0]["selection"]["step_down_reason"] = None
        fails, _warns = sv.check_story_rules(vs)
        self.assertTrue(any(f.startswith("V-L1") for f in fails), fails)


class TestSelectorStamp(_FlagCase):
    def _leg(self):
        return {"story": "CORNERS", "market": "Team Home Corners",
                "line": 2.5, "line_selected": 2.5, "line_distance": 4.5,
                "step_down_reason": None}

    def test_stamps_when_flag_on(self):
        os.environ[FLAG] = "1"
        leg = ss._stamp_phase2_corners_exemption(self._leg())
        self.assertTrue(leg["phase2_corners_exempt"])
        self.assertIn("2.5", leg["step_down_reason"])
        self.assertIn("4.5", leg["step_down_reason"])
        # Idempotent: a second stamp keeps the recorded reason.
        reason = leg["step_down_reason"]
        ss._stamp_phase2_corners_exemption(leg)
        self.assertEqual(leg["step_down_reason"], reason)

    def test_no_stamp_when_flag_off(self):
        os.environ.pop(FLAG, None)
        leg = ss._stamp_phase2_corners_exemption(self._leg())
        self.assertNotIn("phase2_corners_exempt", leg)
        self.assertIsNone(leg["step_down_reason"])

    def test_no_stamp_for_non_corners_or_distance_leg(self):
        os.environ[FLAG] = "1"
        leg = self._leg()
        leg["story"] = "GOALS"
        ss._stamp_phase2_corners_exemption(leg)
        self.assertNotIn("phase2_corners_exempt", leg)
        leg = self._leg()
        leg["line_selected"] = leg["line"] = 4.5
        ss._stamp_phase2_corners_exemption(leg)
        self.assertNotIn("phase2_corners_exempt", leg)

    def test_stamped_leg_passes_validator_without_env(self):
        os.environ[FLAG] = "1"
        vs = _verdict(stamped=False)
        ss._stamp_phase2_corners_exemption(vs[0]["selection"])
        os.environ.pop(FLAG, None)
        fails, warns = sv.check_story_rules(copy.deepcopy(vs))
        self.assertFalse([f for f in fails if f.startswith(("V-L1", "V-L2"))], fails)
        self.assertTrue(any(w.startswith("V-L1") for w in warns), warns)


if __name__ == "__main__":
    unittest.main()
