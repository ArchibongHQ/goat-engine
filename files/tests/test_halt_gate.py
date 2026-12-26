import copy
import hashlib
import inspect
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import halt_gate as h
from halt_gate_test_support import evaluate

NOW = datetime(2026, 12, 25, 13, 50, tzinfo=timezone.utc)
LIFT_NOW = datetime(2026, 12, 26, 10, 30, tzinfo=timezone.utc)
os.environ.setdefault("GOAT_SHA_GATE", "refuse")
RECORD = os.path.join(os.path.dirname(__file__), "..", "halt_record.json")
HEAD = "2337c32b" + "0" * 32
GENERATION = "2026-12-26-main-held-proof"


def load():
    with open(RECORD, encoding="utf-8") as handle:
        return json.load(handle)


class Artefacts:
    def __init__(self):
        # Evidence roots are named folders only, never the system
        # temporary folder, so test artefacts live under files/.
        self.dir = tempfile.mkdtemp(
            prefix=".halt-gate-test-",
            dir=os.path.join(os.path.dirname(__file__), ".."))
        self.paths = []

    def evidence(self, name, payload):
        if isinstance(payload, str):
            payload = {"raw": payload}
        text = json.dumps(payload, sort_keys=True)
        path = os.path.join(self.dir, "%03d-%s" % (len(self.paths), name))
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        self.paths.append(path)
        return {
            "kind": payload.get("kind", "issue_proof"),
            "artefact_path": path,
            "artefact_sha256": hashlib.sha256(
                text.encode("utf-8")).hexdigest(),
            "head": HEAD,
            "generation": GENERATION,
        }

    def proof(self, name, kind, subject, verdict, extra=None):
        if kind == "issue_proof":
            required = h.ISSUE_REQUIRED_CHECKS[subject]
        else:
            required = h.KIND_REQUIRED_CHECKS[kind]
        payload = {
            "kind": kind, "subject": subject, "head": HEAD,
            "generation": GENERATION, "verdict": verdict,
            "summary": "Structured proof content for %s with "
                       "pinned named checks and cross-bound "
                       "fields." % subject,
            "checks": [{"name": check, "result": "pass"}
                       for check in sorted(required)],
        }
        if kind == "issue_proof":
            payload.update(
                board_reflection="held board reflects %s" % subject,
                regression_replay="bad-day replay recorded",
                live_sync_sha256="a" * 64)
        if kind == "matrix_row_evidence":
            payload.update(
                row_id=subject, evidence_field="status",
                evidence_artefact_sha256="b" * 64,
                readback_value="proven")
        if kind == "cron_audit":
            payload["job_states"] = [
                {"id": job_id, "enabled": False, "next_run": None}
                for job_id, _ in h.DISABLED_JOBS]
        if kind == "halt_flag_proof":
            payload.update(
                wired_entry_count=len(h.ENTRY_POINTS),
                codes_booked_under_halt=0,
                canonical_record_sha256=h.CANONICAL_RECORD_SHA256)
        if extra:
            payload.update(extra)
        return self.evidence(name, payload)

    def decision(self, name, subject, exact_words, decided_at):
        return self.proof(
            name, "decision_source", subject, "recorded", {
                "source_kind": "chat_message",
                "source_id": "msg-20261226-%s" % subject,
                "author": "Peter Archibong",
                "exact_words": exact_words,
                "decided_at_wat": decided_at})

    def matrix(self, ruled=(), hashes=None):
        hashes = hashes or {}
        return self.proof(
            "matrix-%s.json" % len(self.paths), "matrix_binding",
            "directive_matrix", "proven_or_ruled",
            {"rows": {name: {
                "status": "ruled" if name in ruled else "proven",
                "evidence_sha256": hashes.get(name, "0" * 64)}
                      for name in h.MATRIX_ROWS}})

    def cleanup(self):
        for path in self.paths:
            os.unlink(path)
        os.rmdir(self.dir)


