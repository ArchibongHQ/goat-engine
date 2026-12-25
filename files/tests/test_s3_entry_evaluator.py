"""Fixture tests for the S3 entry evaluator, lane 687.

One synthetic baseline bundle is built in memory. Seventeen stop
shapes mutate one named thing each: seven S3V3 shapes from lane 561
and ten lane 549 shapes. Robustness cases sit beside the seventeen
and never join the count. Every pure call passes the test allowance
for the synthetic bundle. No fixture file is written by the builder.
"""

import ast
import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import s3_entry_evaluator as evaluator

P = "a" * 40
TREE = "b" * 40
FILED = "2026-12-25T20:00:00+01:00"
SIGNED = "2026-12-25T20:05:00+01:00"

D06_REGISTRY = [
    ("d06_uncovered_non_audit_ruled",
     "rows/D06/ruling/d06_ruling/uncovered_classes"),
    ("d06_ruling_scope_unattested",
     "rows/D06/ruling/d06_ruling/scope_matches_gap_class_attested"),
    ("d06_required_evidence_missing", "rows/D06/evidence"),
    ("d06_proven_narrow_without_audit_live",
     "rows/D06/d06_extension/display_mark"),
    ("d06_expiry_event_missing", "rows/D06/ruling/expiry_event"),
    ("d06_ruling_presented_under_failed_hard_gate",
     "rows/D06/ruling/recorded_at_wat"),
    ("d06_overall_words_mismatch", "rows/D06/d06_extension/overall_words"),
    ("d06_b3_note_missing", "rows/D06/d06_extension/overall_words"),
    ("d06_seed_manipulation", "rows/D06/evidence/D06-E10"),
]
REUSED = [
    "traceability_offered_as_proof", "missing_field",
    "field_value_mismatch", "counts_mismatch",
    "status_moved_without_evidence", "disposition_mismatch",
    "expiry_incomplete",
]
D06_CASE_IDS = [
    "D06-C0", "D06-01a", "D06-01b", "D06-02", "D06-03a", "D06-03b",
    "D06-04", "D06-05", "D06-06", "D06-07a", "D06-07b", "D06-07c",
    "D06-08", "D06-09", "D06-10", "D06-11", "D06-12",
]


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=False, allow_nan=False) + "\n"
            ).encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sign(record):
    probe = copy.deepcopy(record)
    probe.pop("record_hash", None)
    for sig in probe["sections"]["E14"]["signatures"]:
        sig["signed_hash"] = None
    digest = sha(canonical(probe))
    record["record_hash"] = digest
    for sig in record["sections"]["E14"]["signatures"]:
        sig["signed_hash"] = digest
    return record


def registry():
    rows = [{"code": c, "field_path": p} for c, p in D06_REGISTRY]
    rows += [{"code": c, "field_path": "rows/D06/" + c} for c in REUSED]
    rows += [
        {"code": "schema_version_unsupported_for_decision",
         "field_path": "schema_version"},
        {"code": "field_type_invalid", "field_path": "field_path"},
        {"code": "contradictory_evidence_fail", "field_path": "evidence"},
        {"code": "attestation_missing", "field_path": "attestation"},
    ]
    return rows


def generic_cases():
    codes = [c for c, _ in D06_REGISTRY] + REUSED
    cases = [{"id": "G-CLEAN", "kind": "clean", "expected_codes": []}]
    for n in range(1, 53):
        kind = "refusal"
        expected = [codes[n % len(codes)]]
        if n in (38, 46):
            kind = "no_move"
            expected = ["contradictory_evidence_fail" if n == 38
                        else "attestation_missing"]
        if n == 51:
            expected = ["schema_version_unsupported_for_decision"]
        if n == 52:
            expected = ["field_type_invalid"]
        cases.append({"id": "G%02d" % n, "kind": kind,
                      "expected_codes": expected})
    return cases


def d06_cases():
    anchors = {
        "D06-06": ["d06_proven_narrow_without_audit_live",
                   "status_moved_without_evidence",
                   "disposition_mismatch"],
        "D06-11": ["d06_b3_note_missing"],
        "D06-12": ["field_value_mismatch", "d06_seed_manipulation"],
    }
    cases = []
    for i, cid in enumerate(D06_CASE_IDS):
        if cid == "D06-C0":
            cases.append({"id": cid, "kind": "clean", "expected_codes": []})
        elif cid == "D06-07a":
            cases.append({"id": cid, "kind": "no_move",
                          "expected_codes": ["expiry_incomplete"]})
        else:
            expected = anchors.get(
                cid, [D06_REGISTRY[i % len(D06_REGISTRY)][0]])
            cases.append({"id": cid, "kind": "refusal",
                          "expected_codes": expected})
    return cases


