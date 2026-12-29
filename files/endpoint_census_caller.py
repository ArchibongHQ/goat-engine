#!/usr/bin/env python3
"""Endpoint consumption census caller for one board run folder.

Purpose: run the thirteen restored family census wrappers over the
run folder events and final verdicts, write the census artefact bound
to the board generation identity, then run the stage order and census
verdict gates. Arrival is not use: only reader markers and decision
contribution rows count as consumed, exactly as the wrappers judge.

Inputs: a run folder holding events.json and verdicts.json, an
optional endpoint_unavailable_reasons.json mapping family to event
identifier to a lawful reason code from that family closed list, and
an optional expected generation identity from an independent record.
Outputs: endpoint_consumption_census.json in the run folder and a
verdict dict naming ok or every refusal. The command line exits 2 on
any refusal, so a withheld census never reads as success.
Failure behaviour: missing, unreadable, empty or generation mismatched
artefacts refuse by name and write nothing. No network, no booking,
no codes, no cron body change. Wiring this caller into a saved job
body is a separate slot with its own gates.
"""
import argparse
import json
import os
import sys
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

import bbc_sport_consumption
import betfair_exchange_consumption
import espn_consumption
import fixture_intel_panel_consumption
import flashscore_consumption
import gemini_odds_gap_fill_consumption
import google_ai_mode_consumption
import live_odds_consensus_consumption
import livescore_consumption
import onefootball_consumption
import perplexity_platform_predictions_consumption
import scores365_consumption
import sky_sports_consumption
from endpoint_consumption_census import census_alarms, census_line
from endpoint_consumption_census import family_census
from endpoint_pipeline_wiring import check_census_verdict
from endpoint_pipeline_wiring import check_stage_order

# The thirteen family wrappers in lane order. One census per family,
# never a substitute record under a family name.
FAMILY_WRAPPERS = (
    bbc_sport_consumption,
    betfair_exchange_consumption,
    espn_consumption,
    fixture_intel_panel_consumption,
    flashscore_consumption,
    gemini_odds_gap_fill_consumption,
    google_ai_mode_consumption,
    live_odds_consensus_consumption,
    livescore_consumption,
    onefootball_consumption,
    perplexity_platform_predictions_consumption,
    scores365_consumption,
    sky_sports_consumption,
)

EVENTS_NAME = "events.json"
VERDICTS_NAME = "verdicts.json"
COVERAGE_NAME = "restored_endpoint_coverage.json"
UNAVAILABLE_NAME = "endpoint_unavailable_reasons.json"
CENSUS_NAME = "endpoint_consumption_census.json"
GENERATION_KEYS = ("generation_id", "board_generation_id",
                   "artefact_generation_id", "artifact_generation_id")


def _load_json(path, refusals, required=True):
    """Load one JSON artefact, naming every failure instead of raising."""
    if not os.path.isfile(path):
        if required:
            refusals.append("artefact missing: " + os.path.basename(path))
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        refusals.append("artefact unreadable: " + os.path.basename(path))
        return None


def _generation_of(doc):
    """Return the recorded generation identity of a mapping, or None."""
    if not isinstance(doc, dict):
        return None
    for key in GENERATION_KEYS:
        value = doc.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _verdict_rows(doc, refusals):
    """Return verdict rows from a list or a mapping holding verdicts."""
    if isinstance(doc, list):
        return doc
    if isinstance(doc, dict) and isinstance(doc.get("verdicts"), list):
        return doc["verdicts"]
    refusals.append("verdicts artefact shape refused: no verdict rows")
    return []


def _index_verdicts(rows, refusals):
    """Index verdicts by Sportradar event identifier, refusing clashes.

    A duplicate or conflicting identity would let one fixture borrow
    another fixture reader evidence, so it refuses by name.
    """
    index = {}
    for row in rows:
        if not isinstance(row, dict):
            refusals.append("verdict row malformed: not a record")
            continue
        event_id = row.get("eventId")
        fallback = row.get("event_id")
        if event_id and fallback and str(event_id) != str(fallback):
            refusals.append(
                "verdict identity conflict: eventId and event_id differ")
            continue
        key = str(event_id or fallback or "").strip()
        if not key:
            refusals.append("verdict identity missing: no eventId")
            continue
        if key in index:
            refusals.append("verdict identity duplicate: " + key)
            continue
        index[key] = row
    return index


