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
import hashlib
import json
import os
import re
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import booking_journal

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
        if receipt.get("status") == "sent":
            # Sent invariants bind planted and legacy files too,
            # not only the writer path: a hand-written record
            # must not unlock Feeling Lucky or pass the gate.
            kind = receipt.get("kind")
            if kind in BOARD_KINDS:
                if not correction or receipt.get(
                        "correction_id") != correction:
                    bad("%s sent board receipt does not carry "
                        "the declared correction" % where)
                if not receipt.get("message_id"):
                    bad("%s sent board receipt carries no "
                        "message identifier" % where)
                if not (receipt.get("text")
                        or receipt.get("text_sha256")):
                    bad("%s sent board receipt carries no "
                        "board text or text hash" % where)
                if receipt.get("channel") == "telegram" \
                        and prior is not None and receipt.get(
                            "supersedes_message_id") != prior:
                    bad("%s Telegram receipt does not supersede "
                        "the declared prior withheld message"
                        % where)
            elif kind == "feeling_lucky":
                if receipt.get("channel") != "whatsapp":
                    bad("%s Feeling Lucky receipt is not "
                        "WhatsApp only" % where)
                if not correction or receipt.get(
                        "correction_id") != correction:
                    bad("%s Feeling Lucky receipt does not carry "
                        "the declared correction" % where)
            elif kind == "all_fixtures" and correction \
                    and receipt.get("correction_id") != correction:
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
                if named is not None and named != correction:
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


def empty_doc():
    return {"schema": SCHEMA, "correction_id": None,
            "prior_withheld_message_id": None,
            "cancelled_codes": [], "receipts": []}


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


def declare_correction(path_or_run_dir, *, correction_id,
                       prior_withheld_message_id=None,
                       cancelled_codes=()):
    """Declare the one correction every channel must carry.

    Before any sent receipt the declaration may be completed.
    Once the first sent receipt lands it is frozen: the same
    declaration again is a no-op, and any change to the
    correction, the prior withheld message or the cancelled
    codes is refused, so recorded receipts can never be
    re-pointed at a different board."""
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
    path = _path(path_or_run_dir)
    with _locked(path):
        doc = _load_or_new(path)
        declared = doc.get("correction_id")
        if declared and str(declared) != correction_id:
            raise ReceiptError(
                "delivery receipts already declare correction %s; "
                "refusing to redeclare as %s"
                % (declared, correction_id))
        for receipt in doc["receipts"]:
            seen = receipt.get("correction_id")
            if seen and str(seen) != correction_id:
                raise ReceiptError(
                    "a recorded receipt carries correction %s; "
                    "refusing to declare %s" % (seen, correction_id))
        sent = [r for r in doc["receipts"]
                if r.get("status") == "sent"]
        if sent and declared:
            if prior_withheld_message_id is not None and \
                    prior_withheld_message_id != \
                    doc.get("prior_withheld_message_id"):
                raise ReceiptError(
                    "declaration is frozen by sent receipts; "
                    "prior withheld message cannot change")
            if cancelled and cancelled != list(
                    doc.get("cancelled_codes") or []):
                raise ReceiptError(
                    "declaration is frozen by sent receipts; "
                    "cancelled codes cannot change")
            return doc
        doc["correction_id"] = correction_id
        if prior_withheld_message_id is not None:
            doc["prior_withheld_message_id"] = \
                prior_withheld_message_id
        merged = list(doc.get("cancelled_codes") or [])
        for code in cancelled:
            if code not in merged:
                merged.append(code)
        doc["cancelled_codes"] = merged
        return _write(path, doc)


def _board_gate_missing(doc):
    """Channels still missing a sent board receipt that matches
    the declared correction, with a message identifier, and for
    Telegram the declared superseded withheld message."""
    declared = doc.get("correction_id")
    prior = doc.get("prior_withheld_message_id")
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
        raise ReceiptError("unknown delivery channel %r" % channel)
    if kind not in KINDS:
        raise ReceiptError("unknown delivery kind %r" % kind)
    if status not in STATUSES:
        raise ReceiptError("unknown delivery status %r" % status)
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
        declared = doc.get("correction_id")
        correction_id = str(correction_id) if correction_id \
            else declared
        if declared and correction_id != declared:
            raise ReceiptError(
                "receipt correction %s disagrees with declared "
                "correction %s" % (correction_id, declared))
        if status == "sent" and kind in BOARD_KINDS + (
                "feeling_lucky", "all_fixtures"):
            if not declared:
                raise ReceiptError(
                    "no correction declared; declare the correction "
                    "before recording sent receipts")
            if correction_id != declared:
                raise ReceiptError(
                    "sent %s receipt must carry declared "
                    "correction %s" % (kind, declared))
        if status == "sent" and kind in BOARD_KINDS:
            if not message_id:
                raise ReceiptError(
                    "sent board receipt on %s carries no message "
                    "identifier" % channel)
            if not text:
                raise ReceiptError(
                    "sent board receipt on %s carries no board "
                    "text" % channel)
            prior = doc.get("prior_withheld_message_id")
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
                "withheld receipt names correction %r before "
                "any correction was declared" % correction_id)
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
            if any(r.get("kind") == "feeling_lucky"
                   and r.get("correction_id") == declared
                   for r in sent):
                raise ReceiptError(
                    "Feeling Lucky already recorded sent; once only")
            missing = _board_gate_missing(doc)
            if missing:
                raise ReceiptError(
                    "Feeling Lucky goes last; no sent board "
                    "receipt matching declared correction %s yet "
                    "on %s" % (declared, ", ".join(missing)))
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
                cancelled_codes=args.cancelled_code)
            print(json.dumps(
                {k: doc.get(k) for k in
                 ("schema", "correction_id",
                  "prior_withheld_message_id", "cancelled_codes")},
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
