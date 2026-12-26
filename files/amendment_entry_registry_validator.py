"""Amendment entry registry validator, coordinator proof tool.

Judges one canonical amendment entry fixture registry artefact
(schema amendment-entry-fixture-registry-1, 186 rows, lane 644
construction) against its bundle: lane 630 and lane 636 source bytes,
a reviewer transcription record, an external binding record carrying
amendment_entry_registry_sha256, and a rerun scope record. Stop shapes
follow lane 648: refusal is exit 2 with no semantic finding, finding
is exit 1 on readable canonical bytes, pass is exit 0 for the lawful
baseline and controls only.

This tool is outside the gate manifest. No pipeline, booker, watcher,
census, release gate, or delivery path calls it. A pass proves only
that the supplied registry bytes and bundle match lane 644. It does
not run the 186 entry rows, fill an entry record, start code, merge,
pass a census, grant permission, record a narrowing, rule on any
matter, book, deliver, lift the halt, restore a job, or launch. The
validator cannot prove from bytes alone that the reviewer extraction
was faithful to lane 636; missing reviewer comparison is a finding,
never a silent pass.

The pure core opens no file and reads no clock, environment, network,
or subprocess. Only the wrapper reads the named bundle paths and
writes the one output path named.

Shared reliance definitions live in files/amendment_reliance.py,
lane712. Naming decision: this entry registry validator judges the
186 row entry fixture registry only. The name
amendment_registry_validator.py is reserved for the separate 104
row lane 612 registry validator and must not be created as an
alias or copy of this tool. The expected constants below are the
shared object from amendment_reliance, bound by
entry_registry_constants_sha256, so a fixture cannot silently
follow a constants change in this file alone.
"""

import hashlib
import json
import sys
from pathlib import Path

import amendment_reliance as reliance

SCHEMA_VERSION = "amendment-entry-fixture-registry-1"
CANONICAL_FORM = "canonical-json-1"
REGISTRY_REVISION = "lane636-registry-1"
BASELINE_ID = "B0"
ENTRY_SCHEMA_NAME = "amendment-registry-validator-entry-1"

SEPARATE_COUNT_FAMILIES = {
    "validator_fixture_rows": 94,
    "amendment_registry_counted_executions": 103,
    "amendment_registry_rows": 104,
    "manifest_modules_at_lane623_read": 51,
    "manifest_closure_at_lane623_read": 341,
}

EXPECTED_SOURCES = [
    {"lane": 630,
     "path": "lane630-amendment-registry-validator-entry.md",
     "byte_count": 30213,
     "sha256": "e5e8f791b24c267e10eb6d5c8facd6a7b60891ef2df1f220bdb0464"
               "b2c4bbe42"},
    {"lane": 636,
     "path": "lane636-amendment-registry-validator-entry-stops.md",
     "byte_count": 32775,
     "sha256": "dae88237c822afd246fdc63f4a3e6b771c63fecc2ae3025889e4d45"
               "af787f7ac"},
]

EXPECTED_CONSTANTS = reliance.ENTRY_REGISTRY_CONSTANTS

FAMILY_TOTALS = [("P", 10), ("A", 22), ("S", 14), ("F", 20), ("B", 28),
                 ("X", 16), ("M", 14), ("O", 14), ("G", 18), ("V", 18),
                 ("C", 12)]
EXPECTED_IDS = ["%s%02d" % (family, number)
                for family, total in FAMILY_TOTALS
                for number in range(1, total + 1)]
FAMILIES = {family for family, _ in FAMILY_TOTALS}
LAYERS = {"REFUSAL", "STOPPED", "VOID", "CONTROL"}
DERIVED_KINDS = {None, "stopped", "void", "complete"}
REPAIR_CODES = {"RA", "RB", "RC", "RD", "RE", "RF", "RG", "RH", "NONE"}
CONFLATED_BINDING_FIELDS = (
    "amendment_registry_sha256", "ss_case_registry_sha256",
    "record_sha256", "signed_hash", "manifest_digest",
    "suite_record_hash", "gate_manifest_digest",
)
GRANTS = ("closes_issue_1", "entry_complete", "code_start_granted",
          "census_pass", "permission_granted", "narrowing_recorded",
          "ruling_granted", "ship_permission", "halt_lift_granted")

HEADER_FIELDS = {"schema_version", "canonical_form", "registry_revision",
                 "baseline_id", "entry_schema_name",
                 "separate_count_families", "source_packets", "counts"}
COUNT_FIELDS = {"registry_rows", "unique_identifiers",
                "counted_executions", "alias_rows", "stop_void_shapes",
                "refusal_rows", "stopped_rows", "void_rows",
                "control_rows", "control_complete_rows",
                "control_stopped_rows", "exit_0_rows", "exit_1_rows",
                "exit_2_rows", "family_counts"}
