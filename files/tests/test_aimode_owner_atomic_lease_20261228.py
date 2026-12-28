"""Atomic lease claim and fenced save for the AI Mode owner job file.

Two agents loading the same saved record must not both claim, and a
stale owner copy must not save over a replacement owner.
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_owner_pipeline import (  # noqa: E402
    claim_job_file,
    load_job,
    save_job_file,
)

PACK = {"tiers": [{"tier": "xg_all_fixtures", "queries": 1, "entries": [
    {"query": "xg home team", "eventId": "e1", "side": "home"}]}]}


class AtomicLeaseTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="lane4610-")
        self.path = os.path.join(self.dir, "owner-job.json")

    def claim(self, agent, now):
        return claim_job_file(self.path, PACK, "2026-12-28", "main",
                              agent, now, lease_seconds=300)

    def read(self):
        with open(self.path, "rb") as handle:
            return handle.read()

    def test_first_claim_creates_and_second_live_claim_refused(self):
        first = self.claim("agent-a", 1000)
        self.assertTrue(first["claimed"])
        self.assertEqual(first["lease_epoch"], 1)
        before = self.read()
        second = self.claim("agent-b", 1100)
        self.assertFalse(second["claimed"])
        self.assertEqual(second["owner"], "agent-a")
        self.assertEqual(self.read(), before)

    def test_held_lock_refused_by_name(self):
        self.claim("agent-a", 1000)
        with open(self.path + ".lock", "w") as handle:
            handle.write("held")
        result = self.claim("agent-b", 2000)
        self.assertFalse(result["claimed"])
        self.assertEqual(result["reason"], "lease_lock_held")

    def test_takeover_advances_epoch_and_preserves_consumed(self):
        first = self.claim("agent-a", 1000)
        job = first["job"]
        batch = job.next_batch("agent-a", 1000)["tasks"]
        job.record("agent-a", batch[0]["task_id"], "answered", 1000)
        job.record("agent-a", batch[0]["task_id"], "consumed", 1000)
        save_job_file(job, self.path, first["lease_epoch"])
        second = self.claim("agent-b", 2000)
        self.assertTrue(second["claimed"])
        self.assertTrue(second["resumed"])
        self.assertEqual(second["lease_epoch"], 2)
        states = [t["state"] for t in second["job"].tasks.values()]
        self.assertEqual(states, ["consumed"])

    def test_stale_epoch_save_refused_current_epoch_saves(self):
        first = self.claim("agent-a", 1000)
        stale = load_job(json.loads(self.read()))
        self.claim("agent-b", 2000)
        before = self.read()
        with self.assertRaises(ValueError):
            save_job_file(stale, self.path, first["lease_epoch"])
        self.assertEqual(self.read(), before)
        record = json.loads(self.read())
        current = load_job(record)
        epoch = save_job_file(current, self.path, record["lease_epoch"])
        self.assertEqual(epoch, record["lease_epoch"])

    def test_no_temp_or_lock_left_behind(self):
        self.claim("agent-a", 1000)
        self.assertEqual(sorted(os.listdir(self.dir)), ["owner-job.json"])


if __name__ == "__main__":
    unittest.main()
