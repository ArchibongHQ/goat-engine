"""Slip ranking after overlap reserve, 23 December 2026 withheld board.

Reserve allocation sorts candidates by lowest appearance count to
spread fixtures. When nothing is then removed or refilled, that
count order used to ship, so Steady and Non-Under Three were not
in confidence order and Bold 10 was not in penalty and edge
order. Kept legs must leave apply_overlap_cap in category rank
order on every exit, including the no removal exit.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import slip_builder  # noqa: E402


def leg(event_id, confidence, edge):
    return {"eventId": str(event_id), "market": "Over/Under",
            "outcome": "Over 1.5", "odds": 1.5,
            "confidence": confidence, "ranking_edge": edge,
            "lb_ev": 0.0, "kickoff_wat": "2026-12-23 20:00"}


def cat(name, rank_key, n):
    return {"name": name, "rank_key": rank_key,
            "build": {"kind": "top_n", "n": n, "min_legs": n,
                      "pool": "eligible"}}


class OverlapExitRankingTest(unittest.TestCase):
    def test_confidence_slip_sorted_when_nothing_removed(self):
        legs = [leg(i, 95 - 5 * i, 10 - i) for i in range(1, 6)]
        cfg = {"global": {"overlap_cap": {"cap": 3}},
               "categories": [cat("single_pick", "confidence", 1),
                              cat("steady_5", "confidence", 5),
                              cat("non_under_three", "confidence", 3)]}
        built = {"single_pick": {"legs": [legs[0]]},
                 "steady_5": {"legs": list(legs)},
                 "non_under_three": {"legs": list(legs[:3])}}
        removals = slip_builder.apply_overlap_cap(built, cfg)
        self.assertEqual(removals, {})
        self.assertEqual(
            [item["eventId"] for item in built["steady_5"]["legs"]],
            ["1", "2", "3", "4", "5"])
        self.assertEqual(
            [item["eventId"]
             for item in built["non_under_three"]["legs"]],
            ["1", "2", "3"])

    def test_bold_slip_sorted_when_nothing_removed(self):
        legs = [leg(i, 80, 20 - i) for i in range(1, 9)]
        cfg = {"global": {"overlap_cap": {"cap": 3}},
               "categories": [cat("single_pick", "confidence", 1),
                              cat("bold_10", "edge", 8)]}
        built = {"single_pick": {"legs": [legs[0]]},
                 "bold_10": {"legs": list(legs)}}
        removals = slip_builder.apply_overlap_cap(built, cfg)
        self.assertEqual(removals, {})
        self.assertEqual(
            [item["eventId"] for item in built["bold_10"]["legs"]],
            [str(i) for i in range(1, 9)])


if __name__ == "__main__":
    unittest.main()
