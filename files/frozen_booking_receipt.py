"""Frozen booking receipt: one immutable proof artefact per board.

Purpose: bind board date, governing generation, settled and live
heads, the final 63 ordered rows, unique codes, alias groups, exact
reload proof and raw-byte artefact hashes before any delivery send.
Delivery refuses by name when the receipt is absent, malformed,
stale or mismatched. The content hash is tamper evidence, never a
signature; no secret is created for this artefact.

The builder is pure: it never mints, reloads, sends or calls a
provider. The writer goes through booking_journal.atomic_write_json
under a receipt lock, identical-or-refuse, so a frozen receipt is
never overwritten with different content. Feeling Lucky is WhatsApp
only and is never one of the 63 rows.
"""
import fcntl
import hashlib
import json
import os
import re

import booking_journal
import booking_links

SCHEMA = "oddxg.frozen_booking_receipt"
SCHEMA_VERSION = 1
STATES = ("booked", "alias", "lawful_empty", "named_exception")
ARTEFACT_NAMES = (
    "journal", "booking_file", "codes", "slips", "report",
    "verdicts", "enrichment_census", "checklist")
MAX_RECEIPT_BYTES = 2 * 1024 * 1024
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
_HEAD_RE = re.compile(r"[0-9a-f]{40}\Z")


class ReceiptRefused(ValueError):
    """Frozen receipt refused by name; nothing written or sent."""


def receipt_path(run_dir, board_date):
    """Run-folder receipt path for one board date."""
    if not isinstance(board_date, str) \
            or not _DATE_RE.fullmatch(board_date):
        raise ReceiptRefused("board date is not a dated name")
    return os.path.join(
        str(run_dir), "booking_receipt_%s.json" % board_date)


