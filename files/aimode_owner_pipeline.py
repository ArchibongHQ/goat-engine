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

import time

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
                    runner, now=None, pace_seconds=60, batch_size=6,
                    lease_seconds=300, max_batches=None, job=None,
                    max_attempts=3, sleeper=None):
    """Claim the daily job and drive paced batches through shards.

    A live lease held by another agent returns claimed false with the
    owner named and the gate still waiting. Blocked or dropped
    queries return to pending by name. Nothing is edited, summarised
    or repaired here: answers pass through verbatim.

    Clock: now may be None for the real clock, a callable read fresh
    before every batch, or a plain number for deterministic callers.
    A number advances by the pace between batches instead of freezing
    the stage after one batch. Between batches the stage waits out
    the remaining pace with sleeper, default time.sleep, only while
    pending work remains.

    A blocked shard stops this call with stopped_reason named, so a
    block is never hammered inside one call. A later call resumes
    the same pending tasks. A dropped query that reaches
    max_attempts ends unavailable_named with the cap named, terminal
    in the census, never retried forever. Each exact query is sent
    once per call however many tasks share it, and every sharing
    task records the same verbatim answer.
    """
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    if callable(now):
        read_clock = lambda: float(now())
        wait = sleeper or time.sleep
    elif now is None:
        read_clock = time.time
        wait = sleeper or time.sleep
    else:
        virtual = [float(now)]
        read_clock = lambda: virtual[0]

        def wait(seconds):
            if sleeper is not None:
                sleeper(seconds)
            virtual[0] += seconds

    if job is None:
        job = AcquisitionJob(board_date, generation_id,
                             tasks_from_tiers(tiers),
                             batch_size=batch_size,
                             pace_seconds=pace_seconds,
                             lease_seconds=lease_seconds)
    claim = job.claim(agent_id, read_clock())
    if not claim["claimed"]:
        return {"claimed": False, "owner": claim["owner"],
                "lease_expires_at": claim["lease_expires_at"],
                "resumed": False, "answers": {}, "job": job,
                "batches": 0, "queries_sent": 0,
                "stopped_reason": None,
                "census": job.census(),
                "gate": job.analysis_gate(read_clock())}
    answers = {}
    batches = 0
    queries_sent = 0
    stopped_reason = None
    waited_until = None
    while max_batches is None or batches < max_batches:
        # Refresh the lease each round. A pace wait longer than the
        # lease, or a takeover during the wait, must not crash the
        # stage or let two owners drive at once.
        refresh = job.claim(agent_id, read_clock())
        if not refresh["claimed"]:
            stopped_reason = "lease_lost"
            break
        batch_info = job.next_batch(agent_id, read_clock())
        batch = batch_info["tasks"]
        if not batch:
            pending = any(t["state"] == "pending"
                          for t in job.tasks.values())
            next_allowed = batch_info.get("next_allowed_at")
            if pending and next_allowed is not None \
                    and read_clock() < next_allowed \
                    and waited_until != next_allowed:
                # A resumed job may still be inside its pace window.
                # Wait it out once, then ask again.
                waited_until = next_allowed
                wait(next_allowed - read_clock())
                continue
            break
        batches += 1
        # Dedupe exact: send each exact query once, fan the verbatim
        # answer out to every task sharing it. A query answered in
        # an earlier batch of this call is never sent again.
        unique = []
        seen_queries = set()
        for task in batch:
            if task["query"] in answers:
                job.record(agent_id, task["task_id"], "answered",
                           read_clock())
            elif task["query"] not in seen_queries:
                seen_queries.add(task["query"])
                unique.append(task)
        result = {"answers": {}, "blocked_shards": 0}
        if unique:
            queries_sent += len(unique)
            result = dispatch_cloud_shards(
                _batch_tiers(unique), runner,
                shard_size=len(unique))
            answers.update(result["answers"])
        blocked = bool(result.get("blocked_shards"))
        for task in batch:
            if task["query"] in answers:
                if job.tasks[task["task_id"]]["state"] != "answered":
                    job.record(agent_id, task["task_id"], "answered",
                               read_clock())
            elif blocked:
                # Blocked: back to pending by name, stop this call
                # below, never hammer the block.
                job.record(agent_id, task["task_id"], "pending",
                           read_clock(), reason="shard_blocked")
            elif task["attempts"] >= max_attempts:
                job.record(
                    agent_id, task["task_id"], "unavailable_named",
                    read_clock(),
                    reason="retry_cap_exceeded:attempts=%d"
                    % task["attempts"])
            else:
                # Dropped or empty: back to pending by name, never
                # silently lost with the shard.
                job.record(agent_id, task["task_id"], "pending",
                           read_clock(),
                           reason="shard_dropped_or_empty")
        job.heartbeat(agent_id, read_clock())
        if blocked:
            stopped_reason = "shard_blocked"
            job.stop_shard(agent_id, stopped_reason, read_clock())
            break
        if not any(t["state"] == "pending"
                   for t in job.tasks.values()):
            break
        if max_batches is not None and batches >= max_batches:
            break
        if pace_seconds > 0 and job.next_allowed_at is not None:
            remaining = job.next_allowed_at - read_clock()
            if remaining > 0:
                wait(remaining)
    return {"claimed": True, "owner": agent_id,
            "lease_expires_at": job.lease_expires_at,
            "resumed": claim["resumed"], "answers": answers,
            "job": job, "batches": batches,
            "queries_sent": queries_sent,
            "stopped_reason": stopped_reason,
            "census": job.census(),
            "gate": job.analysis_gate(read_clock())}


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
