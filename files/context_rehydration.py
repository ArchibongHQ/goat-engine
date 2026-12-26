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
from datetime import date, datetime, timedelta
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
    r"block|ban|threshold|ceiling|floor|maximum|max|never|only)\b"
    r"|\b(at most|no more than|at least)\b",
    re.IGNORECASE,
)
KNOWN_STATUSES = ("violated", "unproven", "proven")
# A deferral reason must name what it waits on. "Later" is a dropped
# directive wearing a reason costume.
DEFERRAL_REASON_WORDS = re.compile(
    r"\b(blocked|waiting|dependency|gate|after|until|pending|"
    r"landing|landed|review|decision|ruling|proof|merge)\b",
    re.IGNORECASE,
)
UNKNOWN_VERBATIM = "unknown verbatim"
DEFAULT_MAX_PACK_AGE_HOURS = 24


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


def _refuse_duplicates(rows, source):
    seen = set()
    for row in rows:
        if row["id"] in seen:
            raise ValueError(
                "duplicate_row %s in %s. One row id, one truth; a "
                "second entry cannot quietly overwrite the first."
                % (row["id"], source))
        seen.add(row["id"])


def _is_unknown_verbatim(text):
    return not text or UNKNOWN_VERBATIM in str(text).lower()


def build_pack(matrix_path, artefact_paths=(), heads=None,
               generation_state=None, summary_text="",
               registry_path=None, recorded_owners=()):
    """Freeze what a compacted agent must reread before continuing.

    A missing artefact refuses the build. A pack that hashes nothing
    proves nothing, and null matching null in the check was a bypass.
    recorded_owners names owners the coordinator has recorded for
    deferrals, beside each row's own owner.
    """
    matrix, matrix_rows = _load_rows(matrix_path)
    _refuse_duplicates(matrix_rows, matrix_path)
    registry_rows = []
    registry_record = None
    if registry_path:
        _, registry_rows = _load_rows(registry_path)
        _refuse_duplicates(registry_rows, registry_path)
        registry_record = {"path": registry_path,
                           "sha256": _sha256_file(registry_path)}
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
    registry_conflicts = []
    for row in registry_rows:
        # A dedicated registry, when it lands, carries the exact quote.
        # It enriches the matrix row. It never deletes a matrix row,
        # and it never silently overwrites exact words: two different
        # real quotes for one row are a named conflict, kept visible
        # until a human settles which record is Peter's words.
        entry = by_id.setdefault(row["id"], {"id": row["id"],
                                             "status": "unproven"})
        for field in ("directive", "exact_peter_words", "date_source",
                      "scope", "superseded_by"):
            if not row.get(field):
                continue
            if (field == "exact_peter_words"
                    and not _is_unknown_verbatim(entry.get(field))
                    and not _is_unknown_verbatim(row[field])
                    and entry[field] != row[field]):
                registry_conflicts.append({
                    "row_id": row["id"], "field": field,
                    "matrix_value": entry[field],
                    "registry_value": row[field]})
                continue
            entry[field] = row[field]
    rows = [by_id[key] for key in sorted(by_id)]
    artefacts = []
    for path in artefact_paths:
        if not os.path.isfile(path):
            raise ValueError(
                "artefact_missing %s. Refusing to build a pack over "
                "bytes that do not exist." % path)
        artefacts.append({
            "path": path,
            "exists": True,
            "bytes": os.path.getsize(path),
            "sha256": _sha256_file(path),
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
        "registry": registry_record,
        "registry_conflicts": registry_conflicts,
        "recorded_owners": sorted(set(recorded_owners)),
        "registry_rows": rows,
        # Unknown status is required, fail-closed. Only a row proven
        # in so many words leaves the required set; a typo cannot
        # empty it.
        "required_row_ids": [r["id"] for r in rows
                             if r.get("status") != "proven"],
        "artefacts": artefacts,
        "heads": heads or {},
        "generation_state": generation_state or {},
    }


def _finding(code, message, row_id=None):
    finding = {"code": code, "message": message}
    if row_id:
        finding["row_id"] = row_id
    return finding


def _parse_wat(value):
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=LAGOS)
    return parsed