CONSTANT_FIELDS = {"baseline_id", "alias_map", "layer_exit_map",
                   "repair_codes", "construction_rules",
                   "identifier_rule", "acceptance_rule"}
ENTRY_FIELDS = {"id", "family", "delta", "layer", "exit_code",
                "derived_kind", "field", "repair_code"}
SOURCE_FIELDS = {"lane", "path", "byte_count", "sha256"}

# Locator allowlist, lane712: only these closed schema key names may
# appear in a field path. Every other key name is withheld as <key>,
# so a secret used as a key name never echoes in an error.
LOCATOR_KNOWN_KEYS = (
    HEADER_FIELDS | COUNT_FIELDS | CONSTANT_FIELDS | ENTRY_FIELDS
    | SOURCE_FIELDS
    | {"header", "constants", "entries", "counts", "family_counts"}
    | set(SEPARATE_COUNT_FAMILIES) | FAMILIES | LAYERS | REPAIR_CODES
    | set(EXPECTED_CONSTANTS["layer_exit_map"])
    | set(EXPECTED_CONSTANTS["repair_codes"]))


def _error(code, field, message, repair):
    return {"code": code, "field": field, "message": message,
            "repair": repair}


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


class _Marker:
    def __init__(self, kind):
        self.kind = kind


def strict_load_registry(data):
    """Strict parse. Returns (obj, refusal errors)."""
    errors = []
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None, [_error("parse_invalid_utf8", "artefact bytes",
                             "Artefact bytes are not valid UTF-8.", "VA")]
    if text[:1].isspace():
        return None, [_error("canonical_bytes_mismatch", "artefact bytes",
                             "Leading whitespace breaks canonical form.",
                             "VA")]

    # Lane741: hostile nesting refuses by name before the
    # duplicate scanner, the parser, or the marker walk can
    # recurse into a crash. The cap sits above the scanner cap,
    # so a duplicate at depth 210 keeps its placeholder refusal.
    try:
        reliance.check_json_text_depth(text)
    except reliance.NestingTooDeep:
        return None, [_error(
            "nesting_too_deep", "artefact bytes",
            "Artefact nesting exceeds the shared depth cap and "
            "refuses before judgement; no part of the nested "
            "value is echoed.", "VA")]

    # Lane729: duplicate locators carry the parent path from the
    # reliance scanner, formatted through the closed allowlist, so
    # a known schema key locates exactly and every other key name
    # stays withheld. The pairs hook only counts, covering a
    # duplicate the scanner could not reach with the placeholder.
    scanned_duplicates = reliance.duplicate_key_paths(text)
    for parent, key in scanned_duplicates:
        segments = [segment if isinstance(segment, int)
                    or segment in LOCATOR_KNOWN_KEYS else "<key>"
                    for segment in parent]
        segments.append(key if key in LOCATOR_KNOWN_KEYS
                        else "<duplicate-key>")
        errors.append(_error(
            "duplicate_key",
            "/" + "/".join(str(segment) for segment in segments),
            "Duplicate key refuses before judgement; only closed "
            "schema key names appear in the locator.",
            "VA"))
    hook_duplicates = [0]

    def pairs_hook(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                hook_duplicates[0] += 1
            obj[key] = value
        return obj

    decoder = json.JSONDecoder(
        object_pairs_hook=pairs_hook,
        parse_float=lambda token: _Marker("float_forbidden"),
        parse_constant=lambda token: _Marker("non_finite_number"))
    try:
        obj, end = decoder.raw_decode(text)
    except json.JSONDecodeError:
        return None, [_error("parse_invalid_utf8", "artefact bytes",
                             "Artefact is not one JSON value.",
                             "VA")]
    except ValueError:
        return None, [_error(
            "parse_invalid_utf8", "artefact bytes",
            "Artefact carries a number token beyond the parser "
            "conversion limit and refuses before judgement.", "VA")]
    except RecursionError:
        # Lane741 defence in depth: the text depth pre-scan makes
        # this unreachable at the shared cap, but a caller running
        # under a lowered recursion limit still meets a named
        # refusal, never a crash.
        return None, [_error(
            "nesting_too_deep", "artefact bytes",
            "Artefact nesting exceeds the shared depth cap and "
            "refuses before judgement; no part of the nested "
            "value is echoed.", "VA")]
    for _ in range(hook_duplicates[0] - len(scanned_duplicates)):
        errors.append(_error(
            "duplicate_key", "/<duplicate-key>",
            "Duplicate key refuses before judgement; the scanner "
            "could not reach its parent path, so the placeholder "
            "locates it and the key name stays withheld.",
            "VA"))
    remainder = text[end:]
    if remainder == "":
        errors.append(_error("canonical_bytes_mismatch", "artefact bytes",
                             "Final newline is missing.", "VA"))
    elif remainder == "\n\n":
        errors.append(_error("canonical_bytes_mismatch", "artefact bytes",
                             "Second final newline breaks canonical "
                             "form.", "VA"))
    elif remainder != "\n":
        errors.append(_error("trailing_bytes", "artefact bytes",
                             "Bytes after the JSON value refuse.", "VA"))
    if errors:
        return None, errors
    if not isinstance(obj, dict):
        return None, [_error("top_level_shape", "/",
                             "Artefact must be one JSON object.", "VA")]
    marker_errors = []
    _find_markers(obj, "", marker_errors)
    if marker_errors:
        return None, marker_errors
    return obj, []


def _find_markers(value, path, errors):
    # Lane741: iterative walk, same document order as the old
    # recursion (sorted object keys, list order), with the shared
    # depth cap as a guard for direct callers. The strict loader
    # pre-scans text depth, so the guard is defence in depth; a
    # branch beyond the cap names nesting_too_deep once and is
    # not descended. Lane773: a shared graph is summarised once
    # per distinct container; an occurrence subtree is pruned
    # only when no marker is reachable and parent depth plus
    # its intrinsic height stays within the cap, so shared
    # markers still report once per reference path in order and
    # a deep occurrence of a shallow-passed branch still names
    # nesting_too_deep, at distinct-container cost.
    summary, _pinned = reliance.substructure_summary(
        value, lambda item: isinstance(item, _Marker))
    stack = [(value, path, 0)]
    while stack:
        item, item_path, parent_depth = stack.pop()
        if isinstance(item, _Marker):
            errors.append(_error(
                item.kind, item_path or "/",
                "Only plain integers are lawful numbers "
                "in this artefact.", "VA"))
        elif isinstance(item, (dict, list)):
            depth = parent_depth + 1
            if depth > reliance.MAX_NESTING_DEPTH:
                errors.append(_error(
                    "nesting_too_deep", item_path or "/",
                    "Artefact nesting exceeds the shared depth "
                    "cap and refuses before judgement; no part "
                    "of the nested value is echoed.", "VA"))
                continue
            # An exotic container subclass handing back fresh
            # children per read misses the summary and descends
            # unpruned, exactly as the old walk did.
            height, flagged = summary.get(
                id(item), (float("inf"), True))
            if not flagged and (
                    parent_depth + height
                    <= reliance.MAX_NESTING_DEPTH):
                continue
            if isinstance(item, dict):
                for key in reversed(sorted(item)):
                    segment = (key if key in LOCATOR_KNOWN_KEYS
                               else "<key>")
                    stack.append((item[key],
                                  item_path + "/" + segment, depth))
            else:
                for index in range(len(item) - 1, -1, -1):
                    stack.append((item[index],
                                  "%s/%d" % (item_path, index), depth))


def canonical_registry_bytes(obj):
    # Lane741: the encoder recurses, so the shared cap is checked
    # first. The judged path reaches here only after closed-shape
    # checks bound the depth near five; a deep direct value
    # refuses by name instead of crashing. Lane773: the check
    # costs distinct containers; the bytes are the expanded
    # value, so a shared graph encodes at its expanded size by
    # construction and no memo shrinks them.
    reliance.check_value_depth(obj)
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)
    return (text + "\n").encode("utf-8")


