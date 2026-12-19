#!/usr/bin/env python3
"""Weekly live-vs-repo drift report (Batch G1, 11 Dec 2026).

Drift should be a number, not a surprise. Compares the live engine tree
(default ~/workspace/goals/daily-oracle-report-pipeline/files) with this
repo's files/ tree by relative path + sha256 and reports:

  identical / differ / only_live / only_repo counts, with the differing
  and one-sided paths listed. `drift` = differ + only_live + only_repo.

Root surfaces (19 Dec 2026): suite tests also read repo-root files
the live goal tree mirrors (crons/, docs/, scripts/, .github/,
SECURITY.md, .gitleaks.toml). Those sat outside this report, so
stale or missing live copies failed 11 suite tests while drift
looked clean. Every repo root surface below must exist in the live
root byte-identical; missing or differing is drift.

Excluded (never read): __pycache__, *.pyc, databases (*.db*), .env*
(secrets are never opened by this tool), golden-master LFS payloads
(the repo copy is an LFS pointer where git-lfs is absent, so a hash
comparison would report false drift), and live-only data/cache trees
(bank/, cache/, tests/tmp/, .pytest_cache/, *.orig and *.pre-* backups)
-- without those, one run reported 131,111 "drift" of which 130,880 was
test scratch and bank data. Drift means code/config drift.

Run weekly (Sunday review) or before a live sync:
  python3 drift_report.py [--live DIR] [--repo DIR] [--json]
Exit 0 always (it is a report, not a gate); --fail-on-drift exits 1
when drift > 0 for callers that want a gate.
"""
import argparse
import glob
import hashlib
import json
import os
import sys
from pathlib import Path

SKIP_DIRS = {"__pycache__", ".git", ".venv", "node_modules",
             ".pytest_cache", "bank", "cache"}
SKIP_PATHS = (os.path.join("tests", "tmp"),)
SKIP_SUFFIXES = (".pyc", ".db", ".db-wal", ".db-shm", ".db-journal")


ROOT_SURFACES = (
    ".gitleaks.toml",
    "SECURITY.md",
    "AGENT-QA.md",
    ".github/workflows/*.yml",
    "scripts/history-secret-scan.py",
    "scripts/history-secret-baseline.txt",
    "scripts/local-ci-gate.sh",
    "docs/local-ci-gate.md",
    "docs/audit-reconciliation-2026-12-16.md",
    "crons/daily/*.md",
    "crons/minutely/goat-feeling-lucky__interval@30m.md",
)


def _surface_hash(path, rel):
    """Hash a root surface, ignoring saved-job binding lines.

    Live cron copies carry the scheduler binding
    (originating_chat_context_json) for the chat that owns the job;
    the repo copy carries its own. That line is deployment state,
    not prose drift, and syncing it byte-identical would retarget
    deliveries. Everything else must match exactly.
    """
    if rel.startswith("crons/") and rel.endswith(".md"):
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for line in fh:
                if b"originating_chat_context_json:" in line:
                    continue
                h.update(line)
        return h.hexdigest()
    return _hash(path)


def root_surface_drift(live_root, repo_root):
    """Repo root surfaces missing or differing in the live root."""
    out = []
    for pattern in ROOT_SURFACES:
        for full in sorted(glob.glob(os.path.join(repo_root, pattern))):
            rel = os.path.relpath(full, repo_root)
            live_path = os.path.join(live_root, rel)
            if not os.path.exists(live_path):
                out.append(rel + " (missing live)")
            elif _surface_hash(full, rel) != _surface_hash(live_path, rel):
                out.append(rel + " (differs)")
    return out


def _skip(rel):
    parts = rel.split(os.sep)
    if any(p in SKIP_DIRS for p in parts):
        return True
    if any(rel == p or rel.startswith(p + os.sep) for p in SKIP_PATHS):
        return True
    name = parts[-1]
    if name.startswith(".env"):
        return True
    if name.endswith(".orig") or ".pre-" in name:
        return True
    if name.endswith(SKIP_SUFFIXES):
        return True
    if rel.startswith(os.path.join("golden_master", "corpus")):
        return True
    return False


def _hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _tree(root):
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            full = Path(dirpath) / name
            rel = str(full.relative_to(root))
            if _skip(rel) or full.is_symlink():
                continue
            try:
                out[rel] = _hash(full)
            except OSError:
                out[rel] = None
    return out


def drift(live, repo):
    live_t, repo_t = _tree(Path(live)), _tree(Path(repo))
    both = set(live_t) & set(repo_t)
    differ = sorted(p for p in both if live_t[p] != repo_t[p])
    only_live = sorted(set(live_t) - set(repo_t))
    only_repo = sorted(set(repo_t) - set(live_t))
    root_drift = root_surface_drift(
        os.path.dirname(os.path.abspath(live)),
        os.path.dirname(os.path.abspath(repo)))
    return {
        "identical": len(both) - len(differ),
        "differ": differ,
        "only_live": only_live,
        "only_repo": only_repo,
        "root_drift": root_drift,
        "drift": (len(differ) + len(only_live) + len(only_repo)
                  + len(root_drift)),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    home = Path.home()
    ap.add_argument("--live", default=str(
        home / "workspace/goals/daily-oracle-report-pipeline/files"))
    ap.add_argument("--repo", default=str(
        Path(__file__).resolve().parent))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--fail-on-drift", action="store_true")
    args = ap.parse_args(argv)
    result = drift(args.live, args.repo)
    if args.json:
        print(json.dumps(result, indent=1))
    else:
        print("live=%s repo=%s" % (args.live, args.repo))
        print("identical=%d differ=%d only_live=%d only_repo=%d drift=%d" % (
            result["identical"], len(result["differ"]),
            len(result["only_live"]), len(result["only_repo"]),
            result["drift"]))
        for path in result["root_drift"]:
            print("  %-10s %s" % ("root", path))
        for label in ("differ", "only_live", "only_repo"):
            for path in result[label]:
                print("  %-10s %s" % (label, path))
    return 1 if (args.fail_on_drift and result["drift"]) else 0


if __name__ == "__main__":
    sys.exit(main())
