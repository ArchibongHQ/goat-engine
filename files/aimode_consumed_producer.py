"""Deterministic producer of the AI Mode owner consumed record.

Purpose: lane 4642 round 3 found no code writes
aimode_owner_consumed.json, so the consumed record the cron owner
steps name as caller input was trusted as supplied and an agent
could mark every answered task consumed and open the analysis
gate. This module is that producer. The cron owner step runs it
after the evidence producer and the validator and apply path, and
before the owner caller, for every missing field in the pack,
expected goals first in pack order, never expected goals alone.

Inputs: run folder, the pack file, the evidence file the evidence
producer wrote, and the apply records from the validator and
apply path (field, eventId, side, accepted, joined_bucket,
consumed, each stage the exact 0 or 1 that path stamps). Outputs: the consumed file the caller reads, carrying
accepted, joined and consumed task ids from the same records so
the cron shape that passes only that file can open the gate, plus
a provenance sidecar naming pack, evidence, apply and consumed
file digests and known, answered, accepted, joined, consumed and
pending task counts. A task is
consumed only when an apply record matches its event, field and
side with accepted, joined and consumed all exact 1 and its exact
query holds a verbatim answer in evidence. Consumed without
evidence, a consumed record matching no pack task, an ambiguous
match, a stage value that is not exact 0 or 1, a funnel that
does not nest (joined without accepted, consumed without
joined), and a consumed record still claiming still_missing
refuse by name and write nothing.
Authenticity, HMAC Option B approved by Peter 29 Dec 2026: the
producer signs the provenance record, binding board date,
generation, acquired fixture identities, required field
universe, pack, evidence and apply digests, the consumed record
digest and the census counts, with a secret held in Secure
Vault and injected at run time as the GOAT_AIMODE_HMAC_SECRET
environment value on this machine only. The secret never lives
in the run folder, the repo, a plan, a log or chat, and there
is no sign-anything entry: this module signs only a record it
derived from validated files. A missing or short secret
refuses by name and writes nothing. The caller verifies before
opening the gate, so a fully consistent forged set without the
secret fails. Trust narrows to processes allowed to run this
producer with the secret; it does not disappear. Absent apply
records write empty consumed with provenance naming zero; the
caller gate then waits, never ready by absence. Answered is never
consumed. No agent product or model name is baked in.
"""

import argparse
import hashlib
import hmac
import json
import os
import tempfile

from aimode_owner_pipeline import tasks_from_tiers

CONSUMED_NAME = "aimode_owner_consumed.json"
PROVENANCE_NAME = "aimode_owner_consumed_provenance.json"
EVIDENCE_NAME = "aimode_owner_evidence.json"
APPLY_NAME = "aimode_apply_records.json"
# Apply record field to owner task field. Records stamp the
# collector names, tasks carry the pack names.
SECRET_ENV = "GOAT_AIMODE_HMAC_SECRET"
MIN_SECRET_CHARS = 32
FIELD_ALIASES = {
    "expected_goals": "xg",
    "recent_results": "stats",
}


def _write_json_atomic(path, payload):
    """Write JSON through an exclusive temp inode plus replace.

    A planted hardlink or symlink at the target is never written
    through, and a failure keeps the old record intact.
    """
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".aimode-consumed-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True)
            handle.write("\n")
        if os.path.exists(path) and not os.path.islink(path):
            os.chmod(tmp, os.stat(path).st_mode & 0o777)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _load_json(path, label):
    """Parsed JSON and file digest, refusing by name."""
    if not os.path.exists(path):
        raise ValueError("%s missing: %r" % (label, path))
    with open(path, "rb") as handle:
        raw = handle.read()
    try:
        return json.loads(raw.decode("utf-8")), \
            hashlib.sha256(raw).hexdigest()
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("%s malformed: %r (%s)"
                         % (label, path, error)) from error


