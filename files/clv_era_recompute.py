"""Denominator one closing line value recomputation (lane 4559 slice R1).

Historical headline picks join to closing rows by exact identity only:
eventId plus market plus specifier plus outcome. Every pick ends in one
named disposition and dispositions sum to the denominator. Arithmetic is
the existing headline form from clv.py, log of odds taken over odds
close. The eight field method stamp is a required caller input copied
from the governing method record at run entry; this module refuses a
short stamp rather than inventing a method. Era A prints per day and
pooled. Era B prints per day only and its output shape has no pooled
key at all, so no pooled era B headline can be quoted by accident.
Reconciliation against the recorded tracker block is exact on counts
and inside printed rounding on the mean, else a named finding.
"""
import math
import statistics

DISPOSITIONS = ("consumed", "missing_closing_row", "closing_unusable",
                "ambiguous_duplicate", "late_capture",
                "incomplete_outcome_set")


def _key(row):
    return (row.get("eventId"), row.get("market"),
            row.get("specifier") or "", row.get("outcome"))


def _check_stamp(stamp):
    if not isinstance(stamp, dict) or len(stamp) != 8 or \
            any(v in (None, "") for v in stamp.values()):
        raise ValueError("method_stamp_must_have_eight_named_fields")


def _odds(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) and value > 1.0 else None


def recompute_day(picks, closing_rows, method_stamp, recorded=None):
    """Recompute one day. Inputs are plain row dicts; nothing is read
    from disk and nothing is written. Returns dispositions, coverage
    with both counts, mean and median log value, share beating the
    close, and reconciliation when a recorded block is supplied."""
    _check_stamp(method_stamp)
    by_key = {}
    for row in closing_rows:
        by_key.setdefault(_key(row), []).append(row)
    dispositions = {name: 0 for name in DISPOSITIONS}
    unusable_reasons = {}
    values = []
    for pick in picks:
        rows = by_key.get(_key(pick), [])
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
        taken, close = _odds(pick.get("odds")), _odds(row.get("odds"))
        if taken is None or close is None:
            dispositions["closing_unusable"] += 1
            unusable_reasons["odds_not_lawful"] = \
                unusable_reasons.get("odds_not_lawful", 0) + 1
            continue
        dispositions["consumed"] += 1
        values.append(math.log(taken / close))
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


def _reconcile(result, recorded):
    decimals = recorded.get("decimals", 4)
    tolerance = 0.5 * (10 ** -decimals)
    counts_match = (
        recorded.get("n_with_closing") == result["coverage"]["consumed"]
        and recorded.get("denominator") == result["coverage"]["denominator"])
    mean = result["mean_log"]
    mean_match = (mean is not None
                  and isinstance(recorded.get("mean_log"), (int, float))
                  and abs(mean - recorded["mean_log"]) <= tolerance)
    return {
        "status": "match" if (counts_match and mean_match) else "finding",
        "recorded": dict(recorded),
        "recomputed_mean_log": mean,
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
