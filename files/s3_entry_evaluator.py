"""S3 entry evaluator, coordinator proof tool, lane 687.

Judges one S3 entry record, schema s3-entry-record-2, against its
bundle evidence under the lane 566 nine step recompute order and the
lane 572 slot checklist. It trusts no summary, printed verdict, count
in prose, or copied hash. Entry complete is entry proof for the S3
slot only: no exit code is a merge, a live claim, a halt lift, a
Peter ruling, ship permission, or wired controls, and every result
carries grants_merge, halt_lift, peter_ruling, ship_permission, and
controls_wired fixed false. Conditional ordering stands: S4 merges
before entry judgement, the S3 slot and binder version 3 are still
owed, and matrix rows are unchanged by this tool.

Outside the gate manifest. No pipeline, booker, delivery, scheduler,
or release path calls it. The pure core opens no file and reads no
clock, environment, network, or subprocess. Only the wrapper reads
the named bundle paths and writes the one output path named, hashing
every input before and after judging. A parseable record with schema
faults derives entry stopped or entry void by detection point and
never refuses. Only missing or unparseable bundle or record bytes, a
moved byte, a synthetic bundle without the test allowance, and path
escape refuse, exit 2 with no verdict derived.
"""

import copy
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

SCHEMA_NAME = "s3-entry-record-2"
OLD_SCHEMA_NAME = "s3-entry-record-1"
BINDER_SCHEMA = "matrix-held-evidence-binder-3"
VALIDATOR_SCHEMA = "matrix-binder-validator-3"
SOURCE_LANES = [546, 539, 532, 525, 543]
CHAIN_NAMES = ["grading", "health", "market", "S1", "S7", "S4"]
BOOKERS = ["main", "early", "api", "feeling_lucky"]
SECTIONS = ["E%d" % i for i in range(15)]
GENERIC_IDS = ["G-CLEAN"] + ["G%02d" % n for n in range(1, 53)]
D06_IDS = ["D06-C0", "D06-01a", "D06-01b", "D06-02", "D06-03a",
           "D06-03b", "D06-04", "D06-05", "D06-06", "D06-07a",
           "D06-07b", "D06-07c", "D06-08", "D06-09", "D06-10",
           "D06-11", "D06-12"]
D06_CODES = [
    "d06_uncovered_non_audit_ruled", "d06_ruling_scope_unattested",
    "d06_required_evidence_missing",
    "d06_proven_narrow_without_audit_live", "d06_expiry_event_missing",
    "d06_ruling_presented_under_failed_hard_gate",
    "d06_overall_words_mismatch", "d06_b3_note_missing",
    "d06_seed_manipulation",
]
REUSED_CODES = [
    "traceability_offered_as_proof", "missing_field",
    "field_value_mismatch", "counts_mismatch",
    "status_moved_without_evidence", "disposition_mismatch",
    "expiry_incomplete",
]
GENERIC_CODES = [
    "schema_version_unsupported_for_decision", "field_type_invalid",
    "contradictory_evidence_fail", "attestation_missing",
]
ANCHORS = {
    "G51": ["schema_version_unsupported_for_decision"],
    "G52": ["field_type_invalid"],
    "D06-06": ["d06_proven_narrow_without_audit_live",
               "status_moved_without_evidence", "disposition_mismatch"],
    "D06-11": ["d06_b3_note_missing"],
    "D06-12": ["field_value_mismatch", "d06_seed_manipulation"],
}
SECTION_FIELDS = {
    "E0": {"filed_at", "source_packets", "slot_owner_role",
           "independent_reviewer_role", "security_reviewer_role",
           "controls_order", "superseded_record_sha256",
           "no_earlier_record_statement", "slot_folder_listing"},
    "E1": {"predecessor_commit", "predecessor_tree", "predecessor_kind",
           "serial_chain", "commit_graph", "origin_readback_commit",
           "origin_readback_at", "live_sync_names", "manifest_names",
           "evidence_refs"},
    "E2": {"restacked_head", "range_diff_sha256", "hunks",
           "semantic_repairs", "evidence_refs"},
    "E3": {"production_callers", "legacy_callers", "test_callers",
           "grep_sha256", "deletion_decision", "widening_files",
           "evidence_refs"},
    "E4": {"pinned_constants", "freeze_duty_owner",
           "decision_copy_hash_check", "root_fields_added",
           "amendment_record_sha256"},
    "E5": {"allowed_set", "refusal_code", "self_evidence_ban",
           "early_refusal_code", "early_merge_sentence"},
    "E6": {"bookers", "feeling_lucky_statement", "early_refusal_code"},
    "E7": {"extractor_registry_version", "non_json_artefacts",
           "json_artefacts", "refusal_code"},
    "E8": {"inventory", "byte_cap", "depth_cap", "cap_multiple",
           "cap_owner_role", "oversize_code", "overdeep_code",
           "robustness_cases_separate", "suite_count"},
    "E9": {"policy_rows", "plain_proven_d06_forbidden"},
    "E10": {"claim_sentences", "merge_claim", "permanent_claim",
            "journal_stamp_field", "journal_refusal_code"},
    "E11": {"table_sizes", "expiry", "result_spelling", "attestation",
            "suite_count", "binder_schema", "validator_schema",
            "backward_refusal", "producer_items", "generic_code",
            "d06_code_count", "refreeze"},
    "E12": {"registry"},
    "E13": {"generic_cases", "d06_cases", "counts",
            "case51_expectation", "builder_resigning_rule",
            "synthetic_fixture_labelled"},
    "E14": {"signatures", "gate_line", "suite_count"},
}
NULLABLE_PATHS = {
    "record_hash", "E0.superseded_record_sha256",
    "E0.no_earlier_record_statement", "E4.amendment_record_sha256",
    "E11.expiry.expiry_wat", "E11.attestation.copied_from",
    "E11.refreeze.supersedes_binder_sha256",
}
LIMITS = [
    "Bytes cannot prove an evidence artefact tells the truth about "
    "the outside world.",
    "The validator cannot judge ruling prose scope.",
    "A structured fill can state a true thing about the wrong head. "
    "This evaluator judges the record against its bundle.",
    "Entry complete is entry proof for the S3 slot only. It grants "
    "no merge, no live claim, no halt lift, and no Peter ruling.",
]
BOUNDARY = ("Entry complete grants no merge, no live claim, no halt "
            "lift, and no Peter ruling.")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
_WAT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+01:00$")


