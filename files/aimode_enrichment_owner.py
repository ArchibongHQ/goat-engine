"""Automatic AI Mode acquisition owner at enrichment time.

Purpose: Peter directive 29 Dec 2026, automatic at enrichment time
as agent driven code. The enrichment stage runs this one entry. It
claims the owner job atomically through aimode_owner_caller, writes
a cloud shard dispatch manifest for every pending missing field,
ingests verbatim shard evidence when present, and writes the census
analysis reads. No coordinator dispatch step exists.

Inputs: run folder, board date, generation, cloud query pack, the
identity of whichever agent is active, optional verbatim evidence
map and validator stage records. Shard evidence files named
aimode_shard<N>_evidence.json in the run folder are merged by exact
query when no evidence map is supplied.

Outputs: aimode_enrichment_dispatch.json naming shards, pacing and
stop reasons; aimode_enrichment_census.json with queried, answered,
accepted, joined, consumed, rejected, pending and
unavailable counts. Exit 0 only when the analysis gate is ready,
2 while dispatch or ingest is pending with tasks named, 3 when a
live lease is held by another agent, 4 when an empty pack has no
producer provenance proving empty, named in the census with no
traceback. Exit 5 is malformed evidence or pack, named in census, no traceback. A duplicate exit 3 writes
neither dispatch nor census, so it cannot race the lease owner.
Answered is never consumed. With no agent present the
deterministic driver runs the same entry successfully: claim,
pack, dispatch manifest, evidence ingest, census and gate are
deterministic code. Cloud browser queries are the one
agent-needed substep, named unavailable with pending keys in
census and dispatch. No Google answer is fabricated. Structured
evidence already present is validated, applied and consumed.
Analysis proceeds only when the gate is ready; otherwise the
gate-only check withholds by name, never silent.
Hard gate, Peter 29 Dec 2026 1:54am Nigerian time: no analysis
and no board without AI Mode enrichment for all acquired
fixtures. Every missing field is queried. Each task ends
reader-stamp consumed, or unavailable named with verbatim
evidence. Pending, captcha, malformed evidence, expired and
absent census block by name. No degraded proceed and no
partial fixture set. Structured present fields are named not
queried in the census. The analysis entry and the board entry
both enforce hard_gate before any output.
Captcha and usage limit stop a shard with pending named. HMAC
signing stays a named limit until Peter decides; no secret is
created on silence. Oracle code is never edited here.
"""

import argparse
import copy
import glob
import json
import os
import re
import tempfile
import time

from aimode_owner_caller import _check_pack_provenance, run_caller
from aimode_owner_pipeline import claim_job_file, tasks_from_tiers

DISPATCH_NAME = "aimode_enrichment_dispatch.json"
CENSUS_NAME = "aimode_enrichment_census.json"
FIELD_RANK = {"xg": 0, "referee": 1, "injuries": 1, "stats": 2}
DEFAULT_PACE_SECONDS = 5
DETERMINISTIC_AGENT = "deterministic-driver"
JOB_NAME = "aimode_owner_job.json"
ANSWERS_NAME = "aimode_owner_answers.json"
# Hard gate terminal states. Expired is not terminal here: an
# expired task was never answered and never named unavailable
# with verbatim evidence, so it blocks analysis and board.
HARD_TERMINAL_STATES = frozenset({"consumed", "unavailable_named"})


def _write_json(path, payload):
    """Write one JSON record atomically beside its target.

    The temporary name is unique per writer, so concurrent agents
    never share one fixed tmp path. The tmp file is removed if
    writing or replacing fails.
    """
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(
        dir=folder, prefix="." + os.path.basename(path) + ".",
        suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True)
            handle.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def build_dispatch(tasks, board_date, generation_id, agent_id,
                   shard_count=4, pace_seconds=DEFAULT_PACE_SECONDS):
    """Build the uncapped cloud shard dispatch manifest.

    Tasks sort expected goals first, then referee and injuries,
    then stats, then every other field, and deal round robin into
    shards so one stopped shard never holds a whole field. Pacing
    is settle wait per answer plus the named pause. Stop reasons
    name captcha and usage limit; pending keys stay exact.
    """
    ordered = sorted(tasks, key=lambda t: (
        FIELD_RANK.get(t.get("field"), 3), t.get("field") or "",
        t.get("event_id") or "", t.get("query") or ""))
    count = max(1, min(shard_count, len(ordered) or 1))
    shards = [{"shard": index + 1, "queries": [],
               "evidence_file": "aimode_shard%d_evidence.json"
               % (index + 1)} for index in range(count)]
    for index, task in enumerate(ordered):
        shards[index % count]["queries"].append({
            "task_id": task.get("task_id"),
            "event_id": task.get("event_id"),
            "field": task.get("field"),
            "side": task.get("side"),
            "query": task.get("query")})
    return {
        "stage": "enrichment",
        "board_date": board_date,
        "generation_id": generation_id,
        "owner_agent": agent_id,
        "driver_mode": ("deterministic" if agent_id
                        == DETERMINISTIC_AGENT else "agent"),
        "agent_needed": {
            "substep": "cloud browser shard queries",
            "status": ("unavailable_named" if agent_id
                       == DETERMINISTIC_AGENT
                       else "shard_dispatch_named"),
            "rule": "pending named in census; hard gate "
                    "blocks analysis and board by name, no "
                    "degraded proceed, no partial fixture "
                    "set, no fabricated answers"},
        "query_count": len(ordered),
        "shard_count": count,
        "pace_seconds": pace_seconds,
        "page_reuse": "one page per shard, many queries in sequence",
        "stop_reasons": ["captcha", "usage_limit"],
        "evidence_rule": "verbatim answers keyed by exact query",
        "hmac_limit": "signing pending Peter decision, no secret "
                      "created on silence",
        "shards": shards,
    }


