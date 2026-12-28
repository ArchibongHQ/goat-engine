#!/usr/bin/env python3
"""Write the coordinator heartbeat file for the GOAT AI daily pipeline.

Staging copy. This is a COORDINATOR-BEHAVIOR helper, not landed code: the
01:00 run coordinator calls it (or does the equivalent inline) every ~5 min
while the run is alive, so the pipeline watchdog can tell "coordinator alive,
do nothing" from "coordinator dead".

Usage:
    python3 write_heartbeat.py --run-dir <run folder> --stage enrich \
        [--note "fetching timelines 1200/9019"] [--stage-started 2026-12-06T02:00:00+01:00]

The write is atomic (temp file + os.replace) so the watchdog never reads a
half-written heartbeat. Fields are defined in heartbeat_lock_contract.md.
"""

import argparse
import json
import os
import stat
import sys
import tempfile
from datetime import datetime, timezone

WAT = timezone(__import__("datetime").timedelta(hours=1))


def _atomic_write_json(path, obj):
    """Write JSON through an exclusive temp inode, then replace.

    A crash mid-write never leaves a half-written heartbeat behind,
    and a fixed temp name could be planted as a hardlink or symlink
    and written through, so the temp file is created exclusively in
    the target folder, flushed and fsynced, given the existing file
    mode with special bits masked (0o644 for a new file or a symlink
    target), then moved over the target with os.replace. The byte
    format is unchanged. A failure removes only this temp and keeps
    the old target, under the existing contract: errors propagate
    to the caller, nothing is swallowed.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        mode = stat.S_IMODE(os.lstat(path).st_mode) & 0o777
        if os.path.islink(path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".write-heartbeat-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=2, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(description="Write coordinator_heartbeat.json")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--stage", required=True,
                    help="current stage: health|sweep|odds|enrich|repair|analysis|verifier")
    ap.add_argument("--note", default="", help="one-line progress note, e.g. 'timelines 1200/9019'")
    ap.add_argument("--stage-started", default=None,
                    help="ISO 8601 start of the current stage (default: now)")
    ap.add_argument("--stage-lock", default=None,
                    help="stage lock path (default: <run-dir>/stage_<stage>.lock)")
    args = ap.parse_args(argv)

    run_dir = os.path.expanduser(args.run_dir)
    if not os.path.isdir(run_dir):
        print(f"write_heartbeat: run dir not found: {run_dir}", file=sys.stderr)
        return 1

    now_utc = datetime.now(timezone.utc)
    stage_started = args.stage_started or now_utc.isoformat()
    hb = {
        "schema_version": 1,
        "run_date": datetime.now(WAT).strftime("%Y-%m-%d"),
        "coordinator": "daily-oracle-pipeline 01:00 run",
        "written_at_utc": now_utc.isoformat(),
        "written_at_wat": now_utc.astimezone(WAT).isoformat(),
        "current_stage": args.stage,
        "stage_started_at_utc": stage_started,
        "stage_lock": args.stage_lock or os.path.join(run_dir, f"stage_{args.stage}.lock"),
        "last_progress_at_utc": now_utc.isoformat(),
        "last_progress_note": args.note,
    }
    path = os.path.join(run_dir, "coordinator_heartbeat.json")
    _atomic_write_json(path, hb)
    print(f"heartbeat written: {path} (stage={args.stage})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
