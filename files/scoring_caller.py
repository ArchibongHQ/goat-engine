#!/usr/bin/env python3
"""Scoring caller: date guard, closing coverage, data ledger.

GOAT v2 Phase 1 slice 1. The scoring artifact must name its
date and its closing coverage. Closing coverage below the
D27A bar of 0.90 raises the alarm flag in the artifact.
A wrong date, a corrupt manifest or a failed scoring run
writes no artifact at all. Fail closed, never guess.

Pick identity is eventId plus market_id (market name when no
identifier is recorded) plus specifier plus outcome, matching
clv.match_closing_price. The same market on two fixtures is
two picks. Nothing here selects a pick or sizes anything.
"""
import argparse
import json
import os
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safety_gates  # noqa: E402 authoritative withheld and codes proof

WAT = timezone(timedelta(hours=1))
CLOSING_ALARM_BELOW = 0.90  # D27A


class ScoringFault(RuntimeError):
    """Named fault. Callers stop and report, never guess."""


def pick_identity(pick):
    if not isinstance(pick, dict):
        raise ScoringFault("pick is not an object: %r" % (pick,))
    market = pick.get("market_id") or pick.get("market")
    if market is None or str(market) == "":
        raise ScoringFault(
            "pick identity missing market: %r" % (pick,))
    if "specifier" not in pick or pick["specifier"] is None:
        raise ScoringFault(
            "pick identity missing specifier: %r" % (pick,))
    outcome = pick.get("outcome")
    if outcome is None or str(outcome).strip() == "":
        raise ScoringFault(
            "pick identity missing outcome: %r" % (pick,))
    return (str(pick.get("eventId") or ""), str(market),
            str(pick["specifier"]), str(outcome).strip())


def _valid_date(date):
    if not isinstance(date, str):
        raise ScoringFault("scoring date must be YYYY-MM-DD text")
    try:
        parsed = datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        raise ScoringFault("scoring date must be YYYY-MM-DD: %r" % date)
    if parsed.strftime("%Y-%m-%d") != date:
        raise ScoringFault("scoring date must be YYYY-MM-DD: %r" % date)
    return date


def _load_json(path, required=False):
    if not os.path.exists(path):
        if required:
            raise ScoringFault("required file missing: %s" % path)
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise ScoringFault("corrupt file %s: %s" % (path, exc))


def _rows(doc, name):
    if doc is None:
        return []
    if isinstance(doc, list):
        return doc
    if isinstance(doc, dict):
        for key in ("verdicts", "picks", "rows", "prices",
                    "closing_prices"):
            if isinstance(doc.get(key), list):
                return doc[key]
    raise ScoringFault("%s has no row list" % name)


def _selection_picks(rows):
    """Selections only. A No bet verdict carries no market and
    no outcome and is not a pick; a half recorded selection
    still fails in pick_identity, never silently dropped."""
    picks = []
    for row in rows:
        if (isinstance(row, dict) and not row.get("market")
                and not row.get("market_id")
                and not row.get("outcome")):
            continue
        picks.append(row)
    return picks


def _closing_rows(doc):
    """Real closing_prices.json shape: prices keyed by eventId,
    entries with market_id, specifier, outcome and odds. The
    older flat list shape keeps working unchanged."""
    if doc is None:
        return []
    if isinstance(doc, dict) and isinstance(doc.get("prices"), dict):
        rows = []
        for event_id, entries in doc["prices"].items():
            if isinstance(entries, dict):
                entries = [entries]
            for entry in entries or []:
                if isinstance(entry, dict):
                    rows.append(dict(entry, eventId=event_id))
        return rows
    return _rows(doc, "closing_prices.json")


def closing_coverage(picks, closing_rows):
    """Fraction of picks with a closing price, D27A alarm."""
    identities = [pick_identity(p) for p in picks]
    if len(set(identities)) != len(identities):
        raise ScoringFault("duplicate pick identity in scoring set")
    priced = set()
    for row in closing_rows:
        odds = (row.get("closing_odds", row.get("odds"))
                if isinstance(row, dict) else None)
        if odds is None:
            continue
        try:
            odds = float(odds)
        except (TypeError, ValueError):
            raise ScoringFault("closing odds not a number: %r" % (row,))
        if odds <= 1.0:
            raise ScoringFault("closing odds not above 1: %r" % (row,))
        priced.add(pick_identity(row))
    total = len(identities)
    covered = sum(1 for ident in identities if ident in priced)
    fraction = (covered / total) if total else None
    return {
        "covered": covered,
        "total": total,
        "fraction": fraction,
        "alarm_below_fraction": CLOSING_ALARM_BELOW,
        "alarm": fraction is None or fraction < CLOSING_ALARM_BELOW,
    }


