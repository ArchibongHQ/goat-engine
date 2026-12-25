"""Delivery receipts record: the writer the final gate reads.

The final acceptance gate judges a delivered board from
delivery_receipts.json in the run folder. It needs one sent board
or correction receipt on Telegram, WhatsApp and main carrying the
same declared correction identity, the Telegram correction
superseding the prior withheld message, cancelled codes named do
not use, and Feeling Lucky sent once, on WhatsApp only, proven
last.

This module is the one writer and reader. It records receipts
after a send has happened. It never sends, books or delivers
anything itself, and it never stores Feeling Lucky text or code:
a Feeling Lucky receipt keeps only a hash of any text handed in,
so the code cannot sit in this file even if a caller passes the
whole message.

Integrity rules, from the QA security review of 24 Dec 2026:
the declaration is frozen once the first sent receipt lands, so
the prior withheld message and cancelled codes cannot change
under receipts already recorded. A sent board receipt must carry
the declared correction, a message identifier and the board
text, and the Telegram receipt must supersede the declared
prior withheld message. Feeling Lucky unlocks only on sent
board receipts matching that same declared correction on all
three channels. Every load validates the full entry schema.
Writes hold a file lock across load, change and write, then use
the shared atomic writer with unique staging, owner-only
permissions and file and folder sync, so concurrent channel
recorders cannot lose each other.

An exact repeat of a sent receipt returns the recorded receipt
and appends nothing, so a retry after an ambiguous result
cannot double record. A conflicting second sent receipt for the
same channel, kind and correction is refused, including a
repeat that changes the superseded message.

CLI, for the coordinator after each real send:
  python3 delivery_receipts.py declare --run-dir DIR \
      --correction-id ID --prior-withheld-message-id 205 \
      --cancelled-code CODE [--cancelled-code CODE]
  python3 delivery_receipts.py record --run-dir DIR \
      --channel telegram --kind correction --correction-id ID \
      --message-id ID --supersedes-message-id 205 \
      --text-file PATH
Text comes from a file so codes in the board text never sit in a
command line.
"""
import argparse
import fcntl
import glob
import hashlib
import json
import os
import re
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import booking_journal
import board_generation

SCHEMA = "delivery-receipts-v1"
FILENAME = "delivery_receipts.json"
CHANNELS = ("telegram", "whatsapp", "main")
KINDS = ("board", "correction", "all_fixtures", "feeling_lucky",
         "withheld")
BOARD_KINDS = ("board", "correction")
STATUSES = ("sent", "failed")
WAT = timezone(timedelta(hours=1))


class ReceiptError(ValueError):
    """A receipt record that must not be written or trusted."""


def _path(path_or_run_dir):
    path = str(path_or_run_dir)
    if os.path.isdir(path) or not path.endswith(".json"):
        return os.path.join(path, FILENAME)
    return path


def correction_declarations(doc):
    """All correction declarations in order, legacy files included.

    The first schema declared one correction at the top level. A
    board can need a second correction after the first has sent, so
    newer files also carry a corrections list. The top level fields
    remain the latest declaration for older readers, while every
    receipt is judged against its own declaration.
    """
    rows = (doc or {}).get("corrections")
    if isinstance(rows, list) and rows:
        return [dict(row) for row in rows if isinstance(row, dict)]
    correction = (doc or {}).get("correction_id")
    if correction:
        return [{
            "correction_id": correction,
            "prior_withheld_message_id":
                doc.get("prior_withheld_message_id"),
            "cancelled_codes": list(doc.get("cancelled_codes") or []),
            "generation_id": doc.get("generation_id"),
            "generation_conflict": doc.get("generation_conflict"),
        }]
    return []


def _declaration_for(doc, correction_id):
    for row in correction_declarations(doc):
        if row.get("correction_id") == correction_id:
            return row
    return None


