"""HMAC Option B: producer signs, caller verifies, fail closed.

Purpose: Peter approved Option B 29 Dec 2026. A fully consistent
forged apply, evidence, record and sidecar set must not open the
gate without the signing secret, which lives in Secure Vault and
reaches the process only as the GOAT_AIMODE_HMAC_SECRET runtime
environment value, never chat, files or code. Dummy values here
are test fixtures, not credentials. Every failure refuses by name
and nothing is repaired or clamped.
"""

import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aimode_consumed_producer import produce_consumed  # noqa: E402
from aimode_owner_caller import main as caller_main  # noqa: E402
from aimode_owner_pipeline import tasks_from_tiers  # noqa: E402

PACK = {"tiers": [{"tier": "xg_all_fixtures", "entries": [
    {"event_id": "e1", "field": "xg", "side": "home",
     "query": "q xg home"},
    {"event_id": "e1", "field": "referee", "side": "",
     "query": "q referee"},
]}]}
EVIDENCE = {"q xg home": "1.42 verbatim", "q referee": "Ref Name"}
RECORDS = [
    {"field": "expected_goals", "eventId": "e1", "side": "home",
     "accepted": 1, "joined_bucket": 1, "consumed": 1},
    {"field": "referee", "eventId": "e1", "accepted": 1,
     "joined_bucket": 1, "consumed": 1},
]
SECRET = "test-only-hmac-secret-value-0123456789"
WRONG = "test-only-wrong-secret-value-9876543210"
DATE = "2026-12-29"
GEN = "main"


class HmacSigningTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = Path(self.tmp.name)
        (self.run / "pack.json").write_text(json.dumps(PACK))
        (self.run / "aimode_owner_evidence.json").write_text(
            json.dumps(EVIDENCE))
        (self.run / "aimode_apply_records.json").write_text(
            json.dumps(RECORDS))
        env = mock.patch.dict(
            os.environ, {"GOAT_AIMODE_HMAC_SECRET": SECRET})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.tmp.cleanup)

    def produce(self):
        return produce_consumed(str(self.run),
                                str(self.run / "pack.json"),
                                board_date=DATE, generation_id=GEN)

    def call(self, date=DATE, gen=GEN):
        return caller_main([
            "--run-dir", str(self.run), "--date", date,
            "--generation", gen, "--pack",
            str(self.run / "pack.json"), "--agent", "tester",
            "--evidence",
            str(self.run / "aimode_owner_evidence.json"),
            "--consumed",
            str(self.run / "aimode_owner_consumed.json")])

    def sidecar(self):
        return json.loads((self.run /
                           "aimode_owner_consumed_provenance.json"
                           ).read_text())

    def write_sidecar(self, prov):
        (self.run / "aimode_owner_consumed_provenance.json"
         ).write_text(json.dumps(prov, sort_keys=True) + "\n")

    def test_honest_round_trip_opens_gate(self):
        result = self.produce()
        self.assertEqual(result["consumed_tasks"], 2)
        prov = self.sidecar()
        self.assertEqual(prov["hmac"]["algorithm"], "HMAC-SHA256")
        self.assertEqual(prov["board_date"], DATE)
        self.assertEqual(prov["generation_id"], GEN)
        self.assertEqual(prov["fixture_ids"], ["e1"])
        self.assertEqual(prov["field_universe"],
                         ["referee", "xg"])
        self.assertNotIn(SECRET, json.dumps(prov))
        self.assertEqual(self.call(), 0)

    def test_missing_secret_producer_refuses_writes_nothing(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(
                    ValueError, "GOAT_AIMODE_HMAC_SECRET"):
                self.produce()
        self.assertFalse(
            (self.run / "aimode_owner_consumed.json").exists())

    def test_missing_secret_caller_refuses(self):
        self.produce()
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(
                    ValueError, "GOAT_AIMODE_HMAC_SECRET"):
                self.call()

    def test_wrong_secret_caller_refuses(self):
        self.produce()
        with mock.patch.dict(
                os.environ, {"GOAT_AIMODE_HMAC_SECRET": WRONG}):
            with self.assertRaisesRegex(ValueError, "signature"):
                self.call()

    def test_forged_consistent_set_without_secret_refuses(self):
        # Forge record and sidecar with correct digests and counts,
        # the exact set that opened the gate before signing.
        ids = [t["task_id"] for t in tasks_from_tiers(PACK)]
        record = {"accepted_task_ids": ids, "joined_task_ids": ids,
                  "consumed_task_ids": ids}
        raw = json.dumps(record, sort_keys=True) + "\n"
        (self.run / "aimode_owner_consumed.json").write_text(raw)
        prov = {
            "pack_file": "pack.json",
            "pack_sha256": hashlib.sha256(
                (self.run / "pack.json").read_bytes()).hexdigest(),
            "evidence_file": "aimode_owner_evidence.json",
            "evidence_sha256": hashlib.sha256(
                (self.run / "aimode_owner_evidence.json"
                 ).read_bytes()).hexdigest(),
            "apply_file": "aimode_apply_records.json",
            "apply_sha256": hashlib.sha256(
                (self.run / "aimode_apply_records.json"
                 ).read_bytes()).hexdigest(),
            "apply_records": 2, "known_tasks": 2,
            "answered_queries": 2,
            "consumed_file": "aimode_owner_consumed.json",
            "consumed_sha256": hashlib.sha256(
                raw.encode()).hexdigest(),
            "accepted_tasks": 2, "joined_tasks": 2,
            "consumed_tasks": 2, "joined_not_consumed": 0,
            "pending_tasks": 0, "duplicates_deduped": 0,
            "board_date": DATE, "generation_id": GEN,
            "fixture_ids": ["e1"],
            "field_universe": ["referee", "xg"],
        }
        self.write_sidecar(prov)
        with self.assertRaisesRegex(ValueError, "signature"):
            self.call()

    def test_changed_date_generation_and_count_refuse(self):
        self.produce()
        with self.assertRaisesRegex(ValueError, "board date|signature"):
            self.call(date="2026-12-30")
        with self.assertRaisesRegex(
                ValueError, "generation|signature"):
            self.call(gen="early")
        prov = self.sidecar()
        prov["consumed_tasks"] = 1
        self.write_sidecar(prov)
        with self.assertRaisesRegex(ValueError, "signature|count"):
            self.call()


if __name__ == "__main__":
    unittest.main()
