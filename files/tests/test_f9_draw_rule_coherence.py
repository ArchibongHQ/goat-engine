#!/usr/bin/env python3
"""Tests for the F9 draw rule + coherence check.

The draw rule (PredictLix form: even match within 10 pts + draw
probability >= 25% -> Draw eligible) beats argmax on held-out
log-loss (+0.0130 nats, 95% CI [+0.0098, +0.0162], pooled n=31,327;
+0.0135 on the F6 DC grid triple) with draw rate 23.25% vs base
26.08%. The flag defaults OFF. Full record:
week3/f9/LANDING-RECORD-F9.md.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # files/

import draw_rule as dr
import coherence_check as cc


class TestDrawRule(unittest.TestCase):
    def setUp(self):
        self._saved = dr.DRAW_RULE_ENABLED

    def tearDown(self):
        dr.DRAW_RULE_ENABLED = self._saved

    def test_flag_is_on(self):
        # D-60 (10 Dec 2026): F9 activated together with the
        # golden-master re-pin. Draw is eligible when the rule fires.
        self.assertTrue(dr.DRAW_RULE_ENABLED)

    def test_rule_fires_on_an_even_likely_draw(self):
        # |0.38 - 0.35| = 0.03 <= 0.10 and pd 0.27 >= 0.25.
        self.assertTrue(dr.draw_rule_fires(0.38, 0.27, 0.35))

    def test_rule_does_not_fire_when_the_match_is_not_even(self):
        # |0.55 - 0.20| = 0.35 > 0.10.
        self.assertFalse(dr.draw_rule_fires(0.55, 0.25, 0.20))

    def test_rule_does_not_fire_when_the_draw_is_unlikely(self):
        # Even match (|0.38 - 0.36| = 0.02) but pd 0.20 < 0.25.
        self.assertFalse(dr.draw_rule_fires(0.38, 0.20, 0.36))

    def test_boundary_is_inclusive(self):
        self.assertTrue(dr.draw_rule_fires(0.40, 0.25, 0.30))
        self.assertFalse(dr.draw_rule_fires(0.40, 0.249, 0.30))

    def test_eligible_is_false_with_the_flag_off(self):
        dr.DRAW_RULE_ENABLED = False
        self.assertFalse(dr.draw_eligible(0.38, 0.27, 0.35))

    def test_eligible_follows_the_rule_with_the_flag_on(self):
        dr.DRAW_RULE_ENABLED = True
        self.assertTrue(dr.draw_eligible(0.38, 0.27, 0.35))
        self.assertFalse(dr.draw_eligible(0.55, 0.25, 0.20))


class TestCoherenceCheck(unittest.TestCase):
    def test_over_2_5_and_0_0_are_disjoint(self):
        # The FIX-PLAN example: Over 2.5 {h+a>=3} vs 0-0 {(0,0)}.
        hits = cc.check_views([
            ("engine", "Over/Under", "Over 2.5", "total=2.5"),
            ("story", "Correct Score", "0-0", ""),
        ])
        self.assertEqual(len(hits), 1)

    def test_home_win_and_away_win_are_disjoint(self):
        hits = cc.check_views([
            ("engine", "1X2", "Home", ""),
            ("story", "1X2", "Away", ""),
        ])
        self.assertEqual(len(hits), 1)

    def test_consistent_views_do_not_conflict(self):
        hits = cc.check_views([
            ("engine", "Over/Under", "Over 2.5", "total=2.5"),
            ("story", "1X2", "Home", ""),
        ])
        self.assertEqual(hits, [])

    def test_half_level_and_corners_are_unmappable_not_violations(self):
        hits = cc.check_views([
            ("engine", "2nd Half - Total", "Over 1.5", "total=1.5"),
            ("story", "Home Team Total Corners", "Over 4.5", "total=4.5"),
        ])
        self.assertEqual(hits, [])

    def test_grid_over_2_5_pick_below_50_is_a_c1_violation(self):
        # Low-scoring grid: P(Over 2.5) well under 50%.
        out = cc.check_fixture(0.9, 0.7, -0.042, [
            ("engine", "Over/Under", "Over 2.5", "total=2.5",
             "p_over_2_5"),
        ])
        self.assertEqual(len(out["c1"]), 1)
        self.assertEqual(out["c2"], [])

    def test_grid_modal_1x2_pick_is_not_a_c1_violation(self):
        out = cc.check_fixture(1.8, 0.9, -0.042, [
            ("engine", "1X2", "Home", "", "p_home"),
        ])
        self.assertEqual(out["c1"], [])
        self.assertEqual(out["c2"], [])

    def test_derive_from_grid_is_one_matrix(self):
        grid = cc.derive_from_grid(1.5, 1.0, -0.042)
        self.assertAlmostEqual(
            grid["p_home"] + grid["p_draw"] + grid["p_away"], 1.0,
            places=3)
        self.assertTrue(grid["under_2_5_is_internal_only"])


if __name__ == "__main__":
    unittest.main()
