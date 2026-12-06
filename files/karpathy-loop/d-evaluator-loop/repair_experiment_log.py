#!/usr/bin/env python3
"""One-shot repair for experiment_log.jsonl (review fix 6 Dec 2026).

A torn/partial line (disk-full partial write, SIGKILL mid-flush, hand-edit)
used to brick all future logging: rebuild_md_log crashed on it, so every
later experiment run crashed before logging anything. rebuild_md_log now
skips bad lines loudly, but the bad line stays in the file; this helper
removes it for good.

Dry-run by default: reports the bad lines and exits 0, writing nothing.
--apply: appends the bad lines to experiment_log.quarantine.jsonl (never
deleted — the record is preserved for audit), rewrites the JSONL with the
good lines only (tmp + os.replace), and rebuilds the .md.

Run it while no experiment cycle is running: the rewrite replaces the log
file, so a concurrent _append_log could be lost (the repair takes the file,
not the append lock). This is a manual operator tool, never a cron job.

Usage:
  python3 repair_experiment_log.py [--apply] [--log PATH]
"""
import argparse
import fcntl
import json
import os
import sys

STAGING = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, STAGING)
import run_experiment  # noqa: E402 — rebuild_md_log only; no DB read


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Quarantine unparseable lines from experiment_log.jsonl.")
    ap.add_argument("--apply", action="store_true",
                    help="Actually rewrite the log (default is dry-run).")
    ap.add_argument("--log",
                    default=os.path.join(STAGING, "experiment_log.jsonl"),
                    help="Log file to repair (default: this dir's log).")
    args = ap.parse_args(argv)
    log_path = os.path.abspath(args.log)
    quarantine = os.path.join(os.path.dirname(log_path),
                              "experiment_log.quarantine.jsonl")
    good, bad = [], []
    with open(log_path) as f:
        for i, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                e = json.loads(line)
                if not isinstance(e, dict) or "id" not in e or "status" not in e:
                    raise ValueError("entry lacks id/status")
                good.append(line)
            except ValueError:
                bad.append((i, line))
    print(f"{log_path}: {len(good)} good lines, "
          f"{len(bad)} bad line(s) {[i for i, _ in bad]}")
    if not bad:
        print("nothing to repair.")
        return 0
    if not args.apply:
        print("dry-run: nothing written. Re-run with --apply to quarantine "
              "the bad lines.")
        return 0
    with open(quarantine, "a") as qf:
        for i, line in bad:
            qf.write(f"# line {i} quarantined by repair_experiment_log.py\n")
            qf.write(line if line.endswith("\n") else line + "\n")
    tmp = log_path + f".tmp-{os.getpid()}"
    with open(tmp, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.writelines(good)
            f.flush()
            os.fsync(f.fileno())
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
    os.replace(tmp, log_path)
    if os.path.abspath(run_experiment.LOG_JSONL) == log_path:
        run_experiment.rebuild_md_log()
        print(f"applied: {len(bad)} bad line(s) quarantined to {quarantine}; "
              f"log rebuilt ({len(good)} entries).")
    else:
        print(f"applied: {len(bad)} bad line(s) quarantined to {quarantine}; "
              f"log rewritten ({len(good)} entries). The .md was NOT rebuilt "
              f"(repaired log is not this dir's log) — rebuild it manually.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
