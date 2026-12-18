#!/usr/bin/env python3
"""F10 Opp-2 — Tier 3 (1000-odds) composite leg ordering.

Ported from the staged R3 proof
(~/workspace/scratch/research-engine-2026-12-05/R3-engine-fixes/opportunities/)
and adapted to current main (d74e4b3): the staged test called
_build_composite with the old 6-argument signature (cat, built,
tier5_legs, cfg, nest_counts, nest_cap); the nesting cap was removed
7 Dec 2026 (Peter's decision), so the current signature is 4
arguments (cat, built, tier5_legs, cfg). The staged test also loaded
the pre-patch ("live") module from the goal dir to reproduce the
defect; the repo tests assert the fix against this module only —
the defect reproduction on current main is recorded as probe
evidence in the F10 landing record (composite 40 legs NOT
score-ordered, the three highest-score rest legs last).

Defect (5 Dec 2026, live slips.json): the composite is base-first
then rest-by-score, so the three highest-score legs on the board
(81.28 / 80.70 / 75.70) sat at positions 38-40, behind base legs
scoring ~60. The booker binds in listed order, so any truncation
or partial bind kept the weakest legs.

Fix (slip_builder.py): re-rank the finished composite by combined
score before returning. The floor logic has already run and the set
and product are fixed by then, so the change is order-only.

Run from files/tests: python3 -m unittest test_f10_opp2_composite_order -v
"""
import math
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import slip_builder  # noqa: E402


def leg(eid, score, odds, market="Over/Under", outcome="Over 1.5"):
    # Test-change-reason: 16 Dec clean gate admits only legs with
    # lb_ev >= -0.218 and complete proof; fixture legs are admitted
    # legs, assertions unchanged.
    return {"eventId": eid, "market": market, "outcome": outcome,
            "odds": odds, "combined_score": score, "raw_prob": 80.0,
            "lb_ev": 0.05, "ev_value": 5.0, "c_hat": 80.0,
            "confidence": 80.0, "implied_prob": 72.0,
            "story_pick": {"market": market, "outcome": outcome},
            "story_disagrees": False,
            # Audit 18 Dec 2026: corners legs need SUPPORTED audit
            # plus a sourced lambda to enter a clean composite.
            "goal_verifier": {"action": "KEEP", "evidence_audit":
                              {"verdict": "SUPPORTED"}},
            "corners_lambda": {"home": 5.8, "away": 3.7, "total": 9.5,
                               "source": "last-5, n=5, synthetic"},
            "kickoff_wat": "2026-12-05 16:00:00+01:00"}


# 5 Dec shape: 37 base legs scoring 65.4 -> 60.0, 3 rest legs
# scoring 81.28 / 80.70 / 75.70 (the real 5 Dec rest scores).
BASE = [leg("sr:match:base%02d" % i, 65.4 - i * 0.15, 1.10)
        for i in range(37)]
REST = [leg("sr:match:rest1", 81.28, 2.08, "Home Team Total Corners",
            "Over 4.5"),
        leg("sr:match:rest2", 80.70, 2.02, "Away Team Total Corners",
            "Over 3.5"),
        leg("sr:match:rest3", 75.70, 2.00, "Handicap", "Away (+1.5)")]

CAT = {"build": {"floor": 800, "ceiling": 1250, "cap": 40,
                 "base_slips": ["three_odds", "hundred_odds"]}}


def composite():
    built = {"three_odds": {"legs": []},
             "hundred_odds": {"legs": list(BASE)}}
    legs, qualified, shortfall, notes = slip_builder._build_composite(
        CAT, built, list(REST), {})
    return legs, qualified, shortfall


def prod(legs):
    return round(math.prod(float(v["odds"]) for v in legs), 6)


class TestCompositeOrder(unittest.TestCase):
    def test_composite_is_score_ordered_same_set_same_product(self):
        legs, _, _ = composite()
        scores = [v["combined_score"] for v in legs]
        self.assertEqual(len(legs), 40)
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(legs[0]["eventId"], "sr:match:rest1")
        # Same set and same product as the independent accumulation
        # (base + rest, before any re-rank): the fix is order-only.
        self.assertEqual({v["eventId"] for v in legs},
                         {v["eventId"] for v in BASE + REST})
        self.assertEqual(prod(legs), prod(BASE + REST))

    def test_pre_rank_order_would_be_unsorted(self):
        # The order the old code returned — base legs first, then
        # rest in rank order — is NOT score-sorted: the three
        # highest-score legs sit at the end. The re-rank is
        # load-bearing, not cosmetic.
        old_order = list(BASE) + list(REST)
        scores = [v["combined_score"] for v in old_order]
        self.assertFalse(scores == sorted(scores, reverse=True))
        self.assertEqual([v["eventId"] for v in old_order[-3:]],
                         ["sr:match:rest1", "sr:match:rest2",
                          "sr:match:rest3"])
        legs, _, _ = composite()
        self.assertEqual([v["eventId"] for v in legs[:3]],
                         ["sr:match:rest1", "sr:match:rest2",
                          "sr:match:rest3"])

    def test_composite_shortfall_text_unchanged(self):
        _, _, shortfall = composite()
        # 37 x 1.10 x 2.08 x 2.02 x 2.00 is far below the 800 floor,
        # so the shortfall wording must still be the floor one.
        self.assertIn("band floor not reached", shortfall or "")


if __name__ == "__main__":
    unittest.main()