def content_hash(doc):
    """SHA-256 over canonical receipt bytes, hash field excluded."""
    body = {k: v for k, v in doc.items() if k != "content_hash"}
    raw = json.dumps(body, sort_keys=True,
                     separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _refuse(message):
    raise ReceiptRefused(message)


def _row_id(row):
    return "%s:%s:%s" % (row.get("section"), row.get("slot"),
                         row.get("source_key"))


def _validate_rows(rows, reload_calls):
    if not isinstance(rows, list) or len(rows) != 63:
        _refuse("receipt rows must be exactly 63 ordered rows")
    seen, booked, aliases = set(), {}, []
    counts = {state: 0 for state in STATES}
    out = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            _refuse("receipt row %d is not a record" % index)
        section = "featured12" if index < 12 else "adopted"
        slot = index + 1 if index < 12 else index - 11
        if row.get("section") != section or row.get("slot") != slot:
            _refuse("receipt row %d breaks Featured 12 first, "
                    "adopted 51 after order" % index)
        source_key = row.get("source_key")
        display = row.get("display_name")
        if not isinstance(source_key, str) or not source_key.strip() \
                or not isinstance(display, str) or not display.strip():
            _refuse("receipt row %d carries no identity" % index)
        folded = re.sub(r"[^a-z]", "", (source_key + display).lower())
        if "feelinglucky" in folded:
            _refuse("Feeling Lucky is never a board row")
        state = row.get("state")
        if state not in STATES:
            _refuse("receipt row %d carries unknown state" % index)
        counts[state] += 1
        identity = _row_id(row)
        if identity in seen:
            _refuse("duplicate receipt row identity")
        seen.add(identity)
        entry = {"section": section, "slot": slot,
                 "source_key": source_key, "display_name": display,
                 "state": state, "row_id": identity}
        if state in ("lawful_empty", "named_exception"):
            if row.get("code") or row.get("link"):
                _refuse("codeless row carries a borrowed code or link")
            reason = row.get("reason")
            if not isinstance(reason, str) or not reason.strip():
                _refuse("codeless row carries no named reason")
            entry["reason"] = reason
        else:
            legs = row.get("legs")
            if not isinstance(legs, list) or not legs:
                _refuse("coded row carries no legs; empty sets "
                        "never alias")
            try:
                code = booking_links.validate_share_code(
                    row.get("code"))
                leg_set = booking_journal.leg_set_hash(
                    legs, category=source_key)
                leg_identity = booking_journal.leg_identity_hash(
                    legs, category=source_key)
            except ValueError:
                _refuse("coded row code or leg identity is invalid")
            if row.get("reload_verified") is not True:
                _refuse("coded row without exact reload proof "
                        "exposes no code or link")
            if row.get("reload_leg_count") != len(legs):
                _refuse("reload leg count mismatch; identity "
                        "refused")
            entry.update({
                "code": code,
                "link": booking_links.load_url(code),
                "requested_leg_count": len(legs),
                "booked_leg_count": len(legs),
                "leg_set_hash": leg_set,
                "leg_identity_hash": leg_identity,
                "combined_odds": row.get("combined_odds"),
                "reload_verified": True,
                "reload_leg_count": len(legs),
                "reload_drift": row.get("reload_drift") or [],
                "journal_entry_id": row.get("journal_entry_id")})
            if state == "booked":
                if code in booked:
                    _refuse("duplicate canonical claim for one code")
                booked[code] = entry
            else:
                entry["canonical_row_id"] = row.get(
                    "canonical_row_id")
                aliases.append(entry)
        out.append(entry)
    by_id = {row["row_id"]: row for row in out}
    groups = {}
    for alias in aliases:
        canonical = by_id.get(alias.get("canonical_row_id") or "")
        if canonical is None or canonical["state"] != "booked":
            _refuse("alias row names no booked canonical row; "
                    "chains refused")
        if canonical["code"] != alias["code"] \
                or canonical["link"] != alias["link"]:
            _refuse("alias row code or link disagrees with "
                    "canonical claim")
        groups.setdefault(canonical["row_id"], {
            "canonical_row_id": canonical["row_id"],
            "code": canonical["code"], "link": canonical["link"],
            "alias_row_ids": []})["alias_row_ids"].append(
                alias["row_id"])
    unique_codes = sorted(booked)
    if reload_calls != len(unique_codes):
        _refuse("unique codes must equal exact reload calls")
    return out, counts, unique_codes, sorted(
        groups.values(), key=lambda g: g["canonical_row_id"])


def _artefact_hashes(artefact_paths):
    if not isinstance(artefact_paths, dict):
        _refuse("artefact paths are not a record")
    out = {}
    for name in ARTEFACT_NAMES:
        path = artefact_paths.get(name)
        if not path or not os.path.isfile(path) \
                or os.path.islink(path):
            _refuse("final artefact %s is absent or unsafe" % name)
        digest = hashlib.sha256()
        size = 0
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                digest.update(chunk)
                size += len(chunk)
        out[name] = {"file": os.path.basename(path), "sha256": digest.hexdigest(),
                     "bytes": size}
    return out


def build_receipt(*, board_date, generation_id, settled_head,
                  live_head, manifest_digest, owner_claim,
                  created_at, rows, artefact_paths, reload_calls,
                  signed_final_coverage, arbiter, enrichment,
                  early_carried=(), supersedes=None):
    """Pure builder: verified rows and final bytes in, receipt out.

    Refuses by name on any contract break. Never mints, reloads,
    sends or invents a category, code or sharp record.
    """
    receipt_path(".", board_date)
    if not isinstance(generation_id, str) or not generation_id.strip():
        _refuse("governing generation is absent")
    for label, head in (("settled head", settled_head),
                        ("live head", live_head)):
        if not isinstance(head, str) or not _HEAD_RE.fullmatch(head):
            _refuse("%s is not a settled commit head" % label)
    if settled_head != live_head:
        _refuse("settled head and live head differ; booking and "
                "delivery refused")
    if not isinstance(manifest_digest, str) \
            or not re.fullmatch(r"[0-9a-f]{64}", manifest_digest):
        _refuse("manifest digest is absent")
    if not isinstance(owner_claim, str) or not owner_claim.strip():
        _refuse("board owner claim identity is absent")
    coverage = signed_final_coverage or {}
    if coverage.get("uncovered") != 0 \
            or coverage.get("recount_ok") is not True:
        _refuse("signed-final coverage is not exact and recounted")
    arbiter = dict(arbiter or {})
    if arbiter.get("degraded") is True:
        if arbiter.get("judge_claim_allowed") is not False:
            _refuse("degraded Arbiter carries a forged judge claim")
        if "degraded deterministic Arbiter" not in str(
                arbiter.get("label") or ""):
            _refuse("degraded Arbiter label is absent")
    enrichment = dict(enrichment or {})
    if enrichment.get("generation_id") != generation_id:
        _refuse("enrichment census generation mismatch")
    carried = []
    for entry in early_carried or ():
        if entry.get("source_generation") in (None, "", generation_id):
            _refuse("early carried code restamped as main "
                    "generation")
        if entry.get("reload_verified") is not True:
            _refuse("early carried code without reload proof")
        carried.append({
            "code": booking_links.validate_share_code(
                entry.get("code")),
            "source_generation": entry["source_generation"],
            "reason": entry.get("reason"),
            "reload_verified": True})
    checked, counts, unique_codes, groups = _validate_rows(
        rows, reload_calls)
    doc = {
        "schema": SCHEMA, "schema_version": SCHEMA_VERSION,
        "board_date": board_date, "generation_id": generation_id,
        "settled_head": settled_head, "live_head": live_head,
        "manifest_digest": manifest_digest,
        "owner_claim": owner_claim, "created_at": created_at,
        "rows": checked, "state_counts": counts,
        "unique_codes": unique_codes, "reload_calls": reload_calls,
        "alias_groups": groups,
        "artefacts": _artefact_hashes(artefact_paths),
        "signed_final_coverage": coverage, "arbiter": arbiter,
        "enrichment": enrichment, "early_carried": carried,
        "supersedes": supersedes}
    doc["content_hash"] = content_hash(doc)
    return doc


def _load_existing(path):
    if os.path.islink(path):
        _refuse("frozen receipt path is a symlink; refused")
    if not os.path.exists(path):
        return None
    if os.path.isdir(path) or os.path.getsize(path) > MAX_RECEIPT_BYTES:
        _refuse("frozen receipt is oversized or not a file")
    try:
        with open(path, encoding="utf-8") as fh:
            return booking_journal.strict_json_load(fh)
    except ValueError as exc:
        _refuse("frozen receipt is malformed: %s" % exc)
    except OSError:
        _refuse("frozen receipt is unreadable")


def freeze_receipt(run_dir, doc):
    """Write once under lock; identical returns, different refuses."""
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        _refuse("receipt document carries no frozen schema")
    if doc.get("content_hash") != content_hash(doc):
        _refuse("receipt content hash mismatch; freeze refused")
    path = receipt_path(run_dir, doc.get("board_date"))
    folder = os.path.realpath(str(run_dir))
    if os.path.dirname(os.path.abspath(path)) != folder \
            and os.path.realpath(os.path.dirname(path)) != folder:
        _refuse("receipt path escapes the run folder")
    if os.path.basename(path) in ARTEFACT_NAMES:
        _refuse("receipt path collides with a final artefact")
    os.makedirs(folder, exist_ok=True)
    lock_path = path + ".lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        existing = _load_existing(path)
        if existing is not None:
            if existing == doc:
                return existing
            _refuse("frozen receipt already exists with different "
                    "content; old receipt left byte-identical")
        booking_journal.atomic_write_json(path, doc)
        return _load_existing(path)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def delivery_receipt_problems(run_dir, *, board_date,
                              generation_id, settled_head=None,
                              live_head=None):
    """Named reasons delivery must wait; empty means gate passes."""
    try:
        path = receipt_path(run_dir, board_date)
    except ReceiptRefused as exc:
        return [str(exc)]
    if os.path.islink(path):
        return ["frozen booking receipt path is a symlink; "
                "delivery refused"]
    if not os.path.exists(path):
        return ["frozen booking receipt absent; delivery refused "
                "even with reload-verified rows"]
    try:
        doc = _load_existing(path)
    except ReceiptRefused as exc:
        return ["%s; delivery refused" % exc]
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA \
            or doc.get("schema_version") != SCHEMA_VERSION:
        return ["frozen booking receipt schema mismatch; "
                "delivery refused"]
    problems = []
    if doc.get("content_hash") != content_hash(doc):
        problems.append("frozen receipt content hash mismatch; "
                        "delivery refused")
    if doc.get("board_date") != board_date:
        problems.append("frozen receipt board date mismatch; "
                        "delivery refused")
    if doc.get("generation_id") != generation_id:
        problems.append("frozen receipt generation mismatch; "
                        "delivery refused")
    if doc.get("settled_head") != doc.get("live_head"):
        problems.append("frozen receipt settled head and live "
                        "head differ; delivery refused")
    if settled_head and doc.get("settled_head") != settled_head:
        problems.append("frozen receipt settled head mismatch; "
                        "delivery refused")
    if live_head and doc.get("live_head") != live_head:
        problems.append("frozen receipt live head mismatch; "
                        "delivery refused")
    rows = doc.get("rows") or []
    if len(rows) != 63 or sum(
            (doc.get("state_counts") or {}).values()) != 63:
        problems.append("frozen receipt rows do not reconcile "
                        "to 63; delivery refused")
    if len(doc.get("unique_codes") or []) != doc.get("reload_calls"):
        problems.append("frozen receipt unique codes do not equal "
                        "reload calls; delivery refused")
    for name, entry in (doc.get("artefacts") or {}).items():
        artefact = os.path.join(str(run_dir), entry.get("file") or name)
        if not os.path.isfile(artefact) or os.path.islink(artefact):
            problems.append("frozen artefact %s absent at "
                            "delivery; delivery refused" % name)
            continue
        digest = hashlib.sha256()
        size = 0
        with open(artefact, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                digest.update(chunk)
                size += len(chunk)
        if digest.hexdigest() != entry.get("sha256") \
                or size != entry.get("bytes"):
            problems.append("frozen artefact %s hash mismatch; "
                            "delivery refused" % name)
    return problems


def parity_problems(doc, channel_code_sets, *, expected_channels):
    """Per-row meaning parity across channels; partial incomplete."""
    if not expected_channels:
        _refuse("parity check omits expected channel kinds")
    frozen = set(doc.get("unique_codes") or [])
    problems = []
    for channel in expected_channels:
        if channel not in (channel_code_sets or {}):
            problems.append(
                "delivery incomplete: %s has no receipted code "
                "set; partial delivery is never rounded up" % channel)
        elif set(channel_code_sets[channel]) != frozen:
            problems.append(
                "%s code set disagrees with frozen receipt; "
                "parity refused" % channel)
    return problems


def resume_state(run_dir, *, board_date, journal_exists,
                 codes_exists, report_exists,
                 sent_unrecorded_channels, withheld=False):
    """Crash recovery decision; never remint, never blind resend."""
    if withheld:
        return {"action": "withheld_no_receipt", "remint": False,
                "resend": False}
    if sent_unrecorded_channels:
        return {"action": "unknown_channel_stop", "remint": False,
                "resend": False,
                "channels": list(sent_unrecorded_channels)}
    path = receipt_path(run_dir, board_date)
    if os.path.exists(path) and not os.path.islink(path):
        return {"action": "verify_and_deliver_once",
                "remint": False, "resend": False}
    if codes_exists and report_exists:
        return {"action": "freeze_from_same_bytes",
                "remint": False, "resend": False}
    if journal_exists:
        return {"action": "resume_from_journal", "remint": False,
                "resend": False}
    return {"action": "no_booking_state", "remint": False,
            "resend": False}