def _validate_doc(doc, path):
    def bad(why):
        raise ReceiptError(
            "delivery receipts at %s are corrupt: %s" % (path, why))

    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        bad("no %s schema" % SCHEMA)
    correction = doc.get("correction_id")
    if correction is not None and not (
            isinstance(correction, str) and correction.strip()):
        bad("correction_id is not a name")
    prior = doc.get("prior_withheld_message_id")
    if prior is not None and not (
            isinstance(prior, int) and not isinstance(prior, bool)):
        bad("prior_withheld_message_id is not a message number")
    cancelled = doc.get("cancelled_codes")
    if not isinstance(cancelled, list) or not all(
            isinstance(code, str) and code for code in cancelled):
        bad("cancelled_codes is not a list of codes")
    top_generation = doc.get("generation_id")
    if top_generation is not None and not \
            board_generation.valid_generation_id(top_generation):
        bad("generation_id is not a valid board generation identity")
    corrections = doc.get("corrections")
    declarations = {}
    if corrections is not None:
        if not isinstance(corrections, list):
            bad("corrections is not a list")
        for index, row in enumerate(corrections):
            where = "correction %d" % index
            if not isinstance(row, dict):
                bad("%s is not a record" % where)
            name = row.get("correction_id")
            if not isinstance(name, str) or not name.strip():
                bad("%s correction_id is not a name" % where)
            if name in declarations:
                bad("%s correction_id repeats" % where)
            row_prior = row.get("prior_withheld_message_id")
            if row_prior is not None and not (
                    isinstance(row_prior, int)
                    and not isinstance(row_prior, bool)):
                bad("%s prior_withheld_message_id is not a message "
                    "number" % where)
            row_cancelled = row.get("cancelled_codes")
            if not isinstance(row_cancelled, list) or not all(
                    isinstance(code, str) and code
                    for code in row_cancelled):
                bad("%s cancelled_codes is not a list of codes" % where)
            if not set(row_cancelled).issubset(set(cancelled)):
                bad("%s cancelled codes are missing from the "
                    "top level union" % where)
            row_generation = row.get("generation_id")
            if row_generation is not None and not \
                    board_generation.valid_generation_id(row_generation):
                bad("%s generation_id is not a valid board "
                    "generation identity" % where)
            declarations[name] = row
        if corrections:
            latest = corrections[-1]
            if correction != latest.get("correction_id"):
                bad("top level correction_id is not the latest "
                    "declared correction")
            if prior != latest.get("prior_withheld_message_id"):
                bad("top level prior withheld message is not the "
                    "latest declared correction prior")
            if top_generation != latest.get("generation_id"):
                bad("top level generation_id is not the latest "
                    "declared correction generation")
    if not declarations and correction:
        declarations[correction] = {
            "correction_id": correction,
            "prior_withheld_message_id": prior,
            "cancelled_codes": cancelled,
            "generation_id": top_generation,
        }
    receipts = doc.get("receipts")
    if not isinstance(receipts, list):
        bad("receipts is not a list")
    sequences = set()
    sent_withheld_channels = set()
    for index, receipt in enumerate(receipts):
        where = "receipt %d" % index
        if not isinstance(receipt, dict):
            bad("%s is not a record" % where)
        if receipt.get("channel") not in CHANNELS:
            bad("%s channel is unknown" % where)
        if receipt.get("kind") not in KINDS:
            bad("%s kind is unknown" % where)
        if receipt.get("status") not in STATUSES:
            bad("%s status is unknown" % where)
        sequence = receipt.get("sequence")
        if not isinstance(sequence, int) \
                or isinstance(sequence, bool) or sequence < 1:
            bad("%s sequence is not a count" % where)
        if sequence in sequences:
            bad("%s sequence repeats" % where)
        sequences.add(sequence)
        for key in ("correction_id", "message_id", "text",
                    "text_sha256", "sent_at"):
            value = receipt.get(key)
            if value is not None and not isinstance(value, str):
                bad("%s %s is not text" % (where, key))
        supersedes = receipt.get("supersedes_message_id")
        if supersedes is not None and not (
                isinstance(supersedes, int)
                and not isinstance(supersedes, bool)):
            bad("%s supersedes_message_id is not a number" % where)
        if receipt.get("kind") in ("feeling_lucky",
                                   "all_fixtures", "withheld") \
                and receipt.get("text"):
            bad("%s stores %s text; hash only"
                % (where, receipt.get("kind")))
        if receipt.get("text") and receipt.get("text_sha256"):
            actual_hash = hashlib.sha256(
                str(receipt["text"]).encode("utf-8")).hexdigest()
            if actual_hash != str(receipt["text_sha256"]).lower():
                bad("%s stored text does not match its text hash"
                    % where)
        if receipt.get("status") == "sent":
            # Sent invariants bind planted and legacy files too,
            # not only the writer path: a hand-written record
            # must not unlock Feeling Lucky or pass the gate.
            kind = receipt.get("kind")
            declaration = declarations.get(receipt.get("correction_id"))
            if kind in BOARD_KINDS:
                if declaration is None:
                    bad("%s sent board receipt does not carry "
                        "a declared correction" % where)
                if not receipt.get("message_id"):
                    bad("%s sent board receipt carries no "
                        "message identifier" % where)
                if not (receipt.get("text")
                        or receipt.get("text_sha256")):
                    bad("%s sent board receipt carries no "
                        "board text or text hash" % where)
                row_prior = declaration.get(
                    "prior_withheld_message_id")
                if receipt.get("channel") == "telegram" \
                        and row_prior is not None and receipt.get(
                            "supersedes_message_id") != row_prior:
                    bad("%s Telegram receipt does not supersede "
                        "the declared prior withheld message"
                        % where)
            elif kind == "feeling_lucky":
                if receipt.get("channel") != "whatsapp":
                    bad("%s Feeling Lucky receipt is not "
                        "WhatsApp only" % where)
                if declaration is None:
                    bad("%s Feeling Lucky receipt does not carry "
                        "a declared correction" % where)
            elif kind == "all_fixtures" and declarations \
                    and declaration is None:
                bad("%s all-fixtures receipt does not carry "
                    "the declared correction" % where)
            elif kind == "withheld":
                # Lane 131: a sent withheld receipt proves the
                # exact page bytes sent, by hash only. One sent
                # withheld receipt per channel is the identity,
                # whatever the correction declaration timing: a
                # receipt recorded before declaration carries no
                # correction name, one recorded after carries
                # the declared name, and no other name is lawful.
                # A planted record outside those rules proves
                # nothing and must not stand as delivery proof.
                if not receipt.get("message_id"):
                    bad("%s sent withheld receipt carries no "
                        "message identifier" % where)
                digest = receipt.get("text_sha256") or ""
                if not re.fullmatch(r"[0-9a-f]{64}", digest):
                    bad("%s sent withheld receipt page hash is "
                        "not a full hash of page bytes" % where)
                named = receipt.get("correction_id")
                if named is not None and named not in declarations:
                    bad("%s sent withheld receipt carries a "
                        "correction name that was never declared"
                        % where)
                if receipt.get("supersedes_message_id") \
                        is not None:
                    bad("%s sent withheld receipt claims to "
                        "supersede a message; a withheld page "
                        "supersedes nothing" % where)
                channel = receipt.get("channel")
                if channel in sent_withheld_channels:
                    bad("%s is a second sent withheld receipt "
                        "for %s; one per channel only"
                        % (where, channel))
                sent_withheld_channels.add(channel)
    return doc


