import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import decision_sources as ds
import family_ignored_held as held


def fresh(*families):
    return [{"family": name, "weight": ds.FAMILY_WEIGHTS[name]}
            for name in families]


class TestFamilyIgnoredHeld(unittest.TestCase):
    def test_ignored_family_moves_again_inside_cap(self):
        report = held.evaluate_family_ignored([{
            "prior_contributions": [
                {"family": "betfair_exchange", "weight": math.nan}],
            "fresh_votes": fresh("betfair_exchange",
                                 "live_odds_consensus")}])
        row = report["records"][0]
        self.assertEqual(row["valid_prior_families"], [])
        self.assertEqual(row["valid_spent_weight"], 0.0)
        self.assertEqual(
            row["ignored"],
            [{"family": "betfair_exchange",
              "reason":
                  "prior_contribution_weight_not_finite_number"}])
        self.assertEqual(row["ignored_families_moving_again"],
                         ["betfair_exchange"])
        self.assertTrue(row["fails_open"])
        self.assertAlmostEqual(row["fresh_combined_weight"], 0.22)
        self.assertTrue(row["cap_holds"])
        self.assertEqual(report["fails_open_count"], 1)

    def test_valid_prior_family_does_not_move_again(self):
        report = held.evaluate_family_ignored([{
            "prior_contributions": [
                {"family": "betfair_exchange", "weight": 0.30}],
            "fresh_votes": fresh("betfair_exchange",
                                 "live_odds_consensus")}])
        row = report["records"][0]
        self.assertEqual(row["ignored"], [])
        self.assertEqual(row["ignored_families_moving_again"], [])
        self.assertFalse(row["fails_open"])
        self.assertAlmostEqual(row["valid_spent_weight"], 0.30)
        self.assertAlmostEqual(row["fresh_combined_weight"], 0.05)
        self.assertTrue(row["cap_holds"])

    def test_corrupted_stamp_reopens_the_whole_cap(self):
        votes = fresh(*ds.FAMILY_WEIGHTS)
        report = held.evaluate_family_ignored([{
            "prior_contributions": [
                {"family": name, "weight": "junk"}
                for name in ds.FAMILY_WEIGHTS],
            "fresh_votes": votes}])
        row = report["records"][0]
        self.assertEqual(len(row["ignored"]), 6)
        self.assertEqual(
            sorted(row["ignored_families_moving_again"]),
            sorted(ds.FAMILY_WEIGHTS))
        self.assertAlmostEqual(row["fresh_wanted_weight"], 0.44)
        self.assertAlmostEqual(row["fresh_combined_weight"],
                               ds.TOTAL_WEIGHT_CAP)
        self.assertTrue(row["cap_holds"])

    def test_malformed_family_and_rows_are_named_not_echoed(self):
        report = held.evaluate_family_ignored([{
            "prior_contributions": [
                {"family": ["betfair_exchange"], "weight": 0.12},
                "junk",
                {"family": "x" * 500, "weight": -1.0}],
            "fresh_votes": fresh("betfair_exchange")},
            "junk record"])
        row = report["records"][0]
        reasons = [item["reason"] for item in row["ignored"]]
        self.assertIn("prior_contribution_family_not_plain_string",
                      reasons)
        self.assertIn("prior_contribution_not_a_record", reasons)
        self.assertIn("prior_contribution_weight_not_finite_number",
                      reasons)
        for item in row["ignored"]:
            if item["family"] is not None:
                self.assertLessEqual(len(item["family"]), 80)
        self.assertEqual(report["malformed_count"], 1)
        self.assertFalse(row["fails_open"])

    def test_not_a_list_prior_and_grants_all_false(self):
        report = held.evaluate_family_ignored([{
            "prior_contributions": "junk",
            "fresh_votes": fresh("betfair_exchange")}])
        row = report["records"][0]
        self.assertEqual(
            row["ignored"],
            [{"family": None,
              "reason": "prior_contributions_not_a_list"}])
        self.assertTrue(all(
            value is False for value in report["grants"].values()))
        report["grants"]["merge"] = True
        again = held.evaluate_family_ignored([])
        self.assertTrue(all(
            value is False for value in again["grants"].values()))
        self.assertEqual(again["records"], [])

    def test_evaluator_agrees_with_apply_on_a_leg(self):
        prior = [{"family": "betfair_exchange",
                  "weight": 10 ** 400}]
        votes = [dict(vote, market="1X2", specifier="",
                      outcome="Home", probability=0.90,
                      source="test", retrieved_at=None)
                 for vote in fresh("betfair_exchange",
                                   "live_odds_consensus")]
        leg = {"market": "1X2", "outcome": "Home", "specifier": "",
               "p_stats": 0.50, "p_fair": 0.52, "odds": 1.90,
               "p_push": 0.0,
               "decision_sources": {"contributions": prior,
                                    "p_stats_before": 0.50}}
        records = ds.apply_votes_to_legs([leg], votes)
        report = held.evaluate_family_ignored([{
            "prior_contributions": prior, "fresh_votes": votes}])
        row = report["records"][0]
        self.assertEqual(
            [item["family"] for item in records],
            row["fresh_families_kept"])
        self.assertAlmostEqual(
            sum(item["weight"] for item in records),
            row["fresh_combined_weight"], places=3)
        self.assertIn(
            "prior_contribution_weight_not_finite_number",
            leg["decision_sources"]["ignored_prior_contributions"])


if __name__ == "__main__":
    unittest.main()
