"""Lane 300: lane 291 re-review probes, failing first.

Ruled rows must not present unverified proof as present. The board
generation head must be read back. A ruling cannot predate the
generation it names, and a negated scope cannot hide behind a long
clause. The caller cannot supply today. A self-authored junk packet
must refuse under caller-supplied expected artefact and reflection
identity plus the mutation replay content schema.
"""
import hashlib
import inspect
import json
import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from consumption_proof import (  # noqa: E402
    check_consumption_ledger, stamp_ledger, verify_consumption_gate)
from tests.test_lane275_consumption_gate_repair import (  # noqa: E402
    GEN, HEAD, PRODUCER, TODAY, check, codes, ledger, row, ruling,
    zero_row)

EXPECTED_IDENTITY = {
    "synthetic_consumed": {
        "artefact_path": "verdicts.json",
        "artefact_field": "xg.home",
        "reflection_artefact": "board.json",
        "reflection_field": "card.expected_goals",
    },
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Lane300RepairTest(unittest.TestCase):
    def setUp(self):
        # Local import so the neighbour test class is not collected
        # again as part of this file.
        from tests.test_lane275_consumption_gate_repair import (
            Lane275GateBoundaryTest)
        self.packet = Lane275GateBoundaryTest()

    def gate(self, folder, **kw):
        kw.setdefault("_today_for_tests", TODAY)
        return verify_consumption_gate(
            folder, expected_generation_id=GEN, expected_head=HEAD,
            expected_producer=PRODUCER, **kw)

    def test_ruled_invented_proof_hashes_refuse_at_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder, rows=[zero_row()])
            result = self.gate(folder)
            self.assertFalse(result["passed"], result)
            self.assertEqual(result["done"], [])
            self.assertEqual(result["ruled"], [])
            got = {f["code"] for f in result["failures"]}
            self.assertTrue(
                {"gate_hash_mismatch", "gate_readback_mismatch",
                 "gate_reflection_mismatch"} & got, got)

    def test_ruled_carried_unverified_trace_listed_absent(self):
        r = zero_row()
        for field in ("artefact", "board_reflection",
                      "mutation_control"):
            del r[field]
        del r["caller_trace"]["evidence_artefact"]
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder, rows=[r])
            result = self.gate(folder)
            self.assertTrue(result["passed"], result["failures"])
            self.assertEqual(result["ruled"], ["synthetic_consumed"])
            self.assertEqual(
                result["ruled_absent_proof_fields"]["synthetic_consumed"],
                ["caller_trace", "artefact", "board_reflection",
                 "mutation_control"])

    def test_board_head_mismatch_refuses_and_absence_named(self):
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            board_path = os.path.join(folder, "board_generation.json")
            with open(board_path, encoding="utf-8") as handle:
                board = json.load(handle)
            board["head"] = "deadbee"
            with open(board_path, "w", encoding="utf-8") as handle:
                json.dump(board, handle, sort_keys=True)
            result = self.gate(folder)
            self.assertFalse(result["passed"], result)
            self.assertIn("expected_head_mismatch",
                          {f["code"] for f in result["failures"]})
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            result = self.gate(folder)
            self.assertTrue(result["passed"], result["failures"])
            self.assertIsNone(result["board_head"])
            self.assertTrue(
                any("board_generation.json" in note
                    and "no head" in note
                    for note in result["notes"]), result["notes"])

    def test_ruling_date_before_generation_refuses(self):
        result = check(ledger([zero_row(ruling=ruling(
            date="2020-01-01", expiry="2026-12-26"))]))
        self.assertFalse(result["passed"], result)
        self.assertIn("ruling_date_before_generation", codes(result))
        self.assertIn("zero_consumed", codes(result))

    def test_scope_long_negation_refuses_not_done_exception_passes(self):
        scope = ("does not, under any reading of the earlier long "
                 "discussion about other boards, cover generation %s "
                 "with board gap ships disclosed" % GEN)
        result = check(ledger([zero_row(ruling=ruling(scope=scope))]))
        self.assertFalse(result["passed"], scope)
        self.assertIn("ruling_scope_unbound", codes(result))
        honest = ("generation %s ships with this gap disclosed, "
                  "not done" % GEN)
        result = check(ledger([zero_row(ruling=ruling(scope=honest))]))
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(result["ruled"], ["synthetic_consumed"])

    def test_caller_today_cannot_revive_expired_ruling(self):
        for func in (check_consumption_ledger, verify_consumption_gate):
            params = inspect.signature(func).parameters
            self.assertNotIn("today", params, func.__name__)
            self.assertIn("_today_for_tests", params, func.__name__)
        with tempfile.TemporaryDirectory() as folder:
            expired = zero_row(ruling=ruling(expiry="2026-12-24"))
            for field in ("caller_trace", "artefact",
                          "board_reflection", "mutation_control"):
                del expired[field]
            self.packet.write_packet(folder, rows=[expired])
            with self.assertRaises(TypeError):
                verify_consumption_gate(
                    folder, expected_generation_id=GEN,
                    expected_head=HEAD, expected_producer=PRODUCER,
                    today=date(2026, 12, 23))
            result = verify_consumption_gate(
                folder, expected_generation_id=GEN,
                expected_head=HEAD, expected_producer=PRODUCER,
                _today_for_tests=date(2026, 12, 25))
            self.assertFalse(result["passed"], result)
            self.assertIn("ruling_expired",
                          {f["code"] for f in result["failures"]})

    def write_junk_packet(self, folder):
        files = {
            "board_generation.json": {
                "schema": "board-generation-v1", "generation_id": GEN,
                "pass": "main", "state": "promoted", "head": HEAD},
            "banana.json": {"banana": 1.42},
            "trace.json": {"unrelated": True},
            "replay.json": {"anything": 1},
            "before.json": {"stamp": "one"},
            "after.json": {"stamp": "two"},
            "verdicts.json": {"xg": {"home": "1.42"}},
            "board.json": {"card": {"expected_goals": "1.42"}},
        }
        raw = {}
        for name, doc in files.items():
            raw[name] = (json.dumps(doc, sort_keys=True) + "\n").encode()
            with open(os.path.join(folder, name), "wb") as handle:
                handle.write(raw[name])
        r = row(
            caller_trace={
                "entrypoint": "regenerate_board.py",
                "production_path": ["regenerate_board.py",
                                    "story_selector.py"],
                "evidence_kind": "runtime_trace",
                "evidence_artefact": "trace.json",
                "evidence_sha256": sha(raw["trace.json"])},
            artefact={"path": "banana.json", "field": "banana",
                      "sha256": sha(raw["banana.json"]),
                      "readback_value": 1.42},
            board_reflection={
                "artefact": "banana.json", "field": "banana",
                "sha256": sha(raw["banana.json"]), "value": 1.42},
            mutation_control={
                "kind": "removal", "target": "xg.home",
                "expected_effect": "selection stamp disappears",
                "observed_effect": "selection stamp disappeared",
                "passed": True,
                "replay_artefact": "replay.json",
                "replay_sha256": sha(raw["replay.json"]),
                "before_artefact": "before.json",
                "before_sha256": sha(raw["before.json"]),
                "after_artefact": "after.json",
                "after_sha256": sha(raw["after.json"])})
        book = {"schema": "consumption-ledger-v1",
                "generation_id": GEN, "head": HEAD, "rows": [r]}
        book = stamp_ledger(book, producer=PRODUCER, generated_from=[
            {"path": "verdicts.json", "sha256": sha(raw["verdicts.json"])},
            {"path": "board.json", "sha256": sha(raw["board.json"])}])
        with open(os.path.join(folder, "consumption_ledger.json"),
                  "w", encoding="utf-8") as handle:
            json.dump(book, handle, sort_keys=True)

    def test_junk_packet_refuses_under_expected_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            self.write_junk_packet(folder)
            result = self.gate(
                folder, expected_proof_identity=EXPECTED_IDENTITY)
            self.assertFalse(result["passed"], result)
            self.assertEqual(result["done"], [])
            got = {f["code"] for f in result["failures"]}
            self.assertIn("gate_expected_identity_mismatch", got)
            self.assertIn("gate_mutation_replay_schema_invalid", got)
            self.assertIn("gate_trace_evidence_schema_invalid", got)

    def test_expected_identity_matching_packet_passes(self):
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            result = self.gate(
                folder, expected_proof_identity=EXPECTED_IDENTITY)
            self.assertTrue(result["passed"], result["failures"])
            self.assertEqual(result["done"], ["synthetic_consumed"])

    def test_verified_hashes_reporting_shape_named(self):
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            result = self.gate(folder)
            self.assertTrue(result["passed"], result["failures"])
            note = result["verified_hashes_note"]
            self.assertIn("one entry per path", note)
            self.assertIn("not one entry per claim", note)


if __name__ == "__main__":
    unittest.main()