def load_delivery_receipts(path_or_run_dir):
    """Read the record. Missing returns None, corrupt raises."""
    path = _path(path_or_run_dir)
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ReceiptError(
            "delivery receipts unreadable at %s: %s" % (path, exc))
    return _validate_doc(doc, path)


def _safe_conflict_label(conflict):
    """Hash prefix label for generation conflict text.

    Conflict text embeds raw generation values from source
    artefacts. The merged receipts document is copied into
    Feeling Lucky records and printed by gates, so the merge
    carries shape, length class and a hash prefix label only.
    The prefix is a label, never an identity decision.
    """
    digest = hashlib.sha256(
        str(conflict).encode("utf-8", "replace")).hexdigest()
    return ("generation conflict sha256:%s (%s)"
            % (digest[:12],
               booking_journal.safe_value_label(conflict)))


def _deep_sanitise_conflicts(value):
    """Copy with every generation_conflict value labelled.

    Validation does not close extra fields, so a receipt row
    own generation_conflict and nested subrecords inside
    correction and receipt rows reach the merge verbatim.
    Labelling only the top level and declaration row field
    left those raw. Every truthy generation_conflict anywhere
    inside merged declarations and receipts goes through the
    one helper; falsy shapes and every other key keep their
    value, so truthiness and legitimate fields such as board
    text and cancelled codes are unchanged. Other extra keys
    are inert source data no merged consumer searches or
    prints by name; generation_conflict is the one key the
    gates search anywhere, so it is the one deep-sanitised.
    The copy also stops the merge mutating source rows.

    Iterative with an explicit stack, matching the two conflict
    searchers: planted nesting depth that JSON parse, search,
    and dump each handle must merge labelled, not crash gate
    and Feeling readers with RecursionError. A direct cycle
    cannot arrive through JSON; it is refused by name instead
    of looping, while a shared subrecord copied twice stays
    two copies, as the recursive form made.
    """
    if not isinstance(value, (dict, list, tuple)):
        return value
    root = {} if isinstance(value, dict) else []
    active = set()
    stack = [(value, root, False)]
    while stack:
        source, target, exiting = stack.pop()
        if exiting:
            active.discard(id(source))
            continue
        if id(source) in active:
            raise ReceiptError(
                "receipts record has a cyclic nested value")
        active.add(id(source))
        stack.append((source, target, True))
        if isinstance(source, dict):
            items = source.items()
        else:
            target.extend([None] * len(source))
            items = enumerate(source)
        for key, item in items:
            if (isinstance(source, dict)
                    and key == "generation_conflict" and item):
                target[key] = _safe_conflict_label(item)
            elif isinstance(item, (dict, list, tuple)):
                child = {} if isinstance(item, dict) else []
                target[key] = child
                stack.append((item, child, False))
            else:
                target[key] = item
    return root