def baseline():
    evidence = {}
    source_lines = []
    for lane in (546, 539, 532, 525, 543):
        data = ("synthetic lane %d packet\n" % lane).encode()
        evidence["lane%d" % lane] = data
        source_lines.append({"lane": lane, "sha256": sha(data)})
    for name in ("grep_output", "range_diff", "merge_claim",
                 "live_sync_proof", "origin_readback"):
        evidence[name] = ("synthetic %s\n" % name).encode()
    chain_names = ["grading", "health", "market", "S1", "S7", "S4"]
    chain = []
    graph = {P: []}
    parent = P
    for i, name in enumerate(chain_names):
        commit = ("%x" % (i + 1)) * 40
        chain.append({"name": name, "merge_commit": commit})
        graph[parent] = [commit]
        graph[commit] = []
        parent = commit
    manifest_names = ["module_%02d.py" % i for i in range(51)]
    record = {
        "schema_name": "s3-entry-record-2",
        "record_id": "synthetic-entry-1",
        "record_hash": None,
        "printed_verdict": "entry complete",
        "sections": {
            "E0": {
                "filed_at": FILED,
                "source_packets": source_lines,
                "slot_owner_role": "slot-owner",
                "independent_reviewer_role": "reviewer",
                "security_reviewer_role": "security",
                "controls_order": chain_names + ["S3"],
                "superseded_record_sha256": None,
                "no_earlier_record_statement":
                    "No earlier entry record exists in the slot folder.",
                "slot_folder_listing": ["synthetic-entry-1.json"],
            },
            "E1": {
                "predecessor_commit": P,
                "predecessor_tree": TREE,
                "predecessor_kind": "merged",
                "serial_chain": chain,
                "commit_graph": graph,
                "origin_readback_commit": P,
                "origin_readback_at": FILED,
                "live_sync_names": manifest_names,
                "manifest_names": manifest_names,
                "evidence_refs": ["origin_readback", "live_sync_proof"],
            },
            "E2": {
                "restacked_head": "c" * 40,
                "range_diff_sha256": sha(evidence["range_diff"]),
                "hunks": [{"id": "hunk-1", "naming": "predecessor context"}],
                "semantic_repairs": [
                    {"commit": "d" * 40, "tests": ["test_semantic"]}],
                "evidence_refs": ["range_diff"],
            },
            "E3": {
                "production_callers": ["caller-1"],
                "legacy_callers": [{
                    "id": "caller-1", "symbol": "check_matrix",
                    "caller": "files/booker.py",
                    "migration": "delete version 1 decision api"}],
                "test_callers": ["files/tests/test_legacy.py"],
                "grep_sha256": sha(evidence["grep_output"]),
                "deletion_decision": "delete check_matrix version 1",
                "widening_files": [],
                "evidence_refs": ["grep_output"],
            },
            "E4": {
                "pinned_constants": {
                    "run_folder": "daily-runs",
                    "binder_name": "matrix_binder.json",
                    "verdict_name": "matrix_verdict.json",
                    "decision_name": "matrix_decision.json"},
                "freeze_duty_owner": "slot-owner",
                "decision_copy_hash_check": "sha256 equality at freeze",
                "root_fields_added": [],
                "amendment_record_sha256": None,
            },
            "E5": {
                "allowed_set": [{
                    "root": "run_folder", "path": "evidence.json",
                    "rows": ["D03"]}],
                "refusal_code": "artefact_not_in_allowed_set",
                "self_evidence_ban": True,
                "early_refusal_code": "matrix_binder_early_unwired",
                "early_merge_sentence":
                    "Early booker refuses matrix_binder_early_unwired.",
            },
            "E6": {
                "bookers": [
                    {"name": name,
                     "expected_head_source": "executing head record",
                     "repository_root_source": "explicit repository root"}
                    for name in ("main", "early", "api", "feeling_lucky")],
                "feeling_lucky_statement":
                    "Feeling Lucky judges the same main binder through "
                    "the same composition.",
                "early_refusal_code": "matrix_binder_early_unwired",
            },
            "E7": {
                "extractor_registry_version": "matrix-extractor-registry-1",
                "non_json_artefacts": [],
                "json_artefacts": [{
                    "path": "evidence.json", "extractor_id": None,
                    "pointer": "/rows"}],
                "refusal_code": "extractor_unsupported",
            },
            "E8": {
                "inventory": [{
                    "path": "evidence.json", "byte_count": 1234,
                    "sha256": sha(b"synthetic evidence"), "depth": 7}],
                "byte_cap": 4936,
                "depth_cap": 28,
                "cap_multiple": 4,
                "cap_owner_role": "security",
                "oversize_code": "artefact_oversize",
                "overdeep_code": "artefact_overdeep",
                "robustness_cases_separate": True,
                "suite_count": 70,
            },
            "E9": {
                "policy_rows": [
                    {"row": "D06", "path": "proven_narrow",
                     "claim": "proven narrow bounded judge invocation"},
                    {"row": "D18", "path": "live_pending",
                     "claim": "live proof pending after lift"},
                    {"row": "D03", "path": "hard_gate", "claim": "hard"},
                    {"row": "D05", "path": "hard_gate", "claim": "hard"},
                    {"row": "D10", "path": "hard_gate", "claim": "hard"},
                    {"row": "D13", "path": "hard_gate", "claim": "hard"},
                    {"row": "D08", "path": "proven_narrow",
                     "claim": "proven narrow"},
                    {"row": "D17", "path": "proven_narrow",
                     "claim": "proven narrow"},
                    {"row": "D19", "path": "proven_narrow",
                     "claim": "proven narrow"},
                ],
                "plain_proven_d06_forbidden": True,
            },
            "E10": {
                "claim_sentences": [
                    "Booking gate wired: bad binder refused, lawful "
                    "binder passes, held board codes zero."],
                "merge_claim": "S3 booking gate wired, permanent pending.",
                "permanent_claim": "pending_first_live_board",
                "journal_stamp_field": "matrix_binder_sha256",
                "journal_refusal_code": "journal_stamp_missing",
            },
            "E11": {
                "table_sizes": {"row": 14, "evidence": 23, "ruling": 16,
                                "d06_extension": 4, "d06_ruling": 10},
                "expiry": {"expiry_event":
                           "first_generation_with_audit_due_row",
                           "expiry_wat": None,
                           "gap_named": "Peter named the event only"},
                "result_spelling": ["pass", "fail", "not_judged"],
                "attestation": {
                    "scope_matches_gap_class_attested": True,
                    "attester_role": "reviewer",
                    "creator_role": "slot-owner",
                    "binding_fields": [
                        "exact_text_sha256", "gap_class",
                        "uncovered_classes", "standard_applied",
                        "standard_set_aside"],
                    "binding_sha256": sha(b"synthetic binding"),
                    "copied_from": None,
                    "honest_limit":
                        "The validator cannot judge ruling prose scope."},
                "suite_count": 70,
                "binder_schema": "matrix-held-evidence-binder-3",
                "validator_schema": "matrix-binder-validator-3",
                "backward_refusal": {
                    "code": "schema_version_unsupported_for_decision",
                    "zero_counts": True, "empty_row_verdicts": True},
                "producer_items": [
                    {"item": "D06-E%02d" % i,
                     "artefact_field": "/evidence/%d" % i,
                     "judged_value": True} for i in range(1, 13)],
                "generic_code": "field_type_invalid",
                "d06_code_count": 9,
                "refreeze": {"supersedes_binder_sha256": None,
                             "edited_from_version2": False},
            },
            "E12": {"registry": registry()},
            "E13": {
                "generic_cases": generic_cases(),
                "d06_cases": d06_cases(),
                "counts": {"total": 70, "refusals": 65,
                           "no_move": 3, "clean": 2},
                "case51_expectation": "refusal",
                "builder_resigning_rule":
                    "Builder re-signs after mutation except hash "
                    "mismatch cases and case 51 schema fault.",
                "synthetic_fixture_labelled": True,
            },
            "E14": {
                "signatures": [
                    {"role": role, "signed_hash": None, "signed_at": SIGNED}
                    for role in ("slot-owner", "reviewer", "security")],
                "gate_line": "Manifest 396 at S3 and 397 at S2 recounted "
                             "by name. Rollback S2 first then S3.",
                "suite_count": 70,
            },
        },
    }
    sign(record)
    return {
        "synthetic": True,
        "context": {
            "judgement_time": "2026-12-25T20:10:00+01:00",
            "evaluator_role": "evaluator",
            "slot_owner_role": "slot-owner",
            "record_author_role": "slot-owner",
            "security_reviewer_role": "security",
        },
        "record": record,
        "evidence": evidence,
        "binder": None,
        "prior_binder": None,
        "superseded_records": [],
        "merge_claim": "S3 booking gate wired, permanent pending.",
    }


