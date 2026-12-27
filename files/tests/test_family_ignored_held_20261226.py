import io
import json
import math
import tempfile
from contextlib import redirect_stdout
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
    def test_corrupted_family_counts_moved_never_moves_again(self):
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
        self.assertEqual(row["ignored_families_moving_again"], [])
        self.assertFalse(row["fails_open"])
        self.assertEqual(row["fresh_families_kept"],
                         ["live_odds_consensus"])
        self.assertAlmostEqual(row["fresh_combined_weight"], 0.10)
        self.assertTrue(row["cap_holds"])
        self.assertEqual(report["fails_open_count"], 0)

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

    def test_corrupted_stamp_blocks_every_named_family(self):
        votes = fresh(*ds.FAMILY_WEIGHTS)
        report = held.evaluate_family_ignored([{
            "prior_contributions": [
                {"family": name, "weight": "junk"}
                for name in ds.FAMILY_WEIGHTS],
            "fresh_votes": votes}])
        row = report["records"][0]
        self.assertEqual(len(row["ignored"]), 6)
        self.assertEqual(row["ignored_families_moving_again"], [])
        self.assertEqual(row["fresh_families_kept"], [])
        self.assertAlmostEqual(row["fresh_wanted_weight"], 0.0)
        self.assertAlmostEqual(row["fresh_combined_weight"], 0.0)
        self.assertFalse(row["fails_open"])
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
        self.assertTrue(row["fails_open"])
        self.assertEqual(report["fails_open_count"], 1)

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


    def test_unreadable_family_ignored_beside_fresh_counts(self):
        shapes = [
            "junk",
            ["junk"],
            [{"family": ["betfair_exchange"], "weight": 0.12}],
            [{"family": "", "weight": 0.12}],
        ]
        for prior in shapes:
            report = held.evaluate_family_ignored([{
                "prior_contributions": prior,
                "fresh_votes": fresh("betfair_exchange")}])
            row = report["records"][0]
            self.assertTrue(row["ignored"], prior)
            self.assertEqual(row["fresh_families_kept"],
                             ["betfair_exchange"])
            self.assertTrue(row["fails_open"], prior)
            self.assertEqual(report["fails_open_count"], 1, prior)

    def test_long_family_name_compares_full_echo_bounded(self):
        name = "x" * 500
        report = held.evaluate_family_ignored([{
            "prior_contributions": [{"family": name, "weight": -1.0}],
            "fresh_votes": [{"family": name, "weight": 0.12}]}])
        row = report["records"][0]
        self.assertFalse(row["fails_open"])
        self.assertEqual(report["fails_open_count"], 0)
        self.assertEqual(row["ignored_families_moving_again"], [])
        self.assertEqual(row["fresh_families_kept"], [])
        self.assertLessEqual(len(row["ignored"][0]["family"]), 80)

    def test_ignored_without_fresh_movement_not_fails_open(self):
        report = held.evaluate_family_ignored([{
            "prior_contributions": "junk", "fresh_votes": []}])
        row = report["records"][0]
        self.assertFalse(row["fails_open"])
        self.assertEqual(report["fails_open_count"], 0)

    def test_no_actual_fresh_movement_not_fails_open(self):
        shapes = [
            {"prior_contributions": [
                {"family": "live_odds_consensus", "weight": 0.35},
                {"family": "betfair_exchange", "weight": "junk"}],
             "fresh_votes": fresh("betfair_exchange")},
            {"prior_contributions": "junk",
             "fresh_votes": [{"family": "betfair_exchange",
                              "weight": 0.0}]},
        ]
        for record in shapes:
            report = held.evaluate_family_ignored([record])
            row = report["records"][0]
            self.assertTrue(row["ignored"], record)
            self.assertEqual(row["fresh_combined_weight"], 0.0)
            self.assertFalse(
                row["ignored_beside_fresh_movement"], record)
            self.assertFalse(row["fails_open"], record)
            self.assertEqual(report["fails_open_count"], 0, record)

    def test_absent_prior_key_is_no_stamp_not_ignored(self):
        report = held.evaluate_family_ignored([{
            "fresh_votes": fresh("betfair_exchange")}])
        row = report["records"][0]
        self.assertEqual(row["ignored"], [])
        self.assertGreater(row["fresh_combined_weight"], 0.0)
        self.assertFalse(row["fails_open"])
        self.assertEqual(report["fails_open_count"], 0)

    def test_present_null_or_junk_prior_still_counts(self):
        for prior in (None, "junk", 7):
            report = held.evaluate_family_ignored([{
                "prior_contributions": prior,
                "fresh_votes": fresh("betfair_exchange")}])
            row = report["records"][0]
            self.assertTrue(row["ignored"], prior)
            self.assertGreater(row["fresh_combined_weight"], 0.0)
            self.assertTrue(row["fails_open"], prior)
            self.assertEqual(report["fails_open_count"], 1, prior)

    def test_huge_finite_wanted_weights_stay_finite(self):
        report = held.evaluate_family_ignored([{
            "prior_contributions": [],
            "fresh_votes": [
                {"family": "a_family", "weight": 1e308},
                {"family": "b_family", "weight": 1e308}]}])
        row = report["records"][0]
        self.assertTrue(math.isfinite(row["fresh_wanted_weight"]))
        self.assertTrue(math.isfinite(row["fresh_combined_weight"]))
        self.assertIs(row["fresh_wanted_weight_saturated"], True)
        json.dumps(report, allow_nan=False)
        report = held.evaluate_family_ignored([{
            "prior_contributions": [],
            "fresh_votes": [
                {"family": "a_family",
                 "weight": sys.float_info.max},
                {"family": "b_family", "weight": 1}]}])
        row = report["records"][0]
        self.assertIs(row["fresh_wanted_weight_saturated"], True)
        self.assertTrue(math.isfinite(row["fresh_wanted_weight"]))

    def test_lawful_wanted_weight_has_no_saturation_flag(self):
        report = held.evaluate_family_ignored([{
            "prior_contributions": [],
            "fresh_votes": fresh("betfair_exchange")}])
        row = report["records"][0]
        self.assertNotIn("fresh_wanted_weight_saturated", row)
        self.assertNotIn("duplicate_prior_families", row)

    def test_valid_and_fresh_family_echo_bounded(self):
        name = "y" * 5000
        report = held.evaluate_family_ignored([{
            "prior_contributions": [{"family": name, "weight": 0.10}],
            "fresh_votes": [{"family": "z" * 5000, "weight": 0.10}]}])
        row = report["records"][0]
        self.assertLessEqual(len(row["valid_prior_families"][0]), 80)
        self.assertLessEqual(len(row["fresh_families_kept"][0]), 80)
        self.assertIn("5000 chars", row["valid_prior_families"][0])
        self.assertIn("5000 chars", row["fresh_families_kept"][0])

    def test_duplicate_valid_prior_named_and_spent_twice(self):
        # The live judge counts both duplicate rows as spent, so
        # the held census must too. Naming the duplicate must not
        # drop it into ignored or flip fails_open on.
        report = held.evaluate_family_ignored([{
            "prior_contributions": [
                {"family": "betfair_exchange", "weight": 0.12},
                {"family": "betfair_exchange", "weight": 0.12}],
            "fresh_votes": [{"family": "live_odds_consensus",
                             "weight": 0.20}]}])
        row = report["records"][0]
        self.assertEqual(row["valid_prior_families"],
                         ["betfair_exchange", "betfair_exchange"])
        self.assertAlmostEqual(row["valid_spent_weight"], 0.24)
        self.assertLessEqual(row["fresh_combined_weight"], 0.11)
        self.assertEqual(row["ignored"], [])
        self.assertEqual(
            row["duplicate_prior_families"],
            [{"family": "betfair_exchange", "duplicate_rows": 1}])
        self.assertFalse(row["fails_open"])
        self.assertEqual(report["fails_open_count"], 0)
        self.assertTrue(all(
            value is False for value in report["grants"].values()))

    def test_triple_duplicate_counts_extra_rows(self):
        report = held.evaluate_family_ignored([{
            "prior_contributions": [
                {"family": "betfair_exchange", "weight": 0.10},
                {"family": "betfair_exchange", "weight": 0.10},
                {"family": "betfair_exchange", "weight": 0.10}],
            "fresh_votes": fresh("live_odds_consensus")}])
        row = report["records"][0]
        self.assertAlmostEqual(row["valid_spent_weight"], 0.30)
        self.assertEqual(row["ignored"], [])
        self.assertEqual(
            row["duplicate_prior_families"],
            [{"family": "betfair_exchange", "duplicate_rows": 2}])
        self.assertFalse(row["fails_open"])

    def test_invalid_then_valid_then_duplicate(self):
        report = held.evaluate_family_ignored([{
            "prior_contributions": [
                {"family": "betfair_exchange", "weight": "junk"},
                {"family": "betfair_exchange", "weight": 0.12},
                {"family": "betfair_exchange", "weight": 0.12}],
            "fresh_votes": fresh("live_odds_consensus")}])
        row = report["records"][0]
        self.assertAlmostEqual(row["valid_spent_weight"], 0.24)
        self.assertEqual(
            [item["reason"] for item in row["ignored"]],
            ["prior_contribution_weight_not_finite_number"])
        self.assertEqual(
            row["duplicate_prior_families"],
            [{"family": "betfair_exchange", "duplicate_rows": 1}])
        self.assertEqual(row["ignored_families_moving_again"], [])

    def test_command_line_not_a_list_record_counts(self):
        records = [{"prior_contributions": "junk",
                    "fresh_votes": fresh("betfair_exchange")}]
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False) as handle:
            json.dump(records, handle)
            path = handle.name
        out = io.StringIO()
        with redirect_stdout(out):
            code = held.main(["family_ignored_held.py", path])
        self.assertEqual(code, 0)
        report = json.loads(out.getvalue())
        self.assertTrue(report["records"][0]["fails_open"])
        self.assertEqual(report["fails_open_count"], 1)


if __name__ == "__main__":
    unittest.main()
