"""Drift fence removal: Peter 24 Dec 2026, drift flags, never drops."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import leg_parity as lp  # noqa: E402
import v2_verifier as vv  # noqa: E402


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

    def test_verifier_has_no_orphan_drift_constant(self):
        self.assertFalse(hasattr(vv, "DRIFT_MAX"))

    def test_verifier_passes_large_drift(self):
        now = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
        identity = "E1|Over 2.5|yes"
        chance = 0.64
        frozen = [{"identity": identity, "model_p": 0.8, "fair_p": 0.6}]
        card = [{"identity": identity, "chance": chance, "odds": 1.8}]
        slip = [dict(card[0], kickoff=now + timedelta(seconds=3600),
                     value=chance * 1.8 - 1.0, bound_odds=1.20)]
        body = {"slip_id": "S1", "legs": [identity],
                "audited_at": now.isoformat()}
        manifest = dict(body, manifest_hash=vv.manifest_hash(body))
        result = vv.verify_run(frozen, card, slip, manifest, now)
        self.assertEqual(result["verdict"], "pass")


if __name__ == "__main__":
    unittest.main()
