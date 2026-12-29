#!/usr/bin/env python3
"""Marker survival tests: merged and slim verdicts keep the record.

Purpose: prove the endpoint reader marker record written on the
story verdict survives goat_merge propagation onto the merged
board verdict and the Arbiter slim verdict key filter, so the
endpoint census reading those verdicts can count a real read.
Inputs: synthetic context rows only. No network, no booking.
Outputs: pass or fail only.
Failure behaviour: a marker lost, spliced, invented for a
pre-marker verdict, or shared by reference fails by name.
Run from files: python -m unittest tests.test_endpoint_marker_survival_20261229
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import arbiter_producers
import decision_sources as ds
import goat_merge
import sky_sports_consumption as sky

NOW = "2026-12-29T06:00:00+00:00"
HOME = "Synthetic Home"
AWAY = "Synthetic Away"
EVENT_ID = "sr:match:900002"
FAMILY = "sky_sports_fixture_discovery"


def context():
    return {FAMILY: {
        "status": "present",
        "value": {"matched_sides": ["home", "away"], "news_count": 2},
        "source": "synthetic lawful producer row",
        "retrieved_at": NOW}}


def story_verdict():
    verdict = {"eventId": EVENT_ID}
    ds.stamp_verdict_reads(verdict, context(), HOME, AWAY)
    return verdict


def event():
    return {"eventId": EVENT_ID, "home": HOME, "away": AWAY,
            "league": "Synthetic Test League",
            "restored_endpoint_context": context()}


class MergedSurvivalTest(unittest.TestCase):
    """The merged board verdict carries the whole marker record."""

    def test_marker_record_survives_merge_and_census_counts_it(self):
        story = story_verdict()
        merged = {"eventId": EVENT_ID, "verdict": "SELECTION"}
        counts = goat_merge.propagate_data_consumption_record(
            [merged], {EVENT_ID: story})
        self.assertEqual(counts["propagated"], 1)
        for field in goat_merge.ENDPOINT_MARKER_FIELDS:
            self.assertEqual(merged[field], story[field], field)
        result = sky.census([event()], {EVENT_ID: merged})
        self.assertEqual(result["counts"]["consumed"], 1)
        self.assertEqual(result["counts"]["unreconciled"], 0)

    def test_empty_marker_list_replaces_stale_final_record(self):
        # The reader ran and read nothing. That empty record is
        # evidence and must replace a stale marker claim, never
        # leave the old claim standing beside it.
        story = {"eventId": EVENT_ID, "endpoint_family_reads": [],
                 "restored_endpoint_context": {},
                 "endpoint_identity_cross_checks": {},
                 "endpoint_read_basis": {}}
        merged = {"eventId": EVENT_ID,
                  "endpoint_family_reads": [FAMILY],
                  "restored_endpoint_context": context(),
                  "endpoint_identity_cross_checks": {FAMILY: {}},
                  "endpoint_read_basis": {FAMILY: "stale"}}
        goat_merge.propagate_data_consumption_record(
            [merged], {EVENT_ID: story})
        self.assertEqual(merged["endpoint_family_reads"], [])
        self.assertEqual(merged["restored_endpoint_context"], {})
        result = sky.census([event()], {EVENT_ID: merged})
        self.assertEqual(result["counts"]["consumed"], 0)
        self.assertEqual(result["counts"]["unreconciled"], 1)

    def test_pre_marker_story_invents_no_record(self):
        story = {"eventId": EVENT_ID, "weather": {"present": True}}
        merged = {"eventId": EVENT_ID, "verdict": "SELECTION"}
        goat_merge.propagate_data_consumption_record(
            [merged], {EVENT_ID: story})
        for field in goat_merge.ENDPOINT_MARKER_FIELDS:
            self.assertNotIn(field, merged)

    def test_partial_story_record_never_splices_stale_rows(self):
        # A story record missing one field clears that field on
        # the final verdict instead of splicing the fresh marker
        # list onto stale read rows from another run.
        story = story_verdict()
        del story["restored_endpoint_context"]
        merged = {"eventId": EVENT_ID,
                  "restored_endpoint_context": context()}
        goat_merge.propagate_data_consumption_record(
            [merged], {EVENT_ID: story})
        self.assertEqual(merged["endpoint_family_reads"], [FAMILY])
        self.assertNotIn("restored_endpoint_context", merged)

    def test_merged_record_is_a_deep_copy(self):
        story = story_verdict()
        merged = {"eventId": EVENT_ID}
        goat_merge.propagate_data_consumption_record(
            [merged], {EVENT_ID: story})
        merged["restored_endpoint_context"][FAMILY]["source"] = "x"
        merged["endpoint_family_reads"].append("other_family")
        self.assertEqual(
            story["restored_endpoint_context"][FAMILY]["source"],
            "synthetic lawful producer row")
        self.assertEqual(story["endpoint_family_reads"], [FAMILY])


class SlimSurvivalTest(unittest.TestCase):
    """The Arbiter slim verdict keeps the marker record whole."""

    def test_marker_record_survives_slim_and_census_counts_it(self):
        verdict = story_verdict()
        verdict["unrelated_bulk"] = {"drop": "me"}
        slim = arbiter_producers._slim_verdict(verdict)
        self.assertNotIn("unrelated_bulk", slim)
        for field in goat_merge.ENDPOINT_MARKER_FIELDS:
            self.assertEqual(slim[field], verdict[field], field)
        result = sky.census([event()], {EVENT_ID: slim})
        self.assertEqual(result["counts"]["consumed"], 1)

    def test_slim_without_marker_invents_no_record(self):
        slim = arbiter_producers._slim_verdict(
            {"eventId": EVENT_ID, "market": "1X2"})
        for field in goat_merge.ENDPOINT_MARKER_FIELDS:
            self.assertNotIn(field, slim)

    def test_slim_record_is_not_shared_with_source(self):
        verdict = story_verdict()
        slim = arbiter_producers._slim_verdict(verdict)
        slim["endpoint_read_basis"][FAMILY] = "changed"
        self.assertNotEqual(
            verdict["endpoint_read_basis"][FAMILY], "changed")
        self.assertEqual(
            copy.deepcopy(slim["endpoint_family_reads"]), [FAMILY])


if __name__ == "__main__":
    unittest.main()
