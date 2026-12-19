#!/usr/bin/env python3
"""temp_guard.py: keep GOAT heavy jobs off the small system temp.

19 Dec 2026: the system temp here is a 512 MB tmpfs and another project's
document conversions filled it to 100% more than once. GOAT jobs that copy
large run artifacts then die mid-write with ENOSPC. This guard gives GOAT
its own TMPDIR on the big disk, warns before the system temp reaches 80%,
and cleans up only GOAT's own stale temp dirs. It never deletes another
project's files, open or not.

Use:
  python3 temp_guard.py --check       preflight verdict, exit 0/2/3
  python3 temp_guard.py --cleanup     remove own stale dirs, then check
  python3 temp_guard.py --print-tmpdir
  TMPDIR=$(python3 temp_guard.py --print-tmpdir) <heavy job>

Exit codes: 0 healthy, 2 alert (system temp at or past 70%, GOAT can still
run from its own TMPDIR), 3 fail (GOAT TMPDIR itself is short of room, do
not start the heavy job).

preflight.py imports preflight_verdict() as check (l). Stdlib only.
"""

import argparse
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(HERE)

# Alert before 80%: 70% warns, 80% is critical. On a 512 MB tmpfs the gap
# between the two is about 51 MB, roughly a few minutes of the leak rate
# seen on 19 Dec 2026, so the alert has to come first.
ALERT_PCT = 70.0
CRITICAL_PCT = 80.0
# Same floor acceptance.py uses for its temp root: a heavy step copies
# artifacts of about 170 MB, so 400 MB free is the smallest safe room.
MIN_GOAT_FREE_MB = 400
# Only dirs with these prefixes are GOAT's own and may ever be cleaned.
OWN_PREFIXES = ("goat-", "acceptance_")
DEFAULT_MAX_AGE_S = 1800


def alert_level(pct):
    if pct >= CRITICAL_PCT:
        return "critical"
    if pct >= ALERT_PCT:
        return "alert"
    return "ok"


def goat_tmpdir(env=None, repo_dir=None):
    """GOAT's own TMPDIR: $GOAT_TMPDIR, else under the workspace scratch.

    The repo normally sits in a workspace folder, so the scratch area is
    the sibling scratch/goat-tmp on the same big disk. A repo elsewhere
    keeps scratch/goat-tmp inside itself. Never the system temp.
    """
    env = os.environ if env is None else env
    if env.get("GOAT_TMPDIR"):
        return env["GOAT_TMPDIR"]
    repo_dir = os.path.abspath(repo_dir or REPO_DIR)
    # Walk up: the repo checkout and the live files dir both sit under a
    # workspace folder, at different depths.
    node = repo_dir
    while True:
        if os.path.basename(node) == "workspace":
            return os.path.join(node, "scratch", "goat-tmp")
        parent = os.path.dirname(node)
        if parent == node:
            break
        node = parent
    return os.path.join(repo_dir, "scratch", "goat-tmp")


def ensure_tmpdir(env=None, repo_dir=None, override=None):
    """Create GOAT's TMPDIR and point this process and children at it."""
    env = os.environ if env is None else env
    path = override or goat_tmpdir(env=env, repo_dir=repo_dir)
    os.makedirs(path, exist_ok=True)
    env["TMPDIR"] = path
    if env is os.environ:
        # Only the real process env moves this process's temp root. A
        # caller passing its own dict is preparing a child env.
        tempfile.tempdir = path
    return path


def _usage(path):
    usage = shutil.disk_usage(path)
    return usage.total, usage.used, usage.free


def _pct(used, total):
    return (100.0 * used / total) if total else 100.0


