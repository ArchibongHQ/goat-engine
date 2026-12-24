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
red or corrupt suite log written after a green record stops
booking under any lawful suite log name in the run folder
(main_regression_suite.log included, not only the early and main
names), and --force in either booker never overrides this gate.
The WITHHELD page still goes out; only minting codes is stopped.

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
import re
import stat
import sys
from datetime import datetime, timedelta, timezone

SUITE_RECORD_NAME = "suite_result.json"
# Both passes write their suite log into the same dated run folder,
# and the main regression run writes main_regression_suite.log
# beside them. The gate must not depend on that list staying
# complete: on 24 Dec 2026 a red main_regression_suite.log sat
# beside a green record and the gate, reading only the first two
# names, could not see it. So discovery below reads every lawful
# suite log name in the top of the run folder, and these known
# names are always included as well.
SUITE_LOG_NAMES = ("early_suite.log", "main_suite.log",
                   "main_regression_suite.log")
# A lawful suite log name is suite.log or <words>_suite.log, with
# plain file name characters only and an optional run number
# straight after the word suite, as in full_suite2.log. A name
# carrying a backup or preserved token, or a suffix after .log,
# is a kept copy of an older run, not the result of a new one,
# so it never stops booking on its own.
_SUITE_LOG_RE = re.compile(
    r"^(?:suite\d*|[A-Za-z0-9][A-Za-z0-9_.-]*_suite\d*)\.log$",
    re.IGNORECASE)
_BACKUP_TOKENS = {"backup", "bak", "copy", "old", "orig",
                  "preserve", "preserved"}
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


def _is_suite_log_name(name):
    if not _SUITE_LOG_RE.match(name):
        return False
    tokens = re.split(r"[^A-Za-z0-9]+", name.lower())
    return not _BACKUP_TOKENS.intersection(tokens)


# The real unittest result forms only. The runner appends
# skipped, expected failures and unexpected successes counts, in
# that order, to either word; OK never carries unexpected
# successes (that run is not successful), and FAILED always
# carries at least one of failures, errors or unexpected
# successes. NO TESTS RAN is deliberately not a result here: an
# empty suite proves nothing. A line that merely starts with
# the letters OK or FAILED, such as OKLAHOMA, is not a result.
_OK_RE = re.compile(
    r"^OK(?: \((?:skipped=\d+(?:, expected failures=\d+)?"
    r"|expected failures=\d+)\))?$")
_FAILED_RE = re.compile(
    r"^FAILED \((?:"
    r"failures=\d+(?:, errors=\d+)?(?:, skipped=\d+)?"
    r"(?:, expected failures=\d+)?"
    r"(?:, unexpected successes=\d+)?"
    r"|errors=\d+(?:, skipped=\d+)?"
    r"(?:, expected failures=\d+)?"
    r"(?:, unexpected successes=\d+)?"
    r"|(?:skipped=\d+(?:, expected failures=\d+)?"
    r"|expected failures=\d+), unexpected successes=\d+"
    r"|unexpected successes=\d+)\)$")
# A result counts only after a Ran line in the runner's form:
# a count, the word test or tests, and the duration when
# present (the runner prints decimal seconds; whole seconds
# appear in older logs), and only when that count is at least
# one, because the runner never prints OK for an empty run.
# A line merely starting with the word Ran, such as
# "Ran away", proves no run.
_RAN_RE = re.compile(
    r"^Ran (\d+) tests?(?: in \d+(?:\.\d+)?s)?$")


