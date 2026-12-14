"""14 Dec 2026 slip-build FAIL: legacy combined_score categories.

With the Phase 4 flag OFF, lottery_ticket / defensible_10 /
match_result_10 / halves_10 build penalty-tier first, then
labelled score (combined_score_labelled = combined_score -
ranking penalty; _rank_combined since 5509dbb, 14 Dec 2026 --
C-plus cleanest-first: a clean leg always ranks ahead of a
labelled leg, whatever the labelled scores). run_checklist verified those
categories against the RAW combined_score, so a correctly built
board FAILed slip-build (blocking) whenever a clean leg with a
lower raw score ranked above a labelled leg with a higher raw
score. The checker must verify every configured category with
the builder's own category_rank_key (single home, F-354).
"""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import run_checklist  # noqa: E402
import slip_builder  # noqa: E402


def leg(eid, combined, penalty, sourced_from=None,
        kickoff="2026-12-14 21:00:00+01:00"):
    return {
        "eventId": eid,
        "kickoff_wat": kickoff,
        "combined_score": combined,
        "combined_score_labelled": combined - penalty,
        "ranking_penalty_pts": float(penalty),
        "gate_labels": ["negative_ev"] * int(penalty // 25),
        "raw_prob": 70.0,
        "value_edge": 5.0,
        "sourced_from": sourced_from,
    }


# The 14 Dec shape: raw combined_score order is A > C > B and
# labelled-score order is A > B > C, but the builder fill order
# (penalty tier first, 5509dbb) is B > A > C: clean B first.
A = leg("sr:match:1", 74.61, 25)   # labelled 49.61
B = leg("sr:match:2", 47.63, 0)    # labelled 47.63, clean
C = leg("sr:match:3", 58.43, 25)   # labelled 33.43
BUILDER_ORDER = [B, A, C]


class TestLabelledRankChecklist(unittest.TestCase):
    def setUp(self):
        # Legacy combined_score ranking is the flag-OFF path.
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("GOAT_PHASE4_PRICE_BLIND_RANKING", None)
        self.cats, err = run_checklist.load_slip_categories()
        self.assertIsNone(err)

    def keys(self, category, legs):
        cat = self.cats[category]
        key = run_checklist.effective_rank_key(cat)
        self.assertEqual(key, "combined_score")
        return run_checklist.slip_rank_keys(cat, key, legs, {})

    def test_builder_order_passes_for_legacy_categories(self):
        for category in ("lottery_ticket", "defensible_10",
                         "match_result_10", "halves_10"):
            with self.subTest(category=category):
                keys = self.keys(category, BUILDER_ORDER)
                self.assertEqual(keys, sorted(keys))

    def test_raw_combined_score_order_is_not_the_builder_order(self):
        # Guard the fixture itself: if this ever stops differing,
        # the test above no longer proves anything.
        raw = [x["combined_score"] for x in BUILDER_ORDER]
        self.assertNotEqual(raw, sorted(raw, reverse=True))

    def test_misordered_labelled_score_still_fails(self):
        # The check is not weakened: the old labelled-score order
        # (labelled A above clean B) must read as unsorted.
        keys = self.keys("lottery_ticket", [A, B, C])
        self.assertNotEqual(keys, sorted(keys))

    def test_family_best_line_legs_use_labelled_order(self):
        # Penalty tier first (25 before 50), then labelled score.
        legs = [leg("sr:match:5", 26.48, 25,
                    sourced_from="family_best_line:draw_no_bet"),
                leg("sr:match:4", 51.60, 50,
                    sourced_from="family_best_line:double_chance"),
                leg("sr:match:6", 50.81, 50,
                    sourced_from="family_best_line:draw_no_bet")]
        keys = self.keys("match_result_10", legs)
        self.assertEqual(keys, sorted(keys))

    def test_checklist_keys_match_builder_final_sort(self):
        cfg = slip_builder.load_config()
        ordered = slip_builder.sort_slip_legs(
            "lottery_ticket", list(reversed(BUILDER_ORDER)), cfg)
        self.assertEqual([x["eventId"] for x in ordered],
                         [x["eventId"] for x in BUILDER_ORDER])
        keys = self.keys("lottery_ticket", ordered)
        self.assertEqual(keys, sorted(keys))


if __name__ == "__main__":
    unittest.main()
