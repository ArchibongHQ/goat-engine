import copy
import hashlib
import inspect
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import halt_gate as h

NOW = datetime(2026, 12, 25, 13, 50, tzinfo=timezone.utc)
LIFT_NOW = datetime(2026, 12, 26, 10, 30, tzinfo=timezone.utc)
RECORD = os.path.join(os.path.dirname(__file__), "..", "halt_record.json")
HEAD = "2337c32b"
GENERATION = "2026-12-26-main-held-proof"


def load():
    with open(RECORD, encoding="utf-8") as handle:
        return json.load(handle)


class Artefacts:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="halt-gate-test-")
        self.paths = []

    def evidence(self, name, text):
        path = os.path.join(self.dir, "%03d-%s" % (len(self.paths), name))
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        self.paths.append(path)
        return {
            "artefact_path": path,
            "artefact_sha256": hashlib.sha256(
                text.encode("utf-8")).hexdigest(),
            "head": HEAD,
            "generation": GENERATION,
        }

    def cleanup(self):
        for path in self.paths:
            os.unlink(path)
        os.rmdir(self.dir)


def lifted(artefacts):
    record = load()
    record["active"] = False
    record["lift_binding"] = {"head": HEAD, "generation": GENERATION}
    record["matrix_binding"] = artefacts.evidence(
        "matrix.json", " ".join(h.MATRIX_ROWS))
    for name, issue in record["eight_issues"].items():
        issue.update(status="closed_proven", proof=artefacts.evidence(
            "issue-%s.txt" % name, "proof for %s" % name))
    for name, row in record["matrix_rows"].items():
        row.update(status="proven", peter_ruling=None,
                   evidence=artefacts.evidence(
                       "row-%s.txt" % name, "evidence for %s" % name))
    record["cron_audit_decision"] = {
        "recorded": True, "decision": "groups decided",
        "decided_at_wat": "2026-12-26T10:00:00+01:00",
        "evidence": artefacts.evidence("cron-audit.txt", "audit")}
    record["halt_flag_proof"] = artefacts.evidence(
        "halt-proof.txt", "wired replay refusal and lift pass")
    record["lift"] = {
        "decided_by": "Peter Archibong",
        "exact_words": "Lift the halt and ship.",
        "decided_at_wat": "2026-12-26T11:00:00+01:00",
        "scope": ["all_shipping"],
        "decision_source": artefacts.evidence(
            "lift-decision.txt",
            "Peter Archibong said: Lift the halt and ship.")}
    return record


