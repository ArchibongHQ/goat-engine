"""Ledger denominator evaluator, coordinator proof tool, lane843.

Judges one synthetic ledger-denominator record, schema
ledger-denominator-record-1, by recomputing every denominator from
the rows and trusting no stated count, status, label, or mean.
Ledger rows carry the scoring ledger shape: p_ship is the signed
claimed fraction where present and valid on exact identity,
otherwise null with status and reason; scale, basis, and source
labels equal the signed object; claimed_row_version 1 rows are the
only pooled rows and legacy rows are excluded by count with scale
and source null, never pooled and never converted by magnitude.
Raw q is 1 over the taken odds, labelled raw implied not
de-vigged, and never substitutes for the claim.

Decisive won and lost rows form the claimed denominator; push,
void, half, and pending rows are excluded from claimed and market
counts alike. Present plus missing plus invalid equals the claimed
denominator. Market valid plus missing plus invalid equals claimed
present, where only a finite taken price strictly above 1, boolean
excluded, is valid, absent or null is missing, and everything else
stated is invalid by name, never coerced and never raised. The
headline is complete only when claimed and market denominators are
both complete over a non-empty denominator; otherwise headline
values print null and the present and valid-price subset may print
only as a labelled diagnostic beside its own count. Duplicate
decisive identity stops the headline and the subset mean. A stale
reason from the closed pair, and any corrupt stale value including
falsy shapes, wins over a claim object standing beside it; the raw
stale value never echoes.

Settlement and closing denominators recompute from journal reload
occurrences. Canonical identity duplicates collapse by count;
conflicting duplicates are findings, never silently merged.
Settlement hit rate is won over won plus lost, void is not
pending, and an empty decisive denominator is not applicable,
never zero. Closing value is ln of booked odds times closing
fair, booked price exact with built price beside it and never
substituted; closing occurrence identity carries a standing
specifier string with or without a capture, refusing by name
otherwise, matching settlement. Capture must be at or before
kickoff from one
snapshot with full outcomes, no late backfill, three outcomes
de-vigged by Shin and any other complete outcome set by power,
incomplete outcomes never renormalised. The eight-field closing
stamp must equal the occurrence it stamps. A zero closing
denominator is not applicable with no mean; zero consumed is not
proven; above zero consumed prints the subset mean with its
denominator and coverage and no threshold is invented.

This tool is outside the gate manifest. No pipeline, booker,
watcher, census, release gate, scoring, or delivery path calls it.
The pure core opens no file and reads no clock, environment,
network, or subprocess. Only the wrapper reads the one named input
path and writes the one named output path, and it refuses any
path whose segments, or whose resolved target segments, name a
tracker. Duplicate JSON keys refuse in the wrapper parse, and
unknown fields refuse on the record, calibration block,
settlement and closing blocks, and stated summaries: the schema
is closed there, while a missing field is judged by the specific
count, status, or value check that owns it. Synthetic records
only: a record that does not
declare itself synthetic is refused, so no real ledger is graded
here and no tracker is written. Exit 2 is refusal with no verdict,
exit 1 is findings, exit 0 is a clean synthetic record. No exit
code closes Issue 7, writes a tracker, grades a board, or lifts a
halt, and every result carries those grants fixed false.

Claimed validation semantics are restated here so this proof
tool stays standalone outside the gate manifest. At the
position 9 landing the restatement was rechecked against the
shipped claimed_probability.py validator: schema, scale,
source semantics, required fields, optional fields, and bases
all matched exactly.
"""

import hashlib
import json
import math
import re
import sys
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

SCHEMA_VERSION = "ledger-denominator-record-1"
EVALUATOR_FILE_PATH = "files/ledger_denominator_evaluator.py"
CLAIMED_SCHEMA_VERSION = "claimed_probability_v1"
CLAIMED_SCALE = "fraction_0_to_1"
Q_DEFINITION = "raw_implied_not_devigged"
STALE_REASONS = frozenset({
    "identity_changed_after_signing",
    "chosen_engine_changed_after_signing",
})
SOURCE_SEMANTICS = {
    "verdict": {"engine_claim": True,
                "basis": "unconditional_win_probability",
                "basis_evidence":
                    "arbiter_core_claimed_unconditional_win"},
    "oracle_p_stats": {"engine_claim": True,
                       "basis": "unconditional_win_probability",
                       "basis_evidence":
                           "arbiter_core_claimed_unconditional_win"},
    "bucket_fair_fallback_named": {
        "engine_claim": False, "basis": "unknown",
        "basis_evidence": "market_fair_price_not_engine_claim"},
    "pivot_leg_fair_price": {
        "engine_claim": False, "basis": "unknown",
        "basis_evidence": "market_fair_price_not_engine_claim"},
}
CLAIMED_REQUIRED_FIELDS = frozenset({
    "schema_version", "probability_fraction", "confidence_pct",
    "scale", "basis", "basis_evidence", "calibration_status",
    "chosen_engine", "event_id", "market", "specifier", "outcome",
    "board_date", "generation_id", "generation_binding_limit",
    "signed_at_wat", "source_card_field", "probability_source",
    "claimed_probability_sha256",
})
CLAIMED_OPTIONAL_FIELDS = frozenset({
    "push_probability_fraction", "odds_snapshot_id",
    "source_artefact_sha256",
})
CLAIMED_BASES = frozenset({
    "unconditional_win_probability",
    "value_probability_including_half_push", "unknown"})
STAMP_FIELDS = (
    "event_id", "market", "specifier", "outcome", "booked_odds",
    "closing_snapshot_id", "captured_at", "method")
SETTLEMENT_RESULTS = ("won", "lost", "void", "pending",
                      "not_gradeable", "blocked")
SLIP_STATES = ("settled_won", "settled_void", "settled_lost",
               "decided_lost", "incomplete", "pending", "blocked")
HEADLINE_KEYS = ("brier_oracle", "brier_market", "brier_skill",
                 "logloss_oracle", "logloss_market", "logloss_skill")
SUBSET_MEAN_KEYS = ("brier_present_subset_mean",
                    "logloss_present_subset_mean",
                    "brier_market_present_subset_mean")
RECORD_KEYS = frozenset({
    "schema_version", "synthetic", "ledger_rows",
    "calibration_block", "settlement", "closing"})
CALIBRATION_KEYS = frozenset({
    "n", "claimed_denominator", "claimed_present",
    "claimed_missing", "claimed_invalid", "claimed_excluded",
    "claimed_conflict_count", "claimed_status",
    "market_denominator", "market_valid", "market_missing",
    "market_invalid", "market_status", "market_reason",
    "brier_status", "log_loss_status", "present_subset_n",
    "present_subset_label",
} | set(HEADLINE_KEYS) | set(SUBSET_MEAN_KEYS))
SETTLEMENT_KEYS = frozenset({
    "journal_occurrences", "slips", "stated"})
SETTLEMENT_STATED_KEYS = frozenset({
    "occurrences", "canonical_unique", "duplicate_collapsed",
    "unresolved_due", "hit_rate", "hit_status", "slips_total",
} | set(SETTLEMENT_RESULTS)
    | {"slips_" + state for state in SLIP_STATES})
CLOSING_KEYS = frozenset({"journal_occurrences", "stated"})
CLOSING_STATED_KEYS = frozenset({
    "booked_occurrences", "canonical_unique",
    "duplicate_collapsed", "unresolved_due", "denominator",
    "consumed", "subset_n", "coverage", "mean_value_log",
    "mean_status"})

