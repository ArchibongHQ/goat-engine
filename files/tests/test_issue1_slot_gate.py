"""Lane 2515 Issue 1 slot gate judge tests."""

import contextlib
import copy
import io
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import issue1_slot_gate as gate


def passing_evidence():
    return {
        "head": gate.EXPECTED_HEAD,
        "base_tree": gate.EXPECTED_BASE_TREE,
        "codes": 0,
        "gates": {
            "scanner": {"status": "pass", "dirty": False,
                        "active_findings": {"critical": 0, "high": 0, "medium": 0, "low": 0}},
            "manifest": {"status": "pass", "union": 393,
                         "added": ["oracle_native_slips.py"], "removed": []},
            "health": {"status": "pass", "bound_in_advance": True, "drift": 0},
            "targeted": {"status": "pass", "load1_before": 3.5, "tests": 104, "failures": 0},
            "exact_suite": {"status": "pass", "workers": 2, "isolated_checkout": True,
                            "sole_heavy": True, "tests": 9567, "failures": 0, "errors": 0},
            "merge": {"status": "pass"},
            "push": {"status": "pass"},
            "origin_readback": {"status": "pass", "readback_head": gate.EXPECTED_HEAD},
            "live_sync": {"status": "pass", "drift": 0},
            "held_reflection": {"status": "pass", "codes": 0, "three_odds": "filled",
                                "enhanced": "different", "free_trial_reveals": 1},
        },
    }


