"""Denominator two closing line value recomputation (lane 4559 slice R2).

Due booked legs are counted once by canonical identity: eventId plus
market plus specifier plus outcome, however many slips carry the leg.
The price basis is the reload-verified booked price only; a built price
never substitutes, and a leg with no lawful reload price is named
reload_price_missing. Unbooked rows are named and never enter the
denominator. Backup, repair and superseded artefact variants are
refused as inputs by name. This denominator is separate from the
headline pick denominator in clv_era_recompute and never blends with
it. Arithmetic is the existing headline form, log of odds taken over
odds close. The eight field method stamp is a required caller input.
"""
import math
import statistics

DISPOSITIONS = ("consumed", "missing_closing_row", "closing_unusable",
                "ambiguous_duplicate", "late_capture",
                "incomplete_outcome_set", "reload_price_missing")

REFUSED_INPUT_MARKERS = ("backup", "repair", "superseded", "pre_verifier",
                         "pre-verifier", ".bak", "_old", "copy")


def _key(row):
    return (row.get("eventId"), row.get("market"),
            row.get("specifier") or "", row.get("outcome"))


def _check_stamp(stamp):
    if not isinstance(stamp, dict) or len(stamp) != 8 or \
            any(v in (None, "") for v in stamp.values()):
        raise ValueError("method_stamp_must_have_eight_named_fields")


def _check_input_names(names):
    for name in names or ():
        lowered = str(name).lower()
        if any(marker in lowered for marker in REFUSED_INPUT_MARKERS):
            raise ValueError("refused_input_variant:%s" % name)


def _odds(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) and value > 1.0 else None


def recompute_booked_legs(leg_rows, closing_rows, method_stamp,
                          input_names=()):
    """Recompute one day of due booked legs. leg_rows are plain dicts
    from the booking and journal artefacts; a row is booked only when
    booked is exactly True. Duplicate canonical identities count once,
    first booked row wins, later duplicates are counted by name.
    Nothing is read from disk and nothing is written."""
    _check_stamp(method_stamp)
    _check_input_names(input_names)
    by_key = {}
    for row in closing_rows:
        by_key.setdefault(_key(row), []).append(row)
    legs = {}
    unbooked = 0
    duplicate_legs = 0
    for row in leg_rows:
        if row.get("booked") is not True:
            unbooked += 1
            continue
        key = _key(row)
        if key in legs:
            duplicate_legs += 1
            continue
        legs[key] = row
    dispositions = {name: 0 for name in DISPOSITIONS}
    unusable_reasons = {}
    values = []
    for key, leg in legs.items():
        taken = _odds(leg.get("reload_odds"))
        if taken is None:
            dispositions["reload_price_missing"] += 1
            continue
        rows = by_key.get(key, [])
        if not rows:
            dispositions["missing_closing_row"] += 1
            continue
        if len(rows) > 1:
            dispositions["ambiguous_duplicate"] += 1
            continue
        row = rows[0]
        if not row.get("usable"):
            dispositions["closing_unusable"] += 1
            reason = row.get("unusable_reason") or "unusable_unstated"
            unusable_reasons[reason] = unusable_reasons.get(reason, 0) + 1
            continue
        retrieved, kickoff = row.get("retrieved_at"), row.get("kickoff_utc")
        if not retrieved or not kickoff or retrieved >= kickoff:
            dispositions["late_capture"] += 1
            continue
        if row.get("outcome_set_complete") is False:
            dispositions["incomplete_outcome_set"] += 1
            continue
        close = _odds(row.get("odds"))
        if close is None:
            dispositions["closing_unusable"] += 1
            unusable_reasons["odds_not_lawful"] = \
                unusable_reasons.get("odds_not_lawful", 0) + 1
            continue
        dispositions["consumed"] += 1
        values.append(math.log(taken / close))
    denominator = len(legs)
    assert sum(dispositions.values()) == denominator
    return {
        "denominator_basis": "due_booked_legs_canonical_identity_once",
        "price_basis": "reload_verified_booked_price_only",
        "dispositions": dispositions,
        "unusable_reasons": unusable_reasons,
        "unbooked_rows_named": unbooked,
        "duplicate_legs_counted_once": duplicate_legs,
        "coverage": {"consumed": dispositions["consumed"],
                     "denominator": denominator},
        "mean_log": (sum(values) / len(values)) if values else None,
        "median_log": statistics.median(values) if values else None,
        "share_beating_close": (
            sum(1 for v in values if v > 0) / len(values)) if values else None,
        "method_stamp": dict(method_stamp),
    }
