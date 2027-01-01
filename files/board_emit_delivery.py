"""Production 63-row emit producer and delivery payload caller.

Purpose: close the two dependencies the board owner freeze call
named. First, produce codes.json in the generation plus rows
shape the freeze reader takes: exactly 63 ordered rows, Featured
12 first then adopted 51, one primary state each, a 63-entry
codes list in board order, code and link only on exact reload.
Second, the production delivery payload caller: the payload
supplies the delivery owner claim, and the board owner sequence
runs codes, final report and checklist proof, then freeze
exactly once, then send exactly once, fail closed at every step.

It never mints, reloads, stakes or invents a row, code or count.
A claim row without a reload-verified booked row refuses by
name. Basket sub-entries keep separate identity through the codes
document and frozen receipt, parent code and link null, because
one aggregate basket code would be a false claim. Oracle audit:
imported Oracle slips (files/oracle_imported/tools/hfpts_slips_v7.py)
carry no singles basket; the basket is a core row whose adopted
contract, files/slip_contract.py expand_singles_basket, books
separate one-leg codes. This plumbing carries that proof, it
does not reinvent the basket.
"""
import json
import math
import os
import re
import stat
import unicodedata

import board_emit63
import board_owner_freeze
import booking_delivery_caller
import booking_journal
import booking_links
import frozen_booking_receipt

PAYLOAD_FIELDS = ("channel", "kind", "text", "recipient",
                  "run_date", "artifact", "size_bytes", "sender",
                  "owner_claim")


class EmitRefused(ValueError):
    """Emit or delivery refused by name; nothing sent."""


def _refuse(message):
    raise EmitRefused(message)


def _freeze_id(row):
    section = "featured12" if row["position"] <= 12 else "adopted"
    slot = row["position"] if row["position"] <= 12 \
        else row["position"] - 12
    return section, slot, "%s:%d:%s" % (
        section, slot, row["source_key"])


def _booked_index(rows, booked_rows):
    """Index booked rows by emit row identity or refuse.

    A booked row names its emit row by row_id. Category alone is
    accepted only when that source key occurs once in the 63,
    because Featured and core rows lawfully share source keys
    and a bare category cannot tell them apart.
    """
    if not isinstance(booked_rows, (list, tuple)):
        _refuse("booked rows malformed; emit refused")
    by_id = {row["row_id"]: row for row in rows}
    for row in rows:
        for sub in row.get("subentries") or []:
            by_id[sub["subentry_id"]] = row
    key_count = {}
    for row in rows:
        key_count[row["source_key"]] = \
            key_count.get(row["source_key"], 0) + 1
    index = {}
    for booked in booked_rows:
        if not isinstance(booked, dict):
            _refuse("booked row malformed; emit refused")
        row_id = booked.get("row_id")
        if row_id is None:
            category = booked.get("category")
            if not isinstance(category, str) \
                    or key_count.get(category, 0) != 1:
                _refuse(
                    "booked row category %r is ambiguous across "
                    "the 63 rows; row_id required, emit refused"
                    % (category,))
            row_id = [row["row_id"] for row in rows
                      if row["source_key"] == category][0]
        if not isinstance(row_id, str) or row_id not in by_id:
            _refuse("booked row %r is not a board row; "
                    "emit refused" % (row_id,))
        if row_id in index:
            _refuse("duplicate booked row for %s; emit refused"
                    % row_id)
        index[row_id] = booked
    return index


def _combined_odds(legs, row_id):
    total = 1.0
    for leg in legs:
        odds = leg.get("odds") if isinstance(leg, dict) else None
        if not isinstance(odds, (int, float)) \
                or isinstance(odds, bool) or odds <= 0 \
                or odds > 1000000 or not math.isfinite(odds):
            _refuse("row %s leg odds malformed; emit refused"
                    % row_id)
        total *= float(odds)
    if not math.isfinite(total) or total > 1000000:
        _refuse("row %s combined odds malformed; emit refused"
                % row_id)
    return round(total, 4)


