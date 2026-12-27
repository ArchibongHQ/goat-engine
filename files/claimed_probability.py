"""Claimed probability v1: the immutable probability Arbiter signs.

The signed clean card probability is the claimed probability. Later
coherence arithmetic, verdict confidence, fair price, band midpoint,
and every other substitute may sit beside the claim for audit. None
of them may overwrite it, repair a missing claim, or enter claimed
mean, gap, Brier score, or log loss in its place.

Pure module: no network, file system, bookmaker, delivery,
credential, or scheduler import. The object carries no code value,
load link, secret, stake, payout, or return.
"""
import copy
import hashlib
import json
import math
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

SCHEMA_VERSION = "claimed_probability_v1"
SCALE = "fraction_0_to_1"

# Source semantics, one row per probability_source value read on the
# slot head. Engine claim sources carry the unconditional win basis
# arbiter_core names for the claimed value. Market-derived sources
# stay in the object for audit and never enter calibration. An
# unlisted source defaults to basis unknown and exclusion until a
# semantics row and test are added.
SOURCE_SEMANTICS = {
    "verdict": {"engine_claim": True,
                "basis": "unconditional_win_probability",
                "basis_evidence": "arbiter_core_claimed_unconditional_win"},
    "oracle_p_stats": {"engine_claim": True,
                       "basis": "unconditional_win_probability",
                       "basis_evidence":
                           "arbiter_core_claimed_unconditional_win"},
    "bucket_fair_fallback_named": {"engine_claim": False,
                                   "basis": "unknown",
                                   "basis_evidence":
                                       "market_fair_price_not_engine_claim"},
    "pivot_leg_fair_price": {"engine_claim": False,
                             "basis": "unknown",
                             "basis_evidence":
                                 "market_fair_price_not_engine_claim"},
}

REQUIRED_FIELDS = frozenset({
    "schema_version", "probability_fraction", "confidence_pct",
    "scale", "basis", "basis_evidence", "calibration_status",
    "chosen_engine", "event_id", "market", "specifier", "outcome",
    "board_date", "generation_id", "generation_binding_limit",
    "signed_at_wat", "source_card_field", "probability_source",
    "claimed_probability_sha256",
})
OPTIONAL_FIELDS = frozenset({
    "push_probability_fraction", "odds_snapshot_id",
    "source_artefact_sha256",
})
BASES = frozenset({"unconditional_win_probability",
                   "value_probability_including_half_push", "unknown"})

# Fields that must never stand in for a missing signed claim.
SUBSTITUTE_FIELDS = (
    "c_hat", "confidence", "confidence_calibrated", "p_win_pct",
    "p_ship", "fair_probability", "implied_probability",
    "band_midpoint", "raw_prob", "raw_probability",
    "interim_probability", "evidence_confidence", "final_p",
    "probability", "goat_coherence_confidence_pct",
)

EXCLUDED_RESULTS = frozenset({
    "void", "push", "half_won", "half_lost", "pending", "cancelled",
    "not_gradeable", "not_due", "unbooked",
})


def _is_number(value):
    if isinstance(value, bool) \
            or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value))
    except OverflowError:
        # Huge integer fraction or percent: invalid by name at
        # every caller, never an OverflowError out of the guard.
        # Decimal and Fraction shapes already read False above,
        # fail closed, and are never coerced.
        return False


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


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


def _nonempty_text(value):
    return isinstance(value, str) and bool(value.strip())


def identity_key(record):
    """Exact identity tuple from explicit field names only.

    Aliases map field names where the record shape is known. Values
    are never folded, trimmed into a different identity, or joined
    by fixture name. A null or missing specifier is a named fault.
    An empty string specifier is a value.
    """
    if not isinstance(record, dict):
        raise ValueError("claimed_probability_identity_not_a_record")
    event_id = record.get("event_id", record.get("eventId"))
    market = record.get("market", record.get("market_name"))
    if "specifier" not in record:
        raise ValueError("claimed_probability_specifier_missing")
    specifier = record.get("specifier")
    if specifier is None:
        raise ValueError("claimed_probability_specifier_null")
    outcome = record.get("outcome")
    for name, value in (("event_id", event_id), ("market", market),
                        ("specifier", specifier), ("outcome", outcome)):
        if not isinstance(value, str) or (name != "specifier"
                                          and not value):
            raise ValueError("claimed_probability_identity_%s_invalid"
                             % name)
    return (event_id, market, specifier, outcome)


