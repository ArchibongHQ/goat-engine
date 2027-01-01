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
stop reasons; aimode_enrichment_census.json in the bound shape
the booking gate reads: board date, generation, fixture ids,
enrichment run completion, disjoint partition buckets summing
to queried, named gaps and reader-stamped proof. Exit 0 only
when the analysis gate is ready,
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
Gate, Peter corrected rule 29 Dec 2026: enrichment runs for
every acquired fixture, then analysis proceeds with whatever
data was acquired and the gaps named Not publicly available
at weight zero, never invented. Unavailable and quarantined
fields never block. Pending, expired and uncovered required
fields are named gaps. Nobody may claim pending zero or
consumed where the census says otherwise. Only universe
misalignment blocks: absent or malformed census, identity
disagreement, or pack tiers not covering the gate universe.
Structured present fields are named not queried.
Captcha and usage limit stop a shard with pending named. HMAC
signing stays a named limit until Peter decides; no secret is
created on silence. Oracle code is never edited here.
"""

import argparse
import copy
import hashlib
import glob
import json
import os
import re
import tempfile
import time

from aimode_owner_caller import _check_pack_provenance, run_caller
from aimode_owner_pipeline import claim_job_file, tasks_from_tiers

DISPATCH_NAME = "aimode_enrichment_dispatch.json"
# One evidence file per shard, never one shared file parallel
# agents overwrite. Each file binds board date and generation.
BUNDLE_EVIDENCE_GLOB = "aimode_bundle_evidence_*.json"


def _bundle_evidence_name(shard):
    """Evidence file one shard agent alone writes."""
    return "aimode_bundle_evidence_shard%d.json" % shard
# Owner field to bundle record field. One bundle request per
# fixture carries every pending field, Peter 29 Dec 2026.
BUNDLE_FIELDS = {"stats": "recent_results", "referee": "injuries"}
CENSUS_NAME = "aimode_enrichment_census.json"
FIELD_RANK = {"xg": 0, "referee": 1, "injuries": 1, "stats": 2}
DEFAULT_PACE_SECONDS = 5
DETERMINISTIC_AGENT = "deterministic-driver"
JOB_NAME = "aimode_owner_job.json"
ANSWERS_NAME = "aimode_owner_answers.json"
# Gate terminal states. Peter corrected rule, 29 Dec 2026:
# enrichment runs for every acquired fixture, then analysis
# proceeds with whatever data was acquired and the gaps
# named. Unavailable and quarantined fields never block;
# they print Not publicly available at weight zero and are
# never invented. Only universe misalignment blocks: a
# fixture enrichment never ran for, or pack tiers that do
# not cover the gate universe.
HARD_TERMINAL_STATES = frozenset({"consumed", "unavailable_named"})
GAP_DISPLAY = "Not publicly available"
GAP_WEIGHT = 0
# Recorded counts echo in blocker text only inside this range.
# Anything outside it, however large, reads not_count, so a
# recorded value can never stretch a blocker without bound.
MAX_RECORDED_COUNT = 1000000
MAX_BLOCKER_CHARS = 180


def _bounded_count(value):
    """Recorded count as bounded text, else not_count."""
    if isinstance(value, bool) or not isinstance(value, int) \
            or value < 0 or value > MAX_RECORDED_COUNT:
        return "not_count"
    return str(value)


def _is_bounded_count(value):
    return _bounded_count(value) != "not_count"


class HardGateProof:
    """Proof object only a ready hard gate check can mint.

    Board entries pass this object to per-fixture analysis
    instead of a caller supplied checked flag, so no caller
    can claim the gate was checked by setting a boolean.
    """

    __slots__ = ("run_dir", "board_date", "generation_id", "_token")
    _TOKEN = object()

    def __init__(self, run_dir, board_date, generation_id,
                 _token=None):
        if _token is not HardGateProof._TOKEN:
            raise ValueError(
                "hard gate proof is minted only by a ready "
                "hard gate check count 1")
        self.run_dir = run_dir
        self.board_date = board_date
        self.generation_id = generation_id
        self._token = _token

    @classmethod
    def _mint(cls, run_dir, board_date, generation_id):
        return cls(run_dir, board_date, generation_id,
                   _token=cls._TOKEN)

    @classmethod
    def is_valid(cls, proof):
        return isinstance(proof, cls) \
            and proof._token is cls._TOKEN

    def verify(self, run_dir=None, board_date=None,
               generation_id=None):
        """Supplied identity must match this proof exactly.

        The proof binds the run folder, board date and
        generation its ready gate check proved. A caller that
        names any of those for another board is refused by
        name, so a proof minted for one board cannot
        authorise analysis for another in the same process.
        Unsupplied fields are the internal board flow, which
        passes its own minted proof straight to fixtures.
        Returns True on agreement, raises ValueError bounded
        by label and count on mismatch.
        """
        supplied = (("run_dir", run_dir, self.run_dir),
                    ("board_date", board_date, self.board_date),
                    ("generation_id", generation_id,
                     self.generation_id))
        for label, value, bound in supplied:
            if value is None:
                continue
            if label == "run_dir":
                agree = isinstance(value, str) \
                    and bool(value.strip()) \
                    and isinstance(bound, str) \
                    and os.path.abspath(value) \
                    == os.path.abspath(bound)
            else:
                agree = isinstance(value, str) \
                    and bool(value.strip()) and value == bound
            if not agree:
                raise ValueError(
                    "hard AI Mode enrichment gate blocks "
                    "analysis: gate_proof_identity_mismatch "
                    "%s count 1" % label)
        return True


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
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        dir_fd = os.open(folder, os.O_DIRECTORY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def board_manifest_generation(run_dir):
    """Provisional board generation from the manifest, or None.

    The board manifest is the one identity enrichment, analysis
    and booking share. A caller inventing its own generation
    wedges the gate, because manifest, caller and census must
    all agree, so the owner entry adopts this value by default
    and refuses a mismatched caller value before dispatch.
    """
    path = os.path.join(run_dir, "board_generation.json")
    try:
        with open(path, encoding="utf-8") as handle:
            doc = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    value = doc.get("generation_id")
    return value if isinstance(value, str) and value.strip() \
        and value == value.strip() else None


def rebind_to_board_generation(run_dir, board_date, now=None):
    """Align a coherent enrichment set to the board generation.

    Inputs: run folder and board date. The pack producer record,
    owner job, bundle evidence shards, census and dispatch must
    all carry one previous generation, the board manifest must
    still be provisional for this date, no codes or booking may
    exist, and no live lease may hold the job. Outputs: those
    records restamped to the manifest generation, each naming
    the previous generation as provenance, plus a rebind record.
    Failure: any third generation or guard above raises
    ValueError before any file is written, so a refusal leaves
    the folder untouched. This producer replaces hand editing
    identity fields when an acquisition agent invented its own
    generation instead of adopting the board manifest identity.
    """
    now = time.time() if now is None else now
    manifest_path = os.path.join(run_dir, "board_generation.json")
    try:
        with open(manifest_path, encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (OSError, ValueError) as error:
        raise ValueError(
            "board generation manifest unreadable: %s" % error)
    board_gen = board_manifest_generation(run_dir)
    if not board_gen or manifest.get("run_date") != board_date:
        raise ValueError(
            "board generation manifest does not name board date "
            "%s" % board_date)
    if manifest.get("state") != "provisional":
        raise ValueError(
            "board generation already %s; refusing to rebind "
            "enrichment into a promoted board"
            % manifest.get("state"))
    for name in ("codes.json", "booking_%s.json" % board_date,
                 "booking_%s_journal.json" % board_date):
        if os.path.exists(os.path.join(run_dir, name)):
            raise ValueError(
                "%s exists; refusing generation rebind after "
                "booking" % name)
    if _live_lease(run_dir, DETERMINISTIC_AGENT, now) is not None:
        raise ValueError(
            "live enrichment lease holds the job; refusing "
            "generation rebind under another owner")
    # Validate the whole set before writing any record, so a
    # third generation cannot leave a half-rebound folder.
    targets = []
    pack_path = os.path.join(run_dir, "aimode_cloud_query_pack.json")
    names = [JOB_NAME, CENSUS_NAME, DISPATCH_NAME]
    names += sorted(
        os.path.basename(path) for path in glob.glob(
            os.path.join(run_dir, "aimode_bundle_evidence_shard*.json")))
    previous = None
    for name in names:
        path = os.path.join(run_dir, name)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as handle:
            doc = json.load(handle)
        if not isinstance(doc, dict):
            raise ValueError("%s is not a record" % name)
        gen = doc.get("generation_id")
        if gen == board_gen:
            continue
        if not gen or (previous is not None and gen != previous):
            raise ValueError(
                "%s carries generation %r, not the one previous "
                "generation %r; refusing rebind"
                % (name, gen, previous))
        if doc.get("board_date") not in (None, board_date):
            raise ValueError(
                "%s board date %r does not match %s"
                % (name, doc.get("board_date"), board_date))
        previous = gen
        targets.append((name, path, doc))
    if os.path.exists(pack_path):
        with open(pack_path, encoding="utf-8") as handle:
            pack = json.load(handle)
        producer = pack.get("producer") if isinstance(
            pack, dict) else None
        gen = producer.get("generation") if isinstance(
            producer, dict) else None
        if gen != board_gen:
            if not gen or (previous is not None
                           and gen != previous):
                raise ValueError(
                    "pack producer generation %r is not the one "
                    "previous generation %r; refusing rebind"
                    % (gen, previous))
            previous = gen
            targets.append(
                ("aimode_cloud_query_pack.json", pack_path, pack))
    if previous is None:
        return {"generation_id": board_gen,
                "previous_generation_id": board_gen,
                "rebound": []}
    rebound = []
    for name, path, doc in targets:
        if name == "aimode_cloud_query_pack.json":
            doc["producer"]["generation"] = board_gen
            doc["producer"]["previous_generation_id"] = previous
        else:
            doc["generation_id"] = board_gen
            doc["previous_generation_id"] = previous
        doc["generation_rebind"] = (
            "acquisition generation rebound to the provisional "
            "board generation manifest by producer; evidence "
            "unchanged")
        _write_json(path, doc)
        rebound.append(name)
    record = {"board_date": board_date,
              "generation_id": board_gen,
              "previous_generation_id": previous,
              "rebound": rebound, "rebound_at": now}
    _write_json(os.path.join(
        run_dir, "aimode_generation_rebind.json"), record)
    return record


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
    bundles = _fixture_bundles(ordered, board_date)
    count = max(1, min(shard_count, len(bundles) or 1))
    shards = [{"shard": index + 1, "queries": [], "bundles": [],
               "evidence_file": _bundle_evidence_name(index + 1)}
              for index in range(count)]
    for index, bundle in enumerate(bundles):
        bundle["evidence_file"] = _bundle_evidence_name(
            index % count + 1)
        shards[index % count]["bundles"].append(bundle)
    for task in ordered:
        shard = next(s for s in shards if any(
            b["event_id"] == str(task.get("event_id"))
            for b in s["bundles"]))
        shard["queries"].append({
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
            "substep": "cloud browser fixture bundle queries",
            "status": ("unavailable_named" if agent_id
                       == DETERMINISTIC_AGENT
                       else "shard_dispatch_named"),
            "rule": "pending named in census; hard gate "
                    "blocks analysis and board by name, no "
                    "degraded proceed, no partial fixture "
                    "set, no fabricated answers"},
        "query_count": len(ordered),
        "bundle_count": len(bundles),
        "request_count": len([b for b in bundles if b["prompt"]]),
        "request_rule": "one Google AI Mode request per fixture "
                        "carrying every pending field for both "
                        "teams; reply verbatim into "
                        "the shard evidence_file named in this "
                        "dispatch, as {board_date, generation_id, "
                        "bundles: {event_id: verbatim reply}}; "
                        "one file per shard, never a shared file; "
                        "stop on captcha, "
                        "unusual traffic or usage limit, pending "
                        "named, never bypass",
        "shard_count": count,
        "pace_seconds": pace_seconds,
        "page_reuse": "one page per shard, many queries in sequence",
        "stop_reasons": ["captcha", "usage_limit"],
        "evidence_rule": "verbatim bundle reply per fixture, split deterministically to exact-query records",
        "hmac_limit": "signing pending Peter decision, no secret "
                      "created on silence",
        "shards": shards,
    }



def _kickoff_wat(task, event=None):
    """Kickoff in Nigerian time as stated, or named missing.

    The pack producer states kickoff_wat on each entry; older
    packs state kickoff_utc, converted here. The event record
    is the fallback when the task carries neither. A stated
    stamp returns verbatim for the validator fence to judge;
    nothing is invented when no stamp exists.
    """
    for source in (task or {}, event or {}):
        for key in ("kickoff_wat", "kickoff", "ko"):
            if source.get(key):
                return str(source[key])
    raw = str((task or {}).get("kickoff_utc")
              or (event or {}).get("kickoff_utc") or "")
    try:
        from datetime import datetime, timedelta
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return (stamp + timedelta(hours=1)).strftime(
            "%Y-%m-%d %H:%M")
    except ValueError:
        return raw or "kickoff not stated in pack"


def _fixture_bundles(tasks, board_date=None):
    """One bundle request per fixture from pending tasks only.

    Accepted and unavailable tasks never reach here: the caller
    passes pending or claimed tasks only, so retained evidence is
    never re-asked. The task_id is the bundle dedupe_key, so a
    split record maps back to its exact owner task and query.
    A field with no bundle record shape is named unsupported and
    stays pending; it is never silently dropped or invented.
    """
    from aimode_fixture_bundle import SCHEMAS, build_bundle_prompt
    by_event = {}
    for task in tasks:
        by_event.setdefault(str(task.get("event_id")), []).append(task)
    bundles = []
    for event_id in sorted(by_event):
        group = by_event[event_id]
        items, unsupported = [], []
        for task in group:
            field = BUNDLE_FIELDS.get(task.get("field"),
                                      task.get("field"))
            if field in SCHEMAS:
                items.append({"dedupe_key": task["task_id"],
                              "field": field,
                              "team": task.get("team"),
                              "league": task.get("league"),
                              "data_league": task.get("data_league"),
                              "board_date": board_date,
                              "kickoff_wat": _kickoff_wat(task)})
            else:
                unsupported.append({"task_id": task["task_id"],
                                    "field": task.get("field"),
                                    "reason": "bundle_unsupported_field"})
        first = group[0]
        fixture = {"event_id": event_id,
                   "home": first.get("home") or "home team not stated",
                   "away": first.get("away") or "away team not stated",
                   "league": first.get("league") or "league not stated",
                   "board_date": board_date,
                   "kickoff_wat": _kickoff_wat(first)}
        bundles.append({
            "event_id": event_id, "home": fixture["home"],
            "away": fixture["away"], "league": fixture["league"],
            "kickoff_wat": fixture["kickoff_wat"],
            "task_ids": [i["dedupe_key"] for i in items],
            "fields": [i["field"] for i in items],
            "unsupported": unsupported,
            "prompt": (build_bundle_prompt(fixture, items)
                       if items else None),
            "evidence_file": None})
    return bundles


def _bundle_evidence(run_dir, pack, board_date=None,
                     generation_id=None):
    """Verbatim bundle replies split to exact-query evidence.

    Each shard agent writes its own evidence file named in the
    dispatch, aimode_bundle_evidence_shard<N>.json, holding
    {board_date, generation_id, bundles: {event_id: verbatim
    reply}}. Parallel agents never share one file. A file whose
    board date or generation differs from this run is refused
    by name in the census problems and ingests nothing, so a
    stale bundle cannot satisfy a later generation. Files
    merge deterministically in name order; the same event with
    a different reply in two files refuses by name. Splitting
    binds each reply to its event_id, and split, duplicate,
    extra, ambiguous, missing and quarantined problems return
    by fixture and task for the census, never discarded.
    A captcha or usage limit reply is named blocked and never
    ingested as an answer. Only validator accepted or
    unavailable records forward to exact-query evidence.
    """
    from aimode_fixture_bundle import split_bundle, \
        validate_split_detail
    tasks = tasks_from_tiers(pack)
    by_event = {}
    for task in tasks:
        by_event.setdefault(str(task["event_id"]), []).append(task)
    bundles, problems = {}, []
    for path in sorted(glob.glob(os.path.join(
            run_dir, BUNDLE_EVIDENCE_GLOB))):
        name = os.path.basename(path)
        try:
            with open(path, encoding="utf-8") as handle:
                record = json.load(handle)
        except (OSError, ValueError) as error:
            raise ValueError("malformed bundle evidence %s: %s"
                             % (name, error))
        if not isinstance(record, dict) or not isinstance(
                record.get("bundles"), dict):
            raise ValueError(
                "malformed bundle evidence %s: no bundles map"
                % name)
        if board_date is not None and (
                record.get("board_date") != board_date
                or record.get("generation_id") != generation_id):
            problems.append(
                "bundle_evidence_identity_mismatch:%s" % name)
            continue
        for event_id, reply in sorted(record["bundles"].items()):
            key = str(event_id)
            if key in bundles and json.dumps(
                    bundles[key], sort_keys=True) != json.dumps(
                    reply, sort_keys=True):
                raise ValueError(
                    "conflicting bundle evidence for event %r "
                    "in %s" % (key, name))
            bundles[key] = reply
    evidence = {}
    for event_id, reply in sorted(bundles.items()):
        group = by_event.get(str(event_id))
        if not group:
            problems.append("bundle_unknown_event:%s" % event_id)
            continue
        text = reply if isinstance(reply, str) else json.dumps(reply)
        low = text.lower()
        if any(marker in low for marker in
               ("captcha", "usage limit", "unusual traffic")):
            problems.append("bundle_blocked:%s" % event_id)
            continue
        items = [{"dedupe_key": t["task_id"],
                  "event_id": str(event_id),
                  "field": BUNDLE_FIELDS.get(t.get("field"),
                                             t.get("field")),
                  "team": t.get("team"), "league": t.get("league"),
                  "data_league": t.get("data_league"),
                  "home": t.get("home"), "away": t.get("away"),
                  "board_date": board_date,
                  "kickoff_wat": _kickoff_wat(t)} for t in group]
        records, split_problems = split_bundle(
            reply, items, expected_event_id=str(event_id))
        problems.extend("%s:%s" % (event_id, p)
                        for p in split_problems)
        verdicts = validate_split_detail(records, items)
        by_id = {t["task_id"]: t for t in group}
        for task_id, verdict in verdicts.items():
            if verdict["status"] == "quarantined":
                problems.append("%s:quarantined:%s:%s" % (
                    event_id, task_id,
                    ",".join(verdict["problems"])))
                continue
            value = verdict["record"]
            query = by_id[task_id]["query"]
            serialised = _serialise_answer(
                task_id, value, "bundle evidence")
            if query in evidence and evidence[query] != serialised:
                raise ValueError(
                    "conflicting bundle evidence for %r" % task_id)
            evidence[query] = serialised
    return evidence, problems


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
            "events_file": stamp.get("events_file"),
            "events_sha256": stamp.get("events_sha256"),
            "fixture_count": stamp.get("fixture_count"),
            "fixture_ids": stamp.get("fixture_ids"),
            "total_queries": stamp.get("total_queries"),
            "task_count": stamp.get("task_count"),
            "proven_empty": stamp.get("proven_empty")}
    fixture_count = stamp.get("fixture_count")
    if not _is_bounded_count(fixture_count):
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


def _census_view(census, refused, pack=None, tasks=None,
                 run_completed=False):
    """Flatten owner census into the bound enrichment census.

    Bound shape for the booking and delivery gate (Peter
    29 Dec 2026 proceed-with-gaps): board date, generation and
    every acquired fixture id bind the census, the partition
    buckets accepted, unavailable, quarantined, pending,
    expired and rejected are disjoint current states summing
    to queried, and every gap bucket is named so it prints
    Not publicly available at weight zero. Funnel milestones
    ride separately under funnel and never inflate the
    partition: a task answered but not yet accepted is
    quarantined, refused unknown queries are named apart
    because they were never in the queried universe, and
    reader-stamped counts only consumed tasks carrying an
    explicit reader_consumed milestone beside accepted and
    joined, stamped from a same-generation verdict, never from
    the writer milestone list alone. run_completed is true
    only for a claimed owner pass that reached census write;
    duplicate, malformed and empty-pack refusals stay false
    so the booking gate refuses them by name.
    """
    funnel = census.get("funnel")
    if not isinstance(funnel, dict):
        funnel = {}
    by_state = census.get("by_state")
    if not isinstance(by_state, dict):
        by_state = {}
    fixture_count, coverage, empty_provenance = _coverage_record(
        census, pack=pack, tasks=tasks)

    def state_count(name):
        value = by_state.get(name, 0)
        return value if _is_bounded_count(value) else 0

    queried = census.get("total", 0)
    if not _is_bounded_count(queried):
        queried = 0
    # Disjoint current-state partition of the queried universe.
    accepted = (state_count("accepted") + state_count("joined")
                + state_count("consumed"))
    quarantined = state_count("answered")
    pending = state_count("pending") + state_count("claimed")
    unavailable = state_count("unavailable_named")
    expired = state_count("expired")
    partition = (accepted + unavailable + quarantined + pending
                 + expired)
    named_gap_count = queried - accepted
    gaps_named = bool(run_completed and partition == queried
                      and named_gap_count >= 0)
    if not gaps_named:
        named_gap_count = 0
    fixture_event_ids = []
    if isinstance(coverage, dict):
        ids = coverage.get("event_ids")
        if isinstance(ids, list):
            fixture_event_ids = [value for value in ids
                                 if isinstance(value, str)
                                 and value.strip()]
    if not fixture_event_ids and tasks:
        fixture_event_ids = sorted({
            str(task.get("event_id")) for task in tasks
            if isinstance(task, dict) and task.get("event_id")})
    reader_stamped = 0
    for task in tasks or []:
        if not isinstance(task, dict) \
                or task.get("state") != "consumed":
            continue
        milestones = task.get("milestones")
        seen = {row for row in milestones
                if isinstance(row, str)} \
            if isinstance(milestones, (list, tuple)) else set()
        if {"accepted", "joined", "reader_consumed"} <= seen:
            reader_stamped += 1
    return {
        "board_date": census.get("board_date"),
        "generation_id": census.get("generation_id"),
        "fixture_event_ids": fixture_event_ids,
        "enrichment_run_completed": bool(run_completed),
        "gaps_named": gaps_named,
        "named_gap_count": named_gap_count,
        "bound_shape": "booking-census-v1",
        "queried": queried,
        "bundle_universe_fields": queried,
        # States that required verbatim evidence, derived from
        # current state; funnel milestones stay under funnel.
        "answered": (quarantined + accepted + unavailable),
        "accepted": accepted,
        "joined": state_count("joined")
        + state_count("consumed"),
        "consumed": state_count("consumed"),
        "reader_stamped": reader_stamped,
        "reader_consumed": reader_stamped,
        "quarantined": quarantined,
        "rejected": 0,
        "refused_unknown_queries": len(refused or []),
        "pending": pending,
        # Hard-gate incomplete definition, kept apart from the
        # partition pending bucket so neither double counts.
        "pending_incomplete": pending + quarantined + accepted
        - state_count("consumed"),
        "by_state": dict(by_state),
        "funnel": dict(funnel),
        "unavailable": unavailable,
        "expired": expired,
        "by_field": census.get("by_field") or {},
        "owner": census.get("owner"),
        "lease_expires_at": census.get("lease_expires_at"),
        "stop_reason": census.get("stop_reason"),
        # Structured present fields are named not queried, so
        # the hard gate can tell a lawful skip from a missing
        # query. Absent means none were recorded.
        "structured_present": census.get("structured_present")
        or [],
        # Bundle split, quarantine and identity problems by
        # fixture and task, never discarded. Empty means no
        # bundle evidence problem was recorded this run.
        "bundle_problems": census.get("bundle_problems") or [],
        "bundle_problems_by_event":
            census.get("bundle_problems_by_event") or {},
        "acquired_fixture_count": fixture_count,
        "acquired_fixture_coverage": coverage,
        "empty_pack_provenance": empty_provenance,
        "hard_gate_rule": "enrichment runs for every "
                          "acquired fixture, then analysis "
                          "proceeds with gaps named Not "
                          "publicly available at weight zero",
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


def _task_verdict(task, entry, event, raw, board_date=None):
    """Validator verdict for one answered task, every route.

    Bundle, shard and supplied evidence all judge here through
    validate_split_detail. Unavailable is terminal only from
    this verdict, after stated identity, figure-null and
    source rules pass; raw marker text alone never terminalises
    a task. A field with no bundle record shape quarantines.
    The board date travels into the item so the as-of fence
    judges against it and fails closed without it. Returns
    (status, record or None, problems).
    """
    from aimode_fixture_bundle import SCHEMAS, validate_split_detail
    field = BUNDLE_FIELDS.get(task.get("field"), task.get("field"))
    if field not in SCHEMAS:
        return "quarantined", None, ["bundle_unsupported_field"]
    value = raw
    if isinstance(raw, str):
        try:
            value = json.loads(raw)
        except ValueError:
            start, end = raw.find("{"), raw.rfind("}")
            try:
                value = json.loads(raw[start:end + 1])
            except (ValueError, IndexError):
                return "quarantined", None, ["answer_not_json_object"]
    if not isinstance(value, dict):
        return "quarantined", None, ["record_not_object"]
    event = event or {}
    item = {"dedupe_key": task["task_id"],
            "event_id": task.get("event_id"), "field": field,
            "team": (entry or {}).get("team") or task.get("team")
            or event.get(task.get("side")),
            "league": (entry or {}).get("league")
            or task.get("league") or event.get("league"),
            "data_league": ((entry or {}).get("data_league")
                            or (entry or {}).get("league_scope")
                            or task.get("data_league")
                            or event.get(
                                str(task.get("side")) + "_league")
                            or event.get("league_scope")
                            or event.get("team_league")),
            "home": task.get("home") or event.get("home"),
            "away": task.get("away") or event.get("away"),
            "board_date": board_date,
            "kickoff_wat": _kickoff_wat(task, event)}
    verdict = validate_split_detail(
        {task["task_id"]: value}, [item])[task["task_id"]]
    return verdict["status"], verdict["record"], verdict["problems"]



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
    packet = None
    events_path = os.path.join(run_dir, "events.json")
    if os.path.isfile(events_path) \
            and os.path.getsize(events_path) <= 20000000:
        with open(events_path, "rb") as handle:
            _raw = handle.read(20000001)
        if len(_raw) > 20000000:
            raise ValueError("joined events oversized")
        packet = json.loads(_raw.decode("utf-8"))
        events = packet.get("events") or packet.get(
            "fixtures") or [] if isinstance(packet, dict) else packet
    if not isinstance(events, list):
        events = []
    applied = copy.deepcopy(events)
    by_event = {str(e.get("eventId") or e.get("event_id")): e
                for e in applied if isinstance(e, dict)}
    # Expected goals through the existing validator and apply.
    from aimode_xg import (apply_to_events, cache_key,
                           ingest_answers, join_applied_xg)
    queue, answers = [], {}
    for task in tasks:
        if task["field"] != "xg" or task["query"] not in evidence:
            continue
        entry = entries.get(task["query"]) or {}
        team = entry.get("team") or (
            by_event.get(task["event_id"]) or {}).get(task["side"])
        if not team:
            continue
        # Accepted only from the validator verdict: stated
        # identity, season, expected-goals basis and an
        # allowlisted team-page source. The ingest route below
        # never re-accepts what the verdict quarantined.
        status, _value, _problems = _task_verdict(
            task, entry, by_event.get(task["event_id"]),
            evidence[task["query"]], board_date=board_date)
        if status != "accepted":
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
    # Non-xG gapfill first, on the applied copy, as before. The
    # xG join below is the one route into the analysis input:
    # applied google_ai sides fill missing sides of events.json,
    # structured sides always win, and no second join route runs.
    gapfill_joined = {}
    for task in tasks:
        if task["field"] == "xg" or task["query"] not in evidence:
            continue
        entry = entries.get(task["query"]) or {}
        event = by_event.get(task["event_id"])
        status, value, _problems = _task_verdict(
            task, entry, event, evidence[task["query"]],
            board_date=board_date)
        if status == "accepted" and value is not None \
                and event is not None:
            from aimode_gapfill import apply_gapfill
            trace = apply_gapfill(event, [{
                "field": task["field"], "side": task["side"],
                "value": value, "status": "accepted"}],
                run_date=board_date)
            if trace and trace[0].get("written_to"):
                gapfill_joined[task["task_id"]] = 1
    join_counts = join_applied_xg(events, applied)
    if packet is not None:
        if isinstance(packet, dict):
            if isinstance(packet.get("events"), list):
                packet["events"] = events
            elif isinstance(packet.get("fixtures"), list):
                packet["fixtures"] = events
            _write_json(events_path, packet)
        else:
            _write_json(events_path, events)
    _write_json(os.path.join(
        run_dir, "events_aimode_applied.json"), applied)
    # Readback: consumed for xG is stamped only from the joined
    # analysis input reopened from disk, never from the copy the
    # writer just made. A side absent there, or carrying any
    # other source, counts accepted at most and consumed zero.
    readback_by_event = {}
    if os.path.isfile(events_path) \
            and os.path.getsize(events_path) <= 20000000:
        with open(events_path, "rb") as handle:
            _raw = handle.read(20000001)
        if len(_raw) > 20000000:
            raise ValueError("joined events oversized")
        readback = json.loads(_raw.decode("utf-8"))
        readback_rows = readback.get("events") or readback.get(
            "fixtures") or [] if isinstance(readback, dict) \
            else readback
        readback_by_event = {
            str(e.get("eventId") or e.get("event_id")): e
            for e in readback_rows or [] if isinstance(e, dict)}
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
                    readback_event = readback_by_event.get(
                        task["event_id"]) or {}
                    side_block = (
                        readback_event.get("xg") or {}).get(
                        task["side"])
                    applied_block = (
                        (event or {}).get("xg") or {}).get(
                        task["side"]) or {}
                    # Values must match this run accepted side, so
                    # a stale google_ai side from an earlier
                    # generation cannot stamp a fresh task.
                    if isinstance(side_block, dict) and \
                            side_block.get("xgf") is not None and \
                            side_block.get("xgf") == \
                            applied_block.get("xgf") and \
                            side_block.get("xga") == \
                            applied_block.get("xga") and \
                            str(side_block.get("src")
                                or side_block.get("source")
                                or "").lower() == "google_ai":
                        joined = consumed = 1
            elif task["task_id"] in gapfill_joined:
                accepted = joined = consumed = 1
            else:
                status, value, _problems = _task_verdict(
                    task, entry, event, evidence[task["query"]],
                    board_date=board_date)
                if status == "accepted" and value is not None:
                    accepted = 1
        records.append({
            "field": task["field"], "eventId": task["event_id"],
            "side": task["side"], "accepted": accepted,
            "joined_bucket": joined, "consumed": consumed,
            "still_missing": not consumed})
    _write_json(os.path.join(run_dir, "aimode_owner_evidence.json"),
                evidence)
    _write_json(os.path.join(run_dir, "aimode_apply_records.json"),
                records)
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
    # Unavailable terminal only from the validator verdict for
    # that field, on every evidence route including old shard
    # files. Raw unavailable marker text, a wrong team or
    # figures beside unavailable quarantine and stay pending.
    # A consumed or accepted task is never also unavailable.
    terminal = set(consumed_record["consumed_task_ids"]) | set(
        consumed_record["accepted_task_ids"])
    unavailable_ids = []
    for task in tasks:
        if task["query"] not in evidence \
                or task["task_id"] in terminal:
            continue
        entry = entries.get(task["query"]) or {}
        status, _value, _problems = _task_verdict(
            task, entry, by_event.get(task["event_id"]),
            evidence[task["query"]], board_date=board_date)
        if status == "unavailable":
            unavailable_ids.append(task["task_id"])
    return (consumed_record["accepted_task_ids"],
            consumed_record["joined_task_ids"],
            consumed_record["consumed_task_ids"],
            unavailable_ids)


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


def _expected_identity(run_dir, expected_board_date,
                       expected_generation_id):
    """Expected identity sources, labelled, never unioned.

    Caller authority is exact: a supplied caller board date
    or generation is the expected value, and the run folder
    date name and board generation manifest only fill a
    missing caller field. Every present source is returned
    so the gate can require all of them to agree with the
    record. A stale record copied with its manifest into a
    new folder therefore disagrees with the folder, and a
    caller naming another generation disagrees however well
    the manifest matches the record.
    Returns labelled date sources, labelled generation
    sources, and caller fields supplied blank or malformed.
    """
    dates, generations, malformed_caller = [], [], []
    for key, value, sources in (
            ("board_date", expected_board_date, dates),
            ("generation_id", expected_generation_id,
             generations)):
        if value is None:
            continue
        if isinstance(value, str) and value.strip() \
                and value == value.strip():
            sources.append(("caller", value))
        else:
            malformed_caller.append(key)
    if run_dir:
        folder = os.path.basename(os.path.normpath(str(run_dir)))
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", folder):
            dates.append(("folder", folder))
        # Main and early passes carry separate generations
        # in one run folder. The census under judgement is
        # the main board census, so the main manifest is the
        # expected identity source. The early manifest only
        # fills identity when no main manifest exists, and
        # the two are never unioned (30 Dec 2026: unioning
        # blocked every main gate beside an early pass).
        manifest_names = ("board_generation.json",)
        if not os.path.exists(os.path.join(
                run_dir, "board_generation.json")):
            manifest_names = ("early_board_generation.json",)
        for name in manifest_names:
            path = os.path.join(run_dir, name)
            if not os.path.exists(path):
                continue
            try:
                with open(path, encoding="utf-8") as handle:
                    doc = json.load(handle)
            except (OSError, ValueError):
                continue
            if not isinstance(doc, dict):
                continue
            for key, sources in (("run_date", dates),
                                 ("generation_id",
                                  generations)):
                value = doc.get(key)
                if isinstance(value, str) and value.strip() \
                        and value == value.strip():
                    sources.append(("manifest", value))
    return dates, generations, malformed_caller


def _identity_blockers(census, job, run_dir=None,
                       expected_board_date=None,
                       expected_generation_id=None):
    """Exact identity agreement plus expected identity freshness.

    Identity is required in both records and must agree.
    Every present expected source, caller, run folder date
    name and manifest alike, must agree with the record
    identity, and sources disagreeing with each other block
    as stale. Folder and manifest values only fill a
    missing caller field; they never override or widen a
    supplied caller value. Missing expected identity blocks
    only when no source exists for that field.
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
    dates, generations, malformed_caller = _expected_identity(
        run_dir, expected_board_date, expected_generation_id)
    for key in malformed_caller:
        blockers.append(
            "stale_identity: caller %s absent or blank count 1"
            % key)
    for key, sources in (("board_date", dates),
                         ("generation_id", generations)):
        if not sources:
            if key not in malformed_caller:
                blockers.append(
                    "missing_expected_identity: %s expected "
                    "source absent count 1" % key)
            continue
        record_value = census.get(key) if isinstance(
            census, dict) else None
        for source, expected in sources:
            if isinstance(record_value, str) \
                    and record_value.strip() \
                    and record_value != expected:
                blockers.append(
                    "stale_identity: %s %s differs from "
                    "expected count 1" % (source, key))
    return blockers