MUTATION_REGISTRY = [
    {"id": "LD01", "code": "legacy_label_present",
     "name": "legacy row carries a pooled scale or source label"},
    {"id": "LD02", "code": "claimed_stamp_mismatch",
     "name": "row denominator stamp differs from recomputed counts"},
    {"id": "LD03", "code": "duplicate_identity",
     "name": "duplicate decisive identity stops the headline"},
    {"id": "LD04", "code": "claimed_status_mismatch",
     "name": "stated claimed status differs from recomputed state"},
    {"id": "LD05", "code": "claimed_reason_mismatch",
     "name": "stated claimed reason differs from recomputed reason"},
    {"id": "LD06", "code": "p_ship_mismatch",
     "name": "p_ship is not the signed fraction or not null"},
    {"id": "LD07", "code": "claimed_label_mismatch",
     "name": "scale basis source hash or fraction label differs "
             "from the signed object"},
    {"id": "LD08", "code": "stale_claim_coherence",
     "name": "stale value beside a travelling claim or metadata"},
    {"id": "LD09", "code": "q_mismatch",
     "name": "raw q is not 1 over a valid taken price or not null"},
    {"id": "LD10", "code": "q_definition_mismatch",
     "name": "q definition is not raw implied not de-vigged"},
    {"id": "LD11", "code": "market_count_mismatch",
     "name": "market valid missing invalid counts differ"},
    {"id": "LD12", "code": "market_status_mismatch",
     "name": "market status or reason differs from recomputed"},
    {"id": "LD13", "code": "headline_status_mismatch",
     "name": "outer headline status differs from recomputed"},
    {"id": "LD14", "code": "headline_value_mismatch",
     "name": "complete headline value differs from recomputed"},
    {"id": "LD15", "code": "headline_not_null",
     "name": "non-complete headline value prints instead of null"},
    {"id": "LD16", "code": "subset_mismatch",
     "name": "subset count or subset mean differs from recomputed"},
    {"id": "LD17", "code": "subset_label_mismatch",
     "name": "subset label does not name the nulled state"},
    {"id": "LD18", "code": "conflict_count_mismatch",
     "name": "verdict conflict count differs, above 0.05 points"},
    {"id": "LD19", "code": "denominator_equation_mismatch",
     "name": "claimed counts break the denominator equation"},
    {"id": "LD20", "code": "settlement_count_mismatch",
     "name": "settlement occurrence counts differ from journal"},
    {"id": "LD21", "code": "settlement_duplicate_conflict",
     "name": "canonical duplicate occurrences conflict on result"},
    {"id": "LD22", "code": "hit_rate_mismatch",
     "name": "hit rate or hit status differs from recomputed"},
    {"id": "LD23", "code": "slip_count_mismatch",
     "name": "slip state counts differ from recomputed"},
    {"id": "LD24", "code": "closing_count_mismatch",
     "name": "closing denominator counts differ from journal"},
    {"id": "LD25", "code": "closing_duplicate_conflict",
     "name": "canonical duplicate occurrences conflict on price "
             "or snapshot"},
    {"id": "LD26", "code": "closing_consumed_unlawful",
     "name": "consumed closing is late, incomplete, wrong method, "
             "or otherwise unlawful"},
    {"id": "LD27", "code": "closing_stamp_mismatch",
     "name": "eight-field closing stamp differs from occurrence"},
    {"id": "LD28", "code": "closing_value_mismatch",
     "name": "closing fair or value differs from de-vig recompute"},
    {"id": "LD29", "code": "closing_mean_mismatch",
     "name": "closing mean or mean status differs from recomputed"},
    {"id": "LD30", "code": "coverage_mismatch",
     "name": "closing coverage differs from consumed over "
             "denominator"},
]

LIMITS = [
    "Synthetic records only. A clean verdict proves the stated "
    "denominators cohere on these bytes, not that any real board "
    "was scored, graded, or delivered.",
    "Claimed validation semantics are restated from the claimed "
    "design on a base without the claimed module; restack must "
    "recheck the restatement against the shipped validator.",
    "Basis proof rests on source semantics, carried. Bytes cannot "
    "prove a probability source meant what its semantics row says.",
    "Closing fair recompute proves the stated outcomes de-vig to "
    "the stated fair by the named method, not that the snapshot "
    "was the real closing market.",
    "No threshold is invented for consumed closing rows or "
    "decisive counts; coverage and denominator print beside "
    "every subset mean for the reader to judge.",
    "The closing schema carries no expected outcome set, so an "
    "omitted third outcome cannot be detected from these bytes; "
    "a stated two-outcome set judges as a complete power market. "
    "Completeness against the real market is not proven here.",
    "Settlement result counts and hit rate count journal reload "
    "occurrences by design, beside booked unique for closing; a "
    "collapsed duplicate still counts in won or lost. Read "
    "canonical_unique for the unique count, never collapse as "
    "canonical result counts.",
    "A closing duplicate with no capture beside a consumed "
    "lawful duplicate judges clean in either order: journal "
    "reload progression, one capture arriving later, and the "
    "mean value is the consumed payload either way.",
    "Tracker refusal is path and resolved-target based, not "
    "inode based: a hard link under a plain name to a tracker "
    "file is not detected. The synthetic-only gate bounds the "
    "harm; no real ledger is graded here.",
]

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_TOL = 2e-6


class RefusalError(Exception):
    """Judgement refused: no verdict is derived from this record."""

    def __init__(self, errors):
        super().__init__("; ".join(
            "%s at %s" % (e["code"], e["field_path"]) for e in errors))
        self.errors = errors


def _error(code, field_path, message):
    return {"code": code, "field_path": field_path,
            "message": message}


_MAX_MAGNITUDE = 10 ** 18


def _is_number(value):
    # Magnitude bounds before any float conversion, so a huge
    # integer reads not-a-number by name instead of raising
    # OverflowError inside the finite check.
    if isinstance(value, bool) \
            or not isinstance(value, (int, float)):
        return False
    if isinstance(value, int):
        return abs(value) <= _MAX_MAGNITUDE
    return math.isfinite(value)


def _count_eq(stated, expected):
    """Exact integer count: boolean is never a count and a float
    never equals a count by value."""
    return type(stated) is int and stated == expected


def _refuse_extra(record, allowed, path):
    extra = [key for key in record if key not in allowed]
    if extra:
        raise RefusalError([_error(
            "record_schema_invalid", path,
            "unknown field outside the closed schema; extra "
            "fields refuse and are never judged clean")])


def _identity_fields_valid(occ):
    """Occurrence identity fields are strings before any hash,
    set, or dictionary membership touches them. Specifier must
    stand and may be the empty string, as claimed identity
    allows; event, market, and outcome are non-empty."""
    if not isinstance(occ, dict) or "specifier" not in occ:
        return False
    event_id = occ.get("event_id", occ.get("eventId"))
    return (isinstance(event_id, str) and bool(event_id)
            and isinstance(occ.get("market"), str)
            and bool(occ.get("market"))
            and isinstance(occ.get("specifier"), str)
            and isinstance(occ.get("outcome"), str)
            and bool(occ.get("outcome")))


def _close(stated, recomputed, tol=_TOL):
    return (_is_number(stated) and recomputed is not None
            and abs(float(stated) - float(recomputed)) <= tol)


