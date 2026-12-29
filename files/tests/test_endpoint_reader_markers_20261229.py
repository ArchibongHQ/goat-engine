#!/usr/bin/env python3
"""Reader marker tests: copied context is not consumption.

Purpose: prove the selector reader writes endpoint_family_reads
only for families it actually read, context identity cross-checks
with evidence inside the present value, decision and audit
families only on a lawful extracted vote, and that the endpoint
census then counts those families consumed while identity free or
missing rows stay unreconciled by name.
Inputs: synthetic context rows only. No network, no booking.
Outputs: pass or fail only.
Failure behaviour: a marker without a read, a missing marker after
a read, or a census count that disagrees fails by name.
Run from files: python -m unittest tests.test_endpoint_reader_markers_20261229
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import decision_sources as ds
import sky_sports_consumption as sky
import betfair_exchange_consumption as betfair
import perplexity_platform_predictions_consumption as perplexity

NOW = "2026-12-29T06:00:00+00:00"
HOME = "Synthetic Home"
AWAY = "Synthetic Away"
EVENT_ID = "sr:match:900001"


def row(value, source="synthetic lawful producer row"):
    return {"status": "present", "value": value, "source": source,
            "retrieved_at": NOW}


def event(context):
    return {"eventId": EVENT_ID, "home": HOME, "away": AWAY,
            "league": "Synthetic Test League",
            "restored_endpoint_context": context}


class ContextReaderTest(unittest.TestCase):
    """Context families read only on identity evidence."""

    def test_matched_sides_earns_marker_and_census_consumed(self):
        context = {"sky_sports_fixture_discovery": row(
            {"matched_sides": ["home", "away"], "news_count": 2})}
        verdict = {"eventId": EVENT_ID}
        votes = ds.stamp_verdict_reads(verdict, context, HOME, AWAY)
        self.assertEqual(votes, [])
        self.assertEqual(verdict["endpoint_family_reads"],
                         ["sky_sports_fixture_discovery"])
        self.assertEqual(
            verdict["endpoint_identity_cross_checks"]
            ["sky_sports_fixture_discovery"]["weight"], 0.0)
        result = sky.census([event(context)], {EVENT_ID: verdict})
        self.assertEqual(result["counts"]["consumed"], 1)
        self.assertEqual(result["counts"]["unreconciled"], 0)

    def test_copied_context_without_identity_earns_no_marker(self):
        context = {"sky_sports_fixture_discovery": row(
            {"news_count": 2})}
        verdict = {"eventId": EVENT_ID}
        ds.stamp_verdict_reads(verdict, context, HOME, AWAY)
        self.assertEqual(verdict["endpoint_family_reads"], [])
        self.assertEqual(verdict["restored_endpoint_context"], {})
        result = sky.census([event(context)], {EVENT_ID: verdict})
        self.assertEqual(result["counts"]["consumed"], 0)
        self.assertEqual(result["counts"]["unreconciled"], 1)

    def test_value_naming_both_teams_earns_marker(self):
        context = {"espn_fixture_discovery": row(
            {"home": HOME, "away": AWAY, "news_count": 1})}
        record = ds.read_endpoint_context(context, HOME, AWAY)
        self.assertEqual(record["endpoint_family_reads"],
                         ["espn_fixture_discovery"])
        self.assertEqual(
            record["endpoint_read_basis"]["espn_fixture_discovery"],
            "value_names_both_teams")

    def test_wrong_teams_and_missing_rows_earn_no_marker(self):
        context = {
            "espn_fixture_discovery": row(
                {"home": HOME, "away": "Other Away"}),
            "bbc_sport_fixture_discovery": {
                "status": "missing", "value": None,
                "reason": "no lawful record acquired for this "
                          "fixture yet",
                "source": None, "retrieved_at": NOW},
            "flashscore_fixture_discovery": row(
                {"matched_sides": ["home"]}),
        }
        record = ds.read_endpoint_context(context, HOME, AWAY)
        self.assertEqual(record["endpoint_family_reads"], [])
        self.assertEqual(record["restored_endpoint_context"], {})

    def test_provenance_free_row_earns_no_marker(self):
        bad = row({"matched_sides": ["home", "away"]})
        bad["source"] = None
        record = ds.read_endpoint_context(
            {"sky_sports_fixture_discovery": bad}, HOME, AWAY)
        self.assertEqual(record["endpoint_family_reads"], [])


class DecisionReaderTest(unittest.TestCase):
    """Decision and audit families read only on a lawful vote."""

    def test_decision_vote_marker_and_named_weight_contribution(self):
        context = {"betfair_exchange": row({
            "market": "1X2", "specifier": "",
            "fair_probs": {"Home": 0.6}})}
        verdict = {"eventId": EVENT_ID}
        votes = ds.stamp_verdict_reads(verdict, context, HOME, AWAY)
        self.assertEqual(verdict["endpoint_family_reads"],
                         ["betfair_exchange"])
        legs = [{"market": "1X2", "outcome": "Home",
                 "specifier": "", "p_stats": 0.5, "p_fair": 0.5,
                 "odds": 2.0}]
        contributions = ds.apply_votes_to_legs(legs, votes)
        self.assertEqual(len(contributions), 1)
        self.assertEqual(contributions[0]["weight"],
                         betfair.NAMED_WEIGHT)
        self.assertEqual(contributions[0]["named_weight"],
                         betfair.NAMED_WEIGHT)
        verdict["decision_source_contributions"] = contributions
        verdict["selection"] = {"market": "1X2", "outcome": "Home",
                                "final_p": legs[0]["final_p"]}
        result = betfair.census([event(context)],
                                {EVENT_ID: verdict})
        self.assertEqual(result["counts"]["consumed"], 1)
        self.assertEqual(result["counts"]["affected"], 1)

    def test_audit_vote_marker_consumed_at_weight_zero(self):
        context = {"perplexity_platform_predictions": row({
            "market": "1X2", "specifier": "", "outcome": "Home",
            "probability": 0.6})}
        verdict = {"eventId": EVENT_ID}
        votes = ds.stamp_verdict_reads(verdict, context, HOME, AWAY)
        self.assertEqual(verdict["endpoint_family_reads"],
                         ["perplexity_platform_predictions"])
        legs = [{"market": "1X2", "outcome": "Home",
                 "specifier": "", "p_stats": 0.5, "p_fair": 0.5,
                 "odds": 2.0}]
        self.assertEqual(ds.apply_votes_to_legs(legs, votes), [])
        self.assertEqual(legs[0]["p_stats"], 0.5)
        result = perplexity.census([event(context)],
                                   {EVENT_ID: verdict})
        self.assertEqual(result["counts"]["consumed"], 1)
        self.assertEqual(result["counts"]["affected"], 0)

    def test_present_row_without_lawful_vote_earns_no_marker(self):
        context = {
            "betfair_exchange": row({"lean": "home"}),
            "google_ai_mode": row({"probability": 62,
                                   "outcome": "Home"}),
        }
        record = ds.read_endpoint_context(context, HOME, AWAY)
        self.assertEqual(record["endpoint_family_reads"], [])
        self.assertEqual(record["restored_endpoint_context"], {})

    def test_reads_follow_lane_order_and_copy_read_rows_only(self):
        context = {
            "gemini_odds_gap_fill": row({
                "market": "1X2", "outcome": "Home",
                "probability": 0.55}),
            "sky_sports_fixture_discovery": row(
                {"matched_sides": ["away", "home"]}),
            "espn_fixture_discovery": row({"news_count": 1}),
        }
        record = ds.read_endpoint_context(context, HOME, AWAY)
        self.assertEqual(record["endpoint_family_reads"], [
            "sky_sports_fixture_discovery", "gemini_odds_gap_fill"])
        self.assertEqual(
            sorted(record["restored_endpoint_context"]),
            ["gemini_odds_gap_fill", "sky_sports_fixture_discovery"])
        record["restored_endpoint_context"][
            "sky_sports_fixture_discovery"]["value"][
                "matched_sides"].append("extra")
        self.assertEqual(
            context["sky_sports_fixture_discovery"]["value"]
            ["matched_sides"], ["away", "home"])

    def test_provenance_free_decision_row_votes_nothing(self):
        # A lawful probability with no source or retrieved time
        # must not move a leg while the verdict names no read.
        for mutate in (
                lambda bad: bad.update(source=None),
                lambda bad: bad.update(retrieved_at=None),
                lambda bad: bad.update(source="  "),
                lambda bad: bad.pop("source"),
                lambda bad: bad.pop("retrieved_at")):
            bad = row({"market": "1X2", "specifier": "",
                       "fair_probs": {"Home": 0.6}})
            mutate(bad)
            context = {"betfair_exchange": bad}
            verdict = {"eventId": EVENT_ID}
            votes = ds.stamp_verdict_reads(
                verdict, context, HOME, AWAY)
            self.assertEqual(votes, [])
            self.assertEqual(
                ds.votes_from_context(context), [])
            self.assertEqual(verdict["endpoint_family_reads"], [])
            legs = [{"market": "1X2", "outcome": "Home",
                     "specifier": "", "p_stats": 0.5,
                     "p_fair": 0.5, "odds": 2.0}]
            self.assertEqual(
                ds.apply_votes_to_legs(legs, votes), [])
            self.assertEqual(legs[0]["p_stats"], 0.5)

    def test_malformed_matched_sides_keeps_lawful_vote(self):
        # One malformed context row earns no marker and must not
        # crash the stamp or discard a lawful decision vote.
        context = {
            "sky_sports_fixture_discovery": row(
                {"matched_sides": [{"side": "home"}, "away"]}),
            "betfair_exchange": row({
                "market": "1X2", "specifier": "",
                "fair_probs": {"Home": 0.6}}),
        }
        verdict = {"eventId": EVENT_ID}
        votes = ds.stamp_verdict_reads(verdict, context, HOME, AWAY)
        self.assertEqual(verdict["endpoint_family_reads"],
                         ["betfair_exchange"])
        self.assertEqual(
            verdict["endpoint_read_basis"],
            {"betfair_exchange": "lawful_vote_extracted"})
        self.assertEqual(len(votes), 1)
        self.assertEqual(votes[0]["family"], "betfair_exchange")
        self.assertEqual(votes[0]["probability"], 0.6)


class SelectorWiringTest(unittest.TestCase):
    """The selector path stamps markers before any early return."""

    def test_no_markets_verdict_still_carries_reader_markers(self):
        import story_selector
        context = {"sky_sports_fixture_discovery": row(
            {"matched_sides": ["home", "away"], "news_count": 1})}
        fixture = {"eventId": EVENT_ID, "home": HOME, "away": AWAY,
                   "league": "Synthetic Test League",
                   "odds": {"markets": []}}
        # Impl entry directly: the public entry is hard gate fenced
        # and gate proof is a separate contract, not reader wiring.
        verdict = story_selector._select_fixture_impl(
            fixture,
            enrichment={"restored_endpoint_context": context})
        self.assertEqual(verdict["endpoint_family_reads"],
                         ["sky_sports_fixture_discovery"])
        self.assertIn("sky_sports_fixture_discovery",
                      verdict["restored_endpoint_context"])

    def test_reader_error_verdict_carries_empty_read_basis(self):
        import story_selector
        original = ds.stamp_verdict_reads

        def broken(*args, **kwargs):
            raise RuntimeError("synthetic reader failure")

        ds.stamp_verdict_reads = broken
        try:
            fixture = {"eventId": EVENT_ID, "home": HOME,
                       "away": AWAY,
                       "league": "Synthetic Test League",
                       "odds": {"markets": []}}
            verdict = story_selector._select_fixture_impl(
                fixture, enrichment={})
        finally:
            ds.stamp_verdict_reads = original
        self.assertEqual(verdict["endpoint_family_reads"], [])
        self.assertEqual(verdict["endpoint_read_basis"], {})
        self.assertIn("synthetic reader failure",
                      verdict["endpoint_reader_error"])


if __name__ == "__main__":
    unittest.main()
