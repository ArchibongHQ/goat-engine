"""Coverage first slip filling, Peter order 17:10 WAT 21 December 2026.

Only six fixtures made the replacement board slips, with most
repetition of the same game. Largest categories must keep their
legs before small slips spend fixture appearances under the overlap
cap of three, which is unchanged. No approved fence changes.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import slip_builder  # noqa: E402


def leg(event_id):
    return {"eventId": str(event_id), "market": "Over/Under",
            "outcome": "Over 1.5", "odds": 1.5}


class CoverageFirstTest(unittest.TestCase):
    def test_overlap_priority_is_coverage_first(self):
        order = slip_builder.OVERLAP_PRIORITY
        for big in ("long_100", "long_50", "bold_20", "bold_10"):
            for small in ("three_odds", "banker_treble", "steady_2"):
                self.assertLess(order.index(big), order.index(small))

    def test_config_priority_mirrors_code(self):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "slips_config.json")
        with open(path) as handle:
            cfg = json.load(handle)
        self.assertEqual(cfg["global"]["overlap_cap"]["priority"],
                         list(slip_builder.OVERLAP_PRIORITY))
        self.assertEqual(cfg["global"]["overlap_cap"]["cap"], 3)
        self.assertIn("coverage first",
                      cfg["global"]["overlap_cap"]["note"].lower())

    def test_board_coverage_counts_and_collapse(self):
        built = {"bold_10": {"legs": [leg(1), leg(2)]},
                 "steady_2": {"legs": [leg(1), leg(2)]},
                 "single_pick": {"legs": [leg(1)]}}
        cov = slip_builder.board_coverage(built, eligible_count=20)
        self.assertEqual(cov["unique_fixtures"], 2)
        self.assertEqual(cov["total_legs"], 5)
        self.assertAlmostEqual(cov["repetition_ratio"], 2.5)
        self.assertTrue(cov["collapse"])
        self.assertTrue(cov["identical_leg_sets"])

    def test_board_coverage_no_collapse_when_covered(self):
        built = {"bold_10": {"legs": [leg(i) for i in range(10)]}}
        cov = slip_builder.board_coverage(built, eligible_count=20)
        self.assertFalse(cov["collapse"])


if __name__ == "__main__":
    unittest.main()
