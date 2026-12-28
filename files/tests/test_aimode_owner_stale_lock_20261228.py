"""Stale lock recovery: a crashed holder must not brick the job.

The atomic lease lock is held only for short file operations. A
holder that crashes mid-claim leaves the lock file behind, and every
later agent refused forever. These tests pin recovery of a lock
older than the named stale bound, refusal of a fresh lock, and
release that never unlinks a successor lock.
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_owner_pipeline import (  # noqa: E402
    _acquire_lock,
    _release_lock,
    claim_job_file,
    run_owner_stage_file,
    save_job_file,
)

PACK = {"tiers": [{"tier": "xg_all_fixtures", "queries": 1, "entries": [
    {"query": "xg home team", "eventId": "e1", "side": "home"}]}]}


class StaleLockTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="lane4618-")
        self.path = os.path.join(self.dir, "owner-job.json")
        self.lock = self.path + ".lock"

    def claim(self, agent, now):
        return claim_job_file(
            self.path, PACK, "2026-12-28", "main", agent, now,
            pace_seconds=0, lease_seconds=300)

    def write_legacy_lock(self, mtime):
        with open(self.lock, "w") as handle:
            handle.write("")
        os.utime(self.lock, (mtime, mtime))

    def test_stale_legacy_empty_lock_recovered(self):
        # Lock shape left by a crashed holder of the current code.
        self.write_legacy_lock(1000)
        result = self.claim("agent-a", 1000 + 121)
        self.assertTrue(result["claimed"])
        self.assertFalse(os.path.exists(self.lock))

    def test_stale_recorded_lock_recovered(self):
        with open(self.lock, "w") as handle:
            json.dump({"token": "dead-holder", "created_at": 1000,
                       "pid": 999999}, handle)
        result = self.claim("agent-a", 1000 + 121)
        self.assertTrue(result["claimed"])
        self.assertFalse(os.path.exists(self.lock))

    def test_fresh_lock_refused_by_name_untouched(self):
        self.write_legacy_lock(1000)
        result = self.claim("agent-a", 1000 + 60)
        self.assertFalse(result["claimed"])
        self.assertEqual(result["reason"], "lease_lock_held")
        self.assertTrue(os.path.exists(self.lock))
        self.assertFalse(os.path.exists(self.path))

    def test_stage_recovers_stale_lock_and_drives(self):
        self.write_legacy_lock(1000)
        calls = []

        def runner(queries):
            calls.append(list(queries))
            return {q: "verbatim answer" for q in queries}

        result = run_owner_stage_file(
            self.path, PACK, "2026-12-28", "main", "agent-a",
            runner, 1000 + 121, pace_seconds=0, lease_seconds=300)
        self.assertTrue(result["claimed"])
        self.assertEqual(calls, [["xg home team"]])

    def test_save_recovers_stale_lock(self):
        first = self.claim("agent-a", 1000)
        self.write_legacy_lock(1000)
        epoch = save_job_file(first["job"], self.path,
                              first["lease_epoch"], now=1000 + 121)
        self.assertEqual(epoch, first["lease_epoch"])
        self.assertFalse(os.path.exists(self.lock))

    def test_release_never_unlinks_successor_lock(self):
        held = _acquire_lock(self.path, now=1000)
        self.assertIsNotNone(held)
        # Holder hung, lock was recovered, successor created its own.
        with open(self.lock, "w") as handle:
            json.dump({"token": "successor", "created_at": 2000,
                       "pid": 4242}, handle)
        _release_lock(held)
        self.assertTrue(os.path.exists(self.lock))
        with open(self.lock) as handle:
            self.assertEqual(json.load(handle)["token"], "successor")

    def test_normal_claim_leaves_no_lock_behind(self):
        result = self.claim("agent-a", 1000)
        self.assertTrue(result["claimed"])
        self.assertEqual(sorted(os.listdir(self.dir)),
                         ["owner-job.json"])


if __name__ == "__main__":
    unittest.main()