def claimed_hash(obj):
    """SHA-256 of canonical JSON without the hash field."""
    body = {k: v for k, v in obj.items()
            if k != "claimed_probability_sha256"}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_claimed_probability(probability_fraction, chosen_engine,
                              identity, board_date, generation_id,
                              generation_binding_limit, signed_at_wat,
                              source_card_field, probability_source,
                              push_probability_fraction=None,
                              odds_snapshot_id=None,
                              source_artefact_sha256=None):
    """Build and validate the signed claim object. Hash computed last.

    The value comes from the chosen clean card only. A percent-shaped
    value refuses: it is never divided by 100 by guess. Exactly one
    of generation_id and generation_binding_limit is non-null.
    """
    if not _is_number(probability_fraction) \
            or not 0.0 <= float(probability_fraction) <= 1.0:
        raise ValueError("claimed_probability_fraction_invalid")
    if chosen_engine not in ("goat", "oracle"):
        raise ValueError("claimed_probability_engine_invalid")
    if (generation_id is None) == (generation_binding_limit is None) \
            or (generation_id is not None
                and not _nonempty_text(generation_id)) \
            or (generation_binding_limit is not None
                and not _nonempty_text(generation_binding_limit)):
        raise ValueError("claimed_probability_generation_binding_invalid")
    if not _valid_board_date(board_date):
        raise ValueError("claimed_probability_board_date_invalid")
    if not _valid_signed_at(signed_at_wat):
        raise ValueError("claimed_probability_signed_at_invalid")
    if not _nonempty_text(source_card_field):
        raise ValueError("claimed_probability_source_card_field_invalid")
    if not _nonempty_text(probability_source):
        raise ValueError("claimed_probability_source_invalid")
    event_id, market, specifier, outcome = identity_key(identity)
    semantics = SOURCE_SEMANTICS.get(probability_source) or {
        "engine_claim": False, "basis": "unknown",
        "basis_evidence": "basis_not_proven_at_signing"}
    fraction = float(probability_fraction)
    obj = {
        "schema_version": SCHEMA_VERSION,
        "probability_fraction": fraction,
        "confidence_pct": fraction * 100.0,
        "scale": SCALE,
        "basis": semantics["basis"],
        "basis_evidence": semantics["basis_evidence"],
        "calibration_status": "interim_unfitted",
        "chosen_engine": chosen_engine,
        "event_id": event_id,
        "market": market,
        "specifier": specifier,
        "outcome": outcome,
        "board_date": board_date,
        "generation_id": generation_id,
        "generation_binding_limit": generation_binding_limit,
        "signed_at_wat": signed_at_wat,
        "source_card_field": source_card_field,
        "probability_source": probability_source,
    }
    if push_probability_fraction is not None:
        if not _is_number(push_probability_fraction) \
                or not 0.0 <= float(push_probability_fraction) <= 1.0:
            raise ValueError("claimed_probability_push_invalid")
        obj["push_probability_fraction"] = float(
            push_probability_fraction)
    if odds_snapshot_id is not None:
        if not _nonempty_text(odds_snapshot_id):
            raise ValueError("claimed_probability_odds_snapshot_invalid")
        obj["odds_snapshot_id"] = odds_snapshot_id
    if source_artefact_sha256 is not None:
        if not isinstance(source_artefact_sha256, str) \
                or not _SHA256_RE.match(source_artefact_sha256):
            raise ValueError("claimed_probability_source_artefact_invalid")
        obj["source_artefact_sha256"] = source_artefact_sha256
    obj["claimed_probability_sha256"] = claimed_hash(obj)
    return obj