def _records_from(payload, path):
    """Apply record list from a bare list or a dict holding records."""
    records = payload.get("records") if isinstance(payload, dict) \
        else payload
    if not isinstance(records, list):
        raise ValueError(
            "apply records file %r holds no records list" % (path,))
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError(
                "apply record %d in %r is not a dict" % (index, path))
    return records


def _matches(record, task):
    """True when one apply record names this exact task unit."""
    field = FIELD_ALIASES.get(str(record.get("field") or ""),
                              str(record.get("field") or ""))
    if field != task["field"]:
        return False
    if str(record.get("eventId") or record.get("event_id") or "") \
            != task["event_id"]:
        return False
    side = record.get("side")
    if side and task.get("side") and str(side) != str(task["side"]):
        return False
    return True


def _load_secret():
    """Signing secret from the runtime environment, fail closed.

    Secure Vault is the store; the launcher injects the value
    into this process environment only. Missing or short
    refuses by name, never a default, never printed.
    """
    secret = os.environ.get(SECRET_ENV) or ""
    if len(secret) < MIN_SECRET_CHARS:
        raise ValueError(
            "%s missing or shorter than %d characters: signing "
            "secret must be set in Secure Vault and injected at "
            "run time, gate waits" % (SECRET_ENV, MIN_SECRET_CHARS))
    return secret.encode("utf-8")


