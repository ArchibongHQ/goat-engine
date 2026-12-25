"""Matrix binder producer, recompute, and attestation evaluators.

Lane 819 coordinator tools, beside the version 3 validator and
outside the gate manifest. No pipeline, booker, watcher, release
gate, or delivery path calls this module. The producer assembles
one canonical candidate binder from supplied row inputs and
refuses, by named code, any shape it can already see is unbound:
status before other than the frozen 25 December status map bound
to its source artefact by path, hash, and byte count, future
capture or ruling times, the frozen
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
import math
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
    # Visible content is the floor, one helper in the validator:
    # invisible-only words, roles, scope, and paths prove
    # nothing, while visible wording carrying invisible or
    # combining marks inside it passes byte exact.
    return validator._visible_content(value)


def _refuse(code, row_id=None, field=None):
    raise ProducerRefusal(code, row_id, field)


def _is_hash(value):
    return isinstance(value, str) and bool(_HASH_RE.match(value))


def _is_commit(value):
    return isinstance(value, str) and bool(_COMMIT_RE.match(value))


def _has_surrogate(text):
    return any(0xD800 <= ord(char) <= 0xDFFF for char in text)


def _shape_ok(value, path=()):
    """One JSON shape guard family for supplied spec shapes.

    Records, lists, strings without lone surrogates, finite
    numbers, booleans, and null only, depth capped like the
    validator parse. The frozen status source content is judged
    by the provenance check, which requires exact bytes.
    """
    if path == ("frozen_status_source", "content"):
        return isinstance(value, (bytes, bytearray, str))
    stack = [(value, path, 0)]
    while stack:
        node, node_path, depth = stack.pop()
        if depth > 100:
            return False
        if node_path == ("frozen_status_source", "content"):
            if not isinstance(node, (bytes, bytearray, str)):
                return False
            continue
        if node is None or isinstance(node, bool):
            continue
        if isinstance(node, int):
            continue
        if isinstance(node, float):
            if not math.isfinite(node):
                return False
            continue
        if isinstance(node, str):
            if _has_surrogate(node):
                return False
            continue
        if isinstance(node, list):
            stack.extend(
                (item, node_path + (index,), depth + 1)
                for index, item in enumerate(node))
            continue
        if isinstance(node, dict):
            for key, item in node.items():
                if not isinstance(key, str) or _has_surrogate(key):
                    return False
                stack.append((item, node_path + (key,), depth + 1))
            continue
        return False
    return True


def _bytes_or_none(value):
    # Exact bytes only: a bytearray is a mutable copy shape,
    # never the artefact bytes themselves.
    if isinstance(value, bytes):
        return value
    return None


def _canonical_source_path(path):
    """Canonical relative provenance path, or False.

    Segments are nonempty visible names, each judged through the
    visible-content helper: no doubled or trailing slash, no dot
    segment or dotfile segment, no backslash, no surrounding
    whitespace, no control or format character. The
    recorded path is then the canonical relative path itself,
    not a wider spelling the S3 freeze check must reinterpret.
    """
    if not _nonempty(path) or path != path.strip() \
            or "\\" in path or Path(path).is_absolute():
        return False
    if any(unicodedata.category(char) in ("Cc", "Cf")
           for char in path):
        return False
    return all(_nonempty(segment)
               and not segment.startswith(".")
               for segment in path.split("/"))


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
    if not _nonempty(path):
        _refuse("artefact_root_escape", row_id,
                "evidence/artefact_path")
    if Path(path).is_absolute() or ".." in Path(path).parts:
        _refuse("artefact_root_escape", row_id,
                "evidence/artefact_path")
    if item.get("artefact_root") not in ("run_folder", "repository"):
        _refuse("enum_value_invalid", row_id, "evidence/artefact_root")
    if not _is_hash(item.get("artefact_sha256")):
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
        if digest is not None and not _is_hash(digest):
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
    if not _nonempty(scope):
        _refuse("ruling_scope_unbound", row_id, "ruling/scope")
    if scope not in text or envelope["board_date"] not in scope:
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
            or any(not _is_hash(item) for item in related) \
            or len(set(related)) != len(related):
        _refuse("related_narrowing_not_append_only_set", row_id,
                "ruling/related_narrowing_sha256")
    if not _is_hash(ruling.get("record_file_sha256")):
        _refuse("field_type_invalid", row_id,
                "ruling/record_file_sha256")
    return {field: ruling.get(field)
            for field in sorted(validator.RULING_FIELDS)}


def produce_candidate(spec):
    """Assemble one canonical candidate binder from supplied inputs.

    Returns (binder, canonical_bytes, freeze_provenance). The
    provenance records the frozen status source artefact path,
    hash, and byte count, the frozen map hash, board date, and
    binder hash, for the S3 freeze record beside the binder hash.
    Raises ProducerRefusal with a named code on any unbound shape.
    Derives no status, judges no real binder, and grants nothing.
    The frozen status source record carries exactly path, sha256,
    bytes, and content, the path is a canonical relative path
    with nonempty non-dot segments and no backslash, and the
    content must be the exact frozen artefact bytes, never text
    or a bytearray copy re-encoded here, in the shape
    {"status_before": {row: status}};
    S3 sources that artefact and records its hash, never a silent
    transform of some other census format. Board date truth is
    owned by the validator expected date and the S3 caller.
    """
    if not isinstance(spec, dict) or not _shape_ok(spec):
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
    head = spec.get("head")
    if not isinstance(head, dict):
        _refuse("field_type_invalid", None, "head")
    for field in ("merged_commit", "tree_sha", "origin_commit"):
        if not _is_commit(head.get(field)):
            _refuse("field_type_invalid", None, "head/" + field)
    if head["merged_commit"].startswith(validator.FROZEN_HEAD_PREFIX):
        _refuse("frozen25_generation_not_tomorrow_proof", None,
                "head/merged_commit")
    matrix = spec.get("matrix_source")
    if not isinstance(matrix, dict):
        _refuse("field_type_invalid", None, "matrix_source")
    if not _nonempty(matrix.get("path")):
        _refuse("artefact_root_escape", None, "matrix_source/path")
    if Path(matrix["path"]).is_absolute() \
            or ".." in Path(matrix["path"]).parts:
        _refuse("artefact_root_escape", None, "matrix_source/path")
    if not _is_hash(matrix.get("sha256")) \
            or not isinstance(matrix.get("bytes"), int) \
            or isinstance(matrix.get("bytes"), bool) \
            or matrix["bytes"] < 0:
        _refuse("field_type_invalid", None, "matrix_source/sha256")
    frozen_before = spec.get("frozen_status_before")
    if not isinstance(frozen_before, dict) \
            or set(frozen_before) != set(validator.ROW_IDS):
        _refuse("status_before_not_frozen25", None,
                "frozen_status_before")
    frozen_source = spec.get("frozen_status_source")
    source_map = None
    if isinstance(frozen_source, dict) \
            and set(frozen_source) == {
                "path", "sha256", "bytes", "content"} \
            and _canonical_source_path(frozen_source.get("path")):
        content = frozen_source.get("content")
        if not isinstance(content, bytes):
            content = None
        if content is not None \
                and _is_hash(frozen_source.get("sha256")) \
                and frozen_source["sha256"] == _sha(content) \
                and isinstance(frozen_source.get("bytes"), int) \
                and not isinstance(frozen_source.get("bytes"), bool) \
                and frozen_source["bytes"] == len(content):
            try:
                parsed_source = validator._strict_parse(content)
            except validator._ParseRefusal:
                parsed_source = None
            if isinstance(parsed_source, dict) \
                    and set(parsed_source) == {"status_before"} \
                    and isinstance(parsed_source["status_before"],
                                   dict):
                source_map = parsed_source["status_before"]
    if source_map is None or source_map != frozen_before or any(
            value not in STATUS_VALUES[:3]
            for value in source_map.values()):
        _refuse("frozen_status_source_mismatch", None,
                "frozen_status_source")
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
        source_in = row_in.get("directive_source")
        if not isinstance(source_in, dict):
            _refuse("field_type_invalid", row_id, "directive_source")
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
        if verbatim == "exact" and not _is_hash(digest):
            _refuse("verbatim_text_hash_mismatch", row_id,
                    "directive_source/verbatim_text_sha256")
        if verbatim == "unknown" and digest is not None:
            _refuse("verbatim_text_hash_mismatch", row_id,
                    "directive_source/verbatim_text_sha256")
        if not _nonempty(source_in.get("registry_ref")):
            _refuse("field_type_invalid", row_id,
                    "directive_source/registry_ref")
        evidence_in = row_in.get("evidence")
        if evidence_in is None:
            evidence_in = []
        if not isinstance(evidence_in, list):
            _refuse("field_type_invalid", row_id, "evidence")
        evidence = [
            _check_evidence(item, row_id, envelope, frozen_at)
            for item in evidence_in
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
    provenance = {
        "frozen_status_source": {
            "path": frozen_source["path"],
            "sha256": frozen_source["sha256"],
            "bytes": frozen_source["bytes"],
        },
        "frozen_status_before_sha256": _canonical_sha(frozen_before),
        "board_date": spec["board_date"],
        "binder_sha256": binder["binder_sha256"],
    }
    return binder, validator.canonical_json(binder), provenance


def _parse_binder(binder_bytes):
    """Strict parse through the validator parse, one truth.

    Returns (binder_or_None, failure_code_or_None). Duplicate
    keys, non-finite numbers, lone surrogates, byte order mark,
    trailing data, and deep nesting refuse by the validator code
    instead of last-wins plain parsing or a recursion traceback.
    """
    raw = _bytes_or_none(binder_bytes)
    if raw is None:
        return None, "invalid_json"
    try:
        binder = validator._strict_parse(raw)
    except validator._ParseRefusal as refusal:
        return None, refusal.code
    if not isinstance(binder, dict):
        return None, "field_type_invalid"
    return binder, None


def _counts_equal(recorded, recomputed):
    """Recorded counts equal recomputed, bool never a count."""
    if not isinstance(recorded, dict) \
            or set(recorded) != set(recomputed):
        return False
    return all(
        isinstance(recorded[key], int)
        and not isinstance(recorded[key], bool)
        and recorded[key] == recomputed[key]
        for key in recomputed)


_HASH_FAILURE_CODES = {
    "invalid_json", "duplicate_json_key", "non_finite_number",
    "binder_hash_mismatch", "row_record_hash_mismatch",
    "inventory_hash_mismatch", "inventory_entry_conflict",
}


def recompute_binder(binder_bytes, roots, matrix_source_bytes=None,
                     decision_record_bytes=None,
                     prior_binder_bytes=None,
                     expected_board_date=None):
    """Recompute hashes and counts, surface validator derivation.

    Hash and count recomputation here is independent code. Status
    and disposition derivation is the validator alone, named in
    the verdict, so no second derivation can drift. The booleans
    never read clean beside a structural or inventory failure:
    strict parse refuses duplicate keys, bool is never a count,
    and inventory conflict and mismatch are checked whether or
    not matrix bytes are supplied. Grants nothing.
    """
    raw = _bytes_or_none(binder_bytes)
    failures = []
    hashes_match = False
    counts_match = False
    recomputed = _sha(raw) if raw is not None else _sha(b"")
    binder, parse_code = _parse_binder(binder_bytes)
    if binder is None:
        failures.append(parse_code)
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
        rows = binder.get("rows")
        if not isinstance(rows, list):
            failures.append("field_type_invalid")
            rows = []
            hashes_match = False
        for row in rows:
            if not isinstance(row, dict):
                failures.append("field_type_invalid")
                hashes_match = False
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
        inventory_invalid = False
        for row in rows:
            if not isinstance(row, dict):
                continue
            evidence = row.get("evidence")
            if evidence is None:
                evidence = []
            if not isinstance(evidence, list):
                failures.append("field_type_invalid")
                inventory_invalid = True
                continue
            for item in evidence:
                if not isinstance(item, dict):
                    failures.append("field_type_invalid")
                    inventory_invalid = True
                    continue
                root_name = item.get("artefact_root")
                rel_path = item.get("artefact_path")
                if not isinstance(root_name, str) \
                        or not isinstance(rel_path, str):
                    failures.append("field_type_invalid")
                    inventory_invalid = True
                    continue
                key = (root_name, rel_path)
                entry = {
                    "artefact_root": root_name,
                    "artefact_path": rel_path,
                    "artefact_bytes": item.get("artefact_bytes"),
                    "artefact_sha256": item.get("artefact_sha256"),
                }
                if key in entries and entries[key] != entry:
                    conflict = True
                entries[key] = entry
        matrix = binder.get("matrix_source")
        if not isinstance(matrix, dict):
            failures.append("field_type_invalid")
            inventory_invalid = True
            matrix = {}
        matrix_bytes = _bytes_or_none(matrix_source_bytes)
        if matrix_source_bytes is not None and matrix_bytes is None:
            failures.append("field_type_invalid")
            inventory_invalid = True
        if matrix_bytes is not None:
            matrix_path = matrix.get("path")
            if not isinstance(matrix_path, str):
                failures.append("field_type_invalid")
                inventory_invalid = True
            else:
                key = ("run_folder", matrix_path)
                entry = {
                    "artefact_root": "run_folder",
                    "artefact_path": matrix_path,
                    "artefact_bytes": len(matrix_bytes),
                    "artefact_sha256": _sha(matrix_bytes),
                }
                if key in entries and entries[key] != entry:
                    conflict = True
                entries[key] = entry
        inventory = [entries[key] for key in sorted(entries)]
        try:
            inventory_hash = _canonical_sha(inventory)
        except (TypeError, ValueError):
            inventory_hash = None
        if conflict:
            failures.append("inventory_entry_conflict")
            hashes_match = False
        if inventory_invalid:
            hashes_match = False
        if binder.get("artefact_inventory_sha256") != inventory_hash:
            hashes_match = False
            failures.append("inventory_hash_mismatch")
        status_counts = {value: 0 for value in STATUS_VALUES}
        disposition_counts = {value: 0 for value in DISPOSITION_VALUES}
        counts_shape_invalid = False
        for row in rows:
            if not isinstance(row, dict):
                continue
            # Type guard before dict membership: an unhashable
            # list or record status must name field_type_invalid,
            # never raise TypeError out of the counts loop.
            status = row.get("status_after")
            if not isinstance(status, str):
                counts_shape_invalid = True
            elif status in status_counts:
                status_counts[status] += 1
            disposition = row.get("ship_disposition")
            if not isinstance(disposition, str):
                counts_shape_invalid = True
            elif disposition in disposition_counts:
                disposition_counts[disposition] += 1
        if counts_shape_invalid:
            failures.append("field_type_invalid")
        recorded = binder.get("counts")
        if not isinstance(recorded, dict):
            recorded = {}
        counts_match = not counts_shape_invalid and _counts_equal(
            recorded.get("status"), status_counts) and _counts_equal(
                recorded.get("disposition"), disposition_counts)
        if not counts_match:
            failures.append("counts_mismatch")
    optional = {}
    for name, value in (
            ("matrix_source_bytes", matrix_source_bytes),
            ("decision_record_bytes", decision_record_bytes),
            ("prior_binder_bytes", prior_binder_bytes)):
        converted = _bytes_or_none(value)
        if value is not None and converted is None:
            failures.append("field_type_invalid")
            hashes_match = False
            counts_match = False
        optional[name] = converted
    if raw is None or not isinstance(roots, dict):
        if not isinstance(roots, dict):
            failures.append("field_type_invalid")
        verdict = validator._empty_verdict(
            failures[0] if failures else "invalid_json",
            None, recomputed)
    else:
        verdict = validator.validate_binder(
            raw, roots,
            matrix_source_bytes=optional["matrix_source_bytes"],
            decision_record_bytes=optional["decision_record_bytes"],
            prior_binder_bytes=optional["prior_binder_bytes"],
            expected_board_date=expected_board_date,
            mode="decision",
        )
    for failure in verdict["failures"]:
        if failure["code"] not in failures:
            failures.append(failure["code"])
        if failure["code"] in _HASH_FAILURE_CODES:
            hashes_match = False
        # Validator counts_mismatch is recorded against derived,
        # a different claim from counts_match here, recorded
        # against recomputed from rows. Folding it would break
        # the honest synthetic shape that recomputes clean while
        # deriving not ready. Only counts shape faults fold.
        if failure["code"] == "field_type_invalid" and str(
                failure.get("field_path") or "").startswith("counts"):
            counts_match = False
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

    Invalid frozen, recorded, captured, and attested times name
    field_type_invalid instead of skipping their window. The D06
    attester must be a nonempty role separate from creator and
    evidence producers, and every evidence producer and reviewer
    role must be a visible-content string attested or not.
    Ruling exact text and scope must carry visible content and
    the decider must read Peter Archibong exactly, a D06 ruling
    must carry its D06 object with scope attested, and a D06
    object on another row refuses. A supplied prior binder that
    does not strict-parse, or whose rows are not records with an
    exact row identity D01 to D20 once each, names
    prior_binder_unparseable instead of emptying, renaming, or
    last-wins shrinking append-only checking. A current row
    outside the twenty identities names field_type_invalid.
    Related narrowing hashes are append-only against that prior: a removed hash refuses, and
    a related hash alone never covers a row. Malformed shapes
    refuse by name, never by traceback. Exotic spelling residue
    is named as a limit for record reading at S3, never widened
    here. Bytes cannot prove Peter spoke the words.
    """
    binder, parse_code = _parse_binder(binder_bytes)
    failures = []
    limits = []
    if binder is None:
        return {
            "schema_version": ATTESTATION_SCHEMA,
            "attestation_ok": False,
            "failure_codes": [parse_code],
            "limits": limits,
        }
    record = _bytes_or_none(decision_record_bytes)
    if decision_record_bytes is not None and record is None:
        failures.append("field_type_invalid")
    frozen_at = _timestamp(binder.get("frozen_at_wat"))
    if frozen_at is None:
        failures.append("field_type_invalid")
    creator = binder.get("created_by_role")
    reviewer = binder.get("reviewer_role")
    if not _nonempty(creator) or not _nonempty(reviewer):
        failures.append("field_type_invalid")
    elif creator == reviewer:
        failures.append("maker_equals_reviewer")
    prior_related = {}
    if prior_binder_bytes is not None:
        prior, prior_code = _parse_binder(prior_binder_bytes)
        if prior is None:
            failures.append("prior_binder_unparseable")
        else:
            prior_rows = prior.get("rows")
            if not isinstance(prior_rows, list):
                failures.append("prior_binder_unparseable")
                prior_rows = []
            for row in prior_rows:
                # Prior row shape is part of the append-only claim:
                # a non-record row, a row_id outside the exact
                # twenty identities (trailing space, D99, case
                # variant), a present non-record ruling, or a
                # duplicate row_id must name
                # prior_binder_unparseable, never skip, rename, or
                # last-wins shrink the related set being checked.
                if not isinstance(row, dict) \
                        or row.get("row_id") not in validator.ROW_IDS \
                        or row["row_id"] in prior_related:
                    failures.append("prior_binder_unparseable")
                    continue
                ruling = row.get("ruling")
                if ruling is None:
                    prior_related[row["row_id"]] = set()
                    continue
                if not isinstance(ruling, dict):
                    failures.append("prior_binder_unparseable")
                    prior_related[row["row_id"]] = set()
                    continue
                related = ruling.get("related_narrowing_sha256")
                if not isinstance(related, list) or any(
                        not _is_hash(item) for item in related):
                    failures.append(
                        "related_narrowing_not_append_only_set")
                    prior_related[row["row_id"]] = set()
                    continue
                prior_related[row["row_id"]] = set(related)
    rows = binder.get("rows")
    if not isinstance(rows, list):
        failures.append("field_type_invalid")
        rows = []
    for row in rows:
        if not isinstance(row, dict):
            failures.append("field_type_invalid")
            continue
        row_id = row.get("row_id")
        if row_id not in validator.ROW_IDS:
            # A renamed current row never meets its prior row, so
            # append-only checking would empty from this side too.
            failures.append("field_type_invalid")
            continue
        producers = set()
        evidence = row.get("evidence")
        if evidence is None:
            evidence = []
        if not isinstance(evidence, list):
            failures.append("field_type_invalid")
            evidence = []
        for item in evidence:
            if not isinstance(item, dict):
                failures.append("field_type_invalid")
                continue
            producer_role = item.get("producer_role")
            if _nonempty(producer_role):
                producers.add(producer_role)
            else:
                # Separation cannot be judged on a malformed role
                # whether or not the item claims attestation.
                failures.append("field_type_invalid")
            if not _nonempty(item.get("reviewer_role")):
                failures.append("field_type_invalid")
            if item.get("source_kind") in validator.TRACEABILITY_KINDS \
                    and item.get("reviewer_attested"):
                failures.append("attestation_on_traceability")
            if item.get("reviewer_attested") and \
                    producer_role == item.get("reviewer_role"):
                failures.append("maker_equals_reviewer")
            captured = _timestamp(item.get("captured_at_wat"))
            if captured is None:
                failures.append("field_type_invalid")
            elif frozen_at is not None and captured > frozen_at:
                failures.append("capture_after_freeze")
        ruling = row.get("ruling")
        if ruling is None:
            continue
        if not isinstance(ruling, dict):
            failures.append("field_type_invalid")
            continue
        limits.append(
            "Row %s ruling: bytes cannot prove Peter spoke the "
            "words; single-naming, scope-partial, slash-date, "
            "spaced-row, and distant unnamed shapes beside a valid "
            "assent are owned by producer, attestation, and S3 "
            "record reading." % row_id)
        text = ruling.get("exact_text")
        if not _nonempty(text):
            # Empty or invisible-only text binds to a record
            # carrying the same invisible bytes and proves no
            # ruling words; visible content is the floor.
            failures.append("field_type_invalid")
            text = text if isinstance(text, str) else ""
        if not _nonempty(ruling.get("scope")):
            failures.append("field_type_invalid")
        if ruling.get("decider") != "Peter Archibong":
            failures.append("field_type_invalid")
        try:
            text_bytes = text.encode("utf-8")
        except UnicodeEncodeError:
            failures.append("field_type_invalid")
            text_bytes = b""
        if ruling.get("exact_text_sha256") != _sha(text_bytes):
            failures.append("ruling_exact_text_hash_mismatch")
        if ruling.get("readback_verified") is not True:
            failures.append("ruling_readback_unverified")
        recorded = _timestamp(ruling.get("recorded_at_wat"))
        if recorded is None:
            failures.append("field_type_invalid")
        elif frozen_at is not None and recorded > frozen_at:
            failures.append("ruling_recorded_after_freeze")
        if record is not None:
            if text_bytes not in record:
                failures.append("ruling_text_not_in_record")
            if ruling.get("record_file_sha256") != _sha(record):
                failures.append("ruling_record_hash_mismatch")
        related = ruling.get("related_narrowing_sha256")
        if not isinstance(related, list) or any(
                not _is_hash(item) for item in related) or \
                len(set(related)) != len(related):
            failures.append("related_narrowing_not_append_only_set")
            related = []
        if isinstance(row_id, str) and row_id in prior_related \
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
        if row_id == "D06" and d06 is None:
            failures.append("field_type_invalid")
        elif d06 is not None and row_id != "D06":
            failures.append("field_type_invalid")
        elif d06 is not None and not isinstance(d06, dict):
            failures.append("field_type_invalid")
        elif isinstance(d06, dict) and d06.get(
                "scope_matches_gap_class_attested") is not True:
            # A present D06 ruling with scope unattested, false,
            # or malformed is inside the separation claim; the
            # validator names the same code on its path.
            failures.append("d06_ruling_scope_unattested")
        elif isinstance(d06, dict):
            attester = d06.get("scope_attested_by_role")
            if not _nonempty(attester) or attester == creator \
                    or attester in producers:
                failures.append("d06_attester_not_separate")
            attested_at = _timestamp(d06.get("scope_attested_at_wat"))
            if attested_at is None:
                failures.append("field_type_invalid")
                failures.append("d06_attestation_outside_window")
            elif (recorded is not None and attested_at < recorded) \
                    or (frozen_at is not None
                        and attested_at > frozen_at):
                failures.append("d06_attestation_outside_window")
            extension = row.get("d06_extension")
            if not isinstance(extension, dict):
                extension = {}
            binding = {
                "exact_text_sha256": ruling.get("exact_text_sha256"),
                "gap_class": d06.get("gap_class"),
                "uncovered_classes": d06.get("uncovered_classes"),
                "standard_applied": extension.get("standard_applied"),
                "standard_set_aside": extension.get(
                    "standard_set_aside"),
            }
            try:
                binding_hash = _canonical_sha(binding)
            except (TypeError, ValueError):
                binding_hash = None
            if d06.get("scope_attestation_binding_sha256") \
                    != binding_hash:
                failures.append("d06_ruling_scope_unattested")
    return {
        "schema_version": ATTESTATION_SCHEMA,
        "attestation_ok": not failures,
        "failure_codes": sorted(set(failures)),
        "limits": limits,
    }
