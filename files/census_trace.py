"""Fixture-level census trace with negative controls (E1).

Purpose: one fixture moves answered -> accepted -> joined -> consumed ->
reader consumed with provenance, generation and hash recorded at every
stage. Invented, stale, conflicting and expired answers are quarantined
by named rule and never consumed. Census arithmetic is recounted by a
second reader, and a mismatch blocks promotion.

Public API:
  build_trace(fixture, answers, reader, now=None,
              max_age_s=3600) -> trace document.
  recount_trace(document) -> {"ok", "mismatches", "counts"}.
  promotion_blocked(document) -> (bool, reasons).

Failures: never raises on malformed inputs; malformed answers become
named quarantines rather than consumed rows.
"""
import copy
import hashlib
import json

SCHEMA = "all-issues-census-trace-v1"
STAGES = ("answered", "accepted", "joined", "consumed", "reader_consumed")


def _digest(value):
    """Return stable sha256 hex for a JSON-able value."""
    try:
        blob = json.dumps(value, sort_keys=True, separators=(",", ":"),
                          default=str)
    except (TypeError, ValueError):
        blob = repr(value)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _valid_text(value):
    return isinstance(value, str) and bool(value.strip())


def classify_answer(answer, now, max_age_s):
    """Classify one raw answer into accepted or named quarantine.

    Inputs: answer mapping, current epoch seconds, maximum age seconds.
    Outputs: (state, reason) where state is "accepted" or "quarantined".
    Failures: never raises; malformed rows quarantine as invented.
    """
    if not isinstance(answer, dict):
        return "quarantined", "invented: answer is not a mapping"
    needed = ("value", "provenance", "generation_id", "content_hash",
              "fetched_at")
    for key in needed:
        if key not in answer or answer.get(key) in (None, ""):
            return "quarantined", "invented: missing %s" % key
    if not _valid_text(answer.get("provenance")):
        return "quarantined", "invented: provenance is not text"
    content_hash = answer.get("content_hash")
    if not _valid_text(content_hash):
        return "quarantined", "invented: content hash is not text"
    if answer.get("computed_hash") is not None and \
            answer.get("computed_hash") != content_hash:
        return "quarantined", "invented: hash does not match content"
    if answer.get("conflict") is True or answer.get("conflicts_with"):
        return "quarantined", "conflicting: answer conflicts with another source"
    fetched = answer.get("fetched_at")
    if isinstance(fetched, bool) or not isinstance(fetched, (int, float)):
        return "quarantined", "invented: fetched_at is not epoch seconds"
    age = now - fetched
    if age < 0:
        return "quarantined", "stale: fetched_at is in the future"
    if age > max_age_s:
        return "quarantined", "expired: answer older than %ss" % max_age_s
    if answer.get("expected_generation") is not None and \
            answer.get("expected_generation") != answer.get("generation_id"):
        return "quarantined", "stale: generation does not match"
    return "accepted", "named provenance accepted"


def _join_evidence(answer, fixture_event):
    """Return recorded join evidence or None when absent or wrong fixture."""
    evidence = answer.get("join_evidence")
    if not isinstance(evidence, dict) or not evidence:
        return None
    event = evidence.get("event_id") or evidence.get("fixture_event_id")
    if not _valid_text(event):
        return None
    if fixture_event and str(event) != str(fixture_event):
        return None
    if not any(evidence.get(key) not in (None, "")
               for key in ("fixture_hash", "joined_at", "joined_by",
                           "rule")):
        return None
    return dict(evidence)


def _consumption_evidence(answer):
    """Return recorded consumption evidence or None when absent."""
    evidence = answer.get("consumption_evidence")
    if isinstance(evidence, dict) and evidence:
        consumer = evidence.get("consumer") or evidence.get("consumed_by")
        if not _valid_text(consumer):
            return None
        if evidence.get("at") in (None, "") and \
                not _valid_text(evidence.get("output_hash")):
            return None
        return dict(evidence)
    if answer.get("consumed") is True:
        consumer = answer.get("consumed_by")
        at = answer.get("consumed_at")
        if _valid_text(consumer) and at not in (None, ""):
            return {"consumer": consumer, "at": at,
                    "output_hash": answer.get("output_hash")}
    return None


def _read_evidence(answer, reader_name):
    """Return recorded reader evidence matching the named reader."""
    if not _valid_text(reader_name):
        return None
    evidence = answer.get("read_evidence")
    if not isinstance(evidence, dict) or not evidence:
        evidence = answer.get("reader_read")
    if isinstance(evidence, dict) and evidence:
        who = evidence.get("reader") or evidence.get("read_by")
        if who != reader_name:
            return None
        if evidence.get("at") in (None, ""):
            return None
        return dict(evidence)
    if answer.get("read_by") == reader_name and \
            answer.get("read_at") not in (None, ""):
        return {"reader": reader_name, "at": answer.get("read_at")}
    return None