def lifted(artefacts):
    record = load()
    record["active"] = False
    record["lift_binding"] = {"head": HEAD, "generation": GENERATION}
    for name, issue in record["eight_issues"].items():
        issue.update(status="closed_proven", proof=artefacts.proof(
            "issue-%s.json" % name, "issue_proof", name,
            "closed_proven"))
    for name, row in record["matrix_rows"].items():
        row.update(status="proven", peter_ruling=None,
                   evidence=artefacts.proof(
                       "row-%s.json" % name, "matrix_row_evidence",
                       name, "proven"))
    record["matrix_binding"] = artefacts.matrix(hashes={
        name: row["evidence"]["artefact_sha256"]
        for name, row in record["matrix_rows"].items()})
    record["cron_audit_decision"] = {
        "recorded": True, "decision": "groups decided",
        "decided_at_wat": "2026-12-26T10:00:00+01:00",
        "evidence": artefacts.proof(
            "cron-audit.json", "cron_audit", "cron_audit",
            "recorded", {"decision": "groups decided",
                         "groups": ["shipping_adjacent",
                                    "reporting"]})}
    record["halt_flag_proof"] = artefacts.proof(
        "halt-proof.json", "halt_flag_proof", "halt_flag", "pass")
    record["lift"] = {
        "decided_by": "Peter Archibong",
        "exact_words": "Lift the halt and ship.",
        "decided_at_wat": "2026-12-26T11:00:00+01:00",
        "scope": ["all_shipping"],
        "decision_source": artefacts.decision(
            "lift-decision.json", "lift", "Lift the halt and ship.",
            "2026-12-26T11:00:00+01:00")}
    return record


