#!/usr/bin/env python3
"""Replay3 gen1217: selfcheck cannot-derive cap and slip-build.

The 43 unjudged legs were not missing data. Every one carried
lambdas the audit could resolve, but the evidence audit had no
recompute arm for clean sheet, win to nil, Multiscores, Double
Chance and Total, first half Double Chance or half 1X2, so each
audited UNVERIFIABLE and the cap withheld the board. Oracle
prices every one of these from its score grid (marketsV3 shape
and half engines), so the audit now recomputes them the same
way instead of weakening the cap.

Slip-build failed on rank order in ev_plus_six and
lottery_ticket plus a missing fixture coverage census. The
census was on the lottery row; only the top level copy was
missing. The checklist now reads the row census and judges it
with the same silent drop rules.
"""
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from engine import goal_verifier_evidence as ge  # noqa: E402
import run_checklist  # noqa: E402


def verdict(market, outcome, family=None, raw=50.0, specifier=""):
    return {
        "eventId": "sr:match:1", "home": "Home", "away": "Away",
        "verdict": "SELECTION", "market": market, "outcome": outcome,
        "market_family": family, "specifier": specifier,
        "odds": 2.0, "raw_prob": raw, "implied_prob": 50.0,
        "confidence": raw, "value_edge": raw - 50.0,
        "raw_edge": raw - 50.0,
        "rationale": "lambda 1.60/1.10 cited",
        "score_breakdown": {"data": 70},
    }


def audit(v):
    return ge.audit_pick(
        v, enrichment={"goal_timing": {"home": {}, "away": {}}})


class CleanSheetAuditTest(unittest.TestCase):
    def test_full_time_clean_sheet_yes_and_no(self):
        # Home clean sheet Yes is P(away scores 0) = exp(-1.10).
        r = audit(verdict("Home Team Clean Sheet", "Yes",
                          "clean_sheet", raw=33.3))
        self.assertNotEqual(r["verdict"], "UNVERIFIABLE", r)
        self.assertAlmostEqual(r["recomputed_prob"],
                               math.exp(-1.10) * 100, delta=0.2)
        r = audit(verdict("Away Team Clean Sheet", "No",
                          "clean_sheet", raw=79.8))
        self.assertAlmostEqual(r["recomputed_prob"],
                               (1 - math.exp(-1.60)) * 100, delta=0.2)

    def test_win_to_nil(self):
        r = audit(verdict("Home Team Win To Nil", "Yes",
                          "clean_sheet", raw=25.0))
        self.assertNotEqual(r["verdict"], "UNVERIFIABLE", r)
        # P(home wins and away scores 0) on the grid.
        expect = sum(
            math.exp(-1.60) * 1.60 ** h / math.factorial(h)
            * math.exp(-1.10) for h in range(1, 13)) * 100
        self.assertAlmostEqual(r["recomputed_prob"], expect, delta=0.2)

    def test_half_clean_sheet_uses_half_lambda(self):
        r = audit(verdict("2nd Half - Away Clean Sheet", "Yes",
                          "clean_sheet", raw=50.0))
        self.assertNotEqual(r["verdict"], "UNVERIFIABLE", r)
        share = 1.0 - ge.SEASON_FIRST_HALF_SHARE
        self.assertAlmostEqual(r["recomputed_prob"],
                               math.exp(-1.60 * share) * 100, delta=0.5)


class OtherUnjudgedFamiliesTest(unittest.TestCase):
    def test_multiscores_draw_and_scorelines(self):
        r = audit(verdict("Multiscores", "Draw", None, raw=25.0))
        self.assertNotEqual(r["verdict"], "UNVERIFIABLE", r)
        r = audit(verdict("Multiscores", "1:0, 2:0 or 3:0", None,
                          raw=15.0))
        self.assertNotEqual(r["verdict"], "UNVERIFIABLE", r)
        expect = sum(
            math.exp(-1.60) * 1.60 ** h / math.factorial(h)
            * math.exp(-1.10) for h in (1, 2, 3)) * 100
        self.assertAlmostEqual(r["recomputed_prob"], expect, delta=0.2)

    def test_double_chance_and_total_routes_to_joint(self):
        v = verdict("Double Chance & Total", "Home/Away & Over 1.5",
                    "double_chance", raw=55.0, specifier="total=1.5")
        self.assertEqual(ge.normalise_family(v), "result_and_totals")
        r = audit(v)
        self.assertNotEqual(r["verdict"], "UNVERIFIABLE", r)

    def test_or_any_clean_sheet_stays_a_union(self):
        v = verdict("Draw Or Any Clean Sheet", "Yes",
                    "clean_sheet", raw=60.0)
        self.assertEqual(ge.normalise_family(v), "result_and_totals")
        self.assertNotEqual(audit(v)["verdict"], "UNVERIFIABLE")

    def test_first_half_double_chance(self):
        r = audit(verdict("1st Half - Double Chance", "Home or Draw",
                          "halves", raw=70.0))
        self.assertNotEqual(r["verdict"], "UNVERIFIABLE", r)

    def test_second_half_1x2_without_packet(self):
        r = audit(verdict("2nd Half - 1X2", "Draw", "halves",
                          raw=35.0))
        self.assertNotEqual(r["verdict"], "UNVERIFIABLE", r)


class FixtureCoverageRowCensusTest(unittest.TestCase):
    def _doc(self, uncovered):
        return {"slips": [{
            "category": "lottery_ticket", "legs": [{"eventId": "a"}],
            "fixture_coverage": {
                "selected": 2, "covered": 1,
                "uncovered": uncovered}}]}

    def test_row_census_is_read_and_judged(self):
        status, evidence = run_checklist.fixture_coverage_check(
            self._doc([{"eventId": "b", "reason": "kickoff"}]))
        self.assertEqual(status, "PASS", evidence)

    def test_row_census_silent_drop_still_fails(self):
        status, evidence = run_checklist.fixture_coverage_check(
            self._doc([{"eventId": "b", "reason": ""}]))
        self.assertEqual(status, "FAIL", evidence)


if __name__ == "__main__":
    unittest.main()
