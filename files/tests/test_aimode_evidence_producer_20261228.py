"""Evidence producer: shard answers merge verbatim or refuse by name.

Purpose: lane 4642 found no code writes aimode_owner_evidence.json.
These tests pin the producer contract: exact query to verbatim
answer, unknown or conflicting answers refuse and write nothing,
identical duplicates dedupe, zero shards writes empty evidence with
provenance, planted symlink never written through.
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

from aimode_evidence_producer import produce_evidence  # noqa: E402

PACK = {"tiers": [{"tier": "expected_goals", "entries": [
    {"event_id": "e1", "field": "expected_goals", "side": "home",
     "query": "q xg home"},
    {"event_id": "e1", "field": "referee", "side": "",
     "query": "q referee"},
]}]}


class EvidenceProducerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = Path(self.tmp.name)
        (self.run / "pack.json").write_text(json.dumps(PACK))
        self.shards = self.run / "aimode_shards"
        self.shards.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def shard(self, name, payload):
        (self.shards / name).write_text(json.dumps(payload))

    def produce(self):
        return produce_evidence(str(self.run),
                                str(self.run / "pack.json"))

    def test_merges_verbatim_and_writes_provenance(self):
        self.shard("a.json", {"q xg home": "1.42 verbatim"})
        self.shard("b.json", {"answers": {"q referee": "Ref Name"}})
        result = self.produce()
        evidence = json.loads(
            (self.run / "aimode_owner_evidence.json").read_text())
        self.assertEqual(evidence, {"q xg home": "1.42 verbatim",
                                    "q referee": "Ref Name"})
        self.assertEqual(result["answered_queries"], 2)
        self.assertEqual(result["pending_queries"], 0)
        prov = json.loads((self.run /
                           "aimode_owner_evidence_provenance.json"
                           ).read_text())
        self.assertEqual(prov["shard_files"], ["a.json", "b.json"])
        self.assertEqual(len(prov["pack_sha256"]), 64)

    def test_unknown_query_refuses_writes_nothing(self):
        self.shard("a.json", {"q invented": "x"})
        with self.assertRaisesRegex(ValueError, "unknown query"):
            self.produce()
        self.assertFalse(
            (self.run / "aimode_owner_evidence.json").exists())

    def test_conflicting_answers_refuse(self):
        self.shard("a.json", {"q xg home": "1.42"})
        self.shard("b.json", {"q xg home": "9.99"})
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.produce()
        self.assertFalse(
            (self.run / "aimode_owner_evidence.json").exists())

    def test_identical_duplicate_dedupes_counted(self):
        self.shard("a.json", {"q xg home": "1.42"})
        self.shard("b.json", {"q xg home": "1.42"})
        result = self.produce()
        self.assertEqual(result["duplicates_deduped"], 1)
        self.assertEqual(result["pending_queries"], 1)

    def test_empty_answer_and_malformed_shard_refuse(self):
        self.shard("a.json", {"q xg home": "  "})
        with self.assertRaisesRegex(ValueError, "empty answer"):
            self.produce()
        (self.shards / "a.json").write_text("{not json")
        with self.assertRaisesRegex(ValueError, "malformed"):
            self.produce()

    def test_zero_shards_writes_empty_with_provenance(self):
        result = self.produce()
        self.assertEqual(result["answered_queries"], 0)
        self.assertEqual(result["shard_files"], [])
        evidence = json.loads(
            (self.run / "aimode_owner_evidence.json").read_text())
        self.assertEqual(evidence, {})

    def test_planted_symlink_not_written_through(self):
        victim = self.run / "victim.txt"
        victim.write_text("keep")
        os.symlink(victim, self.run / "aimode_owner_evidence.json")
        self.shard("a.json", {"q xg home": "1.42"})
        self.produce()
        self.assertEqual(victim.read_text(), "keep")
        self.assertFalse(
            (self.run / "aimode_owner_evidence.json").is_symlink())


if __name__ == "__main__":
    unittest.main()
