"""S3 entry evaluator, coordinator proof tool, lane 697.

Judges one S3 entry record, schema s3-entry-record-2, against its
bundle evidence. The record shape is the lane 578 wire schema
whole: seventeen top fields, e0 to e14 closed objects, artefact_ref
triples recomputed from bundle bytes keyed by path, integer-only
numbers, mandatory nested fields. It trusts no summary, printed
verdict, count in prose, or copied hash. Entry complete is entry
proof for the S3 slot only: no exit code is a merge, a live claim,
a halt lift, a Peter ruling, ship permission, or wired controls,
and every result carries grants_merge, halt_lift, peter_ruling,
ship_permission, and controls_wired fixed false. Conditional
ordering stands: S4 merges before entry judgement, the S3 slot and
binder version 3 are still owed, and matrix rows are unchanged.

Outside the gate manifest. No pipeline, booker, delivery,
scheduler, or release path calls it. The pure core opens no file
and reads no clock, environment, network, or subprocess. Only the
wrapper reads the named bundle paths and writes the one output
path named, hashing the manifest and every artefact before and
after judging. A parseable record with schema faults derives entry
stopped or entry void by detection point and never refuses and
never crashes: malformed nested shapes are named findings. Only a
missing or unparseable bundle or record, a non-object record,
duplicate keys, non-finite tokens, a moved byte, a synthetic
bundle without the test allowance, duplicate artefact identifiers,
and path escape refuse, exit 2 with no verdict derived.
"""

import copy
import hashlib
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path

SCHEMA_NAME = "s3-entry-record-2"
OLD_SCHEMA_NAME = "s3-entry-record-1"
BINDER_SCHEMA = "matrix-held-evidence-binder-3"
VALIDATOR_SCHEMA = "matrix-binder-validator-3"
SECTIONS = ["E%d" % i for i in range(15)]
SECTION_KEYS = ["e%d" % i for i in range(15)]
SOURCE_LANES = ["lane546", "lane539", "lane532", "lane525", "lane543"]
CHAIN_IDS = ["grading", "health", "market", "s1", "s7_wiring", "s4"]
BOOKER_PATHS = ["files/book_slips_api.py", "files/book_main_slips.py",
                "files/book_early_slips.py",
                "files/book_feeling_lucky.py"]
GENERIC_IDS = ["generic-%02d" % n for n in range(1, 53)] + [
    "generic-clean-pass"]
D06_IDS = ["D06-C0", "D06-01a", "D06-01b", "D06-02", "D06-03a",
           "D06-03b", "D06-04", "D06-05", "D06-06", "D06-07a",
           "D06-07b", "D06-07c", "D06-08", "D06-09", "D06-10",
           "D06-11", "D06-12"]
D06_REGISTRY_PATHS = {
    "d06_uncovered_non_audit_ruled":
        "rows/D06/ruling/d06_ruling/uncovered_classes",
    "d06_ruling_scope_unattested":
        "rows/D06/ruling/d06_ruling/scope_matches_gap_class_attested",
    "d06_required_evidence_missing": "rows/D06/evidence",
    "d06_proven_narrow_without_audit_live":
        "rows/D06/d06_extension/display_mark",
    "d06_expiry_event_missing": "rows/D06/ruling/expiry_event",
    "d06_ruling_presented_under_failed_hard_gate":
        "rows/D06/ruling/recorded_at_wat",
    "d06_overall_words_mismatch": "rows/D06/d06_extension/overall_words",
    "d06_b3_note_missing": "rows/D06/d06_extension/overall_words",
    "d06_seed_manipulation": "rows/D06/evidence/D06-E10",
    "schema_version_unsupported_for_decision": "schema_version",
    "field_type_invalid": "exact_broken_field_path",
}
REUSED_CODES = [
    "traceability_offered_as_proof", "missing_field",
    "field_value_mismatch", "counts_mismatch",
    "status_moved_without_evidence", "disposition_mismatch",
    "expiry_incomplete",
]
ANCHORS = [
    ("D06-06", ["d06_proven_narrow_without_audit_live",
                "disposition_mismatch",
                "status_moved_without_evidence"], False, False, None),
    ("D06-12", ["d06_seed_manipulation", "field_value_mismatch"],
     False, False, None),
    ("D06-11", ["d06_b3_note_missing"], False, False, None),
    ("generic-51", ["schema_version_unsupported_for_decision"],
     True, True, None),
    ("generic-52", ["field_type_invalid"], False, False,
     "rows/D06/status_after"),
]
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
COMPLETE_LINE = (
    "Entry complete: every section E0 to E13 filled with its named "
    "evidence kind, no missing line, code may start on predecessor "
    "P as recorded. This line grants no merge, no live claim, no "
    "halt lift, and no Peter ruling.")
LIMITS = [
    "Hashes prove bytes, not behaviour. A coherent record can "
    "still describe evidence that does not tell the truth about "
    "the outside world.",
    "Role difference proves named standing roles differ. It proves "
    "different people only where authorship evidence binds the work.",
    "The schema cannot prove the generic case expected values true "
    "against the lane 520 and lane 525 tables. Reviewer comparison "
    "against the source tables remains a named duty.",
    "The binder layer stays limited to schema name, supersedes "
    "chain, attestation fields, and predicate shape. It derives no "
    "row status, disposition, or count.",
    "The validator cannot judge ruling prose scope. A structured "
    "fill can still state a true thing about the wrong artefact.",
    "Entry complete is entry proof for the S3 slot only. It grants "
    "no merge, no live claim, no halt lift, and no Peter ruling.",
]
BOUNDARY = ("Entry complete grants no merge, no live claim, no halt "
            "lift, and no Peter ruling.")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
_WAT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+01:00$")
_CODE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_ROW_RE = re.compile(r"^D(0[1-9]|1[0-9]|20)$")


class RefusalError(Exception):
    def __init__(self, errors):
        super().__init__("; ".join(errors))
        self.errors = list(errors)


def _canonical_safe(value):
    if isinstance(value, float) and not math.isfinite(value):
        return {"__non_finite_number__": str(value)}
    if isinstance(value, dict):
        return {str(k): _canonical_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical_safe(v) for v in value]
    return value


def canonical_json_bytes(value):
    return (json.dumps(_canonical_safe(value), sort_keys=True,
                       separators=(",", ":"), ensure_ascii=False,
                       allow_nan=False) + "\n").encode("utf-8")


