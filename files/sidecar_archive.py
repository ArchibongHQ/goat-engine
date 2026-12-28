#!/usr/bin/env python3
"""Per-run sidecar archive (D-16).

The mechanism, in plain words: every time the pipeline acquires a run's
capture (the fixture list, the processed events), it keeps a compressed
copy of that exact file — one copy per run — plus a hash file that proves
the copy is byte-for-byte the file that was written. A later run never
overwrites an earlier run's copy, so any earlier version of a day's
capture can be replayed for checking and learning.

What a snapshot looks like, inside ``<run folder>/sidecar/``::

    fixtures_2026-12-10_20261210T060012Z_a1b2c3d4e5f6.json.gz
    fixtures_2026-12-10_20261210T060012Z_a1b2c3d4e5f6.json.gz.sha256

The name carries the capture name, the run date, the UTC time the
snapshot was taken, and the first 12 characters of the content hash.
The ``.sha256`` file holds that hash as bare hex plus a newline —
exactly ORACLE's format: the hash covers the *decompressed* capture
bytes, not the ``.gz`` container, so it is checked with
:func:`verify_sidecar` (decompress, hash, compare), not with
``sha256sum -c`` over the ``.gz`` file. The compressed bytes are
deterministic (gzip ``mtime=0``): the same capture always compresses
to the same bytes.

Retention — which rule applies where (D-16 settles this, it does not
leave two rules fighting):

* This module (the GOAT AI side): ``SIDECAR_KEEP_DAYS = None`` means
  keep indefinitely. D-16 adopts the *mechanism*, not the 45-day
  policy, because run data is kept, compressed, and used indefinitely
  by standing rule. There is no pruning function here on purpose.
  The sidecars ARE the compact form: gzip compresses the capture
  hard, so keeping them indefinitely is what bounds the disk — not
  deleting them. The full raw run folders still follow the existing
  90-day hosting-plan rule (full folders, then a compact extract);
  the sidecars are that compact extract, kept forever.
* The ORACLE side is a different system with its own rule: D-09
  restored ORACLE's committed 2026-10-21 policy there —
  ``SIDECAR_KEEP_DAYS = 45`` in ``engineSeam.ts`` — because the
  12-05 overwrite-only ruling was an emergency disk measure on the
  HP machine (``.tmp`` had grown to 19 GB). That 45-day rule applies
  to ORACLE's fixture captures only. It never applied here.

Failure rule: archiving must never break a run. :func:`archive_sidecar`
and :func:`verify_sidecar` never raise; a failure is returned as
``{"ok": False, "error": ...}`` (or ``False``) and the caller logs it
and carries on. The run's capture file itself is untouched.
"""

import gzip
import hashlib
import os
import re
import stat
import tempfile
from datetime import datetime, timezone

# Retention for GOAT AI sidecars: None = keep indefinitely (D-16).
# See the module docstring for why this is None and where the 45-day
# rule does apply (ORACLE side, D-09). There is deliberately no
# pruning function in this module.
SIDECAR_KEEP_DAYS = None

SIDECAR_DIRNAME = "sidecar"

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _utc_stamp(now=None):
    """UTC stamp ``YYYYMMDDTHHMMSSZ`` for ``now`` (default: now)."""
    now = now or datetime.now(timezone.utc)
    return now.strftime("%Y%m%dT%H%M%SZ")


def _run_date_for(run_dir, run_date=None):
    """Run date ``YYYY-MM-DD``: the given date, else the run folder's
    own name when it is a date, else today's UTC date."""
    if run_date:
        return run_date
    base = os.path.basename(os.path.normpath(run_dir or ""))
    if _DATE_RE.match(base):
        return base
    return datetime.now(timezone.utc).date().isoformat()


def snapshot_filename(stem, run_date, utc_stamp, sha12):
    """Snapshot file name for a capture stem, e.g.
    ``fixtures_2026-12-10_20261210T060012Z_a1b2c3d4e5f6.json.gz``."""
    return "%s_%s_%s_%s.json.gz" % (stem, run_date, utc_stamp, sha12)


def _atomic_write_bytes(path, data):
    """Write bytes through an exclusive temp inode, then replace.

    A fixed temp name could be planted as a hardlink or symlink and
    written through, so the temp file is created exclusively in the
    target folder, flushed and fsynced, given the existing file mode
    with special bits masked (0o644 for a new file or a symlink
    target), then moved over the target with os.replace. A failure
    removes only this temp, keeps the old target, and re-raises, so
    archive_sidecar keeps returning ok False instead of raising.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        mode = stat.S_IMODE(os.lstat(path).st_mode) & 0o777
        if os.path.islink(path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".sidecar-", suffix=".tmp")
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def archive_sidecar(source_path, run_dir, run_date=None, utc_now=None):
    """Snapshot one capture file as a gzipped sidecar plus hash.

    ``source_path`` is the capture file (e.g. ``.../fixtures.json``);
    ``run_dir`` is the run folder, which gains a ``sidecar/`` subfolder.
    Returns a dict — never raises::

        {"ok": True, "source": ..., "snapshot": ..., "sha_path": ...,
         "sha256": ..., "bytes": <raw bytes>, "gz_bytes": <gz bytes>}
        {"ok": False, "error": "..."}

    Two snapshots of identical content in the same second land on the
    same file name with identical bytes, so nothing is lost; different
    content always lands on a different name (the hash is in the name).
    """
    try:
        with open(source_path, "rb") as f:
            raw = f.read()
    except Exception as exc:  # missing/unreadable capture: report, don't raise
        return {"ok": False, "error": "cannot read %s: %s" % (source_path, exc)}
    try:
        digest = hashlib.sha256(raw).hexdigest()
        stamp = _utc_stamp(utc_now)
        date = _run_date_for(run_dir, run_date)
        stem = os.path.splitext(os.path.basename(source_path))[0]
        gz_name = snapshot_filename(stem, date, stamp, digest[:12])
        sidecar_dir = os.path.join(run_dir, SIDECAR_DIRNAME)
        os.makedirs(sidecar_dir, exist_ok=True)
        gz_path = os.path.join(sidecar_dir, gz_name)
        sha_path = gz_path + ".sha256"
        gz_bytes = gzip.compress(raw, compresslevel=9, mtime=0)
        _atomic_write_bytes(gz_path, gz_bytes)
        # Bare hex + newline, ORACLE's format: the hash is over the
        # raw capture bytes (checked by verify_sidecar), not the .gz.
        _atomic_write_bytes(sha_path, ("%s\n" % digest).encode("utf-8"))
        return {"ok": True, "source": os.path.abspath(source_path),
                "snapshot": gz_path, "sha_path": sha_path,
                "sha256": digest, "bytes": len(raw),
                "gz_bytes": len(gz_bytes)}
    except Exception as exc:
        return {"ok": False, "error": "cannot archive %s: %s" % (source_path, exc)}


def verify_sidecar(snapshot_path, sha_path=None):
    """Check a snapshot against its hash file.

    Decompresses the snapshot, hashes the raw bytes, and compares with
    the hash recorded in the ``.sha256`` file. Returns True only when
    they match; False on any failure (missing file, bad hash, corrupt
    gzip). Never raises.
    """
    try:
        if sha_path is None:
            sha_path = snapshot_path + ".sha256"
        with open(sha_path, "r", encoding="utf-8") as f:
            expected = f.read().split()[0].strip().lower()
        with open(snapshot_path, "rb") as f:
            raw = gzip.decompress(f.read())
        return hashlib.sha256(raw).hexdigest() == expected
    except Exception:
        return False