def _nonempty_text(value):
    return isinstance(value, str) and bool(value.strip())


def _valid_board_date(value):
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return parsed.strftime("%Y-%m-%d") == value


def _valid_signed_at(value):
    if not isinstance(value, str) or not value.endswith("+01:00"):
        return False
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%S+01:00")
    except ValueError:
        return False
    return parsed.strftime("%Y-%m-%dT%H:%M:%S+01:00") == value


def _identity_key(record):
    """Exact identity tuple; specifier presence is part of it."""
    event_id = record.get("event_id", record.get("eventId"))
    market = record.get("market", record.get("market_name"))
    if "specifier" not in record:
        raise ValueError("claimed_probability_specifier_missing")
    specifier = record.get("specifier")
    if specifier is None:
        raise ValueError("claimed_probability_specifier_null")
    outcome = record.get("outcome")
    for name, value in (("event_id", event_id), ("market", market),
                        ("specifier", specifier),
                        ("outcome", outcome)):
        if not isinstance(value, str) or (name != "specifier"
                                          and not value):
            raise ValueError(
                "claimed_probability_identity_%s_invalid" % name)
    return (event_id, market, specifier, outcome)


def _claimed_hash(obj):
    body = {k: v for k, v in obj.items()
            if k != "claimed_probability_sha256"}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _validate_claimed(obj, identity, chosen_engine):
    """Restated claimed validation: (status, reason), never trusted
    from a copied label. Mirrors the claimed design semantics."""
    if obj is None:
        return ("missing", "claimed_probability_absent")
    if not isinstance(obj, dict):
        return ("invalid", "claimed_probability_not_a_record")
    keys = set(obj)
    if keys - CLAIMED_REQUIRED_FIELDS - CLAIMED_OPTIONAL_FIELDS:
        return ("invalid", "claimed_probability_unknown_field")
    if CLAIMED_REQUIRED_FIELDS - keys:
        return ("invalid", "claimed_probability_missing_field")
    if obj.get("schema_version") != CLAIMED_SCHEMA_VERSION:
        return ("invalid", "claimed_probability_schema_invalid")
    fraction = obj.get("probability_fraction")
    if not _is_number(fraction) \
            or not 0.0 <= float(fraction) <= 1.0:
        return ("invalid", "claimed_probability_fraction_invalid")
    pct = obj.get("confidence_pct")
    if not _is_number(pct) \
            or abs(float(pct) - float(fraction) * 100.0) > 0.0001:
        return ("invalid", "claimed_probability_percent_mismatch")
    if obj.get("scale") != CLAIMED_SCALE:
        return ("invalid", "claimed_probability_scale_invalid")
    if not isinstance(obj.get("basis"), str) \
            or obj.get("basis") not in CLAIMED_BASES:
        return ("invalid", "claimed_probability_basis_invalid")
    if obj.get("calibration_status") != "interim_unfitted":
        return ("invalid", "claimed_probability_calibration_invalid")
    if obj.get("chosen_engine") not in ("goat", "oracle"):
        return ("invalid", "claimed_probability_engine_invalid")
    if not _valid_board_date(obj.get("board_date")):
        return ("invalid", "claimed_probability_board_date_invalid")
    if (obj.get("generation_id") is None) \
            == (obj.get("generation_binding_limit") is None) \
            or (obj.get("generation_id") is not None
                and not _nonempty_text(obj.get("generation_id"))) \
            or (obj.get("generation_binding_limit") is not None
                and not _nonempty_text(
                    obj.get("generation_binding_limit"))):
        return ("invalid",
                "claimed_probability_generation_binding_invalid")
    if not _valid_signed_at(obj.get("signed_at_wat")):
        return ("invalid", "claimed_probability_signed_at_invalid")
    if not _nonempty_text(obj.get("source_card_field")):
        return ("invalid",
                "claimed_probability_source_card_field_invalid")
    if not _nonempty_text(obj.get("probability_source")):
        return ("invalid", "claimed_probability_source_invalid")
    if "push_probability_fraction" in obj and (
            not _is_number(obj["push_probability_fraction"])
            or not 0.0 <= float(obj["push_probability_fraction"])
            <= 1.0):
        return ("invalid", "claimed_probability_push_invalid")
    if "odds_snapshot_id" in obj \
            and not _nonempty_text(obj["odds_snapshot_id"]):
        return ("invalid", "claimed_probability_odds_snapshot_invalid")
    if "source_artefact_sha256" in obj and (
            not isinstance(obj["source_artefact_sha256"], str)
            or not _SHA256_RE.match(obj["source_artefact_sha256"])):
        return ("invalid",
                "claimed_probability_source_artefact_invalid")
    if not isinstance(obj.get("claimed_probability_sha256"), str) \
            or not _SHA256_RE.match(
                obj["claimed_probability_sha256"]):
        return ("invalid", "claimed_probability_hash_invalid")
    try:
        signed_identity = _identity_key(obj)
        row_identity = _identity_key(identity)
    except ValueError as exc:
        return ("invalid", str(exc))
    if signed_identity != row_identity:
        return ("invalid", "claimed_probability_identity_mismatch")
    if obj.get("chosen_engine") != chosen_engine:
        return ("invalid", "claimed_probability_engine_mismatch")
    try:
        digest = _claimed_hash(obj)
    except (TypeError, ValueError):
        return ("invalid", "claimed_probability_hash_uncomputable")
    if obj.get("claimed_probability_sha256") != digest:
        return ("invalid", "claimed_probability_hash_mismatch")
    source = obj.get("probability_source")
    semantics = SOURCE_SEMANTICS.get(source) \
        if isinstance(source, str) else None
    if semantics is None:
        if obj.get("basis") != "unknown" or obj.get(
                "basis_evidence") != "basis_not_proven_at_signing":
            return ("invalid",
                    "claimed_probability_basis_evidence_mismatch")
        return ("invalid", "claimed_probability_basis_unknown")
    if obj.get("basis") != semantics["basis"] or obj.get(
            "basis_evidence") != semantics["basis_evidence"]:
        return ("invalid",
                "claimed_probability_basis_evidence_mismatch")
    if not semantics["engine_claim"]:
        return ("invalid", "probability_source_not_engine_claim")
    if obj.get("basis") != "unconditional_win_probability":
        return ("invalid", "claimed_probability_basis_unknown")
    return ("present", None)


def _stale_reason_label(value):
    """Closed stale pair passes exact; absent, null, or empty
    string is no stale claim; every other value, falsy shapes
    included, refuses by the named invalid label and the raw
    value never travels."""
    if isinstance(value, str) and value in STALE_REASONS:
        return value
    if value is None or (isinstance(value, str) and value == ""):
        return None
    return "claimed_probability_stale_reason_invalid"


def _market_odds_state(odds):
    if odds is None:
        return "missing"
    if not _is_number(odds) or odds <= 1.0:
        return "invalid"
    return "valid"


