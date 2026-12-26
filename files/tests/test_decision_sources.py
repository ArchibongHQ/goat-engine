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
        legs = [leg("Home", 0.56), leg("Away", 0.54)]
        votes = ds.votes_from_context(context(
            "perplexity_platform_predictions",
            {"market": "1X2", "outcome": "Away",
             "probability": 0.95}))
        votes += ds.votes_from_context(context(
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

    def test_language_model_estimate_votes_without_price(self):
        votes = ds.votes_from_context(context(
            "gemini_odds_gap_fill",
            {"market": "1X2", "outcome": "Home",
             "odds_estimate_probability": 0.70}))
        self.assertEqual(len(votes), 1)
        self.assertEqual(votes[0]["probability"], 0.70)
        self.assertTrue(votes[0]["unverified"])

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

    def test_bare_lean_without_probability_never_votes(self):
        # A lean with no recorded probability has no magnitude.
        # Inventing 0.62 would move legs on a number nobody stated.
        for value in ({"lean": "home"},
                      {"lean": "home", "lean_probability": None},
                      {"lean": "home", "lean_probability": "junk"},
                      {"direction": "over"}):
            votes = ds.votes_from_context(context(
                "fixture_intel_panel", value))
            self.assertEqual(votes, [], value)

    def test_lean_with_recorded_probability_still_votes(self):
        votes = ds.votes_from_context(context(
            "fixture_intel_panel",
            {"lean": "home", "lean_probability": 0.71}))
        self.assertEqual(len(votes), 1)
        self.assertEqual(votes[0]["probability"], 0.71)
        self.assertEqual(votes[0]["outcome"], "Home")

    def test_huge_integer_probability_refuses_without_crash(self):
        # A records file can carry a 400 digit integer. It must
        # refuse with no vote, never crash the whole call, and a
        # lawful family beside it still votes.
        huge = 10 ** 400
        for value in ({"lean": "home", "lean_probability": huge},
                      {"lean": "home", "lean_probability": -huge},
                      {"market": "1X2", "outcome": "Home",
                       "probability": huge},
                      {"market": "1X2",
                       "fair_probs": {"Home": huge}},
                      {"market": "1X2",
                       "odds_by_outcome": {"Home": huge}}):
            votes = ds.votes_from_context(context(
                "fixture_intel_panel", value))
            self.assertEqual(votes, [], value)
        mixed = context("fixture_intel_panel",
                        {"lean": "home", "lean_probability": huge})
        mixed.update(context(
            "live_odds_consensus",
            {"lean": "home", "lean_probability": 0.71}))
        votes = ds.votes_from_context(mixed)
        self.assertEqual(len(votes), 1)
        self.assertEqual(votes[0]["family"], "live_odds_consensus")
        self.assertEqual(votes[0]["probability"], 0.71)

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


if __name__ == "__main__":
    unittest.main()
