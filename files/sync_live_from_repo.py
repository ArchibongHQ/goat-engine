#!/usr/bin/env python3
"""Sync the live gate-module set from the merged repo checkout.

Repo is the source of truth. Before this step existed, a merge could
land while the live files dir kept older gate modules, so the next
board run failed preflight on live to repo drift and was withheld
(22 Dec 2026). The cron bodies now run this first, then sync the run
folder, then run preflight in refuse mode.

Safety: only manifest files are copied. Live-only files stay. A live
manifest file that differs from the repo is copied to a timestamped
backup folder beside the live dir before it is replaced, so a
live-only fix is never destroyed silently; it can be ported back
through a pull request. The repo checkout must be clean for manifest
files and not behind origin/main, or the sync refuses by name.
After copying, every hash is verified and the immutable release is
recorded, so preflight check (h) compares against this exact tree.

Every copy here, backup and test sync included, goes through
the guarded copy in sync_run_folder: a hardlink or symlink
source refuses by name, and the destination is an exclusive
temp file renamed over the name inside a parent folder opened
without following symlinks. A link planted at a backup or
test destination name is replaced itself, never truncated
through, and the backup folder is created exclusively so a
planted folder at the predictable stamp name is skipped, not
written into.
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import sync_run_folder  # noqa: E402


def _manifest_names(repo_dir):
    with open(os.path.join(repo_dir, "gate_modules_manifest.json"),
              encoding="utf-8") as fh:
        manifest = json.load(fh)
    names = list(manifest.get("modules", [])) + list(
        manifest.get("import_closure", []))
    if not names:
        raise ValueError("gate_modules_manifest.json lists no modules")
    if len(names) != len(set(names)):
        raise ValueError("gate_modules_manifest.json lists duplicates")
    # Same traversal guard as the run folder sync, shared so
    # the two loaders can never drift: a dot-dot or absolute
    # name refuses here, before any path join below.
    return sync_run_folder.validate_manifest_names(names)


def _repo_state_failures(repo_dir, names):
    root = os.path.dirname(os.path.abspath(repo_dir))
    failures = []

    def git(*args):
        return subprocess.run(["git", "-C", root] + list(args),
                              capture_output=True, text=True, timeout=60)

    try:
        rel = os.path.relpath(os.path.abspath(repo_dir), root)
        paths = [os.path.join(rel, n) for n in names]
        proc = git("status", "--porcelain", "--", *paths)
        if proc.returncode == 0 and proc.stdout.strip():
            failures.append(
                "repo checkout has uncommitted manifest changes, "
                "refusing to bless them as live: "
                + "; ".join(proc.stdout.strip().splitlines()[:10]))
        proc = git("rev-list", "--count", "HEAD..origin/main")
        if proc.returncode == 0 and proc.stdout.strip().isdigit() \
                and int(proc.stdout.strip()) > 0:
            failures.append(
                "repo checkout is %s commit(s) behind origin/main, "
                "pull merged main before syncing live"
                % proc.stdout.strip())
    except (OSError, subprocess.TimeoutExpired) as exc:
        failures.append("cannot verify repo state: %s" % exc)
    return failures


def sync_tests(repo_dir, live_dir):
    """Sync the test suite repo to live. Returns (copied, removed).

    Acceptance runs the suite in the live files dir. When only gate
    modules synced, live tests went stale against live code (23 Dec
    2026: 494 test files against 570 in the repo, 138 failures that
    said nothing about the board). Test code and fixtures now travel
    with the code they test, and stale live test files the repo no
    longer has are removed. Test outputs under tests/tmp and caches
    are never touched.
    """
    copied, removed = [], []
    repo_tests = os.path.join(repo_dir, "tests")
    live_tests = os.path.join(live_dir, "tests")
    if not os.path.isdir(repo_tests):
        return copied, removed
    # A planted symlink at live/tests would send the stale
    # removal and every copy below outside the live folder.
    # Refuse by name; the guarded copy walks components below
    # live_dir without following symlinks as the second line.
    if os.path.islink(live_tests):
        raise OSError(
            "live tests folder is a symlink, refusing test sync: "
            + live_tests)
    repo_names = set()
    for name in sorted(os.listdir(repo_tests)):
        src = os.path.join(repo_tests, name)
        if os.path.lexists(src) and name.endswith(".py") \
                and not os.path.isdir(src):
            # Same name guard as the manifest: a test name is a
            # plain file name, never a path out of the folder.
            sync_run_folder.validate_manifest_names([name])
            repo_names.add(name)
            # Hash through the guarded open. A linked source
            # refuses here by name; a linked or missing live
            # copy simply needs the copy, whose rename swaps
            # the entry and leaves any outside target untouched.
            src_digest = sync_run_folder.hash_guarded(
                repo_dir, "tests/" + name)
            try:
                dst_digest = sync_run_folder.hash_guarded(
                    live_dir, "tests/" + name)
            except OSError:
                dst_digest = None
            if dst_digest != src_digest:
                sync_run_folder.copy_guarded(
                    repo_dir, "tests/" + name, live_dir)
                copied.append("tests/" + name)
    if os.path.isdir(live_tests):
        for name in sorted(os.listdir(live_tests)):
            if name.endswith(".py") and name not in repo_names:
                # Unlink removes the entry itself, never the
                # target of a link, so stale removal is safe.
                os.unlink(os.path.join(live_tests, name))
                removed.append("tests/" + name)
    repo_fixtures = os.path.join(repo_tests, "fixtures")
    if os.path.isdir(repo_fixtures):
        for base, _dirs, names in os.walk(repo_fixtures):
            for name in sorted(names):
                src = os.path.join(base, name)
                rel = os.path.relpath(src, repo_dir).replace(
                    os.sep, "/")
                sync_run_folder.validate_manifest_names([rel])
                src_digest = sync_run_folder.hash_guarded(
                    repo_dir, rel)
                try:
                    dst_digest = sync_run_folder.hash_guarded(
                        live_dir, rel)
                except OSError:
                    dst_digest = None
                if dst_digest != src_digest:
                    sync_run_folder.copy_guarded(
                        repo_dir, rel, live_dir)
                    copied.append(rel)
    return copied, removed

def sync_live(repo_dir, live_dir, check_repo_state=True):
    """Copy manifest set repo to live. Returns (ok, failures, report)."""
    repo_dir = os.path.abspath(repo_dir)
    live_dir = os.path.abspath(live_dir)
    report = {"copied": [], "backed_up": [], "backup_dir": None,
              "release": None}
    try:
        names = _manifest_names(repo_dir)
    except (OSError, ValueError) as exc:
        return False, ["cannot load manifest: %s" % exc], report
    missing = [n for n in names
               if not os.path.isfile(os.path.join(repo_dir, n))]
    if missing:
        return False, ["manifest files missing from repo: "
                       + ", ".join(missing)], report
    # Symlink containment before the drift read and backup
    # copy below touch a joined path. The run folder sync
    # repeats the guard, but by then this function would
    # already have read and backed up through the escape.
    escapes = sync_run_folder.path_failures(names, repo_dir, live_dir)
    if escapes:
        return False, escapes, report
    if check_repo_state:
        failures = _repo_state_failures(repo_dir, names)
        if failures:
            return False, failures, report

    drifted = []
    for name in names:
        live_path = os.path.join(live_dir, name)
        if not os.path.lexists(live_path):
            continue
        try:
            repo_digest = sync_run_folder.hash_guarded(repo_dir, name)
        except OSError as exc:
            return False, ["cannot read repo source: %s" % exc], report
        try:
            live_digest = sync_run_folder.hash_guarded(live_dir, name)
        except OSError:
            # A linked live file cannot be hashed through the
            # guard, so it counts as drifted and the backup
            # copy below refuses it by name before any replace.
            live_digest = None
        if live_digest != repo_digest:
            drifted.append(name)
    if drifted:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        # Create the backup folder exclusively. A folder or
        # link already sitting at the predictable stamp name
        # is skipped for the next suffix, never written into,
        # so a planted symlink there cannot redirect the
        # backup outside.
        backup_dir = None
        for suffix in range(1, 1000):
            candidate = os.path.join(
                os.path.dirname(live_dir),
                "live-drift-backup-" + stamp
                + ("" if suffix == 1 else "-%d" % suffix))
            try:
                os.mkdir(candidate)
                backup_dir = candidate
                break
            except FileExistsError:
                continue
        if backup_dir is None:
            return False, ["cannot create a fresh backup folder "
                           "beside " + live_dir], report
        try:
            for name in drifted:
                sync_run_folder.copy_guarded(
                    live_dir, name, backup_dir)
        except (OSError, ValueError) as exc:
            return False, ["cannot back up drifted live file: %s"
                           % exc], report
        report["backup_dir"] = backup_dir
        report["backed_up"] = drifted

    # Repo to live: the release record is written into live
    # after this copy, so it cannot be required in repo.
    ok, failures, copied = sync_run_folder.sync(
        repo_dir, live_dir,
        os.path.join(repo_dir, "gate_modules_manifest.json"),
        require_release_record=False)
    report["copied"] = copied
    if not ok:
        return False, failures, report
    try:
        tests_copied, tests_removed = sync_tests(repo_dir, live_dir)
    except (OSError, ValueError) as exc:
        return False, ["test sync refused: %s" % exc], report
    report["tests_copied"] = tests_copied
    report["tests_removed"] = tests_removed

    # Record the release from the repo copy of preflight, never a
    # possibly stale live copy.
    import preflight
    try:
        _path, record = preflight.record_release(repo_dir, live_dir)
    except (OSError, ValueError) as exc:
        return False, ["release record refused: %s" % exc], report
    report["release"] = record
    return True, [], report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-dir", default=HERE,
                        help="repo checkout files dir")
    parser.add_argument("--live-dir", required=True,
                        help="live files dir to sync from the repo")
    args = parser.parse_args(argv)
    ok, failures, report = sync_live(args.repo_dir, args.live_dir)
    if not ok:
        print("sync_live_from_repo: FAILED", file=sys.stderr)
        for failure in failures:
            print("  - " + failure, file=sys.stderr)
        return 1
    print("sync_live_from_repo: %d manifest file(s) synced repo to live"
          % len(report["copied"]))
    print("sync_live_from_repo: %d test file(s) synced, %d stale "
          "test file(s) removed"
          % (len(report.get("tests_copied", [])),
             len(report.get("tests_removed", []))))
    if report["backed_up"]:
        print("sync_live_from_repo: %d drifted live file(s) backed up "
              "to %s before replacement: %s"
              % (len(report["backed_up"]), report["backup_dir"],
                 ", ".join(report["backed_up"])))
    print("sync_live_from_repo: release recorded %s"
          % json.dumps(report["release"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
