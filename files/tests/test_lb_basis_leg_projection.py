"""lb_basis must ride into slips.json with the lb stamp it describes.

17 Dec 2026 board: verdicts carried lb_basis=push_included_v2
(lb_ev = lb_chance*odds + p_push - 1, issue 454), but both leg
projections (slip_builder.LEG_FIELDS, build_report._LEG_FIELDS)
dropped lb_basis. Every shipped push leg then failed R31
lb_ev_identity_mismatch (20 FAILs, 5 fixtures), and
push_corrected_lb_ev reading slips.json double-counted the push.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import build_report  # noqa: E402
import leg_parity  # noqa: E402
import slip_builder  # noqa: E402


def push_leg():
    # Sabah Masazir v Sumgayit FK, 17 Dec 2026 verdict values.
    # Test-change-reason: 31 Dec 2026, a recorded push only
    # prices a market that can push. The 17 Dec values below
    # carry p_push 0.223 in both the EV and lb identities, so
    # the fixture carries the Draw No Bet identity those
    # numbers claim, like a shipped leg. A clean sheet cannot
    # push, and keeping that name beside a push stamp is the
    # stale snapshot the probability truth gate now names.
    return {
        "eventId": "sr:match:73576778", "home": "Sabah Masazir",
        "away": "Sumgayit FK", "market": "Draw No Bet",
        "market_family": "draw_no_bet", "specifier": "",
        "outcome": "Away",
        "odds": 1.96, "confidence": 41.5, "c_hat": 41.5,
        "confidence_calibrated": 41.5, "ev_value": 3.6,
        "p_push": 0.223, "p_push_pct": 22.3, "push_split_known": True,
        "lb_chance": 0.317, "lb_ev": -0.1558, "lb_sd": 0.1057,
        "lb_shrink_weight": 0.7, "lb_rank_score": 0.317,
        "lb_basis": leg_parity.LB_BASIS,
        "combined_score": 50.0, "gate_labels": [],
    }


class TestLbBasisProjection(unittest.TestCase):
    def test_slip_builder_leg_object_keeps_lb_basis(self):
        out = slip_builder.leg_object(push_leg())
        self.assertEqual(out.get("lb_basis"), leg_parity.LB_BASIS)
        self.assertEqual(out.get("lb_sd"), 0.1057)
        self.assertEqual(out.get("lb_shrink_weight"), 0.7)

    def test_build_report_leg_object_keeps_lb_basis(self):
        out = build_report._leg_object(push_leg())
        self.assertEqual(out.get("lb_basis"), leg_parity.LB_BASIS)
        self.assertEqual(out.get("lb_sd"), 0.1057)
        self.assertEqual(out.get("lb_shrink_weight"), 0.7)

    def test_projected_push_leg_passes_probability_truth(self):
        for project in (slip_builder.leg_object,
                        build_report._leg_object):
            out = project(push_leg())
            self.assertEqual(
                leg_parity.leg_probability_truth_violations(out), [])

    def test_projected_push_leg_not_double_counted(self):
        for project in (slip_builder.leg_object,
                        build_report._leg_object):
            out = project(push_leg())
            self.assertEqual(
                leg_parity.push_corrected_lb_ev(out), -0.1558)


if __name__ == "__main__":
    unittest.main()
