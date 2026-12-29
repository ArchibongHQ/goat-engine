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
traceback. A duplicate exit 3 writes
neither dispatch nor census, so it cannot race the lease owner.
Answered is never consumed.
Captcha and usage limit stop a shard with pending named. HMAC
signing stays a named limit until Peter decides; no secret is
created on silence. Oracle code is never edited here.
"""

import argparse
import glob
import json
import os
import tempfile
import time

from aimode_owner_caller import run_caller
from aimode_owner_pipeline import tasks_from_tiers

DISPATCH_NAME = "aimode_enrichment_dispatch.json"
CENSUS_NAME = "aimode_enrichment_census.json"
FIELD_RANK = {"xg": 0, "referee": 1, "injuries": 1, "stats": 2}
DEFAULT_PACE_SECONDS = 5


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
                entries.extend(tier["entries"])
    if isinstance(pack, dict) and isinstance(
            pack.get("entries"), list):
        entries.extend(pack["entries"])
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("query"):
            continue
        query = str(entry["query"])
        mapping[query] = query
        cache_key = entry.get("cache_key")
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


def run_enrichment_owner(run_dir, board_date, generation_id, pack,
                         agent_id, evidence=None, now=None,
                         shard_count=4,
                         pace_seconds=DEFAULT_PACE_SECONDS,
                         consumed_ids=None, accepted_ids=None,
                         joined_ids=None, affected_ids=None):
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
    if evidence is None:
        evidence = _evidence_from_shards(run_dir, pack)
    else:
        evidence = _normalise_evidence(
            evidence, pack, "supplied evidence")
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
             "stop_reason": "empty_pack_refused: %s" % error}, [])
        _write_json(os.path.join(run_dir, CENSUS_NAME), census)
        return {"exit_code": 4, "claimed": False, "owner": None,
                "dispatch_ready": False, "census": census,
                "gate": None}
    census = _census_view(result["census"],
                          result.get("refused_unknown_queries"))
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
