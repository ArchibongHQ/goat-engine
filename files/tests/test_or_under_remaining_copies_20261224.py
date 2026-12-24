"""Remaining Or Under fence copies judge the exact pairing.

The totals market named Over or Under is not a combo: its Over
side is lawful and its Under side is banned. Or Under combo
markets stay banned for every outcome, an Over outcome included.
These shapes pin the directive trace gate and slip contract copies
to the same judgement as the market register fence.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import directive_trace_gate
import slip_contract


SHAPES = [
    # (market, outcome, banned)
    ("Over or Under", "Over 2.5", False),
    ("Over or Under", "Under 2.5", True),
    ("Home Team Or Under X.5", "Yes", True),
    ("Home Team Or Under X.5", "Over 2.5", True),
    ("Away Team Or Under X.5", "Yes", True),
]


class RemainingCopiesTest(unittest.TestCase):
    def test_directive_trace_gate_shapes(self):
        for market, outcome, banned in SHAPES:
            leg = {"market": market, "outcome": outcome}
            self.assertEqual(
                directive_trace_gate._under_leg(leg), banned,
                (market, outcome))

    def test_slip_contract_shapes(self):
        for market, outcome, banned in SHAPES:
            leg = {"market": market, "outcome": outcome}
            self.assertEqual(
                slip_contract.is_under_direction(leg), banned,
                (market, outcome))


if __name__ == "__main__":
    unittest.main()
