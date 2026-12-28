"""Tests for throw-ins shadow pricing (lane 4441).

Shadow contract: every row selectable False, measured inputs
caller supplied, first-half named unpriced, offered equals
considered. Load held tests are named in the lane report,
never claimed from this file alone.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from throw_ins_pricing import price_offered, team_expectations

RATES = {
    "home": {"for": 24.0, "against": 20.0, "n": 10},
    "away": {"for": 21.0, "against": 23.0, "n": 10},
}
MEASURED = {"league_mean": 22.0, "variance_ratio": 2.0,
            "measured_source": "held_out_test_fixture"}


def offered(market, outcomes, specifier=""):
    return [{"market": market, "specifier": specifier,
             "outcomes": outcomes}]


class ThrowInsPricingTest(unittest.TestCase):
    def test_over_prices_shadow_never_selectable(self):
        rows = price_offered(
            RATES, offered("Throw-Ins Over/Under",
                           {"Over 44.5": 1.90}), **MEASURED)
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["priced"])
        self.assertFalse(rows[0]["selectable"])
        self.assertTrue(rows[0]["shadow"])
        self.assertGreater(rows[0]["prob"], 0.0)
        self.assertLess(rows[0]["prob"], 1.0)

    def test_under_census_never_selectable(self):
        rows = price_offered(
            RATES, offered("Throw-Ins Over/Under",
                           {"Under 44.5": 1.90}), **MEASURED)
        self.assertTrue(rows[0]["priced"])
        self.assertFalse(rows[0]["selectable"])
        self.assertTrue(rows[0]["direction_banned"])

    def test_team_markets_and_exact_triple(self):
        rows = price_offered(
            RATES,
            offered("Home Team Throw-Ins Over/Under",
                    {"Over 22.5": 2.10}, specifier="total=22.5")
            + offered("Away Team Throw-Ins Over/Under",
                      {"Over 20.5": 1.80}),
            **MEASURED)
        self.assertEqual([r["market"] for r in rows],
                         ["Home Team Throw-Ins Over/Under",
                          "Away Team Throw-Ins Over/Under"])
        self.assertEqual(rows[0]["specifier"], "total=22.5")
        self.assertEqual(rows[0]["outcome"], "Over 22.5")
        self.assertTrue(all(r["priced"] for r in rows))

    def test_1x2_sums_to_one_shadow(self):
        rows = price_offered(
            RATES, offered("Throw-Ins 1X2",
                           {"1": 2.0, "X": 8.0, "2": 2.2}),
            **MEASURED)
        self.assertTrue(all(r["priced"] for r in rows))
        self.assertAlmostEqual(sum(r["prob"] for r in rows), 1.0,
                               places=6)
        self.assertTrue(all(not r["selectable"] for r in rows))
        self.assertEqual(rows[0]["basis"],
                         "independent_negative_binomial")

    def test_first_half_named_unpriced(self):
        rows = price_offered(
            RATES, offered("1st Half Throw-Ins Over/Under",
                           {"Over 21.5": 1.90}), **MEASURED)
        self.assertFalse(rows[0]["priced"])
        self.assertEqual(rows[0]["reason"],
                         "first_half_basis_owed")

    def test_measured_inputs_owed_refuses(self):
        rows = price_offered(
            RATES, offered("Throw-Ins Over/Under",
                           {"Over 44.5": 1.90}))
        self.assertFalse(rows[0]["priced"])
        self.assertEqual(rows[0]["reason"],
                         "measured_inputs_owed")

    def test_thin_missing_zero_and_cap_named(self):
        thin = {"home": {"for": 24.0, "against": 20.0, "n": 2},
                "away": {"for": 21.0, "against": 23.0, "n": 10}}
        rows = price_offered(
            thin, offered("Throw-Ins Over/Under",
                          {"Over 44.5": 1.9}), **MEASURED)
        self.assertEqual(rows[0]["reason"],
                         "thin_sample_quarantine")
        rows = price_offered(
            {}, offered("Throw-Ins Over/Under",
                        {"Over 44.5": 1.9}), **MEASURED)
        self.assertEqual(rows[0]["reason"],
                         "not_publicly_available")
        zero = {"home": {"for": 0.0, "against": 20.0, "n": 10},
                "away": {"for": 21.0, "against": 23.0, "n": 10}}
        rows = price_offered(
            zero, offered("Throw-Ins Over/Under",
                          {"Over 44.5": 1.9}), **MEASURED)
        self.assertEqual(rows[0]["reason"], "suspect_zero_rate")

    def test_offered_equals_considered_unmapped_named(self):
        rows = price_offered(
            RATES,
            offered("Throw-Ins Corners Combo", {"Yes": 2.0})
            + offered("Goal Kicks Over/Under", {"Over 16.5": 1.9})
            + offered("Throw-Ins Over/Under", {"Exactly 44": 9.0}),
            **MEASURED)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["reason"],
                         "market_spelling_unmapped")
        self.assertEqual(rows[1]["reason"],
                         "not_throw_ins_family")
        self.assertEqual(rows[2]["reason"], "outcome_not_a_line")
        self.assertTrue(all(not r["selectable"] for r in rows))

    def test_no_odds_gate(self):
        for odds in (1.01, 50.0):
            rows = price_offered(
                RATES, offered("Throw-Ins Over/Under",
                               {"Over 44.5": odds}), **MEASURED)
            self.assertTrue(rows[0]["priced"])

    def test_expectations_shrink_to_league_mean(self):
        exp = team_expectations(RATES, 22.0)
        self.assertIsNotNone(exp)
        raw_home = 24.0 * 23.0 / 22.0
        self.assertLess(exp["home"], raw_home)
        self.assertGreater(exp["home"], 22.0)
        self.assertAlmostEqual(exp["total"],
                               exp["home"] + exp["away"])


if __name__ == "__main__":
    unittest.main()
