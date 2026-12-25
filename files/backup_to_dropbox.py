#!/usr/bin/env python3
"""Off-machine backup of the GOAT AI archive to Dropbox.

Approved 7 Dec 2026: compress and keep it there, best
compression / best practice.

Layout in Dropbox (account from the connected Dropbox
connector / GOAT_DROPBOX_ACCOUNT env, free plan ~2 GB):
  /G.O.A.T.-backup/runs/<YYYY-MM-DD>.tar.xz   one archive per run day
  /G.O.A.T.-backup/goat_history.db.xz         latest DB snapshot (overwritten)

Policy:
  * Only date folders strictly older than today are backed up, and only
    if the folder has not been modified in the last 6 hours (settled).
    Today and yesterday are normally picked up by the daily run after
    the 10:00 compression job has gzipped them in place.
  * Each day is archived ONCE (tar of the folder as it stands, minus
    __pycache__ and *.lock) and recorded in the manifest; later runs
    skip it unless --force. Re-uploads are skipped when the remote
    file already exists with the same size.
  * The DB snapshot is built with SQLite VACUUM INTO (compacted,
    consistent copy) with a cp + integrity_check fallback.
  * Compressor: xz (best ratio among the tools installed on this VM
    and durable across a VM replacement; zstd/lz4 are not installed).
    Default preset -6 (see benchmark in backup_benchmark_results.txt).
  * Remote total is kept under BUDGET_BYTES (1.6 GB). When over
    budget, the oldest runs/<date>.tar.xz files are deleted first
    (remote only). The DB snapshot is never pruned. Local data is
    NEVER deleted by this script.
  * Uploads go through /opt/hatch/bin/dropbox create-file (files over
    150 MiB use its upload session). Every upload is verified by
    comparing the remote size from get_file_metadata with the local
    size. A missing Dropbox write scope (files.content.write) exits
    code 2 with a plain message; it is never retried in a loop.
  * The backup never blocks the board or the pipeline: it only reads
    run folders and the DB, runs under a lock, and the cron runs it
    nice -n 10 / ionice -c 3.

Usage:
  backup_to_dropbox.py [--dry-run] [--force] [--only-days 2026-12-01,2026-12-02]
                       [--skip-db] [--level N] [--budget-bytes N]
  --dry-run compresses and verifies locally but uploads nothing.
"""
import argparse
import fcntl
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tarfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

GOAL_DIR = Path(os.environ.get(
    "GOAT_GOAL_DIR",
    Path.home() / "workspace/goals/daily-oracle-report-pipeline"))
RUNS_ROOT = Path(os.environ.get(
    "GOAT_RUNS_ROOT", Path.home() / "workspace/daily-runs"))
DB_PATH = GOAL_DIR / "files/karpathy-loop/c-database/goat_history.db"
HIDDEN = GOAL_DIR / "hidden_files"
STAGING = HIDDEN / "backup-staging"
MANIFEST = HIDDEN / "backup_manifest.jsonl"
LOG = HIDDEN / "backup.log"
LOCK = HIDDEN / "backup_to_dropbox.lock"
DROPBOX = "/opt/hatch/bin/dropbox"

REMOTE_ROOT = "/G.O.A.T.-backup"
REMOTE_RUNS = REMOTE_ROOT + "/runs"
REMOTE_DB = REMOTE_ROOT + "/goat_history.db.xz"
BUDGET_BYTES = 1_600_000_000  # ~1.6 GB of the ~2 GB free plan
SETTLE_HOURS = 6
XZ_LEVEL = "6"


def log(msg):
    line = f"{datetime.now(timezone.utc).isoformat()} {msg}"
    print(line, flush=True)
    try:
        with open(LOG, "a") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def dropbox_json(tool, args):
    """Call a dropbox MCP tool; return parsed JSON dict or None."""
    r = run([DROPBOX, "call-tool", "--name", tool,
             "--arguments-json", json.dumps(args)])
    try:
        return json.loads(r.stdout)
    except (ValueError, TypeError):
        log(f"dropbox {tool}: unparseable output: {r.stdout[:300]}")
        return None


