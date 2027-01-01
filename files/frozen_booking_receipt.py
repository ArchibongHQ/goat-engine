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
import datetime
import fcntl
import hashlib
import json
import os
import re
import stat

import booking_journal
import booking_links

SCHEMA = "oddxg.frozen_booking_receipt"
SCHEMA_VERSION = 1
STATES = ("booked", "alias", "lawful_empty", "named_exception")
ARTEFACT_NAMES = (
    "journal", "booking_file", "codes", "slips", "report",
    "verdicts", "enrichment_census", "checklist")
MAX_RECEIPT_BYTES = 2 * 1024 * 1024
MAX_ARTEFACT_BYTES = 64 * 1024 * 1024
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
_HEAD_RE = re.compile(r"[0-9a-f]{40}\Z")
_SHA_RE = re.compile(r"[0-9a-f]{64}\Z")


def _expected_files(board_date):
    """The one lawful file name per artefact for a board date."""
    return {
        "journal": "booking_%s_journal.json" % board_date,
        "booking_file": "booking_%s.json" % board_date,
        "codes": "codes.json", "slips": "slips.json",
        "report": "report.html", "verdicts": "verdicts.json",
        "enrichment_census": "aimode_enrichment_census.json",
        "checklist": "checklist.json"}


def _feeling_lucky(text):
    """True when frozen text carries the WhatsApp-only route."""
    return isinstance(text, str) and "feelinglucky" in re.sub(
        r"[^a-z]", "", text.lower())


def _scalar_record_problems(name, value):
    """Copied authority records freeze only as capped scalars.

    Extra fields, nested records, oversized text and the Feeling
    Lucky route refuse by name, so unvalidated text never freezes
    into board evidence.
    """
    if not isinstance(value, dict) or not value \
            or len(value) > 32:
        return ["frozen receipt %s record malformed" % name]
    for key, item in value.items():
        if not isinstance(key, str) or len(key) > 64 \
                or _feeling_lucky(key):
            return ["frozen receipt %s record malformed" % name]
        if isinstance(item, str):
            if len(item) > 200 or _feeling_lucky(item):
                return ["frozen receipt %s record malformed" % name]
        elif isinstance(item, bool) or item is None:
            continue
        elif isinstance(item, int):
            continue
        elif isinstance(item, float):
            if item != item or item in (float("inf"),
                                         float("-inf")):
                return ["frozen receipt %s record malformed" % name]
        else:
            return ["frozen receipt %s record malformed" % name]
    return []


def _drift_problems(drift):
    """Reload drift freezes only as capped identity records."""
    if not isinstance(drift, list) or len(drift) > 50:
        return ["coded row reload drift malformed"]
    for entry in drift:
        if isinstance(entry, str):
            if len(entry) > 200 or _feeling_lucky(entry):
                return ["coded row reload drift malformed"]
        elif isinstance(entry, dict) and entry and \
                set(entry) <= {"eventId", "analysed_odds",
                               "reload_odds"}:
            if _scalar_record_problems("reload drift", entry):
                return ["coded row reload drift malformed"]
        else:
            return ["coded row reload drift malformed"]
    return []


def _run_folder_unsafe(run_dir):
    """True when any run folder path component is a symlink.

    The plain islink check misses a trailing slash spelling and
    a symlinked parent component, so the path as given is
    compared with its real path instead.
    """
    given = os.path.normpath(os.path.abspath(str(run_dir)))
    return given != os.path.realpath(str(run_dir))


def _count_ok(value):
    """Strict non negative authority count, capped."""
    return isinstance(value, int) and not isinstance(value, bool) \
        and 0 <= value <= 1000000