def judge(bundle, printed=None):
    if printed is not None:
        bundle["record"]["printed_verdict"] = printed
        sign(bundle["record"])
    return evaluator.evaluate_s3_entry(bundle, allow_synthetic=True)


def codes(result, section=None):
    return [f["code"] for f in result["findings"]
            if section is None or f["section"] == section]


def shapes(result):
    return [f["shape_id"] for f in result["findings"] if f["shape_id"]]


class BaselineTests(unittest.TestCase):
    def test_baseline_complete_grants_nothing(self):
        result = judge(baseline())
        self.assertEqual(result["derived_verdict"], "entry complete")
        self.assertEqual(result["findings"], [])
        self.assertEqual(len(result["steps"]), 9)
        for field in ("grants_merge", "halt_lift", "peter_ruling",
                      "ship_permission", "controls_wired"):
            self.assertIs(result[field], False)
        self.assertIn("entry complete", evaluator.render_verdict(result))
        self.assertIn("no merge", evaluator.render_verdict(result))

    def test_synthetic_refused_without_allowance(self):
        result = evaluator.evaluate_s3_entry(baseline())
        self.assertEqual(result["outcome"], "refusal")
        self.assertIsNone(result["derived_verdict"])
        self.assertEqual(evaluator.exit_code_for(result), 2)

    def test_exit_codes(self):
        self.assertEqual(evaluator.exit_code_for(judge(baseline())), 0)
        bundle = baseline()
        bundle["record"]["sections"]["E7"]["refusal_code"] = "wrong"
        self.assertEqual(
            evaluator.exit_code_for(judge(bundle, "entry stopped")), 1)


