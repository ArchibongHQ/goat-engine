#!/usr/bin/env python3
"""Suite stop gate shared by the early and main bookers (23 Dec 2026).

The regression suite is the booking gate, so its result must be a
record the bookers read, not a sentence in a cron brief that only
the operator may or may not act on. On 23 Dec the early suite ran
in the stale live tree (27 failures, 73 errors) and only operator
judgement stopped booking, because no code consumed the result.
This module is that code, extracted from book_early_slips.py so
the main booker applies exactly the same check instead of a second
copy that could drift. Fail closed on every doubt: missing,
corrupt, red, stale over twelve hours, future-dated, wrong run
date, stale-tree and unprovenanced records all stop booking, a
red suite log written after a green record stops booking, and
--force in either booker never overrides this gate. The WITHHELD
page still goes out; only minting codes is stopped.

Usage:
    python3 suite_gate.py --run-dir <run folder> --suite-gate
        # exit 0 only on a fresh green suite record in the run folder
    python3 suite_gate.py --run-dir <run folder> \
        --record-suite-log main_suite.log --suite-exit-code N \
        --suite-dir ~/workspace/goat-engine/files
        # record the suite result, then apply the same gate
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

SUITE_RECORD_NAME = "suite_result.json"
# Both passes write their suite log into the same dated run folder,
# so the gate reads both names: a red log from either pass, written
# after the green record, is a later and redder truth and stops
# booking whichever booker asks.
SUITE_LOG_NAMES = ("early_suite.log", "main_suite.log")
SUITE_MAX_AGE = timedelta(hours=12)
# The live tree holds synced gate modules beside stale non-manifest
# code and no repo-root files (.qa, docs, app), so a suite run there
# fails on drift, not on the board. The repo checkout is the only
# suite location whose green result may open booking.
STALE_SUITE_MARKER = "goals/daily-oracle-report-pipeline"


def _parse_recorded_at(value):
    try:
        when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when


def _log_result_line(log_path):
    """Last unittest result line in a suite log, or None."""
    try:
        with open(log_path, encoding="utf-8", errors="replace") as f:
            lines = [ln.strip() for ln in f
                     if ln.startswith(("OK", "FAILED"))]
    except OSError:
        return None
    return lines[-1] if lines else None


def _red_logs(run_dir, log_names):
    """[(log_path, result_line)] for each red suite log present."""
    red = []
    for name in log_names:
        path = os.path.join(run_dir, name)
        line = _log_result_line(path)
        if line and line.startswith("FAILED"):
            red.append((path, line))
    return red


def evaluate_suite_gate(run_dir, now=None, log_names=SUITE_LOG_NAMES):
    """(allowed, reasons): may booking proceed for this run folder?

    Allowed only on a fresh PASS record (exit 0, recorded within
    twelve hours, for this run date, from the repo checkout) with
    no newer red suite log beside it. Every other state stops.
    """
    now = now or datetime.now(timezone.utc)
    record_path = os.path.join(run_dir, SUITE_RECORD_NAME)
    red_logs = _red_logs(run_dir, log_names)
    try:
        with open(record_path, encoding="utf-8") as f:
            rec = json.load(f)
    except FileNotFoundError:
        reasons = [f"no suite record at {record_path}: the suite "
                   "result was never recorded, so booking stops "
                   "until the repo suite runs green and is recorded"]
        for _path, line in red_logs:
            reasons.append(f"the suite log beside it is red: {line}")
        return False, reasons
    except (OSError, ValueError) as e:
        return False, [f"suite record {record_path} is unreadable "
                       f"({e}); booking stops rather than guessing"]
    if not isinstance(rec, dict):
        return False, [f"suite record {record_path} is not a JSON "
                       "object; booking stops"]
    reasons = []
    if rec.get("status") != "PASS" or rec.get("exit_code") != 0:
        reasons.append(
            f"the recorded suite result is {rec.get('status')!r} "
            f"with exit code {rec.get('exit_code')!r} "
            f"({rec.get('result_line') or 'no result line'}); "
            "a red suite stops booking")
    result_line = str(rec.get("result_line") or "")
    if result_line.startswith("FAILED"):
        reasons.append(f"the recorded result line is red: "
                       f"{result_line}")
    suite_dir = str(rec.get("suite_dir") or "")
    if not suite_dir:
        reasons.append(
            "the suite record names no suite_dir, so where the "
            "suite ran cannot be proven; a record copied in from "
            "elsewhere never opens booking")
    elif STALE_SUITE_MARKER in suite_dir.replace(os.sep, "/"):
        reasons.append(
            f"the suite ran in the stale live tree ({suite_dir}), "
            "whose drift failures say nothing about the board; "
            "re-run it in the repo checkout and record that result")
    run_date = os.path.basename(os.path.abspath(run_dir))
    if (len(run_date) == 10 and rec.get("run_date")
            and rec.get("run_date") != run_date):
        reasons.append(
            f"the suite record is for run date "
            f"{rec.get('run_date')}, not {run_date}; a leftover "
            "record from another run never opens booking")
    recorded_at = _parse_recorded_at(rec.get("recorded_at_utc"))
    if recorded_at is None:
        reasons.append("the suite record has no readable "
                       "recorded_at_utc, so its freshness cannot "
                       "be proven; booking stops")
    elif recorded_at > now + timedelta(minutes=5):
        reasons.append(f"the suite record is dated in the future "
                       f"({rec.get('recorded_at_utc')}); booking "
                       "stops until a real green run is recorded")
    elif now - recorded_at > SUITE_MAX_AGE:
        reasons.append(
            f"the suite record is stale: recorded "
            f"{rec.get('recorded_at_utc')}, over twelve hours "
            "ago; re-run the repo suite for this board")
    else:
        for log_path, line in red_logs:
            if os.path.getmtime(log_path) > recorded_at.timestamp() + 5:
                # A red log written after the green record is a
                # later, redder truth (restart, re-run): it wins.
                reasons.append(
                    f"a red suite log ({line}) was written after "
                    "the green record; the later red result stops "
                    "booking until a fresh green run replaces both")
    return not reasons, reasons


def record_suite_result(run_dir, log_path, exit_code, suite_dir,
                        now=None):
    """Record a finished suite run in the run folder, atomically.

    PASS needs exit 0 and an OK result line with no FAILED line;
    anything else records FAIL, so a crashed or truncated suite
    can never be recorded green by its exit code alone.
    """
    now = now or datetime.now(timezone.utc)
    ran_line = result_line = None
    try:
        with open(log_path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                ln = ln.strip()
                if ln.startswith("Ran "):
                    ran_line = ln
                elif ln.startswith(("OK", "FAILED")):
                    result_line = ln
    except OSError:
        pass
    status = ("PASS" if exit_code == 0 and result_line
              and result_line.startswith("OK") else "FAIL")
    rec = {"status": status, "exit_code": exit_code,
           "run_date": os.path.basename(os.path.abspath(run_dir)),
           "suite_dir": os.path.abspath(os.path.expanduser(suite_dir)),
           "log": os.path.basename(log_path),
           "ran_line": ran_line, "result_line": result_line,
           "recorded_at_utc": now.isoformat()}
    os.makedirs(run_dir, exist_ok=True)
    path = os.path.join(run_dir, SUITE_RECORD_NAME)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)
    return rec


def suite_gate_or_stop(run_dir, log_names=SUITE_LOG_NAMES):
    """Print the gate verdict; True only when booking may proceed."""
    allowed, reasons = evaluate_suite_gate(run_dir, log_names=log_names)
    if allowed:
        print("suite gate: PASS, fresh green suite record; "
              "booking may proceed")
        return True
    for reason in reasons:
        print(f"suite gate: STOP, {reason}")
    print("suite gate: no code will be minted; deliver the "
          "WITHHELD page naming this stop instead")
    return False


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir",
                    default=os.environ.get("GOAT_RUN_DIR") or os.getcwd(),
                    help="run folder holding suite_result.json")
    ap.add_argument("--suite-gate", action="store_true",
                    help="check the recorded suite result only; "
                         "exit 0 green, exit 2 stop")
    ap.add_argument("--record-suite-log", default=None,
                    help="suite log to record into the run folder, "
                         "then apply the suite gate")
    ap.add_argument("--suite-exit-code", type=int, default=None,
                    help="exit code of the suite run being recorded")
    ap.add_argument("--suite-dir", default=None,
                    help="directory the suite ran in (repo checkout)")
    args = ap.parse_args(argv)
    if args.record_suite_log:
        if args.suite_exit_code is None or not args.suite_dir:
            ap.error("--record-suite-log needs --suite-exit-code "
                     "and --suite-dir")
        log_path = args.record_suite_log
        if not os.path.isabs(log_path):
            log_path = os.path.join(args.run_dir, log_path)
        rec = record_suite_result(args.run_dir, log_path,
                                  args.suite_exit_code,
                                  args.suite_dir)
        print(f"suite record: {rec['status']} "
              f"({rec.get('result_line') or 'no result line'}) "
              f"in {os.path.join(args.run_dir, SUITE_RECORD_NAME)}")
    return 0 if suite_gate_or_stop(args.run_dir) else 2


if __name__ == "__main__":
    sys.exit(main())