def sha256_hex(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def entry_record_sha256(record):
    probe = copy.deepcopy(record)
    if isinstance(probe, dict):
        probe.pop("record_hash", None)
        e14 = probe.get("e14")
        if isinstance(e14, dict) and isinstance(
                e14.get("signatures"), list):
            for sig in e14["signatures"]:
                if isinstance(sig, dict) and "signed_hash" in sig:
                    sig["signed_hash"] = None
    return sha256_hex(canonical_json_bytes(probe))


def strict_load_json_bytes(data, label):
    if isinstance(data, str):
        data = data.encode("utf-8")

    def no_duplicates(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise RefusalError(
                    ["duplicate JSON key in %s: %s" % (label, key)])
            out[key] = value
        return out

    def no_constant(name):
        raise RefusalError(["non-finite number in %s: %s" % (label, name)])

    try:
        text = data.decode("utf-8")
        return json.loads(text, object_pairs_hook=no_duplicates,
                          parse_constant=no_constant)
    except RefusalError:
        raise
    except Exception as exc:
        raise RefusalError(["unparseable %s: %s" % (label, exc)])


def parse_wat_timestamp(value):
    if not isinstance(value, str) or not _WAT_RE.match(value):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S+01:00")
    except ValueError:
        return None


def compare_hash_maps(before, after):
    return [path for path in sorted(set(before) | set(after))
            if before.get(path) != after.get(path)]


def is_ancestor(graph, ancestor, descendant):
    if not isinstance(graph, dict):
        return False
    seen, stack = set(), [descendant]
    while stack:
        node = stack.pop()
        if node == ancestor:
            return True
        if node in seen or not isinstance(node, str):
            continue
        seen.add(node)
        parents = graph.get(node)
        if isinstance(parents, list):
            stack.extend(p for p in parents if isinstance(p, str))
    return False


def _finding(findings, code, section, field, detail, shape_id=None,
             proof="Supersede the record whole with the line corrected."):
    findings.append({
        "code": code, "section": section, "field_path": field,
        "shape_id": shape_id, "verdict_effect": "stopped",
        "detail": detail, "proof_owed": proof,
    })


def _grants():
    return {"grants_merge": False, "halt_lift": False,
            "peter_ruling": False, "ship_permission": False,
            "controls_wired": False}


def _refusal(errors):
    result = {"outcome": "refusal", "derived_verdict": None,
              "printed_verdict": None, "binder_verdict": None,
              "sections": [], "findings": [], "steps": [],
              "void_state": None, "errors": list(errors),
              "unnamed_shape": False, "limits": LIMITS,
              "boundary": BOUNDARY}
    result.update(_grants())
    return result


def exit_code_for(result):
    if result.get("outcome") == "refusal":
        return 2
    return 0 if result.get("derived_verdict") == "entry complete" else 1


def render_verdict(result):
    if result.get("outcome") == "refusal":
        lines = ["judgement refused: " + "; ".join(result["errors"])]
    else:
        lines = [result["derived_verdict"]]
        binder = result.get("binder_verdict")
        if binder:
            lines.append("binder verdict: " + (
                binder.get("code") or "no lawful binder verdict"))
    lines.append(BOUNDARY)
    return "\n".join(lines)


def _evidence_bytes(evidence, path):
    if not isinstance(evidence, dict):
        return None
    value = evidence.get(path)
    if value is None:
        return None
    if isinstance(value, dict) and "bytes" in value:
        value = value["bytes"]
    if isinstance(value, str):
        return value.encode("utf-8")
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    try:
        return canonical_json_bytes(value)
    except (TypeError, ValueError):
        return None


def _sec(record, key):
    value = record.get(key) if isinstance(record, dict) else None
    return value if isinstance(value, dict) else {}


def _label(path):
    head = str(path).split(".")[0].split("[")[0]
    if head in SECTION_KEYS:
        return head.upper()
    return "E0"


# Schema spec language. Each spec is a tuple whose first item names
# the shape. Objects are closed: the field table is the whole set.
STR = ("string",)
SHA = ("sha256",)
COMMIT = ("commit",)
WAT = ("wat",)
PATH = ("path",)
POS = ("posint",)
NONNEG = ("nonnegint",)
BOOL = ("bool",)
NULL = ("null",)
CODE_ID = ("code_id",)
ROW_ID = ("row_id",)


def EXACT(value):
    return ("exact", value)


def ENUM(values):
    return ("enum", list(values))


def NULLABLE(spec):
    return ("nullable", spec)


def OBJ(fields):
    return ("object", fields)


def ARR(item, exact_len=None, allow_empty=False):
    return ("array", item, exact_len, allow_empty)


def STR_LIST(allow_empty=False):
    return ("string_list", allow_empty)


def PATH_LIST(allow_empty=False):
    return ("path_list", allow_empty)


ARTEFACT_REF = ("ref_object", {"path": PATH, "sha256": SHA,
                               "byte_count": POS})
STATUS_COUNTS = OBJ({"proven": NONNEG, "proven_narrow": NONNEG,
                     "unproven": NONNEG, "violated": NONNEG})
DISPOSITION_COUNTS = OBJ({
    "proven": NONNEG, "proven_narrow_rechecked": NONNEG,
    "ruled_for_board": NONNEG, "live_proof_pending_after_lift": NONNEG,
    "blocking": NONNEG})
CASE_ROW = OBJ({
    "case_id": STR,
    "kind": ENUM(["refusal", "no_move", "clean_control"]),
    "expected_code_set": STR_LIST(allow_empty=True),
    "derived_status": NULLABLE(ENUM(
        ["proven", "proven_narrow", "unproven", "violated"])),
    "derived_disposition": NULLABLE(ENUM(
        ["proven", "proven_narrow_rechecked", "ruled_for_board",
         "live_proof_pending_after_lift", "blocking"])),
    "status_counts": NULLABLE(STATUS_COUNTS),
    "disposition_counts": NULLABLE(DISPOSITION_COUNTS),
    "zero_counts": BOOL, "empty_row_verdicts": BOOL})


def _section_specs():
    e0 = OBJ({
        "record_id": STR, "filed_at_wat": WAT,
        "slot_owner_role": STR, "record_author_role": STR,
        "independent_reviewer_role": STR,
        "security_reviewer_role": STR,
        "source_packets": ARR(("ref_object", {
            "lane_id": ENUM(SOURCE_LANES), "path": PATH,
            "sha256": SHA, "byte_count": POS}), exact_len=5),
        "superseded_record_sha256": NULLABLE(SHA),
        "no_earlier_record_statement": NULLABLE(STR),
        "slot_folder_listing": ARTEFACT_REF,
        "work_done_on_superseded_record": STR_LIST(allow_empty=True),
        "controls_order": ARR(OBJ({
            "slot_id": ENUM(CHAIN_IDS),
            "state": ENUM(["merged", "owed"]),
            "stop_reason": NULLABLE(STR)}), exact_len=6),
    })
    e1 = OBJ({
        "predecessor_commit": COMMIT, "predecessor_tree": COMMIT,
        "serial_chain": ARR(OBJ({
            "slot_id": ENUM(CHAIN_IDS), "merge_commit": COMMIT,
            "merge_record": ARTEFACT_REF}), exact_len=6),
        "push_proof": ARTEFACT_REF,
        "origin_readback": OBJ({
            "value_commit": COMMIT, "read_at_wat": WAT,
            "artefact": ARTEFACT_REF}),
        "live_sync_proof": OBJ({
            "artefact": ARTEFACT_REF, "manifest_name_count": POS,
            "matched_name_count": NONNEG,
            "drifted_names": PATH_LIST(allow_empty=True)}),
        "manifest_at_p": OBJ({
            "artefact": ARTEFACT_REF,
            "module_names": PATH_LIST(),
            "closure_names": PATH_LIST(),
            "union_names": PATH_LIST(), "printed_count": POS}),
        "evidence_kinds": EXACT(["merge_record",
                                 "fresh_origin_readback",
                                 "live_sync_hash_proof"]),
    })
    e2 = OBJ({
        "isolated_branch_head_before": COMMIT,
        "restacked_head": COMMIT,
        "restack_method": EXACT("rebase_onto_predecessor"),
        "range_diff": ARTEFACT_REF,
        "patch_differences": ARR(OBJ({
            "hunk_id": STR,
            "classification": ENUM(
                ["predecessor_context", "semantic_merge"]),
            "summary": STR,
            "semantic_commit": NULLABLE(COMMIT),
            "test_names": STR_LIST(allow_empty=True)}),
            allow_empty=True),
        "history_statement": STR,
    })
    caller = OBJ({
        "symbol": ENUM(["check_matrix", "ship_allowed",
                        "matrix_passed"]),
        "file_path": PATH, "line": POS, "purpose": STR,
        "migration": NULLABLE(STR), "stop_reason": NULLABLE(STR)})
    e3 = OBJ({
        "grep_command": STR, "grep_output": ARTEFACT_REF,
        "grep_searched_commit": COMMIT,
        "production_callers": ARR(caller, allow_empty=True),
        "test_callers": ARR(OBJ({
            "symbol": ENUM(["check_matrix", "ship_allowed",
                            "matrix_passed"]),
            "file_path": PATH, "line": POS, "purpose": STR}),
            allow_empty=True),
        "deletion_decision": OBJ({
            "deleted_api": EXACT(
                "directive_matrix_version_1_decision_api"),
            "deleted_in": EXACT("validator_commit"),
            "module_command_line_purpose": EXACT(
                "diagnostic_binder_validator_only"),
            "source_shape_test_name": STR,
            "dual_authority_kept": BOOL}),
        "legacy_tests_ported": STR_LIST(allow_empty=True),
        "legacy_tests_not_ported": STR_LIST(allow_empty=True),
        "diff_scope": OBJ({
            "production_files_touched": PATH_LIST(),
            "widening_files": ARR(OBJ({"path": PATH, "reason": STR}),
                                  allow_empty=True)}),
    })
    e4 = OBJ({
        "constants": OBJ({
            "binder": EXACT("directive_matrix_binder.json"),
            "matrix_source": EXACT("directive_matrix_source.json"),
            "decision_record_copy": EXACT(
                "directive_decision_record.md"),
            "prior_binder_copy": EXACT(
                "directive_matrix_binder.superseded.json")}),
        "freeze_duty_owner_role": STR,
        "decision_copy_check": OBJ({
            "timing": EXACT("at_freeze"),
            "copy_path": EXACT("directive_decision_record.md"),
            "original_path": PATH,
            "method": EXACT("sha256_equality")}),
        "root_fields_added": BOOL,
        "schema_amendment": OBJ({
            "kind": ENUM(["none", "recorded"]),
            "amendment_record_path": NULLABLE(PATH),
            "amendment_record_sha256": NULLABLE(SHA)}),
    })
    e5 = OBJ({
        "allowed_evidence": ARR(OBJ({
            "root": STR, "path": PATH,
            "may_prove_rows": ("row_list",)})),
        "outside_set_refusal_code": EXACT("artefact_not_in_allowed_set"),
        "self_evidence_ban_paths": EXACT([
            "directive_matrix_binder.json",
            "directive_matrix_source.json",
            "directive_decision_record.md",
            "directive_matrix_binder.superseded.json"]),
        "early_refusal_code": EXACT("matrix_binder_early_unwired"),
        "early_merge_sentence": OBJ({
            "state": ENUM(["quoted", "owed_in_merge_record"]),
            "sentence": NULLABLE(STR)}),
        "blocking_rows": ARR(OBJ({
            "row_id": ROW_ID, "owed_artefact_path": PATH,
            "reason": STR}), allow_empty=True),
    })
    source = lambda kinds: OBJ({
        "kind": ENUM(kinds), "detail": STR,
        "refusal_code": NULLABLE(CODE_ID)})
    e6 = OBJ({
        "bookers": ARR(OBJ({
            "booker_path": PATH,
            "call_site_today": OBJ({
                "path": PATH, "line_start": POS, "line_end": POS,
                "excerpt_sha256": SHA, "tree_blob_sha256": SHA,
                "passes_expected_head": BOOL,
                "passes_repository_root": BOOL}),
            "expected_head_source": source([
                "executing_checkout_head",
                "caller_supplied_full_head",
                "refused_no_trustworthy_source"]),
            "repository_root_source": source([
                "caller_supplied_explicit_root",
                "refused_no_trustworthy_source"]),
            "binder_scope": ENUM(["main", "early_refused"]),
            "same_main_binder_statement": NULLABLE(STR)}),
            exact_len=4),
        "repository_evidence_without_root_refusal_code": CODE_ID,
    })
    e7 = OBJ({
        "registry_version": EXACT("matrix-extractor-registry-1"),
        "non_json_extractors": EXACT([]),
        "json_extractor_id": NULL,
        "json_field_grammar": EXACT("json_pointer"),
        "unsupported_refusal_code": EXACT("extractor_unsupported"),
        "owed_json_artefacts": ARR(OBJ({
            "row_id": ROW_ID, "artefact_path": PATH, "reason": STR}),
            allow_empty=True),
    })
    e8 = OBJ({
        "largest_lawful_artefact": ("ref_object", {
            "path": PATH, "byte_count": POS, "sha256": SHA}),
        "deepest_lawful_json": ("ref_object", {
            "path": PATH, "depth": POS, "byte_count": POS,
            "sha256": SHA}),
        "measured_from": OBJ({
            "kind": ENUM(["predecessor", "copied_run_folder"]),
            "commit": NULLABLE(COMMIT),
            "artefact": NULLABLE(ARTEFACT_REF)}),
        "byte_cap": POS, "depth_cap": POS,
        "headroom_numerator": POS, "headroom_denominator": POS,
        "failure_codes": OBJ({"oversize": CODE_ID,
                              "over_deep": CODE_ID}),
        "robustness_cases": ARR(OBJ({
            "case_id": STR, "expected_code": CODE_ID,
            "field_path": STR})),
    })
    e9 = OBJ({
        "policy_bound_commit": COMMIT,
        "d06_widening": OBJ({
            "state": ENUM(["accepted", "rejected_fallback"]),
            "fallback_statement": NULLABLE(STR)}),
        "rows": ARR(OBJ({
            "row_id": ROW_ID,
            "clear_path": ENUM(["held", "split", "live", "controls",
                                "proven_narrow_recheck"]),
            "proven_narrow": BOOL,
            "proven_narrow_bound": NULLABLE(STR),
            "hard_gate": BOOL, "live_pending_after_lift": BOOL,
            "plain_proven_forbidden": BOOL,
            "pending_derives_blocking": BOOL,
            "proof_artefact_sha256": NULLABLE(SHA),
            "full_close_statement": NULLABLE(STR)}), exact_len=20),
    })
    e10 = OBJ({
        "claim_sentences": OBJ({
            "booking_gate_wired": STR, "permanent_boundary": STR,
            "merge_record_claim": STR}),
        "required_proofs": OBJ({
            "bad_binder_test_name": STR,
            "lawful_binder_test_name": STR,
            "held_board_proof_name": STR}),
        "journal_stamp": OBJ({
            "binder_hash_field": EXACT("matrix_binder_sha256"),
            "verdict_hash_field": EXACT("canonical_verdict_sha256"),
            "generation_identity_field": STR,
            "mismatch_refusal_code": CODE_ID}),
        "delivery_recheck": OBJ({
            "state": ENUM(["owed", "included"]),
            "seam_files": PATH_LIST(allow_empty=True),
            "test_names": STR_LIST(allow_empty=True),
            "owed_statement": NULLABLE(STR)}),
        "permanent_claim_at_merge": BOOL,
    })
    e11 = OBJ({
        "line_1": OBJ({
            "accepted": BOOL,
            "table_sizes": OBJ({
                "row": EXACT(14), "evidence": EXACT(23),
                "ruling": EXACT(16), "d06_extension": EXACT(4),
                "d06_ruling": EXACT(10)}),
            "field_names": OBJ({k: EXACT(v)
                                for k, v in FIELD_NAMES.items()}),
            "required_for_mapping": ARR(OBJ({
                "evidence_id": STR, "source_kind": STR,
                "required_for": STR}), exact_len=12),
            "refusal_codes": OBJ({
                "missing_field": EXACT("missing_field"),
                "wrong_row_object": EXACT("unknown_field"),
                "null_object_on_d06": EXACT("field_type_invalid"),
                "null_d06_ruling_on_d06": EXACT("missing_field")}),
            "side_file_carries_d06_truth": EXACT(False)}),
        "line_2": OBJ({
            "accepted": BOOL,
            "audit_absence_event": EXACT(
                "first_generation_with_audit_due_row"),
            "null_backstop_substring": EXACT(
                "Peter named the event only"),
            "both_null_code": EXACT("expiry_incomplete"),
            "date_alone_code": EXACT("d06_expiry_event_missing"),
            "non_d06_null_code": EXACT("expiry_incomplete"),
            "silence_extends_expiry": EXACT(False)}),
        "line_3": OBJ({
            "accepted": BOOL,
            "result_values": EXACT(["pass", "fail", "not_judged"]),
            "forbidden_result_values": EXACT(["missing", "not_proof"]),
            "enum_refusal_code": EXACT("enum_value_invalid"),
            "traceability_result": EXACT("not_judged"),
            "traceability_required": EXACT(False),
            "traceability_required_for": NULL,
            "traceability_pass_code": EXACT(
                "traceability_offered_as_proof"),
            "d06_plain_proven_code": EXACT(
                "status_moved_without_evidence"),
            "remainder_omission_code": EXACT("disposition_mismatch"),
            "honest_e11_failure_derivation": EXACT(
                "unproven_and_ruled_beside_valid_audit_ruling")}),
        "line_4": OBJ({
            "accepted": BOOL,
            "absent_or_false_code": EXACT(
                "d06_ruling_scope_unattested"),
            "binding_fields": EXACT([
                "exact_text_sha256", "gap_class", "uncovered_classes",
                "standard_applied", "standard_set_aside"]),
            "readback_steps": EXACT([
                "hard_gate_first", "sentence_in_full",
                "scope_and_expiry_confirmed", "append_only_record",
                "text_found_in_record_bytes", "hashes_recompute",
                "reviewer_attests_structured_fields", "refreeze",
                "revalidate"]),
            "honest_limit": EXACT(
                "The validator cannot judge ruling prose scope."),
            "attester_must_differ_from": EXACT([
                "binder_creator",
                "d06_required_evidence_producers"]),
            "time_window": OBJ({
                "not_before": EXACT("ruling_recorded_at"),
                "not_after": EXACT("freeze_at")})}),
        "line_5": OBJ({
            "accepted": BOOL,
            "registry_module": EXACT("directive_matrix_gate.py"),
            "d06_code_count": EXACT(9), "reused_code_count": EXACT(7),
            "generic_addition_code": EXACT("field_type_invalid"),
            "suite_entry_count": EXACT(70)}),
        "line_6": OBJ({
            "accepted": BOOL,
            "binder_schema_version": EXACT(BINDER_SCHEMA),
            "validator_schema_version": EXACT(VALIDATOR_SCHEMA),
            "unsupported_code": EXACT(
                "schema_version_unsupported_for_decision"),
            "unsupported_field_path": EXACT("schema_version"),
            "missing_schema_code": EXACT("missing_field"),
            "non_string_schema_code": EXACT("field_type_invalid"),
            "backward_verdict": OBJ({
                "structure_valid": EXACT(False),
                "decision_ready": EXACT(False),
                "present_rulings": EXACT(False),
                "hard_gate_rows": ARR(OBJ({
                    "row_id": ROW_ID, "pass": EXACT(False),
                    "code": EXACT(
                        "schema_version_unsupported_for_decision")}),
                    exact_len=4),
                "status_count_total": EXACT(0),
                "disposition_count_total": EXACT(0),
                "row_verdicts": EXACT([])}),
            "refreeze_requirements": OBJ({
                "new_freeze_from_source_artefacts": BOOL,
                "supersedes_binder_sha256_names_prior_bytes": BOOL,
                "prior_bytes_supplied_as_input": BOOL,
                "reviewer_role_differs_from_creator": BOOL,
                "frozen_at_after_superseded_freeze": BOOL,
                "evidence_recaptured_or_revalidated": BOOL}),
            "prior_binder_rules": OBJ({
                "allowed_prior_versions": EXACT([1, 2, 3]),
                "prior_rows_derive_current": EXACT(False),
                "d14_extraction_only": EXACT(True),
                "rollback_revives_version_2": EXACT(False)})}),
        "line_7": OBJ({
            "accepted": BOOL,
            "comparison": EXACT("exact_canonical_json_equality"),
            "predicate_is_wire_format": EXACT(False),
            "field_path_grammar": EXACT("json_pointer"),
            "whole_file_claim_code": EXACT("field_type_invalid"),
            "items": ARR(OBJ({
                "evidence_id": STR,
                "artefact_field_path": NULLABLE(STR),
                "stop_reason": NULLABLE(STR)}), exact_len=12)}),
        "line_8": OBJ({
            "accepted": BOOL, "code": EXACT("field_type_invalid"),
            "covers": EXACT([
                "wrong_json_type", "forbidden_null",
                "empty_where_non_empty", "duplicate_in_unique_array",
                "bad_hash_or_commit_format", "bad_timestamp"]),
            "failure_object_fields": EXACT(
                ["code", "field_path", "expected_rule"]),
            "new_d06_code_count": EXACT(0)}),
    })
    e12 = OBJ({
        "registry_entries": ARR(OBJ({
            "code": CODE_ID, "field_path": STR,
            "expected_by_case_ids": STR_LIST(allow_empty=True),
            "outside_case_reason": NULLABLE(STR),
            "caller_surface": NULLABLE(STR)})),
        "anchors": ARR(OBJ({
            "case_id": STR,
            "expected_code_set": STR_LIST(),
            "zero_counts": BOOL, "empty_row_verdicts": BOOL,
            "mutated_field_path": NULLABLE(STR)}), exact_len=5),
    })
    counts_pair = OBJ({"status_counts": STATUS_COUNTS,
                       "disposition_counts": DISPOSITION_COUNTS})
    e13 = OBJ({
        "generic_cases": ARR(CASE_ROW, exact_len=53),
        "d06_cases": ARR(CASE_ROW, exact_len=17),
        "arithmetic": OBJ({
            "generic_case_count": EXACT(52),
            "generic_clean_control_count": EXACT(1),
            "d06_subcase_count": EXACT(16),
            "d06_clean_control_count": EXACT(1),
            "total_entries": EXACT(70), "refusals": EXACT(65),
            "no_move_assertions": EXACT(3),
            "clean_controls": EXACT(2),
            "generic_refusals": EXACT(50),
            "d06_refusals": EXACT(15),
            "generic_no_move_assertions": EXACT(2)}),
        "builder": OBJ({
            "resign_hashes_after_mutation": EXACT(True),
            "hash_mismatch_cases_excepted": EXACT(True),
            "case_51_resigning_cures_fault": BOOL,
            "fixture_words_labelled_synthetic": EXACT(True),
            "synthetic_counts_are_real_census": EXACT(False)}),
        "case_9_counts": counts_pair,
        "baseline_counts": counts_pair,
        "robustness_case_ids": STR_LIST(),
    })
    e14 = OBJ({
        "signatures": ARR(OBJ({
            "role_kind": ENUM(["slot_owner", "independent_reviewer",
                               "security_reviewer"]),
            "role_id": STR, "signed_at_wat": WAT,
            "signed_hash": SHA,
            "covers": STR_LIST()}), exact_len=3),
        "printed_verdict": OBJ({
            "kind": ENUM(["complete", "stopped", "void"]),
            "line": STR,
            "missing_lines": ARR(OBJ({
                "section": ENUM(SECTION_KEYS), "line_id": STR,
                "proof_owed": STR}), allow_empty=True),
            "voiding_change": NULLABLE(STR),
            "superseded_record_sha256": NULLABLE(SHA),
            "superseding_record_id": NULLABLE(STR),
            "work_done_on_void_record": STR_LIST(allow_empty=True)}),
        "gate_line": OBJ({
            "steps": EXACT([
                "ancestry",
                "fresh_independent_review_security_blocking",
                "complete_scanner_baseline_identity",
                "manifest_recount_by_name",
                "bounded_health_copied_run_folder",
                "seventy_entry_suite_and_caller_proofs",
                "exact_head_suite_sole_heavy",
                "merge_with_limits_recorded",
                "push_fresh_origin_equality",
                "live_sync_hash_proof", "held_codes_zero_last"]),
            "suite_entry_count": EXACT(70),
            "manifest_expectation_s3": EXACT(396),
            "manifest_expectation_s2": EXACT(397),
            "rollback_order": EXACT(["s2", "s3"]),
            "cancelled_codes_reused": EXACT(False),
            "expiry_extended_by_silence": EXACT(False),
            "narrowing_stretched_over_reverted_gate": EXACT(False)}),
    })
    return {"e0": e0, "e1": e1, "e2": e2, "e3": e3, "e4": e4,
            "e5": e5, "e6": e6, "e7": e7, "e8": e8, "e9": e9,
            "e10": e10, "e11": e11, "e12": e12, "e13": e13,
            "e14": e14}


def _bad(findings, code, path, detail):
    _finding(findings, code, _label(path), path, detail)


def _valid_string(value):
    return (isinstance(value, str) and value != ""
            and value == value.strip()
            and all(ord(ch) >= 32 and ord(ch) != 127 for ch in value))


def _valid_path(value):
    if not _valid_string(value) or "\\" in value \
            or "*" in value or "?" in value or value.startswith("/"):
        return False
    return all(seg not in ("", ".", "..")
               for seg in value.split("/"))


def _validate(value, spec, path, findings, refs):
    kind = spec[0]
    if value is None:
        if kind in ("null", "nullable"):
            return
        _bad(findings, "forbidden_null", path,
             "Null is forbidden at %s. A nullable field must still "
             "be present, and absent is never a silent null." % path)
        return
    if kind == "null":
        _bad(findings, "field_type_invalid", path,
             "Field %s must be present and null." % path)
    elif kind == "nullable":
        _validate(value, spec[1], path, findings, refs)
    elif kind == "exact":
        expected = spec[1]
        same = value == expected and (
            type(value) is type(expected)
            or not isinstance(expected, (bool, int))
            or isinstance(value, bool) is isinstance(expected, bool))
        if not same:
            _bad(findings, "exact_value_mismatch", path,
                 "Field %s does not hold the exact value required "
                 "by the schema table at that path." % path)
    elif kind == "string":
        if not _valid_string(value):
            _bad(findings, "field_type_invalid", path,
                 "Field %s must be a non-empty string with no "
                 "leading or trailing whitespace and no control "
                 "character." % path)
    elif kind == "sha256":
        if not (isinstance(value, str) and _HASH_RE.match(value)):
            _bad(findings, "bad_hash", path,
                 "Field %s is not 64 lower case hexadecimal "
                 "characters. A copied or invented hash proves "
                 "nothing." % path)
    elif kind == "commit":
        if not (isinstance(value, str) and _COMMIT_RE.match(value)):
            _bad(findings, "bad_commit", path,
                 "Field %s is not a full 40 character lower case "
                 "hexadecimal commit." % path)
    elif kind == "wat":
        if parse_wat_timestamp(value) is None:
            _bad(findings, "bad_timestamp", path,
                 "Field %s is not Nigerian time "
                 "YYYY-MM-DDTHH:MM:SS+01:00 naming a real calendar "
                 "second." % path)
    elif kind == "path":
        if not _valid_path(value):
            _bad(findings, "field_type_invalid", path,
                 "Field %s must be a relative path with forward "
                 "slashes and no empty, dot, dot-dot, glob, or "
                 "backslash segment." % path)
    elif kind == "code_id":
        if not (isinstance(value, str) and _CODE_RE.match(value)):
            _bad(findings, "field_type_invalid", path,
                 "Field %s must be a non-empty lower case snake "
                 "case failure code." % path)
    elif kind == "row_id":
        if not (isinstance(value, str) and _ROW_RE.match(value)):
            _bad(findings, "field_type_invalid", path,
                 "Field %s must be one of D01 to D20." % path)
    elif kind in ("posint", "nonnegint"):
        if isinstance(value, bool) or not isinstance(value, int):
            _bad(findings, "field_type_invalid", path,
                 "Field %s must be an integer. Numbers are "
                 "integers only and a boolean is never an integer."
                 % path)
        elif kind == "posint" and value <= 0:
            _bad(findings, "field_type_invalid", path,
                 "Field %s must be greater than zero." % path)
        elif kind == "nonnegint" and value < 0:
            _bad(findings, "field_type_invalid", path,
                 "Field %s must be zero or greater." % path)
    elif kind == "bool":
        if not isinstance(value, bool):
            _bad(findings, "field_type_invalid", path,
                 "Field %s must be JSON true or false." % path)
    elif kind == "enum":
        if not isinstance(value, str):
            _bad(findings, "field_type_invalid", path,
                 "Field %s must be one of %s." % (path, spec[1]))
        elif value not in spec[1]:
            _bad(findings, "enum_value_invalid", path,
                 "Field %s holds a value outside the lawful set "
                 "%s. The broken value is not echoed."
                 % (path, spec[1]))
    elif kind in ("object", "ref_object"):
        fields = spec[1]
        if not isinstance(value, dict):
            _bad(findings, "field_type_invalid", path,
                 "Field %s must be a closed object with fields %s."
                 % (path, sorted(fields)))
            return
        for field in sorted(set(value) - set(fields)):
            _bad(findings, "unknown_field", "%s.%s" % (path, field),
                 "Unknown field %s.%s. Every object is closed and "
                 "the field table is its whole field set."
                 % (path, field))
        for field in sorted(set(fields) - set(value)):
            _bad(findings, "missing_field", "%s.%s" % (path, field),
                 "Missing field %s.%s. Absent is missing, never a "
                 "silent null." % (path, field))
        for field, field_spec in fields.items():
            if field in value:
                _validate(value[field], field_spec,
                          "%s.%s" % (path, field), findings, refs)
        if kind == "ref_object" and _valid_path(value.get("path")) \
                and isinstance(value.get("sha256"), str) \
                and isinstance(value.get("byte_count"), int) \
                and not isinstance(value.get("byte_count"), bool):
            refs.append((_label(path), path, value))
    elif kind == "array":
        item, exact_len, allow_empty = spec[1], spec[2], spec[3]
        if not isinstance(value, list):
            _bad(findings, "field_type_invalid", path,
                 "Field %s must be an array." % path)
            return
        if exact_len is not None and len(value) != exact_len:
            _bad(findings, "field_type_invalid", path,
                 "Field %s holds %d rows, exactly %d required in "
                 "the named order." % (path, len(value), exact_len))
        if not value and not allow_empty and exact_len != 0:
            _bad(findings, "field_type_invalid", path,
                 "Field %s is an empty array where empty is not "
                 "allowed. Empty is never a blank left for later."
                 % path)
        for index, item_value in enumerate(value):
            _validate(item_value, item, "%s[%d]" % (path, index),
                      findings, refs)
    elif kind in ("string_list", "path_list", "row_list"):
        allow_empty = spec[1] if len(spec) > 1 else False
        if not isinstance(value, list):
            _bad(findings, "field_type_invalid", path,
                 "Field %s must be an array." % path)
            return
        if not value and not allow_empty:
            _bad(findings, "field_type_invalid", path,
                 "Field %s is an empty array where empty is not "
                 "allowed." % path)
        item_spec = {"string_list": STR, "path_list": PATH,
                     "row_list": ROW_ID}[kind]
        for index, item_value in enumerate(value):
            _validate(item_value, item_spec,
                      "%s[%d]" % (path, index), findings, refs)
        strings = [v for v in value if isinstance(v, str)]
        if len(strings) == len(value):
            if len(set(strings)) != len(strings):
                _bad(findings, "duplicate_in_unique_array", path,
                     "Field %s holds a duplicate in a unique array."
                     % path)
            elif strings != sorted(strings):
                _bad(findings, "list_order_invalid", path,
                     "Field %s must be sorted and unique. The "
                     "evaluator never sorts a list into compliance."
                     % path)


def _float_walk(value, path, findings):
    if isinstance(value, float):
        _bad(findings, "field_type_invalid", path,
             "Field %s holds a number with a fraction or exponent. "
             "Numbers are integers only." % path)
    elif isinstance(value, dict):
        for key in sorted(value, key=str):
            _float_walk(value[key], "%s.%s" % (path, key)
                        if path else str(key), findings)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _float_walk(item, "%s[%d]" % (path, index), findings)


def _validate_schema(record, findings):
    refs = []
    top = {"schema_name", "record_hash"} | set(SECTION_KEYS)
    for field in sorted(set(record) - top):
        _bad(findings, "unknown_field", field,
             "Unknown top level field %s. The top level holds "
             "exactly 17 fields: schema_name, e0 to e14, "
             "record_hash. A sections wrapper, a top record_id, a "
             "printed verdict string, or an unchecked history field "
             "has no lawful place." % field)
    for field in sorted(top - set(record)):
        _bad(findings, "missing_field", field,
             "Missing top level field %s." % field)
    if "schema_name" in record:
        _validate(record["schema_name"], STR, "schema_name",
                  findings, refs)
    if "record_hash" in record:
        _validate(record["record_hash"], SHA, "record_hash",
                  findings, refs)
    specs = _section_specs()
    for key in SECTION_KEYS:
        if key in record:
            _validate(record[key], specs[key], key, findings, refs)
    _float_walk(record, "", findings)
    return refs


def _recompute_refs(refs, evidence, findings):
    for section, path, ref in refs:
        data = _evidence_bytes(evidence, ref["path"])
        if data is None:
            _finding(findings, "missing_evidence", section, path,
                     "Evidence artefact %s named at %s is absent "
                     "from the bundle. The section stops and "
                     "dependent sections are blocked by this line."
                     % (ref["path"], path),
                     proof="Supply artefact %s in the bundle."
                           % ref["path"])
            continue
        if _HASH_RE.match(ref["sha256"]) \
                and sha256_hex(data) != ref["sha256"]:
            _finding(findings, "hash_mismatch", section, path,
                     "Copied hash beside differing bytes at %s for "
                     "artefact %s. The recomputed hash does not "
                     "match." % (path, ref["path"]))
        if len(data) != ref["byte_count"]:
            _finding(findings, "byte_count_mismatch", section, path,
                     "Artefact %s at %s holds %d bytes, the "
                     "reference names %d."
                     % (ref["path"], path, len(data),
                        ref["byte_count"]))


def _rows(value):
    return [row for row in value if isinstance(row, dict)] \
        if isinstance(value, list) else []


def _pair(findings, section, path, fact, reason, detail):
    if (fact is None) == (reason is None):
        _finding(findings, "field_type_invalid", section, path,
                 detail + " Exactly one of the pair is non-null; "
                 "both null is a missing line and both non-null "
                 "claims the fact and the stop reason at once.")
        return False
    return True


def _walk_chain(digest, bundle, findings, seen, filed_at):
    if digest in seen:
        _finding(findings, "supersede_cycle", "E0",
                 "e0.superseded_record_sha256",
                 "Entry supersede chain cycles at %s." % digest)
        return
    seen.add(digest)
    match = None
    records = bundle.get("superseded_records")
    for old in records if isinstance(records, list) else []:
        if isinstance(old, (bytes, bytearray, str)):
            try:
                old = strict_load_json_bytes(old, "superseded record")
            except RefusalError:
                continue
        if isinstance(old, dict) and entry_record_sha256(old) == digest:
            match = old
            break
    if match is None:
        _finding(findings, "supersede_gap", "E0",
                 "e0.superseded_record_sha256",
                 "Superseded hash names no record bytes in the "
                 "bundle. The hash is recomputed from the prior "
                 "record file, never copied from the old E14 line.")
        return
    old_e0 = _sec(match, "e0")
    old_filed = parse_wat_timestamp(old_e0.get("filed_at_wat"))
    if filed_at is not None and old_filed is not None \
            and filed_at <= old_filed:
        _finding(findings, "supersede_time_order", "E0",
                 "e0.filed_at_wat",
                 "Superseding record filed time is not after the "
                 "superseded record filed time.")
    nxt = old_e0.get("superseded_record_sha256")
    if isinstance(nxt, str) and _HASH_RE.match(nxt):
        _walk_chain(nxt, bundle, findings, seen, old_filed)


def _check_e0(record, evidence, bundle, findings):
    e0 = _sec(record, "e0")
    name = record.get("schema_name")
    if name == OLD_SCHEMA_NAME:
        _finding(findings, "old_schema_name", "E0", "schema_name",
                 "Record names s3-entry-record-1, the old template.",
                 shape_id="S3V3-01")
    elif name != SCHEMA_NAME:
        _finding(findings, "schema_name_mismatch", "E0", "schema_name",
                 "Schema name is not s3-entry-record-2.")
    lanes = [row.get("lane_id")
             for row in _rows(e0.get("source_packets"))]
    if lanes != SOURCE_LANES:
        _finding(findings, "source_packet_lines_wrong", "E0",
                 "e0.source_packets",
                 "Source packet lanes are %s, expected lane546, "
                 "lane539, lane532, lane525, lane543 in order. No "
                 "lane 543 row means version 3 was never accepted."
                 % lanes,
                 shape_id="S3V3-01" if "lane543" not in lanes
                 else None)
    if e0.get("slot_owner_role") is not None and e0.get(
            "slot_owner_role") == e0.get("independent_reviewer_role"):
        _finding(findings, "owner_equal_reviewer", "E0",
                 "e0.independent_reviewer_role",
                 "Slot owner and independent reviewer are one role. "
                 "The independent reviewer must differ.")
    order = _rows(e0.get("controls_order"))
    if [row.get("slot_id") for row in order] != CHAIN_IDS:
        _finding(findings, "controls_order_wrong", "E0",
                 "e0.controls_order",
                 "Controls order rows do not name grading, health, "
                 "market, s1, s7_wiring, s4 in that order.")
    for row in order:
        if row.get("state") == "merged" \
                and row.get("stop_reason") is not None:
            _finding(findings, "controls_order_wrong", "E0",
                     "e0.controls_order",
                     "Merged control %s carries a stop reason."
                     % row.get("slot_id"))
        if row.get("state") == "owed" \
                and not _valid_string(row.get("stop_reason")):
            _finding(findings, "controls_order_wrong", "E0",
                     "e0.controls_order",
                     "Owed control %s names no stop reason."
                     % row.get("slot_id"))
    superseded = e0.get("superseded_record_sha256")
    statement = e0.get("no_earlier_record_statement")
    _pair(findings, "E0", "e0.superseded_record_sha256", superseded,
          statement, "Superseded hash and no earlier record "
          "statement form one pair.")
    listing_ref = e0.get("slot_folder_listing")
    listing_names = []
    if isinstance(listing_ref, dict):
        data = _evidence_bytes(evidence, listing_ref.get("path"))
        if data is not None:
            text = data.decode("utf-8", "replace")
            try:
                parsed = json.loads(text)
            except ValueError:
                parsed = None
            if isinstance(parsed, list):
                listing_names = [str(n) for n in parsed]
            else:
                listing_names = [line.strip() for line in
                                 text.splitlines() if line.strip()]
    own = "%s.json" % e0.get("record_id")
    earlier = [n for n in listing_names if n != own]
    if superseded is None and earlier:
        _finding(findings, "silent_replacement", "E0",
                 "e0.superseded_record_sha256",
                 "Superseded hash is null beside a folder listing "
                 "showing earlier record %s. Silent replacement "
                 "stops at E0 with both lines named." % earlier,
                 shape_id="S3V3-06")
        _finding(findings, "silent_replacement_signed", "E14",
                 "e14.signatures",
                 "A silent replacement record was signed.",
                 shape_id="S3V3-06")
    if isinstance(superseded, str) and _HASH_RE.match(superseded):
        _walk_chain(superseded, bundle, findings, set(),
                    parse_wat_timestamp(e0.get("filed_at_wat")))


def _commit_graph(bundle, evidence):
    graph = bundle.get("commit_graph")
    if isinstance(graph, dict):
        return graph
    data = _evidence_bytes(evidence, "commit_graph.json")
    if data is not None:
        try:
            parsed = strict_load_json_bytes(data, "commit graph")
        except RefusalError:
            return None
        if isinstance(parsed, dict):
            return parsed
    return None


def _check_e1(record, evidence, bundle, findings):
    e1 = _sec(record, "e1")
    predecessor = e1.get("predecessor_commit")

    def scan_strings(value, path):
        if isinstance(value, str):
            lowered = value.lower()
            if any(word in lowered for word in (
                    "candidate", "branch suite", "review verdict")):
                _finding(findings, "candidate_predecessor", "E1",
                         path,
                         "E1 names a candidate head, branch suite "
                         "record, or review verdict at %s. None has "
                         "a lawful field in E1; P is a merged head "
                         "proven by merge record, fresh origin "
                         "readback, and live sync hash proof." % path)
        elif isinstance(value, dict):
            for key in sorted(value, key=str):
                scan_strings(value[key], "%s.%s" % (path, key))
        elif isinstance(value, list):
            for index, item in enumerate(value):
                scan_strings(item, "%s[%d]" % (path, index))

    scan_strings(e1, "e1")
    chain = _rows(e1.get("serial_chain"))
    if [row.get("slot_id") for row in chain] != CHAIN_IDS:
        _finding(findings, "serial_chain_wrong", "E1",
                 "e1.serial_chain",
                 "Serial chain rows do not name grading, health, "
                 "market, s1, s7_wiring, s4 in that order.")
    graph = _commit_graph(bundle, evidence)
    if graph is None:
        _finding(findings, "missing_evidence", "E1", "e1.serial_chain",
                 "Commit graph evidence is absent from the bundle, "
                 "so ancestry of each merge commit under P cannot "
                 "be computed. Ancestry is never accepted as a "
                 "boolean in this record.",
                 proof="Supply commit graph evidence in the bundle.")
    else:
        for row in chain:
            if not is_ancestor(graph, row.get("merge_commit"),
                               predecessor):
                _finding(findings, "ancestry_not_proven", "E1",
                         "e1.serial_chain",
                         "Merge commit for %s is not proven an "
                         "ancestor of P from the commit graph "
                         "evidence." % row.get("slot_id"))
    origin = e1.get("origin_readback")
    if isinstance(origin, dict) and origin.get("value_commit") \
            != predecessor:
        _finding(findings, "predecessor_moved", "E1",
                 "e1.origin_readback.value_commit",
                 "Fresh origin readback does not equal predecessor "
                 "P. The predecessor moved or was never pushed.")
    manifest = e1.get("manifest_at_p")
    union = []
    if isinstance(manifest, dict):
        modules = manifest.get("module_names")
        closure = manifest.get("closure_names")
        union = manifest.get("union_names")
        if isinstance(modules, list) and isinstance(closure, list) \
                and isinstance(union, list):
            expected_union = sorted(set(
                [n for n in modules + closure if isinstance(n, str)]))
            if union != expected_union:
                _finding(findings, "manifest_recount_mismatch", "E1",
                         "e1.manifest_at_p.union_names",
                         "Manifest recount by name at P does not "
                         "match the union of module and closure "
                         "names. Right count with wrong names fails.")
            if manifest.get("printed_count") != len(union):
                _finding(findings, "manifest_recount_mismatch", "E1",
                         "e1.manifest_at_p.printed_count",
                         "Printed manifest count does not equal the "
                         "recounted union name list.")
    live = e1.get("live_sync_proof")
    if isinstance(live, dict):
        if live.get("matched_name_count") \
                != live.get("manifest_name_count") \
                or live.get("drifted_names"):
            _finding(findings, "live_sync_drift", "E1",
                     "e1.live_sync_proof",
                     "Live sync matched count does not equal the "
                     "manifest name count, or drifted names are "
                     "present. Entry complete needs matched equal "
                     "and drift empty.")
        if isinstance(union, list) and union and live.get(
                "manifest_name_count") != len(union):
            _finding(findings, "live_sync_drift", "E1",
                     "e1.live_sync_proof.manifest_name_count",
                     "Live sync manifest name count does not equal "
                     "the recounted manifest at P.")


def _check_e2_to_e10(record, evidence, bundle, findings):
    e1 = _sec(record, "e1")
    predecessor = e1.get("predecessor_commit")

    e2 = _sec(record, "e2")
    differences = _rows(e2.get("patch_differences"))
    range_ref = e2.get("range_diff")
    range_bytes = _evidence_bytes(
        evidence, range_ref.get("path")) \
        if isinstance(range_ref, dict) else None
    if isinstance(e2.get("patch_differences"), list) \
            and not e2["patch_differences"] \
            and range_bytes is not None and b"@@" in range_bytes:
        _finding(findings, "unnamed_hunk", "E2",
                 "e2.patch_differences",
                 "Patch differences list is empty beside a "
                 "range-diff artefact with hunks. Empty is lawful "
                 "only where the range-diff shows none.")
    for row in differences:
        if row.get("classification") == "semantic_merge":
            if row.get("semantic_commit") is None \
                    or not row.get("test_names"):
                _finding(findings, "unnamed_hunk", "E2",
                         "e2.patch_differences",
                         "Semantic merge hunk %s lacks its own "
                         "commit or test names. Behaviour repair "
                         "folded into the restack without its own "
                         "tests stops at E2." % row.get("hunk_id"))
        elif row.get("classification") == "predecessor_context":
            if row.get("semantic_commit") is not None \
                    or row.get("test_names"):
                _finding(findings, "unnamed_hunk", "E2",
                         "e2.patch_differences",
                         "Predecessor context hunk %s carries a "
                         "semantic commit or test names."
                         % row.get("hunk_id"))

    e3 = _sec(record, "e3")
    if e3.get("grep_searched_commit") != predecessor:
        _finding(findings, "grep_commit_wrong", "E3",
                 "e3.grep_searched_commit",
                 "Production grep was not searched at predecessor "
                 "P.")
    grep_ref = e3.get("grep_output")
    grep_bytes = _evidence_bytes(evidence, grep_ref.get("path")) \
        if isinstance(grep_ref, dict) else None
    grep_text = grep_bytes.decode("utf-8", "replace") \
        if grep_bytes is not None else None
    production = _rows(e3.get("production_callers"))
    keys = [(row.get("symbol"), row.get("file_path"),
             row.get("line")) for row in production]
    if keys != sorted(keys, key=lambda k: (
            str(k[0]), str(k[1]), k[2] if isinstance(k[2], int)
            else 0)):
        _finding(findings, "caller_rows_unsorted", "E3",
                 "e3.production_callers",
                 "Production caller rows do not sort by symbol, "
                 "then file path, then line.")
    for row in production:
        _pair(findings, "E3", "e3.production_callers",
              row.get("migration"), row.get("stop_reason"),
              "Caller %s migration and stop reason form one pair."
              % row.get("symbol"))
        if row.get("migration") is None:
            _finding(findings, "unmigrated_legacy_caller", "E3",
                     "e3.production_callers",
                     "Production caller %s in %s has no migration. "
                     "The stop reason names the block in the open."
                     % (row.get("symbol"), row.get("file_path")))
        if grep_text is not None and (
                str(row.get("symbol")) not in grep_text
                or str(row.get("file_path")) not in grep_text):
            _finding(findings, "unmigrated_legacy_caller", "E3",
                     "e3.production_callers",
                     "Production caller %s in %s does not check "
                     "against the grep output identifier for "
                     "identifier."
                     % (row.get("symbol"), row.get("file_path")))
    if grep_text is not None:
        for symbol in ("check_matrix", "ship_allowed",
                       "matrix_passed"):
            hits = [line for line in grep_text.splitlines()
                    if symbol in line]
            rows = [r for r in production if r.get("symbol") == symbol]
            if len(hits) > len(rows):
                _finding(findings, "unmigrated_legacy_caller", "E3",
                         "e3.production_callers",
                         "Grep output names %d %s lines and the "
                         "record lists %d production caller rows. "
                         "An unlisted caller is unmigrated."
                         % (len(hits), symbol, len(rows)))
    test_keys = {(row.get("symbol"), row.get("file_path"),
                  row.get("line"))
                 for row in _rows(e3.get("test_callers"))}
    if test_keys & set(keys):
        _finding(findings, "test_caller_counted_production", "E3",
                 "e3.test_callers",
                 "A test caller is counted as a production caller. "
                 "Test callers never count as production callers.")
    decision = e3.get("deletion_decision")
    if isinstance(decision, dict) \
            and decision.get("dual_authority_kept") is not False:
        _finding(findings, "dual_authority_kept", "E3",
                 "e3.deletion_decision.dual_authority_kept",
                 "Dual authority is kept. Keeping both authorities, "
                 "or wrapping the old api around the new validator, "
                 "fails E3.")
    scope = e3.get("diff_scope")
    if isinstance(scope, dict):
        touched = scope.get("production_files_touched")
        touched = touched if isinstance(touched, list) else []
        for row in _rows(scope.get("widening_files")):
            if row.get("path") not in touched:
                _finding(findings, "widening_unlisted", "E3",
                         "e3.diff_scope.widening_files",
                         "Widening path %s does not appear in "
                         "production files touched. Widening found "
                         "but not listed stops at E3."
                         % row.get("path"))

    e4 = _sec(record, "e4")
    amendment = e4.get("schema_amendment")
    if isinstance(amendment, dict):
        if amendment.get("kind") == "none":
            if amendment.get("amendment_record_path") is not None \
                    or amendment.get(
                        "amendment_record_sha256") is not None \
                    or e4.get("root_fields_added") is not False:
                _finding(findings, "root_field_unbacked", "E4",
                         "e4.schema_amendment",
                         "Amendment kind none needs both amendment "
                         "fields null and root fields added false.")
        elif amendment.get("kind") == "recorded":
            if amendment.get("amendment_record_path") is None \
                    or amendment.get(
                        "amendment_record_sha256") is None:
                _finding(findings, "root_field_unbacked", "E4",
                         "e4.schema_amendment",
                         "Recorded amendment needs its record path "
                         "and hash. A root field amendment never "
                         "rides this record silently.")

    e5 = _sec(record, "e5")
    allowed = _rows(e5.get("allowed_evidence"))
    pairs = [(row.get("root"), row.get("path")) for row in allowed]
    if pairs != sorted(pairs, key=lambda p: (str(p[0]), str(p[1]))):
        _finding(findings, "allowed_set_unsorted", "E5",
                 "e5.allowed_evidence",
                 "Allowed evidence rows do not sort by root, then "
                 "path.")
    if len(set(pairs)) != len(pairs):
        _finding(findings, "allowed_set_duplicated", "E5",
                 "e5.allowed_evidence",
                 "Duplicate root and path pair in the allowed set.")
    paths = {row.get("path") for row in allowed}
    for required in ("slips.json", "board_generation.json",
                     "arbiter_record.json",
                     "checklist_prebooking.json"):
        if required not in paths:
            _finding(findings, "folder_allowed_set", "E5",
                     "e5.allowed_evidence",
                     "Allowed set does not include %s as a root and "
                     "path pair. A set named only as a folder, a "
                     "glob, or a count stops at E5." % required)
    banned = {"directive_matrix_binder.json",
              "directive_matrix_source.json",
              "directive_decision_record.md",
              "directive_matrix_binder.superseded.json"}
    if paths & banned:
        _finding(findings, "self_evidence_ban_broken", "E5",
                 "e5.allowed_evidence",
                 "Allowed evidence names %s. Binder, matrix "
                 "source, decision record, and prior binder are "
                 "never row evidence for themselves."
                 % sorted(paths & banned))
    early = e5.get("early_merge_sentence")
    if isinstance(early, dict):
        if early.get("state") == "quoted" and not _valid_string(
                early.get("sentence")):
            _finding(findings, "early_refusal_wrong", "E5",
                     "e5.early_merge_sentence",
                     "Quoted early sentence state needs the plain "
                     "sentence that early booking is blocked by "
                     "design after S3.")
        if early.get("state") == "owed_in_merge_record" \
                and early.get("sentence") is not None:
            _finding(findings, "early_refusal_wrong", "E5",
                     "e5.early_merge_sentence",
                     "Owed early sentence state needs a null "
                     "sentence naming the debt in the open.")

    e6 = _sec(record, "e6")
    bookers = _rows(e6.get("bookers"))
    if [row.get("booker_path") for row in bookers] != BOOKER_PATHS:
        _finding(findings, "booker_rows_wrong", "E6", "e6.bookers",
                 "Booker rows are not the four bookers in fixed "
                 "order, none omitted, duplicated, or reordered.")
    for index, row in enumerate(bookers[:4]):
        call_site = row.get("call_site_today")
        if isinstance(call_site, dict):
            if isinstance(call_site.get("line_start"), int) \
                    and isinstance(call_site.get("line_end"), int) \
                    and call_site["line_end"] < call_site["line_start"]:
                _finding(findings, "call_site_wrong", "E6",
                         "e6.bookers",
                         "Call site line end is before line start "
                         "for %s." % row.get("booker_path"))
        for field in ("expected_head_source",
                      "repository_root_source"):
            source = row.get(field)
            if isinstance(source, dict):
                refused = source.get("kind") == \
                    "refused_no_trustworthy_source"
                if refused and not _valid_string(
                        source.get("refusal_code")):
                    _finding(findings, "untrustworthy_head_source",
                             "E6", "e6.bookers",
                             "Booker %s %s is refused with no "
                             "refusal code named before code."
                             % (row.get("booker_path"), field))
                if not refused and source.get(
                        "refusal_code") is not None:
                    _finding(findings, "untrustworthy_head_source",
                             "E6", "e6.bookers",
                             "Booker %s %s is supplied beside a "
                             "refusal code. Binder-derived, "
                             "suite-derived, and guessed sources "
                             "have no lawful kind."
                             % (row.get("booker_path"), field))
        expected_scope = "early_refused" if index == 2 else "main"
        if row.get("binder_scope") != expected_scope:
            _finding(findings, "binder_scope_wrong", "E6",
                     "e6.bookers",
                     "Booker %s binder scope is not %s. The early "
                     "row carries the early refusal; the others "
                     "judge the main binder."
                     % (row.get("booker_path"), expected_scope))
        statement = row.get("same_main_binder_statement")
        if index == 3:
            if not _valid_string(statement) \
                    or "same main binder" not in statement \
                    or "same composition" not in statement:
                _finding(findings, "feeling_statement_missing", "E6",
                         "e6.bookers",
                         "Feeling Lucky same main binder same "
                         "composition statement is absent or wider "
                         "reading is hidden.")
        elif statement is not None:
            _finding(findings, "feeling_statement_missing", "E6",
                     "e6.bookers",
                     "Same main binder statement sits on %s; it "
                     "belongs only on the Feeling Lucky row."
                     % row.get("booker_path"))

    e8 = _sec(record, "e8")
    largest = e8.get("largest_lawful_artefact")
    deepest = e8.get("deepest_lawful_json")
    byte_cap = e8.get("byte_cap")
    numerator = e8.get("headroom_numerator")
    denominator = e8.get("headroom_denominator")
    if isinstance(largest, dict) \
            and isinstance(largest.get("byte_count"), int) \
            and isinstance(byte_cap, int) \
            and isinstance(numerator, int) \
            and isinstance(denominator, int) and denominator > 0:
        if byte_cap <= largest["byte_count"] or \
                byte_cap * denominator < largest["byte_count"] \
                * numerator:
            _finding(findings, "cap_without_inventory", "E8",
                     "e8.byte_cap",
                     "Byte cap %s does not sit above the largest "
                     "lawful artefact %s by the stated headroom "
                     "multiple %s/%s. A cap with no measured basis "
                     "or at or below a lawful artefact stops at E8."
                     % (byte_cap, largest["byte_count"], numerator,
                        denominator))
    if isinstance(deepest, dict) \
            and isinstance(deepest.get("depth"), int) \
            and isinstance(e8.get("depth_cap"), int) \
            and e8["depth_cap"] <= deepest["depth"]:
        _finding(findings, "cap_without_inventory", "E8",
                 "e8.depth_cap",
                 "Depth cap does not sit above the deepest lawful "
                 "nesting.")
    measured = e8.get("measured_from")
    if isinstance(measured, dict):
        if measured.get("kind") == "predecessor" and (
                measured.get("commit") != predecessor
                or measured.get("artefact") is not None):
            _finding(findings, "cap_without_inventory", "E8",
                     "e8.measured_from",
                     "Inventory measured from predecessor needs "
                     "commit equal to P and artefact null. Caps "
                     "come from lawful artefacts, never round "
                     "numbers.")
        if measured.get("kind") == "copied_run_folder" and (
                measured.get("commit") is not None
                or measured.get("artefact") is None):
            _finding(findings, "cap_without_inventory", "E8",
                     "e8.measured_from",
                     "Inventory measured from a copied run folder "
                     "needs commit null and the artefact named.")
    failure_codes = e8.get("failure_codes")
    if isinstance(failure_codes, dict) and failure_codes.get(
            "oversize") == failure_codes.get("over_deep"):
        _finding(findings, "cap_failure_code_missing", "E8",
                 "e8.failure_codes",
                 "Oversize and over-deep failure codes must differ "
                 "and fail by name, never crash or truncate into "
                 "a pass.")
    robustness = _rows(e8.get("robustness_cases"))
    robust_ids = [row.get("case_id") for row in robustness]
    if len(set(robust_ids)) != len(robust_ids) or set(robust_ids) & (
            set(GENERIC_IDS) | set(D06_IDS)):
        _finding(findings, "robustness_folded", "E8",
                 "e8.robustness_cases",
                 "Robustness case identifiers are duplicated or "
                 "collide with the 70 entry suite. Robustness "
                 "prints separately and never joins the 70.")

    e9 = _sec(record, "e9")
    if e9.get("policy_bound_commit") != predecessor:
        _finding(findings, "policy_bound_wrong", "E9",
                 "e9.policy_bound_commit",
                 "Policy table is not bound to predecessor P. It "
                 "is never read from binder bytes.")
    widening = e9.get("d06_widening")
    accepted = isinstance(widening, dict) and widening.get(
        "state") == "accepted"
    if isinstance(widening, dict):
        if accepted and widening.get("fallback_statement") is not None:
            _finding(findings, "d06_widening_wrong", "E9",
                     "e9.d06_widening",
                     "Accepted D06 widening needs a null fallback "
                     "statement. The slot never builds both "
                     "readings and picks later.")
        if widening.get("state") == "rejected_fallback" \
                and not _valid_string(
                    widening.get("fallback_statement")):
            _finding(findings, "d06_widening_wrong", "E9",
                     "e9.d06_widening",
                     "Rejected D06 widening needs the fallback "
                     "statement naming unproven on complete proof.")
    rows = _rows(e9.get("rows"))
    if [row.get("row_id") for row in rows] != [
            "D%02d" % n for n in range(1, 21)]:
        _finding(findings, "policy_rows_wrong", "E9", "e9.rows",
                 "Policy rows are not D01 to D20 in order.")
    for row in rows:
        row_id = row.get("row_id")
        if row_id not in CLEAR_PATHS:
            continue
        narrow = row_id in ("D08", "D17", "D19") or (
            row_id == "D06" and accepted)
        expected = {
            "clear_path": CLEAR_PATHS[row_id],
            "proven_narrow": narrow,
            "hard_gate": row_id in ("D03", "D05", "D10", "D13"),
            "live_pending_after_lift": row_id == "D18",
            "plain_proven_forbidden": row_id == "D06",
            "pending_derives_blocking": row_id == "D06",
        }
        wrong = [field for field, value in expected.items()
                 if row.get(field) != value]
        if narrow and not _valid_string(row.get("proven_narrow_bound")):
            wrong.append("proven_narrow_bound")
        if not narrow and row.get("proven_narrow_bound") is not None:
            wrong.append("proven_narrow_bound")
        if row_id == "D06" and narrow:
            bound = str(row.get("proven_narrow_bound") or "")
            if not all(word in bound for word in (
                    "judge invocation", "class coverage",
                    "degraded")):
                wrong.append("proven_narrow_bound")
        if row_id == "D12":
            if not (isinstance(row.get("proof_artefact_sha256"), str)
                    and _HASH_RE.match(
                        row["proof_artefact_sha256"])):
                wrong.append("proof_artefact_sha256")
        elif row.get("proof_artefact_sha256") is not None:
            wrong.append("proof_artefact_sha256")
        if row_id in ("D09", "D14"):
            if not _valid_string(row.get("full_close_statement")):
                wrong.append("full_close_statement")
        elif row.get("full_close_statement") is not None:
            wrong.append("full_close_statement")
        if wrong:
            _finding(findings, "plain_proven_d06" if row_id == "D06"
                     else "policy_row_wrong", "E9", "e9.rows",
                     "Policy row %s breaks the fixed lawful values "
                     "at %s. Plain proven for D06, live pending "
                     "for any row but D18, or a wider narrow claim "
                     "stops at E9." % (row_id, wrong))

    e10 = _sec(record, "e10")
    if e10.get("permanent_claim_at_merge") is not False:
        _finding(findings, "permanent_claim_at_merge", "E10",
                 "e10.permanent_claim_at_merge",
                 "Permanent is claimed at merge. Permanent waits "
                 "for the first live board through the caller and "
                 "the delivery recheck.")
    sentences = e10.get("claim_sentences")
    if isinstance(sentences, dict):
        wired = str(sentences.get("booking_gate_wired") or "")
        if not all(word in wired for word in (
                "bad binder refused", "lawful binder",
                "codes zero")):
            _finding(findings, "claim_boundary_incomplete", "E10",
                     "e10.claim_sentences.booking_gate_wired",
                     "Booking gate wired sentence may claim only a "
                     "bad binder refused, a lawful binder passing, "
                     "and a held board judged with codes zero.")
        boundary = str(sentences.get("permanent_boundary") or "")
        if "first live board" not in boundary \
                or "delivery recheck" not in boundary:
            _finding(findings, "claim_boundary_incomplete", "E10",
                     "e10.claim_sentences.permanent_boundary",
                     "Permanent boundary sentence does not state "
                     "that permanent waits for the first live board "
                     "and the delivery recheck.")
        offered = bundle.get("merge_claim")
        if offered is not None and sentences.get(
                "merge_record_claim") != offered:
            _finding(findings, "merge_claim_mismatch", "E10",
                     "e10.claim_sentences.merge_record_claim",
                     "Merge record claim offered beside the record "
                     "does not compare word for word with the "
                     "record sentence. A wider claim stops the "
                     "merge claim and never widens entry.")
    recheck = e10.get("delivery_recheck")
    if isinstance(recheck, dict):
        if recheck.get("state") == "owed" and (
                recheck.get("seam_files") or recheck.get("test_names")
                or not _valid_string(recheck.get("owed_statement"))):
            _finding(findings, "delivery_recheck_wrong", "E10",
                     "e10.delivery_recheck",
                     "Owed delivery recheck needs empty seam and "
                     "test arrays and the owed statement naming it "
                     "before any permanent claim.")
        if recheck.get("state") == "included" and (
                not recheck.get("seam_files")
                or not recheck.get("test_names")
                or recheck.get("owed_statement") is not None):
            _finding(findings, "delivery_recheck_wrong", "E10",
                     "e10.delivery_recheck",
                     "Included delivery recheck needs non-empty "
                     "seam and test arrays and a null owed "
                     "statement.")


def _check_e11(record, findings):
    e11 = _sec(record, "e11")
    for number in range(1, 9):
        line = e11.get("line_%d" % number)
        if isinstance(line, dict) and line.get("accepted") is not True:
            _finding(findings, "e11_line_not_accepted", "E11",
                     "e11.line_%d.accepted" % number,
                     "E11 line %d is not accepted. An unaccepted, "
                     "unsigned, softened, or side-file line stops "
                     "at E11." % number)
    line1 = e11.get("line_1")
    if isinstance(line1, dict):
        mapping = [(row.get("evidence_id"), row.get("source_kind"),
                    row.get("required_for"))
                   for row in _rows(line1.get("required_for_mapping"))]
        if mapping != REQUIRED_FOR:
            _finding(findings, "required_for_mapping_wrong", "E11",
                     "e11.line_1.required_for_mapping",
                     "Required-for mapping is not the fixed twelve "
                     "rows D06-E01 to D06-E12. No D06 item uses "
                     "disposition and no other required item is "
                     "allowed.")
    line6 = e11.get("line_6")
    if isinstance(line6, dict):
        backward = line6.get("backward_verdict")
        if isinstance(backward, dict):
            hard = [row.get("row_id") for row in _rows(
                backward.get("hard_gate_rows"))]
            if hard != ["D03", "D05", "D10", "D13"]:
                _finding(findings, "backward_refusal_wrong", "E11",
                         "e11.line_6.backward_verdict",
                         "Backward verdict hard gate rows are not "
                         "D03, D05, D10, D13 in order with zero "
                         "counts and empty row verdicts. Nothing "
                         "derives under the wrong schema.")
        refreeze = line6.get("refreeze_requirements")
        if isinstance(refreeze, dict) and any(
                value is not True for value in refreeze.values()):
            _finding(findings, "edited_binder_refreeze", "E11",
                     "e11.line_6.refreeze_requirements",
                     "Refreeze requirements are not all true. "
                     "Editing a version 2 binder into version 3 "
                     "is a false provenance claim even where every "
                     "hash then recomputes.",
                     shape_id="S3V3-03")
    line7 = e11.get("line_7")
    if isinstance(line7, dict):
        items = line7.get("items")
        rows = items if isinstance(items, list) else []
        ids = [row.get("evidence_id") for row in rows
               if isinstance(row, dict)]
        if ids != ["D06-E%02d" % i for i in range(1, 13)]:
            _finding(findings, "producer_items_wrong", "E11",
                     "e11.line_7.items",
                     "Producer items do not name D06-E01 to "
                     "D06-E12 in order.")
        for row in rows:
            if not isinstance(row, dict):
                continue
            for field in ("artefact_field_path", "stop_reason"):
                value = row.get(field)
                if isinstance(value, dict) and "predicate" in value:
                    _finding(findings, "predicate_on_wire", "E11",
                             "e11.line_7.items",
                             "Predicate object named as the judged "
                             "value for %s. A predicate is never "
                             "wire format and nobody adds a "
                             "predicate grammar."
                             % row.get("evidence_id"),
                             shape_id="S3V3-04")
            _pair(findings, "E11", "e11.line_7.items",
                  row.get("artefact_field_path"),
                  row.get("stop_reason"),
                  "Producer item %s field path and stop reason "
                  "form one pair." % row.get("evidence_id"))
            path = row.get("artefact_field_path")
            if isinstance(path, str) and not path.startswith("/"):
                _finding(findings, "producer_field_wrong", "E11",
                         "e11.line_7.items",
                         "Producer item %s names no JSON pointer "
                         "artefact field." % row.get("evidence_id"))


def _check_cases(rows, expected_ids, label, findings):
    ids = [row.get("case_id") for row in rows]
    if ids != expected_ids:
        missing = [i for i in expected_ids if i not in ids]
        duplicated = sorted({i for i in ids if ids.count(i) > 1})
        _finding(findings, "case_identifiers_wrong", "E13",
                 "e13.%s_cases" % label,
                 "Case identifiers wrong. Missing %s, duplicated "
                 "%s. Right total with wrong identifiers has not "
                 "run the suite." % (missing, duplicated))
    for row in rows:
        case_id = row.get("case_id")
        if label == "generic":
            if case_id in ("generic-38", "generic-46"):
                kind = "no_move"
            elif case_id == "generic-clean-pass":
                kind = "clean_control"
            else:
                kind = "refusal"
        else:
            kind = {"D06-C0": "clean_control",
                    "D06-07a": "no_move"}.get(case_id, "refusal")
        if row.get("kind") != kind:
            _finding(findings, "case_kind_wrong", "E13",
                     "e13.%s_cases" % label,
                     "Case %s kind is %s, fixed kind is %s. No-move "
                     "cases are never refusals or clean controls."
                     % (case_id, row.get("kind"), kind))
        expected = row.get("expected_code_set")
        if isinstance(expected, list):
            if kind == "clean_control" and expected:
                _finding(findings, "case_code_set_wrong", "E13",
                         "e13.%s_cases" % label,
                         "Clean control %s carries a refusal code."
                         % case_id)
            if kind != "clean_control" and not expected:
                _finding(findings, "case_code_set_wrong", "E13",
                         "e13.%s_cases" % label,
                         "Case %s expects no code. Empty is allowed "
                         "only on a clean control row." % case_id)
        derived_null = case_id == "generic-51"
        for field in ("derived_status", "derived_disposition",
                      "status_counts", "disposition_counts"):
            if derived_null and row.get(field) is not None:
                _finding(findings, "case_51_shape_wrong", "E13",
                         "e13.generic_cases",
                         "Generic-51 %s must be null. Nothing "
                         "derives under the wrong schema." % field,
                         shape_id="S3V3-02")
            if not derived_null and row.get(field) is None:
                _finding(findings, "case_derived_missing", "E13",
                         "e13.%s_cases" % label,
                         "Case %s %s is null outside generic-51."
                         % (case_id, field))
        for field in ("zero_counts", "empty_row_verdicts"):
            if row.get(field) is not derived_null:
                _finding(findings, "case_51_shape_wrong", "E13",
                         "e13.%s_cases" % label,
                         "Case %s %s must be %s. Zero counts and "
                         "empty row verdicts belong to generic-51 "
                         "alone." % (case_id, field, derived_null))
        for field, keys in (
                ("status_counts",
                 ("proven", "proven_narrow", "unproven", "violated")),
                ("disposition_counts",
                 ("proven", "proven_narrow_rechecked",
                  "ruled_for_board", "live_proof_pending_after_lift",
                  "blocking"))):
            counts = row.get(field)
            if isinstance(counts, dict) and all(
                    isinstance(counts.get(k), int)
                    and not isinstance(counts.get(k), bool)
                    for k in keys) and sum(
                    counts[k] for k in keys) != 20:
                _finding(findings, "counts_mismatch", "E13",
                         "e13.%s_cases" % label,
                         "Case %s %s does not sum to 20."
                         % (case_id, field))


def _check_e12_e13(record, findings):
    e12 = _sec(record, "e12")
    entries = _rows(e12.get("registry_entries"))
    codes = [row.get("code") for row in entries
             if isinstance(row.get("code"), str)]
    if codes != sorted(codes):
        _finding(findings, "registry_unsorted", "E12",
                 "e12.registry_entries",
                 "Registry entries do not sort by code.")
    if len(set(codes)) != len(codes):
        _finding(findings, "registry_code_duplicated", "E12",
                 "e12.registry_entries",
                 "A registry code is duplicated.")
    by_code = {row.get("code"): row for row in entries}
    for code, path in sorted(D06_REGISTRY_PATHS.items()):
        row = by_code.get(code)
        if row is None:
            _finding(findings, "registry_code_missing", "E12",
                     "e12.registry_entries",
                     "Registry line for %s is missing while a case "
                     "expects it. The orphan stops at E12." % code,
                     shape_id="S3V3-05" if code in (
                         "field_type_invalid",
                         "schema_version_unsupported_for_decision")
                     else None)
        elif row.get("field_path") != path:
            _finding(findings, "registry_field_path_wrong", "E12",
                     "e12.registry_entries",
                     "Registry code %s field path is %s, fixed "
                     "path is %s." % (code, row.get("field_path"),
                                      path))
    for code in REUSED_CODES:
        if code not in by_code:
            _finding(findings, "registry_code_missing", "E12",
                     "e12.registry_entries",
                     "Reused registry code %s is missing. Reused "
                     "codes stand unchanged, never renamed." % code)
    anchors = _rows(e12.get("anchors"))
    actual_anchors = [(row.get("case_id"),
                       row.get("expected_code_set"),
                       row.get("zero_counts"),
                       row.get("empty_row_verdicts"),
                       row.get("mutated_field_path"))
                      for row in anchors]
    if actual_anchors != [(a[0], sorted(a[1]), a[2], a[3], a[4])
                          for a in ANCHORS]:
        _finding(findings, "anchor_code_set_wrong", "E12",
                 "e12.anchors",
                 "Anchors are not the five fixed rows in order "
                 "with exact expected sets. Containment is not "
                 "equality and a wider or narrower set stops.")

    e13 = _sec(record, "e13")
    generic = _rows(e13.get("generic_cases"))
    d06 = _rows(e13.get("d06_cases"))
    _check_cases(generic, GENERIC_IDS, "generic", findings)
    _check_cases(d06, D06_IDS, "d06", findings)
    all_rows = generic + d06
    recomputed = {
        "total": len(all_rows),
        "refusals": sum(1 for r in all_rows
                        if r.get("kind") == "refusal"),
        "no_move": sum(1 for r in all_rows
                       if r.get("kind") == "no_move"),
        "clean": sum(1 for r in all_rows
                     if r.get("kind") == "clean_control"),
    }
    if recomputed != {"total": 70, "refusals": 65, "no_move": 3,
                      "clean": 2}:
        _finding(findings, "case_arithmetic_wrong", "E13",
                 "e13.arithmetic",
                 "Arithmetic recomputed from identifiers and "
                 "kinds is %s, expected 70 entries, 65 refusals, "
                 "3 no-move assertions, 2 clean controls."
                 % recomputed)
    builder = e13.get("builder")
    if isinstance(builder, dict) and builder.get(
            "case_51_resigning_cures_fault") is not False:
        _finding(findings, "case51_claims_pass", "E13",
                 "e13.builder.case_51_resigning_cures_fault",
                 "Builder line claims re-signing cures generic-51. "
                 "Case 51 is the one case where re-signing must "
                 "not cure the fault; the schema name is the "
                 "fault.", shape_id="S3V3-02")
    expected_counts = {
        "case_9_counts": {
            "status_counts": {"proven": 15, "proven_narrow": 2,
                              "unproven": 2, "violated": 1},
            "disposition_counts": {
                "proven": 15, "proven_narrow_rechecked": 2,
                "ruled_for_board": 0,
                "live_proof_pending_after_lift": 1, "blocking": 2}},
        "baseline_counts": {
            "status_counts": {"proven": 16, "proven_narrow": 2,
                              "unproven": 2, "violated": 0},
            "disposition_counts": {
                "proven": 16, "proven_narrow_rechecked": 2,
                "ruled_for_board": 1,
                "live_proof_pending_after_lift": 1, "blocking": 0}},
    }
    for field, expected in expected_counts.items():
        if e13.get(field) != expected:
            _finding(findings, "counts_mismatch", "E13",
                     "e13." + field,
                     "%s is not the fixed count set. Case 9 counts "
                     "and baseline counts are never merged, and "
                     "the baseline is synthetic, never the current "
                     "matrix census." % field)
    e8 = _sec(record, "e8")
    robust_ids = sorted(row.get("case_id") for row in _rows(
        e8.get("robustness_cases"))
        if isinstance(row.get("case_id"), str))
    if e13.get("robustness_case_ids") != robust_ids:
        _finding(findings, "robustness_folded", "E13",
                 "e13.robustness_case_ids",
                 "Robustness case identifiers do not name exactly "
                 "the E8 robustness cases. Robustness prints "
                 "separately and never joins the 70.")
    # Registry cross-check both ways, from identifiers not counts.
    expected_by = {}
    for row in all_rows:
        expected = row.get("expected_code_set")
        if isinstance(expected, list):
            for code in expected:
                if isinstance(code, str):
                    expected_by.setdefault(code, []).append(
                        row.get("case_id"))
    for code in sorted(set(expected_by) - set(by_code)):
        _finding(findings, "registry_orphan_code", "E12",
                 "e12.registry_entries",
                 "Expected code %s has no registry line with a "
                 "field path. The orphan stops at E12." % code,
                 shape_id="S3V3-05" if code in (
                     "field_type_invalid",
                     "schema_version_unsupported_for_decision")
                 else None)
    for row in entries:
        code = row.get("code")
        listed = row.get("expected_by_case_ids")
        actual = sorted(expected_by.get(code, []))
        if isinstance(listed, list) and listed != actual:
            _finding(findings, "registry_case_mismatch", "E12",
                     "e12.registry_entries",
                     "Registry code %s lists expected cases %s, "
                     "the case lists name %s."
                     % (code, listed, actual))
        if not actual:
            reason = row.get("outside_case_reason")
            surface = row.get("caller_surface")
            if not _valid_string(reason) \
                    or not _valid_string(surface) \
                    or reason.strip().lower() == "future use":
                _finding(findings, "registry_code_unproven", "E12",
                         "e12.registry_entries",
                         "Registry code %s is expected by no case "
                         "and carries no outside reason naming the "
                         "caller surface where it fires." % code)
        elif row.get("outside_case_reason") is not None \
                or row.get("caller_surface") is not None:
            _finding(findings, "registry_case_mismatch", "E12",
                     "e12.registry_entries",
                     "Registry code %s is expected by cases beside "
                     "outside fields. Exactly one shape holds per "
                     "entry." % code)
    by_id = {row.get("case_id"): row for row in all_rows}
    for case_id, expected, _zero, _empty, _path in ANCHORS:
        row = by_id.get(case_id) or {}
        if sorted(row.get("expected_code_set") or []) \
                != sorted(expected):
            _finding(findings, "anchor_code_set_wrong", "E13",
                     "e13.cases",
                     "Case %s expects %s, exact anchor set is %s."
                     % (case_id, row.get("expected_code_set"),
                        sorted(expected)))


def _stale_scan(record, findings):
    count_positions = [
        ("E11", "e11.line_5.suite_entry_count",
         _sec(_sec(record, "e11"), "line_5").get("suite_entry_count")),
        ("E13", "e13.arithmetic.total_entries",
         _sec(_sec(record, "e13"), "arithmetic").get("total_entries")),
        ("E14", "e14.gate_line.suite_entry_count",
         _sec(_sec(record, "e14"), "gate_line").get(
             "suite_entry_count")),
    ]
    for section, path, value in count_positions:
        if value == 68 and not isinstance(value, bool):
            _finding(findings, "stale_count_68", section, path,
                     "Count 68 at %s is stale. The corrected suite "
                     "is 70 entries, and the record is superseded "
                     "whole, never edited in place." % path,
                     shape_id="S3V3-01" if section == "E11" else None)

    def walk(value, path):
        if isinstance(value, dict):
            for key in sorted(value, key=str):
                walk(value[key], "%s.%s" % (path, key) if path
                     else str(key))
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, "%s[%d]" % (path, index))
        elif isinstance(value, str) and re.search(r"\b68\b", value):
            if "superseded" in value and "70" in value:
                return
            _finding(findings, "stale_count_68", _label(path), path,
                     "Stale 68 at %s with no correction beside it. "
                     "A historical mention naming 68 as the "
                     "superseded count beside its correction is "
                     "lawful and read." % path)

    walk(record, "")


def _binder_layer(bundle, findings):
    binder = bundle.get("binder")
    if binder is None:
        return None
    if not isinstance(binder, dict):
        return {"code": "field_type_invalid", "field_path": "binder",
                "counts": None, "row_verdicts": None,
                "item_code": None}
    verdict = {"code": None, "counts": None, "row_verdicts": None,
               "item_code": None}
    if binder.get("edited_from_version2"):
        _finding(findings, "edited_binder_refreeze", "E11",
                 "binder.supersedes_binder_sha256",
                 "Edited version 2 binder offered as version 3 "
                 "with supersedes hash %s. No lawful binder "
                 "verdict derives." % binder.get(
                     "supersedes_binder_sha256"),
                 shape_id="S3V3-03")
        return verdict
    if binder.get("schema_version") != BINDER_SCHEMA:
        verdict.update({
            "code": "schema_version_unsupported_for_decision",
            "field_path": "schema_version", "counts": {},
            "row_verdicts": [], "structure_valid": False,
            "decision_ready": False, "present_rulings": False})
        return verdict
    att = binder.get("attestation")
    if isinstance(att, dict) and (
            att.get("copied_from")
            or att.get("scope_matches_gap_class_attested") is False):
        verdict.update({
            "code": "d06_ruling_scope_unattested",
            "field_path":
                "rows/D06/ruling/d06_ruling/"
                "scope_matches_gap_class_attested"})
        _finding(findings, "d06_ruling_scope_unattested", "E11",
                 "binder.attestation",
                 "Attestation copied from an earlier freeze or "
                 "absent. Version 2 had no attestation field to "
                 "copy honestly; the fix is a fresh readback and "
                 "refreeze, never an edited timestamp.",
                 shape_id="S3V3-07")
    items = binder.get("items")
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and isinstance(
                item.get("judged_value"), dict) and "predicate" in (
                item["judged_value"]):
            verdict["item_code"] = "field_value_mismatch"
    prior = bundle.get("prior_binder")
    supersedes = binder.get("supersedes_binder_sha256")
    if isinstance(supersedes, str) and prior is not None:
        data = prior if isinstance(prior, (bytes, bytearray)) \
            else canonical_json_bytes(prior)
        if sha256_hex(bytes(data)) != supersedes:
            _finding(findings, "supersedes_hash_mismatch", "E11",
                     "binder.supersedes_binder_sha256",
                     "Binder supersedes hash does not recompute "
                     "from prior binder bytes. Entry and binder "
                     "supersede chains stay apart and are never "
                     "conflated.")
    return verdict


def _check_e14(record, findings):
    e0 = _sec(record, "e0")
    e14 = _sec(record, "e14")
    signatures = _rows(e14.get("signatures"))
    kinds = [row.get("role_kind") for row in signatures]
    if kinds != ["slot_owner", "independent_reviewer",
                 "security_reviewer"]:
        _finding(findings, "signature_roles_wrong", "E14",
                 "e14.signatures",
                 "Signature rows are not slot owner, independent "
                 "reviewer, security reviewer in that order.")
    expected_roles = [e0.get("slot_owner_role"),
                      e0.get("independent_reviewer_role"),
                      e0.get("security_reviewer_role")]
    if [row.get("role_id") for row in signatures] != expected_roles:
        _finding(findings, "signature_roles_wrong", "E14",
                 "e14.signatures",
                 "Signature role identifiers do not match the E0 "
                 "slot owner, independent reviewer, and security "
                 "reviewer roles.")
    if expected_roles[0] is not None \
            and expected_roles[0] == expected_roles[1]:
        _finding(findings, "owner_equal_reviewer", "E14",
                 "e14.signatures",
                 "Owner equal to reviewer stops at E14.")
    digest = entry_record_sha256(record)
    if record.get("record_hash") != digest:
        _finding(findings, "record_hash_mismatch", "E14",
                 "record_hash",
                 "Record hash does not recompute under the schema "
                 "exclusion rule deleting record_hash and nulling "
                 "each signed_hash. Editing after signatures is a "
                 "second fault, never a repair.")
    filed = parse_wat_timestamp(e0.get("filed_at_wat"))
    for index, row in enumerate(signatures):
        if row.get("signed_hash") != digest:
            _finding(findings, "signature_hash_mismatch", "E14",
                     "e14.signatures",
                     "Signature by %s cites a different hash than "
                     "the recomputed record hash."
                     % row.get("role_id"))
        signed = parse_wat_timestamp(row.get("signed_at_wat"))
        if signed is not None and filed is not None and signed < filed:
            _finding(findings, "signature_before_filed", "E14",
                     "e14.signatures",
                     "Signature by %s predates the E0 filed time."
                     % row.get("role_id"))
        expected_covers = ["e8_caps", "entry_decisions"] \
            if index == 2 else ["entry_decisions"]
        if row.get("covers") != expected_covers:
            _finding(findings, "signature_covers_wrong", "E14",
                     "e14.signatures",
                     "Signature by %s covers %s, exact covers are "
                     "%s. The security row covers caps and entry "
                     "decisions; owner and reviewer cover entry "
                     "decisions."
                     % (row.get("role_id"), row.get("covers"),
                        expected_covers))
    printed = e14.get("printed_verdict")
    if isinstance(printed, dict):
        kind = printed.get("kind")
        missing = _rows(printed.get("missing_lines"))
        keys = [(row.get("section"), row.get("line_id"))
                for row in missing]
        order = {key: i for i, key in enumerate(SECTION_KEYS)}
        if keys != sorted(keys, key=lambda k: (
                order.get(k[0], 99), str(k[1]))):
            _finding(findings, "printed_verdict_shape_wrong", "E14",
                     "e14.printed_verdict.missing_lines",
                     "Printed missing lines do not sort by section "
                     "in E0 to E14 order, then line identifier.")
        if len(set(keys)) != len(keys):
            _finding(findings, "printed_verdict_shape_wrong", "E14",
                     "e14.printed_verdict.missing_lines",
                     "Printed missing lines hold a duplicate "
                     "section and line pair.")
        for row in missing:
            for field in ("line_id", "proof_owed"):
                value = row.get(field)
                if isinstance(value, str) and (
                        ";" in value or "\n" in value):
                    _finding(findings, "printed_verdict_shape_wrong",
                             "E14", "e14.printed_verdict",
                             "Printed missing line %s holds a "
                             "semicolon or newline and breaks the "
                             "template." % field)
        void_fields = [printed.get("voiding_change"),
                       printed.get("superseded_record_sha256"),
                       printed.get("superseding_record_id")]
        work = printed.get("work_done_on_void_record")
        if kind == "complete" and (missing or any(
                v is not None for v in void_fields) or work):
            _finding(findings, "printed_verdict_shape_wrong", "E14",
                     "e14.printed_verdict",
                     "Printed complete needs empty missing lines, "
                     "null void fields, and an empty work list.")
        if kind == "stopped" and (not missing or any(
                v is not None for v in void_fields) or work):
            _finding(findings, "printed_verdict_shape_wrong", "E14",
                     "e14.printed_verdict",
                     "Printed stopped needs a non-empty missing "
                     "lines array and null void fields with an "
                     "empty work list.")
        if kind == "void" and any(v is None for v in void_fields):
            _finding(findings, "printed_verdict_shape_wrong", "E14",
                     "e14.printed_verdict",
                     "Printed void needs the voiding change, old "
                     "record hash, and superseding record "
                     "identifier, with missing lines still listed.")
        line = printed.get("line")
        if isinstance(line, str) and line != _printed_template(
                printed):
            _finding(findings, "printed_verdict_mismatch", "E14",
                     "e14.printed_verdict.line",
                     "Printed line does not equal the template "
                     "built from its own fields character for "
                     "character. A paraphrased verdict or a wider "
                     "claim appended to the line stops at E14.")
    return digest


def _printed_template(printed):
    kind = printed.get("kind")
    missing = _rows(printed.get("missing_lines"))
    entries = "; ".join(
        "%s/%s (%s)" % (row.get("section"), row.get("line_id"),
                        row.get("proof_owed")) for row in missing)
    if kind == "complete":
        return COMPLETE_LINE
    if kind == "stopped":
        return "Entry stopped: %s. Code does not start." % entries
    if kind == "void":
        work = printed.get("work_done_on_void_record")
        work_text = "; ".join(work) if isinstance(work, list) \
            and work else "none recorded"
        line = ("Entry void: %s; old record hash %s; superseding "
                "record %s. Work done on the void record: %s."
                % (printed.get("voiding_change"),
                   printed.get("superseded_record_sha256"),
                   printed.get("superseding_record_id"), work_text))
        if missing:
            line += " Missing lines also found: %s." % entries
        return line
    return None


def _dedupe(findings):
    seen = set()
    out = []
    for finding in findings:
        key = (finding["code"], finding["section"],
               finding["field_path"], finding["shape_id"])
        if key in seen:
            continue
        seen.add(key)
        out.append(finding)
    return out


def evaluate_s3_entry(bundle, allow_synthetic=False):
    """Pure nine step judgement. See module docstring for boundary."""
    if not isinstance(bundle, dict):
        return _refusal(["bundle is not an object"])
    if bundle.get("synthetic") and not allow_synthetic:
        return _refusal(["synthetic bundle refused without the test "
                         "allowance"])
    context = bundle.get("context")
    if context is None:
        context = {}
    if not isinstance(context, dict):
        return _refusal(["bundle context is not an object"])
    evidence = bundle.get("evidence")
    if evidence is None:
        evidence = {}
    if not isinstance(evidence, dict):
        return _refusal(["bundle evidence is not an object"])
    before = bundle.get("input_hashes_before")
    after = bundle.get("input_hashes_after")
    if isinstance(before, dict) and isinstance(after, dict):
        moved = compare_hash_maps(before, after)
        if moved:
            return _refusal(
                ["judgement void by moved byte at %s" % path
                 for path in moved])
    record = bundle.get("record")
    if record is None and bundle.get("record_bytes") is not None:
        try:
            record = strict_load_json_bytes(bundle["record_bytes"],
                                            "entry record")
        except RefusalError as exc:
            return _refusal(exc.errors)
    if record is None:
        return _refusal(["missing entry record"])
    if not isinstance(record, dict):
        return _refusal(["entry record is not a JSON object"])
    findings = []
    steps = []

    def step(number, name, status="done"):
        steps.append({"step": number, "name": name, "status": status})

    def guarded(number, name, fn):
        try:
            fn()
        except Exception as exc:  # parseable shapes never crash
            _finding(findings, "evaluator_internal_fault", "E0",
                     "record",
                     "Evaluator fault %s during %s on a parseable "
                     "record. Judgement derives stopped with the "
                     "fault named, never a traceback and never "
                     "complete." % (type(exc).__name__, name))
        step(number, name)

    input_hashes = {}
    for path in sorted(evidence, key=str):
        data = _evidence_bytes(evidence, path)
        if data is not None:
            input_hashes[str(path)] = {
                "sha256": sha256_hex(data), "byte_count": len(data)}
    step(1, "freeze inputs and hash every artefact")
    refs = []
    guarded(2, "schema and artefact recompute",
            lambda: refs.extend(_validate_schema(record, findings)))
    guarded(2, "artefact references recomputed",
            lambda: _recompute_refs(refs, evidence, findings))
    steps.pop()  # one step 2 line, schema plus recompute
    missing_artefacts = bundle.get("missing_artefacts")
    if isinstance(missing_artefacts, list):
        named = {f["detail"] for f in findings
                 if f["code"] == "missing_evidence"}
        for path in missing_artefacts:
            if isinstance(path, str) and not any(
                    path in detail for detail in named):
                _finding(findings, "missing_evidence", "E0",
                         "bundle.artefacts",
                         "Listed bundle artefact %s is absent. A "
                         "missing listed artefact is a finding "
                         "input, never silently skipped." % path,
                         proof="Supply artefact %s in the bundle."
                               % path)
    e0 = _sec(record, "e0")
    evaluator_role = context.get("evaluator_role")
    owner_equal = bool(evaluator_role) and evaluator_role in (
        e0.get("slot_owner_role"), e0.get("record_author_role"))
    binder_verdict = None
    if owner_equal:
        _finding(findings, "owner_equal_evaluator", "E0",
                 "context.evaluator_role",
                 "Evaluator role equals slot owner or record "
                 "author. Evaluation stops before any section is "
                 "judged; dependent sections print blocked by "
                 "this named line.")
        for number, name in (
                (3, "E0 identity and supersede chain"),
                (4, "E1 predecessor"), (5, "E2 to E10 against P"),
                (6, "E11 E12 E13 and cross-check"),
                (7, "stale line scan and binder layer"),
                (8, "E14 signatures and verdict derivation"),
                (9, "void, detection point, and rehash")):
            step(number, name, "blocked")
    else:
        guarded(3, "E0 identity and supersede chain",
                lambda: _check_e0(record, evidence, bundle, findings))
        guarded(4, "E1 predecessor",
                lambda: _check_e1(record, evidence, bundle, findings))
        guarded(5, "E2 to E10 against P",
                lambda: _check_e2_to_e10(record, evidence, bundle,
                                         findings))

        def step6():
            _check_e11(record, findings)
            _check_e12_e13(record, findings)
        guarded(6, "E11 E12 E13 and cross-check", step6)

        def step7():
            nonlocal binder_verdict
            _stale_scan(record, findings)
            binder_verdict = _binder_layer(bundle, findings)
        guarded(7, "stale line scan and binder layer", step7)
        guarded(8, "E14 signatures and verdict derivation",
                lambda: _check_e14(record, findings))

    # Step 9: void and detection point, then printed comparison
    # against the whole derived verdict.
    findings = _dedupe(findings)
    void_state = None
    detection = context.get("detection")
    signatures = _rows(_sec(record, "e14").get("signatures"))
    signed_times = [parse_wat_timestamp(row.get("signed_at_wat"))
                    for row in signatures]
    signed_times = [t for t in signed_times if t is not None]
    if isinstance(detection, dict) and not owner_equal:
        change = parse_wat_timestamp(detection.get("change_at"))
        later = bool(detection.get("later_discovery"))
        if later or (change is not None and signed_times
                     and change > max(signed_times)):
            void_state = {
                "voiding_change": detection.get("voiding_change"),
                "old_record_hash": detection.get("old_record_hash")
                or entry_record_sha256(record),
                "superseding_record_id":
                    detection.get("superseding_record_id"),
                "work_on_void": detection.get("work_on_void")
                if isinstance(detection.get("work_on_void"), list)
                else [],
                "detection": "signed then changed or later "
                             "discovery",
            }
        elif findings and (change is None or not signed_times
                           or change == max(signed_times)):
            _finding(findings, "detection_point_unproven", "E14",
                     "context.detection.change_at",
                     "Detection point unproven: times cannot order "
                     "signing against the change, including a "
                     "change in the same second as the last "
                     "signature. Entry stopped with this line "
                     "named, never void by guess and never "
                     "complete.")
            findings = _dedupe(findings)
    if not owner_equal:
        step(9, "void, detection point, and rehash")

    derived_kind = "void" if void_state else (
        "stopped" if findings else "complete")
    printed = _sec(record, "e14").get("printed_verdict")
    if not owner_equal and isinstance(printed, dict):
        derived_missing = {
            (f["section"].lower(), f["code"]) for f in findings
            if f["code"] != "printed_verdict_mismatch"}
        printed_missing = {
            (row.get("section"), row.get("line_id"))
            for row in _rows(printed.get("missing_lines"))}
        mismatch = None
        if printed.get("kind") != derived_kind:
            mismatch = ("Printed kind %s beside derived %s. A "
                        "printed complete beside a derived stopped "
                        "or void is the smoothing fault this record "
                        "exists to prevent."
                        % (printed.get("kind"), derived_kind))
        elif derived_kind in ("stopped", "void") \
                and printed_missing != derived_missing:
            mismatch = ("Printed missing lines %s do not name "
                        "every derived line %s. A printed stopped "
                        "line omitting a found missing line, or "
                        "naming an extra line, stops at E14 beside "
                        "the difference."
                        % (sorted(printed_missing, key=str),
                           sorted(derived_missing, key=str)))
        elif derived_kind == "void" and (
                printed.get("voiding_change")
                != void_state["voiding_change"]
                or printed.get("superseding_record_id")
                != void_state["superseding_record_id"]
                or printed.get("work_done_on_void_record")
                != void_state["work_on_void"]
                or (isinstance(detection, dict)
                    and detection.get("old_record_hash")
                    and printed.get("superseded_record_sha256")
                    != detection["old_record_hash"])):
            mismatch = ("Printed void fields do not name every "
                        "change, hash, identifier, and work item "
                        "the derived void names.")
        if mismatch:
            _finding(findings, "printed_verdict_mismatch", "E14",
                     "e14.printed_verdict", mismatch)
            findings = _dedupe(findings)
            if not void_state:
                derived_kind = "stopped"
    derived = "entry " + derived_kind

    e1_missing = any(f["section"] == "E1"
                     and f["code"] == "missing_evidence"
                     for f in findings)
    section_rows = []
    for name in SECTIONS:
        own = [f for f in findings if f["section"] == name]
        if owner_equal and name != "E0":
            status, blocked_by = "blocked", "owner_equal_evaluator"
        elif e1_missing and name in (
                "E2", "E3", "E4", "E5", "E6", "E7", "E8", "E9",
                "E10") and not own:
            status, blocked_by = "blocked", "E1 missing_evidence"
        elif own:
            status, blocked_by = "stop", None
        else:
            status, blocked_by = "pass", None
        section_rows.append({"section": name, "status": status,
                             "blocked_by": blocked_by,
                             "findings": [f["code"] for f in own]})
    result = {
        "outcome": "judged",
        "derived_verdict": derived,
        "printed_verdict": printed if isinstance(printed, dict)
        else None,
        "binder_verdict": binder_verdict,
        "sections": section_rows,
        "findings": findings,
        "steps": steps,
        "void_state": void_state,
        "input_hashes": input_hashes,
        "record_sha256": entry_record_sha256(record),
        "unnamed_shape": any(f["shape_id"] is None for f in findings),
        "limits": LIMITS,
        "boundary": BOUNDARY,
        "errors": [],
    }
    result.update(_grants())
    return result


def load_bundle(bundle_path, bundle_root, output_path):
    """Wrapper side only. Returns (result, exit_code)."""
    root = Path(bundle_root).resolve()
    output = Path(output_path)
    manifest_path = Path(bundle_path)
    try:
        manifest_bytes = manifest_path.read_bytes()
    except OSError:
        return _refusal(["missing bundle manifest: %s" % bundle_path]), 2
    try:
        manifest = strict_load_json_bytes(manifest_bytes,
                                          "bundle manifest")
    except RefusalError as exc:
        return _refusal(exc.errors), 2
    if not isinstance(manifest, dict):
        return _refusal(["bundle manifest is not an object"]), 2
    if manifest.get("synthetic"):
        return _refusal(["synthetic bundle refused by the wrapper"]), 2
    artefacts = manifest.get("artefacts")
    if not isinstance(artefacts, list) or not artefacts:
        return _refusal(["bundle manifest names no artefacts"]), 2
    inputs = {}
    paths = {}
    missing = []
    seen_ids = set()
    seen_paths = set()
    for row in artefacts:
        if not isinstance(row, dict) \
                or not _valid_string(row.get("id")) \
                or not _valid_string(row.get("path")):
            return _refusal(["bundle artefact row lacks id or path"]), 2
        if row["id"] in seen_ids:
            return _refusal(
                ["duplicate artefact identifier refused: %s"
                 % row["id"]]), 2
        if row["path"] in seen_paths:
            return _refusal(
                ["duplicate artefact path refused: %s" % row["path"]]), 2
        seen_ids.add(row["id"])
        seen_paths.add(row["path"])
        candidate = (root / row["path"]).resolve()
        if root != candidate and root not in candidate.parents:
            return _refusal(
                ["path escape refused: %s" % row["path"]]), 2
        try:
            data = candidate.read_bytes()
        except OSError:
            if row["id"] == "entry_record":
                return _refusal(["missing entry record"]), 2
            missing.append(row["path"])
            paths[row["id"]] = candidate
            continue
        if row.get("sha256") and row["sha256"] != sha256_hex(data):
            return _refusal(
                ["artefact hash mismatch: %s" % row["id"]]), 2
        if row.get("byte_count") is not None \
                and row["byte_count"] != len(data):
            return _refusal(
                ["artefact byte count mismatch: %s" % row["id"]]), 2
        inputs[row["id"]] = (row["path"], data)
        paths[row["id"]] = candidate
    if "entry_record" not in inputs:
        return _refusal(["missing entry record"]), 2
    if output.resolve() in list(paths.values()) + [
            manifest_path.resolve()]:
        return _refusal(["output path equals an input path"]), 2
    before = {str(manifest_path.resolve()):
              sha256_hex(manifest_bytes)}
    for artefact_id, (rel_path, data) in inputs.items():
        before[str(paths[artefact_id])] = sha256_hex(data)
    evidence = {rel_path: data for artefact_id, (rel_path, data)
                in inputs.items() if artefact_id != "entry_record"}
    bundle = {
        "synthetic": False,
        "context": manifest.get("context"),
        "record_bytes": inputs["entry_record"][1],
        "evidence": evidence,
        "commit_graph": manifest.get("commit_graph"),
        "binder": manifest.get("binder"),
        "prior_binder": manifest.get("prior_binder"),
        "superseded_records": manifest.get("superseded_records"),
        "merge_claim": manifest.get("merge_claim"),
        "missing_artefacts": missing,
        "input_hashes_before": before,
    }
    result = evaluate_s3_entry(bundle, allow_synthetic=False)
    after = {}
    try:
        after[str(manifest_path.resolve())] = sha256_hex(
            manifest_path.read_bytes())
    except OSError:
        after[str(manifest_path.resolve())] = None
    for artefact_id, path in paths.items():
        if artefact_id not in inputs:
            continue
        try:
            after[str(path)] = sha256_hex(path.read_bytes())
        except OSError:
            after[str(path)] = None
    moved = compare_hash_maps(before, after)
    if moved:
        result = _refusal(
            ["judgement void by moved byte at %s" % path
             for path in moved])
    result["input_hashes_before"] = before
    result["input_hashes_after"] = after
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(canonical_json_bytes(result))
    return result, exit_code_for(result)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    options = {}
    index = 0
    while index < len(argv):
        if argv[index] in ("--bundle", "--root", "--output") \
                and index + 1 < len(argv):
            options[argv[index][2:]] = argv[index + 1]
            index += 2
        else:
            print("judgement refused: unknown argument %s" % argv[index])
            print(BOUNDARY)
            return 2
    if set(options) != {"bundle", "root", "output"}:
        print("judgement refused: --bundle, --root, and --output "
              "are all required")
        print(BOUNDARY)
        return 2
    result, code = load_bundle(options["bundle"], options["root"],
                               options["output"])
    print(render_verdict(result))
    print("No exit code is a merge, a lift, an enable, or ship "
          "permission.")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