class S3V3ShapeTests(unittest.TestCase):
    def test_01_old_template_stopped_and_void_arm(self):
        bundle = baseline()
        bundle["record"]["schema_name"] = "s3-entry-record-1"
        bundle["record"]["sections"]["E0"]["source_packets"] = [
            r for r in bundle["record"]["sections"]["E0"]["source_packets"]
            if r["lane"] != 543]
        bundle["record"]["sections"]["E11"]["suite_count"] = 68
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("S3V3-01", shapes(result))
        bundle["context"]["detection"] = {
            "change_at": "2026-12-25T20:20:00+01:00",
            "voiding_change": "schema correction to version 3",
            "superseding_record_id": "synthetic-entry-2",
            "work_on_void": ["draft S3 code"]}
        result = judge(bundle, "entry void")
        self.assertEqual(result["derived_verdict"], "entry void")
        self.assertEqual(result["void_state"]["work_on_void"],
                         ["draft S3 code"])

    def test_02_version2_binder_both_arms(self):
        bundle = baseline()
        bundle["binder"] = {"schema_version":
                            "matrix-held-evidence-binder-2"}
        result = judge(bundle)
        self.assertEqual(result["derived_verdict"], "entry complete")
        self.assertEqual(result["binder_verdict"]["code"],
                         "schema_version_unsupported_for_decision")
        self.assertEqual(result["binder_verdict"]["counts"], {})
        self.assertEqual(result["binder_verdict"]["row_verdicts"], [])
        bundle["record"]["sections"]["E13"]["case51_expectation"] = \
            "clean_hashes_pass"
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("S3V3-02", shapes(result))

    def test_03_edited_binder_stopped(self):
        bundle = baseline()
        bundle["binder"] = {"schema_version":
                            "matrix-held-evidence-binder-3",
                            "supersedes_binder_sha256": None,
                            "edited_from_version2": True}
        bundle["record"]["sections"]["E11"]["refreeze"][
            "edited_from_version2"] = True
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("S3V3-03", shapes(result))
        self.assertIsNone(result["binder_verdict"]["code"])

    def test_04_predicate_on_wire(self):
        bundle = baseline()
        bundle["record"]["sections"]["E11"]["producer_items"][0][
            "judged_value"] = {"predicate": "at_least", "value": 1}
        bundle["binder"] = {"schema_version":
                            "matrix-held-evidence-binder-3",
                            "items": [{"item": "D06-E01",
                                       "judged_value":
                                       {"predicate": "at_least"}}]}
        result = judge(bundle, "entry stopped")
        self.assertIn("S3V3-04", shapes(result))
        self.assertEqual(result["binder_verdict"]["item_code"],
                         "field_value_mismatch")

    def test_05_registry_missing_generic_and_mirror(self):
        for missing in ("field_type_invalid",
                        "schema_version_unsupported_for_decision"):
            bundle = baseline()
            reg = bundle["record"]["sections"]["E12"]["registry"]
            bundle["record"]["sections"]["E12"]["registry"] = [
                r for r in reg if r["code"] != missing]
            result = judge(bundle, "entry stopped")
            self.assertEqual(result["derived_verdict"], "entry stopped")
            self.assertIn("S3V3-05", shapes(result))
            self.assertIn(missing, json.dumps(result["findings"]))

    def test_06_silent_replacement(self):
        bundle = baseline()
        bundle["record"]["sections"]["E0"]["slot_folder_listing"] = [
            "synthetic-entry-0.json", "synthetic-entry-1.json"]
        result = judge(bundle, "entry stopped")
        self.assertIn("S3V3-06", shapes(result))
        self.assertIn("E0", [f["section"] for f in result["findings"]])
        self.assertIn("E14", [f["section"] for f in result["findings"]])

    def test_07_copied_attestation(self):
        bundle = baseline()
        bundle["record"]["sections"]["E11"]["attestation"][
            "copied_from"] = "version-2-draft"
        bundle["binder"] = {"schema_version":
                            "matrix-held-evidence-binder-3",
                            "attestation": {"copied_from": "version-2-draft",
                                            "scope_matches_gap_class_attested":
                                            False}}
        result = judge(bundle, "entry stopped")
        self.assertIn("S3V3-07", shapes(result))
        self.assertEqual(result["binder_verdict"]["code"],
                         "d06_ruling_scope_unattested")