def dropbox_create_file(remote_path, local_path):
    r = run([DROPBOX, "create-file", "--path", remote_path,
             "--input", str(local_path)])
    try:
        return json.loads(r.stdout)
    except (ValueError, TypeError):
        return {"ok": False, "raw": r.stdout[:500], "stderr": r.stderr[:500]}


def _plain_path(p):
    """Dropbox list_folder returns namespace-prefixed paths like
    "ns:14225295841//G.O.A.T.-backup/runs/2026-12-01.tar.xz"; lookups
    elsewhere in this script use the plain "/G.O.A.T.-backup/..." form.
    Found 9 Dec 2026: the un-normalised keys made every remote
    existence check miss, so re-runs would re-upload files already up."""
    if p and p.startswith("ns:"):
        p = p.split("/", 1)[1]  # drop "ns:<id>"
        if not p.startswith("/"):
            p = "/" + p
    return p


def remote_listing():
    """Map remote path -> size for everything under REMOTE_ROOT."""
    out = {}
    cursor = None
    while True:
        args = {"path": REMOTE_ROOT, "recursive": True, "max_results": 600}
        if cursor:
            args = {"cursor": cursor}
        res = dropbox_json("list_folder", args)
        if not res or not res.get("ok"):
            log(f"remote listing failed: {str(res)[:300]}")
            return None
        sc = res.get("result", {}).get("structuredContent", {}) or {}
        for e in sc.get("entries", []):
            p = e.get("path_display") or _plain_path(e.get("path"))
            f = e.get("file") or {}
            size = f.get("size", e.get("size", 0))
            if p and isinstance(size, int):
                out[p] = size
        cursor = sc.get("cursor")
        if not sc.get("has_more") or not cursor:
            break
    return out


def remote_size(remote_path):
    res = dropbox_json("get_file_metadata", {"path_or_file_id": remote_path})
    if not res or not res.get("ok"):
        return None
    try:
        content = res["result"]["content"][0]["text"]
        meta = json.loads(content)
        # get_file_metadata nests the size under meta["file"]["size"]
        # (found 9 Dec 2026: reading meta["size"] always returned None,
        # so every upload was reported "status unknown" although it had
        # succeeded).
        f = meta.get("file") or {}
        size = f.get("size", meta.get("size"))
        return size if isinstance(size, int) else None
    except (KeyError, IndexError, ValueError, TypeError):
        return None


def ensure_remote_folders():
    for folder in (REMOTE_ROOT, REMOTE_RUNS):
        res = dropbox_json("create_folder", {"path": folder})
        if res and res.get("ok"):
            log(f"created remote folder {folder}")
        # anything else: folder probably exists already; uploads will tell us


def manifest_entries():
    entries = {}
    if MANIFEST.exists():
        for line in MANIFEST.read_text().splitlines():
            try:
                e = json.loads(line)
                entries[e["key"]] = e
            except (ValueError, KeyError):
                continue
    return entries


def manifest_append(entry):
    with open(MANIFEST, "a") as fh:
        fh.write(json.dumps(entry) + "\n")


def folder_fingerprint(day_dir):
    """(total bytes, latest mtime) of a run folder, excluding __pycache__."""
    total = 0
    latest = 0.0
    for p in day_dir.rglob("*"):
        if "__pycache__" in p.parts:
            continue
        if p.is_file():
            try:
                st = p.stat()
            except OSError:
                continue
            total += st.st_size
            latest = max(latest, st.st_mtime)
    return total, latest


