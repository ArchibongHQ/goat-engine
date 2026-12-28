"""Pipeline wiring for the agent-agnostic AI Mode acquisition owner.

Purpose: lane 4572 built the owner job and lane 4570 built the cloud
shard dispatcher, but nothing in the pipeline called either, so a
board could still run with nobody driving acquisition. This stage is
the caller. It sits after fixture acquisition and enrichment and
before analysis, beside the existing backfill apply path.

Inputs: the cloud query pack dict from build_cloud_query_pack
(or its bare tiers list), board
date, generation id, the identity string of whichever agent is
active, an injected shard runner, and a clock value. Outputs: the
verbatim answers map for the existing cloud_raw_text_ask ingest seam,
the census by field and state, and the analysis gate. Answered is
never counted as consumed. The caller records consumed only after
the existing validator and apply path joins an answer, so analysis
waits with named pending tasks until then.

Job state saves to and loads from one plain record, so a replacement
agent resumes the same job after a lease expiry. The same record
shape works in the daily pipeline now and in a launched service
worker later. No agent product or model name is baked in.
"""

import hashlib

from aimode_acquisition_owner import AcquisitionJob
from aimode_cloud_dispatch import dispatch_cloud_shards

# Pack tier to owner field. Expected goals keep their own census line.
TIER_FIELDS = {
    "xg_all_fixtures": "xg",
    "referee_injuries_shared": "referee",
    "stats_gap_thin": "stats",
    "rate_fields": "rate",
}
FIELD_TIERS = {field: tier for tier, field in TIER_FIELDS.items()}


def _tiers_from_pack(pack):
    """Tiers list from a real pack dict or a bare tiers list.

    build_cloud_query_pack returns a dict with the tiers list
    inside it. Anything else is a shape fault and raises, because
    a malformed pack read as empty would open the analysis gate
    with nobody acquiring anything. An empty job is ready only
    when the pack proves empty: a tiers list present with every
    tier holding no entries, or an explicit empty tiers list.
    """
    if isinstance(pack, dict):
        if "tiers" not in pack:
            raise ValueError(
                "cloud query pack dict has no tiers list: keys %r"
                % (sorted(pack),))
        tiers = pack["tiers"]
    else:
        tiers = pack
    if not isinstance(tiers, list):
        raise ValueError(
            "cloud query pack tiers must be a list, got %r"
            % (type(tiers).__name__,))
    return tiers


def tasks_from_tiers(pack):
    """One owner task per pack entry, exact identity preserved.

    Accepts the real build_cloud_query_pack dict or a bare tiers
    list. Malformed tiers or entries raise naming tier and index,
    never skipped silently, so a dropped entry cannot hide as a
    smaller job. Duplicate exact queries keep separate tasks,
    because two fixtures can ask the same team question and each
    fixture needs its own consumed record before analysis.
    """
    tasks = []
    seen = set()
    for tier in _tiers_from_pack(pack):
        if not isinstance(tier, dict):
            raise ValueError("pack tier must be a dict, got %r"
                             % (type(tier).__name__,))
        tier_name = str(tier.get("tier") or "")
        entries = tier.get("entries")
        if not isinstance(entries, list):
            raise ValueError(
                "pack tier %r entries must be a list" % (tier_name,))
        stated = tier.get("queries")
        if stated is not None and stated != len(entries):
            raise ValueError(
                "pack tier %r states %r queries but holds %d entries"
                % (tier_name, stated, len(entries)))
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict) or not entry.get("query"):
                raise ValueError(
                    "pack tier %r entry %d has no query"
                    % (tier_name, index))
            event_id = str(entry.get("eventId")
                           or entry.get("event_id") or "")
            if not event_id:
                raise ValueError(
                    "pack tier %r entry %d has no eventId"
                    % (tier_name, index))
            field = entry.get("field") or TIER_FIELDS.get(
                tier_name, tier_name or "unknown")
            # Stable identity: tier, fixture, side, field and the
            # exact query digest, never the entry index. Reorder or
            # fixture expansion between early and main passes keeps
            # the same question under the same task, and a different
            # question can never inherit a consumed identity.
            digest = hashlib.sha256(
                str(entry["query"]).encode("utf-8")).hexdigest()[:12]
            task_id = "%s:%s:%s:%s:%s" % (
                tier_name or field, event_id,
                entry.get("side") or "-", field, digest)
            if task_id in seen:
                # Duplicate exact entry: one task per fixture
                # question is the unit analysis consumes.
                continue
            seen.add(task_id)
            tasks.append({
                "task_id": task_id,
                "event_id": event_id,
                "field": str(field),
                "side": entry.get("side"),
                "query": str(entry["query"]),
            })
    return tasks


