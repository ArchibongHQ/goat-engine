#!/usr/bin/env python3
"""Quarterly credential-hygiene check (Batch I1, 11 Dec 2026).

The project .env is a standing exception, not an incident: one file,
chmod 0600, loaded by goat_env.py, never committed. This check keeps
that exception explicit and verified, quarterly:

  1. .env permissions are exactly 0600.
  2. Every name in credential_inventory.json (names/locations/rotation
     dates only, never values) is present in the .env, and every .env
     name is inventoried -- an uninventoried secret is a finding.
  3. Forbidden-terms grep over the full repo tree (text files, .git
     excluded): the assistant's private name must never appear in the
     public repo. The term is assembled at runtime so this file does
     not itself contain it.
  4. No .env / .pem / .key file is tracked by git (when run in a repo).
  5. The quarterly check is not overdue (inventory dates).

Values are never read into output: only key names are parsed, and no
value is printed, logged, or returned. Exit 0 = clean, 1 = findings.

Usage:
  python3 credential_hygiene_check.py [--env-file PATH] [--repo-root DIR]
      [--inventory PATH] [--today YYYY-MM-DD]
"""
import argparse
import datetime
import json
import os
import stat
import subprocess
import sys

# Assembled so the literal never appears in the public tree.
FORBIDDEN_TERMS = ["jar" + "vis"]
QUARTER_DAYS = 92
SKIP_DIRS = {".git", "__pycache__", "node_modules"}
TEXT_SUFFIXES = {".py", ".md", ".json", ".txt", ".html", ".toml", ".yaml",
                 ".yml", ".cfg", ".ini", ".sh", ".js", ".ts", ".css"}


def env_key_names(path):
    """Key names only. Values are discarded unread beyond the '='."""
    names = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            names.append(line.split("=", 1)[0].strip())
    return names


def check_env_perms(path):
    mode = stat.S_IMODE(os.stat(path).st_mode)
    if mode != 0o600:
        return ["%s permissions are %04o, must be 0600" % (path, mode)]
    return []


def check_inventory(env_path, inventory):
    problems = []
    present = set(env_key_names(env_path))
    inventoried = {e["name"] for e in inventory.get("entries", [])}
    for name in sorted(inventoried - present):
        problems.append("inventoried name %s missing from .env" % name)
    for name in sorted(present - inventoried):
        problems.append(".env name %s is not in the credential inventory"
                        % name)
    for entry in inventory.get("entries", []):
        if "value" in entry:
            problems.append("inventory entry %s carries a value field -- "
                            "names/locations/rotation dates only"
                            % entry.get("name"))
    return problems


def check_forbidden_terms(repo_root, terms=FORBIDDEN_TERMS):
    hits = []
    lowered = [t.lower() for t in terms]
    for root, dirs, files in os.walk(repo_root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if os.path.splitext(name)[1].lower() not in TEXT_SUFFIXES:
                continue
            path = os.path.join(root, name)
            try:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    for lineno, line in enumerate(f, 1):
                        low = line.lower()
                        if any(t in low for t in lowered):
                            hits.append("%s:%d forbidden term"
                                        % (os.path.relpath(path, repo_root),
                                           lineno))
            except OSError:
                continue
    return hits


def check_tracked_secrets(repo_root):
    try:
        out = subprocess.run(["git", "-C", repo_root, "ls-files"],
                             capture_output=True, text=True, timeout=60)
    except Exception:
        return []
    if out.returncode != 0:
        return []
    bad = []
    for name in out.stdout.splitlines():
        base = os.path.basename(name)
        if base == ".env" or base.endswith((".pem", ".key")):
            bad.append("tracked secret file in git: %s" % name)
    return bad


def check_quarterly_due(inventory, today):
    last = inventory.get("last_quarterly_check")
    if not last:
        return ["inventory has no last_quarterly_check date"]
    try:
        last_date = datetime.date.fromisoformat(last)
    except ValueError:
        return ["last_quarterly_check %r is not a date" % last]
    if (today - last_date).days > QUARTER_DAYS:
        return ["quarterly credential check overdue: last %s, today %s "
                "(> %d days)" % (last, today.isoformat(), QUARTER_DAYS)]
    return []


def run_checks(env_file, repo_root, inventory_path, today=None):
    today = today or datetime.date.today()
    problems = []
    if env_file and os.path.exists(env_file):
        problems += check_env_perms(env_file)
    elif env_file:
        problems.append(".env not found: %s" % env_file)
    inventory = {}
    if inventory_path and os.path.exists(inventory_path):
        with open(inventory_path, encoding="utf-8") as f:
            inventory = json.load(f)
        if env_file and os.path.exists(env_file):
            problems += check_inventory(env_file, inventory)
        problems += check_quarterly_due(inventory, today)
    elif inventory_path:
        problems.append("credential inventory not found: %s" % inventory_path)
    if repo_root and os.path.isdir(repo_root):
        problems += check_forbidden_terms(repo_root)
        problems += check_tracked_secrets(repo_root)
    return problems


def main(argv=None):
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--env-file", default=os.path.join(
        os.path.dirname(here), ".env"),
        help="project .env (default: <goal-root>/.env)")
    ap.add_argument("--repo-root", default=os.path.dirname(here),
                    help="tree for the forbidden-terms grep")
    ap.add_argument("--inventory", default=os.path.join(
        here, "credential_inventory.json"))
    ap.add_argument("--today", default=None,
                    help="YYYY-MM-DD override (tests)")
    args = ap.parse_args(argv)
    today = (datetime.date.fromisoformat(args.today)
             if args.today else None)
    problems = run_checks(args.env_file, args.repo_root, args.inventory,
                          today=today)
    if problems:
        print("CREDENTIAL HYGIENE: FAIL (%d finding(s))" % len(problems))
        for problem in problems:
            print("  - %s" % problem)
        return 1
    print("CREDENTIAL HYGIENE: PASS (.env 0600, inventory complete, "
          "forbidden-terms grep clean, quarterly check in date)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