# Canonical gap field to pack task fields that can cover it.
# The shared referee query covers referee, card average and
# injuries. The stats query covers recent results. Every
# other canonical field is covered by its exact task field.
_GAP_TASK_FIELDS = {
    "referee": ("referee", "referee_card_avg", "injuries"),
    "referee_card_avg": ("referee", "referee_card_avg"),
    "injuries": ("referee", "injuries"),
    "recent_results": ("stats", "recent_results"),
}


def _events_packet(run_dir, stamp):
    """Current events packet events, digest and blockers.

    The stamp names the packet file by basename only. Missing
    packet, missing or malformed digest, and digest mismatch
    all block by bounded label. Returns events or None.
    """
    blockers = []
    name = stamp.get("events_file") if isinstance(
        stamp, dict) else None
    if not isinstance(name, str) or not name.strip() \
            or os.path.basename(name) != name:
        name = "events.json"
        blockers.append(
            "events_packet: events file name absent or unsafe "
            "count 1")
    path = os.path.join(run_dir, name) if run_dir else name
    if not run_dir or not os.path.exists(path):
        blockers.append(
            "events_packet: current events packet absent count 1")
        return None, blockers
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError:
        blockers.append(
            "events_packet: current events packet unreadable "
            "count 1")
        return None, blockers
    digest = stamp.get("events_sha256") if isinstance(
        stamp, dict) else None
    if not isinstance(digest, str) or not re.fullmatch(
            r"[0-9a-f]{64}", digest or ""):
        blockers.append(
            "events_packet: events_sha256 missing or malformed "
            "count 1")
    elif hashlib.sha256(raw).hexdigest() != digest:
        blockers.append(
            "events_packet: events_sha256 mismatch count 1")
    try:
        packet = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        blockers.append(
            "events_packet: current events packet malformed "
            "count 1")
        return None, blockers
    if isinstance(packet, dict):
        events = packet.get("events")
        if events is None:
            events = packet.get("fixtures")
    else:
        events = packet
    if not isinstance(events, list):
        blockers.append(
            "events_packet: current events packet holds no "
            "events list count 1")
        return None, blockers
    return events, blockers


