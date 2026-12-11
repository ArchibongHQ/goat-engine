#!/usr/bin/env python3
"""Scratch retention archive-list (Batch G2, 11 Dec 2026). LIST ONLY.

Scratch had 504 directories with no retention policy. Policy: folders
untouched for more than 14 days are archive candidates. This tool only
lists them (name, age, apparent size) for a human-approved archive step;
it never deletes or moves anything -- deleting evidence someone later
wants is the failure mode the sweep named, so archive, don't delete.

Age = newest mtime among the folder itself and its immediate entries
(deep walks of 500 scratch trees are too slow to be a weekly habit;
the immediate-entry mtime catches active work, which writes at the top
level or bumps the folder). Size is apparent bytes via a bounded walk
(--max-files per folder, default 20000; truncated sizes are marked).

Usage:
  python3 scratch_retention_report.py [--root ~/workspace/scratch]
      [--days 14] [--json]
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path


def _age_days(folder, now):
    newest = folder.stat().st_mtime
    try:
        for entry in folder.iterdir():
            try:
                newest = max(newest, entry.stat().st_mtime)
            except OSError:
                continue
    except OSError:
        pass
    return (now - newest) / 86400.0


def _size(folder, max_files):
    total, seen, truncated = 0, 0, False
    for dirpath, _dirnames, filenames in os.walk(folder):
        for name in filenames:
            seen += 1
            if seen > max_files:
                truncated = True
                break
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                continue
        if truncated:
            break
    return total, truncated


def archive_candidates(root, days=14, now=None, max_files=20000):
    now = time.time() if now is None else now
    out = []
    for folder in sorted(Path(root).iterdir()):
        if not folder.is_dir() or folder.is_symlink():
            continue
        age = _age_days(folder, now)
        if age > days:
            size, truncated = _size(folder, max_files)
            out.append({"name": folder.name, "age_days": round(age, 1),
                        "bytes": size, "size_truncated": truncated})
    return sorted(out, key=lambda r: -r["age_days"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=str(Path.home() / "workspace/scratch"))
    ap.add_argument("--days", type=float, default=14)
    ap.add_argument("--max-files", type=int, default=20000)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    rows = archive_candidates(args.root, args.days,
                              max_files=args.max_files)
    total = sum(r["bytes"] for r in rows)
    if args.json:
        print(json.dumps({"root": args.root, "days": args.days,
                          "candidates": rows, "total_bytes": total},
                         indent=1))
    else:
        print("%d archive candidates (>%g days) under %s, %.2f GiB apparent"
              % (len(rows), args.days, args.root, total / 1024 ** 3))
        for r in rows:
            print("  %6.1fd  %10d%s  %s" % (
                r["age_days"], r["bytes"],
                "+" if r["size_truncated"] else " ", r["name"]))
        print("List only: nothing deleted or moved. Archive after review.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
