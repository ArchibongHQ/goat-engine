"""Lottery parity fallthrough regression, 23 Dec 2026."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import leg_parity


class LotteryParityFallthrough(unittest.TestCase):
    def test_recorded_aligned_fallthrough_is_aligned(self):
        leg = {"market": "Handicap", "outcome": "Away (+1.5)",
               "story_aligned_fallthrough": True,
               "story_disagrees": False,
               "story_pick": {"market": "Handicap",
                              "outcome": "Away (0:2)"}}
        self.assertTrue(leg_parity.story_aligned(leg))


if __name__ == "__main__":
    unittest.main()