def _required_universe_blockers(events, tasks, structured):
    """Canonical gaps recomputed from current events, covered.

    The required field universe is independent of the pack:
    the canonical gap detector reads the current events
    packet. A required field covered by no owner task and
    no structured present record is a named gap under the
    corrected rule, never a blocker and never invented.
    Side tasks also cover the same team in the same league
    and season on another fixture, because team queries are
    deduplicated across fixtures.
    """
    try:
        import aimode_gapfill
        gaps = aimode_gapfill.detect_gaps(events)
    except Exception:
        return ["required_field_universe: canonical gap "
                "detector unavailable count 1"]  # named gap
    by_id = {}
    for event in events:
        if isinstance(event, dict):
            event_id = event.get("eventId") or event.get(
                "event_id")
            if event_id:
                by_id[str(event_id)] = event

    def team_key(event, side):
        if not isinstance(event, dict) or side not in (
                "home", "away"):
            return None
        team = event.get(side)
        if not isinstance(team, str) or not team.strip():
            return None
        return (team.strip().lower(),
                str(event.get("league") or "").strip().lower(),
                str(event.get("season") or "").strip().lower())

    covered = set()
    team_covered = set()
    rows = [(task.get("event_id"), task.get("field"),
             task.get("side") or "") for task in tasks]
    rows += [(row.get("event_id"), row.get("field"),
              row.get("side") or "")
             for row in structured if isinstance(row, dict)]
    for event_id, field, side in rows:
        if not event_id or not field:
            continue
        covered.add((str(event_id), str(field), str(side or "")))
        key = team_key(by_id.get(str(event_id)), side)
        if key:
            team_covered.add((key, str(field)))
    missing = {}
    for gap in gaps:
        event_id = str(gap.get("eventId") or "")
        field = gap.get("field")
        side = gap.get("side") or ""
        if not event_id or not field:
            missing[("other_field", "")] = missing.get(
                ("other_field", ""), 0) + 1
            continue
        task_fields = _GAP_TASK_FIELDS.get(field, (field,))
        ok = False
        for task_field in task_fields:
            sides = (side, "") if side else ("", "home", "away")
            if any((event_id, task_field, candidate) in covered
                   for candidate in sides):
                ok = True
                break
            key = team_key(by_id.get(event_id), side)
            if key and (key, task_field) in team_covered:
                ok = True
                break
        if not ok:
            label = field if re.fullmatch(
                r"[a-z][a-z0-9_]{0,40}", field) else "other_field"
            missing[(label, side)] = missing.get(
                (label, side), 0) + 1
    return ["required_field_universe: field %s side %s "
            "uncovered count %d" % (field, side or "fixture",
                                   amount)
            for (field, side), amount in sorted(missing.items())]


