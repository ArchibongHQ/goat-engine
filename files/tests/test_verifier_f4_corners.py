#!/usr/bin/env python3
"""Per-fix tests for the F4 verifier corner-recompute fix (3 Dec 2026).

F4: the verifier's corner recompute did NOT apply the engine's F1
venue shift (CORNER_HOME_ADVANTAGE 0.95 via corner_venue_adjust in
goat_scoring.py) and had NO total-corners recompute branch -- a total
pick was audited as one team's total. This file tests both:
  * venue shift: the picked team's expected rate moves by +/-0.475
    (home +, away -), and the for-only floor moves with it;
  * total branch: a "Total Corners" pick is audited as the sum of
    both teams' venue-adjusted rates (shifts cancel), with a
    both-teams for-only floor.

Expected values are computed by INDEPENDENT Poisson code in this file
(math.exp / math.factorial) -- never from the verifier itself.
Enrichment is read from the 3 Dec 2026 v2 regen board (read-only).

Run from the pipeline files dir:
  python3 -m unittest tests.test_verifier_f4_corners -v
"""

import math
import os
import sys
import unittest
from ci_skip import load_json_file, require_path_or_skip

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # pipeline files dir

from engine import goal_verifier_evidence as gve  # noqa: E402

ENRICH_PATH = ("~/workspace/daily-runs/2026-12-03/regen_phase1_v2/"
               "enrichment_v2.json")
require_path_or_skip(ENRICH_PATH)

ENRICH = load_json_file(ENRICH_PATH)

SHIFT = 0.475  # CORNER_HOME_ADVANTAGE (0.95) / 2, per corner_venue_adjust


def _poisson_over(lam, line):
    """P(X >= line+1) for Poisson(lam); line is x.5 (4.5 -> need >= 5)."""
    k = int(line) + 1
    s = 0.0
    for i in range(k):
        s += math.exp(-lam) * lam ** i / math.factorial(i)
    return (1.0 - s) * 100.0


def _verdict(market, outcome, specifier, raw_prob):
    return {"market": market, "outcome": outcome, "specifier": specifier,
            "raw_prob": raw_prob, "home": "H", "away": "A"}


class TestF4VenueShift(unittest.TestCase):
    def test_constant_matches_engine(self):
        self.assertEqual(gve.CORNER_HOME_ADVANTAGE, 0.95)
        self.assertAlmostEqual(gve.CORNER_HOME_ADVANTAGE / 2.0, SHIFT)

    def test_toluca_home_over_45(self):
        # Toluca home for 6.0 / away against 5.4 -> (6.0+5.4)/2 + 0.475
        # = 6.175. Before F4 the venue shift was missing (expected
        # 5.70, recomp 67.3%) and the for-only flag fired fatally.
        enr = ENRICH["sr:match:77357950"]
        v = _verdict("Home Team Total Corners", "Over 4.5", "total=4.5", 83.4)
        prob, basis, flags = gve.recompute_corners(v, enr)
        self.assertAlmostEqual(prob, _poisson_over(6.175, 4.5), delta=0.15)
        self.assertNotIn("CORNERS_FOR_CONTRADICTS", flags)
        self.assertIn("venue +0.475", basis)
        # Delta vs claimed 83.4 is now < 10 (WEAKLY), not NOT_SUPPORTED.
        self.assertLess(abs(prob - 83.4), 10.0)

    def test_cruzeiro_home_over_35(self):
        # Cruzeiro home for 5.2 / away against 7.2 -> (5.2+7.2)/2 + 0.475
        # = 6.675. Before F4 the for-only flag fired fatally even
        # though the main delta was only 1.35pts.
        enr = ENRICH["sr:match:66887228"]
        v = _verdict("Home Team Total Corners", "Over 3.5", "total=3.5", 87.9)
        prob, basis, flags = gve.recompute_corners(v, enr)
        self.assertAlmostEqual(prob, _poisson_over(6.675, 3.5), delta=0.15)
        self.assertNotIn("CORNERS_FOR_CONTRADICTS", flags)
        self.assertIn("venue +0.475", basis)

    def test_away_pick_shifts_down(self):
        # Paranaense away for 6.4 / home against 3.6 -> (6.4+3.6)/2
        # - 0.475 = 4.525. The away shift lowers the expected rate.
        enr = ENRICH["sr:match:66887232"]
        v = _verdict("Away Team Total Corners", "Over 3.5", "total=3.5", 75.2)
        prob, basis, flags = gve.recompute_corners(v, enr)
        self.assertAlmostEqual(prob, _poisson_over(4.525, 3.5), delta=0.15)
        self.assertIn("venue -0.475", basis)