def _check_exact_fields(obj, expected, path, errors):
    if not isinstance(obj, dict):
        errors.append(_error("field_type_invalid", path or "/",
                             "Expected one JSON object.", "VA"))
        return False
    for name in sorted(expected - set(obj)):
        errors.append(_error("missing_field", path + "/" + name,
                             "Required field at this field path is "
                             "missing.", "VA"))
    for name in sorted(set(obj) - expected):
        errors.append(_error(
            "unknown_field", path + "/<unknown-key>",
            "Field at this field path widens the closed shape "
            "and refuses; the key name is withheld.", "VA"))
    return True


def _identity(obj, name, expected, path, errors):
    if name in obj and obj[name] != expected:
        errors.append(_error(
            "identity_mismatch", path + "/" + name,
            "Identity constant at this field path does not match "
            "the exact required value; the found value is never "
            "echoed.", "VA"))


def check_closed_shape(obj):
    errors = []
    if not _check_exact_fields(obj, {"header", "constants", "entries"},
                               "", errors):
        return errors
    header = obj.get("header")
    if isinstance(header, dict):
        _check_exact_fields(header, HEADER_FIELDS, "/header", errors)
        _identity(header, "schema_version", SCHEMA_VERSION, "/header",
                  errors)
        _identity(header, "canonical_form", CANONICAL_FORM, "/header",
                  errors)
        _identity(header, "registry_revision", REGISTRY_REVISION,
                  "/header", errors)
        _identity(header, "baseline_id", BASELINE_ID, "/header", errors)
        _identity(header, "entry_schema_name", ENTRY_SCHEMA_NAME,
                  "/header", errors)
        families = header.get("separate_count_families")
        if _check_exact_fields(families, set(SEPARATE_COUNT_FAMILIES),
                               "/header/separate_count_families", errors):
            for name, expected in SEPARATE_COUNT_FAMILIES.items():
                _identity(families, name, expected,
                          "/header/separate_count_families", errors)
        packets = header.get("source_packets")
        if not isinstance(packets, list) or len(packets) != 2:
            errors.append(_error(
                "field_type_invalid", "/header/source_packets",
                "Exactly two source packet objects are required.", "VA"))
        else:
            for index, packet in enumerate(packets):
                path = "/header/source_packets/%d" % index
                if not _check_exact_fields(packet, SOURCE_FIELDS, path,
                                           errors):
                    continue
                if not _is_int(packet.get("lane")):
                    errors.append(_error("field_type_invalid",
                                         path + "/lane",
                                         "Lane must be an integer.",
                                         "VA"))
                if not isinstance(packet.get("path"), str) \
                        or not packet["path"]:
                    errors.append(_error("field_type_invalid",
                                         path + "/path",
                                         "Path label must be a "
                                         "non-empty string.", "VA"))
                if not _is_int(packet.get("byte_count")) \
                        or packet["byte_count"] < 0:
                    errors.append(_error("field_type_invalid",
                                         path + "/byte_count",
                                         "Byte count must be a plain "
                                         "integer.", "VA"))
                digest = packet.get("sha256")
                if not isinstance(digest, str) or len(digest) != 64 \
                        or any(c not in "0123456789abcdef"
                               for c in digest):
                    errors.append(_error("field_type_invalid",
                                         path + "/sha256",
                                         "Source hash must be 64 "
                                         "lowercase hex characters.",
                                         "VA"))
        counts = header.get("counts")
        if _check_exact_fields(counts, COUNT_FIELDS, "/header/counts",
                               errors):
            for name in sorted(COUNT_FIELDS - {"family_counts"}):
                if name in counts and not _is_int(counts[name]):
                    errors.append(_error(
                        "field_type_invalid", "/header/counts/" + name,
                        "Count must be a plain integer.", "VA"))
            family_counts = counts.get("family_counts")
            if _check_exact_fields(family_counts, FAMILIES,
                                   "/header/counts/family_counts",
                                   errors):
                for name in sorted(FAMILIES):
                    if name in family_counts \
                            and not _is_int(family_counts[name]):
                        errors.append(_error(
                            "field_type_invalid",
                            "/header/counts/family_counts/" + name,
                            "Family count must be a plain integer.",
                            "VA"))
    elif "header" in obj:
        errors.append(_error("field_type_invalid", "/header",
                             "Header must be one JSON object.", "VA"))
    constants = obj.get("constants")
    if isinstance(constants, dict):
        _check_exact_fields(constants, CONSTANT_FIELDS, "/constants",
                            errors)
        _identity(constants, "baseline_id", BASELINE_ID, "/constants",
                  errors)
        if "alias_map" in constants and constants["alias_map"] != {}:
            errors.append(_error(
                "field_type_invalid", "/constants/alias_map",
                "Alias map must be exactly empty; every row is counted "
                "in its own right.", "VA"))
    elif "constants" in obj:
        errors.append(_error("field_type_invalid", "/constants",
                             "Constants must be one JSON object.", "VA"))
    entries = obj.get("entries")
    if not isinstance(entries, list):
        if "entries" in obj:
            errors.append(_error("field_type_invalid", "/entries",
                                 "Entries must be one array in lane "
                                 "636 table order.", "VA"))
        return errors
    for index, entry in enumerate(entries):
        path = "/entries/%d" % index
        if not _check_exact_fields(entry, ENTRY_FIELDS, path, errors):
            continue
        for name in ("id", "delta", "field"):
            if name in entry and (not isinstance(entry[name], str)
                                  or not entry[name]):
                errors.append(_error(
                    "field_type_invalid", path + "/" + name,
                    "Field at this field path must be a non-empty "
                    "string.", "VA"))
        if "family" in entry and entry["family"] not in FAMILIES:
            errors.append(_error("enum_invalid", path + "/family",
                                 "Family must be one closed letter.",
                                 "VA"))
        if "layer" in entry and entry["layer"] not in LAYERS:
            errors.append(_error("enum_invalid", path + "/layer",
                                 "Layer must be REFUSAL, STOPPED, VOID, "
                                 "or CONTROL.", "VA"))
        if "exit_code" in entry and (not _is_int(entry["exit_code"])
                                     or entry["exit_code"] not in
                                     (0, 1, 2)):
            errors.append(_error(
                "field_type_invalid", path + "/exit_code",
                "Exit code must be integer 0, 1, or 2; boolean never "
                "counts as integer.", "VA"))
        if "derived_kind" in entry \
                and entry["derived_kind"] not in DERIVED_KINDS:
            errors.append(_error(
                "enum_invalid", path + "/derived_kind",
                "Derived kind must be null, stopped, void, or "
                "complete.", "VA"))
        if "repair_code" in entry \
                and entry["repair_code"] not in REPAIR_CODES:
            errors.append(_error("enum_invalid", path + "/repair_code",
                                 "Repair code must be RA to RH or "
                                 "NONE.", "VA"))
    return errors


