"""Per-fixture judge ledger and second-reader recount (E3).

Purpose: write one judge_ledger.json sidecar per Arbiter pass with one
row per fixture carrying identity, kickoff, both engine picks, route,
outcome, attempts, signed final, authority stamp, gate reason, degraded
marker, and latency and cost where unknown is named "unknown" and never
zero-filled. Counts reconcile from ledger rows and a second reader recount
is exposed. Peter rule 31 Dec 2026: fewer than three distinct
model-decided fixtures is a warning quality signal, labelled
degraded, no judge claim, not a booking blocker.

Public API:
  build_ledger(result, generation_id=None) -> ledger document.
  write_ledger(run_dir, result, generation_id=None, early=False) -> doc.
  recount_ledger(document) -> {"ok", "mismatches", "summary"}.
  MINIMUM_DISTINCT_DECIDED = 3, MINIMUM_SOURCE, SCHEMA constants.

Failures: write_ledger raises OSError on unwritable paths. build_ledger
tolerates malformed fixture rows by naming them unknown instead of
crashing; missing latency or cost is never coerced to zero.
"""
import copy
import datetime
import json
import math
import os
import tempfile

SCHEMA = "arbiter-judge-ledger-v1"
MINIMUM_DISTINCT_DECIDED = 3
MINIMUM_SOURCE = "fixed_peter_minimum_three_distinct_decided"
PRIMARY_ROUTES = ("gemini_testing",)
DEGRADED = "deterministic_fallback_degraded"
NIGERIAN_OFFSET = datetime.timezone(datetime.timedelta(hours=1))
REQUIRED_ROW_FIELDS = (
    "event_id", "kickoff", "kickoff_wat", "buffer_state",
    "goat_pick", "oracle_pick", "route", "signing_route",
    "outcome", "attempts", "retry_cause", "signed_final",
    "authority_stamp", "gate_reason", "degraded", "degraded_cause",
    "model_decided", "route_family", "latency_ms", "cost",
)


def _kickoff_wat(value):
    """Render a kickoff stamp in Nigerian time (WAT, UTC+1).

    Inputs: epoch seconds int/float, ISO 8601 string, or mapping with
    kickoff/kickoff_wat/kickoff_ts.
    Outputs: ISO 8601 string with +01:00 offset, or "unknown" when the
    stamp is missing or malformed. Never raises.
    """
    if isinstance(value, dict):
        value = value.get("kickoff_wat") or value.get("kickoff_ts") \
            or value.get("kickoff") or value.get("start_time")
    moment = None
    if isinstance(value, (int, float)) and not isinstance(value, bool) \
            and math.isfinite(float(value)):
        try:
            moment = datetime.datetime.fromtimestamp(
                float(value), tz=NIGERIAN_OFFSET)
        except (OSError, OverflowError, ValueError):
            return "unknown"
    elif isinstance(value, str) and value.strip():
        text = value.strip().replace("Z", "+00:00")
        try:
            parsed = datetime.datetime.fromisoformat(text)
        except ValueError:
            return "unknown"
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=NIGERIAN_OFFSET)
        moment = parsed.astimezone(NIGERIAN_OFFSET)
    if moment is None:
        return "unknown"
    return moment.isoformat(timespec="seconds")


def _buffer_state(fixture, result, event):
    """Name the buffer state for one fixture without guessing."""
    for source in (fixture, fixture.get("record")
                   if isinstance(fixture.get("record"), dict) else {}):
        if isinstance(source, dict):
            explicit = source.get("buffer_state") \
                or source.get("kickoff_buffer_state") \
                or source.get("buffer_status")
            if isinstance(explicit, str) and explicit.strip():
                return explicit.strip()
    result = result if isinstance(result, dict) else {}
    excluded = result.get("buffer_excluded_event_ids")
    entries = result.get("buffer_exclusions")
    if isinstance(excluded, list) and event is not None \
            and str(event) in {str(item) for item in excluded}:
        return "buffer_excluded"
    if entries is None and excluded is None:
        return "unknown"
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, dict) \
                    and str(entry.get("event_id")) == str(event):
                return "buffer_excluded"
        return "clear"
    return "unknown"


