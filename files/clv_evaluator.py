"""Independent evaluator for closing line value slices R1 and R2.

Lane 4559 slice R3. The evaluator recomputes both denominators from
artefact rows and the hash table, then compares its tables against
the producer tables cell by cell. It imports neither producer module
and evaluate() takes no producer input, so the producer summary is
unread by construction: a top level summary key in the producer
table is ignored by the comparison and cannot change the verdict.
The join and arithmetic are written again here on purpose. Sharing
producer code would make agreement meaningless, so this duplication
is the point of the slice, not an oversight. Denominators never
blend. Era B output has no pooled key. Disagreement stops the claim;
both tables stay with the caller and nothing is overwritten.
"""
import hashlib
import math
import statistics

DISPOSITIONS = ("consumed", "missing_closing_row", "closing_unusable",
                "ambiguous_duplicate", "late_capture",
                "incomplete_outcome_set")
BOOKED_DISPOSITIONS = DISPOSITIONS + ("reload_price_missing",)
MAX_CELLS = 100000
MAX_DEPTH = 12
FLOAT_TOLERANCE = 1e-12
# Recorded rounding decimals beyond this range are not a rounding
# claim, they are a tolerance widening attempt; see _reconcile.
MAX_DECIMALS = 12
# Disagreement paths are printed by callers, so the display form is
# bounded and control characters never ride into a log line. Cell
# identity stays exact internally; only the label is bounded.
MAX_DISPLAY_PATH = 160


def _key(row):
    return (row.get("eventId"), row.get("market"),
            row.get("specifier") or "", row.get("outcome"))


def _check_stamp(stamp):
    if not isinstance(stamp, dict) or len(stamp) != 8 or \
            any(v in (None, "") for v in stamp.values()):
        raise ValueError("method_stamp_must_have_eight_named_fields")


