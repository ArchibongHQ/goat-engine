#!/usr/bin/env python3
"""Endpoint unavailable-reasons producer for one board run folder.

Purpose: write endpoint_unavailable_reasons.json, the family to
event identifier to lawful reason code mapping the endpoint census
caller reads, deriving every code from recorded producer evidence
on the events themselves and never inventing a reason.

Evidence rule: attach_restored_context records each family row
under restored_endpoint_context as present, or missing with a
reason. Only two recorded shapes earn a code. The exact reason
"no lawful record acquired for this fixture yet" earns the
no_lawful_record_acquired code every family closed list carries.
A missing reason that exactly equals a family lawful code
description earns that code, which is how a future producer route
records a family-specific absence such as a public feed item
absent. Every other shape earns nothing and is named unproven in
the report: identity mismatch and validation reasons prove a
record problem, not lawful unavailability, and an absent row
proves only that the attach stage may not have run. Unproven
fixtures stay unreconciled in the census and refuse by name,
which is the honest outcome until the route records a lawful
absence itself.

Inputs: a run folder holding events.json after the re-attach
stage. Outputs: endpoint_unavailable_reasons.json in the census
caller shape, plus endpoint_unavailable_reasons_report.json
naming counts, every unproven family and fixture with its
recorded reason, and the sha256 of the events.json bytes read.
Failure behaviour: missing, unreadable, empty, malformed,
duplicate-identity or whitespace-padded-identity events refuse
by name, write nothing, and clear stale outputs so an earlier
run reasons file can never be consumed against a later board.
A padded identity is refused rather than stripped, because
stripping would silently rewrite the identity the evidence
carries and could collide two rows under one clean key. A
recorded reason copied into the report is capped at 512
characters so one malformed row cannot bloat the report; the
cap is on the report copy only and never earns a code. No
network, no booking, no codes. The repo pipeline body wires
this producer after re-attach, immediately after Arbiter
promotion and immediately before the census step; applying
that body to the saved cron through the sync gates remains a
serial slot step with its own gates.
"""
import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

from endpoint_census_caller import FAMILY_WRAPPERS

EVENTS_NAME = "events.json"
REASONS_NAME = "endpoint_unavailable_reasons.json"
REPORT_NAME = "endpoint_unavailable_reasons_report.json"
NO_RECORD_REASON = "no lawful record acquired for this fixture yet"
NO_RECORD_CODE = "no_lawful_record_acquired"
MAX_REASON_CHARS = 512


def _code_for_reason(wrapper, reason):
    """Return the lawful code one recorded missing reason proves.

    Inputs: a family wrapper carrying FAMILY and the closed
    LAWFUL_UNAVAILABLE mapping, and the recorded reason text.
    Output: a code from that closed list, or None when the reason
    proves no lawful code. The bare no-record reason is checked
    first because some family descriptions extend it with a route
    suffix the attach stage never writes.
    """
    if type(reason) is not str or not reason.strip() \
            or len(reason) > MAX_REASON_CHARS:
        return None
    text = reason.strip()
    lawful = wrapper.LAWFUL_UNAVAILABLE
    if text == NO_RECORD_REASON and NO_RECORD_CODE in lawful:
        return NO_RECORD_CODE
    for code, description in lawful.items():
        if text == description:
            return code
    return None


def _report_reason(recorded):
    """Return the bounded report copy of one recorded reason.

    Inputs: the recorded reason value from a missing row.
    Output: the reason text capped at MAX_REASON_CHARS, or the
    named placeholder when no usable reason was recorded. The
    cap bounds report size only; coding already refuses any
    reason longer than the same bound, so truncation can never
    turn an unproven row into a coded one.
    """
    if type(recorded) is str and recorded.strip():
        return recorded[:MAX_REASON_CHARS]
    return "missing row with no recorded reason"


