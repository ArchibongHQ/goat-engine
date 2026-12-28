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
parsed, accepted, joined, consumed, rejected, pending and
unavailable counts. Exit 0 only when the analysis gate is ready,
2 while dispatch or ingest is pending with tasks named, 3 when a
live lease is held by another agent. Answered is never consumed.
Captcha and usage limit stop a shard with pending named. HMAC
signing stays a named limit until Peter decides; no secret is
created on silence. Oracle code is never edited here.
"""

import argparse
import glob
import json
import os
import time

from aimode_owner_caller import run_caller
from aimode_owner_pipeline import tasks_from_tiers

DISPATCH_NAME = "aimode_enrichment_dispatch.json"
CENSUS_NAME = "aimode_enrichment_census.json"
FIELD_RANK = {"xg": 0, "referee": 1, "injuries": 1, "stats": 2}
DEFAULT_PACE_SECONDS = 5


def _write_json(path, payload):
    """Write one JSON record atomically beside its target."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, sort_keys=True)
        handle.write("\n")
    os.replace(tmp, path)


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


def _census_view(census, refused):
    """Flatten owner census into the enrichment census states."""
    funnel = census.get("funnel") or {}
    by_state = census.get("by_state") or {}
    return {
        "board_date": census.get("board_date"),
        "generation_id": census.get("generation_id"),
        "queried": census.get("total", 0),
        "answered": funnel.get("answered", 0),
        "parsed": funnel.get("accepted", 0),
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
    }


def _evidence_from_shards(run_dir):
    """Merge verbatim shard evidence files by exact query.

    Each file holds an answers map keyed by cache key or exact
    query. Only string answers merge; anything else stays out and
    its task stays pending by name in the census.
    """
    evidence = {}
    for path in sorted(glob.glob(os.path.join(
            run_dir, "aimode_shard*_evidence.json"))):
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
        answers = record.get("answers") if isinstance(
            record, dict) else None
        if isinstance(answers, dict):
            for query, text in answers.items():
                if isinstance(text, str):
                    evidence.setdefault(query, text)
    return evidence


def run_enrichment_owner(run_dir, board_date, generation_id, pack,
                         agent_id, evidence=None, now=None,
                         shard_count=4,
                         pace_seconds=DEFAULT_PACE_SECONDS,
                         consumed_ids=None, accepted_ids=None,
                         joined_ids=None, affected_ids=None):
    """Claim, dispatch, ingest and census in one enrichment call.

    The atomic claim and gate live in aimode_owner_caller, so a
    duplicate live claim returns exit 3 and writes no dispatch.
    Pending tasks write the dispatch manifest the active agent
    drives through cloud shards, then reruns this entry to ingest.
    """
    if now is None:
        now = time.time()
    if evidence is None:
        evidence = _evidence_from_shards(run_dir)
    result = run_caller(run_dir, board_date, generation_id, pack,
                        agent_id, evidence,
                        consumed_ids=consumed_ids, now=now,
                        accepted_ids=accepted_ids,
                        joined_ids=joined_ids,
                        affected_ids=affected_ids)
    census = _census_view(result["census"],
                          result.get("refused_unknown_queries"))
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
        _write_json(os.path.join(run_dir, DISPATCH_NAME), manifest)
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
    parser.add_argument("--date", required=True)
    parser.add_argument("--generation", required=True)
    parser.add_argument("--pack", required=True)
    parser.add_argument("--agent", required=True)
    parser.add_argument("--evidence")
    parser.add_argument("--now", type=float)
    parser.add_argument("--shards", type=int, default=4)
    args = parser.parse_args(argv)
    with open(args.pack, encoding="utf-8") as handle:
        pack = json.load(handle)
    evidence = None
    if args.evidence:
        with open(args.evidence, encoding="utf-8") as handle:
            evidence = json.load(handle)
    result = run_enrichment_owner(
        args.run_dir, args.date, args.generation, pack, args.agent,
        evidence=evidence, now=args.now, shard_count=args.shards)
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
