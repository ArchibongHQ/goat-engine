"""Lane 2654: S2 non-ASCII index and deep JSON crash shapes.

A field path whose list index is a superscript two must read as
a missing field and refuse by name, never crash. A JSON document
nested 10000 deep in the ledger, the board record, an artefact,
or trace evidence must refuse by name, never crash. Lawful
verdicts stay byte identical.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from consumption_proof import verify_consumption_gate  # noqa: E402
from tests import test_lane275_consumption_gate_repair as lane275  # noqa: E402
from tests.test_lane275_consumption_gate_repair import (  # noqa: E402
    GEN, HEAD, PRODUCER, TODAY, codes)

DEEP = ("[" * 10000 + "]" * 10000).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Lane2654CrashShapeTest(unittest.TestCase):
    def setUp(self):
        self.packet = lane275.Lane275GateBoundaryTest()

    def gate(self, folder):
        return verify_consumption_gate(
            folder, expected_generation_id=GEN, expected_head=HEAD,
            expected_producer=PRODUCER, _today_for_tests=TODAY)

    def rewrite(self, folder, name, raw):
        with open(os.path.join(folder, name), "wb") as handle:
            handle.write(raw)

    def edit_ledger(self, folder, edit):
        path = os.path.join(folder, "consumption_ledger.json")
        with open(path, encoding="utf-8") as handle:
            book = json.load(handle)
        edit(book)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(book, handle, sort_keys=True)

    def test_superscript_index_into_real_list_refuses_by_name(self):
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            raw = json.dumps(
                {"items": ["a", "b", "c"],
                 "xg": {"home": "1.42"}}).encode()
            self.rewrite(folder, "verdicts.json", raw)

            def edit(book):
                book["rows"][0]["artefact"]["field"] = "items.²"
                book["rows"][0]["artefact"]["sha256"] = sha(raw)
                for source in book["producer_stamp"]["generated_from"]:
                    if source["path"] == "verdicts.json":
                        source["sha256"] = sha(raw)
            self.edit_ledger(folder, edit)
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            self.assertIn("gate_readback_mismatch", codes(result))

    def test_deep_ledger_refuses_by_name(self):
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            self.rewrite(folder, "consumption_ledger.json", DEEP)
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            gate_codes = {f["code"] for f in result["failures"]}
            self.assertIn("gate_ledger_unreadable", gate_codes)

    def test_deep_board_record_refuses_by_name(self):
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            self.rewrite(folder, "board_generation.json", DEEP)
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            gate_codes = {f["code"] for f in result["failures"]}
            self.assertIn("expected_generation_mismatch", gate_codes)

    def test_deep_artefact_refuses_by_name(self):
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            self.rewrite(folder, "verdicts.json", DEEP)

            def edit(book):
                book["rows"][0]["artefact"]["sha256"] = sha(DEEP)
                for source in book["producer_stamp"]["generated_from"]:
                    if source["path"] == "verdicts.json":
                        source["sha256"] = sha(DEEP)
            self.edit_ledger(folder, edit)
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            self.assertIn("gate_readback_mismatch", codes(result))

    def test_deep_trace_evidence_refuses_by_name(self):
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            self.rewrite(folder, "runtime_trace.json", DEEP)

            def edit(book):
                trace = book["rows"][0]["caller_trace"]
                trace["evidence_sha256"] = sha(DEEP)
            self.edit_ledger(folder, edit)
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            self.assertEqual(result["done"], [])


if __name__ == "__main__":
    unittest.main()
