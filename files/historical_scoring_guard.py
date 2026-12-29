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

Peter filled the authority values on 29 Dec 2026 (see
HISTORICAL_AUTHORITY below): one run for 24 Dec 2026 only, tracker
21 to 22, and only after this guard has landed through its serial
slot and the second source is named in the run record. The approval
alone runs nothing. It does not authorise any other date, a second
run, or a run from this unlanded branch.
"""
import importlib.util
import json
import os
import re
from datetime import date, timedelta

# Peter authority, filled 29 Dec 2026. Scope is exactly one run.
HISTORICAL_AUTHORITY = {
    "authorised_by": "Peter Archibong",
    "authorised_on": "2026-12-29 10:44 WAT (Africa/Lagos)",
    "approval_reference": (
        "Peter gates batch item 5, Peter exact words: "
        "\"Approve all recommended Peter gates\""),
    "scope_date": "2026-12-24",
    "runs_allowed": 1,
    "tracker_before": 21,
    "tracker_after": 22,
    "conditions": [
        "guard landed through its serial slot before the run",
        "second source named in the run record",
        "once only and idempotent: a second run refuses and "
        "changes nothing",
    ],
}
# The exact --historical-authority value for the approved run.
AUTHORITY_REF = (
    "Peter Archibong 2026-12-29 10:44 WAT Peter gates batch item 5: "
    "one historical scoring run for 2026-12-24 only, tracker 21 to "
    "22, after guard landed slot and second source named")

SECRET_RE = re.compile(
    r"(secret|password|passwd|credential|cookie|api[-_]?key|"
    r"access[-_]?token|bearer\s+\S+|sk-[A-Za-z0-9]{8,}|"
    r"ghp_[A-Za-z0-9]{8,}|-----BEGIN)", re.IGNORECASE)


def is_historical(date_iso, today_iso):
    """True when date_iso is older than yesterday relative to today."""
    day = date.fromisoformat(date_iso)
    yesterday = date.fromisoformat(today_iso) - timedelta(days=1)
    return day < yesterday


def _scored_record_candidates():
    """Validator file locations, in the layouts this guard runs in.

    Repo checkout: the validator lives at app/web-home/tools beside
    files/. Live and run folders: the manifest sync copies the flat
    files/ set only, so app/ is absent there and a sibling
    scored_record.py is the only in-set location. An operator may
    name the exact file with GOAT_SCORED_RECORD_PATH. Loading by
    explicit path, never by sys.path search, so an unrelated
    scored_record module elsewhere can never stand in as validator.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = []
    named = os.environ.get("GOAT_SCORED_RECORD_PATH")
    if named:
        candidates.append(os.path.abspath(os.path.expanduser(named)))
    candidates.append(os.path.join(here, "scored_record.py"))
    candidates.append(os.path.join(
        here, "..", "app", "web-home", "tools", "scored_record.py"))
    return candidates


def load_scored_record():
    """Load the scored bundle validator module, or raise LookupError.

    Raises LookupError naming every location tried when the validator
    file is absent or fails to load, so the caller refuses by name
    instead of crashing on import in a layout without app/.
    """
    tried = _scored_record_candidates()
    for path in tried:
        if not os.path.isfile(path):
            continue
        spec = importlib.util.spec_from_file_location(
            "goat_scored_record_validator", path)
        if spec is None or spec.loader is None:
            continue
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception as exc:  # validator broken: refuse, not crash
            raise LookupError(
                "scored bundle validator at %s failed to load: %s"
                % (path, exc))
        if not callable(getattr(module, "validate_bundle", None)):
            raise LookupError(
                "scored bundle validator at %s has no "
                "validate_bundle" % path)
        return module
    raise LookupError(
        "scored bundle validator unavailable: no scored_record.py "
        "at %s; historical scoring refuses until the validator is "
        "synced beside this guard or named with "
        "GOAT_SCORED_RECORD_PATH" % ", ".join(tried))


def _validate_bundle(bundle_bytes):
    """Run the PR 1133 scored bundle validator. Returns (bundle, error)."""
    try:
        scored_record = load_scored_record()
    except LookupError as exc:
        return None, str(exc)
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
    if date_iso == HISTORICAL_AUTHORITY["scope_date"]:
        # The filled approval is exact: one run, this date, tracker
        # 21 to 22. A looser reference does not spend it.
        if authority != AUTHORITY_REF:
            return ("Peter authority gate: %s is approved for one "
                    "run only under the filled authority reference "
                    "recorded 2026-12-29 10:44 WAT (Peter gates "
                    "batch item 5); pass it exactly with "
                    "--historical-authority" % date_iso)
        if len(tracker_days or []) != \
                HISTORICAL_AUTHORITY["tracker_before"]:
            return ("Peter authority gate: the approved run moves "
                    "the tracker from 21 to 22 scored days, but "
                    "the tracker holds %d days, so %s waits for a "
                    "fresh decision"
                    % (len(tracker_days or []), date_iso))
    elif authority == AUTHORITY_REF:
        return ("Peter authority gate: the filled authority covers "
                "2026-12-24 only, one run, tracker 21 to 22; it "
                "does not authorise %s" % date_iso)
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
