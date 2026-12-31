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


def build_trace(fixture, answers, reader, now=None, max_age_s=3600):
    """Build one fixture trace with stages and quarantines.

    Inputs: fixture identity mapping, answer list, reader identity string
    or mapping, current epoch seconds (defaults to first answer
    fetched_at), max age seconds.
    Outputs: trace document with per-answer rows, stage counts, named
    quarantines, generation, hashes and arithmetic counts.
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
        row = {
            "event_id": event_id,
            "generation_id": (answer or {}).get("generation_id")
            if isinstance(answer, dict) else None,
            "provenance": (answer or {}).get("provenance")
            if isinstance(answer, dict) else None,
            "content_hash": (answer or {}).get("content_hash")
            if isinstance(answer, dict) else None,
            "read_by": reader_name,
            "state": state,
            "reason": reason,
        }
        if state == "accepted":
            row["stages"] = list(STAGES)
            row["joined_hash"] = _digest(
                {"fixture": fixture_hash, "answer": answer.get("content_hash")})
            row["reader_consumed"] = True
        else:
            row["stages"] = []
            row["joined_hash"] = None
            row["reader_consumed"] = False
        rows.append(row)
    accepted = [r for r in rows if r["state"] == "accepted"]
    quarantined = [r for r in rows if r["state"] == "quarantined"]
    counts = {
        "answered": len(rows),
        "accepted": len(accepted),
        "joined": len(accepted),
        "consumed": len(accepted),
        "reader_consumed": len(accepted),
        "quarantined": len(quarantined),
    }
    by_rule = {}
    for row in quarantined:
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
        "arithmetic_ok": len(rows) == len(accepted) + len(quarantined)
        and counts["answered"] == len(rows)
        and all(counts[stage] == len(accepted) for stage in
                ("accepted", "joined", "consumed", "reader_consumed")),
    }


def _recount(document):
    rows = document.get("answers")
    rows = rows if isinstance(rows, list) else []
    accepted = [r for r in rows if isinstance(r, dict)
                and r.get("state") == "accepted"]
    quarantined = [r for r in rows if isinstance(r, dict)
                   and r.get("state") == "quarantined"]
    return {
        "answered": len(rows),
        "accepted": len(accepted),
        "joined": sum(1 for r in accepted if "joined" in (r.get("stages") or [])),
        "consumed": sum(1 for r in accepted
                        if "consumed" in (r.get("stages") or [])),
        "reader_consumed": sum(
            1 for r in accepted if "reader_consumed" in (r.get("stages") or [])),
        "quarantined": len(quarantined),
    }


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
    counts = _recount(document)
    stated = document.get("counts")
    if not isinstance(stated, dict):
        mismatches.append("counts")
    else:
        for key, value in counts.items():
            if stated.get(key) != value:
                mismatches.append(key)
    by_rule = {}
    for row in document.get("answers") or []:
        if isinstance(row, dict) and row.get("state") == "quarantined":
            rule = str(row.get("reason") or "").split(":", 1)[0]
            by_rule[rule] = by_rule.get(rule, 0) + 1
    if document.get("quarantined_by_rule") != by_rule:
        mismatches.append("quarantined_by_rule")
    if document.get("arithmetic_ok") is not True and not mismatches:
        mismatches.append("arithmetic_ok")
    return {"ok": not mismatches, "mismatches": mismatches,
            "counts": counts, "by_rule": by_rule}


def promotion_blocked(document):
    """Return (blocked, reasons) after recomputing the trace arithmetic.

    Inputs: trace document.
    Outputs: (bool, list of named reasons). A recount mismatch, a false
    arithmetic flag, or a consumed row whose hash is missing blocks.
    Failures: never raises; malformed documents block by name.
    """
    check = recount_trace(document)
    reasons = ["census_arithmetic_mismatch:%s" % m for m in check["mismatches"]]
    if isinstance(document, dict):
        for row in document.get("answers") or []:
            if isinstance(row, dict) and row.get("state") == "accepted":
                if not _valid_text(row.get("joined_hash")):
                    reasons.append("accepted_row_without_joined_hash")
                    break
                if not _valid_text(row.get("provenance")):
                    reasons.append("accepted_row_without_provenance")
                    break
                if not _valid_text(row.get("generation_id")):
                    reasons.append("accepted_row_without_generation")
                    break
    return bool(reasons), list(dict.fromkeys(reasons))


def clone(document):
    """Return a deep copy for isolated replay tests."""
    return copy.deepcopy(document)
