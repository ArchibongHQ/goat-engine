#!/usr/bin/env python3
"""B3 closeout 18 Dec 2026: one NOT_SUPPORTED leg booked on the
Lottery ticket. Condition is zero on any slip, Lottery included,
no exception. The label can sit in several places: the direct
evidence_verdict stamp, engine_selfcheck.evidence_audit, the leg
itself when a family alternative is judged against its fixture
verdict, or goal_verifier.evidence_audit. Every admission path
must read all of them and fail closed: builder eligibility,
slip_admission, the final fence, and the booking backfill gate
in leg_parity. Thin data is blocked the same way.
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import leg_parity  # noqa: E402
import slip_builder  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")


def mk(i=1, **kw):
    v = {
        "eventId": "sr:match:930000%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Synthetic League", "level": "Senior",
        "kickoff_wat": "2026-12-19 12:00:00+01:00",
        "verdict": "SELECTION", "market": "Over/Under",
        "outcome": "Over 2.5", "odds": 1.50, "raw_prob": 65.0,
        "combined_score": 60.0, "confidence": 65.0,
        "implied_prob": 66.7, "market_family": "totals",
        "value_edge": 5.0, "thin_data": False,
        "lb_ev": 0.05, "lb_chance": 0.70, "ev_value": 5.0,
        "early_pass_done": False, "pivoted": False,
        "specifier": "total=2.5", "market_id": "18",
        "story_disagrees": False,
        "goal_verifier": {
            "action": "KEEP", "trigger": "NONE",
            "evidence_audit": {"verdict": "SUPPORTED"},
        },
    }
    v.update(kw)
    return v


class TestAuditLabelLocations(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def assert_blocked_everywhere(self, v):
        self.assertEqual(slip_builder.audit_verdict(v),
                         "NOT_SUPPORTED")
        ok, reason = slip_builder.eligibility(v, self.cfg)
        self.assertFalse(ok)
        self.assertEqual(reason, "audit_not_supported")
        for cat in ("lottery_ticket", "steady_2", None):
            ok, reasons = slip_builder.slip_admission(
                v, self.cfg, cat)
            self.assertFalse(ok, cat)
            self.assertIn("audit_not_supported", reasons)
        self.assertFalse(
            leg_parity.slip_admission_ok("lottery_ticket", v))
        self.assertIn(
            "audit_not_supported",
            leg_parity.admission_reasons("lottery_ticket", v))

    def test_goal_verifier_label(self):
        v = mk()
        v["goal_verifier"]["evidence_audit"]["verdict"] = \
            "NOT_SUPPORTED"
        self.assert_blocked_everywhere(v)

    def test_direct_evidence_verdict_stamp(self):
        v = mk(evidence_verdict="NOT_SUPPORTED")
        self.assert_blocked_everywhere(v)

    def test_engine_selfcheck_label(self):
        v = mk(engine_selfcheck={
            "evidence_audit": {"verdict": "NOT_SUPPORTED"}})
        self.assert_blocked_everywhere(v)

    def test_alt_leg_label_against_supported_verdict(self):
        verdict = mk(2)
        leg = mk(2, evidence_verdict="NOT_SUPPORTED",
                 sourced_from="family_best_line")
        ok, reasons = slip_builder.slip_admission(
            leg, self.cfg, "lottery_ticket", verdict=verdict)
        self.assertFalse(ok)
        self.assertIn("audit_not_supported", reasons)

    def test_supported_leg_still_admitted(self):
        v = mk()
        self.assertEqual(slip_builder.audit_verdict(v), "SUPPORTED")
        ok, _ = slip_builder.slip_admission(
            v, self.cfg, "lottery_ticket")
        self.assertTrue(ok)


class TestThinBlockedLotteryBackfill(unittest.TestCase):
    def test_thin_leg_fails_booking_gate(self):
        v = mk(thin_data=True)
        self.assertFalse(
            leg_parity.slip_admission_ok("lottery_ticket", v))
        self.assertIn(
            "thin_data",
            leg_parity.admission_reasons("lottery_ticket", v))


class TestFinalFenceLottery(unittest.TestCase):
    def test_fence_drops_not_supported_lottery_leg(self):
        bad = mk(3, evidence_verdict="NOT_SUPPORTED")
        good = mk(4)
        out = {"lottery_ticket": {"legs": [bad, good],
                                  "notes": []}}
        dropped = slip_builder.apply_slip_blocking_fence(
            out, [bad, good], self.cfg if hasattr(self, "cfg")
            else slip_builder.load_config(CONFIG))
        self.assertEqual(dropped.get("lottery_ticket"), 1)
        legs = out["lottery_ticket"]["legs"]
        self.assertEqual([l["eventId"] for l in legs],
                         [good["eventId"]])


if __name__ == "__main__":
    unittest.main()
