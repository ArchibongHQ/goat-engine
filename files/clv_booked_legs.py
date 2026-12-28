"""Denominator two closing line value recomputation (lane 4559 slice R2).

Due booked legs are counted once by canonical identity: eventId plus
market plus specifier plus outcome, each field plain typed so 1, True
and 1.0 never match each other, however many slips carry the leg, and
event, market and outcome text must carry a visible character so
blank or invisible text never invents an identity. The price basis is the reload-verified booked
price only; a built price
never substitutes, and a leg with no lawful reload price is named
reload_price_missing. Unbooked rows are named and never enter the
denominator. Malformed booked legs stay in the denominator under a
named disposition and never crash the day or consume. Capture times
compare as instants with offsets honoured, and a malformed or
timezone-free time reads late capture. Backup, repair and superseded
artefact variants are refused as inputs by name, and the refusal
never echoes the raw name. Unusable reason keys are bounded in text
and count with an overflow bucket. This denominator is separate from
the headline pick denominator in clv_era_recompute and never blends
with it. Arithmetic is the existing headline form, log of odds taken
over odds close, computed as a difference of logs so lawful odds
cannot overflow the ratio. The eight field method stamp is a required
caller input with named text fields.
"""
import datetime
import math
import statistics
import unicodedata

DISPOSITIONS = ("consumed", "missing_closing_row", "closing_unusable",
                "ambiguous_duplicate", "late_capture",
                "incomplete_outcome_set", "reload_price_missing")

REFUSED_INPUT_TOKENS = ("old", "bak")
REFUSED_INPUT_JOINED = ("backup", "repair", "supersed", "copy",
                        "preverifier")
# Characters that show nothing on their own beside the control,
# format, separator and mark categories: braille blank and the
# Hangul filler code points.
INVISIBLE_CHARS = frozenset("\u2800\u3164\uffa0\u115f\u1160")

MAX_ODDS = 1000000
MAX_REASON_CHARS = 120
MAX_REASON_KEYS = 16
OTHER_REASONS = "other_reasons"


def _identity_field(value, allow_int=False, allow_blank=False):
    """One identity field as a typed key part, or None when malformed.

    Text fields must be plain strings carrying at least one visible
    character, a character whose unicode category is not control,
    format, separator or mark (a mark needs a base character to
    show) and not a braille blank or Hangul filler, unless blank is
    lawful for the field, so blank or invisible text never invents an
    identity that joins. The event identity may also be a plain
    integer. The type name rides in the key so values that compare
    equal across types never join.
    """
    if type(value) is str:
        if not allow_blank and not any(
                ch not in INVISIBLE_CHARS
                and unicodedata.category(ch)[0] not in "CZM"
                for ch in value):
            return None
        return ("str", value)
    if allow_int and type(value) is int:
        return ("int", value)
    return None


def _key(row):
    """Exact typed join key for a row, or None when the row is not a
    plain dict with plain typed identity fields. A specifier of None
    reads as the blank specifier; any other non-text specifier is
    malformed and never matches blank."""
    if type(row) is not dict:
        return None
    specifier = row.get("specifier")
    if specifier is None:
        specifier = ""
    parts = (_identity_field(row.get("eventId"), allow_int=True),
             _identity_field(row.get("market")),
             _identity_field(specifier, allow_blank=True),
             _identity_field(row.get("outcome")))
    if any(part is None for part in parts):
        return None
    return parts


def _check_stamp(stamp):
    if type(stamp) is not dict or len(stamp) != 8 or any(
            type(k) is not str or not k.strip()
            or type(v) is not str or not v.strip()
            for k, v in stamp.items()):
        raise ValueError("method_stamp_must_have_eight_named_fields")


def _check_input_names(names):
    """Input names must be a list or tuple of plain text. Anything
    else, and any refused variant marker, raises by shape name only,
    never echoing the raw name into the error.

    Matching is normalised so separator choice cannot evade it:
    the name is NFKC folded so fullwidth letters read plain, format
    and control characters are removed, the name is split on non
    alphanumeric separators, any consecutive run of tokens whose
    joined form equals old or bak once unicode decimal digit edges
    are stripped refuses, so old2, 2old, bak2026, o.l.d, b_a_k and
    an Arabic-Indic digit edge refuse, and the joined
    token form refuses backup, repair, the stem supersed so
    supersede, superseded and superseding refuse, copy and
    preverifier however they were separated. Honest names such as
    booking.json, golden.json and bakery.json stay kept, because
    old and bak only refuse as a whole token run once digit edges
    are gone, never inside a longer honest token.
    """
    if type(names) not in (list, tuple) or any(
            type(name) is not str for name in names):
        raise ValueError("input_names_must_be_list_of_text")
    for name in names:
        folded = unicodedata.normalize("NFKC", name).lower()
        cleaned = "".join(
            ch for ch in folded
            if unicodedata.category(ch)[0] != "C")
        tokens = []
        current = []
        for ch in cleaned:
            if ch.isalnum():
                current.append(ch)
            elif current:
                tokens.append("".join(current))
                current = []
        if current:
            tokens.append("".join(current))
        joined = "".join(tokens)
        # Token cores with unicode decimal digit edges stripped, so a
        # split run o, l, d and a digit edged token read the same.
        # Digit only tokens drop out. A run is at most three cores,
        # because old and bak are three letters, so the scan stays
        # linear in the number of tokens.
        cores = []
        for token in tokens:
            start, end = 0, len(token)
            while start < end and token[start].isdecimal():
                start += 1
            while end > start and token[end - 1].isdecimal():
                end -= 1
            if end > start:
                cores.append(token[start:end])
        split_refused = any(
            "".join(cores[i:i + span]) in REFUSED_INPUT_TOKENS
            for i in range(len(cores))
            for span in (1, 2, 3))
        if split_refused \
                or any(marker in joined
                       for marker in REFUSED_INPUT_JOINED):
            raise ValueError("refused_input_variant")


