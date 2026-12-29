#!/usr/bin/env python3
"""Once-guard for scoring a historical board date late.

A date older than yesterday (Africa/Lagos) is historical. Scoring one
inserts a new day into the calibration tracker out of the normal
morning order, for example 24 Dec 2026 moving the tracker from 21 to
22 scored days. That step is Peter's to authorise, so this guard
refuses unless every condition holds:

1. Peter authority: a named authority reference starting with
   "Peter" is supplied and recorded on the day. No reference, no run.
2. Once only: the date is not already in the tracker. A second run
   is an idempotent refusal and changes nothing, never an overwrite.
3. Second source: results.json names a second source (not "off"),
   carries its delta, and holds no disputed fixture.
4. Validator shape: a scored bundle in the PR 1133 shape
   (app/web-home/tools/scored_record.py, bb430904) validates clean,
   its latest_scored_date is this date, and its scored_days equals
   the tracker count after this one insertion.

The guard decides only. It scores nothing and writes nothing, except
upsert_historical_day, which inserts once and never replaces.
"""
import json
import os
import re
import sys
from datetime import date, timedelta

SECRET_RE = re.compile(
    r"(secret|password|passwd|credential|cookie|api[-_]?key|"
    r"access[-_]?token|bearer\s+\S+|sk-[A-Za-z0-9]{8,}|"
    r"ghp_[A-Za-z0-9]{8,}|-----BEGIN)", re.IGNORECASE)


def is_historical(date_iso, today_iso):
    """True when date_iso is older than yesterday relative to today."""
    day = date.fromisoformat(date_iso)
    yesterday = date.fromisoformat(today_iso) - timedelta(days=1)
    return day < yesterday


def _validate_bundle(bundle_bytes):
    """Run the PR 1133 scored bundle validator. Returns (bundle, error)."""
    tools = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "..", "app", "web-home", "tools")
    if os.path.abspath(tools) not in sys.path:
        sys.path.insert(0, os.path.abspath(tools))
    import scored_record
    result = scored_record.validate_bundle(bundle_bytes)
    if result.get("exit") != 0:
        codes = [r.get("code") for r in result.get("refusals") or []]
        return None, "scored bundle refused by validator: %s" % (
            ", ".join(c for c in codes if c) or "unknown refusal")
    return result.get("_bundle"), None


def historical_pre_block(date_iso, today_iso, tracker_days,
                         authority_ref):
    """Authority and once checks, run before any fetch or scoring."""
    if not is_historical(date_iso, today_iso):
        return None
    if any((day or {}).get("date") == date_iso
           for day in tracker_days or []):
        return ("already scored: %s is in the tracker, so the "
                "historical once-guard refuses a second run and "
                "nothing changes" % date_iso)
    authority = (authority_ref or "").strip()
    if not authority.startswith("Peter") or len(authority) > 200 \
            or SECRET_RE.search(authority):
        return ("Peter authority gate: scoring historical date %s "
                "needs Peter's named authority reference "
                "(--historical-authority \"Peter ...\"); no actual "
                "historical scoring run happens without it" % date_iso)
    return None


def historical_block(date_iso, today_iso, tracker_days, authority_ref,
                     results_doc, bundle_bytes):
    """Return a plain refusal string, or None when scoring may proceed.

    Yesterday and today are the normal morning path and return None
    at once, so late settlement of yesterday keeps working.
    """
    pre = historical_pre_block(date_iso, today_iso, tracker_days,
                               authority_ref)
    if pre is not None or not is_historical(date_iso, today_iso):
        return pre
    results_doc = results_doc or {}
    delta = results_doc.get("second_source_delta")
    if results_doc.get("second_source") in (None, "", "off") \
            or not isinstance(delta, dict):
        return ("second source gate: historical date %s needs "
                "results from a second source beside the first, "
                "with its delta recorded" % date_iso)
    disputed = delta.get("disputed") or 0
    disputed += sum(1 for row in results_doc.get("missing") or []
                    if str((row or {}).get("reason") or "")
                    .startswith("DISPUTED"))
    if disputed:
        return ("second source disputed %d fixture(s) for %s; "
                "historical scoring waits until the dispute clears"
                % (disputed, date_iso))
    if not bundle_bytes:
        return ("scored bundle gate: historical date %s needs a "
                "scored bundle in the validator shape "
                "(--scored-bundle PATH)" % date_iso)
    bundle, error = _validate_bundle(bundle_bytes)
    if error:
        return error
    if bundle.get("latest_scored_date") != date_iso:
        return ("scored bundle latest_scored_date %s is not the "
                "historical date %s"
                % (bundle.get("latest_scored_date"), date_iso))
    expected_days = len(tracker_days or []) + 1
    scored_days = (bundle.get("calibration") or {}).get("scored_days")
    if scored_days != expected_days:
        return ("scored bundle scored_days %s does not equal %d, "
                "the tracker count after inserting %s once"
                % (scored_days, expected_days, date_iso))
    return None


def upsert_historical_day(tracker_path, day_record):
    """Insert one historical day once. Returns (n_days, is_new).

    If the date already exists the file is left byte for byte
    unchanged and is_new is False, so a repeated run is idempotent.
    """
    tracker = {"description": "", "days": []}
    if os.path.exists(tracker_path):
        with open(tracker_path) as fh:
            tracker = json.load(fh) or tracker
    days = list(tracker.get("days") or [])
    if any((day or {}).get("date") == day_record["date"] for day in days):
        return len(days), False
    days.append(day_record)
    days.sort(key=lambda day: day.get("date") or "")
    tracker["days"] = days
    if os.path.exists(tracker_path):
        backup = tracker_path + ".bak-" + day_record["date"]
        with open(tracker_path, "rb") as src, open(backup, "wb") as dst:
            dst.write(src.read())
    tmp = tracker_path + ".tmp-historical"
    with open(tmp, "w") as fh:
        json.dump(tracker, fh, indent=2, sort_keys=False)
        fh.write("\n")
    os.replace(tmp, tracker_path)
    return len(days), True