def load_delivery_receipts_set(path_or_run_dir):
    """Read canonical receipts plus legacy correction sibling files.

    Before multi correction files existed, a second correction was
    written beside the first as delivery_receipts_correction2.json.
    Acceptance must judge the whole delivered history, so this
    reader merges every such sibling into one validated record.
    Receipt order is sent time first, then source file and original
    sequence. Exact duplicate receipts across files count once.
    """
    canonical = _path(path_or_run_dir)
    folder = os.path.dirname(os.path.abspath(canonical))
    paths = []
    if os.path.exists(canonical):
        paths.append(canonical)
    for path in sorted(glob.glob(os.path.join(
            folder, "delivery_receipts_correction*.json"))):
        if os.path.abspath(path) != os.path.abspath(canonical):
            paths.append(path)
    if not paths:
        return None
    declarations = []
    declaration_by_id = {}
    generation_conflicts = []
    cancelled = []
    receipts = []
    seen_receipts = {}
    explicit_declaration_ids = set()
    for path in paths:
        doc = load_delivery_receipts(path)
        conflict = board_generation.find_generation_conflict(
            doc, os.path.basename(path))
        if conflict:
            generation_conflicts.append(
                "%s.generation_conflict: %s"
                % (os.path.basename(path),
                   _safe_conflict_label(conflict)))
        explicit_rows = {
            row.get("correction_id"): row
            for row in (doc.get("corrections") or [])
            if isinstance(row, dict) and row.get("correction_id")}
        for row in correction_declarations(doc):
            name = row["correction_id"]
            is_explicit = name in explicit_rows
            existing = declaration_by_id.get(name)
            if existing is None:
                declaration_by_id[name] = dict(row)
                declarations.append(declaration_by_id[name])
                if is_explicit:
                    explicit_declaration_ids.add(name)
            else:
                prior = existing.get("prior_withheld_message_id")
                incoming_prior = row.get(
                    "prior_withheld_message_id")
                if (prior is not None and incoming_prior is not None
                        and str(prior) != str(incoming_prior)):
                    raise ReceiptError(
                        "delivery receipts declare a correction "
                        "(%s) with different prior withheld "
                        "messages in %s"
                        % (booking_journal.safe_value_label(name),
                           path))
                if prior is None and incoming_prior is not None:
                    existing["prior_withheld_message_id"] = incoming_prior
                existing_generation = existing.get("generation_id")
                incoming_generation = row.get("generation_id")
                if existing_generation and incoming_generation and \
                        existing_generation != incoming_generation:
                    raise ReceiptError(
                        "delivery receipts declare a correction "
                        "(%s) with different board generations "
                        "in %s"
                        % (booking_journal.safe_value_label(name),
                           path))
                if not existing_generation and incoming_generation:
                    existing["generation_id"] = incoming_generation
                # A conflict arriving only in a later sibling
                # file must reach the existing row too, or the
                # row reads falsy beside a truthy top level.
                # The deep sanitise below labels it.
                if not existing.get("generation_conflict") \
                        and row.get("generation_conflict"):
                    existing["generation_conflict"] = \
                        row["generation_conflict"]
                # A legacy sibling file carries the cancelled code
                # union at top level, so its declaration for a later
                # correction appears to cancel older codes again.
                # The canonical per correction row is the exact
                # declaration when one exists. The top level union
                # below still keeps every cancelled code.
                if is_explicit and name not in explicit_declaration_ids:
                    existing["cancelled_codes"] = list(
                        row.get("cancelled_codes") or [])
                    explicit_declaration_ids.add(name)
                elif not is_explicit and name not in explicit_declaration_ids:
                    merged_codes = list(
                        existing.get("cancelled_codes") or [])
                    for code in row.get("cancelled_codes") or []:
                        if code not in merged_codes:
                            merged_codes.append(code)
                    existing["cancelled_codes"] = merged_codes
            for code in row.get("cancelled_codes") or []:
                if code not in cancelled:
                    cancelled.append(code)
        for code in doc.get("cancelled_codes") or []:
            if code not in cancelled:
                cancelled.append(code)
        for receipt in doc.get("receipts") or []:
            if receipt.get("message_id"):
                identity = (
                    receipt.get("channel"), receipt.get("kind"),
                    receipt.get("correction_id"),
                    str(receipt.get("message_id")),
                    receipt.get("status"))
            else:
                identity_row = {
                    key: value for key, value in receipt.items()
                    if key not in ("sequence", "source_file",
                                   "source_sequence")}
                identity = json.dumps(identity_row, sort_keys=True)
            existing = seen_receipts.get(identity)
            if existing is not None:
                # The same send can be stored with text in the
                # canonical file and hash only in a legacy sibling.
                # Channel, kind, correction, message identifier and
                # status identify the send. Prefer the canonical
                # row, which is read first. A different superseded
                # message or text hash is a genuine conflict.
                def effective_hash(row):
                    if row.get("text_sha256"):
                        return str(row["text_sha256"]).lower()
                    if row.get("text"):
                        return hashlib.sha256(
                            str(row["text"]).encode("utf-8")).hexdigest()
                    return None

                comparisons = (
                    ("supersedes_message_id",
                     existing.get("supersedes_message_id"),
                     receipt.get("supersedes_message_id")),
                    ("text_sha256", effective_hash(existing),
                     effective_hash(receipt)))
                old_sent = existing.get("sent_at")
                new_sent = receipt.get("sent_at")
                if old_sent and new_sent and str(old_sent) != str(new_sent):
                    try:
                        from datetime import datetime as _datetime
                        same_sent = _datetime.fromisoformat(
                            str(old_sent).replace("Z", "+00:00")) == \
                            _datetime.fromisoformat(
                                str(new_sent).replace("Z", "+00:00"))
                    except ValueError:
                        same_sent = False
                    if not same_sent:
                        raise ReceiptError(
                            "delivery receipts disagree on sent_at "
                            "for a %s %s receipt (correction %s, "
                            "message %s)"
                            % (receipt.get("channel"),
                               receipt.get("kind"),
                               booking_journal.safe_value_label(
                                   receipt.get("correction_id")),
                               booking_journal.safe_value_label(
                                   receipt.get("message_id"))))
                for field, old_value, new_value in comparisons:
                    if (old_value is not None and new_value is not None
                            and str(old_value) != str(new_value)):
                        raise ReceiptError(
                            "delivery receipts disagree on %s "
                            "for a %s %s receipt (correction %s, "
                            "message %s)"
                            % (field, receipt.get("channel"),
                               receipt.get("kind"),
                               booking_journal.safe_value_label(
                                   receipt.get("correction_id")),
                               booking_journal.safe_value_label(
                                   receipt.get("message_id"))))
                continue
            row = dict(receipt)
            row["source_file"] = os.path.basename(path)
            row["source_sequence"] = receipt.get("sequence")
            seen_receipts[identity] = row
            receipts.append(row)
    receipts.sort(key=lambda row: (
        str(row.get("sent_at") or ""),
        str(row.get("source_file") or ""),
        row.get("source_sequence") or 0))
    for index, receipt in enumerate(receipts, 1):
        receipt["sequence"] = index
    first_sent = {}
    for receipt in receipts:
        correction = receipt.get("correction_id")
        if correction and correction not in first_sent:
            first_sent[correction] = str(receipt.get("sent_at") or "")
    declarations = [row for _index, row in sorted(
        enumerate(declarations),
        key=lambda item: (
            first_sent.get(item[1]["correction_id"], "~"), item[0]))]
    declarations = [_deep_sanitise_conflicts(row)
                    for row in declarations]
    receipts = [_deep_sanitise_conflicts(row) for row in receipts]
    latest = declarations[-1] if declarations else {}
    merged = {
        "schema": SCHEMA,
        "correction_id": latest.get("correction_id"),
        "prior_withheld_message_id":
            latest.get("prior_withheld_message_id"),
        "generation_id": latest.get("generation_id"),
        "generation_conflict": (
            "; ".join(generation_conflicts)
            if generation_conflicts else None),
        "cancelled_codes": cancelled,
        "corrections": declarations,
        "receipts": receipts,
        "source_files": [os.path.basename(path) for path in paths],
    }
    return _validate_doc(merged, canonical)