def devig_fair(outcomes, selected, method):
    """De-vigged fair for the selected outcome, or None.

    Three complete outcomes use Shin; any other complete outcome
    set uses power. Incomplete or unusable outcomes return None
    and are never renormalised into a fair.
    """
    if not isinstance(outcomes, dict) \
            or not isinstance(selected, str) \
            or selected not in outcomes:
        return None
    if len(outcomes) < 2:
        return None
    implied = {}
    for name, odds in outcomes.items():
        if _market_odds_state(odds) != "valid":
            return None
        implied[name] = 1.0 / float(odds)
    total = sum(implied.values())
    if method == "power":
        if total <= 1.0:
            return implied[selected] / total if total else None
        lo, hi = 1.0, 64.0
        for _ in range(200):
            mid = (lo + hi) / 2.0
            if sum(q ** mid for q in implied.values()) > 1.0:
                lo = mid
            else:
                hi = mid
        return implied[selected] ** ((lo + hi) / 2.0)
    if method == "shin":
        if total <= 1.0:
            return implied[selected] / total if total else None

        def fair_at(z):
            return {
                name: (math.sqrt(z * z + 4.0 * (1.0 - z)
                                 * q * q / total) - z) \
                / (2.0 * (1.0 - z))
                for name, q in implied.items()}

        lo, hi = 0.0, 0.999999
        for _ in range(200):
            mid = (lo + hi) / 2.0
            if sum(fair_at(mid).values()) > 1.0:
                lo = mid
            else:
                hi = mid
        return fair_at((lo + hi) / 2.0)[selected]
    return None