def _atomic_write(path, payload):
    """Write JSON beside the target then replace, never half a census."""
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=1, sort_keys=True)
            handle.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def run_endpoint_census(run_dir, expected_generation_id=None):
    """Run the thirteen family censuses over one run folder.

    Inputs: run_dir path and the expected board generation identity
    from an independent operator record, when the caller holds one.
    Outputs: verdict dict with ok, refusals, census path and the
    census payload when written. Failure behaviour: any refusal
    before the census runs writes nothing and returns ok false.
    """
    refusals = []
    events = _load_json(os.path.join(run_dir, EVENTS_NAME), refusals)
    verdicts_doc = _load_json(
        os.path.join(run_dir, VERDICTS_NAME), refusals)
    coverage = _load_json(
        os.path.join(run_dir, COVERAGE_NAME), refusals, required=False)
    unavailable = _load_json(
        os.path.join(run_dir, UNAVAILABLE_NAME), refusals, required=False)
    if refusals:
        return {"ok": False, "refusals": refusals, "census": None}
    if not isinstance(events, list) or not events:
        refusals.append("events population empty or malformed")
    rows = _verdict_rows(verdicts_doc, refusals)
    if not rows:
        refusals.append("verdicts population empty")
    generation = _generation_of(verdicts_doc)
    if expected_generation_id:
        expected = str(expected_generation_id).strip()
        if generation is None:
            refusals.append(
                "generation binding missing: verdicts carry no "
                "generation identity for expected " + expected)
        elif generation != expected:
            refusals.append(
                "generation binding mismatch: verdicts " + generation
                + " expected " + expected)
        generation = expected
    if unavailable is not None and not isinstance(unavailable, dict):
        refusals.append("unavailable reasons artefact shape refused")
        unavailable = None
    index = _index_verdicts(rows, refusals)
    if refusals:
        return {"ok": False, "refusals": refusals, "census": None}

    unavailable = unavailable or {}
    families = []
    for wrapper in FAMILY_WRAPPERS:
        result = wrapper.census(
            events, verdicts_by_event_id=index,
            unavailable_by_event=unavailable.get(wrapper.FAMILY))
        counts = result["counts"]
        families.append({
            "family": result["family"],
            "group": result["group"],
            "role": result["role"],
            "eligible": result["eligible"],
            "arrived": counts["arrived"],
            "present": counts["present"],
            "joined": counts["joined"],
            "consumed": counts["consumed"],
            "affected": counts["affected"],
            "lawful_unavailable": counts["lawful_unavailable"],
            "unreconciled": counts["unreconciled"],
            "unreconciled_fixtures": result["unreconciled_fixtures"],
            "reasons": result["reasons"],
            # A family level reason is named only when every eligible
            # fixture is lawfully unavailable. A partial reason never
            # silences a silent zero.
            "unavailable_reason": (
                "every eligible fixture lawfully unavailable, "
                "per fixture codes in reasons"
                if result["all_lawfully_unavailable"] else None),
            "alarm": result["alarm"],
        })
    summary = family_census(
        coverage if isinstance(coverage, dict) else {},
        verdicts=rows, events=events)
    payload = {
        "generation_id": generation,
        "board_date": (verdicts_doc.get("board_date")
                       or verdicts_doc.get("date")
                       if isinstance(verdicts_doc, dict) else None),
        "generated_at": datetime.now(
            ZoneInfo("Africa/Lagos")).isoformat(),
        "events": len(events),
        "verdicts": len(rows),
        "families": families,
        "summary": summary,
        "alarms": census_alarms(summary),
        "line": census_line(summary),
    }
    census_path = os.path.join(run_dir, CENSUS_NAME)
    _atomic_write(census_path, payload)

    gate_refusals = []
    verdict_gate = check_census_verdict(payload)
    gate_refusals.extend(verdict_gate["refusals"])
    for family in families:
        if family["unreconciled"]:
            gate_refusals.append(
                "unreconciled fixtures, family " + family["family"]
                + ": " + str(family["unreconciled"]))
    stage_gate = check_stage_order(run_dir)
    gate_refusals.extend(stage_gate["refusals"])
    return {"ok": not gate_refusals, "refusals": gate_refusals,
            "census": census_path, "payload": payload}


def main(argv=None):
    """Command line entry: RUN_FOLDER [--generation-id ID]."""
    parser = argparse.ArgumentParser(
        description="Run the endpoint consumption census for a run folder")
    parser.add_argument("run_dir")
    parser.add_argument("--generation-id", default=None)
    args = parser.parse_args(argv)
    result = run_endpoint_census(
        args.run_dir, expected_generation_id=args.generation_id)
    print(json.dumps(
        {"ok": result["ok"], "refusals": result["refusals"],
         "census": result["census"]}, indent=1))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