def cross_check_tombstones(receipts_doc, journal_docs):
    """Receipts cancellations against journal tombstones.

    Both directions, for the receipts generation: every
    cancelled code in the receipts has a tombstone in the
    checked journals, and every tombstone for that generation,
    or with null generation, is named in the receipts cancelled
    codes. An absent receipts generation checks every
    tombstone, because absence blocks wider, never narrower.
    Failures name the category where a journal proves it and
    hash prefixes only; the raw code never appears. A
    pre-repair cancellation recorded only in receipts fails
    this check until a tombstone is written from proven
    category, generation and leg set records. Nobody backfills
    a tombstone by guessing those fields."""
    receipts_doc = receipts_doc or {}
    cancelled = list(receipts_doc.get("cancelled_codes") or [])
    for row in receipts_doc.get("corrections") or []:
        if isinstance(row, dict):
            for code in row.get("cancelled_codes") or []:
                if code not in cancelled:
                    cancelled.append(code)
    cancelled_hashes = {}
    for code in cancelled:
        try:
            cancelled_hashes[booking_journal.code_hash(code)] = code
        except ValueError:
            cancelled_hashes[None] = code
    tombstones = []
    shape_failures = []
    category_by_hash = {}
    for doc in journal_docs or []:
        if not isinstance(doc, dict):
            continue
        for entry in (doc.get("slips") or {}).values():
            if isinstance(entry, dict) and entry.get("code"):
                try:
                    digest = booking_journal.code_hash(
                        entry["code"])
                except ValueError:
                    continue
                if entry.get("category"):
                    category_by_hash[digest] = entry["category"]
        try:
            rows = booking_journal.validate_tombstones(doc)
        except ValueError as exc:
            # A present non-list, null included, names a
            # failure here instead of silently reading empty
            # (lane751 low). The message carries shape only.
            shape_failures.append(str(exc))
            rows = []
        for row in rows:
            tombstones.append(row)
            if row.get("category"):
                category_by_hash[row.get("code_hash")] = \
                    row["category"]
    failures = list(shape_failures)
    tombstone_hashes = {row.get("code_hash")
                        for row in tombstones}
    for digest in cancelled_hashes:
        if digest is None:
            failures.append(
                "receipts cancelled code is not a valid booking "
                "code and has no tombstone")
        elif digest not in tombstone_hashes:
            category = category_by_hash.get(digest)
            failures.append(
                "cancelled code hash %s%s has no tombstone in "
                "the checked journals; a pre-repair cancellation "
                "fails this check until a tombstone is written "
                "from proven records, never backfilled by "
                "guessing" % (
                    digest[:12],
                    " category %s"
                    % booking_journal.safe_category_label(category)
                    if category else ""))
    generation = receipts_doc.get("generation_id")
    for row in tombstones:
        row_generation = row.get("generation_id")
        if generation and row_generation is not None \
                and row_generation != generation:
            continue
        if row.get("code_hash") not in cancelled_hashes:
            failures.append(
                "tombstone category %s code hash %s leg set "
                "hash %s %s is not named in the "
                "receipts cancelled codes" % (
                    booking_journal.safe_category_label(
                        row.get("category")),
                    str(row.get("code_hash"))[:12],
                    str(row.get("leg_set_hash"))[:12],
                    booking_journal.safe_generation_label(
                        row_generation)))
    return failures


def empty_doc():
    return {"schema": SCHEMA, "correction_id": None,
            "prior_withheld_message_id": None,
            "generation_id": None,
            "cancelled_codes": [], "corrections": [],
            "receipts": []}


def _load_or_new(path):
    doc = load_delivery_receipts(path)
    return doc if doc is not None else empty_doc()


