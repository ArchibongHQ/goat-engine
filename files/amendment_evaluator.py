"""Amendment evaluator, coordinator proof tool, lane 571 and lane 576.

Judges one amendment record, schema amendment-record-1, against its
bundle evidence. It recomputes from bytes, trusts no summary, printed
verdict, or coordinator claim, collects every finding before deriving
a verdict family, and derives the exact lane 560 verdict line from
recomputed facts. Refusal is exit 2 with no verdict derived. A judged
stopped, blocked, or void record is exit 1. Complete with a matching
printed line is exit 0. No exit code is a merge, a census pass, a
permission, or a halt lift, and every result carries closes_issue_1,
census_pass, permission_granted, and halt_lift_granted fixed false. A
complete verdict proves only what was frozen, when, and on which bytes.

This tool is outside the gate manifest. No pipeline, booker, watcher,
census, release gate, or delivery path calls it. The pure core opens
no file and reads no clock, environment, network, or subprocess. Only
the wrapper reads the named bundle paths and writes the one output
path named. Bytes cannot prove a held count was never seen outside
the bundle, that Peter spoke permission words, or that a readback
artefact tells the truth about the outside world. Those limits print
in every result.

Shared reliance definitions live in files/amendment_reliance.py,
lane712: the naming decision across the three amendment tools, the
probe denominator convention probe-denominator-lines-1, the exact
C-LAW-<digits> and C-BAN-<digits> control prefixes with every other
identifier shape named unclassified, and the SS case registry this
evaluator binds by hash. This file judges amendment-record-1 only;
the entry registry validator and the reserved registry validator
name are different judgements, never aliases of this tool.
"""

import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import amendment_reliance as reliance

SCHEMA_VERSION = "amendment-record-1"
EVALUATOR_FILE_PATH = "files/amendment_evaluator.py"
NORMALISATION_RULE = "gg_outcome_tokens_1"

SS_CASE_REGISTRY = reliance.SS_CASE_REGISTRY
PROBE_DENOMINATOR_CONVENTION = (
    reliance.PROBE_DENOMINATOR_CONVENTION)

ADOPTED_SHAPE_TEXTS = [
    "GG No/Yes", "GG No or GG Yes", "BTTS No or Yes", "GG No or Yes",
    "GG Yes/No", "BTTS No/Yes", "BTTS Yes/No", "GG Yes or No",
    "BTTS No or BTTS Yes", "Yes/No", "No/Yes",
]

LIMITS = [
    "Bytes cannot prove a held count was never seen outside the bundle.",
    "A permission sentence hash does not prove Peter spoke the words.",
    "Hashes prove the bytes judged are the bytes named, not behaviour.",
    "The copy recount reaches only the bytes in the bundle.",
    "Upstream duty is judged as a stated duty, not as behaviour.",
    "Expectation timing rests on the supersede chain carrying the "
    "expectation before the cited probe.",
    "Readback truth rests on the independent evaluator obtaining or "
    "witnessing the readbacks.",
    "A structured fill can state a true thing about the wrong fixture. "
    "This evaluator judges the record against its bundle, not the board.",
]

# Lane1838: end of string anchor, never dollar. Dollar matches
# before a final newline, so hash, commit, and timestamp shapes
# accepted a trailing newline at schema level. Exact is whole
# string, nothing before or after, and call sites use fullmatch.
_HASH_RE = re.compile(r"[0-9a-f]{64}\Z")
_COMMIT_RE = re.compile(r"[0-9a-f]{40}\Z")
_WAT_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+01:00\Z")
_TOKEN_STRIP = ".,;:()[]{}"


class RefusalError(Exception):
    """Judgement refused: no verdict is derived from these bytes."""

    def __init__(self, errors):
        super().__init__("; ".join(
            "%s at %s" % (e["code"], e["field_path"]) for e in errors))
        self.errors = errors


def _error(code, field_path, message):
    return {"code": code, "field_path": field_path,
            "message": message, "detail": message}


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def _reject_floats(value, path="$"):
    # Lane741: iterative walk, same document order as the old
    # recursion, with the shared depth cap. A deep or cyclic
    # direct-caller value raises NestingTooDeep by name instead
    # of recursing into a crash, and canonical encoding after
    # this walk stays inside the cap. Lane773: a shared graph
    # is summarised once per distinct container; an occurrence
    # subtree is pruned only when no float is reachable and
    # parent depth plus its intrinsic height stays within the
    # cap, so the first float in document order, float before
    # cycle and cycle before float precedence included, and
    # every depth refusal are exactly as the per-reference
    # walk decided, at distinct-container cost.
    summary, _pinned = reliance.substructure_summary(
        value, lambda item: isinstance(item, float))
    stack = [(value, path, 0)]
    while stack:
        item, item_path, parent_depth = stack.pop()
        if isinstance(item, float):
            raise ValueError("float at %s" % item_path)
        if isinstance(item, (dict, list, tuple)):
            depth = parent_depth + 1
            if depth > reliance.MAX_NESTING_DEPTH:
                raise reliance.NestingTooDeep()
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
                # Key names are withheld from locators, lane712:
                # a secret used as a key name must never echo.
                for child in reversed(list(item.values())):
                    stack.append((child, item_path + ".<key>", depth))
            else:
                for index in range(len(item) - 1, -1, -1):
                    stack.append((item[index],
                                  "%s[%d]" % (item_path, index), depth))


def canonical_json_bytes(value):
    """Sorted key JSON, explicit nulls, finite numbers, one newline.

    Lane773: the float and depth pre-check costs distinct
    containers; the bytes are the expanded value, so a shared
    graph encodes at its expanded size by construction and no
    memo shrinks them. Record hash inherits both facts.
    """
    _reject_floats(value)
    text = json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)
    return (text + "\n").encode("utf-8")


def record_sha256(record):
    """Canonical hash over the record with record_sha256 removed."""
    body = {key: value for key, value in record.items()
            if key != "record_sha256"}
    return sha256_hex(canonical_json_bytes(body))


def ss_case_registry_sha256():
    return reliance.ss_case_registry_sha256()


# Locator allowlist, lane729: only these closed schema key names
# may appear in a duplicate locator. Every other key name is
# withheld, so a secret used as a key name never echoes. The set is
# locator precision only, never judgement: a schema field missing
# here locates as <key> until added, failing closed.
LOCATOR_KNOWN_KEYS = frozenset({
    "schema_version", "header", "amendment_rows", "permission_block",
    "timing", "verdict", "record_sha256", "family", "printed_line",
    "record_id", "record_version", "supersedes",
    "census_generation_state", "census_generation",
    "slot_head_commit", "slot_tree", "origin_readback",
    "live_sync_state", "live_sync_proof", "module_hashes",
    "copy_census", "shape_list", "control_list",
    "disposition_block", "disposition_sha256", "header_quote",
    "header_quote_sha256", "quote_equality_claim", "author_role",
    "probe_author_role", "repair_author_role", "evaluator_role",
    "evaluator_file_path", "evaluator_file_sha256",
    "evaluator_schema_version", "ss_case_registry_sha256",
    "amendment_recorded_at", "header_frozen_at",
    "held_execution_state", "held_execution_started_at",
    "held_execution_finished_at", "held_count_declaration",
    "state", "exact_words", "recorded_at", "shapes_named",
    "board_scope", "surfaces", "expiry_at", "expiry_event",
    "downside_read_back", "evidence_shown", "sentence_sha256",
    "append_only_record", "readback_confirmed",
    "readback_confirmed_at", "row_id", "amendment_kind",
    "first_carried_record_version", "part1_exact_text",
    "part2_tokens", "part3_binding_cells",
    "part4_expected_judge_results", "part5_controls",
    "part6_upstream_duty", "disposition", "held_effect",
    "probe_reference", "downside", "separation_proof",
    "entry_count", "sha256", "path", "probe_row_id", "run_at",
    "input_sha256", "output_sha256", "head_commit",
    "shape_list_sha256", "denominator", "verdict_word",
    "not_run_reason",
})


def _duplicate_locator(parent, key):
    locator = "$"
    for segment in parent:
        if isinstance(segment, int):
            locator += "[%d]" % segment
        elif segment in LOCATOR_KNOWN_KEYS:
            locator += "." + segment
        else:
            locator += ".<key>"
    if key in LOCATOR_KNOWN_KEYS:
        locator += "." + key
    else:
        locator += ".<duplicate-key>"
    return locator


def strict_load_json_bytes(data, label):
    """Strict JSON parse. Duplicate keys, floats, non-finite numbers,
    and trailing bytes refuse by artefact label."""
    try:
        text = data.decode("utf-8")
    except (UnicodeDecodeError, AttributeError):
        raise RefusalError([_error(
            "unparseable_json", label, "artefact is not UTF-8 JSON")])

    # Lane741: hostile nesting refuses by name before the
    # duplicate scanner or the parser can recurse into a crash.
    # The cap sits above the scanner cap, so a duplicate at
    # depth 210 keeps its placeholder refusal.
    try:
        reliance.check_json_text_depth(text)
    except reliance.NestingTooDeep:
        raise RefusalError([_error(
            "nesting_too_deep", label,
            "artefact nesting exceeds the shared depth cap and "
            "refuses before judgement; no part of the nested "
            "value is echoed")])

    duplicates = reliance.duplicate_key_paths(text)
    if duplicates:
        parent, key = duplicates[0]
        raise RefusalError([_error(
            "unparseable_json", label,
            "duplicate key at %s refuses before judgement; only "
            "closed schema key names appear in the locator"
            % _duplicate_locator(parent, key))])

    def no_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(
                    "duplicate key at $; the scanner could not reach "
                    "its parent path, so the key name stays withheld")
            obj[key] = value
        return obj

    def no_constant(name):
        raise ValueError("non-finite number %s" % name)

    def no_float(text_value):
        raise ValueError("float %s" % text_value)

    decoder = json.JSONDecoder(
        object_pairs_hook=no_duplicates,
        parse_constant=no_constant, parse_float=no_float)
    try:
        value, end = decoder.raw_decode(text)
    except RecursionError:
        # Lane741 defence in depth: the text depth pre-scan makes
        # this unreachable at the shared cap, but a caller running
        # under a lowered recursion limit still meets a named
        # refusal, never a crash.
        raise RefusalError([_error(
            "nesting_too_deep", label,
            "artefact nesting exceeds the shared depth cap and "
            "refuses before judgement; no part of the nested "
            "value is echoed")])
    except ValueError as exc:
        raise RefusalError([_error(
            "unparseable_json", label, "strict JSON refused: %s" % exc)])
    if text[end:].strip():
        raise RefusalError([_error(
            "trailing_bytes", label,
            "bytes after the JSON value refuse judgement")])
    return value


def parse_wat_timestamp(value, field="timestamp"):
    """Parse one Nigerian timestamp. Naive values and other offsets
    refuse. Equal timestamps never prove order."""
    if not isinstance(value, str) or not _WAT_RE.fullmatch(value):
        raise ValueError("%s is not a Nigerian timestamp with the "
                         "+01:00 offset to the second" % field)
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S+01:00")


def normalise_tokens(text, rule_id):
    """Re-derive tokens under the one closed normalisation rule."""
    if rule_id != NORMALISATION_RULE:
        raise ValueError("unknown normalisation rule %s" % rule_id)
    lowered = text.lower().replace("/", " ")
    tokens = []
    for raw in lowered.split():
        token = raw.strip(_TOKEN_STRIP)
        if token:
            tokens.append(token)
    return tokens


