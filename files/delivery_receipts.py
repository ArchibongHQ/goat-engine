"""Delivery receipts record: the writer the final gate reads.

The final acceptance gate judges a delivered board from
delivery_receipts.json in the run folder. It needs one sent board
or correction receipt on Telegram, WhatsApp and main carrying the
same correction identity, the Telegram correction superseding the
prior withheld message in words, cancelled codes named do not use,
and Feeling Lucky sent once, on WhatsApp only, proven last.

Until now nothing wrote that file, so a delivered board could
never prove itself. This module is the one writer and reader.
It records receipts after a send has happened. It never sends,
books or delivers anything itself, and it never stores a Feeling
Lucky code: the receipt proves channel, kind and order only.

Writes are atomic. An exact repeat of a sent receipt returns the
recorded receipt and appends nothing, so a retry after an
ambiguous result cannot double record. A conflicting second sent
receipt for the same channel, kind and correction is refused.
Feeling Lucky is refused until sent board receipts exist on all
three channels, refused on any channel but WhatsApp, and refused
a second time. Sequence numbers are assigned in append order, so
last means last recorded after the board receipts.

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
import json
import os
import sys
from datetime import datetime, timedelta, timezone

SCHEMA = "delivery-receipts-v1"
FILENAME = "delivery_receipts.json"
CHANNELS = ("telegram", "whatsapp", "main")
KINDS = ("board", "correction", "all_fixtures", "feeling_lucky")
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
    if not isinstance(doc, dict) \
            or doc.get("schema") != SCHEMA \
            or not isinstance(doc.get("receipts"), list):
        raise ReceiptError(
            "delivery receipts at %s carry no %s schema"
            % (path, SCHEMA))
    return doc


def _load_or_new(path):
    doc = load_delivery_receipts(path)
    if doc is None:
        doc = {"schema": SCHEMA, "correction_id": None,
               "prior_withheld_message_id": None,
               "cancelled_codes": [], "receipts": []}
    return doc


def _write(path, doc):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    staging = path + ".staging"
    with open(staging, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, sort_keys=True)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(staging, path)
    return doc


def declare_correction(path_or_run_dir, *, correction_id,
                       prior_withheld_message_id=None,
                       cancelled_codes=()):
    """Declare the one correction every channel must carry.

    Refused once receipts exist under a different correction, so
    the record can never quietly change which board it proves.
    Cancelled codes merge in and stay named do not use.
    """
    if not str(correction_id or "").strip():
        raise ReceiptError("correction_id is required")
    path = _path(path_or_run_dir)
    doc = _load_or_new(path)
    declared = doc.get("correction_id")
    if declared and str(declared) != str(correction_id):
        raise ReceiptError(
            "delivery receipts already declare correction %s; "
            "refusing to redeclare as %s" % (declared, correction_id))
    for receipt in doc["receipts"]:
        seen = receipt.get("correction_id")
        if seen and str(seen) != str(correction_id):
            raise ReceiptError(
                "a recorded receipt carries correction %s; "
                "refusing to declare %s" % (seen, correction_id))
    doc["correction_id"] = str(correction_id)
    if prior_withheld_message_id is not None:
        doc["prior_withheld_message_id"] = prior_withheld_message_id
    merged = list(doc.get("cancelled_codes") or [])
    for code in cancelled_codes or ():
        if str(code) not in merged:
            merged.append(str(code))
    doc["cancelled_codes"] = merged
    return _write(path, doc)


def record_receipt(path_or_run_dir, *, channel, kind,
                   status="sent", correction_id=None, text=None,
                   message_id=None, supersedes_message_id=None,
                   sent_at=None):
    """Append one receipt after a real send. Returns the receipt.

    An exact repeat returns the recorded receipt unchanged. A
    conflicting second sent receipt for the same channel, kind
    and correction raises. Feeling Lucky must be WhatsApp, once,
    and after sent board receipts on all three channels.
    """
    channel = str(channel or "").strip().lower()
    kind = str(kind or "").strip().lower()
    status = str(status or "").strip().lower()
    if channel not in CHANNELS:
        raise ReceiptError("unknown delivery channel %r" % channel)
    if kind not in KINDS:
        raise ReceiptError("unknown delivery kind %r" % kind)
    if status not in STATUSES:
        raise ReceiptError("unknown delivery status %r" % status)
    path = _path(path_or_run_dir)
    doc = _load_or_new(path)
    correction_id = correction_id or doc.get("correction_id")
    if correction_id:
        correction_id = str(correction_id)
        declared = doc.get("correction_id")
        if declared and str(declared) != correction_id:
            raise ReceiptError(
                "receipt correction %s disagrees with declared "
                "correction %s" % (correction_id, declared))
    sent = [r for r in doc["receipts"] if r.get("status") == "sent"]
    if kind == "feeling_lucky" and status == "sent":
        if channel != "whatsapp":
            raise ReceiptError(
                "Feeling Lucky is WhatsApp only; refusing a %s "
                "receipt" % channel)
        if any(r.get("kind") == "feeling_lucky" for r in sent):
            raise ReceiptError(
                "Feeling Lucky already recorded sent; once only")
        board_channels = {r.get("channel") for r in sent
                          if r.get("kind") in BOARD_KINDS}
        missing = [c for c in CHANNELS if c not in board_channels]
        if missing:
            raise ReceiptError(
                "Feeling Lucky goes last; no sent board receipt "
                "yet on %s" % ", ".join(missing))
    receipt = {
        "channel": channel, "kind": kind, "status": status,
        "correction_id": correction_id,
        "message_id": str(message_id) if message_id else None,
        "supersedes_message_id": supersedes_message_id,
        "text": text,
        "sent_at": sent_at or datetime.now(WAT).isoformat(),
    }
    if status == "sent":
        for existing in sent:
            if (existing.get("channel"), existing.get("kind"),
                    existing.get("correction_id")) != \
                    (channel, kind, correction_id):
                continue
            same = all(
                str(existing.get(key) or "") == str(receipt.get(key)
                                                    or "")
                for key in ("message_id", "text"))
            if same:
                return existing
            raise ReceiptError(
                "a different sent %s receipt already stands for "
                "%s correction %s; refusing a second"
                % (kind, channel, correction_id))
    sequences = [r.get("sequence") for r in doc["receipts"]
                 if isinstance(r.get("sequence"), int)]
    receipt["sequence"] = max(sequences, default=0) + 1
    doc["receipts"].append(receipt)
    if correction_id and not doc.get("correction_id"):
        doc["correction_id"] = correction_id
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
                with open(args.text_file, encoding="utf-8") as fh:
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