class RefusalError(Exception):
    def __init__(self, errors):
        super().__init__("; ".join(errors))
        self.errors = list(errors)


def canonical_json_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=False, allow_nan=False) + "\n"
            ).encode("utf-8")


def sha256_hex(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def entry_record_sha256(record):
    probe = copy.deepcopy(record)
    if isinstance(probe, dict):
        probe.pop("record_hash", None)
        try:
            for sig in probe["sections"]["E14"]["signatures"]:
                if isinstance(sig, dict):
                    sig["signed_hash"] = None
        except (KeyError, TypeError):
            pass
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
    moved = []
    for path in sorted(set(before) | set(after)):
        if before.get(path) != after.get(path):
            moved.append(path)
    return moved


def is_ancestor(graph, ancestor, descendant):
    if not isinstance(graph, dict):
        return False
    seen, stack = set(), [descendant]
    while stack:
        node = stack.pop()
        if node == ancestor:
            return True
        if node in seen:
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


def _evidence_bytes(evidence, artefact_id):
    value = evidence.get(artefact_id)
    if value is None:
        return None
    if isinstance(value, dict) and "bytes" in value:
        value = value["bytes"]
    if isinstance(value, str):
        return value.encode("utf-8")
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    return canonical_json_bytes(value)


def _validate_schema(record, findings):
    if not isinstance(record, dict):
        _finding(findings, "field_type_invalid", "E0", "record",
                 "Entry record is not a JSON object.")
        return {}
    top = {"schema_name", "record_id", "record_hash",
           "printed_verdict", "sections"}
    for field in sorted(set(record) - top):
        _finding(findings, "unknown_field", "E0", field,
                 "Unknown top level field %s." % field)
    for field in sorted(top - set(record)):
        _finding(findings, "missing_field", "E0", field,
                 "Missing top level field %s." % field)
    sections = record.get("sections")
    if not isinstance(sections, dict):
        _finding(findings, "field_type_invalid", "E0", "sections",
                 "Sections must be one object holding E0 to E14.")
        return {}
    for name in sorted(set(sections) - set(SECTIONS)):
        _finding(findings, "unknown_field", "E0", "sections." + name,
                 "Unknown section %s." % name)
    for name in SECTIONS:
        section = sections.get(name)
        if not isinstance(section, dict):
            _finding(findings, "missing_field", name, "sections." + name,
                     "Section %s is missing or not an object." % name)
            continue
        allowed = SECTION_FIELDS[name] | {"history"}
        for field in sorted(set(section) - allowed):
            _finding(findings, "unknown_field", name,
                     "%s.%s" % (name, field),
                     "Unknown field %s in section %s." % (field, name))
        for field in sorted(SECTION_FIELDS[name] - set(section)):
            _finding(findings, "missing_field", name,
                     "%s.%s" % (name, field),
                     "Missing field %s in section %s." % (field, name))
        for field, value in section.items():
            path = "%s.%s" % (name, field)
            if value is None and path not in NULLABLE_PATHS:
                _finding(findings, "forbidden_null", name, path,
                         "Null is forbidden at %s." % path)
    # Timestamp and commit shapes, named in their own section.
    stamps = [("E0", "filed_at"), ("E1", "origin_readback_at")]
    for name, field in stamps:
        value = sections.get(name, {}).get(field) \
            if isinstance(sections.get(name), dict) else None
        if value is not None and parse_wat_timestamp(value) is None:
            _finding(findings, "bad_timestamp", name,
                     "%s.%s" % (name, field),
                     "Timestamp at %s.%s is not Nigerian time with "
                     "the +01:00 offset and a real calendar value."
                     % (name, field))
    e1 = sections.get("E1") if isinstance(sections.get("E1"), dict) else {}
    for field in ("predecessor_commit", "predecessor_tree",
                  "origin_readback_commit"):
        value = e1.get(field)
        if value is not None and not (
                isinstance(value, str) and _COMMIT_RE.match(value)):
            _finding(findings, "bad_commit", "E1", "E1." + field,
                     "Commit at E1.%s is not a full 40 character hash."
                     % field)
    return sections


def _check_evidence_refs(name, section, evidence, findings):
    refs = section.get("evidence_refs") if isinstance(section, dict) \
        else None
    if isinstance(refs, list):
        for ref in refs:
            if _evidence_bytes(evidence, ref) is None:
                _finding(findings, "missing_evidence", name,
                         "%s.evidence_refs" % name,
                         "Evidence artefact %s named by %s is absent "
                         "from the bundle." % (ref, name),
                         proof="Supply artefact %s in the bundle." % ref)


def _check_e0(record, sections, evidence, bundle, findings):
    e0 = sections.get("E0", {})
    if record.get("schema_name") == OLD_SCHEMA_NAME:
        _finding(findings, "old_schema_name", "E0", "schema_name",
                 "Record names s3-entry-record-1, the old template.",
                 shape_id="S3V3-01")
    elif record.get("schema_name") != SCHEMA_NAME:
        _finding(findings, "schema_name_mismatch", "E0", "schema_name",
                 "Schema name is not s3-entry-record-2.")
    lines = e0.get("source_packets")
    lanes = []
    if isinstance(lines, list):
        for line in lines:
            if not isinstance(line, dict):
                continue
            lane = line.get("lane")
            lanes.append(lane)
            data = _evidence_bytes(evidence, "lane%s" % lane)
            if data is None:
                _finding(findings, "missing_evidence", "E0",
                         "E0.source_packets",
                         "Source packet lane %s bytes are absent." % lane)
            elif line.get("sha256") != sha256_hex(data):
                _finding(findings, "hash_mismatch", "E0",
                         "E0.source_packets",
                         "Copied hash beside differing bytes for lane "
                         "%s. Recomputed hash does not match." % lane)
    if lanes != SOURCE_LANES:
        shape = "S3V3-01" if 543 not in lanes else None
        _finding(findings, "source_packet_lines_wrong", "E0",
                 "E0.source_packets",
                 "Source packet lanes are %s, expected 546, 539, 532, "
                 "525, 543 in order. No lane 543 line means version 3 "
                 "was never accepted." % lanes, shape_id=shape)
    if e0.get("slot_owner_role") == e0.get("independent_reviewer_role"):
        _finding(findings, "owner_equal_reviewer", "E0",
                 "E0.independent_reviewer_role",
                 "Slot owner and independent reviewer are one role.")
    order = e0.get("controls_order")
    if order != CHAIN_NAMES + ["S3"]:
        _finding(findings, "controls_order_wrong", "E0",
                 "E0.controls_order",
                 "Controls order line does not name grading, health, "
                 "market, S1, S7, S4, then S3.")
    superseded = e0.get("superseded_record_sha256")
    listing = e0.get("slot_folder_listing") or []
    own = "%s.json" % record.get("record_id")
    earlier = [name for name in listing if name != own]
    if superseded is None:
        if earlier:
            _finding(findings, "silent_replacement", "E0",
                     "E0.superseded_record_sha256",
                     "Superseded hash is null beside a folder listing "
                     "showing earlier record %s, and the plain no "
                     "earlier record statement is false." % earlier,
                     shape_id="S3V3-06")
            _finding(findings, "silent_replacement_signed", "E14",
                     "E14.signatures",
                     "A silent replacement record was signed.",
                     shape_id="S3V3-06")
        if not e0.get("no_earlier_record_statement"):
            _finding(findings, "missing_statement", "E0",
                     "E0.no_earlier_record_statement",
                     "Null superseded hash needs the plain no earlier "
                     "record statement.")
    else:
        if not (isinstance(superseded, str)
                and _HASH_RE.match(superseded)):
            _finding(findings, "bad_hash", "E0",
                     "E0.superseded_record_sha256",
                     "Superseded hash is not a SHA-256 value.")
        else:
            _walk_chain(superseded, bundle, findings, set())


def _walk_chain(digest, bundle, findings, seen):
    if digest in seen:
        _finding(findings, "supersede_cycle", "E0",
                 "E0.superseded_record_sha256",
                 "Entry supersede chain cycles at %s." % digest)
        return
    seen.add(digest)
    match = None
    for old in bundle.get("superseded_records") or []:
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
                 "E0.superseded_record_sha256",
                 "Superseded hash names no record bytes in the bundle. "
                 "The old E14 line is never the source of the hash.")
        return
    nxt = match.get("sections", {}).get("E0", {}).get(
        "superseded_record_sha256")
    if nxt:
        _walk_chain(nxt, bundle, findings, seen)