def compare_hash_maps(before, after):
    """Refusal naming the first path that moved, or None."""
    for path in sorted(set(before) | set(after)):
        if before.get(path) != after.get(path):
            return _error(
                "moved_byte", path,
                "artefact bytes moved between hashing and judgement "
                "at %s" % path)
    return None


# Schema validation. Refusal against finding line, lane 576 section 1:
# unknown or missing field, wrong type, forbidden or conditional null,
# non-blank malformed hash, commit, timestamp, or path, unknown enum,
# and any float refuse. Blank where a value is required, a null row
# part, and known forbidden enum values pass schema and derive as
# findings, so the record that stated its own gap is judged and named.

def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


class _Schema:
    def __init__(self):
        self.errors = []

    def err(self, code, path, message):
        self.errors.append(_error(code, path, message))

    def exact(self, obj, fields, path):
        if not isinstance(obj, dict):
            self.err("wrong_type", path, "expected an object")
            return False
        complete = True
        for field in fields:
            if field not in obj:
                complete = False
                self.err("missing_field", path + "." + field,
                         "required field is missing")
        for field in obj:
            if field not in fields:
                complete = False
                self.err("unknown_field", path + ".<unknown-key>",
                         "unknown field refuses and its key name is "
                         "withheld; the record cannot grade itself "
                         "or state its own hash rule")
        return complete

    def string(self, value, path, allow_null=False):
        if value is None:
            if not allow_null:
                self.err("forbidden_null", path,
                         "null is not lawful here; blank and null are "
                         "different states")
            return
        if not isinstance(value, str):
            self.err("wrong_type", path, "expected a string")

    def integer(self, value, path, minimum=0):
        if value is None:
            self.err("forbidden_null", path, "null is not lawful here")
        elif not _is_int(value):
            self.err("wrong_type", path,
                     "expected an integer; boolean and float forms "
                     "never count")
        elif value < minimum:
            self.err("wrong_type", path,
                     "integer below its lawful minimum %d" % minimum)

    def boolean(self, value, path):
        if not isinstance(value, bool):
            self.err("wrong_type", path, "expected true or false")

    def formatted(self, value, path, pattern, code, label,
                  allow_null=False):
        if value is None:
            if not allow_null:
                self.err("forbidden_null", path,
                         "null is not lawful here")
            return
        if not isinstance(value, str):
            self.err("wrong_type", path, "expected a string")
        elif value != "" and not pattern.fullmatch(value):
            self.err(code, path,
                     "non-blank %s is malformed and refuses" % label)

    def hash_value(self, value, path, allow_null=False):
        self.formatted(value, path, _HASH_RE, "malformed_hash",
                       "hash", allow_null)

    def commit(self, value, path, allow_null=False):
        self.formatted(value, path, _COMMIT_RE, "malformed_commit",
                       "commit", allow_null)

    def timestamp(self, value, path, allow_null=False):
        if value is None:
            if not allow_null:
                self.err("forbidden_null", path,
                         "null is not lawful here")
            return
        if not isinstance(value, str):
            self.err("wrong_type", path, "expected a string")
            return
        if value == "":
            return
        try:
            parse_wat_timestamp(value, path)
        except ValueError:
            self.err("malformed_timestamp", path,
                     "timestamp must carry the +01:00 offset to the "
                     "second with a real calendar value")

    def path_value(self, value, path, allow_null=False):
        if value is None:
            if not allow_null:
                self.err("forbidden_null", path,
                         "null is not lawful here")
            return
        if not isinstance(value, str):
            self.err("wrong_type", path, "expected a string")
            return
        if value == "":
            return
        parts = value.split("/")
        if (value.startswith("/") or "\\" in value
                or ".." in parts or "" in parts):
            self.err("malformed_path", path,
                     "path must be relative POSIX with no parent "
                     "segment and no backslash")

    def enum(self, value, path, allowed):
        if value is None:
            self.err("forbidden_null", path, "null is not lawful here")
        elif not isinstance(value, str):
            self.err("wrong_type", path, "expected a string")
        elif value not in allowed:
            expected = ", ".join(
                item if item else "(blank)" for item in allowed)
            self.err("unknown_enum", path,
                     "value is not in the closed enum; expected "
                     "one of: " + expected)

    def array(self, value, path):
        if value is None:
            self.err("forbidden_null", path, "null is not lawful here")
            return []
        if not isinstance(value, list):
            self.err("wrong_type", path, "expected an array")
            return []
        return value

    def conditional(self, condition, path, message):
        if not condition:
            self.err("conditional_null_wrong_state", path, message)


def _validate_header(schema, header):
    fields = [
        "record_id", "record_version", "supersedes",
        "census_generation_state", "census_generation",
        "slot_head_commit", "slot_tree", "origin_readback",
        "live_sync_state", "live_sync_proof", "module_hashes",
        "copy_census", "shape_list", "control_list",
        "disposition_block", "disposition_sha256", "header_quote",
        "header_quote_sha256", "quote_equality_claim", "author_role",
        "probe_author_role", "repair_author_role", "evaluator_role",
        "evaluator_file_path", "evaluator_file_sha256",
        "evaluator_schema_version", "ss_case_registry_sha256",
    ]
    if not schema.exact(header, fields, "header"):
        return
    schema.string(header["record_id"], "header.record_id")
    schema.integer(header["record_version"], "header.record_version", 1)
    supersedes = header["supersedes"]
    if supersedes is not None:
        if schema.exact(supersedes, ["record_id", "record_sha256"],
                        "header.supersedes"):
            schema.string(supersedes["record_id"],
                          "header.supersedes.record_id")
            schema.hash_value(supersedes["record_sha256"],
                              "header.supersedes.record_sha256")
    schema.enum(header["census_generation_state"],
                "header.census_generation_state",
                ["bound", "not_yet_generated"])
    schema.string(header["census_generation"],
                  "header.census_generation", allow_null=True)
    schema.conditional(
        (header["census_generation"] is None)
        == (header["census_generation_state"] == "not_yet_generated"),
        "header.census_generation",
        "generation is null exactly when not yet generated")
    schema.commit(header["slot_head_commit"], "header.slot_head_commit")
    schema.commit(header["slot_tree"], "header.slot_tree")
    origin = header["origin_readback"]
    if schema.exact(origin, ["fresh_origin_main", "readback_at",
                             "ahead_count", "behind_count"],
                    "header.origin_readback"):
        schema.commit(origin["fresh_origin_main"],
                      "header.origin_readback.fresh_origin_main")
        schema.timestamp(origin["readback_at"],
                         "header.origin_readback.readback_at")
        schema.integer(origin["ahead_count"],
                       "header.origin_readback.ahead_count")
        schema.integer(origin["behind_count"],
                       "header.origin_readback.behind_count")
    schema.enum(header["live_sync_state"], "header.live_sync_state",
                ["bound", "not_yet_synced"])
    proof = header["live_sync_proof"]
    if proof is not None and schema.exact(
            proof, ["path", "sha256"], "header.live_sync_proof"):
        schema.path_value(proof["path"], "header.live_sync_proof.path")
        schema.hash_value(proof["sha256"],
                          "header.live_sync_proof.sha256")
    schema.conditional(
        (proof is None) == (header["live_sync_state"]
                            == "not_yet_synced"),
        "header.live_sync_proof",
        "live sync proof is null exactly when not yet synced")
    for index, entry in enumerate(
            schema.array(header["module_hashes"],
                         "header.module_hashes")):
        path = "header.module_hashes[%d]" % index
        if schema.exact(entry, ["module_id", "path", "sha256"], path):
            schema.enum(entry["module_id"], path + ".module_id",
                        ["register", "native_slips", "arbiter_card"])
            schema.path_value(entry["path"], path + ".path")
            schema.hash_value(entry["sha256"], path + ".sha256")
    for index, entry in enumerate(
            schema.array(header["copy_census"], "header.copy_census")):
        path = "header.copy_census[%d]" % index
        if schema.exact(entry, ["copy_id", "path", "function_name",
                                "parity_route", "parity_test_id"],
                        path):
            schema.string(entry["copy_id"], path + ".copy_id")
            schema.path_value(entry["path"], path + ".path")
            schema.string(entry["function_name"],
                          path + ".function_name")
            schema.enum(entry["parity_route"], path + ".parity_route",
                        ["delegates_to_register",
                         "exact_token_set_with_parity_test"])
            schema.string(entry["parity_test_id"],
                          path + ".parity_test_id", allow_null=True)
            schema.conditional(
                (entry["parity_test_id"] is None)
                == (entry["parity_route"] == "delegates_to_register"),
                path + ".parity_test_id",
                "parity test is null exactly on the delegates route")
    for name in ("shape_list", "control_list"):
        entry = header[name]
        if schema.exact(entry, ["path", "entry_count", "sha256"],
                        "header." + name):
            schema.path_value(entry["path"], "header.%s.path" % name)
            schema.integer(entry["entry_count"],
                           "header.%s.entry_count" % name)
            schema.hash_value(entry["sha256"],
                              "header.%s.sha256" % name)
    schema.string(header["disposition_block"],
                  "header.disposition_block")
    schema.hash_value(header["disposition_sha256"],
                      "header.disposition_sha256")
    schema.string(header["header_quote"], "header.header_quote")
    schema.hash_value(header["header_quote_sha256"],
                      "header.header_quote_sha256")
    schema.enum(header["quote_equality_claim"],
                "header.quote_equality_claim",
                ["equal", "not_equal", ""])
    for role in ("author_role", "probe_author_role",
                 "repair_author_role", "evaluator_role"):
        schema.string(header[role], "header." + role)
    if header["evaluator_file_path"] != EVALUATOR_FILE_PATH:
        schema.err("evaluator_file_path_mismatch",
                   "header.evaluator_file_path",
                   "the record does not get to point the evaluator "
                   "hash at a different file")
    schema.hash_value(header["evaluator_file_sha256"],
                      "header.evaluator_file_sha256")
    if header["evaluator_schema_version"] != SCHEMA_VERSION:
        schema.err("evaluator_schema_version_mismatch",
                   "header.evaluator_schema_version",
                   "header schema version must equal the top level "
                   "schema version")
    schema.hash_value(header["ss_case_registry_sha256"],
                      "header.ss_case_registry_sha256")


_ROW_FIELDS = [
    "row_id", "amendment_kind", "first_carried_record_version",
    "part1_exact_text", "part2_tokens", "part3_binding_cells",
    "part4_expected_judge_results", "part5_controls",
    "part6_upstream_duty", "disposition", "held_effect",
    "probe_reference", "downside", "separation_proof",
]
_EXPECTED = ["ban", "pass", "printed_from_probe"]


