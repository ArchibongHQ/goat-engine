#!/usr/bin/env python3
"""Independent reviewer (16 Dec flagged-PR gate): adversarial edges
for the unified lb basis that the author tests do not cover."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import leg_parity as lp


def _leg(**kw):
    leg = {"market": "Handicap", "outcome": "Home (-1.0)",
           "odds": 2.0, "c_hat": 60.0, "confidence": 60.0,
           "implied_prob": 55.0, "p_push": 0.20,
           "xg_bucket": "xg_fallback"}
    leg.update(kw)
    return leg


class TestReviewerLbEdges(unittest.TestCase):
    def test_double_chance_push_is_zero(self):
        out = lp.compute_lb(_leg(market="Double Chance",
                                 outcome="1X", p_push=0.20))
        self.assertAlmostEqual(
            out["lb_ev"], out["lb_chance"] * 2.0 - 1.0, places=3)

    def test_dnb_push_from_p_draw_percent(self):
        out = lp.compute_lb(_leg(market="Draw No Bet", p_push=None,
                                 p_draw=20.0))
        self.assertAlmostEqual(
            out["lb_ev"], out["lb_chance"] * 2.0 + 0.20 - 1.0,
            places=3)

    def test_legacy_leg_kept_stamp_corrected_once(self):
        leg = _leg(lb_ev=-0.30)
        lp.ensure_lb_fields(leg)
        # Test-change-reason: 2 Jan 2027 replay fix repairs a
        # push-omitted stamp so shipped leg carries judged
        # number and truthful basis, instead of dropping it.
        self.assertEqual(leg["lb_basis"], "push_included_v2")
        self.assertAlmostEqual(leg["lb_ev"], -0.10, places=4)
        self.assertAlmostEqual(lp.push_corrected_lb_ev(leg), -0.10,
                               places=4)

    def test_exact_floor_boundary_v2_admitted(self):
        # Test-change-reason: Peter 29 Dec 2026 superseded the
        # 24 Dec discard. At the exact floor the leg is
        # admitted clean with no penalty. One ten-thousandth
        # below it the leg routes to Lottery only, stamped
        # below_clean_floor with a ranking penalty.
        leg = _leg(lb_ev=lp.CLEAN_LB_FLOOR, lb_basis=lp.LB_BASIS)
        self.assertTrue(lp.clean_lb_ok("top_5", leg))
        self.assertFalse(lp.below_clean_floor(leg))
        self.assertEqual(lp.clean_floor_penalty_pts(leg), 0.0)
        leg["lb_ev"] = lp.CLEAN_LB_FLOOR - 0.0001
        self.assertFalse(lp.clean_lb_ok("top_5", leg))
        self.assertTrue(lp.clean_lb_ok("lottery_ticket", leg))
        self.assertTrue(lp.below_clean_floor(leg))
        self.assertGreater(lp.clean_floor_penalty_pts(leg), 0)
        self.assertIn("cautious value margin below",
                      lp.lottery_label("top_5", [leg]))


if __name__ == "__main__":
    unittest.main()