class HaltGateTest(unittest.TestCase):
    def setUp(self):
        self.artefacts = Artefacts()
        self.addCleanup(self.artefacts.cleanup)

    def lifted(self):
        return lifted(self.artefacts)

    def test_early_pipeline_entry_refused_codes_zero(self):
        allowed, reasons = evaluate(
            "early_generation", load(), NOW)
        self.assertFalse(allowed)
        self.assertIn("codes stay zero", reasons[0])

    def test_main_generation_booking_delivery_refused(self):
        for action in ("generation", "booking", "delivery",
                       "telegram_delivery", "whatsapp_delivery",
                       "feeling_lucky", "withheld_notice"):
            allowed, _ = evaluate(action, load(), NOW)
            self.assertFalse(allowed, action)

    def test_boundary_actions_narrow_and_jobs_stay_disabled(self):
        allowed, reasons = evaluate(
            "prep_cache_warming", {}, NOW)
        self.assertTrue(allowed)
        self.assertIn("never fixture sweep", reasons[0])
        self.assertIn("daily-oracle-prep stays disabled", reasons[0])
        allowed, reasons = evaluate(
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
                h.require_allowed("booking")
        finally:
            if old is None:
                del os.environ["GOAT_HALT_RECORD"]
            else:
                os.environ["GOAT_HALT_RECORD"] = old
            os.unlink(path)
        params = inspect.signature(h.require_allowed).parameters
        self.assertNotIn("record_path", params)
        self.assertNotIn("record", params)
        self.assertNotIn("now", params)
        self.assertEqual(list(params), ["action"])

    def test_stale_record_refuses_even_with_lift(self):
        late = datetime(2026, 12, 27, tzinfo=timezone.utc)
        allowed, reasons = evaluate(
            "booking", self.lifted(), late)
        self.assertFalse(allowed)
        self.assertTrue(any("stale" in r for r in reasons))

    def test_inactive_without_lift_refuses(self):
        record = load()
        record["active"] = False
        allowed, reasons = evaluate("booking", record, NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("no recorded Peter lift" in r
                            for r in reasons))

    def test_complete_structured_lift_passes_test_entry_only(self):
        allowed, reasons = evaluate(
            "booking", self.lifted(), LIFT_NOW)
        self.assertTrue(allowed, reasons)

    def test_active_true_complete_lift_still_refuses(self):
        record = self.lifted()
        record["active"] = True
        allowed, reasons = evaluate(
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
        allowed, reasons = evaluate(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("proof" in r for r in reasons))

    def test_evidence_hash_head_generation_and_source_bind(self):
        record = self.lifted()
        record["eight_issues"]["arbiter_reconciliation"]["proof"][
            "artefact_sha256"] = "0" * 64
        allowed, reasons = evaluate(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("hash does not match" in r
                            for r in reasons))

        record = self.lifted()
        record["halt_flag_proof"]["head"] = "deadbee"
        allowed, reasons = evaluate(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("head is not a commit head" in r
                            or "lift binding head" in r
                            for r in reasons), reasons)

        record = self.lifted()
        record["lift"]["decision_source"] = \
            self.artefacts.decision(
                "wrong-source.json", "lift", "different words here",
                "2026-12-26T11:00:00+01:00")
        allowed, reasons = evaluate(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("provenance exact words" in r
                            for r in reasons))

    def test_one_open_issue_blocks_lift(self):
        record = self.lifted()
        record["eight_issues"]["arbiter_reconciliation"]["status"] = \
            "open"
        allowed, reasons = evaluate(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("arbiter_reconciliation" in r
                            for r in reasons))

    def test_unproven_row_needs_valid_recorded_peter_ruling(self):
        record = self.lifted()
        record["matrix_rows"]["D04"] = {
            "status": "unproven", "peter_ruling": None,
            "evidence": None}
        allowed, _ = evaluate("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        record["matrix_rows"]["D04"]["peter_ruling"] = {
            "decided_by": "Peter Archibong",
            "exact_words": "Ship with D04 named.",
            "decided_at_wat": "2026-12-26T11:00:00+01:00",
            "scope": ["D04"],
            "expiry_wat": "2026-12-27T11:00:00+01:00",
            "decision_source": self.artefacts.decision(
                "d04-ruling.json", "D04", "Ship with D04 named.",
                "2026-12-26T11:00:00+01:00")}
        hashes = {
            name: (row["evidence"]["artefact_sha256"]
                   if row.get("evidence") else
                   row["peter_ruling"]["decision_source"]
                   ["artefact_sha256"])
            for name, row in record["matrix_rows"].items()}
        record["matrix_binding"] = self.artefacts.matrix(
            ruled=("D04",), hashes=hashes)
        allowed, reasons = evaluate(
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
                decision_source=self.artefacts.decision(
                    "ruling-%s.json" % len(self.artefacts.paths),
                    "D04", "Ship with D04 named.",
                    ruling["decided_at_wat"]))
            record["matrix_rows"]["D04"] = {
                "status": "unproven", "peter_ruling": ruling,
                "evidence": None}
            record["matrix_binding"] = self.artefacts.matrix(
                ruled=("D04",), hashes={
                    "D04": ruling["decision_source"]
                    ["artefact_sha256"],
                    **{name: row["evidence"]["artefact_sha256"]
                       for name, row in
                       record["matrix_rows"].items()
                       if row.get("evidence")}})
            allowed, _ = evaluate(
                "booking", record, LIFT_NOW)
            self.assertFalse(allowed, ruling)

    def test_lift_scope_exact_list_and_date_after_halt(self):
        record = self.lifted()
        record["lift"]["scope"] = ["generation"]
        allowed, _ = evaluate("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        allowed, _ = evaluate(
            "generation", record, LIFT_NOW)
        self.assertTrue(allowed)
        for scope in ("all_shipping_evil", ["all_shipping_evil"], 7):
            record = self.lifted()
            record["lift"]["scope"] = scope
            allowed, _ = evaluate(
                "booking", record, LIFT_NOW)
            self.assertFalse(allowed, scope)
        record = self.lifted()
        record["lift"]["decided_at_wat"] = "2020-01-01T00:00:00+01:00"
        allowed, reasons = evaluate(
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
            allowed, reasons = evaluate(
                "booking", record, LIFT_NOW)
            self.assertFalse(allowed)
            self.assertTrue(reasons)
        for bad in (None, [], "record", 7):
            allowed, _ = evaluate("booking", bad, NOW)
            self.assertFalse(allowed)

    def test_erased_disabled_jobs_or_restore_refuses(self):
        for field in ("disabled_jobs", "restore_rule",
                      "feeling_lucky", "trust_boundary",
                      "lift_procedure"):
            record = self.lifted()
            del record[field]
            allowed, _ = evaluate(
                "booking", record, LIFT_NOW)
            self.assertFalse(allowed, field)
        record = self.lifted()
        record["disabled_jobs"][0]["prior_enabled"] = False
        allowed, _ = evaluate("booking", record, LIFT_NOW)
        self.assertFalse(allowed)

    def test_exact_words_tamper_refuses(self):
        record = self.lifted()
        record["peter_halt_words"] = "summary instead of exact words"
        allowed, reasons = evaluate(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("exact halt words" in r for r in reasons))

    def test_unknown_action_refuses(self):
        allowed, _ = evaluate(
            "ship_it_anyway", self.lifted(), LIFT_NOW)
        self.assertFalse(allowed)

    def test_cli_canonical_only_no_record_argument(self):
        script = os.path.join(os.path.dirname(__file__), "..",
                              "halt_gate.py")
        for action in ("early_generation", "generation", "booking",
                       "delivery"):
            run = subprocess.run(
                [sys.executable, script, "--action", action],
                capture_output=True, text=True)
            self.assertEqual(run.returncode, 2, action)
            self.assertIn("HALT GATE REFUSED", run.stdout)
        for extra in (["--record", "/tmp/fabricated.json"],
                      ["--now", "2026-12-26T10:00:00+01:00"]):
            run = subprocess.run(
                [sys.executable, script, "--action", "booking"]
                + extra, capture_output=True, text=True)
            self.assertEqual(run.returncode, 2, extra)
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
            ("stage_run_chain.py", "stage_chain"),
            ("early_artifacts.py", "build_early_report"),
            ("early_artifacts.py", "main"),
            ("early_artifacts.py", "_all_fixtures"),
            ("build_fixtures_file.py", "main"),
            ("merge_early_pass.py", "stamp_fixtures_early_flags"),
            ("build_scorecard.py", "main"),
            ("board_generation.py", "promote_generation"),
            ("engine_selfcheck.py", "promote_and_gate"),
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
                allowed, _ = evaluate(action, active, NOW)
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
                    or "older hash" in placement
                    or "merged head" in placement)
            else:
                self.fail("unknown entry kind %s" % kind)
        held = {(e[0], e[1]) for e in h.ENTRY_POINTS
                if e[3] == "held_diagnostic"}
        self.assertIn(("arbiter_producer.py", "build"), held)
        self.assertIn(("build_report.py", "main"), held)


class Lane287RepairTest(unittest.TestCase):
    def setUp(self):
        self.artefacts = Artefacts()
        self.addCleanup(self.artefacts.cleanup)

    def lifted(self):
        return lifted(self.artefacts)

    def test_junk_x_evidence_and_deadbee_binding_refuse(self):
        record = self.lifted()
        record["lift_binding"] = {"head": "deadbee",
                                  "generation": "fake-generation"}
        def junk(name):
            e = self.artefacts.evidence(name, "x")
            e["head"] = "deadbee"
            e["generation"] = "fake-generation"
            e["kind"] = "issue_proof"
            return e
        record["matrix_binding"] = junk("m.txt")
        for name, issue in record["eight_issues"].items():
            issue["proof"] = junk(name + ".txt")
        record["lift"]["exact_words"] = "x"
        record["lift"]["decision_source"] = junk("lift.txt")
        allowed, reasons = evaluate("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("full expected current head" in r
                            or "lift_binding head is not a commit"
                            in r for r in reasons), reasons)
        # Full-head shape refuses at record stage, before lift
        # exact-words judging; meaningful-words refusal is covered
        # by the ruling and lane 319 floor tests.
        self.assertTrue(any("head is not a commit head" in r
                            for r in reasons), reasons)

    def test_expected_binding_mismatch_refuses(self):
        record = self.lifted()
        allowed, reasons = evaluate(
            "booking", record, LIFT_NOW,
            expected={"head": "abcdef1234" * 4,
                      "generation": GENERATION})
        self.assertFalse(allowed)
        self.assertTrue(any("full expected current head" in r
                            for r in reasons))
        allowed, reasons = evaluate(
            "booking", record, LIFT_NOW,
            expected={"head": HEAD, "generation": "other-gen"})
        self.assertFalse(allowed)
        self.assertTrue(any("expected current board generation" in r
                            for r in reasons))
        allowed, reasons = evaluate(
            "booking", record, LIFT_NOW, expected={})
        self.assertFalse(allowed)
        self.assertTrue(any("pinned expected binding record" in r
                            for r in reasons))

    def test_ruling_scope_duplicate_evil_and_x_words_refuse(self):
        record = self.lifted()
        record["matrix_rows"]["D04"] = {
            "status": "unproven", "evidence": None,
            "peter_ruling": {
                "decided_by": "Peter Archibong",
                "exact_words": "x",
                "decided_at_wat": "2026-12-26T11:00:00+01:00",
                "scope": ["D04", "all_shipping_evil", "D04"],
                "expiry_wat": "2026-12-27T11:00:00+01:00",
                "decision_source": self.artefacts.decision(
                    "d04.json", "D04", "x",
                    "2026-12-26T11:00:00+01:00")}}
        record["matrix_binding"] = self.artefacts.matrix(
            ruled=("D04",), hashes={
                "D04": record["matrix_rows"]["D04"]
                ["peter_ruling"]["decision_source"]
                ["artefact_sha256"],
                **{name: row["evidence"]["artefact_sha256"]
                   for name, row in record["matrix_rows"].items()
                   if row.get("evidence")}})
        allowed, reasons = evaluate(
            "booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("duplicate-free" in r for r in reasons),
                        reasons)
        self.assertTrue(any("meaningful exact Peter words" in r
                            for r in reasons), reasons)

    def test_decision_provenance_fields_required(self):
        record = self.lifted()
        source = self.artefacts.proof(
            "lift2.json", "decision_source", "lift", "recorded",
            {"source_kind": "chat_message", "source_id": "x",
             "author": "Coordinator",
             "exact_words": "Lift the halt and ship.",
             "decided_at_wat": "2026-12-26T11:00:00+01:00"})
        record["lift"]["decision_source"] = source
        allowed, reasons = evaluate("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("provenance source identifier" in r
                            for r in reasons), reasons)
        self.assertTrue(any("provenance author" in r
                            for r in reasons), reasons)

    def test_matrix_binding_text_only_refuses(self):
        record = self.lifted()
        e = self.artefacts.evidence(
            "matrix.txt", " ".join(h.MATRIX_ROWS))
        e["kind"] = "matrix_binding"
        record["matrix_binding"] = e
        allowed, reasons = evaluate("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("not parsed JSON" in r
                            or "kind" in r for r in reasons), reasons)

    def test_production_clock_and_boundary_entry(self):
        self.assertEqual(
            list(inspect.signature(h.require_allowed).parameters),
            ["action"])
        with self.assertRaises(h.HaltRefusal):
            h.require_allowed("fix_work")
        with self.assertRaises(h.HaltRefusal):
            h.require_allowed(["booking"])
        self.assertTrue(h.boundary_fix_work_allowed())
        allowed, reasons = evaluate(
            "booking", self.lifted(),
            datetime(2026, 12, 26, 10, 30))
        self.assertFalse(allowed)
        self.assertTrue(any("timezone-aware" in r for r in reasons))
        allowed, reasons = evaluate(["booking"], load(), NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("hard-coded action string" in r
                            for r in reasons))

    def test_literal_wrappers_and_no_test_evaluator_in_module(self):
        for action in sorted(h.SHIPPING_ACTIONS):
            name = "require_%s_allowed" % action
            fn = getattr(h, name)
            self.assertIn('require_allowed("%s")' % action,
                          inspect.getsource(fn))
        with open(os.path.join(os.path.dirname(__file__), "..",
                               "halt_gate.py"),
                  encoding="utf-8") as handle:
            source = handle.read()
        self.assertNotIn("evaluate_for_tests", source)
        self.assertNotIn("--now", source)

    def test_evidence_symlink_outside_roots_refuses(self):
        record = self.lifted()
        outside = "/etc/hostname"
        with open(outside, "rb") as handle:
            data = handle.read()
        link = os.path.join(self.artefacts.dir, "link.json")
        os.symlink(outside, link)
        self.artefacts.paths.append(link)
        proof = dict(record["halt_flag_proof"])
        proof["artefact_path"] = link
        proof["artefact_sha256"] = hashlib.sha256(data).hexdigest()
        record["halt_flag_proof"] = proof
        allowed, reasons = evaluate("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("outside allowed evidence roots" in r
                            for r in reasons), reasons)

    def test_manifest_companion_exception_and_recount(self):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "gate_modules_manifest.json")
        with open(path, encoding="utf-8") as handle:
            manifest = json.load(handle)
        self.assertEqual(len(manifest["modules"]), 51)
        self.assertEqual(len(manifest["import_closure"]), 344)
        self.assertEqual(
            len(set(manifest["modules"])
                | set(manifest["import_closure"])), 395)
        self.assertIn("halt_gate.py", manifest["import_closure"])
        self.assertIn("halt_record.json",
                      manifest["import_closure"])
        self.assertTrue(manifest["import_closure_why"].startswith(
            "Every file above except the named companion "
            "exception halt_gate.py and halt_record.json"))
        self.assertIn("halt_expected_binding.json is generated "
                      "by wiring", manifest["import_closure_why"])
        # Lane 2623 wiring: the checker is now imported inside
        # every shipping entry, so the companion exception wording
        # is replaced by the wiring truth.
        self.assertIn("Halt wiring (26 Dec 2026 lane 2623)",
                      manifest["import_closure_why"])
        self.assertIn("imported inside every shipping entry",
                      manifest["import_closure_why"])