def _validate_row(schema, row, path):
    if not schema.exact(row, _ROW_FIELDS, path):
        return
    schema.string(row["row_id"], path + ".row_id")
    schema.enum(row["amendment_kind"], path + ".amendment_kind", [
        "add_exact_shape_to_banned_list",
        "move_divergence_to_agreement_ban", "name_new_adjacent_shape",
        "remove_from_banned_list", "reclassify_lawful", "permit_shape",
        "widen_by_resemblance"])
    schema.integer(row["first_carried_record_version"],
                   path + ".first_carried_record_version", 1)
    part1 = row["part1_exact_text"]
    if part1 is not None and schema.exact(
            part1, ["outcome_text", "market_names", "source_ref"],
            path + ".part1_exact_text"):
        schema.string(part1["outcome_text"],
                      path + ".part1_exact_text.outcome_text")
        for index, name in enumerate(schema.array(
                part1["market_names"],
                path + ".part1_exact_text.market_names")):
            schema.string(name, "%s.part1_exact_text.market_names[%d]"
                          % (path, index))
        ref = part1["source_ref"]
        if schema.exact(ref, ["path", "sha256"],
                        path + ".part1_exact_text.source_ref"):
            schema.path_value(
                ref["path"], path + ".part1_exact_text.source_ref.path")
            schema.hash_value(
                ref["sha256"],
                path + ".part1_exact_text.source_ref.sha256")
    part2 = row["part2_tokens"]
    if part2 is not None and schema.exact(
            part2, ["normalisation_rule_id", "tokens",
                    "variants_judged_same"], path + ".part2_tokens"):
        schema.enum(part2["normalisation_rule_id"],
                    path + ".part2_tokens.normalisation_rule_id",
                    [NORMALISATION_RULE])
        for field in ("tokens", "variants_judged_same"):
            for index, token in enumerate(schema.array(
                    part2[field], path + ".part2_tokens." + field)):
                schema.string(token, "%s.part2_tokens.%s[%d]"
                              % (path, field, index))
    part3 = row["part3_binding_cells"]
    if part3 is not None and schema.exact(
            part3, ["binding_cells", "control_cell_id"],
            path + ".part3_binding_cells"):
        schema.string(part3["control_cell_id"],
                      path + ".part3_binding_cells.control_cell_id")
        for index, cell in enumerate(schema.array(
                part3["binding_cells"],
                path + ".part3_binding_cells.binding_cells")):
            cell_path = "%s.part3_binding_cells.binding_cells[%d]" % (
                path, index)
            if schema.exact(cell, ["cell_id", "cell_kind",
                                   "market_name", "family_condition",
                                   "half_meaning"], cell_path):
                schema.string(cell["cell_id"], cell_path + ".cell_id")
                schema.enum(cell["cell_kind"], cell_path + ".cell_kind",
                            ["binding", "unrelated_control"])
                schema.string(cell["market_name"],
                              cell_path + ".market_name",
                              allow_null=True)
                schema.string(cell["family_condition"],
                              cell_path + ".family_condition",
                              allow_null=True)
                schema.enum(cell["half_meaning"],
                            cell_path + ".half_meaning",
                            ["present", "absent", "not_applicable"])
                schema.conditional(
                    cell["market_name"] is not None
                    or cell["family_condition"] is not None,
                    cell_path,
                    "a cell bound to nothing cannot be judged")
    part4 = row["part4_expected_judge_results"]
    if part4 is not None and schema.exact(
            part4, ["expectation_first_recorded_at",
                    "expectation_source_record_id",
                    "expectation_source_record_sha256",
                    "cell_expectations"],
            path + ".part4_expected_judge_results"):
        base = path + ".part4_expected_judge_results"
        schema.timestamp(part4["expectation_first_recorded_at"],
                         base + ".expectation_first_recorded_at")
        schema.string(part4["expectation_source_record_id"],
                      base + ".expectation_source_record_id",
                      allow_null=True)
        schema.hash_value(part4["expectation_source_record_sha256"],
                          base + ".expectation_source_record_sha256",
                          allow_null=True)
        schema.conditional(
            (part4["expectation_source_record_id"] is None)
            == (part4["expectation_source_record_sha256"] is None),
            base + ".expectation_source_record_id",
            "expectation source identifier and hash are null "
            "together or non-null together")
        for index, cell in enumerate(schema.array(
                part4["cell_expectations"],
                base + ".cell_expectations")):
            cell_path = "%s.cell_expectations[%d]" % (base, index)
            if schema.exact(cell, ["cell_id", "phase",
                                   "register_expected",
                                   "native_expected",
                                   "arbiter_expected",
                                   "copy_expectations"], cell_path):
                schema.string(cell["cell_id"], cell_path + ".cell_id")
                schema.enum(cell["phase"], cell_path + ".phase",
                            ["before", "after"])
                for judge in ("register_expected", "native_expected",
                              "arbiter_expected"):
                    schema.enum(cell[judge], cell_path + "." + judge,
                                _EXPECTED)
                for copy_index, copy_entry in enumerate(schema.array(
                        cell["copy_expectations"],
                        cell_path + ".copy_expectations")):
                    copy_path = "%s.copy_expectations[%d]" % (
                        cell_path, copy_index)
                    if schema.exact(copy_entry,
                                    ["copy_id", "expected"], copy_path):
                        schema.string(copy_entry["copy_id"],
                                      copy_path + ".copy_id")
                        schema.enum(copy_entry["expected"],
                                    copy_path + ".expected", _EXPECTED)
    part5 = row["part5_controls"]
    if part5 is not None and schema.exact(
            part5, ["lawful_controls", "banned_controls"],
            path + ".part5_controls"):
        for side in ("lawful_controls", "banned_controls"):
            for index, control in enumerate(schema.array(
                    part5[side], path + ".part5_controls." + side)):
                control_path = "%s.part5_controls.%s[%d]" % (
                    path, side, index)
                if schema.exact(control, ["control_id",
                                          "expected_register",
                                          "expected_native"],
                                control_path):
                    schema.string(control["control_id"],
                                  control_path + ".control_id")
                    for judge in ("expected_register",
                                  "expected_native"):
                        schema.enum(control[judge],
                                    control_path + "." + judge,
                                    ["lawful", "banned"])
    part6 = row["part6_upstream_duty"]
    if part6 is not None:
        fields = ["pool_admission_disposition",
                  "story_selection_treatment", "pivot_route",
                  "pivot_origin_record_fields", "arbiter_card_fault",
                  "slip_admission_refusal", "native_admission_refusal",
                  "benchmark_admission_refusal",
                  "no_lawful_pivot_outcome"]
        if schema.exact(part6, fields, path + ".part6_upstream_duty"):
            for field in fields:
                if field == "pivot_origin_record_fields":
                    for index, name in enumerate(schema.array(
                            part6[field],
                            path + ".part6_upstream_duty." + field)):
                        schema.string(
                            name, "%s.part6_upstream_duty.%s[%d]"
                            % (path, field, index))
                else:
                    schema.string(
                        part6[field],
                        path + ".part6_upstream_duty." + field)
    schema.enum(row["disposition"], path + ".disposition", [
        "agreement_ban", "divergence_census_ban",
        "bare_half_divergence_header_census_ban", "full_time_cell_ban",
        "permitted_exception"])
    held = row["held_effect"]
    if schema.exact(held, ["zero_occurrences_line",
                           "above_zero_occurrences_line",
                           "above_zero_bucket",
                           "either_judge_rule_line"],
                    path + ".held_effect"):
        for field in ("zero_occurrences_line",
                      "above_zero_occurrences_line",
                      "either_judge_rule_line"):
            schema.string(held[field], path + ".held_effect." + field)
        schema.enum(held["above_zero_bucket"],
                    path + ".held_effect.above_zero_bucket", ["banned"])
    probe = row["probe_reference"]
    if schema.exact(probe, ["state", "probe_row_id", "run_at",
                            "input_sha256", "output_sha256",
                            "head_commit", "shape_list_sha256",
                            "denominator", "verdict_word",
                            "not_run_reason"],
                    path + ".probe_reference"):
        base = path + ".probe_reference"
        schema.enum(probe["state"], base + ".state",
                    ["run", "not_run"])
        schema.string(probe["probe_row_id"], base + ".probe_row_id")
        schema.timestamp(probe["run_at"], base + ".run_at",
                         allow_null=True)
        schema.hash_value(probe["input_sha256"],
                          base + ".input_sha256", allow_null=True)
        schema.hash_value(probe["output_sha256"],
                          base + ".output_sha256", allow_null=True)
        schema.commit(probe["head_commit"], base + ".head_commit",
                      allow_null=True)
        schema.hash_value(probe["shape_list_sha256"],
                          base + ".shape_list_sha256", allow_null=True)
        schema.string(probe["verdict_word"], base + ".verdict_word",
                      allow_null=True)
        schema.string(probe["not_run_reason"],
                      base + ".not_run_reason", allow_null=True)
        denominator = probe["denominator"]
        if denominator is not None and schema.exact(
                denominator,
                ["shape_executions", "cell_executions",
                 "judge_executions", "total_executions",
                 "unjudged_count", "not_run_count"],
                base + ".denominator"):
            for field in denominator:
                schema.integer(denominator[field],
                               base + ".denominator." + field)
        run_fields = ["run_at", "input_sha256", "output_sha256",
                      "head_commit", "shape_list_sha256",
                      "denominator", "verdict_word"]
        if probe["state"] == "run":
            schema.conditional(
                all(probe[field] is not None for field in run_fields)
                and probe["not_run_reason"] is None,
                base, "a run probe states every run field and no "
                      "not run reason")
        elif probe["state"] == "not_run":
            schema.conditional(
                all(probe[field] is None for field in run_fields)
                and isinstance(probe["not_run_reason"], str)
                and probe["not_run_reason"].strip() != "",
                base, "a not run probe states its reason and no "
                      "run evidence")
    schema.string(row["downside"], path + ".downside")
    separation = row["separation_proof"]
    if separation is not None and schema.exact(
            separation, ["state", "exact_market_names",
                         "family_values", "source_ref",
                         "probe_matrix_ref", "named_limit",
                         "owner_lane", "next_proof"],
            path + ".separation_proof"):
        base = path + ".separation_proof"
        schema.enum(separation["state"], base + ".state",
                    ["proven", "unproven_fallback"])
        for field in ("exact_market_names", "family_values"):
            for index, name in enumerate(schema.array(
                    separation[field], base + "." + field)):
                schema.string(name, "%s.%s[%d]" % (base, field, index))
        ref = separation["source_ref"]
        if ref is not None and schema.exact(
                ref, ["path", "sha256"], base + ".source_ref"):
            schema.path_value(ref["path"], base + ".source_ref.path")
            schema.hash_value(ref["sha256"],
                              base + ".source_ref.sha256")
        for field in ("probe_matrix_ref", "named_limit", "owner_lane",
                      "next_proof"):
            schema.string(separation[field], base + "." + field,
                          allow_null=True)
        if separation["state"] == "proven":
            schema.conditional(
                bool(separation["exact_market_names"])
                and bool(separation["family_values"])
                and ref is not None
                and separation["probe_matrix_ref"] is not None
                and separation["named_limit"] is None
                and separation["owner_lane"] is None
                and separation["next_proof"] is None,
                base, "proven separation names markets, families, "
                      "source, and probe matrix, with no limit fields")
        elif separation["state"] == "unproven_fallback":
            schema.conditional(
                ref is None
                and separation["probe_matrix_ref"] is None
                and all(isinstance(separation[field], str)
                        and separation[field].strip()
                        for field in ("named_limit", "owner_lane",
                                      "next_proof")),
                base, "unproven fallback names its limit, owner, and "
                      "next proof, with no source or matrix claim")


