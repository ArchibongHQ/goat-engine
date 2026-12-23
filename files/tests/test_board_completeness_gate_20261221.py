#!/usr/bin/env python3
"""Board completeness gate, 21 Dec 2026.

Twenty nine fixtures were still to kick off and only four unique
fixtures reached the slips, while the release gate passed. Eligible
selections existed, the Lottery ticket and the long slips shipped
empty, and no per fixture reason explained the collapse. The gate
must withhold loudly in that state, and pass a board whose slip
coverage matches its eligible selections.
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import release_gates as rg  # noqa: E402


def card(i):
    return {
        "eventId": "sr:match:950000%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "verdict": "SELECTION", "slip_eligible": True,
        "market": "Over/Under", "specifier": "total=2.5",
        "outcome": "Over 2.5", "odds": 1.80,
        "raw_prob": 62.0, "confidence": 60.0,
        "implied_prob": 55.6, "lb_ev": -0.30, "p_push": 0.0,
        "kickoff_wat": "2026-12-21 20:00:00+01:00",
        "odds_age_hours": 1.0, "thin_data": False,
        "goal_verifier": {"action": "KEEP", "evidence_audit": {
            "verdict": "SUPPORTED",
            "audited_market": "Over/Under",
            "audited_specifier": "total=2.5",
            "audited_outcome": "Over 2.5", "audited_odds": 1.80}},
    }


def board(cards, slips):
    return {"cards": cards, "slips": slips,
            "booking_time": "2026-12-21 12:00:00+01:00"}


class TestBoardCompleteness(unittest.TestCase):
    def test_collapse_withholds(self):
        cards = [card(i) for i in range(29)]
        slips = [
            {"category": "steady_5", "legs": [dict(cards[0])]},
            {"category": "lottery_ticket", "legs": [],
             "empty_reason": "empty: no eligible leg in the pool"},
            {"category": "long_50", "legs": [],
             "empty_reason": "overlap cap 3 removed every leg"},
        ]
        result = rg.release_gate(board(cards, slips))
        self.assertFalse(result["passed"])
        failures = result["checks"]["board_completeness"]["failures"]
        self.assertTrue(any("unique fixture" in f for f in failures))
        self.assertTrue(any("lottery" in f.lower()
                            for f in failures))
        self.assertIn("board_completeness", result["withheld_page"])

    def test_healthy_coverage_passes(self):
        cards = [card(i) for i in range(12)]
        for c in cards:
            c["lb_ev"] = 0.02
        slips = [
            {"category": "long_50",
             "legs": [dict(c) for c in cards[:10]]},
            {"category": "lottery_ticket",
             "legs": [dict(c) for c in cards[10:]]},
        ]
        result = rg.release_gate(board(cards, slips))
        self.assertEqual(
            result["checks"]["board_completeness"]["failures"], [])

    def test_kicked_off_eligible_do_not_raise_floor(self):
        # 23 Dec 2026 fresh board: slips rebuilt after early
        # kickoffs correctly excluded those legs, but the floor
        # still counted every morning eligible selection, so a
        # bookable board withheld as a coverage collapse.
        cards = [card(i) for i in range(40)]
        for c in cards[:28]:
            c["kickoff_wat"] = "2026-12-21 11:00:00+01:00"
        for c in cards:
            c["lb_ev"] = 0.02
        slips = [{"category": "long_50",
                  "legs": [dict(c) for c in cards[28:32]]}]
        result = rg.release_gate(board(cards, slips))
        self.assertEqual(
            result["checks"]["board_completeness"]["failures"], [])

    def test_small_board_not_judged(self):
        cards = [card(i) for i in range(4)]
        slips = [{"category": "steady_5", "legs": [dict(cards[0])]}]
        result = rg.release_gate(board(cards, slips))
        self.assertEqual(
            result["checks"]["board_completeness"]["failures"], [])


if __name__ == "__main__":
    unittest.main()
