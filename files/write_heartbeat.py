#!/usr/bin/env python3
"""Write the coordinator heartbeat file for the G.O.A.T. daily pipeline.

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
import sys
from datetime import datetime, timezone

WAT = timezone(__import__("datetime").timedelta(hours=1))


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
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(hb, fh, indent=2, sort_keys=True)
    os.replace(tmp, path)
    print(f"heartbeat written: {path} (stage={args.stage})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