def build_codes_document(*, board_date, generation_id, emit_doc,
                         booked_rows, existing=None):
    """Build the codes document from emit plus booked rows.

    Inputs are the board date, governing generation, the
    validated 63-row emit and the production caller booked rows.
    Output is the codes document with generation, 63 freeze
    rows and the 63-entry codes list. Any claim without exact
    reload proof refuses by name and nothing is written.
    """
    if not isinstance(board_date, str) or len(board_date) != 10:
        _refuse("board date malformed; emit refused")
    if not isinstance(generation_id, str) \
            or not generation_id.strip():
        _refuse("generation absent; emit refused")
    if not isinstance(emit_doc, dict):
        _refuse("emit document malformed; emit refused")
    try:
        board_emit63.validate_emit(emit_doc)
    except (ValueError, KeyError, TypeError,
            AttributeError) as exc:
        _refuse("emit document invalid: %s; emit refused" % exc)
    census = emit_doc.get("census") or {}
    if not isinstance(census, dict):
        _refuse("emit census malformed; emit refused")
    if census.get("generation_id") not in (None, generation_id):
        _refuse("emit generation mismatch; emit refused")
    if census.get("board_date") not in (None, board_date):
        _refuse("emit board date mismatch; emit refused")
    rows = emit_doc["rows"]
    booked = _booked_index(rows, booked_rows)
    freeze_id = {row["row_id"]: _freeze_id(row)[2]
                 for row in rows}
    out_rows, codes = [], []
    for row in rows:
        section, slot, identity = _freeze_id(row)
        entry = {"section": section, "slot": slot,
                 "source_key": row["source_key"],
                 "display_name": row["display"],
                 "row_id": identity,
                 "emit_row_id": row["row_id"]}
        record = booked.get(row["row_id"])
        if row["state"] in ("lawful_empty", "named_exception"):
            if record is not None and record.get("code"):
                _refuse("codeless row %s carries a booked code; "
                        "emit refused" % row["row_id"])
            entry["state"] = row["state"]
            entry["reason"] = row.get("reason") or \
                "named exception, reason printed on the board"
        else:
            if row.get("subentries"):
                entry["state"] = "booked" \
                    if row["state"] == "claim" else "alias"
                entry["code"] = None
                entry["link"] = None
                entry["legs"] = row["legs"]
                entry["subentries"] = []
                for sub in row["subentries"]:
                    sub_entry = {
                        "subentry_id": sub["subentry_id"],
                        "index": sub["index"],
                        "state": sub["state"],
                        "alias_of": sub.get("alias_of"),
                        "code": None, "link": None,
                        "legs": sub["legs"],
                        "reason": sub.get("reason")}
                    if sub["state"] in ("claim", "alias"):
                        want_sub = "booked" \
                            if sub["state"] == "claim" else "alias"
                        sub_record = booked.get(
                            sub["subentry_id"])
                        if sub_record is None or sub_record.get(
                                "decision") != want_sub or \
                                sub_record.get(
                                    "reload_verified") is not True \
                                or sub_record.get("legs") != \
                                sub["leg_count"]:
                            _refuse(
                                "basket sub-entry %s without "
                                "exact reload proof; emit refused"
                                % sub["subentry_id"])
                        try:
                            sub_code = booking_links.\
                                validate_share_code(
                                    sub_record.get("code"))
                        except ValueError:
                            _refuse(
                                "basket sub-entry %s code "
                                "malformed; emit refused"
                                % sub["subentry_id"])
                        sub_entry.update({
                            "state": want_sub, "code": sub_code,
                            "link": booking_links.load_url(
                                sub_code),
                            "reload_verified": True,
                            "reload_leg_count": sub["leg_count"],
                            "combined_odds": _combined_odds(
                                sub["legs"], sub["subentry_id"]),
                            "reload_drift": sub_record.get(
                                "reload_drift") or [],
                            "journal_entry_id": sub_record.get(
                                "category") or sub["subentry_id"]})
                    entry["subentries"].append(sub_entry)
                out_rows.append(entry)
                codes.append({
                    "position": row["position"],
                    "row_id": row["row_id"], "section": section,
                    "source_key": row["source_key"],
                    "display": row["display"],
                    "state": entry["state"],
                    "alias_of": row.get("alias_of"),
                    "code": None, "link": None,
                    "reason": None,
                    "leg_count": row["leg_count"],
                    "subentries": [{
                        "subentry_id": s["subentry_id"],
                        "state": s["state"],
                        "alias_of": s["alias_of"],
                        "code": s["code"], "link": s["link"],
                        "reason": s["reason"]}
                        for s in entry["subentries"]]})
                continue
            want = "booked" if row["state"] == "claim" else "alias"
            if record is None \
                    or record.get("decision") != want \
                    or record.get("reload_verified") is not True:
                _refuse(
                    "row %s is %s without reload-verified %s "
                    "booking proof; emit refused"
                    % (row["row_id"], row["state"], want))
            if record.get("legs") != row["leg_count"]:
                _refuse("row %s booked leg count disagrees with "
                        "the emit; emit refused" % row["row_id"])
            try:
                code = booking_links.validate_share_code(
                    record.get("code"))
            except ValueError:
                _refuse("row %s booked code malformed; "
                        "emit refused" % row["row_id"])
            entry.update({
                "state": want, "code": code,
                "link": booking_links.load_url(code),
                "legs": row["legs"],
                "reload_verified": True,
                "reload_leg_count": row["leg_count"],
                "combined_odds": _combined_odds(
                    row["legs"], row["row_id"]),
                "reload_drift": record.get("reload_drift") or [],
                "journal_entry_id": record.get("category")
                or row["row_id"]})
            if want == "alias":
                target = row.get("alias_of")
                if target not in freeze_id:
                    _refuse("alias row %s names no canonical "
                            "row; emit refused" % row["row_id"])
                entry["canonical_row_id"] = freeze_id[target]
        out_rows.append(entry)
        codes.append({
            "position": row["position"], "row_id": row["row_id"],
            "section": section, "source_key": row["source_key"],
            "display": row["display"], "state": entry["state"],
            "alias_of": row.get("alias_of"),
            "code": entry.get("code"), "link": entry.get("link"),
            "reason": entry.get("reason"),
            "leg_count": row["leg_count"]})
    claims = {}
    for row in out_rows:
        for sub in row.get("subentries") or []:
            if sub["state"] == "booked":
                if sub["code"] in claims:
                    _refuse("duplicate canonical claim for one "
                            "code; emit refused")
                claims[sub["code"]] = sub
        if row["state"] == "booked" and row.get("code"):
            if row["code"] in claims:
                _refuse("duplicate canonical claim for one code; "
                        "emit refused")
            claims[row["code"]] = row
    for row in out_rows:
        if row["state"] == "alias" and not row.get("subentries"):
            target = [r for r in out_rows
                      if r["row_id"] == row["canonical_row_id"]]
            if not target or target[0].get("code") != row["code"]:
                _refuse("alias code disagrees with canonical "
                        "claim; emit refused")
    doc = {}
    if isinstance(existing, dict) and existing:
        if existing.get("generation_id") != generation_id:
            _refuse("existing codes generation mismatch; "
                    "emit refused")
        # Allowlist only, claim surfaces validated. Manifest,
        # drops and other preserved claim fields drop here;
        # stale or forged fields never ride into the current
        # generation beside clean 63 rows.
        doc = {}
        if "slips" in existing:
            if not isinstance(existing["slips"], list):
                _refuse("preserved slips malformed; emit refused")
            doc["slips"] = existing["slips"]
        if isinstance(existing.get("codes"), dict):
            doc["codes_map"] = existing["codes"]
        elif "codes" in existing and not isinstance(
                existing["codes"], list):
            _refuse("existing codes map malformed; emit refused")
        booked_codes = {row["code"] for row in out_rows
                        if row.get("code")}
        folded = re.sub(r"[^a-z]", "", unicodedata.normalize(
            "NFKD", json.dumps(doc, ensure_ascii=False,
                               default=str).lower()).encode(
                "ascii", "ignore").decode())
        if "feelinglucky" in folded:
            _refuse("preserved codes carry Feeling Lucky; "
                    "emit refused")
        by_code = {}
        for row in out_rows:
            if row.get("code"):
                by_code.setdefault(row["code"], []).append(row)
        displays = {row["display_name"] for row in out_rows}
        canonical = {row["code"]: row for row in out_rows
                     if row["state"] == "booked" and row.get("code")}
        for row in out_rows:
            for sub in row.get("subentries") or []:
                if sub["state"] == "booked":
                    canonical[sub["code"]] = dict(
                        sub, source_key=row["source_key"],
                        display_name=row["display_name"])
        slips = doc.get("slips")
        if slips is not None:
            if not isinstance(slips, list):
                _refuse("preserved slips malformed; emit refused")
            seen_codes = set()
            seen_codeless = set()
            codeless_rows = [row for row in out_rows
                             if not row.get("code")]
            keep_fields = {"category", "display_name", "name",
                           "code", "loadUrl", "link", "load_url",
                           "share_url", "url", "leg_count",
                           "legs_count", "combined_odds"}
            cleaned = []
            for slip in slips:
                if not isinstance(slip, dict) or set(slip) - \
                        keep_fields:
                    _refuse("preserved slip fields unvalidated; "
                            "emit refused")
                code = slip.get("code")
                if code is not None and not isinstance(code, str):
                    _refuse("preserved slip code malformed; "
                            "emit refused")
                if code:
                    if code not in canonical or code in seen_codes:
                        _refuse("preserved slips disagree with "
                                "booked rows; emit refused")
                    seen_codes.add(code)
                    owner = canonical[code]
                    if slip.get("category") not in (
                            None, owner["source_key"]):
                        _refuse("preserved slip category forged; "
                                "emit refused")
                    for name_key in ("display_name", "name"):
                        if slip.get(name_key) not in (
                                None, owner["display_name"]):
                            _refuse("preserved slip name forged; "
                                    "emit refused")
                if not code:
                    category = slip.get("category")
                    if category is not None and not isinstance(
                            category, str):
                        _refuse("preserved codeless slip forged; "
                                "emit refused")
                    for name_key in ("display_name", "name"):
                        if slip.get(name_key) is not None and \
                                not isinstance(
                                    slip[name_key], str):
                            _refuse("preserved codeless slip "
                                    "forged; emit refused")
                    names = {slip.get("display_name"),
                             slip.get("name")} - {None}
                    matches = [row for row in codeless_rows
                               if category in (None,
                                               row["source_key"])
                               and names <= {
                                   row["display_name"]}]
                    if not matches or not (category or names):
                        _refuse("preserved codeless slip forged; "
                                "emit refused")
                    owner = matches[0]
                    if owner["row_id"] in seen_codeless:
                        _refuse("preserved codeless slip forged; "
                                "emit refused")
                    seen_codeless.add(owner["row_id"])
                for count_key in ("leg_count", "legs_count"):
                    value = slip.get(count_key)
                    if value is not None and (
                            not isinstance(value, int)
                            or isinstance(value, bool)
                            or value != (owner.get("reload_leg_count")
                                 if owner.get("code") else
                                 len(owner.get("legs") or []))):
                        _refuse("preserved slip leg count forged; "
                                "emit refused")
                odds = slip.get("combined_odds")
                if odds is not None and (
                        not isinstance(odds, (int, float))
                        or isinstance(odds, bool)
                        or abs(odds) > 10 ** 12
                        or not math.isfinite(odds)
                        or abs(odds - (owner.get(
                            "combined_odds") or 0)) > 0.005):
                    _refuse("preserved slip odds forged; "
                            "emit refused")
                for link_key in ("loadUrl", "link", "load_url",
                                 "share_url", "url"):
                    link = slip.get(link_key)
                    if link is not None and (
                            not isinstance(link, str)
                            or (link and (not code or link !=
                                booking_links.load_url(code)))):
                        _refuse("preserved slip link forged; "
                                "emit refused")
                cleaned.append(slip)
            doc["slips"] = cleaned
        codes_map = doc.get("codes_map")
        if codes_map is not None:
            seen_values = set()
            for key, value in codes_map.items():
                if not isinstance(key, str) \
                        or not isinstance(value, str):
                    _refuse("preserved codes map disagrees with "
                            "booked rows; emit refused")
                if value:
                    if value not in canonical \
                            or value in seen_values \
                            or key != canonical[value][
                                "display_name"]:
                        _refuse("preserved codes map key forged; "
                                "emit refused")
                    seen_values.add(value)
                elif key not in {row["display_name"] for row in
                                 out_rows if not row.get("code")}:
                    _refuse("preserved codes map key forged; "
                            "emit refused")
    sub_total = sum(len(r.get("subentries") or [])
                    for r in out_rows)
    basket_parents = sum(1 for r in out_rows
                         if r.get("subentries"))
    doc.update({"date": board_date, "generation_id": generation_id,
                "rows": out_rows, "codes": codes,
                "denominators": {
                    "row_denominator": len(out_rows),
                    "subentry_denominator": sub_total,
                    "expanded_denominator":
                        len(out_rows) - basket_parents + sub_total}})
    return doc


