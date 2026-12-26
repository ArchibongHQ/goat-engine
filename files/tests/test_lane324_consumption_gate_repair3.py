"""Lane 324: lane 316 re-review probes, failing first.

A ruling scope that voids itself must never excuse zero consumed,
and the honest not done disclosure counts only as a trailing
clause. A partial identity pin must refuse by name instead of
reading pinned. A ruling on an undated generation identifier
refuses, because its date floor cannot be checked. The command
line can carry the identity pin mapping, and a pass without one
is never booking permission. The test clock seam stays private,
with the wiring grep named in the module contract.
"""
import contextlib
import inspect
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import consumption_proof  # noqa: E402
from consumption_proof import (  # noqa: E402
    check_consumption_ledger, main, stamp_ledger,
    verify_consumption_gate)
from tests.test_lane275_consumption_gate_repair import (  # noqa: E402
    GEN, HEAD, PRODUCER, TODAY, check, codes, ledger, ruling,
    zero_row)

FULL_IDENTITY = {
    "synthetic_consumed": {
        "artefact_path": "verdicts.json",
        "artefact_field": "xg.home",
        "reflection_artefact": "board.json",
        "reflection_field": "card.expected_goals",
    },
}


class Lane324RepairTest(unittest.TestCase):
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

    def test_scope_voiding_shapes_refuse(self):
        scopes = [
            "this ruling does not done cover generation %s board "
            "gap ships disclosed" % GEN,
            "this ruling does never done cover generation %s board "
            "gap ships disclosed" % GEN,
            "generation %s board gap ships disclosed, this ruling "
            "is void and inapplicable" % GEN,
            "this ruling fails to cover generation %s board gap "
            "ships disclosed" % GEN,
            "generation %s board gap ships disclosed, exempt and "
            "outside this ruling entirely" % GEN,
            "generation %s board gap not done ships disclosed" % GEN,
            "this ruling does not cover generation %s board gap "
            "ships disclosed, not done" % GEN,
            "generation %s board gap ships disclosed, this ruling "
            "refuses to apply" % GEN,
        ]
        for scope in scopes:
            with self.subTest(scope=scope):
                result = check(ledger([zero_row(
                    ruling=ruling(scope=scope))]))
                self.assertFalse(result["passed"], scope)
                self.assertIn("ruling_scope_unbound", codes(result))
                self.assertEqual(result["ruled"], [])

    def test_scope_trailing_not_done_disclosure_passes(self):
        scopes = [
            "generation %s ships with this gap disclosed, "
            "not done" % GEN,
            "generation %s ships with this gap disclosed; "
            "never counted as done" % GEN,
            "generation %s ships with this gap disclosed. "
            "Not done." % GEN,
            "generation %s ships with this gap disclosed and "
            "not done" % GEN,
            "generation %s ships with this gap disclosed" % GEN,
        ]
        for scope in scopes:
            with self.subTest(scope=scope):
                result = check(ledger([zero_row(
                    ruling=ruling(scope=scope))]))
                self.assertTrue(result["passed"],
                                (scope, result["failures"]))
                self.assertEqual(result["ruled"],
                                 ["synthetic_consumed"])

    def test_partial_identity_pin_refuses_by_name(self):
        entries = [
            {},
            {"artefact_path": "verdicts.json"},
            {"artefact_path": "verdicts.json",
             "artefact_field": "xg.home",
             "reflection_artefact": "board.json",
             "reflection_field": "  "},
            {"artefact_path": "verdicts.json",
             "artefact_field": "xg.home",
             "reflection_artefact": "board.json",
             "reflection_field": 42},
        ]
        for entry in entries:
            with self.subTest(entry=entry):
                with tempfile.TemporaryDirectory() as folder:
                    self.packet.write_packet(folder)
                    result = self.gate(
                        folder,
                        expected_proof_identity={
                            "synthetic_consumed": entry})
                    self.assertFalse(result["passed"], result)
                    self.assertEqual(result["done"], [])
                    invalid = [f for f in result["failures"]
                               if f["code"] ==
                               "gate_expected_identity_invalid"]
                    self.assertTrue(invalid, result["failures"])
                    missing = {"artefact_path", "artefact_field",
                               "reflection_artefact",
                               "reflection_field"} - {
                        key for key, value in entry.items()
                        if isinstance(value, str) and value.strip()}
                    for name in missing:
                        self.assertIn(name, invalid[0]["message"])

    def test_full_identity_pin_still_passes(self):
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            result = self.gate(
                folder, expected_proof_identity=FULL_IDENTITY)
            self.assertTrue(result["passed"], result["failures"])
            self.assertEqual(result["done"], ["synthetic_consumed"])

    def test_ruling_on_undated_generation_refuses(self):
        undated = "main-134957-470e9ec4"
        for ruling_date in ("2020-01-01", "2026-12-25"):
            with self.subTest(ruling_date=ruling_date):
                r = zero_row(
                    generation_id=undated,
                    ruling=ruling(
                        date=ruling_date, expiry="2026-12-26",
                        scope="generation %s ships with this gap "
                              "disclosed" % undated))
                book = {"schema": "consumption-ledger-v1",
                        "generation_id": undated, "head": HEAD,
                        "rows": [r]}
                book = stamp_ledger(
                    book, producer=PRODUCER,
                    generated_from=[
                        {"path": "verdicts.json",
                         "sha256": "a" * 64},
                        {"path": "board.json",
                         "sha256": "b" * 64}])
                result = check_consumption_ledger(
                    book, expected_generation_id=undated,
                    expected_head=HEAD, _today_for_tests=TODAY)
                self.assertFalse(result["passed"], result)
                self.assertIn("ruling_generation_undated",
                              codes(result))
                self.assertEqual(result["ruled"], [])

    def test_cli_identity_pin_mapping_and_booking_wording(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(
                main(["consumption_proof.py", "ledger.json"]), 2)
        self.assertIn("never booking permission", out.getvalue())
        with tempfile.TemporaryDirectory() as folder:
            self.packet.write_packet(folder)
            identity_path = os.path.join(folder, "identity.json")
            with open(identity_path, "w", encoding="utf-8") as handle:
                json.dump({"synthetic_consumed":
                           {"artefact_path": "verdicts.json"}},
                          handle)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["consumption_proof.py", folder, GEN,
                             HEAD, PRODUCER, identity_path])
            self.assertEqual(code, 1, out.getvalue())
            self.assertIn("artefact_field", out.getvalue())
            with open(identity_path, "w", encoding="utf-8") as handle:
                json.dump(FULL_IDENTITY, handle)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["consumption_proof.py", folder, GEN,
                             HEAD, PRODUCER, identity_path])
            self.assertEqual(code, 0, out.getvalue())
            self.assertIn("Consumption gate passed", out.getvalue())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["consumption_proof.py", folder, GEN,
                             HEAD, PRODUCER])
            self.assertEqual(code, 0, out.getvalue())
            self.assertIn("never booking permission", out.getvalue())
            with open(identity_path, "w", encoding="utf-8") as handle:
                handle.write("not json")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["consumption_proof.py", folder, GEN,
                             HEAD, PRODUCER, identity_path])
            self.assertEqual(code, 2, out.getvalue())
            self.assertIn("identity", out.getvalue().lower())

    def test_test_clock_seam_private_and_wiring_grep_named(self):
        for func in (check_consumption_ledger,
                     verify_consumption_gate):
            params = inspect.signature(func).parameters
            self.assertNotIn("today", params, func.__name__)
            self.assertIn("_today_for_tests", params, func.__name__)
        contract = consumption_proof.__doc__
        self.assertIn("grep", contract)
        self.assertIn("_today_for_tests", contract)
        self.assertIn("outside tests", contract)


if __name__ == "__main__":
    unittest.main()