def _validate_permission(schema, block):
    fields = ["state", "exact_words", "recorded_at", "shapes_named",
              "board_scope", "surfaces", "expiry_at", "expiry_event",
              "downside_read_back", "evidence_shown",
              "sentence_sha256", "append_only_record",
              "readback_confirmed", "readback_confirmed_at"]
    if not schema.exact(block, fields, "permission_block"):
        return
    schema.enum(block["state"], "permission_block.state",
                ["empty", "recorded"])
    schema.string(block["exact_words"], "permission_block.exact_words",
                  allow_null=True)
    schema.timestamp(block["recorded_at"],
                     "permission_block.recorded_at", allow_null=True)
    for index, shape in enumerate(schema.array(
            block["shapes_named"], "permission_block.shapes_named")):
        shape_path = "permission_block.shapes_named[%d]" % index
        if schema.exact(shape, ["outcome_text", "tokens"], shape_path):
            schema.string(shape["outcome_text"],
                          shape_path + ".outcome_text")
            for token_index, token in enumerate(schema.array(
                    shape["tokens"], shape_path + ".tokens")):
                schema.string(token, "%s.tokens[%d]"
                              % (shape_path, token_index))
    schema.string(block["board_scope"], "permission_block.board_scope",
                  allow_null=True)
    for index, surface in enumerate(schema.array(
            block["surfaces"], "permission_block.surfaces")):
        schema.string(surface, "permission_block.surfaces[%d]" % index)
    schema.timestamp(block["expiry_at"], "permission_block.expiry_at",
                     allow_null=True)
    schema.string(block["expiry_event"], "permission_block.expiry_event",
                  allow_null=True)
    schema.string(block["downside_read_back"],
                  "permission_block.downside_read_back",
                  allow_null=True)
    schema.string(block["evidence_shown"],
                  "permission_block.evidence_shown", allow_null=True)
    schema.hash_value(block["sentence_sha256"],
                      "permission_block.sentence_sha256",
                      allow_null=True)
    append = block["append_only_record"]
    if append is not None and schema.exact(
            append, ["path", "sha256"],
            "permission_block.append_only_record"):
        schema.path_value(append["path"],
                          "permission_block.append_only_record.path")
        schema.hash_value(append["sha256"],
                          "permission_block.append_only_record.sha256")
    schema.boolean(block["readback_confirmed"],
                   "permission_block.readback_confirmed")
    schema.timestamp(block["readback_confirmed_at"],
                     "permission_block.readback_confirmed_at",
                     allow_null=True)
    if block["state"] == "empty":
        filled = [field for field in fields
                  if field not in ("state", "shapes_named", "surfaces",
                                   "readback_confirmed")
                  and block[field] is not None]
        schema.conditional(
            not filled and block["shapes_named"] == []
            and block["surfaces"] == []
            and block["readback_confirmed"] is False,
            "permission_block",
            "the empty permission state fills no field; empty and "
            "missing are different states and only empty is lawful")
    elif block["state"] == "recorded":
        schema.conditional(
            block["expiry_at"] is not None
            or block["expiry_event"] is not None,
            "permission_block.expiry_at",
            "a recorded permission states an expiry time, an expiry "
            "event, or both; no expiry refuses")


def _validate_timing(schema, timing):
    fields = ["amendment_recorded_at", "header_frozen_at",
              "held_execution_state", "held_execution_started_at",
              "held_execution_finished_at", "held_count_declaration"]
    if not schema.exact(timing, fields, "timing"):
        return
    schema.timestamp(timing["amendment_recorded_at"],
                     "timing.amendment_recorded_at")
    schema.timestamp(timing["header_frozen_at"],
                     "timing.header_frozen_at")
    schema.enum(timing["held_execution_state"],
                "timing.held_execution_state",
                ["not_started", "started", "finished"])
    schema.timestamp(timing["held_execution_started_at"],
                     "timing.held_execution_started_at",
                     allow_null=True)
    schema.timestamp(timing["held_execution_finished_at"],
                     "timing.held_execution_finished_at",
                     allow_null=True)
    state = timing["held_execution_state"]
    schema.conditional(
        (timing["held_execution_started_at"] is None)
        == (state == "not_started"),
        "timing.held_execution_started_at",
        "held start is null exactly when execution has not started")
    schema.conditional(
        (timing["held_execution_finished_at"] is not None)
        == (state == "finished"),
        "timing.held_execution_finished_at",
        "held finish is stated exactly when execution finished")
    declaration = timing["held_count_declaration"]
    if schema.exact(declaration,
                    ["exact_text", "author_signed",
                     "evaluator_signed", "signed_at"],
                    "timing.held_count_declaration"):
        schema.string(declaration["exact_text"],
                      "timing.held_count_declaration.exact_text")
        schema.boolean(declaration["author_signed"],
                       "timing.held_count_declaration.author_signed")
        schema.boolean(
            declaration["evaluator_signed"],
            "timing.held_count_declaration.evaluator_signed")
        schema.timestamp(declaration["signed_at"],
                         "timing.held_count_declaration.signed_at")


def validate_record_schema(record):
    """Exact field sets per lane 576. Returns a list of schema errors.
    An empty list means the record may be judged; findings then derive
    from completeness, binding, timing, and wording checks."""
    schema = _Schema()
    if not isinstance(record, dict):
        return [_error("wrong_type", "record",
                       "the amendment record is one JSON object")]
    try:
        _reject_floats(record)
    except reliance.NestingTooDeep:
        # Lane741: deep nesting is its own named refusal, never
        # folded into the float wording and never a crash.
        schema.err("nesting_too_deep", "record",
                   "record nesting exceeds the shared depth cap "
                   "and refuses before judgement; no part of the "
                   "nested value is echoed")
    except ValueError as exc:
        schema.err("wrong_type", "record",
                   "a float anywhere refuses: %s" % exc)
    fields = ["schema_version", "header", "amendment_rows",
              "permission_block", "timing", "verdict", "record_sha256"]
    if schema.exact(record, fields, "record"):
        if record["schema_version"] != SCHEMA_VERSION:
            schema.err("schema_version_mismatch", "record.schema_version",
                       "one schema string means one exact field set")
        if "header" in record:
            _validate_header(schema, record["header"])
        if "amendment_rows" in record:
            for index, row in enumerate(schema.array(
                    record["amendment_rows"],
                    "record.amendment_rows")):
                _validate_row(schema, row,
                              "record.amendment_rows[%d]" % index)
        if "permission_block" in record:
            _validate_permission(schema, record["permission_block"])
        if "timing" in record:
            _validate_timing(schema, record["timing"])
        verdict = record.get("verdict") or {}
        if schema.exact(verdict, ["family", "printed_line"],
                        "record.verdict"):
            schema.enum(verdict["family"], "record.verdict.family",
                        ["complete", "stopped", "blocked", "void", ""])
            schema.string(verdict["printed_line"],
                          "record.verdict.printed_line")
        if "record_sha256" in record:
            schema.hash_value(record["record_sha256"],
                              "record.record_sha256")
    return schema.errors


_FORBIDDEN_KINDS = ["remove_from_banned_list", "reclassify_lawful",
                    "permit_shape", "widen_by_resemblance"]
_DECLARATION_TEMPLATE = (
    "Held count declaration: at freeze time, held census execution "
    "state is {state}, and no held adjacent or bare half count for "
    "this census is known to the record author or the evaluator. "
    "Disposable probe results named in this record judged invented "
    "inputs only.")
_STATE_WORDS = {"not_started": "not started", "started": "started",
                "finished": "finished"}


def complete_verdict_line(record):
    header = record["header"]
    permission = record["permission_block"]
    permission_words = (
        "empty" if permission["state"] == "empty"
        else "Peter words recorded with expiry named")
    return (
        "Amendment record complete: %s version %d frozen at %s on "
        "slot head %s, shape list %d entries hash %s, disposition "
        "hash %s byte equal to the header quote, %d amendment rows "
        "each carrying six parts, controls rerun with no false "
        "positive, held execution not started at freeze, permission "
        "block %s. This record grants no merge, no census pass, no "
        "permission, and no halt lift."
        % (header["record_id"], header["record_version"],
           record["timing"]["header_frozen_at"],
           header["slot_head_commit"],
           header["shape_list"]["entry_count"],
           header["shape_list"]["sha256"],
           header["disposition_sha256"],
           len(record["amendment_rows"]), permission_words))


def _derive_line(record, family, findings):
    header = record["header"]
    if family == "complete":
        return complete_verdict_line(record)
    if family == "stopped":
        named = []
        for finding in findings:
            label = finding["field_path"]
            if finding["row_id"]:
                label += " row " + finding["row_id"]
            if finding["part"]:
                label += " " + finding["part"]
            if label not in named:
                named.append(label)
        return (
            "Amendment record stopped: %s version %d stopped before "
            "freeze, missing or wrong lines named: %s. No header "
            "requote, no held execution under this record, codes zero."
            % (header["record_id"], header["record_version"],
               "; ".join(named)))
    if family == "blocked":
        blockers = "; ".join(
            finding["detail"] for finding in findings
            if finding["family"] == "blocked")
        return (
            "Amendment record blocked: %s version %d blocked at "
            "binding, blocker named: %s. No behaviour verdict "
            "inferred, no held row judged under this record."
            % (header["record_id"], header["record_version"], blockers))
    triggers = "; ".join(
        finding["detail"] for finding in findings
        if finding["family"] == "void")
    return (
        "Amendment record void for this census: %s version %d void "
        "because %s. Output bytes preserved, no verdict signed on "
        "the amended header, census reruns whole on a new record "
        "frozen before execution."
        % (header["record_id"], header["record_version"], triggers))


def derive_verdict(record, findings):
    """Findings first, family second, line last. Precedence is void
    over blocked over stopped, with every finding still listed."""
    families = {finding["family"] for finding in findings}
    for family in ("void", "blocked", "stopped"):
        if family in families:
            return family, _derive_line(record, family, findings)
    return "complete", complete_verdict_line(record)


def render_verdict(result):
    line = result["derived_verdict_line"]
    if result["derived_family"] == "complete":
        line += (" This verdict proves only what was frozen, when, "
                 "and on which bytes.")
    return line


def _blank(value):
    return isinstance(value, str) and value.strip() == ""


def _differing_lines(left, right):
    left_lines = left.splitlines()
    right_lines = right.splitlines()
    diffs = []
    for index in range(max(len(left_lines), len(right_lines))):
        left_line = left_lines[index] if index < len(left_lines) else ""
        right_line = (right_lines[index]
                      if index < len(right_lines) else "")
        if left_line != right_line:
            diffs.append("disposition line %r against header line %r"
                         % (left_line, right_line))
    return diffs


