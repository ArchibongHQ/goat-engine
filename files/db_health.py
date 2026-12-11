#!/usr/bin/env python3
"""History DB health, register drift and DB/pin agreement (Batch F3).

Read-only by default. Reports:
- DB / WAL / SHM sizes (the weekly-review WAL size line);
- findings-register drift between two copies (IDs only in one, IDs in
  both with different section text) — the exact remaining port list;
- DB/pin agreement: the golden_master row for the manifest's
  master_version must carry the manifest file's SHA-256 and board hash.

--checkpoint is the only writing mode: wal_checkpoint(TRUNCATE) on the
given DB. It is never run implicitly by a report.
"""
import argparse
import hashlib
import json
import os
import re
import sqlite3

JOURNAL_SIZE_LIMIT = 64 * 1024 * 1024  # 64 MiB ceiling after WAL reset


def configure_loader_connection(con):
    """WAL pragmas every loader connection must set (per-connection)."""
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA journal_size_limit=%d" % JOURNAL_SIZE_LIMIT)
    con.execute("PRAGMA busy_timeout=5000")
    return con


def wal_checkpoint_truncate(con):
    """Post-load checkpoint; returns (busy, wal_frames, checkpointed)."""
    row = con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    return tuple(row) if row else (None, None, None)


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def wal_report(db_path):
    return {
        "db_path": db_path,
        "db_bytes": _size(db_path),
        "wal_bytes": _size(db_path + "-wal") or 0,
        "shm_bytes": _size(db_path + "-shm") or 0,
        "journal_size_limit": JOURNAL_SIZE_LIMIT,
    }


def _register_sections(text):
    """{F-id: section text} for '### F-123' headings."""
    sections = {}
    parts = re.split(r"(?m)^### (F-\d+)\b", text or "")
    # parts: [prelude, id, body, id, body, ...]
    for i in range(1, len(parts) - 1, 2):
        sections[parts[i]] = parts[i + 1].strip()
    return sections


def register_drift(path_a, path_b):
    with open(path_a) as f:
        a = _register_sections(f.read())
    with open(path_b) as f:
        b = _register_sections(f.read())
    only_a = sorted(set(a) - set(b), key=lambda x: int(x[2:]))
    only_b = sorted(set(b) - set(a), key=lambda x: int(x[2:]))
    differing = sorted((k for k in set(a) & set(b) if a[k] != b[k]),
                       key=lambda x: int(x[2:]))
    return {"a": path_a, "b": path_b, "a_ids": len(a), "b_ids": len(b),
            "only_in_a": only_a, "only_in_b": only_b,
            "differing": differing,
            "clean": not (only_a or only_b or differing)}


def db_pin_check(db_path, manifest_path):
    """Read-only DB/pin agreement verdict for the Sunday review."""
    with open(manifest_path, "rb") as f:
        manifest_bytes = f.read()
    manifest = json.loads(manifest_bytes)
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    version = manifest.get("master_version")
    board_hash = (manifest.get("frozen_gate_status") or {}).get("board_hash")
    con = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True)
    try:
        rows = con.execute(
            "SELECT master_version, board_hash, manifest_sha256 "
            "FROM golden_master ORDER BY master_version").fetchall()
    finally:
        con.close()
    match = [r for r in rows if r[0] == version]
    agree = bool(match and match[0][1] == board_hash
                 and match[0][2] == manifest_sha)
    return {"agree": agree, "manifest_version": version,
            "manifest_sha256": manifest_sha, "board_hash": board_hash,
            "db_rows": [{"master_version": r[0], "board_hash": r[1],
                         "manifest_sha256": r[2]} for r in rows],
            "stale_rows": [r[0] for r in rows if r[0] != version]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", default=None)
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--register-a", default=None)
    ap.add_argument("--register-b", default=None)
    ap.add_argument("--checkpoint", action="store_true",
                    help="run wal_checkpoint(TRUNCATE) on --db (writes)")
    args = ap.parse_args(argv)
    out = {}
    if args.db:
        out["wal"] = wal_report(args.db)
        if args.checkpoint:
            con = configure_loader_connection(sqlite3.connect(args.db))
            try:
                out["checkpoint"] = wal_checkpoint_truncate(con)
            finally:
                con.close()
            out["wal_after"] = wal_report(args.db)
    if args.db and args.manifest:
        out["db_pin"] = db_pin_check(args.db, args.manifest)
    if args.register_a and args.register_b:
        out["register_drift"] = register_drift(args.register_a,
                                               args.register_b)
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
