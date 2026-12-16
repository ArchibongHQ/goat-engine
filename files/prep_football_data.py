#!/usr/bin/env python3
"""Football-data refresh for the GOAT AI night-before prep.

Canonical live copy. The prep seeds tomorrow's run folder with this
script plus football_data_loader.py / football_data_refresh.py from
the live files dir, then runs it there. It must never carry a
hardcoded date: the 13 Dec 2026 prep copy hardcoded 2026-12-14, so
copying it forward would have refreshed (and reported) the wrong day,
and its first run failed because football_data_refresh_<date>/ had
no refresh.py seeded into it. Both are fixed here:

- run date comes from --date, else the run folder's YYYY-MM-DD
  basename (the prep creates tomorrow's folder, so the basename is
  authoritative), else tomorrow in Africa/Lagos;
- seeding syncs the loader + refresh modules from the live files dir
  into the run folder (hash-checked, atomic) and seeds refresh.py
  into both football_data_refresh_<date>/ (prep) and football_data/
  (the main run's loader default), so a copied-forward stale module
  can never silently serve the prep or the board run.

Never fails the prep: any failure is recorded in
football_data_prep_<date>.json and the exit code stays 0.
Run: python3 prep_football_data.py [--run-dir DIR] [--date YYYY-MM-DD]
     python3 prep_football_data.py --seed-only   (sync check/fix only)
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timedelta

SYNC_FILES = ("football_data_loader.py", "football_data_refresh.py")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _copy_if_different(src, dst):
    """Atomic copy when hashes differ. Returns 'copied'|'in_sync'."""
    if os.path.isfile(dst) and _sha256(src) == _sha256(dst):
        return "in_sync"
    os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".prep-seed-",
                               dir=os.path.dirname(dst) or ".")
    try:
        with os.fdopen(fd, "wb") as out:
            with open(src, "rb") as inp:
                shutil.copyfileobj(inp, out)
        os.replace(tmp, dst)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return "copied"


def resolve_run_date(work, explicit=None):
    if explicit:
        if not DATE_RE.match(explicit):
            raise ValueError(f"--date must be YYYY-MM-DD, got {explicit!r}")
        return explicit
    base = os.path.basename(os.path.normpath(work))
    if DATE_RE.match(base):
        return base
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo("Africa/Lagos"))
    except Exception:  # noqa: BLE001 - fall back to local clock
        now = datetime.now()
    return (now + timedelta(days=1)).strftime("%Y-%m-%d")


def live_candidates(work):
    here = os.path.dirname(os.path.abspath(__file__))
    cands = [os.environ.get("GOAT_LIVE_FILES"), here,
             os.path.expanduser(
                 "~/workspace/goals/daily-oracle-report-pipeline/files"),
             os.path.expanduser("~/workspace/goat-engine/files")]
    seen, out = set(), []
    for c in cands:
        if not c:
            continue
        c = os.path.normpath(c)
        if c not in seen and c != os.path.normpath(work):
            seen.add(c)
            out.append(c)
    return out


def seed(work, run_date):
    """Sync loader/refresh into the run folder; seed refresh.py dirs.

    Returns a report dict; raises only if no usable source exists for
    a required file (caller records it and the prep continues)."""
    os.makedirs(work, exist_ok=True)
    report = {"live_dir": None, "files": {}}
    live = None
    for cand in live_candidates(work):
        if all(os.path.isfile(os.path.join(cand, n)) for n in SYNC_FILES):
            live = cand
            break
    if live:
        report["live_dir"] = live
        for name in SYNC_FILES:
            report["files"][name] = _copy_if_different(
                os.path.join(live, name), os.path.join(work, name))
    else:
        for name in SYNC_FILES:
            report["files"][name] = (
                "present_no_live_source"
                if os.path.isfile(os.path.join(work, name)) else "missing")
    refresh_src = os.path.join(work, "football_data_refresh.py")
    if not os.path.isfile(refresh_src):
        raise FileNotFoundError(
            "football_data_refresh.py not in run folder and no live "
            f"files dir found among {live_candidates(work)}")
    for sub in (f"football_data_refresh_{run_date}", "football_data"):
        report["files"][os.path.join(sub, "refresh.py")] = \
            _copy_if_different(refresh_src,
                               os.path.join(work, sub, "refresh.py"))
    if not os.path.isfile(os.path.join(work, "football_data_loader.py")):
        raise FileNotFoundError(
            "football_data_loader.py not in run folder and no live "
            "files dir found")
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir",
                    default=os.environ.get("GOAT_RUN_DIR") or os.getcwd())
    ap.add_argument("--date", default=None, help="YYYY-MM-DD")
    ap.add_argument("--seed-only", action="store_true",
                    help="sync/seed only; do not run the refresh")
    args = ap.parse_args(argv)
    work = os.path.normpath(args.run_dir)
    run_date = resolve_run_date(work, args.date)
    seed_report, seed_error = None, None
    try:
        seed_report = seed(work, run_date)
    except Exception as exc:  # noqa: BLE001 - prep must not fail
        seed_error = str(exc)
    print(f"seed: {json.dumps(seed_report)}"
          + (f" error: {seed_error}" if seed_error else ""), flush=True)
    if args.seed_only:
        return 0 if seed_report else 1

    result = {"status": "not_available", "reason": seed_error,
              "coverage": {}, "blocks": {}}
    if seed_report:
        sys.path.insert(0, work)
        try:
            from football_data_loader import run_refresh
            result = run_refresh(
                run_date, work,
                fd_dir=os.path.join(
                    work, f"football_data_refresh_{run_date}"),
                timeout=900,
                events_path=os.path.join(work, "fixtures.json"))
        except Exception as exc:  # noqa: BLE001 - prep must not fail
            result = {"status": "not_available",
                      "reason": f"prep football-data failed: {exc}",
                      "coverage": {}, "blocks": {}}
    cov = result.get("coverage") or {}
    print(f"loader status: {result.get('status')}; "
          f"reason: {result.get('reason')}", flush=True)
    print(f"coverage: {json.dumps(cov)}", flush=True)
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "run_date": run_date,
        "run": "night_before_prep",
        "status": result.get("status"),
        "reason": result.get("reason"),
        "coverage": cov,
        "blocks": result.get("blocks", {}),
        "seed": seed_report,
        "seed_error": seed_error,
        "refresh_stdout_tail": result.get("refresh_stdout_tail"),
    }
    with open(os.path.join(work, f"football_data_prep_{run_date}.json"),
              "w") as f:
        json.dump(payload, f, indent=1)
    print("DONE prep_football_data", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