def _parse_suite_log(log_path):
    """(ran_line, result_line) for one suite log.

    A green result counts only after the last Ran line in the
    runner's form: an OK before the first such Ran line never
    counts, because no run is proven, and a new Ran line clears
    any earlier result, so a re-run appended to the same log
    file that crashed or is still running can never hide behind
    the finished run before it. A red FAILED line counts
    wherever it appears, because reading it as red can only
    stop booking, never open it. Only the real unittest result
    forms count. Raises OSError when the log cannot be read.
    """
    ran_line = result_line = None
    ran_count = 0
    with open(log_path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            ln = ln.strip()
            ran = _RAN_RE.match(ln)
            if ran:
                ran_line = ln
                ran_count = int(ran.group(1))
                result_line = None
            elif _FAILED_RE.match(ln) or (
                    ran_count and _OK_RE.match(ln)):
                result_line = ln
    return ran_line, result_line


def _log_state(log_path):
    """(state, detail) for one suite log, parsed as the recorder
    parses it. A log with no result line after its last Ran line
    is corrupt, because a truncated or still-running suite can
    never be read as green.
    """
    try:
        ran_line, result_line = _parse_suite_log(log_path)
    except OSError as e:
        return "corrupt", f"it cannot be read ({e})"
    if result_line and result_line.startswith("FAILED"):
        return "red", result_line
    if result_line and result_line.startswith("OK"):
        return "green", result_line
    detail = "it has no OK or FAILED result line"
    if ran_line:
        detail += f" after the last {ran_line!r}"
    return "corrupt", detail + ", so that run is truncated, " \
        "still running, or corrupt and cannot be proven green"


def _suite_log_states(run_dir, log_names):
    """[(name, mtime, state, detail)] for suite logs in run_dir.

    Discovery is bounded to the top of the run folder: nested
    folders are never entered, backup and preserved copies are
    ignored, and a symbolic link pointing outside the run folder
    is corrupt evidence rather than a log to follow, because the
    gate only trusts what the run itself wrote beside the record.
    """
    names = set()
    for name in log_names or ():
        # A caller-named log is always read, but only as a plain
        # file name inside the run folder, never as a path out.
        if name and os.path.basename(name) == name:
            names.add(name)
    try:
        entries = list(os.scandir(run_dir))
    except OSError as e:
        return [(os.path.basename(os.path.abspath(run_dir)),
                 float("inf"), "corrupt",
                 f"the run folder cannot be listed ({e}), so a "
                 "newer suite log beside the record cannot be "
                 "ruled out")]
    for entry in entries:
        if _is_suite_log_name(entry.name):
            names.add(entry.name)
    run_real = os.path.realpath(run_dir)
    states = []
    for name in sorted(names):
        path = os.path.join(run_dir, name)
        try:
            lst = os.lstat(path)
        except OSError:
            continue  # named but absent: nothing was written
        if stat.S_ISLNK(lst.st_mode):
            target = os.path.realpath(path)
            inside = os.path.commonpath([run_real, target]) \
                == run_real
            if not inside or not os.path.exists(target):
                states.append(
                    (name, lst.st_mtime, "corrupt",
                     "it is a symbolic link to outside the run "
                     "folder or to a missing file, so the gate "
                     "cannot trust what it points at"))
                continue
            try:
                lst = os.stat(path)
            except OSError as e:
                states.append((name, lst.st_mtime, "corrupt",
                               f"it cannot be read ({e})"))
                continue
        if stat.S_ISDIR(lst.st_mode):
            continue  # a folder is not a log; nested logs are out
        if not stat.S_ISREG(lst.st_mode):
            states.append((name, lst.st_mtime, "corrupt",
                           "it is not a regular file, so its "
                           "result cannot be read"))
            continue
        state, detail = _log_state(path)
        states.append((name, lst.st_mtime, state, detail))
    return states


def evaluate_suite_gate(run_dir, now=None, log_names=SUITE_LOG_NAMES):
    """(allowed, reasons): may booking proceed for this run folder?

    Allowed only on a fresh PASS record (exit 0, recorded within
    twelve hours, for this run date, from the repo checkout) with
    no suite log beside it, under any lawful suite log name,
    written after the record and red or corrupt. A green log
    written after the record, and any log written before it,
    never stop booking on their own. Every other state stops.
    """
    now = now or datetime.now(timezone.utc)
    record_path = os.path.join(run_dir, SUITE_RECORD_NAME)
    log_states = _suite_log_states(run_dir, log_names)
    try:
        with open(record_path, encoding="utf-8") as f:
            rec = json.load(f)
    except FileNotFoundError:
        reasons = [f"no suite record at {record_path}: the suite "
                   "result was never recorded, so booking stops "
                   "until the repo suite runs green and is recorded"]
        for name, _mtime, state, detail in log_states:
            if state == "red":
                reasons.append(f"the suite log beside it is red: "
                               f"{name}: {detail}")
            elif state == "corrupt":
                reasons.append(f"the suite log beside it is "
                               f"corrupt: {name}: {detail}")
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
    if recorded_at is not None:
        for name, mtime, state, detail in log_states:
            if mtime <= recorded_at.timestamp() + 5:
                continue  # older than the record, or its own log
            if state == "red":
                # A red log written after the green record is a
                # later, redder truth (restart, re-run): it wins,
                # whatever lawful suite log name it was written
                # under. A green log after the record is not a
                # stop, and it does not clear a red one either:
                # only a fresh recorded green run replaces both.
                reasons.append(
                    f"a red suite log {name} ({detail}) was "
                    "written after the green record; the later "
                    "red result stops booking until a fresh green "
                    "run replaces both")
            elif state == "corrupt":
                reasons.append(
                    f"a corrupt suite log {name} was written "
                    f"after the green record: {detail}; booking "
                    "stops until a fresh green run replaces both")
    return not reasons, reasons


def record_suite_result(run_dir, log_path, exit_code, suite_dir,
                        now=None):
    """Record a finished suite run in the run folder, atomically.

    PASS needs exit 0 and an OK result line after the last Ran
    line, in the real unittest form; anything else records
    FAIL, so a crashed or truncated suite, including a re-run
    appended after a finished green run in the same log file,
    can never be recorded green by its exit code alone.
    """
    now = now or datetime.now(timezone.utc)
    ran_line = result_line = None
    try:
        ran_line, result_line = _parse_suite_log(log_path)
    except OSError:
        pass
    status = ("PASS" if exit_code == 0 and result_line
              and _OK_RE.match(result_line) else "FAIL")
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
