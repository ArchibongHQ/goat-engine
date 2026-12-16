#!/usr/bin/env python3
"""Issue 454: one lb_ev definition, push included, stamps together.

Before: verdict stamp (sd from chance, xG multiplier default 1.25,
push omitted) vs themed/backfill compute_lb (sd from p_shrunk, thin
widening only, push omitted). A leg could be clean at booking and
not on the board. After: leg_parity.compute_lb is the one function,
lb_ev = lb_chance * odds + p_push - 1, lb_basis stamped, and the
clean floor never double-counts push on either basis.
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import leg_parity as lp


def _leg(**kw):
    leg = {"eventId": "e1", "market": "Handicap", "outcome": "Home (-1.0)",
           "specifier": "hcp=-1", "odds": 2.0, "c_hat": 60.0,
           "confidence": 60.0, "confidence_calibrated": 60.0,
           "implied_prob": 55.0, "p_push": 0.20, "ev_value": 40.0,
           "xg_bucket": "xg_fallback"}
    leg.update(kw)
    return leg


class TestLbBasis454(unittest.TestCase):
    def test_identity_includes_push(self):
        out = lp.compute_lb(_leg())
        self.assertEqual(out["lb_basis"], "push_included_v2")
        expect = out["lb_chance"] * 2.0 + 0.20 - 1.0
        self.assertAlmostEqual(out["lb_ev"], expect, places=3)

    def test_sd_from_chance_with_bucket_multiplier(self):
        out = lp.compute_lb(_leg())
        expect_sd = math.sqrt(0.6 * 0.4 / 30.0) * 1.25
        self.assertAlmostEqual(out["lb_sd"], expect_sd, places=3)
        out_real = lp.compute_lb(_leg(xg_bucket="xg_real"))
        self.assertAlmostEqual(out_real["lb_sd"],
                               math.sqrt(0.6 * 0.4 / 30.0), places=3)

    def test_clean_floor_never_double_counts_push(self):
        leg = _leg()
        leg.update(lp.compute_lb(leg))
        self.assertAlmostEqual(lp.push_corrected_lb_ev(leg),
                               leg["lb_ev"], places=4)
        legacy = _leg(lb_ev=leg["lb_ev"] - 0.20)
        legacy.pop("lb_basis", None)
        self.assertAlmostEqual(lp.push_corrected_lb_ev(legacy),
                               leg["lb_ev"], places=3)
        self.assertEqual(lp.clean_lb_ok("top_5", leg),
                         lp.clean_lb_ok("top_5", legacy))

    def test_verdict_stamp_equals_booking_reprice(self):
        import audit_live_wiring as alw
        v = _leg()
        alw.restamp_selection(v)
        booked = lp.compute_lb(_leg(), odds=2.0)
        self.assertAlmostEqual(v["lb_ev"], booked["lb_ev"], places=4)
        self.assertAlmostEqual(v["lb_chance"], booked["lb_chance"],
                               places=4)
        self.assertEqual(v["lb_basis"], "push_included_v2")

    def test_themed_unstamped_leg_gets_stamps(self):
        leg = _leg(sourced_from="family_best_line")
        lp.ensure_lb_fields(leg)
        for key in ("lb_ev", "lb_chance", "lb_sd", "lb_basis"):
            self.assertIsNotNone(leg.get(key), key)

    def test_proof_identity_uses_basis(self):
        leg = _leg()
        leg.update(lp.compute_lb(leg))
        self.assertNotIn("lb_ev_identity_mismatch",
                         lp.leg_probability_truth_violations(leg))
        stale = dict(leg, lb_ev=leg["lb_ev"] - 0.20)
        self.assertIn("lb_ev_identity_mismatch",
                      lp.leg_probability_truth_violations(stale))


class TestReviewerLbBasis454(unittest.TestCase):
    """Separate reviewer checks from the issue acceptance text."""

    def test_no_push_leg_unchanged_basis_math(self):
        out = lp.compute_lb(_leg(p_push=0.0))
        self.assertAlmostEqual(
            out["lb_ev"], out["lb_chance"] * 2.0 - 1.0, places=3)

    def test_missing_chance_still_unpriceable(self):
        self.assertEqual(lp.compute_lb(_leg(c_hat=None,
                                            confidence=None)), {})


if __name__ == "__main__":
    unittest.main()
