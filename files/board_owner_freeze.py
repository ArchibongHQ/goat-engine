"""Board owner freeze call: assemble and freeze the receipt.

Purpose: the frozen receipt seam in frozen_booking_receipt.py needs
owner claim, created time, 63 emit rows, reload calls, signed final
coverage, Arbiter record, enrichment census, early carried codes and
the superseded withheld generation. No production caller supplied
them, so delivery refused an absent receipt forever. This module is
the board owner call: after codes and the final report exist in the
run folder and before any send, it reads those artefacts from the
run folder text path, refuses by name on any absence or generation
mismatch, and calls freeze_board_receipt exactly once. It never
mints, reloads, sends or invents a row, code or count.
"""
import json
import os
import re
import stat
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone

import frozen_booking_receipt

LAGOS = timezone(timedelta(hours=1))
MAX_ARTEFACT_BYTES = 64 * 1024 * 1024


def _refuse(message):
    raise frozen_booking_receipt.ReceiptRefused(message)


def _strict_object(pairs):
    doc = {}
    for key, value in pairs:
        if key in doc:
            raise ValueError("duplicate key")
        doc[key] = value
    return doc


def _load(run_dir, filename, label):
    """Load one run folder JSON object or refuse by name."""
    if "\x00" in str(run_dir):
        _refuse("run folder malformed; freeze refused")
    if os.path.islink(str(run_dir)):
        _refuse("run folder is a symlink; freeze refused")
    path = os.path.join(str(run_dir), filename)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW
                     | os.O_NONBLOCK)
    except OSError:
        _refuse("%s artefact absent in run folder; freeze refused"
                % label)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) \
                or info.st_size > MAX_ARTEFACT_BYTES:
            _refuse("%s artefact malformed; freeze refused" % label)
        chunks, total = [], 0
        while True:
            chunk = os.read(fd, 1048576)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_ARTEFACT_BYTES:
                _refuse("%s artefact oversized; freeze refused"
                        % label)
            chunks.append(chunk)
    except frozen_booking_receipt.ReceiptRefused:
        raise
    except OSError:
        _refuse("%s artefact unreadable; freeze refused" % label)
    finally:
        os.close(fd)
    try:
        doc = json.loads(b"".join(chunks).decode("utf-8"),
                         object_pairs_hook=_strict_object)
    except (UnicodeDecodeError, ValueError, RecursionError):
        _refuse("%s artefact unreadable; freeze refused" % label)
    if not isinstance(doc, dict):
        _refuse("%s artefact malformed; freeze refused" % label)
    return doc


def _generation(doc, generation_id, label):
    if doc.get("generation_id") != generation_id:
        _refuse("%s generation mismatch; freeze refused" % label)


def _rows(run_dir, generation_id):
    doc = _load(run_dir, "codes.json", "codes")
    _generation(doc, generation_id, "codes")
    rows = doc.get("rows")
    if not isinstance(rows, list) or len(rows) != 63:
        _refuse("codes emit is not exactly 63 rows; freeze refused")
    if not all(isinstance(row, dict) for row in rows):
        _refuse("codes emit row malformed; freeze refused")
    # Featured and core rows lawfully share source keys under
    # distinct row identities, so identity is section, slot and
    # source key together, never the source key alone.
    keys = [(row.get("section"), row.get("slot"),
             row.get("source_key")) for row in rows]
    if not all(isinstance(k[2], str) for k in keys) \
            or len(set(keys)) != 63:
        _refuse("codes emit row identity duplicated; "
                "freeze refused")
    identity = json.dumps(
        [{k: row.get(k) for k in
          ("source_key", "display_name", "reason")}
         for row in rows], ensure_ascii=False)
    if any(ord(ch) > 127 for ch in identity):
        _refuse("codes emit identity non-ascii; freeze refused")
    folded = re.sub(r"[^a-z]", "", unicodedata.normalize(
        "NFKD", json.dumps(rows, ensure_ascii=False).lower()).encode(
            "ascii", "ignore").decode())
    if "feelinglucky" in folded:
        _refuse("Feeling Lucky is never a board row; "
                "freeze refused")
    return [dict(row) for row in rows]


