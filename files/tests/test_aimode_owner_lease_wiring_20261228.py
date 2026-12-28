"""Lease wiring: the file-backed owner stage claims atomically.

Lane 4610 fenced the saved record, but run_owner_stage still claimed
in memory, so two agents from the same record could both drive
shards. These tests pin the stage and the consumed marker to the
atomic claim and the fenced save.
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_owner_pipeline import (  # noqa: E402
    mark_consumed_file,
    run_owner_stage_file,
)

PACK = {"tiers": [{"tier": "xg_all_fixtures", "queries": 1, "entries": [
    {"query": "xg home team", "eventId": "e1", "side": "home"}]}]}


def answering_runner(calls):
    def run(queries):
        calls.append(list(queries))
        return {q: "verbatim answer" for q in queries}
    return run


class LeaseWiringTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="lane4614-")
        self.path = os.path.join(self.dir, "owner-job.json")
        self.calls = []

    def stage(self, agent, now):
        return run_owner_stage_file(
            self.path, PACK, "2026-12-28", "main", agent,
            answering_runner(self.calls), now,
            pace_seconds=0, lease_seconds=300)

    def read_bytes(self):
        with open(self.path, "rb") as handle:
            return handle.read()

    def read(self):
        return json.loads(self.read_bytes())

    def test_first_stage_claims_answers_and_saves_epoch(self):
        result = self.stage("agent-a", 1000)
        self.assertTrue(result["claimed"])
        self.assertTrue(result["saved"])
        self.assertEqual(result["answers"],
                         {"xg home team": "verbatim answer"})
        record = self.read()
        self.assertEqual(record["owner"], "agent-a")
        self.assertEqual(record["lease_epoch"], result["lease_epoch"])
        self.assertEqual(record["tasks"][0]["state"], "answered")
        # Answered alone never opens the analysis gate.
        self.assertEqual(result["gate"]["state"], "wait")

    def test_second_agent_live_lease_refused_no_shard_file_untouched(self):
        self.stage("agent-a", 1000)
        before = self.read_bytes()
        calls_before = len(self.calls)
        result = self.stage("agent-b", 1100)
        self.assertFalse(result["claimed"])
        self.assertEqual(result["owner"], "agent-a")
        self.assertEqual(result["answers"], {})
        self.assertEqual(len(self.calls), calls_before)
        self.assertEqual(self.read_bytes(), before)
        self.assertEqual(result["gate"]["state"], "wait")

    def test_takeover_after_expiry_epoch_advances_consumed_preserved(self):
        first = self.stage("agent-a", 1000)
        task_id = self.read()["tasks"][0]["task_id"]
        gate = mark_consumed_file(self.path, "agent-a", [task_id], 1001,
                                  first["lease_epoch"])
        self.assertEqual(gate["state"], "ready")
        second = self.stage("agent-b", 2000)
        self.assertTrue(second["claimed"])
        self.assertTrue(second["resumed"])
        self.assertGreater(second["lease_epoch"], first["lease_epoch"])
        record = self.read()
        self.assertEqual(record["owner"], "agent-b")
        self.assertEqual(record["tasks"][0]["state"], "consumed")
        # Consumed work is never re-driven.
        self.assertEqual(second["answers"], {})

    def test_stale_epoch_mark_consumed_refused_disk_untouched(self):
        first = self.stage("agent-a", 1000)
        task_id = self.read()["tasks"][0]["task_id"]
        self.stage("agent-b", 2000)
        before = self.read_bytes()
        with self.assertRaises(ValueError):
            mark_consumed_file(self.path, "agent-a", [task_id], 2001,
                               first["lease_epoch"])
        self.assertEqual(self.read_bytes(), before)

    def test_held_lock_refused_by_name_no_shard(self):
        with open(self.path + ".lock", "w") as handle:
            handle.write("held")
        result = self.stage("agent-a", 1000)
        self.assertFalse(result["claimed"])
        self.assertEqual(result["reason"], "lease_lock_held")
        self.assertEqual(self.calls, [])
        self.assertFalse(os.path.exists(self.path))


if __name__ == "__main__":
    unittest.main()