def expected_placement(entry_id):
    family, number = entry_id[0], int(entry_id[1:])
    if family == "P" and number <= 9:
        return "REFUSAL", 2, None
    if family == "V":
        return "VOID", 1, "void"
    if family == "C":
        if entry_id == "C11":
            return "CONTROL", 1, "stopped"
        return "CONTROL", 0, "complete"
    return "STOPPED", 1, "stopped"


def derive_counts(entries, alias_map):
    def count(predicate):
        return sum(1 for row in entries if predicate(row))

    return {
        "registry_rows": len(entries),
        "unique_identifiers": len({row["id"] for row in entries}),
        "counted_executions": len(entries) - len(alias_map),
        "alias_rows": len(alias_map),
        "stop_void_shapes": count(
            lambda r: r["layer"] in ("REFUSAL", "STOPPED", "VOID")
            and not (r["layer"] == "CONTROL")),
        "refusal_rows": count(lambda r: r["layer"] == "REFUSAL"),
        "stopped_rows": count(lambda r: r["layer"] == "STOPPED"),
        "void_rows": count(lambda r: r["layer"] == "VOID"),
        "control_rows": count(lambda r: r["layer"] == "CONTROL"),
        "control_complete_rows": count(
            lambda r: r["layer"] == "CONTROL"
            and r["derived_kind"] == "complete"),
        "control_stopped_rows": count(
            lambda r: r["layer"] == "CONTROL"
            and r["derived_kind"] == "stopped"),
        "exit_0_rows": count(lambda r: r["exit_code"] == 0),
        "exit_1_rows": count(lambda r: r["exit_code"] == 1),
        "exit_2_rows": count(lambda r: r["exit_code"] == 2),
        "family_counts": {
            family: count(lambda r, f=family: r["family"] == f)
            for family, _ in FAMILY_TOTALS},
    }