@contextmanager
def _locked(path):
    """One writer at a time across load, change and write."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd = os.open(path + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _write(path, doc):
    booking_journal.atomic_write_json(path, doc)
    return doc


def _alternate_identity_problem(doc, target_generation=None):
    """Differing generation identities retained in one document.

    Alternate identity keys are lawful only when they agree with
    the generation_id in the same record. A top level alternate
    value must also agree with the top level generation_id.
    """
    top = doc.get("generation_id") if isinstance(doc, dict) else None
    stack = [doc]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            values = {str(current[key]) for key in
                      board_generation.GENERATION_KEYS
                      if current.get(key) not in (None, "")}
            if len(values) > 1:
                return ("one delivery record carries conflicting "
                        "generation identities: %s"
                        % ", ".join(
                            booking_journal.safe_generation_label(
                                value)
                            for value in sorted(values)))
            if current.get("generation_id") in (None, ""):
                for key in board_generation.GENERATION_KEYS[1:]:
                    value = current.get(key)
                    if value not in (None, "") and (
                            target_generation in (None, "")
                            or str(value)
                            != str(target_generation)):
                        return (
                            "delivery record alternate generation "
                            "identity %s differs from %s" % (
                                booking_journal
                                .safe_generation_label(value),
                                booking_journal
                                .safe_generation_label(
                                    target_generation)))
            stack.extend(current.values())
        elif isinstance(current, (list, tuple)):
            stack.extend(current)
    if isinstance(doc, dict):
        for key in board_generation.GENERATION_KEYS[1:]:
            value = doc.get(key)
            if value not in (None, "") and top not in (None, "") \
                    and str(value) != str(top):
                return ("delivery document alternate generation "
                        "identity %s differs from %s"
                        % (booking_journal.safe_generation_label(
                               value),
                           booking_journal.safe_generation_label(
                               top)))
    return None


def _strip_alternate_identity_keys(value):
    stack = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            for key in board_generation.GENERATION_KEYS[1:]:
                current.pop(key, None)
            stack.extend(current.values())
        elif isinstance(current, (list, tuple)):
            stack.extend(current)
    return value


def declare_correction(path_or_run_dir, *, correction_id,
                       prior_withheld_message_id=None,
                       cancelled_codes=(), generation_id=None):
    """Declare one correction every channel must carry.

    A second correction may be declared after the first sends.
    Before a sent receipt for that correction, its declaration may
    be completed. Once its first sent receipt lands it is frozen:
    the same declaration again is a no-op, and any change to its
    prior withheld message or cancelled codes is refused, so
    recorded receipts can never be re-pointed at another board."""
    if not str(correction_id or "").strip():
        raise ReceiptError("correction_id is required")
    correction_id = str(correction_id)
    if prior_withheld_message_id is not None and not (
            isinstance(prior_withheld_message_id, int)
            and not isinstance(prior_withheld_message_id, bool)):
        raise ReceiptError(
            "prior_withheld_message_id is not a message number")
    cancelled = list(cancelled_codes or ())
    if not all(isinstance(code, str) and code.strip()
               for code in cancelled):
        raise ReceiptError(
            "cancelled codes must be non-empty code text")
    if generation_id is not None and not \
            board_generation.valid_generation_id(generation_id):
        raise ReceiptError(
            "generation_id is not a valid board generation identity")
    path = _path(path_or_run_dir)
    run_dir = os.path.dirname(os.path.abspath(path))
    try:
        source_generation = board_generation.resolve_from_files(
            run_dir,
            ("verdicts.json", "slips.json", "arbiter_record.json"))
    except board_generation.GenerationConflict as exc:
        # From None: the message is sanitised, and the chain
        # must not print the raw conflict text in a traceback.
        raise ReceiptError(
            "board generation identity conflict in source "
            "artefacts (%s)"
            % booking_journal.safe_value_label(str(exc))) from None
    if generation_id and source_generation and \
            generation_id != source_generation:
        raise ReceiptError(
            "declared %s does not match the current board %s"
            % (booking_journal.safe_generation_label(generation_id),
               booking_journal.safe_generation_label(
                   source_generation)))
    resolved_generation = generation_id or source_generation
    with _locked(path):
        doc = _load_or_new(path)
        conflict = board_generation.find_generation_conflict(doc)
        if conflict:
            raise ReceiptError(
                "delivery record records a generation conflict; "
                "refusing to declare a correction beside it "
                "(conflict text %s)"
                % booking_journal.safe_value_label(conflict))
        alternate = _alternate_identity_problem(
            doc, resolved_generation or doc.get("generation_id"))
        if alternate:
            raise ReceiptError(
                "delivery record generation identity is not "
                "proven; refusing to declare beside it: %s"
                % alternate)
        _strip_alternate_identity_keys(doc)
        declarations = correction_declarations(doc)
        existing = _declaration_for(doc, correction_id)
        sent_for_existing = [r for r in doc["receipts"]
                             if r.get("status") == "sent"
                             and r.get("correction_id") == correction_id]
        if existing is not None:
            if sent_for_existing:
                if prior_withheld_message_id is not None and \
                        prior_withheld_message_id != existing.get(
                            "prior_withheld_message_id"):
                    raise ReceiptError(
                        "declaration is frozen by sent receipts; "
                        "prior withheld message cannot change")
                if cancelled and cancelled != list(
                        existing.get("cancelled_codes") or []):
                    raise ReceiptError(
                        "declaration is frozen by sent receipts; "
                        "cancelled codes cannot change")
                if generation_id is not None and generation_id != \
                        existing.get("generation_id"):
                    raise ReceiptError(
                        "declaration is frozen by sent receipts; "
                        "board generation cannot change")
                return doc
            if prior_withheld_message_id is not None:
                existing["prior_withheld_message_id"] = \
                    prior_withheld_message_id
            merged_codes = list(existing.get("cancelled_codes") or [])
            for code in cancelled:
                if code not in merged_codes:
                    merged_codes.append(code)
            existing["cancelled_codes"] = merged_codes
            if resolved_generation:
                existing["generation_id"] = resolved_generation
            declarations = [existing if row.get("correction_id") ==
                            correction_id else row
                            for row in declarations]
        else:
            # Legacy planted all-fixtures receipts may predate the
            # declaration. Adopting that exact correction preserves
            # the old repair path; sent board receipts still fail
            # load validation until a declaration exists.
            declarations.append({
                "correction_id": correction_id,
                "prior_withheld_message_id": prior_withheld_message_id,
                "cancelled_codes": list(cancelled),
                "generation_id": resolved_generation,
            })
        latest = declarations[-1]
        doc["corrections"] = declarations
        doc["correction_id"] = latest["correction_id"]
        doc["prior_withheld_message_id"] = latest.get(
            "prior_withheld_message_id")
        doc["generation_id"] = latest.get("generation_id")
        merged = []
        for row in declarations:
            for code in row.get("cancelled_codes") or []:
                if code not in merged:
                    merged.append(code)
        for code in doc.get("cancelled_codes") or []:
            if code not in merged:
                merged.append(code)
        doc["cancelled_codes"] = merged
        return _write(path, doc)

def _board_gate_missing(doc, correction_id=None):
    """Channels still missing a sent board receipt that matches
    one declared correction, with a message identifier, and for
    Telegram that correction superseded withheld message."""
    declared = correction_id or doc.get("correction_id")
    declaration = _declaration_for(doc, declared) or {}
    prior = declaration.get("prior_withheld_message_id")
    have = set()
    for receipt in doc["receipts"]:
        if receipt.get("status") != "sent" \
                or receipt.get("kind") not in BOARD_KINDS:
            continue
        if not declared \
                or receipt.get("correction_id") != declared:
            continue
        if not receipt.get("message_id"):
            continue
        if receipt.get("channel") == "telegram" \
                and prior is not None \
                and receipt.get("supersedes_message_id") != prior:
            continue
        have.add(receipt.get("channel"))
    return [channel for channel in CHANNELS if channel not in have]


def record_receipt(path_or_run_dir, *, channel, kind,
                   status="sent", correction_id=None, text=None,
                   message_id=None, supersedes_message_id=None,
                   sent_at=None):
    """Append one receipt after a real send. Returns the receipt.

    A sent board receipt must match the declared correction and
    carry a message identifier and the board text; the Telegram
    receipt must supersede the declared prior withheld message.
    Feeling Lucky text is never stored, only its hash. Feeling
    Lucky must be WhatsApp, once, and after sent board receipts
    matching the declared correction on all three channels. An
    exact repeat returns the recorded receipt unchanged; a
    conflicting second sent receipt raises."""
    channel = str(channel or "").strip().lower()
    kind = str(kind or "").strip().lower()
    status = str(status or "").strip().lower()
    if channel not in CHANNELS:
        raise ReceiptError(
            "unknown delivery channel (%s)"
            % booking_journal.safe_value_label(channel))
    if kind not in KINDS:
        raise ReceiptError(
            "unknown delivery kind (%s)"
            % booking_journal.safe_value_label(kind))
    if status not in STATUSES:
        raise ReceiptError(
            "unknown delivery status (%s)"
            % booking_journal.safe_value_label(status))
    if supersedes_message_id is not None and not (
            isinstance(supersedes_message_id, int)
            and not isinstance(supersedes_message_id, bool)):
        raise ReceiptError(
            "supersedes_message_id is not a message number")
    # Boundary types match the loader, so the writer can never
    # write a file its own loader then calls corrupt.
    if text is not None and not isinstance(text, str):
        raise ReceiptError("receipt text is not text")
    if sent_at is not None and not isinstance(sent_at, str):
        raise ReceiptError("receipt sent_at is not text")
    if message_id is not None and not isinstance(
            message_id, (str, int)) or isinstance(
            message_id, bool):
        raise ReceiptError("receipt message_id is not an identifier")
    if correction_id is not None and not isinstance(
            correction_id, (str, int)) or isinstance(
            correction_id, bool):
        raise ReceiptError("receipt correction_id is not a name")
    path = _path(path_or_run_dir)
    with _locked(path):
        doc = _load_or_new(path)
        conflict = board_generation.find_generation_conflict(doc)
        if conflict:
            raise ReceiptError(
                "delivery record records a generation conflict; "
                "refusing to record a receipt beside it "
                "(conflict text %s)"
                % booking_journal.safe_value_label(conflict))
        _declaration = _declaration_for(
            doc, str(correction_id) if correction_id
            else doc.get("correction_id"))
        alternate = _alternate_identity_problem(
            doc, doc.get("generation_id")
            or (_declaration or {}).get("generation_id"))
        if alternate:
            raise ReceiptError(
                "delivery record generation identity is not "
                "proven; refusing to record a receipt beside "
                "it: %s" % alternate)
        _strip_alternate_identity_keys(doc)
        declared = doc.get("correction_id")
        correction_id = str(correction_id) if correction_id \
            else declared
        declaration = _declaration_for(doc, correction_id)
        if correction_id and declaration is None:
            raise ReceiptError(
                "receipt correction (%s) is not declared; "
                "declare that correction before recording its "
                "receipts"
                % booking_journal.safe_value_label(correction_id))
        if status == "sent" and kind in BOARD_KINDS + (
                "feeling_lucky", "all_fixtures"):
            if declaration is None:
                raise ReceiptError(
                    "no correction declared; declare the correction "
                    "before recording sent receipts")
        if status == "sent" and kind in BOARD_KINDS:
            if not message_id:
                raise ReceiptError(
                    "sent board receipt on %s carries no message "
                    "identifier" % channel)
            if not text:
                raise ReceiptError(
                    "sent board receipt on %s carries no board "
                    "text" % channel)
            prior = (declaration or {}).get(
                "prior_withheld_message_id")
            if channel == "telegram" and prior is not None \
                    and supersedes_message_id != prior:
                raise ReceiptError(
                    "Telegram board receipt must supersede prior "
                    "withheld message %s" % prior)
            if supersedes_message_id is not None \
                    and prior is not None \
                    and supersedes_message_id != prior:
                raise ReceiptError(
                    "board receipt supersedes %s, not the declared "
                    "prior withheld message %s"
                    % (supersedes_message_id, prior))
        if status == "sent" and kind == "all_fixtures" \
                and not message_id:
            raise ReceiptError(
                "sent all-fixtures receipt carries no message "
                "identifier")
        if kind == "withheld" and correction_id \
                and not declared:
            raise ReceiptError(
                "withheld receipt names a correction (%s) "
                "before any correction was declared"
                % booking_journal.safe_value_label(correction_id))
        if kind == "withheld" \
                and supersedes_message_id is not None:
            raise ReceiptError(
                "withheld receipt supersedes nothing; the "
                "superseded withheld message belongs on the "
                "Telegram correction receipt")
        if status == "sent" and kind == "withheld":
            # Lane 131: declare the receipt against the current
            # page bytes. The hash recorded is the hash of the
            # exact text handed in, so handing in the current
            # withheld.html binds event, notice and receipt to
            # one hash. Edited bytes under the same channel
            # conflict below and are refused.
            if not message_id:
                raise ReceiptError(
                    "sent withheld receipt on %s carries no "
                    "message identifier" % channel)
            if not text:
                raise ReceiptError(
                    "sent withheld receipt on %s carries no "
                    "page text to hash" % channel)
        # Feeling Lucky and all-fixtures text is never stored,
        # only its hash: a mislabelled Feeling Lucky message
        # cannot park its code in this file under either kind.
        stored_text = None if kind in (
            "feeling_lucky", "all_fixtures", "withheld") else text
        text_hash = None
        if text:
            text_hash = hashlib.sha256(
                str(text).encode("utf-8")).hexdigest()
        receipt = {
            "channel": channel, "kind": kind, "status": status,
            "correction_id": correction_id,
            "message_id": str(message_id) if message_id else None,
            "supersedes_message_id": supersedes_message_id,
            "text": stored_text,
            "text_sha256": text_hash,
            "sent_at": sent_at or datetime.now(WAT).isoformat(),
        }
        sent = [r for r in doc["receipts"]
                if r.get("status") == "sent"]
        if status == "sent":
            for existing in sent:
                if kind == "withheld":
                    # Lane 131: identity is channel and kind
                    # alone. The correction field changes across
                    # the declaration boundary, empty before and
                    # the declared name after, so including it
                    # would append a second receipt for the
                    # exact repeat and wave edited page bytes
                    # through as a new receipt.
                    if (existing.get("channel"),
                            existing.get("kind")) != (channel, kind):
                        continue
                elif (existing.get("channel"),
                        existing.get("kind"),
                        existing.get("correction_id")) != \
                        (channel, kind, correction_id):
                    continue
                same = all(
                    existing.get(key) == receipt.get(key)
                    for key in ("message_id", "text", "text_sha256",
                                "supersedes_message_id"))
                if same:
                    return existing
                raise ReceiptError(
                    "a different sent %s receipt already stands "
                    "for %s correction %s; refusing a second"
                    % (kind, channel, correction_id))
        if kind == "feeling_lucky" and status == "sent":
            if channel != "whatsapp":
                raise ReceiptError(
                    "Feeling Lucky is WhatsApp only; refusing a %s "
                    "receipt" % channel)
            if any(r.get("kind") == "feeling_lucky" for r in sent):
                raise ReceiptError(
                    "Feeling Lucky already recorded sent; once only")
            declarations = correction_declarations(doc)
            latest_correction = (
                declarations[-1]["correction_id"]
                if declarations else doc.get("correction_id"))
            if correction_id != latest_correction:
                raise ReceiptError(
                    "Feeling Lucky must belong to the latest "
                    "declared correction %s, not older correction %s"
                    % (latest_correction, correction_id))
            missing = _board_gate_missing(doc, correction_id)
            if missing:
                raise ReceiptError(
                    "Feeling Lucky goes last; no sent board "
                    "receipt matching declared correction %s yet "
                    "on %s" % (correction_id, ", ".join(missing)))
        sequences = [r.get("sequence") for r in doc["receipts"]
                     if isinstance(r.get("sequence"), int)]
        receipt["sequence"] = max(sequences, default=0) + 1
        doc["receipts"].append(receipt)
        _write(path, doc)
        return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Write delivery_receipts.json receipts.")
    sub = parser.add_subparsers(dest="command", required=True)
    declare = sub.add_parser("declare")
    declare.add_argument("--run-dir", required=True)
    declare.add_argument("--correction-id", required=True)
    declare.add_argument("--prior-withheld-message-id", type=int)
    declare.add_argument("--cancelled-code", action="append",
                         default=[])
    declare.add_argument("--generation-id")
    record = sub.add_parser("record")
    record.add_argument("--run-dir", required=True)
    record.add_argument("--channel", required=True, choices=CHANNELS)
    record.add_argument("--kind", required=True, choices=KINDS)
    record.add_argument("--status", default="sent",
                        choices=STATUSES)
    record.add_argument("--correction-id")
    record.add_argument("--message-id")
    record.add_argument("--supersedes-message-id", type=int)
    record.add_argument("--sent-at")
    record.add_argument("--text-file")
    args = parser.parse_args(argv)
    try:
        if args.command == "declare":
            doc = declare_correction(
                args.run_dir, correction_id=args.correction_id,
                prior_withheld_message_id=
                args.prior_withheld_message_id,
                cancelled_codes=args.cancelled_code,
                generation_id=args.generation_id)
            print(json.dumps(
                {k: doc.get(k) for k in
                 ("schema", "correction_id",
                  "prior_withheld_message_id", "generation_id",
                  "cancelled_codes")},
                indent=2, sort_keys=True))
        else:
            text = None
            if args.text_file:
                # newline="" keeps the exact bytes, so the
                # receipt hash binds the file as written.
                with open(args.text_file, encoding="utf-8",
                          newline="") as fh:
                    text = fh.read()
            receipt = record_receipt(
                args.run_dir, channel=args.channel, kind=args.kind,
                status=args.status,
                correction_id=args.correction_id, text=text,
                message_id=args.message_id,
                supersedes_message_id=args.supersedes_message_id,
                sent_at=args.sent_at)
            # Never echo board text or codes back to a log.
            print(json.dumps(
                {k: receipt.get(k) for k in
                 ("channel", "kind", "status", "correction_id",
                  "message_id", "supersedes_message_id",
                  "sequence", "sent_at")},
                indent=2, sort_keys=True))
    except (ReceiptError, OSError) as exc:
        print("delivery_receipts: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
