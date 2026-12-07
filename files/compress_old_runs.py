#!/usr/bin/env python3
"""Compress big text files in finished G.O.A.T. run folders.

Policy (approved 6 Dec 2026, Gap A of the storage fix):
  * Run folders are ~/workspace/daily-runs/YYYY-MM-DD/ (one per day).
  * A folder is eligible only when its date is at least KEEP_DAYS old:
    today and yesterday stay raw (morning scoring reads yesterday's
    folder, the pipeline reads today's). Default KEEP_DAYS = 2.
  * Inside an eligible folder, compress text files >= MIN_SIZE bytes
    (default 1 MiB) with gzip level 6, single-threaded. Text means a
    known text extension (.json, .jsonl, .html, .csv, .log, .txt, .md)
    or any other suffix that sniffs as UTF-8 text with no NUL bytes
    (catches .bak / .stale-codes-backup files); binaries and .venv
    trees are never candidates.
  * Small operational files (verdicts.json, slips.json, results.json,
    scores.json, booking logs, codes.json, checklist.json, report.html
    under ~1 MiB) are never touched, so the weekly review, the scorecard
    and the history loader keep working on raw files.
  * Regression-suite fixtures (F-219) are never touched either. The
    suite reads run-folder files from 2026-12-01/02/03 as golden
    fixtures (events.json, enrichment_v2.json, story_verdicts.json,
    the builds/ trees, ...); the 6 Dec 08:35 pass deleted several of
    their originals and broke 12+ tests. They are listed in
    SUITE_FIXTURE_FILES / SUITE_FIXTURE_DIRS below and skipped by
    is_suite_fixture(), whatever their size. The drift-guard test in
    tests/test_compress_old_runs.py fails the suite if a test ever
    references a run-folder file the lists do not cover.
  * Nothing is deleted on a failed check: the original is removed only
    AFTER a round-trip verify (decompress the .gz to a temp stream and
    compare byte count + sha256 with the original). A failed check keeps
    the original and removes the partial .gz.
  * Every compression is journalled to compression_manifest.jsonl
    (file, original/compressed bytes, sha256 of both, date). A file can
    be restored with --restore; the restore verifies against the
    manifest when an entry exists.

Never run this on today's folder, and never while the pipeline is
writing to a folder (the date rule excludes today/yesterday, and the
22:00 early pass writes into *tomorrow's* folder, which is also
excluded because its date is in the future).

Usage:
  python3 compress_old_runs.py [--root DIR] [--keep-days N]
      [--min-size BYTES] [--dry-run] [--manifest PATH] [--log PATH]
  python3 compress_old_runs.py --restore <path/to/file.json.gz>
      [--manifest PATH]

Exit codes: 0 ok, 1 some file failed (originals kept), 2 fatal error
(lock held, bad arguments, unwritable manifest/log).
"""

import argparse
import fcntl
import gzip
import hashlib
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - Python < 3.9 fallback
    ZoneInfo = None

WAT = ZoneInfo("Africa/Lagos") if ZoneInfo else timezone(timedelta(hours=1))

HOME = Path.home()
DEFAULT_ROOT = HOME / "workspace" / "daily-runs"
DEFAULT_MANIFEST = (
    HOME
    / "workspace"
    / "goals"
    / "daily-oracle-report-pipeline"
    / "hidden_files"
    / "compression_manifest.jsonl"
)
DEFAULT_LOG = DEFAULT_MANIFEST.parent / "compression.log"

KEEP_DAYS = 2
MIN_SIZE = 1024 * 1024  # 1 MiB
GZIP_LEVEL = 6
CHUNK = 1024 * 1024

# Text formats only. Binaries (.so, executables, .pkl, .db, images) and
# virtualenvs are never candidates: they do not compress and must not
# be touched.
TEXT_EXTS = {".json", ".jsonl", ".html", ".csv", ".log", ".txt", ".md"}
SKIP_DIR_PARTS = {".venv", "__pycache__", "site-packages", ".git"}

