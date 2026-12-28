"""Lane 4405 tests: model_core probability mass handling.

Purpose: prove the truncated scoreline grid no longer leaks mass into
derived probabilities. Raw cells keep their exact pmf meaning by
default. Normalised cells sum to 1. Match probabilities derive from
normalised cells, report the raw grid_total and tail_mass, and derive
the model-internal under probability from cells so missing tail mass,
almost all Over, never counts as Under.

Stdlib unittest only. No network, no file writes.
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import model_core as mc


class TestGridMass(unittest.TestCase):
    def test_high_lambda_normalised_grid_sums_to_one(self):
        raw = mc.scoreline_grid(4.0, 3.5)
        self.assertLess(sum(raw.values()), 0.999)
        grid = mc.scoreline_grid(4.0, 3.5, normalize=True)
        self.assertAlmostEqual(sum(grid.values()), 1.0, places=9)

    def test_raw_grid_cells_keep_exact_pmf_meaning(self):
        grid = mc.scoreline_grid(1.5, 1.0, rho=-0.1)
        base00 = math.exp(-2.5)
        self.assertAlmostEqual(grid[(0, 0)], base00 * 1.15, places=12)
        self.assertAlmostEqual(grid[(1, 0)], base00 * 1.5 * 0.90, places=12)
        self.assertAlmostEqual(grid[(0, 1)], base00 * 1.0 * 0.85, places=12)
        self.assertAlmostEqual(grid[(1, 1)], base00 * 1.5 * 1.10, places=12)

    def test_normalised_cells_are_raw_cells_over_grid_total(self):
        raw = mc.scoreline_grid(3.0, 2.5, rho=-0.1)
        total = sum(raw.values())
        grid = mc.scoreline_grid(3.0, 2.5, rho=-0.1, normalize=True)
        for cell in [(0, 0), (1, 0), (2, 2), (5, 4)]:
            self.assertAlmostEqual(grid[cell], raw[cell] / total, places=12)

    def test_lambda3_and_rho_together_still_refuse(self):
        with self.assertRaises(ValueError):
            mc.scoreline_grid(1.5, 1.0, lambda_3=0.2, rho=-0.1, normalize=True)


class TestMatchProbabilitiesMass(unittest.TestCase):
    def test_1x2_sums_to_one_at_high_lambda(self):
        m = mc.match_probabilities(4.0, 3.5)
        self.assertAlmostEqual(
            m["p_home"] + m["p_draw"] + m["p_away"], 1.0, places=9)

    def test_grid_total_and_tail_mass_report_raw_shortfall(self):
        raw = mc.scoreline_grid(4.0, 3.5)
        m = mc.match_probabilities(4.0, 3.5)
        self.assertAlmostEqual(m["grid_total"], 1.0, places=12)
        self.assertAlmostEqual(
            m["truncated_grid_total"], sum(raw.values()), places=12)
        self.assertAlmostEqual(
            m["truncated_grid_total"] + m["tail_mass"], 1.0, places=12)
        self.assertGreater(m["tail_mass"], 0.001)
        self.assertGreater(m["effective_max_goals"], 10)

    def test_over_plus_internal_under_equals_one_from_cells(self):
        m = mc.match_probabilities(4.0, 3.5)
        self.assertAlmostEqual(
            m["p_over_2_5"] + m["p_under_2_5_internal"], 1.0, places=9)
        grid = mc.scoreline_grid(
            4.0, 3.5, max_goals=m["effective_max_goals"], normalize=True)
        cells_under = sum(p for (h, a), p in grid.items() if h + a <= 2)
        self.assertAlmostEqual(
            m["p_under_2_5_internal"], cells_under, places=12)
        self.assertAlmostEqual(m["p_total_le_2"], cells_under, places=12)

    def test_tail_mass_no_longer_counts_as_under(self):
        raw = mc.scoreline_grid(4.0, 3.5)
        raw_over = sum(p for (h, a), p in raw.items() if h + a >= 3)
        old_under = 1.0 - raw_over
        m = mc.match_probabilities(4.0, 3.5)
        self.assertLess(m["p_under_2_5_internal"], old_under)

    def test_low_scoreline_cells_stay_exact(self):
        m = mc.match_probabilities(1.5, 1.0)
        self.assertAlmostEqual(m["p_0_0"], math.exp(-2.5), places=9)

    def test_under_stays_internal_only(self):
        m = mc.match_probabilities(4.0, 3.5)
        self.assertNotIn("p_under_2_5", m)
        self.assertTrue(m["under_2_5_is_internal_only"])
        self.assertIn("MODEL-INTERNAL ONLY", m["p_under_2_5_internal_note"])
        self.assertIn("rule 17", m["p_under_2_5_internal_note"])


class TestDerivedGridConsumers(unittest.TestCase):
    def test_ah_grid_sums_to_one_at_high_lambda(self):
        g = mc.ah_probabilities_grid(4.0, 3.5, -0.5)
        self.assertAlmostEqual(
            g["p_cover"] + g["p_push"] + g["p_lose"], 1.0, places=9)

    def test_selector_grid_agrees_with_normalised_core_grid(self):
        try:
            import selector_grid
        except ImportError:
            self.skipTest("selector_grid not in this test tree")
        grid, _version = selector_grid.dc_grid(3.0, 2.5, rho=-0.13)
        core = mc.scoreline_grid(3.0, 2.5, rho=-0.13, normalize=True)
        for h in range(11):
            for a in range(11):
                self.assertAlmostEqual(grid[h][a], core[(h, a)], places=9)


if __name__ == "__main__":
    unittest.main()