def check_data_ledger(rows):
    """Every fetched source row needs a consumer or a tag.

    A seeded unread row fails here and names its source.
    """
    for row in rows:
        if not isinstance(row, dict) or not row.get("source"):
            raise ScoringFault("data ledger row has no source: %r"
                               % (row,))
        if not row.get("consumer") and not row.get("diagnostics"):
            raise ScoringFault(
                "data ledger unread source row: %s" % row["source"])
    return True


def _atomic_write_json(path, obj):
    """Atomically write obj as JSON to path.

    The write goes through an exclusive temp inode in the target
    folder, moved onto the target with os.replace, so a name planted
    at the old fixed temp path is never written through. Inputs: the
    target path and a JSON serialisable object. Output: none.
    Failure: any write or replace error propagates, the old target
    is kept, and only this call's own temp file is removed.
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
            dir=folder, prefix=".scoring-caller-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=2, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def default_runner(argv):
    """Run the existing scoring entrypoint, no shell."""
    return subprocess.call(argv)


def run_scoring(date, run_dir, runner=None, scoring_script=None):
    """Score one named date. Artifact only on runner success."""
    _valid_date(date)
    if not os.path.isdir(run_dir):
        raise ScoringFault("run dir not found: %s" % run_dir)
    manifest = _load_json(os.path.join(run_dir, "manifest.json"))
    if manifest is not None:
        run_date = manifest.get("run_date") or manifest.get("date")
        if run_date != date:
            raise ScoringFault(
                "scoring date %s does not match board date %s"
                % (date, run_date))
    # Delivered board stop: a withheld, superseded or codeless
    # board never enters headline scoring, whatever a stale gate
    # pass or validator log from its generation recorded. The
    # report files are not required here; booked codes are the
    # delivered proof scoring needs.
    block = safety_gates.delivered_board_block(
        run_dir, date, require_reports=False)
    if block:
        raise ScoringFault(
            "scoring refused for %s: %s" % (date, block))
    picks = _selection_picks(_rows(
        _load_json(os.path.join(run_dir, "verdicts.json")),
        "verdicts.json"))
    closing = _closing_rows(
        _load_json(os.path.join(run_dir, "closing_prices.json")))
    coverage = closing_coverage(picks, closing)
    ledger = _load_json(os.path.join(run_dir, "data_ledger.json"))
    if ledger is not None:
        check_data_ledger(_rows(ledger, "data_ledger.json"))
    script = scoring_script or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "morning_scoring.py")
    argv = [sys.executable, script, "--date", date,
            "--run-dir", run_dir]
    code = (runner or default_runner)(argv)
    if code != 0:
        raise ScoringFault(
            "scoring run failed for %s with exit %s, no artifact"
            % (date, code))
    artifact = {
        "kind": "scoring_artifact",
        "date": date,
        "sample_dates": [date],
        "closing_coverage": coverage,
        "written_at_wat": datetime.now(WAT).isoformat(),
        "source": "scoring_caller",
    }
    _atomic_write_json(os.path.join(run_dir, "scoring_artifact.json"),
                       artifact)
    return artifact


def main(argv=None):
    ap = argparse.ArgumentParser(description="GOAT v2 scoring caller")
    ap.add_argument("--date", required=True, help="YYYY-MM-DD, WAT")
    ap.add_argument("--run-dir", required=True)
    args = ap.parse_args(argv)
    try:
        artifact = run_scoring(args.date, args.run_dir)
    except ScoringFault as exc:
        print("scoring_caller: %s" % exc, file=sys.stderr)
        return 1
    cov = artifact["closing_coverage"]
    print("scoring artifact %s closing %s/%s alarm=%s"
          % (artifact["date"], cov["covered"], cov["total"],
             cov["alarm"]))
    return 2 if cov["alarm"] else 0


if __name__ == "__main__":
    sys.exit(main())
