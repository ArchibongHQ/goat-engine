"""Tests for own goal shadow pricing. Shadow only, never selectable."""

import math
import unittest

from own_goal_shadow_pricing import price_own_goal_rows

RATE_BASIS = {
    "kind": "rate",
    "home_rate": 0.04,
    "away_rate": 0.03,
    "denominator": 400,
    "provenance": "harvested scorer history, measured",
}
SHARE_BASIS = {
    "kind": "share",
    "share": 0.03,
    "denominator": 900,
    "provenance": "scored history share of goals conceded",
    "home_goals_conceded_expectation": 1.2,
    "away_goals_conceded_expectation": 1.4,
}


def row(outcome, name="Own Goal", specifier="", odds=4.5):
    return {"name": name, "specifier": specifier,
            "outcome": outcome, "odds": odds}


class OwnGoalShadowTests(unittest.TestCase):
    def test_offered_equals_considered_and_never_selectable(self):
        result = price_own_goal_rows(
            [row("Yes"), row("No"), row("Maybe")], RATE_BASIS)
        self.assertEqual(result["offered"], 3)
        self.assertEqual(result["considered"], 3)
        self.assertEqual(result["selected"], 0)
        self.assertEqual(result["booked"], 0)
        self.assertTrue(all(not r["selectable"] for r in result["rows"]))

    def test_yes_no_probabilities_sum_to_one(self):
        result = price_own_goal_rows([row("Yes"), row("No")], RATE_BASIS)
        probs = [r["probability"] for r in result["rows"]]
        self.assertAlmostEqual(sum(probs), 1.0)
        self.assertAlmostEqual(probs[1], math.exp(-0.07))

    def test_share_basis_uses_conceded_expectation(self):
        result = price_own_goal_rows([row("Yes")], SHARE_BASIS)
        expected = 1.0 - math.exp(-0.03 * 2.6)
        self.assertAlmostEqual(result["rows"][0]["probability"], expected)
        self.assertEqual(result["rows"][0]["basis_kind"], "share")

    def test_missing_basis_named_unpriced_not_invented(self):
        result = price_own_goal_rows([row("Yes")], None)
        r = result["rows"][0]
        self.assertIsNone(r["probability"])
        self.assertEqual(r["state"], "named_unpriced")
        self.assertIn("own goal rate", r["reason"])

    def test_thin_sample_quarantined_by_name(self):
        basis = dict(RATE_BASIS, denominator=10)
        result = price_own_goal_rows([row("Yes")], basis)
        self.assertIsNone(result["rows"][0]["probability"])
        self.assertIn("thin_sample", result["rows"][0]["reason"])

    def test_basis_without_provenance_refused(self):
        basis = {k: v for k, v in RATE_BASIS.items() if k != "provenance"}
        result = price_own_goal_rows([row("Yes")], basis)
        self.assertIsNone(result["rows"][0]["probability"])
        self.assertIn("provenance", result["rows"][0]["reason"])

    def test_no_and_under_never_selectable_census_only(self):
        result = price_own_goal_rows(
            [row("No"), row("Under 0.5")], RATE_BASIS)
        for r in result["rows"]:
            self.assertFalse(r["selectable"])
            self.assertIn("never selected", r["reason"])

    def test_over_under_line_sums_to_one(self):
        result = price_own_goal_rows(
            [row("Over 0.5"), row("Under 0.5")], RATE_BASIS)
        probs = [r["probability"] for r in result["rows"]]
        self.assertAlmostEqual(sum(probs), 1.0)

    def test_unknown_spelling_and_incomplete_identity_kept_named(self):
        result = price_own_goal_rows(
            [row("Yes", name="Woodwork"), {"name": "", "outcome": ""}],
            RATE_BASIS)
        self.assertEqual(result["considered"], 2)
        self.assertTrue(all(r["probability"] is None
                            for r in result["rows"]))
        self.assertTrue(all(r["reason"] for r in result["rows"]))

    def test_exact_triple_carried_and_odds_never_gate(self):
        result = price_own_goal_rows(
            [row("Yes", specifier="match", odds=1.01)], RATE_BASIS)
        r = result["rows"][0]
        self.assertEqual(
            (r["market_name"], r["specifier"], r["outcome"]),
            ("Own Goal", "match", "Yes"))
        self.assertIsNotNone(r["probability"])


if __name__ == "__main__":
    unittest.main()
