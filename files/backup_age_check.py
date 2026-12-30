#!/usr/bin/env python3
"""Loud record when the newest off-machine backup is over 25 hours old.

Reads the last verified upload time from r2_backup_manifest.jsonl,
falling back to the last clean done line in r2_backup.log. Sends
nothing: a stale backup appends one ALERT line to the log and exits
2, an unreadable or materially future-dated age appends one ERROR
line and exits 3, fresh exits 0 quietly. A backup job that never runs cannot check itself,
so the alert channel for a missed job is still a separate decision.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HIDDEN = Path(os.environ.get(
    "GOAT_GOAL_DIR",
    Path.home() / "workspace/goals/daily-oracle-report-pipeline")
) / "hidden_files"
MAX_AGE_HOURS = 25
# Clock-skew allowance: a timestamp this far ahead of now is still
# treated as fresh; anything further ahead cannot prove a backup
# happened, so it fails closed as ERROR instead of fresh.
FUTURE_TOLERANCE_HOURS = 1


def parse_time(text):
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def newest_backup_time(manifest, log):
    times = []
    try:
        for line in Path(manifest).read_text().splitlines():
            try:
                entry = json.loads(line)
                # A non-object line (for example []) is malformed,
                # not a crash: it contributes no readable time.
                when = (parse_time(entry.get("ts", ""))
                        if isinstance(entry, dict) else None)
            except ValueError:
                when = None
            if when:
                times.append(when)
    except (OSError, UnicodeDecodeError):
        pass
    if times:
        return max(times)
    try:
        for line in Path(log).read_text().splitlines():
            if " done " in line and "failed=[]" in line:
                when = parse_time(line.split(" ", 1)[0])
                if when:
                    times.append(when)
    except (OSError, UnicodeDecodeError):
        pass
    return max(times) if times else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",
                        default=str(HIDDEN / "r2_backup_manifest.jsonl"))
    parser.add_argument("--log", default=str(HIDDEN / "r2_backup.log"))
    parser.add_argument("--max-age-hours", type=float,
                        default=MAX_AGE_HOURS)
    parser.add_argument("--now", default=None,
                        help="ISO time override, for tests")
    args = parser.parse_args(argv)
    now = parse_time(args.now) if args.now else datetime.now(timezone.utc)
    newest = newest_backup_time(args.manifest, args.log)
    if newest is None:
        line = (f"{now.isoformat()} ERROR backup age unknown: "
                f"no manifest entry or clean done line readable\n")
        _append(args.log, line)
        print(line, end="")
        return 3
    age_hours = (now - newest).total_seconds() / 3600
    if age_hours < -FUTURE_TOLERANCE_HOURS:
        line = (f"{now.isoformat()} ERROR backup timestamp in future: "
                f"newest {newest.isoformat()} "
                f"age_hours={age_hours:.1f} "
                f"tolerance_hours={FUTURE_TOLERANCE_HOURS:g}\n")
        _append(args.log, line)
        print(line, end="")
        return 3
    if age_hours > args.max_age_hours:
        line = (f"{now.isoformat()} ALERT backup stale: newest "
                f"{newest.isoformat()} age_hours={age_hours:.1f} "
                f"limit_hours={args.max_age_hours:g}\n")
        _append(args.log, line)
        print(line, end="")
        return 2
    print(f"backup fresh: newest {newest.isoformat()} "
          f"age_hours={age_hours:.1f}")
    return 0


def _append(log, line):
    try:
        with open(log, "a") as f:
            f.write(line)
    except OSError as exc:
        print(f"could not append to log: {exc}", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