def _coverage_record(census, pack=None, tasks=None):
    """Acquired fixture coverage record for the hard gate.

    Positive coverage comes from the pack producer fixture
    count when stamped, otherwise from the unique fixture ids
    in owner tasks and structured present records. Zero
    fixtures are named only by an empty-pack provenance stamp
    proving zero acquired fixtures. No coverage is invented:
    an unstamped empty pack records count zero with no
    provenance, and the hard gate blocks it by name.
    """
    board_date = census.get("board_date")
    generation_id = census.get("generation_id")
    stamp = pack.get("producer") if isinstance(pack, dict) else None
    if not isinstance(stamp, dict):
        stamp = {}
    if tasks is None and pack is not None:
        try:
            tasks = tasks_from_tiers(pack)
        except (TypeError, ValueError, KeyError):
            tasks = []
    event_ids = sorted({
        str(task.get("event_id")) for task in tasks or []
        if isinstance(task, dict) and task.get("event_id")})
    structured = census.get("structured_present") or []
    if isinstance(structured, list):
        event_ids = sorted(set(event_ids) | {
            str(row.get("event_id")) for row in structured
            if isinstance(row, dict) and row.get("event_id")})
    stamp_ids = stamp.get("fixture_ids")
    if isinstance(stamp_ids, list) and stamp_ids and all(
            isinstance(value, str) and value
            for value in stamp_ids):
        event_ids = sorted(set(stamp_ids))
    required = {(str(task.get("event_id")),
                 str(task.get("field")),
                 str(task.get("side") or ""))
                for task in tasks or []
                if isinstance(task, dict) and task.get("event_id")
                and task.get("field")}
    if isinstance(structured, list):
        required |= {(str(row.get("event_id")),
                      str(row.get("field")),
                      str(row.get("side") or ""))
                     for row in structured
                     if isinstance(row, dict)
                     and row.get("event_id") and row.get("field")}
    required_fields = [
        {"event_id": event_id, "field": field, "side": side}
        for event_id, field, side in sorted(required)]
    pack_provenance = None
    if stamp:
        pack_provenance = {
            "board_date": stamp.get("board_date"),
            "generation": stamp.get("generation"),
            "fixture_count": stamp.get("fixture_count"),
            "fixture_ids": stamp.get("fixture_ids"),
            "total_queries": stamp.get("total_queries"),
            "task_count": stamp.get("task_count"),
            "proven_empty": stamp.get("proven_empty")}
    fixture_count = stamp.get("fixture_count")
    if isinstance(fixture_count, bool) \
            or not isinstance(fixture_count, int) \
            or fixture_count < 0:
        fixture_count = None
    empty_provenance = None
    if stamp.get("proven_empty") is True \
            and stamp.get("total_queries") == 0 \
            and stamp.get("task_count") == 0 \
            and fixture_count is not None:
        basis = ("empty_pack_provenance_zero_acquired_fixtures"
                 if fixture_count == 0
                 else "empty_pack_provenance_no_queries_remaining")
        empty_provenance = {
            "basis": basis,
            "proven_empty": True,
            "board_date": board_date,
            "generation_id": generation_id,
            "fixture_count": fixture_count,
            "total_queries": 0,
            "task_count": 0}
    if fixture_count:
        coverage = {
            "basis": "pack_producer_provenance",
            "board_date": board_date,
            "generation_id": generation_id,
            "fixture_count": fixture_count,
            "event_ids": event_ids,
            "required_fields": required_fields,
            "required_field_count": len(required_fields),
            "pack_provenance": pack_provenance}
        return fixture_count, coverage, empty_provenance
    if event_ids:
        coverage = {
            "basis": "owner_job_tasks_and_structured_present",
            "board_date": board_date,
            "generation_id": generation_id,
            "fixture_count": len(event_ids),
            "event_ids": event_ids,
            "required_fields": required_fields,
            "required_field_count": len(required_fields),
            "pack_provenance": pack_provenance}
        return len(event_ids), coverage, empty_provenance
    if empty_provenance is not None and fixture_count == 0:
        return 0, dict(empty_provenance), empty_provenance
    return 0, None, empty_provenance


def _census_view(census, refused, pack=None, tasks=None):
    """Flatten owner census into the enrichment census states."""
    funnel = census.get("funnel") or {}
    by_state = census.get("by_state") or {}
    fixture_count, coverage, empty_provenance = _coverage_record(
        census, pack=pack, tasks=tasks)
    return {
        "board_date": census.get("board_date"),
        "generation_id": census.get("generation_id"),
        "queried": census.get("total", 0),
        "answered": funnel.get("answered", 0),
        "accepted": funnel.get("accepted", 0),
        "joined": funnel.get("joined", 0),
        "consumed": funnel.get("consumed", 0),
        "rejected": len(refused or []),
        "pending": by_state.get("pending", 0)
        + by_state.get("claimed", 0),
        "unavailable": by_state.get("unavailable_named", 0),
        "expired": by_state.get("expired", 0),
        "by_field": census.get("by_field") or {},
        "owner": census.get("owner"),
        "lease_expires_at": census.get("lease_expires_at"),
        "stop_reason": census.get("stop_reason"),
        # Structured present fields are named not queried, so
        # the hard gate can tell a lawful skip from a missing
        # query. Absent means none were recorded.
        "structured_present": census.get("structured_present")
        or [],
        "acquired_fixture_count": fixture_count,
        "acquired_fixture_coverage": coverage,
        "empty_pack_provenance": empty_provenance,
        "hard_gate_rule": "no analysis or board without AI "
                          "Mode enrichment for all acquired "
                          "fixtures; no degraded proceed",
    }