def derive_sequence_and_counts(obj):
    findings = []
    entries = obj["entries"]
    ids = [row["id"] for row in entries]
    if ids != EXPECTED_IDS:
        detail = []
        for index, (found, wanted) in enumerate(zip(ids, EXPECTED_IDS)):
            if found != wanted:
                detail.append("position %d differs from the expected "
                              "identifier" % index)
            if len(detail) >= 4:
                break
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        missing = [i for i in EXPECTED_IDS if i not in ids]
        extra = [i for i in ids if i not in EXPECTED_IDS]
        if duplicates:
            detail.append("%d duplicate identifier positions"
                          % len(duplicates))
        if missing:
            detail.append("%d expected identifiers missing"
                          % len(missing))
        if extra:
            detail.append("%d unexpected identifiers present"
                          % len(extra))
        findings.append(_error(
            "sequence_mismatch", "/entries",
            "Identifier sequence must equal lane 636 order P01 to "
            "C12: " + "; ".join(detail) + ".", "VB"))
    derived = derive_counts(entries, obj["constants"]["alias_map"])
    header_counts = obj["header"]["counts"]
    for name in sorted(COUNT_FIELDS - {"family_counts"}):
        if header_counts[name] != derived[name]:
            findings.append(_error(
                "count_mismatch", "/header/counts/" + name,
                "Header count %s states %d but entries derive %d."
                % (name, header_counts[name], derived[name]), "VB"))
            if name == "alias_rows":
                findings.append(_error(
                    "alias_mismatch", "/header/counts/alias_rows",
                    "Alias is none; C11 is counted in its own right "
                    "and no row asserts through another row.", "VB"))
    for family, _ in FAMILY_TOTALS:
        stated = header_counts["family_counts"][family]
        if stated != derived["family_counts"][family]:
            findings.append(_error(
                "count_mismatch",
                "/header/counts/family_counts/" + family,
                "Family %s count states %d but entries derive %d."
                % (family, stated, derived["family_counts"][family]),
                "VB"))
    return derived, findings