def _required_ids(pack):
    """Required rows recomputed from row status, never trusted from
    the pack list alone. A doctored empty list cannot empty the set,
    and an unknown status counts as required."""
    computed = {r["id"] for r in pack.get("registry_rows", [])
                if r.get("status") != "proven"}
    return computed | set(pack.get("required_row_ids") or [])


def _check_pack(pack, now=None, max_age_hours=DEFAULT_MAX_PACK_AGE_HOURS,
                expected_heads=None, expected_matrix_sha256=None):
    """A stale or doctored pack authorises nothing."""
    findings = []
    if pack.get("schema") != SCHEMA:
        findings.append(_finding(
            "pack_schema",
            "Pack schema is %r, not %s. Rebuild the pack with the "
            "current checker." % (pack.get("schema"), SCHEMA)))
    if pack.get("summary", {}).get("authoritative") is not False:
        findings.append(_finding(
            "summary_basis",
            "Pack summary is not marked non-authoritative. A summary "
            "is an interpretation and cannot authorise continuation."))
    generated = _parse_wat(pack.get("generated_at_wat"))
    now = now or datetime.now(LAGOS)
    if generated is None:
        findings.append(_finding(
            "pack_stale",
            "Pack carries no readable Nigerian generation time. "
            "Rebuild it at the handoff."))
    elif generated > now + timedelta(minutes=5):
        findings.append(_finding(
            "pack_stale",
            "Pack generation time %s is in the future. Rebuild it."
            % pack.get("generated_at_wat")))
    elif now - generated > timedelta(hours=max_age_hours):
        findings.append(_finding(
            "pack_stale",
            "Pack was generated %s, older than the named %s hour "
            "limit. The coordinator rebuilds the pack at every "
            "compaction handoff and generation change."
            % (pack.get("generated_at_wat"), max_age_hours)))
    seen = set()
    for row in pack.get("registry_rows", []):
        if row.get("id") in seen:
            findings.append(_finding(
                "duplicate_row",
                "Pack carries row %s twice. One row id, one truth."
                % row.get("id"), row.get("id")))
        seen.add(row.get("id"))
    for conflict in pack.get("registry_conflicts") or []:
        findings.append(_finding(
            "registry_conflict",
            "Registry and matrix carry different exact words for "
            "row %s. Settle which record is Peter's words before "
            "continuing; neither overwrites the other silently."
            % conflict.get("row_id"), conflict.get("row_id")))
    matrix = pack.get("matrix", {})
    if expected_matrix_sha256 and (
            matrix.get("sha256") != expected_matrix_sha256):
        findings.append(_finding(
            "matrix_stale",
            "Pack matrix hash does not match the expected matrix "
            "hash. The pack judged different bytes."))
    elif matrix.get("path"):
        if not os.path.isfile(matrix["path"]):
            findings.append(_finding(
                "matrix_stale",
                "Matrix file %s in the pack no longer exists. "
                "Rebuild the pack." % matrix["path"]))
        elif _sha256_file(matrix["path"]) != matrix.get("sha256"):
            findings.append(_finding(
                "matrix_stale",
                "Matrix file %s changed after the pack was built. "
                "Rebuild the pack from current bytes."
                % matrix["path"]))
    else:
        findings.append(_finding(
            "matrix_stale", "Pack names no matrix file to verify."))
    registry = pack.get("registry")
    if registry:
        if not os.path.isfile(registry.get("path", "")):
            findings.append(_finding(
                "registry_conflict",
                "Registry file %s in the pack no longer exists. "
                "Rebuild the pack." % registry.get("path")))
        elif _sha256_file(registry["path"]) != registry.get("sha256"):
            findings.append(_finding(
                "registry_conflict",
                "Registry file %s changed after the pack was built. "
                "Rebuild the pack." % registry["path"]))
    for name, head in (expected_heads or {}).items():
        if pack.get("heads", {}).get(name) != head:
            findings.append(_finding(
                "head_mismatch",
                "Pack head %s is %r, expected %r. The plan would "
                "continue from a different tree."
                % (name, pack.get("heads", {}).get(name), head)))
    return findings


