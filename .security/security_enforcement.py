#!/usr/bin/env python3
"""Security Enforcement scanner. Standard library only, offline.

Scans text files for known secret shapes and dangerous code patterns.
Never executes what it scans. Never prints a matched value: findings
carry rule, severity, path and line only. Files whose names look like
secret stores are reported by name and are never opened.

Usage:
  security_enforcement.py scan [path] [--baseline FILE]
      [--expect-head SHA] [--format text|json] [--today YYYY-MM-DD]
      [--tracked-only]

With --tracked-only the scan scope is exactly the files git tracks
in the index, so ignored test residue and untracked folders in a
working tree cannot fail an otherwise clean head, and the dirty
check judges tracked changes only. A secret in a tracked file
still fails. Without the flag the whole tree under the path is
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
                   ".exe", ".bin", ".lock"}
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
            "function(",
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


def tracked_files(root):
    """Relative paths git tracks in the index under root.

    Raises ValueError when root is not a git checkout, so a
    tracked-only scan fails closed instead of silently scanning
    nothing and reporting a clean head.
    """
    try:
        out = subprocess.run(
            ["git", "-C", root, "ls-files", "-z", "--cached"],
            capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(
            "tracked-only scan could not list tracked files: %s" % exc)
    if out.returncode != 0:
        raise ValueError(
            "tracked-only scan needs a git checkout: %s"
            % out.stderr.decode("utf-8", "replace").strip()[:200])
    text = out.stdout.decode("utf-8", "surrogateescape")
    return sorted(rel for rel in text.split("\0") if rel)


def _scan_one(root, rel, findings, counts, gaps):
    """Scan one relative path, appending findings and scope counts."""
    path = os.path.join(root, rel)
    name = os.path.basename(rel)
    counts["files_seen"] += 1
    if os.path.islink(path):
        counts["skipped_symlink"] += 1
        gaps.append("symlink not followed: " + rel)
        return
    if SECRET_FILE_NAMES.search(name):
        counts["secret_files_named_not_opened"] += 1
        rule = ("SEC-ENV-FILE" if name.startswith(".env")
                else "SEC-SECRET-FILE")
        findings.append({
            "rule": rule, "severity": "critical", "path": rel,
            "line": 0,
            "message": "secret store file inside scan scope, "
                       "reported by name and never opened",
            "fingerprint": fingerprint(rule, rel, name)})
        return
    if os.path.splitext(name)[1].lower() in BINARY_SUFFIXES:
        counts["skipped_binary"] += 1
        return
    try:
        if os.path.getsize(path) > MAX_FILE_BYTES:
            counts["skipped_oversized"] += 1
            gaps.append("oversized file not scanned: " + rel)
            return
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError as exc:
        gaps.append("unreadable file %s (%s)" % (rel, exc.strerror))
        return
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        counts["undecodable"] += 1
        gaps.append("file is not valid utf-8 text: " + rel)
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
                "rule": rule, "severity": severity, "path": rel,
                "line": number, "message": message,
                "fingerprint": fingerprint(rule, rel, line)})


def scan_tree(root, tracked_only=False):
    """Return findings, scope counts and coverage gaps for root.

    Tracked-only scope is the git index file list. Whole-tree scope
    walks the folder, skipping dependency and build directories.
    """
    findings, gaps = [], []
    counts = {"files_seen": 0, "files_scanned": 0, "lines_scanned": 0,
              "skipped_binary": 0, "skipped_oversized": 0,
              "skipped_symlink": 0, "undecodable": 0,
              "secret_files_named_not_opened": 0, "inline_allows": 0}
    if tracked_only:
        rel_paths = tracked_files(root)
    else:
        rel_paths = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames
                                 if d not in SKIP_DIRS)
            for name in sorted(filenames):
                rel_paths.append(os.path.relpath(
                    os.path.join(dirpath, name), root))
    for rel in rel_paths:
        if os.path.isdir(os.path.join(root, rel)) and \
                not os.path.islink(os.path.join(root, rel)):
            # A tracked gitlink (submodule) names a directory. Its
            # content belongs to another repository and is named
            # as a coverage gap, never silently counted scanned.
            counts["files_seen"] += 1
            gaps.append("tracked directory not scanned: " + rel)
            continue
        _scan_one(root, rel, findings, counts, gaps)
    return findings, counts, gaps


def load_baseline(path, today):
    """Return (valid entry keys, baseline findings)."""
    if not path:
        return set(), []
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        return set(), [{"rule": "SEC-BASELINE", "severity": "high",
                        "path": path, "line": 0,
                        "message": "baseline file unreadable: %s" % exc,
                        "fingerprint": "baseline-unreadable"}]
    valid, problems = set(), []
    for entry in data.get("entries", []):
        missing = [key for key in ("rule", "path", "fingerprint",
                                   "reason", "expiry", "reviewer")
                   if not str(entry.get(key, "")).strip()]
        expired = False
        if not missing:
            try:
                expired = datetime.date.fromisoformat(
                    entry["expiry"]) < today
            except ValueError:
                missing.append("expiry-not-a-date")
        if missing or expired:
            problems.append({
                "rule": "SEC-BASELINE", "severity": "high", "path": path,
                "line": 0,
                "message": "baseline entry not applied (%s) for %s %s" % (
                    "expired" if expired else "missing " + ",".join(missing),
                    entry.get("rule", "?"), entry.get("path", "?")),
                "fingerprint": "baseline-invalid"})
            continue
        valid.add((entry["rule"], entry["path"], entry["fingerprint"]))
    return valid, problems


def git_state(root, tracked_only=False):
    def run(*args):
        try:
            out = subprocess.run(["git", "-C", root] + list(args),
                                 capture_output=True, text=True,
                                 timeout=20)
            return out.stdout.strip() if out.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            return ""
    head = run("rev-parse", "HEAD")
    # Tracked-only scope binds to the exact head, so untracked and
    # ignored residue does not dirty the result. A staged or
    # unstaged change to a tracked file still does.
    status_args = ["status", "--porcelain"]
    if tracked_only:
        status_args.append("--untracked-files=no")
    dirty = bool(run(*status_args)) if head else False
    return head, dirty


def scan(root, baseline_path=None, expect_head=None, today=None,
         tracked_only=False):
    today = today or datetime.date.today()
    try:
        findings, counts, gaps = scan_tree(
            root, tracked_only=tracked_only)
    except ValueError as exc:
        # Fail closed: a tracked-only scan that cannot list the
        # tracked files proves nothing about the head.
        counts = {"files_seen": 0, "files_scanned": 0,
                  "lines_scanned": 0, "skipped_binary": 0,
                  "skipped_oversized": 0, "skipped_symlink": 0,
                  "undecodable": 0,
                  "secret_files_named_not_opened": 0,
                  "inline_allows": 0}
        return {"verdict": "do not ship", "exit_code": 3, "head": "",
                "dirty": False, "scope": counts,
                "scope_mode": "tracked" if tracked_only else "tree",
                "by_severity": {name: 0 for name in SEVERITIES},
                "findings": [], "baselined": [],
                "coverage_gaps": [str(exc)],
                "warnings": ["tracked-only scan refused: %s" % exc],
                "scanned_at": today.isoformat()}
    valid, problems = load_baseline(baseline_path, today)
    findings.extend(problems)
    active, baselined = [], []
    for finding in findings:
        key = (finding["rule"], finding["path"], finding["fingerprint"])
        (baselined if key in valid else active).append(finding)
    head, dirty = git_state(root, tracked_only=tracked_only)
    warnings = []
    if tracked_only and counts["files_seen"] == 0:
        # Pointed at an untracked folder inside a checkout, the
        # tracked scope is empty. That must warn, never report a
        # clean ship bound to the parent head without reading a
        # single file.
        warnings.append("tracked-only scan saw zero tracked files "
                        "under this path, so nothing was read")
    if gaps:
        warnings.append("%d coverage gaps named below" % len(gaps))
    if baselined:
        warnings.append("%d findings covered by unexpired baseline "
                        "entries" % len(baselined))
    if counts["inline_allows"]:
        warnings.append("%d inline allowances used" % counts["inline_allows"])
    if head and dirty:
        warnings.append("working tree is dirty, so this scan is not "
                        "bound to a clean exact head")
    if not head:
        warnings.append("scan root is not a git checkout, so no exact "
                        "head binds this result")
    by_severity = {name: 0 for name in SEVERITIES}
    for finding in active:
        by_severity[finding["severity"]] += 1
    if expect_head and head != expect_head:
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
            "by_severity": by_severity,
            "findings": active, "baselined": baselined,
            "coverage_gaps": gaps, "warnings": warnings,
            "scanned_at": today.isoformat()}


def render_text(result):
    scope_label = ("tracked files only"
                   if result.get("scope_mode") == "tracked"
                   else "whole tree")
    lines = ["Verdict: " + result["verdict"],
             "Head: " + (result["head"] or "none")
             + (" (dirty tree)" if result["dirty"] else ""),
             "Scope (%s): " % scope_label
             + "%(files_scanned)d of %(files_seen)d files scanned, "
             "%(lines_scanned)d lines, %(skipped_binary)d binary skipped, "
             "%(skipped_oversized)d oversized skipped, "
             "%(skipped_symlink)d symlinks not followed, "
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
        help="scan exactly the files git tracks in the index, so "
             "ignored residue and untracked folders cannot fail a "
             "clean head")
    sub.add_parser("profiles")
    args = parser.parse_args(argv)
    if args.command == "profiles":
        for name, rules in sorted(PROFILES.items()):
            print(name + ": " + ", ".join(rules))
        return 0
    if not os.path.isdir(args.path):
        print("scan path is not a directory: " + args.path,
              file=sys.stderr)
        return 3
    today = (datetime.date.fromisoformat(args.today)
             if args.today else None)
    result = scan(os.path.abspath(args.path), args.baseline,
                  args.expect_head, today,
                  tracked_only=args.tracked_only)
    if args.format == "json":
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(render_text(result))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
