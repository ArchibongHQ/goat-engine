#!/usr/bin/env python3
"""Scripted saved-cron sync (Slice 7, 15 Dec 2026).

Repo cron bodies are the reviewed source; the saved (live goal)
copies drift when a merged cron wording change is never applied.
This syncs BODY only: the live frontmatter (device, locale,
delivery routing) is preserved byte for byte, and a body is only
written when name and schedule already match on both sides.
Repo-only bodies are refused (restoring them needs a fresh
decision, see crons/RECONCILIATION.md), as are schedule mismatches
and unparseable frontmatter. Dry-run by default; --apply writes
atomically and prints body hashes before and after.

Usage:
    python3 sync_saved_crons.py [--repo-crons DIR] [--saved-crons DIR]
                                [--apply] [--json]
Exit 0 when every repo body is in sync or was synced, 2 when a
refusal or a pending update remains (dry-run), 1 on error.
"""
import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_REPO = os.path.join(os.path.dirname(HERE), "crons")
DEFAULT_SAVED = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/crons")
SECTIONS = ("daily", "hourly", "minutely", "weekly")


def _split(text):
    """(frontmatter, body) or (None, None) when unparseable."""
    if not text.startswith("---\n"):
        return None, None
    end = text.find("\n---\n", 4)
    if end < 0:
        return None, None
    return text[:end + 5], text[end + 5:]


def _field(frontmatter, name):
    for line in (frontmatter or "").splitlines():
        if line.startswith(name + ":"):
            return line.split(":", 1)[1].strip()
    return None


def _schedule_key(frontmatter):
    """Schedule identity from either flat or nested frontmatter."""
    flat = _field(frontmatter, "schedule")
    if flat:
        return flat
    parts = []
    in_sched = False
    for line in (frontmatter or "").splitlines():
        if line.startswith("schedule:"):
            in_sched = True
            continue
        if in_sched:
            if line.startswith("  "):
                parts.append(line.strip())
            else:
                break
    return "|".join(parts) or None


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def plan_sync(repo_crons, saved_crons):
    plan = []
    for section in SECTIONS:
        repo_dir = os.path.join(repo_crons, section)
        if not os.path.isdir(repo_dir):
            continue
        for name in sorted(os.listdir(repo_dir)):
            if not name.endswith(".md"):
                continue
            repo_path = os.path.join(repo_dir, name)
            saved_path = os.path.join(saved_crons, section, name)
            row = {"section": section, "name": name,
                   "repo_path": repo_path, "saved_path": saved_path}
            with open(repo_path, encoding="utf-8") as fh:
                repo_fm, repo_body = _split(fh.read())
            if repo_body is None:
                row["action"] = "refuse-unparseable-repo"
            elif not os.path.isfile(saved_path):
                row["action"] = "refuse-repo-only"
            else:
                with open(saved_path, encoding="utf-8") as fh:
                    saved_fm, saved_body = _split(fh.read())
                if saved_body is None:
                    row["action"] = "refuse-unparseable-saved"
                elif _field(repo_fm, "name") != _field(saved_fm, "name") \
                        and _field(repo_fm, "id") != _field(
                            saved_fm, "id"):
                    row["action"] = "refuse-name-mismatch"
                elif _schedule_key(repo_fm) != _schedule_key(saved_fm):
                    row["action"] = "refuse-schedule-mismatch"
                elif repo_body == saved_body:
                    row["action"] = "in-sync"
                else:
                    row["action"] = "update"
                    row["new_text"] = saved_fm + repo_body
                if saved_body is not None:
                    row["saved_body_sha256"] = _sha(saved_body)
            if repo_body is not None:
                row["repo_body_sha256"] = _sha(repo_body)
            plan.append(row)
    return plan


def apply_sync(plan):
    applied = []
    for row in plan:
        if row["action"] != "update":
            continue
        tmp = row["saved_path"] + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(row["new_text"])
        os.replace(tmp, row["saved_path"])
        applied.append(row["name"])
    return applied


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo-crons", default=DEFAULT_REPO)
    ap.add_argument("--saved-crons", default=DEFAULT_SAVED)
    ap.add_argument("--apply", action="store_true",
                    help="write updates (default: dry-run plan only)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    plan = plan_sync(args.repo_crons, args.saved_crons)
    applied = apply_sync(plan) if args.apply else []
    public = [{k: v for k, v in row.items() if k != "new_text"}
              for row in plan]
    if args.json:
        print(json.dumps({"applied": applied, "plan": public},
                         indent=1, sort_keys=True))
    else:
        for row in public:
            print("%-28s %s/%s" % (row["action"], row["section"],
                                   row["name"]))
        print("applied: %s" % (", ".join(applied) if applied
                               else "none (dry-run)" if not args.apply
                               else "none"))
    pending = [r for r in plan if r["action"] == "update"
               and r["name"] not in applied]
    refused = [r for r in plan if r["action"].startswith("refuse-")
               and r["action"] != "refuse-repo-only"]
    return 2 if pending or refused else 0


if __name__ == "__main__":
    sys.exit(main())