def derive_unavailable_reasons(events):
    """Derive lawful unavailable codes from recorded event rows.

    Inputs: the events list from events.json. Outputs: the
    family to event identifier to code mapping in census caller
    shape, with every family present even when empty, and a
    report dict counting present, coded and unproven rows per
    family and naming every unproven row with its recorded
    reason, capped at MAX_REASON_CHARS in the report. Failure
    behaviour: a non-list or empty events value, a non-record
    event, a missing, duplicate or whitespace-padded event
    identity raises ValueError naming the defect, because a
    reasons file derived over the wrong population would excuse
    fixtures the census never judged, and a padded identity
    coded under its raw key would never match the clean census
    lookup.
    """
    if type(events) is not list or not events:
        raise ValueError(
            "unavailable reasons refused: events population "
            "empty or malformed")
    seen = set()
    for event in events:
        if type(event) is not dict:
            raise ValueError(
                "unavailable reasons refused: event row "
                "malformed, not a record")
        event_id = event.get("eventId")
        if type(event_id) is not str or not event_id.strip():
            raise ValueError(
                "unavailable reasons refused: event identity "
                "missing, no eventId")
        if event_id != event_id.strip():
            raise ValueError(
                "unavailable reasons refused: event identity "
                "whitespace padded: " + repr(event_id))
        if event_id in seen:
            raise ValueError(
                "unavailable reasons refused: event identity "
                "duplicate: " + event_id)
        seen.add(event_id)

    reasons = {wrapper.FAMILY: {} for wrapper in FAMILY_WRAPPERS}
    unproven = []
    counts = {wrapper.FAMILY: {"present": 0, "coded": 0,
                                "unproven": 0}
              for wrapper in FAMILY_WRAPPERS}
    skipped_simulated = 0
    for event in events:
        event_id = event["eventId"]
        block = event.get("restored_endpoint_context")
        if type(block) is dict and block.get("status") == \
                "excluded_simulated_fixture":
            # The census excludes simulated fixtures before it
            # judges availability, so no code is derived for one.
            skipped_simulated += 1
            continue
        for wrapper in FAMILY_WRAPPERS:
            family = wrapper.FAMILY
            row = block.get(family) if type(block) is dict else None
            if type(row) is dict and row.get("status") == "present":
                if row.get("value") is None:
                    # Census stage arrived_null can take a code,
                    # but a present row with a null value records
                    # no unavailable reason, so none is invented.
                    counts[family]["unproven"] += 1
                    unproven.append({
                        "family": family, "eventId": event_id,
                        "recorded_reason": (
                            "present row with null value, no "
                            "recorded unavailable reason")})
                else:
                    counts[family]["present"] += 1
                continue
            if type(row) is dict and row.get("status") == "missing":
                code = _code_for_reason(wrapper, row.get("reason"))
                if code is not None:
                    reasons[family][event_id] = code
                    counts[family]["coded"] += 1
                    continue
                counts[family]["unproven"] += 1
                unproven.append({
                    "family": family, "eventId": event_id,
                    "recorded_reason": _report_reason(
                        row.get("reason"))})
                continue
            counts[family]["unproven"] += 1
            unproven.append({
                "family": family, "eventId": event_id,
                "recorded_reason": (
                    "no recorded producer row for this family, "
                    "attach stage evidence absent")})
    report = {
        "events": len(events),
        "skipped_simulated": skipped_simulated,
        "families": counts,
        "coded_total": sum(row["coded"] for row in counts.values()),
        "unproven_total": len(unproven),
        "unproven": unproven,
    }
    return reasons, report


def _atomic_write(path, payload):
    """Write JSON beside the target, fsync, then replace.

    A half-written reasons file must never be read by the census,
    and the rename alone is not durability, so the file bytes are
    flushed and fsynced before the replace and the folder is
    fsynced after it on a best effort basis.
    """
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=1, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    try:
        dir_fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        pass


def _clear_stale(run_dir):
    """Remove earlier outputs so a refusal leaves nothing consumable."""
    cleared = []
    for name in (REASONS_NAME, REPORT_NAME):
        path = os.path.join(run_dir, name)
        try:
            os.unlink(path)
            cleared.append(name)
        except OSError:
            pass
    return cleared


def run_producer(run_dir):
    """Produce the unavailable-reasons mapping for one run folder.

    Inputs: run folder path holding events.json after re-attach.
    Outputs: verdict dict with ok, refusals, reasons path and
    the report when written. A written mapping with unproven
    rows still returns ok true: the producer succeeded, and the
    census gate remains the judge that refuses those fixtures
    by name. Failure behaviour: any refusal writes nothing and
    clears stale outputs first.
    """
    events_path = os.path.join(run_dir, EVENTS_NAME)
    refusals = []
    raw = None
    events = None
    if not os.path.isfile(events_path):
        refusals.append("artefact missing: " + EVENTS_NAME)
    else:
        try:
            with open(events_path, "rb") as handle:
                raw = handle.read()
            events = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            refusals.append("artefact unreadable: " + EVENTS_NAME)
    reasons = None
    report = None
    if not refusals:
        try:
            reasons, report = derive_unavailable_reasons(events)
        except ValueError as error:
            refusals.append(str(error))
    if refusals:
        cleared = _clear_stale(run_dir)
        return {"ok": False, "refusals": refusals, "reasons": None,
                "cleared_stale": cleared}
    report = dict(report)
    report["generated_at"] = datetime.now(
        ZoneInfo("Africa/Lagos")).isoformat()
    report["events_sha256"] = hashlib.sha256(raw).hexdigest()
    report["evidence_rule"] = (
        "codes derive only from recorded missing reasons on "
        "restored_endpoint_context rows; identity mismatch, "
        "validation and absent rows stay unproven by name")
    reasons_path = os.path.join(run_dir, REASONS_NAME)
    _atomic_write(reasons_path, reasons)
    _atomic_write(os.path.join(run_dir, REPORT_NAME), report)
    return {"ok": True, "refusals": [], "reasons": reasons_path,
            "report": report}


def main(argv=None):
    """Command line entry: RUN_FOLDER. Exit 2 on any refusal."""
    parser = argparse.ArgumentParser(
        description="Produce endpoint unavailable reasons "
                    "for a run folder")
    parser.add_argument("run_dir")
    args = parser.parse_args(argv)
    result = run_producer(args.run_dir)
    summary = {"ok": result["ok"], "refusals": result["refusals"],
               "reasons": result["reasons"]}
    if result["ok"]:
        summary["coded_total"] = result["report"]["coded_total"]
        summary["unproven_total"] = result["report"]["unproven_total"]
    print(json.dumps(summary, indent=1))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