def build_trace(fixture, answers, reader, now=None, max_age_s=3600):
    """Build one fixture trace with stages and quarantines.

    Inputs: fixture identity mapping, answer list, reader identity string
    or mapping, current epoch seconds (defaults to first answer
    fetched_at), max age seconds. Outputs: trace document with per-answer
    rows, stage counts, named quarantines, generation, hashes and
    arithmetic counts. Stages advance only on recorded join, consumption
    and reader evidence; reader identity is required for reader_consumed.
    Failures: never raises; missing inputs yield named quarantine rows.
    """
    now = float(now) if isinstance(now, (int, float)) and \
        not isinstance(now, bool) else 0.0
    fixture = fixture if isinstance(fixture, dict) else {}
    event_id = fixture.get("event_id") or fixture.get("eventId")
    generation_id = fixture.get("generation_id")
    fixture_hash = fixture.get("fixture_hash") or _digest(fixture)
    reader_name = reader.get("name") if isinstance(reader, dict) \
        else reader if _valid_text(reader) else None
    rows = []
    for answer in answers if isinstance(answers, list) else []:
        state, reason = classify_answer(answer, now, max_age_s)
        answer_dict = answer if isinstance(answer, dict) else {}
        row = {
            "event_id": event_id,
            "generation_id": answer_dict.get("generation_id"),
            "provenance": answer_dict.get("provenance"),
            "content_hash": answer_dict.get("content_hash"),
            "read_by": None,
            "state": state,
            "reason": reason,
            "stages": [],
            "joined_hash": None,
            "join_evidence": None,
            "consumed_evidence": None,
            "read_evidence": None,
            "reader_consumed": False,
        }
        if state == "accepted":
            stages = ["answered", "accepted"]
            join = _join_evidence(answer_dict, event_id)
            if join is not None:
                stages.append("joined")
                row["join_evidence"] = join
                row["joined_hash"] = _digest({
                    "fixture": fixture_hash,
                    "answer": answer_dict.get("content_hash"),
                    "join": join,
                })
                consumption = _consumption_evidence(answer_dict)
                if consumption is not None:
                    stages.append("consumed")
                    row["consumed_evidence"] = consumption
                    read = _read_evidence(answer_dict, reader_name)
                    if read is not None:
                        stages.append("reader_consumed")
                        row["read_evidence"] = read
                        row["read_by"] = reader_name
                        row["reader_consumed"] = True
            row["stages"] = stages
        rows.append(row)
    counts = _recount_rows(rows)
    by_rule = {}
    for row in rows:
        if row["state"] == "quarantined":
            rule = str(row["reason"]).split(":", 1)[0]
            by_rule[rule] = by_rule.get(rule, 0) + 1
    return {
        "schema": SCHEMA,
        "fixture": {
            "event_id": event_id,
            "generation_id": generation_id,
            "fixture_hash": fixture_hash,
        },
        "reader": reader_name,
        "answers": rows,
        "counts": counts,
        "quarantined_by_rule": by_rule,
        "arithmetic_ok": _arithmetic_ok(rows, counts),
    }


STAGE_PREFIX = ("answered", "accepted", "joined", "consumed",
                "reader_consumed")


def _recount_rows(rows):
    accepted = [r for r in rows if isinstance(r, dict)
                and r.get("state") == "accepted"]
    quarantined = [r for r in rows if isinstance(r, dict)
                   and r.get("state") == "quarantined"]

    def has_stage(row, stage):
        stages = row.get("stages")
        return isinstance(stages, list) and stage in stages

    consumed = sum(1 for r in accepted if has_stage(r, "consumed"))
    return {
        "answered": len(rows),
        "accepted": len(accepted),
        "joined": sum(1 for r in accepted if has_stage(r, "joined")),
        "consumed": consumed,
        "reader_consumed": sum(
            1 for r in accepted if has_stage(r, "reader_consumed")),
        "quarantined": len(quarantined),
        "pending": max(0, len(accepted) - consumed),
    }