def evaluate_amendment(bundle, allow_synthetic=False):
    """The one pure entry. Collects every finding in one pass, then
    derives family and line. Printed claims are comparison targets
    only, never derivation inputs."""
    fixed = {"closes_issue_1": False, "census_pass": False,
             "permission_granted": False, "halt_lift_granted": False,
             "limits": list(LIMITS)}
    if not isinstance(bundle, dict) or "record" not in bundle:
        return dict(fixed, refusal=True, errors=[_error(
            "missing_input", "bundle.record",
            "the bundle names no amendment record; judgement stops "
            "by that input name")])
    record = bundle["record"]
    evidence = bundle.get("evidence") or {}
    if bundle.get("synthetic") and not allow_synthetic:
        return dict(fixed, refusal=True, errors=[_error(
            "synthetic_bundle_refused", "bundle.synthetic",
            "a synthetic bundle refuses without the test allowance, "
            "which the wrapper never passes")])
    # Lane741: a deep or cyclic direct-caller record refuses by
    # name before any serialisation walk, grants fixed false.
    try:
        reliance.check_value_depth(record)
    except reliance.NestingTooDeep:
        return dict(fixed, refusal=True, errors=[_error(
            "nesting_too_deep", "record",
            "record nesting exceeds the shared depth cap and "
            "refuses before judgement; no part of the nested "
            "value is echoed")])
    if not bundle.get("synthetic") and "syn571-" in json.dumps(record):
        return dict(fixed, refusal=True, errors=[_error(
            "synthetic_value_in_real_bundle", "record",
            "synthetic syn571- values in a real bundle refuse by name")])
    schema_errors = validate_record_schema(record)
    if schema_errors:
        return dict(fixed, refusal=True, errors=schema_errors)

    header = record["header"]
    timing = record["timing"]
    detection = evidence.get("detection_point", "pre_freeze")
    executed = (timing["held_execution_state"] != "not_started"
                or detection in ("executed", "count_known"))
    frozen = detection in ("frozen", "executed", "count_known")
    findings = []

    def add(code, shape_id, section, field_path, detail, family,
            row_id=None, part=None, repair=None):
        findings.append({
            "code": code, "shape_id": shape_id, "section": section,
            "field_path": field_path, "row_id": row_id, "part": part,
            "detection_point": detection, "family": family,
            "evidence_sha256": sha256_hex(detail.encode("utf-8")),
            "detail": detail,
            "repair": repair or (
                "superseding record naming the prior hash, version "
                "raised by one, refrozen before execution; a signed "
                "record is never edited"),
        })

    def blank_family():
        return "blocked" if frozen else "stopped"

    # Entry: evaluator role apart from the three author roles.
    for role in ("author_role", "probe_author_role",
                 "repair_author_role"):
        if header["evaluator_role"] and \
                header["evaluator_role"] == header[role]:
            add("evaluator_role_overlap", None, "entry",
                "header.evaluator_role",
                "evaluator role overlaps %s; self-review never signs"
                % role, "stopped")
    for role in ("author_role", "probe_author_role",
                 "repair_author_role", "evaluator_role"):
        if _blank(header[role]):
            add("blank_header_field", "SS02", "header",
                "header." + role,
                "blank role field %s stops entry binding" % role,
                blank_family())

    # Header blanks and binding.
    for field in ("record_id", "slot_head_commit", "slot_tree",
                  "disposition_block", "header_quote",
                  "quote_equality_claim", "evaluator_file_sha256",
                  "ss_case_registry_sha256"):
        if _blank(header[field]):
            add("blank_header_field", "SS02", "header",
                "header." + field,
                "blank header field %s is named; a blank before "
                "freeze stops and the same blank frozen as complete "
                "blocks" % field, blank_family())
    for field in ("amendment_recorded_at", "header_frozen_at"):
        if _blank(timing[field]):
            add("blank_header_field", "SS02", "timing",
                "timing." + field,
                "blank timing field %s is named" % field,
                blank_family())
    if header["census_generation_state"] == "not_yet_generated" \
            and executed:
        add("execution_barred_not_yet_generated", "SS02", "header",
            "header.census_generation",
            "execution attempted while the generation is not yet "
            "generated blocks by name", "blocked")
    if header["live_sync_state"] == "not_yet_synced" and executed:
        add("execution_barred_not_yet_synced", "SS02", "header",
            "header.live_sync_proof",
            "execution attempted while not yet synced blocks by name",
            "blocked")
    census_head = evidence.get("census_binding_head")
    if census_head and header["slot_head_commit"] != census_head:
        add("head_mismatch", "SS03", "header",
            "header.slot_head_commit",
            "slot head %s does not equal the census binding head %s; "
            "a candidate, dead base, or dirty checkout blocks however "
            "clean the rows look"
            % (header["slot_head_commit"], census_head), "blocked")
    origin = header["origin_readback"]
    if origin["fresh_origin_main"] and \
            origin["fresh_origin_main"] != header["slot_head_commit"]:
        add("origin_readback_mismatch", "SS03", "header",
            "header.origin_readback.fresh_origin_main",
            "fresh origin main does not equal the slot head",
            "blocked")
    if origin["ahead_count"] or origin["behind_count"]:
        add("origin_readback_not_zero", "SS03", "header",
            "header.origin_readback",
            "origin readback ahead %d behind %d; both counts are "
            "required at zero where merge claims rest on it"
            % (origin["ahead_count"], origin["behind_count"]),
            "blocked")
    evaluator_bytes = evidence.get("evaluator_file_bytes")
    if evaluator_bytes is not None and header["evaluator_file_sha256"] \
            and sha256_hex(evaluator_bytes) != \
            header["evaluator_file_sha256"]:
        return dict(fixed, refusal=True, errors=[_error(
            "evaluator_file_hash_mismatch",
            "header.evaluator_file_sha256",
            "the evaluator file hash does not recompute from the "
            "clean checkout bytes; judgement refuses")])
    if header["ss_case_registry_sha256"] and \
            header["ss_case_registry_sha256"] != \
            ss_case_registry_sha256():
        add("ss_case_registry_hash_mismatch", "SS10", "header",
            "header.ss_case_registry_sha256",
            "the SS case registry hash does not recompute from the "
            "registry constant in the bound evaluator", "blocked")
    module_ids = [entry["module_id"]
                  for entry in header["module_hashes"]]
    if module_ids != ["register", "native_slips", "arbiter_card"]:
        add("module_census_wrong", "SS03", "header",
            "header.module_hashes",
            "module census must name register, native_slips, and "
            "arbiter_card each exactly once in that order; found %s"
            % ", ".join(module_ids), "blocked")
    module_bytes = evidence.get("module_bytes") or {}
    for entry in header["module_hashes"]:
        data = module_bytes.get(entry["module_id"])
        if data is None:
            add("module_bytes_missing", "SS03", "header",
                "header.module_hashes." + entry["module_id"],
                "module bytes for %s are absent from the bundle; the "
                "hash is unbound" % entry["module_id"], "blocked")
        elif entry["sha256"] and sha256_hex(data) != entry["sha256"]:
            add("module_hash_mismatch", "SS10", "header",
                "header.module_hashes." + entry["module_id"],
                "module hash for %s does not recompute from the "
                "bundle bytes" % entry["module_id"], "blocked")
    copy_bytes = evidence.get("copy_bytes") or {}
    for entry in header["copy_census"]:
        if entry["copy_id"] not in copy_bytes:
            add("copy_count_unproven", None, "header",
                "header.copy_census." + entry["copy_id"],
                "copy file %s is absent from the bundle, so the copy "
                "count is marked unproven, never confirmed"
                % entry["copy_id"], "stopped")
    live_bytes = evidence.get("live_sync_proof_bytes")
    if header["live_sync_proof"] and live_bytes is not None and \
            header["live_sync_proof"]["sha256"] and \
            sha256_hex(live_bytes) != \
            header["live_sync_proof"]["sha256"]:
        add("live_sync_proof_hash_mismatch", "SS10", "header",
            "header.live_sync_proof.sha256",
            "live sync proof hash does not recompute from the bundle "
            "bytes", "blocked")

    # Quote equality, byte for byte.
    disposition = header["disposition_block"]
    quote = header["header_quote"]
    census_disposition = evidence.get("census_header_disposition")
    equal = disposition == quote and (
        census_disposition is None or disposition == census_disposition)
    if disposition and quote and not equal:
        other = quote if disposition != quote else census_disposition
        diffs = _differing_lines(disposition, other or "")
        add("quote_mismatch", "SS01", "quote",
            "header.disposition_block",
            "disposition block is not byte equal to the header "
            "quote; differing lines printed whole: %s"
            % "; ".join(diffs[:4]), "blocked")
    if "PASS" in disposition and "divergence" not in \
            disposition.lower():
        add("quote_shortening", "SS01", "quote",
            "header.disposition_block",
            "divergence shortened to PASS inside the disposition "
            "block blocks even where the rest matches", "blocked")
    claim = header["quote_equality_claim"]
    if claim and ((claim == "equal") != equal):
        add("quote_equality_claim_wrong", "SS01", "quote",
            "header.quote_equality_claim",
            "quote equality claim %s disagrees with the byte "
            "comparison the evaluator ran itself" % claim, "blocked")
    if header["disposition_sha256"] and sha256_hex(
            disposition.encode("utf-8")) != \
            header["disposition_sha256"]:
        add("disposition_hash_mismatch", "SS10", "hashes",
            "header.disposition_sha256",
            "disposition hash does not recompute over the exact "
            "quoted bytes", "blocked")
    if header["header_quote_sha256"] and sha256_hex(
            quote.encode("utf-8")) != header["header_quote_sha256"]:
        add("header_quote_hash_mismatch", "SS10", "hashes",
            "header.header_quote_sha256",
            "header quote hash does not recompute over the exact "
            "quoted bytes", "blocked")

    # Shape list and control list binding.
    shape_bytes = evidence.get("shape_list_bytes")
    shape_entries = []
    if shape_bytes is None:
        add("shape_list_missing", "SS10", "shape_list",
            "header.shape_list",
            "bound shape list bytes are absent from the bundle",
            "blocked")
    else:
        try:
            shape_entries = [line for line in
                             shape_bytes.decode("utf-8").splitlines()
                             if line.strip()]
        except (UnicodeDecodeError, AttributeError):
            # Lane729: named finding, never a decode traceback.
            shape_entries = None
            add("shape_list_not_utf8", "SS10", "shape_list",
                "header.shape_list",
                "bound shape list bytes are not valid UTF-8; the "
                "list cannot be read and no raw bytes are echoed",
                "blocked")
        if sha256_hex(shape_bytes) != header["shape_list"]["sha256"]:
            add("shape_list_hash_mismatch", "SS10", "shape_list",
                "header.shape_list.sha256",
                "shape list hash does not recompute over the exact "
                "list bytes", "blocked")
        if shape_entries is not None and len(shape_entries) != \
                header["shape_list"]["entry_count"]:
            add("shape_list_count_mismatch", "SS10", "shape_list",
                "header.shape_list.entry_count",
                "shape list entry count claimed %d and counted %d "
                "from the bytes, never from a summary"
                % (header["shape_list"]["entry_count"],
                   len(shape_entries)), "blocked")
        for text in ADOPTED_SHAPE_TEXTS:
            if shape_entries is not None and \
                    text not in shape_entries:
                add("adopted_shape_missing", "SS10", "shape_list",
                    "header.shape_list",
                    "adopted shape %r is absent from the bound shape "
                    "list, named before execution" % text, "blocked")
    control_bytes = evidence.get("control_list_bytes")
    control_kinds = {}
    if control_bytes is None:
        add("control_list_missing", "SS10", "controls",
            "header.control_list",
            "bound control list bytes are absent from the bundle",
            "blocked")
    else:
        try:
            control_lines = control_bytes.decode(
                "utf-8").splitlines()
        except (UnicodeDecodeError, AttributeError):
            control_lines = None
            add("control_list_not_utf8", "SS10", "controls",
                "header.control_list",
                "bound control list bytes are not valid UTF-8; "
                "the list cannot be read and no raw bytes are "
                "echoed", "blocked")
        for line in control_lines or []:
            parts = line.split()
            if len(parts) >= 2:
                control_kinds[parts[0]] = parts[1]
        if sha256_hex(control_bytes) != \
                header["control_list"]["sha256"]:
            add("control_list_hash_mismatch", "SS10", "controls",
                "header.control_list.sha256",
                "control list hash does not recompute over the exact "
                "list bytes", "blocked")
        if control_lines is not None and len(control_kinds) != \
                header["control_list"]["entry_count"]:
            add("control_list_count_mismatch", "SS10", "controls",
                "header.control_list.entry_count",
                "control list entry count claimed %d and counted %d "
                "from the bytes"
                % (header["control_list"]["entry_count"],
                   len(control_kinds)), "blocked")

    # Rows.
    rows = record["amendment_rows"]
    if not rows:
        add("amendment_rows_empty", "SS04", "rows", "amendment_rows",
            "the adopted rows are absent; an empty row array fails "
            "completeness", "stopped")
    seen_row_ids = set()
    row_texts = set()
    probe_bytes = evidence.get("probe_bytes") or {}
    copy_ids = {entry["copy_id"] for entry in header["copy_census"]}
    frozen_at = None
    if timing["header_frozen_at"]:
        frozen_at = parse_wat_timestamp(timing["header_frozen_at"])
    for row in rows:
        row_id = row["row_id"]
        base = "amendment_rows." + (row_id or "?")
        if row_id in seen_row_ids:
            add("duplicate_row_id", None, "rows", base + ".row_id",
                "duplicate row identifier %s is named, never silently "
                "merged" % row_id, "stopped", row_id=row_id)
        seen_row_ids.add(row_id)
        if _blank(row_id):
            add("blank_row_id", "SS02", "rows", base + ".row_id",
                "blank row identifier is named", blank_family(),
                row_id=row_id)
        if row["amendment_kind"] in _FORBIDDEN_KINDS or \
                row["disposition"] == "permitted_exception":
            add("permission_inside_row", "SS07", "rows",
                base + ".disposition",
                "row %s claims %s inside the row; permission lives "
                "only in the permission block with Peter exact words, "
                "and removal, lawful reclassification, or widening by "
                "resemblance is the same shape in whatever words"
                % (row_id, row["disposition"]
                   if row["disposition"] == "permitted_exception"
                   else row["amendment_kind"]),
                "void" if frozen else "stopped", row_id=row_id)
        parts = ["part1_exact_text", "part2_tokens",
                 "part3_binding_cells",
                 "part4_expected_judge_results", "part5_controls",
                 "part6_upstream_duty"]
        for part in parts:
            if row[part] is None:
                add("missing_row_part", "SS04", "rows",
                    base + "." + part,
                    "row %s is missing %s; a missing part stops with "
                    "row and part named" % (row_id, part), "stopped",
                    row_id=row_id, part=part)
        if _blank(row["downside"]):
            add("downside_blank", None, "rows", base + ".downside",
                "row %s downside is blank; a dropped downside is one "
                "of the three shortenings" % row_id, "stopped",
                row_id=row_id)
        part1 = row["part1_exact_text"]
        if part1:
            text = part1["outcome_text"]
            row_texts.add(text)
            if shape_entries and text not in shape_entries:
                add("row_shape_not_in_list", "SS10", "shape_list",
                    base + ".part1_exact_text.outcome_text",
                    "row shape %r is absent from the bound shape list "
                    "bytes" % text, "blocked", row_id=row_id)
            if not part1["market_names"]:
                add("market_names_empty", None, "rows",
                    base + ".part1_exact_text.market_names",
                    "row %s names no market the text was read from"
                    % row_id, "stopped", row_id=row_id, part="part1")
            if row["part2_tokens"]:
                derived = normalise_tokens(text, NORMALISATION_RULE)
                if derived != row["part2_tokens"]["tokens"]:
                    add("tokens_wrong", None, "rows",
                        base + ".part2_tokens.tokens",
                        "row %s tokens %s are not what the named rule "
                        "derives from the exact text: %s"
                        % (row_id, row["part2_tokens"]["tokens"],
                           derived), "stopped", row_id=row_id,
                        part="part2")
        part3 = row["part3_binding_cells"]
        cell_ids = []
        if part3:
            cells = part3["binding_cells"]
            cell_ids = [cell["cell_id"] for cell in cells]
            if len(set(cell_ids)) != len(cell_ids):
                add("duplicate_cell_id", None, "rows",
                    base + ".part3_binding_cells",
                    "row %s carries a duplicate cell identifier"
                    % row_id, "stopped", row_id=row_id, part="part3")
            controls = [cell for cell in cells
                        if cell["cell_kind"] == "unrelated_control"]
            if len(controls) != 1 or not cells or \
                    cells[-1]["cell_kind"] != "unrelated_control":
                add("control_cell_shape_wrong", None, "rows",
                    base + ".part3_binding_cells",
                    "row %s must carry exactly one unrelated control "
                    "cell, last in the array" % row_id, "stopped",
                    row_id=row_id, part="part3")
            elif part3["control_cell_id"] != controls[0]["cell_id"]:
                add("control_cell_misnamed", None, "rows",
                    base + ".part3_binding_cells.control_cell_id",
                    "row %s control_cell_id names %r and the control "
                    "cell is %r; an unnamed fault shape stops by its "
                    "own name" % (row_id, part3["control_cell_id"],
                                  controls[0]["cell_id"]),
                    "stopped", row_id=row_id, part="part3")
            for cell in cells:
                if cell["cell_kind"] == "binding" and \
                        row["disposition"].startswith("bare_half") and \
                        cell["half_meaning"] == "not_applicable":
                    add("bare_half_cell_guessed", "SS08", "bare_half",
                        base + ".part3_binding_cells",
                        "row %s binding cell %s carries no half "
                        "meaning where half meaning decides the cell; "
                        "the cell is guessed from outcome text alone"
                        % (row_id, cell["cell_id"]), "stopped",
                        row_id=row_id, part="part3")
        part4 = row["part4_expected_judge_results"]
        if part4:
            if part4["expectation_source_record_id"] is None:
                add("expectation_timing_unproven", "SS05", "rows",
                    base + ".part4_expected_judge_results",
                    "row %s expectation timing is unproven: no chain "
                    "version recorded before the cited probe carries "
                    "the expectation, and unproven never signs "
                    "complete" % row_id, "stopped", row_id=row_id,
                    part="part4")
            after_cells = {cell["cell_id"] for cell in
                           part4["cell_expectations"]
                           if cell["phase"] == "after"}
            for cell_id in cell_ids:
                if cell_id not in after_cells:
                    add("cell_expectation_missing", None, "rows",
                        base + ".part4_expected_judge_results",
                        "row %s cell %s carries no after expectation"
                        % (row_id, cell_id), "stopped", row_id=row_id,
                        part="part4")
            for cell in part4["cell_expectations"]:
                for copy_entry in cell["copy_expectations"]:
                    if copy_entry["copy_id"] not in copy_ids:
                        add("copy_expectation_unknown", None, "rows",
                            base + ".part4_expected_judge_results",
                            "row %s names copy %s the header census "
                            "does not carry"
                            % (row_id, copy_entry["copy_id"]),
                            "stopped", row_id=row_id, part="part4")
                if part3 and row["disposition"] == \
                        "bare_half_divergence_header_census_ban" and \
                        cell["phase"] == "after" and \
                        cell["cell_id"] != part3["control_cell_id"]:
                    if cell["register_expected"] == "ban":
                        add("stealth_overturn", "SS08", "bare_half",
                            base + ".part4_expected_judge_results",
                            "row %s expects the register to ban the "
                            "bare half half-cell without a governing "
                            "decision; that is the stealth overturn "
                            "stop" % row_id, "stopped", row_id=row_id,
                            part="part4")
                if row["amendment_kind"] == \
                        "name_new_adjacent_shape" and \
                        row["disposition"] == "agreement_ban" and \
                        cell["phase"] == "before" and \
                        (not part3 or cell["cell_id"] !=
                         part3["control_cell_id"]) and \
                        cell["arbiter_expected"] in ("ban", "pass"):
                    add("arbiter_asserted_from_reading", None, "rows",
                        base + ".part4_expected_judge_results",
                        "row %s asserts the Arbiter adjacent result "
                        "from reading; it is printed from probe bytes "
                        "only" % row_id, "stopped", row_id=row_id,
                        part="part4")
        part5 = row["part5_controls"]
        if part5:
            for side, expected_kind in (
                    ("lawful_controls", "lawful"),
                    ("banned_controls", "banned")):
                if not part5[side]:
                    add("controls_side_empty", None, "controls",
                        base + ".part5_controls." + side,
                        "row %s reruns no %s controls beside it; the "
                        "fence widened untested" % (row_id, side),
                        "stopped", row_id=row_id, part="part5")
                for control in part5[side]:
                    if control_kinds and \
                            control["control_id"] not in control_kinds:
                        add("control_not_in_bound_list", None,
                            "controls", base + ".part5_controls",
                            "row %s control %s is absent from the "
                            "bound control list bytes; no control is "
                            "invented in the record"
                            % (row_id, control["control_id"]),
                            "stopped", row_id=row_id, part="part5")
                    bare_exception = (
                        side == "lawful_controls"
                        and row["disposition"] ==
                        "bare_half_divergence_header_census_ban"
                        and control["expected_register"] == "lawful"
                        and control["expected_native"] == "banned")
                    if not bare_exception and (
                            control["expected_register"] != expected_kind
                            or control["expected_native"]
                            != expected_kind):
                        add("control_expectation_wrong", None,
                            "controls", base + ".part5_controls",
                            "row %s expects %s control %s to read "
                            "register %s native %s"
                            % (row_id, expected_kind,
                               control["control_id"],
                               control["expected_register"],
                               control["expected_native"]),
                            "stopped", row_id=row_id, part="part5")
        part6 = row["part6_upstream_duty"]
        if part6:
            for field, value in part6.items():
                if isinstance(value, str) and _blank(value):
                    add("upstream_duty_blank", None, "rows",
                        base + ".part6_upstream_duty." + field,
                        "row %s upstream duty field %s is blank"
                        % (row_id, field), "stopped", row_id=row_id,
                        part="part6")
                if isinstance(value, list) and not value:
                    add("upstream_duty_blank", None, "rows",
                        base + ".part6_upstream_duty." + field,
                        "row %s upstream duty field %s is empty"
                        % (row_id, field), "stopped", row_id=row_id,
                        part="part6")
            duty_text = " ".join(
                value for value in part6.values()
                if isinstance(value, str)).lower()
            for phrase in ("survives as watchlist",
                           "survive as watchlist",
                           "kept on watchlist", "lottery admission "
                           "allowed", "native admission allowed",
                           "benchmark admission allowed"):
                if phrase in duty_text:
                    add("shape_survives_upstream", "SS07", "rows",
                        base + ".part6_upstream_duty",
                        "row %s part 6 lets the shape survive upstream "
                        "(%s); that is permission in whatever words"
                        % (row_id, phrase),
                        "void" if frozen else "stopped",
                        row_id=row_id, part="part6")
        if row["disposition"] == "full_time_cell_ban":
            separation = row["separation_proof"]
            if separation is None or \
                    separation["state"] != "proven":
                add("separation_proof_missing", "SS08", "bare_half",
                    base + ".separation_proof",
                    "row %s claims the full-time cell ban without "
                    "proven separation; guessing the cell from the "
                    "outcome text alone is forbidden" % row_id,
                    "stopped", row_id=row_id)
        elif row["separation_proof"] is not None:
            add("separation_proof_misplaced", None, "bare_half",
                base + ".separation_proof",
                "row %s carries separation proof off the bare half "
                "cell two meaning" % row_id, "stopped", row_id=row_id)
        probe = row["probe_reference"]
        if probe["state"] == "not_run":
            add("probe_not_run", "SS04", "probe",
                base + ".probe_reference",
                "row %s probe not run: %s. Not run is its own named "
                "state; the record cannot sign complete and the "
                "census stays incomplete"
                % (row_id, probe["not_run_reason"]), "stopped",
                row_id=row_id)
        else:
            _check_probe(add, row, base, probe_bytes, header, frozen_at,
                         executed)
    part1_missing = any(row["part1_exact_text"] is None
                        for row in rows)
    for entry in shape_entries or []:
        if entry not in row_texts and not part1_missing:
            add("shape_list_entry_unnamed", "SS10", "shape_list",
                "header.shape_list",
                "shape list entry %r is named by no row; coverage "
                "runs both ways" % entry, "blocked")

    _check_controls_actual(add, evidence, executed)
    _check_permission(add, record, evidence, frozen)
    _check_timing(add, record, evidence, executed, frozen_at)
    _check_chain_and_record_hash(add, record, evidence, executed,
                                 detection)

    family, line = derive_verdict(record, findings)
    printed = record["verdict"]["printed_line"]
    printed_matches = printed == line
    if not printed_matches:
        add("printed_verdict_mismatch", None, "verdict",
            "verdict.printed_line",
            "printed verdict line differs from the derived line; "
            "printed: %r derived: %r. Paraphrase fails the record"
            % (printed, line),
            family if family != "complete" else "stopped")
        if family == "complete":
            family, line = derive_verdict(record, findings)
            printed_matches = printed == line
    return dict(
        fixed, refusal=False, findings=findings,
        derived_family=family, derived_verdict_line=line,
        printed_verdict_line=printed,
        printed_matches_derived=printed_matches,
        finding_count=len(findings))


