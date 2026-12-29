"""Cron seam hybrid: one consumed file opens the gate, forged cannot.

Purpose: lane 4708 round 5 found the real cron shape broken. Both
cron bodies pass only --consumed, the producer wrote only consumed
ids, and the caller refused that bare record for missing accepted
and joined proof, so the gate could never open when tasks exist.
Self asserted ids in one call opened it with no provenance check,
and a forged proven empty stamp opened it too. These tests pin
the seam: the producer emits accepted, joined and consumed in the
one file bound by a provenance sidecar digest, the caller CLI
verifies that binding, and stamp lies refuse by name.
Inputs: temp run folders built in each test. Outputs: pass or fail.
Failure behaviour: any contract drift fails by name.
"""

import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# Dummy test fixture only; real secret lives in Secure Vault.
os.environ.setdefault("GOAT_AIMODE_HMAC_SECRET",
                      "test-only-hmac-secret-value-0123456789")

from aimode_consumed_producer import produce_consumed  # noqa: E402
from aimode_owner_caller import main as caller_main  # noqa: E402
from aimode_owner_pipeline import tasks_from_tiers  # noqa: E402

PACK = {"tiers": [{"tier": "xg_all_fixtures", "entries": [
    {"event_id": "e1", "field": "xg", "side": "home",
     "query": "q xg home"},
]}]}
EVIDENCE = {"q xg home": "1.42 verbatim"}


class CronSeamHybridTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = Path(self.tmp.name)
        self.pack_path = self.run / "aimode_cloud_query_pack.json"
        self.pack_path.write_text(json.dumps(PACK))
        (self.run / "aimode_owner_evidence.json").write_text(
            json.dumps(EVIDENCE))
        self.task_id = tasks_from_tiers(PACK)[0]["task_id"]

    def tearDown(self):
        self.tmp.cleanup()

    def cron_call(self):
        """The exact cron shape: only --consumed, no accepted file."""
        return caller_main([
            "--run-dir", str(self.run), "--date", "2026-12-28",
            "--generation", "main", "--pack", str(self.pack_path),
            "--agent", "any-agent",
            "--evidence",
            str(self.run / "aimode_owner_evidence.json"),
            "--consumed",
            str(self.run / "aimode_owner_consumed.json"),
            "--now", "1000"])

    def produce_full(self):
        (self.run / "aimode_apply_records.json").write_text(
            json.dumps({"records": [
                {"field": "expected_goals", "eventId": "e1",
                 "side": "home", "accepted": 1,
                 "joined_bucket": 1, "consumed": 1}]}))
        return produce_consumed(str(self.run), str(self.pack_path),
                                board_date="2026-12-28",
                                generation_id="main")

    def test_cron_shape_producer_record_opens_gate(self):
        self.produce_full()
        record = json.loads(
            (self.run / "aimode_owner_consumed.json").read_text())
        self.assertEqual(record["accepted_task_ids"], [self.task_id])
        self.assertEqual(record["joined_task_ids"], [self.task_id])
        self.assertEqual(record["consumed_task_ids"], [self.task_id])
        self.assertEqual(self.cron_call(), 0)

    def test_self_asserted_record_without_sidecar_refuses(self):
        (self.run / "aimode_owner_consumed.json").write_text(
            json.dumps({
                "accepted_task_ids": [self.task_id],
                "joined_task_ids": [self.task_id],
                "consumed_task_ids": [self.task_id]}))
        with self.assertRaisesRegex(ValueError, "provenance"):
            self.cron_call()

    def test_tampered_record_after_produce_refuses(self):
        self.produce_full()
        path = self.run / "aimode_owner_consumed.json"
        record = json.loads(path.read_text())
        record["consumed_task_ids"] = [self.task_id, "forged"]
        path.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "provenance|digest"):
            self.cron_call()

    def test_forged_proven_empty_stamp_lies_refuse(self):
        for stamp in (
                {"board_date": "2026-12-28", "generation": "main",
                 "proven_empty": True, "fixture_count": True,
                 "total_queries": 0, "task_count": 0},
                {"board_date": "2026-12-28", "generation": "main",
                 "proven_empty": True, "fixture_count": 5,
                 "total_queries": 0, "task_count": 7},
                {"board_date": "2026-12-28", "generation": "main",
                 "proven_empty": True, "fixture_count": 5,
                 "total_queries": False, "task_count": 0}):
            pack = {"tiers": [], "producer": stamp}
            self.pack_path.write_text(json.dumps(pack))
            (self.run / "aimode_owner_consumed.json").write_text(
                json.dumps({"consumed_task_ids": []}))
            with self.assertRaisesRegex(ValueError, "provenance|stamp"):
                self.cron_call()

    def test_honest_proven_empty_stamp_opens(self):
        # Lane 4732: honest empty binds the events packet digest
        # and fixture recount, a bare consistent stamp refuses.
        events_raw = json.dumps({"events": [
            {"eventId": "e%d" % n} for n in range(5)]}).encode()
        (self.run / "events.json").write_bytes(events_raw)
        pack = {"tiers": [], "producer": {
            "board_date": "2026-12-28", "generation": "main",
            "proven_empty": True, "fixture_count": 5,
            "total_queries": 0, "task_count": 0,
            "events_file": "events.json",
            "events_sha256": hashlib.sha256(
                events_raw).hexdigest()}}
        self.pack_path.write_text(json.dumps(pack))
        (self.run / "aimode_owner_evidence.json").write_text("{}")
        produce_consumed(str(self.run), str(self.pack_path),
                                board_date="2026-12-28",
                                generation_id="main")
        self.assertEqual(self.cron_call(), 0)


if __name__ == "__main__":
    unittest.main()
