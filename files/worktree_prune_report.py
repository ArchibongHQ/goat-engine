#!/usr/bin/env python3
"""Worktree/branch prune inventory (Batch G1, 11 Dec 2026). LIST ONLY.

Never removes anything. For every linked worktree it reports, per the
research grounding in the out-of-scope sweep (inventory first; remove
only merged + clean + nothing unpushed; never --force unchecked;
ignored files are deleted silently by `worktree remove`; squash merges
need PR-merged confirmation, `branch -d` is not evidence):

  merged      HEAD is an ancestor of the target ref, OR a merged PR for
              the branch exists whose head SHA equals the branch tip
              (squash/rebase merge proof, nothing committed after it)
  clean       `git status --porcelain --untracked-files=all` is empty
  unpushed    commits not on the upstream (or no upstream and not merged)
  ignored     ignored files present (count + sample; __pycache__ excluded
              as pure build output) -- these vanish silently on remove
  touched_24h worktree dir / index mtime or HEAD commit within 24h
              (parallel agents may be using it; never prune those)

A worktree is a `prune_candidate` only when ALL hold: not the main
checkout, not locked, merged, clean, nothing unpushed, no ignored files
beyond build output, and untouched for 24h. Pruning itself is a
separate, approved step: `git worktree remove <path>` (no --force),
then `git branch -d <branch>` (`-D` only for PR-confirmed squash merges).

Usage:
  python3 worktree_prune_report.py [--repo DIR] [--target origin/main]
      [--merged-prs merged_prs.json] [--json]
  merged_prs.json: [{"number": N, "branch": "...", "head_sha": "..."}]
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

GIT_ENV = dict(os.environ)
# The golden-master fixture is LFS-tracked; where git-lfs is absent every
# status call dies in the filter. Bypass smudge/clean for read-only work.
LFS_BYPASS = ["-c", "filter.lfs.process=", "-c", "filter.lfs.smudge=cat",
              "-c", "filter.lfs.clean=cat", "-c", "filter.lfs.required=false"]


def git(repo, *args, check=False):
    r = subprocess.run(["git"] + LFS_BYPASS + ["-C", str(repo)] + list(args),
                       capture_output=True, text=True, env=GIT_ENV)
    if check and r.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (" ".join(args), r.stderr))
    return r


def parse_worktrees(repo):
    out = git(repo, "worktree", "list", "--porcelain", check=True).stdout
    entries, cur = [], {}
    for line in out.splitlines() + [""]:
        if not line.strip():
            if cur:
                entries.append(cur)
                cur = {}
            continue
        key, _, val = line.partition(" ")
        cur[key] = val
    return entries


def inventory(repo, target="origin/main", merged_prs=None, now=None):
    repo = Path(repo)
    now = time.time() if now is None else now
    pr_by_branch = {}
    for pr in merged_prs or []:
        pr_by_branch.setdefault(pr["branch"], []).append(pr)
    entries = parse_worktrees(repo)
    # Capture directory mtimes BEFORE any status call touches indexes.
    dir_mtimes = {}
    for e in entries:
        try:
            dir_mtimes[e["worktree"]] = os.path.getmtime(e["worktree"])
        except OSError:
            dir_mtimes[e["worktree"]] = None
    rows = []
    for i, e in enumerate(entries):
        path = e["worktree"]
        head = e.get("HEAD", "")
        branch = e.get("branch", "").replace("refs/heads/", "") or None
        row = {
            "path": path, "branch": branch, "head": head[:12],
            "is_main": i == 0, "locked": "locked" in e,
            "prunable": "prunable" in e, "detached": "detached" in e,
        }
        if row["prunable"] or not os.path.isdir(path):
            row.update(merged=False, clean=False, unpushed=None,
                       ignored=[], touched_24h=False,
                       verdict="prunable-stub (folder gone; `git worktree prune`)")
            rows.append(row)
            continue
        status = git(path, "status", "--porcelain",
                     "--untracked-files=all").stdout.strip()
        row["clean"] = status == ""
        row["dirty_files"] = len(status.splitlines()) if status else 0
        ignored = []
        for line in git(path, "status", "--porcelain", "--ignored=matching",
                        "--untracked-files=all").stdout.splitlines():
            if line.startswith("!! "):
                name = line[3:]
                if "__pycache__" in name or name.endswith(".pyc"):
                    continue
                ignored.append(name)
        row["ignored"] = ignored[:10]
        row["ignored_count"] = len(ignored)
        ancestor = git(repo, "merge-base", "--is-ancestor",
                       head, target).returncode == 0
        pr_merged = None
        if branch:
            for pr in pr_by_branch.get(branch, []):
                if pr.get("head_sha") == head:
                    pr_merged = pr["number"]
        row["merged"] = bool(ancestor or pr_merged)
        row["merged_via"] = ("ancestor" if ancestor else
                             ("pr #%s" % pr_merged if pr_merged else None))
        # Unpushed: commits ahead of upstream; no upstream + not merged
        # means the work exists only here.
        unpushed = None
        if branch:
            up = git(repo, "rev-parse", "--abbrev-ref",
                     branch + "@{upstream}")
            if up.returncode == 0:
                n = git(repo, "rev-list", "--count",
                        up.stdout.strip() + ".." + branch).stdout.strip()
                unpushed = int(n or 0)
            else:
                unpushed = 0 if row["merged"] else -1  # -1: no upstream
        row["unpushed"] = unpushed
        commit_ts = git(repo, "log", "-1", "--format=%ct", head).stdout.strip()
        touched = dir_mtimes.get(path) or 0
        if commit_ts.isdigit():
            touched = max(touched, int(commit_ts))
        row["touched_24h"] = (now - touched) < 24 * 3600
        reasons = []
        if row["is_main"]:
            reasons.append("main checkout")
        if row["locked"]:
            reasons.append("locked")
        if not row["merged"]:
            reasons.append("not merged")
        if not row["clean"]:
            reasons.append("dirty (%d files)" % row["dirty_files"])
        if unpushed:
            reasons.append("unpushed" if unpushed > 0 else "no upstream")
        if ignored:
            reasons.append("ignored files (%d)" % len(ignored))
        if row["touched_24h"]:
            reasons.append("touched <24h")
        row["verdict"] = "prune_candidate" if not reasons else \
            "keep: " + ", ".join(reasons)
        rows.append(row)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--target", default="origin/main")
    ap.add_argument("--merged-prs", default=None,
                    help="JSON list of {number, branch, head_sha}")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    merged_prs = None
    if args.merged_prs:
        merged_prs = json.loads(Path(args.merged_prs).read_text())
    rows = inventory(args.repo, args.target, merged_prs)
    if args.json:
        print(json.dumps(rows, indent=1))
        return 0
    cand = [r for r in rows if r["verdict"] == "prune_candidate"]
    print("worktrees: %d  prune_candidates: %d" % (len(rows), len(cand)))
    for r in rows:
        print("%-28s merged=%-5s clean=%-5s unpushed=%-5s ignored=%-4s "
              "touched24h=%-5s %s" % (
                  (r["branch"] or "(detached)")[:28], r["merged"],
                  r["clean"], r["unpushed"], r.get("ignored_count", 0),
                  r["touched_24h"], r["verdict"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
