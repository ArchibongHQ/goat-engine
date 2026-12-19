#!/usr/bin/env python3
"""Line 62 regression tests, 19 Dec 2026 withheld board.

The 19 Dec promote failed with 2 violations on early-pass picks
while the early booking journal held 0 booked legs. Both picks
were treated as booked on early_pass_done alone:

1. JEF United Chiba v Cerezo Osaka (sr:match:72149978):
   ev_basis_mismatch, a probability truth fault, sat in the
   early exempt list and only the second half of
   remaining_violations caught it.
2. Vonds Ichihara FC v Honda FC (sr:match:72665176):
   swap_target_unverifiable appeared after labelling, when the
   swap audit flipped, and no final relabel pass stamped it.

Fix contract: the early exemption needs a booked signal, not
early_pass_done alone; probability truth is never exempt; a
final relabel pass stamps every selection before the gate
returns, so a late audit flip is labelled and penalty-ranked.
"""
import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate as bg  # noqa: E402


def verdict(**kw):
    v = {"eventId": "sr:match:72149978", "home": "JEF United Chiba",
         "away": "Cerezo Osaka", "league": "League",
         "level": "Senior", "verdict": "SELECTION",
         "market": "Handicap", "market_family": "asian_handicap",
         "outcome": "Home (-1.0)", "odds": 4.0, "specifier": "-1.0",
         "confidence": 29.5, "c_hat": 29.5,
         "confidence_calibrated": 29.5, "ev_value": 16.5,
         "value_edge": 16.4453, "raw_edge": 12.7,
         "implied_prob": 25.0, "early_pass_done": True,
         "story_data_100": 75, "odds_check": {"book_odds": 4.0},
         "odds_retrieved_at": datetime.now(timezone.utc).isoformat(),
         "rationale": "Model lambda H 1.60 / A 1.00.",
         "score_breakdown": {"data": 80},
         "evaluated_families": {
             "asian_handicap": {
                 "selected": True,
                 "reason": "Priced. Selected: Handicap Home (-1.0)."}}}
    v.update(kw)
    return v


class TestEarlyBookedExemption(unittest.TestCase):
    def test_unbooked_early_prob_truth_never_label_ships(self):
        # 0 booked legs: early_pass_done alone must not exempt.
        # The gate must repair, fall through or NO_BET the pick,
        # and remaining_violations must be empty afterwards.
        v = verdict()
        self.assertIn("ev_basis_mismatch", bg.selection_violations(v))
        bg.apply_board_gate([v])
        self.assertNotIn("board_gate_early_exempt", v)
        self.assertEqual(bg.remaining_violations([v]), [])
        if v["verdict"] == "SELECTION":
            self.assertEqual(bg._prob_truth_violations(v), [])

    def test_swap_audit_flip_after_labelling_gets_label(self):
        # Audit reads SUPPORTED while the gate labels, then flips
        # to UNVERIFIABLE before the gate returns (19 Dec Vonds
        # shape). The final relabel pass must stamp the label and
        # the penalty, so the board is truthful, not withheld on
        # an unlabelled C-plus violation.
        v = verdict(eventId="sr:match:72665176",
                    home="Vonds Ichihara FC", away="Honda FC",
                    market="Goal Bounds", market_family="goal_bounds",
                    outcome="1-3", odds=1.55, specifier="",
                    confidence=65.4, c_hat=65.4,
                    confidence_calibrated=65.4, ev_value=1.37,
                    value_edge=5.1, raw_edge=2.8, implied_prob=60.3,
                    goal_verifier={
                        "action": "SWAP",
                        "swap_target_audit": {"verdict": "SUPPORTED"}},
                    evaluated_families={
                        "goal_bounds": {
                            "selected": True,
                            "reason": "Priced. Selected: Goal Bounds 1-3."}})
        real_stamp = bg.stamp_two_picks

        def flip_after_labelling(verdicts):
            for row in verdicts:
                if isinstance(row, dict) and row.get("goal_verifier"):
                    row["goal_verifier"]["swap_target_audit"] = {
                        "verdict": "UNVERIFIABLE"}
            return real_stamp(verdicts)

        bg.stamp_two_picks = flip_after_labelling
        try:
            bg.apply_board_gate([v])
        finally:
            bg.stamp_two_picks = real_stamp
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertIn("swap_target_unverifiable", v["gate_labels"])
        self.assertGreater(v["ranking_penalty_pts"], 0)
        self.assertEqual(bg.remaining_violations([v]), [])

    def test_booked_early_control_and_prob_truth_still_fails(self):
        # Truly booked early pick: never rewritten, labels
        # truthful, no remaining violation.
        booked = verdict(confidence=17.0, c_hat=17.0,
                         confidence_calibrated=17.0, odds=6.25,
                         ev_value=6.25, value_edge=1.0, raw_edge=1.0,
                         implied_prob=16.0, early_booked=True)
        rep = bg.apply_board_gate([booked])
        self.assertEqual(booked["verdict"], "SELECTION")
        self.assertEqual(booked["market"], "Handicap")
        self.assertIn("below_confidence_floor",
                      booked["board_gate_early_exempt"])
        self.assertIn("below_confidence_floor",
                      booked["gate_labels"])
        self.assertEqual(rep["counts"]["early_exempt"], 1)
        self.assertEqual(bg.remaining_violations([booked]), [])
        # Probability truth on a booked leg is never exempt: the
        # gate must not stamp it into the exempt list, and
        # reason_findings still FAILs the unrepaired shape.
        broken = verdict(early_booked=True)
        fails = [m for sev, m in bg.reason_findings([broken])
                 if sev == "FAIL"]
        self.assertTrue(any("ev_basis_mismatch" in m for m in fails),
                        fails)
        bg.apply_board_gate([broken])
        self.assertNotIn("ev_basis_mismatch",
                         broken.get("board_gate_early_exempt") or [])
        self.assertEqual(bg.remaining_violations([broken]), [])
        if broken["verdict"] == "SELECTION":
            self.assertEqual(bg._prob_truth_violations(broken), [])


if __name__ == "__main__":
    unittest.main()
