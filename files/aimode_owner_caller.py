"""Deterministic caller for the agent-agnostic AI Mode owner job.

Purpose: lane 4591 critical 2 found cron prose naming an owner step
with no code a pipeline can invoke. This module is that caller. The
cron step runs it after acquisition and enrichment and before
analysis, for every missing field in the cloud query pack, expected
goals first, not expected goals alone.

Inputs: run folder, board date, generation, the real pack dict from
build_cloud_query_pack, the identity string of whichever agent is
active, an evidence map of exact query to verbatim answer text
written by the agent that drove cloud shards, and optionally the
consumed record from the validator and apply path naming task ids
that joined the events packet analysis reads.

Outputs: the saved job record and verbatim answers file in the run
folder, a census per field, and an exit code the pipeline enforces:
0 only when the analysis gate is ready, 2 while waiting with pending
tasks named, 3 when another agent holds a live lease. Answered is
never consumed. Storage is the run folder on this machine or the
deployed server; the object bucket stays backup only. No agent
product or model name is baked in.
"""

import argparse
import hashlib
import json
import os
import tempfile
import time

from aimode_acquisition_owner import AcquisitionJob
from aimode_owner_pipeline import claim_job_file, load_job
from aimode_owner_pipeline import run_owner_stage, save_job_file
from aimode_owner_pipeline import tasks_from_tiers

JOB_NAME = "aimode_owner_job.json"
ANSWERS_NAME = "aimode_owner_answers.json"
CONSUMABLE_STATES = frozenset({"answered", "accepted", "joined",
                               "consumed"})


def _write_json_atomic(path, payload):
    """Write JSON through an exclusive temp inode plus replace.

    A planted hardlink or symlink at a fixed temp name is never
    written through, and a failure keeps the old record intact.
    """
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".aimode-owner-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True)
            handle.write("\n")
        if os.path.exists(path):
            os.chmod(tmp, os.stat(path).st_mode & 0o777)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _load_record(run_dir):
    path = os.path.join(run_dir, JOB_NAME)
    if not os.path.exists(path):
        return None
    if not os.path.isfile(path):
        raise ValueError("job record not a regular file: %r" % path)
    with open(path, "rb") as handle:
        raw = handle.read(20000001)
    if len(raw) > 20000000:
        raise ValueError("job record oversized: %r" % path)
    return json.loads(raw.decode("utf-8"))


def _job_for(run_dir, board_date, generation_id, pack, batch_size,
             lease_seconds):
    """Create the daily job, or resume the saved one and expand it.

    A saved record for another date raises by name. A later
    generation of the same date carries: early pending tasks reach
    the main pass in the same saved job, never redone or lost.
    Fixture expansion between early and main passes is lawful: new
    pack tasks merge pending through expand_job in run_owner_stage,
    saved tasks absent from the pack are retained and still gate,
    and synthetic excluded tasks stay terminal with their reason.
    An overlapping task id whose event, field, side or exact query
    no longer matches raises, so a different question can never
    inherit a consumed identity. The returned task list is the
    union, so evidence for a retained task stays usable.
    """
    tasks = tasks_from_tiers(pack)
    record = _load_record(run_dir)
    if record is None:
        return AcquisitionJob(board_date, generation_id, tasks,
                              batch_size=batch_size, pace_seconds=0,
                              lease_seconds=lease_seconds), tasks
    if record.get("board_date") != board_date:
        raise ValueError(
            "saved owner job is for %r %r, not %r %r" % (
                record.get("board_date"), record.get("generation_id"),
                board_date, generation_id))
    saved = {t["task_id"]: t for t in record["tasks"]}
    for task in tasks:
        prior = saved.get(task["task_id"])
        if prior is None:
            continue
        for key in ("event_id", "field", "side", "query"):
            if prior.get(key) != task.get(key):
                raise ValueError(
                    "pack task %r %s %r does not match saved owner "
                    "job %r" % (task["task_id"], key,
                                task.get(key), prior.get(key)))
    union = list(record["tasks"]) + [
        t for t in tasks if t["task_id"] not in saved]
    return load_job(record), union


