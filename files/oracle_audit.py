#!/usr/bin/env python3
"""Daily Oracle audit: paired grading record and delivery receipt.

B36, 18 Dec 2026. paired_grading in oracle_adopt joined Oracle and
GOAT picks on eventId, but nothing wrote the result down and
nothing recorded that the audit report was delivered. The audit
had numbers in a chat and no proof surface behind them.

This module is that surface, and only that:

  build           read two local pick files, write
                  oracle_audit_<date>.json (the record) and
                  oracle_audit_<date>.txt (the report to deliver)
  record-delivery after the report is delivered, record the
                  receipt in the existing delivery ledger under
                  artifact "oracle_audit", bound to the report
                  file hash. Identical evidence deduplicates.
  receipt-count   print how many SENT oracle_audit receipts the
                  ledger holds for a date. Zero is the honest
                  answer until a delivery is recorded. There is
                  no Oracle checklist item yet, so the record
                  carries checklist_item null and the count
                  stays 0 until Peter adds or maps an item and
                  a delivery is recorded against it.

Local files only. No network, no sends, no secret reads: pick
rows are whitelisted to eventId, market, outcome, odds and
result, so extra fields in an input file never reach the record.
"""
import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from oracle_adopt import paired_grading  # noqa: E402
import delivery_ledger as dl  # noqa: E402

ARTIFACT = "oracle_audit"
PICK_FIELDS = ("eventId", "market", "outcome", "odds", "result")


def _clean(pick):
    return {k: pick.get(k) for k in PICK_FIELDS}


def _bucket(oracle_result, goat_result):
    if oracle_result not in ("win", "loss") \
            or goat_result not in ("win", "loss"):
        return "ungraded"
    if oracle_result == "win" and goat_result == "win":
        return "both_hit"
    if oracle_result == "loss" and goat_result == "loss":
        return "both_loss"
    if oracle_result == "win":
        return "oracle_hit_goat_loss"
    return "goat_hit_oracle_loss"


def build_record(run_date, oracle_picks, goat_picks,
                 generated_at_utc=None, receipt_count_at_build=0,
                 checklist_item=None):
    """Paired grading record for one day. Pure, no I/O."""
    oracle = [_clean(p) for p in oracle_picks if p.get("eventId")]
    goat = [_clean(p) for p in goat_picks if p.get("eventId")]
    paired = paired_grading(oracle, goat)
    by_id_o = {p["eventId"]: p for p in oracle}
    by_id_g = {p["eventId"]: p for p in goat}
    rows = []
    for event_id in sorted(set(by_id_o) & set(by_id_g), key=str):
        o, g = by_id_o[event_id], by_id_g[event_id]
        rows.append({"eventId": event_id, "oracle": o, "goat": g,
                     "bucket": _bucket(o.get("result"),
                                       g.get("result"))})
    return {
        "kind": "oracle_audit_paired_grading",
        "version": 1,
        "run_date": run_date,
        "generated_at_utc": generated_at_utc or datetime.now(
            timezone.utc).isoformat(),
        "counts": {
            "oracle_picks": len(by_id_o),
            "goat_picks": len(by_id_g),
            "overlap": paired["overlap"],
            "oracle_only": len(set(by_id_o) - set(by_id_g)),
            "goat_only": len(set(by_id_g) - set(by_id_o)),
        },
        "buckets": paired["buckets"],
        "oracle": paired["oracle"],
        "goat": paired["goat"],
        "rows": rows,
        "checklist_item": checklist_item,
        "receipt_count_at_build": receipt_count_at_build,
    }


def render_report(record):
    c, b = record["counts"], record["buckets"]
    lines = [
        "Oracle audit %s" % record["run_date"],
        "Paired grading on eventId: oracle picks %d, GOAT picks %d, "
        "overlap %d (oracle only %d, GOAT only %d)."
        % (c["oracle_picks"], c["goat_picks"], c["overlap"],
           c["oracle_only"], c["goat_only"]),
        "Buckets: both hit %d, both loss %d, Oracle hit GOAT loss %d, "
        "GOAT hit Oracle loss %d, ungraded %d."
        % (b["both_hit"], b["both_loss"], b["oracle_hit_goat_loss"],
           b["goat_hit_oracle_loss"], b["ungraded"]),
        "Checklist item: %s. Delivery receipt count %d."
        % (record["checklist_item"] or "none mapped yet",
           record["receipt_count_at_build"]),
    ]
    return "\n".join(lines) + "\n"


