"""Authenticity: forged record and sidecar cannot open the gate.

Purpose: lane 4726 round 6 proved a forged consumed record plus a
forged sidecar with matching digests opens the gate with no apply
record anywhere, binding proves consistency not authenticity, and a
consistent forged proven_empty stamp opens too. These tests pin the
fix: the caller re-derives accepted, joined and consumed from the
apply records and evidence files the sidecar digest binds, answered
comes from evidence only, and proven empty binds the events packet
digest and fixture recount.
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


class AuthenticityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = Path(self.tmp.name)
        self.pack_path = self.run / "aimode_cloud_query_pack.json"
        self.pack_raw = json.dumps(PACK).encode()
        self.pack_path.write_bytes(self.pack_raw)
        self.evidence_path = self.run / "aimode_owner_evidence.json"
        self.evidence_path.write_text(json.dumps(EVIDENCE))
        self.task_id = tasks_from_tiers(PACK)[0]["task_id"]

    def tearDown(self):
        self.tmp.cleanup()

    def cron_call(self):
        return caller_main([
            "--run-dir", str(self.run), "--date", "2026-12-28",
            "--generation", "main", "--pack", str(self.pack_path),
            "--agent", "any-agent",
            "--evidence", str(self.evidence_path),
            "--consumed",
            str(self.run / "aimode_owner_consumed.json"),
            "--now", "1000"])

    def forge(self, record, evidence=None, extra=None):
        """Forged record plus internally consistent forged sidecar."""
        if evidence is not None:
            self.evidence_path.write_text(json.dumps(evidence))
        raw = (json.dumps(record, sort_keys=True) + "\n").encode()
        (self.run / "aimode_owner_consumed.json").write_bytes(raw)
        sidecar = {
            "consumed_sha256": hashlib.sha256(raw).hexdigest(),
            "pack_sha256": hashlib.sha256(
                self.pack_raw).hexdigest(),
            "accepted_tasks": len(record["accepted_task_ids"]),
            "joined_tasks": len(record["joined_task_ids"]),
            "consumed_tasks": len(record["consumed_task_ids"]),
        }
        if extra:
            sidecar.update(extra)
        (self.run / "aimode_owner_consumed_provenance.json"
         ).write_text(json.dumps(sidecar))

    def full(self):
        return {"accepted_task_ids": [self.task_id],
                "joined_task_ids": [self.task_id],
                "consumed_task_ids": [self.task_id]}

    def test_forged_record_and_sidecar_no_apply_refuses(self):
        self.forge(self.full())
        with self.assertRaisesRegex(ValueError, "signature"):
            self.cron_call()

    def test_consumed_claimed_empty_evidence_refuses(self):
        self.forge(self.full(), evidence={})
        with self.assertRaisesRegex(ValueError, "signature"):
            self.cron_call()

    def test_forged_sidecar_digests_but_apply_disagrees(self):
        # Real apply file says nothing consumed; forged record and
        # sidecar bind its real digest, re-derivation still refuses.
        apply_raw = json.dumps({"records": []}).encode()
        (self.run / "aimode_apply_records.json").write_bytes(
            apply_raw)
        evidence_raw = self.evidence_path.read_bytes()
        self.forge(self.full(), extra={
            "apply_file": "aimode_apply_records.json",
            "apply_sha256": hashlib.sha256(apply_raw).hexdigest(),
            "apply_records": 0,
            "evidence_file": "aimode_owner_evidence.json",
            "evidence_sha256": hashlib.sha256(
                evidence_raw).hexdigest(),
        })
        with self.assertRaisesRegex(ValueError, "signature"):
            self.cron_call()

    def test_real_producer_record_still_opens(self):
        (self.run / "aimode_apply_records.json").write_text(
            json.dumps({"records": [
                {"field": "expected_goals", "eventId": "e1",
                 "side": "home", "accepted": 1,
                 "joined_bucket": 1, "consumed": 1}]}))
        produce_consumed(str(self.run), str(self.pack_path),
                                board_date="2026-12-28",
                                generation_id="main")
        self.assertEqual(self.cron_call(), 0)

    def test_empty_record_no_apply_waits_not_refuses(self):
        produce_consumed(str(self.run), str(self.pack_path),
                                board_date="2026-12-28",
                                generation_id="main")
        self.assertEqual(self.cron_call(), 2)

    def test_consistent_forged_proven_empty_refuses(self):
        pack = {"tiers": [], "producer": {
            "board_date": "2026-12-28", "generation": "main",
            "proven_empty": True, "fixture_count": 82,
            "total_queries": 0, "task_count": 0}}
        self.pack_raw = json.dumps(pack).encode()
        self.pack_path.write_bytes(self.pack_raw)
        self.evidence_path.write_text("{}")
        produce_consumed(str(self.run), str(self.pack_path),
                                board_date="2026-12-28",
                                generation_id="main")
        with self.assertRaisesRegex(ValueError, "events|proven"):
            self.cron_call()

    def test_proven_empty_bound_to_events_opens(self):
        events = {"events": [
            {"eventId": "e%d" % n} for n in range(5)]}
        events_raw = json.dumps(events).encode()
        (self.run / "events.json").write_bytes(events_raw)
        pack = {"tiers": [], "producer": {
            "board_date": "2026-12-28", "generation": "main",
            "proven_empty": True, "fixture_count": 5,
            "total_queries": 0, "task_count": 0,
            "events_file": "events.json",
            "events_sha256": hashlib.sha256(
                events_raw).hexdigest()}}
        self.pack_raw = json.dumps(pack).encode()
        self.pack_path.write_bytes(self.pack_raw)
        self.evidence_path.write_text("{}")
        produce_consumed(str(self.run), str(self.pack_path),
                                board_date="2026-12-28",
                                generation_id="main")
        self.assertEqual(self.cron_call(), 0)


if __name__ == "__main__":
    unittest.main()