def _check_e1(sections, findings):
    e1 = sections.get("E1", {})
    if e1.get("predecessor_kind") != "merged":
        _finding(findings, "candidate_predecessor", "E1",
                 "E1.predecessor_kind",
                 "Predecessor P is a candidate, branch suite record, "
                 "or review verdict, not a merged head: %s."
                 % e1.get("predecessor_kind"))
    chain = e1.get("serial_chain") or []
    names = [row.get("name") for row in chain if isinstance(row, dict)]
    if names != CHAIN_NAMES:
        _finding(findings, "serial_chain_wrong", "E1", "E1.serial_chain",
                 "Serial chain rows are %s, expected grading, health, "
                 "market, S1, S7, S4." % names)
    graph = e1.get("commit_graph")
    for row in chain:
        if isinstance(row, dict) and not is_ancestor(
                graph, row.get("merge_commit"),
                e1.get("predecessor_commit")):
            _finding(findings, "ancestry_not_proven", "E1",
                     "E1.serial_chain",
                     "Merge commit for %s is not proven an ancestor of "
                     "P from the commit graph evidence."
                     % row.get("name"))
    if e1.get("origin_readback_commit") != e1.get("predecessor_commit"):
        _finding(findings, "predecessor_moved", "E1",
                 "E1.origin_readback_commit",
                 "Fresh origin readback does not equal predecessor P.")
    manifest = e1.get("manifest_names") or []
    live = e1.get("live_sync_names") or []
    if sorted(manifest) != sorted(live) or len(set(manifest)) != len(manifest):
        _finding(findings, "manifest_recount_mismatch", "E1",
                 "E1.manifest_names",
                 "Manifest recount by name at P does not match the "
                 "live sync name list.")


