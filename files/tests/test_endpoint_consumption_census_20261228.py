#!/usr/bin/env python3
"""Producer, reader, consumption census for restored families.

Lane 4330, 28 December 2026. The 28 December board attached all
thirteen families missing on 82 fixtures and the ledger read
consumed false with no alarm naming the silent zero. Attachment
must never count as consumption, and a family consumed on zero
fixtures must fail the census by name unless a lawful unavailable
reason is recorded for it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from endpoint_consumption_census import (  # noqa: E402
    census_alarms, family_census)
from restored_endpoint_families import REGISTRY  # noqa: E402


def coverage(present_by_family):
    return {family: {"present": present_by_family.get(family, 0),
                     "eligible": 82,
                     "missing_reasons": {}}
            for family in REGISTRY}


class FamilyCensusTests(unittest.TestCase):
    def test_thirteen_families_all_zero_alarms_each_by_name(self):
        census = family_census(coverage({}), verdicts=[])
        self.assertEqual(len(census), 13)
        alarms = census_alarms(census)
        self.assertEqual(len(alarms), 13)
        for family in REGISTRY:
            self.assertTrue(
                any(family in alarm for alarm in alarms), family)

    def test_present_without_reader_is_not_consumed(self):
        census = family_census(
            coverage({"live_odds_consensus": 80}), verdicts=[])
        row = census["live_odds_consensus"]
        self.assertEqual(row["present"], 80)
        self.assertEqual(row["consumed"], 0)
        self.assertEqual(row["affected"], 0)

    def test_reader_contribution_counts_consumed_and_affected(self):
        verdicts = [{
            "decision_source_contributions": [
                {"family": "live_odds_consensus",
                 "contribution": 0.02},
                {"family": "betfair_exchange",
                 "contribution": 0.0}]}]
        census = family_census(
            coverage({"live_odds_consensus": 80,
                      "betfair_exchange": 10}),
            verdicts=verdicts)
        self.assertEqual(
            census["live_odds_consensus"]["consumed"], 1)
        self.assertEqual(
            census["live_odds_consensus"]["affected"], 1)
        self.assertEqual(census["betfair_exchange"]["consumed"], 1)
        self.assertEqual(census["betfair_exchange"]["affected"], 0)

    def test_named_unavailable_reason_silences_only_that_family(self):
        census = family_census(
            coverage({}), verdicts=[],
            unavailable={"google_ai_mode":
                         "captcha blocked, zero answers, "
                         "pending queue named"})
        alarms = census_alarms(census)
        self.assertEqual(len(alarms), 12)
        self.assertFalse(
            any("google_ai_mode" in alarm for alarm in alarms))
        self.assertEqual(
            census["google_ai_mode"]["unavailable_reason"],
            "captcha blocked, zero answers, pending queue named")

    def test_context_present_is_arrival_not_consumption(self):
        events = [{"restored_endpoint_context": {
            "sky_sports_fixture_discovery": {"status": "present"}}}]
        census = family_census(
            coverage({"sky_sports_fixture_discovery": 1}),
            verdicts=[], events=events)
        row = census["sky_sports_fixture_discovery"]
        self.assertEqual(row["consumed"], 0)
        census = family_census(
            coverage({"sky_sports_fixture_discovery": 1}),
            verdicts=[{"endpoint_family_reads": [
                "sky_sports_fixture_discovery"]}], events=events)
        row = census["sky_sports_fixture_discovery"]
        self.assertEqual(row["consumed"], 1)
        self.assertEqual(row["affected"], 0)


if __name__ == "__main__":
    unittest.main()
