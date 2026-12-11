#!/usr/bin/env python3
"""Settlement backlog sweep (Batch F1, approved 11 Dec 2026).

Lists ungraded selections older than 48h from the calibration tracker
and, only with --execute, re-runs the existing morning-scoring
late-settlement path for each backlog date. Default is a read-only
report: no grade is ever invented here, and a fixture with no final
result stays ungraded with its recorded reason.
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calibration_sample as cs

HOME = os.path.expanduser("~")
DEFAULT_TRACKER = os.path.join(
    HOME, "workspace/goals/daily-oracle-report-pipeline/hidden_files/"
          "calibration_tracker.json")
MORNING_SCORING = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "morning_scoring.py")


def sweep(tracker, now=None, execute=False, runner=None):
    backlog = cs.settlement_backlog(tracker.get("days") or [], now=now)
    results = []
    if execute:
        runner = runner or (lambda argv: subprocess.run(argv).returncode)
        for row in backlog["rows"]:
            code = runner([sys.executable, MORNING_SCORING,
                           "--date", row["date"]])
            results.append({"date": row["date"], "exit_code": code})
    return {"backlog": backlog, "executed": bool(execute),
            "results": results}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tracker", default=DEFAULT_TRACKER)
    ap.add_argument("--now", default=None, help="ISO timestamp")
    ap.add_argument("--execute", action="store_true",
                    help="re-run morning scoring per backlog date "
                         "(default: read-only report)")
    args = ap.parse_args(argv)
    with open(args.tracker) as f:
        tracker = json.load(f)
    now = datetime.fromisoformat(args.now) if args.now else None
    print(json.dumps(sweep(tracker, now=now, execute=args.execute),
                     indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
