#!/usr/bin/env python3
"""Synthetic tests for the endpoint re-attach stage.

Every payload here is synthetic and labelled as such. No network
call is made. The defect under test: producer records written
after the first attach inside acquire.py never reached the
bucket, so all thirteen families read present zero silently.
"""
import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import endpoint_reattach as stage
import restored_endpoint_families as ref

NOW = "2026-12-28T02:00:00+00:00"


def event(**kw):
    base = {"eventId": "sr:match:12345678", "home": "Alpha FC",
            "away": "Beta United", "league": "Synthetic League"}
    base.update(kw)
    return base


def row(source="synthetic lawful route", **kw):
    base = {"eventId": "sr:match:12345678", "home": "Alpha FC",
            "away": "Beta United", "retrieved_at": NOW,
            "source": source, "value": {"note": "synthetic context"}}
    base.update(kw)
    return base


class TestReattach(unittest.TestCase):
    def test_late_producer_records_become_present(self):
        events = [event()]
        first = ref.attach_restored_context(events, {}, retrieved_at=NOW)
        self.assertEqual(
            first["coverage"]["espn_fixture_discovery"]["present"], 0)
        late = {"espn_fixture_discovery": [row()]}
        summary = stage.reattach(events, late, retrieved_at=NOW)
        block = events[0]["restored_endpoint_context"]
        self.assertEqual(
            block["espn_fixture_discovery"]["status"], "present")
        stamp = summary["reattach"]
        self.assertEqual(
            stamp["present_before"]["espn_fixture_discovery"], 0)
        self.assertEqual(
            stamp["present_after"]["espn_fixture_discovery"], 1)
        self.assertNotIn(
            "espn_fixture_discovery", stamp["zero_families_named"])

    def test_zero_families_are_named_with_reasons(self):
        events = [event()]
        summary = stage.reattach(events, {}, retrieved_at=NOW)
        zero = summary["reattach"]["zero_families_named"]
        self.assertEqual(set(zero), set(ref.REGISTRY))
        for reasons in zero.values():
            self.assertTrue(reasons)

    def test_discarded_and_unknown_families_refused_by_name(self):
        events = [event()]
        records = {"apify_flashscore_actor": [row()],
                   "openweather": [row()],
                   "openclaw_gateway": [row()],
                   "made_up_family": [row()]}
        summary = stage.reattach(events, records, retrieved_at=NOW)
        refused = summary["reattach"]["refused_family_names"]
        self.assertEqual(refused, ["apify_flashscore_actor",
                                   "made_up_family", "openclaw_gateway",
                                   "openweather"])
        block = events[0]["restored_endpoint_context"]
        self.assertEqual(set(block), set(ref.REGISTRY))

    def test_simulated_fixture_never_gains_context(self):
        events = [event(league="Simulated Reality League")]
        records = {"espn_fixture_discovery": [row()]}
        summary = stage.reattach(events, records, retrieved_at=NOW)
        self.assertEqual(
            events[0]["restored_endpoint_context"]["status"],
            "excluded_simulated_fixture")
        self.assertEqual(summary["eligible_fixtures"], 0)

    def test_reattach_is_idempotent_on_present_counts(self):
        events = [event()]
        records = {"espn_fixture_discovery": [row()]}
        stage.reattach(events, records, retrieved_at=NOW)
        again = stage.reattach(
            events, copy.deepcopy(records), retrieved_at=NOW)
        self.assertEqual(
            again["reattach"]["present_before"]
            ["espn_fixture_discovery"], 1)
        self.assertEqual(
            again["reattach"]["present_after"]
            ["espn_fixture_discovery"], 1)

    def test_first_writer_wins_and_empty_never_blocks(self):
        target = {}
        refused = set()
        stage._merge_records(
            target, {"espn_fixture_discovery": []}, refused)
        stage._merge_records(
            target,
            {"espn_fixture_discovery": [row(source="producer")]},
            refused)
        stage._merge_records(
            target,
            {"espn_fixture_discovery": [row(source="late")]}, refused)
        rows = target["espn_fixture_discovery"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "producer")
        self.assertEqual(refused, set())


class TestRunStage(unittest.TestCase):
    def test_stage_writes_events_and_coverage_back(self):
        with tempfile.TemporaryDirectory() as work:
            with open(os.path.join(work, "events.json"), "w",
                      encoding="utf-8") as handle:
                json.dump([event()], handle)
            records = {"espn_fixture_discovery": [row()]}
            with open(os.path.join(
                    work, "restored_endpoint_records.json"), "w",
                    encoding="utf-8") as handle:
                json.dump(records, handle)
            summary = stage.run_stage(work, retrieved_at=NOW)
            self.assertEqual(
                summary["reattach"]["present_after"]
                ["espn_fixture_discovery"], 1)
            with open(os.path.join(work, "events.json"),
                      encoding="utf-8") as handle:
                written = json.load(handle)
            self.assertEqual(
                written[0]["restored_endpoint_context"]
                ["espn_fixture_discovery"]["status"], "present")
            with open(os.path.join(
                    work, "restored_endpoint_coverage.json"),
                    encoding="utf-8") as handle:
                coverage = json.load(handle)
            self.assertIn("reattach", coverage)
            self.assertEqual(len(coverage["coverage"]), 13)

    def test_missing_events_file_is_a_hard_error(self):
        with tempfile.TemporaryDirectory() as work:
            with self.assertRaises(OSError):
                stage.run_stage(work, retrieved_at=NOW)


if __name__ == "__main__":
    unittest.main()
