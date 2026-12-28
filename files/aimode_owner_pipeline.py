"""Pipeline wiring for the agent-agnostic AI Mode acquisition owner.

Purpose: lane 4572 built the owner job and lane 4570 built the cloud
shard dispatcher, but nothing in the pipeline called either, so a
board could still run with nobody driving acquisition. This stage is
the caller. It sits after fixture acquisition and enrichment and
before analysis, beside the existing backfill apply path.

Inputs: cloud query pack tiers from build_cloud_query_pack, board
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


def tasks_from_tiers(tiers):
    """One owner task per pack entry, exact identity preserved.

    Duplicate exact queries keep separate tasks, because two fixtures
    can ask the same team question and each fixture needs its own
    consumed record before analysis.
    """
    tasks = []
    for tier in tiers or []:
        if not isinstance(tier, dict):
            continue
        tier_name = str(tier.get("tier") or "")
        for index, entry in enumerate(tier.get("entries") or []):
            if not isinstance(entry, dict) or not entry.get("query"):
                continue
            event_id = str(entry.get("eventId")
                           or entry.get("event_id") or "")
            if not event_id:
                continue
            field = entry.get("field") or TIER_FIELDS.get(
                tier_name, tier_name or "unknown")
            tasks.append({
                "task_id": "%s:%s:%s:%s" % (
                    tier_name or field, event_id,
                    entry.get("side") or "-", index),
                "event_id": event_id,
                "field": str(field),
                "side": entry.get("side"),
                "query": str(entry["query"]),
            })
    return tasks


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
