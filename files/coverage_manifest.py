#!/usr/bin/env python3
"""Coverage manifest: source rows, coverage, stale header.

GOAT v2 Phase 1 slice 3. Each source row names how many
fixtures it covered, when it was fetched in WAT, and its
status: ok, stale or dead. A dead source is named in the
header line, never hidden inside an average. Percent is
covered fixtures divided by total fixtures, exact.

This file is the coverage manifest only. It is a different
file from the gate module manifest and stays different.
"""
import argparse
import json
import os
import stat
import sys
import tempfile
from datetime import datetime, timedelta, timezone

WAT = timezone(timedelta(hours=1))
DEFAULT_STALE_AFTER_HOURS = 12


class CoverageFault(RuntimeError):
    """Named fault. Callers stop and report, never guess."""


def _parse_time(value, name):
    if not isinstance(value, str) or not value:
        raise CoverageFault("source %s has no fetched_at" % name)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise CoverageFault(
            "source %s fetched_at not ISO time: %r" % (name, value))
    if parsed.tzinfo is None:
        raise CoverageFault(
            "source %s fetched_at needs a timezone" % name)
    return parsed


def build_manifest(sources, fixtures_total, now=None,
                   stale_after_hours=DEFAULT_STALE_AFTER_HOURS):
    if not isinstance(fixtures_total, int) or fixtures_total <= 0:
        raise CoverageFault(
            "fixtures_total must be a positive count: %r"
            % (fixtures_total,))
    if not sources:
        raise CoverageFault("coverage manifest needs source rows")
    now = now or datetime.now(WAT)
    if now.tzinfo is None:
        raise CoverageFault("now needs a timezone, WAT expected")
    rows = []
    seen = set()
    for source in sources:
        if not isinstance(source, dict) or not source.get("name"):
            raise CoverageFault("source row has no name: %r" % (source,))
        name = str(source["name"])
        if name in seen:
            raise CoverageFault("duplicate source row: %s" % name)
        seen.add(name)
        covered = source.get("fixtures_covered")
        fetched_rows = source.get("rows")
        for label, value in (("fixtures_covered", covered),
                             ("rows", fetched_rows)):
            if not isinstance(value, int) or value < 0:
                raise CoverageFault(
                    "source %s %s must be a count: %r"
                    % (name, label, value))
        if covered > fixtures_total:
            raise CoverageFault(
                "source %s covers %d of %d fixtures, impossible"
                % (name, covered, fixtures_total))
        fetched_at = _parse_time(source.get("fetched_at"), name)
        age_hours = (now - fetched_at).total_seconds() / 3600.0
        if age_hours < 0:
            raise CoverageFault(
                "source %s fetched_at sits in the future" % name)
        if fetched_rows == 0 or covered == 0 or source.get("error"):
            status = "dead"
        elif age_hours > stale_after_hours:
            status = "stale"
        else:
            status = "ok"
        rows.append({
            "name": name,
            "rows": fetched_rows,
            "fixtures_covered": covered,
            "coverage_percent": covered * 100.0 / fixtures_total,
            "fetched_at_wat": fetched_at.astimezone(WAT).isoformat(),
            "age_hours": round(age_hours, 3),
            "status": status,
            "error": source.get("error"),
        })
    manifest = {
        "kind": "coverage_manifest",
        "fixtures_total": fixtures_total,
        "stale_after_hours": stale_after_hours,
        "built_at_wat": now.astimezone(WAT).isoformat(),
        "sources": rows,
        "dead_sources": [r["name"] for r in rows
                         if r["status"] == "dead"],
        "stale_sources": [r["name"] for r in rows
                          if r["status"] == "stale"],
    }
    manifest["header"] = render_header(manifest)
    return manifest


def render_header(manifest):
    """One header line. Dead and stale sources stay named."""
    parts = ["Coverage: %d fixtures" % manifest["fixtures_total"]]
    for row in manifest["sources"]:
        parts.append("%s %.1f%% %s" % (
            row["name"], row["coverage_percent"], row["status"]))
    if manifest.get("stale_sources"):
        parts.append("stale data: %s"
                     % ", ".join(manifest["stale_sources"]))
    if manifest.get("dead_sources"):
        parts.append("dead source: %s"
                     % ", ".join(manifest["dead_sources"]))
    return " | ".join(parts)


def validate_manifest(manifest):
    """Recompute every percent. A mismatch is a named fault."""
    total = manifest.get("fixtures_total")
    if not isinstance(total, int) or total <= 0:
        raise CoverageFault("manifest fixtures_total invalid")
    for row in manifest.get("sources", []):
        expected = row["fixtures_covered"] * 100.0 / total
        if abs(row["coverage_percent"] - expected) > 1e-9:
            raise CoverageFault(
                "source %s percent %s does not match fixtures %s"
                % (row["name"], row["coverage_percent"], expected))
    return True


def _atomic_write_text(path, text):
    """Write text to path through an exclusive temp inode.

    Inputs: target path and the exact text to write. Outputs:
    none. Failure behaviour: the temp is an exclusive mkstemp
    inode in the target folder, so a planted link at the old
    fixed temp name or at the target is never written through.
    Existing permission bits are preserved with special bits
    masked, a new file gets 0o644, and a failed write removes
    only its own temp, keeps the old target, and re-raises. No
    folder is created, so a missing target folder raises as the
    old fixed name open did.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder,
                               prefix=".coverage-manifest-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(description="Coverage manifest")
    ap.add_argument("--sources", required=True,
                    help="JSON list of source rows")
    ap.add_argument("--fixtures-total", required=True, type=int)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    if args.out:
        try:
            import generation_producers as _gp_quarantine
            _gp_quarantine.quarantine_stale_record(args.out)
        except Exception:
            pass
    _stamp_failed = False
    try:
        with open(args.sources, encoding="utf-8") as fh:
            sources = json.load(fh)
        if isinstance(sources, dict):
            sources = sources.get("sources")
        manifest = build_manifest(sources, args.fixtures_total)
        validate_manifest(manifest)
    except (OSError, ValueError, CoverageFault) as exc:
        print("coverage_manifest: %s" % exc, file=sys.stderr)
        return 1
    text = json.dumps(manifest, indent=2, sort_keys=True)
    if args.out:
        _atomic_write_text(args.out, text + "\n")
        # Producer stamping phase one (lane 133).
        try:
            import generation_producers as _generation_producers
            _stamp = _generation_producers.record_gate_file(
                "coverage", args.out,
                os.path.dirname(os.path.abspath(args.out)))
            if _stamp.get("status") == "refused":
                print("coverage_manifest: producer stamp "
                      "refused: %s" % _stamp.get("reason"),
                      file=sys.stderr)
                _stamp_failed = os.path.exists(os.path.join(
                    os.path.dirname(os.path.abspath(args.out)),
                    "verdicts.json"))
        except Exception as _stamp_exc:
            print("coverage_manifest: producer stamp failed: %s"
                  % _stamp_exc, file=sys.stderr)
            _stamp_failed = os.path.exists(os.path.join(
                os.path.dirname(os.path.abspath(args.out)),
                "verdicts.json"))
    print(manifest["header"])
    if manifest["dead_sources"]:
        return 2
    return 1 if _stamp_failed else 0


if __name__ == "__main__":
    sys.exit(main())