def check_boundary_and_repair(obj):
    findings = []
    for entry in obj["entries"]:
        entry_id = entry["id"]
        if entry_id not in EXPECTED_IDS:
            continue
        layer, exit_code, kind = expected_placement(entry_id)
        broken = []
        if entry["layer"] != layer:
            broken.append("layer differs from its exact placement")
        if entry["exit_code"] != exit_code:
            broken.append("exit_code differs from its exact "
                          "placement")
        if entry["derived_kind"] != kind:
            broken.append("derived_kind differs from its exact "
                          "placement")
        if broken:
            findings.append(_error(
                "boundary_outcome_mismatch", entry_id,
                "Boundary row %s breaks placement: %s. Layer counts "
                "and exit counts derive from entries, so the move is "
                "named with every field it breaks."
                % (entry_id, "; ".join(broken)), "VB"))
        if entry["family"] != entry_id[0]:
            findings.append(_error(
                "cross_field_mismatch", entry_id + "/family",
                "Family must equal the first character of the "
                "identifier; derived family counts move with it.",
                "VB"))
        repair = entry["repair_code"]
        placement = None
        if layer == "VOID" and repair != "RE":
            placement = "void rows carry RE and nowhere else"
        elif repair == "RE" and layer != "VOID":
            placement = "RE sits on void rows only"
        elif entry_id == "B28" and repair != "RD":
            placement = "B28, the path escape row, carries RD"
        elif repair == "RD" and entry_id != "B28":
            placement = "RD sits only on B28"
        elif entry_id in ("M13", "M14") and repair != "RG":
            placement = "M13 and M14 need Peter recorded words, RG"
        elif repair == "RG" and entry_id not in ("M13", "M14"):
            placement = "RG sits only on M13 and M14"
        elif entry_id in ("M01", "M06", "M07", "M08", "M12") \
                and repair != "RH":
            placement = "reclassification rows carry RH"
        elif repair == "RH" and entry_id not in (
                "M01", "M06", "M07", "M08", "M12"):
            placement = "RH sits only on M01, M06, M07, M08, and M12"
        elif kind == "complete" and repair != "NONE":
            placement = "complete controls carry NONE"
        elif repair == "NONE" and kind != "complete":
            placement = "NONE sits only on the 11 complete controls"
        elif entry_id == "C11" and repair != "RA":
            placement = "C11 honest stopped control carries RA"
        if placement:
            findings.append(_error(
                "cross_field_mismatch", entry_id + "/repair_code",
                "Repair placement is exact: %s."
                % placement, "VB"))
    return findings


def check_constants_and_transcription(obj, transcription):
    findings = []
    constants = obj["constants"]
    for name in sorted(CONSTANT_FIELDS):
        if constants.get(name) != EXPECTED_CONSTANTS[name]:
            message = ("Constants field %s differs from the exact lane "
                       "644 value." % name)
            if name == "repair_codes":
                missing = sorted(set(EXPECTED_CONSTANTS[name])
                                 - set(constants.get(name) or {}))
                if "RH" in missing:
                    message += (" RH is used by M01, M06, M07, M08, "
                                "and M12.")
            findings.append(_error("constants_mismatch",
                                   "/constants/" + name, message, "VB"))
    if not transcription or not isinstance(
            transcription.get("entries"), dict):
        findings.append(_error(
            "transcription_mismatch", "reviewer transcription record",
            "Missing reviewer transcription record is a finding, "
            "never a silent pass.", "VB"))
        return findings
    recorded = transcription["entries"]
    for entry in obj["entries"]:
        expected = recorded.get(entry["id"])
        if not isinstance(expected, dict):
            findings.append(_error(
                "transcription_mismatch", entry["id"],
                "Reviewer record names no row for %s." % entry["id"],
                "VB"))
            continue
        for name in ("delta", "field", "layer", "exit_code",
                     "derived_kind", "repair_code"):
            if entry[name] != expected.get(name):
                findings.append(_error(
                    "transcription_mismatch",
                    "%s/%s" % (entry["id"], name),
                    "Entry %s %s differs from the reviewer "
                    "transcription of lane 636."
                    % (entry["id"], name), "VB"))
    return findings