def _pack_key_map(pack):
    """Map cache key and exact query to the exact pack query.

    Shard evidence is recorded keyed by cache key with object
    answers, while the owner caller ingests exact query to
    verbatim text. This map is the one unification route. A cache
    key naming two different queries refuses by name.
    """
    mapping = {}
    tiers = pack.get("tiers") if isinstance(pack, dict) else pack
    entries = []
    if isinstance(tiers, list):
        for tier in tiers:
            if isinstance(tier, dict) and isinstance(
                    tier.get("entries"), list):
                entries.extend(dict(e, _tier=tier.get("tier")) if isinstance(e, dict) else e for e in tier["entries"])
    if isinstance(pack, dict) and isinstance(
            pack.get("entries"), list):
        entries.extend(pack["entries"])
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("query"):
            continue
        query = str(entry["query"])
        mapping[query] = query
        cache_key = entry.get("cache_key")
        if not cache_key and entry.get("team") and entry.get("_tier") in (None, "xg", "xg_all_fixtures"):
            # Real pack entries carry team and league, shard
            # evidence is keyed team|league normalised.
            cache_key = "%s|%s" % (
                " ".join(str(entry["team"]).lower().split()),
                " ".join(str(entry.get("league") or "").lower().split()))
        if cache_key:
            cache_key = str(cache_key)
            if cache_key in mapping and mapping[cache_key] != query:
                raise ValueError(
                    "pack cache key %r names two queries" % cache_key)
            mapping[cache_key] = query
    return mapping


def _serialise_answer(key, value, source):
    """Verbatim text for one answer, object serialised as recorded."""
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True)
    raise ValueError(
        "malformed evidence for %r in %s: answer must be text or "
        "recorded object, got %s"
        % (key, source, type(value).__name__))


def _normalise_evidence(evidence, pack, source):
    """Exact-query verbatim evidence map, conflicts refused by name."""
    if not isinstance(evidence, dict):
        raise ValueError(
            "malformed evidence in %s: answers must be a map" % source)
    mapping = _pack_key_map(pack)
    result = {}
    for key, value in evidence.items():
        if key not in mapping:
            raise ValueError(
                "evidence key %r in %s names no pack query or "
                "cache key" % (key, source))
        query = mapping[key]
        text = _serialise_answer(key, value, source)
        if query in result and result[query] != text:
            raise ValueError(
                "conflicting evidence for %r in %s" % (key, source))
        result[query] = text
    return result


def _evidence_from_shards(run_dir, pack):
    """Merge verbatim shard evidence files by exact query.

    Each file holds an answers map keyed by cache key or exact
    query, with text or recorded object answers. Conflicting or
    malformed evidence refuses by name, never silently dropped.
    """
    evidence = {}
    for path in sorted(glob.glob(os.path.join(
            run_dir, "aimode_shard*_evidence.json"))):
        name = os.path.basename(path)
        try:
            with open(path, encoding="utf-8") as handle:
                record = json.load(handle)
        except (OSError, ValueError) as error:
            raise ValueError(
                "malformed shard evidence %s: %s" % (name, error))
        answers = record.get("answers") if isinstance(
            record, dict) else None
        if not isinstance(answers, dict):
            raise ValueError(
                "malformed shard evidence %s: no answers map" % name)
        for key, value in answers.items():
            for query, text in _normalise_evidence(
                    {key: value}, pack, name).items():
                if query in evidence and evidence[query] != text:
                    raise ValueError(
                        "conflicting evidence for %r in %s"
                        % (key, name))
                evidence[query] = text
    return evidence


def _validate_apply(run_dir, pack, evidence, board_date, pack_path=None):
    """Validator, apply and consumed route inside the entry.

    Answered evidence is validated per field, applied where
    analysis reads, read back, and only then recorded accepted,
    joined and consumed through the consumed producer. Returns
    the three task id lists for the owner caller. Answered alone
    never reaches any list.
    """
    tasks = tasks_from_tiers(pack)
    entries = {}
    tiers = pack.get("tiers") if isinstance(pack, dict) else pack
    if isinstance(tiers, list):
        for tier in tiers:
            if isinstance(tier, dict):
                for entry in tier.get("entries") or []:
                    if isinstance(entry, dict) and entry.get("query"):
                        entries[str(entry["query"])] = entry
    events = []
    events_path = os.path.join(run_dir, "events.json")
    if os.path.exists(events_path):
        with open(events_path, encoding="utf-8") as handle:
            packet = json.load(handle)
        events = packet.get("events") or packet.get(
            "fixtures") or [] if isinstance(packet, dict) else packet
    applied = copy.deepcopy(events if isinstance(events, list) else [])
    by_event = {str(e.get("eventId") or e.get("event_id")): e
                for e in applied if isinstance(e, dict)}
    # Expected goals through the existing validator and apply.
    from aimode_xg import apply_to_events, cache_key, ingest_answers
    queue, answers = [], {}
    for task in tasks:
        if task["field"] != "xg" or task["query"] not in evidence:
            continue
        entry = entries.get(task["query"]) or {}
        team = entry.get("team") or (
            by_event.get(task["event_id"]) or {}).get(task["side"])
        if not team:
            continue
        key = cache_key(team, entry.get("league") or (
            by_event.get(task["event_id"]) or {}).get("league"))
        queue.append({"cache_key": key, "team": team,
                      "query": task["query"]})
        answers[key] = evidence[task["query"]]
    cache, report = ingest_answers(answers, queue)
    if applied:
        apply_to_events(applied, cache)
    accepted_keys = set(report["accepted"])
    records = []
    for task in tasks:
        accepted = joined = consumed = 0
        if task["query"] in evidence:
            entry = entries.get(task["query"]) or {}
            event = by_event.get(task["event_id"])
            if task["field"] == "xg":
                team = entry.get("team") or (
                    event or {}).get(task["side"])
                key = cache_key(team, entry.get("league") or (
                    event or {}).get("league")) if team else None
                if key in accepted_keys:
                    accepted = 1
                    side_block = ((event or {}).get("xg") or {}).get(
                        task["side"])
                    if isinstance(side_block, dict) and \
                            side_block.get("xgf") is not None:
                        joined = consumed = 1
            else:
                try:
                    value = json.loads(evidence[task["query"]])
                except ValueError:
                    value = None
                unavailable = isinstance(value, dict) and (
                    value.get("xg_basis") == "unavailable" or
                    value.get("status") in ("unknown", "unavailable",
                                            "none_reported"))
                if value is not None and not unavailable:
                    accepted = 1
                    if event is not None:
                        from aimode_gapfill import apply_gapfill
                        trace = apply_gapfill(event, [{
                            "field": task["field"],
                            "side": task["side"], "value": value,
                            "status": "accepted"}],
                            run_date=board_date)
                        if trace and trace[0].get("written_to"):
                            joined = consumed = 1
        records.append({
            "field": task["field"], "eventId": task["event_id"],
            "side": task["side"], "accepted": accepted,
            "joined_bucket": joined, "consumed": consumed,
            "still_missing": not consumed})
    _write_json(os.path.join(run_dir, "aimode_owner_evidence.json"),
                evidence)
    _write_json(os.path.join(run_dir, "aimode_apply_records.json"),
                records)
    _write_json(os.path.join(
        run_dir, "events_aimode_applied.json"), applied)
    canonical_pack = os.path.join(
        run_dir, "aimode_cloud_query_pack.json")
    _write_json(canonical_pack, pack)
    if pack_path is None:
        pack_path = canonical_pack
    from aimode_consumed_producer import produce_consumed
    produce_consumed(run_dir, pack_path)
    with open(os.path.join(
            run_dir, "aimode_owner_consumed.json"),
            encoding="utf-8") as handle:
        consumed_record = json.load(handle)
    return (consumed_record["accepted_task_ids"],
            consumed_record["joined_task_ids"],
            consumed_record["consumed_task_ids"])


