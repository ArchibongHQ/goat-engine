"""Rule 17 pivot: Under argmax -> best non-Under alternative."""
import os
import sys
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)
import p0_live  # noqa: E402


class TestIsUnderPick(unittest.TestCase):
    def test_shapes(self):
        self.assertTrue(p0_live.is_under_pick(
            "Home Team Or Under X.5", "Yes"))
        self.assertTrue(p0_live.is_under_pick(
            "Away Team Total Corners Under 5.5", "Under 5.5", "corners"))
        self.assertTrue(p0_live.is_under_pick(
            "Both Halves Over X.5", "No", "both_halves"))
        self.assertFalse(p0_live.is_under_pick(
            "Over/Under", "Over 1.5", "totals"))
        self.assertFalse(p0_live.is_under_pick(
            "Both Halves Under X.5", "No", "both_halves"))


class TestPivotUnders(unittest.TestCase):
    def test_no_pool_is_blocker_never_silent(self):
        v = {"eventId": "sr:match:1", "home": "A", "verdict": "SELECTION",
             "market": "Over/Under", "outcome": "Under 2.5",
             "market_family": "totals"}
        rep, _ = p0_live.pivot_unders([v], {}, {}, "2026-12-14")
        self.assertEqual(rep["pivoted"], 0)
        self.assertEqual(len(rep["blockers"]), 1)
        self.assertEqual(v["outcome"], "Under 2.5")


if __name__ == "__main__":
    unittest.main()