def _parse_instant(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def _row_identity(row):
    return {
        "event_id": row.get("event_id", row.get("eventId")),
        "market": row.get("market"),
        "outcome": row.get("outcome"),
        **({"specifier": row.get("specifier")}
           if "specifier" in row else {}),
    }


def _judge_ledger_rows(rows, findings):
    denominator = present = missing = invalid = excluded = 0
    legacy_excluded = 0
    seen = {}
    duplicate = False
    present_rows = []
    conflicts = 0
    states = []
    for index, row in enumerate(rows):
        path = "$.ledger_rows[%d]" % index
        if not isinstance(row, dict):
            raise RefusalError([_error(
                "record_schema_invalid", path,
                "ledger row is not a record")])
        version = row.get("claimed_row_version")
        if type(version) is not int or version != 1:
            legacy_excluded += 1
            for label in ("claimed_probability_scale",
                          "claimed_probability_source"):
                if row.get(label) is not None:
                    findings.append(_error(
                        "legacy_label_present", path + "." + label,
                        "legacy row carries a pooled label; legacy "
                        "scale and source print null with the named "
                        "reason and never pool"))
            states.append(("legacy", None))
            continue
        decisive = row.get("result") in ("W", "L")
        identity = _row_identity(row)
        stale_label = _stale_reason_label(
            row.get("claimed_probability_stale_reason"))
        obj = row.get("claimed_probability")
        if stale_label is not None:
            status, reason = "missing", stale_label
            if obj is not None or any(
                    row.get(label) is not None for label in (
                        "claimed_probability_scale",
                        "claimed_probability_basis",
                        "claimed_probability_source",
                        "claimed_probability_sha256",
                        "claimed_probability_fraction")):
                findings.append(_error(
                    "stale_claim_coherence", path,
                    "stale value wins and no claim object or claim "
                    "metadata may travel beside it"))
        else:
            status, reason = _validate_claimed(
                obj if isinstance(obj, dict) else None, identity,
                row.get("chosen_engine"))
            if obj is not None and not isinstance(obj, dict):
                status, reason = (
                    "invalid", "claimed_probability_not_a_record")
        states.append((status, reason))
        # Stated labels must equal the recomputed state on every
        # versioned row, decisive or excluded alike.
        if row.get("claimed_probability_status") != status:
            findings.append(_error(
                "claimed_status_mismatch",
                path + ".claimed_probability_status",
                "stated status differs from the recomputed claimed "
                "state; labels are never trusted"))
        if row.get("claimed_probability_reason") != reason:
            findings.append(_error(
                "claimed_reason_mismatch",
                path + ".claimed_probability_reason",
                "stated reason differs from the recomputed reason"))
        if status == "present":
            fraction = float(obj["probability_fraction"])
            if not _close(row.get("p_ship"), fraction, 1e-12):
                findings.append(_error(
                    "p_ship_mismatch", path + ".p_ship",
                    "p_ship is the signed claimed fraction where "
                    "present and valid, never a substitute"))
            labels = {
                "claimed_probability_fraction": fraction,
                "claimed_probability_scale": obj.get("scale"),
                "claimed_probability_basis": obj.get("basis"),
                "claimed_probability_source":
                    obj.get("probability_source"),
                "claimed_probability_sha256":
                    obj.get("claimed_probability_sha256"),
            }
            for label, expected in labels.items():
                stated = row.get(label)
                ok = _close(stated, expected, 1e-12) \
                    if isinstance(expected, float) \
                    else stated == expected
                if not ok:
                    findings.append(_error(
                        "claimed_label_mismatch",
                        path + "." + label,
                        "label differs from the signed object"))
        else:
            if row.get("p_ship") is not None:
                findings.append(_error(
                    "p_ship_mismatch", path + ".p_ship",
                    "p_ship prints null unless the signed claim is "
                    "present and valid on exact identity"))
            if stale_label is None and isinstance(obj, dict):
                # An invalid audit copy may travel on exact
                # identity; its labels must still equal it.
                labels = {
                    "claimed_probability_scale": obj.get("scale"),
                    "claimed_probability_basis": obj.get("basis"),
                    "claimed_probability_source":
                        obj.get("probability_source"),
                    "claimed_probability_sha256":
                        obj.get("claimed_probability_sha256"),
                }
                for label, expected in labels.items():
                    if row.get(label) != expected:
                        findings.append(_error(
                            "claimed_label_mismatch",
                            path + "." + label,
                            "label differs from the carried object"))
                if row.get("claimed_probability_fraction") \
                        is not None:
                    findings.append(_error(
                        "claimed_label_mismatch",
                        path + ".claimed_probability_fraction",
                        "fraction label prints null unless present"))
            elif stale_label is None:
                for label in ("claimed_probability_fraction",
                              "claimed_probability_scale",
                              "claimed_probability_basis",
                              "claimed_probability_source",
                              "claimed_probability_sha256"):
                    if row.get(label) is not None:
                        findings.append(_error(
                            "claimed_label_mismatch",
                            path + "." + label,
                            "claim metadata prints null when no "
                            "claim object travels"))
        # Raw q beside the taken price, never the claim.
        odds = row.get("odds")
        if _market_odds_state(odds) == "valid":
            if not _close(row.get("q"), 1.0 / float(odds), 1e-12):
                findings.append(_error(
                    "q_mismatch", path + ".q",
                    "raw q is 1 over the valid taken price"))
        elif row.get("q") is not None:
            findings.append(_error(
                "q_mismatch", path + ".q",
                "raw q prints null when no valid taken price "
                "stands; a string or nonsense price never coerces"))
        if row.get("q_definition") != Q_DEFINITION:
            findings.append(_error(
                "q_definition_mismatch", path + ".q_definition",
                "q is raw implied probability, not de-vigged"))
        if not decisive:
            excluded += 1
            continue
        denominator += 1
        try:
            key = _identity_key(identity)
        except ValueError:
            key = ("<invalid-identity>", index)
        if key in seen:
            duplicate = True
            findings.append(_error(
                "duplicate_identity", path,
                "duplicate decisive identity stops the headline; "
                "counts say what was seen and no subset mean "
                "prints from an ambiguous join"))
        seen[key] = index
        if status == "present":
            present += 1
            present_rows.append(row)
            verdict_pct = row.get("verdict_confidence_pct")
            if type(verdict_pct) in (int, float):
                # Numeric verdict percent is cross-check evidence
                # at any magnitude; huge, infinite, or not-a-number
                # counts a conflict, never ignored. A non-numeric
                # verdict percent is no cross-check, open row shape.
                try:
                    difference = abs(
                        Decimal(str(verdict_pct))
                        - Decimal(str(obj["confidence_pct"])))
                except (InvalidOperation, ValueError):
                    difference = Decimal("Infinity")
                if not difference.is_finite() \
                        or difference > Decimal("0.05"):
                    conflicts += 1
        elif status == "missing":
            missing += 1
        else:
            invalid += 1
    # Denominator stamps on every versioned row equal the
    # recomputed counts, so a partial set cannot read complete.
    stamp = {
        "claimed_denominator": denominator,
        "claimed_present": present,
        "claimed_missing": missing,
        "claimed_invalid": invalid,
        "claimed_excluded": excluded,
    }
    for index, row in enumerate(rows):
        version = row.get("claimed_row_version")
        if type(version) is not int or version != 1:
            continue
        for label, expected in stamp.items():
            if not _count_eq(row.get(label), expected):
                findings.append(_error(
                    "claimed_stamp_mismatch",
                    "$.ledger_rows[%d].%s" % (index, label),
                    "denominator stamp differs from the counts "
                    "pre-counted over decisive rows"))
        if row.get("claimed_denominator_included") is not (
                row.get("result") in ("W", "L")):
            findings.append(_error(
                "claimed_stamp_mismatch",
                "$.ledger_rows[%d].claimed_denominator_included"
                % index,
                "included flag is decisive won or lost only; "
                "push and void rows enter neither denominator"))
    market_valid = sum(1 for r in present_rows
                       if _market_odds_state(r.get("odds"))
                       == "valid")
    market_missing = sum(1 for r in present_rows
                         if _market_odds_state(r.get("odds"))
                         == "missing")
    market_invalid = sum(1 for r in present_rows
                         if _market_odds_state(r.get("odds"))
                         == "invalid")
    if not present_rows:
        market_status, market_reason = "not_applicable", None
    elif market_valid == len(present_rows):
        market_status, market_reason = "complete", None
    else:
        market_status = "partial"
        market_reason = (
            "market_odds_missing_or_invalid"
            if market_missing and market_invalid
            else "market_odds_missing" if market_missing
            else "market_odds_invalid")
    claimed = {
        "denominator": denominator, "present": present,
        "missing": missing, "invalid": invalid,
        "excluded": excluded, "legacy_excluded": legacy_excluded,
        "duplicate": duplicate, "conflict_count": conflicts,
        "scale": CLAIMED_SCALE if present else None,
        "basis": "unconditional_win_probability" if present
        else None,
        "legacy_claimed_scale": None,
        "legacy_claimed_source": None,
        "legacy_claimed_scale_reason":
            "legacy_tracker_no_scale_or_source_field",
    }
    market = {
        "denominator": len(present_rows), "valid": market_valid,
        "missing": market_missing, "invalid": market_invalid,
        "status": market_status, "reason": market_reason,
    }
    subset_rows = [r for r in present_rows
                   if _market_odds_state(r.get("odds")) == "valid"]
    return claimed, market, present_rows, subset_rows


def _subset_means(subset_rows):
    if not subset_rows:
        return {key: None for key in SUBSET_MEAN_KEYS}
    pairs = []
    for row in subset_rows:
        p = float(row["claimed_probability"]
                  ["probability_fraction"])
        fair = 1.0 / float(row["odds"])
        y = 1.0 if row["result"] == "W" else 0.0
        pairs.append((p, fair, y))

    def logloss(values):
        return sum(-(y * math.log(min(max(v, 1e-15), 1 - 1e-15))
                     + (1 - y) * math.log(
                         1 - min(max(v, 1e-15), 1 - 1e-15)))
                   for v, y in values) / len(values)

    return {
        "brier_present_subset_mean":
            sum((p - y) ** 2 for p, _f, y in pairs) / len(pairs),
        "logloss_present_subset_mean":
            logloss([(p, y) for p, _f, y in pairs]),
        "brier_market_present_subset_mean":
            sum((f - y) ** 2 for _p, f, y in pairs) / len(pairs),
        "_brier_market": sum((f - y) ** 2
                             for _p, f, y in pairs) / len(pairs),
        "_logloss_market": logloss([(f, y) for _p, f, y in pairs]),
    }


def _judge_calibration(block, claimed, market, subset_rows,
                       findings):
    path = "$.calibration_block"
    if not isinstance(block, dict):
        raise RefusalError([_error(
            "record_schema_invalid", path,
            "calibration block is not a record")])
    _refuse_extra(block, CALIBRATION_KEYS, path)
    # Stated claimed counts must satisfy their own equation and
    # equal the recomputed counts.
    stated_counts = {
        "claimed_denominator": claimed["denominator"],
        "claimed_present": claimed["present"],
        "claimed_missing": claimed["missing"],
        "claimed_invalid": claimed["invalid"],
        "claimed_excluded": claimed["excluded"],
        "n": claimed["denominator"],
    }
    for label, expected in stated_counts.items():
        if not _count_eq(block.get(label), expected):
            findings.append(_error(
                "denominator_equation_mismatch",
                path + "." + label,
                "claimed present plus missing plus invalid equals "
                "the claimed denominator, which is n, recomputed "
                "over decisive rows"))
    if not _count_eq(block.get("claimed_conflict_count"),
                     claimed["conflict_count"]):
        findings.append(_error(
            "conflict_count_mismatch",
            path + ".claimed_conflict_count",
            "a verdict percent differing from the signed percent "
            "by above 0.05 points discloses; exactly 0.05 does "
            "not, and the two are never averaged"))
    market_counts = {
        "market_denominator": market["denominator"],
        "market_valid": market["valid"],
        "market_missing": market["missing"],
        "market_invalid": market["invalid"],
    }
    for label, expected in market_counts.items():
        if not _count_eq(block.get(label), expected):
            findings.append(_error(
                "market_count_mismatch", path + "." + label,
                "market valid plus missing plus invalid equals "
                "claimed present, pre-counted over decisive "
                "present rows; push and void enter neither count"))
    if block.get("market_status") != market["status"] \
            or block.get("market_reason") != market["reason"]:
        findings.append(_error(
            "market_status_mismatch", path + ".market_status",
            "market status and named reason follow the recomputed "
            "market denominator"))
    if claimed["duplicate"]:
        claimed_status = "stopped"
    elif claimed["denominator"] == 0:
        claimed_status = "not_applicable"
    elif claimed["present"] == claimed["denominator"]:
        claimed_status = "complete"
    elif claimed["invalid"] and claimed["present"] == 0 \
            and claimed["missing"] == 0:
        claimed_status = "stopped"
    else:
        claimed_status = "partial"
    if block.get("claimed_status") != claimed_status:
        findings.append(_error(
            "claimed_status_mismatch", path + ".claimed_status",
            "calibration claimed status equals the recomputed "
            "claimed state; a second status truth is never left "
            "unjudged beside the outer statuses"))
    headline_complete = (
        claimed_status == "complete"
        and market["status"] == "complete")
    outer_status = (
        claimed_status if claimed_status != "complete"
        else "complete" if headline_complete else "partial")
    for label in ("brier_status", "log_loss_status"):
        if block.get(label) != outer_status:
            findings.append(_error(
                "headline_status_mismatch", path + "." + label,
                "outer status is truthful about the headline: "
                "claimed complete beside a partial market "
                "denominator is partial, empty is not applicable "
                "never zero"))
    means = _subset_means(subset_rows)
    if headline_complete:
        expected_values = {
            "brier_oracle": means["brier_present_subset_mean"],
            "brier_market": means["_brier_market"],
            "logloss_oracle": means["logloss_present_subset_mean"],
            "logloss_market": means["_logloss_market"],
        }
        expected_values["brier_skill"] = (
            1.0 - expected_values["brier_oracle"]
            / expected_values["brier_market"]
            if expected_values["brier_market"] else None)
        expected_values["logloss_skill"] = (
            1.0 - expected_values["logloss_oracle"]
            / expected_values["logloss_market"]
            if expected_values["logloss_market"] else None)
        for label in HEADLINE_KEYS:
            if label not in block or not _close(
                    block.get(label), expected_values[label]):
                findings.append(_error(
                    "headline_value_mismatch", path + "." + label,
                    "every complete headline key stands and "
                    "recomputes from the signed claimed fractions "
                    "against the taken price over the full "
                    "denominator; an absent Brier, log loss, or "
                    "skill is not a complete headline"))
        if not _count_eq(block.get("present_subset_n"), 0):
            findings.append(_error(
                "subset_mismatch", path + ".present_subset_n",
                "a complete denominator carries subset count zero "
                "and no subset mean"))
        for label in SUBSET_MEAN_KEYS:
            if block.get(label) is not None:
                findings.append(_error(
                    "subset_mismatch", path + "." + label,
                    "a complete denominator carries subset means "
                    "null beside the complete label"))
        expected_label = "complete denominator, no subset mean"
    else:
        for label in HEADLINE_KEYS:
            if block.get(label) is not None:
                findings.append(_error(
                    "headline_not_null", path + "." + label,
                    "partial, stopped, or empty denominators print "
                    "headline values null, never a subset mean "
                    "wearing the headline count"))
        if claimed["duplicate"]:
            expected_subset_n = 0
            expected_label = ("stopped duplicate identity, no "
                              "subset mean")
            for label in SUBSET_MEAN_KEYS:
                if block.get(label) is not None:
                    findings.append(_error(
                        "subset_mismatch", path + "." + label,
                        "duplicate identity prints no subset mean"))
        else:
            expected_subset_n = len(subset_rows)
            for label in SUBSET_MEAN_KEYS:
                stated = block.get(label)
                if means[label] is None:
                    ok = stated is None
                else:
                    ok = _close(stated, means[label])
                if not ok:
                    findings.append(_error(
                        "subset_mismatch", path + "." + label,
                        "subset diagnostic mean recomputes over "
                        "present and valid-price rows only, beside "
                        "its own count"))
            expected_label = (
                "empty denominator, no subset mean"
                if claimed_status == "not_applicable"
                else "stopped claimed state, subset diagnostic "
                     "only, not headline"
                if claimed_status == "stopped"
                else "partial subset diagnostic only, not headline"
                if claimed_status == "partial"
                else "market odds incomplete, subset diagnostic "
                     "only, not headline")
        if not _count_eq(block.get("present_subset_n"),
                         expected_subset_n):
            findings.append(_error(
                "subset_mismatch", path + ".present_subset_n",
                "subset count is its own present and valid-price "
                "count, never the claimed present count"))
    if block.get("present_subset_label") != expected_label:
        findings.append(_error(
            "subset_label_mismatch",
            path + ".present_subset_label",
            "the diagnostic label names the state that nulled "
            "the headline, claimed state first, then market"))
    return {"status": outer_status,
            "claimed_status": claimed_status,
            "headline_complete": headline_complete,
            "subset_n": 0 if headline_complete
            or claimed["duplicate"] else len(subset_rows)}


def _occurrence_key(occ):
    return (occ.get("event_id", occ.get("eventId")),
            occ.get("market"),
            occ.get("specifier") if "specifier" in occ
            else "<specifier-missing>",
            occ.get("outcome"))


def _judge_settlement(block, findings):
    path = "$.settlement"
    if not isinstance(block, dict) \
            or not isinstance(block.get("journal_occurrences"),
                              list) \
            or not isinstance(block.get("slips"), list) \
            or not isinstance(block.get("stated"), dict):
        raise RefusalError([_error(
            "record_schema_invalid", path,
            "settlement needs journal occurrences, slips, and a "
            "stated summary")])
    _refuse_extra(block, SETTLEMENT_KEYS, path)
    _refuse_extra(block["stated"], SETTLEMENT_STATED_KEYS,
                  path + ".stated")
    occurrences = block["journal_occurrences"]
    counts = {result: 0 for result in SETTLEMENT_RESULTS}
    by_key = {}
    for index, occ in enumerate(occurrences):
        if not isinstance(occ, dict) \
                or not _identity_fields_valid(occ) \
                or occ.get("result") not in SETTLEMENT_RESULTS:
            raise RefusalError([_error(
                "record_schema_invalid",
                "%s.journal_occurrences[%d]" % (path, index),
                "settlement occurrence identity fields are "
                "strings with specifier standing, and result is "
                "inside the closed vocabulary")])
        counts[occ["result"]] += 1
        key = _occurrence_key(occ)
        if key in by_key and by_key[key] != occ["result"]:
            findings.append(_error(
                "settlement_duplicate_conflict",
                "%s.journal_occurrences[%d]" % (path, index),
                "canonical duplicate occurrences conflict on "
                "result; collapse never merges a conflict"))
        by_key.setdefault(key, occ["result"])
    canonical_unique = len(by_key)
    unresolved_due = counts["pending"] + counts["blocked"]
    decisive = counts["won"] + counts["lost"]
    hit_rate = counts["won"] / decisive if decisive else None
    hit_status = ("not_applicable" if not decisive
                  else "partial" if unresolved_due else "complete")
    slip_counts = {state: 0 for state in SLIP_STATES}
    for index, slip in enumerate(block["slips"]):
        if not isinstance(slip, dict) \
                or slip.get("state") not in SLIP_STATES:
            raise RefusalError([_error(
                "record_schema_invalid",
                "%s.slips[%d]" % (path, index),
                "slip state is outside the closed vocabulary")])
        slip_counts[slip["state"]] += 1
    stated = block["stated"]
    expected_counts = {
        "occurrences": len(occurrences),
        "canonical_unique": canonical_unique,
        "duplicate_collapsed": len(occurrences) - canonical_unique,
        "unresolved_due": unresolved_due,
        **counts,
    }
    for label, expected in expected_counts.items():
        if not _count_eq(stated.get(label), expected):
            findings.append(_error(
                "settlement_count_mismatch",
                path + ".stated." + label,
                "settlement counts recompute from journal reload "
                "occurrences; canonical duplicates collapse by "
                "count and unresolved due stays named"))
    if not _close(stated.get("hit_rate"), hit_rate, 1e-12) \
            and not (stated.get("hit_rate") is None
                     and hit_rate is None):
        findings.append(_error(
            "hit_rate_mismatch", path + ".stated.hit_rate",
            "hit rate is won over won plus lost; void is not "
            "pending and an empty decisive denominator prints "
            "null, never zero"))
    if stated.get("hit_status") != hit_status:
        findings.append(_error(
            "hit_rate_mismatch", path + ".stated.hit_status",
            "hit status is not applicable on an empty decisive "
            "denominator, partial while settlement is unresolved "
            "due, else complete"))
    expected_slips = {"slips_total": len(block["slips"])}
    expected_slips.update(
        {"slips_" + state: slip_counts[state]
         for state in SLIP_STATES})
    for label, expected in expected_slips.items():
        if not _count_eq(stated.get(label), expected):
            findings.append(_error(
                "slip_count_mismatch", path + ".stated." + label,
                "slip settled, decided, incomplete, pending, and "
                "blocked counts reconcile to the slip total"))
    return {**expected_counts, "hit_rate": hit_rate,
            "hit_status": hit_status, **expected_slips}


def _closing_lawful(occ):
    """(lawful, reason, fair, value) for one occurrence."""
    closing = occ.get("closing")
    if not isinstance(closing, dict):
        return (False, "closing_absent", None, None)
    booked = occ.get("booked_odds")
    if _market_odds_state(booked) != "valid":
        return (False, "booked_price_invalid", None, None)
    captured = _parse_instant(closing.get("captured_at"))
    kickoff = _parse_instant(occ.get("kickoff_at"))
    if captured is None or kickoff is None:
        return (False, "closing_time_invalid", None, None)
    if captured > kickoff:
        return (False, "closing_capture_after_kickoff", None, None)
    if not _nonempty_text(closing.get("snapshot_id")):
        return (False, "closing_snapshot_missing", None, None)
    outcomes = closing.get("outcomes")
    if not isinstance(outcomes, dict) or len(outcomes) < 2 \
            or occ.get("outcome") not in outcomes:
        return (False, "closing_outcomes_incomplete", None, None)
    method = closing.get("method")
    expected_method = "shin" if len(outcomes) == 3 else "power"
    if method != expected_method:
        return (False, "closing_method_wrong_for_outcomes",
                None, None)
    fair = devig_fair(outcomes, occ.get("outcome"), method)
    if fair is None or not 0.0 < fair < 1.0:
        return (False, "closing_outcomes_incomplete", None, None)
    return (True, None, fair, math.log(float(booked) * fair))


def _closing_recompute(occ):
    """Fair and value recomputable from booked price, outcomes,
    and method alone, ignoring capture and snapshot lawfulness,
    or (None, None). An unlawful closing that states a fair or
    value is judged against this; where nothing recomputes, a
    stated fair or value must print null."""
    closing = occ.get("closing")
    if not isinstance(closing, dict):
        return (None, None)
    booked = occ.get("booked_odds")
    if _market_odds_state(booked) != "valid":
        return (None, None)
    outcomes = closing.get("outcomes")
    if not isinstance(outcomes, dict) or len(outcomes) < 2 \
            or not isinstance(occ.get("outcome"), str) \
            or occ.get("outcome") not in outcomes:
        return (None, None)
    method = closing.get("method")
    if method != ("shin" if len(outcomes) == 3 else "power"):
        return (None, None)
    fair = devig_fair(outcomes, occ.get("outcome"), method)
    if fair is None or not 0.0 < fair < 1.0:
        return (None, None)
    return (fair, math.log(float(booked) * fair))


def _canonical_number(value):
    """Payload form for a stated number: numeric equality, so an
    outcome price of 9 beside 9.0 is one payload. Shapes outside
    the bounded number guard keep their exact repr and can only
    conflict, never silently agree."""
    if type(value) in (int, float) and _is_number(value):
        return "0.0" if value == 0 else repr(float(value))
    return repr(value)


def _closing_payload(occ):
    """Whole closing payload that can enter the mean, canonical
    for duplicate agreement. Consumed is not payload: duplicate
    occurrences may differ on consumed alone, and the agreed
    value is the value in the mean either way."""
    closing = occ.get("closing")
    if not isinstance(closing, dict):
        return None
    outcomes = closing.get("outcomes")
    if isinstance(outcomes, dict):
        outcomes_key = tuple(sorted(
            (repr(name), _canonical_number(price))
            for name, price in outcomes.items()))
    else:
        outcomes_key = ("<outcomes-not-a-record>",
                        repr(outcomes))
    return (
        _canonical_number(occ.get("booked_odds")),
        repr(closing.get("snapshot_id")),
        repr(closing.get("captured_at")),
        repr(closing.get("method")),
        outcomes_key,
        _canonical_number(closing.get("fair")),
        _canonical_number(closing.get("value_log")),
    )


def _judge_closing(block, findings):
    path = "$.closing"
    if not isinstance(block, dict) \
            or not isinstance(block.get("journal_occurrences"),
                              list) \
            or not isinstance(block.get("stated"), dict):
        raise RefusalError([_error(
            "record_schema_invalid", path,
            "closing needs journal occurrences and a stated "
            "summary")])
    _refuse_extra(block, CLOSING_KEYS, path)
    _refuse_extra(block["stated"], CLOSING_STATED_KEYS,
                  path + ".stated")
    occurrences = block["journal_occurrences"]
    by_key = {}
    for index, occ in enumerate(occurrences):
        if not isinstance(occ, dict) \
                or not _identity_fields_valid(occ):
            raise RefusalError([_error(
                "record_schema_invalid",
                "%s.journal_occurrences[%d]" % (path, index),
                "closing occurrence identity fields are strings "
                "with specifier standing, capture or not, so "
                "identity cannot drop a field to evade "
                "canonical collapse")])
        key = _occurrence_key(occ)
        lawful, reason, fair, value = _closing_lawful(occ)
        closing = occ.get("closing") \
            if isinstance(occ.get("closing"), dict) else None
        if closing is not None:
            stamp = closing.get("stamp")
            expected_stamp = {
                "event_id": occ.get("event_id",
                                    occ.get("eventId")),
                "market": occ.get("market"),
                "specifier": occ.get("specifier"),
                "outcome": occ.get("outcome"),
                "booked_odds": occ.get("booked_odds"),
                "closing_snapshot_id": closing.get("snapshot_id"),
                "captured_at": closing.get("captured_at"),
                "method": closing.get("method"),
            }
            if not isinstance(stamp, dict) \
                    or set(stamp) != set(STAMP_FIELDS) \
                    or any(stamp.get(field) != expected_stamp[field]
                           for field in STAMP_FIELDS):
                findings.append(_error(
                    "closing_stamp_mismatch",
                    "%s.journal_occurrences[%d].closing.stamp"
                    % (path, index),
                    "the eight-field stamp equals the occurrence "
                    "it stamps, booked price exact with built "
                    "price beside it and never substituted"))
            if lawful:
                if not _close(closing.get("fair"), fair, 1e-9) \
                        or not _close(closing.get("value_log"),
                                      value, 1e-9):
                    findings.append(_error(
                        "closing_value_mismatch",
                        "%s.journal_occurrences[%d].closing"
                        % (path, index),
                        "closing fair de-vigs by the named method "
                        "and value is ln of booked odds times "
                        "closing fair, never built odds"))
            else:
                # Unlawful stated fair and value are judged
                # wherever they stand: against the recompute
                # where one exists, else they must print null.
                fair_re, value_re = _closing_recompute(occ)
                stated_bad = (
                    (closing.get("fair") is not None
                     and not _close(closing.get("fair"),
                                    fair_re, 1e-9))
                    or (closing.get("value_log") is not None
                        and not _close(closing.get("value_log"),
                                       value_re, 1e-9)))
                if stated_bad:
                    findings.append(_error(
                        "closing_value_mismatch",
                        "%s.journal_occurrences[%d].closing"
                        % (path, index),
                        "unlawful closing states a fair or value "
                        "that does not recompute from its "
                        "outcomes and booked price, or states one "
                        "where none recomputes and null is owed"))
                if closing.get("consumed") is True:
                    findings.append(_error(
                        "closing_consumed_unlawful",
                        "%s.journal_occurrences[%d].closing"
                        % (path, index),
                        "consumed closing is unlawful: %s; capture "
                        "at or before kickoff, one snapshot, full "
                        "outcomes, no late backfill, incomplete "
                        "never renormalised" % reason))
        payload = _closing_payload(occ)
        entry = by_key.setdefault(key, {
            "payload": payload,
            "lawful": False, "consumed": False, "value": None})
        if entry["payload"] is not None and payload is not None \
                and entry["payload"] != payload:
            findings.append(_error(
                "closing_duplicate_conflict",
                "%s.journal_occurrences[%d]" % (path, index),
                "canonical duplicate occurrences conflict on the "
                "closing payload that can enter the mean: booked "
                "price exact, one snapshot, capture, method, "
                "outcomes, fair, and value must all agree, so "
                "the consumed value is the value in the mean"))
        if entry["payload"] is None:
            entry["payload"] = payload
        if lawful and not entry["lawful"]:
            entry["lawful"] = True
            entry["value"] = value
            entry["consumed"] = closing.get("consumed") is True
        elif lawful and entry["lawful"] \
                and closing.get("consumed") is True:
            entry["consumed"] = True
    canonical_unique = len(by_key)
    lawful_entries = [e for e in by_key.values() if e["lawful"]]
    denominator = len(lawful_entries)
    consumed_entries = [e for e in lawful_entries if e["consumed"]]
    consumed = len(consumed_entries)
    unresolved_due = canonical_unique - denominator
    coverage = consumed / denominator if denominator else None
    mean_value = (sum(e["value"] for e in consumed_entries)
                  / consumed) if consumed else None
    mean_status = ("not_applicable" if denominator == 0
                   else "not_proven" if consumed == 0
                   else "subset" if consumed < denominator
                   else "complete")
    stated = block["stated"]
    expected_counts = {
        "booked_occurrences": len(occurrences),
        "canonical_unique": canonical_unique,
        "duplicate_collapsed": len(occurrences) - canonical_unique,
        "unresolved_due": unresolved_due,
        "denominator": denominator,
        "consumed": consumed,
        "subset_n": consumed,
    }
    for label, expected in expected_counts.items():
        if not _count_eq(stated.get(label), expected):
            findings.append(_error(
                "closing_count_mismatch",
                path + ".stated." + label,
                "closing denominator recomputes from journal "
                "reload occurrences with canonical duplicates "
                "collapsed and unresolved due named"))
    if not _close(stated.get("coverage"), coverage, 1e-12) \
            and not (stated.get("coverage") is None
                     and coverage is None):
        findings.append(_error(
            "coverage_mismatch", path + ".stated.coverage",
            "coverage is consumed over the lawful closing "
            "denominator, null on a zero denominator, with no "
            "threshold invented"))
    if not _close(stated.get("mean_value_log"), mean_value, 1e-9) \
            and not (stated.get("mean_value_log") is None
                     and mean_value is None):
        findings.append(_error(
            "closing_mean_mismatch",
            path + ".stated.mean_value_log",
            "closing mean recomputes over consumed lawful rows "
            "only; zero denominator is not applicable and zero "
            "consumed is not proven, both with no mean"))
    if stated.get("mean_status") != mean_status:
        findings.append(_error(
            "closing_mean_mismatch", path + ".stated.mean_status",
            "mean status names not applicable, not proven, "
            "subset with denominator and coverage, or complete"))
    return {**expected_counts, "coverage": coverage,
            "mean_value_log": mean_value,
            "mean_status": mean_status}


def judge_record(record):
    """Judge one synthetic record. Raises RefusalError on a
    malformed or non-synthetic record; otherwise returns the
    verdict with exact-code findings and recomputed denominators.
    """
    if not isinstance(record, dict):
        raise RefusalError([_error(
            "record_schema_invalid", "$",
            "record is not a record")])
    _refuse_extra(record, RECORD_KEYS, "$")
    errors = []
    if record.get("schema_version") != SCHEMA_VERSION:
        errors.append(_error(
            "record_schema_invalid", "$.schema_version",
            "schema is ledger-denominator-record-1"))
    if record.get("synthetic") is not True:
        errors.append(_error(
            "record_not_synthetic", "$.synthetic",
            "synthetic records only; no real ledger is graded "
            "here and no tracker is written"))
    if not isinstance(record.get("ledger_rows"), list):
        errors.append(_error(
            "record_schema_invalid", "$.ledger_rows",
            "ledger rows are a list"))
    if errors:
        raise RefusalError(errors)
    findings = []
    claimed, market, _present_rows, subset_rows = \
        _judge_ledger_rows(record["ledger_rows"], findings)
    calibration = _judge_calibration(
        record.get("calibration_block"), claimed, market,
        subset_rows, findings)
    settlement = _judge_settlement(
        record.get("settlement"), findings)
    closing = _judge_closing(record.get("closing"), findings)
    return {
        "schema_version": SCHEMA_VERSION,
        "verdict": "findings" if findings else "clean",
        "findings": findings,
        "recomputed": {
            "claimed": claimed,
            "market": market,
            "calibration": calibration,
            "settlement": settlement,
            "closing": closing,
        },
        "closes_issue_7": False,
        "tracker_write_allowed": False,
        "grading_allowed": False,
        "halt_lift_granted": False,
        "limits": list(LIMITS),
    }


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        print("usage: ledger_denominator_evaluator.py "
              "INPUT_JSON OUTPUT_JSON", file=sys.stderr)
        return 2
    source, target = Path(argv[0]), Path(argv[1])
    for candidate in (source, target):
        segments = [part.lower() for part in candidate.parts]
        try:
            resolved = candidate.resolve()
        except (OSError, RuntimeError):
            resolved = candidate
        segments += [part.lower() for part in resolved.parts]
        if any("tracker" in segment for segment in segments):
            print("refused: tracker paths are never read or "
                  "written by this evaluator", file=sys.stderr)
            return 2

    def no_duplicate_keys(pairs):
        record = {}
        for key, value in pairs:
            if key in record:
                raise ValueError(
                    "duplicate JSON key %r refused" % key)
            record[key] = value
        return record

    try:
        record = json.loads(
            source.read_text(encoding="utf-8"),
            object_pairs_hook=no_duplicate_keys)
        result = judge_record(record)
    except RefusalError as exc:
        result = {
            "schema_version": SCHEMA_VERSION,
            "verdict": "refused",
            "findings": exc.errors,
            "closes_issue_7": False,
            "tracker_write_allowed": False,
            "grading_allowed": False,
            "halt_lift_granted": False,
            "limits": list(LIMITS),
        }
        target.write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        return 2
    except (OSError, ValueError) as exc:
        print("refused: %s" % type(exc).__name__, file=sys.stderr)
        return 2
    target.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