def _check_e2_to_e10(sections, evidence, bundle, findings):
    e2 = sections.get("E2", {})
    data = _evidence_bytes(evidence, "range_diff")
    if data is not None and e2.get("range_diff_sha256") != sha256_hex(data):
        _finding(findings, "hash_mismatch", "E2", "E2.range_diff_sha256",
                 "Range-diff hash does not recompute from bundle bytes.")
    for hunk in e2.get("hunks") or []:
        if not isinstance(hunk, dict) or not hunk.get("naming"):
            _finding(findings, "unnamed_hunk", "E2", "E2.hunks",
                     "Range-diff hunk %s carries no naming line of "
                     "predecessor context or semantic merge."
                     % (hunk.get("id") if isinstance(hunk, dict) else hunk))
    for repair in e2.get("semantic_repairs") or []:
        if not isinstance(repair, dict) or not repair.get("tests") or not (
                isinstance(repair.get("commit"), str)
                and _COMMIT_RE.match(repair["commit"])):
            _finding(findings, "semantic_repair_unnamed", "E2",
                     "E2.semantic_repairs",
                     "Semantic repair lacks its own commit or test names.")

    e3 = sections.get("E3", {})
    data = _evidence_bytes(evidence, "grep_output")
    if data is not None and e3.get("grep_sha256") != sha256_hex(data):
        _finding(findings, "hash_mismatch", "E3", "E3.grep_sha256",
                 "Production grep hash does not recompute.")
    rows = {row.get("id"): row for row in e3.get("legacy_callers") or []
            if isinstance(row, dict)}
    for caller in e3.get("production_callers") or []:
        row = rows.get(caller)
        if row is None or not row.get("migration"):
            _finding(findings, "unmigrated_legacy_caller", "E3",
                     "E3.legacy_callers",
                     "Production caller %s has no migration row checked "
                     "against the grep output." % caller)
        elif row.get("symbol") not in (
                "check_matrix", "ship_allowed", "matrix_passed"):
            _finding(findings, "legacy_symbol_wrong", "E3",
                     "E3.legacy_callers",
                     "Legacy caller %s names symbol %s."
                     % (caller, row.get("symbol")))
    if set(e3.get("test_callers") or []) & set(
            e3.get("production_callers") or []):
        _finding(findings, "test_caller_counted_production", "E3",
                 "E3.test_callers",
                 "A test caller is counted as a production caller.")
    if "delete" not in str(e3.get("deletion_decision", "")).lower():
        _finding(findings, "deletion_decision_missing", "E3",
                 "E3.deletion_decision",
                 "No deletion decision for the version 1 decision api.")

    e4 = sections.get("E4", {})
    expected_pins = {"run_folder": "daily-runs",
                     "binder_name": "matrix_binder.json",
                     "verdict_name": "matrix_verdict.json",
                     "decision_name": "matrix_decision.json"}
    if e4.get("pinned_constants") != expected_pins:
        _finding(findings, "pinned_constant_mismatch", "E4",
                 "E4.pinned_constants",
                 "Pinned constants are not quoted exact: %s."
                 % e4.get("pinned_constants"))
    if not e4.get("freeze_duty_owner"):
        _finding(findings, "freeze_duty_unowned", "E4",
                 "E4.freeze_duty_owner", "Freeze duty has no owner.")
    if e4.get("root_fields_added") and not e4.get(
            "amendment_record_sha256"):
        _finding(findings, "root_field_unbacked", "E4",
                 "E4.root_fields_added",
                 "Root fields added with no reviewed amendment record.")

    e5 = sections.get("E5", {})
    for row in e5.get("allowed_set") or []:
        path = row.get("path") if isinstance(row, dict) else None
        if not isinstance(row, dict) or not row.get("root") or not path \
                or path in ("*", "") or "*" in str(path) \
                or "." not in str(path):
            _finding(findings, "folder_allowed_set", "E5",
                     "E5.allowed_set",
                     "Allowed set row %s names a folder, glob, or count "
                     "instead of root and path pairs." % row)
        elif not row.get("rows"):
            _finding(findings, "allowed_set_rows_missing", "E5",
                     "E5.allowed_set",
                     "Allowed set row names no matrix rows it may prove.")
    if e5.get("refusal_code") != "artefact_not_in_allowed_set":
        _finding(findings, "refusal_code_wrong", "E5", "E5.refusal_code",
                 "Allowed set refusal code is not named exact.")
    if e5.get("self_evidence_ban") is not True:
        _finding(findings, "self_evidence_ban_missing", "E5",
                 "E5.self_evidence_ban", "Self-evidence ban line absent.")
    if e5.get("early_refusal_code") != "matrix_binder_early_unwired" \
            or "matrix_binder_early_unwired" not in str(
                e5.get("early_merge_sentence", "")):
        _finding(findings, "early_refusal_wrong", "E5",
                 "E5.early_refusal_code",
                 "Early refusal is not matrix_binder_early_unwired "
                 "quoted in the merge sentence.")

    e6 = sections.get("E6", {})
    bookers = e6.get("bookers") or []
    names = [row.get("name") for row in bookers if isinstance(row, dict)]
    if names != BOOKERS:
        _finding(findings, "booker_rows_wrong", "E6", "E6.bookers",
                 "Booker rows are %s, expected main, early, api, "
                 "feeling_lucky, none omitted." % names)
    for row in bookers:
        if not isinstance(row, dict):
            continue
        for field in ("expected_head_source", "repository_root_source"):
            value = str(row.get(field, "")).lower()
            if not value or any(word in value for word in (
                    "binder", "suite", "guessed", "module file")):
                _finding(findings, "untrustworthy_head_source", "E6",
                         "E6.bookers",
                         "Booker %s %s is missing, binder-derived, "
                         "suite-derived, or guessed: %s."
                         % (row.get("name"), field, row.get(field)))
    statement = str(e6.get("feeling_lucky_statement", ""))
    if "same main binder" not in statement \
            or "same composition" not in statement:
        _finding(findings, "feeling_statement_missing", "E6",
                 "E6.feeling_lucky_statement",
                 "Feeling Lucky same binder same composition line absent.")

    e7 = sections.get("E7", {})
    if e7.get("extractor_registry_version") != \
            "matrix-extractor-registry-1":
        _finding(findings, "extractor_version_wrong", "E7",
                 "E7.extractor_registry_version",
                 "Extractor registry version is not quoted exact.")
    if e7.get("refusal_code") != "extractor_unsupported":
        _finding(findings, "refusal_code_wrong", "E7", "E7.refusal_code",
                 "Extractor refusal code is not extractor_unsupported.")
    for row in e7.get("json_artefacts") or []:
        if not isinstance(row, dict) or row.get("extractor_id") is not None \
                or not str(row.get("pointer", "")).startswith("/"):
            _finding(findings, "extractor_row_wrong", "E7",
                     "E7.json_artefacts",
                     "JSON artefact row %s needs extractor_id null and "
                     "a JSON pointer." % row)

    e8 = sections.get("E8", {})
    inventory = e8.get("inventory") or []
    if not inventory:
        _finding(findings, "cap_without_inventory", "E8", "E8.inventory",
                 "Caps have no lawful artefact inventory behind them.")
    else:
        largest = max(row.get("byte_count", 0) for row in inventory
                      if isinstance(row, dict))
        deepest = max(row.get("depth", 0) for row in inventory
                      if isinstance(row, dict))
        multiple = e8.get("cap_multiple")
        if not isinstance(multiple, (int, float)) or multiple <= 1 \
                or e8.get("byte_cap") != largest * multiple \
                or e8.get("byte_cap", 0) <= largest:
            _finding(findings, "round_number_cap", "E8", "E8.byte_cap",
                     "Byte cap %s is a round number or not the stated "
                     "plain multiple %s above the largest lawful "
                     "artefact %s." % (e8.get("byte_cap"), multiple,
                                       largest))
        if isinstance(multiple, (int, float)) \
                and e8.get("depth_cap") != deepest * multiple:
            _finding(findings, "depth_cap_wrong", "E8", "E8.depth_cap",
                     "Depth cap is not the stated multiple above the "
                     "deepest lawful nesting.")
    if e8.get("cap_owner_role") != sections.get("E0", {}).get(
            "security_reviewer_role"):
        _finding(findings, "cap_owner_wrong", "E8", "E8.cap_owner_role",
                 "Caps are not named by the security reviewer.")
    if not e8.get("oversize_code") or not e8.get("overdeep_code"):
        _finding(findings, "cap_failure_code_missing", "E8", "E8",
                 "Oversize or over-deep failure code is unnamed.")
    if e8.get("robustness_cases_separate") is not True:
        _finding(findings, "robustness_folded", "E8",
                 "E8.robustness_cases_separate",
                 "Robustness cases are not printed separate from the 70.")

    e9 = sections.get("E9", {})
    policy = {row.get("row"): row for row in e9.get("policy_rows") or []
              if isinstance(row, dict)}
    d06 = policy.get("D06", {})
    if d06.get("path") != "proven_narrow" \
            or "plain proven" in str(d06.get("claim", "")).lower():
        _finding(findings, "plain_proven_d06", "E9", "E9.policy_rows",
                 "D06 policy row claims plain proven or a wider path "
                 "than proven narrow bounded judge invocation.")
    for row_id, row in policy.items():
        if row.get("path") == "live_pending" and row_id != "D18":
            _finding(findings, "live_pending_wrong_row", "E9",
                     "E9.policy_rows",
                     "Live pending claimed for %s, D18 only." % row_id)
    for row_id in ("D03", "D05", "D10", "D13"):
        if policy.get(row_id, {}).get("path") != "hard_gate":
            _finding(findings, "hard_gate_row_wrong", "E9",
                     "E9.policy_rows",
                     "Hard gate row %s is not hard gate." % row_id)
    if e9.get("plain_proven_d06_forbidden") is not True:
        _finding(findings, "plain_proven_line_missing", "E9",
                 "E9.plain_proven_d06_forbidden",
                 "Plain proven forbidden for D06 line absent.")

    e10 = sections.get("E10", {})
    if e10.get("permanent_claim") != "pending_first_live_board":
        _finding(findings, "permanent_claim_at_merge", "E10",
                 "E10.permanent_claim",
                 "Permanent is claimed at merge instead of waiting for "
                 "the first live board and delivery recheck.")
    if e10.get("journal_stamp_field") != "matrix_binder_sha256" \
            or not e10.get("journal_refusal_code"):
        _finding(findings, "journal_stamp_missing", "E10",
                 "E10.journal_stamp_field",
                 "Journal stamp line does not name matrix_binder_sha256 "
                 "with its refusal code.")
    offered = bundle.get("merge_claim")
    if offered is not None and e10.get("merge_claim") != offered:
        _finding(findings, "merge_claim_mismatch", "E10",
                 "E10.merge_claim",
                 "Claim sentence does not compare word for word with "
                 "the merge claim offered beside the record.")
    claims = " ".join(e10.get("claim_sentences") or [])
    if "bad binder refused" not in claims or "codes zero" not in claims:
        _finding(findings, "claim_boundary_incomplete", "E10",
                 "E10.claim_sentences",
                 "Claim sentences do not name bad binder refused and "
                 "held board codes zero.")