def validate_claimed_probability(obj, identity, chosen_engine):
    """Return (status, reason). Status is present, missing, invalid.

    Claim status is computed here, never trusted from a copied label.
    """
    if obj is None:
        return ("missing", "claimed_probability_absent")
    if not isinstance(obj, dict):
        return ("invalid", "claimed_probability_not_a_record")
    keys = set(obj)
    if keys - REQUIRED_FIELDS - OPTIONAL_FIELDS:
        return ("invalid", "claimed_probability_unknown_field")
    if REQUIRED_FIELDS - keys:
        return ("invalid", "claimed_probability_missing_field")
    if obj.get("schema_version") != SCHEMA_VERSION:
        return ("invalid", "claimed_probability_schema_invalid")
    fraction = obj.get("probability_fraction")
    if not _is_number(fraction) or not 0.0 <= float(fraction) <= 1.0:
        return ("invalid", "claimed_probability_fraction_invalid")
    pct = obj.get("confidence_pct")
    if not _is_number(pct) \
            or abs(float(pct) - float(fraction) * 100.0) > 0.0001:
        return ("invalid", "claimed_probability_percent_mismatch")
    if obj.get("scale") != SCALE:
        return ("invalid", "claimed_probability_scale_invalid")
    if obj.get("basis") not in BASES:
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
            or not 0.0 <= float(obj["push_probability_fraction"]) <= 1.0):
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
            or not _SHA256_RE.match(obj["claimed_probability_sha256"]):
        return ("invalid", "claimed_probability_hash_invalid")
    try:
        signed_identity = identity_key(obj)
        row_identity = identity_key(identity)
    except ValueError as exc:
        return ("invalid", str(exc))
    if signed_identity != row_identity:
        return ("invalid", "claimed_probability_identity_mismatch")
    if obj.get("chosen_engine") != chosen_engine:
        return ("invalid", "claimed_probability_engine_mismatch")
    try:
        digest = claimed_hash(obj)
    except (TypeError, ValueError):
        return ("invalid", "claimed_probability_hash_uncomputable")
    if obj.get("claimed_probability_sha256") != digest:
        return ("invalid", "claimed_probability_hash_mismatch")
    semantics = SOURCE_SEMANTICS.get(obj.get("probability_source"))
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


def copy_claimed_for_identity(obj, identity, chosen_engine):
    """Deep copy only on exact identity and engine match."""
    status, reason = validate_claimed_probability(
        obj, identity, chosen_engine)
    if status == "missing":
        return (None, reason)
    if reason in ("claimed_probability_identity_mismatch",
                  "claimed_probability_engine_mismatch"):
        return (None, reason)
    if status != "present":
        # Audit copies of an invalid claim still travel only on exact
        # identity and engine; scoring validation names the fault.
        try:
            if identity_key(obj) != identity_key(identity):
                return (None, "claimed_probability_identity_mismatch")
        except ValueError as exc:
            return (None, str(exc))
        if obj.get("chosen_engine") != chosen_engine:
            return (None, "claimed_probability_engine_mismatch")
    return (copy.deepcopy(obj), None)


# The only stale reasons that may ever print. The producer below
# writes exactly this pair; every reader seam restricts to it, so a
# corrupt row cannot print an invented reason label.
STALE_REASON_IDENTITY = "identity_changed_after_signing"
STALE_REASON_ENGINE = "chosen_engine_changed_after_signing"
STALE_REASONS = frozenset({STALE_REASON_IDENTITY, STALE_REASON_ENGINE})


def stale_reason_label(value):
    """Printable stale reason from a stored stale value.

    The closed pair passes exact. Absent, null, or empty string
    means no stale claim was made and returns None, so callers keep
    the absent fallback and board rows passing null keep printing
    present beside a valid stamp. Every other value is corrupt,
    falsy shapes included: false, zero, an empty list, and an empty
    record refuse by the named invalid label exactly as an
    arbitrary string, a number, or a record does, and the raw value
    never travels. Absent reaches here as null through .get, so
    value identity alone separates no claim from corrupt. Mapping a
    corrupt value to identity changed would invent which of
    identity or engine moved, so it is never mapped. A label that
    is not None also wins over any claim object standing beside it:
    the producer clears top, stamp, and final together, so a claim
    beside a stale value is contradictory and never prints present.
    """
    if isinstance(value, str) and value in STALE_REASONS:
        return value
    if value is None or (isinstance(value, str) and value == ""):
        return None
    return "claimed_probability_stale_reason_invalid"