class JudgeTests(unittest.TestCase):
    def test_full_passing_evidence_goes(self):
        verdict, lines = gate.judge(passing_evidence())
        self.assertEqual(verdict, "GO")
        self.assertEqual(lines[0], "PASS exact_head")
        self.assertIn("PASS held_reflection", lines)

    def test_first_red_gate_stops_and_later_gates_unjudged(self):
        evidence = passing_evidence()
        evidence["gates"]["manifest"]["added"] = ["oracle_native_slips.py", "extra.py"]
        verdict, lines = gate.judge(evidence)
        self.assertEqual(verdict, "STOP")
        self.assertTrue(lines[-1].startswith("STOP manifest"))
        self.assertNotIn("PASS health", lines)

    def test_wrong_head_stops_first(self):
        evidence = passing_evidence()
        evidence["head"] = "0" * 40
        verdict, lines = gate.judge(evidence)
        self.assertEqual(verdict, "STOP")
        self.assertTrue(lines[-1].startswith("STOP exact_head"))

    def test_scanner_active_finding_stops(self):
        evidence = passing_evidence()
        evidence["gates"]["scanner"]["active_findings"]["high"] = 1
        verdict, lines = gate.judge(evidence)
        self.assertEqual(verdict, "STOP")
        self.assertTrue(lines[-1].startswith("STOP scanner"))

    def test_targeted_at_ceiling_stops(self):
        evidence = passing_evidence()
        evidence["gates"]["targeted"]["load1_before"] = 8
        verdict, lines = gate.judge(evidence)
        self.assertEqual(verdict, "STOP")
        self.assertTrue(lines[-1].startswith("STOP targeted"))

    def test_boolean_load_is_not_a_number(self):
        evidence = passing_evidence()
        evidence["gates"]["targeted"]["load1_before"] = True
        verdict, _ = gate.judge(evidence)
        self.assertEqual(verdict, "STOP")

    def test_nonzero_codes_stop(self):
        evidence = passing_evidence()
        evidence["codes"] = 1
        verdict, lines = gate.judge(evidence)
        self.assertEqual(verdict, "STOP")
        self.assertTrue(lines[-1].startswith("STOP codes"))

    def test_missing_gate_stops_by_name(self):
        evidence = passing_evidence()
        del evidence["gates"]["health"]
        verdict, lines = gate.judge(evidence)
        self.assertEqual(verdict, "STOP")
        self.assertTrue(lines[-1].startswith("STOP health"))

    def test_unknown_key_and_gate_refuse(self):
        evidence = passing_evidence()
        evidence["surprise"] = 1
        self.assertEqual(gate.judge(evidence)[0], "STOP")
        evidence = passing_evidence()
        evidence["gates"]["surprise"] = {"status": "pass"}
        self.assertEqual(gate.judge(evidence)[0], "STOP")

    def test_suite_shape_refuses(self):
        for field, value in (("workers", 4), ("isolated_checkout", False),
                             ("sole_heavy", False), ("tests", 100)):
            evidence = passing_evidence()
            evidence["gates"]["exact_suite"][field] = value
            verdict, lines = gate.judge(evidence)
            self.assertEqual(verdict, "STOP", field)
            self.assertTrue(lines[-1].startswith("STOP exact_suite"), field)

    def test_held_states_refuse(self):
        evidence = passing_evidence()
        evidence["gates"]["held_reflection"]["free_trial_reveals"] = 2
        verdict, lines = gate.judge(evidence)
        self.assertEqual(verdict, "STOP")
        self.assertTrue(lines[-1].startswith("STOP held_reflection"))

    def test_duplicate_json_key_refuses(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "evidence.json"
            path.write_text('{"codes": 0, "codes": 0}', encoding="utf-8")
            with self.assertRaises(ValueError):
                gate.load_evidence(path)

    def test_nonfinite_numbers_refuse(self):
        cases = [
            ("targeted", "load1_before", math.nan),
            ("targeted", "load1_before", math.inf),
            ("targeted", "load1_before", -math.inf),
            ("targeted", "load1_before", -1.0),
            ("targeted", "tests", math.nan),
            ("exact_suite", "tests", math.nan),
            ("exact_suite", "tests", math.inf),
        ]
        for gate_name, field, value in cases:
            evidence = passing_evidence()
            evidence["gates"][gate_name][field] = value
            verdict, lines = gate.judge(evidence)
            self.assertEqual(verdict, "STOP", (gate_name, field, value))
            self.assertTrue(lines[-1].startswith("STOP " + gate_name), (gate_name, field))

    def test_nonfinite_json_spellings_refuse_at_load(self):
        for spelling in ("NaN", "Infinity", "-Infinity"):
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "evidence.json"
                path.write_text('{"codes": ' + spelling + "}", encoding="utf-8")
                with self.assertRaises(ValueError, msg=spelling):
                    gate.load_evidence(path)

    def test_counts_must_be_whole_numbers(self):
        cases = [
            ("targeted", "tests", 104.0),
            ("targeted", "tests", 104.5),
            ("exact_suite", "tests", 9567.0),
            ("exact_suite", "workers", 2.0),
            ("manifest", "union", 393.0),
        ]
        for gate_name, field, value in cases:
            evidence = passing_evidence()
            evidence["gates"][gate_name][field] = value
            verdict, lines = gate.judge(evidence)
            self.assertEqual(verdict, "STOP", (gate_name, field, value))
            self.assertTrue(lines[-1].startswith("STOP " + gate_name), (gate_name, field))

    def test_scanner_severities_must_be_exact(self):
        for active in ({"invented": 0},
                       {"critical": 0, "high": 0, "medium": 0},
                       {"critical": 0, "high": 0, "medium": 0, "low": 0, "extra": 0},
                       {"critical": 0.0, "high": 0, "medium": 0, "low": 0}):
            evidence = passing_evidence()
            evidence["gates"]["scanner"]["active_findings"] = active
            verdict, lines = gate.judge(evidence)
            self.assertEqual(verdict, "STOP", active)
            self.assertTrue(lines[-1].startswith("STOP scanner"), active)

    def test_extra_gate_keys_refuse(self):
        for gate_name in passing_evidence()["gates"]:
            evidence = passing_evidence()
            evidence["gates"][gate_name]["surprise"] = 1
            verdict, lines = gate.judge(evidence)
            self.assertEqual(verdict, "STOP", gate_name)
            self.assertTrue(lines[-1].startswith("STOP " + gate_name), gate_name)

    def test_oversize_evidence_refuses(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "evidence.json"
            path.write_bytes(b" " * (gate.MAX_EVIDENCE_BYTES + 1))
            with self.assertRaises(ValueError):
                gate.load_evidence(path)

    def test_deep_nesting_refuses_stop_exit_two(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "evidence.json"
            path.write_text("[" * 20000 + "]" * 20000, encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = gate.main(["issue1_slot_gate.py", str(path)])
            self.assertEqual(code, 2)
            self.assertEqual(out.getvalue().count("\n"), 1)
            self.assertTrue(out.getvalue().startswith("STOP evidence:"))

    def test_newline_keys_cannot_forge_a_line(self):
        forged = "x\nGO forged"
        for mutate in (
            lambda e: e.update({forged: 1}),
            lambda e: e["gates"].update({forged: {"status": "pass"}}),
            lambda e: e["gates"]["merge"].update({forged: 1}),
        ):
            evidence = passing_evidence()
            mutate(evidence)
            verdict, lines = gate.judge(evidence)
            self.assertEqual(verdict, "STOP")
            for line in lines:
                self.assertNotIn("\n", line)
                self.assertNotIn("\r", line)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "evidence.json"
            path.write_text('{"x\\nGO forged": 1, "x\\nGO forged": 2}',
                            encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = gate.main(["issue1_slot_gate.py", str(path)])
            self.assertEqual(code, 2)
            self.assertEqual(out.getvalue().count("\n"), 1)
            self.assertTrue(out.getvalue().startswith("STOP evidence:"))

    def test_cli_go_and_stop_exit_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "evidence.json"
            path.write_text(json.dumps(passing_evidence()), encoding="utf-8")
            self.assertEqual(gate.main(["issue1_slot_gate.py", str(path)]), 0)
            broken = copy.deepcopy(passing_evidence())
            broken["gates"]["push"]["status"] = "fail"
            path.write_text(json.dumps(broken), encoding="utf-8")
            self.assertEqual(gate.main(["issue1_slot_gate.py", str(path)]), 2)


if __name__ == "__main__":
    unittest.main()