def _check_e11(sections, findings):
    e11 = sections.get("E11", {})
    if e11.get("table_sizes") != {"row": 14, "evidence": 23,
                                  "ruling": 16, "d06_extension": 4,
                                  "d06_ruling": 10}:
        _finding(findings, "table_sizes_wrong", "E11", "E11.table_sizes",
                 "Table sizes are not row 14, evidence 23, ruling 16, "
                 "d06_extension 4, d06_ruling 10.")
    expiry = e11.get("expiry") or {}
    if expiry.get("expiry_wat") is None and not (
            expiry.get("expiry_event")
            == "first_generation_with_audit_due_row"
            and "Peter named the event only"
            in str(expiry.get("gap_named", ""))):
        _finding(findings, "expiry_incomplete", "E11", "E11.expiry",
                 "Expiry exception shape is not the one named shape.")
    if e11.get("result_spelling") != ["pass", "fail", "not_judged"]:
        _finding(findings, "enum_value_invalid", "E11",
                 "E11.result_spelling",
                 "Result spelling is not pass, fail, not_judged. "
                 "Missing and not_proof refuse.")
    att = e11.get("attestation") or {}
    if att.get("copied_from"):
        _finding(findings, "attestation_copied", "E11",
                 "E11.attestation",
                 "Attestation copied from an earlier freeze, version "
                 "2 had no attestation field to copy honestly.",
                 shape_id="S3V3-07")
    if att.get("scope_matches_gap_class_attested") is not True:
        _finding(findings, "d06_ruling_scope_unattested", "E11",
                 "E11.attestation.scope_matches_gap_class_attested",
                 "Scope attestation boolean is absent or false.",
                 shape_id="S3V3-07" if att.get("copied_from") else None)
    if att.get("binding_fields") != [
            "exact_text_sha256", "gap_class", "uncovered_classes",
            "standard_applied", "standard_set_aside"]:
        _finding(findings, "attestation_binding_wrong", "E11",
                 "E11.attestation.binding_fields",
                 "Attestation binding does not cover exactly the five "
                 "named fields in recorded order.")
    if att.get("attester_role") == att.get("creator_role"):
        _finding(findings, "attester_equal_creator", "E11",
                 "E11.attestation.attester_role",
                 "Attester role equals binder creator role.")
    if "cannot judge ruling prose scope" not in str(
            att.get("honest_limit", "")):
        _finding(findings, "attestation_limit_missing", "E11",
                 "E11.attestation.honest_limit",
                 "Honest limit that the validator cannot judge ruling "
                 "prose scope is not printed.")
    if e11.get("binder_schema") != BINDER_SCHEMA \
            or e11.get("validator_schema") != VALIDATOR_SCHEMA:
        _finding(findings, "schema_names_wrong", "E11",
                 "E11.binder_schema",
                 "Schema names are not matrix-held-evidence-binder-3 "
                 "and matrix-binder-validator-3.")
    backward = e11.get("backward_refusal") or {}
    if backward.get("code") != "schema_version_unsupported_for_decision" \
            or backward.get("zero_counts") is not True \
            or backward.get("empty_row_verdicts") is not True:
        _finding(findings, "backward_refusal_wrong", "E11",
                 "E11.backward_refusal",
                 "Backward refusal shape lacks the named code, zero "
                 "counts, or empty row_verdicts.")
    items = e11.get("producer_items") or []
    ids = [row.get("item") for row in items if isinstance(row, dict)]
    if ids != ["D06-E%02d" % i for i in range(1, 13)]:
        _finding(findings, "producer_items_wrong", "E11",
                 "E11.producer_items",
                 "Producer items do not name D06-E01 to D06-E12.")
    for row in items:
        if not isinstance(row, dict):
            continue
        value = row.get("judged_value")
        if isinstance(value, dict) and "predicate" in value:
            _finding(findings, "predicate_on_wire", "E11",
                     "E11.producer_items",
                     "Predicate object named as the judged value for "
                     "%s. Nobody adds a predicate grammar."
                     % row.get("item"), shape_id="S3V3-04")
        if not str(row.get("artefact_field", "")).startswith("/"):
            _finding(findings, "producer_field_wrong", "E11",
                     "E11.producer_items",
                     "Producer item %s names no artefact field pointer."
                     % row.get("item"))
    if e11.get("generic_code") != "field_type_invalid" \
            or e11.get("d06_code_count") != 9:
        _finding(findings, "generic_code_wrong", "E11",
                 "E11.generic_code",
                 "Generic structure code is not field_type_invalid "
                 "beside nine D06 codes, no tenth D06 code.")
    refreeze = e11.get("refreeze") or {}
    if refreeze.get("edited_from_version2"):
        _finding(findings, "edited_binder_refreeze", "E11",
                 "E11.refreeze",
                 "Version 2 binder edited in place into version 3 is "
                 "a false provenance claim, supersedes hash %s."
                 % refreeze.get("supersedes_binder_sha256"),
                 shape_id="S3V3-03")