def _write_atomic(path, text):
    fd, tmp = tempfile.mkstemp(prefix=".oracle_audit_",
                               suffix=".tmp",
                               dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def write_record(run_dir, record):
    """Write record JSON and report text. Returns both paths."""
    os.makedirs(run_dir, exist_ok=True)
    json_path = os.path.join(
        run_dir, "oracle_audit_%s.json" % record["run_date"])
    txt_path = os.path.join(
        run_dir, "oracle_audit_%s.txt" % record["run_date"])
    _write_atomic(json_path,
                  json.dumps(record, indent=2, sort_keys=True) + "\n")
    _write_atomic(txt_path, render_report(record))
    return json_path, txt_path


def receipt_count(ledger_path, run_date):
    """SENT oracle_audit receipts for a date. Missing ledger is 0.
    A corrupt ledger raises, never reads as empty."""
    ledger = dl.load_ledger(ledger_path)
    return sum(1 for e in ledger.get("entries", {}).values()
               if e.get("run_date") == run_date
               and e.get("artifact") == ARTIFACT
               and e.get("status") == dl.SENT)


def record_receipt(ledger_path, run_date, channel, evidence,
                   source_file):
    """Record delivery of the audit report in the delivery ledger.

    Evidence, a prefixed channel and the delivered file are all
    required. The entry binds to the file hash, and identical
    evidence with identical content deduplicates instead of
    minting a second receipt. This records a delivery that
    already happened. It never sends anything.
    """
    if not evidence or not str(evidence).strip():
        raise ValueError("record_receipt requires evidence")
    if ":" not in str(channel) or dl.channel_kind(channel) not in (
            "main", "whatsapp", "telegram"):
        raise ValueError("channel must be main:<id>, whatsapp:<id> "
                         "or telegram:<id>")
    if not source_file or not os.path.isfile(source_file) \
            or not os.path.getsize(source_file):
        raise ValueError("source_file must be the non-empty report "
                         "file that was delivered")
    return dl.record_channel_delivery(
        ledger_path, run_date, channel, ARTIFACT, evidence,
        source_file=source_file)


def _load_picks(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    picks = data.get("picks") if isinstance(data, dict) else data
    if not isinstance(picks, list):
        raise ValueError("%s: expected a list or {picks: [...]}" % path)
    return picks


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Daily Oracle audit paired grading record "
                    "and delivery receipt (B36).")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("build", help="write the paired record")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--date", required=True)
    p.add_argument("--oracle-picks", required=True)
    p.add_argument("--goat-picks", required=True)
    p.add_argument("--ledger", default=None,
                   help="count existing receipts into the record")

    p = sub.add_parser("record-delivery",
                       help="record the delivery receipt")
    p.add_argument("--ledger", required=True)
    p.add_argument("--date", required=True)
    p.add_argument("--channel", required=True)
    p.add_argument("--evidence", required=True)
    p.add_argument("--source-file", required=True)

    p = sub.add_parser("receipt-count", help="print receipt count")
    p.add_argument("--ledger", required=True)
    p.add_argument("--date", required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            count = receipt_count(args.ledger, args.date) \
                if args.ledger else 0
            record = build_record(
                args.date, _load_picks(args.oracle_picks),
                _load_picks(args.goat_picks),
                receipt_count_at_build=count)
            json_path, txt_path = write_record(args.run_dir, record)
            print("oracle audit: overlap %d, receipt count %d, "
                  "record %s, report %s"
                  % (record["counts"]["overlap"], count,
                     json_path, txt_path))
            return 0
        if args.command == "record-delivery":
            out = record_receipt(args.ledger, args.date, args.channel,
                                 args.evidence, args.source_file)
            print(json.dumps(out, sort_keys=True))
            print("oracle audit receipt count %d"
                  % receipt_count(args.ledger, args.date))
            return 0
        print("oracle audit receipt count %d"
              % receipt_count(args.ledger, args.date))
        return 0
    except (OSError, ValueError, dl.LedgerError) as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