def compress_day(day, level, dry_run):
    """tar a run day to staging as <date>.tar.xz. Returns (path, bytes, sha)."""
    day_dir = RUNS_ROOT / day
    out = STAGING / f"{day}.tar.xz"
    if out.exists():
        out.unlink()
    tar_cmd = ["tar", "--exclude=__pycache__", "--exclude=*.lock",
               "-cf", "-", "-C", str(RUNS_ROOT), day]
    xz_cmd = ["xz", f"-{level}", "-T2", "-c"]
    with open(out, "wb") as fout:
        tar = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE)
        xz = subprocess.Popen(xz_cmd, stdin=tar.stdout, stdout=fout)
        tar.stdout.close()
        xz.communicate()
        tar.wait()
    if tar.returncode != 0 or xz.returncode != 0:
        raise RuntimeError(f"tar/xz failed for {day} "
                           f"(tar={tar.returncode} xz={xz.returncode})")
    return out, out.stat().st_size, sha256_file(out)


def build_db_snapshot(level):
    """Compacted consistent DB copy via VACUUM INTO, then xz. Returns path."""
    snap = STAGING / "goat_history.db"
    if snap.exists():
        snap.unlink()
    try:
        src = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=60)
        src.execute(f"VACUUM INTO '{snap}'")
        src.close()
        log("DB snapshot via VACUUM INTO")
    except sqlite3.Error as exc:
        log(f"VACUUM INTO failed ({exc}); falling back to cp + integrity_check")
        import shutil
        shutil.copy2(DB_PATH, snap)
        chk = sqlite3.connect(f"file:{snap}?mode=ro", uri=True, timeout=60)
        row = chk.execute("PRAGMA integrity_check").fetchone()
        chk.close()
        if not row or row[0] != "ok":
            raise RuntimeError(f"DB copy integrity_check failed: {row}")
        log("DB snapshot via cp, integrity_check ok")
    out = STAGING / "goat_history.db.xz"
    if out.exists():
        out.unlink()
    with open(out, "wb") as fout:
        xz = subprocess.Popen(["xz", f"-{level}", "-T2", "-c", str(snap)],
                              stdout=fout)
        xz.communicate()
    if xz.returncode != 0:
        raise RuntimeError("xz failed for DB snapshot")
    snap.unlink()
    return out, out.stat().st_size, sha256_file(out)


def upload_and_verify(remote_path, local_path, dry_run):
    """Upload and verify remote size == local size. Returns (ok, remote_size)."""
    local_bytes = local_path.stat().st_size
    if dry_run:
        log(f"dry-run: would upload {local_path} ({local_bytes} B) -> {remote_path}")
        return True, local_bytes
    res = dropbox_create_file(remote_path, local_path)
    if isinstance(res, dict) and res.get("ok") is False:
        err = res.get("result", {}).get("error", {}) if isinstance(res.get("result"), dict) else {}
        if err.get(".tag") == "missing_scope":
            raise SystemExit("DROPBOX SCOPE NOT GRANTED: the Dropbox connection "
                             "needs files.content.write (content.manage). "
                             "Grant it at the scope URL, then re-run.")
        log(f"upload failed {remote_path}: {str(res)[:400]}")
        return False, None
    got = remote_size(remote_path)
    if got is None:
        log(f"WARNING: could not read back remote size for {remote_path}; "
            "upload status unknown")
        return False, None
    if got != local_bytes:
        log(f"SIZE MISMATCH {remote_path}: local {local_bytes} remote {got}")
        return False, got
    return True, got