def expand_job(job, pack):
    """Merge a later pack into the saved job, fixture expansion safe.

    New fixture tasks enter pending. Existing tasks keep state,
    attempts and reason, so consumed work is never redone and never
    transferred to a different question. Tasks absent from the new
    pack are retained and named, never deleted silently, and still
    gate analysis. Pack excluded_fixtures become named
    unavailable_named tasks when the event has no task yet, so an
    exclusion is census visible instead of a silent drop. Returns
    added, retained and excluded event ids for the census.
    """
    incoming = tasks_from_tiers(pack)
    incoming_ids = {t["task_id"] for t in incoming}
    added = []
    for task in incoming:
        if task["task_id"] in job.tasks:
            continue
        job.tasks[task["task_id"]] = {
            "task_id": task["task_id"], "event_id": task["event_id"],
            "field": task["field"], "side": task.get("side"),
            "query": task["query"], "state": "pending",
            "attempts": 0, "last_owner": None, "reason": None,
        }
        added.append(task["event_id"])
    retained = sorted({t["event_id"] for t in job.tasks.values()
                       if t["task_id"] not in incoming_ids
                       and t["state"] != "unavailable_named"})
    excluded = []
    raw_excluded = pack.get("excluded_fixtures") if isinstance(
        pack, dict) else None
    if raw_excluded is not None:
        if not isinstance(raw_excluded, list):
            raise ValueError(
                "pack excluded_fixtures must be a list, got %r"
                % (type(raw_excluded).__name__,))
        known_events = {t["event_id"] for t in job.tasks.values()}
        for index, item in enumerate(raw_excluded):
            if isinstance(item, dict):
                event_id = str(item.get("eventId")
                               or item.get("event_id") or "")
                reason = str(item.get("reason")
                             or "pack_excluded_fixture")
            else:
                event_id, reason = str(item or ""), "pack_excluded_fixture"
            if not event_id:
                raise ValueError(
                    "pack excluded_fixtures entry %d has no eventId"
                    % index)
            if event_id in known_events:
                continue
            task_id = "excluded:%s" % event_id
            job.tasks[task_id] = {
                "task_id": task_id, "event_id": event_id,
                "field": "excluded", "side": None,
                "query": "excluded fixture %s" % event_id,
                "state": "unavailable_named", "attempts": 0,
                "last_owner": None, "reason": reason,
            }
            known_events.add(event_id)
            excluded.append(event_id)
    return {"added_event_ids": sorted(set(added)),
            "retained_event_ids": retained,
            "excluded_event_ids": sorted(set(excluded)),
            "added_tasks": len(added)}


def _batch_tiers(batch):
    """Group one owner batch back into pack tiers for the dispatcher."""
    grouped = {}
    for task in batch:
        tier_name = FIELD_TIERS.get(task["field"], task["field"])
        grouped.setdefault(tier_name, []).append(
            {"query": task["query"], "eventId": task["event_id"],
             "side": task["side"]})
    return [{"tier": name, "entries": entries}
            for name, entries in grouped.items()]