def _check_artefacts(pack, checked):
    findings = []
    checked_by_path = {c.get("path"): c.get("sha256") for c in checked or []}
    for artefact in pack.get("artefacts", []):
        path = artefact["path"]
        if not artefact.get("exists") or not artefact.get("sha256"):
            findings.append(_finding(
                "artefact_missing",
                "Artefact %s is missing in the pack, with no hash. "
                "Null matching null proves nothing; rebuild the pack "
                "over bytes that exist." % path))
        elif path not in checked_by_path:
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


def _deferral_problems(pack, entry, row):
    """A real deferral names a recorded owner, what it waits on, and
    when it is reviewed. Placeholder owner or reason is a dropped
    directive. Owner shape: the row's own owner, or an owner the
    coordinator recorded in the pack."""
    problems = []
    owner = entry.get("owner") or ""
    recorded = set(pack.get("recorded_owners") or [])
    if row and row.get("owner"):
        recorded.add(row["owner"])
    if not owner or owner not in recorded:
        problems.append("owner %r is not the row owner or a "
                        "coordinator-recorded owner" % owner)
    reason = entry.get("reason") or ""
    if not DEFERRAL_REASON_WORDS.search(reason):
        problems.append("reason names no dependency, gate, decision "
                        "or proof it waits on")
    review = entry.get("review_point") or entry.get("expiry") or ""
    try:
        review_date = date.fromisoformat(str(review)[:10])
    except ValueError:
        review_date = None
    if review_date is None:
        problems.append("no review point date")
    elif review_date < datetime.now(LAGOS).date():
        problems.append("review point %s is already past" % review)
    return problems


def check_plan(pack, plan, now=None,
               max_age_hours=DEFAULT_MAX_PACK_AGE_HOURS,
               expected_heads=None, expected_matrix_sha256=None):
    """Diff a continuation plan against the pack. Drift fails by name."""
    findings = _check_pack(pack, now=now, max_age_hours=max_age_hours,
                           expected_heads=expected_heads,
                           expected_matrix_sha256=expected_matrix_sha256)
    rows_by_id = {}
    for row in pack.get("registry_rows", []):
        rows_by_id.setdefault(row["id"], row)
    known_ids = set(rows_by_id)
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
            continue
        problems = _deferral_problems(pack, entry, rows_by_id[row_id])
        if problems:
            findings.append(_finding(
                "deferral_incomplete",
                "Row %s deferral is incomplete: %s. A silent or "
                "placeholder deferral is a dropped directive."
                % (row_id, "; ".join(problems)), row_id))
        else:
            deferred[row_id] = entry
    required = _required_ids(pack)
    for row_id in sorted(required):
        if row_id not in cited and row_id not in deferred:
            findings.append(_finding(
                "missing_row",
                "Row %s is violated, unproven or unknown-status and "
                "the plan neither cites it nor defers it to a "
                "recorded owner. The plan drifted from the registry."
                % row_id, row_id))
    if required and not (required & cited) and required <= set(deferred):
        countersign = plan.get("deferral_countersign") or {}
        if not countersign.get("by") or not _parse_wat(
                countersign.get("at_wat")):
            findings.append(_finding(
                "deferral_countersign_missing",
                "Every required row is deferred and none is cited. "
                "That shape needs a coordinator countersign with "
                "name and Nigerian time, or the plan cites and "
                "works a row instead of parking the whole registry."))
    for item in plan.get("items") or []:
        registry_id = item.get("registry_id")
        text = item.get("text", "")
        if registry_id and registry_id not in known_ids:
            findings.append(_finding(
                "unknown_row",
                "Plan item traces to row %s, which is not in the "
                "registry pack: %s" % (registry_id, text), registry_id))
        elif not registry_id and (
                item.get("kind") == "rule"
                or RESTRICTION_WORDS.search(text)):
            # Invented rules arrive as task steps, not only as rules.
            # Every item text is scanned. The escape is tracing the
            # item to a registry row, never a waiver flag: a waiver
            # field is ignored here by design.
            findings.append(_finding(
                "orphan_rule",
                "Plan states a restriction with no registry row "
                "behind it: %s An untraced restriction is an "
                "invented rule until Peter approves it by name. "
                "Trace it to a registry row to pass; there is no "
                "waiver." % text))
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
        "required_row_ids": sorted(_required_ids(pack)),
        "artefact_fields_checked": [
            {"path": a["path"], "sha256": a.get("sha256")}
            for a in pack.get("artefacts", [])],
        "heads": pack.get("heads", {}),
        "generation_state": pack.get("generation_state", {}),
        "summary_authoritative": False,
    }


