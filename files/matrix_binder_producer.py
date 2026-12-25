"""Matrix binder producer, recompute, and attestation evaluators.

Lane 819 coordinator tools, beside the version 3 validator and
outside the gate manifest. No pipeline, booker, watcher, release
gate, or delivery path calls this module. The producer assembles
one canonical candidate binder from supplied row inputs and
refuses, by named code, any shape it can already see is unbound:
status before other than the frozen 25 December status supplied
by the caller, future capture or ruling times, the frozen
25 December generation offered as tomorrow proof, verbatim source
text whose hash does not bind, traceability offered as proof,
maker equals reviewer, evidence generation or head unbound from
the envelope, artefact path escape, and rulings on hard rows or
D18 or with unbound exact text hash, scope, expiry, or readback.
It derives no status and grants nothing; the validator derives.

The recompute evaluator independently recomputes artefact
inventory, row record, and binder hashes and recorded counts
from candidate bytes, then surfaces the validator derivation
beside them. Derivation has one source, the validator, so the
two tools cannot drift into two truths. The attestation
evaluator checks maker, reviewer, producer, and attester
separation, capture and freeze windows, ruling record binding,
and append-only related narrowing hashes. Exotic spelling
residue beyond the validator normalisation is named as a limit
for producer, attestation, and S3 record reading; it is never
quietly widened here, and no homoglyph skeleton runs in bytes.
Bytes cannot prove Peter spoke ruling words. Decision ready,
where the validator derives it, is not a lift and grants
nothing. Codes stay zero: no verdict here prints a booking code,
a credential, or ruling text.
"""

import hashlib
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

import matrix_binder_validator as validator

PRODUCER_SCHEMA = "matrix-binder-producer-1"
RECOMPUTE_SCHEMA = "matrix-binder-recompute-1"
ATTESTATION_SCHEMA = "matrix-binder-attestation-1"
STATUS_VALUES = ("violated", "unproven", "proven_narrow", "proven")
DISPOSITION_VALUES = (
    "proven", "proven_narrow_rechecked", "ruled_for_board",
    "live_proof_pending_after_lift", "blocking",
)
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
# Format characters the validator strips before assent matching.
_STRIPPED_FORMAT = {"\u200b", "\u200c", "\u200d", "\u2060", "\ufeff"}


class ProducerRefusal(Exception):
    """Named refusal. The code is the whole message surface."""

    def __init__(self, code, row_id=None, field=None):
        super().__init__(code)
        self.code = code
        self.row_id = row_id
        self.field = field


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _canonical_sha(value):
    return _sha(validator.canonical_json(value))


def _timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    if parsed.utcoffset().total_seconds() != 3600:
        return None
    return parsed


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def _refuse(code, row_id=None, field=None):
    raise ProducerRefusal(code, row_id, field)


