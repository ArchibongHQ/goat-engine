import copy
import io
import json
import os
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from unittest import mock
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board_acceptance_gate as gate
import book_main_slips
import build_report
import delivery_receipts as receipts
import run_checklist
import suite_gate
import worker_sequencer as servy
from test_board_acceptance_gate_20261224 import good_board


def write_json(path, doc):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def _write_hard_gate_ready(folder):
    """Ready hard AI Mode enrichment gate record for fixtures.

    Test-change-reason lane 6009: board entry refuses without
    enrichment for all acquired fixtures, so this fixture
    carries a named zero-fixture empty-pack provenance
    census and matching owner job identity to reach the
    generation conflict path it proves.
    """
    provenance = {
        "basis": "empty_pack_provenance_zero_acquired_fixtures",
        "proven_empty": True, "board_date": "2026-12-01",
        "generation_id": "gen1", "fixture_count": 0,
        "total_queries": 0, "task_count": 0}
    census = {"board_date": "2026-12-01", "generation_id": "gen1",
              "queried": 0, "answered": 0, "accepted": 0,
              "joined": 0, "consumed": 0, "rejected": 0,
              "pending": 0, "unavailable": 0, "expired": 0,
              "stop_reason": None, "structured_present": [],
              "acquired_fixture_count": 0,
              "acquired_fixture_coverage": dict(provenance),
              "empty_pack_provenance": dict(provenance)}
    for name, payload in (
            ("aimode_enrichment_census.json", census),
            ("aimode_owner_job.json",
             {"board_date": "2026-12-01",
              "generation_id": "gen1", "tasks": []}),
            ("aimode_owner_answers.json", {})):
        with open(os.path.join(folder, name), "w") as handle:
            json.dump(payload, handle)
class ServyNestedTests(unittest.TestCase):
    def run_gate(self, folder, doc, name="qc.json"):
        qc = os.path.join(folder, name)
        write_json(qc, doc)
        state = os.path.join(folder, "state-" + name.replace(".", "-"))
        code, record = servy.gate_before_booking(
            state, "2026-12-24", qc)
        return code, record, state, qc

    def assert_withheld(self, doc, name="qc.json"):
        with tempfile.TemporaryDirectory() as folder:
            code, record, state, _qc = self.run_gate(folder, doc, name)
            self.assertEqual(code, servy.EXIT_WITHHELD, record)
            self.assertFalse(os.path.exists(
                os.path.join(state, "gate-receipt.json")), record)
            with open(os.path.join(state, "heartbeat.json"),
                      encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["verdict"], "withheld")
            return record

    def assert_passes(self, doc, name="qc.json"):
        with tempfile.TemporaryDirectory() as folder:
            code, record, state, _qc = self.run_gate(folder, doc, name)
            self.assertEqual(code, 0, record)
            self.assertTrue(os.path.exists(
                os.path.join(state, "gate-receipt.json")), record)
            code, required = servy.require_gate_receipt(
                state, "2026-12-24")
            self.assertEqual(code, 0, required)

    def test_planted_release_pass_beside_nested_failure_withholds(self):
        shapes = (
            {"passed": True, "withheld": False,
             "checks": {"cutoff": {"passed": False,
                                   "failures": ["inside buffer"]},
                        "content": {"passed": True, "failures": []}},
             "release_gates": {"cutoff": True, "content": True}},
            {"passed": True, "withheld": False,
             "checks": {"cutoff": {"passed": True, "failures": []}},
             "release_gates": {"cutoff": False}},
            {"passed": True, "withheld": False,
             "checks": {"cutoff": {"passed": True,
                                   "failures": ["hidden failure"]}}},
            {"passed": True, "withheld": False,
             "diagnostics": {"validator_exit": 2}},
            {"passed": True, "withheld": False, "ok": False},
            {"passed": True, "withheld": False,
             "errors": ["planted error"]},
        )
        for index, shape in enumerate(shapes):
            with self.subTest(index=index):
                self.assert_withheld(shape, "release-%d.json" % index)

    def test_planted_checklist_pass_beside_nested_failure_withholds(self):
        base = {
            "validator_exit": 0, "verifier_exit": 0,
            "verifier_result": "PASS_LABELLED",
            "final_gate": {"final": True, "blocked": False,
                           "nonblocking_fails": [],
                           "ship_with_fail_reason": None,
                           "shipped_with_fail_disclosure": False},
            "summary": {"PASS": 1, "FAIL": 0, "WARN": 0,
                        "N/A": 0, "PENDING": 0},
            "items": [{"id": "book-verify", "blocking": True,
                       "status": "PASS", "evidence": "ok"}],
        }
        shapes = []
        shape = copy.deepcopy(base)
        shape["passed"] = True
        shape["items"][0]["status"] = "FAIL"
        shape["summary"] = {"PASS": 0, "FAIL": 1, "WARN": 0,
                            "N/A": 0, "PENDING": 0}
        shapes.append(shape)
        shape = copy.deepcopy(base)
        shape["validator_exit"] = 2
        shapes.append(shape)
        shape = copy.deepcopy(base)
        shape["verifier_result"] = "WITHHELD"
        shapes.append(shape)
        shape = copy.deepcopy(base)
        shape["items"].append(
            {"id": "acq-proof", "blocking": False,
             "status": "FAIL", "evidence": "missing"})
        shape["summary"]["FAIL"] = 1
        shapes.append(shape)
        shape = copy.deepcopy(base)
        shape["items"].append(
            {"id": "funnel-empty", "blocking": False,
             "status": "FAIL", "evidence": "defect empty"})
        shape["summary"]["FAIL"] = 1
        shape["final_gate"]["nonblocking_fails"] = ["funnel-empty"]
        shape["final_gate"]["ship_with_fail_reason"] = "named reason"
        shapes.append(shape)
        shape = copy.deepcopy(base)
        shape["summary"]["FAIL"] = 1
        shapes.append(shape)
        for index, shape in enumerate(shapes):
            with self.subTest(index=index):
                self.assert_withheld(shape, "checklist-%d.json" % index)

    def test_planted_suite_pass_beside_nested_failure_withholds(self):
        base = {"status": "PASS", "exit_code": 0,
                "result_line": "OK (skipped=33)",
                "repo_head": "a" * 40,
                "manifest_digest": "b" * 64,
                "suite_log_sha256": "c" * 64,
                "log": "final_suite.log"}
        shapes = []
        for key, value in (
                ("result_line", "FAILED (failures=1)"),
                ("dirty", True),
                ("repo_head", "abc123"),
                ("manifest_digest", "short"),
                ("success", False),
                ("error", "suite crashed")):
            shape = dict(base)
            shape[key] = value
            shapes.append(shape)
        for index, shape in enumerate(shapes):
            with self.subTest(index=index):
                self.assert_withheld(shape, "suite-%d.json" % index)

    def test_legitimate_nested_shapes_still_receive_receipt(self):
        self.assert_passes({
            "passed": True, "withheld": False,
            "checks": {"cutoff": {"passed": True, "failures": []},
                       "content": {"passed": True, "failures": []}},
            "release_gates": {"cutoff": True, "content": True},
            "diagnostics": {
                "quarantined": [{"event_id": "e1"}],
                "exclusions": [],
                "funnel_census": {
                    "passed": True, "alarms": [],
                    "warnings": ["macro floor breach opens a fix item"]},
                "aimode_consumption_census": {
                    "passed": True, "alarms": [], "warnings": []}},
        }, "release-good.json")
        self.assert_passes({
            "validator_exit": 0, "verifier_exit": 0,
            "verifier_result": "PASS_LABELLED",
            "final_gate": {
                "final": True, "blocked": False,
                "nonblocking_fails": ["acq-fd-proof"],
                "ship_with_fail_reason": "source unavailable",
                "shipped_with_fail_disclosure": True},
            "summary": {"PASS": 20, "FAIL": 1, "WARN": 11,
                        "N/A": 3, "PENDING": 1},
            "items": (
                [{"id": "pass-%d" % index, "blocking": True,
                  "status": "PASS", "evidence": "ok"}
                 for index in range(20)]
                + [{"id": "acq-fd-proof", "blocking": False,
                    "status": "FAIL", "evidence": "unavailable"}]
                + [{"id": "warn-%d" % index, "blocking": False,
                    "status": "WARN", "evidence": "named"}
                   for index in range(11)]
                + [{"id": "na-%d" % index, "blocking": False,
                    "status": "N/A", "evidence": "not applicable"}
                   for index in range(3)]
                + [{"id": "rep-deliver", "blocking": True,
                    "status": "PENDING", "evidence": "not sent yet"}]),
        }, "checklist-good.json")
        self.assert_passes({
            "status": "PASS", "exit_code": 0,
            "result_line": "OK (skipped=33)",
            "repo_head": "a" * 40,
            "manifest_digest": "b" * 64,
            "suite_log_sha256": "c" * 64,
            "log": "final_suite.log",
        }, "suite-good.json")

    def test_refresh_nested_failure_removes_older_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            state = os.path.join(folder, "state")
            qc = os.path.join(folder, "release_gate.json")
            write_json(qc, {"passed": True, "withheld": False,
                            "checks": {"cutoff": {
                                "passed": True, "failures": []}}})
            code, record = servy.gate_before_booking(
                state, "2026-12-24", qc)
            self.assertEqual(code, 0, record)
            write_json(qc, {"passed": True, "withheld": False,
                            "checks": {"cutoff": {
                                "passed": False,
                                "failures": ["inside buffer"]}}})
            code, record = servy.refresh_gate_and_heartbeat(
                state, "2026-12-24", qc, verdict="delivered",
                stage="delivery", ledger_receipt_hash="same",
                board_hash="same")
            self.assertEqual(code, servy.EXIT_WITHHELD, record)
            self.assertFalse(os.path.exists(
                os.path.join(state, "gate-receipt.json")))
            with open(os.path.join(state, "heartbeat.json"),
                      encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["verdict"], "withheld")