def _check_pack_provenance(pack, board_date, generation_id, tasks):
    """Refuse an unproven empty pack, lane 4671 round 4 blocker.

    Empty tasks open the analysis gate, so empty is lawful only
    when the pack producer stamp proves a seen fixture universe
    with no query remaining, for this date and generation. A stamp
    naming another date or generation refuses on any pack, so a
    stale pack file can never drive today's job. Packs with tasks
    and no stamp stay lawful: their tasks gate analysis by state.
    The tasks argument is this pack's own tasks, never the saved
    job union: the stamp counts the pack it was produced with,
    while retained early tasks in the union still gate analysis
    by state. Comparing the stamp to the union refused the
    lawful 31 Dec 2026 early to main carryover, 467 stamped main
    tasks beside 471 union tasks.
    """
    stamp = pack.get("producer") if isinstance(pack, dict) else None
    if stamp is not None:
        if not isinstance(stamp, dict) or (
                stamp.get("board_date") != board_date
                or stamp.get("generation") != generation_id):
            raise ValueError(
                "pack provenance stamp does not match board date "
                "%r generation %r" % (board_date, generation_id))
        # Lane 4708: stamp lies refuse. Bool is not a count, a
        # stamped task_count must equal the real task count, and
        # proven_empty beside real tasks is a contradiction.
        for key in ("fixture_count", "total_queries", "task_count"):
            if key in stamp and (
                    isinstance(stamp[key], bool)
                    or not isinstance(stamp[key], int)
                    or stamp[key] < 0):
                raise ValueError(
                    "pack provenance stamp %s %r is not a count"
                    % (key, stamp[key]))
        if "task_count" in stamp \
                and stamp["task_count"] != len(tasks):
            raise ValueError(
                "pack provenance stamp task_count %r does not "
                "match %d pack tasks"
                % (stamp["task_count"], len(tasks)))
        if stamp.get("proven_empty") is True and tasks:
            raise ValueError(
                "pack provenance stamp claims proven_empty beside "
                "%d pack tasks" % len(tasks))
    if tasks:
        return
    if not stamp or stamp.get("proven_empty") is not True or not (
            isinstance(stamp.get("fixture_count"), int)
            and not isinstance(stamp.get("fixture_count"), bool)
            and stamp["fixture_count"] > 0) or (
            stamp.get("total_queries") != 0
            or isinstance(stamp.get("total_queries"), bool)) or (
            stamp.get("task_count") != 0):
        raise ValueError(
            "empty pack has no producer provenance proving empty: "
            "proven_empty stamp with fixture_count above zero and "
            "total_queries zero is required before the gate opens")


def _verify_reader_ids(reader_ids, verdicts, generation_id, tasks):
    """Refuse reader milestones without same-generation proof.

    Inputs: claimed task ids, verdict rows or document, caller
    generation, job tasks. Outputs: True when every claimed
    expected-goals task has a verdict for its event stamping
    proxy kind, google_ai side source and weight in (0, 0.5]
    at the caller generation. Failure raises naming the task,
    so a supplied id list alone never stamps reader consumed.
    """
    rows = verdicts
    if isinstance(rows, dict):
        rows = rows.get("verdicts") or []
    by_id = {}
    for verdict in rows or []:
        if isinstance(verdict, dict):
            by_id.setdefault(
                str(verdict.get("eventId")
                    or verdict.get("event_id") or ""), verdict)
    for task_id in reader_ids:
        task = tasks.get(task_id) or {}
        verdict = by_id.get(str(task.get("event_id") or ""))
        side = task.get("side")
        ok = bool(verdict) and side in ("home", "away") \
            and task.get("field") in ("xg", "expected_goals")
        if ok:
            gen = str(verdict.get("generation_id")
                      or verdict.get("generation") or "").strip()
            side_src = str(
                verdict.get("xg_%s_source" % side) or "").lower()
            src = str(verdict.get("xg_src")
                      or verdict.get("xg_source") or "").lower()
            try:
                weight = float(verdict.get("xg_w_" + side))
            except (TypeError, ValueError):
                weight = 0
            ok = bool(gen and gen == str(generation_id)
                      and str(verdict.get("xg_kind") or "").lower()
                      == "proxy"
                      and (side_src == "google_ai"
                           or (not side_src and src == "google_ai"))
                      and weight == weight and 0 < weight <= 0.5)
        if not ok:
            raise ValueError(
                "reader_consumed record names task %r without "
                "same-generation google_ai verdict proof"
                % (task_id,))
    return True


