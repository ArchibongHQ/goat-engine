#!/usr/bin/env python3
"""Slip-builder fill (Peter 16 Dec 2026): slips fill to their name
from the best admitted picks. The clean lb_ev gate applies BEFORE
the take, so a below-floor leg ranked in the top N never leaves the
slip short while admitted legs sit below it in the pool. Lottery
keeps below-floor legs labelled inside its sanity fence
(Option A, 17 Dec 2026: odds 1.10-2.50, confidence at least
50%, story aligned, lb_ev at least -0.35). Goal Rush fills past the 3-odds
band (no ceiling, no 5th-leg gate) up to its cap / pool."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import slip_builder as sb  # noqa: E402


def verdict(i, lb_ev, edge):
    return {
        "eventId": "sr:match:910000%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Synthetic League", "level": "Senior",
        "kickoff_wat": "2026-12-16 12:00:00+01:00",
        "verdict": "SELECTION", "market": "Over/Under",
        "market_id": "18", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.60,
        "raw_prob": 70.0, "combined_score": 60.0 + edge,
        "confidence": 70.0, "c_hat": 70.0,
        "confidence_calibrated": 70.0, "ev_value": 12.0,
        "lb_ev": lb_ev, "lb_chance": 0.65, "implied_prob": 62.5,
        "score_breakdown": {"edge": edge},
        "value_edge": edge, "thin_data": False,
        "early_pass_done": False, "pivoted": False,
        "gate_labels": [], "ranking_penalty_pts": 0.0,
        "story_pick": {"market": "Over/Under",
                       "outcome": "Over 1.5"},
        "story_disagrees": False,
        "goal_verifier": {
            "action": "KEEP",
            "agreement": {"agree": True},
            "evidence_audit": {"verdict": "SUPPORTED"},
            "reason": "no strong disagreement", "swap": None},
    }


class TestFillToName(unittest.TestCase):
    def board(self):
        # Best-ranked 5 are below the clean floor but inside the
        # Lottery fence; 15 admitted below.
        vs = [verdict(i, -0.30, 30.0 - i) for i in range(5)]
        vs += [verdict(10 + i, 0.05, 20.0 - i) for i in range(15)]
        return sb.build_slips(vs, cfg=sb.load_config())

    def test_defensible_fills_to_10_from_admitted(self):
        built = self.board()
        legs = built["defensible_10"]["legs"]
        self.assertEqual(len(legs), 10)
        self.assertTrue(all(l["lb_ev"] >= 0 for l in legs))

    def test_hundred_reaches_band_from_admitted(self):
        built = self.board()
        legs = built["hundred_odds"]["legs"]
        self.assertGreaterEqual(built["hundred_odds"]["combined_odds"], 100)
        self.assertLess(built["hundred_odds"]["combined_odds"], 133.34)
        self.assertTrue(all(l["lb_ev"] >= 0 for l in legs))

    def test_lottery_keeps_below_floor_labelled(self):
        built = self.board()
        legs = built["lottery_ticket"]["legs"]
        self.assertEqual(len(legs), 20)
        self.assertTrue(any(l["lb_ev"] < 0 for l in legs))


class TestGoalRushFill(unittest.TestCase):
    def test_no_band_ceiling_no_fifth_gate(self):
        cfg = sb.load_config()
        cat = [c for c in cfg["categories"]
               if c["name"] == "goal_rush"][0]
        ranked = [{"eventId": "sr:match:%d" % i,
                   "ft_over15_odds": 1.30, "p_model_pct": 60.0,
                   "c_hat": 80.0, "kickoff_wat": "2026-12-16 12:00"}
                  for i in range(10)]
        acc = sb._tier1_accumulate(ranked, cat["build"])
        self.assertEqual(len(acc["legs"]), 10)
        self.assertGreater(acc["product"], 4.0)


if __name__ == "__main__":
    unittest.main()
