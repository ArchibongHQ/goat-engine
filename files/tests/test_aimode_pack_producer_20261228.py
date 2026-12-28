"""Deterministic pack producer for the AI Mode owner job.

Lane 4642 round 3 found no code writes aimode_cloud_query_pack.json,
the file both cron owner steps name, and an empty tiers pack opens
the gate with no proof the builder saw any fixture. These tests pin
the producer: events in, pack file out, provenance stamped, empty
universe refused, proven empty named.
"""

import hashlib
import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import aimode_pack_producer as producer

DATE = "2026-12-28"
EVENTS = [{"eventId": "e1", "home": "A", "away": "B"},
          {"eventId": "e2", "home": "C", "away": "D"}]


def fake_pack(events, date, run_dir):
    """Pack builder seam: one xg entry, shape of the real builder."""
    return {"tiers": [{"tier": "xg_all_fixtures", "queries": 1,
                       "entries": [{"eventId": "e1", "side": "home",
                                    "field": "xg",
                                    "query": "xg for A?"}]}],
            "excluded_fixtures": []}


def empty_pack(events, date, run_dir):
    """Builder seam proving no gaps: tiers present, zero entries."""
    return {"tiers": [{"tier": "xg_all_fixtures", "queries": 0,
                       "entries": []}],
            "excluded_fixtures": []}


class PackProducerTest(unittest.TestCase):
    """Producer writes the named pack file with provenance."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = self.tmp.name
        self.events_path = os.path.join(self.run_dir, "events.json")
        with open(self.events_path, "w", encoding="utf-8") as handle:
            json.dump(EVENTS, handle)

    def tearDown(self):
        self.tmp.cleanup()

    def produce(self, builder=fake_pack):
        return producer.produce_pack(
            self.run_dir, DATE, "main", pack_builder=builder)

    def test_writes_pack_with_provenance(self):
        result = self.produce()
        self.assertEqual(result["exit_code"], 0)
        out = os.path.join(self.run_dir,
                           "aimode_cloud_query_pack.json")
        with open(out, encoding="utf-8") as handle:
            pack = json.load(handle)
        stamp = pack["producer"]
        self.assertEqual(stamp["board_date"], DATE)
        self.assertEqual(stamp["generation"], "main")
        self.assertEqual(stamp["fixture_count"], 2)
        self.assertEqual(stamp["total_queries"], 1)
        self.assertEqual(stamp["task_count"], 1)
        self.assertFalse(stamp["proven_empty"])
        with open(self.events_path, "rb") as handle:
            digest = hashlib.sha256(handle.read()).hexdigest()
        self.assertEqual(stamp["events_sha256"], digest)
        self.assertEqual(result["total_queries"], 1)

    def test_proven_empty_named_when_no_gaps(self):
        result = self.produce(builder=empty_pack)
        self.assertEqual(result["exit_code"], 0)
        self.assertTrue(result["proven_empty"])
        self.assertEqual(result["fixture_count"], 2)

    def test_zero_fixtures_refused_no_pack_written(self):
        with open(self.events_path, "w", encoding="utf-8") as handle:
            json.dump([], handle)
        with self.assertRaisesRegex(ValueError, "zero fixtures"):
            self.produce()
        self.assertFalse(os.path.exists(os.path.join(
            self.run_dir, "aimode_cloud_query_pack.json")))

    def test_missing_events_refused_by_name(self):
        os.unlink(self.events_path)
        with self.assertRaisesRegex(ValueError, "events packet"):
            self.produce()

    def test_malformed_pack_raises_before_write(self):
        def bad(events, date, run_dir):
            return {"no_tiers": []}
        with self.assertRaisesRegex(ValueError, "tiers"):
            self.produce(builder=bad)
        self.assertFalse(os.path.exists(os.path.join(
            self.run_dir, "aimode_cloud_query_pack.json")))

    def test_planted_symlink_target_not_written_through(self):
        victim = os.path.join(self.run_dir, "victim.json")
        with open(victim, "w", encoding="utf-8") as handle:
            handle.write("keep me")
        os.symlink(victim, os.path.join(
            self.run_dir, "aimode_cloud_query_pack.json"))
        self.produce()
        with open(victim, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "keep me")


if __name__ == "__main__":
    unittest.main()
