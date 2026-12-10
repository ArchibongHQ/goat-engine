#!/usr/bin/env python3
"""Tests for the D-61 C1 revision (Dec 2026).

Decision (Peter, 10 Dec 2026, "decide and proceed"): the C1
modal-outcome requirement was the problem, not the engine. A 1X2
pick is NOT a violation merely because another outcome is more
likely — a value pick on an underdog is coherent with the grid when
the grid itself prices it above the odds-implied probability.

Revised C1 flags a pick ONLY when the grid contradicts it:
  (a) no edge by the grid's own numbers — odds given and the grid
      probability is at or below the odds-implied probability
      (grid_prob <= 1/odds); or
  (b) direction contradicted — for binary markets (Over/Under,
      BTTS) the grid probability is below 50%, i.e. the grid
      favours the exact opposite of the pick.
Without odds a 1X2 pick cannot be judged on edge and is not
flagged; the binary <50% rule needs no odds and is unchanged.

Pinned fixtures (D-61 screen, 9+10 Dec 2026 boards):
  sr:match:77648738 Benkovski Isperih v FC Riltsi — 1X2 Away @5.9,
    grid p_away 0.2575 (lh 1.9, la 1.3), odds-implied 0.1695.
  sr:match:77600362 CSD Xelaju MC v Antigua GFC — 1X2 Away @5.1,
    grid p_away 0.3229 (lh 1.14, la 1.04), odds-implied 0.1961.
Both were C1 violations under the old modal rule; both are
non-violations under the revised rule.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # files/

import coherence_check as cc

RHO = -0.042  # F6 fitted pooled rho (tier1_ratings.py: RHO)


class TestD61C1Revision(unittest.TestCase):
    def test_benkovski_away_is_not_a_c1_violation(self):
        # sr:match:77648738, 9 Dec 2026. Grid 0.2575 > implied 0.1695.
        grid = cc.derive_from_grid(1.9, 1.3, RHO)
        self.assertAlmostEqual(grid["p_away"], 0.2575, places=4)
        out = cc.check_fixture(1.9, 1.3, RHO, [
            ("board", "1X2", "Away", "", "p_away", 5.9),
        ])
        self.assertEqual(out["c1"], [])

    def test_xelaju_away_is_not_a_c1_violation(self):
        # sr:match:77600362, 10 Dec 2026. Grid 0.3229 > implied 0.1961.
        grid = cc.derive_from_grid(1.14, 1.04, RHO)
        self.assertAlmostEqual(grid["p_away"], 0.3229, places=4)
        out = cc.check_fixture(1.14, 1.04, RHO, [
            ("board", "1X2", "Away", "", "p_away", 5.1),
        ])
        self.assertEqual(out["c1"], [])

    def test_no_edge_1x2_pick_is_a_c1_violation(self):
        # Control: same Xelaju grid, Home @1.5. Grid 0.3734 is at/below
        # the odds-implied 0.6667 — no edge by the grid's own numbers.
        out = cc.check_fixture(1.14, 1.04, RHO, [
            ("board", "1X2", "Home", "", "p_home", 1.5),
        ])
        self.assertEqual(len(out["c1"]), 1)
        self.assertEqual(out["c1"][0][1], ("1X2", "Home", ""))

    def test_1x2_pick_without_odds_is_not_flagged(self):
        # 5-tuples (no odds) still work: without odds the edge test
        # cannot run, and the modal rule is gone, so no C1 flag.
        out = cc.check_fixture(1.9, 1.3, RHO, [
            ("board", "1X2", "Away", "", "p_away"),
        ])
        self.assertEqual(out["c1"], [])

    def test_btts_below_50_still_flags_without_odds(self):
        # Prong (b) is unchanged: BTTS Yes on the Xelaju grid is
        # 0.4454 < 0.5 — the grid favours the exact opposite.
        out = cc.check_fixture(1.14, 1.04, RHO, [
            ("board", "BTTS", "Yes", "", "p_btts_yes"),
        ])
        self.assertEqual(len(out["c1"]), 1)

    def test_binary_below_50_flags_even_when_edge_exists(self):
        # Low-scoring grid: P(Over 2.5) 0.2166 < 0.5, but odds 5.0
        # imply 0.20, so edge exists by the grid — prong (a) does not
        # fire, prong (b) still does.
        out = cc.check_fixture(0.9, 0.7, RHO, [
            ("board", "Over/Under", "Over 2.5", "total=2.5",
             "p_over_2_5", 5.0),
        ])
        self.assertEqual(len(out["c1"]), 1)


if __name__ == "__main__":
    unittest.main()