def _check_evidence(item, row_id, envelope, frozen_at):
    if not isinstance(item, dict):
        _refuse("field_type_invalid", row_id, "evidence")
    kind = item.get("source_kind")
    if kind in validator.TRACEABILITY_KINDS:
        if item.get("required") or item.get("reviewer_attested") \
                or item.get("result") != "not_judged":
            _refuse("traceability_offered_as_proof", row_id,
                    "evidence/source_kind")
    elif kind not in ("held", "live", "recheck"):
        _refuse("enum_value_invalid", row_id, "evidence/source_kind")
    required_for = item.get("required_for")
    if row_id == "D06" and item.get("required") \
            and kind not in validator.TRACEABILITY_KINDS:
        if required_for not in ("status_move", "proven_narrow",
                                "disposition"):
            _refuse("d06_required_for_invalid", row_id,
                    "evidence/required_for")
    elif required_for is not None:
        _refuse("d06_required_for_invalid", row_id,
                "evidence/required_for")
    path = item.get("artefact_path")
    if not _nonempty(path) or Path(path).is_absolute() \
            or ".." in Path(path).parts:
        _refuse("artefact_root_escape", row_id,
                "evidence/artefact_path")
    if item.get("artefact_root") not in ("run_folder", "repository"):
        _refuse("enum_value_invalid", row_id, "evidence/artefact_root")
    if not _HASH_RE.match(item.get("artefact_sha256") or ""):
        _refuse("field_type_invalid", row_id,
                "evidence/artefact_sha256")
    byte_count = item.get("artefact_bytes")
    if not isinstance(byte_count, int) \
            or isinstance(byte_count, bool) or byte_count < 0:
        _refuse("field_type_invalid", row_id, "evidence/artefact_bytes")
    if not _nonempty(item.get("field_path")):
        _refuse("field_type_invalid", row_id, "evidence/field_path")
    if not _nonempty(item.get("expected_rule")):
        _refuse("field_type_invalid", row_id, "evidence/expected_rule")
    for pair in (("observed_value", "observed_value_sha256"),
                 ("expected_value", "expected_value_sha256")):
        value, digest = item.get(pair[0]), item.get(pair[1])
        if value is not None and digest is not None:
            _refuse("field_type_invalid", row_id, "evidence/" + pair[0])
        if digest is not None and not _HASH_RE.match(digest or ""):
            _refuse("field_type_invalid", row_id, "evidence/" + pair[1])
    captured = _timestamp(item.get("captured_at_wat"))
    if captured is None:
        _refuse("field_type_invalid", row_id,
                "evidence/captured_at_wat")
    if captured > frozen_at:
        _refuse("capture_after_freeze", row_id,
                "evidence/captured_at_wat")
    if item.get("required") or item.get("result") == "pass":
        if item.get("generation_id") != envelope["generation_id"]:
            _refuse("evidence_generation_unbound", row_id,
                    "evidence/generation_id")
        if item.get("head_commit") != envelope["head"]["merged_commit"]:
            _refuse("evidence_head_unbound", row_id,
                    "evidence/head_commit")
        if item.get("producer_role") == item.get("reviewer_role"):
            _refuse("maker_equals_reviewer", row_id,
                    "evidence/reviewer_role")
    if not _nonempty(item.get("producer_role")) \
            or not _nonempty(item.get("reviewer_role")):
        _refuse("field_type_invalid", row_id, "evidence/producer_role")
    return {field: item.get(field)
            for field in sorted(validator.EVIDENCE_FIELDS)}


def _check_ruling(ruling, row_id, envelope, frozen_at):
    if row_id in validator.HARD_ROWS or row_id == "D18":
        _refuse("ruling_on_hard_or_live_pending_row", row_id, "ruling")
    if not isinstance(ruling, dict):
        _refuse("field_type_invalid", row_id, "ruling")
    if ruling.get("row_id") != row_id:
        _refuse("ruling_row_mismatch", row_id, "ruling/row_id")
    if ruling.get("decider") != "Peter Archibong":
        _refuse("ruling_decider_invalid", row_id, "ruling/decider")
    text = ruling.get("exact_text")
    if not _nonempty(text):
        _refuse("field_type_invalid", row_id, "ruling/exact_text")
    if ruling.get("exact_text_sha256") != _sha(text.encode("utf-8")):
        _refuse("ruling_exact_text_hash_mismatch", row_id,
                "ruling/exact_text_sha256")
    if row_id not in text or envelope["board_date"] not in text:
        _refuse("ruling_text_unbound", row_id, "ruling/exact_text")
    scope = ruling.get("scope")
    if not _nonempty(scope) or scope not in text \
            or envelope["board_date"] not in scope:
        _refuse("ruling_scope_unbound", row_id, "ruling/scope")
    if ruling.get("expiry_wat") is None \
            and ruling.get("expiry_event") is None:
        _refuse("expiry_incomplete", row_id, "ruling/expiry_wat")
    if ruling.get("expiry_wat") is not None:
        expiry = _timestamp(ruling["expiry_wat"])
        if expiry is None or expiry <= frozen_at:
            _refuse("ruling_expiry_passed", row_id, "ruling/expiry_wat")
    recorded = _timestamp(ruling.get("recorded_at_wat"))
    if recorded is None:
        _refuse("field_type_invalid", row_id, "ruling/recorded_at_wat")
    if recorded > frozen_at:
        _refuse("ruling_recorded_after_freeze", row_id,
                "ruling/recorded_at_wat")
    if ruling.get("readback_verified") is not True:
        _refuse("ruling_readback_unverified", row_id,
                "ruling/readback_verified")
    related = ruling.get("related_narrowing_sha256")
    if not isinstance(related, list) \
            or len(set(related)) != len(related) \
            or any(not _HASH_RE.match(item or "") for item in related):
        _refuse("related_narrowing_not_append_only_set", row_id,
                "ruling/related_narrowing_sha256")
    if not _HASH_RE.match(ruling.get("record_file_sha256") or ""):
        _refuse("field_type_invalid", row_id,
                "ruling/record_file_sha256")
    return {field: ruling.get(field)
            for field in sorted(validator.RULING_FIELDS)}


