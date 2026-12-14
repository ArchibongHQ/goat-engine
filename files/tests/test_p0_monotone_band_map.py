#!/usr/bin/env python3
"""Reviewer tests for the monotone band map (P0-1).

The step band map is non-monotone at band boundaries and can emit
negative adjusted probabilities: on PLAN_BANDS, 69.99 -> 60.99 but
70.00 -> 58.00, and 5 -> -28. The fitted F7 table (the live one)
steps backwards at 30: 29.99 -> 30.99 but 30.00 -> 29.30. The
replacement is piecewise linear through PAVA-pooled band-midpoint
anchors, clipped to [1, 99], live by default from 14 Dec 2026;
GOAT_MONOTONE_BAND_MAP=0 is the kill switch back to the step map.
"""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # files/: goat_scoring.py

import goat_scoring as gs


class MonotoneBandMapTest(unittest.TestCase):
    def setUp(self):
        self._saved_f7 = gs.F7_INTERIM_ENABLED
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("GOAT_MONOTONE_BAND_MAP", None)

    def tearDown(self):
        gs.F7_INTERIM_ENABLED = self._saved_f7

    def test_live_by_default_with_kill_switch(self):
        self.assertTrue(gs.monotone_band_map_enabled())
        for val in ("1", "true", "YES"):
            os.environ["GOAT_MONOTONE_BAND_MAP"] = val
            self.assertTrue(gs.monotone_band_map_enabled(), val)
        for val in ("0", "false", "NO"):
            os.environ["GOAT_MONOTONE_BAND_MAP"] = val
            self.assertFalse(gs.monotone_band_map_enabled(), val)

    def test_kill_switch_is_the_step_map_unchanged(self):
        os.environ["GOAT_MONOTONE_BAND_MAP"] = "0"
        gs.F7_INTERIM_ENABLED = False
        self.assertEqual(gs.band_gap(69.99), 9)
        self.assertEqual(gs.band_gap(70.0), 12)
        self.assertEqual(gs.band_gap(5), 33)
        gs.F7_INTERIM_ENABLED = True
        self.assertEqual(gs.band_gap(29.99), -1.0)
        self.assertEqual(gs.band_gap(30.0), 0.7)

    def test_property_monotone_and_bounded_both_tables(self):
        for table in (gs.PLAN_BANDS, gs.F7_INTERIM_BANDS):
            prev = None
            for i in range(0, 10001):  # 0..100 step 0.01
                x = i / 100.0
                y = gs.monotone_calibrated_pct(x, table)
                self.assertGreaterEqual(y, 1.0, (table, x))
                self.assertLessEqual(y, 99.0, (table, x))
                if prev is not None:
                    self.assertGreaterEqual(y, prev, (table, x))
                prev = y

    def test_audit_boundary_points_plan_table(self):
        f = lambda x: gs.monotone_calibrated_pct(x, gs.PLAN_BANDS)
        # Step map: 60.99 then 58.00 (backwards). Monotone map must not.
        self.assertLessEqual(f(69.99), f(70.0))
        self.assertAlmostEqual(f(70.0), 59.5, places=6)
        # Step map: 5 -> -28. No negative probabilities.
        self.assertGreaterEqual(f(5), 1.0)
        self.assertEqual(f(0), 1.0)

    def test_live_f7_boundary_at_30(self):
        f = lambda x: gs.monotone_calibrated_pct(x, gs.F7_INTERIM_BANDS)
        # Step map: 30.99 then 29.30 (backwards).
        self.assertLessEqual(f(29.99), f(30.0))

    def test_no_jumps_at_band_boundaries(self):
        for table in (gs.PLAN_BANDS, gs.F7_INTERIM_BANDS):
            for boundary in range(10, 100, 10):
                jump = abs(gs.monotone_calibrated_pct(boundary, table)
                           - gs.monotone_calibrated_pct(boundary - 0.01, table))
                self.assertLess(jump, 0.1, (table, boundary))

    def test_midpoints_preserved_where_not_clipped(self):
        for table in (gs.PLAN_BANDS, gs.F7_INTERIM_BANDS):
            for low, high, _label, discount in table:
                mid = (low + high) / 2.0 * 100.0
                expected = mid - discount
                if 1.0 <= expected <= 99.0:
                    self.assertAlmostEqual(
                        gs.monotone_calibrated_pct(mid, table), expected,
                        places=6)

    def test_pava_pools_a_violating_table(self):
        # Adjusted anchors 40, 10, 50: the first two must pool to 25.
        table = [(0.0, 0.2, "a", -30.0), (0.2, 0.4, "b", 20.0),
                 (0.4, 1.0001, "c", 20.0)]
        self.assertAlmostEqual(gs.monotone_calibrated_pct(10, table), 25.0)
        self.assertAlmostEqual(gs.monotone_calibrated_pct(30, table), 25.0)
        prev = None
        for i in range(0, 10001):
            y = gs.monotone_calibrated_pct(i / 100.0, table)
            if prev is not None:
                self.assertGreaterEqual(y, prev)
            prev = y

    def test_band_gap_live_is_the_monotone_map(self):
        for f7 in (False, True):
            gs.F7_INTERIM_ENABLED = f7
            prev = None
            for i in range(0, 10001):
                x = i / 100.0
                y = x - gs.band_gap(x)
                self.assertTrue(1.0 <= y <= 99.0, (f7, x, y))
                if prev is not None:
                    self.assertGreaterEqual(y, prev, (f7, x))
                prev = y

    def test_confidence_clip_live_1_99_kill_switch_0_100(self):
        gs.F7_INTERIM_ENABLED = True
        self.assertLessEqual(gs.confidence_from_raw(100.0, 90.0), 99.0)
        os.environ["GOAT_MONOTONE_BAND_MAP"] = "0"
        self.assertEqual(gs.confidence_from_raw(100.0, 90.0), 100.0)
        os.environ.pop("GOAT_MONOTONE_BAND_MAP", None)
        self.assertGreaterEqual(
            gs.confidence_from_raw(2.0, 90.0, thin=True), 1.0)


class StorySelectorBandDiscountTest(unittest.TestCase):
    """story_selector carries its own interim step map; it must be the
    same monotone map live, not a second non-monotone definition."""

    def setUp(self):
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("GOAT_MONOTONE_BAND_MAP", None)

    def test_live_monotone_and_bounded(self):
        import story_selector as ss
        prev = None
        for i in range(0, 10001):
            p = i / 10000.0
            adj = p - ss.band_discount(p)
            self.assertTrue(0.01 - 1e-9 <= adj <= 0.99 + 1e-9, (p, adj))
            if prev is not None:
                self.assertGreaterEqual(adj, prev - 1e-9, p)
            prev = adj
        # Audit points: step form gave 0.6099 then 0.5800.
        self.assertLessEqual(0.6999 - ss.band_discount(0.6999),
                             0.70 - ss.band_discount(0.70))

    def test_kill_switch_restores_step(self):
        import story_selector as ss
        os.environ["GOAT_MONOTONE_BAND_MAP"] = "0"
        self.assertEqual(ss.band_discount(0.6999), 0.09)
        self.assertEqual(ss.band_discount(0.70), 0.12)


if __name__ == "__main__":
    unittest.main()
