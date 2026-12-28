import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import decision_sources as ds


def leg(outcome="Home", p_stats=0.55):
    return {"market": "1X2", "outcome": outcome, "specifier": "",
            "p_stats": p_stats, "p_fair": 0.52, "odds": 1.90,
            "p_push": 0.0, "final_p": 0.526, "ev": 0.045}


def context(family, value):
    return {family: {"status": "present", "value": value,
                     "source": "test source",
                     "retrieved_at": "2026-12-21T06:36:00Z",
                     "lawful_route": "lawful route",
                     "terms_blocker": "exact route blocker"}}


class TestDecisionSources(unittest.TestCase):
    def test_vote_moves_probability_and_expected_value(self):
        legs = [leg()]
        votes = ds.votes_from_context(context(
            "betfair_exchange",
            {"market": "1X2",
             "fair_probs": {"Home": 0.75, "Draw": 0.15,
                            "Away": 0.10}}))
        contributions = ds.apply_votes_to_legs(legs, votes)
        self.assertEqual(len(contributions), 1)
        self.assertGreater(legs[0]["p_stats"], 0.55)
        self.assertGreater(legs[0]["final_p"], 0.526)
        self.assertGreater(legs[0]["ev"], 0.045)
        self.assertTrue(
            legs[0]["decision_sources"]["affects_selections"])

    def test_missing_vote_changes_nothing(self):
        legs = [leg()]
        self.assertEqual(ds.apply_votes_to_legs(legs, []), [])
        self.assertEqual(legs[0]["p_stats"], 0.55)

    def test_strong_vote_flips_ranking(self):
        # Consensus fence, 28 December 2026: Perplexity no longer
        # votes, so this test uses only the voting families.
        legs = [leg("Home", 0.56), leg("Away", 0.54)]
        votes = ds.votes_from_context(context(
            "fixture_intel_panel",
            {"market": "1X2", "outcome": "Away",
             "probability": 0.95}))
        votes += ds.votes_from_context(context(
            "live_odds_consensus",
            {"market": "1X2", "outcome": "Away",
             "probability": 0.95}))
        ds.apply_votes_to_legs(legs, votes)
        ranked = sorted(legs, key=lambda row: -row["final_p"])
        self.assertEqual(ranked[0]["outcome"], "Away")

    def test_language_model_estimate_is_audit_only_without_price(self):
        # Consensus fence, 28 December 2026: Gemini stays an audit
        # only record at weight zero and moves no chance.
        votes = ds.votes_from_context(context(
            "gemini_odds_gap_fill",
            {"market": "1X2", "outcome": "Home",
             "odds_estimate_probability": 0.70}))
        self.assertEqual(len(votes), 1)
        self.assertEqual(votes[0]["probability"], 0.70)
        self.assertEqual(votes[0]["weight"], 0.0)
        self.assertIs(votes[0]["audit_only"], True)
        self.assertTrue(votes[0]["unverified"])
        legs = [leg("Home", 0.55)]
        self.assertEqual(ds.apply_votes_to_legs(legs, votes), [])
        self.assertEqual(legs[0]["p_stats"], 0.55)
        stamp = legs[0]["decision_sources"]
        self.assertFalse(stamp["affects_selections"])
        self.assertEqual(stamp["contributions"], [])
        self.assertEqual(stamp["audit_only"][0]["family"],
                         "gemini_odds_gap_fill")
        self.assertEqual(stamp["audit_only"][0]["weight"], 0.0)
        self.assertIs(stamp["audit_only"][0]["audit_only"], True)

    def test_candidate_confidence_moves_for_slip_ranking(self):
        candidates = [{"market": "1X2", "outcome": "Home",
                       "specifier": "", "raw_prob": 0.55,
                       "confidence": 55.0},
                      {"market": "1X2", "outcome": "Away",
                       "specifier": "", "raw_prob": 0.56,
                       "confidence": 56.0}]
        votes = ds.votes_from_context(context(
            "google_ai_mode",
            {"home_injuries": 0, "away_injuries": 4}))
        ds.apply_votes_to_candidates(candidates, votes)
        self.assertGreater(candidates[0]["confidence"], 55.0)

    def test_one_family_moves_one_leg_once_ever(self):
        # A family record can emit two votes matching one leg, here a
        # priced probability plus an injury lean. The family moves
        # the leg once, at its named weight, never twice.
        votes = ds.votes_from_context(context(
            "betfair_exchange",
            {"market": "1X2", "outcome": "Home",
             "probability": 0.90,
             "home_injuries": 0, "away_injuries": 3}))
        self.assertEqual(len(votes), 2)
        legs = [leg(p_stats=0.50)]
        records = ds.apply_votes_to_legs(legs, votes)
        self.assertEqual(len(records), 1)
        self.assertAlmostEqual(legs[0]["p_stats"], 0.50 + 0.12 * 0.40)
        # A repeat call with the same votes moves nothing and keeps
        # the original before stamp.
        again = ds.apply_votes_to_legs(legs, votes)
        self.assertEqual(again, [])
        self.assertAlmostEqual(legs[0]["p_stats"], 0.50 + 0.12 * 0.40)
        self.assertEqual(
            legs[0]["decision_sources"]["p_stats_before"], 0.50)
        self.assertEqual(
            len(legs[0]["decision_sources"]["contributions"]), 1)

    def test_one_family_moves_one_candidate_once_ever(self):
        votes = ds.votes_from_context(context(
            "betfair_exchange",
            {"market": "1X2", "outcome": "Home",
             "probability": 0.90,
             "home_injuries": 0, "away_injuries": 3}))
        candidates = [{"market": "1X2", "outcome": "Home",
                       "specifier": "", "raw_prob": 0.50,
                       "confidence": 50.0}]
        records = ds.apply_votes_to_candidates(candidates, votes)
        self.assertEqual(len(records), 1)
        self.assertAlmostEqual(
            candidates[0]["raw_prob"], 0.50 + 0.12 * 0.40)
        again = ds.apply_votes_to_candidates(candidates, votes)
        self.assertEqual(again, [])
        self.assertAlmostEqual(
            candidates[0]["raw_prob"], 0.50 + 0.12 * 0.40)
        self.assertEqual(
            candidates[0]["decision_sources"]["raw_prob_before"],
            0.50)

    def test_second_family_still_moves_after_first(self):
        # The guard is per family. A different family in a later
        # call still moves the leg, and both records are kept.
        legs = [leg(p_stats=0.50)]
        first = ds.votes_from_context(context(
            "betfair_exchange",
            {"market": "1X2", "outcome": "Home",
             "probability": 0.90}))
        ds.apply_votes_to_legs(legs, first)
        second = ds.votes_from_context(context(
            "live_odds_consensus",
            {"market": "1X2", "outcome": "Home",
             "probability": 0.90}))
        records = ds.apply_votes_to_legs(legs, second)
        self.assertEqual(len(records), 1)
        self.assertGreater(legs[0]["p_stats"], 0.50 + 0.12 * 0.40)
        families = [row["family"] for row in
                    legs[0]["decision_sources"]["contributions"]]
        self.assertEqual(
            families, ["betfair_exchange", "live_odds_consensus"])
        self.assertEqual(
            legs[0]["decision_sources"]["p_stats_before"], 0.50)

    def _all_family_votes(self):
        return [{"family": family, "weight": weight,
                 "market": "1X2", "specifier": "",
                 "outcome": "Home", "probability": 0.90,
                 "source": "test", "retrieved_at": None}
                for family, weight in ds.FAMILY_WEIGHTS.items()]

    def _leg_with_prior(self, contributions):
        row = leg(p_stats=0.50)
        row["decision_sources"] = {
            "contributions": contributions,
            "p_stats_before": 0.50, "p_stats_after": 0.50}
        return row

    def test_prior_list_family_is_ignored_by_name_not_a_crash(self):
        legs = [self._leg_with_prior(
            [{"family": ["betfair_exchange"], "weight": 0.12}])]
        records = ds.apply_votes_to_legs(
            legs, self._all_family_votes()[:1])
        self.assertEqual(len(records), 1)
        stamp = legs[0]["decision_sources"]
        self.assertIn("prior_contribution_family_not_plain_string",
                      stamp["ignored_prior_contributions"])
        self.assertEqual(
            [row["family"] for row in stamp["contributions"]],
            ["betfair_exchange"])

    def test_corrupted_family_row_counts_as_already_moved(self):
        # Owner decision 6, 27 December 2026: a corrupted row
        # with a readable family blocks that family forever,
        # other families still move inside the cap.
        legs = [self._leg_with_prior(
            [{"family": "betfair_exchange", "weight": "junk"}])]
        records = ds.apply_votes_to_legs(
            legs, self._all_family_votes())
        families = [row["family"] for row in records]
        self.assertNotIn("betfair_exchange", families)
        self.assertTrue(families)
        self.assertLessEqual(
            sum(row["weight"] for row in records),
            ds.TOTAL_WEIGHT_CAP + 1e-9)

    def test_prior_bad_weight_cannot_bypass_the_cap(self):
        for bad in (math.nan, math.inf, -1.0, True, "0.12"):
            with self.subTest(weight=repr(bad)):
                legs = [self._leg_with_prior(
                    [{"family": "prior_family", "weight": bad}])]
                records = ds.apply_votes_to_legs(
                    legs, self._all_family_votes())
                self.assertTrue(records)
                self.assertLessEqual(
                    sum(row["weight"] for row in records),
                    ds.TOTAL_WEIGHT_CAP + 1e-9)
                stamp = legs[0]["decision_sources"]
                self.assertIn(
                    "prior_contribution_weight_not_finite_number",
                    stamp["ignored_prior_contributions"])

    def test_prior_contributions_must_be_a_list(self):
        legs = [self._leg_with_prior("junk")]
        records = ds.apply_votes_to_legs(
            legs, self._all_family_votes()[:1])
        self.assertEqual(len(records), 1)
        stamp = legs[0]["decision_sources"]
        self.assertIn("prior_contributions_not_a_list",
                      stamp["ignored_prior_contributions"])
        self.assertEqual(len(stamp["contributions"]), 1)

    def test_prior_list_family_candidate_does_not_crash(self):
        candidates = [{"market": "1X2", "outcome": "Home",
                       "specifier": "", "raw_prob": 0.50,
                       "confidence": 50.0,
                       "decision_sources": {
                           "contributions": [
                               {"family": ["x"], "weight": 0.1}],
                           "raw_prob_before": 0.50}}]
        records = ds.apply_votes_to_candidates(
            candidates, self._all_family_votes()[:1])
        self.assertEqual(len(records), 1)
        self.assertIn(
            "prior_contribution_family_not_plain_string",
            candidates[0]["decision_sources"]
            ["ignored_prior_contributions"])

    def test_prior_huge_integer_weight_is_ignored_not_a_crash(self):
        for bad in (10 ** 400, -(10 ** 400)):
            with self.subTest(weight=bad):
                legs = [self._leg_with_prior(
                    [{"family": "prior_family", "weight": bad}])]
                records = ds.apply_votes_to_legs(
                    legs, self._all_family_votes())
                self.assertTrue(records)
                self.assertLessEqual(
                    sum(row["weight"] for row in records),
                    ds.TOTAL_WEIGHT_CAP + 1e-9)
                stamp = legs[0]["decision_sources"]
                self.assertIn(
                    "prior_contribution_weight_not_finite_number",
                    stamp["ignored_prior_contributions"])
                self.assertNotIn(
                    "prior_family",
                    [row["family"]
                     for row in stamp["contributions"]])

    def test_prior_huge_integer_weight_candidate_no_crash(self):
        candidates = [{"market": "1X2", "outcome": "Home",
                       "specifier": "", "raw_prob": 0.50,
                       "confidence": 50.0,
                       "decision_sources": {
                           "contributions": [
                               {"family": "prior_family",
                                "weight": 10 ** 400}],
                           "raw_prob_before": 0.50}}]
        records = ds.apply_votes_to_candidates(
            candidates, self._all_family_votes()[:1])
        self.assertEqual(len(records), 1)
        self.assertIn(
            "prior_contribution_weight_not_finite_number",
            candidates[0]["decision_sources"]
            ["ignored_prior_contributions"])

    def test_vote_huge_integer_weight_is_skipped_not_a_crash(self):
        for bad in (10 ** 400, -(10 ** 400)):
            with self.subTest(weight=bad):
                votes = [
                    {"family": "huge_family", "weight": bad,
                     "market": "1X2", "specifier": "",
                     "outcome": "Home", "probability": 0.90,
                     "source": "test", "retrieved_at": None},
                ] + self._all_family_votes()[:1]
                legs = [leg(p_stats=0.50)]
                records = ds.apply_votes_to_legs(legs, votes)
                self.assertEqual(
                    [row["family"] for row in records],
                    ["betfair_exchange"])

    def test_daily_scoring_fits_weight_on_settled_rows(self):
        rows = []
        for index in range(40):
            rows.append({
                "won": index % 4 != 0,
                "decision_sources": {"contributions": [{
                    "family": "betfair_exchange",
                    "source_probability": 0.75}]}})
        report = ds.score_decision_sources(rows)
        self.assertEqual(report["betfair_exchange"]["n"], 40)
        self.assertTrue(report["betfair_exchange"]["fitted"])
        self.assertIsNotNone(report["betfair_exchange"]["brier"])
        self.assertEqual(report["google_ai_mode"]["n"], 0)

    def test_run_files_merge_duplicate_live_odds_with_provenance(self):
        import json
        import tempfile
        events = [{"eventId": "sr:match:1", "home": "A", "away": "B"}]
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "msport_comparison.json"),
                      "w") as handle:
                json.dump({"sr:match:1": {"msport_1x2": {
                    "Home": 2.0, "Draw": 3.0, "Away": 4.0}}}, handle)
            with open(os.path.join(folder, "consensus_2026-12-26.json"),
                      "w") as handle:
                json.dump({"fixtures": {"sr:match:1": {"fair_probs": {
                    "Home": 0.60, "Draw": 0.25, "Away": 0.15}}}}, handle)
            records = ds.records_from_run_files(
                folder, events, "2026-12-26T01:00:00Z")
        rows = records["live_odds_consensus"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["value"]["fair_probs"]["Home"], 0.60)
        self.assertEqual(
            rows[0]["value"]["odds_by_outcome"]["Home"], 2.0)
        self.assertEqual(rows[0]["value"]["duplicate_sources_merged"], 2)
        self.assertIn("independent book", rows[0]["source"])
        self.assertIn("consensus file", rows[0]["source"])

    def test_consensus_fair_probs_win_over_single_book_devig(self):
        votes = ds.votes_from_context(context(
            "live_odds_consensus",
            {"market": "1X2",
             "fair_probs": {"Home": 0.60},
             "odds_by_outcome": {"Home": 2.0, "Draw": 3.0,
                                 "Away": 4.0}}))
        by_outcome = {v["outcome"]: v["probability"] for v in votes}
        self.assertEqual(by_outcome["Home"], 0.60)
        self.assertIn("Draw", by_outcome)

    def test_contribution_records_carry_before_and_after(self):
        legs = [leg()]
        votes = ds.votes_from_context(context(
            "live_odds_consensus",
            {"market": "1X2", "fair_probs": {"Home": 0.75}}))
        contributions = ds.apply_votes_to_legs(legs, votes)
        self.assertEqual(contributions[0]["p_stats_before"], 0.55)
        self.assertEqual(contributions[0]["p_stats_after"],
                         legs[0]["decision_sources"]["p_stats_after"])
        candidates = [{"market": "1X2", "outcome": "Home",
                       "specifier": "", "raw_prob": 0.55,
                       "confidence": 55.0}]
        cand = ds.apply_votes_to_candidates(candidates, votes)
        self.assertEqual(cand[0]["raw_prob_before"], 0.55)
        self.assertEqual(cand[0]["raw_prob_after"],
                         candidates[0]["decision_sources"]
                         ["raw_prob_after"])


if __name__ == "__main__":
    unittest.main()