MAX_ARTEFACT_BYTES = 64 * 1024 * 1024


def _run_dir_ok(run_dir):
    if not isinstance(run_dir, str) or not run_dir.strip() \
            or "\x00" in run_dir:
        _refuse("run folder malformed or symlink; refused")
    # Trailing slash, dot component and symlinked parent
    # spellings all refuse: normalised absolute path must equal
    # the real path, same rule the frozen receipt applies.
    if os.path.normpath(os.path.abspath(run_dir)) != \
            os.path.realpath(run_dir):
        _refuse("run folder malformed or symlink; refused")


def _strict_object(pairs):
    doc = {}
    for key, value in pairs:
        if key in doc:
            raise ValueError("duplicate key")
        doc[key] = value
    return doc


def _strict_load(run_dir, name, label):
    _run_dir_ok(run_dir)
    path = os.path.join(run_dir, name)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW
                     | os.O_NONBLOCK)
    except OSError:
        _refuse("%s absent or unsafe; refused" % label)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) \
                or info.st_size > MAX_ARTEFACT_BYTES:
            _refuse("%s malformed; refused" % label)
        chunks, total = [], 0
        while True:
            chunk = os.read(fd, 1048576)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_ARTEFACT_BYTES:
                _refuse("%s oversized; refused" % label)
            chunks.append(chunk)
    except EmitRefused:
        raise
    except OSError:
        _refuse("%s unreadable; refused" % label)
    finally:
        os.close(fd)
    try:
        doc = json.loads(b"".join(chunks).decode("utf-8"),
                         object_pairs_hook=_strict_object)
    except (UnicodeDecodeError, ValueError, RecursionError):
        _refuse("%s unreadable; refused" % label)
    if not isinstance(doc, dict):
        _refuse("%s malformed; refused" % label)
    return doc


