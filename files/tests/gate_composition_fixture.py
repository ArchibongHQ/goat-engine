"""Shared passing release gate composition for booking fixtures.

25 Dec 2026: booking authority became the composition of the
release gate, the pre-booking checklist with the final validator
and verifier exits, the Arbiter board verification and the
exact-head suite record, all passing on one board generation
with one board content fingerprint. Booking tests that only
wrote a bare passed release gate and a suite record therefore
refused at the gate before the behaviour under test ran.

This helper writes the same governing records a real run folder
holds after every gate passed on the board already in the
folder. It never bypasses or weakens the gate: the records are
judged by the real composition code in the booker, and a
fixture board that cannot be fingerprinted fails here by name
instead of booking. Call it after verdicts.json and slips.json
are written and before the booker runs. When verdicts.json is
absent, the verdict rows are the slip legs themselves, which is
the board those slips were built from.
"""
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import board_generation  # noqa: E402
import release_gate_composition as composition  # noqa: E402
import run_manifest  # noqa: E402
import suite_gate  # noqa: E402
from judge_authority_fixture import (  # noqa: E402
    fresh_census_doc, passing_fixtures, passing_judge_census)

GENERATION_ID = "fixture-board-gen-20261225-1"
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HEAD_RE = re.compile(r"^[0-9a-f]{40}$")


def _load(run_dir, name):
    path = os.path.join(run_dir, name)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _write(run_dir, name, doc):
    with open(os.path.join(run_dir, name), "w",
              encoding="utf-8") as fh:
        json.dump(doc, fh)


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verdicts_from_slips(slips_doc):
    rows = {}
    for slip in slips_doc.get("slips") or []:
        if not isinstance(slip, dict):
            continue
        for leg in slip.get("legs") or []:
            if not isinstance(leg, dict) or not leg.get("eventId"):
                continue
            rows.setdefault(leg["eventId"], {
                "eventId": leg["eventId"],
                "home": leg.get("home") or "",
                "away": leg.get("away") or "",
                "kickoff_wat": leg.get("kickoff_wat") or "",
                "verdict": "SELECTION",
                "market": leg.get("market") or "",
                "specifier": leg.get("specifier") or "",
                "outcome": leg.get("outcome") or "",
                "market_id": leg.get("market_id") or "",
            })
    return {"verdicts": list(rows.values())}


def _checklist_record(run_dir, fingerprint):
    with open(os.path.join(FILES, "run_checklist.json"),
              encoding="utf-8") as fh:
        template = json.load(fh)
    items = [{
        "id": item["id"], "blocking": item["blocking"],
        "status": ("PENDING"
                   if item["id"] in composition.PREBOOKING_PENDING
                   else "PASS"),
        "evidence": "fixture gate composition evidence",
    } for item in template["items"]]
    summary = {"PASS": 0, "FAIL": 0, "WARN": 0,
               "N/A": 0, "PENDING": 0}
    for item in items:
        summary[item["status"]] += 1
    return {
        "generation_id": GENERATION_ID,
        "board_content_fingerprint": fingerprint,
        "validator_exit": 0,
        "verifier_exit": 0,
        "verifier_result": "PASS",
        "checklist_pass": "pre-booking",
        "final_gate": {"final": True, "pass": "pre-booking",
                       "blocked": False,
                       "nonblocking_fails": [],
                       "ship_with_fail_reason": None},
        "summary": summary,
        "board_fingerprint": {
            "verdicts": {
                "file": "verdicts.json",
                "sha256": _sha256_file(
                    os.path.join(run_dir, "verdicts.json"))},
            "slips": {
                "file": "slips.json",
                "sha256": _sha256_file(
                    os.path.join(run_dir, "slips.json"))},
        },
        "items": items,
    }


