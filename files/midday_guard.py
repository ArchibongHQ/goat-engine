#!/usr/bin/env python3
"""Mechanical midday guard: prove a delivered board before midday acts.

Purpose: the midday refresh may book late fixtures, reissue codes or
resend files only against a board that was actually delivered today.
This checker is read-only. It imports no booking, delivery or sending
code, so no booking, reissue, withheld emit or resend path is reachable
from a refusal. A refusal is a complete withheld outcome: the caller
reports it plainly and finishes, it never treats it as incomplete work
and never resends anything to make a record.

Proof, all same date and same generation: slips.json with exactly 63
ordered rows, codes.json as the exact 63-entry ordered list,
report.html present, booking_receipt_<date>.json with 63 rows whose
recorded hashes match the slips, codes and report bytes on disk, and a
delivery ledger entry showing that board was sent. Withheld notices in
the ledger never count as board delivery. Absent, malformed, stale,
symlinked or mismatched artefacts refuse by name.

Exit codes: 0 allowed, 3 withheld complete (refusal, report and stop),
2 usage error. Stdlib only, no network.
"""
import argparse
import hashlib
import json
import os
import re
import sys

EXIT_ALLOWED = 0
EXIT_WITHHELD_COMPLETE = 3
ROW_COUNT = 63
FORBIDDEN_ON_REFUSAL = ["book", "reissue", "emit_withheld", "resend",
                        "odds_rescrape", "value_gate", "late_addition"]
DEFAULT_LEDGER_PATH = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/hidden_files/"
    "delivery_ledger.json")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_STATES = {"booked", "bookable", "alias", "lawful_empty", "named_exception"}


def _sha256_file(path):
    """Return the hex sha256 of a file, or None when unreadable."""
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _load_json(path, label, reasons):
    """Load JSON or record a named refusal. Returns data or None."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        reasons.append("malformed_%s" % label)
        return None


def _artefact(run_dir, name, label, reasons):
    """Return the path of a present regular non-symlink file or None."""
    path = os.path.join(run_dir, name)
    if os.path.islink(path):
        reasons.append("symlinked_%s" % label)
        return None
    if not os.path.isfile(path):
        reasons.append("missing_%s" % label)
        return None
    return path


def _rows_of(data):
    """Extract the row list from a list or a dict carrying one, else None."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("rows", "slips", "categories", "entries"):
            if isinstance(data.get(key), list):
                return data[key]
    return None


def _check_rows(rows, label, reasons):
    """Check exactly 63 ordered dict rows with unique ids and states."""
    if rows is None or len(rows) != ROW_COUNT:
        reasons.append("%s_not_63_%s" % (
            label, "entries" if label == "codes" else "rows"))
        return
    seen_ids = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            reasons.append("%s_row_not_object" % label)
            return
        position = row.get("position")
        if type(position) is not int or position != index + 1:
            reasons.append("%s_rows_not_ordered" % label)
            return
        row_id = row.get("row_id") or row.get("id")
        if not isinstance(row_id, str) or not row_id.strip():
            reasons.append("%s_row_missing_id" % label)
            return
        if row_id in seen_ids:
            reasons.append("%s_duplicate_row_id" % label)
            return
        seen_ids.add(row_id)
        state = row.get("state") or row.get("status")
        if state not in _STATES:
            reasons.append("%s_unknown_state" % label)
            return