def _live_lease(run_dir, agent_id, now):
    """Live lease held by another owner, read only, or None.

    Checked before any evidence, pack, apply, consumed or census
    write, so a duplicate agent is write-free from the first byte.
    A malformed saved record is not a lease; the atomic claim
    below refuses it by name under the lock.
    """
    path = os.path.join(run_dir, JOB_NAME)
    try:
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict):
        return None
    owner = record.get("owner")
    expires = record.get("lease_expires_at")
    if owner and owner != agent_id and isinstance(
            expires, (int, float)) and not isinstance(expires, bool) \
            and expires > now:
        return {"owner": owner, "lease_expires_at": expires,
                "record": record}
    return None


def _duplicate_result(board_date, generation_id, lease):
    """Exit 3 result for a duplicate, census view only, no writes."""
    record = lease.get("record") or {}
    tasks = record.get("tasks") or []
    by_state = {}
    for task in tasks:
        if isinstance(task, dict):
            state = task.get("state") or "pending"
            by_state[state] = by_state.get(state, 0) + 1
    census = _census_view(
        {"board_date": board_date, "generation_id": generation_id,
         "total": len(tasks), "by_state": by_state,
         "owner": lease["owner"],
         "lease_expires_at": lease["lease_expires_at"],
         "stop_reason": "duplicate_live_lease"}, [], tasks=tasks)
    return {"exit_code": 3, "claimed": False,
            "owner": lease["owner"], "dispatch_ready": False,
            "census": census, "gate": None}


def _read_json_record(run_dir, name, blockers, absent_label):
    """Read one run-folder JSON record, blocker named on failure.

    Returns the record dict, or None with a blocker appended.
    Absent and malformed are different named defects.
    """
    path = os.path.join(run_dir, name)
    if not os.path.exists(path):
        blockers.append("%s: %s absent in run folder"
                        % (absent_label, name))
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
    except (OSError, ValueError):
        blockers.append("malformed_%s: %s unreadable count 1"
                        % (absent_label.replace("absent_", ""),
                           name))
        return None
    if not isinstance(record, dict):
        blockers.append("malformed_%s: %s is not a record"
                        % (absent_label.replace("absent_", ""),
                           name))
        return None
    return record


def _identity_blockers(census, job):
    """Exact board date and generation agreement blockers.

    Identity is required in both records. Missing, blank or
    non-text identity blocks by name, and any census value
    that differs from the owner job blocks as a mismatch.
    An old empty record cannot pass on agreement alone,
    because coverage is checked separately below.
    """
    blockers = []
    for key in ("board_date", "generation_id"):
        values = {}
        for label, record in (("census", census),
                              ("owner_job", job)):
            value = record.get(key) if isinstance(
                record, dict) else None
            values[label] = value
            if not isinstance(value, str) or not value.strip():
                blockers.append(
                    "missing_identity: %s %s absent or blank"
                    % (label, key))
        if isinstance(values["census"], str) \
                and values["census"].strip() \
                and isinstance(values["owner_job"], str) \
                and values["owner_job"].strip() \
                and values["census"] != values["owner_job"]:
            blockers.append(
                "census_mismatch: %s differs count 1" % key)
    return blockers