def _finite_float(value):
    """Finite float for a plain number, else None. A huge integer
    that cannot convert reads None, never raises: hostile numeric
    input must disagree or count unusable, not crash the checker
    into silence (lane 5043)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        value = float(value)
    except OverflowError:
        return None
    return value if math.isfinite(value) else None


def _odds(value):
    value = _finite_float(value)
    return value if value is not None and value > 1.0 else None


def _join(taken_odds, key, by_key, dispositions, unusable_reasons):
    """One denominator row against the closing rows. Returns the log
    value when consumed, else None, counting its one disposition."""
    rows = by_key.get(key, [])
    if not rows:
        dispositions["missing_closing_row"] += 1
        return None
    if len(rows) > 1:
        dispositions["ambiguous_duplicate"] += 1
        return None
    row = rows[0]
    if not row.get("usable"):
        dispositions["closing_unusable"] += 1
        reason = row.get("unusable_reason") or "unusable_unstated"
        unusable_reasons[reason] = unusable_reasons.get(reason, 0) + 1
        return None
    retrieved, kickoff = row.get("retrieved_at"), row.get("kickoff_utc")
    if not retrieved or not kickoff or retrieved >= kickoff:
        dispositions["late_capture"] += 1
        return None
    if row.get("outcome_set_complete") is False:
        dispositions["incomplete_outcome_set"] += 1
        return None
    close = _odds(row.get("odds"))
    if taken_odds is None or close is None:
        dispositions["closing_unusable"] += 1
        unusable_reasons["odds_not_lawful"] = \
            unusable_reasons.get("odds_not_lawful", 0) + 1
        return None
    dispositions["consumed"] += 1
    return math.log(taken_odds / close)


def _summarise(dispositions, unusable_reasons, denominator, values,
               method_stamp):
    assert sum(dispositions.values()) == denominator
    return {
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


def _by_key(closing_rows):
    by_key = {}
    for row in closing_rows:
        by_key.setdefault(_key(row), []).append(row)
    return by_key


def _reconcile(result, recorded):
    # Recorded fields are artefact supplied, so each is validated
    # before use (lane 5043): decimals must be a plain integer in
    # a small named range or the tolerance itself is the attack,
    # counts must be plain integers so True never matches 1, and
    # the recorded mean must convert to a finite float. Anything
    # else is a finding, never a match and never a crash.
    if not isinstance(recorded, dict):
        recorded = {}
    decimals = recorded.get("decimals", 4)
    decimals_lawful = (type(decimals) is int
                       and 0 <= decimals <= MAX_DECIMALS)
    tolerance = 0.5 * (10 ** -decimals) if decimals_lawful else None
    counts_match = (
        type(recorded.get("n_with_closing")) is int
        and recorded.get("n_with_closing") == result["coverage"]["consumed"]
        and type(recorded.get("denominator")) is int
        and recorded.get("denominator") == result["coverage"]["denominator"])
    mean = result["mean_log"]
    recorded_mean = _finite_float(recorded.get("mean_log"))
    mean_match = (mean is not None and tolerance is not None
                  and recorded_mean is not None
                  and abs(mean - recorded_mean) <= tolerance)
    return {
        "status": "match" if (counts_match and mean_match) else "finding",
        "recorded": dict(recorded),
        "recomputed_mean_log": mean,
        "recomputed_n_with_closing": result["coverage"]["consumed"],
        "recomputed_denominator": result["coverage"]["denominator"],
    }


def _evaluate_booked_day(leg_rows, closing_rows, method_stamp):
    by_key = _by_key(closing_rows)
    legs, unbooked, duplicates = {}, 0, 0
    for row in leg_rows:
        if row.get("booked") is not True:
            unbooked += 1
            continue
        key = _key(row)
        if key in legs:
            duplicates += 1
            continue
        legs[key] = row
    dispositions = {name: 0 for name in BOOKED_DISPOSITIONS}
    unusable_reasons, values = {}, []
    for key, leg in legs.items():
        taken = _odds(leg.get("reload_odds"))
        if taken is None:
            dispositions["reload_price_missing"] += 1
            continue
        value = _join(taken, key, by_key, dispositions, unusable_reasons)
        if value is not None:
            values.append(value)
    result = {"denominator_basis": "due_booked_legs_canonical_identity_once",
              "price_basis": "reload_verified_booked_price_only"}
    result.update(_summarise(dispositions, unusable_reasons, len(legs),
                             values, method_stamp))
    # Producer field order differs; cell comparison is by path, and
    # the two count fields sit beside coverage in its shape.
    result["unbooked_rows_named"] = unbooked
    result["duplicate_legs_counted_once"] = duplicates
    return result


def evaluate(days, era, method_stamp, recorded_by_day=None,
             booked_days=None):
    """Recompute from artefact rows only. days and booked_days map
    date to (rows, closing_rows). Nothing producer shaped is read."""
    if era not in ("A", "B"):
        raise ValueError("era_must_be_A_or_B")
    _check_stamp(method_stamp)
    recorded_by_day = recorded_by_day or {}
    per_day = {}
    for date in sorted(days):
        picks, closing_rows = days[date]
        by_key = _by_key(closing_rows)
        dispositions = {name: 0 for name in DISPOSITIONS}
        unusable_reasons, values = {}, []
        for pick in picks:
            value = _join(_odds(pick.get("odds")), _key(pick), by_key,
                          dispositions, unusable_reasons)
            if value is not None:
                values.append(value)
        result = _summarise(dispositions, unusable_reasons, len(picks),
                            values, method_stamp)
        if date in recorded_by_day:
            result["reconciliation"] = _reconcile(
                result, recorded_by_day[date])
        per_day[date] = result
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
    if booked_days is not None:
        result["booked_legs"] = {
            date: _evaluate_booked_day(legs, rows, method_stamp)
            for date, (legs, rows) in sorted(booked_days.items())}
    return result


def check_hash_table(expected, contents):
    """Hash gate. expected maps artefact name to sha256 hex of stored
    bytes, contents maps name to those bytes. Any mismatch or missing
    artefact is a stop finding, never repaired by picking another
    file. Extra contents are named, not read. Malformed shapes
    stop by name too (lane 5043): a non table expected or
    contents, or contents that are not bytes, never raise and
    never match."""
    if not isinstance(expected, dict):
        return {"status": "stop", "checked": 0, "matched": 0,
                "mismatched": [], "missing": [], "extra_named": [],
                "shape": "expected_must_be_a_table"}
    if not isinstance(contents, dict):
        return {"status": "stop", "checked": len(expected),
                "matched": 0, "mismatched": [],
                "missing": sorted(expected, key=str),
                "extra_named": [],
                "shape": "contents_must_be_a_table"}
    mismatched, missing = [], []
    for name in sorted(expected, key=str):
        if name not in contents:
            missing.append(name)
        elif not isinstance(contents[name],
                            (bytes, bytearray, memoryview)) or \
                hashlib.sha256(contents[name]).hexdigest() != expected[name]:
            mismatched.append(name)
    return {
        "status": "match" if not mismatched and not missing else "stop",
        "checked": len(expected),
        "matched": len(expected) - len(mismatched) - len(missing),
        "mismatched": mismatched,
        "missing": missing,
        "extra_named": sorted(set(contents) - set(expected), key=str),
    }


def _flatten(table, prefix, cells, depth):
    """Cells keyed by the exact path segment tuple. Each segment
    carries its kind, so a dotted key, an integer key, a boolean
    key and a list index never collide with a nested path or with
    each other. Joining segments with dots happens only when a
    disagreement path is printed."""
    if depth > MAX_DEPTH:
        raise ValueError("table_too_deep_to_compare")
    if isinstance(table, dict):
        if not table:
            cells[prefix] = table
        for name in sorted(table, key=str):
            if depth == 0 and name == "summary":
                continue
            segment = (type(name).__name__, name)
            _flatten(table[name], prefix + (segment,), cells, depth + 1)
    elif isinstance(table, (list, tuple)):
        if not table:
            cells[prefix] = list(table)
        for index, item in enumerate(table):
            _flatten(item, prefix + (("index", index),), cells, depth + 1)
    else:
        cells[prefix] = table
    if len(cells) > MAX_CELLS:
        raise ValueError("table_too_large_to_compare")
    return cells


def _display_path(path):
    # Display only: control characters become "?" and the label is
    # bounded, so a recorded key cannot inject log lines or flood
    # a report (lane 5043). Honest short paths read as before.
    shown = ".".join(
        "".join(char if char.isprintable() else "?"
                for char in str(segment[1]))
        for segment in path)
    if len(shown) > MAX_DISPLAY_PATH:
        shown = shown[:MAX_DISPLAY_PATH - 3] + "..."
    return shown


def _cells_agree(left, right):
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, float) or isinstance(right, float):
        # Bounded conversion (lane 5043): a huge integer beside a
        # float disagrees, it never raises OverflowError.
        left_float = _finite_float(left)
        right_float = _finite_float(right)
        return (left_float is not None and right_float is not None
                and abs(left_float - right_float) <= FLOAT_TOLERANCE)
    return type(left) is type(right) and left == right


def compare_tables(evaluator_tables, producer_tables):
    """Cell by cell comparison. A producer summary key is ignored.
    Missing and extra cells disagree by path. Returns counts and
    every disagreement with both values; agreement is the only
    status that lets a claim proceed."""
    if not isinstance(evaluator_tables, dict):
        raise ValueError("evaluator_tables_must_be_a_table")
    mine = _flatten(evaluator_tables, (), {}, 0)
    theirs = _flatten(producer_tables, (), {}, 0) \
        if isinstance(producer_tables, dict) else {(): producer_tables}
    disagreements = []
    for path in sorted(set(mine) | set(theirs),
                       key=lambda p: (_display_path(p), repr(p))):
        shown = _display_path(path)
        if path not in theirs:
            disagreements.append({"path": shown, "evaluator": mine[path],
                                  "producer": None, "kind": "missing"})
        elif path not in mine:
            disagreements.append({"path": shown, "evaluator": None,
                                  "producer": theirs[path], "kind": "extra"})
        elif not _cells_agree(mine[path], theirs[path]):
            disagreements.append({"path": shown, "evaluator": mine[path],
                                  "producer": theirs[path],
                                  "kind": "value"})
    compared = len(set(mine) | set(theirs))
    return {
        "status": "agree" if not disagreements else "disagree",
        "cells_compared": compared,
        "cells_agreed": compared - len(disagreements),
        "cells_disagreed": len(disagreements),
        "disagreements": disagreements,
    }
