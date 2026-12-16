#!/usr/bin/env python3
"""Backup age checker: alert when the last R2 backup is over 25h old.

The daily R2 backup runs at 11:00 WAT (goat-r2-backup). The 25h bar
is the backupFreshness maxAgeHours already defined in
app/beta-ops/src/ops-security.mjs; that helper was never wired to a
real last-success record. This checker is the wiring piece: it reads
the last verified upload time from r2_backup_manifest.jsonl (each
entry is appended by backup_to_r2.py only after the R2 size/etag
verify passes, with a UTC ts field), falling back to the last clean
"done ... failed=[]" line in r2_backup.log when the manifest has no
entries.

This script sends nothing. An alert is a stdout ALERT line, exit 2,
and an optional append to a named --alert-file. Choosing and wiring
a real alert destination (chat, WhatsApp, Telegram) is a separate
approved step; until then the cron job definition that runs this
stays disabled and test runs write only to a named test file.

Exit codes, same shape as the pipeline health check:
  0  fresh: last success is at most --max-age-hours old, stay silent
  2  alert: last success is over --max-age-hours old
  3  error: no usable last-success record, a bad timestamp, or a
     future timestamp. A broken record must fail loud, never silent.

Usage:
  backup_age_check.py [--manifest PATH] [--log PATH]
                      [--max-age-hours 25] [--alert-file PATH]
                      [--now ISO] [--synthetic stale|fresh]

--synthetic fabricates the last-success time (stale: 26h ago, fresh:
1h ago) so the alert path can be proven against a named test
--alert-file without touching the real manifest or any live
destination. --now pins the clock for tests; times are shown in WAT
(Africa/Lagos), ages are absolute hours.
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

WAT = ZoneInfo("Africa/Lagos")
GOAL_DIR = Path(os.environ.get(
    "GOAT_GOAL_DIR",
    Path.home() / "workspace/goals/daily-oracle-report-pipeline"))
HIDDEN = GOAL_DIR / "hidden_files"
DONE_CLEAN = re.compile(r"^(\S+) done uploaded=\[.*\] failed=\[\]\s*$")


def parse_ts(value, where):
    try:
        ts = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"bad timestamp {value!r} in {where}")
    if ts.tzinfo is None:
        raise ValueError(f"timestamp without timezone {value!r} in {where}")
    return ts


def last_success(manifest, log):
    """Latest verified-upload ts from the manifest, else the log.

    A manifest line that is not JSON, or whose ts is missing or
    unparseable, is an error, not a skip: silently skipping a broken
    record could hide a dead backup behind an older good entry.
    """
    if manifest.exists():
        stamps = []
        for n, line in enumerate(manifest.read_text().splitlines(), 1):
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                raise ValueError(f"bad JSON at {manifest}:{n}")
            if not isinstance(entry, dict) or "ts" not in entry:
                raise ValueError(f"manifest entry without ts at {manifest}:{n}")
            stamps.append(parse_ts(entry["ts"], f"{manifest}:{n}"))
        if stamps:
            return max(stamps), str(manifest)
    if log.exists():
        stamps = [parse_ts(m.group(1), str(log))
                  for m in map(DONE_CLEAN.match,
                               log.read_text().splitlines()) if m]
        if stamps:
            return max(stamps), str(log)
    raise ValueError(
        f"no last-success record in {manifest} or {log}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path,
                    default=HIDDEN / "r2_backup_manifest.jsonl")
    ap.add_argument("--log", type=Path, default=HIDDEN / "r2_backup.log")
    ap.add_argument("--max-age-hours", type=float, default=25)
    ap.add_argument("--alert-file", type=Path, default=None,
                    help="append the ALERT line to this file; the only "
                         "destination this script ever writes to")
    ap.add_argument("--now", default=None,
                    help="ISO timestamp pinning the clock (tests)")
    ap.add_argument("--synthetic", choices=("stale", "fresh"),
                    default=None,
                    help="fabricate last success 26h (stale) or 1h "
                         "(fresh) ago; test mode, reads no real record")
    a = ap.parse_args(argv)
    try:
        now = (parse_ts(a.now, "--now") if a.now
               else datetime.now(timezone.utc))
        if a.synthetic:
            hours = 26 if a.synthetic == "stale" else 1
            last, source = now - timedelta(hours=hours), f"synthetic-{a.synthetic}"
        else:
            last, source = last_success(a.manifest, a.log)
    except ValueError as e:
        print(f"ERROR backup age check: {e}")
        return 3
    age = (now - last).total_seconds() / 3600
    shown = last.astimezone(WAT).strftime("%Y-%m-%d %H:%M WAT")
    if age < 0:
        print(f"ERROR backup age check: last success {shown} is in "
              f"the future (age_hours={age:.2f}, source={source})")
        return 3
    if age > a.max_age_hours:
        line = (f"ALERT backup stale: last success {shown} "
                f"age_hours={age:.2f} max_age_hours={a.max_age_hours:g} "
                f"source={source}")
        print(line)
        if a.alert_file:
            with open(a.alert_file, "a") as f:
                f.write(line + "\n")
        return 2
    print(f"OK backup fresh: last success {shown} "
          f"age_hours={age:.2f} max_age_hours={a.max_age_hours:g} "
          f"source={source}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
