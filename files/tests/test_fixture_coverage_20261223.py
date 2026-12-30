#!/usr/bin/env python3
"""Every selected fixture accounted for, 23 Dec 2026 directive.

Peter: all selected fixtures make slips, no fixture dropped;
slips fill planned odds when possible without padding; the
lottery ticket is overlap exempt, complete forty when
possible, filled second after 3 odds; 3 odds consistently
empty, lower the guard if that is the cause. Where kickoff,
not offered, No bet or clean fences make the literal reading
impossible, the fixture carries a named reason. Never a
silent drop.
"""
import copy
import os
import sys
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import run_checklist  # noqa: E402
import slip_builder  # noqa: E402
from test_ds19_slip_contract import BOOKING, leg  # noqa: E402


def build(vs):
    cfg = slip_builder.load_config()
    with mock.patch.object(slip_builder, "_early_overnight_legs",
                           return_value=None):
        return slip_builder.build_slips(
            copy.deepcopy(vs), None, cfg,
            regen_time=BOOKING.isoformat())


class FixtureCoverageTest(unittest.TestCase):
    def test_lottery_filled_second_after_three_odds(self):
        cfg = slip_builder.load_config()
        order = cfg["global"]["build_order"]
        self.assertEqual(order[:2],
                         ["three_odds", "lottery_ticket"])

    def test_lottery_complete_forty_and_no_silent_drop(self):
        # Forty five selected fixtures below the clean floor
        # but inside the lottery sanity fence.
        # Test-change-reason: Peter 29 Dec 2026 superseded the
        # 24 Dec discard, so these legs route to Lottery only.
        # The lottery ticket completes its forty aim and the
        # five beyond it carry the named lottery_full_40
        # reason. No fixture vanishes silently.
        vs = [leg(i, conf=80.0 - i * 0.1, odds=1.50,
                  lb_ev=-0.30) for i in range(45)]
        built = build(vs)
        self.assertEqual(len(built["lottery_ticket"]["legs"]), 40)
        cov = built["lottery_ticket"]["fixture_coverage"]
        self.assertEqual(cov["selected"], 45)
        self.assertEqual(cov["covered"], 40)
        self.assertEqual(len(cov["uncovered"]), 5)
        self.assertTrue(all(r["reason"] == "lottery_full_40"
                            for r in cov["uncovered"]))
        doc = slip_builder.slips_document(built)
        self.assertEqual(doc["fixture_coverage"]["selected"], 45)

    def test_thin_and_no_bet_named_not_dropped(self):
        vs = [leg(i, conf=80.0 - i, odds=1.50) for i in range(6)]
        vs.append(leg(90, conf=80.0, odds=1.50, thin_data=True))
        nb = leg(91, conf=80.0, odds=1.50)
        nb["verdict"] = "NO_BET"
        nb["no_bet_reason"] = "thin data"
        vs.append(nb)
        built = build(vs)
        cov = built["lottery_ticket"]["fixture_coverage"]
        self.assertEqual(cov["selected"], 7)
        self.assertEqual(cov["no_bet"], 1)
        reasons = {r["eventId"]: r["reason"]
                   for r in cov["uncovered"]}
        thin_id = vs[6]["eventId"]
        if thin_id in reasons:
            self.assertIn("thin", reasons[thin_id])
        self.assertEqual(
            cov["covered"] + len(cov["uncovered"]),
            cov["selected"])

    def test_three_odds_tier1_only_no_any_market_bridge(self):
        # Test-change-reason: 24 Dec 2026 directive audit found
        # no Peter approval for the Oracle odds3 any-market
        # bridge. Three Odds and Enhanced are Tier 1 Over 1.5
        # only, so with no events inventory to source Tier 1
        # prices both ship empty with the reason named, never
        # filled from clean legs of other markets.
        vs = [leg(i, conf=82.0 - i, odds=1.50) for i in range(8)]
        built = build(vs)
        self.assertEqual(built["three_odds"]["legs"], [])
        self.assertEqual(built["three_odds_enhanced"]["legs"], [])
        self.assertFalse(any(
            leg.get("sourced_from") == "oracle_odds3_bridge"
            for slip in built.values() if isinstance(slip, dict)
            for leg in slip.get("legs") or []))

    def test_checklist_fails_silent_drop_record(self):
        sdata = {"slips": [{"category": "lottery_ticket",
                            "legs": [leg(0)]}],
                 "fixture_coverage": {
                     "selected": 3, "covered": 1,
                     "uncovered": [{"eventId": "sr:match:2",
                                    "reason": "thin_data"}]}}
        status, evidence = run_checklist.fixture_coverage_check(
            sdata)
        self.assertEqual(status, "FAIL", evidence)
        sdata["fixture_coverage"]["uncovered"].append(
            {"eventId": "sr:match:3", "reason": ""})
        status, evidence = run_checklist.fixture_coverage_check(
            sdata)
        self.assertEqual(status, "FAIL", evidence)
        sdata["fixture_coverage"]["uncovered"][1]["reason"] = \
            "lottery_full_40"
        status, evidence = run_checklist.fixture_coverage_check(
            sdata)
        self.assertEqual(status, "PASS", evidence)


if __name__ == "__main__":
    unittest.main()
