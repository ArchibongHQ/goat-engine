#!/usr/bin/env python3
"""Security Enforcement scanner. Standard library only, offline.

Scans text files for known secret shapes and dangerous code patterns.
Never executes what it scans. Never prints a matched value: findings
carry rule, severity, path and line only. Files whose names look like
secret stores are reported by name and are never opened.

Usage:
  security_enforcement.py scan [path] [--baseline FILE]
      [--expect-head SHA] [--format text|json] [--today YYYY-MM-DD]
      [--tracked-only [--tracked-subfolder]]

With --tracked-only the scan reads git blobs, never working tree
bytes, so ignored residue, index flags, sparse checkout and
working tree encoding transforms cannot separate the scanned bytes
from the committed bytes. When an expected head is named, the
blobs come from that exact commit. Otherwise they come from the
stage zero index, and unmerged stages refuse. A supplied empty
expected head refuses instead of downgrading to the index.
Hidden assume-unchanged and skip-worktree index flags in scope
refuse the tracked scan, so a sparse checkout must widen before
this gate can pass. A large file
storage pointer blob, null byte content and every skipped binary
file are named coverage gaps, never counted as scanned. Lock
files are text and are scanned. The dirty check
judges tracked changes only. A secret in a tracked file still
fails. The scan root must be the git top level. A tracked
subfolder is a narrower scope and must be named explicitly with
--tracked-subfolder, so an untracked temporary folder inside a
checkout can never pass as an empty repository scan. Findings in a
subfolder scan carry repository relative paths, so one baseline
serves both scopes. Every inherited git environment variable is
removed before any git call, because the scanner only runs local
read-only git commands and needs none of them. Replacement
objects are disabled on every git call for the same reason.
Without the tracked-only flag the whole tree under the path is
scanned, which suits an ad hoc check of an export folder.
  security_enforcement.py profiles

Exit codes: 0 ship, 1 ship with named warnings, 2 do not ship,
3 usage error or exact-head mismatch.

Baseline file format (JSON):
  {"entries": [{"rule": "SEC-...", "path": "relative/path.py",
                "fingerprint": "16 hex chars from a scan finding",
                "reason": "why this is a false positive",
                "expiry": "YYYY-MM-DD", "reviewer": "name"}]}
An entry missing reason, expiry or reviewer, or past its expiry, is
not applied and is itself a high finding.

Inline allowance: put `security-allow: SEC-RULE-ID written reason`
on the same line. The allowance is counted and named in the report.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import threading

SEVERITIES = ("critical", "high", "medium", "low")

# Rule table: id, severity, compiled pattern, file suffixes or None for
# all text files, plain message. Patterns are written so this file does
# not match its own rules when the repository scans itself.
_PK = "PRIVATE" + " KEY"
RULES = [
    ("SEC-PRIVATE-KEY", "critical",
     re.compile(r"-----BEGIN [A-Z ]*" + _PK + r"-----"), None,
     "private key material in a tracked file"),
    ("SEC-AWS-KEY", "critical",
     re.compile(r"\bAKIA[0-9A-Z]{16}\b"), None,
     "Amazon Web Services access key shape"),
    ("SEC-GITHUB-TOKEN", "critical",
     re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"
                r"|\bgithub_pat_[A-Za-z0-9_]{20,}\b"), None,
     "GitHub token shape"),
    ("SEC-SLACK-TOKEN", "critical",
     re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), None,
     "Slack token shape"),
    ("SEC-BEARER", "high",
     re.compile(r"(?i)\bauthorization\s*[:=]\s*['\"]?bearer\s+"
                r"[A-Za-z0-9._\-]{16,}"), None,
     "hardcoded bearer credential"),
    ("SEC-HARDCODED-SECRET", "high",
     re.compile(r"(?i)\b(api[_-]?key|secret|password|passwd|token|"
                r"client[_-]?secret)\b\s*[:=]\s*['\"]([^'\"]{12,})['\"]"),
     None, "hardcoded secret-looking literal assigned in code"),
    ("SEC-SHELL-TRUE", "high",
     re.compile(r"\bshell\s*=\s*True\b|\bos\.system\s*\(|"
                r"\bshell\s*:\s*true\b"),
     (".py", ".js", ".ts", ".mjs"), "shell command execution sink"),
    ("SEC-EVAL-EXEC", "high",
     re.compile(r"(?<![\w.])(eval|exec|Function)\s*\("),
     (".py", ".js", ".ts", ".mjs"), "dynamic code execution sink"),
    ("SEC-UNSAFE-DESERIALIZE", "high",
     re.compile(r"\bpickle\.loads?\s*\(|\byaml\.load\s*\((?![^)]*Safe)"),
     (".py",), "unsafe deserialisation sink"),
    ("SEC-TLS-VERIFY-OFF", "medium",
     re.compile(r"\bverify\s*=\s*False\b|rejectUnauthorized\s*:\s*false"),
     (".py", ".js", ".ts", ".mjs"), "transport security verification disabled"),
    ("SEC-DEBUG-ON", "medium",
     re.compile(r"\bDEBUG\s*=\s*True\b|\bdebug\s*=\s*True\b"),
     (".py",), "debug mode enabled in code"),
    ("SEC-CORS-WILDCARD", "medium",
     re.compile(r"Access-Control-Allow-Origin['\"]?\s*[:=,]\s*['\"]\*['\"]"
                r"|cors\([^)]*origin\s*:\s*['\"]\*['\"]"),
     (".py", ".js", ".ts", ".mjs"), "wildcard cross-origin allowance"),
    # Reserved and local hosts are not plaintext exposure: loopback,
    # single-label service names, and the example, invalid, test and
    # local reserved suffixes only ever appear as fixtures or local
    # wiring. A real dotted host over http still flags.
    ("SEC-PLAINTEXT-HTTP", "low",
     re.compile(r"http://(?!localhost(?::\d+)?(?:[/'\"\s]|$)|"
                r"127\.0\.0\.1|0\.0\.0\.0|www\.w3\.org|schemas\.|"
                r"example\.|[A-Za-z0-9\-]+\.example(?:\.[A-Za-z]{2,})?"
                r"(?::\d+)?(?:[/'\"\s]|$)|"
                r"[A-Za-z0-9.\-]+\.(?:invalid|test|local|internal)"
                r"(?::\d+)?(?:[/'\"\s]|$)|"
                r"[A-Za-z0-9\-]+(?::\d+)?(?:[/'\"\s]|$))"
                r"[A-Za-z0-9.\-]+"),
     (".py", ".js", ".ts", ".mjs"), "plaintext http address in code"),
]

PROFILES = {
    "web": ["SEC-HARDCODED-SECRET", "SEC-BEARER", "SEC-CORS-WILDCARD",
            "SEC-TLS-VERIFY-OFF", "SEC-DEBUG-ON", "SEC-PLAINTEXT-HTTP"],
    "data": ["SEC-PRIVATE-KEY", "SEC-AWS-KEY", "SEC-GITHUB-TOKEN",
             "SEC-SLACK-TOKEN", "SEC-HARDCODED-SECRET", "SEC-ENV-FILE",
             "SEC-SECRET-FILE"],
    "agent": ["SEC-EVAL-EXEC", "SEC-SHELL-TRUE",
              "SEC-UNSAFE-DESERIALIZE", "SEC-HARDCODED-SECRET"],
    "supply": ["SEC-PRIVATE-KEY", "SEC-GITHUB-TOKEN", "SEC-ENV-FILE"],
}

SECRET_FILE_NAMES = re.compile(
    r"(^\.env($|\.(?!example$|sample$|template$)))"
    r"|(\.(pem|key|p12|pfx)$)|(^id_(rsa|ed25519|ecdsa)$)"
    r"|(^credentials?($|\.))|(^\.netrc$)", re.IGNORECASE)
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv",
             "worktrees", ".tox", "dist", "build"}
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico",
                   ".pdf", ".zip", ".gz", ".tar", ".xz", ".woff",
                   ".woff2", ".ttf", ".otf", ".mp3", ".mp4", ".mov",
                   ".db", ".sqlite", ".pyc", ".so", ".dylib", ".dll",
                   ".exe", ".bin"}
PLACEHOLDER_WORDS = ("example", "placeholder", "changeme", "your_",
                     "your-", "xxx", "test", "fake", "dummy", "sample",
                     "redacted", "not-a-real", "not_a_real", "todo",
                     "insert", "replace", "<", "${", "os.environ",
                     "getenv", "process.env", "none", "null")
MAX_FILE_BYTES = 2_000_000
ALLOW_RE = re.compile(r"security-allow:\s*(SEC-[A-Z\-]+)\s+(\S.*)$")
# Cheap keyword prefilter: a line with none of these words cannot match
# any rule, so the full patterns never run on it.
TRIGGERS = ("begin", "akia", "ghp_", "gho_", "ghu_", "ghs_", "ghr_",
            "github_pat", "xox", "bearer", "api", "secret", "password",
            "passwd", "token", "shell", "os.system", "eval", "exec",
            "function",
            "pickle", "yaml.load", "verify", "rejectunauthorized",
            "debug", "access-control", "cors", "http://")


def fingerprint(rule, rel_path, line):
    raw = rule + "|" + rel_path + "|" + line.strip()
    return hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()[:16]


def credential_like(value):
    """A literal only counts when its shape looks like a credential.

    Plain lowercase words are usually configuration names, labels or
    environment variable names, and flagging them drowns real findings.
    """
    if " " in value or len(value) < 12:
        return False
    has_digit = any(c.isdigit() for c in value)
    has_letter = any(c.isalpha() for c in value)
    mixed_case = any(c.isupper() for c in value) and \
        any(c.islower() for c in value)
    return (has_digit and has_letter) or (mixed_case and len(value) >= 16)


def is_placeholder(value):
    low = value.lower()
    return any(word in low for word in PLACEHOLDER_WORDS)


_STRING_RE = re.compile(
    r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|`(?:\\.|[^`\\])*`")


def code_view(line):
    """The line with quoted strings blanked, for sink rules only.

    A banned-pattern list that names a sink inside a string is not a
    sink. Secret-shape rules still read the raw line, because there
    the string content is exactly what matters.
    """
    return _STRING_RE.sub("''", line)


def _normalised_path(path):
    return os.path.normcase(os.path.realpath(path))


# Inherited git environment can silently move the repository, the
# index, the object store or the replacement references that a scan
# reads while the report still claims a repository root scope. The
# scanner only runs local read-only git commands and needs none of
# those variables, so every git call removes all of them rather
# than keeping a named list that a future variable could escape.
# Ordinary worktree metadata in the checkout itself still discovers
# correctly without them. Replacement references inside the checkout
# can make a staged difference from the expected head read clean, so
# every git call also disables replacement objects.
def _git_env():
    return {name: value for name, value in os.environ.items()
            if not name.startswith("GIT_")}


def _run_git(root, args, timeout=60):
    return subprocess.run(
        ["git", "--no-replace-objects", "-C", root] + list(args),
        capture_output=True, timeout=timeout, env=_git_env())


def tracked_entries(root, tracked_subfolder=False, expect_head=None):
    """Tracked blob entries under root, proven scope and prefix.

    Each entry carries the git mode, the blob identifier and the
    repository relative display path. When an expected head is
    named, entries come from that exact commit tree. Otherwise
    they come from the stage zero index, and any unmerged stage
    refuses. The root must be the git top level unless the caller
    explicitly names a tracked subfolder scope. Raises ValueError
    outside a git checkout and for an implicit subfolder, so a
    tracked-only scan fails closed instead of silently scanning
    nothing under an untracked folder inside a checkout and
    reporting a clean head it never read.
    """
    try:
        top = _run_git(root, ["rev-parse", "--show-toplevel"])
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(
            "tracked-only scan could not find the git top level: %s"
            % exc)
    if top.returncode != 0:
        raise ValueError(
            "tracked-only scan needs a git checkout: %s"
            % top.stderr.decode("utf-8", "replace").strip()[:200])
    top_level = top.stdout.decode("utf-8", "surrogateescape")
    # Remove only the line ending git added. A repository folder
    # name may lawfully end with a space, and stripping all
    # trailing whitespace would make that checkout unscannable.
    if top_level.endswith("\n"):
        top_level = top_level[:-1]
    if top_level.endswith("\r"):
        top_level = top_level[:-1]
    root_real = _normalised_path(root)
    top_real = _normalised_path(top_level)
    scope = "repository_root"
    prefix = ""
    if root_real != top_real:
        if not tracked_subfolder:
            raise ValueError(
                "tracked-only scan root is not the git top level; "
                "pass --tracked-subfolder to name a subfolder "
                "scope explicitly")
        try:
            inside = os.path.commonpath([root_real, top_real]) == top_real
        except ValueError:
            inside = False
        if not inside:
            raise ValueError(
                "tracked subfolder scope is outside the git "
                "checkout that git discovered from the scan root")
        scope = "subfolder"
        prefix = os.path.relpath(root_real, top_real).replace(
            os.sep, "/")
    # Hidden index flags refuse the tracked scan. Blob reading
    # already stops assume-unchanged and skip-worktree entries
    # hiding committed content, but those flags also hide working
    # tree differences from the dirty judgement, so a clean exact
    # head claim cannot be proven while they are set in scope.
    # Sparse checkout sets skip-worktree on excluded paths, so a
    # sparse checkout must widen or clear the flags before this
    # gate can pass. That refusal is deliberate and named.
    try:
        flags = _run_git(root, ["ls-files", "-v", "-z", "--cached"])
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(
            "tracked-only scan could not read index flags: %s" % exc)
    if flags.returncode != 0:
        raise ValueError(
            "tracked-only scan could not read index flags: %s"
            % flags.stderr.decode("utf-8", "replace").strip()[:200])
    for record in flags.stdout.decode(
            "utf-8", "surrogateescape").split("\0"):
        if len(record) < 3 or record[1] != " ":
            continue
        tag, rel = record[0], record[2:]
        if tag == "S" or tag.islower():
            display = prefix + "/" + rel if prefix else rel
            kind = ("skip-worktree" if tag in ("S", "s")
                    else "assume-unchanged")
            raise ValueError(
                "tracked-only scan refuses hidden index flag "
                "%s on %s; clear the flag before scanning"
                % (kind, display))
    if expect_head is not None:
        if not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}",
                            expect_head):
            raise ValueError(
                "expected head is not a full commit identifier")
        # A tree or annotated tag identifier is full hexadecimal
        # and ls-tree reads both, so form alone cannot prove an
        # exact commit. The named object itself must be a commit.
        try:
            kind = _run_git(root, ["cat-file", "-t", expect_head])
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError(
                "tracked-only scan could not read the expected "
                "head object: %s" % exc)
        if kind.returncode != 0 or kind.stdout.strip() != b"commit":
            raise ValueError(
                "expected head is not a commit object")
        args = ["ls-tree", "-r", "-z", "--full-tree", expect_head]
    else:
        args = ["ls-files", "-s", "-z", "--cached"]
    try:
        out = _run_git(root, args)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(
            "tracked-only scan could not list tracked files: %s" % exc)
    if out.returncode != 0:
        raise ValueError(
            "tracked-only scan could not list tracked blobs: %s"
            % out.stderr.decode("utf-8", "replace").strip()[:200])
    entries = []
    text = out.stdout.decode("utf-8", "surrogateescape")
    for record in text.split("\0"):
        if not record:
            continue
        meta, sep, path = record.partition("\t")
        parts = meta.split()
        if not sep or len(parts) < 3:
            raise ValueError(
                "tracked-only scan could not parse a tracked entry")
        if expect_head is not None:
            mode, _kind, oid = parts[0], parts[1], parts[2]
            display = path
            if prefix:
                if not display.startswith(prefix + "/"):
                    continue
                rel = display[len(prefix) + 1:]
            else:
                rel = display
        else:
            mode, oid, stage = parts[0], parts[1], parts[2]
            if stage != "0":
                raise ValueError(
                    "tracked-only scan refuses unmerged index "
                    "stages; resolve the conflict first")
            rel = path
            display = prefix + "/" + rel if prefix else rel
        entries.append({"mode": mode, "oid": oid, "rel": rel,
                        "display": display})
    entries.sort(key=lambda entry: entry["display"])
    return entries, scope, prefix


def _read_blobs(root, oids):
    """Read blob bytes by identifier through one batch process.

    Returns a mapping from identifier to bytes, or to None when the
    blob is larger than the scan limit. Oversized content is
    drained in chunks and never held whole. A missing or non-blob
    object raises ValueError, so the scan refuses instead of
    reporting a scope it could not read.
    """
    wanted = sorted(set(oids))
    if not wanted:
        return {}
    try:
        proc = subprocess.Popen(
            ["git", "--no-replace-objects", "-C", root,
             "cat-file", "--batch"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=_git_env())
    except OSError as exc:
        raise ValueError(
            "tracked-only scan could not read tracked blobs: %s"
            % exc)

    def feed():
        try:
            for oid in wanted:
                proc.stdin.write((oid + "\n").encode("ascii"))
            proc.stdin.close()
        except (BrokenPipeError, OSError, ValueError):
            pass

    writer = threading.Thread(target=feed, daemon=True)
    writer.start()
    # One watchdog bounds the whole batch read. A killed reader
    # surfaces as a short or missing blob and refuses the scan.
    watchdog = threading.Timer(120, proc.kill)
    watchdog.daemon = True
    watchdog.start()
    blobs = {}
    complete = False
    try:
        for oid in wanted:
            header = proc.stdout.readline()
            parts = header.decode(
                "utf-8", "replace").strip().split()
            if len(parts) != 3 or parts[0] != oid \
                    or parts[1] != "blob":
                raise ValueError(
                    "tracked-only scan could not read a tracked "
                    "blob")
            size = int(parts[2])
            if size > MAX_FILE_BYTES:
                remaining = size + 1
                while remaining:
                    chunk = proc.stdout.read(min(65536, remaining))
                    if not chunk:
                        raise ValueError(
                            "tracked-only scan read a short blob")
                    remaining -= len(chunk)
                blobs[oid] = None
                continue
            raw = proc.stdout.read(size)
            trailer = proc.stdout.read(1)
            if len(raw) != size or trailer != b"\n":
                raise ValueError(
                    "tracked-only scan read a short blob")
            blobs[oid] = raw
        complete = True
    except (OSError, ValueError) as exc:
        if isinstance(exc, ValueError):
            raise
        raise ValueError(
            "tracked-only scan could not read tracked blobs: %s"
            % exc)
    finally:
        # One cleanup path for success, refusal and timeout: stop
        # the reader, reap it, close the pipe and join the writer,
        # so no process or file handle leaks on any path.
        watchdog.cancel()
        # Cancel only signals the timer thread. Join it so the
        # thread is gone before this call returns, never left
        # enumerated beside the caller under load.
        watchdog.join(timeout=10)
        if not complete:
            # A refusal with many identifiers in flight must not
            # wait on a writer and reader blocked against each
            # other. Kill first, then reap and close both pipes.
            proc.kill()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        finally:
            writer.join(timeout=10)
            try:
                proc.stdin.close()
            except (BrokenPipeError, OSError):
                pass
            finally:
                proc.stdout.close()
    if proc.returncode != 0:
        raise ValueError(
            "tracked-only scan could not read tracked blobs")
    return blobs


def _secret_name_finding(display, findings, counts):
    """Report a secret store name without opening its content."""
    name = os.path.basename(display)
    counts["secret_files_named_not_opened"] += 1
    rule = ("SEC-ENV-FILE" if name.startswith(".env")
            else "SEC-SECRET-FILE")
    findings.append({
        "rule": rule, "severity": "critical", "path": display,
        "line": 0,
        "message": "secret store file inside scan scope, "
                   "reported by name and never opened",
        "fingerprint": fingerprint(rule, display, name)})


_LFS_VERSION_LINES = {
    "version https://git-lfs.github.com/spec/v1",
    "version https://hawser.github.com/spec/v1",
}
_LFS_KEY_VALUE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]* .+$")


def _is_lfs_pointer(raw):
    """True for a large file storage pointer, extensions included.

    The pointer grammar allows extension lines between the version
    line and the object identifier line and other preserved keys,
    so every line after the version must be a key and value, and
    the object identifier and size lines must both be present.
    """
    if len(raw) >= 1024:
        return False
    try:
        lines = raw.decode("ascii").splitlines()
    except UnicodeDecodeError:
        return False
    if not lines or lines[0] not in _LFS_VERSION_LINES:
        return False
    keys = {}
    for line in lines[1:]:
        if not _LFS_KEY_VALUE_RE.match(line):
            return False
        key, _sep, value = line.partition(" ")
        keys[key] = value
    return bool(re.fullmatch(r"sha256:[0-9a-f]{64}",
                             keys.get("oid", ""))
                and re.fullmatch(r"[0-9]+", keys.get("size", "")))


def _scan_bytes(display, raw, findings, counts, gaps):
    """Scan one file content, from a working tree or a git blob."""
    name = os.path.basename(display)
    if _is_lfs_pointer(raw):
        # The real payload lives outside the git object store and
        # was not read. Name the gap instead of counting the
        # pointer as scanned content.
        counts["skipped_lfs_pointer"] += 1
        gaps.append("git lfs pointer not scanned: " + display)
        return
    if b"\x00" in raw:
        # Null separated text, such as UTF-16 without a byte order
        # mark, decodes as UTF-8 yet no pattern can match across
        # the null bytes. Name it instead of counting it scanned.
        counts["undecodable"] += 1
        gaps.append("file contains null bytes and is not plain "
                    "utf-8 text: " + display)
        return
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        counts["undecodable"] += 1
        gaps.append("file is not valid utf-8 text: " + display)
        return
    counts["files_scanned"] += 1
    suffix = os.path.splitext(name)[1].lower()
    for number, line in enumerate(text.splitlines(), 1):
        counts["lines_scanned"] += 1
        lowered = line.lower()
        if not any(word in lowered for word in TRIGGERS):
            continue
        allow = ALLOW_RE.search(line)
        for rule, severity, pattern, suffixes, message in RULES:
            if suffixes is not None and suffix not in suffixes:
                continue
            haystack = code_view(line) if rule in (
                "SEC-EVAL-EXEC", "SEC-SHELL-TRUE") else line
            match = pattern.search(haystack)
            if not match:
                continue
            if rule == "SEC-EVAL-EXEC":
                # exec is a Python builtin sink and a plain
                # helper name in JavaScript; Function is the
                # reverse. Judge each language by its own sink.
                sink = match.group(1)
                if suffix == ".py" and sink == "Function":
                    continue
                if suffix != ".py" and sink == "exec":
                    continue
            if rule == "SEC-HARDCODED-SECRET" and \
                    (is_placeholder(match.group(2))
                     or not credential_like(match.group(2))):
                continue
            if allow and allow.group(1) == rule:
                counts["inline_allows"] += 1
                continue
            findings.append({
                "rule": rule, "severity": severity, "path": display,
                "line": number, "message": message,
                "fingerprint": fingerprint(rule, display, line)})


def _scan_one(root, rel, findings, counts, gaps, path_prefix=""):
    """Scan one working tree path in whole-tree scope.

    Findings carry the repository relative path, so a baseline
    entry written from a repository scan still matches the same
    file in an explicitly named subfolder scan.
    """
    display = path_prefix + "/" + rel if path_prefix else rel
    path = os.path.join(root, rel)
    name = os.path.basename(rel)
    counts["files_seen"] += 1
    if os.path.islink(path):
        counts["skipped_symlink"] += 1
        gaps.append("symlink not followed: " + display)
        return
    if SECRET_FILE_NAMES.search(name):
        _secret_name_finding(display, findings, counts)
        return
    if os.path.splitext(name)[1].lower() in BINARY_SUFFIXES:
        counts["skipped_binary"] += 1
        gaps.append("binary file not scanned: " + display)
        return
    try:
        if os.path.getsize(path) > MAX_FILE_BYTES:
            counts["skipped_oversized"] += 1
            gaps.append("oversized file not scanned: " + display)
            return
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError as exc:
        gaps.append("unreadable file %s (%s)" % (display, exc.strerror))
        return
    _scan_bytes(display, raw, findings, counts, gaps)


def _scan_tracked_entries(root, entries, findings, counts, gaps):
    """Scan tracked blob entries, never working tree bytes.

    Secret store names are reported without reading their blobs.
    Symlinks and gitlinks are named coverage gaps. Every other
    regular entry is read from its blob, so index flags, sparse
    checkout, staged content and working tree encoding transforms
    cannot hide committed content from the scan.
    """
    needed = []
    for entry in entries:
        display = entry["display"]
        name = os.path.basename(display)
        if entry["mode"] == "120000":
            continue
        if entry["mode"] == "160000":
            continue
        if SECRET_FILE_NAMES.search(name):
            continue
        if os.path.splitext(name)[1].lower() in BINARY_SUFFIXES:
            continue
        needed.append(entry["oid"])
    blobs = _read_blobs(root, needed)
    for entry in entries:
        display = entry["display"]
        name = os.path.basename(display)
        counts["files_seen"] += 1
        if entry["mode"] == "120000":
            counts["skipped_symlink"] += 1
            gaps.append("symlink not followed: " + display)
            continue
        if entry["mode"] == "160000":
            gaps.append("tracked directory not scanned: " + display)
            continue
        if SECRET_FILE_NAMES.search(name):
            _secret_name_finding(display, findings, counts)
            continue
        if os.path.splitext(name)[1].lower() in BINARY_SUFFIXES:
            counts["skipped_binary"] += 1
            gaps.append("binary file not scanned: " + display)
            continue
        raw = blobs[entry["oid"]]
        if raw is None:
            counts["skipped_oversized"] += 1
            gaps.append("oversized file not scanned: " + display)
            continue
        _scan_bytes(display, raw, findings, counts, gaps)


def scan_tree(root, tracked_only=False, tracked_subfolder=False,
              expect_head=None):
    """Return findings, scope counts and coverage gaps for root.

    Tracked-only scope reads git blobs at the git top level, or
    under an explicitly named tracked subfolder: the exact commit
    blobs when an expected head is named, otherwise the stage zero
    index blobs. Whole-tree scope walks the folder, skipping
    dependency and build directories.
    """
    if tracked_subfolder and not tracked_only:
        raise ValueError(
            "tracked subfolder scope needs tracked-only scope")
    if expect_head is not None and not re.fullmatch(
            r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", expect_head):
        # A supplied empty or malformed expected head refuses in
        # every scope. It never downgrades to an index scan and
        # never passes as a warnings verdict with no head named.
        raise ValueError(
            "expected head is not a full commit identifier")
    findings, gaps = [], []
    counts = {"files_seen": 0, "files_scanned": 0, "lines_scanned": 0,
              "skipped_binary": 0, "skipped_oversized": 0,
              "skipped_symlink": 0, "skipped_lfs_pointer": 0,
              "undecodable": 0,
              "secret_files_named_not_opened": 0, "inline_allows": 0}
    if tracked_only:
        entries, tracked_scope, _prefix = tracked_entries(
            root, tracked_subfolder=tracked_subfolder,
            expect_head=expect_head)
        _scan_tracked_entries(root, entries, findings, counts, gaps)
        return findings, counts, gaps, tracked_scope
    rel_paths = []

    def walk_error(exc):
        rel = os.path.relpath(exc.filename, root) \
            if exc.filename else "."
        gaps.append("unreadable directory not scanned: %s (%s)"
                    % (rel, exc.strerror))

    for dirpath, dirnames, filenames in os.walk(
            root, onerror=walk_error):
        kept = []
        for name in sorted(dirnames):
            if name in SKIP_DIRS:
                continue
            full = os.path.join(dirpath, name)
            if os.path.islink(full):
                counts["files_seen"] += 1
                counts["skipped_symlink"] += 1
                gaps.append(
                    "symlink not followed: "
                    + os.path.relpath(full, root))
                continue
            kept.append(name)
        dirnames[:] = kept
        for name in sorted(filenames):
            rel_paths.append(os.path.relpath(
                os.path.join(dirpath, name), root))
    for rel in rel_paths:
        _scan_one(root, rel, findings, counts, gaps)
    return findings, counts, gaps, None


def load_baseline(path, today):
    """Return (valid entry keys, baseline findings)."""
    if not path:
        return set(), []
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, RecursionError) as exc:
        return set(), [{"rule": "SEC-BASELINE", "severity": "high",
                        "path": path, "line": 0,
                        "message": "baseline file unreadable: %s" % exc,
                        "fingerprint": "baseline-unreadable"}]
    def problem(message):
        return {"rule": "SEC-BASELINE", "severity": "high",
                "path": path, "line": 0, "message": message,
                "fingerprint": "baseline-invalid"}

    if not isinstance(data, dict) \
            or not isinstance(data.get("entries", []), list):
        return set(), [problem(
            "baseline file malformed: expected an object with an "
            "entries list")]
    valid, problems = set(), []
    for entry in data.get("entries", []):
        if not isinstance(entry, dict):
            problems.append(problem(
                "baseline entry not applied (entry is not an "
                "object)"))
            continue
        missing = [key for key in ("rule", "path", "fingerprint",
                                   "reason", "expiry", "reviewer")
                   if not isinstance(entry.get(key), str)
                   or not entry[key].strip()]
        expired = False
        if not missing:
            try:
                expired = datetime.date.fromisoformat(
                    entry["expiry"]) < today
            except (TypeError, ValueError):
                missing.append("expiry-not-a-date")
        if missing or expired:
            problems.append(problem(
                "baseline entry not applied (%s) for %s %s" % (
                    "expired" if expired
                    else "missing " + ",".join(missing),
                    entry.get("rule", "?"), entry.get("path", "?"))))
            continue
        valid.add((entry["rule"], entry["path"], entry["fingerprint"]))
    return valid, problems


def git_state(root, tracked_only=False):
    """Return head, dirty flag and a state error when unknown.

    A status failure is never read as a clean tree. The caller
    decides whether an unknown dirty state warns or refuses; a
    tracked-only scan refuses, because its whole claim is that the
    scanned index binds to the named head.
    """
    def run(*args):
        try:
            out = _run_git(root, list(args), timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return "", "could not be read"
        if out.returncode != 0:
            return "", "could not be read"
        return out.stdout.decode(
            "utf-8", "surrogateescape").strip(), ""
    head, head_error = run("rev-parse", "HEAD")
    # Tracked-only scope binds to the exact head, so untracked and
    # ignored residue does not dirty the result. A staged or
    # unstaged change to a tracked file still does.
    status_args = ["status", "--porcelain"]
    if tracked_only:
        status_args.append("--untracked-files=no")
    status, status_error = run(*status_args)
    if status_error:
        return head, None, "could not determine the dirty state"
    if head and not head_error and tracked_only:
        # rev-parse also resolves a corrupt head pointing straight
        # at a tree or annotated tag, and neither is a commit the
        # scan can bind to. Refuse with the dirty state unknown,
        # because status against a non-commit head proves nothing.
        kind, kind_error = run("cat-file", "-t", head)
        if kind_error or kind != "commit":
            return "", None, "git head is not a commit object"
    if head_error and tracked_only:
        # A checkout with no commit yet has an unborn symbolic
        # head and no head to bind, which warns. Any other head
        # read failure, such as a corrupt head, refuses instead
        # of borrowing the empty repository wording.
        symbolic, symbolic_error = run("symbolic-ref", "-q", "HEAD")
        if symbolic and not symbolic_error:
            return "", bool(status), ""
        return "", bool(status), "could not read the git head"
    return head, bool(status), ""


def scan(root, baseline_path=None, expect_head=None, today=None,
         tracked_only=False, tracked_subfolder=False):
    today = today or datetime.date.today()
    if expect_head and re.fullmatch(
            r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", expect_head):
        expect_head = expect_head.lower()
    try:
        findings, counts, gaps, tracked_scope = scan_tree(
            root, tracked_only=tracked_only,
            tracked_subfolder=tracked_subfolder,
            expect_head=expect_head)
    except ValueError as exc:
        # Fail closed: a tracked-only scan that cannot list the
        # tracked files proves nothing about the head.
        counts = {"files_seen": 0, "files_scanned": 0,
                  "lines_scanned": 0, "skipped_binary": 0,
                  "skipped_oversized": 0, "skipped_symlink": 0,
                  "skipped_lfs_pointer": 0, "undecodable": 0,
                  "secret_files_named_not_opened": 0,
                  "inline_allows": 0}
        return {"verdict": "do not ship", "exit_code": 3, "head": "",
                # Nothing was scanned, so the dirty state is
                # unknown, never clean.
                "dirty": None, "scope": counts,
                "scope_mode": "tracked" if tracked_only else "tree",
                # Nothing was scanned, so no tracked scope was
                # proven. The requested flag is not evidence.
                "tracked_scope": None,
                "tracked_source": None,
                "by_severity": {name: 0 for name in SEVERITIES},
                "findings": [], "baselined": [],
                "coverage_gaps": [str(exc)],
                "warnings": [("tracked-only scan refused: %s" % exc)
                             if tracked_only
                             else ("scan refused: %s" % exc)],
                "scanned_at": today.isoformat()}
    valid, problems = load_baseline(baseline_path, today)
    findings.extend(problems)
    active, baselined = [], []
    for finding in findings:
        key = (finding["rule"], finding["path"], finding["fingerprint"])
        # A baseline can never cover its own problem findings.
        # Otherwise one valid entry naming the baseline rule
        # beside one malformed entry would turn a refusal into a
        # warning that every caller accepts.
        covered = finding["rule"] != "SEC-BASELINE" and key in valid
        (baselined if covered else active).append(finding)
    head, dirty, state_error = git_state(
        root, tracked_only=tracked_only)
    warnings = []
    if state_error:
        warnings.append(
            state_error + ", so this scan cannot prove it binds "
            "to a clean exact head")
    if tracked_only and counts["files_seen"] == 0:
        # An explicitly named subfolder can lawfully contain zero
        # tracked files, and an empty repository index can too.
        # Either way nothing was read, so the result must warn and
        # never report a clean ship bound to the head.
        warnings.append("tracked-only scan saw zero tracked files "
                        "under this path, so nothing was read")
    if gaps:
        warnings.append("%d coverage gaps named below" % len(gaps))
    if baselined:
        warnings.append("%d findings covered by unexpired baseline "
                        "entries" % len(baselined))
    if counts["inline_allows"]:
        warnings.append("%d inline allowances used" % counts["inline_allows"])
    if dirty:
        warnings.append("working tree is dirty, so this scan is not "
                        "bound to a clean exact head")
    if not head and tracked_only and not state_error:
        warnings.append("this checkout has no head yet, so no exact "
                        "head binds this result")
    elif not head and not tracked_only:
        warnings.append("scan root is not a git checkout, so no exact "
                        "head binds this result")
    by_severity = {name: 0 for name in SEVERITIES}
    for finding in active:
        by_severity[finding["severity"]] += 1
    if tracked_only and state_error:
        verdict, exit_code = "do not ship", 3
    elif expect_head is not None and head != expect_head:
        verdict, exit_code = "do not ship", 3
        warnings.append("exact-head mismatch: expected %s, found %s"
                        % (expect_head, head or "none"))
    elif by_severity["critical"] or by_severity["high"]:
        verdict, exit_code = "do not ship", 2
    elif by_severity["medium"] or by_severity["low"] or warnings:
        verdict, exit_code = "ship with named warnings", 1
    else:
        verdict, exit_code = "ship", 0
    return {"verdict": verdict, "exit_code": exit_code, "head": head,
            "dirty": dirty, "scope": counts,
            "scope_mode": "tracked" if tracked_only else "tree",
            "tracked_scope": tracked_scope,
            "tracked_source": (
                "commit" if expect_head is not None else "index")
            if tracked_only else None,
            "by_severity": by_severity,
            "findings": active, "baselined": baselined,
            "coverage_gaps": gaps, "warnings": warnings,
            "scanned_at": today.isoformat()}


def render_text(result):
    if result.get("scope_mode") == "tracked":
        scope_label = "tracked blobs only (%s)" % {
            "subfolder": "explicit subfolder",
            "repository_root": "repository root",
        }.get(result.get("tracked_scope"), "refused, nothing scanned")
        if result.get("tracked_source") == "commit":
            scope_label += ", exact commit"
        elif result.get("tracked_source") == "index":
            scope_label += ", stage zero index"
    else:
        scope_label = "whole tree"
    lines = ["Verdict: " + result["verdict"],
             "Head: " + (result["head"] or "none")
             + (" (dirty tree)" if result["dirty"] else
                " (dirty state unknown)"
                if result["dirty"] is None else ""),
             "Scope (%s): " % scope_label
             + "%(files_scanned)d of %(files_seen)d files scanned, "
             "%(lines_scanned)d lines, %(skipped_binary)d binary skipped, "
             "%(skipped_oversized)d oversized skipped, "
             "%(skipped_symlink)d symlinks not followed, "
             "%(skipped_lfs_pointer)d lfs pointers not scanned, "
             "%(undecodable)d undecodable, "
             "%(secret_files_named_not_opened)d secret files named and "
             "not opened" % result["scope"],
             "Active findings by severity: " + ", ".join(
                 "%s %d" % (name, result["by_severity"][name])
                 for name in SEVERITIES),
             "Baselined findings: %d" % len(result["baselined"])]
    for warning in result["warnings"]:
        lines.append("Warning: " + warning)
    for gap in result["coverage_gaps"]:
        lines.append("Coverage gap: " + gap)
    for finding in result["findings"]:
        lines.append("%s %s %s:%d %s [fingerprint %s]" % (
            finding["severity"].upper(), finding["rule"],
            finding["path"], finding["line"], finding["message"],
            finding["fingerprint"]))
    lines.append("Honest limit: static pattern scanning is a floor, not "
                 "a certificate. It does not prove access control, live "
                 "headers, transport security, multi-factor "
                 "authentication or backup restores.")
    return "\n".join(lines)


def _emit(text, error=False):
    """Write one line as UTF-8 bytes, whatever the locale says.

    A lawful tracked file name can carry non ASCII characters.
    Printing the report through an ASCII locale would crash with
    the warnings exit code that every caller accepts, turning a
    critical finding into a pass. Surrogate escape keeps even a
    file name that is not valid UTF-8 printable as its raw bytes.
    """
    stream = sys.stderr if error else sys.stdout
    buffer = getattr(stream, "buffer", None)
    if buffer is None:
        print(text, file=stream)
        return
    buffer.write((text + "\n").encode("utf-8", "surrogateescape"))
    buffer.flush()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    scan_parser = sub.add_parser("scan")
    scan_parser.add_argument("path", nargs="?", default=".")
    scan_parser.add_argument("--baseline")
    scan_parser.add_argument("--expect-head")
    scan_parser.add_argument("--format", choices=("text", "json"),
                             default="text")
    scan_parser.add_argument("--today",
                             help="override today, YYYY-MM-DD, for tests")
    scan_parser.add_argument(
        "--tracked-only", action="store_true",
        help="scan tracked git blobs at the git top level: the "
             "exact commit when an expected head is named, "
             "otherwise the stage zero index")
    scan_parser.add_argument(
        "--tracked-subfolder", action="store_true",
        help="with --tracked-only, explicitly name the scan path "
             "as a tracked subfolder scope instead of the git "
             "top level")
    sub.add_parser("profiles")
    args = parser.parse_args(argv)
    if args.command == "scan" and args.tracked_subfolder \
            and not args.tracked_only:
        _emit("--tracked-subfolder needs --tracked-only",
              error=True)
        return 3
    if args.command == "profiles":
        for name, rules in sorted(PROFILES.items()):
            _emit(name + ": " + ", ".join(rules))
        return 0
    if not os.path.isdir(args.path):
        _emit("scan path is not a directory: " + args.path,
              error=True)
        return 3
    try:
        today = (datetime.date.fromisoformat(args.today)
                 if args.today else None)
    except ValueError:
        _emit("--today is not a YYYY-MM-DD date: " + args.today,
              error=True)
        return 3
    # Resolve the physical path first. Lexical normalisation of a
    # symbolic link followed by a parent step cancels both on paper
    # and proves the wrong repository, while the physical path is
    # the repository the caller actually named.
    result = scan(os.path.realpath(args.path), args.baseline,
                  args.expect_head, today,
                  tracked_only=args.tracked_only,
                  tracked_subfolder=args.tracked_subfolder)
    if args.format == "json":
        _emit(json.dumps(result, indent=2, sort_keys=True))
    else:
        _emit(render_text(result))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