def write_passing_gate_composition(run_dir, booking_artefacts=True):
    """Write every governing record passing on this board.

    The board files are stamped with the fixture generation and
    every record carries that generation and the board content
    fingerprint computed from the board on disk, so the real
    composition assessment in the booker judges them exactly as
    it judges a production run folder.
    """
    slips_doc = _load(run_dir, "slips.json")
    if not isinstance(slips_doc, dict) \
            or not slips_doc.get("slips"):
        raise AssertionError(
            "gate composition fixture needs slips.json with slips "
            "in %s before booking" % run_dir)
    verdicts_doc = _load(run_dir, "verdicts.json")
    if isinstance(verdicts_doc, list):
        verdicts_doc = {"verdicts": verdicts_doc}
    if not isinstance(verdicts_doc, dict) \
            or not verdicts_doc.get("verdicts"):
        verdicts_doc = _verdicts_from_slips(slips_doc)
    verdicts_doc["generation_id"] = GENERATION_ID
    slips_doc["generation_id"] = GENERATION_ID
    # One production caller artefacts (30 Dec 2026 serial slot):
    # a real run folder holds the verdicts envelope bound by
    # date with the acquired fixture universe and Arbiter signed
    # finals, the Oracle native population artefact, and the
    # bound enrichment census. Write the same records here so
    # the real caller gates judge them; nothing is bypassed.
    if not booking_artefacts:
        # Regen booker fixtures rebuild slips from verdicts.json;
        # production caller artefacts would change that rebuild.
        verdicts_doc["generation_id"] = GENERATION_ID
        slips_doc["generation_id"] = GENERATION_ID
        _write(run_dir, "verdicts.json", verdicts_doc)
        _write(run_dir, "slips.json", slips_doc)
        return _finish_gate_composition(
            run_dir, verdicts_doc, slips_doc)
    base_name = os.path.basename(os.path.abspath(run_dir))
    board_date = base_name if _DATE_RE.match(base_name) else (
        verdicts_doc.get("date") or "2026-12-25")
    verdicts_doc.setdefault("date", board_date)
    slip_event_ids = {
        leg.get("eventId")
        for slip in slips_doc.get("slips") or []
        for leg in (slip or {}).get("legs") or []
        if isinstance(leg, dict)}
    event_ids = []
    for row in verdicts_doc.get("verdicts") or []:
        if isinstance(row, dict) and row.get("eventId"):
            if row["eventId"] in slip_event_ids:
                row.setdefault("arbiter_final", True)
            if row["eventId"] not in event_ids:
                event_ids.append(row["eventId"])
    if not event_ids:
        for slip in slips_doc.get("slips") or []:
            for leg in (slip or {}).get("legs") or []:
                if isinstance(leg, dict) and leg.get("eventId") \
                        and leg["eventId"] not in event_ids:
                    event_ids.append(leg["eventId"])
    verdicts_doc.setdefault("fixture_universe_event_ids", event_ids)
    if not os.path.isfile(os.path.join(
            run_dir, "oracle_native_categories.json")):
        first_leg = None
        for slip in slips_doc.get("slips") or []:
            legs = (slip or {}).get("legs") or []
            if legs:
                first_leg = legs[0]
                break
        _write(run_dir, "oracle_native_categories.json", {
            "generation_id": GENERATION_ID,
            # Test-change-reason: Peter, 1 Jan 2027, NONSENIOR
            # books with exact reload, so a legged fixture entry
            # would mint beside the GOAT slips under test. The
            # lawful empty row keeps this fixture inert honestly.
            "entries": [{
                "category": "NONSENIOR", "name": "Nonsenior",
                "legs": [],
                "empty_reason": "no nonsenior legs in fixture"}]})
    if not os.path.isfile(os.path.join(
            run_dir, "aimode_enrichment_census.json")):
        _write(run_dir, "aimode_enrichment_census.json", {
            "board_date": board_date,
            "generation_id": GENERATION_ID,
            "fixture_event_ids": event_ids,
            "enrichment_run_completed": True,
            "gaps_named": True, "named_gap_count": 0,
            "bound_shape": "booking-census-v1",
            "queried": 1, "bundle_universe_fields": 1,
            "answered": 1, "accepted": 1, "joined": 1,
            "consumed": 0, "reader_stamped": 0,
            "reader_consumed": 0, "quarantined": 0,
            "rejected": 0, "pending": 0, "pending_incomplete": 0,
            "unavailable": 0, "expired": 0})
    _write(run_dir, "verdicts.json", verdicts_doc)
    _write(run_dir, "slips.json", slips_doc)
    return _finish_gate_composition(run_dir, verdicts_doc, slips_doc)


