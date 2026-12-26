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
SCHEMA = "context-rehydration-pack-v2"
SUMMARY_LABEL = (
    "Interpretation only. This summary is not authoritative. "
    "Registry rows and artefact hashes in this pack rule."
)
# Words that mark a restriction. A restriction with no registry row is
# the invented-rule class: caps, filters, demotions, watchlists, gates.
RESTRICTION_WORDS = re.compile(
    r"\b(cap|limit|filter|exclude|exclusion|demot\w*|watchlist|fence|"
    r"block|ban|threshold|ceiling|floor|maximum|max|never|only|"
    r"drop|skip|quota|restrict\w*|trim|shrink|omit|remove|"
    r"discard\w*|reject\w*|ineligible|cutoff|blacklist\w*|"
    r"disallow\w*|veto)\b"
    r"|\b(at most|no more than|at least)\b",
    re.IGNORECASE,
)
KNOWN_STATUSES = ("violated", "unproven", "proven")
# A deferral reason must name what it waits on. "Later" is a dropped
# directive wearing a reason costume.
# Shape only: the reason must name a dependency or proof in a phrase,
# not one waiting word. This never proves the dependency is real; the
# recorded owner and review point carry that accountability.
DEFERRAL_REASON_WORDS = re.compile(
    r"\b(blocked on|waiting on|depends on|dependency|gate|"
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
        raise ValueError("malformed_row no rows list in %s" % path)
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(
                "malformed_row row %s in %s is not an object"
                % (index, path))
        if not isinstance(row.get("id"), str) or not row["id"].strip():
            raise ValueError(
                "malformed_row row %s in %s has no usable id"
                % (index, path))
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


def _derive_rows(matrix_rows, registry_rows):
    """Rows from matrix bytes, enriched by registry bytes.

    Exact words are never silently overwritten in either direction.
    A real registry quote enriches an unknown matrix side. An unknown
    registry marker never replaces a real matrix quote. Any real
    disagreement, and unknown registry over real matrix, is a named
    conflict kept visible until a human settles it.
    """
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
        entry = by_id.setdefault(row["id"], {"id": row["id"],
                                             "status": "unproven"})
        for field in ("directive", "exact_peter_words", "date_source",
                      "scope", "superseded_by"):
            if not row.get(field):
                continue
            if field == "exact_peter_words":
                matrix_unknown = _is_unknown_verbatim(entry.get(field))
                registry_unknown = _is_unknown_verbatim(row[field])
                if not matrix_unknown and registry_unknown:
                    registry_conflicts.append({
                        "row_id": row["id"], "field": field,
                        "matrix_value": entry[field],
                        "registry_value": row[field]})
                    continue
                if (not matrix_unknown and not registry_unknown
                        and entry[field] != row[field]):
                    registry_conflicts.append({
                        "row_id": row["id"], "field": field,
                        "matrix_value": entry[field],
                        "registry_value": row[field]})
                    continue
                if not matrix_unknown:
                    continue
            entry[field] = row[field]
    return [by_id[key] for key in sorted(by_id)], registry_conflicts


def pack_sha256(pack):
    """Hash of the pack body, excluding its own hash field.

    This catches a pack edited after build. It is not a signature:
    anyone can recompute it. The gate wiring therefore also supplies
    the expected pack hash from outside agent-writable files, or the
    full independent set: heads, matrix hash, artefact paths,
    recorded owners, coordinator identities, generation state,
    summary hash and matrix metadata. Check and verify-ack refuse
    pack_binding_missing without one shape. That binding is what makes
    the pack trustworthy; the embedded hash alone proves only that
    nobody edited it carelessly.
    """
    body = {k: v for k, v in pack.items() if k != "pack_sha256"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def summary_sha256(text):
    """Hash of the summary text alone, for coordinator binding."""
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def _str_set(value):
    """Set of strings, or None when the shape is malformed. Guards
    set membership against unhashable doctored values."""
    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not hasattr(value, "__iter__"):
        return None
    items = list(value)
    if not all(isinstance(item, str) for item in items):
        return None
    return set(items)


PLACEHOLDER_OWNERS = re.compile(
    r"^(x+|tbd|unknown|none|n/?a|placeholder|unassigned|owner|lane|"
    r"someone|anyone|team|tbc|pending)$", re.IGNORECASE)


def _answerable_owner(owner):
    """An owner who can be held to the deferral after a lane closes.
    Placeholder shapes refuse even when a matrix row or a doctored
    pack records them."""
    if not isinstance(owner, str):
        return False
    text = owner.strip()
    return len(text) >= 3 and not PLACEHOLDER_OWNERS.match(text)


def build_pack(matrix_path, artefact_paths=(), heads=None,
               generation_state=None, summary_text="",
               registry_path=None, recorded_owners=(),
               recorded_coordinators=()):
    """Freeze what a compacted agent must reread before continuing.

    A missing artefact refuses the build. A pack that hashes nothing
    proves nothing, and null matching null in the check was a bypass.
    recorded_owners names owners the coordinator has recorded for
    deferrals, beside each row's own owner. recorded_coordinators
    names coordinator identities allowed to countersign a defer-all
    plan. Both lists ride inside the pack hash, and the wiring
    contract supplies them again independently at check time.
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
    rows, registry_conflicts = _derive_rows(matrix_rows, registry_rows)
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
    pack = {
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
        "recorded_coordinators": sorted(set(recorded_coordinators)),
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
    pack["pack_sha256"] = pack_sha256(pack)
    return pack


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
                if isinstance(r, dict) and isinstance(r.get("id"), str)
                and r.get("status") != "proven"}
    listed = _str_set(pack.get("required_row_ids") or [])
    return computed | (listed or set())



def _check_pack(pack, now=None, max_age_hours=DEFAULT_MAX_PACK_AGE_HOURS,
                expected_heads=None, expected_matrix_sha256=None,
                expected_artefact_paths=None,
                expected_recorded_owners=None,
                expected_coordinator_identities=None,
                expected_pack_sha256=None,
                expected_generation_state=None,
                expected_summary_sha256=None,
                expected_matrix_metadata=None):
    """A stale or doctored pack authorises nothing.

    Returns (findings, derived_rows). Derived rows are re-derived
    from the verified matrix and registry files, never trusted from
    the pack copy, so editing pack rows to proven cannot empty the
    required set while the matrix hash still verifies.
    """
    findings = []
    if not isinstance(pack, dict):
        return [_finding("malformed_pack",
                         "Pack is not an object. Rebuild it.")], None
    now = now or datetime.now(LAGOS)
    if pack.get("schema") != SCHEMA:
        findings.append(_finding(
            "pack_schema",
            "Pack schema is %r, not %s. Rebuild the pack with the "
            "current checker." % (pack.get("schema"), SCHEMA)))
    computed_hash = pack_sha256(pack)
    if not pack.get("pack_sha256"):
        findings.append(_finding(
            "pack_hash_missing",
            "Pack carries no pack hash. Rebuild it; an unbound pack "
            "can be edited field by field."))
    elif pack.get("pack_sha256") != computed_hash:
        findings.append(_finding(
            "pack_hash_mismatch",
            "Pack contents changed after build. The embedded hash "
            "does not match the pack body. Rebuild the pack."))
    independent = {
        "expected heads": expected_heads,
        "expected matrix sha256": expected_matrix_sha256,
        "expected artefact paths": expected_artefact_paths,
        "expected recorded owners": expected_recorded_owners,
        "expected coordinator identities":
            expected_coordinator_identities,
        "expected generation state": expected_generation_state,
        "expected summary sha256": expected_summary_sha256,
        "expected matrix metadata": expected_matrix_metadata,
    }
    missing_binding = [name for name, value in independent.items()
                       if value is None]
    if not expected_pack_sha256 and missing_binding:
        findings.append(_finding(
            "pack_binding_missing",
            "No coordinator binding supplied. Supply the expected "
            "pack hash recorded outside agent-writable files, or "
            "the full independent set; missing: %s. Empty lists "
            "and empty objects count when stated explicitly, "
            "omission does not. Without a binding anyone can edit "
            "and rehash the pack and pass."
            % ", ".join(missing_binding)))
    if expected_generation_state is not None and (
            pack.get("generation_state") != expected_generation_state):
        findings.append(_finding(
            "pack_binding_mismatch",
            "Pack generation state does not match the coordinator-"
            "supplied generation state."))
    summary_obj = pack.get("summary")
    summary_text = summary_obj.get("text", "") \
        if isinstance(summary_obj, dict) else ""
    if expected_summary_sha256 is not None and (
            summary_sha256(summary_text) != expected_summary_sha256):
        findings.append(_finding(
            "pack_binding_mismatch",
            "Pack summary text does not match the coordinator-"
            "supplied summary hash."))
    matrix_obj = pack.get("matrix")
    matrix_meta = {}
    if isinstance(matrix_obj, dict):
        matrix_meta = {key: matrix_obj.get(key) for key in
                       ("generation_checked", "gate_rule",
                        "status_counts")}
    if expected_matrix_metadata is not None and (
            matrix_meta != expected_matrix_metadata):
        findings.append(_finding(
            "pack_binding_mismatch",
            "Pack matrix metadata (generation checked, gate rule, "
            "status counts) does not match the coordinator-supplied "
            "matrix metadata."))
    if expected_pack_sha256 and expected_pack_sha256 != computed_hash:
        findings.append(_finding(
            "pack_hash_mismatch",
            "Pack hash does not match the coordinator-supplied "
            "expected pack hash recorded outside agent-writable "
            "files. This is not the pack the coordinator froze."))
    if expected_recorded_owners is not None and (
            _str_set(pack.get("recorded_owners") or [])
            != _str_set(expected_recorded_owners)):
        findings.append(_finding(
            "pack_binding_mismatch",
            "Pack recorded owners do not match the coordinator-"
            "supplied recorded owners."))
    if expected_coordinator_identities is not None and (
            _str_set(pack.get("recorded_coordinators") or [])
            != _str_set(expected_coordinator_identities)):
        findings.append(_finding(
            "pack_binding_mismatch",
            "Pack recorded coordinators do not match the "
            "coordinator-supplied identities."))
    summary = pack.get("summary")
    if not isinstance(summary, dict) or summary.get("authoritative") is not False:
        findings.append(_finding(
            "summary_basis",
            "Pack summary is not marked non-authoritative. A summary "
            "is an interpretation and cannot authorise continuation."))
    generated = _parse_wat(pack.get("generated_at_wat"))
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
    pack_rows = pack.get("registry_rows")
    if not isinstance(pack_rows, list):
        findings.append(_finding(
            "malformed_pack", "Pack registry_rows is not a list."))
        pack_rows = []
    seen = set()
    for row in pack_rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            findings.append(_finding(
                "malformed_pack",
                "Pack carries a registry row with no usable id."))
            continue
        if row["id"] in seen:
            findings.append(_finding(
                "duplicate_row",
                "Pack carries row %s twice. One row id, one truth."
                % row["id"], row["id"]))
        seen.add(row["id"])
    matrix = pack.get("matrix") if isinstance(pack.get("matrix"), dict) else {}
    matrix_ok = False
    if expected_matrix_sha256 and (
            matrix.get("sha256") != expected_matrix_sha256):
        findings.append(_finding(
            "matrix_stale",
            "Pack matrix hash does not match the expected matrix "
            "hash. The pack judged different bytes."))
    elif matrix.get("path"):
        if not isinstance(matrix["path"], str) or not os.path.isfile(
                matrix["path"]):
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
            matrix_ok = True
    else:
        findings.append(_finding(
            "matrix_stale", "Pack names no matrix file to verify."))
    registry = pack.get("registry")
    registry_ok = True
    if registry:
        if not isinstance(registry, dict) or not isinstance(
                registry.get("path"), str) or not os.path.isfile(
                registry.get("path", "")):
            registry_ok = False
            findings.append(_finding(
                "registry_conflict",
                "Registry file %s in the pack no longer exists. "
                "Rebuild the pack."
                % (registry.get("path") if isinstance(registry, dict)
                   else registry)))
        elif _sha256_file(registry["path"]) != registry.get("sha256"):
            registry_ok = False
            findings.append(_finding(
                "registry_conflict",
                "Registry file %s changed after the pack was built. "
                "Rebuild the pack." % registry["path"]))
    derived_rows = None
    if matrix_ok and registry_ok:
        try:
            _, matrix_rows = _load_rows(matrix["path"])
            _refuse_duplicates(matrix_rows, matrix["path"])
            registry_rows = []
            if registry:
                _, registry_rows = _load_rows(registry["path"])
                _refuse_duplicates(registry_rows, registry["path"])
            derived_rows, derived_conflicts = _derive_rows(
                matrix_rows, registry_rows)
        except (OSError, ValueError) as exc:
            findings.append(_finding(
                "pack_row_mismatch",
                "Matrix or registry rows cannot be re-derived from "
                "the verified files: %s" % exc))
            derived_rows = None
    if derived_rows is not None:
        derived_by_id = {r["id"]: r for r in derived_rows}
        pack_by_id = {r["id"]: r for r in pack_rows
                      if isinstance(r, dict)
                      and isinstance(r.get("id"), str)}
        for row_id in sorted(set(derived_by_id) | set(pack_by_id)):
            derived = derived_by_id.get(row_id)
            packed = pack_by_id.get(row_id)
            if derived is None or packed is None:
                findings.append(_finding(
                    "pack_row_mismatch",
                    "Pack row %s does not match the rows re-derived "
                    "from the verified matrix and registry files."
                    % row_id, row_id))
                continue
            for field in ("directive", "exact_peter_words",
                          "date_source", "status", "owner", "scope",
                          "superseded_by"):
                if packed.get(field, "") != derived.get(field, ""):
                    findings.append(_finding(
                        "pack_row_mismatch",
                        "Pack row %s field %s is %r, but the verified "
                        "matrix and registry files derive %r. The "
                        "pack copy was edited after build."
                        % (row_id, field, packed.get(field, ""),
                           derived.get(field, "")), row_id))
        derived_required = {r["id"] for r in derived_rows
                            if r.get("status") != "proven"}
        if _str_set(pack.get("required_row_ids") or []) \
                != derived_required:
            findings.append(_finding(
                "pack_row_mismatch",
                "Pack required_row_ids do not match the required "
                "set re-derived from verified row status."))
        if (pack.get("registry_conflicts") or []) != derived_conflicts:
            findings.append(_finding(
                "registry_conflict",
                "Pack registry conflicts do not match the conflicts "
                "re-derived from the verified files."))
        for conflict in derived_conflicts:
            findings.append(_finding(
                "registry_conflict",
                "Registry and matrix carry different exact words "
                "for row %s. Settle which record is Peter's words "
                "before continuing; neither overwrites the other "
                "silently." % conflict.get("row_id"),
                conflict.get("row_id")))
    if expected_artefact_paths is not None:
        pack_paths = {a.get("path") for a in pack.get("artefacts") or []
                      if isinstance(a, dict)
                      and isinstance(a.get("path"), str)}
        expected_paths = _str_set(expected_artefact_paths)
        if expected_paths is None:
            findings.append(_finding(
                "pack_binding_mismatch",
                "Coordinator-expected artefact paths are not a "
                "list of path strings."))
            expected_paths = set()
        for path in sorted(expected_paths - pack_paths):
            findings.append(_finding(
                "artefact_missing",
                "Coordinator-expected artefact %s is absent from "
                "the pack. An emptied artefacts list checks nothing."
                % path))
        for path in sorted(pack_paths - expected_paths):
            findings.append(_finding(
                "pack_binding_mismatch",
                "Pack artefact %s was not coordinator-expected."
                % path))
    heads = pack.get("heads") if isinstance(pack.get("heads"), dict) else {}
    if expected_heads is not None and heads != expected_heads:
        findings.append(_finding(
            "head_mismatch",
            "Pack heads %r do not match coordinator-expected heads "
            "%r exactly. The plan would continue from a different "
            "tree." % (heads, expected_heads)))
    return findings, derived_rows



def _check_artefacts(pack, checked, expected_artefact_paths=None):
    """Artefact freshness is byte checking, not string matching.

    The current file is hashed in both check and acknowledgement
    paths. Changed bytes refuse artefact_stale even when the plan
    repeats the pack hash; a gone file refuses artefact_missing.
    """
    findings = []
    if checked is not None and not isinstance(checked, list):
        return [_finding(
            "malformed_plan",
            "Artefact fields checked is not a list of path and "
            "hash records.")]
    checked_by_path = {}
    for entry in checked or []:
        if not isinstance(entry, dict) or not isinstance(
                entry.get("path"), str) or not entry.get("path"):
            findings.append(_finding(
                "malformed_plan",
                "Artefact check entry has no path. Name the file "
                "and hash actually read."))
            continue
        checked_by_path[entry["path"]] = entry.get("sha256")
    pack_artefacts = pack.get("artefacts")
    if not isinstance(pack_artefacts, list):
        findings.append(_finding(
            "malformed_pack", "Pack artefacts is not a list."))
        pack_artefacts = []
    for artefact in pack_artefacts:
        if not isinstance(artefact, dict) or not isinstance(
                artefact.get("path"), str) or not artefact.get("path"):
            findings.append(_finding(
                "malformed_pack",
                "Pack carries an artefact with no path. Rebuild "
                "the pack over named bytes."))
            continue
        path = artefact["path"]
        if not artefact.get("exists") or not artefact.get("sha256"):
            findings.append(_finding(
                "artefact_missing",
                "Artefact %s is missing in the pack, with no hash. "
                "Null matching null proves nothing; rebuild the pack "
                "over bytes that exist." % path))
        elif not os.path.isfile(path):
            findings.append(_finding(
                "artefact_missing",
                "Artefact %s no longer exists on disk. The pack "
                "froze bytes that are gone; rebuild it." % path))
        elif _sha256_file(path) != artefact.get("sha256"):
            findings.append(_finding(
                "artefact_stale",
                "Artefact %s changed on disk after the pack was "
                "built. Current bytes do not match the pack hash, "
                "whatever hash the plan repeats." % path))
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



def _deferral_problems(pack, entry, row, expected_recorded_owners=None):
    """A real deferral names a recorded owner, what it waits on, and
    when it is reviewed. Placeholder owner or reason is a dropped
    directive. Owner shape: the derived row's own owner, or an owner
    the coordinator recorded. When the coordinator supplies recorded
    owners independently, that list rules and the pack copy is only
    compared against it. Reason shape only: a named dependency or
    proof in a phrase. It never proves the dependency is real.
    """
    problems = []
    owner = entry.get("owner") or ""
    if expected_recorded_owners is not None:
        # Coordinator-supplied owners rule alone. A placeholder row
        # owner from the matrix does not join the recorded set.
        recorded = _str_set(expected_recorded_owners) or set()
    else:
        recorded = _str_set(pack.get("recorded_owners") or []) or set()
        if row and _answerable_owner(row.get("owner")):
            recorded.add(row["owner"])
    if not _answerable_owner(owner) or owner not in recorded:
        problems.append("owner %r is not an answerable recorded "
                        "owner; placeholder owners refuse" % (owner,))
    reason = entry.get("reason") or ""
    if (len(str(reason).split()) < 3
            or not DEFERRAL_REASON_WORDS.search(str(reason))):
        problems.append("reason names no dependency, gate, decision "
                        "or proof it waits on")
    review = entry.get("review_point") or entry.get("expiry") or ""
    try:
        review_date = date.fromisoformat(str(review).strip()) \
            if isinstance(review, str) else None
    except ValueError:
        review_date = None
    if review_date is None:
        problems.append("no review point date")
    elif review_date < datetime.now(LAGOS).date():
        problems.append("review point %s is already past" % review)
    return problems


def _item_strings(value):
    """Every string key and value in a plan item, nested. A
    restriction in a title field or in a key such as
    maximum_two_legs_per_league is still a restriction; scanning
    one field only was the bypass. Numeric-only and plain-quantity
    caps carry no restriction word and are S4 structural territory,
    a named limit of this word scan."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and key != "registry_id":
                yield key
            yield from _item_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _item_strings(item)


def check_plan(pack, plan, now=None,
               max_age_hours=DEFAULT_MAX_PACK_AGE_HOURS,
               expected_heads=None, expected_matrix_sha256=None,
               expected_artefact_paths=None,
               expected_recorded_owners=None,
               expected_coordinator_identities=None,
               expected_pack_sha256=None,
               expected_generation_state=None,
               expected_summary_sha256=None,
               expected_matrix_metadata=None):
    """Diff a continuation plan against the pack. Drift fails by name.

    Coordinator binding is mandatory: the expected pack hash
    recorded outside agent-writable files, or the full independent
    set (heads, matrix hash, artefact paths, recorded owners,
    coordinator identities, generation state, summary hash, matrix
    metadata), with empty lists and objects stated explicitly when
    empty. Without one shape the check refuses
    pack_binding_missing, because anyone can edit and rehash a pack.
    Restriction tracing proves a row was named, never that the row
    is relevant; relevance stays human review. Numeric-only and
    plain-quantity caps are S4 structural territory until that
    detector is wired; this word scan does not claim them.
    """
    now = now or datetime.now(LAGOS)
    findings, derived_rows = _check_pack(
        pack, now=now, max_age_hours=max_age_hours,
        expected_heads=expected_heads,
        expected_matrix_sha256=expected_matrix_sha256,
        expected_artefact_paths=expected_artefact_paths,
        expected_recorded_owners=expected_recorded_owners,
        expected_coordinator_identities=expected_coordinator_identities,
        expected_pack_sha256=expected_pack_sha256,
        expected_generation_state=expected_generation_state,
        expected_summary_sha256=expected_summary_sha256,
        expected_matrix_metadata=expected_matrix_metadata)
    if not isinstance(pack, dict):
        return {"ok": False, "findings": findings,
                "checked_at_wat": _now_wat()}
    if not isinstance(plan, dict):
        findings.append(_finding(
            "malformed_plan", "Continuation plan is not an object."))
        return {"ok": False, "findings": findings,
                "checked_at_wat": _now_wat()}
    source_rows = derived_rows
    if source_rows is None:
        source_rows = [r for r in pack.get("registry_rows", [])
                       if isinstance(r, dict)
                       and isinstance(r.get("id"), str)]
    rows_by_id = {}
    for row in source_rows:
        rows_by_id.setdefault(row["id"], row)
    known_ids = set(rows_by_id)
    if plan.get("basis") != "registry":
        findings.append(_finding(
            "summary_basis",
            "Plan basis is %r, not the registry. A summary is an "
            "interpretation and cannot authorise continuation."
            % plan.get("basis")))
    cited_raw = plan.get("cited_row_ids") or []
    if not isinstance(cited_raw, list) or not all(
            isinstance(r, str) for r in cited_raw):
        findings.append(_finding(
            "malformed_plan",
            "Plan cited_row_ids is not a list of row id strings."))
        cited_raw = [r for r in cited_raw if isinstance(r, str)] \
            if isinstance(cited_raw, list) else []
    cited = set(cited_raw)
    for row_id in sorted(cited - known_ids):
        findings.append(_finding(
            "unknown_row",
            "Plan cites row %s, which is not in the registry pack."
            % row_id, row_id))
    deferred = {}
    deferred_raw = plan.get("deferred_rows") or []
    if not isinstance(deferred_raw, list):
        findings.append(_finding(
            "malformed_plan", "Plan deferred_rows is not a list."))
        deferred_raw = []
    for entry in deferred_raw:
        if not isinstance(entry, dict):
            findings.append(_finding(
                "malformed_plan",
                "Deferred row entry %r is not an object naming "
                "row_id, owner, reason and review point." % (entry,)))
            continue
        row_id = entry.get("row_id")
        if not isinstance(row_id, str) or not row_id:
            findings.append(_finding(
                "malformed_plan",
                "Deferred row entry row_id %r is not a row id "
                "string." % (row_id,)))
            continue
        if row_id not in known_ids:
            findings.append(_finding(
                "unknown_row",
                "Plan defers row %s, which is not in the registry pack."
                % row_id, row_id))
            continue
        problems = _deferral_problems(
            pack, entry, rows_by_id[row_id],
            expected_recorded_owners=expected_recorded_owners)
        if problems:
            findings.append(_finding(
                "deferral_incomplete",
                "Row %s deferral is incomplete: %s. A silent or "
                "placeholder deferral is a dropped directive."
                % (row_id, "; ".join(problems)), row_id))
        else:
            deferred[row_id] = entry
    if derived_rows is not None:
        required = {r["id"] for r in derived_rows
                    if r.get("status") != "proven"}
    else:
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
        countersign = plan.get("deferral_countersign")
        if expected_coordinator_identities is not None:
            coordinators = _str_set(
                expected_coordinator_identities) or set()
        else:
            coordinators = _str_set(
                pack.get("recorded_coordinators") or []) or set()
        problems = []
        if not isinstance(countersign, dict):
            problems.append("no countersign object")
            countersign = {}
        if not isinstance(countersign.get("by"), str) or \
                countersign.get("by") not in coordinators:
            problems.append(
                "countersign identity %r is not a recorded "
                "coordinator identity" % countersign.get("by"))
        signed_at = _parse_wat(countersign.get("at_wat"))
        if signed_at is None:
            problems.append("countersign carries no readable "
                            "Nigerian time")
        elif signed_at > now + timedelta(minutes=5):
            problems.append("countersign time is in the future")
        generated = _parse_wat(pack.get("generated_at_wat"))
        if signed_at is not None and generated is not None \
                and signed_at < generated:
            problems.append("countersign time is before the pack "
                            "was generated")
        if problems:
            findings.append(_finding(
                "deferral_countersign_missing",
                "Every required row is deferred and none is cited. "
                "That shape needs a recorded coordinator countersign: "
                "%s. Or the plan cites and works a row instead of "
                "parking the whole registry." % "; ".join(problems)))
    items_raw = plan.get("items") or []
    if not isinstance(items_raw, list):
        findings.append(_finding(
            "malformed_plan", "Plan items is not a list."))
        items_raw = []
    for item in items_raw:
        if not isinstance(item, dict):
            findings.append(_finding(
                "malformed_plan",
                "Plan item %r is not an object." % (item,)))
            continue
        registry_id = item.get("registry_id")
        text = " ".join(_item_strings(item))
        scan_text = re.sub(r"[_\-]+", " ", text)
        if registry_id is not None and not isinstance(registry_id, str):
            findings.append(_finding(
                "malformed_plan",
                "Plan item registry_id %r is not a row id string."
                % (registry_id,)))
        elif registry_id and registry_id not in known_ids:
            findings.append(_finding(
                "unknown_row",
                "Plan item traces to row %s, which is not in the "
                "registry pack: %s" % (registry_id, text), registry_id))
        elif not registry_id and (
                item.get("kind") == "rule"
                or RESTRICTION_WORDS.search(scan_text)):
            # Invented rules arrive as task steps and title fields,
            # not only as rules. Every string value is scanned. The
            # escape is tracing the item to a registry row, never a
            # waiver flag: a waiver field is ignored by design.
            # Tracing proves a row was named, not that it is
            # relevant; relevance stays human review.
            findings.append(_finding(
                "orphan_rule",
                "Plan states a restriction with no registry row "
                "behind it: %s An untraced restriction is an "
                "invented rule until Peter approves it by name. "
                "Trace it to a registry row to pass; there is no "
                "waiver." % text))
    findings.extend(_check_artefacts(
        pack, plan.get("artefact_fields_checked"),
        expected_artefact_paths=expected_artefact_paths))
    return {"ok": not findings, "findings": findings,
            "checked_at_wat": _now_wat()}


def make_acknowledgement(pack, agent):
    """The record an agent writes after rereading the pack."""
    if not isinstance(pack, dict):
        raise ValueError(
            "malformed_pack acknowledgement needs a pack object")
    if not isinstance(agent, str) or not agent.strip():
        raise ValueError(
            "malformed_plan acknowledgement needs an agent identity")
    artefacts = pack.get("artefacts") or []
    if not isinstance(artefacts, list) or not all(
            isinstance(a, dict) and isinstance(a.get("path"), str)
            for a in artefacts):
        raise ValueError(
            "malformed_pack pack artefacts are not path records")
    rows = pack.get("registry_rows") or []
    if not isinstance(rows, list) or not all(
            isinstance(r, dict) and isinstance(r.get("id"), str)
            for r in rows):
        raise ValueError(
            "malformed_pack pack registry rows carry no usable id")
    matrix = pack.get("matrix") if isinstance(pack.get("matrix"), dict) \
        else {}
    return {
        "schema": "context-rehydration-ack-v1",
        "agent": agent,
        "acknowledged_at_wat": _now_wat(),
        "pack_generated_at_wat": pack.get("generated_at_wat"),
        "matrix_sha256": matrix.get("sha256"),
        "row_ids_read": [r["id"] for r in rows],
        "required_row_ids": sorted(_required_ids(pack)),
        "artefact_fields_checked": [
            {"path": a["path"], "sha256": a.get("sha256")}
            for a in artefacts],
        "heads": pack.get("heads", {}),
        "generation_state": pack.get("generation_state", {}),
        "summary_authoritative": False,
    }



def verify_acknowledgement(pack, ack, now=None,
                           max_age_hours=DEFAULT_MAX_PACK_AGE_HOURS,
                           expected_heads=None,
                           expected_matrix_sha256=None,
                           expected_artefact_paths=None,
                           expected_recorded_owners=None,
                           expected_coordinator_identities=None,
                           expected_pack_sha256=None,
                           expected_agent=None,
                           expected_generation_state=None,
                           expected_summary_sha256=None,
                           expected_matrix_metadata=None):
    """Verify the acknowledgement against the pack, field by field.

    Coordinator binding is mandatory, same two shapes as check_plan,
    and expected_agent is required: the dispatched lane identity.
    Limit, stated plainly: an acknowledgement proves the agent
    copied the pack fields, not that it read or understood the rows.
    The drift check on the continuation plan is the real control.
    """
    now = now or datetime.now(LAGOS)
    findings, derived_rows = _check_pack(
        pack, now=now, max_age_hours=max_age_hours,
        expected_heads=expected_heads,
        expected_matrix_sha256=expected_matrix_sha256,
        expected_artefact_paths=expected_artefact_paths,
        expected_recorded_owners=expected_recorded_owners,
        expected_coordinator_identities=expected_coordinator_identities,
        expected_pack_sha256=expected_pack_sha256,
        expected_generation_state=expected_generation_state,
        expected_summary_sha256=expected_summary_sha256,
        expected_matrix_metadata=expected_matrix_metadata)
    if not isinstance(pack, dict):
        return {"ok": False, "findings": findings,
                "checked_at_wat": _now_wat()}
    if not isinstance(ack, dict):
        findings.append(_finding(
            "malformed_plan", "Acknowledgement is not an object."))
        return {"ok": False, "findings": findings,
                "checked_at_wat": _now_wat()}
    if ack.get("summary_authoritative") is not False:
        findings.append(_finding(
            "summary_basis",
            "Acknowledgement does not mark the summary "
            "non-authoritative."))
    pack_matrix = pack.get("matrix") \
        if isinstance(pack.get("matrix"), dict) else {}
    if ack.get("matrix_sha256") != pack_matrix.get("sha256"):
        findings.append(_finding(
            "artefact_stale",
            "Acknowledgement read a different matrix than the pack."))
    if derived_rows is not None:
        required = {r["id"] for r in derived_rows
                    if r.get("status") != "proven"}
    else:
        required = _required_ids(pack)
    read_raw = ack.get("row_ids_read") or []
    if not isinstance(read_raw, list):
        findings.append(_finding(
            "malformed_plan",
            "Acknowledgement row_ids_read is not a list."))
        read_raw = []
    read = {r for r in read_raw if isinstance(r, str)}
    for row_id in sorted(required):
        if row_id not in read:
            findings.append(_finding(
                "missing_row",
                "Acknowledgement never read required row %s." % row_id,
                row_id))
    if not isinstance(expected_agent, str) or not expected_agent.strip():
        findings.append(_finding(
            "ack_incomplete",
            "No expected_agent supplied. Verify-ack requires the "
            "dispatched lane identity; any name alone is shape only."))
    if not ack.get("agent"):
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement names no agent. An unsigned record "
            "binds nobody."))
    elif expected_agent and ack.get("agent") != expected_agent:
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement agent %r is not the dispatched lane "
            "identity %r." % (ack.get("agent"), expected_agent)))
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
    elif acked > now + timedelta(minutes=5):
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement time is in the future. Nobody "
            "acknowledges a pack tomorrow."))
    elif generated is not None and acked < generated:
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement time is before the pack was generated. "
            "Nobody reads a pack before it exists."))
    findings.extend(_check_artefacts(
        pack, ack.get("artefact_fields_checked"),
        expected_artefact_paths=expected_artefact_paths))
    return {"ok": not findings, "findings": findings,
            "checked_at_wat": _now_wat()}