def produce_candidate(spec):
    """Assemble one canonical candidate binder from supplied inputs.

    Returns (binder, canonical_bytes). Raises ProducerRefusal with
    a named code on any unbound shape. Derives no status, judges
    no real binder, and grants nothing.
    """
    if not isinstance(spec, dict):
        _refuse("field_type_invalid", None, "spec")
    frozen_at = _timestamp(spec.get("frozen_at_wat"))
    if frozen_at is None:
        _refuse("field_type_invalid", None, "frozen_at_wat")
    if spec.get("generation_id") == validator.FROZEN_GENERATION:
        _refuse("frozen25_generation_not_tomorrow_proof", None,
                "generation_id")
    if not _nonempty(spec.get("generation_id")):
        _refuse("field_type_invalid", None, "generation_id")
    if spec.get("generation_kind") not in ("held", "live", "recheck"):
        _refuse("enum_value_invalid", None, "generation_kind")
    if not _nonempty(spec.get("board_date")):
        _refuse("field_type_invalid", None, "board_date")
    if not _nonempty(spec.get("created_by_role")) \
            or not _nonempty(spec.get("reviewer_role")):
        _refuse("field_type_invalid", None, "created_by_role")
    if spec["created_by_role"] == spec["reviewer_role"]:
        _refuse("maker_equals_reviewer", None, "reviewer_role")
    head = spec.get("head") or {}
    for field in ("merged_commit", "tree_sha", "origin_commit"):
        if not _COMMIT_RE.match(head.get(field) or ""):
            _refuse("field_type_invalid", None, "head/" + field)
    if head["merged_commit"].startswith(validator.FROZEN_HEAD_PREFIX):
        _refuse("frozen25_generation_not_tomorrow_proof", None,
                "head/merged_commit")
    matrix = spec.get("matrix_source") or {}
    if not _nonempty(matrix.get("path")) \
            or Path(matrix["path"]).is_absolute() \
            or ".." in Path(matrix["path"]).parts:
        _refuse("artefact_root_escape", None, "matrix_source/path")
    if not _HASH_RE.match(matrix.get("sha256") or "") \
            or not isinstance(matrix.get("bytes"), int) \
            or isinstance(matrix.get("bytes"), bool) \
            or matrix["bytes"] < 0:
        _refuse("field_type_invalid", None, "matrix_source/sha256")
    frozen_before = spec.get("frozen_status_before")
    if not isinstance(frozen_before, dict) \
            or set(frozen_before) != set(validator.ROW_IDS):
        _refuse("status_before_not_frozen25", None,
                "frozen_status_before")
    rows_in = spec.get("rows")
    if not isinstance(rows_in, list) \
            or [row.get("row_id") for row in rows_in
                if isinstance(row, dict)] != list(validator.ROW_IDS) \
            or len(rows_in) != len(validator.ROW_IDS):
        _refuse("row_order_invalid", None, "rows")
    envelope = {
        "board_date": spec["board_date"],
        "generation_id": spec["generation_id"],
        "head": head,
    }
    rows = []
    for row_in in rows_in:
        row_id = row_in["row_id"]
        if row_in.get("status_before") != frozen_before[row_id] \
                or row_in.get("status_before") not in STATUS_VALUES[:3]:
            _refuse("status_before_not_frozen25", row_id,
                    "status_before")
        if row_in.get("status_after") not in STATUS_VALUES:
            _refuse("enum_value_invalid", row_id, "status_after")
        if row_in.get("ship_disposition") not in DISPOSITION_VALUES:
            _refuse("enum_value_invalid", row_id, "ship_disposition")
        source_in = row_in.get("directive_source") or {}
        verbatim = source_in.get("verbatim_status")
        if verbatim not in ("exact", "partial", "unknown"):
            _refuse("enum_value_invalid", row_id,
                    "directive_source/verbatim_status")
        digest = source_in.get("verbatim_text_sha256")
        text = source_in.get("verbatim_text")
        if text is not None:
            if not isinstance(text, str) \
                    or digest != _sha(text.encode("utf-8")):
                _refuse("verbatim_text_hash_mismatch", row_id,
                        "directive_source/verbatim_text_sha256")
        if verbatim == "exact" and not _HASH_RE.match(digest or ""):
            _refuse("verbatim_text_hash_mismatch", row_id,
                    "directive_source/verbatim_text_sha256")
        if verbatim == "unknown" and digest is not None:
            _refuse("verbatim_text_hash_mismatch", row_id,
                    "directive_source/verbatim_text_sha256")
        if not _nonempty(source_in.get("registry_ref")):
            _refuse("field_type_invalid", row_id,
                    "directive_source/registry_ref")
        evidence = [
            _check_evidence(item, row_id, envelope, frozen_at)
            for item in row_in.get("evidence") or []
        ]
        if row_in.get("status_after") in ("proven", "proven_narrow") \
                and not any(
                    item["required"] and item["result"] == "pass"
                    and item["source_kind"]
                    not in validator.TRACEABILITY_KINDS
                    for item in evidence):
            _refuse("status_moved_without_evidence", row_id,
                    "status_after")
        ruling = row_in.get("ruling")
        if ruling is not None:
            ruling = _check_ruling(ruling, row_id, envelope, frozen_at)
        if row_id in validator.HARD_ROWS \
                and row_in.get("remainder") is not None:
            _refuse("hard_row_remainder_present", row_id, "remainder")
        extension = row_in.get("d06_extension")
        if row_id == "D06":
            if not isinstance(extension, dict) \
                    or set(extension) != validator.D06_EXTENSION_FIELDS \
                    or not _nonempty(extension.get("display_mark")) \
                    or not _nonempty(extension.get("overall_words")):
                _refuse("d06_extension_missing", row_id,
                        "d06_extension")
        elif extension is not None:
            _refuse("d06_extension_missing", row_id, "d06_extension")
        rows.append({
            "row_id": row_id,
            "label_only": row_in.get("label_only"),
            "label_is_directive": False,
            "directive_source": {
                "registry_ref": source_in["registry_ref"],
                "verbatim_status": verbatim,
                "verbatim_text_sha256": digest,
            },
            "status_before": row_in["status_before"],
            "status_after": row_in["status_after"],
            "clear_path": validator.CLEAR_PATH[row_id],
            "evidence": evidence,
            "remainder": row_in.get("remainder"),
            "ruling": ruling,
            "ship_disposition": row_in["ship_disposition"],
            "decision_reason": row_in.get("decision_reason"),
            "d06_extension": row_in.get("d06_extension")
            if row_id == "D06" else None,
            "row_record_sha256": "0" * 64,
        })
    status_counts = {value: 0 for value in STATUS_VALUES}
    disposition_counts = {value: 0 for value in DISPOSITION_VALUES}
    for row in rows:
        status_counts[row["status_after"]] += 1
        disposition_counts[row["ship_disposition"]] += 1
    binder = {
        "schema_version": validator.BINDER_SCHEMA,
        "board_date": spec["board_date"],
        "generation_id": spec["generation_id"],
        "generation_kind": spec["generation_kind"],
        "frozen_at_wat": spec["frozen_at_wat"],
        "matrix_source": {"path": matrix["path"],
                          "sha256": matrix["sha256"]},
        "head": {field: head.get(field)
                 for field in sorted(validator.HEAD_FIELDS)},
        "artefact_inventory_sha256": "0" * 64,
        "counts": {"status": status_counts,
                   "disposition": disposition_counts},
        "rows": rows,
        "supersedes_binder_sha256": spec.get(
            "supersedes_binder_sha256"),
        "created_by_role": spec["created_by_role"],
        "reviewer_role": spec["reviewer_role"],
        "binder_sha256": "0" * 64,
    }
    entries = {}
    for row in rows:
        for item in row["evidence"]:
            key = (item["artefact_root"], item["artefact_path"])
            entry = {
                "artefact_root": item["artefact_root"],
                "artefact_path": item["artefact_path"],
                "artefact_bytes": item["artefact_bytes"],
                "artefact_sha256": item["artefact_sha256"],
            }
            if key in entries and entries[key] != entry:
                _refuse("inventory_entry_conflict", row["row_id"],
                        "evidence/artefact_path")
            entries[key] = entry
    entries[("run_folder", matrix["path"])] = {
        "artefact_root": "run_folder",
        "artefact_path": matrix["path"],
        "artefact_bytes": matrix["bytes"],
        "artefact_sha256": matrix["sha256"],
    }
    inventory = [entries[key] for key in sorted(entries)]
    binder["artefact_inventory_sha256"] = _canonical_sha(inventory)
    for row in rows:
        body = {k: v for k, v in row.items()
                if k != "row_record_sha256"}
        row["row_record_sha256"] = _canonical_sha(body)
    body = {k: v for k, v in binder.items() if k != "binder_sha256"}
    binder["binder_sha256"] = _canonical_sha(body)
    return binder, validator.canonical_json(binder)