def _pack_blockers(run_dir, census, coverage, tasks, count):
    """Reconcile pack provenance, fixtures and required fields.

    The pack producer stamp is the acquired universe record.
    Its fixture identities, fixture count, total queries and
    task count must agree with census coverage and the owner
    job, pack tasks must match owner job tasks exactly, and
    required fields must match pack tasks plus structured
    present fields. An omitted fixture or field blocks by
    bounded label and count. Writes nothing.
    """
    if not run_dir:
        return ["pack_provenance: run folder absent count 1"]
    path = os.path.join(run_dir, "aimode_cloud_query_pack.json")
    if not os.path.exists(path):
        return ["pack_provenance: pack file absent count 1"]
    try:
        with open(path, encoding="utf-8") as handle:
            pack = json.load(handle)
    except (OSError, ValueError):
        return ["pack_provenance: pack file malformed count 1"]
    if not isinstance(pack, dict):
        return ["pack_provenance: pack is not a record count 1"]
    stamp = pack.get("producer")
    if not isinstance(stamp, dict):
        return ["pack_provenance: producer stamp absent count 1"]
    blockers = []
    if stamp.get("board_date") != census.get("board_date") \
            or stamp.get("generation") != census.get(
                "generation_id"):
        blockers.append(
            "pack_provenance: identity differs count 1")
    if stamp.get("fixture_count") != count:
        blockers.append(
            "pack_provenance: fixture count differs "
            "recorded %s acquired %d"
            % (stamp.get("fixture_count")
               if isinstance(stamp.get("fixture_count"), int)
               else "not_count", count))
    stamp_ids = stamp.get("fixture_ids")
    coverage_ids = coverage.get("event_ids") if isinstance(
        coverage, dict) else None
    if not isinstance(stamp_ids, list) \
            or not all(isinstance(v, str) and v
                       for v in stamp_ids) \
            or len(stamp_ids) != count \
            or len(stamp_ids) != len(set(stamp_ids)) \
            or not isinstance(coverage_ids, list) \
            or sorted(stamp_ids) != sorted(coverage_ids):
        blockers.append(
            "pack_provenance: fixture identities differ "
            "stamp_count %d coverage_count %d acquired %d"
            % (len(stamp_ids) if isinstance(stamp_ids, list)
               else 0,
               len(coverage_ids)
               if isinstance(coverage_ids, list) else 0,
               count))
    try:
        pack_tasks = tasks_from_tiers(pack)
    except (TypeError, ValueError, KeyError):
        return blockers + [
            "pack_provenance: pack tasks malformed count 1"]
    if stamp.get("task_count") != len(tasks) \
            or stamp.get("total_queries") != len(pack_tasks) \
            or len(pack_tasks) != len(tasks):
        blockers.append(
            "pack_provenance: task count differs stamp %s "
            "pack %d owner_job %d"
            % (stamp.get("task_count")
               if isinstance(stamp.get("task_count"), int)
               else "not_count",
               len(pack_tasks), len(tasks)))
    def identity(task):
        return (task.get("event_id"), task.get("field"),
                task.get("side") or "", task.get("query"))
    if sorted(map(identity, pack_tasks)) != sorted(
            map(identity, tasks)):
        blockers.append(
            "pack_provenance: pack tasks differ from owner "
            "job pack_count %d owner_job_count %d"
            % (len(pack_tasks), len(tasks)))
    structured = census.get("structured_present") or []
    required = {(t.get("event_id"), t.get("field"),
                 t.get("side") or "") for t in pack_tasks}
    if isinstance(structured, list):
        required |= {(row.get("event_id"), row.get("field"),
                      row.get("side") or "")
                     for row in structured
                     if isinstance(row, dict)}
    recorded = coverage.get("required_fields") if isinstance(
        coverage, dict) else None
    recorded_set = None
    if isinstance(recorded, list) and all(
            isinstance(row, dict) for row in recorded):
        recorded_set = {(row.get("event_id"), row.get("field"),
                         row.get("side") or "")
                        for row in recorded}
    if recorded_set != required \
            or not isinstance(coverage, dict) \
            or coverage.get("required_field_count") != len(required):
        blockers.append(
            "pack_provenance: required fields differ "
            "recorded_count %d required_count %d"
            % (len(recorded_set) if recorded_set else 0,
               len(required)))
    if tasks and isinstance(stamp_ids, list):
        required_fixtures = {row[0] for row in required}
        if required_fixtures != set(stamp_ids):
            blockers.append(
                "pack_provenance: required field fixtures "
                "differ required_count %d acquired %d"
                % (len(required_fixtures), count))
    recorded_stamp = coverage.get("pack_provenance") \
        if isinstance(coverage, dict) else None
    expected_stamp = {
        "board_date": stamp.get("board_date"),
        "generation": stamp.get("generation"),
        "fixture_count": stamp.get("fixture_count"),
        "fixture_ids": stamp.get("fixture_ids"),
        "total_queries": stamp.get("total_queries"),
        "task_count": stamp.get("task_count"),
        "proven_empty": stamp.get("proven_empty")}
    if recorded_stamp != expected_stamp:
        blockers.append(
            "pack_provenance: census stamp differs count 1")
    return blockers


