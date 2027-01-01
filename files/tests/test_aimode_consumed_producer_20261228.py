"""Consumed producer: apply records prove consumption or refuse.

Purpose: lane 4642 found no code writes aimode_owner_consumed.json,
so the consumed record was trusted as supplied and an agent could
mark every answered task consumed and open the gate. These tests
pin the producer contract: a task is consumed only when an apply
record matches event, field and side with accepted, joined and
consumed all truthy and the exact query holds verbatim evidence.
Unknown, ambiguous or evidence-free consumed records refuse by
name and write nothing. Absent apply records write empty consumed
with provenance, so the gate waits and never opens by absence.
Inputs: temp run folders built in each test. Outputs: pass or fail.
Failure behaviour: any contract drift fails by name.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aimode_consumed_producer import produce_consumed  # noqa: E402
from aimode_owner_pipeline import tasks_from_tiers  # noqa: E402

PACK = {"tiers": [{"tier": "xg_all_fixtures", "entries": [
    {"event_id": "e1", "field": "xg", "side": "home",
     "query": "q xg home"},
    {"event_id": "e1", "field": "referee", "side": "",
     "query": "q referee"},
    {"event_id": "e1", "field": "stats", "side": "",
     "query": "q stats"},
]}]}
EVIDENCE = {"q xg home": "1.42 verbatim", "q referee": "Ref Name",
            "q stats": "stats verbatim"}


class ConsumedProducerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = Path(self.tmp.name)
        (self.run / "pack.json").write_text(json.dumps(PACK))
        (self.run / "aimode_owner_evidence.json").write_text(
            json.dumps(EVIDENCE))
        # Joined analysis input carrying the google_ai side, so
        # expected-goals consumed can prove readback.
        (self.run / "events.json").write_text(json.dumps([
            {"eventId": "e1", "home": "Home FC", "away": "Away FC",
             "xg": {"home": {"xgf": 1.42, "xga": 1.10, "n": 9,
                             "src": "google_ai", "kind": "proxy",
                             "weight": 0.5, "measured": False,
                             "low_confidence": True}}}]))
        self.tasks = {t["field"]: t["task_id"]
                      for t in tasks_from_tiers(PACK)}

    def tearDown(self):
        self.tmp.cleanup()

    def apply_records(self, records):
        (self.run / "aimode_apply_records.json").write_text(
            json.dumps(records))

    def produce(self):
        return produce_consumed(str(self.run),
                                str(self.run / "pack.json"))

    def consumed_ids(self):
        return json.loads(
            (self.run / "aimode_owner_consumed.json").read_text()
        )["consumed_task_ids"]

    def test_consumed_only_with_accepted_joined_and_evidence(self):
        self.apply_records({"records": [
            {"field": "expected_goals", "eventId": "e1",
             "side": "home", "accepted": 1, "joined_bucket": 1,
             "consumed": 1},
            {"field": "referee", "eventId": "e1", "accepted": 1,
             "joined_bucket": 1, "consumed": 0},
            {"field": "recent_results", "eventId": "e1",
             "accepted": 1, "joined_bucket": 0, "consumed": 0},
        ]})
        result = self.produce()
        self.assertEqual(self.consumed_ids(), [self.tasks["xg"]])
        self.assertEqual(result["consumed_tasks"], 1)
        self.assertEqual(result["joined_not_consumed"], 1)
        self.assertEqual(result["pending_tasks"], 2)
        prov = json.loads((self.run /
                           "aimode_owner_consumed_provenance.json"
                           ).read_text())
        self.assertEqual(prov["known_tasks"], 3)
        self.assertEqual(prov["answered_queries"], 3)
        self.assertTrue(prov["pack_sha256"])
        self.assertTrue(prov["apply_sha256"])

    def test_absent_apply_records_write_empty_consumed(self):
        result = self.produce()
        self.assertEqual(self.consumed_ids(), [])
        self.assertEqual(result["apply_records"], 0)
        self.assertEqual(result["pending_tasks"], 3)

    def test_consumed_without_evidence_refuses_no_write(self):
        (self.run / "aimode_owner_evidence.json").write_text(
            json.dumps({"q referee": "Ref Name"}))
        self.apply_records([
            {"field": "expected_goals", "eventId": "e1",
             "side": "home", "accepted": 1, "joined_bucket": 1,
             "consumed": 1}])
        with self.assertRaisesRegex(ValueError, "no verbatim evidence"):
            self.produce()
        self.assertFalse(
            (self.run / "aimode_owner_consumed.json").exists())

    def test_unknown_consumed_record_refuses_no_write(self):
        self.apply_records([
            {"field": "expected_goals", "eventId": "nope",
             "side": "home", "accepted": 1, "joined_bucket": 1,
             "consumed": 1}])
        with self.assertRaisesRegex(ValueError, "matches no pack task"):
            self.produce()
        self.assertFalse(
            (self.run / "aimode_owner_consumed.json").exists())

    def test_missing_evidence_file_refuses(self):
        os.unlink(self.run / "aimode_owner_evidence.json")
        with self.assertRaisesRegex(ValueError, "evidence file missing"):
            self.produce()

    def test_duplicates_dedupe_and_symlink_not_written_through(self):
        record = {"field": "referee", "eventId": "e1",
                  "accepted": 1, "joined_bucket": 1, "consumed": 1}
        self.apply_records([record, dict(record)])
        target = self.run / "elsewhere.json"
        target.write_text("keep me")
        os.symlink(target, self.run / "aimode_owner_consumed.json")
        result = self.produce()
        self.assertEqual(self.consumed_ids(), [self.tasks["referee"]])
        self.assertEqual(result["duplicates_deduped"], 1)
        self.assertEqual(target.read_text(), "keep me")


if __name__ == "__main__":
    unittest.main()
