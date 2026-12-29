#!/usr/bin/env python3
"""Endpoint pipeline stage order guard.

Purpose: make the 28 December 2026 silent-zero defect impossible to
ship unnamed. Attach ran before the MSport and consensus producers
finished and no re-attach stage existed, so all thirteen restored
endpoint families read present 0, consumed false, with no alarm.

This module declares the lawful stage order, producers first, attach
second, census third, and refuses by name when the attach artefact
predates any producer artefact, when a stage artefact is missing, or
when the census verdict names a family consumed zero without a named
lawful unavailable reason. It reads timestamps and verdicts only. It
fetches nothing, books nothing, and edits no job body. Wiring it into
a saved job body is a separate slot with its own gates.
"""
import os

# Lawful order. A later stage may never consume an earlier stage
# artefact that was written before its own inputs existed.
STAGE_ORDER = ("producers", "attach", "census")

# Producer artefacts that must exist before attach may run. Names are
# run-folder file names, matched exactly.
PRODUCER_ARTEFACTS = (
    "restored_endpoint_inputs.json",
    "msport_comparison.json",
    "consensus.json",
)
ATTACH_ARTEFACT = "restored_endpoint_coverage.json"
CENSUS_ARTEFACT = "endpoint_consumption_census.json"


def _mtime(path):
    """Return file modification time, or None when absent."""
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def check_stage_order(run_dir):
    """Check producer, attach, census order in one run folder.

    Inputs: run_dir path holding the stage artefacts.
    Outputs: dict with ok bool and refusals list of named reasons.
    Failure behaviour: never raises on missing files; every gap is a
    named refusal so a silent zero cannot pass as success.
    """
    refusals = []
    producer_times = {}
    for name in PRODUCER_ARTEFACTS:
        stamp = _mtime(os.path.join(run_dir, name))
        if stamp is None:
            refusals.append("producer artefact missing: " + name)
        else:
            producer_times[name] = stamp
    attach_stamp = _mtime(os.path.join(run_dir, ATTACH_ARTEFACT))
    if attach_stamp is None:
        refusals.append("attach artefact missing: " + ATTACH_ARTEFACT)
    elif producer_times:
        latest = max(producer_times.values())
        if attach_stamp < latest:
            stale = [n for n, t in producer_times.items()
                     if t > attach_stamp]
            refusals.append(
                "attach predates producer artefacts, re-attach owed: "
                + ", ".join(sorted(stale)))
    census_stamp = _mtime(os.path.join(run_dir, CENSUS_ARTEFACT))
    if census_stamp is None:
        refusals.append("census artefact missing: " + CENSUS_ARTEFACT)
    elif attach_stamp is not None and census_stamp < attach_stamp:
        refusals.append("census predates attach, census rerun owed")
    return {"ok": not refusals, "refusals": refusals,
            "stage_order": list(STAGE_ORDER)}


def check_census_verdict(verdict):
    """Refuse a census verdict with unnamed silent-zero families.

    Inputs: verdict mapping with a families list; each family names
    consumed count and, when zero, a lawful unavailable reason.
    Outputs: dict with ok bool and refusals list.
    Failure behaviour: malformed verdicts refuse by name, never pass.
    """
    refusals = []
    if not isinstance(verdict, dict):
        return {"ok": False, "refusals": ["census verdict not a mapping"]}
    families = verdict.get("families")
    if not isinstance(families, list) or not families:
        return {"ok": False, "refusals": ["census families missing"]}
    for family in families:
        if not isinstance(family, dict):
            refusals.append("census family row malformed")
            continue
        name = family.get("family") or "unnamed family"
        consumed = family.get("consumed")
        if not isinstance(consumed, int) or isinstance(consumed, bool):
            refusals.append("consumed count not an integer: " + str(name))
        elif consumed == 0 and not family.get("unavailable_reason"):
            refusals.append(
                "silent zero consumption, no lawful reason: " + str(name))
    return {"ok": not refusals, "refusals": refusals}
