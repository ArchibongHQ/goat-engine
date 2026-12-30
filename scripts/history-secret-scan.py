#!/usr/bin/env python3
"""History secret scan: secret shapes in git history, added lines only.

Standard library only, offline. A tree scan cannot see a secret that
was committed and later removed; this reads the patch history.
Findings print commit, file and rule only, never the matched value.
Fail closed: any git error exits 2, findings exit 1, clean exits 0.

Usage:
  python3 scripts/history-secret-scan.py --all
  python3 scripts/history-secret-scan.py --range origin/main..HEAD
  python3 scripts/history-secret-scan.py --repo PATH --all
"""
import argparse
import hashlib
import os
import re
import subprocess
import sys

# Rule name -> pattern. Shapes mirror the tree scanner in
# app/beta-ops/src/ops-security.mjs so both gates judge alike.
RULES = [
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("github-token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}")),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("google-api-key", re.compile(r"\bAIza[A-Za-z0-9_-]{20,}")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}")),
    ("stripe-key", re.compile(r"\b[rs]k_(?:live|test)_[A-Za-z0-9]{16,}")),
    ("telegram-bot-token", re.compile(r"\b[0-9]{8,10}:AA[A-Za-z0-9_-]{30,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("generic-assignment", re.compile(
        r"(?i)\b(?:api[_-]?key|secret|password|passwd|access[_-]?token)"
        r"\s*[:=]\s*['\"][^'\"]{12,}['\"]")),
]

# A line whose value is plainly a placeholder is not a finding. The
# marker must sit in the value, not elsewhere on the line, so a real
# secret next to the word example still fails.
PLACEHOLDER = re.compile(
    r"(?i)(?:placeholder|changeme|example\.invalid|example\.com|"
    r"your[-_]|replace[-_]?me|dummy|fake|todo|xxx+|<[^>]+>|\$\{[^}]+\})")


def _match_value(rule, match):
    """The secret value inside one match, for placeholder and hash."""
    value = match.group(0)
    if rule == "generic-assignment":
        quoted = re.search(r"[:=]\s*['\"]([^'\"]+)['\"]", value)
        if quoted:
            value = quoted.group(1)
    return value


def _is_placeholder_match(rule, match):
    # Placeholder is judged per match, and only a generic
    # assignment can carry the marker: a placeholder secret on a
    # line must never excuse a real key shape beside it.
    return (rule == "generic-assignment"
            and bool(PLACEHOLDER.search(_match_value(rule, match))))


def _value_hash(rule, match, following=""):
    """Short hash of the matched value, never the value itself.

    Baseline entries may carry this hash as a fourth field, so an
    entry covers exactly the classified fixture value in that
    commit and file, not any other secret shape added beside it.
    The private-key match is only the header, identical for every
    key, so its hash also binds the following added line.
    """
    value = _match_value(rule, match)
    if rule == "private-key":
        value = value + "\n" + following.strip()
    return hashlib.sha256(value.encode()).hexdigest()[:12]


def scan_patch(lines, commit="unknown"):
    """Yield (commit, file, rule, value_hash) for added lines.

    Every match on a line is judged: a second secret of the same
    rule beside a baselined one is its own finding.
    """
    path = "unknown"
    buffered = list(lines)
    for index, line in enumerate(buffered):
        if line.startswith("commit "):
            commit = line.split()[1][:12]
        elif line.startswith("+++ b/"):
            path = line[6:].strip()
        elif line.startswith("+") and not line.startswith("+++"):
            added = line[1:]
            following = ""
            if index + 1 < len(buffered):
                nxt = buffered[index + 1]
                if nxt.startswith("+") and not nxt.startswith("+++"):
                    following = nxt[1:]
            for rule, pattern in RULES:
                for match in pattern.finditer(added):
                    if not _is_placeholder_match(rule, match):
                        yield (commit, path, rule,
                               _value_hash(rule, match, following))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="git repository path")
    parser.add_argument("--baseline", default=None,
                        help="baseline file of known fixture findings, "
                             "one 'commit file rule [value-hash]' per "
                             "line; default is "
                             "history-secret-baseline.txt beside this script")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="scan all refs")
    group.add_argument("--range", dest="range", help="rev range, e.g. origin/main..HEAD")
    group.add_argument("--staged", action="store_true",
                       help="scan the staged diff (pre-commit route)")
    args = parser.parse_args(argv)

    # -U0 keeps context out; only added lines are judged. Binary files
    # print no patch, so a secret inside a binary blob is out of scope
    # here and stays with the tree scanner and review.
    if args.staged:
        cmd = ["git", "-C", args.repo, "diff", "--cached", "-U0",
               "--no-color", "--diff-filter=AM"]
    else:
        revs = ["--all"] if args.all else [args.range]
        # -G prefilter: only commits whose patch touches a secret
        # shape are printed. Without it a full-history patch dump of
        # this repo runs for many minutes; the python rules above
        # still judge every printed line.
        prefilter = (r"PRIVATE KEY|ghp_|gho_|github_pat_|AKIA[0-9A-Z]{16}|"
                     r"AIza[A-Za-z0-9_-]{20,}|xox[baprs]-|"
                     r"[rs]k_(live|test)_|[0-9]{8,10}:AA[A-Za-z0-9_-]{30,}|"
                     r"eyJ[A-Za-z0-9_-]{10,}\.|"
                     r"(api[_-]?key|secret|password|passwd|access[_-]?token)"
                     r"[[:space:]]*[:=][[:space:]]*['\"][^'\"]{12,}['\"]")
        cmd = ["git", "-C", args.repo, "log", "-p", "-U0", "--no-color",
               "--diff-filter=AM", f"-G{prefilter}", *revs]
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True,
                                errors="replace")
    except OSError as exc:
        print(f"FAIL history-secret-scan: cannot run git: {exc}", file=sys.stderr)
        return 2
    baseline_path = args.baseline or os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "history-secret-baseline.txt")
    baseline = set()
    if os.path.isfile(baseline_path):
        with open(baseline_path, encoding="utf-8") as fh:
            for raw in fh:
                parts = raw.split("#", 1)[0].split()
                if len(parts) in (3, 4):
                    baseline.add(tuple(parts))
    elif args.baseline:
        print(f"FAIL history-secret-scan: baseline not found: {baseline_path}",
              file=sys.stderr)
        proc.kill()
        return 2
    count = 0
    baselined = 0
    for commit, path, rule, value_hash in scan_patch(
            proc.stdout, commit="staged" if args.staged else "unknown"):
        if ((commit, path, rule) in baseline
                or (commit, path, rule, value_hash) in baseline):
            baselined += 1
            continue
        print(f"finding commit={commit} file={path} rule={rule}", flush=True)
        count += 1
    stderr = proc.stderr.read()
    if proc.wait() != 0:
        print("FAIL history-secret-scan: git log failed, refusing to pass",
              file=sys.stderr)
        if stderr.strip():
            print(stderr.strip().splitlines()[-1], file=sys.stderr)
        return 2
    findings = count
    scope = "all" if args.all else "staged" if args.staged else args.range
    print(f"history-secret-scan scope={scope} findings={findings} "
          f"baselined={baselined}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
