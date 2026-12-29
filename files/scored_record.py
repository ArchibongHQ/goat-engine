#!/usr/bin/env python3
"""Scored record bundle validator, schema version 1.

Pure core opens no file, reads no clock, uses no network, writes
nothing. The wrapper reads only paths named on the command line and
writes nothing in any mode. Judging never repairs copy.

Exit meaning is fixed. Bundle mode exit 0 means the bundle passes and
publishable may be true or false; bundle mode never uses exit 1.
Exit 2 means refusal, writes zero, no scored number prints from the
refused bundle. Publish-state and surface-freeze exit 1 means a
completed finding stops freeze for that wording or surface while the
bundle itself may remain valid. No exit is launch approval, narrowing,
halt lift, board, booking, or delivery permission.

Hash attestation is not cryptographic identity proof. Signer identity
rests on the repository commit, review record, and freeze record
naming standing roles.
"""
import argparse
import copy
import hashlib
import json
import re
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

DECIMAL_RE = re.compile(r"^-?\d+(\.\d{1,6})?$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+01:00$")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
LANE_ROLE_RE = re.compile(r"^lane\s*\d+$", re.IGNORECASE)
SECRET_RE = re.compile(
    r"(--?(token|secret|password|api[-_]?key)\b"
    r"|\b(secret|password|passwd|credential|cookie)\b"
    r"|\b(api[-_]?key|access[-_]?token)\s*[:=]"
    r"|bearer\s+\S+|sk-[A-Za-z0-9]{8,}|ghp_[A-Za-z0-9]{8,}"
    r"|AKIA[0-9A-Z]{12,}|-----BEGIN)", re.IGNORECASE)
BANNED_SNAPSHOT_WORDS = ("today", "yesterday", "latest", "daily",
                         "auto-updated", "every morning")

TOP_FIELDS = ("schema_version", "generated_at_wat", "timezone",
              "latest_scored_date", "edition", "calibration",
              "denominators", "claims_policy", "source", "bundle_sha256")
EDITION_FIELDS = ("date", "summary", "hits")
SUMMARY_FIELDS = ("n", "n_graded", "n_win", "n_loss", "n_push", "n_half")
HIT_FIELDS = ("fixture", "league", "market", "outcome", "odds_decimal",
              "result")
CALIBRATION_FIELDS = (
    "scored_days", "target_days", "decisive_picks", "wins", "losses",
    "headline_picks", "claimed_confidence_n",
    "claimed_confidence_denominator", "claimed_confidence_pct",
    "hit_rate_pct", "hit_rate_ci", "per_bin_min_resolved", "clv_n",
    "clv_denominator", "mean_clv_pct", "claim")
COUNT_FIELDS = ("scored_days", "target_days", "decisive_picks", "wins",
                "losses", "headline_picks", "claimed_confidence_n",
                "claimed_confidence_denominator", "per_bin_min_resolved",
                "clv_n", "clv_denominator")
DENOMINATOR_KEYS = ("edition_graded", "decisive_picks",
                    "claimed_confidence", "hit_rate", "clv_coverage")
DENOMINATOR_FIELDS = ("plain_definition", "numerator_field",
                      "denominator_field", "excludes")
EXPECTED_DENOMINATOR_PATHS = {
    "edition_graded": ("edition.summary.n_graded", "edition.summary.n"),
    "decisive_picks": ("calibration.decisive_picks",
                       "calibration.headline_picks"),
    "claimed_confidence": ("calibration.claimed_confidence_n",
                           "calibration.claimed_confidence_denominator"),
    "hit_rate": ("calibration.wins", "calibration.decisive_picks"),
    "clv_coverage": ("calibration.clv_n", "calibration.clv_denominator"),
}
REQUIRED_EXCLUDES = {
    "edition_graded": ("ungraded", "pending", "cancelled",
                       "not gradeable"),
    "decisive_picks": ("push", "half", "void", "pending",
                       "not gradeable", "cancelled", "unbooked"),
    "claimed_confidence": (
        "decisive picks outside the eligible claimed population",
        "missing signed claimed value", "substitute claimed value"),
    "hit_rate": ("push", "half", "void", "pending", "not gradeable",
                 "cancelled", "unbooked"),
    "clv_coverage": ("cancelled", "unbooked", "not due",
                     "ambiguous close", "missing close"),
}
CLAIMS_FIELDS = ("hit_rate_bar", "clv_bar", "publishable", "reason",
                 "close_source")
SOURCE_FIELDS = ("tracker_sha256", "scores_sha256", "generation_ids",
                 "scoring_owner_role", "evaluator_role",
                 "producer_command", "signing")
SIGNING_FIELDS = ("owner_role", "evaluator_role", "signed_at_wat",
                  "attestation_sha256")

# Exact wording templates. Reason and claim must equal these strings
# for the recomputed state, with no normalisation.
REASON_TEMPLATES = {
    "scored_days": "Scored days bar is not met.",
    "per_bin": "Per-bin resolved bar is not met.",
    "interval": "Confidence interval bar is not met.",
    "clv_coverage": "Closing-line coverage bar is not met.",
    "close_source": "Close source bar is not met.",
    None: "Every claims bar passes.",
}
CLAIM_TEMPLATES = {
    "claim_interim": "Confidence is interim judgement. No proven "
                     "edge is claimed from this snapshot.",
    "claim_bars_pass": "Every claims bar passes. No proven edge is "
                       "claimed from this snapshot.",
}
PLAIN_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")
MAX_FIELD_PATH_CHARS = 160


def _plain_child_path(path, key):
    """Append only a bounded, plain, non-secret-looking caller key."""
    if key and PLAIN_KEY_RE.match(key) and not SECRET_RE.search(key):
        child = key if path == "$" else path + "." + key
        if len(child) <= MAX_FIELD_PATH_CHARS:
            return child
    return path


def _indexed_path(path, index):
    child = "%s[%d]" % (path, index)
    return child if len(child) <= MAX_FIELD_PATH_CHARS else path

_MISSING = object()

REPAIRS = {
    "parse_duplicate_key": "Emit one key from the generator.",
    "parse_trailing_bytes": "Emit canonical bytes only.",
    "parse_invalid_utf8": "Emit UTF-8 JSON bytes only.",
    "parse_invalid_json": "Emit one strict JSON object only.",
    "parse_non_finite": "Emit finite JSON values only.",
    "parse_too_deep": "Emit the flat bundle shape the schema names.",
    "parse_integer_too_large": "Emit counts within the schema range.",
    "parse_input_too_large": "Emit one bundle under the byte bound.",
    "float_forbidden": "Emit a decimal string, never a JSON float.",
    "unknown_field": "Remove the field or version the schema.",
    "missing_field": "Emit the full object under schema version 1.",
    "forbidden_null": "Emit the object or value; null is not lawful here.",
    "type_invalid": "Emit the exact type the schema names.",
    "count_negative": "Emit a count at or above zero and rebalance.",
    "string_empty": "Emit a non-empty string from the source record.",
    "decimal_string_invalid": "Emit one to six fraction digits.",
    "pct_out_of_range": "Emit a percent from 0 to 100 from the source.",
    "hash_format_invalid": "Emit 64 lowercase hex computed by the builder.",
    "schema_version_unsupported": "Emit version 1 or version the validator.",
    "timezone_invalid": "Emit Africa/Lagos and +01:00 timestamps.",
    "timestamp_invalid": "Emit a +01:00 timestamp.",
    "date_invalid": "Emit a real YYYY-MM-DD date.",
    "edition_after_latest":
        "Score the edition first or move the edition date back.",
    "odds_not_above_one": "Emit odds above 1 from the source record.",
    "hit_result_invalid": "Hits carry win rows only; losses print in counts.",
    "generation_ids_invalid": "Emit unique sorted generation identifiers.",
    "roles_equal": "Name a separate standing evaluator role.",
    "role_not_standing": "Name the standing role, never an expiring lane.",
    "producer_command_secret_shaped":
        "Remove credential material and name the command or job only.",
    "bar_value_changed": "Restore the fixed bar under schema version 1.",
    "bundle_missing":
        "Restore a signed bundle or remove scored numbers from surfaces.",
    "missing_input": "Name the required judgement input; never default it.",
    "input_invalid": "Emit one strict JSON input object.",
    "input_type_invalid": "Emit the exact type the input schema names.",
    "input_date_invalid": "Emit a real YYYY-MM-DD date.",
    "input_unknown_field": "Remove the field or version the input schema.",
}