def _arbiter_and_coverage(run_dir, generation_id):
    doc = _load(run_dir, "arbiter_record.json", "Arbiter record")
    _generation(doc, generation_id, "Arbiter record")
    gate = doc.get("judge_gate")
    summary = doc.get("summary")
    if not isinstance(gate, dict) or not isinstance(summary, dict):
        _refuse("Arbiter authority record malformed; freeze refused")
    arbiter = {
        "degraded": gate.get("degraded"),
        "decided": gate.get("distinct_decided_fixtures"),
        "routed": summary.get("judge_routed"),
        "degraded_count": summary.get("deterministic_fallbacks"),
        "judge_claim_allowed": gate.get("judge_claim_allowed"),
        "label": gate.get("degraded_label")
        or gate.get("label")
        or ("degraded deterministic Arbiter, no judge claim"
            if gate.get("degraded") else "Arbiter judge decided"),
    }
    census = doc.get("arbiter_fresh_census")
    if not isinstance(census, dict):
        _refuse("signed final census absent; freeze refused")
    if census.get("generation_id") != generation_id:
        _refuse("signed final census generation mismatch; "
                "freeze refused")
    counts = census.get("counts")
    if not isinstance(counts, dict) \
            or not isinstance(census.get("recount"), dict):
        _refuse("signed final census malformed; freeze refused")
    if counts.get("synthetic_only") != 0:
        _refuse("signed final census synthetic_only above zero; "
                "freeze refused")
    coverage = {
        "signed_finals": counts.get("finals"),
        "exact_covered": counts.get("exact_covered"),
        "exact_exceptions": counts.get("exceptions"),
        "uncovered": counts.get("uncovered"),
        "recount_ok": (census.get("recount") or {}).get("ok"),
    }
    return arbiter, coverage


def _enrichment(run_dir, generation_id):
    doc = _load(run_dir, "aimode_enrichment_census.json",
                "enrichment census")
    _generation(doc, generation_id, "enrichment census")
    return {field: doc.get(field) for field in (
        "generation_id", "queried", "answered", "consumed",
        "pending", "unavailable")}


def _early_carried(run_dir, generation_id, rows):
    path = os.path.join(str(run_dir), "early_codes.json")
    if not os.path.lexists(path):
        return []
    doc = _load(run_dir, "early_codes.json", "early carried")
    slips = doc.get("slips")
    if not isinstance(slips, list) or not all(
            isinstance(s, dict) for s in slips):
        _refuse("early carried record malformed; freeze refused")
    for slip in slips:
        if any(ord(ch) > 127 for ch in json.dumps(
                slip, ensure_ascii=False)):
            _refuse("early carried identity non-ascii; "
                    "freeze refused")
        folded = re.sub(r"[^a-z]", "", unicodedata.normalize(
            "NFKD", json.dumps(slip, ensure_ascii=False).lower()).encode(
                "ascii", "ignore").decode())
        if "feelinglucky" in folded:
            _refuse("Feeling Lucky is never carried; "
                    "freeze refused")
    coded = [s for s in slips if s.get("code")]
    if any(s.get("status") not in (
            "booked", "skipped_journaled", "ambiguous",
            "intent", "pending") for s in coded):
        _refuse("early carried status unlawful; freeze refused")
    if any(not isinstance(s.get("code"), str) for s in coded):
        _refuse("early carried code malformed; freeze refused")
    if not coded:
        return []
    booking = _load(run_dir, "early_booking.json",
                    "early booking record")
    entries = booking.get("slips")
    if not isinstance(entries, dict):
        _refuse("early booking record malformed; freeze refused")
    in_emit = {row.get("code") for row in rows
               if row.get("state") in ("booked", "alias")}
    carried = []
    for slip in coded:
        if slip.get("code") in in_emit:
            # Already a booked or alias row in the 63 emit with
            # its own reload proof; carrying it again would
            # duplicate the code in the receipt.
            continue
        category = slip.get("category")
        source_gen = slip.get("generation_id") \
            or doc.get("generation_id")
        proof = entries.get(category) \
            if isinstance(category, str) else None
        if not isinstance(category, str) \
                or not isinstance(source_gen, str) \
                or source_gen == generation_id \
                or not isinstance(proof, dict) \
                or proof.get("code") != slip.get("code") \
                or proof.get("verified") is not True:
            _refuse("early carried provenance broken; "
                    "freeze refused")
        carried.append({
            "code": slip["code"],
            "source_generation": source_gen,
            "reason": "early pass code carried into main board",
            "reload_verified": True})
    return carried