def _check_e12_e13(sections, findings):
    registry = sections.get("E12", {}).get("registry") or []
    codes = []
    for row in registry:
        if not isinstance(row, dict) or not row.get("code") \
                or not row.get("field_path"):
            _finding(findings, "registry_line_incomplete", "E12",
                     "E12.registry",
                     "Registry line %s lacks a code or a field path."
                     % row)
        else:
            codes.append(row["code"])
    if len(set(codes)) != len(codes):
        _finding(findings, "registry_code_duplicated", "E12",
                 "E12.registry", "A registry code is duplicated.")
    for code in D06_CODES + REUSED_CODES + GENERIC_CODES:
        if code not in codes:
            shape = "S3V3-05" if code in (
                "field_type_invalid",
                "schema_version_unsupported_for_decision") else None
            _finding(findings, "registry_code_missing", "E12",
                     "E12.registry",
                     "Registry line for %s is missing while a case "
                     "expects it. The orphan stops at E12." % code,
                     shape_id=shape)
    e13 = sections.get("E13", {})
    generic = e13.get("generic_cases") or []
    d06 = e13.get("d06_cases") or []
    for label, cases, expected in (("generic", generic, GENERIC_IDS),
                                   ("d06", d06, D06_IDS)):
        ids = [row.get("id") for row in cases if isinstance(row, dict)]
        if ids != expected:
            missing = [i for i in expected if i not in ids]
            duplicated = sorted({i for i in ids if ids.count(i) > 1})
            _finding(findings, "case_identifiers_wrong", "E13",
                     "E13.%s_cases" % label,
                     "Case identifiers wrong. Missing %s, duplicated "
                     "%s. Right total with wrong identifiers has not "
                     "run the suite." % (missing, duplicated))
    all_cases = [row for row in generic + d06 if isinstance(row, dict)]
    recomputed = {
        "total": len(all_cases),
        "refusals": sum(1 for r in all_cases if r.get("kind") == "refusal"),
        "no_move": sum(1 for r in all_cases if r.get("kind") == "no_move"),
        "clean": sum(1 for r in all_cases if r.get("kind") == "clean"),
    }
    if recomputed != {"total": 70, "refusals": 65,
                      "no_move": 3, "clean": 2}:
        _finding(findings, "case_arithmetic_wrong", "E13", "E13.counts",
                 "Arithmetic recomputed from the lists is %s, expected "
                 "70 entries, 65 refusals, 3 no-move, 2 clean."
                 % recomputed)
    counts = e13.get("counts") or {}
    if counts.get("total") == 68:
        _finding(findings, "stale_count_68", "E13", "E13.counts.total",
                 "Total 68 is stale. The lane 556 correction made the "
                 "combined suite 70 entries.")
    elif counts != recomputed:
        _finding(findings, "counts_mismatch", "E13", "E13.counts",
                 "Printed counts %s do not match recount %s."
                 % (counts, recomputed))
    by_id = {row.get("id"): row for row in all_cases}
    for case_id, expected in ANCHORS.items():
        row = by_id.get(case_id) or {}
        if sorted(row.get("expected_codes") or []) != sorted(expected):
            _finding(findings, "anchor_code_set_wrong", "E13",
                     "E13.cases",
                     "Case %s expects %s, exact set is %s. Containment "
                     "is not equality."
                     % (case_id, row.get("expected_codes"), expected))
    if e13.get("case51_expectation") != "refusal":
        _finding(findings, "case51_claims_pass", "E13",
                 "E13.case51_expectation",
                 "Case 51 line claims clean hashes earn a pass for a "
                 "version 2 binder. The schema name is the fault.",
                 shape_id="S3V3-02")
    if "re-sign" not in str(e13.get("builder_resigning_rule", "")) \
            or "case 51" not in str(e13.get("builder_resigning_rule", "")):
        _finding(findings, "builder_rule_missing", "E13",
                 "E13.builder_resigning_rule",
                 "Builder re-signing rule with the case 51 exception "
                 "is not printed beside the lists.")
    # Cross-check registry against cases, never from counts.
    expected_codes = set()
    for row in all_cases:
        expected_codes.update(row.get("expected_codes") or [])
    for code in sorted(expected_codes - set(codes)):
        _finding(findings, "registry_orphan_code", "E12", "E12.registry",
                 "Expected code %s has no registry line with a field "
                 "path." % code,
                 shape_id="S3V3-05" if code in (
                     "field_type_invalid",
                     "schema_version_unsupported_for_decision") else None)
    reasons = {row.get("code"): row.get("reason") for row in registry
               if isinstance(row, dict)}
    for code in codes:
        if code not in expected_codes:
            reason = str(reasons.get(code) or "")
            if not reason or reason.strip().lower() == "future use":
                _finding(findings, "registry_code_unproven", "E12",
                         "E12.registry",
                         "Registry code %s is expected by no case and "
                         "carries no reason naming the caller surface."
                         % code)