def run_owner_stage(tiers, board_date, generation_id, agent_id,
                    runner, now, pace_seconds=60, batch_size=6,
                    lease_seconds=300, max_batches=None, job=None):
    """Claim the daily job and drive paced batches through shards.

    A live lease held by another agent returns claimed false with the
    owner named and the gate still waiting. Blocked or dropped
    queries return to pending by name. Nothing is edited, summarised
    or repaired here: answers pass through verbatim.
    """
    if job is None:
        job = AcquisitionJob(board_date, generation_id,
                             tasks_from_tiers(tiers),
                             batch_size=batch_size,
                             pace_seconds=pace_seconds,
                             lease_seconds=lease_seconds)
    else:
        # Early to main expansion cannot be skipped by handing in
        # the saved job: new fixtures enter pending before claiming.
        expand_job(job, tiers)
    claim = job.claim(agent_id, now)
    if not claim["claimed"]:
        return {"claimed": False, "owner": claim["owner"],
                "lease_expires_at": claim["lease_expires_at"],
                "resumed": False, "answers": {}, "job": job,
                "census": job.census(),
                "gate": job.analysis_gate(now)}
    answers = {}
    batches = 0
    while max_batches is None or batches < max_batches:
        batch = job.next_batch(agent_id, now)["tasks"]
        if not batch:
            break
        batches += 1
        result = dispatch_cloud_shards(_batch_tiers(batch), runner,
                                       shard_size=len(batch))
        answers.update(result["answers"])
        for task in batch:
            if task["query"] in result["answers"]:
                job.record(agent_id, task["task_id"], "answered", now)
            else:
                # Blocked, dropped or empty: back to pending by name,
                # never silently lost with the shard.
                job.record(agent_id, task["task_id"], "pending", now,
                           reason="shard_blocked_or_dropped")
        job.heartbeat(agent_id, now)
    return {"claimed": True, "owner": agent_id,
            "lease_expires_at": job.lease_expires_at,
            "resumed": claim["resumed"], "answers": answers,
            "job": job, "census": job.census(),
            "gate": job.analysis_gate(now)}


def mark_consumed(job, agent_id, task_ids, now):
    """Record consumption after the existing apply path joins answers.

    This is the only route to a ready analysis gate from answered
    tasks, so answered alone can never open analysis.
    """
    for task_id in task_ids:
        job.record(agent_id, task_id, "consumed", now)
    return job.analysis_gate(now)


def save_job(job):
    """Plain record a replacement agent can resume from."""
    return {
        "board_date": job.board_date,
        "generation_id": job.generation_id,
        "batch_size": job.batch_size,
        "pace_seconds": job.pace_seconds,
        "lease_seconds": job.lease_seconds,
        "owner": job.owner,
        "lease_expires_at": job.lease_expires_at,
        "last_heartbeat_at": job.last_heartbeat_at,
        "next_allowed_at": job.next_allowed_at,
        "stop_reason": job.stop_reason,
        "tasks": [dict(task) for task in job.tasks.values()],
    }


def load_job(record):
    """Rebuild a saved job with states, lease and pacing intact."""
    tasks = [{"task_id": t["task_id"], "event_id": t["event_id"],
              "field": t["field"], "side": t.get("side"),
              "query": t["query"]} for t in record["tasks"]]
    job = AcquisitionJob(record["board_date"], record["generation_id"],
                         tasks, batch_size=record["batch_size"],
                         pace_seconds=record["pace_seconds"],
                         lease_seconds=record["lease_seconds"])
    for saved in record["tasks"]:
        task = job.tasks[saved["task_id"]]
        task["state"] = saved["state"]
        task["attempts"] = saved.get("attempts", 0)
        task["last_owner"] = saved.get("last_owner")
        task["reason"] = saved.get("reason")
    job.owner = record.get("owner")
    job.lease_expires_at = record.get("lease_expires_at")
    job.last_heartbeat_at = record.get("last_heartbeat_at")
    job.next_allowed_at = record.get("next_allowed_at")
    job.stop_reason = record.get("stop_reason")
    return job
