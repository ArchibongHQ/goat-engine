"""Board withheld 30 Dec 2026 14:47 WAT regression tests.

Best 40 engine legs lost their shippable proof, so the proof
fence dropped every leg and four categories shipped empty.
A No bet row with a non-hard reason kept an undecided
eligibility stamp and withheld the board.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.abspath(__file__)), ".."))

import arbiter_producer
import slip_builder


class Best40ProofCarryTest(unittest.TestCase):
    def test_generic_leg_carries_ev_proof_from_engine_leg(self):
        leg = {
            "event_id": "sr:match:1", "engine": "oracle",
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": 1.5,
            "probability": 0.7, "implied_prob": 0.65,
            "ev_value": 5.0, "lower_bound_ev": 0.01,
            "lb_basis": "point", "p_push": 0.0,
            "p_win": 0.7, "p_draw": 0.1,
            "push_split_known": True,
        }
        out = slip_builder._best40_generic_leg(leg, {})
        self.assertEqual(out.get("ev_value"), 5.0)
        self.assertEqual(out.get("p_win"), 0.7)
        self.assertEqual(out.get("p_draw"), 0.1)
        self.assertIs(out.get("push_split_known"), True)

    def test_drop_unshippable_judges_leg_identity_not_verdict(self):
        # Verdict is a Double Chance leg without split; the
        # Best 40 leg on the same fixture is a totals leg with
        # proof. Judging the verdict market drops a lawful leg.
        verdicts = [{
            "eventId": "sr:match:1", "verdict": "SELECTION",
            "market": "Double Chance", "specifier": "",
            "outcome": "Home or Draw", "odds": 1.3,
        }]
        out = {"oracle_best_40": {"legs": [{
            "eventId": "sr:match:1", "market": "Over/Under",
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": 1.5, "ev_value": 5.0, "c_hat": 70.0,
            "push_split_known": True,
        }], "notes": []}}
        slip_builder.drop_unshippable_legs(out, verdicts)
        self.assertEqual(len(out["oracle_best_40"]["legs"]), 1)


class EligibilityStampTest(unittest.TestCase):
    def test_no_bet_row_stamped_false(self):
        row = {"verdict": "NO_BET",
               "no_bet_reason_code": "nonsenior_thin",
               "slip_eligible": None}
        arbiter_producer._stamp_eligibility(row, None)
        self.assertIs(row["slip_eligible"], False)


if __name__ == "__main__":
    unittest.main()
