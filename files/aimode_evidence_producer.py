"""Deterministic producer of the AI Mode owner evidence file.

Purpose: lane 4642 round 3 found no code writes
aimode_owner_evidence.json, the exact query to verbatim answer map
both cron owner steps name as caller input, so evidence depended on
an agent remembering to merge shard answers by hand. This module is
that producer. The cron owner step runs it after cloud shards are
driven and before the owner caller, for every missing field in the
pack, expected goals first in pack order, never expected goals
alone.

Inputs: run folder, the pack file, and shard answer files in the
run folder aimode_shards folder unless named, each a query to
answer dict or a dict holding answers. Outputs: the evidence file
the caller reads, plus a provenance sidecar naming pack digest,
shard files and digests, and known, answered and pending query
counts. Unknown queries, conflicting answers for one query,
malformed shards and empty answers refuse by name and write
nothing, so invented or overwritten evidence can never reach the
caller. Zero shards writes empty evidence with provenance naming
zero; the caller gate then waits, never ready by absence.
Answered is never consumed. No agent product or model name is
baked in.
"""

import argparse
import hashlib
import json
import os
import tempfile

from aimode_owner_pipeline import tasks_from_tiers

EVIDENCE_NAME = "aimode_owner_evidence.json"
PROVENANCE_NAME = "aimode_owner_evidence_provenance.json"
SHARD_DIR_NAME = "aimode_shards"


def _write_json_atomic(path, payload):
    """Write JSON through an exclusive temp inode plus replace.

    A planted hardlink or symlink at the target is never written
    through, and a failure keeps the old record intact.
    """
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".aimode-evidence-",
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


def produce_evidence(run_dir, pack_path, shard_dir=None,
                     out_path=None):
    """Merge shard answers verbatim, validate, write evidence.

    Returns the provenance record plus exit_code 0. Every refusal
    raises ValueError naming the fault and writes nothing, so the
    cron step stops by name instead of ingesting partial truth.
    """
    pack, pack_digest = _load_json(pack_path, "pack file")
    known = {task["query"] for task in tasks_from_tiers(pack)}
    if shard_dir is None:
        shard_dir = os.path.join(run_dir, SHARD_DIR_NAME)
    names = []
    if os.path.isdir(shard_dir):
        names = sorted(name for name in os.listdir(shard_dir)
                       if name.endswith(".json"))
    evidence = {}
    shard_digests = {}
    duplicates = 0
    for name in names:
        shard, digest = _load_json(os.path.join(shard_dir, name),
                                   "shard file")
        shard_digests[name] = digest
        answers = shard.get("answers") if isinstance(shard, dict) \
            else None
        if answers is None:
            answers = shard
        if not isinstance(answers, dict):
            raise ValueError(
                "shard file %r holds no answers dict" % (name,))
        for query, answer in answers.items():
            if query not in known:
                raise ValueError(
                    "unknown query in shard %r: %r" % (name, query))
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError(
                    "empty answer in shard %r for query %r"
                    % (name, query))
            prior = evidence.get(query)
            if prior is not None and prior != answer:
                raise ValueError(
                    "conflicting answers for query %r in shard %r"
                    % (query, name))
            if prior is not None:
                duplicates += 1
            evidence[query] = answer
    provenance = {
        "pack_file": os.path.basename(pack_path),
        "pack_sha256": pack_digest,
        "shard_files": names,
        "shard_sha256": shard_digests,
        "known_queries": len(known),
        "answered_queries": len(evidence),
        "pending_queries": len(known) - len(evidence),
        "duplicates_deduped": duplicates,
    }
    if out_path is None:
        out_path = os.path.join(run_dir, EVIDENCE_NAME)
    _write_json_atomic(out_path, evidence)
    _write_json_atomic(os.path.join(run_dir, PROVENANCE_NAME),
                       provenance)
    return dict(provenance, exit_code=0)


def main(argv=None):
    """Command line entry the cron owner step invokes."""
    parser = argparse.ArgumentParser(
        description="Merge AI Mode shard answers into evidence.")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--pack", required=True)
    parser.add_argument("--shard-dir")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    try:
        result = produce_evidence(args.run_dir, args.pack,
                                  shard_dir=args.shard_dir,
                                  out_path=args.out)
    except ValueError as error:
        print("evidence producer refused: %s" % (error,))
        return 2
    print("evidence written: answered=%d pending=%d shards=%d "
          "duplicates_deduped=%d" % (
              result["answered_queries"], result["pending_queries"],
              len(result["shard_files"]),
              result["duplicates_deduped"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