def _hash_file(path):
    """Raw-byte hash of one regular file, FIFO and size safe."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK
                 | getattr(os, "O_NOFOLLOW", 0))
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) \
                or info.st_size > MAX_ARTEFACT_BYTES:
            return None, None
        digest = hashlib.sha256()
        size = 0
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
            if size > MAX_ARTEFACT_BYTES:
                return None, None
        return digest.hexdigest(), size
    finally:
        os.close(fd)


class ReceiptRefused(ValueError):
    """Frozen receipt refused by name; nothing written or sent."""


def receipt_path(run_dir, board_date):
    """Run-folder receipt path for one board date."""
    if not _run_folder_text_ok(run_dir):
        raise ReceiptRefused("run folder is not named")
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


def _checked_subentry(sub, booked, sub_aliases):
    """Validate one basket sub-entry claim or codeless state.

    Oracle audit: imported Oracle slips carry no singles basket;
    the adopted basket contract books separate one-leg codes, so
    each sub-entry carries its own code, link and exact reload
    proof here and the parent never carries an aggregate code.
    """
    if not isinstance(sub, dict) \
            or not isinstance(sub.get("subentry_id"), str) \
            or "#" not in sub["subentry_id"]:
        _refuse("basket sub-entry identity malformed")
    state = sub.get("state")
    entry = {"subentry_id": sub["subentry_id"],
             "index": sub.get("index"), "state": state,
             "alias_of": sub.get("alias_of"),
             "code": None, "link": None}
    if state in ("lawful_empty", "named_exception"):
        if sub.get("code") or sub.get("link"):
            _refuse("codeless sub-entry carries a code")
        entry["reason"] = sub.get("reason")
        return entry
    if state not in ("booked", "alias"):
        _refuse("basket sub-entry state unknown")
    legs = sub.get("legs")
    if not isinstance(legs, list) or len(legs) != 1:
        _refuse("basket sub-entry is not exactly one leg")
    try:
        code = booking_links.validate_share_code(sub.get("code"))
        leg_set = booking_journal.leg_set_hash(legs, category=None)
        leg_identity = booking_journal.leg_identity_hash(
            legs, category=None)
    except ValueError:
        _refuse("basket sub-entry code or leg identity invalid")
    if sub.get("reload_verified") is not True \
            or sub.get("reload_leg_count") != 1:
        _refuse("basket sub-entry without exact reload proof")
    odds = sub.get("combined_odds")
    if not isinstance(odds, (int, float)) \
            or isinstance(odds, bool) or odds <= 0 \
            or odds > 1000000 or odds != odds \
            or odds == float("inf"):
        _refuse("basket sub-entry odds malformed")
    if _drift_problems(sub.get("reload_drift") or []):
        _refuse("basket sub-entry reload drift malformed")
    entry.update({
        "code": code, "link": booking_links.load_url(code),
        "requested_leg_count": 1, "booked_leg_count": 1,
        "leg_set_hash": leg_set,
        "leg_identity_hash": leg_identity,
        "combined_odds": odds, "reload_verified": True,
        "reload_leg_count": 1,
        "reload_drift": sub.get("reload_drift") or [],
        "journal_entry_id": sub.get("journal_entry_id")})
    if state == "booked":
        if code in booked or any(
                other["leg_set_hash"] == leg_set
                for other in booked.values()):
            _refuse("duplicate canonical claim for one code")
        booked[code] = entry
    else:
        sub_aliases.append(entry)
    return entry


def _validate_rows(rows, reload_calls):
    if not isinstance(rows, list) or len(rows) != 63:
        _refuse("receipt rows must be exactly 63 ordered rows")
    seen, booked, aliases = set(), {}, []
    sub_aliases, claim_by_id = [], {}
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
            if "code" in row or "link" in row:
                _refuse("codeless row carries a borrowed code or link")
            reason = row.get("reason")
            if not isinstance(reason, str) or not reason.strip() \
                    or len(reason) > 500 or _feeling_lucky(reason):
                _refuse("codeless row carries no named reason")
            entry["reason"] = reason
        elif row.get("subentries"):
            if row.get("code") is not None \
                    or row.get("link") is not None:
                _refuse("basket parent carries an aggregate code")
            if not isinstance(row["subentries"], list):
                _refuse("basket sub-entries malformed")
            entry["code"] = None
            entry["link"] = None
            entry["subentries"] = [
                _checked_subentry(sub, booked, sub_aliases)
                for sub in row["subentries"]]
            for sub in entry["subentries"]:
                if sub["state"] == "booked":
                    claim_by_id[sub["subentry_id"]] = sub
            claim_by_id[identity] = entry
            if isinstance(row.get("emit_row_id"), str):
                claim_by_id[row["emit_row_id"]] = entry
        else:
            legs = row.get("legs")
            if not isinstance(legs, list) or not legs:
                _refuse("coded row carries no legs; empty sets "
                        "never alias")
            try:
                code = booking_links.validate_share_code(
                    row.get("code"))
                leg_set = booking_journal.leg_set_hash(
                    legs, category=None)
                leg_identity = booking_journal.leg_identity_hash(
                    legs, category=None)
            except ValueError:
                _refuse("coded row code or leg identity is invalid")
            if row.get("reload_verified") is not True:
                _refuse("coded row without exact reload proof "
                        "exposes no code or link")
            if row.get("reload_leg_count") != len(legs) \
                    or isinstance(row.get("reload_leg_count"), bool):
                _refuse("reload leg count mismatch; identity "
                        "refused")
            odds = row.get("combined_odds")
            if not isinstance(odds, (int, float)) \
                    or isinstance(odds, bool) or odds <= 0 \
                    or odds > 1000000 \
                    or odds != odds or odds == float("inf"):
                _refuse("coded row combined odds malformed")
            if _drift_problems(row.get("reload_drift") or []):
                _refuse("coded row reload drift malformed")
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
                if any(other["leg_set_hash"] == leg_set
                       for other in booked.values()):
                    _refuse("identical leg sets under different "
                            "codes; alias one code")
                booked[code] = entry
                claim_by_id[identity] = entry
                if isinstance(row.get("emit_row_id"), str):
                    claim_by_id[row["emit_row_id"]] = entry
            else:
                if not isinstance(row.get("canonical_row_id"), str):
                    _refuse("alias row names no booked canonical "
                            "row; chains refused")
                entry["canonical_row_id"] = row["canonical_row_id"]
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
                or canonical["link"] != alias["link"] \
                or canonical["leg_set_hash"] != alias["leg_set_hash"] \
                or canonical["leg_identity_hash"] != \
                alias["leg_identity_hash"]:
            _refuse("alias row code, link or leg set disagrees "
                    "with canonical claim; identical sets only "
                    "alias one code")
        groups.setdefault(canonical["row_id"], {
            "canonical_row_id": canonical["row_id"],
            "code": canonical["code"], "link": canonical["link"],
            "alias_row_ids": []})["alias_row_ids"].append(
                alias["row_id"])
    for alias in sub_aliases:
        canonical = claim_by_id.get(alias.get("alias_of") or "")
        if canonical is None or canonical.get("code") != \
                alias["code"] or canonical.get("link") != \
                alias["link"] or canonical.get("leg_set_hash") != \
                alias["leg_set_hash"]:
            _refuse("basket sub-entry alias claim broken")
    unique_codes = sorted(booked)
    if reload_calls != len(unique_codes) \
            or isinstance(reload_calls, bool):
        _refuse("unique codes must equal exact reload calls")
    return out, counts, unique_codes, sorted(
        groups.values(), key=lambda g: g["canonical_row_id"])


def _artefact_hashes(artefact_paths, board_date, run_dir=None):
    if not isinstance(artefact_paths, dict):
        _refuse("artefact paths are not a record")
    expected = _expected_files(board_date)
    out = {}
    for name in ARTEFACT_NAMES:
        path = artefact_paths.get(name)
        if not isinstance(path, str) or not path \
                or os.path.basename(path) != expected[name] \
                or os.path.islink(path):
            _refuse("final artefact %s is absent or unsafe" % name)
        if run_dir is not None and os.path.dirname(
                os.path.realpath(path)) != \
                os.path.realpath(str(run_dir)):
            _refuse("final artefact %s escapes the run folder"
                    % name)
        try:
            digest, size = _hash_file(path)
        except OSError:
            digest, size = None, None
        if digest is None:
            _refuse("final artefact %s is absent or unsafe" % name)
        out[name] = {"file": expected[name], "sha256": digest,
                     "bytes": size}
    return out


def _run_folder_text_ok(run_dir):
    """Run folder must be non-empty text, never a made up name.

    NUL bytes and lone surrogates can never name a real folder
    in text form, so they refuse here instead of crashing raw
    in a path call. Byte named folders in the filesystem escape
    range still encode and pass.
    """
    if not isinstance(run_dir, str) or not run_dir.strip() \
            or "\x00" in run_dir:
        return False
    try:
        os.fsencode(run_dir)
    except (UnicodeEncodeError, ValueError):
        return False
    return True


def build_receipt(*, board_date, generation_id, settled_head,
                  live_head, manifest_digest, owner_claim,
                  created_at, rows, artefact_paths, reload_calls,
                  signed_final_coverage, arbiter, enrichment,
                  early_carried=(), supersedes=None, run_dir=None):
    """Pure builder: verified rows and final bytes in, receipt out.

    Refuses by name on any contract break. Never mints, reloads,
    sends or invents a category, code or sharp record. The run
    folder binding is required, never optional.
    """
    if not _run_folder_text_ok(run_dir) \
            or _run_folder_unsafe(run_dir):
        _refuse("receipt builder is not bound to a run folder")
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
    coverage = signed_final_coverage
    if not isinstance(coverage, dict) \
            or coverage.get("uncovered") != 0 \
            or isinstance(coverage.get("uncovered"), bool) \
            or coverage.get("recount_ok") is not True:
        _refuse("signed-final coverage is not exact and recounted")
    if not isinstance(arbiter, dict) or not arbiter:
        _refuse("Arbiter authority record absent")
    arbiter = dict(arbiter)
    if arbiter.get("degraded") is True:
        if arbiter.get("judge_claim_allowed") is not False:
            _refuse("degraded Arbiter carries a forged judge claim")
        if "degraded deterministic Arbiter" not in str(
                arbiter.get("label") or ""):
            _refuse("degraded Arbiter label is absent")
    if not isinstance(enrichment, dict) or not enrichment:
        _refuse("enrichment census record absent")
    enrichment = dict(enrichment)
    if enrichment.get("generation_id") != generation_id:
        _refuse("enrichment census generation mismatch")
    carried = []
    for entry in early_carried or ():
        if not isinstance(entry, dict):
            _refuse("early carried provenance broken")
        source_gen = entry.get("source_generation")
        if not isinstance(source_gen, str) \
                or not source_gen.strip() \
                or source_gen.strip() == str(generation_id).strip():
            _refuse("early carried code restamped as main "
                    "generation")
        if entry.get("reload_verified") is not True:
            _refuse("early carried code without reload proof")
        try:
            carried_code = booking_links.validate_share_code(
                entry.get("code"))
        except ValueError:
            _refuse("early carried code malformed")
        carried.append({
            "code": carried_code,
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
        "denominators": {
            "row_denominator": len(checked),
            "subentry_denominator": sum(
                len(r.get("subentries") or []) for r in checked),
            "expanded_denominator": len(checked) - sum(
                1 for r in checked if r.get("subentries")) + sum(
                len(r.get("subentries") or []) for r in checked)},
        "unique_codes": unique_codes, "reload_calls": reload_calls,
        "alias_groups": groups,
        "artefacts": _artefact_hashes(artefact_paths, board_date,
                                      run_dir=run_dir),
        "signed_final_coverage": coverage, "arbiter": arbiter,
        "enrichment": enrichment, "early_carried": carried,
        "supersedes": supersedes, "content_hash": ""}
    problems = validate_receipt_doc(doc)
    if problems:
        _refuse("receipt document refused: %s"
                % "; ".join(problems))
    try:
        doc["content_hash"] = content_hash(doc)
    except (TypeError, ValueError, RecursionError):
        _refuse("receipt document is not serialisable; refused")
    return doc


def _load_existing(path):
    if os.path.islink(path):
        _refuse("frozen receipt path is a symlink; refused")
    if not os.path.lexists(path):
        return None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK
                     | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        _refuse("frozen receipt is unreadable")
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) \
            or info.st_size > MAX_RECEIPT_BYTES:
        os.close(fd)
        _refuse("frozen receipt is oversized or not a file")
    try:
        with os.fdopen(fd, encoding="utf-8") as fh:
            fd = None
            return booking_journal.strict_json_load(fh)
    except RecursionError:
        _refuse("frozen receipt is malformed: nesting too deep")
    except ValueError as exc:
        _refuse("frozen receipt is malformed: %s" % exc)
    except OSError:
        _refuse("frozen receipt is unreadable")
    finally:
        if fd is not None:
            os.close(fd)


def freeze_receipt(run_dir, doc):
    """Write once under lock; identical returns, different refuses."""
    if not _run_folder_text_ok(run_dir):
        _refuse("run folder is not named; freeze refused")
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        _refuse("receipt document carries no frozen schema")
    problems = validate_receipt_doc(doc)
    try:
        digest = content_hash(doc)
    except (TypeError, ValueError, RecursionError):
        _refuse("receipt document is not serialisable; refused")
    if doc.get("content_hash") != digest:
        _refuse("receipt content hash mismatch; freeze refused")
    if problems:
        _refuse("receipt document refused: %s" % "; ".join(problems))
    if len(json.dumps(doc).encode()) > MAX_RECEIPT_BYTES:
        _refuse("receipt document oversized; freeze refused")
    if _run_folder_unsafe(run_dir):
        _refuse("run folder is a symlink; freeze refused")
    path = receipt_path(run_dir, doc.get("board_date"))
    folder = os.path.realpath(str(run_dir))
    if os.path.dirname(os.path.abspath(path)) != folder \
            and os.path.realpath(os.path.dirname(path)) != folder:
        _refuse("receipt path escapes the run folder")
    if os.path.basename(path) in ARTEFACT_NAMES:
        _refuse("receipt path collides with a final artefact")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        _refuse("run folder is not a folder; freeze refused")
    if not os.path.isdir(folder):
        _refuse("run folder is not a folder; freeze refused")
    lock_path = path + ".lock"
    if os.path.islink(lock_path):
        _refuse("frozen receipt lock path is a symlink; refused")
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR
                     | os.O_NONBLOCK
                     | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError:
        _refuse("frozen receipt lock path is not a file; refused")
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        _refuse("frozen receipt lock path is not a file; refused")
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
    if not _run_folder_text_ok(run_dir):
        return ["run folder is not named; delivery refused"]
    if _run_folder_unsafe(run_dir):
        return ["run folder is a symlink; delivery refused"]
    try:
        path = receipt_path(run_dir, board_date)
    except ReceiptRefused as exc:
        return [str(exc)]
    if os.path.islink(path):
        return ["frozen booking receipt path is a symlink; "
                "delivery refused"]
    if not os.path.exists(path):
        try:
            others = [name for name in os.listdir(str(run_dir))
                      if name.startswith("booking_receipt_")
                      and name.endswith(".json")]
        except OSError:
            others = []
        if others:
            return ["frozen receipt board date mismatch; "
                    "delivery refused"]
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
    structural = validate_receipt_doc(doc)
    if structural:
        return ["%s; delivery refused" % p for p in structural]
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
    expected_head, expected_digest = expected_release(run_dir)
    if not expected_head or not expected_digest:
        problems.append("live release head or manifest digest "
                        "unproven; delivery refused")
    else:
        if doc.get("live_head") != expected_head \
                or doc.get("settled_head") != expected_head:
            problems.append("frozen receipt head disagrees with "
                            "live release; delivery refused")
        if doc.get("manifest_digest") != expected_digest:
            problems.append("frozen receipt manifest digest "
                            "disagrees with live release; "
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
        if os.path.islink(artefact):
            problems.append("frozen artefact %s absent at "
                            "delivery; delivery refused" % name)
            continue
        try:
            digest, size = _hash_file(artefact)
        except OSError:
            digest, size = None, None
        if digest is None:
            problems.append("frozen artefact %s absent at "
                            "delivery; delivery refused" % name)
        elif digest != entry.get("sha256") \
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
    if not _run_folder_text_ok(run_dir) \
            or _run_folder_unsafe(run_dir) \
            or os.path.islink(run_dir) or len(run_dir) > 1024 \
            or (os.path.exists(run_dir)
                and not os.path.isdir(run_dir)):
        return {"action": "unknown_folder_stop", "remint": False,
                "resend": False}
    if withheld:
        return {"action": "withheld_no_receipt", "remint": False,
                "resend": False}
    if sent_unrecorded_channels:
        return {"action": "unknown_channel_stop", "remint": False,
                "resend": False,
                "channels": list(sent_unrecorded_channels)}
    path = receipt_path(run_dir, board_date)
    if os.path.islink(path):
        return {"action": "unknown_folder_stop", "remint": False,
                "resend": False}
    if os.path.exists(path):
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


def validate_receipt_doc(doc):
    """Shared strict validator for build, freeze and delivery.

    A forged receipt with a recomputed unkeyed hash must still
    refuse: every row field, count, code, alias, artefact entry
    and authority field is checked, never trusted from storage.
    Returns named problems; empty means the document is lawful.
    """
    problems = []
    if not isinstance(doc, dict):
        return ["frozen receipt is not a record"]
    allowed = {"schema", "schema_version", "board_date",
               "generation_id", "settled_head", "live_head",
               "manifest_digest", "owner_claim", "created_at",
               "rows", "state_counts", "denominators",
               "unique_codes",
               "reload_calls", "alias_groups", "artefacts",
               "signed_final_coverage", "arbiter", "enrichment",
               "early_carried", "supersedes", "content_hash"}
    if set(doc) - allowed:
        problems.append("frozen receipt carries extra fields")
    try:
        datetime.date.fromisoformat(doc.get("board_date") or "")
    except (ValueError, TypeError):
        problems.append("frozen receipt board date is not a "
                        "real calendar date")
    if doc.get("schema") != SCHEMA \
            or type(doc.get("schema_version")) is not int \
            or doc.get("schema_version") != SCHEMA_VERSION:
        problems.append("frozen receipt schema mismatch")
    try:
        created = datetime.datetime.fromisoformat(
            doc.get("created_at") or "")
        board_day = datetime.date.fromisoformat(
            doc.get("board_date") or "")
        if created.tzinfo is None or abs(
                (created.date() - board_day).days) > 1:
            raise ValueError("outside board date window")
    except (ValueError, TypeError):
        problems.append("frozen receipt created_at is not a "
                        "real timestamp")
    if not isinstance(doc.get("board_date"), str) \
            or not _DATE_RE.fullmatch(doc.get("board_date") or ""):
        problems.append("frozen receipt board date malformed")
    for field in ("generation_id", "owner_claim", "created_at"):
        value = doc.get(field)
        if not isinstance(value, str) or not value.strip() \
                or len(value) > 200 or _feeling_lucky(value):
            problems.append("frozen receipt %s absent or oversized"
                            % field)
    for field in ("settled_head", "live_head"):
        if not isinstance(doc.get(field), str) \
                or not _HEAD_RE.fullmatch(doc.get(field) or ""):
            problems.append("frozen receipt %s malformed" % field)
    if doc.get("settled_head") != doc.get("live_head"):
        problems.append("frozen receipt settled head and live "
                        "head differ")
    if not isinstance(doc.get("manifest_digest"), str) \
            or not re.fullmatch(r"[0-9a-f]{64}",
                                doc.get("manifest_digest") or ""):
        problems.append("frozen receipt manifest digest malformed")
    rows = doc.get("rows")
    if not isinstance(rows, list) or len(rows) != 63:
        problems.append("frozen receipt rows do not reconcile to 63")
        rows = rows if isinstance(rows, list) else []
    counts = {state: 0 for state in STATES}
    seen, booked, aliases = set(), {}, []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            problems.append("frozen receipt row is not a record")
            continue
        section = "featured12" if index < 12 else "adopted"
        slot = index + 1 if index < 12 else index - 11
        if row.get("section") != section or row.get("slot") != slot \
                or isinstance(row.get("slot"), bool):
            problems.append("frozen receipt row order broken")
        state = row.get("state")
        base_fields = {"section", "slot", "source_key",
                       "display_name", "state", "row_id"}
        coded_fields = base_fields | {
            "code", "link", "requested_leg_count",
            "booked_leg_count", "leg_set_hash",
            "leg_identity_hash", "combined_odds",
            "reload_verified", "reload_leg_count",
            "reload_drift", "journal_entry_id"}
        expected_fields = {
            "lawful_empty": base_fields | {"reason"},
            "named_exception": base_fields | {"reason"},
            "booked": coded_fields,
            "alias": coded_fields | {"canonical_row_id"},
        }.get(state) if state in STATES else None
        if row.get("subentries"):
            expected_fields = base_fields | {
                "code", "link", "subentries"}
        if expected_fields is None or set(row) != expected_fields:
            problems.append("frozen receipt row extra fields")
        if state not in STATES:
            problems.append("frozen receipt row unknown state")
            continue
        counts[state] += 1
        source_key = row.get("source_key")
        display = row.get("display_name")
        if not isinstance(source_key, str) or not source_key.strip() \
                or not isinstance(display, str) \
                or not display.strip() \
                or len(source_key) > 200 or len(display) > 200:
            problems.append("frozen receipt row identity malformed")
            continue
        if "feelinglucky" in re.sub(
                r"[^a-z]", "", (source_key + display).lower()):
            problems.append("Feeling Lucky is never a board row")
        identity = _row_id(row)
        if identity in seen or row.get("row_id") != identity:
            problems.append("duplicate frozen receipt row identity")
        seen.add(identity)
        if state in ("lawful_empty", "named_exception"):
            if "code" in row or "link" in row:
                problems.append("codeless row carries borrowed code")
            if not isinstance(row.get("reason"), str) \
                    or not row["reason"].strip() \
                    or len(row["reason"]) > 500 \
                    or _feeling_lucky(row["reason"]):
                problems.append("codeless row reason absent")
        elif row.get("subentries"):
            if row.get("code") is not None \
                    or row.get("link") is not None:
                problems.append(
                    "basket parent carries an aggregate code")
            if not isinstance(row["subentries"], list):
                problems.append("basket sub-entries malformed")
            else:
                for sub in row["subentries"]:
                    if not isinstance(sub, dict):
                        problems.append(
                            "basket sub-entry is not a record")
                        continue
                    if sub.get("state") in (
                            "lawful_empty", "named_exception"):
                        if sub.get("code") or sub.get("link"):
                            problems.append(
                                "codeless sub-entry carries code")
                        continue
                    try:
                        sub_code = booking_links.\
                            validate_share_code(sub.get("code"))
                    except ValueError:
                        problems.append(
                            "basket sub-entry code malformed")
                        continue
                    if sub.get("link") != \
                            booking_links.load_url(sub_code) \
                            or sub.get("reload_verified") is not True \
                            or sub.get("reload_leg_count") != 1 \
                            or sub.get("booked_leg_count") != 1:
                        problems.append(
                            "basket sub-entry reload proof absent")
                    for field in ("leg_set_hash",
                                  "leg_identity_hash"):
                        if not isinstance(sub.get(field), str) \
                                or not re.fullmatch(
                                    r"[0-9a-f]{64}",
                                    sub.get(field) or ""):
                            problems.append(
                                "basket sub-entry leg hash "
                                "malformed")
                    if sub.get("state") == "booked":
                        if sub_code in booked or any(
                                other.get("leg_set_hash") ==
                                sub.get("leg_set_hash")
                                for other in booked.values()):
                            problems.append(
                                "duplicate canonical claim")
                        booked[sub_code] = sub
                    elif sub.get("state") == "alias":
                        aliases.append(sub)
                    else:
                        problems.append(
                            "basket sub-entry state unknown")
        else:
            try:
                code = booking_links.validate_share_code(
                    row.get("code"))
            except ValueError:
                problems.append("coded row code malformed")
                continue
            if row.get("link") != booking_links.load_url(code):
                problems.append("coded row link not canonical")
            if row.get("reload_verified") is not True \
                    or not isinstance(row.get("booked_leg_count"),
                                      int) \
                    or isinstance(row.get("booked_leg_count"), bool) \
                    or row["booked_leg_count"] < 1 \
                    or row["booked_leg_count"] > 50 \
                    or isinstance(row.get("reload_leg_count"), bool) \
                    or row.get("reload_leg_count") != \
                    row["booked_leg_count"]:
                problems.append("coded row reload proof absent")
            for field in ("leg_set_hash", "leg_identity_hash"):
                if not isinstance(row.get(field), str) \
                        or not re.fullmatch(r"[0-9a-f]{64}",
                                            row.get(field) or ""):
                    problems.append("coded row leg hash malformed")
            if row.get("requested_leg_count") != \
                    row.get("booked_leg_count") \
                    or isinstance(row.get("requested_leg_count"),
                                  bool) \
                    or isinstance(row.get("booked_leg_count"), bool):
                problems.append("coded row leg counts disagree")
            odds = row.get("combined_odds")
            if not isinstance(odds, (int, float)) \
                    or isinstance(odds, bool) or odds <= 0 \
                    or odds > 1000000 \
                    or odds != odds or odds in (float("inf"),):
                problems.append("coded row combined odds malformed")
            problems.extend(_drift_problems(
                row.get("reload_drift")))
            if row.get("journal_entry_id") is not None and (
                    not isinstance(row["journal_entry_id"], str)
                    or len(row["journal_entry_id"]) > 200
                    or _feeling_lucky(row["journal_entry_id"])):
                problems.append("coded row journal identity malformed")
            if state == "booked":
                if code in booked:
                    problems.append("duplicate canonical claim")
                if any(other.get("leg_set_hash") ==
                       row.get("leg_set_hash")
                       for other in booked.values()):
                    problems.append(
                        "identical leg sets under different codes; "
                        "alias one code")
                booked[code] = row
            else:
                aliases.append(row)
    state_counts = doc.get("state_counts")
    if state_counts != counts or not isinstance(state_counts, dict) \
            or any(isinstance(v, bool)
                   for v in state_counts.values()):
        problems.append("frozen receipt state counts disagree "
                        "with rows")
    by_id = {row.get("row_id"): row for row in rows
             if isinstance(row, dict)
             and isinstance(row.get("row_id"), str)}
    sub_by_id = {sub.get("subentry_id"): sub
                 for row in rows if isinstance(row, dict)
                 for sub in row.get("subentries") or []
                 if isinstance(sub, dict)}
    for alias in aliases:
        if alias.get("subentry_id"):
            canonical = sub_by_id.get(alias.get("alias_of")) \
                or by_id.get(alias.get("alias_of"))
            if canonical is None or canonical.get("code") != \
                    alias.get("code") or canonical.get("link") != \
                    alias.get("link") or canonical.get(
                        "leg_set_hash") != alias.get("leg_set_hash"):
                problems.append("basket sub-entry alias broken")
            continue
        canonical_id = alias.get("canonical_row_id")
        canonical = by_id.get(canonical_id) \
            if isinstance(canonical_id, str) else None
        if canonical is None or canonical.get("state") != "booked" \
                or canonical.get("code") != alias.get("code") \
                or canonical.get("link") != alias.get("link") \
                or canonical.get("leg_set_hash") != \
                alias.get("leg_set_hash") \
                or canonical.get("leg_identity_hash") != \
                alias.get("leg_identity_hash"):
            problems.append("alias row canonical claim broken")
    if doc.get("unique_codes") != sorted(booked):
        problems.append("frozen receipt unique codes disagree "
                        "with booked rows")
    if doc.get("reload_calls") != len(booked) or isinstance(doc.get("reload_calls"), bool):
        problems.append("unique codes do not equal reload calls")
    denominators = doc.get("denominators")
    if denominators is not None:
        sub_total = sum(len(row.get("subentries") or [])
                        for row in rows if isinstance(row, dict))
        parents = sum(1 for row in rows
                      if isinstance(row, dict)
                      and row.get("subentries"))
        if denominators != {
                "row_denominator": len(rows),
                "subentry_denominator": sub_total,
                "expanded_denominator":
                    len(rows) - parents + sub_total}:
            problems.append(
                "frozen receipt denominators disagree; row and "
                "expanded denominators stay separate")
    artefacts = doc.get("artefacts")
    if not isinstance(artefacts, dict) \
            or set(artefacts) != set(ARTEFACT_NAMES):
        problems.append("frozen receipt artefact set incomplete")
    else:
        expected_files = _expected_files(doc.get("board_date"))
        for name in ARTEFACT_NAMES:
            entry = artefacts[name]
            if isinstance(entry, dict) and entry.get("file") != \
                    expected_files[name]:
                problems.append(
                    "frozen artefact identity not bound to its "
                    "expected file")
            if not isinstance(entry, dict) \
                    or set(entry) != {"file", "sha256", "bytes"} \
                    or not isinstance(entry.get("file"), str) \
                    or entry["file"] != os.path.basename(
                        entry["file"]) \
                    or entry["file"] in ("", ".", "..") \
                    or not isinstance(entry.get("sha256"), str) \
                    or not _SHA_RE.fullmatch(entry["sha256"]) \
                    or not isinstance(entry.get("bytes"), int) \
                    or isinstance(entry.get("bytes"), bool) \
                    or entry["bytes"] < 0 \
                    or entry["bytes"] > MAX_ARTEFACT_BYTES:
                problems.append("frozen artefact entry malformed")
    coverage = doc.get("signed_final_coverage")
    coverage = coverage if isinstance(coverage, dict) else {}
    if set(coverage) != {"signed_finals", "exact_covered",
                         "exact_exceptions", "uncovered",
                         "recount_ok"} \
            or not all(_count_ok(coverage.get(field)) for field in
                       ("signed_finals", "exact_covered",
                        "exact_exceptions", "uncovered")) \
            or coverage.get("uncovered") != 0 \
            or coverage.get("signed_finals") != (
                coverage.get("exact_covered", -1)
                + coverage.get("exact_exceptions", -1)
                + coverage.get("uncovered", -1)) \
            or coverage.get("recount_ok") is not True:
        problems.append("signed-final coverage not exact")
    arbiter = doc.get("arbiter")
    arbiter = arbiter if isinstance(arbiter, dict) else {}
    if set(arbiter) != {"degraded", "decided", "routed",
                        "degraded_count", "judge_claim_allowed",
                        "label"} \
            or not isinstance(arbiter.get("degraded"), bool) \
            or not all(_count_ok(arbiter.get(field)) for field in
                       ("decided", "routed", "degraded_count")) \
            or not isinstance(arbiter.get("judge_claim_allowed"),
                              bool) \
            or (arbiter.get("decided", 0)
                + arbiter.get("degraded_count", 0)
                > arbiter.get("routed", -1)) \
            or not isinstance(arbiter.get("label"), str) \
            or not (arbiter.get("label") or "").strip() \
            or len(arbiter.get("label") or "") > 200 \
            or _feeling_lucky(arbiter.get("label")):
        problems.append("Arbiter authority record absent")
    if arbiter.get("degraded") is True and (
            arbiter.get("judge_claim_allowed") is not False
            or "degraded deterministic Arbiter" not in str(
                arbiter.get("label") or "")):
        problems.append("degraded Arbiter judge claim forged")
    enrichment = doc.get("enrichment")
    enrichment = enrichment if isinstance(enrichment, dict) else {}
    if set(enrichment) != {"generation_id", "queried", "answered",
                           "consumed", "pending", "unavailable"} \
            or not all(_count_ok(enrichment.get(field))
                       for field in ("queried", "answered",
                                     "consumed", "pending",
                                     "unavailable")) \
            or (enrichment.get("answered", 0)
                + enrichment.get("pending", 0)
                > enrichment.get("queried", -1)) \
            or enrichment.get("consumed", 0) \
            > enrichment.get("answered", -1) \
            or enrichment.get("unavailable", 0) \
            > enrichment.get("queried", -1) \
            or enrichment.get("generation_id") != \
            doc.get("generation_id"):
        problems.append("enrichment census generation mismatch")
    groups = doc.get("alias_groups")
    rebuilt = {}
    sub_by_id = {sub.get("subentry_id"): sub
                 for row in rows if isinstance(row, dict)
                 for sub in row.get("subentries") or []
                 if isinstance(sub, dict)}
    for alias in aliases:
        if alias.get("subentry_id"):
            canonical = sub_by_id.get(alias.get("alias_of")) \
                or by_id.get(alias.get("alias_of"))
            if canonical is None or canonical.get("code") != \
                    alias.get("code") or canonical.get("link") != \
                    alias.get("link") or canonical.get(
                        "leg_set_hash") != alias.get("leg_set_hash"):
                problems.append("basket sub-entry alias broken")
            continue
        canonical_id = alias.get("canonical_row_id")
        canonical = by_id.get(canonical_id) \
            if isinstance(canonical_id, str) else None
        if canonical is not None \
                and isinstance(canonical.get("code"), str) \
                and isinstance(canonical.get("link"), str):
            rebuilt.setdefault(canonical["row_id"], {
                "canonical_row_id": canonical["row_id"],
                "code": canonical["code"],
                "link": canonical["link"],
                "alias_row_ids": []})["alias_row_ids"].append(
                    alias["row_id"])
    expected_groups = sorted(
        rebuilt.values(), key=lambda g: g["canonical_row_id"])
    if groups != expected_groups:
        problems.append("alias groups disagree with rows")
    carried = doc.get("early_carried")
    carried_codes = set()
    if not isinstance(carried, list) or len(carried) > 63:
        problems.append("early carried record malformed")
    else:
        for entry in carried:
            if not isinstance(entry, dict) \
                    or set(entry) != {"code", "source_generation",
                                      "reason", "reload_verified"} \
                    or entry.get("reload_verified") is not True \
                    or not isinstance(
                        entry.get("source_generation"), str) \
                    or not entry["source_generation"].strip() \
                    or len(entry["source_generation"]) > 200 \
                    or _feeling_lucky(entry["source_generation"]) \
                    or entry["source_generation"].strip() == \
                    str(doc.get("generation_id") or "").strip() \
                    or not isinstance(entry.get("reason"), str) \
                    or not entry["reason"].strip() \
                    or len(entry["reason"]) > 500 \
                    or _feeling_lucky(entry["reason"]):
                problems.append("early carried provenance broken")
                break
            try:
                carried_code = booking_links.validate_share_code(
                    entry.get("code"))
            except ValueError:
                problems.append("early carried code malformed")
                break
            if carried_code in booked \
                    or carried_code in carried_codes:
                problems.append("early carried code duplicates a "
                                "booked code")
                break
            carried_codes.add(carried_code)
    supersedes = doc.get("supersedes")
    if supersedes is not None and (
            not isinstance(supersedes, dict) or not supersedes
            or "generation_id" not in supersedes
            or set(supersedes) - {"generation_id", "content_hash"}
            or ("generation_id" in supersedes and (
                not isinstance(supersedes["generation_id"], str)
                or not supersedes["generation_id"].strip()
                or len(supersedes["generation_id"]) > 200
                or supersedes["generation_id"].strip()
                == str(doc.get("generation_id") or "").strip()
                or _feeling_lucky(supersedes["generation_id"])))
            or ("content_hash" in supersedes and (
                not isinstance(supersedes["content_hash"], str)
                or not _SHA_RE.fullmatch(
                    supersedes["content_hash"])))):
        problems.append("supersedes record malformed")
    return problems


def expected_release(run_dir):
    """Live release head and digest from one trusted source only.

    Sources, never mixed and never the run folder record beside
    the receipt: the environment pair, a release record named by
    GOAT_RELEASE_RECORD outside the run folder, or the record
    beside this module in the live directory. Whoever can place
    a forged receipt in the run folder can place a matching
    record beside it, so that record alone proves nothing.
    Absent or malformed values refuse at delivery.
    """
    if not _run_folder_text_ok(run_dir):
        return None, None
    head = os.environ.get("GOAT_RELEASE_SHA")
    digest = os.environ.get("GOAT_RELEASE_DIGEST")
    if head or digest:
        if head and digest and _HEAD_RE.fullmatch(head) \
                and _SHA_RE.fullmatch(digest):
            return head, digest
        return None, None
    record = os.environ.get("GOAT_RELEASE_RECORD")
    if not record:
        beside = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "release_sha.json")
        if os.path.realpath(os.path.dirname(beside)) != \
                os.path.realpath(str(run_dir)):
            record = beside
    run_real = os.path.realpath(str(run_dir))
    if not record or os.path.islink(record):
        return None, None
    record_real = os.path.realpath(record)
    if record_real == run_real or record_real.startswith(
            run_real + os.sep):
        return None, None
    try:
        fd = os.open(record, os.O_RDONLY | os.O_NONBLOCK
                     | getattr(os, "O_NOFOLLOW", 0))
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) \
                    or info.st_size > MAX_RECEIPT_BYTES:
                return None, None
            with os.fdopen(fd, encoding="utf-8") as fh:
                fd = None
                recorded = booking_journal.strict_json_load(fh)
        finally:
            if fd is not None:
                os.close(fd)
    except (ValueError, OSError, AttributeError,
            RecursionError):
        return None, None
    if not isinstance(recorded, dict):
        return None, None
    head = recorded.get("sha")
    digest = recorded.get("manifest_digest")
    if isinstance(head, str) and _HEAD_RE.fullmatch(head) \
            and isinstance(digest, str) \
            and _SHA_RE.fullmatch(digest):
        return head, digest
    return None, None


def freeze_board_receipt(run_dir, *, board_date, generation_id,
                         owner_claim, created_at, rows,
                         reload_calls, signed_final_coverage,
                         arbiter, enrichment, early_carried=(),
                         supersedes=None):
    """Freeze seam after codes and final report, before any send.

    Resolves artefact paths and the live release record from the
    run folder, builds, freezes identical-or-refuse, then verifies
    by reading back. The board owner calls this exactly once in
    packet order; it never mints, reloads or sends.
    """
    if not _run_folder_text_ok(run_dir):
        _refuse("run folder is not named; freeze refused")
    if _run_folder_unsafe(run_dir):
        _refuse("run folder is a symlink; freeze refused")
    head, digest = expected_release(run_dir)
    if not head or not digest:
        _refuse("live release head or manifest digest unproven; "
                "freeze refused")
    paths = {name: os.path.join(str(run_dir), filename)
             for name, filename in
             _expected_files(board_date).items()}
    doc = build_receipt(
        board_date=board_date, generation_id=generation_id,
        settled_head=head, live_head=head, manifest_digest=digest,
        owner_claim=owner_claim, created_at=created_at, rows=rows,
        artefact_paths=paths, reload_calls=reload_calls,
        signed_final_coverage=signed_final_coverage,
        arbiter=arbiter, enrichment=enrichment,
        early_carried=early_carried, supersedes=supersedes,
        run_dir=run_dir)
    frozen = freeze_receipt(run_dir, doc)
    problems = delivery_receipt_problems(
        run_dir, board_date=board_date,
        generation_id=generation_id)
    if problems:
        _refuse("frozen receipt readback refused: %s"
                % "; ".join(problems))
    return frozen