def _stale_scan(record, sections, findings):
    for name in ("E8", "E11", "E13", "E14"):
        section = sections.get(name, {})
        for field in ("suite_count",):
            if section.get(field) == 68:
                _finding(findings, "stale_count_68", name,
                         "%s.%s" % (name, field),
                         "Count 68 in %s is stale beside the corrected "
                         "70 entry suite." % name,
                         shape_id="S3V3-01" if name == "E11" else None)
            elif field in section and section.get(field) != 70:
                _finding(findings, "suite_count_wrong", name,
                         "%s.%s" % (name, field),
                         "Suite count in %s is %s, expected 70."
                         % (name, section.get(field)))
    gate = str(sections.get("E14", {}).get("gate_line", ""))
    if re.search(r"\b68\b", gate):
        _finding(findings, "stale_count_68", "E14", "E14.gate_line",
                 "Gate line prints the 68 entry suite.")
    # Historical mention beside its correction is lawful and read.
    # Any other bare 68 string in a count position stops by line.
    def walk(value, path, section):
        if isinstance(value, dict):
            for key, item in value.items():
                walk(item, path + "." + str(key), section)
        elif isinstance(value, list):
            for i, item in enumerate(value):
                walk(item, "%s[%d]" % (path, i), section)
        elif isinstance(value, str) and re.search(r"\b68\b", value):
            if "superseded" in value and "70" in value:
                return
            if path.endswith("gate_line"):
                return
            _finding(findings, "stale_count_68", section, path,
                     "Stale 68 at %s with no correction beside it."
                     % path)
    for name in SECTIONS:
        walk(sections.get(name, {}), name, name)


def _binder_layer(bundle, sections, findings):
    binder = bundle.get("binder")
    if not isinstance(binder, dict):
        return None
    verdict = {"code": None, "counts": None, "row_verdicts": None,
               "item_code": None}
    schema = binder.get("schema_version")
    edited = binder.get("edited_from_version2") or sections.get(
        "E11", {}).get("refreeze", {}).get("edited_from_version2")
    if edited:
        _finding(findings, "edited_binder_refreeze", "E11",
                 "binder.supersedes_binder_sha256",
                 "Edited version 2 binder offered as version 3 with "
                 "supersedes hash %s. No lawful binder verdict."
                 % binder.get("supersedes_binder_sha256"),
                 shape_id="S3V3-03")
        return verdict
    if schema != BINDER_SCHEMA:
        verdict.update({
            "code": "schema_version_unsupported_for_decision",
            "field_path": "schema_version", "counts": {},
            "row_verdicts": [], "structure_valid": False,
            "decision_ready": False, "present_rulings": False})
        return verdict
    att = binder.get("attestation") or {}
    if att.get("copied_from") or att.get(
            "scope_matches_gap_class_attested") is False:
        verdict.update({
            "code": "d06_ruling_scope_unattested",
            "field_path":
                "rows/D06/ruling/d06_ruling/"
                "scope_matches_gap_class_attested"})
    for item in binder.get("items") or []:
        if isinstance(item, dict) and isinstance(
                item.get("judged_value"), dict) and "predicate" in (
                item["judged_value"]):
            verdict["item_code"] = "field_value_mismatch"
    prior = bundle.get("prior_binder")
    supersedes = binder.get("supersedes_binder_sha256")
    if supersedes and prior is not None:
        data = prior if isinstance(prior, (bytes, bytearray)) \
            else canonical_json_bytes(prior)
        if sha256_hex(bytes(data)) != supersedes:
            _finding(findings, "supersedes_hash_mismatch", "E11",
                     "binder.supersedes_binder_sha256",
                     "Binder supersedes hash does not recompute from "
                     "prior binder bytes. Entry and binder chains are "
                     "never conflated.")
    return verdict


def _check_e14(record, sections, findings):
    e14 = sections.get("E14", {})
    signatures = e14.get("signatures") or []
    roles = [row.get("role") for row in signatures
             if isinstance(row, dict)]
    e0 = sections.get("E0", {})
    expected = [e0.get("slot_owner_role"),
                e0.get("independent_reviewer_role"),
                e0.get("security_reviewer_role")]
    if roles != expected:
        _finding(findings, "signature_roles_wrong", "E14",
                 "E14.signatures",
                 "Signature roles are %s, expected slot owner, "
                 "independent reviewer, security reviewer." % roles)
    digest = entry_record_sha256(record)
    if record.get("record_hash") != digest:
        _finding(findings, "record_hash_mismatch", "E14", "record_hash",
                 "Record hash does not recompute under the schema "
                 "exclusion rule deleting record_hash and nulling "
                 "each signed_hash.")
    filed = parse_wat_timestamp(e0.get("filed_at"))
    for row in signatures:
        if not isinstance(row, dict):
            continue
        if row.get("signed_hash") != digest:
            _finding(findings, "signature_hash_mismatch", "E14",
                     "E14.signatures",
                     "Signature by %s cites a different hash than the "
                     "recomputed record hash." % row.get("role"))
        signed = parse_wat_timestamp(row.get("signed_at"))
        if signed is None:
            _finding(findings, "bad_timestamp", "E14",
                     "E14.signatures.signed_at",
                     "Signature time by %s is not Nigerian time."
                     % row.get("role"))
        elif filed is not None and signed < filed:
            _finding(findings, "signature_before_filed", "E14",
                     "E14.signatures.signed_at",
                     "Signature by %s predates the E0 filed time."
                     % row.get("role"))
    gate = str(e14.get("gate_line", ""))
    if "396" not in gate or "397" not in gate \
            or "Rollback S2 first then S3" not in gate:
        _finding(findings, "gate_line_wrong", "E14", "E14.gate_line",
                 "Gate line does not print manifest 396 at S3, 397 at "
                 "S2 recounted by name, rollback S2 first then S3. "
                 "Passing entry proves none of those gates ran.")
    return digest