def check_sources_binding_and_rerun(obj, bundle, expected_sources):
    findings = []
    packets = obj["header"]["source_packets"]
    if [packet["lane"] for packet in packets] != [630, 636]:
        findings.append(_error(
            "sequence_mismatch", "/header/source_packets",
            "Source packets stay in lane order 630 then 636; source "
            "order is meaning.", "VB"))
    supplied = bundle.get("source_bytes") or {}
    for index, packet in enumerate(packets):
        lane = packet["lane"]
        expected = next((item for item in expected_sources
                         if item["lane"] == lane), None)
        if expected is not None:
            if packet["path"] != expected["path"]:
                findings.append(_error(
                    "source_hash_mismatch",
                    "/header/source_packets/%d/path" % index,
                    "Lane %d path label must be %s."
                    % (lane, expected["path"]), "VB"))
            if packet["byte_count"] != expected["byte_count"] \
                    or packet["sha256"] != expected["sha256"]:
                findings.append(_error(
                    "source_hash_mismatch",
                    "/header/source_packets/%d/sha256" % index,
                    "Lane %d header source facts do not recompute "
                    "from the bound packet." % lane, "VB"))
        data = supplied.get(lane)
        if data is None:
            findings.append(_error(
                "source_missing", "lane %d source packet" % lane,
                "Supplied lane %d source packet is missing, named "
                "by lane and never silently skipped." % lane, "VB"))
        elif hashlib.sha256(data).hexdigest() != packet["sha256"] \
                or len(data) != packet["byte_count"]:
            findings.append(_error(
                "source_hash_mismatch", "lane %d source packet" % lane,
                "Supplied lane %d bytes do not recompute to the "
                "header hash and byte count." % lane, "VB"))
    artefact = bundle["artefact_bytes"]
    binding = bundle.get("binding")
    if not isinstance(binding, dict):
        findings.append(_error(
            "external_binding_mismatch", "external binding record",
            "Missing external binding record is a finding; the hash "
            "lives outside the artefact.", "VB"))
    else:
        for name in CONFLATED_BINDING_FIELDS:
            if name in binding:
                findings.append(_error(
                    "external_binding_mismatch", name,
                    "Conflated field %s binds different bytes; the "
                    "lawful field is "
                    "amendment_entry_registry_sha256." % name, "VB"))
        digest = hashlib.sha256(artefact).hexdigest()
        if binding.get("amendment_entry_registry_sha256") != digest:
            findings.append(_error(
                "external_binding_mismatch",
                "amendment_entry_registry_sha256",
                "External whole-byte hash does not recompute over "
                "the artefact bytes. A source packet hash never "
                "stands in for the whole artefact hash.", "VB"))
        if binding.get("registry_byte_count") != len(artefact):
            findings.append(_error(
                "external_binding_mismatch", "registry_byte_count",
                "Binding byte count does not equal the artefact "
                "byte count.", "VB"))
        if binding.get("registry_schema") != SCHEMA_VERSION:
            findings.append(_error(
                "external_binding_mismatch", "registry_schema",
                "Binding schema must be %s." % SCHEMA_VERSION, "VB"))
        if binding.get("registry_revision") != REGISTRY_REVISION:
            findings.append(_error(
                "external_binding_mismatch", "registry_revision",
                "Binding revision must be %s." % REGISTRY_REVISION,
                "VB"))
        lane636 = next((p for p in packets if p["lane"] == 636), None)
        if lane636 is not None and binding.get(
                "lane636_source_sha256") != lane636["sha256"]:
            findings.append(_error(
                "external_binding_mismatch", "lane636_source_sha256",
                "Binding lane 636 source hash must match the header "
                "source packet hash.", "VB"))
        supersedes = binding.get(
            "supersedes_amendment_entry_registry_sha256")
        if supersedes is None and not binding.get(
                "no_earlier_registry_statement"):
            findings.append(_error(
                "external_binding_mismatch",
                "supersedes_amendment_entry_registry_sha256",
                "Null supersedes needs a plain no-earlier-registry "
                "statement beside it.", "VB"))
    rerun = bundle.get("rerun_scope")
    if not isinstance(rerun, dict) \
            or rerun.get("registry_rows") != 186 \
            or rerun.get("counted_executions") != 186 \
            or rerun.get("scope") != "all_rows":
        findings.append(_error(
            "rerun_scope_mismatch", "rerun scope record",
            "Rerun scope must state all 186 registry rows and all "
            "186 counted executions; a partial rerun or the fixture "
            "total 94 signs no acceptance.", "VB"))
    return findings