# F-219 (6 Dec 2026): the regression suite (tests/run_tests.py) reads
# run-folder files as golden fixtures. The 6 Dec 08:35 compression pass
# deleted the originals of several of them (they survived only as .gz)
# and broke 12+ tests with FileNotFoundError. These paths are NEVER
# compressed, whatever their size: the suite opens them by plain path
# and cannot read .gz. Keep both lists in sync with the suite -- the
# drift-guard test in tests/test_compress_old_runs.py fails if any test
# references a run-folder file these lists do not cover.
# Paths are relative to the runs root (~/workspace/daily-runs).
SUITE_FIXTURE_FILES = frozenset({
    # 2026-12-01 -- golden board + football-data inputs.
    "2026-12-01/events.json",
    "2026-12-01/enrichment_v2.json",
    "2026-12-01/verdicts.json",
    "2026-12-01/slips.json",
    "2026-12-01/verdicts_v3.json",
    "2026-12-01/slips_v3.json",
    "2026-12-01/verdicts_v6_corrected.json",
    "2026-12-01/slips_v6_corrected.json",
    "2026-12-01/booking_v6_corrected.json",
    "2026-12-01/coverage.json",
    "2026-12-01/checklist_v6_corrected_fixed2.json",
    "2026-12-01/manifest.json",
    "2026-12-01/results_v3v4_review.json",
    "2026-12-01/build_report.py",
    "2026-12-01/book_over15_3odds.py",
    "2026-12-01/codes_v6_corrected.json",
    # 2026-12-02 -- golden board, early pass, story verdicts.
    "2026-12-02/events.json",
    "2026-12-02/enrichment_v2.json",
    "2026-12-02/verdicts.json",
    "2026-12-02/slips.json",
    "2026-12-02/early_events.json",
    "2026-12-02/early_analysis.json",
    "2026-12-02/early_verdicts.json",
    "2026-12-02/early_enrichment_v2.json",
    "2026-12-02/early_slips.json",
    "2026-12-02/early_verify_board_report.json",
    "2026-12-02/story_verdicts.json",
    "2026-12-02/football_data.json",
    "2026-12-02/msport_comparison.json",
    "2026-12-02/coverage.json",
    "2026-12-02/codes.json",
    "2026-12-02/early_codes.json",
    "2026-12-02/swapped_verdicts_2026-12-02.json",
    "2026-12-02/story_benchmark.json",
    # 2026-12-03 -- regen fixtures.
    "2026-12-03/events.json",
})
SUITE_FIXTURE_DIRS = (
    # Any file under one of these trees is a suite fixture.
    "2026-12-01/builds/",
    "2026-12-01/football_data/",
    "2026-12-01/v6_work/",
    "2026-12-02/analysis_results/",
    "2026-12-02/builds/",
    "2026-12-03/regen_phase1_v2/",
)


def is_suite_fixture(rel_path):
    """True if a runs-root-relative path is a regression-suite fixture.

    rel_path uses "/" separators (see the main() candidate loop, which
    builds it with Path.relative_to). Exact files match by name;
    directories match by prefix, so a new file the suite reads under
    an already-covered tree is protected without a list edit.
    """
    rel = str(rel_path).replace(os.sep, "/")
    if rel in SUITE_FIXTURE_FILES:
        return True
    return any(rel.startswith(d) for d in SUITE_FIXTURE_DIRS)


def log(msg, log_fh=None):
    line = "%s %s" % (datetime.now(WAT).strftime("%Y-%m-%d %H:%M:%S WAT"), msg)
    print(line, flush=True)
    if log_fh is not None:
        log_fh.write(line + "\n")
        log_fh.flush()


def sha256_stream(fh):
    h = hashlib.sha256()
    total = 0
    while True:
        chunk = fh.read(CHUNK)
        if not chunk:
            break
        h.update(chunk)
        total += len(chunk)
    return h.hexdigest(), total


