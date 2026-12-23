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

    def test_large_slips_do_not_starve_small_categories(self):
        # 23 Dec 2026 shape: one admitted pool of 17 legs, every
        # category built from the same top legs. Largest-first
        # overlap allocation spent cap three on Long/Bold and left
        # Steady, Top 3 and Single empty although pool legs existed.
        def cat(name, minimum):
            return {"name": name,
                    "build": {"kind": "top_n", "n": minimum,
                              "min_legs": minimum, "pool": "eligible"}}
        cfg = {"global": {"overlap_cap": {"cap": 3}},
               "categories": [cat("long_100", 18), cat("long_50", 14),
                              cat("bold_20", 10), cat("steady_5", 5),
                              cat("top_3_slip_score", 3),
                              cat("single_pick", 1)]}
        built = {
            "long_100": {"legs": [leg(i) for i in range(1, 17)]},
            "long_50": {"legs": [leg(i) for i in range(1, 13)]},
            "bold_20": {"legs": [leg(i) for i in range(1, 14)]},
            "steady_5": {"legs": [leg(i) for i in range(1, 6)]},
            "top_3_slip_score": {"legs": [leg(i) for i in range(1, 4)]},
            "single_pick": {"legs": [leg(1)]},
        }
        slip_builder.apply_overlap_cap(built, cfg)
        for name in ("steady_5", "top_3_slip_score", "single_pick"):
            self.assertTrue(built[name]["legs"], name)
        counts = {}
        for info in built.values():
            for item in info["legs"]:
                counts[item["eventId"]] = counts.get(item["eventId"], 0) + 1
        self.assertLessEqual(max(counts.values()), 3)
        self.assertGreaterEqual(len(counts), 16)

    def test_exempt_slips_do_not_mask_clean_collapse(self):
        built = {"bold_20": {"legs": [leg(i) for i in range(1, 14)]},
                 "long_100": {"legs": [leg(i) for i in range(1, 14)]},
                 "lottery_ticket": {"legs": [leg(i) for i in range(20, 41)]},
                 "singles_basket": {"legs": [leg(i) for i in range(1, 11)]}}
        cov = slip_builder.board_coverage(built, eligible_count=53)
        self.assertEqual(cov["clean_unique_fixtures"], 13)
        self.assertTrue(cov["collapse"])

    def test_board_coverage_no_collapse_when_covered(self):
        built = {"bold_10": {"legs": [leg(i) for i in range(10)]}}
        cov = slip_builder.board_coverage(built, eligible_count=20)
        self.assertFalse(cov["collapse"])


if __name__ == "__main__":
    unittest.main()