def validate_registry(bundle, expected_sources=None):
    """One pure entry. Bundle keys: artefact_bytes, source_bytes by
    lane, transcription, binding, rerun_scope."""
    if expected_sources is None:
        expected_sources = EXPECTED_SOURCES
    result = {"layer": "pass", "exit_code": 0, "errors": [],
              "findings": [], "derived_counts": None}
    for grant in GRANTS:
        result[grant] = False
    data = bundle.get("artefact_bytes")
    if not isinstance(data, (bytes, bytearray)):
        result.update(layer="refusal", exit_code=2, errors=[_error(
            "parse_invalid_utf8", "artefact bytes",
            "Artefact bytes are missing from the bundle.", "VA")])
        return result
    obj, errors = strict_load_registry(bytes(data))
    if not errors:
        errors = check_closed_shape(obj)
    if not errors and canonical_registry_bytes(obj) != bytes(data):
        field = "artefact bytes"
        if b"\\/" in bytes(data):
            field = _slash_field(obj)
        errors = [_error(
            "canonical_bytes_mismatch", field,
            "Canonical re-emission does not reproduce the artefact "
            "bytes; the external binding binds bytes, not intent.",
            "VA")]
    if errors:
        result.update(layer="refusal", exit_code=2, errors=errors)
        return result
    derived, findings = derive_sequence_and_counts(obj)
    findings += check_boundary_and_repair(obj)
    findings += check_constants_and_transcription(
        obj, bundle.get("transcription"))
    findings += check_sources_binding_and_rerun(
        obj, bundle, expected_sources)
    result["derived_counts"] = derived
    if findings:
        result.update(layer="finding", exit_code=1, findings=findings)
    return result


def _slash_field(obj):
    packets = obj.get("header", {}).get("source_packets", [])
    for index, packet in enumerate(packets):
        if "/" in str(packet.get("path", "")):
            return "/header/source_packets/%d/path" % index
    return "artefact bytes"


def render_result(result):
    return json.dumps(result, sort_keys=True, indent=2,
                      ensure_ascii=False) + "\n"


class _BundleRecordRefusal(Exception):
    """One named bundle record is not readable JSON."""

    def __init__(self, record_name):
        super().__init__(record_name)
        self.record_name = record_name


def main(argv=None, expected_sources=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    options = dict(zip(argv[::2], argv[1::2]))
    bundle_dir = Path(options.get("--bundle-dir", ""))
    out = Path(options.get("--out", ""))
    inputs = {
        "artefact_bytes": bundle_dir / "artefact.json",
        630: bundle_dir / "lane630.md",
        636: bundle_dir / "lane636.md",
        "transcription": bundle_dir / "transcription.json",
        "binding": bundle_dir / "binding.json",
        "rerun_scope": bundle_dir / "rerun_scope.json",
    }
    root = bundle_dir.resolve()
    if not out.is_absolute() and out.parent != Path("."):
        print("Refused: relative output with a subfolder refuses "
              "by name; name one plain file inside the bundle root.",
              file=sys.stderr)
        return 2
    resolved_out = (root / out.name).resolve() if not out.is_absolute() \
        else out.resolve()
    if resolved_out.parent != root:
        print("Refused: resolved output path escapes the bundle "
              "root; a symlink out of the root refuses the same as "
              "a named path out of the root.", file=sys.stderr)
        return 2
    if any(resolved_out == path.resolve() for path in inputs.values()):
        print("Refused: output path equals an input path.",
              file=sys.stderr)
        return 2
    before = {name: path.read_bytes() if path.exists() else None
              for name, path in inputs.items()}

    def load_json(name):
        raw = before[name]
        if raw is None:
            return None
        try:
            text = raw.decode("utf-8")
            # Lane741: bundle records are untrusted bytes too, so
            # the shared depth cap refuses before the parser.
            reliance.check_json_text_depth(text)
            return json.loads(text)
        except (UnicodeDecodeError, ValueError, RecursionError):
            raise _BundleRecordRefusal(name)

    try:
        bundle = {
            "artefact_bytes": before["artefact_bytes"],
            "source_bytes": {630: before[630], 636: before[636]},
            "transcription": load_json("transcription"),
            "binding": load_json("binding"),
            "rerun_scope": load_json("rerun_scope"),
        }
    except _BundleRecordRefusal as refusal:
        print("Refused: bundle record %s is not valid JSON; no "
              "verdict is written." % refusal.record_name,
              file=sys.stderr)
        return 2
    result = validate_registry(bundle, expected_sources=expected_sources)
    after = {name: path.read_bytes() if path.exists() else None
             for name, path in inputs.items()}
    if after != before:
        moved = [str(name) for name in inputs
                 if after[name] != before[name]]
        print("Refused: bundle input moved during judgement: %s."
              % ", ".join(moved), file=sys.stderr)
        return 2
    resolved_out.write_text(render_result(result), encoding="utf-8")
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
