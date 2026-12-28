"""Tests for the goal-kicks pricing shadow candidate (lane 4442).

Shadow contract: rows price for the census, selectable is
False on every row, Under is never selectable, first-half
spellings stay named unpriced, and unmeasured inputs refuse
by name instead of borrowing a constant from another family.
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import goal_kicks_pricing as gk

RATES = {
    "home": {"for": 9.0, "against": 8.0, "n": 10},
    "away": {"for": 8.5, "against": 9.5, "n": 10},
}
MEASURED = {"league_mean": 8.8, "variance_ratio": 1.5,
            "shrinkage_k": 6.0}
OFFERED = [
    {"market": "Goal Kicks Over/Under", "specifier": "",
     "outcomes": {"Over 16.5": 1.90, "Under 16.5": 1.90}},
    {"market": "Home Team Total Goal Kicks", "specifier": "",
     "outcomes": {"Over 8.5": 1.85}},
    {"market": "Away Team Total Goal Kicks", "specifier": "",
     "outcomes": {"Over 8.5": 1.95}},
    {"market": "Goal Kicks 1X2", "specifier": "",
     "outcomes": {"1": 2.10, "X": 6.50, "2": 2.40}},
    {"market": "1st Half Goal Kicks Over/Under", "specifier": "",
     "outcomes": {"Over 7.5": 1.90}},
]


class GoalKicksPricingTest(unittest.TestCase):
    def test_offered_equals_considered_exact_triples(self):
        rows = gk.price_goal_kicks(RATES, OFFERED, MEASURED)
        self.assertEqual(len(rows), 8)
        triples = [(r["market"], r["specifier"], r["outcome"])
                   for r in rows]
        self.assertIn(("Goal Kicks Over/Under", "", "Over 16.5"),
                      triples)
        self.assertIn(("Goal Kicks 1X2", "", "X"), triples)

    def test_shadow_nothing_selectable(self):
        rows = gk.price_goal_kicks(RATES, OFFERED, MEASURED)
        self.assertTrue(all(r["selectable"] is False for r in rows))
        self.assertTrue(all(r["shadow"] is True for r in rows))

    def test_over_under_complement(self):
        rows = gk.price_goal_kicks(RATES, OFFERED, MEASURED)
        over = rows[0]["prob"]
        under = rows[1]["prob"]
        self.assertAlmostEqual(over + under, 1.0, places=9)
        self.assertTrue(0.0 < over < 1.0)

    def test_1x2_sums_to_one(self):
        rows = gk.price_goal_kicks(RATES, OFFERED, MEASURED)
        probs = [r["prob"] for r in rows
                 if r["market"] == "Goal Kicks 1X2"]
        self.assertEqual(len(probs), 3)
        self.assertAlmostEqual(sum(probs), 1.0, places=9)

    def test_first_half_named_unpriced(self):
        rows = gk.price_goal_kicks(RATES, OFFERED, MEASURED)
        half = [r for r in rows if "1st Half" in r["market"]][0]
        self.assertFalse(half["priced"])
        self.assertEqual(half["reason"], "first_half_basis_owed")
        self.assertIsNone(half["prob"])

    def test_unmeasured_inputs_refuse_by_name(self):
        for measured in (None, {}, {"league_mean": 8.8},
                         {"league_mean": 8.8, "variance_ratio": 0.5,
                          "shrinkage_k": 6.0}):
            rows = gk.price_goal_kicks(RATES, OFFERED, measured)
            priced = [r for r in rows if r["priced"]]
            self.assertEqual(priced, [])
            reasons = {r["reason"] for r in rows}
            self.assertIn("measured_inputs_owed", reasons)

    def test_thin_sample_quarantine(self):
        rates = {"home": {"for": 9.0, "against": 8.0, "n": 2},
                 "away": {"for": 8.5, "against": 9.5, "n": 10}}
        rows = gk.price_goal_kicks(rates, OFFERED, MEASURED)
        reasons = {r["reason"] for r in rows if not r["priced"]}
        self.assertIn("thin_sample_quarantine", reasons)
        self.assertFalse(any(r["priced"] for r in rows))

    def test_missing_rates_not_publicly_available(self):
        rows = gk.price_goal_kicks(None, OFFERED, MEASURED)
        reasons = {r["reason"] for r in rows if not r["priced"]}
        self.assertIn("not_publicly_available", reasons)

    def test_corrupt_rate_refuses_by_name(self):
        rates = {"home": {"for": 90.0, "against": 8.0, "n": 10},
                 "away": {"for": 8.5, "against": 9.5, "n": 10}}
        rows = gk.price_goal_kicks(rates, OFFERED, MEASURED)
        reasons = {r["reason"] for r in rows if not r["priced"]}
        self.assertIn("rate_above_plausibility_cap", reasons)

    def test_other_family_named_not_dropped(self):
        offered = [{"market": "Throw-ins Over/Under", "specifier": "",
                    "outcomes": {"Over 40.5": 1.90}}]
        rows = gk.price_goal_kicks(RATES, offered, MEASURED)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["reason"], "not_goal_kicks_family")

    def test_classify(self):
        self.assertEqual(gk.classify("Goal Kicks Over/Under"),
                         "goal_kicks")
        self.assertEqual(gk.classify("1st Half Goal Kicks 1X2"),
                         "goal_kicks")
        self.assertIsNone(gk.classify("Throw-ins Over/Under"))
        self.assertIsNone(gk.classify(None))

    def test_expectations_shrink_toward_league_mean(self):
        exp = gk.team_expectations(RATES, MEASURED)
        raw_home = 9.0 * 9.5 / 8.8
        self.assertTrue(8.8 < exp["home"] < raw_home)
        self.assertAlmostEqual(exp["total"],
                               exp["home"] + exp["away"])

    def test_nb_over_prob_monotone_in_line(self):
        probs = [gk.nb_over_prob(17.0, line, 1.5)[0]
                 for line in (10.5, 16.5, 22.5)]
        self.assertTrue(probs[0] > probs[1] > probs[2])
        self.assertTrue(all(math.isfinite(p) for p in probs))


if __name__ == "__main__":
    unittest.main()