def _pack_blockers(run_dir, census, coverage, tasks, count):
    """Reconcile pack provenance, fixtures and required fields.

    The pack producer stamp is the acquired universe record.
    Its fixture identities, fixture count, total queries and
    task count must agree with census coverage and with this
    pack, every pack task must be present in the owner job,
    and required fields must match pack tasks plus structured
    present fields. Retained early tasks in the owner job union
    are lawful carryover, never a provenance mismatch: they
    still gate by state, and the stamp counts the main pack
    alone. An omitted fixture, field or pack task blocks by
    bounded label and count. Writes nothing.
    """
    if not run_dir:
        return ["pack_provenance: run folder absent count 1"], []
    path = os.path.join(run_dir, "aimode_cloud_query_pack.json")
    if not os.path.exists(path):
        return ["pack_provenance: pack file absent count 1"], []
    try:
        with open(path, encoding="utf-8") as handle:
            pack = json.load(handle)
    except (OSError, ValueError):
        return ["pack_provenance: pack file malformed count 1"], []
    if not isinstance(pack, dict):
        return ["pack_provenance: pack is not a record count 1"], []
    stamp = pack.get("producer")
    if not isinstance(stamp, dict):
        return ["pack_provenance: producer stamp absent count 1"], []
    blockers = []
    pack_gaps = []
    if stamp.get("board_date") != census.get("board_date") \
            or stamp.get("generation") != census.get(
                "generation_id"):
        blockers.append(
            "pack_provenance: identity differs count 1")
    if stamp.get("fixture_count") != count:
        blockers.append(
            "pack_provenance: fixture count differs "
            "recorded %s acquired %s"
            % (_bounded_count(stamp.get("fixture_count")),
               _bounded_count(count)))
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
            "pack_provenance: pack tasks malformed count 1"], []
    if stamp.get("task_count") != len(pack_tasks) \
            or stamp.get("total_queries") != len(pack_tasks):
        blockers.append(
            "pack_provenance: task count differs stamp %s "
            "pack %d owner_job %d"
            % (_bounded_count(stamp.get("task_count")),
               len(pack_tasks), len(tasks)))
    def identity(task):
        return (task.get("event_id"), task.get("field"),
                task.get("side") or "", task.get("query"))
    from collections import Counter
    missing = Counter(map(identity, pack_tasks)) - Counter(
        map(identity, tasks))
    if missing:
        blockers.append(
            "pack_provenance: pack tasks missing from owner "
            "job missing_count %d pack_count %d "
            "owner_job_count %d"
            % (sum(missing.values()), len(pack_tasks),
               len(tasks)))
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
        pack_gaps.append(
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
        "events_file": stamp.get("events_file"),
        "events_sha256": stamp.get("events_sha256"),
        "fixture_count": stamp.get("fixture_count"),
        "fixture_ids": stamp.get("fixture_ids"),
        "total_queries": stamp.get("total_queries"),
        "task_count": stamp.get("task_count"),
        "proven_empty": stamp.get("proven_empty")}
    if recorded_stamp != expected_stamp:
        blockers.append(
            "pack_provenance: census stamp differs count 1")
    events, event_blockers = _events_packet(run_dir, stamp)
    blockers.extend(event_blockers)
    if events is not None:
        # Every acquired row is one record with one non-empty
        # unique identity. Row count equals acquired count.
        # Malformed, identity-less, duplicate and non-record
        # rows block by bounded label and count only; no
        # recorded identity or row value ever echoes.
        row_ids = []
        row_counts = {"non_record": 0, "identity_less": 0,
                      "malformed_identity": 0}
        for event in events:
            if not isinstance(event, dict):
                row_counts["non_record"] += 1
                continue
            values = [event[key] for key in
                      ("eventId", "event_id") if key in event]
            present = [v for v in values if v is not None
                       and not (isinstance(v, str)
                                and not v.strip())]
            if not present:
                row_counts["identity_less"] += 1
            elif len(set(map(repr, present))) != 1 \
                    or not isinstance(present[0], str) \
                    or present[0] != present[0].strip():
                row_counts["malformed_identity"] += 1
            else:
                row_ids.append(present[0])
        if len(events) != count:
            blockers.append(
                "events_packet: row count differs row_count %d "
                "acquired %s"
                % (len(events), _bounded_count(count)))
        for label in ("non_record", "identity_less",
                      "malformed_identity"):
            if row_counts[label]:
                blockers.append(
                    "events_packet: %s rows count %d"
                    % (label, row_counts[label]))
        duplicate_rows = len(row_ids) - len(set(row_ids))
        if duplicate_rows:
            blockers.append(
                "events_packet: duplicate identity rows "
                "count %d" % duplicate_rows)
        packet_ids = sorted(set(row_ids))
        stamp_id_list = stamp_ids if isinstance(
            stamp_ids, list) and all(
                isinstance(v, str) for v in stamp_ids) else []
        if packet_ids != sorted(stamp_id_list):
            blockers.append(
                "events_packet: fixture identities differ "
                "packet_count %d stamp_count %d acquired %s"
                % (len(packet_ids),
                   len(stamp_id_list),
                   _bounded_count(count)))
        if len(packet_ids) != count:
            blockers.append(
                "events_packet: fixture recount differs "
                "packet_count %d acquired %s"
                % (len(packet_ids), _bounded_count(count)))
        if isinstance(coverage_ids, list) \
                and packet_ids != sorted(coverage_ids):
            blockers.append(
                "events_packet: coverage identities differ "
                "packet_count %d coverage_count %d"
                % (len(packet_ids), len(coverage_ids)))
        pack_gaps.extend(_required_universe_blockers(
            events, tasks,
            structured if isinstance(structured, list) else []))
    return blockers, pack_gaps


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
                "no acquired fixture coverage recorded"], []
    count = census.get("acquired_fixture_count")
    coverage = census.get("acquired_fixture_coverage")
    provenance = census.get("empty_pack_provenance")
    board_date = census.get("board_date")
    generation_id = census.get("generation_id")
    if not _is_bounded_count(count):
        return ["acquired_fixture_coverage: acquired fixture "
                "count is not_count count 1"], []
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
        pack_blockers, pack_gaps = _pack_blockers(
            run_dir, census, coverage, tasks, count)
        blockers.extend(pack_blockers)
        if not tasks:
            if not record_agrees(provenance, count) \
                    or provenance.get("proven_empty") is not True \
                    or provenance.get("total_queries") != 0 \
                    or provenance.get("task_count") != 0:
                blockers.append(
                    "acquired_fixture_coverage: zero tasks with "
                    "positive fixtures needs named empty-pack "
                    "provenance proving no queries remaining")
        return blockers, pack_gaps
    # Zero acquired fixtures: opening removed lane 6035. The
    # pack producer refuses a zero fixture universe, and a
    # zero record beside a real events packet was the hole
    # security review found. Zero withholds by name, always.
    if tasks:
        blockers.append(
            "acquired_fixture_coverage: zero acquired fixtures "
            "recorded beside %d owner job tasks" % len(tasks))
    blockers.append(
        "acquired_fixture_coverage: zero acquired fixtures "
        "cannot open the gate count 1")
    return blockers, []