def produce_codes(run_dir, *, board_date, generation_id, emit_doc,
                  booked_rows):
    """Write codes.json in generation plus rows shape, atomically.

    An existing codes document from another generation refuses.
    The legacy codes map and slips list survive beside the new
    rows and 63-entry codes list. Returns the written document.
    """
    _run_dir_ok(str(run_dir))
    path = os.path.join(str(run_dir), "codes.json")
    existing = None
    if os.path.lexists(path):
        existing = _strict_load(str(run_dir), "codes.json",
                                "existing codes")
    doc = build_codes_document(
        board_date=board_date, generation_id=generation_id,
        emit_doc=emit_doc, booked_rows=booked_rows,
        existing=existing)
    booking_journal.atomic_write_json(path, doc)
    return doc


def _load_json(run_dir, name, label):
    return _strict_load(str(run_dir), name, label)


def sequence_proof(run_dir, board_date, generation_id,
                   require_codes=True):
    """Codes, final report and checklist proof before freeze."""
    codes = _load_json(run_dir, "codes.json", "codes") \
        if require_codes else {}
    if require_codes and (
            codes.get("generation_id") != generation_id \
            or codes.get("date") != board_date \
            or not isinstance(codes.get("rows"), list) \
            or len(codes["rows"]) != 63 \
            or not isinstance(codes.get("codes"), list) \
            or len(codes["codes"]) != 63):
        _refuse("codes emit is not the 63-row generation shape; "
                "delivery refused")
    _run_dir_ok(str(run_dir))
    report = os.path.join(str(run_dir), "report.html")
    try:
        info = os.lstat(report)
    except OSError:
        _refuse("final report absent; delivery refused")
    if not stat.S_ISREG(info.st_mode) or info.st_size == 0 \
            or info.st_size > MAX_ARTEFACT_BYTES:
        _refuse("final report absent or unsafe; "
                "delivery refused")
    checklist = _load_json(run_dir, "checklist.json", "checklist")
    if checklist.get("generation_id") != generation_id:
        _refuse("checklist generation mismatch; "
                "delivery refused")
    gate = checklist.get("final_gate")
    # Real writer shape: final true, pass word final, blocked
    # false. A boolean pass never occurs in production.
    if not isinstance(gate, dict) \
            or gate.get("final") is not True \
            or gate.get("pass") != "final" \
            or gate.get("blocked") is not False:
        _refuse("checklist final gate not passed; "
                "delivery refused")
    items = checklist.get("items")
    # rep-deliver and wa-deliver stay PENDING by design until
    # delivery and the final gate exempts exactly those two.
    if not isinstance(items, list) or not items or any(
            isinstance(item, dict) and item.get("blocking")
            and (item.get("status") == "FAIL"
                 or (item.get("status") == "PENDING"
                     and item.get("id") not in (
                         "rep-deliver", "wa-deliver")))
            for item in items):
        _refuse("checklist blocking item open; "
                "delivery refused")