def _coverage_blockers(census, job, tasks, run_dir=None):
    """Positive acquired fixture coverage blockers.

    Ready needs a positive acquired fixture count with a
    named coverage record carrying the same board date,
    generation and count, or a named empty-pack provenance
    record proving zero acquired fixtures with zero tasks.
    A zero-task job with positive fixtures and no queries
    remaining needs the named empty-pack provenance too.
    """
    blockers = []
    if not isinstance(census, dict):
        return ["acquired_fixture_coverage: census absent, "
                "no acquired fixture coverage recorded"]
    count = census.get("acquired_fixture_count")
    coverage = census.get("acquired_fixture_coverage")
    provenance = census.get("empty_pack_provenance")
    board_date = census.get("board_date")
    generation_id = census.get("generation_id")
    if isinstance(count, bool) or not isinstance(count, int) \
            or count < 0:
        return ["acquired_fixture_coverage: acquired fixture "
                "count is not a recorded count count 1"]
    task_fixtures = {str(task.get("event_id")) for task in tasks
                     if task.get("event_id")}
    if len(task_fixtures) > count:
        blockers.append(
            "acquired_fixture_coverage: owner job holds %d "
            "fixtures against recorded acquired count %d"
            % (len(task_fixtures), count))
    def record_agrees(record, expected_count):
        return isinstance(record, dict) \
            and isinstance(record.get("basis"), str) \
            and bool(record["basis"].strip()) \
            and record.get("board_date") == board_date \
            and record.get("generation_id") == generation_id \
            and record.get("fixture_count") == expected_count
    if count > 0:
        if not record_agrees(coverage, count):
            blockers.append(
                "acquired_fixture_coverage: positive acquired "
                "fixture coverage record absent or disagrees "
                "on board date, generation or fixture count")
        elif isinstance(coverage.get("event_ids"), list):
            event_ids = coverage["event_ids"]
            if not all(isinstance(value, str) and value
                       for value in event_ids) \
                    or len(event_ids) != len(set(event_ids)) \
                    or len(event_ids) > count \
                    or (coverage.get("basis") == \
                        "owner_job_tasks_and_structured_present"
                        and (len(event_ids) != count
                             or not task_fixtures <= set(event_ids))):
                blockers.append(
                    "acquired_fixture_coverage: coverage event "
                    "ids do not cover owner job fixtures")
        blockers.extend(_pack_blockers(
            run_dir, census, coverage, tasks, count))
        if not tasks:
            if not record_agrees(provenance, count) \
                    or provenance.get("proven_empty") is not True \
                    or provenance.get("total_queries") != 0 \
                    or provenance.get("task_count") != 0:
                blockers.append(
                    "acquired_fixture_coverage: zero tasks with "
                    "positive fixtures needs named empty-pack "
                    "provenance proving no queries remaining")
        return blockers
    # Zero acquired fixtures: only the named empty-pack
    # provenance record can open the gate, with zero tasks.
    if tasks:
        blockers.append(
            "acquired_fixture_coverage: zero acquired fixtures "
            "recorded beside %d owner job tasks" % len(tasks))
    zero_basis = "empty_pack_provenance_zero_acquired_fixtures"
    if not record_agrees(provenance, 0) \
            or provenance.get("basis") != zero_basis \
            or provenance.get("proven_empty") is not True \
            or provenance.get("total_queries") != 0 \
            or provenance.get("task_count") != 0:
        blockers.append(
            "acquired_fixture_coverage: zero acquired fixtures "
            "needs named empty-pack provenance proving zero "
            "acquired fixtures")
    if not record_agrees(coverage, 0) \
            or coverage.get("basis") != zero_basis:
        blockers.append(
            "acquired_fixture_coverage: zero acquired fixture "
            "coverage record absent or disagrees on board "
            "date, generation or fixture count")
    return blockers


def hard_gate(run_dir):
    """Hard AI Mode enrichment gate for analysis and board.

    Peter, 29 Dec 2026 1:54am Nigerian time: no analysis and
    no board without AI Mode enrichment for all acquired
    fixtures. Ready only when board date and generation are
    present in the census and owner job and agree exactly,
    positive acquired fixture coverage is recorded or a
    named empty-pack provenance record proves zero acquired
    fixtures, every task is reader-stamp consumed or
    unavailable named with verbatim evidence, and no stop
    reason stands.
    Pending, claimed, answered, accepted, joined and expired
    all block by fixture and field. Absent or malformed
    census blocks. There is no degraded proceed and no
    partial fixture set. Structured present fields stay
    named not queried in the census and never block.
    Returns ready, exit_code, blockers, census and
    structured_present. Writes nothing.
    """
    blockers = []
    census = _read_json_record(
        run_dir, CENSUS_NAME, blockers, "absent_census")
    job = _read_json_record(
        run_dir, JOB_NAME, blockers, "absent_owner_job")
    answers = {}
    answers_path = os.path.join(run_dir, ANSWERS_NAME)
    if os.path.exists(answers_path):
        try:
            with open(answers_path, encoding="utf-8") as handle:
                loaded = json.load(handle)
            if isinstance(loaded, dict):
                answers = loaded
            else:
                blockers.append(
                    "malformed_answers: %s is not a map"
                    % ANSWERS_NAME)
        except (OSError, ValueError):
            blockers.append(
                "malformed_answers: %s unreadable count 1"
                % ANSWERS_NAME)
    tasks = []
    if job is not None:
        raw_tasks = job.get("tasks")
        if isinstance(raw_tasks, list):
            tasks = [t for t in raw_tasks if isinstance(t, dict)]
            if len(tasks) != len(raw_tasks):
                blockers.append(
                    "malformed_owner_job: task rows are not "
                    "records")
        else:
            blockers.append(
                "malformed_owner_job: no task list recorded")
    blockers.extend(_identity_blockers(census, job))
    blockers.extend(_coverage_blockers(
        census, job, tasks, run_dir=run_dir))
    # Blocker text is bounded labels and counts only. Recorded
    # event ids, reasons and values never echo, so a code-shaped
    # or secret-shaped recorded string cannot reach console or
    # withheld output through this gate.
    incomplete = {}
    proof_missing = {}
    for task in tasks:
        state = task.get("state")
        field = task.get("field")
        if not isinstance(field, str) or not re.fullmatch(
                r"[a-z][a-z0-9_]{0,40}", field):
            field = "other_field"
        if state not in HARD_TERMINAL_STATES:
            state_label = state if state in (
                "pending", "claimed", "answered", "accepted",
                "joined", "expired") else "other_state"
            key = (state_label, field,
                   bool(task.get("reason")))
            incomplete[key] = incomplete.get(key, 0) + 1
            continue
        if state == "consumed":
            milestones = task.get("milestones")
            milestones = set(milestones) if isinstance(
                milestones, list) else set()
            if not {"accepted", "joined"} <= milestones:
                key = ("consumed_without_reader_stamp", field)
                proof_missing[key] = proof_missing.get(key, 0) + 1
            if not answers.get(task.get("query")):
                key = ("consumed_without_verbatim_evidence",
                       field)
                proof_missing[key] = proof_missing.get(key, 0) + 1
        if state == "unavailable_named":
            if not task.get("reason"):
                key = ("unavailable_without_reason", field)
                proof_missing[key] = proof_missing.get(key, 0) + 1
            if not answers.get(task.get("query")):
                key = ("unavailable_without_verbatim_evidence",
                       field)
                proof_missing[key] = proof_missing.get(key, 0) + 1
    for (state_label, field, has_reason), amount in sorted(
            incomplete.items()):
        blockers.append(
            "enrichment_incomplete: state %s field %s "
            "reason_recorded %s count %d"
            % (state_label, field,
               "yes" if has_reason else "no", amount))
    for (label, field), amount in sorted(proof_missing.items()):
        blockers.append("%s: field %s count %d"
                        % (label, field, amount))
    if census is not None:
        stop_reason = census.get("stop_reason")
        if stop_reason:
            label = "recorded_stop_reason"
            if isinstance(stop_reason, str):
                for prefix in ("captcha", "usage_limit",
                               "malformed", "duplicate",
                               "unavailable", "expired"):
                    if stop_reason.startswith(prefix):
                        label = prefix
                        break
            blockers.append(
                "enrichment_stop_reason: %s count 1" % label)
        counts = {
            "queried": len(tasks),
            "consumed": sum(1 for t in tasks
                            if t.get("state") == "consumed"),
            "unavailable": sum(
                1 for t in tasks
                if t.get("state") == "unavailable_named"),
            "expired": sum(1 for t in tasks
                           if t.get("state") == "expired"),
            "pending": sum(
                1 for t in tasks
                if t.get("state") not in HARD_TERMINAL_STATES
                and t.get("state") != "expired"),
        }
        for key, expected in sorted(counts.items()):
            recorded = census.get(key)
            if recorded != expected:
                blockers.append(
                    "census_mismatch: %s recorded %s owner "
                    "job count %d"
                    % (key,
                       recorded if isinstance(recorded, int)
                       and not isinstance(recorded, bool)
                       else "not_count", expected))
    structured = []
    if census is not None and isinstance(
            census.get("structured_present"), list):
        structured = census["structured_present"]
    ready = not blockers
    return {"ready": ready,
            "exit_code": 0 if ready else 2,
            "blockers": blockers,
            "census": census,
            "structured_present": structured,
            "rule": "no analysis or board without AI Mode "
                    "enrichment for all acquired fixtures; "
                    "no degraded proceed"}