def clear_claimed_if_changed(row, new_identity, new_chosen_engine):
    """Clear the signed claim where identity or engine changed.

    Odds-only refresh never calls this with a changed identity, so
    the object stays byte-identical there. Where nothing changed the
    row returns with the object hash unchanged.
    """
    obj = row.get("claimed_probability") if isinstance(row, dict) \
        else None
    if not isinstance(obj, dict):
        return row
    try:
        same_identity = identity_key(obj) == identity_key(new_identity)
    except ValueError:
        same_identity = False
    same_engine = obj.get("chosen_engine") == new_chosen_engine
    if same_identity and same_engine:
        return row
    stale_reason = (STALE_REASON_IDENTITY
                    if not same_identity
                    else STALE_REASON_ENGINE)
    row.pop("claimed_probability", None)
    row["claimed_probability_status"] = "missing"
    row["claimed_probability_reason"] = stale_reason
    stamp = row.get("arbiter")
    if isinstance(stamp, dict):
        stamp.pop("claimed_probability", None)
        stamp["claimed_probability_status"] = "missing"
        stamp["claimed_probability_reason"] = stale_reason
        final_pick = stamp.get("final_pick")
        if isinstance(final_pick, dict):
            final_pick.pop("claimed_probability", None)
            final_pick["claimed_probability_status"] = "missing"
            final_pick["claimed_probability_reason"] = stale_reason
    for mirror in ("confidence", "confidence_calibrated", "c_hat",
                   "p_win_pct", "confidence_source", "confidence_scale"):
        if row.get("confidence_source") == "arbiter_signed_final" \
                or mirror in ("confidence_source", "confidence_scale"):
            row.pop(mirror, None)
    row["claimed_probability_stale_reason"] = stale_reason
    return row


def card_pair(row):
    """Board card confidence pair from the signed claim only.

    Missing or invalid claim prints a null pair plus status and
    reason. The pair is never derived from verdict confidence.
    """
    obj = row.get("claimed_probability") if isinstance(row, dict) \
        else None
    identity = {}
    if isinstance(row, dict):
        identity = {
            "event_id": row.get("event_id", row.get("eventId")),
            "market": row.get("market", row.get("market_name")),
            "outcome": row.get("outcome"),
        }
        if "specifier" in row:
            identity["specifier"] = row.get("specifier")
    engine = row.get("chosen_engine") if isinstance(row, dict) else None
    if engine is None and isinstance(row, dict) \
            and isinstance(row.get("arbiter"), dict):
        engine = row["arbiter"].get("chosen_engine")
    status, reason = validate_claimed_probability(obj, identity, engine)
    label = stale_reason_label(
        row.get("claimed_probability_stale_reason")
        if isinstance(row, dict) else None)
    if label is not None:
        # Stale wins. A cleared claim prints its stale reason
        # exact, never absent; a corrupt stale value, falsy shapes
        # included, refuses by name and the raw value never prints.
        # A claim object still standing beside the stale value is
        # contradictory, since the producer clears top, stamp, and
        # final together, so it never prints present and its
        # metadata does not travel either.
        status = "missing"
        reason = label
        obj = None
    pair = {
        "confidence_pct": None,
        "confidence_fraction": None,
        "claimed_probability_status": status,
        "claimed_probability_reason": reason,
        "claimed_probability_scale": obj.get("scale")
        if isinstance(obj, dict) else None,
        "claimed_probability_basis": obj.get("basis")
        if isinstance(obj, dict) else None,
        "claimed_probability_source": obj.get("probability_source")
        if isinstance(obj, dict) else None,
        "claimed_probability_sha256": obj.get(
            "claimed_probability_sha256")
        if isinstance(obj, dict) else None,
    }
    if status == "present":
        pair["confidence_pct"] = float(obj["confidence_pct"])
        pair["confidence_fraction"] = float(obj["probability_fraction"])
    return pair


def card_corroboration(obj, card):
    """Check a printed card pair against the signed claim."""
    if card is None:
        return ("absent", "card_absent")
    if not isinstance(obj, dict) or not _is_number(
            obj.get("probability_fraction")):
        return ("invalid", "card_corroboration_claim_invalid")
    if not isinstance(card, dict):
        return ("invalid", "card_corroboration_mismatch")
    pct = card.get("confidence_pct")
    fraction = card.get("confidence_fraction")
    if not _is_number(pct) or not _is_number(fraction) \
            or abs(float(pct) - float(fraction) * 100.0) > 0.0001 \
            or abs(float(fraction)
                   - float(obj["probability_fraction"])) > 1e-9:
        return ("invalid", "card_corroboration_mismatch")
    return ("present", None)


def conflict_disclosure(signed_pct, verdict_pct):
    """Verdict percent minus signed percent, in percentage points.

    Exactly 0.05 does not disclose. Above 0.05 always discloses.
    The two numbers are never averaged.
    """
    try:
        difference_dec = (Decimal(str(verdict_pct))
                          - Decimal(str(signed_pct)))
    except (InvalidOperation, ValueError):
        difference_dec = Decimal(str(float(verdict_pct)
                                     - float(signed_pct)))
    difference = float(difference_dec)
    conflict = abs(difference_dec) > Decimal("0.05")
    return {
        "difference_percentage_points": difference,
        "conflict": conflict,
        "cause": "unknown_provenance_difference" if conflict else "none",
    }