def _parse_binder(binder_bytes):
    try:
        binder = json.loads(binder_bytes.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return binder if isinstance(binder, dict) else None


def recompute_binder(binder_bytes, roots, matrix_source_bytes=None,
                     decision_record_bytes=None,
                     prior_binder_bytes=None,
                     expected_board_date=None):
    """Recompute hashes and counts, surface validator derivation.

    Hash and count recomputation here is independent code. Status
    and disposition derivation is the validator alone, named in
    the verdict, so no second derivation can drift. Grants
    nothing.
    """
    binder = _parse_binder(binder_bytes)
    failures = []
    hashes_match = False
    counts_match = False
    recomputed = _sha(binder_bytes)
    if binder is None:
        failures.append("invalid_json")
    else:
        body = {k: v for k, v in binder.items()
                if k != "binder_sha256"}
        try:
            recomputed = _canonical_sha(body)
        except (TypeError, ValueError):
            failures.append("binder_hash_mismatch")
        hashes_match = binder.get("binder_sha256") == recomputed
        if not hashes_match and "binder_hash_mismatch" not in failures:
            failures.append("binder_hash_mismatch")
        rows = binder.get("rows") if isinstance(
            binder.get("rows"), list) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            row_body = {k: v for k, v in row.items()
                        if k != "row_record_sha256"}
            try:
                row_hash = _canonical_sha(row_body)
            except (TypeError, ValueError):
                row_hash = None
            if row.get("row_record_sha256") != row_hash:
                hashes_match = False
                if "row_record_hash_mismatch" not in failures:
                    failures.append("row_record_hash_mismatch")
        entries = {}
        conflict = False
        for row in rows:
            if not isinstance(row, dict):
                continue
            for item in row.get("evidence") or []:
                if not isinstance(item, dict):
                    continue
                key = (item.get("artefact_root"),
                       item.get("artefact_path"))
                entry = {
                    "artefact_root": item.get("artefact_root"),
                    "artefact_path": item.get("artefact_path"),
                    "artefact_bytes": item.get("artefact_bytes"),
                    "artefact_sha256": item.get("artefact_sha256"),
                }
                if key in entries and entries[key] != entry:
                    conflict = True
                entries[key] = entry
        matrix = binder.get("matrix_source") or {}
        if matrix_source_bytes is not None:
            entries[("run_folder", matrix.get("path"))] = {
                "artefact_root": "run_folder",
                "artefact_path": matrix.get("path"),
                "artefact_bytes": len(matrix_source_bytes),
                "artefact_sha256": _sha(matrix_source_bytes),
            }
            inventory = [entries[key] for key in sorted(
                entries, key=lambda k: (str(k[0]), str(k[1])))]
            try:
                inventory_hash = _canonical_sha(inventory)
            except (TypeError, ValueError):
                inventory_hash = None
            if conflict:
                failures.append("inventory_entry_conflict")
                hashes_match = False
            if binder.get("artefact_inventory_sha256") \
                    != inventory_hash:
                hashes_match = False
                failures.append("inventory_hash_mismatch")
        status_counts = {value: 0 for value in STATUS_VALUES}
        disposition_counts = {value: 0 for value in DISPOSITION_VALUES}
        for row in rows:
            if not isinstance(row, dict):
                continue
            if row.get("status_after") in status_counts:
                status_counts[row["status_after"]] += 1
            if row.get("ship_disposition") in disposition_counts:
                disposition_counts[row["ship_disposition"]] += 1
        recorded = binder.get("counts") or {}
        counts_match = recorded.get("status") == status_counts \
            and recorded.get("disposition") == disposition_counts
        if not counts_match:
            failures.append("counts_mismatch")
    verdict = validator.validate_binder(
        binder_bytes, roots,
        matrix_source_bytes=matrix_source_bytes,
        decision_record_bytes=decision_record_bytes,
        prior_binder_bytes=prior_binder_bytes,
        expected_board_date=expected_board_date,
        mode="decision",
    )
    for failure in verdict["failures"]:
        if failure["code"] not in failures:
            failures.append(failure["code"])
    return {
        "schema_version": RECOMPUTE_SCHEMA,
        "derivation_source": "matrix_binder_validator",
        "recomputed_binder_sha256": recomputed,
        "hashes_match": hashes_match,
        "counts_match": counts_match,
        "structure_valid": verdict["structure_valid"],
        "decision_ready": verdict["decision_ready"],
        "decision_ready_grants_anything": False,
        "present_rulings": verdict["present_rulings"],
        "derived_status_counts": verdict["status_counts"],
        "derived_disposition_counts": verdict["disposition_counts"],
        "failure_codes": sorted(set(failures)),
        "validator_verdict": verdict,
    }


def _exotic_residue(text):
    """Name exotic spelling shapes, never widen matching."""
    found = []
    for char in text:
        category = unicodedata.category(char)
        if category == "Cf" and char not in _STRIPPED_FORMAT:
            found.append("format_character")
        elif category in ("Mn", "Mc", "Me"):
            found.append("combining_mark")
        elif "\uff01" <= char <= "\uff5e":
            found.append("fullwidth")
        elif char == "\u2019":
            found.append("curly_apostrophe")
    return sorted(set(found))


def evaluate_attestations(binder_bytes, decision_record_bytes=None,
                          prior_binder_bytes=None):
    """Check attestation separation, windows, and record binding.

    Related narrowing hashes are append-only against a supplied
    prior binder: a removed hash refuses, and a related hash
    alone never covers a row. Exotic spelling residue is named
    as a limit for record reading at S3, never widened here.
    """
    binder = _parse_binder(binder_bytes)
    failures = []
    limits = []
    if binder is None:
        return {
            "schema_version": ATTESTATION_SCHEMA,
            "attestation_ok": False,
            "failure_codes": ["invalid_json"],
            "limits": limits,
        }
    frozen_at = _timestamp(binder.get("frozen_at_wat"))
    if binder.get("created_by_role") == binder.get("reviewer_role"):
        failures.append("maker_equals_reviewer")
    prior_related = {}
    if prior_binder_bytes is not None:
        prior = _parse_binder(prior_binder_bytes) or {}
        for row in prior.get("rows") or []:
            if isinstance(row, dict) and isinstance(
                    row.get("ruling"), dict):
                prior_related[row.get("row_id")] = set(
                    row["ruling"].get("related_narrowing_sha256")
                    or [])
    for row in binder.get("rows") or []:
        if not isinstance(row, dict):
            continue
        row_id = row.get("row_id")
        producers = set()
        for item in row.get("evidence") or []:
            if not isinstance(item, dict):
                continue
            producers.add(item.get("producer_role"))
            if item.get("source_kind") in validator.TRACEABILITY_KINDS \
                    and item.get("reviewer_attested"):
                failures.append("attestation_on_traceability")
            if item.get("reviewer_attested") and \
                    item.get("producer_role") \
                    == item.get("reviewer_role"):
                failures.append("maker_equals_reviewer")
            captured = _timestamp(item.get("captured_at_wat"))
            if captured is None:
                failures.append("field_type_invalid")
            elif frozen_at is not None and captured > frozen_at:
                failures.append("capture_after_freeze")
        ruling = row.get("ruling")
        if not isinstance(ruling, dict):
            continue
        limits.append(
            "Row %s ruling: bytes cannot prove Peter spoke the "
            "words; single-naming, scope-partial, slash-date, "
            "spaced-row, and distant unnamed shapes beside a valid "
            "assent are owned by producer, attestation, and S3 "
            "record reading." % row_id)
        text = ruling.get("exact_text") or ""
        if ruling.get("exact_text_sha256") \
                != _sha(text.encode("utf-8")):
            failures.append("ruling_exact_text_hash_mismatch")
        if ruling.get("readback_verified") is not True:
            failures.append("ruling_readback_unverified")
        recorded = _timestamp(ruling.get("recorded_at_wat"))
        if recorded is not None and frozen_at is not None \
                and recorded > frozen_at:
            failures.append("ruling_recorded_after_freeze")
        if decision_record_bytes is not None:
            if text.encode("utf-8") not in decision_record_bytes:
                failures.append("ruling_text_not_in_record")
            if ruling.get("record_file_sha256") \
                    != _sha(decision_record_bytes):
                failures.append("ruling_record_hash_mismatch")
        related = ruling.get("related_narrowing_sha256") or []
        if len(set(related)) != len(related) or any(
                not _HASH_RE.match(item or "") for item in related):
            failures.append("related_narrowing_not_append_only_set")
        if row_id in prior_related \
                and not prior_related[row_id] <= set(related):
            failures.append("related_narrowing_not_append_only_set")
        residue = _exotic_residue(text)
        if residue:
            limits.append(
                "Row %s ruling exotic spelling residue named, not "
                "widened: %s. Compatibility, format, combining, "
                "and curly hardening only at schema settlement "
                "with discussion cost stated; homoglyph skeleton "
                "not in bytes." % (row_id, ", ".join(residue)))
        d06 = ruling.get("d06_ruling")
        if isinstance(d06, dict) \
                and d06.get("scope_matches_gap_class_attested"):
            attester = d06.get("scope_attested_by_role")
            if attester in (binder.get("created_by_role"),) \
                    or attester in producers:
                failures.append("d06_attester_not_separate")
            attested_at = _timestamp(d06.get("scope_attested_at_wat"))
            if attested_at is None or (
                    recorded is not None and attested_at < recorded) \
                    or (frozen_at is not None
                        and attested_at > frozen_at):
                failures.append("d06_attestation_outside_window")
            binding = {
                "exact_text_sha256": ruling.get("exact_text_sha256"),
                "gap_class": d06.get("gap_class"),
                "uncovered_classes": d06.get("uncovered_classes"),
                "standard_applied": (
                    (row.get("d06_extension") or {}).get(
                        "standard_applied")),
                "standard_set_aside": (
                    (row.get("d06_extension") or {}).get(
                        "standard_set_aside")),
            }
            if d06.get("scope_attestation_binding_sha256") \
                    != _canonical_sha(binding):
                failures.append("d06_ruling_scope_unattested")
    return {
        "schema_version": ATTESTATION_SCHEMA,
        "attestation_ok": not failures,
        "failure_codes": sorted(set(failures)),
        "limits": limits,
    }