def _refusal(code, field, repair=None):
    return {"code": code, "field": field,
            "repair": repair or REPAIRS.get(
                code, "Regenerate and sign a new bundle from source rows.")}


def _finding(code, surface, repair, line=None, count=None, field=None):
    out = {"code": code, "surface": surface, "repair": repair}
    if line is not None:
        out["line"] = line
    if count is not None:
        out["count"] = count
    if field is not None:
        out["field"] = field
    return out


def _result(mode, exit_code, refusals=None, findings=None,
            publishable=None, short_hash=None, bundle=None, limit=None):
    verdict = {0: "pass", 1: "finding", 2: "refused"}[exit_code]
    out = {"mode": mode, "exit": exit_code, "verdict": verdict,
           "publishable": publishable, "bundle_short_hash": short_hash,
           "refusals": refusals or [], "findings": findings or []}
    if bundle is not None:
        out["_bundle"] = bundle
    if limit:
        out["limit"] = limit
    return out


# ---------------------------------------------------------------- strict load

class _ParseRefusal(Exception):
    def __init__(self, code, field):
        self.code = code
        self.field = field


MAX_PARSE_DEPTH = 100
MAX_INTEGER_DIGITS = 30
MAX_INPUT_BYTES = 1048576


class _Parser:
    """Strict JSON parser tracking field paths for refusal codes."""

    def __init__(self, text):
        self.text = text
        self.pos = 0
        self.decoder = json.JSONDecoder()

    def _ws(self):
        while self.pos < len(self.text) and self.text[self.pos] in " \t\r\n":
            self.pos += 1

    def _peek(self):
        self._ws()
        return self.text[self.pos] if self.pos < len(self.text) else ""

    def parse(self):
        value = self._value("$", 0)
        self._ws()
        if self.pos != len(self.text):
            raise _ParseRefusal("parse_trailing_bytes", "$")
        return value

    def _value(self, path, depth):
        if depth > MAX_PARSE_DEPTH:
            raise _ParseRefusal("parse_too_deep", path)
        ch = self._peek()
        if ch == "{":
            return self._object(path, depth)
        if ch == "[":
            return self._array(path, depth)
        if ch == '"':
            return self._string(path)
        if self.text.startswith("true", self.pos):
            self.pos += 4
            return True
        if self.text.startswith("false", self.pos):
            self.pos += 5
            return False
        if self.text.startswith("null", self.pos):
            self.pos += 4
            return None
        if (self.text.startswith("NaN", self.pos)
                or self.text.startswith("Infinity", self.pos)
                or self.text.startswith("-Infinity", self.pos)):
            raise _ParseRefusal("parse_non_finite", path)
        return self._number(path)

    def _string(self, path):
        try:
            value, end = self.decoder.raw_decode(self.text, self.pos)
        except ValueError:
            raise _ParseRefusal("parse_invalid_json", path)
        if not isinstance(value, str):
            raise _ParseRefusal("parse_invalid_json", path)
        self.pos = end
        return value

    def _number(self, path):
        match = re.match(r"-?(0|[1-9]\d*)(\.\d+)?([eE][+-]?\d+)?",
                         self.text[self.pos:])
        if not match:
            raise _ParseRefusal("parse_invalid_json", path)
        token = match.group(0)
        self.pos += len(token)
        if "." in token or "e" in token or "E" in token:
            raise _ParseRefusal("float_forbidden", path)
        if len(token.lstrip("-")) > MAX_INTEGER_DIGITS:
            raise _ParseRefusal("parse_integer_too_large", path)
        return int(token)

    def _object(self, path, depth):
        self.pos += 1
        out = {}
        if self._peek() == "}":
            self.pos += 1
            return out
        while True:
            if self._peek() != '"':
                raise _ParseRefusal("parse_invalid_json", path)
            key = self._string(path)
            child = _plain_child_path(path, key)
            if key in out:
                # Parent path only, so a caller key never echoes.
                raise _ParseRefusal("parse_duplicate_key", path)
            if self._peek() != ":":
                raise _ParseRefusal("parse_invalid_json", child)
            self.pos += 1
            out[key] = self._value(child, depth + 1)
            ch = self._peek()
            if ch == ",":
                self.pos += 1
                continue
            if ch == "}":
                self.pos += 1
                return out
            raise _ParseRefusal("parse_invalid_json", path)

    def _array(self, path, depth):
        self.pos += 1
        out = []
        if self._peek() == "]":
            self.pos += 1
            return out
        index = 0
        while True:
            out.append(self._value(_indexed_path(path, index), depth + 1))
            index += 1
            ch = self._peek()
            if ch == ",":
                self.pos += 1
                continue
            if ch == "]":
                self.pos += 1
                return out
            raise _ParseRefusal("parse_invalid_json", path)


def strict_load_bundle_bytes(raw):
    """Return (object, refusals). Refusals empty means parsed."""
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    if isinstance(raw, (bytes, bytearray)) and len(raw) > MAX_INPUT_BYTES:
        return None, [_refusal("parse_input_too_large", "$")]
    try:
        text = raw.decode("utf-8")
    except (UnicodeDecodeError, AttributeError):
        return None, [_refusal("parse_invalid_utf8", "$")]
    try:
        value = _Parser(text).parse()
    except _ParseRefusal as exc:
        return None, [_refusal(exc.code, exc.field)]
    if not isinstance(value, dict):
        return None, [_refusal("type_invalid", "$",
                                "Emit one JSON object at the top level.")]
    return value, []


# ---------------------------------------------------------------- canonical

def canonical_bundle_bytes(bundle, exclude=()):
    """Sorted keys, array order kept, explicit nulls, one newline."""
    work = copy.deepcopy(bundle)
    for path in exclude:
        parts = path.split(".")
        node = work
        for part in parts[:-1]:
            if not isinstance(node, dict) or part not in node:
                node = None
                break
            node = node[part]
        if isinstance(node, dict):
            node.pop(parts[-1], None)
    text = json.dumps(work, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)
    return text.encode("utf-8") + b"\n"


def attestation_digest(bundle):
    return hashlib.sha256(canonical_bundle_bytes(
        bundle, ("bundle_sha256",
                 "source.signing.attestation_sha256"))).hexdigest()


def bundle_digest(bundle):
    return hashlib.sha256(canonical_bundle_bytes(
        bundle, ("bundle_sha256",))).hexdigest()


# ---------------------------------------------------------------- schema

def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _exact_fields(obj, fields, path, errors, special=None):
    if obj is _MISSING:
        return False
    if obj is None:
        errors.append(_refusal("forbidden_null", path or "$"))
        return False
    if not isinstance(obj, dict):
        errors.append(_refusal("type_invalid", path or "$"))
        return False
    for key in obj:
        if key not in fields:
            child = _plain_child_path(path or "$", key)
            code = (special or {}).get("unknown", "unknown_field")
            errors.append(_refusal(code, child))
    for key in fields:
        if key not in obj:
            child = key if not path else path + "." + key
            code = (special or {}).get("missing", "missing_field")
            errors.append(_refusal(code, child))
    return True


def _check_count(value, path, errors):
    if value is _MISSING:
        return
    if value is None:
        errors.append(_refusal("forbidden_null", path))
    elif not _is_int(value):
        errors.append(_refusal("type_invalid", path))
    elif value < 0:
        errors.append(_refusal("count_negative", path))