def _add_binding_args(cmd):
    """Coordinator binding arguments. One shape is required at check
    time: --expected-pack-sha256, or the full independent set.
    Repeatable flags default to None so omission is distinguishable
    from an explicit empty set, which --expected-binding-json states
    with empty lists and objects."""
    cmd.add_argument("--expected-head", action="append", default=None,
                     help="name=hash, repeatable")
    cmd.add_argument("--expected-matrix-sha256")
    cmd.add_argument("--expected-artefact", action="append",
                     default=None,
                     help="coordinator-expected artefact path, "
                          "repeatable")
    cmd.add_argument("--expected-recorded-owner", action="append",
                     default=None)
    cmd.add_argument("--expected-coordinator", action="append",
                     default=None)
    cmd.add_argument("--expected-pack-sha256",
                     help="pack hash recorded outside "
                          "agent-writable files")
    cmd.add_argument("--expected-binding-json",
                     help="full independent binding as JSON with keys "
                          "heads, matrix_sha256, artefact_paths, "
                          "recorded_owners, coordinator_identities, "
                          "generation_state, summary_sha256, "
                          "matrix_metadata; empty lists and objects "
                          "are explicit stated values")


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
    pack_cmd.add_argument("--recorded-coordinator", action="append",
                          default=[],
                          help="coordinator identity allowed to "
                               "countersign a defer-all plan")
    pack_cmd.add_argument("--out", required=True)
    check_cmd = sub.add_parser("check", help="drift-check a plan")
    check_cmd.add_argument("--pack", required=True)
    check_cmd.add_argument("--plan", required=True)
    check_cmd.add_argument("--max-age-hours", type=float,
                           default=DEFAULT_MAX_PACK_AGE_HOURS)
    _add_binding_args(check_cmd)
    ack_cmd = sub.add_parser("ack", help="write an acknowledgement")
    ack_cmd.add_argument("--pack", required=True)
    ack_cmd.add_argument("--agent", required=True)
    ack_cmd.add_argument("--out", required=True)
    verify_cmd = sub.add_parser("verify-ack")
    verify_cmd.add_argument("--pack", required=True)
    verify_cmd.add_argument("--ack", required=True)
    verify_cmd.add_argument("--max-age-hours", type=float,
                            default=DEFAULT_MAX_PACK_AGE_HOURS)
    _add_binding_args(verify_cmd)
    verify_cmd.add_argument("--expected-agent", required=True,
                            help="dispatched lane identity, required")
    args = parser.parse_args(argv)

    try:
        return _run(args)
    except (OSError, ValueError, TypeError, AttributeError,
            KeyError) as exc:
        print(json.dumps({"ok": False, "findings": [
            {"code": "malformed_input", "message": str(exc)}]},
            indent=2))
        return 2