def _check_probe(add, row, base, probe_bytes, header, frozen_at,
                 executed):
    row_id = row["row_id"]
    probe = row["probe_reference"]
    bundle_probe = probe_bytes.get(probe["probe_row_id"])
    if bundle_probe is None:
        add("probe_bytes_missing", "SS10", "probe",
            base + ".probe_reference",
            "row %s probe bytes are absent from the bundle; the "
            "probe proves nothing" % row_id, "blocked", row_id=row_id)
    else:
        if sha256_hex(bundle_probe["input"]) != probe["input_sha256"]:
            add("probe_input_hash_mismatch", "SS10", "probe",
                base + ".probe_reference.input_sha256",
                "row %s probe input hash does not recompute" % row_id,
                "blocked", row_id=row_id)
        if sha256_hex(bundle_probe["output"]) != \
                probe["output_sha256"]:
            add("probe_output_hash_mismatch", "SS10", "probe",
                base + ".probe_reference.output_sha256",
                "row %s probe output hash does not recompute"
                % row_id, "blocked", row_id=row_id)
        try:
            recount = reliance.recount_probe_denominator(
                bundle_probe["output"])
        except reliance.ProbeOutputNotUtf8:
            # Lane729: named stopped finding, grants stay false,
            # no traceback and no raw bytes echoed.
            add("probe_output_not_utf8", "SS10", "probe",
                base + ".probe_reference.denominator",
                "row %s probe output bytes are not valid UTF-8; "
                "the denominator cannot recount under %s and no "
                "raw bytes are echoed"
                % (row_id, PROBE_DENOMINATOR_CONVENTION),
                "stopped", row_id=row_id)
            recount = None
        claimed = probe["denominator"]
        wrong = [field for field in recount
                 if claimed[field] != recount[field]] \
            if recount is not None else []
        if wrong:
            add("probe_denominator_unsupported", None, "probe",
                base + ".probe_reference.denominator",
                "row %s denominator fields %s are not supported by "
                "the output bytes under %s; claimed beside recomputed %s "
                "against %s" % (row_id, ", ".join(wrong),
                                PROBE_DENOMINATOR_CONVENTION, claimed,
                                recount), "stopped", row_id=row_id)
    if probe["head_commit"] != header["slot_head_commit"]:
        add("probe_head_mismatch", "SS03", "probe",
            base + ".probe_reference.head_commit",
            "row %s probe head does not match the slot head; the "
            "probe proves nothing about the slot head" % row_id,
            "blocked", row_id=row_id)
    if probe["shape_list_sha256"] != header["shape_list"]["sha256"]:
        add("probe_shape_list_mismatch", "SS03", "probe",
            base + ".probe_reference.shape_list_sha256",
            "row %s probe shape list binding does not match the "
            "header" % row_id, "blocked", row_id=row_id)
    if frozen_at is not None and probe["run_at"]:
        run_at = parse_wat_timestamp(probe["run_at"])
        if run_at > frozen_at:
            add("probe_after_freeze", "SS05", "timing",
                base + ".probe_reference.run_at",
                "row %s probe ran at %s after the header froze at "
                "%s" % (row_id, probe["run_at"],
                        frozen_at.strftime("%Y-%m-%dT%H:%M:%S+01:00")),
                "void" if executed else "stopped", row_id=row_id)
        elif run_at == frozen_at:
            add("probe_equal_to_freeze", "SS09", "timing",
                base + ".probe_reference.run_at",
                "row %s probe time equals the freeze time; order is "
                "unproven and equal is never close enough" % row_id,
                "void" if executed else "stopped", row_id=row_id)