class TestF4TotalCorners(unittest.TestCase):
    def test_total_routes_to_corners_family(self):
        self.assertEqual(
            gve.normalise_family({"market": "Total Corners"}), "corners")

    def test_cruzeiro_total_over_95(self):
        # Cruzeiro total: home (5.2 for + 7.2 opp-against)/2 + 0.475
        # = 6.675; away (9.2 for + 4.6 opp-against)/2 - 0.475 = 6.425;
        # total 13.10. Before F4 this was audited as the AWAY team's
        # total (recomp 16.0%, delta 64.7, NOT_SUPPORTED).
        enr = ENRICH["sr:match:66887228"]
        v = _verdict("Total Corners", "Over 9.5", "total=9.5", 80.6)
        prob, basis, flags = gve.recompute_corners(v, enr)
        self.assertAlmostEqual(prob, _poisson_over(13.10, 9.5), delta=0.15)
        self.assertNotIn("CORNERS_FOR_CONTRADICTS", flags)
        self.assertIn("corners total 9.5", basis)
        self.assertLess(abs(prob - 80.6), 5.0)

    def test_total_for_only_floor_sums_both_teams(self):
        # Synthetic low-corner fixture: both teams for 2.0 / against
        # 2.0. For-only total = 4.0, P(total >= 10) ~ 0.3%; a claim
        # of 50% contradicts it by ~50pts, so the fatal flag fires.
        # This proves the for-only floor exists for total picks and
        # sums both teams' for averages.
        enr = {"non_goal_rates": {
            "home": {"corners": {"for_avg": 2.0, "against_avg": 2.0,
                                 "for_n": 5},
                     "matches_with_data": 5},
            "away": {"corners": {"for_avg": 2.0, "against_avg": 2.0,
                                 "for_n": 5},
                     "matches_with_data": 5},
        }}
        v = _verdict("Total Corners", "Over 9.5", "total=9.5", 50.0)
        prob, basis, flags = gve.recompute_corners(v, enr)
        self.assertIn("CORNERS_FOR_CONTRADICTS", flags)
        self.assertLess(prob, 5.0)


class TestF4RemainingKnownCases(unittest.TestCase):
    def test_all_eight_remeasured_picks(self):
        # Every re-measured corner pick's recompute, from the
        # independent Poisson value, with the venue shift applied.
        cases = [
            # (eventId, market, outcome, line, claimed, lam, side)
            ("sr:match:66887232", "Away Team Total Corners", "Over 3.5",
             3.5, 75.2, 4.525, "away"),
            ("sr:match:66887220", "Away Team Total Corners", "Over 3.5",
             3.5, 80.1, 6.225, "away"),
            ("sr:match:66887234", "Away Team Total Corners", "Over 3.5",
             3.5, 89.0, 7.225, "away"),
            ("sr:match:77287398", "Away Team Total Corners", "Over 3.5",
             3.5, 84.2, 5.425, "away"),
            ("sr:match:77285580", "Home Team Total Corners", "Over 3.5",
             3.5, 86.4, 5.975, "home"),
        ]
        for eid, market, outcome, line, claimed, lam, _side in cases:
            with self.subTest(eid=eid):
                v = _verdict(market, outcome, "total=%.1f" % line, claimed)
                prob, _basis, flags = gve.recompute_corners(v, ENRICH[eid])
                self.assertAlmostEqual(
                    prob, _poisson_over(lam, line), delta=0.15)
                # No fatal for-only flag on any of the five.
                self.assertNotIn("CORNERS_FOR_CONTRADICTS", flags)


if __name__ == "__main__":
    unittest.main()
