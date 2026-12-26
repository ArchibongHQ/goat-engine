"""Lane 2612: S2 malformed record crash family, failing first.

A ledger row whose counts, caller_trace, artefact,
board_reflection, or mutation_control is a plain string must
refuse by name, never crash. A plain string producer_stamp must
refuse by name at the gate boundary. A field path carrying a
5000 digit list index must read as a missing field, never crash.
Lawful verdicts stay byte identical.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from consumption_proof import verify_consumption_gate  # noqa: E402
from tests import test_lane275_consumption_gate_repair as lane275  # noqa: E402
from tests.test_lane275_consumption_gate_repair import (  # noqa: E402
    GEN, HEAD, PRODUCER, TODAY, check, codes, ledger, row)


class Lane2612MalformedRecordTest(unittest.TestCase):
    def test_string_counts_refuse_by_name(self):
        result = check(ledger([row(counts="junk")]))
        self.assertFalse(result["passed"])
        self.assertIn("count_missing", codes(result))

    def test_string_caller_trace_refuses_by_name(self):
        result = check(ledger([row(caller_trace="junk")]))
        self.assertFalse(result["passed"])
        self.assertIn("caller_trace_missing", codes(result))

    def test_string_artefact_refuses_by_name(self):
        result = check(ledger([row(artefact="junk")]))
        self.assertFalse(result["passed"])
        self.assertIn("artefact_field_missing", codes(result))

    def test_string_board_reflection_refuses_by_name(self):
        result = check(ledger([row(board_reflection="junk")]))
        self.assertFalse(result["passed"])
        self.assertIn("board_reflection_missing", codes(result))

    def test_string_mutation_control_refuses_by_name(self):
        result = check(ledger([row(mutation_control="junk")]))
        self.assertFalse(result["passed"])
        self.assertIn("mutation_control_missing", codes(result))

    def test_list_counts_refuse_by_name(self):
        result = check(ledger([row(counts=["junk"])]))
        self.assertFalse(result["passed"])
        self.assertIn("count_missing", codes(result))


class Lane2612MalformedGateTest(unittest.TestCase):
    def setUp(self):
        self.packet = lane275.Lane275GateBoundaryTest()

    def gate(self, folder):
        return verify_consumption_gate(
            folder, expected_generation_id=GEN, expected_head=HEAD,
            expected_producer=PRODUCER, _today_for_tests=TODAY)

    def test_string_producer_stamp_refuses_by_name_at_gate(self):
        def mutate(book, raw):
            book["producer_stamp"] = "junk"
            return book
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder, mutate_ledger=mutate)
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            gate_codes = {f["code"] for f in result["failures"]}
            self.assertIn("producer_stamp_missing", gate_codes)
            self.assertIn("producer_identity_mismatch", gate_codes)

    def test_huge_digit_index_field_refuses_by_name_at_gate(self):
        def mutate(book, raw):
            book["rows"][0]["artefact"]["field"] = \
                "items." + "9" * 5000
            return book
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder, mutate_ledger=mutate)
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            self.assertIn("gate_readback_mismatch",
                          codes(result))

    def test_string_row_fields_refuse_by_name_at_gate(self):
        def mutate(book, raw):
            book["rows"][0]["artefact"] = "junk"
            book["rows"][0]["board_reflection"] = "junk"
            book["rows"][0]["caller_trace"] = "junk"
            book["rows"][0]["mutation_control"] = "junk"
            book["rows"][0]["counts"] = "junk"
            return book
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder, mutate_ledger=mutate)
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            self.assertEqual(result["done"], [])


if __name__ == "__main__":
    unittest.main()