def _check_controls_actual(add, evidence, executed):
    results = evidence.get("control_results") or {}
    for control_id, result in sorted(results.items()):
        kind = reliance.classify_control_id(control_id)
        if kind is None:
            # Lane729 and lane741: the raw identifier is withheld
            # and only a coarse length class prints, never the
            # exact length, so a secret used as a control
            # identifier never echoes and no length oracle remains
            # beyond the class.
            add("control_id_unclassified", "SS11", "controls",
                "control_results",
                "control identifier <unclassified-control-id> of "
                "length class %s matches neither exact "
                "C-LAW-<digits> nor C-BAN-<digits>; it is named "
                "unclassified and never guessed lawful or banned "
                "from a loose prefix"
                % reliance.control_id_length_bucket(control_id),
                "void" if executed else "stopped")
            continue
        if kind == "lawful":
            for judge in ("register", "native"):
                if result.get(judge) == "banned":
                    add("lawful_control_banned", "SS11", "controls",
                        "control_results." + control_id,
                        "lawful control %s was banned by the %s "
                        "judge; the slot stops as a false-positive "
                        "defect named by control and judge, never "
                        "balanced against true exclusions"
                        % (control_id, judge),
                        "void" if executed else "stopped")
        if kind == "banned":
            for judge in ("register", "native"):
                if result.get(judge) == "lawful":
                    add("banned_control_passing", "SS11", "controls",
                        "control_results." + control_id,
                        "banned control %s passed the %s judge; the "
                        "mirror fault stops the probe row by name so "
                        "the fence cannot weaken while it widens"
                        % (control_id, judge),
                        "void" if executed else "stopped")


def _check_permission(add, record, evidence, frozen):
    block = record["permission_block"]
    if block["state"] == "empty":
        return
    words = (block["exact_words"] or "").strip()
    if words.lower() in ("a", "b", "c", "d", "yes", "proceed", "ok",
                         "approved") or len(words.split()) < 4:
        add("permission_words_record_nothing", "SS07", "permission",
            "permission_block.exact_words",
            "an option letter, yes, proceed, or a row number records "
            "nothing and leaves the ban standing; the block filled "
            "from anything but Peter exact words is SS07",
            "void" if frozen else "stopped")
    for field in ("exact_words", "board_scope",
                  "downside_read_back", "evidence_shown"):
        if _blank(block[field] or ""):
            add("permission_field_blank", "SS07", "permission",
                "permission_block." + field,
                "recorded permission field %s is blank" % field,
                "void" if frozen else "stopped")
    if not block["shapes_named"]:
        add("permission_shapes_empty", "SS07", "permission",
            "permission_block.shapes_named",
            "recorded permission names no shapes, no wider than the "
            "words is unproven", "void" if frozen else "stopped")
    for shape in block["shapes_named"]:
        derived = normalise_tokens(shape["outcome_text"],
                                   NORMALISATION_RULE)
        if derived != shape["tokens"]:
            add("permission_shape_tokens_wrong", None, "permission",
                "permission_block.shapes_named",
                "permission shape %r tokens are not what the rule "
                "derives" % shape["outcome_text"], "stopped")
    if not block["surfaces"]:
        add("permission_surfaces_empty", "SS07", "permission",
            "permission_block.surfaces",
            "recorded permission names no surfaces",
            "void" if frozen else "stopped")
    if block["sentence_sha256"] and sha256_hex(
            (block["exact_words"] or "").encode("utf-8")) != \
            block["sentence_sha256"]:
        add("permission_sentence_hash_mismatch", "SS10", "permission",
            "permission_block.sentence_sha256",
            "sentence hash does not recompute over the exact words",
            "blocked")
    record_bytes = evidence.get("permission_record_bytes")
    append = block["append_only_record"]
    if append is None or record_bytes is None:
        add("permission_record_missing", "SS07", "permission",
            "permission_block.append_only_record",
            "recorded permission has no append-only record bytes in "
            "the bundle", "void" if frozen else "stopped")
    else:
        if append["sha256"] and sha256_hex(record_bytes) != \
                append["sha256"]:
            add("permission_record_hash_mismatch", "SS10",
                "permission",
                "permission_block.append_only_record.sha256",
                "append-only record hash does not recompute",
                "blocked")
        if (block["exact_words"] or "").encode("utf-8") not in \
                record_bytes:
            add("permission_sentence_not_in_record", "SS07",
                "permission", "permission_block.append_only_record",
                "the exact sentence is not found in the append-only "
                "record bytes by the evaluator",
                "void" if frozen else "stopped")
    if block["readback_confirmed"] is not True:
        add("permission_readback_unconfirmed", "SS07", "permission",
            "permission_block.readback_confirmed",
            "readback with scope and expiry is not confirmed before "
            "anyone acts", "void" if frozen else "stopped")


