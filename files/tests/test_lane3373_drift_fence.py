"""Drift fence removal: Peter 24 Dec 2026, drift flags, never drops."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import leg_parity as lp  # noqa: E402


def leg(odds=2.0):
    return {"odds": odds, "confidence": 60.0, "market": "Over 1.5",
            "outcome": "Over", "parity": {"ok": True}}


class DriftFence(unittest.TestCase):
    def test_adverse_kept_flagged(self):
        self.assertTrue(lp.drift_admission_ok("steady_2", leg(), 1.40))
        self.assertEqual(lp.drift_flag(leg(), 1.40), "adverse_bind_drift")

    def test_favourable_and_boundary_kept_flagged(self):
        self.assertTrue(lp.drift_admission_ok("steady_2", leg(), 2.60))
        self.assertEqual(lp.drift_flag(leg(), 2.60), "favourable_bind_drift")
        self.assertTrue(lp.drift_admission_ok("steady_2", leg(), 1.50))
        self.assertEqual(lp.drift_flag(leg(), 1.50), "bind_drift_25pct")

    def test_missing_price_refused_named(self):
        self.assertFalse(lp.drift_admission_ok("steady_2", leg(), None))
        self.assertEqual(
            lp.bound_admission_reason("steady_2", leg(), None),
            "bound_odds_missing")


if __name__ == "__main__":
    unittest.main()