class HaltGateTest(unittest.TestCase):
    def setUp(self):
        self.artefacts = Artefacts()
        self.addCleanup(self.artefacts.cleanup)

    def lifted(self):
        return lifted(self.artefacts)

    def test_early_pipeline_entry_refused_codes_zero(self):
        allowed, reasons = h.evaluate_for_tests(
            "early_generation", load(), NOW)
        self.assertFalse(allowed)
        self.assertIn("codes stay zero", reasons[0])

    def test_main_generation_booking_delivery_refused(self):
        for action in ("generation", "booking", "delivery",
                       "telegram_delivery", "whatsapp_delivery",
                       "feeling_lucky", "withheld_notice"):
            allowed, _ = h.evaluate_for_tests(action, load(), NOW)
            self.assertFalse(allowed, action)

    def test_boundary_actions_narrow_and_jobs_stay_disabled(self):
        allowed, reasons = h.evaluate_for_tests(
            "prep_cache_warming", {}, NOW)
        self.assertTrue(allowed)
        self.assertIn("never fixture sweep", reasons[0])
        self.assertIn("daily-oracle-prep stays disabled", reasons[0])
        allowed, reasons = h.evaluate_for_tests(
            "withheld_watcher_report", {}, NOW)
        self.assertTrue(allowed)
        self.assertIn("never a channel send", reasons[0])
        self.assertIn("jobs stay disabled", reasons[0])
        self.assertIn("scheduled job state unchanged", reasons[0])

    def test_canonical_record_hash_pinned_and_env_ignored(self):
        with open(RECORD, "rb") as handle:
            digest = hashlib.sha256(handle.read()).hexdigest()
        self.assertEqual(digest, h.CANONICAL_RECORD_SHA256)
        fabricated = self.lifted()
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False) as handle:
            json.dump(fabricated, handle)
            path = handle.name
        old = os.environ.get("GOAT_HALT_RECORD")
        os.environ["GOAT_HALT_RECORD"] = path
        try:
            with self.assertRaises(h.HaltRefusal):
                h.require_allowed("booking", now=LIFT_NOW)
        finally:
            if old is None:
                del os.environ["GOAT_HALT_RECORD"]
            else:
                os.environ["GOAT_HALT_RECORD"] = old
            os.unlink(path)
        params = inspect.signature(h.require_allowed).parameters
        self.assertNotIn("record_path", params)
        self.assertNotIn("record", params)

    def test_stale_record_refuses_even_with_lift(self):
        late = datetime(2026, 12, 27, tzinfo=timezone.utc)
        allowed, reasons = h.evaluate_for_tests(
            "booking", self.lifted(), late)
        self.assertFalse(allowed)
        self.assertTrue(any("stale" in r for r in reasons))

    def test_inactive_without_lift_refuses(self):
        record = load()
        record["active"] = False
        allowed, reasons = h.evaluate_for_tests("booking", record, NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("no recorded Peter lift" in r
                            for r in reasons))

    def test_complete_structured_lift_passes_test_entry_only(self):
        allowed, reasons = h.evaluate_for_tests(
            "booking", self.lifted(), LIFT_NOW)
        self.assertTrue(allowed, reasons)

    def test_active_true_complete_lift_still_refuses(self):
        record = self.lifted()
        record["active"] = True
        allowed, reasons = h.evaluate_for_tests(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("same recorded change must set active "
                            "false" in r for r in reasons))

    def test_fabricated_shape_only_lift_refuses(self):
        record = load()
        record["active"] = False
        for issue in record["eight_issues"].values():
            issue.update(status="closed_proven", proof="x")
        for row in record["matrix_rows"].values():
            row["status"] = "proven"
        record["cron_audit_decision"] = {
            "recorded": True, "decision": "x",
            "decided_at_wat": "2026-12-26T10:00:00+01:00",
            "evidence": "x"}
        record["halt_flag_proof"] = "x"
        record["lift"] = {
            "decided_by": "Peter Archibong", "exact_words": "invented",
            "decided_at_wat": "2026-12-26T11:00:00+01:00",
            "scope": ["all_shipping"], "decision_source": "x"}
        allowed, reasons = h.evaluate_for_tests(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("proof" in r for r in reasons))

    def test_evidence_hash_head_generation_and_source_bind(self):
        record = self.lifted()
        record["eight_issues"]["arbiter_reconciliation"]["proof"][
            "artefact_sha256"] = "0" * 64
        allowed, reasons = h.evaluate_for_tests(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("hash does not match" in r
                            for r in reasons))

        record = self.lifted()
        record["halt_flag_proof"]["head"] = "deadbee"
        allowed, reasons = h.evaluate_for_tests(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("lift binding head" in r for r in reasons))

        record = self.lifted()
        record["lift"]["decision_source"] = self.artefacts.evidence(
            "wrong-source.txt", "no exact words here")
        allowed, reasons = h.evaluate_for_tests(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("does not carry the exact words" in r
                            for r in reasons))

    def test_one_open_issue_blocks_lift(self):
        record = self.lifted()
        record["eight_issues"]["arbiter_reconciliation"]["status"] = \
            "open"
        allowed, reasons = h.evaluate_for_tests(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("arbiter_reconciliation" in r
                            for r in reasons))

    def test_unproven_row_needs_valid_recorded_peter_ruling(self):
        record = self.lifted()
        record["matrix_rows"]["D04"] = {
            "status": "unproven", "peter_ruling": None,
            "evidence": None}
        allowed, _ = h.evaluate_for_tests("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        record["matrix_rows"]["D04"]["peter_ruling"] = {
            "decided_by": "Peter Archibong",
            "exact_words": "Ship with D04 named.",
            "decided_at_wat": "2026-12-26T11:00:00+01:00",
            "scope": ["D04"],
            "expiry_wat": "2026-12-27T11:00:00+01:00",
            "decision_source": self.artefacts.evidence(
                "d04-ruling.txt", "Ship with D04 named.")}
        allowed, reasons = h.evaluate_for_tests(
            "booking", record, LIFT_NOW)
        self.assertTrue(allowed, reasons)

    def test_ruling_garbage_expiry_scope_and_old_date_refuse(self):
        for ruling in (
                {"scope": ["D04"], "expiry_wat": "garbage",
                 "decided_at_wat": "2026-12-26T11:00:00+01:00"},
                {"scope": ["unrelated"],
                 "expiry_wat": "2026-12-27T11:00:00+01:00",
                 "decided_at_wat": "2026-12-26T11:00:00+01:00"},
                {"scope": ["D04"],
                 "expiry_wat": "2026-12-27T11:00:00+01:00",
                 "decided_at_wat": "2020-01-01T00:00:00+01:00"},
                {"scope": "D04",
                 "expiry_wat": "2026-12-27T11:00:00+01:00",
                 "decided_at_wat": "2026-12-26T11:00:00+01:00"}):
            record = self.lifted()
            ruling = dict(ruling)
            ruling.update(
                decided_by="Peter Archibong",
                exact_words="Ship with D04 named.",
                decision_source=self.artefacts.evidence(
                    "ruling-%s.txt" % len(self.artefacts.paths),
                    "Ship with D04 named."))
            record["matrix_rows"]["D04"] = {
                "status": "unproven", "peter_ruling": ruling,
                "evidence": None}
            allowed, _ = h.evaluate_for_tests(
                "booking", record, LIFT_NOW)
            self.assertFalse(allowed, ruling)

    def test_lift_scope_exact_list_and_date_after_halt(self):
        record = self.lifted()
        record["lift"]["scope"] = ["generation"]
        allowed, _ = h.evaluate_for_tests("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        allowed, _ = h.evaluate_for_tests(
            "generation", record, LIFT_NOW)
        self.assertTrue(allowed)
        for scope in ("all_shipping_evil", ["all_shipping_evil"], 7):
            record = self.lifted()
            record["lift"]["scope"] = scope
            allowed, _ = h.evaluate_for_tests(
                "booking", record, LIFT_NOW)
            self.assertFalse(allowed, scope)
        record = self.lifted()
        record["lift"]["decided_at_wat"] = "2020-01-01T00:00:00+01:00"
        allowed, reasons = h.evaluate_for_tests(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("predates the halt" in r for r in reasons))

    def test_malformed_nested_shapes_refuse_never_crash(self):
        mutations = [
            lambda r: r["eight_issues"].update(
                arbiter_reconciliation="closed"),
            lambda r: r["matrix_rows"].update(D01="proven"),
            lambda r: r.update(cron_audit_decision="x"),
            lambda r: r["matrix_rows"].update(
                D04={"status": "unproven", "peter_ruling": "x",
                     "evidence": None}),
            lambda r: r["lift"].update(scope=7),
            lambda r: r.update(active="false"),
            lambda r: r.update(disabled_jobs="five"),
            lambda r: r.update(restore_rule="restore later"),
            lambda r: r.update(codes_booked_under_halt="0"),
            lambda r: r.update(extra_field=True),
        ]
        for mutate in mutations:
            record = self.lifted()
            mutate(record)
            allowed, reasons = h.evaluate_for_tests(
                "booking", record, LIFT_NOW)
            self.assertFalse(allowed)
            self.assertTrue(reasons)
        for bad in (None, [], "record", 7):
            allowed, _ = h.evaluate_for_tests("booking", bad, NOW)
            self.assertFalse(allowed)

    def test_erased_disabled_jobs_or_restore_refuses(self):
        for field in ("disabled_jobs", "restore_rule",
                      "feeling_lucky", "trust_boundary",
                      "lift_procedure"):
            record = self.lifted()
            del record[field]
            allowed, _ = h.evaluate_for_tests(
                "booking", record, LIFT_NOW)
            self.assertFalse(allowed, field)
        record = self.lifted()
        record["disabled_jobs"][0]["prior_enabled"] = False
        allowed, _ = h.evaluate_for_tests("booking", record, LIFT_NOW)
        self.assertFalse(allowed)

    def test_exact_words_tamper_refuses(self):
        record = self.lifted()
        record["peter_halt_words"] = "summary instead of exact words"
        allowed, reasons = h.evaluate_for_tests(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("exact halt words" in r for r in reasons))

    def test_unknown_action_refuses(self):
        allowed, _ = h.evaluate_for_tests(
            "ship_it_anyway", self.lifted(), LIFT_NOW)
        self.assertFalse(allowed)

    def test_cli_canonical_only_no_record_argument(self):
        script = os.path.join(os.path.dirname(__file__), "..",
                              "halt_gate.py")
        for action in ("early_generation", "generation", "booking",
                       "delivery"):
            run = subprocess.run(
                [sys.executable, script, "--action", action,
                 "--now", "2026-12-25T14:50:00+01:00"],
                capture_output=True, text=True)
            self.assertEqual(run.returncode, 2, action)
            self.assertIn("HALT GATE REFUSED", run.stdout)
        run = subprocess.run(
            [sys.executable, script, "--action", "booking",
             "--record", "/tmp/fabricated.json"],
            capture_output=True, text=True)
        self.assertEqual(run.returncode, 2)
        self.assertIn("unrecognized arguments", run.stderr)

    def test_record_names_five_disabled_jobs_prior_enabled(self):
        jobs = load()["disabled_jobs"]
        self.assertEqual([j["id"] for j in jobs], [
            "daily-oracle-prep", "daily-oracle-early-pass",
            "goat-withheld-watcher-evening",
            "goat-withheld-watcher-morning", "daily-oracle-pipeline"])
        self.assertTrue(all(j["prior_enabled"] is True for j in jobs))
        self.assertTrue(all(j["next_runs_suppressed"] is True
                            for j in jobs))

    def test_entry_inventory_function_level_hard_coded_actions(self):
        required = {
            ("build_feeling_lucky.py", "main"),
            ("revised_board.py", "revised_note"),
            ("recut_early_board.py", "main"),
            ("stage_early_board.py", "main"),
            ("early_artifacts.py", "run_early_artifacts"),
            ("telegram_agent.py", "LiveTransport.send_message"),
            ("telegram_agent.py", "_run_recodes_subprocess"),
            ("sync_saved_crons.py", "apply_sync"),
            ("sync_live_from_repo.py", "sync_live"),
            ("sync_run_folder.py", "sync"),
            ("delivery_ledger.py", "record_result"),
            ("delivery_receipts.py", "record_receipt"),
            ("delivery_guard.py", "plan_delivery"),
        }
        seen = {(e[0], e[1]) for e in h.ENTRY_POINTS}
        self.assertTrue(required <= seen, required - seen)
        active = load()
        for filename, function, action, kind, placement in \
                h.ENTRY_POINTS:
            self.assertTrue(filename.endswith(".py"))
            self.assertTrue(function)
            self.assertTrue(placement)
            if kind in ("shipping", "held_diagnostic",
                        "library_caller_guarded"):
                self.assertIn(action, h.SHIPPING_ACTIONS)
                allowed, _ = h.evaluate_for_tests(action, active, NOW)
                self.assertFalse(
                    allowed, "%s.%s %s" % (filename, function, action))
            elif kind == "record_only":
                self.assertEqual(action, "record_only")
                self.assertTrue("never blocked" in placement
                                or "planning library" in placement)
            elif kind == "sync_protection":
                self.assertEqual(action, "sync_protection")
                self.assertTrue(
                    "halt override" in placement
                    or "older hash" in placement)
            else:
                self.fail("unknown entry kind %s" % kind)
        held = {(e[0], e[1]) for e in h.ENTRY_POINTS
                if e[3] == "held_diagnostic"}
        self.assertIn(("arbiter_producer.py", "build"), held)
        self.assertIn(("build_report.py", "main"), held)


if __name__ == "__main__":
    unittest.main()