def hard_gate(run_dir, expected_board_date=None,
              expected_generation_id=None):
    """AI Mode enrichment gate, Peter corrected rule.

    Peter, 29 Dec 2026: enrichment must run for every
    acquired fixture, then analysis proceeds with whatever
    data was acquired and the gaps named. Unavailable and
    quarantined fields never block; they print Not
    publicly available at weight zero, never invented.
    Pending, claimed, answered, accepted, joined, expired
    and uncovered required fields are named gaps, not
    blockers. Nobody may claim pending zero or consumed
    where the census says otherwise.
    What still blocks is universe misalignment only:
    absent or malformed census or owner job, board date or
    generation disagreement, acquired fixture coverage
    absent, pack tiers not covering the gate universe
    (fixture identities, task identity, events packet),
    or census counts disagreeing with the owner job.
    Returns ready, exit_code, blockers, gaps, census and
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
    blockers.extend(_identity_blockers(
        census, job, run_dir=run_dir,
        expected_board_date=expected_board_date,
        expected_generation_id=expected_generation_id))
    coverage_blockers, gaps = _coverage_blockers(
        census, job, tasks, run_dir=run_dir)
    blockers.extend(coverage_blockers)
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
                "joined", "expired", "quarantined",
                "unavailable") else "other_state"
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
        if state_label == "other_state":
            blockers.append(
                "enrichment_state_misalignment: unknown task "
                "state field %s count %d" % (field, amount))
            continue
        gaps.append(
            "enrichment_gap: state %s field %s "
            "reason_recorded %s count %d"
            % (state_label, field,
               "yes" if has_reason else "no", amount))
    for (label, field), amount in sorted(proof_missing.items()):
        gaps.append("%s: field %s count %d"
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
            gaps.append(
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
            # Mirror census writer: pending is pending plus
            # claimed only; pending_incomplete adds answered,
            # accepted and joined. Older census records without
            # pending_incomplete recorded incomplete as pending.
            "pending": sum(
                1 for t in tasks
                if t.get("state") in ("pending", "claimed")),
            "pending_incomplete": sum(
                1 for t in tasks
                if t.get("state") in ("pending", "claimed",
                                      "answered", "accepted",
                                      "joined")),
        }
        for key, expected in sorted(counts.items()):
            recorded = census.get(key)
            if key == "pending_incomplete" \
                    and "pending_incomplete" not in census:
                # Older census records never recorded the
                # incomplete bucket; pending above still binds,
                # and answered or accepted work stays a named
                # gap, never a census mismatch blocker.
                continue
            if recorded != expected:
                blockers.append(
                    "census_mismatch: %s recorded %s owner "
                    "job count %d"
                    % (key, _bounded_count(recorded),
                       expected))
    structured = []
    if census is not None and isinstance(
            census.get("structured_present"), list):
        structured = census["structured_present"]
    blockers = [
        blocker if len(blocker) <= MAX_BLOCKER_CHARS
        else blocker[:MAX_BLOCKER_CHARS - 9] + " count 1"
        for blocker in blockers]
    ready = not blockers
    proof = HardGateProof._mint(
        run_dir,
        census.get("board_date") if census else None,
        census.get("generation_id") if census else None) \
        if ready else None
    gaps = [
        gap if len(gap) <= MAX_BLOCKER_CHARS
        else gap[:MAX_BLOCKER_CHARS - 9] + " count 1"
        for gap in gaps]
    return {"ready": ready, "proof": proof,
            "exit_code": 0 if ready else 2,
            "blockers": blockers,
            "gaps": gaps,
            "gap_display": GAP_DISPLAY,
            "gap_weight": GAP_WEIGHT,
            "census": census,
            "structured_present": structured,
            "rule": "enrichment runs for every acquired "
                    "fixture, then analysis proceeds with "
                    "gaps named Not publicly available at "
                    "weight zero; unavailable and "
                    "quarantined never block"}


def require_hard_gate(run_dir, stage, expected_board_date=None,
                      expected_generation_id=None):
    """Raise by name unless the hard enrichment gate is ready.

    Stage names the refusing entry, analysis or board, so the
    withheld reason says exactly what did not happen.
    """
    gate = hard_gate(
        run_dir, expected_board_date=expected_board_date,
        expected_generation_id=expected_generation_id)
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
                         joined_ids=None, affected_ids=None,
                         pack_path=None, unavailable_ids=None,
                         reader_ids=None, verdicts=None):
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
        # Saved verbatim answers are evidence too. The caller
        # merges them when it ingests, but validation runs here
        # first, so without this merge an answered task is
        # counted answered yet never accepted, joined, consumed
        # or named unavailable. Conflicts refuse by name.
        saved_path = os.path.join(run_dir, ANSWERS_NAME)
        if os.path.exists(saved_path):
            try:
                with open(saved_path, encoding="utf-8") as handle:
                    saved = json.load(handle)
            except (OSError, ValueError) as error:
                raise ValueError(
                    "malformed saved answers: %s" % error)
            if not isinstance(saved, dict):
                raise ValueError(
                    "malformed saved answers: no answers map")
            known = {t["query"] for t in tasks_from_tiers(pack)}
            for query, value in saved.items():
                if query not in known:
                    continue
                # Recorded objects serialise as on supplied and
                # shard routes; scalars refuse by name, never
                # crash or pend silently (31 Dec 2026 review).
                text = _serialise_answer(
                    query, value, "saved answers")
                if query in evidence and evidence[query] != text:
                    raise ValueError(
                        "conflicting saved evidence for %r" % query)
                evidence.setdefault(query, text)
        bundle_evidence, bundle_problems = _bundle_evidence(
            run_dir, pack, board_date, generation_id)
        for query, text in bundle_evidence.items():
            if query in evidence and evidence[query] != text:
                raise ValueError(
                    "conflicting bundle evidence for %r" % query)
            evidence[query] = text
        if accepted_ids is None and joined_ids is None and \
                consumed_ids is None:
            (accepted_ids, joined_ids, consumed_ids,
             unavailable_ids) = _validate_apply(
                run_dir, pack, evidence, board_date,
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
    if reader_ids is None:
        _verdicts_path = os.path.join(run_dir, "verdicts.json")
        if verdicts is None and os.path.isfile(_verdicts_path) \
                and os.path.getsize(_verdicts_path) <= 20000000:
            try:
                with open(_verdicts_path, "rb") as _h:
                    _raw = _h.read(20000001)
                if len(_raw) > 20000000:
                    raise ValueError("verdicts oversized")
                verdicts = json.loads(_raw.decode("utf-8"))
            except (OSError, ValueError):
                verdicts = None
        if verdicts is not None:
            _rows = verdicts.get("verdicts") \
                if isinstance(verdicts, dict) else verdicts
            _by_id = {}
            for _v in _rows or []:
                if isinstance(_v, dict):
                    _by_id.setdefault(str(
                        _v.get("eventId")
                        or _v.get("event_id") or ""), _v)
            reader_ids = []
            for _task in tasks_from_tiers(pack):
                if _task.get("field") not in (
                        "xg", "expected_goals"):
                    continue
                if consumed_ids is not None and \
                        _task["task_id"] not in consumed_ids:
                    continue
                _v = _by_id.get(str(_task.get("event_id") or ""))
                _side = _task.get("side")
                if not _v or _side not in ("home", "away"):
                    continue
                _gen = str(_v.get("generation_id")
                           or _v.get("generation") or "")
                _src = str(_v.get("xg_%s_source" % _side)
                           or "").lower()
                _pair_src = str(_v.get("xg_src")
                                or _v.get("xg_source")
                                or "").lower()
                try:
                    _w = float(_v.get("xg_w_" + _side))
                except (TypeError, ValueError):
                    _w = 0
                if _gen == str(generation_id) and str(
                        _v.get("xg_kind") or "").lower() \
                        == "proxy" and (
                        _src == "google_ai" or (
                            not _src
                            and _pair_src == "google_ai")) \
                        and _w == _w and 0 < _w <= 0.5:
                    reader_ids.append(_task["task_id"])
    try:
        result = run_caller(run_dir, board_date, generation_id, pack,
                            agent_id, evidence,
                            consumed_ids=consumed_ids, now=now,
                            accepted_ids=accepted_ids,
                            joined_ids=joined_ids,
                            affected_ids=affected_ids,
                            unavailable_ids=unavailable_ids,
                            reader_ids=reader_ids,
                            verdicts=verdicts)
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
    # Bundle problems by fixture and task ride the census,
    # never discarded, so pending always names its reason.
    by_event_problems = {}
    for problem in bundle_problems:
        event_key = problem.split(":", 1)[0]
        by_event_problems.setdefault(event_key, []).append(problem)
    census_input = dict(result["census"])
    census_input["bundle_problems"] = bundle_problems
    census_input["bundle_problems_by_event"] = by_event_problems
    # Saved job tasks prove reader-stamped consumption per task;
    # an unreadable job leaves reader counts at zero, never
    # inferred from funnel totals.
    job_tasks = None
    job_path = os.path.join(run_dir, JOB_NAME)
    if os.path.exists(job_path):
        try:
            with open(job_path, encoding="utf-8") as handle:
                record = json.load(handle)
            if isinstance(record, dict) and isinstance(
                    record.get("tasks"), list):
                job_tasks = record["tasks"]
        except (OSError, ValueError):
            job_tasks = None
    census = _census_view(
        census_input, result.get("refused_unknown_queries"),
        pack=pack, tasks=job_tasks,
        run_completed=result.get("claimed") is True)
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
    exit_code = result["exit_code"]
    gate = result.get("gate")
    if exit_code == 0:
        # Exit 0 means the hard gate is ready, not only that
        # owner tasks finished. A field omitted from the pack,
        # a stale identity, or an events packet mismatch
        # withholds here by name in the census.
        hard = hard_gate(
            run_dir, expected_board_date=board_date,
            expected_generation_id=generation_id)
        gate = hard
        if not hard["ready"]:
            exit_code = 2
            census = dict(census)
            census["hard_gate_blockers"] = hard["blockers"][:20]
            _write_json(
                os.path.join(run_dir, CENSUS_NAME), census)
    return {"exit_code": exit_code,
            "claimed": result.get("claimed", False),
            "owner": result.get("owner"),
            "dispatch_ready": dispatch_ready,
            "census": census, "gate": gate}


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
        "--rebind-to-board-generation", action="store_true",
        help="producer rebind of a coherent enrichment set to "
             "the provisional board generation manifest, with "
             "previous generation provenance; no dispatch, "
             "booking or delivery")
    parser.add_argument(
        "--gate-only", action="store_true",
        help="hard gate check only: exit 0 ready, exit 2 "
             "blocked with every blocker named, writes nothing")
    args = parser.parse_args(argv)
    if args.gate_only:
        gate = hard_gate(
            args.run_dir, expected_board_date=args.date,
            expected_generation_id=args.generation)
        if gate["ready"]:
            print("AI Mode enrichment gate ready: enrichment "
                  "ran for every acquired fixture, analysis "
                  "proceeds with gaps named")
            if gate.get("gaps"):
                print("AI Mode gaps named, Not publicly "
                      "available, weight zero: %s"
                      % "; ".join(gate["gaps"][:20]))
        else:
            print("hard AI Mode enrichment gate blocks "
                  "analysis and board: %s"
                  % "; ".join(gate["blockers"][:20]))
        return gate["exit_code"]
    if args.rebind_to_board_generation:
        if not args.date:
            parser.error("--date is required with "
                         "--rebind-to-board-generation")
        try:
            record = rebind_to_board_generation(
                args.run_dir, args.date, now=args.now)
        except ValueError as error:
            print("generation rebind refused: %s" % error)
            return 2
        print("generation rebound previous=%s board=%s files=%d"
              % (record["previous_generation_id"],
                 record["generation_id"],
                 len(record["rebound"])))
        return 0
    # The board manifest identity is the default generation.
    # A caller naming another generation is refused before any
    # dispatch, because that set can never pass the gate; the
    # rebind producer above is the named repair for a set an
    # acquisition agent already stamped with its own value.
    manifest_gen = board_manifest_generation(args.run_dir)
    if not args.generation:
        args.generation = manifest_gen
    elif manifest_gen and args.generation != manifest_gen:
        print("enrichment owner exit=2 caller generation %s "
              "does not match board generation %s; adopt the "
              "manifest generation or run "
              "--rebind-to-board-generation"
              % (args.generation, manifest_gen))
        return 2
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