def _row_stage_faults(row, document_reader):
    """Name every stage or evidence fault in one row."""
    faults = []
    stages = row.get("stages")
    if not isinstance(stages, list):
        return ["stages"]
    if row.get("state") == "quarantined":
        if stages:
            faults.append("quarantined_row_has_stages")
        return faults
    if row.get("state") != "accepted":
        return faults
    if stages[:2] != ["answered", "accepted"] or \
            stages != list(STAGE_PREFIX[:len(stages)]) or len(stages) < 2:
        faults.append("stages_out_of_order")
        return faults
    if "joined" in stages:
        if not _valid_text(row.get("joined_hash")):
            faults.append("joined_row_without_hash")
        if not isinstance(row.get("join_evidence"), dict) or \
                not row.get("join_evidence"):
            faults.append("joined_row_without_evidence")
    if "consumed" in stages:
        if not isinstance(row.get("consumed_evidence"), dict) or \
                not row.get("consumed_evidence"):
            faults.append("consumed_row_without_evidence")
    if "reader_consumed" in stages:
        if not _valid_text(document_reader) or \
                row.get("read_by") != document_reader:
            faults.append("reader_identity_required")
        if not isinstance(row.get("read_evidence"), dict) or \
                not row.get("read_evidence") or \
                row.get("reader_consumed") is not True:
            faults.append("reader_row_without_evidence")
    return faults


def _arithmetic_ok(rows, counts):
    stage_keys = ("accepted", "joined", "consumed", "reader_consumed")
    if not isinstance(counts, dict):
        return False
    try:
        values = [counts[key] for key in stage_keys]
    except KeyError:
        return False
    if any(not isinstance(v, int) or isinstance(v, bool) or v < 0
           for v in values):
        return False
    monotonic = all(values[i] >= values[i + 1]
                    for i in range(len(values) - 1))
    return bool(
        counts.get("answered") == len(rows)
        and counts.get("answered") ==
        counts.get("accepted", -1) + counts.get("quarantined", -1)
        and monotonic
        and counts.get("pending") ==
        max(0, counts.get("accepted", 0) - counts.get("consumed", 0))
    )


def _recount(document):
    rows = document.get("answers")
    rows = rows if isinstance(rows, list) else []
    return _recount_rows(rows)


def recount_trace(document):
    """Second reader recount of stage counts from per-answer rows only.

    Inputs: trace document mapping.
    Outputs: {"ok", "mismatches", "counts", "by_rule"}.
    Failures: never raises; malformed documents report mismatches.
    """
    if not isinstance(document, dict):
        return {"ok": False, "mismatches": ["not_a_mapping"],
                "counts": {}, "by_rule": {}}
    mismatches = []
    if document.get("schema") != SCHEMA:
        mismatches.append("schema")
    rows = document.get("answers")
    rows = rows if isinstance(rows, list) else []
    counts = _recount_rows(rows)
    stated = document.get("counts")
    if not isinstance(stated, dict):
        mismatches.append("counts")
    else:
        for key, value in counts.items():
            if stated.get(key) != value:
                mismatches.append(key)
    by_rule = {}
    for row in rows:
        if isinstance(row, dict) and row.get("state") == "quarantined":
            rule = str(row.get("reason") or "").split(":", 1)[0]
            by_rule[rule] = by_rule.get(rule, 0) + 1
    if document.get("quarantined_by_rule") != by_rule:
        mismatches.append("quarantined_by_rule")
    document_reader = document.get("reader")
    for row in rows:
        if isinstance(row, dict):
            mismatches.extend(_row_stage_faults(row, document_reader))
    if document.get("arithmetic_ok") is not True or \
            not _arithmetic_ok(rows, counts):
        mismatches.append("arithmetic_ok")
    mismatches = list(dict.fromkeys(mismatches))
    return {"ok": not mismatches, "mismatches": mismatches,
            "counts": counts, "by_rule": by_rule}


def promotion_blocked(document):
    """Return (blocked, reasons) after recomputing the trace arithmetic.

    Inputs: trace document. Outputs: (bool, list of named reasons). A
    recount mismatch, advanced stage without recorded evidence, pending
    stage, or missing provenance blocks by name. Failures: never raises;
    malformed documents block by name.
    """
    check = recount_trace(document)
    reasons = ["census_arithmetic_mismatch:%s" % m for m in check["mismatches"]]
    if isinstance(document, dict):
        for row in document.get("answers") or []:
            if isinstance(row, dict) and row.get("state") == "accepted":
                if not _valid_text(row.get("joined_hash")) and \
                        "joined" in (row.get("stages") or []):
                    reasons.append("accepted_row_without_joined_hash")
                if not _valid_text(row.get("provenance")):
                    reasons.append("accepted_row_without_provenance")
                if not _valid_text(row.get("generation_id")):
                    reasons.append("accepted_row_without_generation")
        counts = check.get("counts") or {}
        accepted = counts.get("accepted", 0)
        joined = counts.get("joined", 0)
        consumed = counts.get("consumed", 0)
        reader = counts.get("reader_consumed", 0)
        if joined < accepted:
            reasons.append("pending_unjoined_rows")
        if consumed < joined:
            reasons.append("pending_unconsumed_rows")
        if reader < consumed:
            reasons.append("reader_consumed_missing")
    return bool(reasons), list(dict.fromkeys(reasons))


def clone(document):
    """Return a deep copy for isolated replay tests."""
    return copy.deepcopy(document)