def preflight_verdict(system_tmp=None, goat_dir=None, usage_fn=None):
    """Verdict for a heavy job. Returns {status, notes, figures}.

    FAIL only when GOAT's own TMPDIR is short of room, because that is
    where the job will write. A filling system temp is a WARN with an
    alert line: other tools still use it, and someone should look before
    it reaches 80%, but it must not stop a GOAT run that no longer
    depends on it.
    """
    usage_fn = usage_fn or _usage
    system_tmp = system_tmp or tempfile.gettempdir()
    goat_dir = goat_dir or goat_tmpdir()
    notes = []
    status = "PASS"

    s_total, s_used, s_free = usage_fn(system_tmp)
    s_pct = _pct(s_used, s_total)
    level = alert_level(s_pct)
    if level != "ok":
        status = "WARN"
        notes.append(
            f"ALERT system temp {system_tmp} is {s_pct:.0f}% full "
            f"({s_free // (1024 * 1024)} MB free, {level}). GOAT writes "
            f"to {goat_dir} instead. Find the owner before it fills; "
            "do not delete other projects' active files.")

    # The folder may not exist yet on a first run. Judge the disk it will
    # sit on by walking up to the nearest existing parent.
    probe = goat_dir
    while probe and not os.path.isdir(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    try:
        g_total, g_used, g_free = usage_fn(probe or goat_dir)
    except OSError:
        g_total, g_used, g_free = 0, 0, 0
    g_free_mb = g_free // (1024 * 1024)
    if g_free_mb < MIN_GOAT_FREE_MB:
        status = "FAIL"
        notes.append(
            f"GOAT TMPDIR {goat_dir} has only {g_free_mb} MB free, "
            f"under the {MIN_GOAT_FREE_MB} MB floor. Heavy jobs would "
            "die mid-write. Free space or set GOAT_TMPDIR elsewhere.")
    else:
        notes.append(
            f"GOAT TMPDIR {goat_dir}: {g_free_mb} MB free. "
            f"System temp {system_tmp}: {s_pct:.0f}% full.")

    return {"status": status, "notes": notes,
            "system_tmp_pct": round(s_pct, 1),
            "goat_free_mb": int(g_free_mb)}


def open_paths():
    """Paths held open by any process, best effort via /proc (Linux).

    Used only to avoid deleting a dir a process still has open. An empty
    result on a system without /proc is fine: the age threshold is the
    main safety, this is the second lock.
    """
    found = set()
    proc = "/proc"
    if not os.path.isdir(proc):
        return found
    for pid in os.listdir(proc):
        if not pid.isdigit():
            continue
        for link in (os.path.join(proc, pid, "cwd"),):
            try:
                found.add(os.readlink(link))
            except OSError:
                pass
        fd_dir = os.path.join(proc, pid, "fd")
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            try:
                found.add(os.readlink(os.path.join(fd_dir, fd)))
            except OSError:
                pass
    return found


def cleanup_own(root, max_age_s=DEFAULT_MAX_AGE_S, now=None,
                open_paths=None):
    """Remove GOAT's own stale temp dirs under root. Returns removed list.

    A dir is removed only when all of these hold: its name starts with a
    GOAT prefix, it is a real directory and not a symlink, it is older
    than max_age_s, and no process holds it or anything inside it open.
    Anything else, including other projects' dirs, is left alone.
    """
    now = time.time() if now is None else now
    if open_paths is None:
        open_paths = open_paths()
    root = os.path.abspath(root)
    removed = []
    try:
        names = os.listdir(root)
    except OSError:
        return removed
    for name in sorted(names):
        if not name.startswith(OWN_PREFIXES):
            continue
        path = os.path.join(root, name)
        if os.path.islink(path) or not os.path.isdir(path):
            continue
        if os.path.dirname(os.path.realpath(path)) != os.path.realpath(root):
            continue
        try:
            age = now - os.stat(path).st_mtime
        except OSError:
            continue
        if age <= max_age_s:
            continue
        if any(p == path or p.startswith(path + os.sep)
               for p in open_paths):
            continue
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            removed.append(path)
    return removed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cleanup", action="store_true",
                        help="remove own stale temp dirs first")
    parser.add_argument("--max-age-s", type=int, default=DEFAULT_MAX_AGE_S,
                        help="stale threshold in seconds (default 1800)")
    parser.add_argument("--print-tmpdir", action="store_true",
                        help="create and print GOAT's TMPDIR, then exit")
    parser.add_argument("--json", action="store_true",
                        help="print the verdict as JSON")
    args = parser.parse_args(argv)

    system_tmp = tempfile.gettempdir()
    goat_dir = ensure_tmpdir()
    if args.print_tmpdir:
        print(goat_dir)
        return 0

    removed = []
    if args.cleanup:
        held = open_paths()
        for root in {goat_dir, system_tmp}:
            removed += cleanup_own(root, max_age_s=args.max_age_s,
                                   open_paths=held)

    verdict = preflight_verdict(system_tmp=system_tmp, goat_dir=goat_dir)
    verdict["removed_own_stale"] = removed
    if args.json:
        print(json.dumps(verdict, indent=2))
    else:
        for path in removed:
            print(f"removed own stale temp dir {path}")
        for note in verdict["notes"]:
            print(note)
        print(f"TEMP GUARD: {verdict['status']}")
    return {"PASS": 0, "WARN": 2, "FAIL": 3}[verdict["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