class GenerationIdentityTests(unittest.TestCase):
    def test_24dec_absence_is_not_proven_and_replay_is_read_only(self):
        board = good_board()
        result = gate.assess_final_board(**copy.deepcopy(board))
        self.assertFalse(result["metrics"]["generation_identity_proven"])
        self.assertTrue(any(
            "generation identity is absent" in warning
            for warning in result["warnings"]), result)
        run_dir = os.path.expanduser(
            "~/workspace/daily-runs/2026-12-24")
        if not os.path.isdir(run_dir):
            self.skipTest("24 December run folder is not present")
        names = ("verdicts.json", "arbiter_record.json", "slips.json",
                 "booking_2026-12-24.json", "codes.json",
                 "checklist.json", "release_gate.json",
                 "suite_result.json", "enrichment_summary.json",
                 "delivery_receipts_correction2.json")
        for name in names:
            path = os.path.join(run_dir, name)
            if not os.path.exists(path):
                continue
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
            for key in ("generation_id", "board_generation_id",
                        "artefact_generation_id",
                        "artifact_generation_id"):
                self.assertNotIn(key, doc, name)
        report_path = os.path.join(run_dir, "report.html")
        if os.path.exists(report_path):
            with open(report_path, encoding="utf-8",
                      errors="replace") as fh:
                self.assertNotIn("board-generation-id", fh.read())

    def test_helper_lifecycle_rotation_early_split_and_conflict(self):
        import board_generation as generation
        with tempfile.TemporaryDirectory() as folder:
            first = generation.begin_generation(
                folder, run_date="2026-12-25", reason="enrichment")
            adopted = generation.begin_generation(
                folder, run_date="2026-12-25", reason="merge")
            self.assertEqual(first, adopted)
            promoted = generation.promote_generation(
                folder, run_date="2026-12-25",
                source_doc={"generation_id": first})
            self.assertEqual(promoted, first)
            rotated = generation.promote_generation(
                folder, run_date="2026-12-25", kept_source=True)
            self.assertNotEqual(rotated, first)
            self.assertEqual(
                generation.current_generation(folder), rotated)
            early = generation.begin_generation(
                folder, early=True, run_date="2026-12-25",
                reason="early enrichment")
            self.assertNotEqual(early, rotated)
            self.assertEqual(
                generation.current_generation(folder, early=True), early)
            doc = generation.stamp_document({}, rotated)
            self.assertEqual(doc["generation_id"], rotated)
            with self.assertRaises(generation.GenerationConflict):
                generation.stamp_document(doc, first)
            with self.assertRaises(generation.GenerationConflict):
                generation.resolve_generation(
                    {"generation_id": first},
                    {"generation_id": rotated},
                    run_dir=folder)
            with self.assertRaises(generation.GenerationConflict):
                generation.resolve_generation(
                    {"generation_id": first}, run_dir=folder)

    def test_acceptance_requires_report_suite_enrichment_identity(self):
        board = good_board()
        generation_id = "2026-12-24-main-test-generation"
        for name in ("verdicts", "arbiter", "slips", "booking",
                     "codes", "checklist", "release_gate", "suite",
                     "enrichment"):
            board[name]["generation_id"] = generation_id
        board["report_html"] = (
            '<meta name="board-generation-id" content="%s">'
            % generation_id) + board["report_html"]
        result = gate.assess_final_board(**copy.deepcopy(board))
        self.assertTrue(result["passed"], result)
        self.assertTrue(result["metrics"]["generation_identity_proven"])
        self.assertEqual(result["metrics"]["generation_ids"]["report"],
                         generation_id)

        missing = copy.deepcopy(board)
        del missing["suite"]["generation_id"]
        result = gate.assess_final_board(**missing)
        self.assertFalse(result["passed"], result)
        self.assertFalse(result["metrics"]["generation_identity_proven"])
        self.assertTrue(any("suite" in failure and
                            "partly stamped board" in failure
                            for failure in result["failures"]), result)

        mismatch = copy.deepcopy(board)
        mismatch["report_html"] = mismatch["report_html"].replace(
            generation_id, "2026-12-24-main-other-generation")
        result = gate.assess_final_board(**mismatch)
        self.assertFalse(result["passed"], result)
        self.assertTrue(any(
            "generation identity mismatch" in failure and
            "report=" in failure for failure in result["failures"]),
            result)

    def test_slips_envelope_and_suite_recorder_carry_identity(self):
        import board_generation as generation
        flags = build_report._slips_envelope_flags({
            "generated_at_utc": "2026-12-24T01:00:00Z",
            "generation_id": "gen-main"})
        self.assertEqual(flags["generation_id"], "gen-main")
        flags = build_report._slips_envelope_flags({
            "generated_at_utc": "2026-12-24T01:00:00Z",
            "generation_id": "gen-main", "arbiter_promoted": True})
        self.assertEqual(flags["generation_id"], "gen-main")

        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, "2026-12-25")
            os.makedirs(run_dir)
            main_id = generation.begin_generation(
                run_dir, run_date="2026-12-25", reason="main")
            early_id = generation.begin_generation(
                run_dir, early=True, run_date="2026-12-25",
                reason="early")
            write_json(os.path.join(run_dir, "verdicts.json"), {
                "generation_id": main_id, "verdicts": []})
            write_json(os.path.join(run_dir, "early_verdicts.json"), {
                "generation_id": early_id, "verdicts": []})
            for log_name, expected, count in (
                    ("early_suite.log", early_id, 3),
                    ("final_suite.log", main_id, 4)):
                log_path = os.path.join(run_dir, log_name)
                with open(log_path, "w", encoding="utf-8") as fh:
                    fh.write("Ran %d tests in 0.001s\n\nOK\n"
                             % count)
                record = suite_gate.record_suite_result(
                    run_dir, log_path, 0, FILES)
                self.assertEqual(record["generation_id"], expected)

    def test_slips_only_conflict_refuses_before_rewriting_slips(self):
        import board_generation as generation
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, "2026-12-25")
            os.makedirs(run_dir)
            generation.begin_generation(
                run_dir, run_date="2026-12-25", reason="manifest")
            write_json(os.path.join(run_dir, "verdicts.json"), {
                "date": "2026-12-25",
                "generation_id": "2026-12-25-main-other-generation",
                "verdicts": []})
            slips_path = os.path.join(run_dir, "slips.json")
            original = b'{"generation_id": "keep-me", "slips": []}\n'
            with open(slips_path, "wb") as fh:
                fh.write(original)
            _write_hard_gate_ready(run_dir)
            with mock.patch.object(build_report, "BASE", run_dir):
                with self.assertRaises(SystemExit):
                    build_report.main(["--slips-only"])
            with open(slips_path, "rb") as fh:
                self.assertEqual(fh.read(), original)

    def test_main_bookers_refuse_mixed_generation_before_minting(self):
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, "2026-12-25")
            os.makedirs(run_dir)
            write_json(os.path.join(run_dir, "verdicts.json"), {
                "generation_id": "gen-one", "verdicts": []})
            write_json(os.path.join(run_dir, "slips.json"), {
                "generation_id": "gen-two", "slips": []})
            for script in ("book_slips_api.py", "book_main_slips.py"):
                with self.subTest(script=script):
                    out = subprocess.run(
                        [sys.executable, os.path.join(FILES, script),
                         "--run-dir", run_dir, "--dry-run"],
                        capture_output=True, text=True, timeout=60)
                    self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
                    self.assertIn("generation identity conflict",
                                  out.stdout + out.stderr)
            for name in ("booking_2026-12-25.json", "codes.json",
                         "booking_2026-12-25_journal.json"):
                self.assertFalse(
                    os.path.exists(os.path.join(run_dir, name)), name)

    def test_stale_release_or_suite_refuses_main_bookers(self):
        for stale_name in ("release_gate.json", "suite_result.json"):
            with tempfile.TemporaryDirectory() as folder:
                run_dir = os.path.join(folder, "2026-12-25")
                os.makedirs(run_dir)
                write_json(os.path.join(run_dir, "verdicts.json"), {
                    "generation_id": "gen-one", "verdicts": []})
                write_json(os.path.join(run_dir, "slips.json"), {
                    "generation_id": "gen-one", "slips": []})
                write_json(os.path.join(run_dir, stale_name), {
                    "generation_id": "gen-two", "passed": True,
                    "status": "PASS"})
                for script in ("book_slips_api.py",
                               "book_main_slips.py"):
                    with self.subTest(stale=stale_name, script=script):
                        out = subprocess.run(
                            [sys.executable, os.path.join(FILES, script),
                             "--run-dir", run_dir, "--dry-run"],
                            capture_output=True, text=True, timeout=60)
                        self.assertEqual(out.returncode, 2,
                                         out.stdout + out.stderr)
                        self.assertIn("generation identity conflict",
                                      out.stdout + out.stderr)
                for name in ("booking_2026-12-25.json", "codes.json",
                             "booking_2026-12-25_journal.json"):
                    self.assertFalse(
                        os.path.exists(os.path.join(run_dir, name)), name)

    def test_feeling_lucky_stale_generation_refuses_build_and_book(self):
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, "2026-12-25")
            os.makedirs(run_dir)
            write_json(os.path.join(run_dir, "verdicts.json"), {
                "date": "2026-12-25", "generation_id": "gen-one",
                "verdicts": []})
            write_json(os.path.join(run_dir, "slips.json"), {
                "generation_id": "gen-two", "slips": []})
            out = subprocess.run(
                [sys.executable,
                 os.path.join(FILES, "build_feeling_lucky.py"),
                 "--run-dir", run_dir, "--dry-run"],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "feeling_lucky.json")))
            write_json(os.path.join(run_dir, "feeling_lucky.json"), {
                "generation_id": "gen-one",
                "legs": [{"eventId": "e1"}]})
            out = subprocess.run(
                [sys.executable,
                 os.path.join(FILES, "book_feeling_lucky.py"),
                 "--run-dir", run_dir, "--dry-run"],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
            self.assertFalse(os.path.exists(os.path.join(
                run_dir, "feeling_lucky_journal.json")))

    def test_withheld_event_and_page_carry_generation(self):
        import emit_withheld
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, "2026-12-25")
            os.makedirs(run_dir)
            write_json(os.path.join(run_dir, "verdicts.json"), {
                "generation_id": "gen-one", "verdicts": []})
            write_json(os.path.join(run_dir, "slips.json"), {
                "generation_id": "gen-one", "slips": []})
            write_json(os.path.join(run_dir, "checklist.json"), {
                "generation_id": "gen-one",
                "summary": {"PASS": 0, "FAIL": 1, "WARN": 0,
                            "N/A": 0, "PENDING": 0},
                "items": [{"id": "gate-one", "blocking": True,
                           "status": "FAIL", "title": "Gate one",
                           "rule": "must pass",
                           "evidence": "failed"}]})
            ledger = os.path.join(folder, "ledger.json")
            with redirect_stdout(io.StringIO()):
                code = emit_withheld.cmd_emit(
                    run_dir, "2026-12-25", "report.html", None,
                    ledger_path=ledger)
            self.assertEqual(code, 0)
            event_path = emit_withheld._event_path(run_dir, "2026-12-25")
            with open(event_path, encoding="utf-8") as fh:
                event = json.load(fh)
            self.assertEqual(event["generation_id"], "gen-one")
            with open(os.path.join(run_dir, "withheld.html"),
                      encoding="utf-8") as fh:
                self.assertIn(
                    '<meta name="board-generation-id" '
                    'content="gen-one">', fh.read())
            # Same failing check under a new generation reissues
            # instead of reporting the old page already emitted.
            for name in ("verdicts.json", "slips.json",
                         "checklist.json"):
                path = os.path.join(run_dir, name)
                with open(path, encoding="utf-8") as fh:
                    doc = json.load(fh)
                doc["generation_id"] = "gen-two"
                write_json(path, doc)
            with redirect_stdout(io.StringIO()):
                code = emit_withheld.cmd_emit(
                    run_dir, "2026-12-25", "report.html", None,
                    ledger_path=ledger)
            self.assertEqual(code, 0)
            with open(event_path, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["generation_id"],
                                 "gen-two")

    def test_checklist_interim_conflict_records_without_blocking(self):
        with tempfile.TemporaryDirectory() as folder:
            docs = {
                "verdicts.json": {"generation_id": "gen-one",
                                  "verdicts": []},
                "slips.json": {"generation_id": "gen-two",
                               "slips": []},
                "booking_2026-12-24.json": {
                    "generation_id": "gen-one", "slips": {}},
                "codes.json": {"generation_id": "gen-one",
                               "codes": {}, "slips": []},
            }
            for name, doc in docs.items():
                write_json(os.path.join(folder, name), doc)
            argv = ["run_checklist.py", folder, "--booking",
                    "booking_2026-12-24.json"]
            with mock.patch.object(sys, "argv", argv):
                with redirect_stdout(io.StringIO()):
                    code = run_checklist.main()
            with open(os.path.join(folder, "checklist.json"),
                      encoding="utf-8") as fh:
                checklist = json.load(fh)
            self.assertIn("generation_conflict", checklist)
            self.assertFalse(checklist["final_gate"]["final"])
            # Interim semantics: generation conflict alone does not
            # turn the non-final run into a pipeline stop. Other
            # interim items in this bare fixture may still block,
            # so the proof is that the gate record is not blocked
            # by the conflict field itself.
            self.assertNotIn("generation_id", checklist)
            state = os.path.join(folder, "servy-state")
            code, record = servy.gate_before_booking(
                state, "2026-12-24",
                os.path.join(folder, "checklist.json"))
            self.assertEqual(code, servy.EXIT_WITHHELD, record)
            self.assertFalse(os.path.exists(
                os.path.join(state, "gate-receipt.json")))

    def test_recorded_generation_conflict_fails_acceptance_and_minting(self):
        import board_generation as generation
        with self.assertRaises(generation.GenerationConflict):
            generation.resolve_generation({
                "generation_id": "gen-one",
                "generation_conflict": "gen-one beside gen-two"})
        board = good_board()
        generation_id = "2026-12-24-main-test-generation"
        for name in ("verdicts", "arbiter", "slips", "booking",
                     "codes", "checklist", "release_gate", "suite",
                     "enrichment"):
            board[name]["generation_id"] = generation_id
        board["report_html"] = (
            '<meta name="board-generation-id" content="%s">'
            % generation_id) + board["report_html"]
        for name in ("checklist", "release_gate", "suite", "arbiter"):
            planted = copy.deepcopy(board)
            planted[name]["generation_conflict"] = (
                "gen-one beside gen-two")
            with self.subTest(artefact=name):
                result = gate.assess_final_board(**planted)
                self.assertFalse(result["passed"], result)
                self.assertFalse(
                    result["metrics"]["generation_identity_proven"])
                self.assertTrue(any(
                    "generation conflict is recorded" in failure
                    for failure in result["failures"]), result)
        planted = copy.deepcopy(board)
        planted["checklist"]["final_gate"] = {
            "final": True, "blocked": False,
            "generation_conflict": "gen-one beside gen-two"}
        result = gate.assess_final_board(**planted)
        self.assertFalse(result["passed"], result)
        # Minting path: release gate generation matches, but the
        # record itself carries a conflict, so booking refuses.
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, "2026-12-25")
            os.makedirs(run_dir)
            write_json(os.path.join(run_dir, "verdicts.json"), {
                "generation_id": "gen-one", "verdicts": []})
            write_json(os.path.join(run_dir, "slips.json"), {
                "generation_id": "gen-one", "slips": []})
            write_json(os.path.join(run_dir, "release_gate.json"), {
                "generation_id": "gen-one", "passed": True,
                "generation_conflict": "gen-one beside gen-two"})
            out = subprocess.run(
                [sys.executable,
                 os.path.join(FILES, "book_slips_api.py"),
                 "--run-dir", run_dir, "--dry-run"],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 2,
                             out.stdout + out.stderr)
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "codes.json")))

    def test_feeling_lucky_sibling_delivery_generation_refuses(self):
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, "2026-12-25")
            os.makedirs(run_dir)
            write_json(os.path.join(run_dir, "verdicts.json"), {
                "date": "2026-12-25", "generation_id": "gen-one",
                "verdicts": []})
            write_json(os.path.join(run_dir, "slips.json"), {
                "generation_id": "gen-one", "slips": []})
            write_json(os.path.join(
                run_dir, "delivery_receipts_correction2.json"), {
                    "schema": receipts.SCHEMA,
                    "correction_id": "corr-2",
                    "prior_withheld_message_id": 205,
                    "cancelled_codes": [],
                    "generation_id": "gen-two",
                    "corrections": [{
                        "correction_id": "corr-2",
                        "prior_withheld_message_id": 205,
                        "cancelled_codes": [],
                        "generation_id": "gen-two"}],
                    "receipts": []})
            out = subprocess.run(
                [sys.executable,
                 os.path.join(FILES, "build_feeling_lucky.py"),
                 "--run-dir", run_dir, "--dry-run"],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 2,
                             out.stdout + out.stderr)
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "feeling_lucky.json")))
            write_json(os.path.join(run_dir, "feeling_lucky.json"), {
                "generation_id": "gen-one",
                "legs": [{"eventId": "e1"}]})
            out = subprocess.run(
                [sys.executable,
                 os.path.join(FILES, "book_feeling_lucky.py"),
                 "--run-dir", run_dir, "--dry-run"],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 2,
                             out.stdout + out.stderr)
            self.assertFalse(os.path.exists(os.path.join(
                run_dir, "feeling_lucky_journal.json")))

    def test_enrichment_refresh_refusal_writes_nothing(self):
        import board_generation as generation
        with tempfile.TemporaryDirectory() as folder:
            write_json(os.path.join(folder, "enrichment_summary.json"),
                       {"generation_id": "gen-old"})
            write_json(os.path.join(folder, "coverage_v2.json"),
                       {"generation_id": "gen-third"})
            with self.assertRaises(generation.GenerationConflict):
                generation.validate_enrichment_refresh(
                    folder, previous_generation="gen-old")
            with self.assertRaises(generation.GenerationConflict):
                generation.refresh_enrichment_identity(
                    folder, previous_generation="gen-old",
                    generation="gen-new")
            with open(os.path.join(folder, "enrichment_summary.json"),
                      encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["generation_id"],
                                 "gen-old")
            # Fixing coverage lets the retry succeed.
            write_json(os.path.join(folder, "coverage_v2.json"),
                       {"generation_id": "gen-old"})
            refreshed = generation.refresh_enrichment_identity(
                folder, previous_generation="gen-old",
                generation="gen-new")
            self.assertEqual(refreshed, ["enrichment_summary.json",
                                         "coverage_v2.json"])

    def test_verifier_promotion_stamps_envelope_without_current_file(self):
        from engine import goal_verifier
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, "2026-12-25")
            os.makedirs(run_dir)
            # No current verdicts.json. Slips carry the generation,
            # so the promoted verdicts envelope must still stamp it.
            write_json(os.path.join(run_dir, "slips.json"), {
                "generation_id": "gen-one", "slips": []})
            write_json(os.path.join(
                run_dir, "verifier_result_2026-12-25.json"),
                {"verdict": "PASS_LABELLED", "exit_code": 0,
                 "generation_id": "gen-one"})
            write_json(os.path.join(
                run_dir, "swapped_verdicts_2026-12-25.json"),
                [{"eventId": "x", "market": "NEW"}])
            write_json(os.path.join(
                run_dir, "swapped_slips_2026-12-25.json"),
                {"date": "2026-12-25", "generation_id": "gen-one",
                 "slips": [{"name": "new"}]})
            goal_verifier.promote_swapped_board(run_dir, "2026-12-25")
            with open(os.path.join(run_dir, "verdicts.json"),
                      encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["generation_id"],
                                 "gen-one")

    def test_delivery_merged_conflict_refuses_feeling_lucky(self):
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, "2026-12-25")
            os.makedirs(run_dir)
            write_json(os.path.join(run_dir, "verdicts.json"), {
                "date": "2026-12-25", "generation_id": "gen-one",
                "verdicts": []})
            write_json(os.path.join(run_dir, "slips.json"), {
                "generation_id": "gen-one", "slips": []})
            write_json(os.path.join(
                run_dir, "delivery_receipts_correction2.json"), {
                    "schema": receipts.SCHEMA,
                    "correction_id": "corr-2",
                    "prior_withheld_message_id": 205,
                    "cancelled_codes": [],
                    "generation_id": "gen-one",
                    "generation_conflict": "gen-one beside gen-two",
                    "corrections": [{
                        "correction_id": "corr-2",
                        "prior_withheld_message_id": 205,
                        "cancelled_codes": [],
                        "generation_id": "gen-one"}],
                    "receipts": []})
            merged = receipts.load_delivery_receipts_set(run_dir)
            self.assertIn("generation conflict sha256:",
                          merged["generation_conflict"])
            out = subprocess.run(
                [sys.executable,
                 os.path.join(FILES, "build_feeling_lucky.py"),
                 "--run-dir", run_dir, "--dry-run"],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 2,
                             out.stdout + out.stderr)
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "feeling_lucky.json")))
            write_json(os.path.join(run_dir, "feeling_lucky.json"), {
                "generation_id": "gen-one",
                "legs": [{"eventId": "e1"}]})
            out = subprocess.run(
                [sys.executable,
                 os.path.join(FILES, "book_feeling_lucky.py"),
                 "--run-dir", run_dir, "--dry-run"],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 2,
                             out.stdout + out.stderr)
            self.assertFalse(os.path.exists(os.path.join(
                run_dir, "feeling_lucky_journal.json")))
            # Acceptance also fails beside the merged conflict.
            board = good_board()
            generation_id = "2026-12-24-main-test-generation"
            for name in ("verdicts", "arbiter", "slips", "booking",
                         "codes", "checklist", "release_gate",
                         "suite", "enrichment"):
                board[name]["generation_id"] = generation_id
            board["delivery"] = {
                "generation_id": generation_id,
                "generation_conflict": "gen-one beside gen-two",
                "receipts": [{
                "channel": "telegram", "kind": "correction",
                "status": "sent", "sequence": 1,
                "correction_id": "corr-2", "message_id": "210",
                "text_sha256": "a" * 64,
                "sent_at": "2026-12-24T18:58:53+01:00"}]}
            board["report_html"] = (
                '<meta name="board-generation-id" content="%s">'
                % generation_id) + board["report_html"]
            result = gate.assess_final_board(
                **copy.deepcopy(board), stage="delivered")
            self.assertFalse(result["passed"], result)
            self.assertFalse(
                result["metrics"]["generation_identity_proven"])

    def test_servy_nested_generation_conflict_withholds(self):
        checklist = {
            "validator_exit": 0, "verifier_exit": 0,
            "verifier_result": "PASS",
            "final_gate": {"final": True, "blocked": False,
                           "nonblocking_fails": [],
                           "ship_with_fail_reason": None,
                           "shipped_with_fail_disclosure": False,
                           "generation_conflict":
                               "gen-one beside gen-two"},
            "summary": {"PASS": 1, "FAIL": 0, "WARN": 0,
                        "N/A": 0, "PENDING": 0},
            "items": [{"id": "book-verify", "blocking": True,
                       "status": "PASS", "evidence": "ok"}]}
        release_check = {
            "passed": True, "withheld": False,
            "checks": {"cutoff": {
                "passed": True, "failures": [],
                "generation_conflict": "gen-one beside gen-two"}},
            "release_gates": {"cutoff": True}}
        release_diagnostics = {
            "passed": True, "withheld": False,
            "checks": {"cutoff": {"passed": True, "failures": []}},
            "release_gates": {"cutoff": True},
            "diagnostics": {
                "generation_conflict": "gen-one beside gen-two",
                "exclusions": []}}
        with tempfile.TemporaryDirectory() as folder:
            for index, shape in enumerate((
                    checklist, release_check, release_diagnostics)):
                with self.subTest(index=index):
                    state = os.path.join(folder, "state-%d" % index)
                    qc = os.path.join(folder, "qc-%d.json" % index)
                    write_json(qc, shape)
                    code, record = servy.gate_before_booking(
                        state, "2026-12-24", qc)
                    self.assertEqual(code, servy.EXIT_WITHHELD, record)
                    self.assertFalse(os.path.exists(
                        os.path.join(state, "gate-receipt.json")))

    def test_slips_envelope_names_conflict_not_clean_identity(self):
        for promoted in (False, True):
            with self.subTest(promoted=promoted):
                flags = build_report._slips_envelope_flags({
                    "generated_at_utc": "2026-12-24T01:00:00Z",
                    "generation_id": "gen-one",
                    "generation_conflict": "gen-one beside gen-two",
                    "arbiter_promoted": promoted})
                self.assertNotIn("generation_id", flags)
                self.assertEqual(flags["generation_conflict"],
                                 "gen-one beside gen-two")
        flags = build_report._slips_envelope_flags(
            {"generated_at_utc": "2026-12-24T01:00:00Z",
             "generation_id": "gen-one", "arbiter_promoted": True},
            generation_id=None,
            generation_conflict="resolver conflict")
        self.assertNotIn("generation_id", flags)
        self.assertEqual(flags["generation_conflict"],
                         "resolver conflict")

    def test_conflicted_entry_never_receives_clean_stamp(self):
        import board_generation as generation
        import book_slips_api
        with self.assertRaises(generation.GenerationConflict):
            generation.stamp_document(
                {"generation_id": "gen-one",
                 "generation_conflict": "gen-one beside gen-two"},
                "gen-one")
        with self.assertRaises(generation.GenerationConflict):
            generation.resolve_generation(
                {"checks": {"cutoff": {
                    "generation_conflict": "nested conflict"}}})
        with tempfile.TemporaryDirectory() as folder:
            write_json(os.path.join(folder, "verdicts.json"),
                       {"generation_id": "gen-one", "verdicts": []})
            write_json(os.path.join(folder, "slips.json"),
                       {"generation_id": "gen-one", "slips": []})
            log = {"slips": {"single_pick": {
                "category": "single_pick", "code": "MAIN01",
                "generation_id": "gen-one",
                "generation_conflict": "gen-one beside gen-two",
                "booked": 1, "requested": 1, "totalOdds": 1.8,
                "booked_legs": []}}}
            with self.assertRaises(generation.GenerationConflict):
                book_main_slips.merge_booking_log(
                    copy.deepcopy(log), "2026-12-24", folder, folder,
                    [])
            codes, _path, _had = book_main_slips.merge_codes_doc(
                copy.deepcopy(log), ["single_pick"],
                {"single_pick": "Single Pick"}, {}, None, [],
                "2026-12-24", folder, folder, [])
            entry = codes["slips"][0]
            self.assertIsNone(entry["generation_id"])
            self.assertIn("gen-one beside gen-two",
                          entry["generation_conflict"])
            api_entry = book_slips_api.codes_slip_entry(
                {"code": "MAIN01", "generation_id": "gen-one",
                 "generation_conflict": "gen-one beside gen-two",
                 "booked": 1, "requested": 1, "totalOdds": 1.8,
                 "booked_legs": []},
                "single_pick", "Single Pick")
            self.assertIsNone(api_entry["generation_id"])
            self.assertIn("gen-one beside gen-two",
                          api_entry["generation_conflict"])

    def test_withheld_page_no_clean_meta_beside_conflict(self):
        import withheld_page
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, "2026-12-25")
            os.makedirs(run_dir)
            for index, checklist in enumerate((
                    {"generation_id": "gen-one",
                     "generation_conflict": "gen-one beside gen-two",
                     "summary": {"FAIL": 1},
                     "items": [{"id": "gate-one", "blocking": True,
                                "status": "FAIL", "title": "Gate",
                                "evidence": "failed"}]},
                    {"generation_id": "gen-one",
                     "final_gate": {
                         "generation_conflict":
                             "gen-one beside gen-two"},
                     "summary": {"FAIL": 1},
                     "items": [{"id": "gate-one", "blocking": True,
                                "status": "FAIL", "title": "Gate",
                                "evidence": "failed"}]})):
                with self.subTest(index=index):
                    write_json(os.path.join(run_dir, "checklist.json"),
                               checklist)
                    withheld_page.build_withheld_page(run_dir)
                    with open(os.path.join(run_dir, "withheld.html"),
                              encoding="utf-8") as fh:
                        self.assertNotIn("board-generation-id",
                                         fh.read())

    def test_acceptance_and_servy_recursive_conflict_scan(self):
        board = good_board()
        generation_id = "2026-12-24-main-test-generation"
        for name in ("verdicts", "arbiter", "slips", "booking",
                     "codes", "checklist", "release_gate", "suite",
                     "enrichment"):
            board[name]["generation_id"] = generation_id
        board["report_html"] = (
            '<meta name="board-generation-id" content="%s">'
            % generation_id) + board["report_html"]
        for placement in ("check", "diagnostics", "census",
                          "booking_entry", "delivery_row"):
            planted = copy.deepcopy(board)
            if placement == "check":
                planted["release_gate"]["checks"] = {"cutoff": {
                    "passed": True, "failures": [],
                    "generation_conflict": "nested conflict"}}
            elif placement == "diagnostics":
                planted["release_gate"]["diagnostics"] = {
                    "generation_conflict": "nested conflict"}
            elif placement == "census":
                planted["release_gate"]["diagnostics"] = {
                    "funnel_census": {
                        "passed": True, "alarms": [],
                        "generation_conflict": "nested conflict"}}
            elif placement == "booking_entry":
                first = next(iter(planted["booking"]["slips"].values()))
                first["generation_conflict"] = "nested conflict"
            else:
                planted["delivery"] = {
                    "generation_id": generation_id,
                    "corrections": [{
                        "correction_id": "corr-1",
                        "generation_id": generation_id,
                        "generation_conflict": "nested conflict"}],
                    "receipts": []}
            with self.subTest(placement=placement):
                result = gate.assess_final_board(**planted)
                self.assertFalse(result["passed"], result)
                self.assertFalse(
                    result["metrics"]["generation_identity_proven"])
        servy_shapes = (
            {"passed": True, "withheld": False,
             "checks": {"cutoff": {"passed": True, "failures": []}},
             "release_gates": {"cutoff": True},
             "diagnostics": {"funnel_census": {
                 "passed": True, "alarms": [],
                 "generation_conflict": "nested conflict"},
                 "exclusions": []}},
            {"validator_exit": 0, "verifier_exit": 0,
             "verifier_result": "PASS",
             "final_gate": {"final": True, "blocked": False,
                            "nonblocking_fails": []},
             "summary": {"PASS": 1, "FAIL": 0, "WARN": 0,
                         "N/A": 0, "PENDING": 0},
             "items": [{"id": "book-verify", "blocking": True,
                        "status": "PASS", "evidence": "ok",
                        "generation_conflict": "nested conflict"}]})
        with tempfile.TemporaryDirectory() as folder:
            for index, shape in enumerate(servy_shapes):
                with self.subTest(servy=index):
                    state = os.path.join(folder, "state-%d" % index)
                    qc = os.path.join(folder, "qc-%d.json" % index)
                    write_json(qc, shape)
                    code, record = servy.gate_before_booking(
                        state, "2026-12-24", qc)
                    self.assertEqual(code, servy.EXIT_WITHHELD, record)
                    self.assertFalse(os.path.exists(
                        os.path.join(state, "gate-receipt.json")))

    def test_nested_conflict_codes_delivery_withheld_scoring(self):
        import board_generation as generation
        import book_slips_api
        import delivery_receipts
        import withheld_page
        nested = {"category": "single_pick", "code": "MAIN01",
                  "generation_id": "gen-one", "booked": 1,
                  "requested": 1, "totalOdds": 1.8,
                  "booked_legs": [{"generation_conflict":
                                   "nested leg conflict"}]}
        api_entry = book_slips_api.codes_slip_entry(
            copy.deepcopy(nested), "single_pick", "Single Pick")
        self.assertIsNone(api_entry["generation_id"])
        self.assertIn("nested leg conflict",
                      api_entry["generation_conflict"])
        with tempfile.TemporaryDirectory() as folder:
            write_json(os.path.join(folder, "verdicts.json"),
                       {"generation_id": "gen-one", "verdicts": []})
            write_json(os.path.join(folder, "slips.json"),
                       {"generation_id": "gen-one", "slips": []})
            log = {"slips": {"single_pick": copy.deepcopy(nested)}}
            codes, _path, _had = book_main_slips.merge_codes_doc(
                log, ["single_pick"], {"single_pick": "Single Pick"},
                {}, None, [], "2026-12-24", folder, folder, [])
            self.assertNotIn("generation_id", codes)
            self.assertIn("nested leg conflict",
                          codes["generation_conflict"])
            self.assertIsNone(codes["slips"][0]["generation_id"])
            # Preserved booking entry with nested conflict marks
            # the merged top level instead of clean stamping it.
            write_json(os.path.join(folder, "booking_2026-12-24.json"),
                       {"date": "2026-12-24",
                        "slips": {"overnight": copy.deepcopy(nested)}})
            merged, _path, _had = book_main_slips.merge_booking_log(
                {"slips": {}}, "2026-12-24", folder, folder, [])
            self.assertNotIn("generation_id", merged)
            self.assertIn("nested leg conflict",
                          merged["generation_conflict"])
            # Carried early record conflict is found before minting.
            write_json(os.path.join(folder, "early_codes.json"),
                       {"slips": [copy.deepcopy(nested)]})
            self.assertIn("nested leg conflict",
                          generation.conflict_in_files(
                              folder, ("early_codes.json",)))
            # Withheld page item conflict removes clean meta.
            run_dir = os.path.join(folder, "2026-12-25")
            os.makedirs(run_dir)
            write_json(os.path.join(run_dir, "checklist.json"),
                       {"generation_id": "gen-one",
                        "summary": {"FAIL": 1},
                        "items": [{"id": "gate-one", "blocking": True,
                                   "status": "FAIL", "title": "Gate",
                                   "evidence": "failed",
                                   "generation_conflict":
                                       "item conflict"}]})
            withheld_page.build_withheld_page(run_dir)
            with open(os.path.join(run_dir, "withheld.html"),
                      encoding="utf-8") as fh:
                self.assertNotIn("board-generation-id", fh.read())
            # Delivery declare refuses beside a recorded conflict,
            # and merged reader aggregates a receipt row conflict.
            receipts = os.path.join(folder, "delivery_receipts.json")
            write_json(receipts, {
                "schema": delivery_receipts.SCHEMA,
                "correction_id": "corr-1",
                "prior_withheld_message_id": None,
                "generation_id": "gen-one",
                "cancelled_codes": [],
                "corrections": [{"correction_id": "corr-1",
                                 "generation_id": "gen-one",
                                 "generation_conflict":
                                     "row conflict",
                                 "cancelled_codes": []}],
                "receipts": []})
            with self.assertRaises(delivery_receipts.ReceiptError):
                delivery_receipts.declare_correction(
                    receipts, correction_id="corr-2")
            write_json(receipts, {
                "schema": delivery_receipts.SCHEMA,
                "correction_id": "corr-1",
                "prior_withheld_message_id": None,
                "generation_id": "gen-one",
                "cancelled_codes": [],
                "corrections": [{"correction_id": "corr-1",
                                 "generation_id": "gen-one",
                                 "cancelled_codes": []}],
                "receipts": [{"correction_id": "corr-1",
                              "channel": "main", "kind": "board",
                              "status": "sent", "sequence": 1,
                              "sent_at": "2026-12-24T19:00:00+01:00",
                              "message_id": "main-1",
                              "text_sha256": "a" * 64,
                              "generation_conflict":
                                  "receipt conflict"}]})
            merged_delivery = \
                delivery_receipts.load_delivery_receipts_set(folder)
            self.assertIn("generation conflict sha256:",
                          merged_delivery["generation_conflict"])
            # Enrichment refresh validation refuses nested conflict.
            write_json(os.path.join(
                folder, "enrichment_summary.json"),
                {"generation_id": "gen-one",
                 "nested": {"generation_conflict": "deep conflict"}})
            with self.assertRaises(generation.GenerationConflict):
                generation.validate_enrichment_refresh(
                    folder, previous_generation="gen-one")
        # Acceptance scoring conflict defeats identity proof.
        board = good_board()
        generation_id = "2026-12-24-main-test-generation"
        for name in ("verdicts", "arbiter", "slips", "booking",
                     "codes", "checklist", "release_gate", "suite",
                     "enrichment"):
            board[name]["generation_id"] = generation_id
        board["report_html"] = (
            '<meta name="board-generation-id" content="%s">'
            % generation_id) + board["report_html"]
        board["scoring"] = {"nested": {
            "generation_conflict": "scoring conflict"}}
        result = gate.assess_final_board(**board)
        self.assertFalse(result["passed"], result)
        self.assertFalse(
            result["metrics"]["generation_identity_proven"])
        self.assertIn("scoring",
                      result["metrics"]["generation_conflicts"])

    def test_whole_document_conflict_and_deep_servy_withhold(self):
        import board_generation as generation
        from engine import goal_verifier
        with tempfile.TemporaryDirectory() as folder:
            write_json(os.path.join(folder, "verdicts.json"),
                       {"generation_id": "gen-one", "verdicts": []})
            write_json(os.path.join(folder, "slips.json"),
                       {"generation_id": "gen-one", "slips": []})
            # Retained non-slip conflict marks whole booking.
            write_json(os.path.join(folder, "booking_2026-12-24.json"),
                       {"date": "2026-12-24", "slips": {},
                        "drops": [{"generation_conflict":
                                   "retained drop conflict"}]})
            merged, _path, _had = book_main_slips.merge_booking_log(
                {"slips": {}}, "2026-12-24", folder, folder, [])
            self.assertNotIn("generation_id", merged)
            self.assertIn("retained drop conflict",
                          merged["generation_conflict"])
            # Custom journal path conflict is found by path scan.
            journal = os.path.join(folder, "custom_journal.json")
            write_json(journal, {"entries": [{
                "generation_conflict": "journal conflict"}]})
            self.assertIn("journal conflict",
                          generation.conflict_in_paths([journal]))
            # Swapped verdict row conflict refuses promotion.
            run_dir = os.path.join(folder, "2026-12-25")
            os.makedirs(run_dir)
            write_json(os.path.join(run_dir, "slips.json"), {
                "generation_id": "gen-one", "slips": []})
            write_json(os.path.join(
                run_dir, "verifier_result_2026-12-25.json"),
                {"verdict": "PASS_LABELLED", "exit_code": 0,
                 "generation_id": "gen-one"})
            write_json(os.path.join(
                run_dir, "swapped_verdicts_2026-12-25.json"),
                [{"eventId": "x", "market": "NEW",
                  "generation_conflict": "row conflict"}])
            write_json(os.path.join(
                run_dir, "swapped_slips_2026-12-25.json"),
                {"date": "2026-12-25", "generation_id": "gen-one",
                 "slips": [{"name": "new"}]})
            with self.assertRaises(RuntimeError):
                goal_verifier.promote_swapped_board(
                    run_dir, "2026-12-25")
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "verdicts.json")))
            # Deeply nested diagnostics withholds, never crashes,
            # and writes no gate receipt.
            deep = {"passed": True, "withheld": False,
                    "checks": {"cutoff": {"passed": True,
                                          "failures": []}},
                    "release_gates": {"cutoff": True}}
            cursor = deep
            for _index in range(60):
                nested = {"passed": True, "withheld": False,
                          "checks": {"cutoff": {"passed": True,
                                                "failures": []}},
                          "release_gates": {"cutoff": True}}
                cursor["diagnostics"] = {"release_gate": nested,
                                         "exclusions": []}
                cursor = nested
            state = os.path.join(folder, "servy-state")
            qc = os.path.join(folder, "deep-qc.json")
            write_json(qc, deep)
            code, record = servy.gate_before_booking(
                state, "2026-12-24", qc)
            self.assertEqual(code, servy.EXIT_WITHHELD, record)
            self.assertFalse(os.path.exists(
                os.path.join(state, "gate-receipt.json")))

    def test_alternate_generation_keys_and_swapped_envelope(self):
        from engine import goal_verifier
        with tempfile.TemporaryDirectory() as folder:
            write_json(os.path.join(folder, "verdicts.json"),
                       {"generation_id": "gen-one", "verdicts": []})
            write_json(os.path.join(folder, "slips.json"),
                       {"generation_id": "gen-one", "slips": []})
            for drops in ([{"generation_conflict": "drop conflict"}],
                          []):
                write_json(os.path.join(
                    folder, "booking_2026-12-24.json"),
                    {"date": "2026-12-24", "slips": {},
                     "board_generation_id": "gen-old",
                     "artefact_generation_id": "gen-old",
                     "drops": drops})
                merged, _path, _had = \
                    book_main_slips.merge_booking_log(
                        {"slips": {}}, "2026-12-24", folder, folder,
                        [])
                self.assertNotIn("board_generation_id", merged)
                self.assertNotIn("artefact_generation_id", merged)
                if drops:
                    self.assertNotIn("generation_id", merged)
                    self.assertIn("drop conflict",
                                  merged["generation_conflict"])
                else:
                    self.assertEqual(merged["generation_id"],
                                     "gen-one")
            # Swapped verdicts envelope old identity refuses.
            run_dir = os.path.join(folder, "2026-12-25")
            os.makedirs(run_dir)
            write_json(os.path.join(run_dir, "slips.json"), {
                "generation_id": "gen-one", "slips": []})
            write_json(os.path.join(
                run_dir, "verifier_result_2026-12-25.json"),
                {"verdict": "PASS_LABELLED", "exit_code": 0,
                 "generation_id": "gen-one"})
            write_json(os.path.join(
                run_dir, "swapped_verdicts_2026-12-25.json"),
                {"generation_id": "gen-old",
                 "verdicts": [{"eventId": "x", "market": "NEW"}]})
            write_json(os.path.join(
                run_dir, "swapped_slips_2026-12-25.json"),
                {"date": "2026-12-25", "generation_id": "gen-one",
                 "slips": [{"name": "new"}]})
            with self.assertRaises(RuntimeError):
                goal_verifier.promote_swapped_board(
                    run_dir, "2026-12-25")
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "verdicts.json")))
            # Deep diagnostics checks chain withholds in Servy.
            deep = {"passed": True, "withheld": False,
                    "checks": {"cutoff": {"passed": True,
                                          "failures": []}},
                    "release_gates": {"cutoff": True}}
            cursor = deep
            for _index in range(60):
                nested = {"checks": {"cutoff": {"passed": True,
                                                "failures": []}},
                          "exclusions": []}
                cursor["diagnostics"] = nested
                cursor = nested
            state = os.path.join(folder, "servy-deep-state")
            qc = os.path.join(folder, "deep-diagnostics.json")
            write_json(qc, deep)
            code, record = servy.gate_before_booking(
                state, "2026-12-24", qc)
            self.assertEqual(code, servy.EXIT_WITHHELD, record)
            self.assertFalse(os.path.exists(
                os.path.join(state, "gate-receipt.json")))

    def test_enrichment_delivery_and_journaled_provenance(self):
        import board_generation as generation
        import delivery_receipts
        with tempfile.TemporaryDirectory() as folder:
            write_json(os.path.join(
                folder, "enrichment_summary.json"),
                {"board_generation_id": "gen-old"})
            write_json(os.path.join(folder, "coverage_v2.json"),
                       {"generation_id": "gen-old",
                        "board_generation_id": "gen-old"})
            generation.refresh_enrichment_identity(
                folder, previous_generation="gen-old",
                generation="gen-new")
            for name in ("enrichment_summary.json",
                         "coverage_v2.json"):
                with open(os.path.join(folder, name),
                          encoding="utf-8") as fh:
                    doc = json.load(fh)
                self.assertEqual(doc["generation_id"], "gen-new")
                self.assertNotIn("board_generation_id", doc)
            # Delivery alternate old identity refuses declare and
            # record; recorded conflict refuses record.
            receipts = os.path.join(folder, "delivery_receipts.json")
            write_json(receipts, {
                "schema": delivery_receipts.SCHEMA,
                "correction_id": "corr-1",
                "prior_withheld_message_id": None,
                "generation_id": "gen-one",
                "board_generation_id": "gen-old",
                "cancelled_codes": [],
                "corrections": [{"correction_id": "corr-1",
                                 "generation_id": "gen-one",
                                 "cancelled_codes": []}],
                "receipts": []})
            with self.assertRaises(delivery_receipts.ReceiptError):
                delivery_receipts.declare_correction(
                    receipts, correction_id="corr-2")
            with self.assertRaises(delivery_receipts.ReceiptError):
                delivery_receipts.record_receipt(
                    receipts, channel="main", kind="board",
                    correction_id="corr-1", message_id="m1",
                    text="board text")
            write_json(receipts, {
                "schema": delivery_receipts.SCHEMA,
                "correction_id": "corr-1",
                "prior_withheld_message_id": None,
                "generation_id": "gen-one",
                "generation_conflict": "recorded conflict",
                "cancelled_codes": [],
                "corrections": [{"correction_id": "corr-1",
                                 "generation_id": "gen-one",
                                 "cancelled_codes": []}],
                "receipts": []})
            with self.assertRaises(delivery_receipts.ReceiptError):
                delivery_receipts.record_receipt(
                    receipts, channel="main", kind="board",
                    correction_id="corr-1", message_id="m1",
                    text="board text")
            # Journaled older code keeps provenance and conflict
            # in merged booking and codes, never current stamp.
            write_json(os.path.join(folder, "verdicts.json"),
                       {"generation_id": "gen-new", "verdicts": []})
            write_json(os.path.join(folder, "slips.json"),
                       {"generation_id": "gen-new", "slips": []})
            log = {"slips": {"single_pick": {
                "category": "single_pick", "code": "OLD001",
                "generation_id": "gen-old",
                "_preserve_generation": True,
                "booked": 1, "requested": 1, "totalOdds": 1.8,
                "booked_legs": []}}}
            merged, _path, _had = book_main_slips.merge_booking_log(
                copy.deepcopy(log), "2026-12-24", folder, folder,
                [])
            entry = merged["slips"]["single_pick"]
            self.assertEqual(entry["generation_id"], "gen-old")
            self.assertIn("not proven", entry["generation_conflict"])
            self.assertNotIn("generation_id", merged)
            codes, _path, _had = book_main_slips.merge_codes_doc(
                {"slips": {"single_pick": dict(
                    log["slips"]["single_pick"],
                    generation_conflict="journaled conflict")}},
                ["single_pick"], {"single_pick": "Single Pick"},
                {}, None, [], "2026-12-24", folder, folder, [])
            self.assertIsNone(codes["slips"][0]["generation_id"])
            self.assertIn("journaled conflict",
                          codes["generation_conflict"])

    def test_alternate_alone_and_preserved_stale_entries(self):
        import delivery_receipts
        with tempfile.TemporaryDirectory() as folder:
            # Alternate-only delivery identity differs from the
            # generation being declared, so declare refuses and
            # does not silently strip it.
            receipts = os.path.join(folder, "delivery_receipts.json")
            write_json(receipts, {
                "schema": delivery_receipts.SCHEMA,
                "correction_id": None,
                "prior_withheld_message_id": None,
                "board_generation_id": "gen-old",
                "cancelled_codes": [], "corrections": [],
                "receipts": []})
            with self.assertRaises(delivery_receipts.ReceiptError):
                delivery_receipts.declare_correction(
                    receipts, correction_id="corr-1",
                    generation_id="gen-new")
            # Alternate old identity on a receipt row refuses
            # recording another receipt beside it.
            write_json(receipts, {
                "schema": delivery_receipts.SCHEMA,
                "correction_id": "corr-1",
                "prior_withheld_message_id": None,
                "generation_id": "gen-new",
                "cancelled_codes": [],
                "corrections": [{"correction_id": "corr-1",
                                 "generation_id": "gen-new",
                                 "cancelled_codes": []}],
                "receipts": [{"channel": "main", "kind": "board",
                              "status": "sent",
                              "correction_id": "corr-1",
                              "message_id": "m1",
                              "text_sha256": "a" * 64,
                              "sequence": 1,
                              "board_generation_id": "gen-old"}]})
            with self.assertRaises(delivery_receipts.ReceiptError):
                delivery_receipts.record_receipt(
                    receipts, channel="telegram", kind="board",
                    correction_id="corr-1", message_id=210,
                    text="board text")
            # Preserved stale main entry marks booking and codes
            # top levels, while preserved early entry is exempt.
            write_json(os.path.join(folder, "verdicts.json"),
                       {"generation_id": "gen-new", "verdicts": []})
            write_json(os.path.join(folder, "slips.json"),
                       {"generation_id": "gen-new", "slips": []})
            write_json(os.path.join(folder, "booking_2026-12-24.json"),
                       {"date": "2026-12-24",
                        "slips": {
                            "bold_10": {
                                "category": "bold_10",
                                "code": "OLD10",
                                "generation_id": "gen-old"},
                            "overnight": {
                                "category": "overnight",
                                "code": "EARLY1",
                                "generation_id": "gen-early"}}})
            merged, _path, _had = book_main_slips.merge_booking_log(
                {"slips": {}}, "2026-12-24", folder, folder,
                ["Overnight"])
            self.assertNotIn("generation_id", merged)
            self.assertIn("bold_10", merged["generation_conflict"])
            write_json(os.path.join(folder, "codes.json"), {
                "date": "2026-12-24",
                "codes": {"Bold 10": "OLD10",
                          "Overnight": "EARLY1"},
                "slips": [
                    {"category": "bold_10",
                     "display_name": "Bold 10", "code": "OLD10",
                     "generation_id": "gen-old"},
                    {"category": "overnight",
                     "display_name": "Overnight", "code": "EARLY1",
                     "generation_id": "gen-early"}]})
            codes, _path, _had = book_main_slips.merge_codes_doc(
                {"slips": {}}, [], {}, {}, None, [],
                "2026-12-24", folder, folder, ["Overnight"])
            self.assertNotIn("generation_id", codes)
            self.assertIn("bold_10", codes["generation_conflict"])

    def test_codes_map_spoof_and_load_link_stale_entries(self):
        import board_generation as generation
        with tempfile.TemporaryDirectory() as folder:
            write_json(os.path.join(folder, "verdicts.json"),
                       {"generation_id": "gen-new", "verdicts": []})
            write_json(os.path.join(folder, "slips.json"),
                       {"generation_id": "gen-new", "slips": []})
            # Codes map stale code with only exempt slips entry.
            write_json(os.path.join(folder, "codes.json"), {
                "date": "2026-12-24",
                "codes": {"Bold 10": "OLD10",
                          "Overnight": "EARLY1"},
                "slips": [{"category": "overnight",
                           "display_name": "Overnight",
                           "code": "EARLY1",
                           "generation_id": "gen-early"}]})
            codes, _path, _had = book_main_slips.merge_codes_doc(
                {"slips": {}}, [], {}, {}, None, [],
                "2026-12-24", folder, folder, ["Overnight"])
            self.assertNotIn("generation_id", codes)
            self.assertIn("Bold 10", codes["generation_conflict"])
            self.assertEqual(
                generation.stale_codes_map(
                    {"Bold 10": "OLD10", "Overnight": "EARLY1"},
                    codes["slips"], "gen-new",
                    exempt=["Overnight"]),
                ["Bold 10"])
            # Category spoof cannot earn early exemption.
            write_json(os.path.join(folder, "booking_2026-12-24.json"),
                       {"date": "2026-12-24",
                        "slips": {"bold_10": {
                            "category": "overnight",
                            "code": "OLD10",
                            "generation_id": "gen-old"}}})
            merged, _path, _had = book_main_slips.merge_booking_log(
                {"slips": {}}, "2026-12-24", folder, folder,
                ["Overnight"])
            self.assertNotIn("generation_id", merged)
            self.assertIn("bold_10", merged["generation_conflict"])
            write_json(os.path.join(folder, "codes.json"), {
                "date": "2026-12-24",
                "codes": {"Bold 10": "OLD10"},
                "slips": [{"category": "overnight",
                           "display_name": "Bold 10",
                           "code": "OLD10",
                           "generation_id": "gen-old"}]})
            codes, _path, _had = book_main_slips.merge_codes_doc(
                {"slips": {}}, [], {}, {}, None, [],
                "2026-12-24", folder, folder, ["Overnight"])
            self.assertNotIn("generation_id", codes)
            self.assertIn("generation_conflict", codes)
            # Load link alone is a coded preserved entry.
            write_json(os.path.join(folder, "booking_2026-12-24.json"),
                       {"date": "2026-12-24",
                        "slips": {"bold_10": {
                            "category": "bold_10", "code": None,
                            "loadUrl": "https://www.sportybet.com"
                                       "/ng/?shareCode=OLD10",
                            "generation_id": "gen-old"}}})
            merged, _path, _had = book_main_slips.merge_booking_log(
                {"slips": {}}, "2026-12-24", folder, folder,
                ["Overnight"])
            self.assertNotIn("generation_id", merged)
            self.assertIn("bold_10", merged["generation_conflict"])

    def test_codes_map_aggregate_parts_and_title_spoof(self):
        import board_generation as generation
        slips = [
            {"category": "singles_basket_01",
             "display_name": "Singles Basket 01",
             "code": "AAA111", "generation_id": "gen-new"},
            {"category": "singles_basket_02",
             "display_name": "Singles Basket 02",
             "code": "BBB222", "generation_id": "gen-new"}]
        self.assertEqual(
            generation.stale_codes_map(
                {"Singles Basket": "AAA111, BBB222"}, slips,
                "gen-new"),
            [])
        self.assertEqual(
            generation.stale_codes_map(
                {"Singles Basket": ["AAA111", "BBB222"]}, slips,
                "gen-new"),
            [])
        self.assertEqual(
            generation.stale_codes_map(
                {"Singles Basket": {"code": "AAA111"}}, slips,
                "gen-new"),
            [])
        stale_slips = [dict(slips[0]),
                       dict(slips[1], generation_id="gen-old")]
        self.assertEqual(
            generation.stale_codes_map(
                {"Singles Basket": "AAA111, BBB222"}, stale_slips,
                "gen-new"),
            ["Singles Basket"])
        spoof = {"category": "overnight",
                 "display_name": "Overnight", "title": "Bold 10",
                 "code": "OLD10", "generation_id": "gen-old"}
        self.assertEqual(
            generation.stale_preserved_entries(
                {"overnight": spoof}, "gen-new",
                exempt=["Overnight"]),
            ["overnight"])
        self.assertEqual(
            generation.stale_codes_map(
                {"Overnight": "OLD10"}, [spoof], "gen-new",
                exempt=["Overnight"]),
            ["Overnight"])
        agreeing = {"category": "overnight",
                    "display_name": "Overnight",
                    "title": "Overnight", "name": "overnight",
                    "code": "EARLY1",
                    "generation_id": "gen-early"}
        self.assertEqual(
            generation.stale_preserved_entries(
                {"overnight": agreeing}, "gen-new",
                exempt=["Overnight"]),
            [])
        self.assertEqual(
            generation.stale_codes_map(
                {"Overnight": "EARLY1"}, [agreeing], "gen-new",
                exempt=["Overnight"]),
            [])

    def test_checklist_producer_stamps_resolved_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            docs = {
                "verdicts.json": {"generation_id": "gen-main",
                                  "verdicts": []},
                "slips.json": {"generation_id": "gen-main",
                               "slips": []},
                "booking_2026-12-24.json": {
                    "generation_id": "gen-main", "slips": {}},
                "codes.json": {"generation_id": "gen-main",
                               "codes": {}, "slips": []},
            }
            for name, doc in docs.items():
                write_json(os.path.join(folder, name), doc)
            argv = ["run_checklist.py", folder, "--booking",
                    "booking_2026-12-24.json"]
            with mock.patch.object(sys, "argv", argv):
                with redirect_stdout(io.StringIO()):
                    run_checklist.main()
            with open(os.path.join(folder, "checklist.json"),
                      encoding="utf-8") as fh:
                checklist = json.load(fh)
            self.assertEqual(checklist["generation_id"], "gen-main")

    def test_delivery_corrections_keep_generation_per_declaration(self):
        with tempfile.TemporaryDirectory() as folder:
            write_json(os.path.join(folder, "verdicts.json"),
                       {"generation_id": "gen-one", "verdicts": []})
            receipts.declare_correction(
                folder, correction_id="corr-1",
                prior_withheld_message_id=205, cancelled_codes=[])
            write_json(os.path.join(folder, "verdicts.json"),
                       {"generation_id": "gen-two", "verdicts": []})
            doc = receipts.declare_correction(
                folder, correction_id="corr-2",
                prior_withheld_message_id=206, cancelled_codes=[])
            self.assertEqual(doc["generation_id"], "gen-two")
            self.assertEqual(
                [(row["correction_id"], row["generation_id"])
                 for row in doc["corrections"]],
                [("corr-1", "gen-one"), ("corr-2", "gen-two")])

            legacy = {
                "schema": receipts.SCHEMA,
                "correction_id": "corr-3",
                "prior_withheld_message_id": 210,
                "cancelled_codes": [],
                "generation_id": "gen-three",
                "corrections": [{
                    "correction_id": "corr-3",
                    "prior_withheld_message_id": 210,
                    "cancelled_codes": [],
                    "generation_id": "gen-three"}],
                "receipts": []}
            write_json(os.path.join(
                folder, "delivery_receipts_correction3.json"), legacy)
            merged = receipts.load_delivery_receipts_set(folder)
            self.assertEqual(merged["generation_id"], "gen-three")
            self.assertEqual(
                [row["generation_id"] for row in merged["corrections"]],
                ["gen-one", "gen-two", "gen-three"])

    def test_delivery_frozen_generation_cannot_change(self):
        with tempfile.TemporaryDirectory() as folder:
            receipts.declare_correction(
                folder, correction_id="corr-1",
                prior_withheld_message_id=205, cancelled_codes=[],
                generation_id="gen-one")
            receipts.record_receipt(
                folder, channel="telegram", kind="correction",
                correction_id="corr-1", message_id="206",
                supersedes_message_id=205,
                text="Correction supersedes withheld message 205.",
                sent_at="2026-12-24T18:13:00+01:00")
            with self.assertRaises(receipts.ReceiptError):
                receipts.declare_correction(
                    folder, correction_id="corr-1",
                    prior_withheld_message_id=205, cancelled_codes=[],
                    generation_id="gen-two")

    def test_main_booker_merge_stamps_main_and_preserves_early(self):
        with tempfile.TemporaryDirectory() as folder:
            write_json(os.path.join(folder, "verdicts.json"),
                       {"generation_id": "gen-main", "verdicts": []})
            write_json(os.path.join(folder, "slips.json"),
                       {"generation_id": "gen-main", "slips": []})
            write_json(os.path.join(
                folder, "booking_2026-12-24.json"), {
                    "date": "2026-12-24", "generation_id": "gen-early",
                    "slips": {"Overnight": {
                        "category": "overnight", "code": "EARLY1",
                        "generation_id": "gen-early",
                        "booked_legs": []}}})
            write_json(os.path.join(folder, "codes.json"), {
                "date": "2026-12-24", "generation_id": "gen-early",
                "codes": {"Overnight": "EARLY1"},
                "slips": [{"category": "overnight",
                           "display_name": "Overnight",
                           "generation_id": "gen-early",
                           "code": "EARLY1"}]})
            log = {"slips": {"single_pick": {
                "category": "single_pick",
                "display_name": "Single Pick", "code": "MAIN01",
                "booked": 1, "requested": 1, "totalOdds": 1.8,
                "booked_legs": [{
                    "eventId": "e1", "bound_market": "Over/Under",
                    "bound_specifier": "total=1.5",
                    "bound_outcome": "Over 1.5",
                    "bound_odds": 1.8}]}}}
            merged, _path, _had = book_main_slips.merge_booking_log(
                copy.deepcopy(log), "2026-12-24", folder, folder,
                ["Overnight"])
            self.assertEqual(merged["generation_id"], "gen-main")
            self.assertEqual(
                merged["slips"]["Overnight"]["generation_id"],
                "gen-early")
            self.assertEqual(
                merged["slips"]["single_pick"]["generation_id"],
                "gen-main")
            codes, _path, _had = book_main_slips.merge_codes_doc(
                copy.deepcopy(log), ["single_pick"],
                {"single_pick": "Single Pick"}, {}, None, [],
                "2026-12-24", folder, folder, ["Overnight"])
            self.assertEqual(codes["generation_id"], "gen-main")
            by_category = {row["category"]: row
                           for row in codes["slips"]}
            self.assertEqual(
                by_category["overnight"]["generation_id"], "gen-early")
            self.assertEqual(
                by_category["single_pick"]["generation_id"], "gen-main")
            # A mixed file must not stamp an unstamped preserved
            # early entry with the main top level generation.
            write_json(os.path.join(
                folder, "booking_2026-12-24.json"), {
                    "date": "2026-12-24", "generation_id": "gen-main",
                    "slips": {"Overnight": {
                        "category": "overnight", "code": "EARLY1",
                        "booked_legs": []}}})
            merged, _path, _had = book_main_slips.merge_booking_log(
                copy.deepcopy(log), "2026-12-24", folder, folder,
                ["Overnight"])
            self.assertNotIn(
                "generation_id", merged["slips"]["Overnight"])


    def test_manifest_alone_never_stamps_unstamped_sources(self):
        import board_generation as generation
        with tempfile.TemporaryDirectory() as folder:
            manifest_id = generation.begin_generation(
                folder, run_date="2026-12-25", reason="manifest")
            self.assertIsNone(generation.resolve_generation(
                {"verdicts": []}, run_dir=folder))
            self.assertEqual(generation.resolve_generation(
                {"generation_id": manifest_id}, run_dir=folder),
                manifest_id)

    def test_enrichment_refresh_records_previous_generation(self):
        import board_generation as generation
        with tempfile.TemporaryDirectory() as folder:
            for name in ("enrichment_summary.json", "coverage_v2.json",
                         "early_enrichment_summary.json",
                         "early_coverage_v2.json"):
                write_json(os.path.join(folder, name),
                           {"generation_id": "gen-old"})
            refreshed = generation.refresh_enrichment_identity(
                folder, previous_generation="gen-old",
                generation="gen-new")
            self.assertEqual(refreshed, ["enrichment_summary.json",
                                         "coverage_v2.json"])
            refreshed = generation.refresh_enrichment_identity(
                folder, early=True, previous_generation="gen-old",
                generation="gen-early-new")
            self.assertEqual(refreshed,
                             ["early_enrichment_summary.json",
                              "early_coverage_v2.json"])
            with open(os.path.join(folder, "enrichment_summary.json"),
                      encoding="utf-8") as fh:
                doc = json.load(fh)
            self.assertEqual(doc["generation_id"], "gen-new")
            self.assertEqual(doc["previous_generation_id"], "gen-old")
            write_json(os.path.join(folder, "coverage_v2.json"),
                       {"generation_id": "gen-third"})
            with self.assertRaises(generation.GenerationConflict):
                generation.refresh_enrichment_identity(
                    folder, previous_generation="gen-old",
                    generation="gen-newer")


    def test_servy_diagnostics_alarms_and_checklist_shape_withhold(self):
        release = {"passed": True, "withheld": False,
                   "checks": {"cutoff": {"passed": True,
                                          "failures": []}},
                   "release_gates": {"cutoff": True}}
        shapes = []
        for diagnostics in (
                {"exclusions": [{"event_id": "e1"}]},
                {"funnel_census": {"passed": True,
                                   "alarms": ["empty category"]}},
                {"funnel_census": {"passed": False, "alarms": []}},
                {"aimode_consumption_census": {
                    "passed": True, "alarms": ["not consumed"]}}):
            shape = copy.deepcopy(release)
            shape["diagnostics"] = diagnostics
            shapes.append(shape)
        checklist = {
            "validator_exit": 0, "verifier_exit": 0,
            "verifier_result": "PASS",
            "final_gate": {"final": True, "blocked": False,
                           "nonblocking_fails": [],
                           "ship_with_fail_reason": None,
                           "shipped_with_fail_disclosure": False},
            "summary": {"PASS": 1, "FAIL": 0, "WARN": 0,
                        "N/A": 0, "PENDING": 0},
            "items": [{"id": "book-verify", "blocking": True,
                       "status": "PASS", "evidence": "ok"}]}
        interim = copy.deepcopy(checklist)
        interim["final_gate"]["final"] = False
        interim["items"][0]["status"] = "PENDING"
        interim["summary"] = {"PASS": 0, "FAIL": 0, "WARN": 0,
                              "N/A": 0, "PENDING": 1}
        shapes.append(interim)
        empty = copy.deepcopy(checklist)
        empty["items"] = []
        empty["summary"] = {"PASS": 0, "FAIL": 0, "WARN": 0,
                            "N/A": 0, "PENDING": 0}
        shapes.append(empty)
        missing_summary = copy.deepcopy(checklist)
        del missing_summary["summary"]
        shapes.append(missing_summary)
        with tempfile.TemporaryDirectory() as folder:
            for index, shape in enumerate(shapes):
                with self.subTest(index=index):
                    state = os.path.join(folder, "state-%d" % index)
                    qc = os.path.join(folder, "qc-%d.json" % index)
                    write_json(qc, shape)
                    code, record = servy.gate_before_booking(
                        state, "2026-12-24", qc)
                    self.assertEqual(code, servy.EXIT_WITHHELD, record)
                    self.assertFalse(os.path.exists(
                        os.path.join(state, "gate-receipt.json")))


if __name__ == "__main__":
    unittest.main()
