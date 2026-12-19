#!/usr/bin/env python3
"""Test for temp_guard.py (19 Dec 2026, /tmp tmpfs filled by another project).

The system temp here is a 512 MB tmpfs. Another project's conversions filled
it to 100% more than once, so GOAT heavy jobs must not depend on it: they get
their own TMPDIR under the workspace scratch area, preflight warns before the
system temp reaches 80%, and cleanup only ever removes GOAT's own stale dirs.

Cases:
  (a) alert levels: 69% ok, 70% alert, 80% critical (alert fires before 80).
  (b) GOAT TMPDIR: env override wins; default sits under a scratch folder,
      never in the system temp.
  (c) cleanup removes only GOAT-prefixed dirs older than the threshold with
      no open files. Young GOAT dirs, open GOAT dirs and other projects'
      dirs (resume-pdf-* shape) all survive.
  (d) preflight verdict: system temp at 85% with a roomy GOAT TMPDIR is a
      WARN with an alert line, not a FAIL. A GOAT TMPDIR short of the
      minimum free space is a FAIL, so heavy jobs stop before ENOSPC.
  (e) ensure_tmpdir creates the folder and points TMPDIR at it.

Run: python3 test_temp_guard.py   (exit 0 = all cases PASS)
"""

import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")


def main():
    import temp_guard as tg

    # (a) alert levels fire before 80%
    check("a1 69% is ok", tg.alert_level(69.0) == "ok")
    check("a2 70% alerts", tg.alert_level(70.0) == "alert")
    check("a3 79.9% still alert, not critical",
          tg.alert_level(79.9) == "alert")
    check("a4 80% is critical", tg.alert_level(80.0) == "critical")
    check("a5 alert threshold is below 80", tg.ALERT_PCT < 80)

    # (b) GOAT TMPDIR resolution
    check("b1 env override wins",
          tg.goat_tmpdir(env={"GOAT_TMPDIR": "/somewhere/else"})
          == "/somewhere/else")
    default = tg.goat_tmpdir(env={}, repo_dir="/home/x/workspace/goat-engine")
    check("b2 default under workspace scratch",
          default == "/home/x/workspace/scratch/goat-tmp", default)
    other = tg.goat_tmpdir(env={}, repo_dir="/srv/goat-engine")
    check("b3 non-workspace repo keeps scratch beside itself",
          other == "/srv/goat-engine/scratch/goat-tmp", other)
    nested = tg.goat_tmpdir(
        env={}, repo_dir="/home/x/workspace/goals/pipeline")
    check("b5 live files layout still finds workspace scratch",
          nested == "/home/x/workspace/scratch/goat-tmp", nested)
    check("b4 default is never the system temp",
          not default.startswith(tempfile.gettempdir() + os.sep))

    # (c) cleanup touches only own stale, closed dirs
    root = tempfile.mkdtemp(prefix="temp-guard-test-")
    try:
        now = time.time()
        def make(name, age_s):
            path = os.path.join(root, name)
            os.makedirs(path)
            with open(os.path.join(path, "f.bin"), "wb") as fh:
                fh.write(b"x" * 1024)
            old = now - age_s
            os.utime(path, (old, old))
            return path

        stale_own = make("goat-old-aaa", 3600)
        young_own = make("goat-young-bbb", 60)
        open_own = make("goat-open-ccc", 3600)
        foreign = make("resume-pdf-xyz", 3600)
        removed = tg.cleanup_own(root, max_age_s=1800, now=now,
                                 open_paths={open_own})
        check("c1 stale own dir removed", not os.path.exists(stale_own))
        check("c2 young own dir kept", os.path.exists(young_own))
        check("c3 open own dir kept", os.path.exists(open_own))
        check("c4 other project dir kept", os.path.exists(foreign))
        check("c5 removed list names only the stale own dir",
              removed == [stale_own], str(removed))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # (d) preflight verdicts with injected disk figures
    def usage(total, used):
        return lambda path: (total, used, total - used)

    mb = 1024 * 1024
    # system temp 85% used, GOAT tmpdir on a big disk with room: WARN only.
    verdict = tg.preflight_verdict(
        system_tmp="/tmp", goat_dir="/scratch/goat-tmp",
        usage_fn=lambda p: (512 * mb, 435 * mb, 77 * mb)
        if p == "/tmp" else (100_000 * mb, 1_000 * mb, 99_000 * mb))
    check("d1 full system temp warns, does not fail",
          verdict["status"] == "WARN", str(verdict))
    check("d2 warn carries an alert line naming the percent",
          any("85" in line for line in verdict["notes"]),
          str(verdict["notes"]))

    # GOAT tmpdir itself short of room: FAIL before the heavy job starts.
    verdict = tg.preflight_verdict(
        system_tmp="/tmp", goat_dir="/scratch/goat-tmp",
        usage_fn=lambda p: (512 * mb, 100 * mb, 412 * mb)
        if p == "/tmp" else (100_000 * mb, 99_900 * mb, 100 * mb))
    check("d3 short GOAT TMPDIR fails preflight",
          verdict["status"] == "FAIL", str(verdict))

    # both healthy: PASS, no alert.
    verdict = tg.preflight_verdict(
        system_tmp="/tmp", goat_dir="/scratch/goat-tmp",
        usage_fn=usage(100_000 * mb, 1_000 * mb))
    check("d4 healthy disks pass", verdict["status"] == "PASS",
          str(verdict))

    # d5: GOAT TMPDIR not created yet still judged by its parent disk.
    verdict = tg.preflight_verdict(
        system_tmp="/tmp",
        goat_dir=os.path.join(tempfile.gettempdir(),
                              "goat-tmp-not-created-yet", "nested"))
    check("d5 uncreated GOAT TMPDIR judged by parent disk",
          verdict["goat_free_mb"] > 0, str(verdict))

    # (e) ensure_tmpdir creates and exports
    root = tempfile.mkdtemp(prefix="temp-guard-test-")
    try:
        target = os.path.join(root, "scratch", "goat-tmp")
        env = {}
        got = tg.ensure_tmpdir(env=env, repo_dir="/srv/goat-engine",
                               override=target)
        check("e1 folder created", os.path.isdir(target))
        check("e2 TMPDIR points at it", env.get("TMPDIR") == target)
        check("e3 returns the folder", got == target)
    finally:
        shutil.rmtree(root, ignore_errors=True)

    failed = [name for name, ok in RESULTS if not ok]
    print(f"{len(RESULTS) - len(failed)}/{len(RESULTS)} PASS")
    return 1 if failed else 0


import unittest


class TempGuardTest(unittest.TestCase):
    def test_all_cases(self):
        self.assertEqual(main(), 0)


if __name__ == "__main__":
    raise SystemExit(main())