def verify_acknowledgement(pack, ack, now=None,
                           max_age_hours=DEFAULT_MAX_PACK_AGE_HOURS,
                           expected_heads=None,
                           expected_matrix_sha256=None):
    """Verify the acknowledgement against the pack, field by field.

    Limit, stated plainly: an acknowledgement proves the agent
    copied the pack fields, not that it read or understood the rows.
    The drift check on the continuation plan is the real control.
    """
    findings = _check_pack(pack, now=now, max_age_hours=max_age_hours,
                           expected_heads=expected_heads,
                           expected_matrix_sha256=expected_matrix_sha256)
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
    for row_id in sorted(_required_ids(pack)):
        if row_id not in read:
            findings.append(_finding(
                "missing_row",
                "Acknowledgement never read required row %s." % row_id,
                row_id))
    if not ack.get("agent"):
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement names no agent. An unsigned record "
            "binds nobody."))
    if ack.get("pack_generated_at_wat") != pack.get("generated_at_wat"):
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement pack time does not match the pack. It "
            "acknowledges a different pack."))
    if ack.get("heads") != pack.get("heads", {}):
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement heads do not match the pack heads."))
    if ack.get("generation_state") != pack.get("generation_state", {}):
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement generation state does not match the "
            "pack generation state."))
    acked = _parse_wat(ack.get("acknowledged_at_wat"))
    generated = _parse_wat(pack.get("generated_at_wat"))
    if acked is None:
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement carries no readable Nigerian time "
            "stamp."))
    elif generated is not None and acked < generated:
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement time is before the pack was generated. "
            "Nobody reads a pack before it exists."))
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
    pack_cmd.add_argument("--recorded-owner", action="append",
                          default=[],
                          help="coordinator-recorded deferral owner")
    pack_cmd.add_argument("--out", required=True)
    check_cmd = sub.add_parser("check", help="drift-check a plan")
    check_cmd.add_argument("--pack", required=True)
    check_cmd.add_argument("--plan", required=True)
    check_cmd.add_argument("--max-age-hours", type=float,
                           default=DEFAULT_MAX_PACK_AGE_HOURS)
    check_cmd.add_argument("--expected-head", action="append",
                           default=[], help="name=hash, repeatable")
    check_cmd.add_argument("--expected-matrix-sha256")
    ack_cmd = sub.add_parser("ack", help="write an acknowledgement")
    ack_cmd.add_argument("--pack", required=True)
    ack_cmd.add_argument("--agent", required=True)
    ack_cmd.add_argument("--out", required=True)
    verify_cmd = sub.add_parser("verify-ack")
    verify_cmd.add_argument("--pack", required=True)
    verify_cmd.add_argument("--ack", required=True)
    verify_cmd.add_argument("--max-age-hours", type=float,
                            default=DEFAULT_MAX_PACK_AGE_HOURS)
    verify_cmd.add_argument("--expected-head", action="append",
                            default=[], help="name=hash, repeatable")
    verify_cmd.add_argument("--expected-matrix-sha256")
    args = parser.parse_args(argv)

    if args.command == "pack":
        heads = dict(pair.split("=", 1) for pair in args.head)
        summary = ""
        if args.summary_file:
            with open(args.summary_file) as fh:
                summary = fh.read()
        pack = build_pack(args.matrix, args.artefact, heads,
                          json.loads(args.generation_json), summary,
                          args.registry,
                          recorded_owners=args.recorded_owner)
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
    expected_heads = dict(pair.split("=", 1)
                          for pair in args.expected_head)
    checker = check_plan if args.command == "check"         else verify_acknowledgement
    result = checker(pack, payload, max_age_hours=args.max_age_hours,
                     expected_heads=expected_heads or None,
                     expected_matrix_sha256=args.expected_matrix_sha256)
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