def _odds(value):
    """Lawful odds as a float, or None. Magnitude is bounded before
    any float conversion so a huge integer cannot overflow."""
    if type(value) is int:
        if not 1 < value <= MAX_ODDS:
            return None
        return float(value)
    if type(value) is float and math.isfinite(value) \
            and 1.0 < value <= MAX_ODDS:
        return value
    return None


def _instant(value):
    """A timezone-aware instant from plain ISO text, or None.

    Malformed text, non-text and timezone-free text all read None so
    the caller refuses the capture by name instead of comparing text.
    """
    if type(value) is not str or not value or len(value) > 64:
        return None
    text = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
    try:
        parsed = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def _reason(value):
    """Bounded clean unusable reason text, or the unstated name.

    Control, format and separator characters never ride into the
    result, and a non-text reason never crashes the count.
    """
    if type(value) is not str:
        return "unusable_unstated"
    cleaned = "".join(
        ch for ch in value.strip()
        if unicodedata.category(ch)[0] not in "CZ")
    return cleaned[:MAX_REASON_CHARS] or "unusable_unstated"


def _count_reason(reasons, reason):
    """Count one unusable reason with bounded distinct keys.

    At most MAX_REASON_KEYS named reasons ride in the result; further
    distinct reasons fold into the other_reasons bucket so the total
    count and the dispositions stay exact while volume stays bounded.
    """
    if reason not in reasons and len(reasons) >= MAX_REASON_KEYS:
        reason = OTHER_REASONS
    reasons[reason] = reasons.get(reason, 0) + 1


def recompute_booked_legs(leg_rows, closing_rows, method_stamp,
                          input_names=()):
    """Recompute one day of due booked legs. leg_rows are plain dicts
    from the booking and journal artefacts; a row is booked only when
    booked is exactly True. Duplicate canonical identities count once,
    first booked row wins, later duplicates are counted by name.
    Malformed booked legs have no identity to dedupe, so each stays
    in the denominator as missing_closing_row. Nothing is read from
    disk and nothing is written."""
    _check_stamp(method_stamp)
    _check_input_names(input_names)
    leg_rows = leg_rows if type(leg_rows) in (list, tuple) else []
    closing_rows = closing_rows if type(closing_rows) in (list, tuple) \
        else []
    by_key = {}
    for row in closing_rows:
        key = _key(row)
        if key is not None:
            by_key.setdefault(key, []).append(row)
    legs = {}
    malformed_booked = 0
    unbooked = 0
    duplicate_legs = 0
    for row in leg_rows:
        if type(row) is not dict or row.get("booked") is not True:
            unbooked += 1
            continue
        key = _key(row)
        if key is None:
            malformed_booked += 1
            continue
        if key in legs:
            duplicate_legs += 1
            continue
        legs[key] = row
    dispositions = {name: 0 for name in DISPOSITIONS}
    dispositions["missing_closing_row"] += malformed_booked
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
        if row.get("usable") is not True:
            dispositions["closing_unusable"] += 1
            _count_reason(unusable_reasons,
                          _reason(row.get("unusable_reason")))
            continue
        retrieved = _instant(row.get("retrieved_at"))
        kickoff = _instant(row.get("kickoff_utc"))
        if retrieved is None or kickoff is None or retrieved >= kickoff:
            dispositions["late_capture"] += 1
            continue
        if row.get("outcome_set_complete") is not True:
            dispositions["incomplete_outcome_set"] += 1
            continue
        close = _odds(row.get("odds"))
        if close is None:
            dispositions["closing_unusable"] += 1
            _count_reason(unusable_reasons, "odds_not_lawful")
            continue
        dispositions["consumed"] += 1
        values.append(math.log(taken) - math.log(close))
    denominator = len(legs) + malformed_booked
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