def legacy_tracker_row(row, legacy_rows):
    """Legacy tracker rows carry no scale or source. Never pooled."""
    return {
        "legacy_rows": legacy_rows,
        "claimed_scale": None,
        "claimed_source": None,
        "claimed_scale_reason":
            "legacy_tracker_no_scale_or_source_field",
        "brier": None,
        "brier_status": "stopped",
        "log_loss": None,
    }


def summarise_claimed(rows):
    """Claimed summary over won and lost denominator rows only.

    Present rows alone enter mean, gap, Brier, and log loss, and
    only where every denominator row is present. One missing or
    invalid row makes the headline partial with Brier and log loss
    null. Unknown basis or scale stops the summary. Substitutes are
    refused by name and never fill a missing claim. Duplicate
    identity in the denominator refuses by name.
    """
    denominator = present = missing = invalid = excluded = 0
    conflicts = 0
    substitutes = []
    seen = set()
    fractions = []
    outcomes = []
    stopped = False
    for row in rows or []:
        result = row.get("result")
        if result in EXCLUDED_RESULTS or row.get("excluded"):
            excluded += 1
            continue
        if result not in ("won", "lost"):
            excluded += 1
            continue
        denominator += 1
        try:
            key = identity_key(row)
        except ValueError:
            key = (row.get("event_id"), row.get("market"),
                   row.get("specifier"), row.get("outcome"))
        if key in seen:
            raise ValueError("claimed_probability_duplicate_identity")
        seen.add(key)
        obj = row.get("claimed_probability")
        if obj is None:
            missing += 1
            for field in SUBSTITUTE_FIELDS:
                if field in row and field not in substitutes:
                    substitutes.append(field)
            continue
        status, reason = validate_claimed_probability(
            obj, row, row.get("chosen_engine"))
        if status != "present":
            invalid += 1
            if reason in ("claimed_probability_basis_unknown",
                          "claimed_probability_scale_invalid"):
                stopped = True
            continue
        present += 1
        fractions.append(float(obj["probability_fraction"]))
        outcomes.append(1.0 if result == "won" else 0.0)
        verdict_pct = row.get("verdict_confidence_pct")
        if _is_number(verdict_pct) and conflict_disclosure(
                obj["confidence_pct"], verdict_pct)["conflict"]:
            conflicts += 1
    summary = {
        "denominator": denominator,
        "present": present,
        "missing": missing,
        "invalid": invalid,
        "excluded": excluded,
        "conflict_count": conflicts,
        "scale": SCALE if present else None,
        "substitutes_refused": substitutes,
        "mean_claimed_fraction": None,
        "mean_claimed_present_subset_fraction": None,
        "mean_claimed_present_subset_n": 0,
        "mean_claimed_present_subset_label": None,
        "gap": None,
        "brier": None,
        "brier_status": "not_applicable",
        "log_loss": None,
        "log_loss_status": "not_applicable",
    }
    if denominator == 0:
        return summary
    if present:
        summary["mean_claimed_fraction"] = (
            sum(fractions) / len(fractions))
        summary["mean_claimed_present_subset_fraction"] = (
            sum(fractions) / len(fractions))
        summary["mean_claimed_present_subset_n"] = present
        summary["mean_claimed_present_subset_label"] = (
            "present subset diagnostic only, not headline"
            if present != denominator else
            "complete denominator")
    if stopped:
        summary["brier_status"] = "stopped"
        summary["log_loss_status"] = "stopped"
        return summary
    if present != denominator:
        summary["brier_status"] = "partial"
        summary["log_loss_status"] = "partial"
        return summary
    summary["gap"] = (sum(fractions) / len(fractions)
                      - sum(outcomes) / len(outcomes))
    summary["brier"] = sum(
        (f - o) ** 2 for f, o in zip(fractions, outcomes)) / denominator
    summary["brier_status"] = "complete"
    eps = 1e-15
    summary["log_loss"] = -sum(
        o * math.log(min(max(f, eps), 1 - eps))
        + (1 - o) * math.log(min(max(1 - f, eps), 1 - eps))
        for f, o in zip(fractions, outcomes)) / denominator
    summary["log_loss_status"] = "complete"
    return summary