def _check_string(value, path, errors, nullable=False):
    if value is _MISSING:
        return
    if value is None:
        if not nullable:
            errors.append(_refusal("forbidden_null", path))
    elif not isinstance(value, str):
        errors.append(_refusal("type_invalid", path))
    elif value == "":
        errors.append(_refusal("string_empty", path))


def _check_decimal(value, path, errors, nullable=False, pct=False):
    if value is _MISSING:
        return
    if value is None:
        if not nullable:
            errors.append(_refusal("forbidden_null", path))
        return
    if not isinstance(value, str):
        errors.append(_refusal("type_invalid", path))
        return
    if not DECIMAL_RE.match(value):
        errors.append(_refusal("decimal_string_invalid", path))
        return
    if pct and not (Decimal(0) <= Decimal(value) <= Decimal(100)):
        errors.append(_refusal("pct_out_of_range", path))


def _check_date(value, path, errors):
    if value is _MISSING:
        return None
    if value is None:
        errors.append(_refusal("forbidden_null", path))
        return None
    if not isinstance(value, str) or not DATE_RE.match(value):
        errors.append(_refusal("date_invalid", path))
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        errors.append(_refusal("date_invalid", path))
        return None


def _check_timestamp(value, path, errors):
    if value is _MISSING:
        return None
    if value is None:
        errors.append(_refusal("forbidden_null", path))
        return None
    if not isinstance(value, str) or not TIMESTAMP_RE.match(value):
        errors.append(_refusal("timestamp_invalid", path))
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        errors.append(_refusal("timestamp_invalid", path))
        return None


def _check_hash(value, path, errors):
    if value is _MISSING:
        return
    if value is None:
        errors.append(_refusal("forbidden_null", path))
    elif not isinstance(value, str) or not HASH_RE.match(value):
        errors.append(_refusal("hash_format_invalid", path))


def validate_schema(bundle):
    errors = []
    if not _exact_fields(bundle, TOP_FIELDS, "", errors):
        return errors
    version = bundle.get("schema_version", _MISSING)
    if version is _MISSING:
        pass
    elif version is None:
        errors.append(_refusal("forbidden_null", "schema_version"))
    elif not _is_int(version):
        errors.append(_refusal("type_invalid", "schema_version"))
    elif version != 1:
        errors.append(_refusal("schema_version_unsupported",
                               "schema_version"))
    _check_timestamp(bundle.get("generated_at_wat", _MISSING), "generated_at_wat",
                     errors)
    timezone = bundle.get("timezone", _MISSING)
    if timezone is _MISSING:
        pass
    elif timezone is None:
        errors.append(_refusal("forbidden_null", "timezone"))
    elif timezone != "Africa/Lagos":
        errors.append(_refusal("timezone_invalid", "timezone"))
    latest = _check_date(bundle.get("latest_scored_date", _MISSING),
                         "latest_scored_date", errors)
    _check_hash(bundle.get("bundle_sha256"), "bundle_sha256", errors)

    edition = bundle.get("edition", _MISSING)
    if _exact_fields(edition, EDITION_FIELDS, "edition", errors):
        edition_date = _check_date(edition.get("date", _MISSING), "edition.date",
                                   errors)
        if edition_date and latest and edition_date > latest:
            errors.append(_refusal("edition_after_latest", "edition.date"))
        summary = edition.get("summary", _MISSING)
        if _exact_fields(summary, SUMMARY_FIELDS, "edition.summary",
                         errors):
            for key in SUMMARY_FIELDS:
                if key in summary:
                    _check_count(summary[key],
                                 "edition.summary." + key, errors)
        hits = edition.get("hits", _MISSING)
        if hits is _MISSING:
            pass
        elif hits is None:
            errors.append(_refusal("forbidden_null", "edition.hits"))
        elif not isinstance(hits, list):
            errors.append(_refusal("type_invalid", "edition.hits"))
        else:
            for index, row in enumerate(hits):
                base = "edition.hits[%d]" % index
                if not _exact_fields(row, HIT_FIELDS, base, errors):
                    continue
                _check_string(row.get("fixture", _MISSING), base + ".fixture",
                              errors)
                _check_string(row.get("league", _MISSING), base + ".league",
                              errors, nullable=True)
                _check_string(row.get("market", _MISSING), base + ".market", errors)
                _check_string(row.get("outcome", _MISSING), base + ".outcome",
                              errors)
                odds = row.get("odds_decimal", _MISSING)
                _check_decimal(odds, base + ".odds_decimal", errors)
                if (isinstance(odds, str) and DECIMAL_RE.match(odds)
                        and Decimal(odds) <= 1):
                    errors.append(_refusal("odds_not_above_one",
                                           base + ".odds_decimal"))
                result = row.get("result", _MISSING)
                if result is _MISSING:
                    pass
                elif result is None:
                    errors.append(_refusal("forbidden_null",
                                           base + ".result"))
                elif result != "win":
                    errors.append(_refusal("hit_result_invalid",
                                           base + ".result"))

    calibration = bundle.get("calibration", _MISSING)
    if _exact_fields(calibration, CALIBRATION_FIELDS, "calibration",
                     errors):
        for key in COUNT_FIELDS:
            if key in calibration:
                _check_count(calibration[key], "calibration." + key,
                             errors)
        _check_decimal(calibration.get("claimed_confidence_pct", _MISSING),
                       "calibration.claimed_confidence_pct", errors,
                       nullable=True, pct=True)
        _check_decimal(calibration.get("hit_rate_pct", _MISSING),
                       "calibration.hit_rate_pct", errors,
                       nullable=True, pct=True)
        _check_decimal(calibration.get("mean_clv_pct", _MISSING),
                       "calibration.mean_clv_pct", errors, nullable=True)
        ci = calibration.get("hit_rate_ci", _MISSING)
        if ci is not None and ci is not _MISSING:
            if _exact_fields(ci, ("lower_pct", "upper_pct"),
                             "calibration.hit_rate_ci", errors):
                _check_decimal(ci.get("lower_pct", _MISSING),
                               "calibration.hit_rate_ci.lower_pct",
                               errors, pct=True)
                _check_decimal(ci.get("upper_pct", _MISSING),
                               "calibration.hit_rate_ci.upper_pct",
                               errors, pct=True)
        _check_string(calibration.get("claim", _MISSING), "calibration.claim",
                      errors)

    denominators = bundle.get("denominators", _MISSING)
    if _exact_fields(denominators, DENOMINATOR_KEYS, "denominators",
                     errors,
                     special={"missing": "denominator_missing",
                              "unknown": "denominator_unknown"}):
        for key in DENOMINATOR_KEYS:
            if key not in denominators:
                continue
            base = "denominators." + key
            entry = denominators[key]
            if not _exact_fields(entry, DENOMINATOR_FIELDS, base, errors):
                continue
            definition = entry.get("plain_definition", _MISSING)
            if definition is _MISSING:
                pass
            elif definition is None:
                errors.append(_refusal("forbidden_null",
                                       base + ".plain_definition"))
            elif not isinstance(definition, str):
                errors.append(_refusal("type_invalid",
                                       base + ".plain_definition"))
            elif definition == "":
                errors.append(_refusal(
                    "denominator_definition_empty",
                    base + ".plain_definition",
                    "Print one plain sentence a reader can check."))
            _check_string(entry.get("numerator_field", _MISSING),
                          base + ".numerator_field", errors)
            _check_string(entry.get("denominator_field", _MISSING),
                          base + ".denominator_field", errors)
            excludes = entry.get("excludes", _MISSING)
            if excludes is _MISSING:
                pass
            elif excludes is None:
                errors.append(_refusal("forbidden_null",
                                       base + ".excludes"))
            elif not isinstance(excludes, list) or any(
                    not isinstance(x, str) or x == "" for x in excludes):
                errors.append(_refusal("type_invalid", base + ".excludes"))
            elif not excludes:
                errors.append(_refusal(
                    "denominator_excludes_empty", base + ".excludes",
                    "Name what stays out of this denominator."))

    claims = bundle.get("claims_policy", _MISSING)
    if _exact_fields(claims, CLAIMS_FIELDS, "claims_policy", errors):
        bar = claims.get("hit_rate_bar", _MISSING)
        if _exact_fields(bar, ("scored_days_min", "resolved_per_bin_min",
                               "confidence_interval_required"),
                         "claims_policy.hit_rate_bar", errors):
            if bar.get("scored_days_min", 30) != 30:
                errors.append(_refusal(
                    "bar_value_changed",
                    "claims_policy.hit_rate_bar.scored_days_min"))
            if bar.get("resolved_per_bin_min", 300) != 300:
                errors.append(_refusal(
                    "bar_value_changed",
                    "claims_policy.hit_rate_bar.resolved_per_bin_min"))
            if bar.get("confidence_interval_required", True) is not True:
                errors.append(_refusal(
                    "bar_value_changed",
                    "claims_policy.hit_rate_bar."
                    "confidence_interval_required"))
        clv_bar = claims.get("clv_bar", _MISSING)
        if _exact_fields(clv_bar, ("coverage_min_pct",
                                   "close_source_required"),
                         "claims_policy.clv_bar", errors):
            if clv_bar.get("coverage_min_pct", "80.000000") != "80.000000":
                errors.append(_refusal(
                    "bar_value_changed",
                    "claims_policy.clv_bar.coverage_min_pct"))
            if clv_bar.get("close_source_required", True) is not True:
                errors.append(_refusal(
                    "bar_value_changed",
                    "claims_policy.clv_bar.close_source_required"))
        publishable = claims.get("publishable", _MISSING)
        if publishable is _MISSING:
            pass
        elif publishable is None:
            errors.append(_refusal("forbidden_null",
                                   "claims_policy.publishable"))
        elif not isinstance(publishable, bool):
            errors.append(_refusal("type_invalid",
                                   "claims_policy.publishable"))
        _check_string(claims.get("reason", _MISSING), "claims_policy.reason",
                      errors)
        _check_string(claims.get("close_source", _MISSING),
                      "claims_policy.close_source", errors, nullable=True)

    source = bundle.get("source", _MISSING)
    if _exact_fields(source, SOURCE_FIELDS, "source", errors):
        _check_hash(source.get("tracker_sha256"),
                    "source.tracker_sha256", errors)
        _check_hash(source.get("scores_sha256"), "source.scores_sha256",
                    errors)
        generation_ids = source.get("generation_ids", _MISSING)
        if generation_ids is _MISSING:
            pass
        elif (not isinstance(generation_ids, list) or not generation_ids
                or any(not isinstance(x, str) or x == ""
                       for x in generation_ids)
                or generation_ids != sorted(set(generation_ids))):
            errors.append(_refusal("generation_ids_invalid",
                                   "source.generation_ids"))
        owner = source.get("scoring_owner_role", _MISSING)
        evaluator = source.get("evaluator_role", _MISSING)
        _check_string(owner, "source.scoring_owner_role", errors)
        _check_string(evaluator, "source.evaluator_role", errors)
        for value, path in ((owner, "source.scoring_owner_role"),
                            (evaluator, "source.evaluator_role")):
            if isinstance(value, str) and LANE_ROLE_RE.match(value.strip()):
                errors.append(_refusal("role_not_standing", path))
        if (isinstance(owner, str) and owner
                and owner == evaluator):
            errors.append(_refusal("roles_equal", "source.evaluator_role"))
        command = source.get("producer_command", _MISSING)
        _check_string(command, "source.producer_command", errors)
        if isinstance(command, str) and command and SECRET_RE.search(
                command):
            errors.append(_refusal("producer_command_secret_shaped",
                                   "source.producer_command"))
        signing = source.get("signing", _MISSING)
        if _exact_fields(signing, SIGNING_FIELDS, "source.signing",
                         errors):
            _check_string(signing.get("owner_role", _MISSING),
                          "source.signing.owner_role", errors)
            _check_string(signing.get("evaluator_role", _MISSING),
                          "source.signing.evaluator_role", errors)
            _check_timestamp(signing.get("signed_at_wat", _MISSING),
                             "source.signing.signed_at_wat", errors)
            _check_hash(signing.get("attestation_sha256"),
                        "source.signing.attestation_sha256", errors)
    return errors


