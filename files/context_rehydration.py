"""Context rehydration pack and drift checker (solution S5, 25 Dec 2026).

Why this exists, in plain words. When a long conversation is compacted,
the agent wakes up holding a summary. A summary is an interpretation. It
drops boundaries, and the agent then rebuilds the plan from the summary
instead of from Peter's directives. That is how Oracle native slips fell
out of a plan and an invented league cap walked in.

The fix has two halves. build_pack freezes what the agent must reread:
the directive registry rows, the compliance matrix with its row status,
the done-so-far artefacts with their hashes, the git heads, and the
generation state. The summary rides along, labelled non-authoritative.
check_plan then diffs the agent's continuation plan against that pack
before work resumes. A summary-only basis fails. A violated or unproven
row that the plan neither cites nor defers to a named owner with a
reason fails by row name. A rule with no registry row behind it is an
orphan rule and fails. An artefact the plan claims to have checked must
match the pack hash, so stale bytes cannot pass as current truth.

This module checks presence, tracing and freshness. It never judges
whether a cited row is truly satisfied. That judgement stays with the
compliance matrix gate and the artefact itself.
"""
import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

LAGOS = ZoneInfo("Africa/Lagos")
SCHEMA = "context-rehydration-pack-v1"
SUMMARY_LABEL = (
    "Interpretation only. This summary is not authoritative. "
    "Registry rows and artefact hashes in this pack rule."
)
# Words that mark a restriction. A restriction with no registry row is
# the invented-rule class: caps, filters, demotions, watchlists, gates.
RESTRICTION_WORDS = re.compile(
    r"\b(cap|limit|filter|exclude|exclusion|demot\w*|watchlist|fence|"
    r"block|ban|threshold|ceiling|floor|maximum|max|never|only)\b",
    re.IGNORECASE,
)


def _now_wat():
    return datetime.now(LAGOS).isoformat(timespec="seconds")


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_rows(path):
    with open(path) as fh:
        data = json.load(fh)
    rows = data.get("rows") if isinstance(data, dict) else data
    if not isinstance(rows, list) or not rows:
        raise ValueError("no rows in %s" % path)
    return data, rows


def build_pack(matrix_path, artefact_paths=(), heads=None,
               generation_state=None, summary_text="",
               registry_path=None):
    """Freeze what a compacted agent must reread before continuing."""
    matrix, matrix_rows = _load_rows(matrix_path)
    registry_rows = []
    if registry_path:
        _, registry_rows = _load_rows(registry_path)
    by_id = {}
    for row in matrix_rows:
        by_id[row["id"]] = {
            "id": row["id"],
            "directive": row.get("directive", ""),
            "exact_peter_words": row.get("exact_peter_words", ""),
            "date_source": row.get("date_source", ""),
            "status": row.get("status", "unproven"),
            "owner": row.get("owner", ""),
        }
    for row in registry_rows:
        # A dedicated registry, when it lands, carries the exact quote.
        # It enriches the matrix row. It never deletes a matrix row.
        entry = by_id.setdefault(row["id"], {"id": row["id"],
                                             "status": "unproven"})
        for field in ("directive", "exact_peter_words", "date_source",
                      "scope", "superseded_by"):
            if row.get(field):
                entry[field] = row[field]
    rows = [by_id[key] for key in sorted(by_id)]
    artefacts = []
    for path in artefact_paths:
        exists = os.path.isfile(path)
        artefacts.append({
            "path": path,
            "exists": exists,
            "bytes": os.path.getsize(path) if exists else None,
            "sha256": _sha256_file(path) if exists else None,
        })
    return {
        "schema": SCHEMA,
        "generated_at_wat": _now_wat(),
        "summary": {"text": summary_text, "authoritative": False,
                    "label": SUMMARY_LABEL},
        "matrix": {
            "path": matrix_path,
            "sha256": _sha256_file(matrix_path),
            "generation_checked": matrix.get("generation_checked"),
            "gate_rule": matrix.get("gate_rule", ""),
            "status_counts": matrix.get("status_counts", {}),
        },
        "registry_rows": rows,
        "required_row_ids": [r["id"] for r in rows
                             if r.get("status") in ("violated", "unproven")],
        "artefacts": artefacts,
        "heads": heads or {},
        "generation_state": generation_state or {},
    }


def _finding(code, message, row_id=None):
    finding = {"code": code, "message": message}
    if row_id:
        finding["row_id"] = row_id
    return finding


def _check_artefacts(pack, checked):
    findings = []
    checked_by_path = {c.get("path"): c.get("sha256") for c in checked or []}
    for artefact in pack.get("artefacts", []):
        path = artefact["path"]
        if path not in checked_by_path:
            findings.append(_finding(
                "artefact_not_checked",
                "Artefact %s was not checked against the pack hash. "
                "Done-so-far state must be read from bytes, not memory."
                % path))
        elif artefact.get("sha256") != checked_by_path[path]:
            findings.append(_finding(
                "artefact_stale",
                "Artefact %s hash does not match the pack. The plan "
                "read stale bytes or different bytes." % path))
    return findings