def is_text_file(path):
    """True if the first 8 KiB decodes as UTF-8 with no NUL bytes."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(8192)
    except OSError:
        return False
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def is_candidate(path):
    """A file worth compressing: big enough, text format, not already .gz."""
    if path.is_symlink() or not path.is_file():
        return False
    if path.suffix == ".gz":
        return False
    if any(part in SKIP_DIR_PARTS for part in path.parts):
        return False
    try:
        if path.stat().st_size < MIN_SIZE:
            return False
    except OSError:
        return False
    if path.suffix in TEXT_EXTS:
        return True
    # Any other suffix (e.g. .bak, .stale-codes-backup, .pre-repair):
    # include it only if it sniffs as text, so JSON/HTML backups are
    # caught and binaries (.so, executables, .pkl, .db) are not.
    return is_text_file(path)


def eligible_folders(root, today, keep_days):
    """Date folders strictly older than keep_days (today + yesterday raw)."""
    cutoff = today - timedelta(days=keep_days)
    out = []
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        try:
            d = date.fromisoformat(child.name)
        except ValueError:
            continue  # not a YYYY-MM-DD run folder (e.g. databases/)
        if d <= cutoff:
            out.append((d, child))
    return out


def compress_one(path, log_fh):
    """gzip path, verify by round-trip, then remove the original.

    Returns (ok, original_bytes, compressed_bytes, sha_orig, sha_gz).
    On failure the original is untouched and any partial .gz is removed.
    """
    gz_tmp = path.with_name(path.name + ".gz.tmp.%d" % os.getpid())
    gz_final = path.with_name(path.name + ".gz")
    if gz_final.exists():
        log("SKIP %s: %s already exists" % (path, gz_final.name), log_fh)
        return True, None, None, None, None
    try:
        h_orig = hashlib.sha256()
        orig_size = 0
        with open(path, "rb") as fin, gzip.GzipFile(
            filename=str(gz_tmp), mode="wb", compresslevel=GZIP_LEVEL, mtime=0
        ) as fout:
            while True:
                chunk = fin.read(CHUNK)
                if not chunk:
                    break
                h_orig.update(chunk)
                orig_size += len(chunk)
                fout.write(chunk)
        sha_orig = h_orig.hexdigest()
        # Round-trip verify BEFORE removing the original.
        h_back = hashlib.sha256()
        back_size = 0
        with gzip.open(gz_tmp, "rb") as fin:
            while True:
                chunk = fin.read(CHUNK)
                if not chunk:
                    break
                h_back.update(chunk)
                back_size += len(chunk)
        if back_size != orig_size or h_back.hexdigest() != sha_orig:
            raise ValueError(
                "round-trip mismatch: %d bytes / %s vs %d bytes / %s"
                % (back_size, h_back.hexdigest(), orig_size, sha_orig)
            )
        gz_size = gz_tmp.stat().st_size
        with open(gz_tmp, "rb") as fh:
            sha_gz = sha256_stream(fh)[0]
        os.replace(gz_tmp, gz_final)
        os.unlink(path)
        return True, orig_size, gz_size, sha_orig, sha_gz
    except Exception as exc:  # noqa: BLE001 - keep original, report, continue
        log("FAIL %s: %s (original kept)" % (path, exc), log_fh)
        try:
            gz_tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False, None, None, None, None


def manifest_lookup(manifest_path, rel_file):
    """Latest manifest entry for a (relative) compressed file, or None."""
    entry = None
    try:
        with open(manifest_path, "r", encoding="utf-8") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("file") == rel_file:
                    entry = row
    except FileNotFoundError:
        return None
    return entry


def restore(gz_path, root, manifest_path, log_fh):
    """Decompress a .gz back to its original name, verified if possible."""
    gz_path = Path(gz_path)
    if gz_path.suffix != ".gz" or not gz_path.is_file():
        log("RESTORE FAIL: %s is not an existing .gz file" % gz_path, log_fh)
        return 2
    orig_path = gz_path.with_suffix("")
    if orig_path.exists():
        log("RESTORE SKIP: %s already exists" % orig_path, log_fh)
        return 0
    rel = None
    try:
        # Manifest keys on the ORIGINAL (uncompressed) relative path.
        rel = str(orig_path.relative_to(root))
    except ValueError:
        pass
    entry = manifest_lookup(manifest_path, rel) if rel else None
    tmp = orig_path.with_name(orig_path.name + ".restore.tmp.%d" % os.getpid())
    try:
        h_back = hashlib.sha256()
        back_size = 0
        with gzip.open(gz_path, "rb") as fin, open(tmp, "wb") as fout:
            while True:
                chunk = fin.read(CHUNK)
                if not chunk:
                    break
                h_back.update(chunk)
                back_size += len(chunk)
                fout.write(chunk)
        if entry is not None:
            if (
                back_size != entry["original_bytes"]
                or h_back.hexdigest() != entry["sha256_original"]
            ):
                raise ValueError(
                    "restored bytes do not match manifest for %s" % rel
                )
            log(
                "RESTORE %s: verified against manifest (%d bytes)"
                % (orig_path, back_size),
                log_fh,
            )
        else:
            log(
                "RESTORE %s: no manifest entry, gzip CRC passed (%d bytes)"
                % (orig_path, back_size),
                log_fh,
            )
        os.replace(tmp, orig_path)
        gz_path.unlink()
        return 0
    except Exception as exc:  # noqa: BLE001 - keep the .gz, report
        log("RESTORE FAIL %s: %s (.gz kept)" % (gz_path, exc), log_fh)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return 1


def main(argv=None):
    global MIN_SIZE  # noqa: PLW0603 - CLI override of the module default
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--keep-days", type=int, default=KEEP_DAYS)
    ap.add_argument("--min-size", type=int, default=MIN_SIZE)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--log", default=str(DEFAULT_LOG))
    ap.add_argument("--restore", default=None, metavar="FILE.gz")
    args = ap.parse_args(argv)

    MIN_SIZE = args.min_size

    root = Path(args.root)
    manifest_path = Path(args.manifest)
    log_path = Path(args.log)
    if not root.is_dir():
        print("ERROR: root %s is not a directory" % root, file=sys.stderr)
        return 2

    log_fh = None
    if not args.dry_run:
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            log_fh = open(log_path, "a", encoding="utf-8")
        except OSError as exc:
            print("ERROR: cannot open log/manifest: %s" % exc, file=sys.stderr)
            return 2

    # One run at a time: a second invocation exits instead of racing it.
    lock_path = manifest_path.parent / "compress_old_runs.lock"
    try:
        lock_fh = open(lock_path, "w", encoding="utf-8")
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (OSError, BlockingIOError):
        print("ERROR: another compression run holds the lock", file=sys.stderr)
        if log_fh:
            log_fh.close()
        return 2

    try:
        if args.restore:
            if args.dry_run:
                print(
                    "ERROR: --dry-run does not apply to --restore",
                    file=sys.stderr,
                )
                return 2
            return restore(args.restore, root, manifest_path, log_fh)

        # Sweep stale temp files from a killed earlier run (VM restarts
        # leave them; the lock guarantees no run is writing one now).
        stale = 0
        for tmp in root.rglob("*.gz.tmp.*"):
            try:
                tmp.unlink()
                stale += 1
            except OSError:
                pass
        if stale:
            log("swept %d stale .gz.tmp.* file(s)" % stale, log_fh)

        today = datetime.now(WAT).date()
        cutoff = today - timedelta(days=args.keep_days)
        log(
            "START root=%s today=%s cutoff=%s (folders <= cutoff, "
            "min_size=%d, gzip level %d)"
            % (root, today, cutoff, MIN_SIZE, GZIP_LEVEL),
            log_fh,
        )
        folders = eligible_folders(root, today, args.keep_days)
        log("eligible folders: %s" % [d.isoformat() for d, _ in folders], log_fh)

        candidates = []
        for _d, folder in folders:
            for path in sorted(folder.rglob("*")):
                if not is_candidate(path):
                    continue
                # F-219: never compress a file the regression suite reads
                # as a golden fixture -- the suite opens it by plain path
                # and cannot read .gz. The leftover .gz files from the
                # 6 Dec pass are harmless and are left in place; a later
                # --restore would delete a .gz, and this skip is what
                # keeps the restored original safe at the next 10:00 run.
                try:
                    rel = str(path.relative_to(root))
                except ValueError:
                    rel = None
                if rel is not None and is_suite_fixture(rel):
                    log("SKIP %s: suite fixture (F-219)" % path, log_fh)
                    continue
                # A file touched in the last 24h inside an old folder is
                # suspicious (some job writing late) — leave it alone.
                try:
                    mtime = datetime.fromtimestamp(
                        path.stat().st_mtime, tz=WAT
                    )
                except OSError:
                    continue
                if datetime.now(WAT) - mtime < timedelta(hours=24):
                    log("SKIP %s: modified <24h ago" % path, log_fh)
                    continue
                candidates.append(path)

        total_orig = sum(p.stat().st_size for p in candidates)
        log(
            "candidates: %d files, %d bytes (%.2f GiB)"
            % (len(candidates), total_orig, total_orig / 1024**3),
            log_fh,
        )
        if args.dry_run:
            for path in candidates:
                print("  %10d  %s" % (path.stat().st_size, path))
            return 0

        manifest_fh = open(manifest_path, "a", encoding="utf-8")
        failures = 0
        done_orig = 0
        done_gz = 0
        for path in candidates:
            ok, o, g, sha_o, sha_g = compress_one(path, log_fh)
            if not ok:
                failures += 1
                continue
            if o is None:  # already compressed, skipped
                continue
            done_orig += o
            done_gz += g
            row = {
                "date": datetime.now(WAT).strftime("%Y-%m-%d"),
                "file": str(path.relative_to(root)),
                "original_bytes": o,
                "compressed_bytes": g,
                "sha256_original": sha_o,
                "sha256_compressed": sha_g,
                "ratio": round(o / g, 2) if g else None,
                "compressed_at_utc": datetime.now(timezone.utc).isoformat(),
                "tool": "compress_old_runs.py",
                "gzip_level": GZIP_LEVEL,
            }
            manifest_fh.write(json.dumps(row) + "\n")
            manifest_fh.flush()
            log(
                "OK %s: %d -> %d bytes (%.1fx)"
                % (path, o, g, o / g if g else 0),
                log_fh,
            )
        manifest_fh.close()
        saved = done_orig - done_gz
        log(
            "DONE: %d files, %d -> %d bytes, saved %d bytes (%.2f GiB), "
            "%d failures"
            % (
                len(candidates) - failures,
                done_orig,
                done_gz,
                saved,
                saved / 1024**3,
                failures,
            ),
            log_fh,
        )
        return 1 if failures else 0
    finally:
        try:
            fcntl.flock(lock_fh, fcntl.LOCK_UN)
            lock_fh.close()
        except Exception:  # noqa: BLE001 - best effort
            pass
        if log_fh:
            log_fh.close()


if __name__ == "__main__":
    sys.exit(main())