def require_hard_gate(run_dir, stage):
    """Raise by name unless the hard enrichment gate is ready.

    Stage names the refusing entry, analysis or board, so the
    withheld reason says exactly what did not happen.
    """
    gate = hard_gate(run_dir)
    if not gate["ready"]:
        raise ValueError(
            "hard AI Mode enrichment gate blocks %s: %s"
            % (stage, "; ".join(gate["blockers"][:20])))
    return gate


def run_enrichment_owner(run_dir, board_date, generation_id, pack,
                         agent_id, evidence=None, now=None,
                         shard_count=4,
                         pace_seconds=DEFAULT_PACE_SECONDS,
                         consumed_ids=None, accepted_ids=None,
                         joined_ids=None, affected_ids=None, pack_path=None):
    """Claim, dispatch, ingest and census in one enrichment call.

    The atomic claim and gate live in aimode_owner_caller, so a
    duplicate live claim returns exit 3 and writes neither
    dispatch nor census. Only the claimed owner, or a non-3 exit,
    writes the census file.
    Pending tasks write the dispatch manifest the active agent
    drives through cloud shards, then reruns this entry to ingest.
    """
    if now is None:
        now = time.time()
    if not agent_id:
        # No agent present: deterministic driver owns queue state,
        # retries, preservation, validators, ingest, census and
        # gates. Browser queries are the named agent-needed
        # substep, unavailable and pending, never fabricated.
        agent_id = DETERMINISTIC_AGENT
    lease = _live_lease(run_dir, agent_id, now)
    if lease is not None:
        return _duplicate_result(board_date, generation_id, lease)
    try:
        _check_pack_provenance(
            pack, board_date, generation_id, tasks_from_tiers(pack))
    except ValueError as error:
        census = _census_view(
            {"board_date": board_date,
             "generation_id": generation_id, "total": 0,
             "stop_reason": "empty_pack_refused: %s" % error}, [], pack=pack)
        _write_json(os.path.join(run_dir, CENSUS_NAME), census)
        return {"exit_code": 4, "claimed": False, "owner": None,
                "dispatch_ready": False, "census": census,
                "gate": None}
    # Atomic claim before evidence normalisation or validate and
    # apply writes. A duplicate refused here has written nothing.
    claim = claim_job_file(
        os.path.join(run_dir, JOB_NAME), pack, board_date,
        generation_id, agent_id, now, pace_seconds=0,
        batch_size=50, lease_seconds=300)
    if not claim["claimed"]:
        return _duplicate_result(board_date, generation_id, {
            "owner": claim.get("owner"),
            "lease_expires_at": claim.get("lease_expires_at"),
            "record": {}})
    _write_json(os.path.join(
        run_dir, "aimode_cloud_query_pack.json"), pack)
    try:
        if evidence is None:
            evidence = _evidence_from_shards(run_dir, pack)
        else:
            evidence = _normalise_evidence(
                evidence, pack, "supplied evidence")
        if accepted_ids is None and joined_ids is None and \
                consumed_ids is None:
            accepted_ids, joined_ids, consumed_ids = \
                _validate_apply(run_dir, pack, evidence, board_date,
                                pack_path=pack_path)
    except ValueError as error:
        census = _census_view(
            {"board_date": board_date,
             "generation_id": generation_id, "total": 0,
             "stop_reason": "malformed_evidence: %s" % error}, [], pack=pack)
        _write_json(os.path.join(run_dir, CENSUS_NAME), census)
        return {"exit_code": 5, "claimed": False, "owner": None,
                "dispatch_ready": False, "census": census,
                "gate": None}
    try:
        result = run_caller(run_dir, board_date, generation_id, pack,
                            agent_id, evidence,
                            consumed_ids=consumed_ids, now=now,
                            accepted_ids=accepted_ids,
                            joined_ids=joined_ids,
                            affected_ids=affected_ids)
    except ValueError as error:
        if "empty pack" not in str(error):
            raise
        census = _census_view(
            {"board_date": board_date,
             "generation_id": generation_id, "total": 0,
             "stop_reason": "empty_pack_refused: %s" % error}, [], pack=pack)
        _write_json(os.path.join(run_dir, CENSUS_NAME), census)
        return {"exit_code": 4, "claimed": False, "owner": None,
                "dispatch_ready": False, "census": census,
                "gate": None}
    census = _census_view(result["census"],
                          result.get("refused_unknown_queries"),
                          pack=pack)
    if result.get("claimed") or result["exit_code"] != 3:
        _write_json(os.path.join(run_dir, CENSUS_NAME), census)
    dispatch_ready = False
    if result["exit_code"] == 2 and result.get("claimed"):
        # Dispatch only tasks still pending or claimed in the saved
        # job. Answered tasks carry verbatim and are never redriven.
        pending_ids = set()
        job_path = os.path.join(run_dir, "aimode_owner_job.json")
        if os.path.exists(job_path):
            with open(job_path, encoding="utf-8") as handle:
                record = json.load(handle)
            pending_ids = {t["task_id"] for t in record["tasks"]
                           if t.get("state") in ("pending",
                                                  "claimed")}
        tasks = tasks_from_tiers(pack)
        pending = [t for t in tasks
                   if t["task_id"] in pending_ids]
        manifest = build_dispatch(pending, board_date,
                                  generation_id, agent_id,
                                  shard_count=shard_count,
                                  pace_seconds=pace_seconds)
        if pending:
            _write_json(os.path.join(
                run_dir, DISPATCH_NAME), manifest)
            dispatch_ready = True
    return {"exit_code": result["exit_code"],
            "claimed": result.get("claimed", False),
            "owner": result.get("owner"),
            "dispatch_ready": dispatch_ready,
            "census": census, "gate": result.get("gate")}


