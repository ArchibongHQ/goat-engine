#!/usr/bin/env python3
"""sync_run_folder.py — copy the gate/verification module set into a run folder.

Usage:
  python3 sync_run_folder.py --live-dir <live files dir> --run-dir <run folder>
  python3 sync_run_folder.py --live-dir <dir> --run-dir <dir> --check-only
  python3 sync_run_folder.py --live-dir <dir> --run-dir <dir> --manifest <path>

Copies exactly the set in gate_modules_manifest.json (core modules plus
their proven import closure) from the live files dir into the run folder,
then verifies every copied file's sha256 against its source. Exit non-zero
naming any missing source file, any copy failure, or any hash mismatch —
never a silent partial sync.

This kills the F-263 class: on 10 Dec 2026 seven gate modules were missing
from the run folder and each blocked a step with a ModuleNotFoundError
(goal_verifier.py without goat_verifier, xg join without xg_fetcher,
run_checklist.py without run_manifest/goat_errors, story check without
story_validator, send_telegram.py without goat_env). The sync step that
was supposed to copy them had no canonical list to copy from — this
manifest is that list, and this script is the step that uses it.

--check-only copies nothing: it verifies the run folder already holds the
full set at the live hashes, and fails naming every drifted or missing file.
That is the mode the pre-flight gate uses after a sync.

The manifest set plus one named extra is copied: release_sha.json,
the release record carrying the manifest digest and the executing
head. It never joins the manifest union, because it carries that
digest and would otherwise depend on itself. A missing live release
record fails the sync by name before any write, because booking from
a run folder without it would refuse anyway; check-only mode names a
missing or drifted run folder copy and writes nothing. Nothing is
deleted from the run folder:
a stale extra file there is a separate problem, never fixed by deleting
run outputs from a sync step.

The manifest is not trusted input. Every name must be a plain
relative path with no dot or dot-dot component, the resolved
source must stay inside the source folder, and no destination
path component may be a symlink. A name that escapes either
folder by spelling or by symlink refuses by name before any
write, so a corrupted manifest cannot read or overwrite files
outside the two folders it was handed.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MANIFEST = os.path.join(HERE, "gate_modules_manifest.json")
RELEASE_RECORD_NAME = "release_sha.json"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def validate_manifest_names(names):
    """Refuse any manifest name that is not a plain relative path.

    Raises ValueError naming every bad entry. A lawful name is
    text like "engine/goat_verifier.py": relative, forward
    slashes only, no empty, dot, or dot-dot component. Anything
    else could join outside the folder the caller named, so it
    never reaches a path join.
    """
    bad = []
    for name in names:
        if (not isinstance(name, str) or not name
                or "\x00" in name or "\\" in name
                or name.startswith("/") or _DRIVE_RE.match(name)
                or any(part in ("", ".", "..")
                       for part in name.split("/"))):
            bad.append(repr(name))
    if bad:
        raise ValueError(
            "manifest lists unsafe name(s), refusing traversal: "
            + ", ".join(bad))
    return names


def _inside(root, path):
    return os.path.commonpath([root, path]) == root


def path_failures(names, live_dir, run_dir):
    """Name every entry whose real path escapes its folder.

    Spelling alone cannot stop a symlink, so the source side
    resolves the full path and requires it inside the resolved
    source folder. The destination side refuses any existing
    symlink component, file or parent, because a copy or a
    check-only hash read through it would touch a file outside
    the destination folder. Returns failure strings, empty
    when every name is contained.
    """
    failures = []
    live_root = os.path.realpath(live_dir)
    run_root = os.path.realpath(run_dir)
    for name in names:
        src = os.path.join(live_dir, name)
        if os.path.lexists(src) and not _inside(
                live_root, os.path.realpath(src)):
            failures.append(
                f"source symlink escapes live dir {live_dir}: {name}")
        dst = os.path.join(run_dir, name)
        probe = run_dir
        linked = False
        for part in name.split("/")[:-1]:
            probe = os.path.join(probe, part)
            if os.path.islink(probe):
                linked = True
        if linked or os.path.islink(dst):
            failures.append(
                f"destination symlink refuses sync into "
                f"{run_dir}: {name}")
        elif not _inside(run_root, os.path.realpath(
                os.path.dirname(dst) or run_dir)):
            failures.append(
                f"destination escapes run folder {run_dir}: {name}")
    return failures


def load_manifest(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    names = list(data.get("modules", [])) + list(data.get("import_closure", []))
    if not names:
        raise ValueError(f"manifest {path} lists no modules")
    if len(names) != len(set(names)):
        dupes = sorted({n for n in names if names.count(n) > 1})
        raise ValueError(f"manifest {path} lists duplicates: {dupes}")
    return validate_manifest_names(names)


def sync(live_dir, run_dir, manifest_path, check_only=False,
         require_release_record=True):
    """Copy (unless check_only) and verify the manifest set.

    Returns (ok, failures, copied): failures is a list of human-readable
    fault strings, each naming the file at fault.
    """
    failures = []
    try:
        names = load_manifest(manifest_path)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        return False, [f"cannot load manifest {manifest_path}: {e}"], []
    if RELEASE_RECORD_NAME in names:
        failures.append(
            "manifest lists %s; the release record carries the "
            "manifest digest and must never join the manifest "
            "union it would then depend on" % RELEASE_RECORD_NAME)
        names = [n for n in names if n != RELEASE_RECORD_NAME]
    # Containment before any read or write through a joined
    # path. The release record extra rides the same guard when
    # it exists, because it is copied by the same loop.
    guarded = list(names)
    if os.path.lexists(os.path.join(live_dir, RELEASE_RECORD_NAME)):
        guarded.append(RELEASE_RECORD_NAME)
    escapes = path_failures(guarded, live_dir, run_dir)
    if escapes:
        return False, failures + escapes, []
    missing_sources = [n for n in names
                       if not os.path.isfile(os.path.join(live_dir, n))]
    if missing_sources:
        failures.append(
            "missing source file(s) in live dir %s: %s"
            % (live_dir, ", ".join(missing_sources)))
        # Still check/copy the rest so one report names every fault.
        names = [n for n in names if n not in missing_sources]
    if require_release_record and not os.path.isfile(
            os.path.join(live_dir, RELEASE_RECORD_NAME)):
        # Before any write: a run folder synced without the
        # release record would refuse at booking anyway, and a
        # partial sync beside that refusal only muddies which
        # files the run folder actually holds.
        failures.append(
            "missing live release record %s in live dir %s; "
            "sync refuses before writing anything, record a "
            "release first" % (RELEASE_RECORD_NAME, live_dir))
        return False, failures, []
    copied = []
    extra = [RELEASE_RECORD_NAME] if os.path.isfile(
        os.path.join(live_dir, RELEASE_RECORD_NAME)) else []
    for name in names + extra:
        src = os.path.join(live_dir, name)
        dst = os.path.join(run_dir, name)
        try:
            if not check_only:
                os.makedirs(os.path.dirname(dst) or run_dir, exist_ok=True)
                fd, tmp = tempfile.mkstemp(prefix=".sync-",
                                           dir=os.path.dirname(dst) or run_dir)
                try:
                    with os.fdopen(fd, "wb") as out:
                        with open(src, "rb") as inp:
                            shutil.copyfileobj(inp, out)
                    # mkstemp creates mode 0600, so without this the
                    # synced copy loses the executable bit and the
                    # wrapper and CLI entrypoints arrive correct but
                    # not executable. Carry the source permission
                    # bits across exactly, never widened beyond the
                    # source mode, before the atomic replace.
                    os.chmod(tmp, os.stat(src).st_mode & 0o7777)
                    os.replace(tmp, dst)
                except BaseException:
                    try:
                        os.unlink(tmp)
                    except OSError:
                        pass
                    raise
                copied.append(name)
            if not os.path.isfile(dst):
                failures.append(f"missing in run folder {run_dir}: {name}")
                continue
            if sha256_file(src) != sha256_file(dst):
                failures.append(
                    f"hash mismatch after sync (live vs run folder): {name}")
        except OSError as e:
            failures.append(f"cannot sync {name} -> {dst}: {e}")
    return (not failures), failures, copied


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live-dir", required=True,
                   help="live/canonical files dir (source of the copy)")
    p.add_argument("--run-dir", required=True,
                   help="run folder (destination of the copy)")
    p.add_argument("--manifest", default=DEFAULT_MANIFEST,
                   help="gate_modules_manifest.json (default: beside this script)")
    p.add_argument("--check-only", action="store_true",
                   help="verify only, copy nothing")
    args = p.parse_args(argv)
    ok, failures, copied = sync(args.live_dir, args.run_dir,
                                args.manifest, check_only=args.check_only)
    if ok:
        verb = "verified in sync" if args.check_only else "synced and verified"
        print(f"sync_run_folder: {len(copied) if not args.check_only else 'all'} "
              f"module(s) {verb}: {args.run_dir}")
        return 0
    print("sync_run_folder: FAILED — run folder is NOT in sync:", file=sys.stderr)
    for f in failures:
        print(f"  - {f}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
