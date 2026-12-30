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

The guard runs once, so the copy itself is guarded too. A
source file is opened without following a final symlink and
refused when its link count is above one, because a hardlink
inside the folder would otherwise read an outside file into
the copy wearing a gate module name. Destination parents are
walked one component at a time without following symlinks,
the temp file is created exclusively in that folder, and the
rename swaps the directory entry, so a link planted at the
destination name is replaced itself and the outside file it
pointed at is never truncated. Hash reads use the same
guarded open, so check-only mode cannot bless an outside
inode that happens to carry matching bytes.
"""
import argparse
import hashlib
import json
import os
import re
import secrets
import stat as stat_mod
import sys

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


# Guarded copy primitives, shared with sync_live_from_repo so
# the backup copy and the test sync cannot drift back to a
# plain open of the destination name. The root folder itself
# is the caller's choice and may be a symlink; every component
# below it is opened without following a symlink where the
# platform supports dir_fd, so a component swapped after the
# path_failures guard still refuses at copy time.
_DIR_FD = hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd


def _open_parent(root, name, create=False):
    """Open the parent folder of name below root, guarded.

    Returns (dir_fd, basename). With dir_fd support each
    component is opened O_DIRECTORY and O_NOFOLLOW relative
    to the previous one, and create makes missing components
    with mkdir relative to the same descriptor, so no swapped
    symlink component is ever followed. Without dir_fd the
    components are checked with lstat and the parent path is
    returned instead of a descriptor; that fallback leaves a
    narrow swap window and is named as such in lane 4467.
    """
    parts = name.split("/")
    parent_parts, base = parts[:-1], parts[-1]
    if not _DIR_FD:
        probe = root
        for part in parent_parts:
            probe = os.path.join(probe, part)
            if os.path.islink(probe):
                raise OSError(
                    f"destination parent symlink refuses sync: {name}")
            if create:
                os.makedirs(probe, exist_ok=True)
        return (os.path.join(root, *parent_parts)
                if parent_parts else root), base
    if create:
        os.makedirs(root, exist_ok=True)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parent_parts:
            if create:
                try:
                    os.mkdir(part, 0o777, dir_fd=fd)
                except FileExistsError:
                    pass
            nxt = os.open(part,
                          os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                          dir_fd=fd)
            os.close(fd)
            fd = nxt
    except BaseException:
        os.close(fd)
        raise
    return fd, base


def _close_parent(parent):
    if _DIR_FD and isinstance(parent, int):
        os.close(parent)


def open_guarded_source(root, name):
    """Open name below root for reading, refusing links.

    The final component is opened without following a symlink
    and the opened file must be a regular file with link
    count one. A hardlink to an outside file and a symlink
    swapped in after the guard both refuse by name, and the
    descriptor returned is the inode that was checked, so
    the caller hashes and copies exactly that inode.
    Returns (file object, stat result). Caller closes.
    """
    validate_manifest_names([name])
    parent, base = _open_parent(root, name)
    try:
        if _DIR_FD:
            fd = os.open(base, os.O_RDONLY | os.O_NOFOLLOW,
                         dir_fd=parent)
        else:
            path = os.path.join(parent, base)
            before = os.lstat(path)
            if stat_mod.S_ISLNK(before.st_mode):
                raise OSError(f"source symlink refuses sync: {name}")
            fd = os.open(path, os.O_RDONLY)
            after = os.fstat(fd)
            if (before.st_dev, before.st_ino) != \
                    (after.st_dev, after.st_ino):
                os.close(fd)
                raise OSError(
                    f"source swapped during open refuses sync: {name}")
    finally:
        _close_parent(parent)
    st = os.fstat(fd)
    if not stat_mod.S_ISREG(st.st_mode):
        os.close(fd)
        raise OSError(f"source is not a regular file: {name}")
    if st.st_nlink > 1:
        os.close(fd)
        raise OSError(
            f"source hardlink (link count {st.st_nlink}) "
            f"refuses sync: {name}")
    return os.fdopen(fd, "rb"), st


def hash_guarded(root, name):
    """sha256 of name below root through the guarded open."""
    h = hashlib.sha256()
    with open_guarded_source(root, name)[0] as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def copy_guarded(src_root, src_name, dst_root, dst_name=None):
    """Copy one named file between folders, guarded both sides.

    Source reads through open_guarded_source. The destination
    temp file is created exclusively in the guarded parent
    folder, carries the source permission bits exactly, and
    is renamed over the destination name inside that folder,
    so a hardlink or symlink planted at the destination name
    is replaced itself and its outside target is untouched.
    Returns the sha256 of the bytes copied.
    """
    dst_name = dst_name or src_name
    validate_manifest_names([dst_name])
    inp, st = open_guarded_source(src_root, src_name)
    try:
        parent, base = _open_parent(dst_root, dst_name, create=True)
    except BaseException:
        inp.close()
        raise
    tmp_name = None
    try:
        h = hashlib.sha256()
        for _ in range(100):
            tmp_name = ".sync-" + secrets.token_hex(8)
            try:
                if _DIR_FD:
                    fd = os.open(tmp_name,
                                 os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                                 0o600, dir_fd=parent)
                else:
                    fd = os.open(os.path.join(parent, tmp_name),
                                 os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                                 0o600)
                break
            except FileExistsError:
                tmp_name = None
        if tmp_name is None:
            raise OSError(f"cannot create temp file for: {dst_name}")
        try:
            with os.fdopen(fd, "wb") as out:
                for chunk in iter(lambda: inp.read(1 << 20), b""):
                    h.update(chunk)
                    out.write(chunk)
            # mkstemp shape: the temp starts mode 0600, so carry
            # the source permission bits across masked to 0o777,
            # so setuid, setgid and sticky bits never ride the
            # copy, before the rename.
            if _DIR_FD:
                os.chmod(tmp_name, st.st_mode & 0o777,
                         dir_fd=parent)
                os.replace(tmp_name, base, src_dir_fd=parent,
                           dst_dir_fd=parent)
            else:
                os.chmod(os.path.join(parent, tmp_name),
                         st.st_mode & 0o777)
                os.replace(os.path.join(parent, tmp_name),
                           os.path.join(parent, base))
            tmp_name = None
        finally:
            if tmp_name is not None:
                try:
                    if _DIR_FD:
                        os.unlink(tmp_name, dir_fd=parent)
                    else:
                        os.unlink(os.path.join(parent, tmp_name))
                except OSError:
                    pass
        return h.hexdigest()
    finally:
        inp.close()
        _close_parent(parent)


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
        dst = os.path.join(run_dir, name)
        try:
            if not check_only:
                # Guarded copy: the source inode checked is the
                # inode copied, a hardlink source refuses by
                # name, and the destination rename swaps the
                # entry inside a parent folder opened without
                # following symlinks, so a swap after the guard
                # above still cannot read or write outside.
                digest = copy_guarded(live_dir, name, run_dir)
                copied.append(name)
            else:
                digest = hash_guarded(live_dir, name)
            if not os.path.lexists(dst):
                failures.append(f"missing in run folder {run_dir}: {name}")
                continue
            if digest != hash_guarded(run_dir, name):
                failures.append(
                    f"hash mismatch after sync (live vs run folder): {name}")
        except (OSError, ValueError) as e:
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