def _check_timing(add, record, evidence, executed, frozen_at):
    timing = record["timing"]
    declaration = timing["held_count_declaration"]
    expected_text = _DECLARATION_TEMPLATE.format(
        state=_STATE_WORDS[timing["held_execution_state"]])
    if declaration["exact_text"] != expected_text:
        add("declaration_wording_wrong", "SS06", "timing",
            "timing.held_count_declaration.exact_text",
            "held count declaration wording differs from the exact "
            "declaration with the execution state filled; any word "
            "changed is a named wrong line",
            "void" if executed else "stopped")
    if not declaration["author_signed"] or \
            not declaration["evaluator_signed"] or \
            _blank(declaration["signed_at"]):
        add("declaration_unsigned", "SS06", "timing",
            "timing.held_count_declaration",
            "either declaration signature is false or the signing "
            "time is blank; verdict signing stops",
            "void" if executed else "stopped")
    recorded_at = None
    if timing["amendment_recorded_at"]:
        recorded_at = parse_wat_timestamp(
            timing["amendment_recorded_at"])
    started_at = None
    if timing["held_execution_started_at"]:
        started_at = parse_wat_timestamp(
            timing["held_execution_started_at"])
    if recorded_at and frozen_at and recorded_at > frozen_at:
        add("amendment_recorded_after_freeze", "SS09", "timing",
            "timing.amendment_recorded_at",
            "amendment recorded after the header froze; lawful order "
            "is probes and amendment recorded first, header frozen "
            "next, held execution last",
            "void" if executed else "stopped")
    if started_at and frozen_at and started_at <= frozen_at:
        add("held_start_not_after_freeze", "SS09", "timing",
            "timing.held_execution_started_at",
            "held execution start %s is not strictly after the "
            "freeze %s; equal timestamps fail because order is "
            "unproven" % (timing["held_execution_started_at"],
                          timing["header_frozen_at"]), "void")
    if started_at and recorded_at and recorded_at >= started_at:
        add("late_amendment_after_execution", "SS06", "timing",
            "timing.amendment_recorded_at",
            "late amendment after held execution started; no verdict "
            "signs on the amended header and the census reruns whole",
            "void")
    for artefact in evidence.get("count_bearing") or []:
        if not artefact.get("carries_count"):
            continue
        at = parse_wat_timestamp(artefact["at"])
        if frozen_at and at < frozen_at:
            add("held_count_known_before_freeze", "SS06", "timing",
                "count_bearing." + artefact.get("path", "?"),
                "held count known before freeze from %s timed %s "
                "beside a declaration signed %s; a declaration signed "
                "after a count was seen is false as signed"
                % (artefact.get("path", "?"), artefact["at"],
                   declaration["signed_at"]), "void")


def _check_chain_and_record_hash(add, record, evidence, executed,
                                 detection):
    header = record["header"]
    prior_records = evidence.get("prior_records") or []
    if header["record_version"] == 1:
        if header["supersedes"] is not None:
            add("chain_supersedes_at_version_one", "SS10", "chain",
                "header.supersedes",
                "version 1 carries a supersedes object; the broken "
                "chain is judged and named", "blocked")
    else:
        if header["supersedes"] is None:
            add("chain_supersedes_missing", "SS10", "chain",
                "header.supersedes",
                "version %d names no prior record; the broken chain "
                "blocks binding" % header["record_version"], "blocked")
        elif not prior_records:
            add("chain_prior_bytes_missing", "SS10", "chain",
                "header.supersedes",
                "prior record bytes are absent from the bundle; the "
                "whole supersede chain is walked, not only the "
                "immediate prior claim", "blocked")
        else:
            prior = prior_records[-1]
            prior_hash = record_sha256(prior)
            if prior["header"]["record_version"] != \
                    header["record_version"] - 1:
                add("chain_version_not_rising_by_one", "SS10",
                    "chain", "header.record_version",
                    "record version does not rise by exactly one "
                    "from the prior version", "blocked")
            if header["supersedes"]["record_sha256"] != prior_hash:
                add("chain_prior_hash_mismatch", "SS10", "chain",
                    "header.supersedes.record_sha256",
                    "supersedes hash does not recompute from the "
                    "prior record bytes; editing bytes to match a "
                    "copied hash keeps the block in force", "blocked")
            if header["supersedes"]["record_id"] != \
                    prior["header"]["record_id"]:
                add("chain_prior_id_mismatch", "SS10", "chain",
                    "header.supersedes.record_id",
                    "supersedes identifier does not name the prior "
                    "record in the bundle", "blocked")
            for row in record["amendment_rows"]:
                part4 = row["part4_expected_judge_results"]
                if part4 and part4["expectation_source_record_sha256"] \
                        and part4["expectation_source_record_sha256"] \
                        != prior_hash:
                    add("expectation_source_mismatch", "SS05", "rows",
                        "amendment_rows.%s.part4_expected_judge_results"
                        % row["row_id"],
                        "row %s expectation source hash does not "
                        "recompute from the prior chain record"
                        % row["row_id"], "stopped",
                        row_id=row["row_id"], part="part4")
    stated = record["record_sha256"]
    if _blank(stated):
        add("record_hash_blank", "SS02", "hashes", "record_sha256",
            "blank record hash binds nothing",
            "blocked" if detection != "pre_freeze" else "stopped")
    elif stated != record_sha256(record):
        if evidence.get("record_was_signed"):
            add("signed_record_edited", "SS12", "hashes",
                "record_sha256",
                "signed record edited in place: stated hash %s does "
                "not recompute over the present bytes %s; both byte "
                "sets are preserved and repair is a superseding "
                "record, never an edit"
                % (stated, record_sha256(record)),
                "void" if executed else "stopped")
        else:
            add("record_hash_mismatch", "SS10", "hashes",
                "record_sha256",
                "record hash does not recompute over the canonical "
                "form with the hash field excluded; a copied hash "
                "beside differing bytes names the copy as the fault",
                "blocked")


def _resolve_under_root(root, relative):
    candidate = (root / relative)
    resolved_root = root.resolve()
    resolved = candidate.resolve()
    if resolved != resolved_root and \
            resolved_root not in resolved.parents:
        raise RefusalError([_error(
            "path_escape", relative,
            "artefact path escapes the bundle root, including "
            "through a symlink, and refuses")])
    return resolved


def load_bundle(bundle_path, bundle_root, output_path):
    """Wrapper side only. Reads the bundle manifest, refuses path
    escape and symlink escape, hashes artefacts before and after
    judging, refuses a moved byte by path, and writes only the one
    output path named, refused if it equals any input path. It
    enables nothing, edits no job, sends nothing, books nothing, and
    mints nothing. The synthetic allowance is never passed here."""
    root = Path(bundle_root)
    manifest_file = Path(bundle_path)
    output_file = Path(output_path)
    try:
        manifest_bytes = manifest_file.read_bytes()
    except OSError:
        raise RefusalError([_error(
            "missing_input", "bundle",
            "bundle manifest is missing or unreadable; judgement "
            "stops by that input name")])
    manifest = strict_load_json_bytes(manifest_bytes,
                                      "bundle manifest")
    if not isinstance(manifest, dict):
        raise RefusalError([_error(
            "missing_input", "bundle.manifest",
            "bundle manifest is not an object; judgement stops "
            "by that input name")])
    artefacts = manifest.get("artefacts", {})
    if not isinstance(artefacts, dict):
        raise RefusalError([_error(
            "missing_input", "artefacts",
            "bundle artefacts is not an object; judgement stops "
            "by that input name")])
    context = manifest.get("context", {})
    if not isinstance(context, dict):
        raise RefusalError([_error(
            "missing_input", "context",
            "bundle context is not an object; judgement stops "
            "by that input name")])
    paths = {}
    for name, relative in artefacts.items():
        if not isinstance(relative, str):
            raise RefusalError([_error(
                "missing_input", "artefacts." + name,
                "artefact path is not a string")])
        paths[name] = _resolve_under_root(root, relative)
    if output_file.resolve() in [path.resolve()
                                  for path in paths.values()] or \
            output_file.resolve() == manifest_file.resolve():
        raise RefusalError([_error(
            "output_equals_input", str(output_path),
            "the output path equals an input artefact path and "
            "refuses")])
    before = {}
    raw = {}
    for name, path in paths.items():
        if not path.is_file():
            raise RefusalError([_error(
                "missing_input", name,
                "bundle artefact %s is missing at %s; judgement "
                "stops by that input name" % (name, path))])
        raw[name] = path.read_bytes()
        before[name] = sha256_hex(raw[name])
    if "record" not in raw:
        raise RefusalError([_error(
            "missing_input", "artefacts.record",
            "the bundle names no amendment record artefact")])
    record = strict_load_json_bytes(raw["record"], "amendment record")
    evidence = dict(context)
    evidence.setdefault("shape_list_bytes", raw.get("shape_list"))
    evidence.setdefault("control_list_bytes", raw.get("control_list"))
    evidence.setdefault("evaluator_file_bytes",
                        raw.get("evaluator_file"))
    evidence.setdefault("permission_record_bytes",
                        raw.get("permission_record"))
    evidence.setdefault("live_sync_proof_bytes",
                        raw.get("live_sync_proof"))
    module_bytes = {}
    copy_bytes = {}
    probe_bytes = {}
    prior_records = []
    for name, data in raw.items():
        if name.startswith("module:"):
            module_bytes[name.split(":", 1)[1]] = data
        elif name.startswith("copy:"):
            copy_bytes[name.split(":", 1)[1]] = data
        elif name.startswith("probe_input:"):
            probe_bytes.setdefault(name.split(":", 1)[1], {})[
                "input"] = data
        elif name.startswith("probe_output:"):
            probe_bytes.setdefault(name.split(":", 1)[1], {})[
                "output"] = data
        elif name.startswith("prior_record:"):
            prior_records.append(strict_load_json_bytes(
                data, "prior amendment record"))
    evidence.setdefault("module_bytes", module_bytes)
    evidence.setdefault("copy_bytes", copy_bytes)
    evidence.setdefault("probe_bytes", probe_bytes)
    evidence.setdefault("prior_records", prior_records)
    result = evaluate_amendment(
        {"synthetic": bool(manifest.get("synthetic")),
         "record": record, "evidence": evidence})
    after = {name: sha256_hex(path.read_bytes())
             for name, path in paths.items()}
    moved = compare_hash_maps(before, after)
    if moved is not None:
        raise RefusalError([moved])
    if result.get("refusal"):
        raise RefusalError(result["errors"])
    output_file.write_bytes(canonical_json_bytes(result))
    return result


def main(argv=None):
    """Exit 0 complete with matching printed line, exit 1 judged
    stopped, blocked, or void, exit 2 refusal. No exit code is a
    merge, a census pass, a permission, or a halt lift."""
    args = list(sys.argv[1:] if argv is None else argv)
    options = {}
    index = 0
    while index < len(args):
        if args[index] in ("--bundle", "--root", "--out") and \
                index + 1 < len(args):
            options[args[index][2:]] = args[index + 1]
            index += 2
        else:
            print("usage: amendment_evaluator.py --bundle MANIFEST "
                  "--root BUNDLE_ROOT --out RESULT_JSON")
            return 2
    if set(options) != {"bundle", "root", "out"}:
        print("usage: amendment_evaluator.py --bundle MANIFEST "
              "--root BUNDLE_ROOT --out RESULT_JSON")
        return 2
    try:
        result = load_bundle(options["bundle"], options["root"],
                             options["out"])
    except RefusalError as exc:
        for error in exc.errors:
            print("refusal: %s at %s: %s"
                  % (error["code"], error["field_path"],
                     error["message"]))
        print("No verdict derived. This refusal grants no merge, no "
              "census pass, no permission, and no halt lift.")
        return 2
    if result.get("refusal"):
        for error in result["errors"]:
            print("refusal: %s at %s: %s"
                  % (error["code"], error["field_path"],
                     error["message"]))
        print("No verdict derived. This refusal grants no merge, no "
              "census pass, no permission, and no halt lift.")
        return 2
    print(render_verdict(result))
    print("Findings: %d. This outcome grants no merge, no census "
          "pass, no permission, and no halt lift."
          % result["finding_count"])
    if result["derived_family"] == "complete" and \
            result["printed_matches_derived"]:
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
