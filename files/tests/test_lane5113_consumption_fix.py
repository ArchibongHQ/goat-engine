"""Lane 5113 and 5140: lane 5106 and 5136 blockers, failing first.

A ruled row whose mechanism name carries surrounding whitespace
must still have carried proof verified at the gate. The direct
record API must refuse hostile ledger shapes by name, never crash.
Failure messages must bound and clean echoed values. Gate values
compare by exact type, and a reflection string zero is zero.
A null stamp hash never matches a ledger that cannot be hashed,
and every finite zero spelling refuses as a reflection value.
"""
import copy
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from consumption_proof import stamp_ledger  # noqa: E402
from tests.test_lane275_consumption_gate_repair import (  # noqa: E402
    GEN, HEAD, PRODUCER, TODAY, Lane275GateBoundaryTest, check, codes,
    ledger, row, ruling, sha, zero_row)
from consumption_proof import check_consumption_ledger  # noqa: E402


def restamp(book):
    return stamp_ledger(
        {k: v for k, v in book.items() if k != "producer_stamp"},
        producer=PRODUCER,
        generated_from=book["producer_stamp"]["generated_from"])


class Lane5113FixTest(Lane275GateBoundaryTest):
    def test_ruled_whitespace_name_proof_verified_at_gate(self):
        counts = {"gap": 10, "queried": 10, "answered": 0,
                  "returned": 0, "preserved": 0, "parsed": 0,
                  "accepted": 0, "joined": 0, "consumed": 0,
                  "affected": 0, "missing": 10}
        r = zero_row(
            mechanism_id=" synthetic_consumed ", counts=counts,
            ruling=ruling(expiry="2027-06-30"),
            artefact={"path": "missing.json", "field": "xg.home",
                      "sha256": "a" * 64, "readback_value": "1.42"},
            board_reflection={"artefact": "missing2.json",
                              "field": "card.x",
                              "sha256": "b" * 64, "value": "1.42"})
        for field in ("caller_trace", "mutation_control"):
            del r[field]
        with tempfile.TemporaryDirectory() as folder:
            self.write_packet(folder, rows=[r])
            result = self.gate(folder)
            self.assertFalse(result["passed"], result)
            got = {f["code"] for f in result["failures"]}
            self.assertIn("gate_file_missing", got, result["failures"])

    def test_direct_api_hostile_shapes_refuse_by_name(self):
        book = ledger([row()])
        deep = cur = {}
        for _ in range(3000):
            cur["a"] = {}
            cur = cur["a"]
        for extra in ({1, 2}, b"x", deep):
            hostile = copy.deepcopy(book)
            hostile["extra"] = extra
            result = check_consumption_ledger(
                hostile, expected_generation_id=GEN,
                expected_head=HEAD, _today_for_tests=TODAY)
            self.assertFalse(result["passed"], type(extra))
            self.assertIn("producer_stamp_mismatch",
                          codes(result, ""), type(extra))

    def test_failure_echo_bounded_and_clean(self):
        book = ledger([row(status="x" * 100000)])
        result = check(book)
        self.assertFalse(result["passed"])
        for failure in result["failures"]:
            self.assertLess(len(failure["message"]), 1000, failure)
            self.assertLess(len(failure["mechanism_id"]), 200, failure)
        book = ledger([row(status="bad\nstatus\u202eevil\u200b")])
        result = check(book)
        for failure in result["failures"]:
            self.assertNotIn("\n", failure["message"])
            self.assertNotIn("\u202e", failure["message"])
            self.assertNotIn("\u200b", failure["message"])

    def test_bool_claimed_readback_refused_at_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            def lie(book, raw):
                book["rows"][0]["artefact"]["readback_value"] = True
                return restamp(book)
            self.write_packet(folder, mutate_ledger=lie)
            # Disk value is the string "1.42"; bool never equals it.
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            self.assertIn("gate_readback_mismatch",
                          {f["code"] for f in result["failures"]})

    def test_bool_claimed_vs_int_disk_refused_at_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            self.write_packet(folder)
            verdicts = os.path.join(folder, "verdicts.json")
            with open(verdicts, "wb") as handle:
                handle.write(b'{"xg": {"home": 1}, '
                             b'"census": {"requeries": 2}}\n')
            import json
            with open(os.path.join(folder, "consumption_ledger.json"),
                      encoding="utf-8") as handle:
                book = json.load(handle)
            with open(verdicts, "rb") as handle:
                raw = handle.read()
            book["rows"][0]["artefact"]["sha256"] = sha(raw)
            book["rows"][0]["artefact"]["readback_value"] = True
            book["producer_stamp"]["generated_from"][0]["sha256"] = \
                sha(raw)
            book = restamp(book)
            with open(os.path.join(folder, "consumption_ledger.json"),
                      "w", encoding="utf-8") as handle:
                json.dump(book, handle, sort_keys=True)
            result = self.gate(folder)
            self.assertFalse(result["passed"], result)
            self.assertIn("gate_readback_mismatch",
                          {f["code"] for f in result["failures"]})

    def test_reflection_string_zero_refused(self):
        for value in ("0", " 0 ", "0.00", "-0", "+0e5", "00"):
            r = row(board_reflection={
                "artefact": "board.json", "field": "card.x",
                "sha256": "b" * 64, "value": value})
            result = check(ledger([r]))
            self.assertFalse(result["passed"], value)
            self.assertIn("board_reflection_null", codes(result), value)
        honest = row(board_reflection={
            "artefact": "board.json", "field": "card.x",
            "sha256": "b" * 64, "value": "0.5"})
        self.assertTrue(check(ledger([honest]))["passed"])

    def test_null_stamp_hostile_shapes_refuse_by_name(self):
        book = ledger([row()])
        deep = cur = {}
        for _ in range(3000):
            cur["a"] = {}
            cur = cur["a"]
        circular = {}
        circular["self"] = circular
        for extra in ({1, 2}, b"x", circular, deep):
            hostile = copy.deepcopy(book)
            hostile["extra"] = extra
            hostile["producer_stamp"]["stamp_sha256"] = None
            result = check_consumption_ledger(
                hostile, expected_generation_id=GEN,
                expected_head=HEAD, _today_for_tests=TODAY)
            self.assertFalse(result["passed"], type(extra))
            self.assertIn("producer_stamp_mismatch",
                          codes(result, ""), type(extra))
            self.assertEqual(result["done"], [], type(extra))

    def test_stamp_ledger_refuses_unhashable_ledger(self):
        book = ledger([row()])
        book["extra"] = {1, 2}
        with self.assertRaises(ValueError):
            stamp_ledger(
                {k: v for k, v in book.items()
                 if k != "producer_stamp"},
                producer=PRODUCER,
                generated_from=book["producer_stamp"]
                ["generated_from"])

    def test_reflection_zero_spellings_refused(self):
        for value in (".0", "0.", "-.0", "+.0e3", "０",
                      "０.０", " -0.0e-5 ", "nan", "inf",
                      "-infinity"):
            r = row(board_reflection={
                "artefact": "board.json", "field": "card.x",
                "sha256": "b" * 64, "value": value})
            result = check(ledger([r]))
            self.assertFalse(result["passed"], value)
            self.assertIn("board_reflection_null", codes(result),
                          value)
        for value in ("0.5", ".5", "5.", "０.５"):
            honest = row(board_reflection={
                "artefact": "board.json", "field": "card.x",
                "sha256": "b" * 64, "value": value})
            self.assertTrue(check(ledger([honest]))["passed"],
                            value)


if __name__ == "__main__":
    unittest.main()