def main(argv=None):
    """Command line entry the enrichment stage invokes."""
    parser = argparse.ArgumentParser(
        description="Run AI Mode owner at enrichment time.")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--date")
    parser.add_argument("--generation")
    parser.add_argument("--pack")
    parser.add_argument("--agent")
    parser.add_argument("--evidence")
    parser.add_argument("--now", type=float)
    parser.add_argument("--shards", type=int, default=4)
    parser.add_argument(
        "--gate-only", action="store_true",
        help="hard gate check only: exit 0 ready, exit 2 "
             "blocked with every blocker named, writes nothing")
    args = parser.parse_args(argv)
    if args.gate_only:
        gate = hard_gate(args.run_dir)
        if gate["ready"]:
            print("hard AI Mode enrichment gate ready: every "
                  "acquired fixture consumed or unavailable "
                  "named with verbatim evidence")
        else:
            print("hard AI Mode enrichment gate blocks "
                  "analysis and board: %s"
                  % "; ".join(gate["blockers"][:20]))
        return gate["exit_code"]
    for flag in ("date", "generation", "pack"):
        if not getattr(args, flag):
            parser.error("--%s is required without --gate-only"
                         % flag)
    agent_id = args.agent or DETERMINISTIC_AGENT
    now = args.now if args.now is not None else time.time()
    lease = _live_lease(args.run_dir, agent_id, now)
    if lease is not None:
        print("enrichment owner exit=3 duplicate live lease "
              "owner=%s writes nothing" % lease["owner"])
        return 3
    if not os.path.exists(args.pack):
        # Pack building is part of the entry, never a remembered
        # manual step. Missing events refuse by name in census.
        from aimode_pack_producer import produce_pack
        try:
            produce_pack(args.run_dir, args.date, args.generation,
                         out_path=args.pack)
        except ValueError as error:
            census = _census_view(
                {"board_date": args.date,
                 "generation_id": args.generation, "total": 0,
                 "stop_reason": "malformed_evidence: pack "
                                "producer refused: %s" % error}, [])
            _write_json(os.path.join(args.run_dir, CENSUS_NAME),
                        census)
            print("enrichment owner exit=5 pack refused: %s"
                  % error)
            return 5
    try:
        with open(args.pack, encoding="utf-8") as handle:
            pack = json.load(handle)
    except ValueError as error:
        census = _census_view(
            {"board_date": args.date,
             "generation_id": args.generation, "total": 0,
             "stop_reason": "malformed_evidence: pack malformed: "
                            "%s" % error}, [])
        _write_json(os.path.join(args.run_dir, CENSUS_NAME), census)
        print("enrichment owner exit=5 pack malformed")
        return 5
    evidence = None
    if args.evidence:
        with open(args.evidence, encoding="utf-8") as handle:
            evidence = json.load(handle)
    result = run_enrichment_owner(
        args.run_dir, args.date, args.generation, pack, agent_id,
        evidence=evidence, now=args.now, shard_count=args.shards,
        pack_path=args.pack)
    census = result["census"]
    print("enrichment owner exit=%d queried=%d answered=%d "
          "consumed=%d pending=%d unavailable=%d dispatch=%s"
          % (result["exit_code"], census["queried"],
             census["answered"], census["consumed"],
             census["pending"], census["unavailable"],
             result["dispatch_ready"]))
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