def run_caller(run_dir, board_date, generation_id, pack, agent_id,
               evidence, consumed_ids=None, now=None, batch_size=50,
               lease_seconds=300, accepted_ids=None, joined_ids=None,
               affected_ids=None, unavailable_ids=None,
               reader_ids=None, verdicts=None):
    """Claim, ingest evidence verbatim, record consumption, persist.

    Evidence is already gathered by the shard-driving agent, so
    ingest runs unpaced; pacing belongs to the shard batches. The
    claim runs against the saved record under the atomic file
    lease, never on a copy this process loaded earlier, so two
    agents cannot both claim and the last save cannot erase the
    first agent work. A live lease or a held lock returns exit
    code 3 and leaves the saved record byte for byte untouched.
    The final save is fenced by the claimed lease epoch.
    """
    if now is None:
        now = time.time()
    if not agent_id:
        raise ValueError("agent_id is required")
    evidence = dict(evidence or {})
    # Read-only validation first: wrong date or a pack task whose
    # identity changed raises before any claim is written. The
    # claim itself reloads under the lock, so this copy is never
    # the one that gets saved.
    _preview, tasks = _job_for(run_dir, board_date, generation_id,
                               pack, batch_size, lease_seconds)
    # Stamp provenance binds to this pack alone; the union in
    # tasks stays the evidence and gate population, so retained
    # early tasks are never lost and never read as a stamp lie.
    _check_pack_provenance(pack, board_date, generation_id,
                           tasks_from_tiers(pack))
    known_queries = {t["query"] for t in tasks}
    refused = sorted(q for q in evidence if q not in known_queries)
    usable = {q: text for q, text in evidence.items()
              if q in known_queries}
    # Saved verbatim answers stay usable on resume or takeover, so
    # an answered task is never re-driven back to pending just
    # because this run brought no new evidence for it.
    answers_path = os.path.join(run_dir, ANSWERS_NAME)
    merged_answers = {}
    if os.path.exists(answers_path):
        with open(answers_path, encoding="utf-8") as handle:
            merged_answers = json.load(handle)
    for query, text in merged_answers.items():
        if query in known_queries:
            usable.setdefault(query, text)

    def runner(queries):
        return {q: usable[q] for q in queries if q in usable}

    # One attempt per task per caller run: a task with no evidence
    # returns to pending by name and waits for the next run, it is
    # never retried inside this call until the day runs out. Absent
    # evidence is not a shard attempt, so no retry cap applies here
    # and repeated no-evidence runs can never terminalise a task
    # unavailable or open the gate with zero consumed. The stage
    # enforces the one attempt by excluding attempted tasks from
    # later batches in this call, so missing tasks at the front of
    # the queue cannot starve later tasks holding verbatim
    # evidence, which the validator record may already name
    # accepted. That starvation stalled the 30 Dec 2026 board at
    # 464 answered with the accepted record naming a pending task.
    job_path = os.path.join(run_dir, JOB_NAME)
    claim = claim_job_file(job_path, pack, board_date, generation_id,
                           agent_id, now, pace_seconds=0,
                           batch_size=batch_size,
                           lease_seconds=lease_seconds)
    if not claim["claimed"]:
        job = claim.get("job") or _preview
        return {"exit_code": 3, "claimed": False,
                "owner": claim["owner"],
                "lease_expires_at": claim["lease_expires_at"],
                "lease_epoch": claim.get("lease_epoch", 0),
                "resumed": False, "answers": {},
                "carried_from_generation": job.census()[
                    "carried_from_generation"],
                "refused_unknown_queries": refused,
                "census": job.census(),
                "gate": job.analysis_gate(now)}
    job = claim["job"]
    # Enough batches for one pass over every saved task at the
    # saved job batch size, which a resumed job keeps even when
    # this caller was handed a different size. Sizing from the
    # caller argument alone could stop the pass before the tail
    # of the queue, where verbatim evidence may be waiting.
    max_batches = max(1, -(-len(job.tasks) // job.batch_size))
    result = run_owner_stage(pack, board_date, generation_id,
                             agent_id, runner, now,
                             pace_seconds=0, batch_size=batch_size,
                             lease_seconds=lease_seconds,
                             max_batches=max_batches, job=job,
                             max_attempts=None,
                             missing_reason="evidence_not_yet_gathered",
                             # Evidence was gathered by the shard
                             # driving agent. Ingest spends no new
                             # cloud queries, so it never inflates
                             # the efficiency measure.
                             count_queries=False,
                             one_attempt_per_task=True)
    if not result["claimed"]:
        return {"exit_code": 3, "claimed": False,
                "owner": result["owner"],
                "lease_expires_at": result["lease_expires_at"],
                "lease_epoch": claim["lease_epoch"],
                "resumed": False, "answers": {},
                "carried_from_generation": job.census()[
                    "carried_from_generation"],
                "refused_unknown_queries": refused,
                "census": result["census"], "gate": result["gate"]}
    merged_answers.update(result["answers"])
    if reader_ids:
        _verify_reader_ids(reader_ids, verdicts, generation_id,
                           job.tasks)
    try:
        # Funnel order: accepted and joined from validator and apply
        # records, then consumed, then affected after analysis.
        if accepted_ids:
            _record_stage(job, agent_id, accepted_ids, "accepted", now)
        if joined_ids:
            _record_stage(job, agent_id, joined_ids, "joined", now)
        if consumed_ids:
            _record_consumed(job, agent_id, consumed_ids, now,
                             accepted_ids, joined_ids)
        if reader_ids:
            _record_stage(job, agent_id, reader_ids,
                          "reader_consumed", now)
        if affected_ids:
            _record_stage(job, agent_id, affected_ids, "affected", now)
        if unavailable_ids:
            _record_unavailable(job, agent_id, unavailable_ids, now)
    finally:
        # Answered state and verbatim answers are truth even when a
        # consumed record is refused, so persist before raising.
        # The fenced save goes first: a stale epoch refuses by name
        # and neither record is overwritten by the stale copy.
        save_job_file(job, job_path, claim["lease_epoch"], now=now)
        _write_json_atomic(answers_path, merged_answers)
    gate = job.analysis_gate(now)
    return {"exit_code": 0 if gate["state"] == "ready" else 2, "claimed": True,
            "owner": agent_id,
            "lease_expires_at": job.lease_expires_at,
            "lease_epoch": claim["lease_epoch"],
            "resumed": claim["resumed"] or result["resumed"],
            "carried_from_generation": job.census()[
                "carried_from_generation"],
            "answers": result["answers"],
            "refused_unknown_queries": refused,
            "census": job.census(), "gate": gate}



def _record_unavailable(job, agent_id, task_ids, now):
    """Name answered unavailable tasks terminal, all or none.

    Only an answered task can become unavailable_named: the
    verbatim evidence exists and says unavailable. A pending
    task can never be terminalised here, so absent evidence
    still blocks the hard gate by name.
    """
    for task_id in task_ids:
        task = job.tasks.get(task_id)
        if task is None:
            raise ValueError(
                "unavailable record names unknown task_id: %r"
                % (task_id,))
        if task["state"] not in ("answered", "unavailable_named"):
            raise ValueError(
                "unavailable record names task %r in state %r, "
                "not answered" % (task_id, task["state"]))
    for task_id in task_ids:
        if job.tasks[task_id]["state"] == "answered":
            job.record(agent_id, task_id, "unavailable_named", now,
                       reason="verbatim_evidence_unavailable")


def _record_consumed(job, agent_id, consumed_ids, now,
                     accepted_ids=None, joined_ids=None):
    """Mark consumption only from the apply path record, all or none.

    An unknown task id, or a task still pending or claimed, raises
    naming it and marks nothing, so a bad record cannot open the
    analysis gate on data analysis never received. Lane 4671: a
    bare consumed record also refuses. Each task needs accepted
    and joined proof, already recorded as milestones or supplied
    in this same call, before consumed can open the gate.
    """
    accepted = set(accepted_ids or ())
    joined = set(joined_ids or ())
    for task_id in consumed_ids:
        task = job.tasks.get(task_id)
        if task is None:
            raise ValueError("consumed record names unknown task_id: "
                             "%r" % (task_id,))
        if task["state"] not in CONSUMABLE_STATES:
            raise ValueError(
                "consumed record names task %r in state %r, not "
                "answered" % (task_id, task["state"]))
        milestones = set(task.get("milestones") or ())
        if task["state"] != "consumed" and not (
                ("accepted" in milestones or task_id in accepted)
                and ("joined" in milestones
                     or task_id in joined)):
            raise ValueError(
                "consumed record names task %r without accepted "
                "and joined proof: a bare consumed record cannot "
                "open the analysis gate" % (task_id,))
    for task_id in consumed_ids:
        if job.tasks[task_id]["state"] != "consumed":
            job.record(agent_id, task_id, "consumed", now)


def _record_stage(job, agent_id, task_ids, stage, now):
    """Record one funnel stage record, all or none.

    An unknown task id, or a task whose state cannot have reached
    the stage, raises naming it and marks nothing for that stage,
    so a bad record cannot inflate the census funnel.
    """
    for task_id in task_ids:
        task = job.tasks.get(task_id)
        if task is None:
            raise ValueError(
                "%s record names unknown task_id: %r" % (stage, task_id))
        if stage == "affected" and task.get("field") in (
                "xg", "expected_goals") and "reader_consumed" \
                not in (task.get("milestones") or []):
            raise ValueError(
                "affected record names expected-goals task %r "
                "without reader_consumed proof" % (task_id,))
        if stage in ("affected", "reader_consumed") \
                and task["state"] != "consumed":
            raise ValueError(
                "%s record names task %r in state %r, not consumed"
                % (stage, task_id, task["state"]))
        if stage in ("accepted", "joined") and task["state"] in (
                "pending", "claimed", "unavailable_named", "expired"):
            raise ValueError(
                "%s record names task %r in state %r, not answered"
                % (stage, task_id, task["state"]))
    for task_id in task_ids:
        task = job.tasks[task_id]
        # Move the state when the task sits at the prior stage, so
        # current state and funnel agree. Already past it, note the
        # milestone only and never move a task backwards.
        prior = {"accepted": "answered", "joined": "accepted"}
        if stage in prior and task["state"] == prior[stage]:
            job.record(agent_id, task_id, stage, now)
        else:
            job.note_milestone(agent_id, task_id, stage, now,
                               verified=(stage == "reader_consumed"))


def gate_only(run_dir, now=None):
    """Enforce the gate without claiming or driving anything.

    An analysis step runs this first: exit 0 ready, exit 2 waiting
    with pending tasks named. No saved job raises, never ready.
    """
    if now is None:
        now = time.time()
    record = _load_record(run_dir)
    if record is None:
        raise ValueError("no saved owner job in run folder: %r"
                         % (run_dir,))
    job = load_job(record)
    gate = job.analysis_gate(now)
    return {"exit_code": 0 if gate["state"] == "ready" else 2,
            "owner": job.owner,
            "lease_expires_at": job.lease_expires_at,
            "census": job.census(), "gate": gate}


def _print_result(result):
    census = result["census"]
    for field in sorted(census["by_field"]):
        counts = census["by_field"][field]
        print("field %s: %s" % (field, " ".join(
            "%s=%d" % (state, counts.get(state, 0))
            for state in ("pending", "claimed", "answered",
                          "accepted", "joined", "consumed",
                          "unavailable_named", "expired"))))
        funnel = counts.get("funnel") or {}
        print("field %s funnel: %s" % (field, " ".join(
            "%s=%d" % (stage, funnel.get(stage, 0))
            for stage in ("answered", "accepted", "joined",
                          "consumed", "reader_consumed",
                          "affected"))))
    efficiency = census.get("efficiency") or {}
    print("efficiency: queries_sent_total=%d consumed_tasks=%d "
          "queries_per_consumed_task=%r basis=%s" % (
              efficiency.get("queries_sent_total", 0),
              efficiency.get("consumed_tasks", 0),
              efficiency.get("queries_per_consumed_task"),
              efficiency.get("basis")))
    gate = result["gate"]
    if gate["state"] == "ready":
        print("analysis gate ready: every owner task terminal")
    else:
        print("analysis gate waiting: pending %r owner %r "
              "lease_expires_at %r" % (gate["pending_task_ids"],
                                       gate.get("owner"),
                                       gate.get("lease_expires_at")))


CONSUMED_PROVENANCE_NAME = "aimode_owner_consumed_provenance.json"


def _bound_file(folder, sidecar, file_key, digest_key, label):
    """Digest bound sidecar file bytes, refusing by name.

    The sidecar names a basename in the consumed record folder and
    its sha256. A path escaping the folder, a missing file, or a
    digest mismatch refuses, so re-derivation reads only the exact
    apply and evidence bytes the producer bound.
    """
    name = sidecar.get(file_key)
    if not isinstance(name, str) or not name or \
            os.path.basename(name) != name:
        raise ValueError(
            "consumed record provenance %s file %r is not a plain "
            "file name: authenticity cannot be re-derived"
            % (label, name))
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        raise ValueError(
            "consumed record provenance %s file %r missing: a "
            "record without its apply and evidence files cannot "
            "open the analysis gate" % (label, path))
    with open(path, "rb") as handle:
        raw = handle.read()
    if sidecar.get(digest_key) != hashlib.sha256(raw).hexdigest():
        raise ValueError(
            "consumed record provenance %s digest does not match "
            "the %s file bytes" % (label, label))
    return raw


def _rederive(consumed_path, sidecar, pack, lists):
    """Refuse unless apply and evidence re-derive the record.

    Lane 4726 authenticity: matching digests prove consistency,
    not authenticity. The caller re-runs the producer derivation
    on the digest bound apply records and evidence and requires
    the exact same accepted, joined and consumed lists. Answered
    therefore comes from evidence only, never invented from an
    accepted claim. Empty lists with no apply file stay lawful:
    the gate waits, it never opens by absence. Lane 4742 limit:
    a fully consistent forged apply, evidence, record and
    sidecar set still opens, because no signing secret exists
    for these records. That trusted run folder producer limit
    is named in the consumed producer header and provenance;
    consistency and strict trace shape are what is enforced.
    """
    if not any(lists.values()):
        return
    from aimode_consumed_producer import derive_consumed
    from aimode_consumed_producer import load_joined_events
    from aimode_consumed_producer import _records_from
    folder = os.path.dirname(os.path.abspath(consumed_path))
    if not sidecar.get("apply_sha256"):
        raise ValueError(
            "consumed record claims funnel progress with no apply "
            "records digest in provenance: authenticity cannot be "
            "re-derived from apply records")
    apply_raw = _bound_file(folder, sidecar, "apply_file",
                            "apply_sha256", "apply")
    evidence_raw = _bound_file(folder, sidecar, "evidence_file",
                               "evidence_sha256", "evidence")
    try:
        evidence = json.loads(evidence_raw.decode("utf-8"))
        payload = json.loads(apply_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(
            "consumed record apply or evidence file malformed: %s"
            % (error,)) from error
    if not isinstance(evidence, dict):
        raise ValueError(
            "consumed record evidence file holds no answers dict")
    records = _records_from(payload, sidecar.get("apply_file"))
    if sidecar.get("apply_records") != len(records):
        raise ValueError(
            "consumed record provenance apply_records count does "
            "not match the apply records file")
    derived = derive_consumed(
        tasks_from_tiers(pack), evidence, records,
        joined_events=load_joined_events(folder))
    for stage in ("accepted", "joined", "consumed"):
        if derived[stage] != lists[stage]:
            raise ValueError(
                "consumed record %s list does not match the "
                "re-derived apply and evidence record: forged or "
                "stale records cannot open the analysis gate"
                % stage)


def _verify_proven_empty(pack, run_dir, pack_path):
    """Bind proven empty to the events packet, lane 4726.

    A consistent stamp alone is forgeable. Empty opens only when
    the stamp events file sits in the run or pack folder, its
    digest matches the stamp, and a recount of unique fixture
    event ids equals fixture_count above zero.
    """
    stamp = pack.get("producer") if isinstance(pack, dict) else None
    if tasks_from_tiers(pack):
        return
    if not stamp or stamp.get("proven_empty") is not True:
        return  # _check_pack_provenance refuses by name
    name = stamp.get("events_file")
    if not isinstance(name, str) or not name or \
            os.path.basename(name) != name or \
            not stamp.get("events_sha256"):
        raise ValueError(
            "proven_empty stamp names no events file digest: an "
            "unbound proven empty claim cannot open the gate")
    raw = None
    for folder in (run_dir, os.path.dirname(
            os.path.abspath(pack_path))):
        candidate = os.path.join(folder, name)
        if os.path.exists(candidate):
            with open(candidate, "rb") as handle:
                raw = handle.read()
            break
    if raw is None:
        raise ValueError(
            "proven_empty events file %r missing: empty is not "
            "proven against a seen fixture universe" % (name,))
    if hashlib.sha256(raw).hexdigest() != stamp["events_sha256"]:
        raise ValueError(
            "proven_empty events digest does not match the events "
            "file bytes")
    try:
        packet = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(
            "proven_empty events file malformed: %s"
            % (error,)) from error
    events = packet.get("events") if isinstance(packet, dict) \
        else packet
    if isinstance(packet, dict) and events is None:
        events = packet.get("fixtures")
    if not isinstance(events, list):
        raise ValueError(
            "proven_empty events file holds no events list")
    # Lane 4742: unique event ids, never rows. Five copies of
    # one fixture are one fixture, in the recount and in the
    # pack producer count alike.
    fixture_ids = {str(event.get("eventId")
                       or event.get("event_id"))
                   for event in events
                   if isinstance(event, dict)
                   and (event.get("eventId")
                        or event.get("event_id"))}
    if len(fixture_ids) != stamp.get("fixture_count") or \
            not fixture_ids:
        raise ValueError(
            "proven_empty fixture_count %r does not match %d "
            "unique fixtures recounted in the events file"
            % (stamp.get("fixture_count"), len(fixture_ids)))


def _bound_consumed_record(consumed_path, pack_raw, pack=None):
    """Accepted, joined, consumed ids from the producer record.

    Lane 4708 cron seam: both cron bodies pass only --consumed,
    so that one file carries all three lists, and the provenance
    sidecar beside it binds its exact bytes and the pack bytes.
    A self asserted record, a tampered record, or a record for
    another pack refuses by name before any claim is written.
    """
    with open(consumed_path, "rb") as handle:
        raw = handle.read()
    try:
        record = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(
            "consumed record %r malformed: %s"
            % (consumed_path, error)) from error
    if not isinstance(record, dict):
        raise ValueError(
            "consumed record %r holds no provenance bound dict"
            % (consumed_path,))
    sidecar_path = os.path.join(
        os.path.dirname(os.path.abspath(consumed_path)),
        CONSUMED_PROVENANCE_NAME)
    if not os.path.exists(sidecar_path):
        raise ValueError(
            "consumed record %r has no provenance sidecar %r: a "
            "self asserted record cannot open the analysis gate"
            % (consumed_path, sidecar_path))
    with open(sidecar_path, encoding="utf-8") as handle:
        sidecar = json.load(handle)
    if not isinstance(sidecar, dict) or sidecar.get(
            "consumed_sha256") != hashlib.sha256(raw).hexdigest():
        raise ValueError(
            "consumed record provenance digest does not match "
            "the consumed file bytes")
    if sidecar.get("pack_sha256") != hashlib.sha256(
            pack_raw).hexdigest():
        raise ValueError(
            "consumed record provenance pack digest does not "
            "match the pack file bytes")
    lists = {}
    for stage in ("accepted", "joined", "consumed"):
        ids = record.get(stage + "_task_ids")
        if not isinstance(ids, list) or not all(
                isinstance(task_id, str) for task_id in ids):
            raise ValueError(
                "consumed record provenance bound %s_task_ids "
                "is not a list of task ids" % stage)
        if sidecar.get(stage + "_tasks") != len(ids):
            raise ValueError(
                "consumed record provenance %s count does not "
                "match the record" % stage)
        lists[stage] = ids
    if pack is not None:
        _rederive(consumed_path, sidecar, pack, lists)
    if not set(lists["consumed"]) <= set(lists["joined"]) \
            or not set(lists["joined"]) <= set(lists["accepted"]):
        raise ValueError(
            "consumed record provenance funnel is not nested: "
            "consumed inside joined inside accepted is required")
    return lists


def _load_verdicts(path):
    """Verdicts JSON with regular file and size cap, or None."""
    if not path:
        return None
    if not os.path.isfile(path) or os.path.getsize(path) > 20000000:
        raise ValueError("verdicts file refused by name: %r" % path)
    with open(path, "rb") as handle:
        raw = handle.read(20000001)
    if len(raw) > 20000000:
        raise ValueError("verdicts file oversized: %r" % path)
    return json.loads(raw.decode("utf-8"))


def main(argv=None):
    """Command line entry the cron owner step invokes."""
    parser = argparse.ArgumentParser(
        description="Drive the AI Mode acquisition owner job.")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--date")
    parser.add_argument("--generation")
    parser.add_argument("--pack")
    parser.add_argument("--agent")
    parser.add_argument("--evidence")
    parser.add_argument("--consumed")
    parser.add_argument("--accepted")
    parser.add_argument("--joined")
    parser.add_argument("--affected")
    parser.add_argument("--reader-consumed")
    parser.add_argument("--verdicts")
    parser.add_argument("--now", type=float)
    parser.add_argument("--gate-only", action="store_true")
    args = parser.parse_args(argv)
    if args.gate_only:
        result = gate_only(args.run_dir, now=args.now)
        _print_result(result)
        return result["exit_code"]
    for name in ("date", "generation", "pack", "agent"):
        if not getattr(args, name):
            parser.error("--%s is required unless --gate-only"
                         % name.replace("_", "-"))
    with open(args.pack, "rb") as handle:
        pack_raw = handle.read()
    pack = json.loads(pack_raw.decode("utf-8"))
    evidence = {}
    if args.evidence:
        with open(args.evidence, encoding="utf-8") as handle:
            evidence = json.load(handle)
    def _ids(path, key):
        if not path:
            return None
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
        return record.get(key) if isinstance(record, dict) else record

    # Cron seam: accepted and joined proof comes only from the
    # provenance bound consumed record. Separate files, when
    # supplied, must agree with that record or refuse by name.
    bound = {"accepted": None, "joined": None, "consumed": None}
    if args.consumed:
        bound = _bound_consumed_record(args.consumed, pack_raw,
                                       pack)
    elif args.accepted or args.joined:
        raise ValueError(
            "accepted or joined record without the provenance "
            "bound consumed record cannot open the analysis gate")
    for stage, path in (("accepted", args.accepted),
                        ("joined", args.joined)):
        supplied = _ids(path, stage + "_task_ids")
        if supplied is not None and supplied != bound[stage]:
            raise ValueError(
                "%s record does not match the provenance bound "
                "consumed record" % stage)

    _verify_proven_empty(pack, args.run_dir, args.pack)
    result = run_caller(
        args.run_dir, args.date, args.generation, pack, args.agent,
        evidence, consumed_ids=bound["consumed"],
        now=args.now,
        accepted_ids=bound["accepted"],
        joined_ids=bound["joined"],
        affected_ids=_ids(args.affected, "affected_task_ids"),
        reader_ids=_ids(args.reader_consumed,
                        "reader_consumed_task_ids"),
        verdicts=_load_verdicts(args.verdicts))
    _print_result(result)
    if result["refused_unknown_queries"]:
        print("refused unknown evidence queries: %r"
              % (result["refused_unknown_queries"],))
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
