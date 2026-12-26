"""Lane 351: lane 343 re-review3 probes, failing first.

A null identity entry pins nothing and must refuse
gate_expected_identity_invalid naming all four fields, through
the API and the command line. Every entry in the identity
mapping is validated, so a junk entry for a mechanism outside
the ledger refuses instead of riding beside a full pin. The
trailing not done disclosure separator set is named exactly:
comma, semicolon, colon, full stop plus space, the word and,
and opening parenthesis. Dash-separated, hyphenated not-done,
counted as not done and is not done shapes refuse fail-closed
and are rewordable with a comma.
"""
import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import consumption_proof  # noqa: E402
from consumption_proof import main, verify_consumption_gate  # noqa: E402
from tests.test_lane275_consumption_gate_repair import (  # noqa: E402
    GEN, HEAD, PRODUCER, TODAY, check, codes, ledger, ruling,
    zero_row)
from tests.test_lane324_consumption_gate_repair3 import (  # noqa: E402
    FULL_IDENTITY)

FOUR = ("artefact_path", "artefact_field", "reflection_artefact",
        "reflection_field")


class Lane351RepairTest(unittest.TestCase):
    def setUp(self):
        from tests.test_lane275_consumption_gate_repair import (
            Lane275GateBoundaryTest)
        self.packet = Lane275GateBoundaryTest()

    def gate(self, folder, **kw):
        kw.setdefault("_today_for_tests", TODAY)
        return verify_consumption_gate(
            folder, expected_generation_id=GEN, expected_head=HEAD,
            expected_producer=PRODUCER, **kw)

    def invalid(self, result):
        return [f for f in result["failures"]
                if f["code"] == "gate_expected_identity_invalid"]

    def test_null_identity_entry_refuses_api(self):
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            result = self.gate(
                folder,
                expected_proof_identity={"synthetic_consumed": None})
            self.assertFalse(result["passed"], result)
            self.assertEqual(result["done"], [])
            invalid = self.invalid(result)
            self.assertTrue(invalid, result["failures"])
            for name in FOUR:
                self.assertIn(name, invalid[0]["message"])

    def test_null_identity_entry_refuses_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            identity_path = os.path.join(folder, "identity.json")
            with open(identity_path, "w", encoding="utf-8") as handle:
                json.dump({"synthetic_consumed": None}, handle)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["consumption_proof.py", folder, GEN,
                             HEAD, PRODUCER, identity_path])
            self.assertEqual(code, 1, out.getvalue())
            self.assertIn("gate failed", out.getvalue())
            for name in FOUR:
                self.assertIn(name, out.getvalue())

    def test_extra_entry_validated_junk_refuses(self):
        junk = [None, {}, "junk", [],
                {"artefact_path": "verdicts.json"},
                dict(FULL_IDENTITY["synthetic_consumed"],
                     reflection_field=42)]
        for entry in junk:
            with self.subTest(entry=entry):
                identity = copy.deepcopy(FULL_IDENTITY)
                identity["other_mechanism"] = entry
                with tempfile.TemporaryDirectory() as folder:
                    self.packet.write_packet(folder)
                    result = self.gate(
                        folder, expected_proof_identity=identity)
                    self.assertFalse(result["passed"], result)
                    self.assertEqual(result["done"], [])
                    invalid = self.invalid(result)
                    self.assertTrue(invalid, result["failures"])
                    self.assertTrue(
                        any("other_mechanism" in f["message"]
                            for f in invalid), invalid)

    def test_extra_full_entry_still_passes(self):
        identity = copy.deepcopy(FULL_IDENTITY)
        identity["other_mechanism"] = dict(
            FULL_IDENTITY["synthetic_consumed"])
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            result = self.gate(
                folder, expected_proof_identity=identity)
            self.assertTrue(result["passed"], result["failures"])
            self.assertEqual(result["done"], ["synthetic_consumed"])

    def test_unknown_field_in_entry_refuses(self):
        identity = copy.deepcopy(FULL_IDENTITY)
        identity["synthetic_consumed"]["note"] = "extra"
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            result = self.gate(
                folder, expected_proof_identity=identity)
            self.assertFalse(result["passed"], result)
            invalid = self.invalid(result)
            self.assertTrue(invalid, result["failures"])
            self.assertIn("note", invalid[0]["message"])

    def test_disclosure_separator_set_named_and_bounded(self):
        contract = consumption_proof.__doc__
        for word in ("comma", "semicolon", "colon", "full stop",
                     "opening parenthesis"):
            self.assertIn(word, contract)
        refused = [
            "generation %s ships with this gap disclosed - "
            "not done" % GEN,
            "generation %s ships with this gap disclosed, "
            "not-done" % GEN,
            "generation %s ships with this gap disclosed, "
            "counted as not done" % GEN,
            "generation %s ships with this gap disclosed, "
            "is not done" % GEN,
        ]
        for scope in refused:
            with self.subTest(scope=scope):
                result = check(ledger([zero_row(
                    ruling=ruling(scope=scope))]))
                self.assertFalse(result["passed"], scope)
                self.assertIn("ruling_scope_unbound", codes(result))
        accepted = [
            "generation %s ships with this gap disclosed: "
            "not done" % GEN,
            "generation %s ships with this gap disclosed "
            "(not done)" % GEN,
        ]
        for scope in accepted:
            with self.subTest(scope=scope):
                result = check(ledger([zero_row(
                    ruling=ruling(scope=scope))]))
                self.assertTrue(result["passed"],
                                (scope, result["failures"]))


if __name__ == "__main__":
    unittest.main()
