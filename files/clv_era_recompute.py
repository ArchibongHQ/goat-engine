"""Denominator one closing line value recomputation (lane 4559 slice R1).

Historical headline picks join to closing rows by exact identity only:
eventId plus market plus specifier plus outcome, each field plain typed
so 1, True and 1.0 never match each other. Every pick ends in one
named disposition and dispositions sum to the denominator; malformed
rows take a named disposition and never crash the day. Arithmetic is
the existing headline form from clv.py, log of odds taken over odds
close, computed as a difference of logs so lawful odds cannot overflow
the ratio. Capture times compare as instants with offsets honoured,
and a malformed or timezone-free time reads late capture. The eight
field method stamp is a required caller input copied from the
governing method record at run entry; this module refuses a short
stamp or a stamp whose fields are not named text rather than inventing
a method. Era A prints per day and pooled. Era B prints per day only
and its output shape has no pooled key at all, so no pooled era B
headline can be quoted by accident. Reconciliation against the
recorded tracker block is exact on plain integer counts and inside
printed rounding on the mean, with decimals a plain integer from 0 to
12; any other recorded shape is a named finding, never a match, and
the recorded echo is bounded in entries, keys and values. Unusable
reason keys are bounded by count with an overflow bucket, so result
volume never grows with hostile row count.
"""
import datetime
import math
import statistics
import unicodedata

DISPOSITIONS = ("consumed", "missing_closing_row", "closing_unusable",
                "ambiguous_duplicate", "late_capture",
                "incomplete_outcome_set")

MAX_ODDS = 1000000
MAX_DECIMALS = 12
MAX_REASON_CHARS = 120
MAX_ECHO_ENTRIES = 16
MAX_ECHO_CHARS = 120
MAX_REASON_KEYS = 16
OTHER_REASONS = "other_reasons"


def _identity_field(value, allow_int=False):
    """One identity field as a typed key part, or None when malformed.

    Text fields must be plain strings. The event identity may also be
    a plain integer. The type name rides in the key so values that
    compare equal across types never join.
    """
    if type(value) is str:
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
             _identity_field(specifier),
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


def recompute_day(picks, closing_rows, method_stamp, recorded=None):
    """Recompute one day. Inputs are plain row dicts; nothing is read
    from disk and nothing is written. Returns dispositions, coverage
    with both counts, mean and median log value, share beating the
    close, and reconciliation when a recorded block is supplied.
    Malformed picks and closing rows take named dispositions and are
    never consumed."""
    _check_stamp(method_stamp)
    picks = picks if type(picks) in (list, tuple) else []
    closing_rows = closing_rows if type(closing_rows) in (list, tuple) else []
    by_key = {}
    for row in closing_rows:
        key = _key(row)
        if key is not None:
            by_key.setdefault(key, []).append(row)
    dispositions = {name: 0 for name in DISPOSITIONS}
    unusable_reasons = {}
    values = []
    for pick in picks:
        key = _key(pick)
        rows = by_key.get(key, []) if key is not None else []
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
        if row.get("outcome_set_complete", True) is not True:
            dispositions["incomplete_outcome_set"] += 1
            continue
        taken, close = _odds(pick.get("odds")), _odds(row.get("odds"))
        if taken is None or close is None:
            dispositions["closing_unusable"] += 1
            _count_reason(unusable_reasons, "odds_not_lawful")
            continue
        dispositions["consumed"] += 1
        values.append(math.log(taken) - math.log(close))
    denominator = len(picks)
    assert sum(dispositions.values()) == denominator
    result = {
        "dispositions": dispositions,
        "unusable_reasons": unusable_reasons,
        "coverage": {"consumed": dispositions["consumed"],
                     "denominator": denominator},
        "mean_log": (sum(values) / len(values)) if values else None,
        "median_log": statistics.median(values) if values else None,
        "share_beating_close": (
            sum(1 for v in values if v > 0) / len(values)) if values else None,
        "method_stamp": dict(method_stamp),
    }
    if recorded is not None:
        result["reconciliation"] = _reconcile(result, recorded)
    return result


def _echo(recorded):
    """Bounded echo of the recorded block for the finding record.

    Only plain bounded values ride back; anything else reads as its
    shape name so hostile text or huge values never echo whole. A key
    rides only when it is already clean bounded text; any other key
    reads as the hostile_key shape name, never raw.
    """
    if type(recorded) is not dict:
        return {"shape": type(recorded).__name__}
    echo = {}
    for key in list(recorded)[:MAX_ECHO_ENTRIES]:
        if type(key) is not str:
            continue
        echo_key = key if len(key) <= MAX_ECHO_CHARS \
            and key == _reason(key) else "hostile_key"
        value = recorded[key]
        if type(value) is int and abs(value) <= MAX_ODDS:
            echo[echo_key] = value
        elif type(value) is float and math.isfinite(value) \
                and abs(value) <= MAX_ODDS:
            echo[echo_key] = value
        elif type(value) is str:
            echo[echo_key] = _reason(value)
        else:
            echo[echo_key] = {"shape": type(value).__name__}
    return echo


def _reconcile(result, recorded):
    """Match only on a plain recorded block: plain integer counts,
    decimals a plain integer from 0 to 12, mean a plain finite
    number inside printed rounding. Every other shape is a finding."""
    match = False
    if type(recorded) is dict:
        decimals = recorded.get("decimals", 4)
        counts = (recorded.get("n_with_closing"),
                  recorded.get("denominator"))
        recorded_mean = recorded.get("mean_log")
        mean = result["mean_log"]
        if type(decimals) is int and 0 <= decimals <= MAX_DECIMALS \
                and all(type(c) is int and c >= 0 for c in counts) \
                and counts == (result["coverage"]["consumed"],
                               result["coverage"]["denominator"]) \
                and mean is not None \
                and type(recorded_mean) in (int, float) \
                and abs(recorded_mean) <= MAX_ODDS \
                and math.isfinite(recorded_mean):
            tolerance = 0.5 * (10 ** -decimals)
            match = abs(mean - recorded_mean) <= tolerance
    return {
        "status": "match" if match else "finding",
        "recorded": _echo(recorded),
        "recomputed_mean_log": result["mean_log"],
        "recomputed_n_with_closing": result["coverage"]["consumed"],
        "recomputed_denominator": result["coverage"]["denominator"],
    }


def recompute_era(days, era, method_stamp, recorded_by_day=None):
    """days maps date to (picks, closing_rows). Era A adds a pooled
    table over consumed rows. Era B has no pooled key by construction."""
    if era not in ("A", "B"):
        raise ValueError("era_must_be_A_or_B")
    recorded_by_day = recorded_by_day or {}
    per_day = {}
    for date in sorted(days):
        picks, closing_rows = days[date]
        per_day[date] = recompute_day(
            picks, closing_rows, method_stamp,
            recorded=recorded_by_day.get(date))
    result = {"era": era, "per_day": per_day}
    if era == "A":
        consumed = sum(d["coverage"]["consumed"] for d in per_day.values())
        denominator = sum(d["coverage"]["denominator"]
                          for d in per_day.values())
        weighted = sum(d["mean_log"] * d["coverage"]["consumed"]
                       for d in per_day.values() if d["mean_log"] is not None)
        result["pooled"] = {
            "coverage": {"consumed": consumed, "denominator": denominator},
            "mean_log": (weighted / consumed) if consumed else None,
        }
    return result