# ---------------------------------------------------------------- equations

def _field_value(bundle, path):
    node = bundle
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None, False
        node = node[part]
    return node, True


def validate_denominators(bundle):
    errors = []
    denominators = bundle["denominators"]
    for key in DENOMINATOR_KEYS:
        entry = denominators[key]
        base = "denominators." + key
        expected_num, expected_den = EXPECTED_DENOMINATOR_PATHS[key]
        for slot, expected in (("numerator_field", expected_num),
                               ("denominator_field", expected_den)):
            named = entry[slot]
            _, exists = _field_value(bundle, named)
            if not exists:
                errors.append(_refusal(
                    "denominator_field_missing", base + "." + slot,
                    "Name %s." % expected))
            elif named != expected:
                errors.append(_refusal(
                    "denominator_field_wrong", base + "." + slot,
                    "Name %s." % expected))
        missing = [x for x in REQUIRED_EXCLUDES[key]
                   if x not in entry["excludes"]]
        if missing:
            errors.append(_refusal(
                "denominator_exclusion_missing", base + ".excludes",
                "Restore the full exclusion list, naming %s."
                % ", ".join(missing)))
    return errors


def validate_equations(bundle):
    errors = []
    summary = bundle["edition"]["summary"]
    graded_sum = (summary["n_win"] + summary["n_loss"]
                  + summary["n_push"] + summary["n_half"])
    if graded_sum != summary["n_graded"]:
        errors.append(_refusal(
            "edition_equation_broken", "edition.summary.n_graded",
            "Recompute the summary from source rows."))
    if summary["n_graded"] > summary["n"]:
        errors.append(_refusal(
            "graded_above_n", "edition.summary.n_graded",
            "Recompute n and n_graded from the edition record."))
    if len(bundle["edition"]["hits"]) != summary["n_win"]:
        errors.append(_refusal(
            "hit_count_mismatch", "edition.hits",
            "Emit one hit row per win in source order."))
    c = bundle["calibration"]
    if c["wins"] + c["losses"] != c["decisive_picks"]:
        errors.append(_refusal(
            "decisive_equation_broken", "calibration.decisive_picks",
            "Recompute wins, losses, and decisive picks together."))
    if c["headline_picks"] < c["decisive_picks"]:
        errors.append(_refusal(
            "headline_below_decisive", "calibration.headline_picks",
            "Recompute headline and decisive populations."))
    if c["claimed_confidence_n"] > c["claimed_confidence_denominator"]:
        errors.append(_refusal(
            "claimed_n_above_denominator",
            "calibration.claimed_confidence_n",
            "Recompute the claimed population."))
    if c["claimed_confidence_denominator"] > c["decisive_picks"]:
        errors.append(_refusal(
            "claimed_denominator_above_decisive",
            "calibration.claimed_confidence_denominator",
            "Recompute the eligible claimed population."))
    if (c["claimed_confidence_denominator"] == 0
            and c["claimed_confidence_pct"] is not None):
        errors.append(_refusal(
            "claimed_pct_without_population",
            "calibration.claimed_confidence_pct",
            "Set the percent to null and print 0 of 0."))
    if (c["claimed_confidence_denominator"] > 0
            and c["claimed_confidence_pct"] is None):
        errors.append(_refusal(
            "claimed_pct_missing_with_population",
            "calibration.claimed_confidence_pct",
            "Emit the source percent with its count and denominator."))
    if c["per_bin_min_resolved"] > c["decisive_picks"]:
        errors.append(_refusal(
            "per_bin_above_decisive", "calibration.per_bin_min_resolved",
            "Recompute the per-bin resolved count from decisive picks."))
    if c["hit_rate_pct"] is not None and c["decisive_picks"] == 0:
        errors.append(_refusal(
            "hit_rate_without_decisive", "calibration.hit_rate_pct",
            "Set rate and interval to null and print 0 of 0."))
    elif c["hit_rate_pct"] is not None:
        if c["scored_days"] < 30:
            errors.append(_refusal(
                "hit_rate_below_bar", "calibration.hit_rate_pct",
                "Set rate and interval to null and print the bar with "
                "current counts."))
        elif c["per_bin_min_resolved"] < 300:
            errors.append(_refusal(
                "hit_rate_below_bar", "calibration.per_bin_min_resolved",
                "Wait for 300 resolved in every bin or null the rate "
                "and interval."))
        elif c["hit_rate_ci"] is None:
            errors.append(_refusal(
                "hit_rate_interval_missing", "calibration.hit_rate_ci",
                "Emit the interval or null the rate."))
        elif (c["decisive_picks"] > 0
                and c["wins"] + c["losses"] == c["decisive_picks"]):
            expected = (Decimal(c["wins"]) * 100
                        / Decimal(c["decisive_picks"])).quantize(
                            Decimal("0.000001"), rounding=ROUND_HALF_UP)
            if Decimal(c["hit_rate_pct"]) != expected:
                errors.append(_refusal(
                    "hit_rate_arithmetic_mismatch",
                    "calibration.hit_rate_pct",
                    "Recompute from wins and decisive picks with the "
                    "stated rounding."))
    if c["hit_rate_ci"] is not None:
        if c["decisive_picks"] == 0:
            errors.append(_refusal(
                "hit_rate_interval_without_decisive",
                "calibration.hit_rate_ci",
                "Set rate and interval to null and print 0 of 0."))
        lower = Decimal(c["hit_rate_ci"]["lower_pct"])
        upper = Decimal(c["hit_rate_ci"]["upper_pct"])
        if lower > upper:
            errors.append(_refusal(
                "hit_rate_interval_inverted", "calibration.hit_rate_ci",
                "Recompute the interval from the scored record."))
        elif (c["hit_rate_pct"] is not None
                and not lower <= Decimal(c["hit_rate_pct"]) <= upper):
            errors.append(_refusal(
                "hit_rate_interval_excludes_rate",
                "calibration.hit_rate_ci",
                "Recompute the interval so it contains the hit rate."))
    if c["clv_n"] > c["clv_denominator"]:
        errors.append(_refusal(
            "clv_n_above_denominator", "calibration.clv_n",
            "Recompute the closing-line population."))
    if c["mean_clv_pct"] is not None:
        coverage_above = (c["clv_denominator"] > 0
                          and c["clv_n"] * 100
                          > 80 * c["clv_denominator"])
        if not coverage_above:
            errors.append(_refusal(
                "clv_mean_at_or_below_bar", "calibration.mean_clv_pct",
                "The mean prints only above 80 percent. Set it to "
                "null at exactly 80."))
        elif bundle["claims_policy"]["close_source"] is None:
            errors.append(_refusal(
                "clv_mean_without_close_source",
                "claims_policy.close_source",
                "Name the close source or null the mean."))
    if c["target_days"] != 30:
        errors.append(_refusal(
            "target_days_mismatch", "calibration.target_days",
            "Emit target 30 under schema version 1."))
    source = bundle["source"]
    signing = source["signing"]
    if signing["owner_role"] != source["scoring_owner_role"]:
        errors.append(_refusal(
            "signing_owner_mismatch", "source.signing.owner_role",
            "Sign with the scoring owner role named in source."))
    if signing["evaluator_role"] != source["evaluator_role"]:
        errors.append(_refusal(
            "signing_evaluator_mismatch", "source.signing.evaluator_role",
            "Name the same separate evaluator role in both places."))
    if (datetime.fromisoformat(signing["signed_at_wat"])
            < datetime.fromisoformat(bundle["generated_at_wat"])):
        errors.append(_refusal(
            "signed_before_generated", "source.signing.signed_at_wat",
            "Generate first, then sign the exact bytes."))
    return errors


