"""Exact head health check for a synced files tree.

Reads only. No writes, no network, no credential. The caller binds the
expected full head hash and the expected content hash in the slot record
before the slot runs. Exit 0 only when the manifest name union, every
named file, the content hash, and the checkout head where present all
match. Any mismatch prints one named stop line and exits nonzero. The
answer is the same on a halt day as on a board day.
"""

import hashlib
import json
import os
import re
import sys
from pathlib import Path

MANIFEST_NAME = "gate_modules_manifest.json"
HEAD_RE = re.compile(r"[0-9a-f]{40}")
HASH_RE = re.compile(r"[0-9a-f]{64}")


class Stop(Exception):
    def __init__(self, reason, detail=""):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


def _is_unsafe_name(name):
    if not isinstance(name, str) or not name:
        return True
    if name.startswith("/") or "\\" in name or "\0" in name:
        return True
    return any(part in ("", ".", "..") for part in name.split("/"))


def manifest_names(manifest_path):
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Stop("manifest_missing", str(manifest_path))
    except (OSError, ValueError):
        raise Stop("manifest_unreadable", str(manifest_path))
    if not isinstance(data, dict):
        raise Stop("manifest_unreadable", str(manifest_path))
    names = set()
    for key in ("modules", "import_closure"):
        values = data.get(key)
        if not isinstance(values, list):
            raise Stop("manifest_unreadable", key)
        for name in values:
            if _is_unsafe_name(name):
                raise Stop("unsafe_manifest_name", str(name))
            names.add(name)
    if not names:
        raise Stop("manifest_empty", str(manifest_path))
    return names


def content_hash(files_dir, names, manifest_path):
    digest = hashlib.sha256()
    entries = sorted(names)
    if manifest_path.parent == files_dir:
        entries = sorted(set(entries) | {manifest_path.name})
    for name in entries:
        path = files_dir
        for part in name.split("/"):
            path = path / part
            if path.is_symlink():
                raise Stop("not_regular_file", name)
        if path.exists() and not path.is_file():
            raise Stop("not_regular_file", name)
        if not path.is_file():
            raise Stop("missing_file", name)
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        try:
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(65536), b""):
                    digest.update(chunk)
        except OSError:
            raise Stop("unreadable_file", name)
        digest.update(b"\0")
    return digest.hexdigest()


def _git_dir(checkout):
    marker = checkout / ".git"
    if marker.is_dir():
        return marker
    if marker.is_file():
        try:
            text = marker.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        if text.startswith("gitdir:"):
            target = Path(text[len("gitdir:"):].strip())
            if not target.is_absolute():
                target = checkout / target
            return target
    return None


def checkout_head(checkout):
    git_dir = _git_dir(checkout)
    if git_dir is None:
        return None
    try:
        head = (git_dir / "HEAD").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if HEAD_RE.fullmatch(head):
        return head
    if not head.startswith("ref:"):
        return None
    ref = head[len("ref:"):].strip()
    if _is_unsafe_name(ref):
        return None
    common = git_dir
    commondir = git_dir / "commondir"
    if commondir.is_file():
        try:
            target = Path(commondir.read_text(encoding="utf-8").strip())
        except OSError:
            target = None
        if target is not None:
            common = target if target.is_absolute() else git_dir / target
    for base in (git_dir, common):
        ref_file = base / ref
        if ref_file.is_file():
            try:
                value = ref_file.read_text(encoding="utf-8").strip()
            except OSError:
                return None
            return value if HEAD_RE.fullmatch(value) else None
        packed = base / "packed-refs"
        if packed.is_file():
            try:
                lines = packed.read_text(encoding="utf-8").splitlines()
            except OSError:
                return None
            for line in lines:
                parts = line.split()
                if len(parts) == 2 and parts[1] == ref and HEAD_RE.fullmatch(parts[0]):
                    return parts[0]
    return None


def canonical_path(value, key):
    """Resolve an explicit path, refusing any linked component.

    The lexical absolute spelling collapses dot and dotdot without
    following links. When resolution lands anywhere else, some
    component of the spelling was a link, so the path does not prove
    the exact tree it names. Relative spellings and resolution errors
    such as a symlink loop stop the same way. Callers must bind
    canonical absolute paths.
    """
    if not Path(value).is_absolute():
        raise Stop("symlink_path", key)
    lexical = Path(os.path.abspath(value))
    try:
        resolved = Path(value).resolve()
    except (OSError, RuntimeError):
        raise Stop("symlink_path", key)
    if resolved != lexical:
        raise Stop("symlink_path", key)
    return resolved


def parse_args(argv):
    args = {"files_dir": None, "manifest": None, "checkout": None,
            "expected_head": None, "expected_content_hash": None}
    flags = {"--files-dir": "files_dir", "--manifest": "manifest",
             "--checkout": "checkout", "--expected-head": "expected_head",
             "--expected-content-hash": "expected_content_hash"}
    index = 0
    while index < len(argv):
        flag = argv[index]
        if flag not in flags or index + 1 >= len(argv):
            raise Stop("bad_arguments", flag)
        args[flags[flag]] = argv[index + 1]
        index += 2
    if not args["expected_head"] or not args["expected_content_hash"]:
        raise Stop("bad_arguments", "expected head and content hash are required")
    return args


def main(argv=None):
    try:
        args = parse_args(sys.argv[1:] if argv is None else argv)
        if not HEAD_RE.fullmatch(args["expected_head"]):
            raise Stop("bad_expected_head", args["expected_head"])
        if not HASH_RE.fullmatch(args["expected_content_hash"]):
            raise Stop("bad_expected_content_hash", args["expected_content_hash"])
        files_dir = canonical_path(args["files_dir"], "files_dir") \
            if args["files_dir"] else Path(__file__).resolve().parent
        manifest_path = canonical_path(args["manifest"], "manifest") \
            if args["manifest"] else files_dir / MANIFEST_NAME
        checkout = canonical_path(args["checkout"], "checkout") \
            if args["checkout"] else None
        if manifest_path.parent != files_dir:
            raise Stop("manifest_outside_files_dir", manifest_path.name)
        names = manifest_names(manifest_path)
        actual_hash = content_hash(files_dir, names, manifest_path)
        if actual_hash != args["expected_content_hash"]:
            raise Stop("content_hash_mismatch", actual_hash)
        if checkout is not None:
            head = checkout_head(checkout)
            if head is None:
                raise Stop("checkout_head_missing", args["checkout"])
        else:
            head = checkout_head(files_dir.parent)
        if head is not None and head != args["expected_head"]:
            raise Stop("head_mismatch", head)
        print("HEAD_HEALTH OK head=%s files=%d content_hash=%s"
              % (head or "absent", len(names), actual_hash))
        return 0
    except Stop as stop:
        safe = "".join(c if 33 <= ord(c) <= 126 else "_" for c in stop.detail)[:200]
        detail = (" detail=" + safe) if safe else ""
        print("HEAD_HEALTH STOP reason=%s%s" % (stop.reason, detail))
        return 1


if __name__ == "__main__":
    sys.exit(main())