class Lane549ShapeTests(unittest.TestCase):
    def stopped(self, bundle, section):
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertTrue(codes(result, section), result["findings"])
        return result

    def test_candidate_predecessor(self):
        bundle = baseline()
        bundle["record"]["sections"]["E1"]["predecessor_kind"] = "candidate"
        self.stopped(bundle, "E1")

    def test_unnamed_hunk(self):
        bundle = baseline()
        bundle["record"]["sections"]["E2"]["hunks"][0]["naming"] = ""
        self.stopped(bundle, "E2")

    def test_unmigrated_legacy_caller(self):
        bundle = baseline()
        bundle["record"]["sections"]["E3"]["production_callers"].append(
            "caller-2")
        self.stopped(bundle, "E3")

    def test_folder_allowed_set(self):
        bundle = baseline()
        bundle["record"]["sections"]["E5"]["allowed_set"] = [
            {"root": "run_folder", "path": "*", "rows": ["D03"]}]
        self.stopped(bundle, "E5")

    def test_binder_derived_feeling_head(self):
        bundle = baseline()
        for row in bundle["record"]["sections"]["E6"]["bookers"]:
            if row["name"] == "feeling_lucky":
                row["expected_head_source"] = "binder derived head"
        self.stopped(bundle, "E6")

    def test_round_number_cap(self):
        bundle = baseline()
        bundle["record"]["sections"]["E8"]["byte_cap"] = 5000
        self.stopped(bundle, "E8")

    def test_plain_proven_d06(self):
        bundle = baseline()
        for row in bundle["record"]["sections"]["E9"]["policy_rows"]:
            if row["row"] == "D06":
                row["path"] = "proven"
                row["claim"] = "plain proven"
        self.stopped(bundle, "E9")

    def test_permanent_claim_at_merge(self):
        bundle = baseline()
        bundle["record"]["sections"]["E10"]["permanent_claim"] = \
            "permanent_at_merge"
        self.stopped(bundle, "E10")

    def test_wrong_identifiers_and_68_arm(self):
        bundle = baseline()
        cases = bundle["record"]["sections"]["E13"]["d06_cases"]
        cases[-1] = dict(cases[-2])
        self.stopped(bundle, "E13")
        bundle = baseline()
        bundle["record"]["sections"]["E13"]["counts"]["total"] = 68
        result = self.stopped(bundle, "E13")
        self.assertIn("68", json.dumps(result["findings"]))

    def test_predecessor_moving_void_and_stopped_arms(self):
        bundle = baseline()
        bundle["record"]["sections"]["E1"]["origin_readback_commit"] = \
            "e" * 40
        bundle["context"]["detection"] = {
            "change_at": "2026-12-25T20:20:00+01:00",
            "voiding_change": "predecessor moved after signatures",
            "superseding_record_id": "synthetic-entry-2",
            "work_on_void": ["S3 draft"]}
        result = judge(bundle, "entry void")
        self.assertEqual(result["derived_verdict"], "entry void")
        bundle["context"]["detection"]["change_at"] = \
            "2026-12-25T20:01:00+01:00"
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")