# ---------------------------------------------------------------- claims

def recompute_claims(bundle):
    """Return (publishable, first_unmet_bar, reason_id, claim_id)."""
    c = bundle["calibration"]
    if c["scored_days"] < 30:
        return False, "scored_days", "reason_scored_days", "claim_interim"
    if c["per_bin_min_resolved"] < 300:
        return False, "per_bin", "reason_per_bin", "claim_interim"
    if c["decisive_picks"] == 0:
        return False, "interval", "reason_interval", "claim_interim"
    if c["hit_rate_ci"] is None or c["hit_rate_pct"] is None:
        return False, "interval", "reason_interval", "claim_interim"
    coverage_above = (c["clv_denominator"] > 0
                      and c["clv_n"] * 100 > 80 * c["clv_denominator"])
    if not coverage_above or c["mean_clv_pct"] is None:
        return (False, "clv_coverage", "reason_clv_coverage",
                "claim_interim")
    if bundle["claims_policy"]["close_source"] is None:
        return False, "close_source", "reason_close_source", "claim_interim"
    return True, None, "reason_bars_pass", "claim_bars_pass"


def _validate_claims(bundle):
    errors = []
    publishable, first_unmet, _reason_id, claim_id = recompute_claims(
        bundle)
    claims = bundle["claims_policy"]
    if claims["publishable"] is not publishable:
        errors.append(_refusal(
            "publishable_mismatch", "claims_policy.publishable",
            "Recompute publishable from the bars in the fixed order."))
    if claims["reason"] != REASON_TEMPLATES[first_unmet]:
        errors.append(_refusal(
            "publishable_reason_mismatch", "claims_policy.reason",
            "Emit the exact reason template for the first unmet bar "
            "in the fixed order: scored days, per-bin resolved, "
            "interval, closing-line coverage, close source."))
    claim = bundle["calibration"]["claim"]
    if claim != CLAIM_TEMPLATES[claim_id]:
        code = "claim_template_mismatch"
        if not publishable:
            for match in re.finditer(r"proven edge|edge is established",
                                     claim, re.IGNORECASE):
                before = claim[max(0, match.start() - 24):match.start()]
                if not re.search(r"\b(no|not|never)\b[^.]*$", before,
                                 re.IGNORECASE):
                    code = "claim_above_bars"
                    break
        errors.append(_refusal(
            code, "calibration.claim",
            "Emit the exact claim template for the recomputed state."))
    return errors


def validate_bundle(raw):
    bundle, refusals = strict_load_bundle_bytes(raw)
    if refusals:
        return _result("bundle", 2, refusals=refusals)
    schema_errors = validate_schema(bundle)
    if schema_errors:
        return _result("bundle", 2, refusals=schema_errors)
    equation_errors = validate_equations(bundle)
    denominator_errors = validate_denominators(bundle)
    if equation_errors or denominator_errors:
        return _result("bundle", 2,
                       refusals=equation_errors + denominator_errors)
    claim_errors = _validate_claims(bundle)
    if claim_errors:
        return _result("bundle", 2, refusals=claim_errors)
    hash_errors = []
    if (bundle["source"]["signing"]["attestation_sha256"]
            != attestation_digest(bundle)):
        hash_errors.append(_refusal(
            "attestation_hash_mismatch",
            "source.signing.attestation_sha256",
            "Recompute under the attestation exclusion from the exact "
            "content bytes."))
    if bundle["bundle_sha256"] != bundle_digest(bundle):
        hash_errors.append(_refusal(
            "bundle_hash_mismatch", "bundle_sha256",
            "Recompute under the bundle exclusion after attestation "
            "is final."))
    if hash_errors:
        return _result("bundle", 2, refusals=hash_errors)
    publishable, _bar, _r, _c = recompute_claims(bundle)
    return _result("bundle", 0, publishable=publishable,
                   short_hash=bundle["bundle_sha256"][:12],
                   bundle=bundle,
                   limit="Hash attestation only, not cryptographic "
                         "identity proof. Synthetic or real bundle "
                         "judgement is not launch approval.")


