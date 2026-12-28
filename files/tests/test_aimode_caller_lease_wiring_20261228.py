"""Lane 4649: cron caller must use the atomic file lease.

Lane 4642 blocker: run_caller loaded its own copy, claimed in
memory and saved unfenced, so two loaded copies both claimed and
the last save erased answered work, epoch stayed 0. These tests
drive the public caller only.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_owner_caller import run_caller  # noqa: E402


def pack():
    return {
        "date": "2026-12-28", "egress": "cloud", "generatedAt": "x",
        "execution": {}, "excluded_fixtures": [],
        "tiers": [{"tier": "xg_all_fixtures", "queries": 1, "entries": [
            {"rank": 1, "tier": "xg_all_fixtures", "eventId": "e1",
             "home": "A", "away": "B", "league": "L", "query": "xg A",
             "cache_path": "c", "validation": {}, "side": "home",
             "team": "A", "field": "xg"}]}],
    }


class CallerLeaseWiringTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="lane4649-")
        self.job_path = os.path.join(self.dir, "aimode_owner_job.json")

    def record(self):
        with open(self.job_path) as handle:
            return json.load(handle)

    def bytes_now(self):
        with open(self.job_path, "rb") as handle:
            return handle.read()

    def test_claim_advances_epoch_and_second_agent_refused(self):
        first = run_caller(self.dir, "2026-12-28", "main", pack(),
                           "agent-one", {"xg A": "1.40"}, now=1000.0)
        self.assertEqual(first["exit_code"], 2)
        self.assertGreaterEqual(self.record()["lease_epoch"], 1)
        before = self.bytes_now()
        second = run_caller(self.dir, "2026-12-28", "main", pack(),
                            "agent-two", {}, now=1100.0)
        self.assertEqual(second["exit_code"], 3)
        self.assertEqual(second["owner"], "agent-one")
        self.assertEqual(self.bytes_now(), before)
        self.assertEqual(self.record()["tasks"][0]["state"], "answered")

    def test_fresh_lock_refuses_caller_and_preserves_record(self):
        run_caller(self.dir, "2026-12-28", "main", pack(),
                   "agent-one", {"xg A": "1.40"}, now=1000.0)
        before = self.bytes_now()
        with open(self.job_path + ".lock", "w") as handle:
            json.dump({"token": "held", "created_at": 1100.0,
                       "pid": 1}, handle)
        result = run_caller(self.dir, "2026-12-28", "main", pack(),
                            "agent-one", {}, now=1100.0)
        self.assertEqual(result["exit_code"], 3)
        self.assertEqual(self.bytes_now(), before)
        self.assertEqual(self.record()["tasks"][0]["state"], "answered")

    def test_takeover_after_expiry_advances_epoch_keeps_answered(self):
        run_caller(self.dir, "2026-12-28", "main", pack(),
                   "agent-one", {"xg A": "1.40"}, now=1000.0)
        epoch = self.record()["lease_epoch"]
        result = run_caller(self.dir, "2026-12-28", "main", pack(),
                            "agent-two", {}, now=2000.0)
        self.assertTrue(result["claimed"])
        self.assertGreater(self.record()["lease_epoch"], epoch)
        self.assertEqual(self.record()["tasks"][0]["state"], "answered")
        with open(os.path.join(self.dir,
                               "aimode_owner_answers.json")) as handle:
            self.assertEqual(json.load(handle), {"xg A": "1.40"})


if __name__ == "__main__":
    unittest.main()