def evaluate_s3_entry(bundle, allow_synthetic=False):
    """Pure nine step judgement. See module docstring for boundary."""
    if not isinstance(bundle, dict):
        return _refusal(["bundle is not an object"])
    if bundle.get("synthetic") and not allow_synthetic:
        return _refusal(["synthetic bundle refused without the test "
                         "allowance"])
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
    context = bundle.get("context") or {}
    evidence = bundle.get("evidence") or {}
    findings = []
    steps = []

    def step(number, name, status="done"):
        steps.append({"step": number, "name": name, "status": status})

    # Step 1: freeze inputs as handed over.
    input_hashes = {}
    for artefact_id in sorted(evidence):
        data = _evidence_bytes(evidence, artefact_id)
        if data is not None:
            input_hashes[artefact_id] = {
                "sha256": sha256_hex(data), "byte_count": len(data)}
    step(1, "freeze inputs and hash every artefact")

    owner_equal = context.get("evaluator_role") and context.get(
        "evaluator_role") in (context.get("slot_owner_role"),
                               context.get("record_author_role"))
    sections = _validate_schema(record, findings)
    binder_verdict = None
    if owner_equal:
        _finding(findings, "owner_equal_evaluator", "E0",
                 "context.evaluator_role",
                 "Evaluator role equals slot owner or record author. "
                 "Evaluation stops before any section is judged.")
        step(2, "E0 identity and supersede chain", "blocked")
        for number, name in (
                (3, "E1 predecessor"), (4, "E2 to E10 against P"),
                (5, "E11 E12 E13 and cross-check"),
                (6, "stale line scan"),
                (7, "E14 signatures and verdict derivation"),
                (8, "void and detection point judgement"),
                (9, "rehash inputs")):
            step(number, name, "blocked")
    else:
        # Step 2: E0 and chain.
        _check_e0(record, sections, evidence, bundle, findings)
        step(2, "E0 identity and supersede chain")
        # Step 3: E1 predecessor.
        _check_evidence_refs("E1", sections.get("E1", {}), evidence,
                             findings)
        _check_e1(sections, findings)
        step(3, "E1 predecessor")
        # Step 4: E2 to E10 against P.
        for name in ("E2", "E3"):
            _check_evidence_refs(name, sections.get(name, {}), evidence,
                                 findings)
        _check_e2_to_e10(sections, evidence, bundle, findings)
        step(4, "E2 to E10 against P")
        # Step 5: E11, E12, E13, cross-check, binder layer apart.
        _check_e11(sections, findings)
        _check_e12_e13(sections, findings)
        binder_verdict = _binder_layer(bundle, sections, findings)
        step(5, "E11 E12 E13 and cross-check")
        # Step 6: stale line scan.
        _stale_scan(record, sections, findings)
        step(6, "stale line scan")
        # Step 7: E14 signatures, derivation, printed comparison.
        _check_e14(record, sections, findings)
        step(7, "E14 signatures and verdict derivation")

    # Step 8: void and detection point.
    void_state = None
    detection = context.get("detection")
    signatures = sections.get("E14", {}).get("signatures") or []
    signed_times = [parse_wat_timestamp(row.get("signed_at"))
                    for row in signatures if isinstance(row, dict)]
    signed_times = [t for t in signed_times if t is not None]
    if findings and isinstance(detection, dict):
        change = parse_wat_timestamp(detection.get("change_at"))
        if change is None and not detection.get("later_discovery"):
            _finding(findings, "detection_point_unproven", "E14",
                     "context.detection.change_at",
                     "Detection point unproven: times cannot order "
                     "signing against the change. Entry stopped, "
                     "never void by guess and never complete.")
        elif signed_times and (detection.get("later_discovery")
                               or change > max(signed_times)):
            void_state = {
                "voiding_change": detection.get("voiding_change"),
                "old_record_hash": entry_record_sha256(record),
                "superseding_record_id":
                    detection.get("superseding_record_id"),
                "work_on_void": detection.get("work_on_void") or [],
                "detection": "signed then changed or later discovery",
            }
    step(8, "void and detection point judgement",
         "blocked" if owner_equal else "done")
    # Step 9: hash map comparison the wrapper completes after judging.
    if not owner_equal:
        step(9, "rehash inputs")

    derived = "entry void" if void_state else (
        "entry stopped" if findings else "entry complete")
    printed = record.get("printed_verdict")
    printed_words = " ".join(str(printed or "").split()[:2])
    if not owner_equal and printed_words != derived:
        _finding(findings, "printed_verdict_mismatch", "E14",
                 "printed_verdict",
                 "Printed verdict %r beside derived %s. A printed "
                 "entry complete beside a derived stopped or void is "
                 "the smoothing fault, and a paraphrased verdict word "
                 "stops at E14." % (printed, derived))
        if not void_state:
            derived = "entry stopped"

    # Per section status, dependent sections blocked by name.
    e1_missing = any(f["section"] == "E1"
                     and f["code"] == "missing_evidence"
                     for f in findings)
    section_rows = []
    for name in SECTIONS:
        own = [f for f in findings if f["section"] == name]
        if owner_equal and name != "E0":
            status, blocked_by = "blocked", "owner_equal_evaluator"
        elif e1_missing and name in (
                "E2", "E3", "E4", "E5", "E6", "E7", "E8", "E9", "E10") \
                and not own:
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
        "printed_verdict": printed,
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
    try:
        manifest_bytes = Path(bundle_path).read_bytes()
    except OSError:
        return _refusal(["missing bundle manifest: %s" % bundle_path]), 2
    try:
        manifest = strict_load_json_bytes(manifest_bytes, "bundle manifest")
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
    for row in artefacts:
        if not isinstance(row, dict) or not row.get("id") \
                or not row.get("path"):
            return _refusal(["bundle artefact row lacks id or path"]), 2
        candidate = (root / row["path"]).resolve()
        if root != candidate and root not in candidate.parents:
            return _refusal(
                ["path escape refused: %s" % row["path"]]), 2
        try:
            data = candidate.read_bytes()
        except OSError:
            if row["id"] == "entry_record":
                return _refusal(["missing entry record"]), 2
            continue
        if row.get("sha256") and row["sha256"] != sha256_hex(data):
            return _refusal(
                ["artefact hash mismatch: %s" % row["id"]]), 2
        if row.get("byte_count") is not None \
                and row["byte_count"] != len(data):
            return _refusal(
                ["artefact byte count mismatch: %s" % row["id"]]), 2
        inputs[row["id"]] = data
        paths[row["id"]] = candidate
    if "entry_record" not in inputs:
        return _refusal(["missing entry record"]), 2
    if output.resolve() in list(paths.values()) + [
            Path(bundle_path).resolve()]:
        return _refusal(["output path equals an input path"]), 2
    before = {str(paths[k]): sha256_hex(v) for k, v in inputs.items()}
    bundle = {
        "synthetic": False,
        "context": manifest.get("context") or {},
        "record_bytes": inputs.pop("entry_record"),
        "evidence": inputs,
        "binder": manifest.get("binder"),
        "prior_binder": manifest.get("prior_binder"),
        "superseded_records": manifest.get("superseded_records") or [],
        "merge_claim": manifest.get("merge_claim"),
        "input_hashes_before": before,
    }
    result = evaluate_s3_entry(bundle, allow_synthetic=False)
    after = {}
    for artefact_id, path in paths.items():
        try:
            after[str(path)] = sha256_hex(path.read_bytes())
        except OSError:
            after[str(path)] = None
    moved = compare_hash_maps(before, after)
    if moved:
        result = _refusal(
            ["judgement void by moved byte at %s" % path for path in moved])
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
