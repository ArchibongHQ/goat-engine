"""Shared ready hard gate fixture for board and report tests.

Purpose: one positive acquired fixture, fully present in the
canonical gap detector except the fields a caller names, bound
to a current events packet by digest, with board generation
manifest identity. Lane 6035 removed the zero fixture opening,
so fixtures that only need the gate open carry this record
instead of a zero census beside real fixtures.
"""

import hashlib
import json
import os


def present_event(event_id="sr:match:1", xg_home=True):
    """One fixture with every canonical field present.

    xg_home False leaves home expected goals missing, so one
    xg home task is the whole required field universe.
    """
    block = {"for": 5.0, "against": 4.0, "matches": 6}
    sides = ("home", "away")
    event = {
        "eventId": event_id, "home": "Team A", "away": "Team B",
        "league": "League", "season": "2026",
        "kickoff_wat": "2026-12-29 20:00",
        "xg": {"away": {"xgf": 1.2, "xga": 1.1}},
        "referee": {"name": "Ref One", "cards_per_match": 3.5},
        "injuries": {side: {"status": "listed"} for side in sides},
        "lineups": {"home": ["A"], "away": ["B"]},
        "oracle_stats": {
            "recentMatchDetails": {
                side: [{"score": "1-0"}] * 5 for side in sides},
            "recentCorners": {side: dict(block) for side in sides},
            "recentShots": {side: dict(block) for side in sides},
            "recentShotsOnTarget": {
                side: dict(block) for side in sides},
            "recentBigChances": {
                side: dict(block) for side in sides},
            "seasonHalves": {
                side: {"avg_1h_goals_for": 0.6} for side in sides},
            "scoringConceding": {
                side: {"home": {"scored": 1}, "away": {"scored": 1}}
                for side in sides},
            "congestion": {"home": 3, "away": 4},
        },
    }
    if xg_home:
        event["xg"]["home"] = {"xgf": 1.5, "xga": 1.0}
    return event


def write_ready_gate(folder, board_date="2026-12-01",
                     generation_id="gen1",
                     event_id="sr:match:1",
                     events_name="aimode_events_packet.json"):
    """Write a ready gate record bound to an events packet.

    Zero tasks with positive fixtures and no queries remaining,
    named by empty-pack provenance, exact producer stamp
    coverage and events digest, manifest identity agreeing.

    One resolved board date and generation identity is stamped
    on every board record already in the folder, verdicts and
    slips included, beside the manifest and the gate record.
    A manifest alone never creates identity for unstamped
    artefacts, so a fixture that wrote only the manifest left
    the producer stamp refused with the board generation
    identity missing. The gate itself is unchanged.
    """
    os.makedirs(folder, exist_ok=True)
    manifest_path = os.path.join(folder, "board_generation.json")
    verdicts_path = os.path.join(folder, "verdicts.json")
    verdicts = None
    if os.path.exists(verdicts_path):
        try:
            with open(verdicts_path) as handle:
                verdicts = json.load(handle)
            if isinstance(verdicts, dict):
                generation_id = verdicts.get(
                    "generation_id") or generation_id
                board_date = verdicts.get("date") or board_date
        except (OSError, ValueError):
            verdicts = None
    manifest = None
    if os.path.exists(manifest_path):
        try:
            with open(manifest_path) as handle:
                manifest = json.load(handle)
            if isinstance(manifest, dict):
                generation_id = manifest.get(
                    "generation_id") or generation_id
                board_date = manifest.get("run_date") or board_date
            else:
                manifest = None
        except (OSError, ValueError):
            manifest = None
    # Stamp the resolved identity on the board records the
    # producer stamp reads, so verdicts, slips, manifest and
    # gate record all agree on date and generation.
    if isinstance(verdicts, dict):
        # Fill missing identity only. A record already stamped
        # with another generation is a deliberate conflict
        # fixture and must keep it, or the conflict under test
        # disappears before the entry runs.
        if not verdicts.get("generation_id"):
            verdicts["generation_id"] = generation_id
            if not verdicts.get("date"):
                verdicts["date"] = board_date
            with open(verdicts_path, "w") as handle:
                json.dump(verdicts, handle)
    slips_path = os.path.join(folder, "slips.json")
    if os.path.exists(slips_path):
        try:
            with open(slips_path) as handle:
                slips = json.load(handle)
        except (OSError, ValueError):
            slips = None
        if isinstance(slips, dict) and not slips.get(
                "generation_id"):
            slips["generation_id"] = generation_id
            if not slips.get("date"):
                slips["date"] = board_date
            with open(slips_path, "w") as handle:
                json.dump(slips, handle)
    events_raw = json.dumps(
        [present_event(event_id)], sort_keys=True).encode()
    with open(os.path.join(folder, events_name), "wb") as handle:
        handle.write(events_raw)
    stamp = {
        "board_date": board_date, "generation": generation_id,
        "events_file": events_name,
        "events_sha256": hashlib.sha256(events_raw).hexdigest(),
        "fixture_count": 1, "fixture_ids": [event_id],
        "total_queries": 0, "task_count": 0,
        "proven_empty": True}
    pack = {"tiers": [], "producer": stamp}
    with open(os.path.join(
            folder, "aimode_cloud_query_pack.json"), "w") as handle:
        json.dump(pack, handle)
    provenance = {
        "basis": "empty_pack_provenance_no_queries_remaining",
        "proven_empty": True, "board_date": board_date,
        "generation_id": generation_id, "fixture_count": 1,
        "total_queries": 0, "task_count": 0}
    census = {
        "board_date": board_date, "generation_id": generation_id,
        "queried": 0, "answered": 0, "accepted": 0, "joined": 0,
        "consumed": 0, "rejected": 0, "pending": 0,
        "unavailable": 0, "expired": 0, "stop_reason": None,
        "structured_present": [],
        "acquired_fixture_count": 1,
        "acquired_fixture_coverage": {
            "basis": "pack_producer_provenance",
            "board_date": board_date,
            "generation_id": generation_id, "fixture_count": 1,
            "event_ids": [event_id], "required_fields": [],
            "required_field_count": 0,
            "pack_provenance": dict(stamp)},
        "empty_pack_provenance": provenance}
    with open(os.path.join(
            folder, "aimode_enrichment_census.json"), "w") as handle:
        json.dump(census, handle)
    with open(os.path.join(
            folder, "aimode_owner_job.json"), "w") as handle:
        json.dump({"board_date": board_date,
                   "generation_id": generation_id, "tasks": []},
                  handle)
    with open(os.path.join(
            folder, "aimode_owner_answers.json"), "w") as handle:
        json.dump({}, handle)
    manifest_doc = dict(manifest) if isinstance(manifest, dict) else {}
    manifest_doc.setdefault("schema", "board-generation-v1")
    manifest_doc["generation_id"] = generation_id
    manifest_doc["run_date"] = board_date
    manifest_doc.setdefault("pass", "main")
    manifest_doc.setdefault("state", "provisional")
    with open(manifest_path, "w") as handle:
        json.dump(manifest_doc, handle)
