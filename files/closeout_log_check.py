#!/usr/bin/env python3
"""Closeout log freshness check, the caller for the gate.

Usage:
  python3 closeout_log_check.py <implementation-log> <head-time>
  python3 closeout_log_check.py <implementation-log> --git-head <repo>

Head time is an ISO time with a timezone, for example the git
commit time of the final merge. With --git-head the time is
read from that repository HEAD commit. Exit 0 only when the
log last dated entry sits at or after the head time. A stale
or unproven log exits 1 and names both times in Nigerian
time, so a closeout claim cannot rest on a log that stopped
before the merge it claims to cover.
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from run_checklist import closeout_log_file_freshness  # noqa: E402


def git_head_time(repo):
    out = subprocess.run(
        ["git", "-C", repo, "log", "-1", "--format=%cI"],
        capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise RuntimeError(
            "git head time failed for %s: %s"
            % (repo, (out.stderr or out.stdout).strip()))
    return out.stdout.strip()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) == 3 and argv[1] == "--git-head":
        log_path = argv[0]
        try:
            head_time = git_head_time(argv[2])
        except (OSError, RuntimeError,
                subprocess.TimeoutExpired) as exc:
            print("closeout log stale: %s" % exc)
            return 1
    elif len(argv) == 2:
        log_path, head_time = argv
    else:
        print(__doc__.strip())
        return 2
    result = closeout_log_file_freshness(log_path, head_time)
    print(result["evidence"])
    return 0 if result["fresh"] else 1


if __name__ == "__main__":
    sys.exit(main())
