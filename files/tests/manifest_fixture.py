"""Fresh manifest fixture for delivery gate tests.

Lane 269 made coded delivery refuse a run folder whose
manifest.json is missing or stale, because readers trust that
record for slip totals. Production order proves the fixture
side owns this: run_checklist.py writes manifest.json in the
same run that writes checklist.json, and delivery entry points
consult the gate only after that run. A fixture that models a
passed board must therefore carry a fresh manifest bound to
its own slips.json, exactly as a real checklist run leaves it.
This helper writes that record through the production builder
and atomic writer, never a hand-shaped stub, so a fixture can
never drift from the shape the gate judges.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import run_manifest  # noqa: E402


def _load(run_dir, name, default):
    """Read one JSON record from the run folder, or the default.

    A missing or unreadable record reads as the default so the
    helper can still bind a manifest for a minimal fixture. The
    gate itself stays fail closed on the real files.
    """
    try:
        with open(os.path.join(run_dir, name),
                  encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def write_fresh_manifest(run_dir):
    """Write manifest.json bound to the run folder slips.

    Call after slips.json reaches its final fixture shape, and
    again after any fixture rewrite of slips.json, mirroring
    the manifest rerun a real board needs after a rebook. The
    booking record is read from codes.json only when it carries
    the dict shape build_manifest expects; list-shaped code
    records stay unbooked in the manifest, which the stale
    check accepts because totals and leg identity still bind.
    Returns the manifest path.
    """
    slips = _load(run_dir, "slips.json", {"slips": []})
    if not os.path.exists(os.path.join(run_dir, "slips.json")):
        with open(os.path.join(run_dir, "slips.json"), "w",
                  encoding="utf-8") as handle:
            json.dump(slips, handle)
    verdicts = _load(run_dir, "verdicts.json", {"verdicts": []})
    if isinstance(verdicts, dict):
        verdicts = verdicts.get("verdicts") or []
    booking = _load(run_dir, "codes.json", None)
    if not (isinstance(booking, dict)
            and isinstance(booking.get("slips"), dict)):
        booking = None
    # Temp fixture folders are not always named by run date.
    # The builder needs a real date, so a non-date folder name
    # falls back to a fixed fixture date. The gate judges the
    # slips binding, never this label.
    base = os.path.basename(os.path.abspath(run_dir))
    run_date = base if re.fullmatch(r"\d{4}-\d{2}-\d{2}", base) \
        else "2026-12-10"
    manifest = run_manifest.build_manifest(
        run_dir, verdicts, slips, booking, run_date=run_date,
        on_cap_breach="record")
    path = os.path.join(run_dir, "manifest.json")
    run_manifest.write_manifest_atomic(path, manifest)
    return path
