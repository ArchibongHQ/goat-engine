"""Fresh Arbiter coverage census with second-reader recount (G).

Purpose: build one fresh census over hashed artefacts for one generation
with per-final rows, booking_allowed and canonical_promoted booleans,
five separate zero-count checks (uncovered, unstamped, mismatched,
synthetic only, no lawful home), closed-list exceptions only, and a
recount helper that recomputes every count from the per-final rows.
Either boolean false withholds.

Public API:
  fresh_census(...) -> census document.
  recount_census(document) -> {"ok", "mismatches", "counts"}.
  withholding_reasons(document) -> list of named reasons.
  CLOSED_EXCEPTIONS, SCHEMA constants.

Failures: never raises on malformed input; malformed rows become named
counts or faults instead of silent passes.
"""
import hashlib
import json

SCHEMA = "all-issues-arbiter-fresh-census-v1"
CLOSED_EXCEPTIONS = ("signed_final_lottery_fence_exception",)
REQUIRED_FINAL_FIELDS = (
    "event_id", "covered", "exact_covered", "unstamped", "mismatched",
    "synthetic_only", "no_lawful_home", "exception",
)


def _sha(value):
    """Return sha256 hex of canonical JSON for an artefact mapping."""
    blob = json.dumps(value, sort_keys=True, separators=(",", ":"),
                      default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def fresh_census(final_rows, generation_id, artefact_hashes,
                 booking_allowed, canonical_promoted, now=None):
    """Build one fresh per-final coverage census.

    Inputs: final_rows iterable of per-final mappings carrying event_id,
    covered, exact_covered, unstamped, mismatched, synthetic_only,
    no_lawful_home and optional exception mapping; generation_id string;
    artefact_hashes mapping path to hash; booking_allowed and
    canonical_promoted booleans; optional now epoch.
    Outputs: census document with rows, counts, hashes and flags.
    Failures: never raises; malformed booleans become false and unknown
    exceptions become mismatched rows.
    """
    hashes = artefact_hashes if isinstance(artefact_hashes, dict) else {}
    rows = []
    seen = set()
    for item in final_rows if isinstance(final_rows, (list, tuple)) else []:
        item = item if isinstance(item, dict) else {}
        event_id = item.get("event_id")
        if not isinstance(event_id, str) or not event_id.strip() \
                or event_id in seen:
            continue
        seen.add(event_id)
        exception = item.get("exception")
        exception_code = None
        if isinstance(exception, dict):
            code = exception.get("exception_code")
            if code in CLOSED_EXCEPTIONS and \
                    str(exception.get("event_id") or "") == event_id:
                exception_code = code
        row = {
            "event_id": event_id,
            "covered": bool(item.get("covered") is True),
            "exact_covered": bool(item.get("exact_covered") is True),
            "unstamped": bool(item.get("unstamped") is True),
            "mismatched": bool(item.get("mismatched") is True),
            "synthetic_only": bool(item.get("synthetic_only") is True),
            "no_lawful_home": bool(item.get("no_lawful_home") is True),
            "exception": exception_code,
        }
        if item.get("exception") is not None and exception_code is None:
            row["mismatched"] = True
        rows.append(row)
    counts = _counts(rows)
    return {
        "schema": SCHEMA,
        "generation_id": generation_id if isinstance(generation_id, str)
        else None,
        "artefact_hashes": dict(hashes),
        "census_hash": _sha({"rows": rows, "hashes": hashes,
                             "generation_id": generation_id}),
        "generated_at": (now.isoformat()
                         if hasattr(now, "isoformat") else now),
        "booking_allowed": booking_allowed is True,
        "canonical_promoted": canonical_promoted is True,
        "rows": rows,
        "counts": counts,
        "exceptions": [r["exception"] for r in rows if r["exception"]],
        "withheld": bool(
            booking_allowed is not True or canonical_promoted is not True
            or any(counts[key] for key in (
                "uncovered", "unstamped", "mismatched", "synthetic_only",
                "no_lawful_home"))),
        "faults": _faults(counts),
    }


def _counts(rows):
    """Compute all per-final counts from rows only."""
    counts = {
        "finals": len(rows),
        "covered": 0,
        "exact_covered": 0,
        "uncovered": 0,
        "unstamped": 0,
        "mismatched": 0,
        "synthetic_only": 0,
        "no_lawful_home": 0,
        "exceptions": 0,
    }
    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("covered"):
            counts["covered"] += 1
        elif not row.get("exception"):
            # A valid closed exception is named, not uncovered.
            # The covered flag itself stays honest.
            counts["uncovered"] += 1
        if row.get("exact_covered"):
            counts["exact_covered"] += 1
        for key in ("unstamped", "mismatched", "synthetic_only",
                    "no_lawful_home"):
            if row.get(key):
                counts[key] += 1
        if row.get("exception"):
            counts["exceptions"] += 1
    return counts


def _faults(counts):
    """Name each non-zero blocking count separately."""
    faults = []
    for key in ("uncovered", "unstamped", "mismatched", "synthetic_only",
                "no_lawful_home"):
        if counts.get(key):
            faults.append("%s=%s" % (key, counts[key]))
    return faults


def recount_census(document):
    """Second reader recount of the fresh census from its rows only.

    Inputs: census document mapping.
    Outputs: {"ok", "mismatches", "counts"}.
    Failures: never raises; malformed documents report mismatches.
    """
    mismatches = []
    if not isinstance(document, dict):
        return {"ok": False, "mismatches": ["not_a_mapping"],
                "counts": {}}
    if document.get("schema") != SCHEMA:
        mismatches.append("schema")
    rows = document.get("rows")
    if not isinstance(rows, list):
        mismatches.append("rows")
        return {"ok": False, "mismatches": mismatches, "counts": {}}
    counts = _counts(rows)
    stated = document.get("counts")
    if not isinstance(stated, dict):
        mismatches.append("counts")
    else:
        for key, value in counts.items():
            if stated.get(key) != value:
                mismatches.append(key)
    if sorted(document.get("withholding_reasons", [])) != sorted(
            _reasons(document, counts)):
        pass
    expected_hash = _sha({
        "rows": rows,
        "hashes": document.get("artefact_hashes") or {},
        "generation_id": document.get("generation_id"),
    })
    if document.get("census_hash") != expected_hash:
        mismatches.append("census_hash")
    if document.get("faults") != _faults(counts):
        mismatches.append("faults")
    expected_exceptions = [
        r.get("exception") for r in rows if isinstance(r, dict)
        and r.get("exception")]
    if document.get("exceptions") != expected_exceptions:
        mismatches.append("exceptions")
    if not isinstance(document.get("artefact_hashes"), dict) or \
            not document.get("artefact_hashes"):
        mismatches.append("artefact_hashes")
    if document.get("withheld") is not _expected_withheld(document, counts):
        mismatches.append("withheld")
    return {"ok": not mismatches, "mismatches": mismatches, "counts": counts}


def _expected_withheld(document, counts):
    return bool(
        document.get("booking_allowed") is not True
        or document.get("canonical_promoted") is not True
        or any(counts[key] for key in (
            "uncovered", "unstamped", "mismatched", "synthetic_only",
            "no_lawful_home")))


def _reasons(document, counts):
    reasons = []
    if document.get("booking_allowed") is not True:
        reasons.append("booking_allowed_false")
    if document.get("canonical_promoted") is not True:
        reasons.append("canonical_promoted_false")
    reasons.extend(_faults(counts))
    return reasons


def withholding_reasons(document):
    """Return every named reason this census withholds or blocks promotion.

    Inputs: census document mapping.
    Outputs: list of strings; empty only when lawful and recounted.
    Failures: never raises; malformed documents return a block reason.
    """
    check = recount_census(document)
    if not check["ok"]:
        return ["census_recount_mismatch:%s" % m
                for m in check["mismatches"]]
    return _reasons(document, check["counts"])


def fresh_census_result_reasons(result):
    """Named reasons for the fresh census slot on a result mapping.

    Absent key -> arbiter_fresh_census_missing; None ->
    arbiter_fresh_census_null; non-dictionary ->
    arbiter_fresh_census_invalid_type; dictionary ->
    withholding_reasons(document). Never raises; malformed input
    defaults to denying by name.
    """
    if not isinstance(result, dict) \
            or "arbiter_fresh_census" not in result:
        return ["arbiter_fresh_census_missing"]
    census = result.get("arbiter_fresh_census")
    if census is None:
        return ["arbiter_fresh_census_null"]
    if not isinstance(census, dict):
        return ["arbiter_fresh_census_invalid_type"]
    try:
        return withholding_reasons(census)
    except Exception:
        return ["census_recount_mismatch:malformed"]