def check_plan(pack, plan):
    """Diff a continuation plan against the pack. Drift fails by name."""
    findings = []
    known_ids = {r["id"] for r in pack.get("registry_rows", [])}
    if plan.get("basis") != "registry":
        findings.append(_finding(
            "summary_basis",
            "Plan basis is %r, not the registry. A summary is an "
            "interpretation and cannot authorise continuation."
            % plan.get("basis")))
    cited = set(plan.get("cited_row_ids") or [])
    for row_id in sorted(cited - known_ids):
        findings.append(_finding(
            "unknown_row",
            "Plan cites row %s, which is not in the registry pack."
            % row_id, row_id))
    deferred = {}
    for entry in plan.get("deferred_rows") or []:
        row_id = entry.get("row_id")
        if row_id not in known_ids:
            findings.append(_finding(
                "unknown_row",
                "Plan defers row %s, which is not in the registry pack."
                % row_id, row_id))
        elif not entry.get("owner") or not entry.get("reason"):
            findings.append(_finding(
                "deferral_incomplete",
                "Row %s is deferred without a named owner and reason. "
                "A silent deferral is a dropped directive." % row_id,
                row_id))
        else:
            deferred[row_id] = entry
    for row_id in pack.get("required_row_ids", []):
        if row_id not in cited and row_id not in deferred:
            findings.append(_finding(
                "missing_row",
                "Row %s is violated or unproven and the plan neither "
                "cites it nor defers it to a named owner. The plan "
                "drifted from the registry." % row_id, row_id))
    for item in plan.get("items") or []:
        registry_id = item.get("registry_id")
        text = item.get("text", "")
        if registry_id and registry_id not in known_ids:
            findings.append(_finding(
                "unknown_row",
                "Plan item traces to row %s, which is not in the "
                "registry pack: %s" % (registry_id, text), registry_id))
        elif item.get("kind") == "rule" and not registry_id:
            kind = ("restriction" if RESTRICTION_WORDS.search(text)
                    else "rule")
            findings.append(_finding(
                "orphan_rule",
                "Plan states a %s with no registry row behind it: %s "
                "An untraced rule is an invented rule until Peter "
                "approves it by name." % (kind, text)))
    findings.extend(_check_artefacts(
        pack, plan.get("artefact_fields_checked")))
    return {"ok": not findings, "findings": findings,
            "checked_at_wat": _now_wat()}


def make_acknowledgement(pack, agent):
    """The record an agent writes after rereading the pack."""
    return {
        "schema": "context-rehydration-ack-v1",
        "agent": agent,
        "acknowledged_at_wat": _now_wat(),
        "pack_generated_at_wat": pack.get("generated_at_wat"),
        "matrix_sha256": pack.get("matrix", {}).get("sha256"),
        "row_ids_read": [r["id"] for r in pack.get("registry_rows", [])],
        "required_row_ids": list(pack.get("required_row_ids", [])),
        "artefact_fields_checked": [
            {"path": a["path"], "sha256": a.get("sha256")}
            for a in pack.get("artefacts", [])],
        "heads": pack.get("heads", {}),
        "generation_state": pack.get("generation_state", {}),
        "summary_authoritative": False,
    }


def verify_acknowledgement(pack, ack):
    findings = []
    if ack.get("summary_authoritative") is not False:
        findings.append(_finding(
            "summary_basis",
            "Acknowledgement does not mark the summary "
            "non-authoritative."))
    if ack.get("matrix_sha256") != pack.get("matrix", {}).get("sha256"):
        findings.append(_finding(
            "artefact_stale",
            "Acknowledgement read a different matrix than the pack."))
    read = set(ack.get("row_ids_read") or [])
    for row_id in pack.get("required_row_ids", []):
        if row_id not in read:
            findings.append(_finding(
                "missing_row",
                "Acknowledgement never read required row %s." % row_id,
                row_id))
    if not ack.get("acknowledged_at_wat"):
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement carries no Nigerian time stamp."))
    findings.extend(_check_artefacts(
        pack, ack.get("artefact_fields_checked")))
    return {"ok": not findings, "findings": findings,
            "checked_at_wat": _now_wat()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    pack_cmd = sub.add_parser("pack", help="build a rehydration pack")
    pack_cmd.add_argument("--matrix", required=True)
    pack_cmd.add_argument("--registry")
    pack_cmd.add_argument("--artefact", action="append", default=[])
    pack_cmd.add_argument("--head", action="append", default=[],
                          help="name=hash, repeatable")
    pack_cmd.add_argument("--generation-json", default="{}")
    pack_cmd.add_argument("--summary-file")
    pack_cmd.add_argument("--out", required=True)
    check_cmd = sub.add_parser("check", help="drift-check a plan")
    check_cmd.add_argument("--pack", required=True)
    check_cmd.add_argument("--plan", required=True)
    ack_cmd = sub.add_parser("ack", help="write an acknowledgement")
    ack_cmd.add_argument("--pack", required=True)
    ack_cmd.add_argument("--agent", required=True)
    ack_cmd.add_argument("--out", required=True)
    verify_cmd = sub.add_parser("verify-ack")
    verify_cmd.add_argument("--pack", required=True)
    verify_cmd.add_argument("--ack", required=True)
    args = parser.parse_args(argv)

    if args.command == "pack":
        heads = dict(pair.split("=", 1) for pair in args.head)
        summary = ""
        if args.summary_file:
            with open(args.summary_file) as fh:
                summary = fh.read()
        pack = build_pack(args.matrix, args.artefact, heads,
                          json.loads(args.generation_json), summary,
                          args.registry)
        with open(args.out, "w") as fh:
            json.dump(pack, fh, indent=2)
        print("pack written: %s rows, %s required, summary "
              "non-authoritative" % (len(pack["registry_rows"]),
                                     len(pack["required_row_ids"])))
        return 0
    with open(args.pack) as fh:
        pack = json.load(fh)
    if args.command == "ack":
        ack = make_acknowledgement(pack, args.agent)
        with open(args.out, "w") as fh:
            json.dump(ack, fh, indent=2)
        print("acknowledgement written for %s" % args.agent)
        return 0
    target = args.plan if args.command == "check" else args.ack
    with open(target) as fh:
        payload = json.load(fh)
    result = (check_plan(pack, payload) if args.command == "check"
              else verify_acknowledgement(pack, payload))
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