class Lane319RepairTest(unittest.TestCase):
    def setUp(self):
        self.artefacts = Artefacts()
        self.addCleanup(self.artefacts.cleanup)

    def lifted(self):
        return lifted(self.artefacts)

    def generic(self, name, kind, subject, verdict):
        return self.artefacts.evidence(name, {
            "kind": kind, "subject": subject, "head": HEAD,
            "generation": GENERATION, "verdict": verdict,
            "summary": "Generic summary written by the packet "
                       "author alone.",
            "checks": [{"name": "content_checked",
                        "result": "pass"}]})

    def test_generic_self_authored_packet_refuses(self):
        record = self.lifted()
        for name, issue in record["eight_issues"].items():
            issue["proof"] = self.generic(
                "generic-issue-%s.json" % name, "issue_proof",
                name, "closed_proven")
        allowed, reasons = evaluate("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("pinned checks" in r for r in reasons),
                        reasons)
        record = self.lifted()
        record["matrix_binding"] = self.artefacts.proof(
            "matrix-no-cross.json", "matrix_binding",
            "directive_matrix", "proven_or_ruled",
            {"rows": {name: {"status": "proven"}
                      for name in h.MATRIX_ROWS}})
        allowed, reasons = evaluate("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("cross-bound" in r for r in reasons),
                        reasons)
        record = self.lifted()
        record["cron_audit_decision"]["evidence"] = self.generic(
            "generic-cron.json", "cron_audit", "cron_audit",
            "recorded")
        allowed, reasons = evaluate("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("pinned checks" in r
                            or "job_states" in r for r in reasons),
                        reasons)

    def test_allowed_reason_claim_narrowed(self):
        allowed, reasons = evaluate(
            "booking", self.lifted(), LIFT_NOW)
        self.assertTrue(allowed, reasons)
        self.assertIn("record integrity and consistency only",
                      reasons[0])
        self.assertIn("not verified by this checker", reasons[0])
        self.assertNotIn("provenance-checked", reasons[0])
        self.assertNotIn("verified against artefact hashes",
                         reasons[0])

    def test_working_folder_binding_ignored_pinned_only(self):
        pinned = os.path.join(os.path.dirname(__file__), "..",
                              h.EXPECTED_BINDING_NAME)
        self.assertFalse(os.path.exists(pinned),
                         "binding record is wiring-generated, "
                         "never a repository file")
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(
                    folder, "board_generation.json"), "w",
                    encoding="utf-8") as handle:
                json.dump({"generation": "fake-generation"}, handle)
            with open(os.path.join(
                    folder, h.EXPECTED_BINDING_NAME), "w",
                    encoding="utf-8") as handle:
                json.dump({
                    "schema": h.EXPECTED_BINDING_SCHEMA,
                    "head": HEAD, "generation": "fake-generation",
                    "head_source": "merged_live_manifest",
                    "generation_source": "board_generation_record",
                    "head_record_sha256": "c" * 64,
                    "generation_record_sha256": "d" * 64,
                    "recorded_at_wat":
                        "2026-12-26T10:00:00+01:00"}, handle)
            old = os.getcwd()
            os.chdir(folder)
            try:
                self.assertIsNone(h._expected_binding())
            finally:
                os.chdir(old)
        with open(os.path.join(os.path.dirname(__file__), "..",
                               "halt_gate.py"),
                  encoding="utf-8") as handle:
            source = handle.read()
        self.assertNotIn("os.getcwd", source)
        self.assertNotIn("import subprocess", source)
        self.assertNotIn("import tempfile", source)
        self.assertNotIn('expanduser("~/workspace")', source)

    def test_pinned_binding_parser_full_head_and_sources(self):
        doc = {
            "schema": h.EXPECTED_BINDING_SCHEMA, "head": HEAD,
            "generation": GENERATION,
            "head_source": "sync_hash_proof",
            "generation_source": "board_generation_record",
            "head_record_sha256": "c" * 64,
            "generation_record_sha256": "d" * 64,
            "recorded_at_wat": "2026-12-26T10:00:00+01:00"}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "binding.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(doc, handle)
            self.assertEqual(
                h._read_expected_binding(path),
                {"head": HEAD, "generation": GENERATION})
            for mutate in (
                    lambda d: d.update(head=HEAD[:7]),
                    lambda d: d.update(head_source="working_folder"),
                    lambda d: d.update(
                        generation_source="caller_argument"),
                    lambda d: d.update(extra=True),
                    lambda d: d.update(
                        head_record_sha256="not-a-hash")):
                bad = dict(doc)
                mutate(bad)
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump(bad, handle)
                self.assertIsNone(h._read_expected_binding(path))
        record = self.lifted()
        record["lift_binding"]["head"] = HEAD[:7]
        allowed, reasons = evaluate("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("full expected current head" in r
                            or "lift_binding head is not a commit"
                            in r for r in reasons), reasons)

    def test_evidence_in_system_temp_refuses_outside_roots(self):
        record = self.lifted()
        payload = {
            "kind": "halt_flag_proof", "subject": "halt_flag",
            "head": HEAD, "generation": GENERATION,
            "verdict": "pass",
            "summary": "Structured proof content with pinned "
                       "named checks and cross-bound fields.",
            "checks": [{"name": check, "result": "pass"} for check
                       in sorted(h.KIND_REQUIRED_CHECKS[
                           "halt_flag_proof"])],
            "wired_entry_count": len(h.ENTRY_POINTS),
            "codes_booked_under_halt": 0,
            "canonical_record_sha256": h.CANONICAL_RECORD_SHA256}
        text = json.dumps(payload, sort_keys=True)
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False) as handle:
            handle.write(text)
            path = handle.name
        try:
            proof = dict(record["halt_flag_proof"])
            proof["artefact_path"] = path
            proof["artefact_sha256"] = hashlib.sha256(
                text.encode("utf-8")).hexdigest()
            record["halt_flag_proof"] = proof
            allowed, reasons = evaluate(
                "booking", record, LIFT_NOW)
            self.assertFalse(allowed)
            self.assertTrue(any(
                "outside allowed evidence roots" in r
                for r in reasons), reasons)
        finally:
            os.unlink(path)

    def test_active_true_short_circuits_evidence_and_binding(self):
        record = self.lifted()
        record["active"] = True
        record["halt_flag_proof"] = dict(record["halt_flag_proof"])
        record["halt_flag_proof"]["artefact_path"] = os.path.join(
            self.artefacts.dir, "missing-proof.json")
        allowed, reasons = evaluate("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertEqual(len(reasons), 1, reasons)
        self.assertIn("codes stay zero", reasons[0])
        original = h._expected_binding
        h._expected_binding = lambda: (_ for _ in ()).throw(
            AssertionError("binding read while halt active"))
        try:
            with self.assertRaises(h.HaltRefusal) as caught:
                h.require_allowed("booking")
        finally:
            h._expected_binding = original
        self.assertIn("shipping halt active",
                      caught.exception.reasons[0])

    def test_decision_source_id_and_exact_words_floor(self):
        record = self.lifted()
        record["lift"]["decision_source"] = self.artefacts.proof(
            "short-source.json", "decision_source", "lift",
            "recorded", {
                "source_kind": "chat_message", "source_id": "msg-1",
                "author": "Peter Archibong",
                "exact_words": "Lift the halt and ship.",
                "decided_at_wat": "2026-12-26T11:00:00+01:00"})
        allowed, reasons = evaluate("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("identifier shape" in r
                            for r in reasons), reasons)
        record = self.lifted()
        record["lift"]["exact_words"] = "Lift halt now."
        record["lift"]["decision_source"] = self.artefacts.decision(
            "short-words.json", "lift", "Lift halt now.",
            "2026-12-26T11:00:00+01:00")
        allowed, reasons = evaluate("booking", record, LIFT_NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("meaningful exact Peter words" in r
                            for r in reasons), reasons)