class RobustnessTests(unittest.TestCase):
    def test_missing_evidence_blocks_dependents(self):
        bundle = baseline()
        del bundle["evidence"]["origin_readback"]
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("missing_evidence", codes(result, "E1"))
        blocked = [s for s in result["sections"]
                   if s["status"] == "blocked"]
        self.assertTrue(blocked)
        self.assertTrue(all(s["blocked_by"] for s in blocked))

    def test_missing_and_unparseable_record_refuse(self):
        bundle = baseline()
        bundle["record"] = None
        result = judge(bundle)
        self.assertEqual(result["outcome"], "refusal")
        bundle = baseline()
        bundle["record_bytes"] = b"{not json"
        del bundle["record"]
        result = judge(bundle)
        self.assertEqual(result["outcome"], "refusal")
        self.assertEqual(evaluator.exit_code_for(result), 2)

    def test_parseable_schema_fault_never_refuses(self):
        bundle = baseline()
        bundle["record"]["sections"]["E7"]["surprise"] = 1
        bundle["record"]["sections"]["E4"]["freeze_duty_owner"] = None
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["outcome"], "judged")
        self.assertIn("unknown_field", codes(result))
        self.assertIn("forbidden_null", codes(result))

    def test_moved_byte_voids_judgement(self):
        bundle = baseline()
        bundle["input_hashes_before"] = {"entry_record": "a" * 64}
        bundle["input_hashes_after"] = {"entry_record": "b" * 64}
        result = judge(bundle)
        self.assertEqual(result["outcome"], "refusal")
        self.assertIn("entry_record", json.dumps(result["errors"]))
        self.assertIsNone(result["derived_verdict"])

    def test_duplicate_keys_refused(self):
        bundle = baseline()
        bundle["record_bytes"] = b'{"schema_name":"x","schema_name":"y"}'
        del bundle["record"]
        self.assertEqual(judge(bundle)["outcome"], "refusal")

    def test_bad_timestamp_and_short_commit(self):
        bundle = baseline()
        bundle["record"]["sections"]["E0"]["filed_at"] = \
            "2026-12-25T20:00:00"
        bundle["record"]["sections"]["E1"]["predecessor_commit"] = "abc"
        result = judge(bundle, "entry stopped")
        self.assertIn("bad_timestamp", codes(result))
        self.assertIn("bad_commit", codes(result))

    def test_copied_hash_beside_differing_bytes(self):
        bundle = baseline()
        bundle["evidence"]["lane543"] = b"different bytes\n"
        result = judge(bundle, "entry stopped")
        self.assertIn("hash_mismatch", codes(result, "E0"))

    def test_historical_68_lawful_stale_68_stops(self):
        bundle = baseline()
        bundle["record"]["sections"]["E8"]["history"] = \
            "68 was the superseded count, corrected to 70."
        self.assertEqual(judge(bundle, "entry complete")["derived_verdict"],
                         "entry complete")
        bundle = baseline()
        bundle["record"]["sections"]["E14"]["suite_count"] = 68
        result = judge(bundle, "entry stopped")
        self.assertIn("stale_count_68", codes(result, "E14"))

    def test_detection_unproven_stopped_never_void(self):
        bundle = baseline()
        bundle["record"]["sections"]["E7"]["refusal_code"] = "wrong"
        bundle["context"]["detection"] = {"voiding_change": "unknown time"}
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("detection_point_unproven", codes(result))

    def test_printed_complete_beside_stopped(self):
        bundle = baseline()
        bundle["record"]["sections"]["E7"]["refusal_code"] = "wrong"
        result = judge(bundle)  # printed stays entry complete
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("printed_verdict_mismatch", codes(result, "E14"))

    def test_owner_equal_evaluator_blocks_sections(self):
        bundle = baseline()
        bundle["context"]["evaluator_role"] = "slot-owner"
        result = judge(bundle, "entry stopped")
        self.assertIn("owner_equal_evaluator", codes(result))
        self.assertTrue(all(s["status"] == "blocked"
                            for s in result["sections"]
                            if s["section"] != "E0"))

    def test_eighteenth_unnamed_shape(self):
        bundle = baseline()
        bundle["record"]["sections"]["E4"]["pinned_constants"][
            "binder_name"] = "other.json"
        result = judge(bundle, "entry stopped")
        unnamed = [f for f in result["findings"] if f["shape_id"] is None]
        self.assertTrue(unnamed)
        self.assertTrue(result["unnamed_shape"])

    def test_import_boundary_and_manifest(self):
        source = Path(evaluator.__file__).read_text()
        tree = ast.parse(source)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertLessEqual(
            imported,
            {"hashlib", "json", "re", "sys", "copy", "datetime",
             "pathlib", "math"})
        self.assertNotIn("os.environ", source)
        self.assertNotIn("getenv", source)
        manifest = json.loads(
            (Path(evaluator.__file__).parent /
             "gate_modules_manifest.json").read_text())
        names = set(manifest["modules"]) | set(manifest["import_closure"])
        self.assertEqual(len(manifest["modules"]), 51)
        self.assertEqual(len(manifest["import_closure"]), 341)
        self.assertEqual(len(names), 392)
        self.assertNotIn("s3_entry_evaluator.py", names)