def _supersedes(run_dir, board_date, generation_id):
    filename = "withheld_%s.json" % board_date
    if not os.path.lexists(os.path.join(str(run_dir), filename)):
        return None
    doc = _load(run_dir, filename, "withheld notice")
    if doc.get("status") != "withheld" \
            or doc.get("fixed") is not False \
            or doc.get("run_date") != board_date:
        _refuse("withheld notice provenance broken; "
                "freeze refused")
    withheld_gen = doc.get("generation_id")
    if not isinstance(withheld_gen, str) \
            or not withheld_gen.strip() \
            or withheld_gen == generation_id:
        _refuse("withheld notice generation malformed; "
                "freeze refused")
    supersedes = {"generation_id": withheld_gen}
    page_hash = doc.get("page_sha256")
    if page_hash is not None:
        if not isinstance(page_hash, str) \
                or not re.fullmatch(r"[0-9a-f]{64}", page_hash):
            _refuse("withheld notice hash malformed; "
                    "freeze refused")
        supersedes["content_hash"] = page_hash
    return supersedes


def assemble_freeze_inputs(run_dir, *, board_date, generation_id,
                           owner_claim, created_at=None, booked_rows=None):
    """Assemble freeze_board_receipt inputs from the run folder.

    Inputs are the real run folder text path, board date, governing
    generation and board owner claim identity. Output is the exact
    keyword set freeze_board_receipt takes. Any absent artefact,
    generation mismatch or non-63 emit refuses by name.
    """
    if not isinstance(owner_claim, str) \
            or not owner_claim.strip() \
            or owner_claim != owner_claim.strip() \
            or any(ord(ch) < 32 for ch in owner_claim):
        _refuse("board owner claim identity is absent")
    if not isinstance(board_date, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}", board_date):
        _refuse("board date malformed; freeze refused")
    rows = _rows(run_dir, generation_id)
    if booked_rows is not None:
        if not isinstance(booked_rows, (list, tuple)):
            _refuse("booked rows malformed; freeze refused")
        emit = Counter()
        for row in rows:
            if row.get("state") in ("booked", "alias"):
                if not isinstance(row.get("code"), str) \
                        or not isinstance(row.get("legs"), list):
                    _refuse("codes emit row malformed; "
                            "freeze refused")
                emit[(row.get("emit_row_id") or row.get("source_key"), row.get("state"),
                      row.get("code"), len(row["legs"]))] += 1
        booked = Counter()
        for row in booked_rows:
            if not isinstance(row, dict):
                _refuse("booked row malformed; freeze refused")
            if row.get("decision") in ("booked", "alias") \
                    and row.get("reload_verified") is True:
                if not isinstance(row.get("category"), str) \
                        or not isinstance(row.get("code"), str) \
                        or not isinstance(row.get("legs"), int) \
                        or isinstance(row.get("legs"), bool):
                    _refuse("booked row malformed; freeze refused")
                booked[(row.get("row_id") or row.get("category"),
                        row.get("decision"),
                        row.get("code"), row.get("legs"))] += 1
        if emit != booked:
            _refuse("codes emit disagrees with booked rows; "
                    "freeze refused")
    arbiter, coverage = _arbiter_and_coverage(
        run_dir, generation_id)
    return {
        "owner_claim": owner_claim,
        "created_at": created_at or datetime.now(LAGOS).isoformat(),
        "rows": rows,
        "reload_calls": sum(
            1 for row in rows if row.get("state") == "booked"),
        "signed_final_coverage": coverage,
        "arbiter": arbiter,
        "enrichment": _enrichment(run_dir, generation_id),
        "early_carried": _early_carried(run_dir, generation_id, rows),
        "supersedes": _supersedes(
            run_dir, board_date, generation_id),
    }


def freeze_from_run_folder(run_dir, *, board_date, generation_id,
                           owner_claim, created_at=None, booked_rows=None):
    """Freeze the board receipt from run folder artefacts.

    Called by the board owner after the final report and before any
    send. Returns the frozen receipt document. Refuses by name on
    any missing or mismatched input; delivery then refuses too.
    """
    if booked_rows is None:
        _refuse("booked rows absent; freeze refused")
    inputs = assemble_freeze_inputs(
        run_dir, board_date=board_date,
        generation_id=generation_id, owner_claim=owner_claim,
        created_at=created_at, booked_rows=booked_rows)
    return frozen_booking_receipt.freeze_board_receipt(
        str(run_dir), board_date=board_date,
        generation_id=generation_id, **inputs)