class Lane685JobAndEnvTest(unittest.TestCase):
    """Five shipping bodies call one exact job check; env refuses."""

    CLEAN = {"GOAT_SHA_GATE": "refuse"}

    def clean_env(self, extra=None):
        env = dict(os.environ)
        for name in h.FORBIDDEN_ENV:
            env.pop(name, None)
        env.update(self.CLEAN)
        env.update(extra or {})
        return mock.patch.dict(os.environ, env, clear=True)

    def test_five_shipping_jobs_each_refuse_named_while_halt_active(self):
        self.assertEqual(
            [job for job, _ in h.DISABLED_JOBS],
            list(h.SHIPPING_JOB_ACTIONS))
        with self.clean_env():
            for job_id in h.SHIPPING_JOB_ACTIONS:
                with self.assertRaises(h.HaltRefusal) as caught:
                    h.require_job_allowed(job_id)
                self.assertIn(job_id, caught.exception.reasons[0])
                self.assertIn("shipping halt active",
                              " ".join(caught.exception.reasons))

    def test_unknown_job_refuses_named(self):
        with self.clean_env():
            with self.assertRaises(h.HaltRefusal) as caught:
                h.require_job_allowed("daily-oracle-midday-refresh")
        self.assertIn("unknown shipping job",
                      caught.exception.reasons[0])

    def test_early_pass_body_shape_replay_refuses_before_book_deliver(self):
        calls = []

        def book_overnight():
            calls.append("book")

        def deliver_codes():
            calls.append("deliver")

        with self.clean_env():
            with self.assertRaises(h.HaltRefusal):
                h.require_job_allowed("daily-oracle-early-pass")
                book_overnight()
                deliver_codes()
        self.assertEqual(calls, [])

    def test_override_env_refuses_named_never_echoes_value(self):
        for name in h.FORBIDDEN_ENV:
            with self.clean_env({name: "secret-shaped-value"}):
                with self.assertRaises(h.HaltRefusal) as caught:
                    h.require_job_allowed("daily-oracle-pipeline")
            text = " ".join(caught.exception.reasons)
            self.assertIn(name, text)
            self.assertNotIn("secret-shaped-value", text)

    def test_gate_env_must_be_refuse_exactly(self):
        for value in (None, "", "warn", "off", "REFUSE", " refuse"):
            env = dict(os.environ)
            env.pop("GOAT_SHA_GATE", None)
            if value is not None:
                env["GOAT_SHA_GATE"] = value
            with mock.patch.dict(os.environ, env, clear=True):
                with self.assertRaises(h.HaltRefusal) as caught:
                    h.require_job_allowed("daily-oracle-prep")
            self.assertIn("GOAT_SHA_GATE=refuse",
                          " ".join(caught.exception.reasons))

    def test_cli_job_check_refuses_exit_two(self):
        import contextlib
        import io
        out = io.StringIO()
        with self.clean_env():
            with contextlib.redirect_stdout(out):
                code = h.main(["--job", "daily-oracle-early-pass"])
        self.assertEqual(code, 2)
        self.assertIn("HALT GATE REFUSED", out.getvalue())
        self.assertIn("daily-oracle-early-pass", out.getvalue())


if __name__ == "__main__":
    unittest.main()