# ---------------------------------------------------------------- publish state

def _banned_words_in(text):
    found = []
    lowered = text.lower()
    lowered = re.sub(r"latest (signable )?scored date", "scored date", lowered)
    for word in BANNED_SNAPSHOT_WORDS:
        if re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])",
                     lowered):
            found.append(word)
    return found


def _input_refusal(mode, publish_input, required):
    if not isinstance(publish_input, dict):
        return _result(mode, 2, refusals=[_refusal("missing_input",
                                                   "input")])
    missing = [key for key in required if publish_input.get(key) in
               (None, "")]
    if missing:
        return _result(mode, 2, refusals=[
            _refusal("missing_input", key) for key in missing])
    return None


# Input shape specs. A trailing question mark allows null. Refusals
# name the field path only and never echo a caller value or key.
_FETCH_SPEC = {"state": "str?", "live_record_line_present": "bool?",
               "partial_update": "bool?"}
_PUBLISH_SPEC = {
    "publish_date": "date", "publish_at_wat": "timestamp",
    "latest_signable_scored_date": "date", "surface": "str",
    "wording": "str", "hero_path": "bool?",
    "presents_as_current": "bool?", "stale_numbers_present": "bool?",
    "prints_refused_counts": "bool?",
    "wins_and_losses_together": "bool?",
    "ledger_short_hash": "str?", "fetch": ("obj?", _FETCH_SPEC),
}
_SURFACE_ENTRY_SPEC = {"name": "str?", "text": "str?",
                       "counts": "counts?", "full_hash": "str?",
                       "short_hash": "str?"}
_BYTE_ROW_SPEC = {"file": "str?", "repository_sha256": "str?",
                  "space_sha256": "str?", "public_sha256": "str?"}
_FREEZE_BRAND_SPEC = {"state": "str?", "removal_reason": "str?",
                      "address": "str?",
                      "peter_review_at_wat": "timestamp?",
                      "checked_date": "date?",
                      "destination_sha256": "str?"}
_FREEZE_SPEC = {"bundle_sha256": "str?",
                "tracker_scored_rows": "int?",
                "scored_days_definition": "str?",
                "screenshots_only": "bool?",
                "byte_identity_rows": ("list_obj?", _BYTE_ROW_SPEC),
                "brand_guide": ("obj?", _FREEZE_BRAND_SPEC)}
_SURFACE_SPEC = {
    "candidate_commit": "str", "homepage_sha256": "str",
    "latest_signable_scored_date": "date?",
    "surfaces": ("list_obj?", _SURFACE_ENTRY_SPEC),
    "freeze_record": ("obj?", _FREEZE_SPEC),
    "domain": ("obj?", {"state": "str?", "publish_blocked": "bool?",
                        "visible_claims_address": "bool?",
                        "metadata_address": "bool?"}),
    "brand_guide": ("obj?", {"anchors": "list_str?",
                             "approved_address": "str?"}),
    "preview": ("obj?", {"canonical": "str?", "og_url": "str?",
                         "robots": "str?",
                         "byte_identity_claim": "bool?",
                         "separate_hash": "bool?"}),
    "rendered": ("obj?", {"candidate_commit": "str?",
                          "homepage_sha256": "str?",
                          "phone_visible": "list_str?",
                          "desktop_accessible": "list_str?",
                          "structured_data": "list_str?",
                          "script_strings": "list_str?"}),
    "source_scan": ("obj?", {"beta_labels": "list_str?",
                             "beta_word_count": "int?"}),
    "conversion": ("obj?", {"text": "str?",
                            "live_routes_proven_claimed": "int?",
                            "public_proven_routes": "int?"}),
    "claims_source": "str?", "claims_text": "str?",
    "calibration_projection_same_hash": "bool?",
    "ticker": ("obj?", {"text": "str?", "aria_label": "str?",
                        "wins_and_losses_together": "bool?",
                        "rendered": "bool?"}),
}


def _shape_errors(value, spec, path):
    errors = []
    if isinstance(spec, tuple):
        kind, sub = spec
        if value is None and kind.endswith("?"):
            return errors
        if kind.startswith("obj"):
            if not isinstance(value, dict):
                return [_refusal("input_type_invalid", path)]
            for key in value:
                if key not in sub:
                    errors.append(_refusal("input_unknown_field", path))
                else:
                    errors += _shape_errors(
                        value[key], sub[key], path + "." + key
                        if path != "input" else key)
            return errors
        if kind.startswith("list_obj"):
            if not isinstance(value, list):
                return [_refusal("input_type_invalid", path)]
            for index, item in enumerate(value):
                errors += _shape_errors(
                    item, ("obj", sub), "%s[%d]" % (path, index))
            return errors
    nullable = spec.endswith("?")
    kind = spec.rstrip("?")
    if value is None:
        if nullable:
            return errors
        return [_refusal("input_type_invalid", path)]
    if kind == "str":
        ok = isinstance(value, str)
    elif kind == "bool":
        ok = isinstance(value, bool)
    elif kind == "int":
        ok = _is_int(value)
    elif kind == "date":
        if not isinstance(value, str) or not DATE_RE.match(value):
            return [_refusal("input_date_invalid", path)]
        try:
            date.fromisoformat(value)
        except ValueError:
            return [_refusal("input_date_invalid", path)]
        return errors
    elif kind == "timestamp":
        if not isinstance(value, str) or not TIMESTAMP_RE.match(value):
            return [_refusal("input_date_invalid", path)]
        try:
            datetime.fromisoformat(value)
        except ValueError:
            return [_refusal("input_date_invalid", path)]
        return errors
    elif kind == "list_str":
        if not isinstance(value, list):
            return [_refusal("input_type_invalid", path)]
        for index, item in enumerate(value):
            if not isinstance(item, str):
                errors.append(_refusal(
                    "input_type_invalid", "%s[%d]" % (path, index)))
        return errors
    elif kind == "counts":
        if not isinstance(value, dict):
            return [_refusal("input_type_invalid", path)]
        if any(not _is_int(v) for v in value.values()):
            return [_refusal("input_type_invalid", path)]
        return errors
    else:
        ok = False
    if not ok:
        errors.append(_refusal("input_type_invalid", path))
    return errors


def _input_shape_refusal(mode, value, spec):
    if not isinstance(value, dict):
        return None
    errors = _shape_errors(value, ("obj", spec), "input")
    if errors:
        return _result(mode, 2, refusals=errors)
    return None