def _finish_gate_composition(run_dir, verdicts_doc, slips_doc):
    fingerprint = board_generation.board_content_fingerprint(
        verdicts_doc, slips_doc)
    if fingerprint is None:
        raise AssertionError(
            "gate composition fixture board in %s cannot be "
            "fingerprinted; verdict rows and slip legs must "
            "carry fixture, market and outcome identity"
            % run_dir)

    release = _load(run_dir, "release_gate.json")
    if not isinstance(release, dict):
        release = {}
    release.update({
        "passed": True, "withheld": False,
        "generation_id": GENERATION_ID,
        "board_content_fingerprint": fingerprint,
        "checks": {"board_content": {"passed": True,
                                      "failures": []}},
    })
    _write(run_dir, "release_gate.json", release)
    _write(run_dir, "checklist_prebooking.json",
           _checklist_record(run_dir, fingerprint))
    _judge_census = passing_judge_census()
    _write(run_dir, "arbiter_record.json", {
        "generation_id": GENERATION_ID, "withheld": False,
        "board_content_fingerprint": fingerprint,
        "booking_allowed": True,
        "summary": {
            "judge_present_class_census": _judge_census,
        },
        "judge_contract": {
            "judge_present_class_census": _judge_census,
        },
        "fixtures": passing_fixtures(),
        "arbiter_fresh_census": fresh_census_doc(),
        "board_verification": {"ok": True, "withheld": False,
                               "booking_allowed": True,
                               "failures": []},
    })

    suite = _load(run_dir, "suite_result.json")
    if not isinstance(suite, dict):
        suite = {}
    now = datetime.now(timezone.utc).isoformat()
    base = os.path.basename(os.path.abspath(run_dir))
    suite.update({
        "generation_id": GENERATION_ID,
        "board_content_fingerprint": fingerprint,
        "status": "PASS", "exit_code": 0,
        "result_line": suite.get("result_line")
        if str(suite.get("result_line") or "").startswith("OK")
        else "OK (skipped=33)",
        "run_date": base if _DATE_RE.match(base)
        else suite.get("run_date") or base,
        "recorded_at_utc": now,
        "log_completed_at_utc": now,
    })
    if not _HEAD_RE.match(str(suite.get("repo_head") or "")):
        suite["repo_head"] = "d" * 40
    _write(run_dir, "suite_result.json", suite)
    # Executing head binding (27 Dec 2026): bookers read the
    # release record beside suite_gate.py, or the run folder
    # copy synced from live, and accept its sha only when the
    # digest binds the executing files. A repo checkout has no
    # beside record, so the fixture writes the run folder copy
    # a real sync would carry, bound to the suite record head.
    _write(run_dir, "release_sha.json", {
        "sha": suite["repo_head"],
        "manifest_digest": suite_gate.suite_provenance(
            FILES)["manifest_digest"],
        "recorded_at": now,
    })
    # Lane 269: manifest.json is a governing record. Write the
    # real manifest bound to the exact slips object on disk, so
    # composition judges freshness exactly as in production. A
    # test that rebuilds slips after this fixture must rerun the
    # manifest or composition refuses stale by name.
    # Temp fixture folders are not always named by run date,
    # and the manifest writer refuses a non-date run_date.
    manifest = run_manifest.build_manifest(
        run_dir, verdicts_doc, slips_doc, None,
        run_date=base if _DATE_RE.match(base) else "2026-12-25",
        on_cap_breach="record")
    run_manifest.write_manifest_atomic(
        os.path.join(run_dir, "manifest.json"), manifest)
    return GENERATION_ID