class WrapperTests(unittest.TestCase):
    def write_bundle(self, root, bundle):
        artefacts = []
        record = copy.deepcopy(bundle["record"])
        record["record_id"] = "fixture-entry-1"
        record["sections"]["E0"]["slot_folder_listing"] = [
            "fixture-entry-1.json"]
        sign(record)
        files = {"entry_record": canonical(record)}
        files.update(bundle["evidence"])
        for aid, data in files.items():
            path = root / (aid + ".bin")
            path.write_bytes(data)
            artefacts.append({"id": aid, "path": path.name,
                              "sha256": sha(data),
                              "byte_count": len(data)})
        manifest = {"synthetic": False, "context": bundle["context"],
                    "artefacts": artefacts,
                    "merge_claim": bundle["merge_claim"]}
        manifest_path = root / "bundle.json"
        manifest_path.write_bytes(canonical(manifest))
        return manifest_path

    def test_wrapper_complete_and_refusals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self.write_bundle(root, baseline())
            output = root / "judgement.json"
            code = evaluator.main(
                ["--bundle", str(manifest), "--root", str(root),
                 "--output", str(output)])
            self.assertEqual(code, 0)
            result = json.loads(output.read_text())
            self.assertEqual(result["derived_verdict"], "entry complete")
            self.assertIs(result["grants_merge"], False)
            # Output equal to an input refuses.
            code = evaluator.main(
                ["--bundle", str(manifest), "--root", str(root),
                 "--output", str(root / "entry_record.bin")])
            self.assertEqual(code, 2)
            # Missing manifest refuses.
            code = evaluator.main(
                ["--bundle", str(root / "absent.json"),
                 "--root", str(root), "--output", str(output)])
            self.assertEqual(code, 2)

    def test_wrapper_path_escape_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = {"synthetic": False, "context": {},
                        "artefacts": [{"id": "entry_record",
                                       "path": "../outside.json",
                                       "sha256": "a" * 64,
                                       "byte_count": 1}]}
            path = root / "bundle.json"
            path.write_bytes(canonical(manifest))
            code = evaluator.main(
                ["--bundle", str(path), "--root", str(root),
                 "--output", str(root / "out.json")])
            self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