def validate_publish_state(bundle_result, publish_input):
    refused = _input_shape_refusal("publish-state", publish_input,
                                   _PUBLISH_SPEC)
    if refused:
        return refused
    refused = _input_refusal(
        "publish-state", publish_input,
        ("publish_date", "publish_at_wat",
         "latest_signable_scored_date", "surface", "wording"))
    if refused:
        return refused
    findings = []
    refusals = list(bundle_result.get("refusals", []))
    bundle = bundle_result.get("_bundle")
    wording = publish_input["wording"]
    # Fixed label, so a caller surface name never echoes.
    surface = "surface"
    if bundle is None:
        if publish_input.get("stale_numbers_present"):
            findings.append(_finding(
                "stale_number_without_bundle", surface,
                "Restore a signed bundle and regenerate surfaces, or "
                "remove scored numbers from the homepage."))
        if publish_input.get("prints_refused_counts"):
            findings.append(_finding(
                "refused_bundle_printed", surface,
                "Print nothing from the refused bundle. Repair by a "
                "new signed bundle."))
        return _result("publish-state", 2, refusals=refusals,
                       findings=findings)
    publish_date = date.fromisoformat(publish_input["publish_date"])
    edition_date = date.fromisoformat(bundle["edition"]["date"])
    latest_scored = date.fromisoformat(bundle["latest_scored_date"])
    latest_signable = date.fromisoformat(
        publish_input["latest_signable_scored_date"])
    dated_snapshot = latest_scored < latest_signable
    banned = _banned_words_in(wording)
    if publish_input.get("hero_path") and dated_snapshot:
        for word in banned:
            findings.append(_finding(
                "dated_snapshot_word_banned", surface,
                "Date the number and remove the hero claim, or land a "
                "current bundle.", line=word))
    else:
        if "yesterday" in banned and edition_date != (
                publish_date - timedelta(days=1)):
            findings.append(_finding(
                "yesterday_wording_false", surface,
                "Use the dated template, or remove the ticker until a "
                "fresh bundle lands."))
        if "today" in banned and edition_date != publish_date:
            findings.append(_finding(
                "today_wording_false", surface,
                "Print the edition date. Generated today does not make "
                "the scored date today."))
        if (re.search(r"latest scored edition", wording, re.IGNORECASE)
                and edition_date != latest_scored):
            findings.append(_finding(
                "latest_edition_wording_false", surface,
                "Say dated edition with the date, wins and losses "
                "together."))
    if publish_input.get("presents_as_current") and dated_snapshot:
        findings.append(_finding(
            "bundle_not_current", surface,
            "Sign the newer record or keep this bundle as a dated "
            "ledger archive outside the hero path."))
    fetch = publish_input.get("fetch") or {}
    if (fetch.get("state") == "failed"
            and not fetch.get("live_record_line_present")):
        findings.append(_finding(
            "fetch_failure_line_missing", surface,
            "Keep the dated fallback exactly as frozen and show the "
            "plain live record line."))
    if fetch.get("state") == "hash_mismatch" and fetch.get(
            "partial_update"):
        findings.append(_finding(
            "fetch_partial_update", surface,
            "Treat hash mismatch as fetch failure for wording, show "
            "the plain line, update nothing, and repair the served "
            "bundle before freeze."))
    ledger_hash = publish_input.get("ledger_short_hash")
    if ledger_hash and ledger_hash != bundle["bundle_sha256"][:12]:
        findings.append(_finding(
            "surface_bundle_hash_mismatch", surface,
            "Regenerate ledger and ticker from the same bundle bytes."))
    if (publish_input.get("wins_and_losses_together") is False
            and re.search(r"\b(won|hits?)\b", wording, re.IGNORECASE)):
        findings.append(_finding(
            "wins_without_losses", surface,
            "Print wins and losses together with push and graded "
            "counts."))
    publishable, _bar, _r, _c = recompute_claims(bundle)
    return _result("publish-state", 1 if findings else 0,
                   findings=findings, publishable=publishable,
                   short_hash=bundle["bundle_sha256"][:12],
                   bundle=bundle,
                   limit="Publish-state pass covers date wording only, "
                         "never launch approval.")


# ---------------------------------------------------------------- surface freeze