def _run(args):
    if args.command == "pack":
        heads = dict(pair.split("=", 1) for pair in args.head)
        summary = ""
        if args.summary_file:
            with open(args.summary_file) as fh:
                summary = fh.read()
        pack = build_pack(args.matrix, args.artefact, heads,
                          json.loads(args.generation_json), summary,
                          args.registry,
                          recorded_owners=args.recorded_owner,
                          recorded_coordinators=args.recorded_coordinator)
        with open(args.out, "w") as fh:
            json.dump(pack, fh, indent=2)
        print("pack written: %s rows, %s required, summary "
              "non-authoritative, pack_sha256 %s"
              % (len(pack["registry_rows"]),
                 len(pack["required_row_ids"]), pack["pack_sha256"]))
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
    binding = {}
    if args.expected_binding_json:
        binding = json.loads(args.expected_binding_json)
        if not isinstance(binding, dict):
            raise ValueError(
                "malformed_input --expected-binding-json is not an "
                "object")
    expected_heads = None
    if args.expected_head is not None:
        expected_heads = dict(pair.split("=", 1)
                              for pair in args.expected_head)
    elif "heads" in binding:
        expected_heads = binding["heads"]
    checker = check_plan if args.command == "check" \
        else verify_acknowledgement
    kwargs = dict(
        max_age_hours=args.max_age_hours,
        expected_heads=expected_heads,
        expected_matrix_sha256=(args.expected_matrix_sha256
                                if args.expected_matrix_sha256
                                is not None
                                else binding.get("matrix_sha256")),
        expected_artefact_paths=(args.expected_artefact
                                 if args.expected_artefact is not None
                                 else binding.get("artefact_paths")),
        expected_recorded_owners=(
            args.expected_recorded_owner
            if args.expected_recorded_owner is not None
            else binding.get("recorded_owners")),
        expected_coordinator_identities=(
            args.expected_coordinator
            if args.expected_coordinator is not None
            else binding.get("coordinator_identities")),
        expected_pack_sha256=args.expected_pack_sha256,
        expected_generation_state=binding.get("generation_state"),
        expected_summary_sha256=binding.get("summary_sha256"),
        expected_matrix_metadata=binding.get("matrix_metadata"))
    if args.command == "verify-ack":
        kwargs["expected_agent"] = args.expected_agent
    result = checker(pack, payload, **kwargs)
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
