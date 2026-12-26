"""Fixture tests for the S3 entry evaluator, lane 697.

The synthetic baseline record follows the lane 578 wire schema
whole: seventeen top fields, e0 to e14 closed objects, artefact_ref
triples recomputed from bundle bytes keyed by path, integer-only
numbers. Seventeen stop shapes mutate one named thing each.
Robustness cases beside them cover the lane 690 crash, omission,
and medium shapes. Every pure call passes the test allowance for
the synthetic bundle. No fixture file is written by the builder.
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
COMPLETE_LINE = (
    "Entry complete: every section E0 to E13 filled with its named "
    "evidence kind, no missing line, code may start on predecessor "
    "P as recorded. This line grants no merge, no live claim, no "
    "halt lift, and no Peter ruling.")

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
EXTRA_REGISTRY = [
    ("schema_version_unsupported_for_decision", "schema_version"),
    ("field_type_invalid", "exact_broken_field_path"),
    ("contradictory_evidence_fail", "evidence"),
    ("attestation_missing", "attestation"),
]
D06_CASE_IDS = [
    "D06-C0", "D06-01a", "D06-01b", "D06-02", "D06-03a", "D06-03b",
    "D06-04", "D06-05", "D06-06", "D06-07a", "D06-07b", "D06-07c",
    "D06-08", "D06-09", "D06-10", "D06-11", "D06-12",
]
GENERIC_IDS = ["generic-%02d" % n for n in range(1, 53)] + [
    "generic-clean-pass"]
BASE_STATUS = {"proven": 16, "proven_narrow": 2, "unproven": 2,
               "violated": 0}
BASE_DISPOSITION = {"proven": 16, "proven_narrow_rechecked": 2,
                    "ruled_for_board": 1,
                    "live_proof_pending_after_lift": 1, "blocking": 0}
FIELD_NAMES = {
    "row": ["row_id", "label_only", "label_is_directive",
            "directive_source", "status_before", "status_after",
            "clear_path", "evidence", "remainder", "ruling",
            "ship_disposition", "decision_reason", "d06_extension",
            "row_record_sha256"],
    "evidence": ["evidence_id", "source_kind", "required",
                 "required_for", "artefact_root", "artefact_path",
                 "artefact_sha256", "artefact_bytes", "generation_id",
                 "head_commit", "field_path", "extractor_id",
                 "observed_value", "observed_value_sha256",
                 "expected_rule", "expected_value",
                 "expected_value_sha256", "result",
                 "reviewer_attested", "captured_at_wat",
                 "producer_role", "reviewer_role", "canonicalisation"],
    "ruling": ["row_id", "exact_text", "exact_text_sha256",
               "recorded_at_wat", "decider", "scope", "expiry_wat",
               "expiry_event", "gap_named", "record_path",
               "record_file_sha256", "readback_verified",
               "related_narrowing_sha256", "pre_ruling_freeze",
               "adopted_narrowing", "d06_ruling"],
    "d06_extension": ["display_mark", "standard_applied",
                      "standard_set_aside", "overall_words"],
    "d06_ruling": ["gap_class", "uncovered_classes", "downside",
                   "downside_by_class", "what_ruling_does_not_do",
                   "proof_owed_after_expiry",
                   "scope_matches_gap_class_attested",
                   "scope_attested_by_role", "scope_attested_at_wat",
                   "scope_attestation_binding_sha256"],
}
REQUIRED_FOR = [
    ("D06-E01", "recheck", "status_move"),
    ("D06-E02", "held", "status_move"),
    ("D06-E03", "held", "status_move"),
    ("D06-E04", "live", "status_move"),
    ("D06-E05", "live", "proven_narrow"),
    ("D06-E06", "live", "proven_narrow"),
    ("D06-E07", "live", "proven_narrow"),
    ("D06-E08", "recheck", "proven_narrow"),
    ("D06-E09", "recheck", "proven_narrow"),
    ("D06-E10", "live", "status_move"),
    ("D06-E11", "live", "proven_narrow"),
    ("D06-E12", "recheck", "status_move"),
]
CLEAR_PATHS = {}
for _rows, _path in (
        (("D03", "D05", "D10", "D13"), "held"),
        (("D01", "D02", "D04", "D06", "D16", "D20"), "split"),
        (("D07", "D11", "D15", "D18"), "live"),
        (("D09", "D12", "D14"), "controls"),
        (("D08", "D17", "D19"), "proven_narrow_recheck")):
    for _row in _rows:
        CLEAR_PATHS[_row] = _path
for _n in range(1, 21):
    CLEAR_PATHS.setdefault("D%02d" % _n, "held")


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=False, allow_nan=False) + "\n"
            ).encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sign(record):
    probe = copy.deepcopy(record)
    probe.pop("record_hash", None)
    for sig in probe["e14"]["signatures"]:
        sig["signed_hash"] = None
    digest = sha(canonical(probe))
    record["record_hash"] = digest
    for sig in record["e14"]["signatures"]:
        sig["signed_hash"] = digest
    return record


def case_row(case_id, kind, expected):
    row = {"case_id": case_id, "kind": kind,
           "expected_code_set": sorted(expected),
           "derived_status": "proven",
           "derived_disposition": "proven",
           "status_counts": dict(BASE_STATUS),
           "disposition_counts": dict(BASE_DISPOSITION),
           "zero_counts": False, "empty_row_verdicts": False}
    if case_id == "generic-51":
        row.update({"derived_status": None, "derived_disposition": None,
                    "status_counts": None, "disposition_counts": None,
                    "zero_counts": True, "empty_row_verdicts": True})
    return row


def all_cases():
    codes = [c for c, _ in D06_REGISTRY + EXTRA_REGISTRY] + REUSED
    generic = []
    for n in range(1, 53):
        cid = "generic-%02d" % n
        kind, expected = "refusal", [codes[n % len(codes)]]
        if n == 38:
            kind, expected = "no_move", ["contradictory_evidence_fail"]
        elif n == 46:
            kind, expected = "no_move", ["attestation_missing"]
        elif n == 51:
            expected = ["schema_version_unsupported_for_decision"]
        elif n == 52:
            expected = ["field_type_invalid"]
        generic.append(case_row(cid, kind, expected))
    generic.append(case_row("generic-clean-pass", "clean_control", []))
    anchors = {
        "D06-06": ["d06_proven_narrow_without_audit_live",
                   "status_moved_without_evidence",
                   "disposition_mismatch"],
        "D06-11": ["d06_b3_note_missing"],
        "D06-12": ["field_value_mismatch", "d06_seed_manipulation"],
    }
    d06 = []
    for i, cid in enumerate(D06_CASE_IDS):
        if cid == "D06-C0":
            d06.append(case_row(cid, "clean_control", []))
        elif cid == "D06-07a":
            d06.append(case_row(cid, "no_move", ["expiry_incomplete"]))
        else:
            d06.append(case_row(cid, "refusal", anchors.get(
                cid, [D06_REGISTRY[i % len(D06_REGISTRY)][0]])))
    return generic, d06


def registry_entries(generic, d06):
    expected_by = {}
    for row in generic + d06:
        for code in row["expected_code_set"]:
            expected_by.setdefault(code, []).append(row["case_id"])
    entries = []
    for code, path in D06_REGISTRY + EXTRA_REGISTRY + [
            (c, "rows/D06/" + c) for c in REUSED]:
        entries.append({
            "code": code, "field_path": path,
            "expected_by_case_ids": sorted(expected_by.get(code, [])),
            "outside_case_reason": None, "caller_surface": None})
    entries.sort(key=lambda row: row["code"])
    return entries


def policy_rows():
    rows = []
    for n in range(1, 21):
        row_id = "D%02d" % n
        narrow = row_id in ("D06", "D08", "D17", "D19")
        rows.append({
            "row_id": row_id, "clear_path": CLEAR_PATHS[row_id],
            "proven_narrow": narrow,
            "proven_narrow_bound": (
                "judge invocation, class coverage, and degraded "
                "naming on one bound generation" if row_id == "D06"
                else "bounded narrow claim" if narrow else None),
            "hard_gate": row_id in ("D03", "D05", "D10", "D13"),
            "live_pending_after_lift": row_id == "D18",
            "plain_proven_forbidden": row_id == "D06",
            "pending_derives_blocking": row_id == "D06",
            "proof_artefact_sha256": (
                sha(b"synthetic D12 proof") if row_id == "D12"
                else None),
            "full_close_statement": (
                "This row does not close in full under this policy."
                if row_id in ("D09", "D14") else None),
        })
    return rows


def baseline():
    evidence = {}

    def put(path, data):
        evidence[path] = data
        return {"path": path, "sha256": sha(data),
                "byte_count": len(data)}

    source_packets = []
    for lane in (546, 539, 532, 525, 543):
        ref = put("packets/lane%d.md" % lane,
                  ("synthetic lane %d packet\n" % lane).encode())
        source_packets.append(dict({"lane_id": "lane%d" % lane}, **ref))
    listing_ref = put("evidence/slot_listing.txt",
                      b"synthetic-entry-1.json\n")
    chain_ids = ["grading", "health", "market", "s1", "s7_wiring", "s4"]
    chain = []
    graph = {}
    parent = None
    commits = []
    for i, slot in enumerate(chain_ids):
        commit = ("%x" % (i + 1)) * 40
        commits.append(commit)
        chain.append({
            "slot_id": slot, "merge_commit": commit,
            "merge_record": put(
                "evidence/merge_%s.txt" % slot,
                ("synthetic merge record %s\n" % slot).encode())})
        graph[commit] = [parent] if parent else []
        parent = commit
    graph[P] = [commits[-1]]
    push_ref = put("evidence/push_proof.txt", b"synthetic push proof\n")
    origin_ref = put("evidence/origin_readback.txt",
                     b"synthetic origin readback\n")
    live_ref = put("evidence/live_sync_proof.txt",
                   b"synthetic live sync proof\n")
    manifest_ref = put("evidence/manifest_at_p.txt",
                       b"synthetic manifest at P\n")
    modules = ["module_%02d.py" % i for i in range(51)]
    closure = ["closure_%03d.py" % i for i in range(341)]
    union = sorted(modules + closure)
    range_ref = put("evidence/range_diff.txt",
                    b"synthetic range diff with no hunks\n")
    grep_ref = put("evidence/grep_output.txt",
                   b"check_matrix files/booker.py:10 legacy caller\n")
    evidence_bytes = b"x" * 100
    evidence["evidence/evidence.json"] = evidence_bytes
    generic, d06 = all_cases()
    booker_paths = ["files/book_slips_api.py", "files/book_main_slips.py",
                    "files/book_early_slips.py",
                    "files/book_feeling_lucky.py"]
    bookers = []
    for i, path in enumerate(booker_paths):
        bookers.append({
            "booker_path": path,
            "call_site_today": {
                "path": path, "line_start": 10 + i, "line_end": 12 + i,
                "excerpt_sha256": sha(("excerpt %s" % path).encode()),
                "tree_blob_sha256": sha(("blob %s" % path).encode()),
                "passes_expected_head": True,
                "passes_repository_root": True},
            "expected_head_source": {
                "kind": "executing_checkout_head",
                "detail": "head of the executing checkout",
                "refusal_code": None},
            "repository_root_source": {
                "kind": "caller_supplied_explicit_root",
                "detail": "explicit root supplied by the caller",
                "refusal_code": None},
            "binder_scope": "early_refused" if i == 2 else "main",
            "same_main_binder_statement": (
                "Feeling Lucky judges the same main binder through "
                "the same composition, with no separate binder and "
                "no weaker reading." if i == 3 else None),
        })
    record = {
        "schema_name": "s3-entry-record-2",
        "e0": {
            "record_id": "synthetic-entry-1",
            "filed_at_wat": FILED,
            "slot_owner_role": "slot-owner",
            "record_author_role": "slot-owner",
            "independent_reviewer_role": "reviewer",
            "security_reviewer_role": "security",
            "source_packets": source_packets,
            "superseded_record_sha256": None,
            "no_earlier_record_statement":
                "No earlier entry record exists in the slot folder.",
            "slot_folder_listing": listing_ref,
            "work_done_on_superseded_record": [],
            "controls_order": [
                {"slot_id": slot, "state": "merged",
                 "stop_reason": None} for slot in chain_ids],
        },
        "e1": {
            "predecessor_commit": P,
            "predecessor_tree": TREE,
            "serial_chain": chain,
            "push_proof": push_ref,
            "origin_readback": {"value_commit": P, "read_at_wat": FILED,
                                "artefact": origin_ref},
            "live_sync_proof": {"artefact": live_ref,
                                "manifest_name_count": len(union),
                                "matched_name_count": len(union),
                                "drifted_names": []},
            "manifest_at_p": {"artefact": manifest_ref,
                              "module_names": sorted(modules),
                              "closure_names": sorted(closure),
                              "union_names": union,
                              "printed_count": len(union)},
            "evidence_kinds": ["merge_record",
                               "fresh_origin_readback",
                               "live_sync_hash_proof"],
        },
        "e2": {
            "isolated_branch_head_before": "c" * 40,
            "restacked_head": "d" * 40,
            "restack_method": "rebase_onto_predecessor",
            "range_diff": range_ref,
            "patch_differences": [],
            "history_statement":
                "Branch history was preserved by rebase onto P.",
        },
        "e3": {
            "grep_command": "grep -rn check_matrix files",
            "grep_output": grep_ref,
            "grep_searched_commit": P,
            "production_callers": [{
                "symbol": "check_matrix", "file_path": "files/booker.py",
                "line": 10, "purpose": "legacy matrix decision",
                "migration": "delete the version 1 decision api",
                "stop_reason": None}],
            "test_callers": [],
            "deletion_decision": {
                "deleted_api": "directive_matrix_version_1_decision_api",
                "deleted_in": "validator_commit",
                "module_command_line_purpose":
                    "diagnostic_binder_validator_only",
                "source_shape_test_name": "test_no_dual_authority",
                "dual_authority_kept": False},
            "legacy_tests_ported": [],
            "legacy_tests_not_ported": [],
            "diff_scope": {
                "production_files_touched": sorted([
                    "files/arbiter_producer.py", "files/booker.py",
                    "files/directive_matrix_gate.py",
                    "files/release_gates.py"]),
                "widening_files": []},
        },
        "e4": {
            "constants": {
                "binder": "directive_matrix_binder.json",
                "matrix_source": "directive_matrix_source.json",
                "decision_record_copy": "directive_decision_record.md",
                "prior_binder_copy":
                    "directive_matrix_binder.superseded.json"},
            "freeze_duty_owner_role": "slot-owner",
            "decision_copy_check": {
                "timing": "at_freeze",
                "copy_path": "directive_decision_record.md",
                "original_path": "records/directive_decision_record.md",
                "method": "sha256_equality"},
            "root_fields_added": False,
            "schema_amendment": {"kind": "none",
                                 "amendment_record_path": None,
                                 "amendment_record_sha256": None},
        },
        "e5": {
            "allowed_evidence": [
                {"root": "run_folder", "path": path,
                 "may_prove_rows": ["D03"]}
                for path in ("arbiter_record.json",
                             "board_generation.json",
                             "checklist_prebooking.json",
                             "slips.json")],
            "outside_set_refusal_code": "artefact_not_in_allowed_set",
            "self_evidence_ban_paths": [
                "directive_matrix_binder.json",
                "directive_matrix_source.json",
                "directive_decision_record.md",
                "directive_matrix_binder.superseded.json"],
            "early_refusal_code": "matrix_binder_early_unwired",
            "early_merge_sentence": {
                "state": "quoted",
                "sentence": "Early booking is blocked by design "
                            "after S3."},
            "blocking_rows": [],
        },
        "e6": {
            "bookers": bookers,
            "repository_evidence_without_root_refusal_code":
                "repository_root_missing",
        },
        "e7": {
            "registry_version": "matrix-extractor-registry-1",
            "non_json_extractors": [],
            "json_extractor_id": None,
            "json_field_grammar": "json_pointer",
            "unsupported_refusal_code": "extractor_unsupported",
            "owed_json_artefacts": [],
        },
        "e8": {
            "largest_lawful_artefact": {
                "path": "evidence/evidence.json",
                "byte_count": len(evidence_bytes),
                "sha256": sha(evidence_bytes)},
            "deepest_lawful_json": {
                "path": "evidence/evidence.json", "depth": 7,
                "byte_count": len(evidence_bytes),
                "sha256": sha(evidence_bytes)},
            "measured_from": {"kind": "predecessor", "commit": P,
                              "artefact": None},
            "byte_cap": 400,
            "depth_cap": 28,
            "headroom_numerator": 4,
            "headroom_denominator": 1,
            "failure_codes": {"oversize": "artefact_oversize",
                              "over_deep": "artefact_over_deep"},
            "robustness_cases": [{
                "case_id": "robust-oversize",
                "expected_code": "artefact_oversize",
                "field_path": "evidence"}],
        },
        "e9": {
            "policy_bound_commit": P,
            "d06_widening": {"state": "accepted",
                             "fallback_statement": None},
            "rows": policy_rows(),
        },
        "e10": {
            "claim_sentences": {
                "booking_gate_wired":
                    "Booking gate wired: a bad binder refused, a "
                    "lawful binder passing, and a fresh held board "
                    "judged through the same caller with codes zero.",
                "permanent_boundary":
                    "Permanent waits for the first live board "
                    "through the caller and the delivery recheck.",
                "merge_record_claim":
                    "S3 booking gate wired, permanent pending."},
            "required_proofs": {
                "bad_binder_test_name": "test_bad_binder_refused",
                "lawful_binder_test_name": "test_lawful_binder_passes",
                "held_board_proof_name": "held_board_codes_zero"},
            "journal_stamp": {
                "binder_hash_field": "matrix_binder_sha256",
                "verdict_hash_field": "canonical_verdict_sha256",
                "generation_identity_field": "generation_id",
                "mismatch_refusal_code": "journal_stamp_mismatch"},
            "delivery_recheck": {
                "state": "owed", "seam_files": [], "test_names": [],
                "owed_statement":
                    "Delivery recheck is owed before any permanent "
                    "claim."},
            "permanent_claim_at_merge": False,
        },
        "e11": {
            "line_1": {
                "accepted": True,
                "table_sizes": {"row": 14, "evidence": 23,
                                "ruling": 16, "d06_extension": 4,
                                "d06_ruling": 10},
                "field_names": copy.deepcopy(FIELD_NAMES),
                "required_for_mapping": [
                    {"evidence_id": a, "source_kind": b,
                     "required_for": c} for a, b, c in REQUIRED_FOR],
                "refusal_codes": {
                    "missing_field": "missing_field",
                    "wrong_row_object": "unknown_field",
                    "null_object_on_d06": "field_type_invalid",
                    "null_d06_ruling_on_d06": "missing_field"},
                "side_file_carries_d06_truth": False},
            "line_2": {
                "accepted": True,
                "audit_absence_event":
                    "first_generation_with_audit_due_row",
                "null_backstop_substring":
                    "Peter named the event only",
                "both_null_code": "expiry_incomplete",
                "date_alone_code": "d06_expiry_event_missing",
                "non_d06_null_code": "expiry_incomplete",
                "silence_extends_expiry": False},
            "line_3": {
                "accepted": True,
                "result_values": ["pass", "fail", "not_judged"],
                "forbidden_result_values": ["missing", "not_proof"],
                "enum_refusal_code": "enum_value_invalid",
                "traceability_result": "not_judged",
                "traceability_required": False,
                "traceability_required_for": None,
                "traceability_pass_code":
                    "traceability_offered_as_proof",
                "d06_plain_proven_code":
                    "status_moved_without_evidence",
                "remainder_omission_code": "disposition_mismatch",
                "honest_e11_failure_derivation":
                    "unproven_and_ruled_beside_valid_audit_ruling"},
            "line_4": {
                "accepted": True,
                "absent_or_false_code": "d06_ruling_scope_unattested",
                "binding_fields": [
                    "exact_text_sha256", "gap_class",
                    "uncovered_classes", "standard_applied",
                    "standard_set_aside"],
                "readback_steps": [
                    "hard_gate_first", "sentence_in_full",
                    "scope_and_expiry_confirmed",
                    "append_only_record", "text_found_in_record_bytes",
                    "hashes_recompute",
                    "reviewer_attests_structured_fields", "refreeze",
                    "revalidate"],
                "honest_limit":
                    "The validator cannot judge ruling prose scope.",
                "attester_must_differ_from": [
                    "binder_creator",
                    "d06_required_evidence_producers"],
                "time_window": {"not_before": "ruling_recorded_at",
                                "not_after": "freeze_at"}},
            "line_5": {
                "accepted": True,
                "registry_module": "directive_matrix_gate.py",
                "d06_code_count": 9, "reused_code_count": 7,
                "generic_addition_code": "field_type_invalid",
                "suite_entry_count": 70},
            "line_6": {
                "accepted": True,
                "binder_schema_version":
                    "matrix-held-evidence-binder-3",
                "validator_schema_version":
                    "matrix-binder-validator-3",
                "unsupported_code":
                    "schema_version_unsupported_for_decision",
                "unsupported_field_path": "schema_version",
                "missing_schema_code": "missing_field",
                "non_string_schema_code": "field_type_invalid",
                "backward_verdict": {
                    "structure_valid": False, "decision_ready": False,
                    "present_rulings": False,
                    "hard_gate_rows": [
                        {"row_id": row, "pass": False,
                         "code":
                             "schema_version_unsupported_for_decision"}
                        for row in ("D03", "D05", "D10", "D13")],
                    "status_count_total": 0,
                    "disposition_count_total": 0,
                    "row_verdicts": []},
                "refreeze_requirements": {
                    "new_freeze_from_source_artefacts": True,
                    "supersedes_binder_sha256_names_prior_bytes": True,
                    "prior_bytes_supplied_as_input": True,
                    "reviewer_role_differs_from_creator": True,
                    "frozen_at_after_superseded_freeze": True,
                    "evidence_recaptured_or_revalidated": True},
                "prior_binder_rules": {
                    "allowed_prior_versions": [1, 2, 3],
                    "prior_rows_derive_current": False,
                    "d14_extraction_only": True,
                    "rollback_revives_version_2": False}},
            "line_7": {
                "accepted": True,
                "comparison": "exact_canonical_json_equality",
                "predicate_is_wire_format": False,
                "field_path_grammar": "json_pointer",
                "whole_file_claim_code": "field_type_invalid",
                "items": [
                    {"evidence_id": "D06-E%02d" % i,
                     "artefact_field_path": "/evidence/%d" % i,
                     "stop_reason": None} for i in range(1, 13)]},
            "line_8": {
                "accepted": True, "code": "field_type_invalid",
                "covers": ["wrong_json_type", "forbidden_null",
                           "empty_where_non_empty",
                           "duplicate_in_unique_array",
                           "bad_hash_or_commit_format",
                           "bad_timestamp"],
                "failure_object_fields": ["code", "field_path",
                                          "expected_rule"],
                "new_d06_code_count": 0},
        },
        "e12": {
            "registry_entries": registry_entries(generic, d06),
            "anchors": [
                {"case_id": "D06-06",
                 "expected_code_set": [
                     "d06_proven_narrow_without_audit_live",
                     "disposition_mismatch",
                     "status_moved_without_evidence"],
                 "zero_counts": False, "empty_row_verdicts": False,
                 "mutated_field_path": None},
                {"case_id": "D06-12",
                 "expected_code_set": ["d06_seed_manipulation",
                                       "field_value_mismatch"],
                 "zero_counts": False, "empty_row_verdicts": False,
                 "mutated_field_path": None},
                {"case_id": "D06-11",
                 "expected_code_set": ["d06_b3_note_missing"],
                 "zero_counts": False, "empty_row_verdicts": False,
                 "mutated_field_path": None},
                {"case_id": "generic-51",
                 "expected_code_set": [
                     "schema_version_unsupported_for_decision"],
                 "zero_counts": True, "empty_row_verdicts": True,
                 "mutated_field_path": None},
                {"case_id": "generic-52",
                 "expected_code_set": ["field_type_invalid"],
                 "zero_counts": False, "empty_row_verdicts": False,
                 "mutated_field_path": "rows/D06/status_after"},
            ],
        },
        "e13": {
            "generic_cases": generic,
            "d06_cases": d06,
            "arithmetic": {
                "generic_case_count": 52,
                "generic_clean_control_count": 1,
                "d06_subcase_count": 16,
                "d06_clean_control_count": 1,
                "total_entries": 70, "refusals": 65,
                "no_move_assertions": 3, "clean_controls": 2,
                "generic_refusals": 50, "d06_refusals": 15,
                "generic_no_move_assertions": 2},
            "builder": {
                "resign_hashes_after_mutation": True,
                "hash_mismatch_cases_excepted": True,
                "case_51_resigning_cures_fault": False,
                "fixture_words_labelled_synthetic": True,
                "synthetic_counts_are_real_census": False},
            "case_9_counts": {
                "status_counts": {"proven": 15, "proven_narrow": 2,
                                  "unproven": 2, "violated": 1},
                "disposition_counts": {
                    "proven": 15, "proven_narrow_rechecked": 2,
                    "ruled_for_board": 0,
                    "live_proof_pending_after_lift": 1,
                    "blocking": 2}},
            "baseline_counts": {
                "status_counts": dict(BASE_STATUS),
                "disposition_counts": dict(BASE_DISPOSITION)},
            "robustness_case_ids": ["robust-oversize"],
        },
        "e14": {
            "signatures": [
                {"role_kind": "slot_owner", "role_id": "slot-owner",
                 "signed_at_wat": SIGNED, "signed_hash": None,
                 "covers": ["entry_decisions"]},
                {"role_kind": "independent_reviewer",
                 "role_id": "reviewer", "signed_at_wat": SIGNED,
                 "signed_hash": None, "covers": ["entry_decisions"]},
                {"role_kind": "security_reviewer",
                 "role_id": "security", "signed_at_wat": SIGNED,
                 "signed_hash": None,
                 "covers": ["e8_caps", "entry_decisions"]},
            ],
            "printed_verdict": {
                "kind": "complete", "line": COMPLETE_LINE,
                "missing_lines": [], "voiding_change": None,
                "superseded_record_sha256": None,
                "superseding_record_id": None,
                "work_done_on_void_record": []},
            "gate_line": {
                "steps": [
                    "ancestry",
                    "fresh_independent_review_security_blocking",
                    "complete_scanner_baseline_identity",
                    "manifest_recount_by_name",
                    "bounded_health_copied_run_folder",
                    "seventy_entry_suite_and_caller_proofs",
                    "exact_head_suite_sole_heavy",
                    "merge_with_limits_recorded",
                    "push_fresh_origin_equality",
                    "live_sync_hash_proof", "held_codes_zero_last"],
                "suite_entry_count": 70,
                "manifest_expectation_s3": 396,
                "manifest_expectation_s2": 397,
                "rollback_order": ["s2", "s3"],
                "cancelled_codes_reused": False,
                "expiry_extended_by_silence": False,
                "narrowing_stretched_over_reverted_gate": False},
        },
        "record_hash": None,
    }
    sign(record)
    return {
        "synthetic": True,
        "context": {"judgement_time": "2026-12-25T20:10:00+01:00",
                    "evaluator_role": "evaluator"},
        "record": record,
        "evidence": evidence,
        "commit_graph": graph,
        "binder": None,
        "prior_binder": None,
        "superseded_records": [],
        "merge_claim": "S3 booking gate wired, permanent pending.",
    }


SECTION_ORDER = ["e%d" % i for i in range(15)]


def missing_lines_from(result):
    seen = {}
    for finding in result["findings"]:
        if finding["code"] == "printed_verdict_mismatch":
            continue
        section = finding["section"].lower()
        key = (section, finding["code"])
        seen.setdefault(key, {
            "section": section, "line_id": finding["code"],
            "proof_owed": finding["proof_owed"]})
    return [seen[key] for key in sorted(
        seen, key=lambda k: (SECTION_ORDER.index(k[0])
                             if k[0] in SECTION_ORDER else 99, k[1]))]


def stopped_line(missing):
    entries = "; ".join(
        "%s/%s (%s)" % (m["section"], m["line_id"], m["proof_owed"])
        for m in missing)
    return "Entry stopped: %s. Code does not start." % entries


def judge(bundle, printed=None):
    """Judge, first filing the printed verdict a lawful filer would.

    A stopped or void filing names every derived missing line, so
    the helper derives once, writes that printed verdict, re-signs,
    and judges again. Tests that want a wrong printed verdict set
    it themselves and pass printed=None after signing.
    """
    record = bundle.get("record")
    if printed is None or not isinstance(record, dict) \
            or not isinstance(record.get("e14"), dict):
        return evaluator.evaluate_s3_entry(bundle, allow_synthetic=True)
    if printed == "entry complete":
        record["e14"]["printed_verdict"] = {
            "kind": "complete", "line": COMPLETE_LINE,
            "missing_lines": [], "voiding_change": None,
            "superseded_record_sha256": None,
            "superseding_record_id": None,
            "work_done_on_void_record": []}
        sign(record)
        return evaluator.evaluate_s3_entry(bundle, allow_synthetic=True)
    sign(record)
    first = evaluator.evaluate_s3_entry(bundle, allow_synthetic=True)
    missing = missing_lines_from(first)
    if printed == "entry stopped":
        if not missing:
            missing = [{"section": "e0", "line_id": "placeholder",
                        "proof_owed": "Name the missing line."}]
        record["e14"]["printed_verdict"] = {
            "kind": "stopped", "line": stopped_line(missing),
            "missing_lines": missing, "voiding_change": None,
            "superseded_record_sha256": None,
            "superseding_record_id": None,
            "work_done_on_void_record": []}
    elif printed == "entry void":
        detection = bundle["context"]["detection"]
        work = detection.get("work_on_void") or []
        line = ("Entry void: %s; old record hash %s; superseding "
                "record %s. Work done on the void record: %s."
                % (detection["voiding_change"],
                   detection["old_record_hash"],
                   detection["superseding_record_id"],
                   "; ".join(work) if work else "none recorded"))
        if missing:
            line += " Missing lines also found: %s." % "; ".join(
                "%s/%s (%s)" % (m["section"], m["line_id"],
                                m["proof_owed"]) for m in missing)
        record["e14"]["printed_verdict"] = {
            "kind": "void", "line": line, "missing_lines": missing,
            "voiding_change": detection["voiding_change"],
            "superseded_record_sha256": detection["old_record_hash"],
            "superseding_record_id": detection["superseding_record_id"],
            "work_done_on_void_record": work}
    sign(record)
    return evaluator.evaluate_s3_entry(bundle, allow_synthetic=True)


def codes(result, section=None):
    return [f["code"] for f in result["findings"]
            if section is None or f["section"] == section]


def shapes(result):
    return [f["shape_id"] for f in result["findings"] if f["shape_id"]]


def assert_grants_false(test, result):
    for field in ("grants_merge", "halt_lift", "peter_ruling",
                  "ship_permission", "controls_wired"):
        test.assertIs(result[field], False)


class BaselineTests(unittest.TestCase):
    def test_baseline_complete_grants_nothing(self):
        bundle = baseline()
        self.assertEqual(len(bundle["record"]), 17)
        result = judge(bundle)
        self.assertEqual(result["derived_verdict"], "entry complete",
                         result["findings"])
        self.assertEqual(result["findings"], [])
        self.assertEqual(len(result["steps"]), 9)
        assert_grants_false(self, result)
        self.assertIn("entry complete", evaluator.render_verdict(result))
        self.assertIn("no merge", evaluator.render_verdict(result))

    def test_synthetic_refused_without_allowance(self):
        result = evaluator.evaluate_s3_entry(baseline())
        self.assertEqual(result["outcome"], "refusal")
        self.assertIsNone(result["derived_verdict"])
        self.assertEqual(evaluator.exit_code_for(result), 2)
        assert_grants_false(self, result)

    def test_exit_codes(self):
        self.assertEqual(evaluator.exit_code_for(judge(baseline())), 0)
        bundle = baseline()
        bundle["record"]["e7"]["unsupported_refusal_code"] = "wrong_code"
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertEqual(evaluator.exit_code_for(result), 1)

    def test_old_top_shape_stops(self):
        bundle = baseline()
        record = bundle["record"]
        record["sections"] = {"E0": record.pop("e0")}
        record["record_id"] = "synthetic-entry-1"
        result = judge(bundle)
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("unknown_field", codes(result))
        self.assertIn("missing_field", codes(result))


class S3V3ShapeTests(unittest.TestCase):
    def test_01_old_template_stopped_and_void_arm(self):
        bundle = baseline()
        bundle["record"]["schema_name"] = "s3-entry-record-1"
        bundle["record"]["e0"]["source_packets"] = [
            r for r in bundle["record"]["e0"]["source_packets"]
            if r["lane_id"] != "lane543"]
        bundle["record"]["e11"]["line_5"]["suite_entry_count"] = 68
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("S3V3-01", shapes(result))
        bundle["context"]["detection"] = {
            "change_at": "2026-12-25T20:20:00+01:00",
            "voiding_change": "schema correction to version 3",
            "old_record_hash": sha(b"old entry record"),
            "superseding_record_id": "synthetic-entry-2",
            "work_on_void": ["draft S3 code"]}
        result = judge(bundle, "entry void")
        self.assertEqual(result["derived_verdict"], "entry void",
                         result["findings"])
        self.assertEqual(result["void_state"]["work_on_void"],
                         ["draft S3 code"])

    def test_02_version2_binder_both_arms(self):
        bundle = baseline()
        bundle["binder"] = {"schema_version":
                            "matrix-held-evidence-binder-2"}
        result = judge(bundle)
        self.assertEqual(result["derived_verdict"], "entry complete",
                         result["findings"])
        self.assertEqual(result["binder_verdict"]["code"],
                         "schema_version_unsupported_for_decision")
        self.assertEqual(result["binder_verdict"]["counts"], {})
        self.assertEqual(result["binder_verdict"]["row_verdicts"], [])
        bundle["record"]["e13"]["builder"][
            "case_51_resigning_cures_fault"] = True
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("S3V3-02", shapes(result))

    def test_03_edited_binder_stopped(self):
        bundle = baseline()
        bundle["binder"] = {"schema_version":
                            "matrix-held-evidence-binder-3",
                            "supersedes_binder_sha256": None,
                            "edited_from_version2": True}
        bundle["record"]["e11"]["line_6"]["refreeze_requirements"][
            "new_freeze_from_source_artefacts"] = False
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("S3V3-03", shapes(result))
        self.assertIsNone(result["binder_verdict"]["code"])

    def test_04_predicate_on_wire(self):
        bundle = baseline()
        bundle["record"]["e11"]["line_7"]["items"][0][
            "artefact_field_path"] = {"predicate": "at_least", "value": 1}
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
            entries = bundle["record"]["e12"]["registry_entries"]
            bundle["record"]["e12"]["registry_entries"] = [
                r for r in entries if r["code"] != missing]
            result = judge(bundle, "entry stopped")
            self.assertEqual(result["derived_verdict"], "entry stopped")
            self.assertIn("S3V3-05", shapes(result))
            self.assertIn(missing, json.dumps(result["findings"]))

    def test_06_silent_replacement(self):
        bundle = baseline()
        listing = b"synthetic-entry-0.json\nsynthetic-entry-1.json\n"
        bundle["evidence"]["evidence/slot_listing.txt"] = listing
        ref = bundle["record"]["e0"]["slot_folder_listing"]
        ref["sha256"] = sha(listing)
        ref["byte_count"] = len(listing)
        result = judge(bundle, "entry stopped")
        self.assertIn("S3V3-06", shapes(result))
        self.assertIn("E0", [f["section"] for f in result["findings"]])
        self.assertIn("E14", [f["section"] for f in result["findings"]])

    def test_07_copied_attestation(self):
        bundle = baseline()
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
        self.assertEqual(result["derived_verdict"], "entry stopped",
                         result["findings"])
        self.assertTrue(codes(result, section), result["findings"])
        return result

    def test_candidate_predecessor(self):
        bundle = baseline()
        bundle["record"]["e1"]["evidence_kinds"][0] = "candidate_head"
        self.stopped(bundle, "E1")

    def test_unnamed_hunk(self):
        bundle = baseline()
        bundle["record"]["e2"]["patch_differences"] = [{
            "hunk_id": "hunk-1", "classification": "",
            "summary": "a difference", "semantic_commit": None,
            "test_names": []}]
        self.stopped(bundle, "E2")

    def test_unmigrated_legacy_caller(self):
        bundle = baseline()
        row = bundle["record"]["e3"]["production_callers"][0]
        row["migration"] = None
        row["stop_reason"] = "not migrated yet"
        self.stopped(bundle, "E3")

    def test_folder_allowed_set(self):
        bundle = baseline()
        bundle["record"]["e5"]["allowed_evidence"] = [
            {"root": "run_folder", "path": "*",
             "may_prove_rows": ["D03"]}]
        self.stopped(bundle, "E5")

    def test_binder_derived_feeling_head(self):
        bundle = baseline()
        bundle["record"]["e6"]["bookers"][3]["expected_head_source"][
            "kind"] = "binder_derived_head"
        self.stopped(bundle, "E6")

    def test_cap_below_measured_multiple(self):
        bundle = baseline()
        bundle["record"]["e8"]["byte_cap"] = 399
        self.stopped(bundle, "E8")

    def test_plain_proven_d06(self):
        bundle = baseline()
        for row in bundle["record"]["e9"]["rows"]:
            if row["row_id"] == "D06":
                row["plain_proven_forbidden"] = False
                row["proven_narrow_bound"] = "plain proven"
        self.stopped(bundle, "E9")

    def test_permanent_claim_at_merge(self):
        bundle = baseline()
        bundle["record"]["e10"]["permanent_claim_at_merge"] = True
        self.stopped(bundle, "E10")

    def test_wrong_identifiers_and_68_arm(self):
        bundle = baseline()
        cases = bundle["record"]["e13"]["d06_cases"]
        cases[-1] = dict(cases[-2])
        self.stopped(bundle, "E13")
        bundle = baseline()
        bundle["record"]["e13"]["arithmetic"]["total_entries"] = 68
        result = self.stopped(bundle, "E13")
        self.assertIn("68", json.dumps(result["findings"]))

    def test_predecessor_moving_void_and_stopped_arms(self):
        bundle = baseline()
        bundle["record"]["e1"]["origin_readback"]["value_commit"] = \
            "e" * 40
        bundle["context"]["detection"] = {
            "change_at": "2026-12-25T20:20:00+01:00",
            "voiding_change": "predecessor moved after signatures",
            "old_record_hash": sha(b"old entry record"),
            "superseding_record_id": "synthetic-entry-2",
            "work_on_void": ["S3 draft"]}
        result = judge(bundle, "entry void")
        self.assertEqual(result["derived_verdict"], "entry void",
                         result["findings"])
        bundle["context"]["detection"]["change_at"] = \
            "2026-12-25T20:01:00+01:00"
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")


class RobustnessTests(unittest.TestCase):
    def test_missing_evidence_blocks_dependents(self):
        bundle = baseline()
        del bundle["evidence"]["evidence/origin_readback.txt"]
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("missing_evidence", codes(result, "E1"))
        blocked = [s for s in result["sections"]
                   if s["status"] == "blocked"]
        self.assertTrue(blocked)
        self.assertTrue(all(s["blocked_by"] for s in blocked))

    def test_omission_shape_never_complete(self):
        # Lane 690 finding 3: proof artefacts removed whole and
        # hash fields set to a non-hash string.
        bundle = baseline()
        for path in ("evidence/push_proof.txt",
                     "evidence/origin_readback.txt",
                     "evidence/live_sync_proof.txt",
                     "evidence/range_diff.txt",
                     "evidence/grep_output.txt"):
            del bundle["evidence"][path]
        bundle["record"]["e2"]["range_diff"]["sha256"] = "not-a-hash"
        bundle["record"]["e3"]["grep_output"]["sha256"] = "not-a-hash"
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("missing_evidence", codes(result))
        self.assertIn("bad_hash", codes(result))
        assert_grants_false(self, result)
        # Deleting a mandatory reference field stops by name too.
        bundle = baseline()
        del bundle["record"]["e1"]["push_proof"]
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("missing_field", codes(result, "E1"))

    def test_crash_shapes_derive_stopped(self):
        # Lane 690 finding 2: parseable malformed shapes must judge
        # entry stopped, exit 1, grants false, never a traceback.
        mutations = [
            ("e0 string", lambda r: r.update({"e0": "nope"})),
            ("e11 list", lambda r: r.update({"e11": []})),
            ("expiry line string",
             lambda r: r["e11"].update({"line_2": "nope"})),
            ("counts string",
             lambda r: r["e13"].update({"arithmetic": "nope"})),
            ("inventory row string",
             lambda r: r["e8"].update(
                 {"largest_lawful_artefact": "nope"})),
            ("claim sentence number",
             lambda r: r["e10"]["claim_sentences"].update(
                 {"booking_gate_wired": 123})),
            ("bookers string",
             lambda r: r["e6"].update({"bookers": "nope"})),
            ("registry row string",
             lambda r: r["e12"].update(
                 {"registry_entries": ["nope"]})),
            ("signatures string",
             lambda r: r["e14"].update({"signatures": "nope"})),
            ("printed verdict string",
             lambda r: r["e14"].update({"printed_verdict": "complete"})),
            ("policy row string",
             lambda r: r["e9"].update({"rows": ["nope"]})),
            ("allowed row string",
             lambda r: r["e5"].update({"allowed_evidence": ["nope"]})),
        ]
        for name, mutate in mutations:
            with self.subTest(name=name):
                bundle = baseline()
                mutate(bundle["record"])
                sign(bundle["record"]) if isinstance(
                    bundle["record"].get("e14"), dict) and isinstance(
                    bundle["record"]["e14"].get("signatures"), list) \
                    else None
                result = judge(bundle, "entry stopped") \
                    if name not in ("signatures string",
                                    "printed verdict string") \
                    else evaluator.evaluate_s3_entry(
                        bundle, allow_synthetic=True)
                self.assertEqual(result["outcome"], "judged", name)
                self.assertEqual(result["derived_verdict"],
                                 "entry stopped", name)
                self.assertEqual(evaluator.exit_code_for(result), 1)
                assert_grants_false(self, result)
        # Non-object context or evidence refuses by name, no crash.
        for key in ("context", "evidence"):
            bundle = baseline()
            bundle[key] = ["nope"]
            result = evaluator.evaluate_s3_entry(
                bundle, allow_synthetic=True)
            self.assertEqual(result["outcome"], "refusal", key)
            assert_grants_false(self, result)

    def test_nested_schema_shapes_stop(self):
        cases = [
            ("unknown nested",
             lambda r: r["e4"]["constants"].update({"extra": "x"}),
             "unknown_field"),
            ("history unchecked removed",
             lambda r: r["e8"].update(
                 {"history": "68 was the superseded count, "
                             "corrected to 70."}),
             "unknown_field"),
            ("float cap",
             lambda r: r["e8"].update({"byte_cap": 400.0}),
             "field_type_invalid"),
            ("bool as int",
             lambda r: r["e8"].update({"byte_cap": True}),
             "field_type_invalid"),
            ("empty role",
             lambda r: r["e0"].update({"record_author_role": ""}),
             "field_type_invalid"),
            ("trimmed string",
             lambda r: r["e0"].update({"record_id": " padded "}),
             "field_type_invalid"),
            ("unsorted list",
             lambda r: r["e3"].update(
                 {"legacy_tests_ported": ["b_test", "a_test"]}),
             "list_order_invalid"),
            ("duplicate list",
             lambda r: r["e3"].update(
                 {"legacy_tests_ported": ["a_test", "a_test"]}),
             "duplicate_in_unique_array"),
            ("absolute path",
             lambda r: r["e3"]["production_callers"][0].update(
                 {"file_path": "/etc/passwd"}),
             "field_type_invalid"),
            ("artefact byte count wrong",
             lambda r: r["e1"]["push_proof"].update({"byte_count": 999}),
             "byte_count_mismatch"),
            ("missing mandatory nested",
             lambda r: r["e3"].pop("grep_searched_commit"),
             "missing_field"),
            ("forbidden null nested",
             lambda r: r["e0"].update({"record_author_role": None}),
             "forbidden_null"),
        ]
        for name, mutate, code in cases:
            with self.subTest(name=name):
                bundle = baseline()
                mutate(bundle["record"])
                result = judge(bundle, "entry stopped")
                self.assertEqual(result["derived_verdict"],
                                 "entry stopped", name)
                self.assertIn(code, codes(result), name)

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
        bundle = baseline()
        bundle["record_bytes"] = b'{"schema_name": "x"} trailing'
        del bundle["record"]
        self.assertEqual(judge(bundle)["outcome"], "refusal")
        bundle = baseline()
        bundle["record_bytes"] = b'["not", "an", "object"]'
        del bundle["record"]
        self.assertEqual(judge(bundle)["outcome"], "refusal")

    def test_parseable_schema_fault_never_refuses(self):
        bundle = baseline()
        bundle["record"]["e7"]["surprise"] = 1
        bundle["record"]["e4"]["freeze_duty_owner_role"] = None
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
        bundle["record"]["e0"]["filed_at_wat"] = "2026-12-25T20:00:00"
        bundle["record"]["e1"]["predecessor_commit"] = "abc"
        result = judge(bundle, "entry stopped")
        self.assertIn("bad_timestamp", codes(result))
        self.assertIn("bad_commit", codes(result))

    def test_copied_hash_beside_differing_bytes(self):
        bundle = baseline()
        bundle["evidence"]["packets/lane543.md"] = b"different bytes\n"
        result = judge(bundle, "entry stopped")
        self.assertIn("hash_mismatch", codes(result, "E0"))

    def test_stale_68_stops(self):
        bundle = baseline()
        bundle["record"]["e14"]["gate_line"]["suite_entry_count"] = 68
        result = judge(bundle, "entry stopped")
        self.assertIn("stale_count_68", codes(result, "E14"))

    def test_detection_unproven_and_equal_time(self):
        bundle = baseline()
        bundle["record"]["e7"]["unsupported_refusal_code"] = "wrong_code"
        bundle["context"]["detection"] = {"voiding_change": "unknown"}
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("detection_point_unproven", codes(result))
        # Equal change and signature times print the unproven line.
        bundle = baseline()
        bundle["record"]["e7"]["unsupported_refusal_code"] = "wrong_code"
        bundle["context"]["detection"] = {
            "change_at": SIGNED,
            "voiding_change": "changed in the signing second",
            "old_record_hash": sha(b"old entry record"),
            "superseding_record_id": "synthetic-entry-2",
            "work_on_void": []}
        result = judge(bundle, "entry stopped")
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("detection_point_unproven", codes(result))
        self.assertIsNone(result["void_state"])

    def test_printed_full_comparison(self):
        # Printed complete beside derived stopped stops.
        bundle = baseline()
        bundle["record"]["e7"]["unsupported_refusal_code"] = "wrong_code"
        sign(bundle["record"])
        result = judge(bundle)
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("printed_verdict_mismatch", codes(result, "E14"))
        # Complete line with a wider claim appended stops.
        bundle = baseline()
        bundle["record"]["e14"]["printed_verdict"]["line"] = (
            COMPLETE_LINE + " Merge and lift granted.")
        sign(bundle["record"])
        result = judge(bundle)
        self.assertEqual(result["derived_verdict"], "entry stopped")
        self.assertIn("printed_verdict_mismatch", codes(result, "E14"))
        # Printed stopped omitting a found missing line stops.
        bundle = baseline()
        bundle["record"]["e7"]["unsupported_refusal_code"] = "wrong_code"
        bundle["record"]["e8"]["byte_cap"] = 399
        sign(bundle["record"])
        first = judge(bundle)
        missing = missing_lines_from(first)
        self.assertGreaterEqual(len(missing), 2)
        omitted = missing[:-1]
        bundle["record"]["e14"]["printed_verdict"] = {
            "kind": "stopped", "line": stopped_line(omitted),
            "missing_lines": omitted, "voiding_change": None,
            "superseded_record_sha256": None,
            "superseding_record_id": None,
            "work_done_on_void_record": []}
        sign(bundle["record"])
        result = judge(bundle)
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
        bundle["record"]["e4"]["constants"]["binder"] = "other.json"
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
    def write_bundle(self, root, bundle, drop=(), duplicate=False):
        artefacts = []
        files = {"entry_record": canonical(bundle["record"])}
        for path, data in bundle["evidence"].items():
            files[path] = data
        for aid, data in files.items():
            rel = "entry_record.json" if aid == "entry_record" else aid
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if aid not in drop:
                path.write_bytes(data)
            artefacts.append({"id": aid, "path": rel,
                              "sha256": sha(data),
                              "byte_count": len(data)})
        if duplicate:
            artefacts.append(dict(artefacts[1]))
        manifest = {"synthetic": False, "context": bundle["context"],
                    "commit_graph": bundle["commit_graph"],
                    "artefacts": artefacts,
                    "merge_claim": bundle["merge_claim"]}
        manifest_path = root / "bundle.json"
        manifest_path.write_bytes(canonical(manifest))
        return manifest_path

    def run_wrapper(self, root, manifest, output_name="judgement.json"):
        output = root / output_name
        code = evaluator.main(
            ["--bundle", str(manifest), "--root", str(root),
             "--output", str(output)])
        result = json.loads(output.read_text()) \
            if output.exists() else None
        return code, result, output

    def test_wrapper_complete_and_refusals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self.write_bundle(root, baseline())
            code, result, _ = self.run_wrapper(root, manifest)
            self.assertEqual(code, 0, result)
            self.assertEqual(result["derived_verdict"], "entry complete")
            self.assertIs(result["grants_merge"], False)
            # Manifest bytes sit in both hash maps.
            self.assertIn(str(manifest.resolve()),
                          result["input_hashes_before"])
            self.assertIn(str(manifest.resolve()),
                          result["input_hashes_after"])
            # Output equal to an input refuses.
            code = evaluator.main(
                ["--bundle", str(manifest), "--root", str(root),
                 "--output", str(root / "entry_record.json")])
            self.assertEqual(code, 2)
            # Missing manifest refuses.
            code = evaluator.main(
                ["--bundle", str(root / "absent.json"),
                 "--root", str(root),
                 "--output", str(root / "judgement.json")])
            self.assertEqual(code, 2)

    def test_wrapper_duplicate_artefact_id_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self.write_bundle(root, baseline(),
                                         duplicate=True)
            code, _, _ = self.run_wrapper(root, manifest)
            self.assertEqual(code, 2)

    def test_wrapper_missing_listed_artefact_judged_stopped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self.write_bundle(
                root, baseline(), drop=("evidence/grep_output.txt",))
            # The printed verdict in the record says complete; the
            # missing artefact must still derive stopped, named.
            code, result, _ = self.run_wrapper(root, manifest)
            self.assertEqual(code, 1, result)
            self.assertEqual(result["derived_verdict"], "entry stopped")
            self.assertIn("missing_evidence",
                          [f["code"] for f in result["findings"]])
            self.assertIn("evidence/grep_output.txt",
                          json.dumps(result["findings"]))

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
