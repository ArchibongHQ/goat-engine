"""Tests for the woodwork pricing candidate, lane 4430.

Shadow first: every row selectable false. No invented rate, league mean,
shrinkage weight or variance ratio. Offered equals considered.
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from woodwork_pricing import price_woodwork_rows


def inputs(**over):
    base = {
        "home_avg": 0.30,
        "away_avg": 0.20,
        "home_matches": 14,
        "away_matches": 14,
        "league_mean": 0.25,
        "shrinkage_matches": 6.0,
        "variance_ratio": 1.0,
        "provenance": "measured:test-fixture",
    }
    base.update(over)
    return base


def offered(market, outcome, specifier="", odds=2.0):
    return {"market": market, "specifier": specifier, "outcome": outcome, "odds": odds}


class WoodworkPricingTest(unittest.TestCase):
    def test_over_under_sum_to_one_and_shadow(self):
        rows = price_woodwork_rows(
            [offered("Posts and Crossbars O/U", "Over 1.5"),
             offered("Posts and Crossbars O/U", "Under 1.5")],
            inputs(),
        )
        self.assertEqual(len(rows), 2)
        self.assertAlmostEqual(rows[0]["probability"] + rows[1]["probability"], 1.0, places=9)
        self.assertTrue(all(r["selectable"] is False for r in rows))
        self.assertTrue(all(r["settlement_unproven"] for r in rows))

    def test_line_from_specifier_and_monotonicity(self):
        rows = price_woodwork_rows(
            [offered("Posts and Crossbars Over/Under", "Over", "0.5"),
             offered("Posts and Crossbars Over/Under", "Over", "1.5"),
             offered("Posts and Crossbars Over/Under", "Over", "2.5")],
            inputs(),
        )
        probs = [r["probability"] for r in rows]
        self.assertTrue(probs[0] > probs[1] > probs[2] > 0)

    def test_1x2_partition_sums_to_one(self):
        rows = price_woodwork_rows(
            [offered("1X2 Posts and Crossbars", o) for o in ("1", "X", "2")],
            inputs(),
        )
        self.assertAlmostEqual(sum(r["probability"] for r in rows), 1.0, places=9)
        self.assertTrue(rows[0]["probability"] > rows[2]["probability"])

    def test_unknown_spelling_named_unpriced_offered_equals_considered(self):
        rows = price_woodwork_rows(
            [offered("Woodwork Special", "Yes"),
             offered("Posts and Crossbars 1X2", "Home")],
            inputs(),
        )
        self.assertEqual(len(rows), 2)
        self.assertIsNone(rows[0]["probability"])
        self.assertEqual(rows[0]["reason"], "market_spelling_unmapped")
        self.assertIsNotNone(rows[1]["probability"])

    def test_missing_basis_named_not_invented(self):
        rows = price_woodwork_rows(
            [offered("Posts and Crossbars O/U", "Over 0.5")],
            inputs(home_avg=None),
        )
        self.assertIsNone(rows[0]["probability"])
        self.assertEqual(rows[0]["reason"], "not_publicly_available")

    def test_unprovenanced_inputs_refused(self):
        rows = price_woodwork_rows(
            [offered("Posts and Crossbars O/U", "Over 0.5")],
            inputs(provenance=""),
        )
        self.assertEqual(rows[0]["reason"], "measured_inputs_owed")

    def test_thin_sample_quarantined(self):
        rows = price_woodwork_rows(
            [offered("Posts and Crossbars O/U", "Over 0.5")],
            inputs(home_matches=2),
        )
        self.assertEqual(rows[0]["reason"], "thin_sample_quarantined")

    def test_variance_ratio_below_one_refused(self):
        rows = price_woodwork_rows(
            [offered("Posts and Crossbars O/U", "Over 0.5")],
            inputs(variance_ratio=0.8),
        )
        self.assertEqual(rows[0]["reason"], "variance_ratio_underdispersed")

    def test_negative_binomial_widens_tail(self):
        poisson = price_woodwork_rows(
            [offered("Posts and Crossbars O/U", "Over 2.5")], inputs())[0]
        negbin = price_woodwork_rows(
            [offered("Posts and Crossbars O/U", "Over 2.5")],
            inputs(variance_ratio=1.6))[0]
        self.assertTrue(negbin["probability"] > poisson["probability"])

    def test_exact_triple_carried_and_bad_outcome_named(self):
        rows = price_woodwork_rows(
            [offered("Posts and Crossbars O/U", "Exactly 1", "x", 3.5)],
            inputs(),
        )
        self.assertEqual(rows[0]["market"], "Posts and Crossbars O/U")
        self.assertEqual(rows[0]["specifier"], "x")
        self.assertEqual(rows[0]["outcome"], "Exactly 1")
        self.assertEqual(rows[0]["odds"], 3.5)
        self.assertIsNone(rows[0]["probability"])
        self.assertTrue(rows[0]["reason"].startswith("outcome_"))


if __name__ == "__main__":
    unittest.main()