def delete_remote(remote_path):
    res = dropbox_json("delete",
                       {"entries": [{"source_path": remote_path}]})
    return bool(res and res.get("ok"))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only-days", default="")
    ap.add_argument("--skip-db", action="store_true")
    ap.add_argument("--level", default=XZ_LEVEL)
    ap.add_argument("--budget-bytes", type=int, default=BUDGET_BYTES)
    args = ap.parse_args()

    STAGING.mkdir(parents=True, exist_ok=True)
    try:
        os.nice(10)
    except OSError:
        pass

    lock_fh = open(LOCK, "w")
    try:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("another backup run holds the lock; exiting quietly")
        return 0

    today = date.today()
    only = {d.strip() for d in args.only_days.split(",") if d.strip()}
    manifest = manifest_entries()
    uploaded, skipped, failed = [], [], []

    if not args.dry_run:
        ensure_remote_folders()
        remote = remote_listing()
        if remote is None:
            log("cannot list remote; aborting (nothing uploaded)")
            return 1
    else:
        remote = {}

    # --- run days, oldest first ---
    days = sorted(p.name for p in RUNS_ROOT.iterdir()
                  if p.is_dir() and len(p.name) == 10 and p.name[4] == "-")
    for day in days:
        if only and day not in only:
            continue
        try:
            d = date.fromisoformat(day)
        except ValueError:
            continue
        if d >= today:
            continue
        key = f"runs/{day}.tar.xz"
        if key in manifest and not args.force:
            skipped.append(day + " (in manifest)")
            continue
        day_dir = RUNS_ROOT / day
        total_bytes, latest_mtime = folder_fingerprint(day_dir)
        age_h = (time.time() - latest_mtime) / 3600
        if age_h < SETTLE_HOURS:
            skipped.append(f"{day} (modified {age_h:.1f}h ago, not settled)")
            continue
        try:
            out, comp_bytes, sha = compress_day(day, args.level, args.dry_run)
        except RuntimeError as exc:
            log(f"FAIL compress {day}: {exc}")
            failed.append(day)
            continue
        remote_path = f"{REMOTE_RUNS}/{day}.tar.xz"
        if remote.get(remote_path) == comp_bytes and not args.force:
            log(f"remote already has {remote_path} at {comp_bytes} B; skipping upload")
            skipped.append(day + " (remote up to date)")
            out.unlink()
        else:
            try:
                ok, got = upload_and_verify(remote_path, out, args.dry_run)
            except SystemExit as exc:
                print(exc, file=sys.stderr)
                return 2
            if ok:
                uploaded.append(day)
                if not args.dry_run:
                    manifest_append({"key": key, "date": day, "remote": remote_path,
                                 "source_bytes": total_bytes,
                                 "compressed_bytes": comp_bytes,
                                 "remote_bytes": got, "sha256": sha,
                                 "ts": datetime.now(timezone.utc).isoformat()})
            else:
                failed.append(day)
            out.unlink(missing_ok=True)
        # refresh remote map after each upload for the prune step
        if not args.dry_run:
            remote[remote_path] = comp_bytes

    # --- DB snapshot (overwrites, not duplicated) ---
    if not args.skip_db:
        try:
            out, comp_bytes, sha = build_db_snapshot(args.level)
        except RuntimeError as exc:
            log(f"FAIL DB snapshot: {exc}")
            failed.append("goat_history.db")
            out = None
        if out is not None:
            try:
                ok, got = upload_and_verify(REMOTE_DB, out, args.dry_run)
            except SystemExit as exc:
                print(exc, file=sys.stderr)
                return 2
            if ok:
                uploaded.append("goat_history.db")
                if not args.dry_run:
                    manifest_append({"key": "goat_history.db.xz", "remote": REMOTE_DB,
                                 "source_bytes": DB_PATH.stat().st_size,
                                 "compressed_bytes": comp_bytes,
                                 "remote_bytes": got, "sha256": sha,
                                 "ts": datetime.now(timezone.utc).isoformat()})
            else:
                failed.append("goat_history.db")
            out.unlink(missing_ok=True)

    # --- prune: oldest day archives first, never the DB snapshot ---
    if not args.dry_run:
        remote = remote_listing() or {}
        total = sum(remote.values())
        log(f"remote total after uploads: {total} B (budget {args.budget_bytes} B)")
        if total > args.budget_bytes:
            cands = sorted(
                (p for p in remote if p.startswith(REMOTE_RUNS + "/")),
                key=lambda p: p)
            for p in cands:
                if total <= args.budget_bytes:
                    break
                if delete_remote(p):
                    total -= remote[p]
                    log(f"pruned {p} ({remote[p]} B); remote total now {total} B")
                else:
                    log(f"prune FAILED for {p}; stopping prune")
                    break
            log(f"remote total after prune: {total} B")

    log(f"done: uploaded={uploaded} skipped={skipped} failed={failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
