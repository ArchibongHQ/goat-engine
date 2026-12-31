"""Early board judge authority and xG join race regressions.

31 December 2026 early board: three fixtures, judge decided two,
one verdict unusable, minimum three decided not met, proof spin
booking off, xG join read a still-running prep as failed data.
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
import arbiter_core as core
import arbiter_judge as judge
import xg_join


def _packet():
    return {"packet_hash": "h", "prompt_version": "v1",
            "evidence_ids": ["ev-1"], "candidates": {}}


def _verdict(name):
    return {"verdict": name, "killed_premises": [],
            "unsupported_claims": [], "checker_confidence": 0.8,
            "reason": "packet evidence"}


class MixedFailureRetryTests(unittest.TestCase):
    def _run(self, outputs):
        rows = list(outputs)
        calls = []

        def checker(packet, feedback=None, route=None):
            calls.append(feedback)
            return rows.pop(0)

        result = core.run_factcheck(_packet(), checker)
        return result, calls

    def test_abstain_then_invalid_then_decided(self):
        result, calls = self._run([
            _verdict("abstain"), {"verdict": "maybe"},
            _verdict("B_stands")])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["output"]["verdict"], "B_stands")
        self.assertEqual(len(calls), 3)
        self.assertEqual(result["log"]["attempts"], 3)

    def test_invalid_then_abstain_then_decided(self):
        result, calls = self._run([
            {"verdict": "maybe"}, _verdict("abstain"),
            _verdict("A_stands")])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(calls), 3)

    def test_same_failure_twice_still_named_twice(self):
        result, calls = self._run([
            _verdict("abstain"), _verdict("abstain")])
        self.assertEqual(result["status"], "abstain_twice")
        self.assertEqual(len(calls), 2)


class ProductionAuthorityTests(unittest.TestCase):
    def _environ(self, **extra):
        environ = {
            "GOAT_JUDGE_ROUTE": "gemini_testing",
            "GOAT_JUDGE_GEMINI_CONNECTOR": "custom.gemini",
            judge.PROOF_SPIN_STATE_ENV: os.path.join(
                tempfile.mkdtemp(), "proof.json"),
        }
        environ.update(extra)
        return environ

    def test_default_is_production_booking_when_gates_pass(self):
        # Peter approved production authority 30 Dec 2026.
        # Registry exact values govern, no operator fields.
        checker = judge.default_judge_checker(self._environ())
        self.assertIs(checker.proof_spin_only, False)
        self.assertIs(checker.production_authority, True)
        self.assertIs(checker.booking_allowed, True)

    def test_operator_scope_cannot_change_registry_authority(self):
        checker = judge.default_judge_checker(self._environ(
            GOAT_JUDGE_AUTHORITY_SCOPE="production"))
        result = {"booking_allowed": True, "withheld": False,
                  "summary": {"judge_present_class_census": {
                      "schema": "arbiter-judge-present-class-census-v2",
                      "present_classes": [],
                      "distinct_decided_fixtures": 0,
                      "model_decided": 0, "minimum_three_met": False,
                      "degraded": 0, "uncovered_names": [],
                      "gap_class": "no_present_classes",
                      "ruling_coverable": False,
                      "non_audit_present_class_proof_met": False}}}
        self.assertFalse(judge.enforce_booking_authority(
            result, checker))
        self.assertIs(result["booking_allowed"], True)
        self.assertEqual(
            result["judge_booking_authority"]["authority_scope"],
            "production_booking_when_gates_pass")

    def test_complete_production_fields_allow_booking(self):
        checker = judge.default_judge_checker(self._environ(
            GOAT_JUDGE_AUTHORITY_SCOPE="production",
            GOAT_JUDGE_AUTHORISED_BY="Peter Archibong",
            GOAT_JUDGE_AUTHORISED_ON="2026-12-30",
            GOAT_JUDGE_APPROVAL_REFERENCE="Peter approval test"))
        self.assertIs(checker.booking_allowed, True)
        self.assertIs(checker.proof_spin_only, False)
        result = {"booking_allowed": True, "withheld": False,
                  "summary": {"judge_present_class_census": {
                      "schema": "arbiter-judge-present-class-census-v2",
                      "present_classes": [],
                      "distinct_decided_fixtures": 0,
                      "model_decided": 0, "minimum_three_met": False,
                      "degraded": 0, "uncovered_names": [],
                      "gap_class": "no_present_classes",
                      "ruling_coverable": False,
                      "non_audit_present_class_proof_met": False}}}
        self.assertFalse(judge.enforce_booking_authority(
            result, checker))
        self.assertIs(result["booking_allowed"], True)
        self.assertEqual(
            result["judge_booking_authority"]["authority_scope"],
            "production_booking_when_gates_pass")


class XgJoinWaitTests(unittest.TestCase):
    def test_join_waits_for_started_prep_to_finish(self):
        with tempfile.TemporaryDirectory() as run_dir:
            date = "2026-12-31"
            manifest = {"run_date": date, "status": "started"}
            with open(os.path.join(
                    run_dir, "xg_prep_%s.json" % date), "w") as f:
                json.dump(manifest, f)
            with open(os.path.join(run_dir, "verdicts.json"),
                      "w") as f:
                json.dump([], f)

            def finish():
                time.sleep(0.3)
                manifest["status"] = "ok"
                with open(os.path.join(
                        run_dir, "xg_prep_%s.json" % date),
                        "w") as f:
                    json.dump(manifest, f)
                with open(os.path.join(
                        run_dir, "xg_rows_%s.json" % date),
                        "w") as f:
                    json.dump({"rows": []}, f)

            threading.Thread(target=finish).start()
            code, report = xg_join.run(
                run_dir, date, wait_seconds=5)
            self.assertEqual(report["freshness"]["manifest_status"],
                             "ok")
            self.assertNotIn(
                "prep status 'started' is not fresh data "
                "(expected ok/partial)",
                report["freshness"]["failures"])


if __name__ == "__main__":
    unittest.main()


class ReviewBlockRegressionTests(unittest.TestCase):
    def test_wait_bound_clamps_non_finite_and_huge(self):
        self.assertEqual(xg_join._bounded_wait_seconds(
            float("inf")), 1200.0)
        self.assertEqual(xg_join._bounded_wait_seconds(
            10 ** 9), xg_join.MAX_WAIT_SECONDS)
        self.assertEqual(xg_join._bounded_wait_seconds(-5), 0.0)

    def test_production_missing_connector_booking_off(self):
        environ = {
            "GOAT_JUDGE_ROUTE": "gemini_testing",
            "GOAT_JUDGE_AUTHORITY_SCOPE": "production",
            "GOAT_JUDGE_AUTHORISED_BY": "Peter Archibong",
            "GOAT_JUDGE_AUTHORISED_ON": "2026-12-30",
            "GOAT_JUDGE_APPROVAL_REFERENCE": "approval",
        }
        checker = judge.default_judge_checker(environ)
        self.assertIs(checker.booking_allowed, False)
        result = {"booking_allowed": True, "withheld": False,
                  "summary": {"judge_present_class_census": {
                      "schema": "arbiter-judge-present-class-census-v2",
                      "present_classes": [],
                      "distinct_decided_fixtures": 0,
                      "model_decided": 0, "minimum_three_met": False,
                      "degraded": 0, "uncovered_names": [],
                      "gap_class": "no_present_classes",
                      "ruling_coverable": False,
                      "non_audit_present_class_proof_met": False}}}
        self.assertTrue(judge.enforce_booking_authority(
            result, checker))
        self.assertIs(result["booking_allowed"], False)

    def test_operator_wrong_authoriser_cannot_widen_or_narrow(self):
        environ = {
            "GOAT_JUDGE_ROUTE": "gemini_testing",
            "GOAT_JUDGE_GEMINI_CONNECTOR": "custom.gemini",
            "GOAT_JUDGE_AUTHORITY_SCOPE": "production",
            "GOAT_JUDGE_AUTHORISED_BY": "Someone Else",
            "GOAT_JUDGE_AUTHORISED_ON": "2026-12-30",
            "GOAT_JUDGE_APPROVAL_REFERENCE": "approval",
        }
        checker = judge.default_judge_checker(environ)
        # Registry exact Peter authority governs. Operator
        # environment fields are ignored, never authority.
        self.assertIs(checker.booking_allowed, True)
        self.assertEqual(checker.gate_fields["by"],
                         "Peter Archibong")


class EnforceIncompleteProductionTests(unittest.TestCase):
    def test_forged_production_flags_without_fields_denied(self):
        class Checker:
            gate_scope = "production_booking_when_gates_pass"
            booking_allowed = True
            proof_spin_only = False
            production_authority = True
            gate_fields = {}
        result = {"booking_allowed": True, "withheld": False,
                  "summary": {"judge_present_class_census": {
                      "schema": "arbiter-judge-present-class-census-v2",
                      "present_classes": [],
                      "distinct_decided_fixtures": 0,
                      "model_decided": 0, "minimum_three_met": False,
                      "degraded": 0, "uncovered_names": [],
                      "gap_class": "no_present_classes",
                      "ruling_coverable": False,
                      "non_audit_present_class_proof_met": False}}}
        self.assertTrue(judge.enforce_booking_authority(
            result, Checker()))
        self.assertIs(result["booking_allowed"], False)
        self.assertIs(result["withheld"], True)

    def test_production_scope_empty_fields_forces_booking_off(self):
        class Checker:
            gate_scope = "production"
            booking_allowed = True
            proof_spin_only = False
            gate_fields = {}
        result = {"booking_allowed": True, "withheld": False,
                  "summary": {"judge_present_class_census": {
                      "schema": "arbiter-judge-present-class-census-v2",
                      "present_classes": [],
                      "distinct_decided_fixtures": 0,
                      "model_decided": 0, "minimum_three_met": False,
                      "degraded": 0, "uncovered_names": [],
                      "gap_class": "no_present_classes",
                      "ruling_coverable": False,
                      "non_audit_present_class_proof_met": False}}}
        self.assertTrue(judge.enforce_booking_authority(
            result, Checker()))
        self.assertIs(result["booking_allowed"], False)
        self.assertIs(result["withheld"], True)
