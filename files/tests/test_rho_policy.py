"""Tests for rho_policy slice R1: one owner, today's values unchanged.

Written before the module (failing-first). The point is behaviour
identical: deciding -0.13, fitted table values, pooled -0.042,
pooled-fallback on a missing table with the failure named, shadow
-0.10. No consumer reads the owner yet, so no pick can move.
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import rho_policy  # noqa: E402


class RhoPolicyTest(unittest.TestCase):
    def test_deciding_surface_unchanged(self):
        row = rho_policy.rho_for_surface("deciding")
        self.assertEqual(row["value"], -0.13)
        self.assertEqual(row["source"], "m0_missing_cs_model")
        self.assertFalse(row["fitted"])

    def test_fitted_division_from_table(self):
        row = rho_policy.rho_for_surface("fitted", division="E0")
        self.assertEqual(row["value"], -0.039)
        self.assertEqual(row["source"], "fitted")
        self.assertTrue(row["fitted"])

    def test_unknown_division_pooled(self):
        row = rho_policy.rho_for_surface("fitted", division="ZZZ")
        self.assertEqual(row["value"], -0.042)
        self.assertEqual(row["source"], "pooled")
        self.assertTrue(row["fitted"])

    def test_missing_table_pooled_fallback_named(self):
        row = rho_policy.rho_for_surface(
            "fitted", division="E0", table_path="/nonexistent/f6.json")
        self.assertEqual(row["value"], -0.042)
        self.assertEqual(row["source"], "pooled-fallback")
        self.assertIn("failure", row)

    def test_malformed_table_pooled_fallback_named(self):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False) as fh:
            json.dump({"rho_per_division": {"E0": "soon"}}, fh)
            path = fh.name
        try:
            row = rho_policy.rho_for_surface(
                "fitted", division="E0", table_path=path)
        finally:
            os.unlink(path)
        self.assertEqual(row["value"], -0.042)
        self.assertEqual(row["source"], "pooled-fallback")
        self.assertIn("failure", row)

    def test_shadow_surface_unchanged(self):
        row = rho_policy.rho_for_surface("shadow")
        self.assertEqual(row["value"], -0.10)
        self.assertEqual(row["source"], "shadow_prior_unfitted")
        self.assertFalse(row["fitted"])

    def test_unknown_surface_refused_by_name(self):
        with self.assertRaises(ValueError):
            rho_policy.rho_for_surface("copula")


if __name__ == "__main__":
    unittest.main()