def _generation_of(data):
    """Return a generation string from a dict artefact, else None."""
    if isinstance(data, dict):
        for key in ("generation", "generation_id", "board_generation_id",
                    "artefact_generation_id", "artifact_generation_id"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def _date_of(data):
    """Return a board date string from a dict artefact, else None."""
    if isinstance(data, dict):
        for key in ("board_date", "date", "run_date"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def _receipt_hashes(receipt):
    """Return the filename to sha256 map recorded in a receipt."""
    if not isinstance(receipt, dict):
        return {}
    for key in ("hashes", "artefacts", "artifacts", "artifact_hashes"):
        value = receipt.get(key)
        if isinstance(value, dict):
            out = {}
            for name, item in value.items():
                if isinstance(item, str):
                    out[name] = item
                elif isinstance(item, dict) and isinstance(
                        item.get("sha256"), str):
                    out[name] = item["sha256"]
            return out
    return {}


def _ledger_proves_delivery(ledger_path, date, generation, report_sha,
                            reasons):
    """True only when a SENT board entry for the date is in the ledger."""
    if os.path.islink(ledger_path) or not os.path.isfile(ledger_path):
        reasons.append("missing_delivery_ledger")
        return False
    ledger = _load_json(ledger_path, "delivery_ledger", reasons)
    if not isinstance(ledger, dict) or not isinstance(
            ledger.get("entries"), dict):
        if ledger is not None:
            reasons.append("malformed_delivery_ledger")
        return False
    for entry in ledger["entries"].values():
        if not isinstance(entry, dict):
            continue
        if _date_of(entry) != date:
            continue
        artifact = str(entry.get("artifact") or "")
        if artifact != "report.html":
            continue
        if str(entry.get("status") or "").upper() != "SENT":
            continue
        if not entry.get("chat_id"):
            continue
        if not (entry.get("message_id") or entry.get("message_ids")):
            continue
        # Binding is mandatory, never optional: an entry without the
        # generation or the report hash proves some report was sent,
        # not that this board was delivered.
        if generation is None or _generation_of(entry) != generation:
            continue
        if report_sha is None \
                or entry.get("source_sha256") != report_sha:
            continue
        return True
    reasons.append("no_delivered_board_ledger_record")
    return False


def check_midday_allowed(run_dir, date, ledger_path=DEFAULT_LEDGER_PATH):
    """Prove a delivered board for date in run_dir.

    Inputs: run folder path, board date YYYY-MM-DD, ledger path.
    Output: dict with allowed, withheld_complete, generation, reasons,
    actions_allowed and actions_forbidden. Never raises on bad input,
    every failure is a named reason and a refusal.
    """
    reasons = []
    generation = None
    if not isinstance(date, str) or not _DATE_RE.match(date or ""):
        reasons.append("invalid_date")
    else:
        try:
            import datetime
            datetime.date.fromisoformat(date)
        except ValueError:
            reasons.append("invalid_date")
        date = str(date or "")
    if not isinstance(run_dir, str) or os.path.islink(run_dir):
        reasons.append("symlinked_run_folder")
        run_dir = str(run_dir)
    if os.path.basename(os.path.normpath(run_dir)) != date:
        reasons.append("run_folder_date_mismatch")
    if not os.path.isdir(run_dir):
        reasons.append("missing_run_folder")

    slips_path = _artefact(run_dir, "slips.json", "slips", reasons)
    codes_path = _artefact(run_dir, "codes.json", "codes", reasons)
    report_path = _artefact(run_dir, "report.html", "report", reasons)
    receipt_path = _artefact(
        run_dir, "booking_receipt_%s.json" % date, "booking_receipt",
        reasons)

    slips = _load_json(slips_path, "slips", reasons) if slips_path else None
    codes = _load_json(codes_path, "codes", reasons) if codes_path else None
    receipt = _load_json(receipt_path, "booking_receipt", reasons) \
        if receipt_path else None

    if slips is not None:
        _check_rows(_rows_of(slips), "slips", reasons)
    if codes is not None:
        # Codes is the exact 63-entry ordered list, never a dict or map.
        _check_rows(codes if isinstance(codes, list) else None,
                    "codes", reasons)
    if report_path is not None and os.path.isfile(report_path) \
            and os.path.getsize(report_path) == 0:
        reasons.append("empty_report")

    generations = {g for g in (_generation_of(slips), _generation_of(codes),
                               _generation_of(receipt)) if g}
    if len(generations) > 1:
        reasons.append("generation_mismatch")
    elif generations:
        generation = generations.pop()
        if not generation.startswith(date + "-"):
            reasons.append("generation_date_mismatch")
    else:
        reasons.append("missing_generation")

    for label, data in (("slips", slips), ("codes", codes),
                        ("booking_receipt", receipt)):
        found = _date_of(data)
        if found is not None and found != date:
            reasons.append("%s_date_mismatch" % label)

    row_id_lists = []
    for data in (slips, codes, receipt):
        rows = _rows_of(data) if data is not None else None
        if rows and len(rows) == ROW_COUNT and all(
                isinstance(r, dict) for r in rows):
            row_id_lists.append([r.get("row_id") or r.get("id")
                                 for r in rows])
    if len(row_id_lists) == 3 and not (
            row_id_lists[0] == row_id_lists[1] == row_id_lists[2]):
        reasons.append("row_identity_mismatch")
    state_lists = []
    for data in (slips, codes, receipt):
        rows = _rows_of(data) if data is not None else None
        if rows and len(rows) == ROW_COUNT and all(
                isinstance(r, dict) for r in rows):
            # Bookable before booking and booked after it are one class.
            state_lists.append([
                "booked" if (r.get("state") or r.get("status"))
                in ("booked", "bookable")
                else (r.get("state") or r.get("status")) for r in rows])
    if len(state_lists) == 3 and not (
            state_lists[0] == state_lists[1] == state_lists[2]):
        reasons.append("row_state_mismatch")
    report_sha = None
    if receipt is not None:
        _check_rows(_rows_of(receipt), "booking_receipt", reasons)
        hashes = _receipt_hashes(receipt)
        for name, path in (("slips.json", slips_path),
                           ("codes.json", codes_path),
                           ("report.html", report_path)):
            recorded = hashes.get(name)
            if recorded is None:
                reasons.append("receipt_hash_missing:%s" % name)
            elif path is not None and recorded != _sha256_file(path):
                reasons.append("receipt_hash_mismatch:%s" % name)
    if report_path is not None:
        report_sha = _sha256_file(report_path)

    _ledger_proves_delivery(ledger_path, date, generation, report_sha,
                            reasons)

    allowed = not reasons
    return {
        "allowed": allowed,
        "withheld_complete": not allowed,
        "date": date,
        "generation": generation,
        "reasons": reasons,
        "actions_allowed": ["midday_refresh"] if allowed else [],
        "actions_forbidden": [] if allowed else list(FORBIDDEN_ON_REFUSAL),
    }


def main(argv=None):
    """Command line entry. Prints the verdict as JSON, returns exit code."""
    parser = argparse.ArgumentParser(
        description="Prove a delivered board before midday acts.")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--ledger", default=DEFAULT_LEDGER_PATH)
    args = parser.parse_args(argv)
    result = check_midday_allowed(args.run_dir, args.date,
                                  ledger_path=args.ledger)
    print(json.dumps(result, indent=2, sort_keys=True))
    if result["allowed"]:
        print("MIDDAY ALLOWED: delivered board proven for %s." % args.date)
        return EXIT_ALLOWED
    print("MIDDAY WITHHELD COMPLETE: no delivered board proven for %s "
          "(%s). No booking, reissue, withheld emit or resend. "
          "This refusal is complete work, report it and stop."
          % (args.date, ", ".join(result["reasons"])))
    return EXIT_WITHHELD_COMPLETE


if __name__ == "__main__":
    sys.exit(main())