def deliver_board(run_dir, *, board_date, generation_id, payload,
                  booked_rows, freeze=None, send=None,
                  receipt_problems=None):
    """Board owner delivery sequence, exactly once, fail closed.

    The production payload supplies channel, kind, text,
    recipient, run date, artefact, size, sender and the delivery
    owner claim. Sequence: payload proof, codes plus report plus
    checklist proof, freeze the receipt once with the payload
    owner claim, verify the frozen receipt, then send once
    through send_board_once. Any refusal sends nothing.
    """
    if not isinstance(payload, dict):
        _refuse("delivery payload absent; delivery refused")
    missing = [field for field in PAYLOAD_FIELDS
               if payload.get(field) in (None, "")]
    if missing:
        _refuse("delivery payload missing %s; delivery refused"
                % ", ".join(missing))
    allowed = set(PAYLOAD_FIELDS) | {
        "board_date", "generation_id", "correction_id",
        "supersedes_message_id", "prior_receipts", "limit_bytes"}
    extra = sorted(set(payload) - allowed)
    if extra:
        _refuse("delivery payload override fields %s; "
                "delivery refused" % ", ".join(extra))
    if payload["kind"] not in ("board", "correction"):
        _refuse("delivery kind is not a board kind; "
                "delivery refused")
    if payload["channel"] not in ("telegram", "whatsapp", "main"):
        _refuse("delivery channel unknown; delivery refused")
    if not isinstance(payload["text"], str) \
            or not isinstance(payload["size_bytes"], int) \
            or isinstance(payload["size_bytes"], bool) \
            or payload["size_bytes"] < 0:
        _refuse("delivery payload text or size malformed; "
                "delivery refused")
    if not callable(payload["sender"]):
        _refuse("delivery sender not callable; delivery refused")
    owner_claim = payload["owner_claim"]
    if not isinstance(owner_claim, str) \
            or owner_claim != owner_claim.strip() \
            or not owner_claim:
        _refuse("delivery owner claim malformed; "
                "delivery refused")
    if payload.get("board_date") not in (None, board_date) \
            or payload.get("generation_id") not in (
                None, generation_id) \
            or payload["run_date"] != board_date:
        _refuse("delivery payload date or generation mismatch; "
                "delivery refused")
    sequence_proof(run_dir, board_date, generation_id)
    freeze = freeze or board_owner_freeze.freeze_from_run_folder
    try:
        freeze(str(run_dir), board_date=board_date,
               generation_id=generation_id,
               owner_claim=owner_claim, booked_rows=booked_rows)
    except frozen_booking_receipt.ReceiptRefused as exc:
        _refuse(str(exc))
    check = receipt_problems or \
        frozen_booking_receipt.delivery_receipt_problems
    problems = check(str(run_dir), board_date=board_date,
                     generation_id=generation_id)
    if problems:
        _refuse("; ".join(problems))
    send = send or booking_delivery_caller.send_board_once
    kwargs = {key: value for key, value in payload.items()
              if key not in ("owner_claim", "board_date",
                             "generation_id")}
    kwargs.update({"board_date": board_date,
                   "generation_id": generation_id})
    return send(str(run_dir), **kwargs)
