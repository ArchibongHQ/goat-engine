"""Draw No Bet value basis regression, 23 Dec 2026."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import release_gates


class DnbValueBasis(unittest.TestCase):
    def test_conditional_value_edge_not_quarantined(self):
        leg = {"market": "Draw No Bet", "outcome": "Home",
               "odds": 1.02, "confidence": 78.0, "c_hat": 78.0,
               "c_hat_value_prob": 90.4, "raw_prob": 90.4,
               "implied_prob": 97.0, "value_edge": -6.6,
               "raw_edge": -6.6, "ev_value": -6.8,
               "p_push_pct": 13.7}
        result = release_gates.quarantine_check(leg)
        self.assertNotIn("edge_inconsistent", result["reasons"])


if __name__ == "__main__":
    unittest.main()