def validate_surface_freeze(bundle_result, surface_input):
    refused = _input_shape_refusal("surface-freeze", surface_input,
                                   _SURFACE_SPEC)
    if refused:
        return refused
    refused = _input_refusal("surface-freeze", surface_input,
                             ("candidate_commit", "homepage_sha256"))
    if refused:
        return refused
    bundle = bundle_result.get("_bundle")
    if bundle is None:
        return _result("surface-freeze", 2,
                       refusals=list(bundle_result.get("refusals", [])))
    findings = []
    c = bundle["calibration"]
    latest_signable = surface_input.get("latest_signable_scored_date")
    dated_snapshot = not recompute_claims(bundle)[0] or (
        latest_signable
        and bundle["latest_scored_date"] < latest_signable)
    surfaces = surface_input.get("surfaces") or []

    short_hashes = {}
    for index, entry in enumerate(surfaces):
        # Fixed label, so a caller surface name never echoes.
        name = "surfaces[%d]" % index
        text = entry.get("text") or ""
        if dated_snapshot and text:
            for word in _banned_words_in(text):
                findings.append(_finding(
                    "dated_snapshot_word_banned", name,
                    "Use the dated snapshot sentence with the edition "
                    "date.", line=word))
        for path, printed in (entry.get("counts") or {}).items():
            actual, exists = _field_value(bundle, path)
            if not exists or printed != actual:
                findings.append(_finding(
                    "surface_count_mismatch", name,
                    "Regenerate the surface from the bundle. Hand "
                    "edited numbers never repair drift.",
                    field=name + ".counts"))
        if entry.get("full_hash") and entry["full_hash"] != bundle[
                "bundle_sha256"]:
            findings.append(_finding(
                "surface_bundle_hash_mismatch", name,
                "Regenerate the surface from the bundle bytes."))
        if entry.get("short_hash"):
            short_hashes[name] = entry["short_hash"]
        if text and c["claimed_confidence_denominator"] != c[
                "decisive_picks"] and re.search(
                r"\ball\b[^.]*\bdecisive picks\b", text, re.IGNORECASE):
            findings.append(_finding(
                "claimed_denominator_wording_mismatch", name,
                "Print the eligible decisive population counts, or "
                "correct the bundle population from source evidence."))
        if (text and c["clv_denominator"] == 0
                and re.search(r"coverage\s+\d+(\.\d+)?\s*(percent|%)",
                              text, re.IGNORECASE)):
            findings.append(_finding(
                "clv_coverage_percent_without_denominator", name,
                "Print 0 of 0 and no coverage percent."))

    if len(set(short_hashes.values())) > 1:
        findings.append(_finding(
            "surface_bundle_hash_disagreement", "surfaces",
            "Regenerate both surfaces from the same bundle bytes."))
    elif short_hashes:
        name, value = next(iter(short_hashes.items()))
        if value != bundle["bundle_sha256"][:12]:
            findings.append(_finding(
                "surface_bundle_hash_mismatch", name,
                "Regenerate the fallback from the bundle. Do not hand "
                "edit the hash."))

    ticker = surface_input.get("ticker") or {}
    if ticker.get("rendered") and ticker.get(
            "wins_and_losses_together") is False and re.search(
            r"\b(won|hits?)\b",
            (ticker.get("text") or "") + " "
            + (ticker.get("aria_label") or ""), re.IGNORECASE):
        findings.append(_finding(
            "wins_without_losses", "hitsBar aria-label and lead",
            "Print wins and losses together with push and graded "
            "counts."))

    freeze = surface_input.get("freeze_record") or {}
    if freeze.get("bundle_sha256") and freeze["bundle_sha256"] != bundle[
            "bundle_sha256"]:
        findings.append(_finding(
            "freeze_bundle_hash_mismatch",
            "freeze record bundle hash field",
            "Rewrite the freeze record from the exact candidate bytes "
            "and refreeze."))
    tracker_rows = freeze.get("tracker_scored_rows")
    if (tracker_rows is not None and tracker_rows != c["scored_days"]
            and not freeze.get("scored_days_definition")):
        findings.append(_finding(
            "scored_days_definition_unexplained",
            "calibration.scored_days and source.tracker_sha256",
            "Print both counts with the separating definition in "
            "reason and ledger, or correct the bundle from the "
            "tracker.", field="calibration.scored_days"))
    rows = freeze.get("byte_identity_rows")
    if freeze.get("screenshots_only") or (rows is not None and any(
            not row.get("repository_sha256")
            or not row.get("space_sha256")
            or not row.get("public_sha256") for row in rows)):
        findings.append(_finding(
            "byte_identity_evidence_missing",
            "freeze record publish file rows",
            "Record byte count and sha256 of repository, Space, and "
            "public body bytes per file. Screenshots prove no byte "
            "claim."))
    elif rows:
        for row in rows:
            hashes = {row["repository_sha256"], row["space_sha256"],
                      row["public_sha256"]}
            if len(hashes) > 1:
                differing = ("Space" if row["space_sha256"]
                             != row["repository_sha256"] else "public")
                findings.append(_finding(
                    "byte_identity_mismatch",
                    "byte identity %s row" % differing,
                    "Deploy repository bytes to Space and public link, "
                    "then refetch body bytes for every publish file."))

    claims_source = surface_input.get("claims_source") or ""
    if "calibration.json" in claims_source and not surface_input.get(
            "calibration_projection_same_hash"):
        findings.append(_finding(
            "claims_source_stale", "claims-policy evidence row",
            "Use the bundle evidence text, or make calibration.json a "
            "generated projection carrying the same bundle hash and "
            "name that projection truthfully."))
    claims_text = surface_input.get("claims_text") or ""
    if re.search(r"cryptographic signature|proving signer identity",
                 claims_text, re.IGNORECASE):
        findings.append(_finding(
            "hash_attestation_overclaimed", "claims-policy evidence row",
            "State the honest limit: hash attestation only, signer "
            "identity from commit, review record, and freeze record "
            "roles."))

    preview = surface_input.get("preview")
    domain = surface_input.get("domain") or {}
    if preview:
        canonical = preview.get("canonical") or ""
        og_url = preview.get("og_url") or ""
        if domain.get("state") == "planned_not_bought" and (
                "usedefter.app" in canonical or "usedefter.app" in og_url):
            findings.append(_finding(
                "preview_domain_state_mixed", "preview head canonical",
                "Remove canonical and og:url from the preview, or keep "
                "the candidate repository only and publish blocked."))
        if preview.get("robots") != "noindex,nofollow":
            findings.append(_finding(
                "preview_indexing_open", "preview head robots",
                "Set noindex,nofollow on the separate preview hash."))
        if preview.get("byte_identity_claim"):
            findings.append(_finding(
                "preview_byte_identity_claim_false",
                "preview claim line",
                "Call it a separate preview hash. Launch eye check "
                "stays on the launch candidate."))
    if (domain.get("state") == "planned_not_bought"
            and domain.get("visible_claims_address")):
        findings.append(_finding(
            "unbought_domain_visible_claim", "homepage visible line",
            "Remove the visible promise. Metadata may stay only in "
            "the publish blocked repository candidate."))

    brand = surface_input.get("brand_guide") or {}
    anchors = brand.get("anchors") or []
    approved = brand.get("approved_address")
    if len(anchors) > 1:
        findings.append(_finding(
            "brand_guide_count_wrong", "footer",
            "Keep exactly one in published state, or zero in removed "
            "state.", count=len(anchors)))
    else:
        for href in anchors:
            if "goat-brand-guide" in href:
                findings.append(_finding(
                    "brand_guide_old_destination",
                    "footer Brand Guide anchor",
                    "Remove the anchor, or replace href only after "
                    "Peter reviews, publishes, and names the Defter "
                    "guide address."))
            elif (href.startswith("#") or "example.com" in href
                  or "placeholder" in href.lower()
                  or "localhost" in href):
                findings.append(_finding(
                    "brand_guide_placeholder",
                    "footer Brand Guide anchor",
                    "Remove the anchor until a published approved "
                    "address exists."))
            elif approved and href != approved:
                findings.append(_finding(
                    "brand_guide_address_unapproved",
                    "footer Brand Guide anchor",
                    "Use only the address Peter named after review and "
                    "publish, or remove the anchor."))

    rendered = surface_input.get("rendered") or {}
    if rendered and (rendered.get("candidate_commit")
                     != surface_input["candidate_commit"]
                     or rendered.get("homepage_sha256")
                     != surface_input["homepage_sha256"]):
        findings.append(_finding(
            "stale_rendered_evidence", "rendered artefacts",
            "Recapture rendered artefacts from the exact candidate "
            "commit and homepage hash."))
    else:
        for key, label in (
                ("phone_visible", "phone visible text artefact"),
                ("desktop_accessible", "desktop accessible names artefact"),
                ("structured_data", "structured data artefact"),
                ("script_strings", "script strings artefact")):
            for line in rendered.get(key) or []:
                if re.search(r"\bbeta\b", line, re.IGNORECASE):
                    findings.append(_finding(
                        "beta_word_rendered", label,
                        "Remove beta wording from final launch copy "
                        "and recapture from the new candidate hash."))
    source_scan = surface_input.get("source_scan") or {}
    if source_scan.get("beta_labels") or source_scan.get(
            "beta_word_count"):
        findings.append(_finding(
            "beta_code_label_remaining", "index.html source scan",
            "Rename beta code labels in CSS and markup.",
            count=len(source_scan.get("beta_labels") or [])))

    conversion = surface_input.get("conversion") or {}
    text = conversion.get("text") or ""
    banned_forms = (
        r"betway works by link", r"best price", r"convert to all",
        r"20\+\s*bookies")
    for form in banned_forms:
        if re.search(form, text, re.IGNORECASE):
            findings.append(_finding(
                "conversion_wording_above_proof", "public conversion line",
                "Restore six local shape targets, Betway refused, no "
                "Betway link, zero live routes proven."))
            break
    if conversion.get("live_routes_proven_claimed") != conversion.get(
            "public_proven_routes"):
        findings.append(_finding(
            "conversion_live_count_mismatch",
            "public conversion line and route record",
            "Print zero live routes proven until route proof and "
            "Peter wording approval pass.",
            field="conversion.live_routes_proven_claimed"))

    publishable, _bar, _r, _c = recompute_claims(bundle)
    return _result("surface-freeze", 1 if findings else 0,
                   findings=findings, publishable=publishable,
                   short_hash=bundle["bundle_sha256"][:12],
                   bundle=bundle,
                   limit="Surface pass covers the named candidate "
                         "surfaces only, never launch approval.")


# ---------------------------------------------------------------- render/wrapper

def render_result(result):
    public = {key: value for key, value in result.items()
              if not key.startswith("_")}
    return json.dumps(public, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def _read_bounded_bytes(path):
    with Path(path).open("rb") as handle:
        return handle.read(MAX_INPUT_BYTES + 1)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Judge a scored record bundle. Writes nothing.")
    parser.add_argument("mode",
                        choices=("bundle", "publish-state",
                                 "surface-freeze"))
    parser.add_argument("--bundle", required=True,
                        help="path to scored-record.json bytes")
    parser.add_argument("--input",
                        help="path to publish-state or surface-freeze "
                             "JSON input")
    args = parser.parse_args(argv)
    bundle_path = Path(args.bundle)
    if not bundle_path.is_file():
        result = _result(args.mode, 2, refusals=[_refusal(
            "bundle_missing", "app/web-home/scored-record.json")])
        if args.mode == "bundle" or not args.input:
            print(render_result(result))
            return 2
        bundle_result = result
    else:
        bundle_result = validate_bundle(_read_bounded_bytes(bundle_path))
        if args.mode == "bundle":
            print(render_result(bundle_result))
            return bundle_result["exit"]
    if not args.input or not Path(args.input).is_file():
        result = _result(args.mode, 2, refusals=[_refusal(
            "missing_input", "input")])
        print(render_result(result))
        return 2
    parsed, refusals = strict_load_bundle_bytes(
        _read_bounded_bytes(args.input))
    if refusals:
        result = _result(args.mode, 2, refusals=[
            _refusal("input_invalid", "input")])
        print(render_result(result))
        return 2
    if args.mode == "publish-state":
        result = validate_publish_state(bundle_result, parsed)
    else:
        result = validate_surface_freeze(bundle_result, parsed)
    print(render_result(result))
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