def _canonical(payload):
    """Canonical bytes the signature binds, key sorted."""
    return json.dumps(payload, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def sign_provenance(provenance):
    """HMAC-SHA256 hex over provenance without its signature."""
    body = {k: v for k, v in provenance.items() if k != "hmac"}
    return hmac.new(_load_secret(), _canonical(body),
                    hashlib.sha256).hexdigest()


def verify_provenance(provenance, board_date, generation_id):
    """Refuse unless the signed record matches date, generation.

    Missing signature, wrong secret, or any changed bound field
    (counts, digests, fixture identities, field universe)
    refuses by name. Constant time comparison.
    """
    stamp = provenance.get("hmac")
    if not isinstance(stamp, dict) or stamp.get(
            "algorithm") != "HMAC-SHA256" or not isinstance(
            stamp.get("signature"), str):
        raise ValueError(
            "consumed record provenance carries no HMAC-SHA256 "
            "signature: an unsigned record cannot open the "
            "analysis gate")
    if provenance.get("board_date") != board_date:
        raise ValueError(
            "signed consumed record board date %r does not match "
            "%r: signature does not cover this board"
            % (provenance.get("board_date"), board_date))
    if provenance.get("generation_id") != generation_id:
        raise ValueError(
            "signed consumed record generation %r does not match "
            "%r: signature does not cover this generation"
            % (provenance.get("generation_id"), generation_id))
    expected = sign_provenance(provenance)
    if not hmac.compare_digest(expected, stamp["signature"]):
        raise ValueError(
            "consumed record HMAC signature does not verify: "
            "forged, changed or wrong-secret record cannot open "
            "the analysis gate")



def derive_consumed(tasks, evidence, records):
    """Accepted, joined, consumed ids derived from apply records.

    The one derivation both the producer and the caller use, lane
    4726 authenticity: the caller re-derives from the digest bound
    apply and evidence files and refuses any record that differs,
    so a forged record with a forged sidecar alone cannot open
    the gate. Lane 4742: stage values must be the exact 0 or 1
    the apply path stamps, never merely truthy, and the funnel
    must nest. A fully consistent forged set still needs the
    HMAC signature the caller verifies.
    Consumed needs accepted, joined and consumed all 1 on a record
    matching the task and a verbatim answer for its exact query in
    evidence. Refusals raise ValueError naming the fault.
    """
    consumed = []
    accepted = []
    joined = []
    seen = set()
    duplicates = 0
    joined_not_consumed = 0
    for record in records:
        stages = {}
        for key in ("accepted", "joined_bucket", "consumed",
                    "consumed_verdict", "still_missing"):
            value = record.get(key, 0)
            if isinstance(value, bool):
                value = int(value)
            if not isinstance(value, int) or value not in (0, 1):
                raise ValueError(
                    "apply record field %r event %r stage %s %r "
                    "is not exact 0 or 1: an inconsistent apply "
                    "trace cannot open the gate"
                    % (record.get("field"), record.get("eventId"),
                       key, record.get(key)))
            stages[key] = value
        if stages["joined_bucket"] and not stages["accepted"]:
            raise ValueError(
                "apply record field %r event %r joined without "
                "accepted: the funnel must nest"
                % (record.get("field"), record.get("eventId")))
        if stages["consumed"] and not stages["joined_bucket"]:
            raise ValueError(
                "apply record field %r event %r consumed without "
                "joined: the funnel must nest"
                % (record.get("field"), record.get("eventId")))
        if stages["consumed"] and stages["still_missing"]:
            raise ValueError(
                "apply record field %r event %r consumed while "
                "still_missing is 1: inconsistent apply trace"
                % (record.get("field"), record.get("eventId")))
        if "consumed_verdict" in record and \
                stages["consumed_verdict"] != stages["consumed"]:
            raise ValueError(
                "apply record field %r event %r consumed_verdict "
                "%r does not match consumed %r"
                % (record.get("field"), record.get("eventId"),
                   record.get("consumed_verdict"),
                   record.get("consumed")))
        matched = [task for task in tasks if _matches(record, task)]
        # Lane 4714 cron seam: both cron bodies pass only the
        # consumed file, so accepted and joined proof rides in
        # that one record, from these same apply records. An
        # accepted or joined record matching no pack task refuses
        # by name, never inflates the funnel quietly.
        if record.get("accepted") or record.get("joined_bucket"):
            if not matched:
                raise ValueError(
                    "accepted or joined apply record field %r "
                    "event %r matches no pack task"
                    % (record.get("field"), record.get("eventId")))
            for task in matched:
                if record.get("accepted") \
                        and task["task_id"] not in accepted:
                    accepted.append(task["task_id"])
                if record.get("joined_bucket") \
                        and task["task_id"] not in joined:
                    joined.append(task["task_id"])
        proven = bool(record.get("accepted")
                      and record.get("joined_bucket")
                      and record.get("consumed"))
        if not proven:
            if record.get("accepted") \
                    and record.get("joined_bucket"):
                joined_not_consumed += 1
            continue
        if not matched:
            raise ValueError(
                "consumed apply record field %r event %r matches no "
                "pack task" % (record.get("field"),
                               record.get("eventId")))
        queries = {task["query"] for task in matched}
        if len(queries) > 1:
            raise ValueError(
                "consumed apply record field %r event %r is "
                "ambiguous across %d task queries"
                % (record.get("field"), record.get("eventId"),
                   len(queries)))
        for task in matched:
            answer = evidence.get(task["query"])
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError(
                    "consumed task %r has no verbatim evidence for "
                    "its exact query" % (task["task_id"],))
            if task["task_id"] in seen:
                duplicates += 1
                continue
            seen.add(task["task_id"])
            consumed.append(task["task_id"])
    order = {task["task_id"]: index
             for index, task in enumerate(tasks)}
    for ids in (accepted, joined, consumed):
        ids.sort(key=lambda task_id: order[task_id])
    return {"accepted": accepted, "joined": joined,
            "consumed": consumed,
            "duplicates_deduped": duplicates,
            "joined_not_consumed": joined_not_consumed}


def produce_consumed(run_dir, pack_path, evidence_path=None,
                     apply_path=None, out_path=None,
                     board_date=None, generation_id=None):
    """Prove consumption from apply records, write the record.

    Returns the provenance record plus exit_code 0. Every refusal
    raises ValueError naming the fault and writes nothing, so the
    cron step stops by name instead of opening the gate on
    consumption analysis never received.
    """
    # Fail closed before any write when the secret is absent.
    _load_secret()
    if not board_date or not generation_id:
        raise ValueError(
            "board_date and generation_id are required to sign "
            "the consumed record: an unbound record cannot open "
            "the analysis gate")
    pack, pack_digest = _load_json(pack_path, "pack file")
    tasks = tasks_from_tiers(pack)
    if evidence_path is None:
        evidence_path = os.path.join(run_dir, EVIDENCE_NAME)
    evidence, evidence_digest = _load_json(evidence_path,
                                           "evidence file")
    if not isinstance(evidence, dict):
        raise ValueError(
            "evidence file %r holds no answers dict"
            % (evidence_path,))
    if apply_path is None:
        apply_path = os.path.join(run_dir, APPLY_NAME)
    records, apply_digest = [], None
    if os.path.exists(apply_path):
        payload, apply_digest = _load_json(apply_path,
                                           "apply records file")
        records = _records_from(payload, apply_path)
    derived = derive_consumed(tasks, evidence, records)
    accepted = derived["accepted"]
    joined = derived["joined"]
    consumed = derived["consumed"]
    duplicates = derived["duplicates_deduped"]
    joined_not_consumed = derived["joined_not_consumed"]
    record_payload = {"accepted_task_ids": accepted,
                      "joined_task_ids": joined,
                      "consumed_task_ids": consumed}
    # Digest of the exact bytes written, so the caller can verify
    # this record is the producer output, not a self asserted one.
    record_digest = hashlib.sha256(
        (json.dumps(record_payload, sort_keys=True) + "\n")
        .encode("utf-8")).hexdigest()
    provenance = {
        "pack_file": os.path.basename(pack_path),
        "pack_sha256": pack_digest,
        "evidence_file": os.path.basename(evidence_path),
        "evidence_sha256": evidence_digest,
        "apply_file": os.path.basename(apply_path),
        "apply_sha256": apply_digest,
        "apply_records": len(records),
        "known_tasks": len(tasks),
        "answered_queries": len(evidence),
        "consumed_file": CONSUMED_NAME,
        "consumed_sha256": record_digest,
        "accepted_tasks": len(accepted),
        "joined_tasks": len(joined),
        "consumed_tasks": len(consumed),
        "joined_not_consumed": joined_not_consumed,
        "pending_tasks": len(tasks) - len(consumed),
        "duplicates_deduped": duplicates,
        "board_date": board_date,
        "generation_id": generation_id,
        "fixture_ids": sorted({t["event_id"] for t in tasks}),
        "field_universe": sorted({t["field"] for t in tasks}),
        "authenticity": (
            "HMAC-SHA256 signed by the consumed producer; "
            "caller verifies before the gate opens"),
    }
    provenance["hmac"] = {
        "algorithm": "HMAC-SHA256",
        "signature": sign_provenance(provenance),
    }
    if out_path is None:
        out_path = os.path.join(run_dir, CONSUMED_NAME)
    _write_json_atomic(out_path, record_payload)
    _write_json_atomic(os.path.join(run_dir, PROVENANCE_NAME),
                       provenance)
    return dict(provenance, exit_code=0)


def main(argv=None):
    """Command line entry the cron owner step invokes."""
    parser = argparse.ArgumentParser(
        description="Prove AI Mode consumption from apply records.")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--pack", required=True)
    parser.add_argument("--evidence")
    parser.add_argument("--apply-records")
    parser.add_argument("--out")
    parser.add_argument("--date", required=True)
    parser.add_argument("--generation", required=True)
    args = parser.parse_args(argv)
    try:
        result = produce_consumed(args.run_dir, args.pack,
                                  evidence_path=args.evidence,
                                  apply_path=args.apply_records,
                                  out_path=args.out,
                                  board_date=args.date,
                                  generation_id=args.generation)
    except ValueError as error:
        print("consumed producer refused: %s" % (error,))
        return 2
    print("consumed written: consumed=%d pending=%d "
          "joined_not_consumed=%d duplicates_deduped=%d" % (
              result["consumed_tasks"], result["pending_tasks"],
              result["joined_not_consumed"],
              result["duplicates_deduped"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