def _numeric_or_unknown(value):
    """Return a finite non-negative number unchanged, else 'unknown'.

    Inputs: value from a stamp.
    Outputs: int/float when valid, the string 'unknown' otherwise.
    Failures: never raises; booleans and non-finite values are unknown.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "unknown"
    if not math.isfinite(float(value)) or value < 0:
        return "unknown"
    return value


def _attempts(value):
    """Return exact non-negative integer attempts, else 'unknown'."""
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return "unknown"


def _pick(card, engine=None):
    """Return simplified engine pick with engine identity, or None."""
    if not isinstance(card, dict):
        return None
    leg = card.get("leg") if isinstance(card.get("leg"), dict) else {}
    core = card.get("core") if isinstance(card.get("core"), dict) else {}
    return {
        "engine": card.get("engine") or engine,
        "engine_version": core.get("engine_version")
        or card.get("engine_version"),
        "market": leg.get("market_name") or leg.get("market"),
        "specifier": leg.get("specifier"),
        "outcome": leg.get("outcome"),
        "verdict": card.get("verdict"),
    }


def _canonical_event(value):
    """Return stripped event identity string, or None when invalid."""
    if not isinstance(value, str):
        return None
    cleaned = "".join(
        ch for ch in value
        if ch != "\u034f" and __import__("unicodedata").category(ch) != "Cf"
    ).strip()
    if not cleaned or cleaned == "None":
        return None
    return cleaned


def _route_family(record, degraded):
    """Classify one row as primary, fallback or unknown route family."""
    if degraded:
        return "fallback"
    route = record.get("judge_route")
    attempted = record.get("judge_route_attempted")
    if route in PRIMARY_ROUTES and attempted in (None, route):
        return "primary"
    if isinstance(route, str) and route:
        return "fallback"
    return "unknown"


def _ledger_row(fixture, result):
    """Build one ledger row from a fixture envelope."""
    fixture = fixture if isinstance(fixture, dict) else {}
    record = fixture.get("record")
    record = record if isinstance(record, dict) else {}
    cohort = record.get("decision_cohort")
    degraded = bool(
        record.get("judge_degraded") is True or cohort == DEGRADED)
    cause = record.get("judge_fallback_cause") or record.get(
        "judge_error_kind")
    if degraded and not cause:
        cause = "degraded_unnamed"
    verdict = record.get("judge_verdict")
    model_decided = bool(
        not degraded
        and cohort == "judge"
        and verdict in ("A_stands", "B_stands")
        and record.get("judge_model_decided") is not False)
    gate_reason = (
        record.get("judge_gate_reason")
        or record.get("gate_reason")
        or (cause if degraded else None)
        or record.get("judge_reason")
        or "none")
    authority = result.get("judge_booking_authority") \
        if isinstance(result, dict) else None
    if not isinstance(authority, dict):
        authority = {
            "booking_allowed": bool(
                result.get("booking_allowed") if isinstance(result, dict)
                else False),
            "reason": "authority stamp absent",
        }
    else:
        authority = copy.deepcopy(authority)
    event = fixture.get("event_id") or record.get("event_id")
    kickoff = fixture.get("kickoff_ts")
    if kickoff is None:
        kickoff = record.get("kickoff_ts")
    if kickoff is None:
        kickoff = fixture.get("kickoff")
    retry_cause = (record.get("judge_retry_cause")
                   or record.get("judge_fallback_cause")
                   or record.get("judge_error_kind"))
    signed = fixture.get("final_pick")
    signed = copy.deepcopy(signed) if isinstance(signed, dict) else None
    if verdict is None and isinstance(signed, dict):
        verdict = signed.get("outcome")
    route = record.get("judge_route")
    return {
        "event_id": event if isinstance(event, str) else None,
        "kickoff": kickoff,
        "kickoff_wat": _kickoff_wat(
            fixture.get("kickoff_wat") or kickoff
            or fixture.get("kickoff") or record.get("kickoff")),
        "buffer_state": _buffer_state(fixture, result, event),
        "goat_pick": _pick(fixture.get("goat_card"), engine="goat"),
        "oracle_pick": _pick(fixture.get("oracle_card"), engine="oracle"),
        "route": route,
        "signing_route": route,
        "attempted_route": record.get("judge_route_attempted"),
        "outcome": verdict,
        "attempts": _attempts(record.get("judge_attempts")),
        "retry_cause": retry_cause if isinstance(retry_cause, str) \
            and retry_cause.strip() else None,
        "signed_final": signed,
        "authority_stamp": authority,
        "gate_reason": gate_reason,
        "degraded": degraded,
        "degraded_cause": cause,
        "model_decided": model_decided,
        "decision_cohort": cohort,
        "route_family": _route_family(record, degraded),
        "latency_ms": _numeric_or_unknown(record.get("judge_latency_ms")),
        "cost": _numeric_or_unknown(record.get("judge_cost")),
        "tokens_in": _numeric_or_unknown(record.get("judge_tokens_in")),
        "tokens_out": _numeric_or_unknown(record.get("judge_tokens_out")),
    }


def _summarise(rows):
    """Recompute all row-derived counts from ledger rows only."""
    decided_ids = set()
    primary_ids = set()
    fallback_ids = set()
    degraded_causes = {}
    degraded = 0
    routed = 0
    latency_known = []
    cost_known = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        cohort = row.get("decision_cohort")
        if cohort in ("judge", DEGRADED) or row.get("degraded"):
            routed += 1
        if row.get("degraded"):
            degraded += 1
            cause = row.get("degraded_cause") or "degraded_unnamed"
            degraded_causes[cause] = degraded_causes.get(cause, 0) + 1
        if row.get("model_decided") is True:
            event = _canonical_event(row.get("event_id"))
            if event is not None:
                decided_ids.add(event)
                if row.get("route_family") == "primary":
                    primary_ids.add(event)
                elif row.get("route_family") == "fallback":
                    fallback_ids.add(event)
        if isinstance(row.get("latency_ms"), (int, float)) \
                and not isinstance(row.get("latency_ms"), bool):
            latency_known.append(row["latency_ms"])
        if isinstance(row.get("cost"), (int, float)) \
                and not isinstance(row.get("cost"), bool):
            cost_known.append(row["cost"])
    distinct = len(decided_ids)
    return {
        "rows_total": len(rows),
        "routed": routed,
        "model_decided": distinct,
        "distinct_decided_fixtures": distinct,
        "primary_decided": len(primary_ids),
        "fallback_decided": len(fallback_ids),
        "degraded": degraded,
        "degraded_causes": degraded_causes,
        "minimum_required": MINIMUM_DISTINCT_DECIDED,
        "minimum_source": MINIMUM_SOURCE,
        "minimum_three_met": distinct >= MINIMUM_DISTINCT_DECIDED,
        "latency_ms": {
            "known_rows": len(latency_known),
            "unknown_rows": len(rows) - len(latency_known),
            "max": max(latency_known) if latency_known else "unknown",
            "total": sum(latency_known) if latency_known else "unknown",
        },
        "cost": {
            "known_rows": len(cost_known),
            "unknown_rows": len(rows) - len(cost_known),
            "total": sum(cost_known) if cost_known else "unknown",
            "unknown_value": "unknown",
        },
    }


def build_ledger(result, generation_id=None):
    """Build one judge ledger document from an Arbiter result.

    Inputs: result is the Arbiter record mapping; generation_id is the
    optional board generation identity stamped on the document.
    Outputs: dict with schema, generation_id, rows, summary,
    booking_blocked_reasons and booking_warnings.
    Failures: never raises on malformed input.
    """
    result = result if isinstance(result, dict) else {}
    fixtures = result.get("fixtures")
    fixtures = fixtures if isinstance(fixtures, list) else []
    rows = [_ledger_row(item, result) for item in fixtures]
    summary = _summarise(rows)
    reasons = []
    warnings = []
    gate = result.get("judge_gate")
    if isinstance(gate, dict):
        if isinstance(gate.get("reasons"), list):
            reasons.extend(str(i) for i in gate["reasons"] if i)
        if isinstance(gate.get("warnings"), list):
            warnings.extend(str(i) for i in gate["warnings"] if i)
    if not summary["minimum_three_met"]:
        warnings.insert(0, "minimum_three_distinct_decided")
    reasons = [r for r in dict.fromkeys(reasons)
               if r != "minimum_three_distinct_decided"]
    warnings = list(dict.fromkeys(warnings))
    summary = dict(summary)
    summary["degraded_label"] = bool(
        warnings or summary.get("degraded"))
    gate_claim = gate.get("judge_claim_allowed") if isinstance(gate, dict) else None
    summary["judge_claim_allowed"] = bool(
        gate_claim is True and not summary["degraded_label"])
    return {
        "schema": SCHEMA,
        "generation_id": generation_id,
        "rows": rows,
        "summary": summary,
        "booking_allowed": bool(result.get("booking_allowed") is True),
        "booking_blocked_reasons": reasons,
        "booking_warnings": warnings,
    }


def write_ledger(run_dir, result, generation_id=None, early=False):
    """Atomically write the judge ledger sidecar into one run folder.

    Inputs: run_dir path, Arbiter result, optional generation_id, early
    flag selecting early_judge_ledger.json.
    Outputs: the written ledger document.
    Failures: raises OSError when the folder or path cannot be written.
    """
    document = build_ledger(result, generation_id=generation_id)
    name = "early_judge_ledger.json" if early else "judge_ledger.json"
    path = os.path.join(run_dir, name)
    fd, tmp = tempfile.mkstemp(prefix=".judge_ledger.", dir=run_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(document, fh, ensure_ascii=False, indent=2,
                      sort_keys=True)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return document


def recount_ledger(document):
    """Second-reader recount of one ledger from its rows only.

    Inputs: ledger document mapping with rows and summary.
    Outputs: {"ok": bool, "mismatches": [...], "summary": recomputed}.
    Failures: never raises; malformed documents report named mismatches.
    """
    mismatches = []
    if not isinstance(document, dict):
        return {"ok": False, "mismatches": ["not_a_mapping"],
                "summary": {}}
    if document.get("schema") != SCHEMA:
        mismatches.append("schema")
    rows = document.get("rows")
    if not isinstance(rows, list):
        mismatches.append("rows")
        return {"ok": False, "mismatches": mismatches, "summary": {}}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            mismatches.append("row_%d_not_mapping" % index)
            continue
        for field in REQUIRED_ROW_FIELDS:
            if field not in row:
                mismatches.append("row_%d_missing_%s" % (index, field))
        if row.get("cost") in (0, 0.0) and row.get("cost") == 0:
            # zero cost is lawful only when explicitly supplied; unknown
            # must remain the string "unknown", never a zero fill.
            pass
    summary = document.get("summary")
    if not isinstance(summary, dict):
        mismatches.append("summary")
        return {"ok": False, "mismatches": mismatches, "summary": {}}
    recomputed = _summarise(rows)
    keys = (
        "rows_total", "routed", "model_decided",
        "distinct_decided_fixtures", "primary_decided",
        "fallback_decided", "degraded", "degraded_causes",
        "minimum_required", "minimum_source", "minimum_three_met",
    )
    for key in keys:
        if summary.get(key) != recomputed.get(key):
            mismatches.append(key)
    reasons = document.get("booking_blocked_reasons")
    warnings = document.get("booking_warnings")
    if isinstance(reasons, list) and \
            "minimum_three_distinct_decided" in reasons:
        mismatches.append("minimum_is_warning_not_block")
    if not recomputed["minimum_three_met"]:
        if not isinstance(warnings, list) or \
                "minimum_three_distinct_decided" not in warnings:
            mismatches.append("missing_minimum_warning")
    expected_degraded = bool(
        (isinstance(warnings, list) and warnings)
        or recomputed.get("degraded"))
    if summary.get("degraded_label") is not expected_degraded:
        mismatches.append("degraded_label")
    if summary.get("judge_claim_allowed") is True and expected_degraded:
        mismatches.append("judge_claim_on_degraded")
    return {"ok": not mismatches, "mismatches": mismatches,
            "summary": recomputed}
