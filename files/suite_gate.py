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
The record also carries exact-head provenance: repo HEAD, the
gate manifest digest over the suite tree, and the suite log hash.
A later merge, a changed manifest file, or an old record without
that provenance stops booking until the suite runs and records
again on the exact executing head.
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
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import board_generation

SUITE_RECORD_NAME = "suite_result.json"
RELEASE_RECORD_NAME = "release_sha.json"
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
SUITE_FUTURE_TOLERANCE = timedelta(minutes=5)


class SuiteRecordRefused(ValueError):
    """The same suite log bytes must never be recorded twice.

    Recording an old green log again would stamp a fresh time
    and recompute the code head beside it. The guarded rebind
    is the only lawful second step, and a genuinely new board
    generation needs a genuinely fresh suite run.
    """


_HASH_CACHE = {}


def _sha256_file(path):
    # Process-local cache keyed by size and mtime: the booker is a
    # fresh process and hashes the real tree, while a test process
    # evaluating the gate many times does not rehash 364 files per
    # call. A changed file has a new size or mtime and rehashes.
    st = os.stat(path)
    key = (os.path.abspath(path), st.st_size, st.st_mtime_ns)
    cached = _HASH_CACHE.get(key)
    if cached:
        return cached
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    digest = h.hexdigest()
    _HASH_CACHE[key] = digest
    return digest


def _manifest_digest(suite_dir):
    """Digest over the canonical executing set in suite_dir.

    Same shape as preflight.manifest_digest: canonically ordered
    names plus per-file sha256, missing files hashed as MISSING.
    Kept local so the booker gate never imports preflight.
    """
    with open(os.path.join(suite_dir, "gate_modules_manifest.json"),
              encoding="utf-8") as fh:
        manifest = json.load(fh)
    names = sorted(set(manifest.get("modules", []))
                   | set(manifest.get("import_closure", [])))
    if not names:
        raise ValueError("gate_modules_manifest.json lists no modules")
    h = hashlib.sha256()
    for name in names:
        path = os.path.join(suite_dir, name)
        h.update(name.encode() + b"\0")
        h.update((_sha256_file(path) if os.path.isfile(path)
                  else "MISSING").encode() + b"\n")
    return h.hexdigest()


def _repo_head(suite_dir):
    root = os.path.dirname(os.path.abspath(suite_dir))
    proc = subprocess.run(
        ["git", "-C", root, "rev-parse", "HEAD"],
        capture_output=True, text=True, timeout=30)
    head = proc.stdout.strip()
    if proc.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ValueError("repo HEAD unreadable for %s" % suite_dir)
    return head


def suite_provenance(suite_dir):
    """Exact-head provenance for a suite run in suite_dir.

    Refuses a sparse checkout by name: the suite reads repo root
    paths beside files, and a sparse tree missing them turned
    into 116 missing file failures on the 29 Dec 2026 early
    board instead of one named root.
    """
    suite_dir = os.path.abspath(os.path.expanduser(suite_dir))
    root = os.path.dirname(suite_dir)
    missing = [name for name in
               ("crons", ".qa", "docs", "scripts", "app")
               if not os.path.isdir(os.path.join(root, name))]
    if missing:
        raise ValueError(
            "sparse checkout at %s: repo root paths missing (%s); "
            "materialise the full tree with git sparse-checkout "
            "disable before running the suite"
            % (root, ", ".join(missing)))
    return {"repo_head": _repo_head(suite_dir),
            "manifest_digest": _manifest_digest(suite_dir)}


def executing_head(executing_dir=None, fallback_dir=None):
    """(head, detail): the head of the code actually executing.

    Reads release_sha.json beside the executing suite_gate.py
    and accepts its sha only when the manifest digest
    recomputed over that exact directory equals the record
    digest, so a stale release record beside drifted executing
    files names no head at all. The suite record head, any
    environment variable and any command line argument are
    forbidden sources: each would let the thing being judged
    name its own judge. Every doubt returns None with the
    plain reason, and a refused sha is never returned or
    echoed in the detail. Lane702 c3: no caller uses this yet;
    commit c4 wires the four composition callers, and the
    branch never merges at c3 alone, so nothing ships built
    but not consumed.
    """
    directory = os.path.abspath(os.path.expanduser(
        executing_dir or os.path.dirname(os.path.abspath(__file__))))
    path = os.path.join(directory, RELEASE_RECORD_NAME)
    if fallback_dir and not os.path.isfile(path):
        # Run folder copy synced from the live dir: accepted
        # only when its digest binds the executing files below,
        # exactly as the beside record must.
        fallback = os.path.join(
            os.path.abspath(os.path.expanduser(fallback_dir)),
            RELEASE_RECORD_NAME)
        if os.path.isfile(fallback):
            path = fallback
    try:
        with open(path, encoding="utf-8") as fh:
            record = json.load(fh)
    except FileNotFoundError:
        return None, (
            "executing head unknown: release record missing at "
            "%s; no release_sha.json beside the executing "
            "suite_gate.py, so which head is executing cannot "
            "be proven and booking must refuse" % path)
    except (OSError, ValueError) as exc:
        return None, (
            "executing head unknown: release record %s is "
            "corrupt or unreadable (%s); a corrupt release "
            "record names no head" % (path, exc))
    if not isinstance(record, dict):
        return None, (
            "executing head unknown: release record %s is "
            "malformed, not a JSON object; it names no head"
            % path)
    sha = record.get("sha")
    if not isinstance(sha, str) or not re.fullmatch(
            r"[0-9a-f]{40}", sha):
        return None, (
            "executing head unknown: release record %s carries "
            "a malformed sha; only a full forty character head "
            "may name the executing code" % path)
    recorded_digest = record.get("manifest_digest")
    if not isinstance(recorded_digest, str) or not re.fullmatch(
            r"[0-9a-f]{64}", recorded_digest):
        return None, (
            "executing head unknown: release record %s carries "
            "a malformed manifest_digest; without the digest "
            "the record cannot bind the executing files" % path)
    try:
        current_digest = _manifest_digest(directory)
    except (OSError, ValueError) as exc:
        return None, (
            "executing head unknown: manifest digest cannot be "
            "recomputed over the executing directory %s (%s); "
            "the release record cannot be bound to these files"
            % (directory, exc))
    if current_digest != recorded_digest:
        return None, (
            "executing head refused: release record manifest "
            "digest mismatch, recorded %s != recomputed "
            "executing manifest digest %s; the executing files "
            "drifted from the recorded release, so its sha is "
            "not accepted"
            % (recorded_digest[:12], current_digest[:12]))
    return sha, (
        "executing head %s from release record %s; manifest "
        "digest %s matches the recomputed executing files"
        % (sha[:12], path, current_digest[:12]))

def _parse_recorded_at(value):
    try:
        when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when


def _log_completed_at(log_path):
    """Completion time of a suite log, from its file time."""
    try:
        stamp = os.stat(log_path).st_mtime
    except (OSError, TypeError, ValueError):
        return None
    return datetime.fromtimestamp(stamp, timezone.utc)


def _completion_freshness_error(completed_at, now):
    """Plain refusal when a suite log is not fresh evidence."""
    if completed_at is None:
        return ("the suite log completion time cannot be read, "
                "so the age of that run cannot be proven")
    if completed_at > now + SUITE_FUTURE_TOLERANCE:
        return ("the suite log completion time is in the future "
                "(%s); a future dated log can never prove a "
                "finished green suite" % completed_at.isoformat())
    if now - completed_at > SUITE_MAX_AGE:
        return ("the suite log completed over twelve hours ago "
                "(%s); an old log must never be recorded as a "
                "fresh pass, run the suite again and record "
                "that fresh log" % completed_at.isoformat())
    return None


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


_SUITE_HEAD_RE = re.compile(
    r"^(?:suite head|repo_head|repo head)[:= ]+([0-9a-f]{40})$",
    re.IGNORECASE)


def _log_head(log_path):
    """Exact head a suite log binds itself to, or None.

    A runner that stamps ``suite head: <full sha>`` binds its
    green result to that head. Recording such a log beside a
    checkout at another head must never stamp the other head
    as proven. Logs without the marker keep the existing
    record-time provenance rule.
    """
    try:
        with open(log_path, encoding="utf-8",
                  errors="replace") as f:
            for ln in f:
                match = _SUITE_HEAD_RE.match(ln.strip())
                if match:
                    return match.group(1).lower()
    except OSError:
        return None
    return None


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


def evaluate_suite_gate(run_dir, now=None,
                        log_names=SUITE_LOG_NAMES, run_date=None):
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
    if rec.get("generation_conflict"):
        reasons.append(
            "the suite record carries a generation conflict "
            "(%s); booking stops until the board generation "
            "settles and the guarded rebind adopts it, or a "
            "fresh suite is recorded"
            % rec.get("generation_conflict"))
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
    provenance_keys = ("repo_head", "manifest_digest",
                       "suite_log_sha256")
    if suite_dir and not STALE_SUITE_MARKER in suite_dir.replace(
            os.sep, "/"):
        missing = [key for key in provenance_keys if not rec.get(key)]
        if missing:
            reasons.append(
                "the suite record has no exact-head provenance "
                "(missing %s); an old green record from another "
                "head never opens booking, re-run and record the "
                "suite on the exact executing head"
                % ", ".join(missing))
        else:
            try:
                current = suite_provenance(suite_dir)
            except (OSError, ValueError, subprocess.SubprocessError) as e:
                reasons.append(
                    "exact-head provenance cannot be verified for "
                    "%s (%s); booking stops rather than guessing"
                    % (suite_dir, e))
            else:
                if rec.get("repo_head") != current["repo_head"]:
                    reasons.append(
                        "suite record repo HEAD %s != current repo "
                        "HEAD %s; the green suite proved another "
                        "head, re-run and record it on this head"
                        % (str(rec.get("repo_head"))[:12],
                           current["repo_head"][:12]))
                if rec.get("manifest_digest") != current[
                        "manifest_digest"]:
                    reasons.append(
                        "suite record manifest digest %s != current "
                        "manifest digest %s; executing files changed "
                        "after the green suite, re-run and record it"
                        % (str(rec.get("manifest_digest"))[:12],
                           current["manifest_digest"][:12]))
            log_name = os.path.basename(str(rec.get("log") or ""))
            log_path = os.path.join(run_dir, log_name) if log_name else ""
            try:
                log_hash = _sha256_file(log_path)
            except OSError:
                log_hash = None
            if log_hash != rec.get("suite_log_sha256"):
                reasons.append(
                    "suite log hash does not match the recorded "
                    "suite_log_sha256; the recorded green log was "
                    "replaced or removed, re-run and record it")
    if rec.get("suite_log_head") and rec.get(
            "suite_log_head") != rec.get("repo_head"):
        reasons.append(
            "suite log head %s != recorded repo HEAD %s; the "
            "green log proved another head, re-run and record "
            "it on this head"
            % (str(rec.get("suite_log_head"))[:12],
               str(rec.get("repo_head"))[:12]))
    run_date = run_date or os.path.basename(
        os.path.abspath(run_dir))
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
    recorded_completion = _parse_recorded_at(
        rec.get("log_completed_at_utc"))
    if rec.get("log_completed_at_utc") is not None:
        completion_error = _completion_freshness_error(
            recorded_completion, now)
        if completion_error:
            reasons.append(
                "the recorded suite log completion time does "
                "not prove a fresh run: " + completion_error)
    log_name = os.path.basename(str(rec.get("log") or ""))
    if log_name:
        actual_completion = _log_completed_at(
            os.path.join(run_dir, log_name))
        if actual_completion is not None:
            completion_error = _completion_freshness_error(
                actual_completion, now)
            if completion_error:
                reasons.append(
                    "the suite log on disk does not prove a "
                    "fresh run: " + completion_error)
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
    try:
        log_hash = _sha256_file(log_path)
    except OSError:
        log_hash = None
    if log_hash:
        existing_path = os.path.join(run_dir, SUITE_RECORD_NAME)
        try:
            with open(existing_path, encoding="utf-8") as fh:
                existing = json.load(fh)
        except (OSError, ValueError):
            existing = None
        if isinstance(existing, dict) and existing.get(
                "suite_log_sha256") == log_hash:
            raise SuiteRecordRefused(
                "these exact suite log bytes are already "
                "recorded in this run folder; recording them "
                "again would launder freshness and code "
                "identity, so use the guarded rebind for the "
                "same generation or run a fresh suite for a "
                "new generation")
    ran_line = result_line = None
    try:
        ran_line, result_line = _parse_suite_log(log_path)
    except OSError:
        pass
    completed_at = _log_completed_at(log_path)
    freshness_error = _completion_freshness_error(
        completed_at, now)
    status = ("PASS" if exit_code == 0 and result_line
              and _OK_RE.match(result_line)
              and freshness_error is None else "FAIL")
    suite_dir_abs = os.path.abspath(os.path.expanduser(suite_dir))
    try:
        provenance = suite_provenance(suite_dir_abs)
    except (OSError, ValueError, subprocess.SubprocessError):
        provenance = {"repo_head": None, "manifest_digest": None}
        if status == "PASS":
            status = "FAIL"
    rec = {"status": status, "exit_code": exit_code,
           "run_date": os.path.basename(os.path.abspath(run_dir)),
           "suite_dir": suite_dir_abs,
           "log": os.path.basename(log_path),
           "ran_line": ran_line, "result_line": result_line,
           "log_completed_at_utc": (
               completed_at.isoformat() if completed_at else None),
           "recorded_at_utc": (
               completed_at.isoformat() if completed_at
               else now.isoformat()),
           "repo_head": provenance.get("repo_head"),
           "manifest_digest": provenance.get("manifest_digest"),
           "suite_log_sha256": log_hash}
    log_head = _log_head(log_path)
    if log_head is not None:
        rec["suite_log_head"] = log_head
        if log_head != rec.get("repo_head"):
            rec["suite_log_head_error"] = (
                "suite log binds itself to head %s, not the "
                "suite directory head %s; a green log from "
                "another head never records as exact-head PASS"
                % (log_head[:12],
                   str(rec.get("repo_head"))[:12]))
            if rec["status"] == "PASS":
                rec["status"] = "FAIL"
    if freshness_error:
        rec["suite_log_freshness_error"] = freshness_error
    # One suite record file serves both passes in a dated folder.
    # The log name names the pass when it can. Otherwise the main
    # board is the final artefact acceptance judges.
    #
    # Generation order (lane 112, 25 Dec 2026): the generation
    # must exist before the suite result is recorded, so the
    # record can carry it. Enrichment or merge normally mints it
    # first. When the suite is recorded before any board
    # artefact exists, the recorder mints the provisional
    # generation itself and later producers adopt that same
    # identity. When board artefacts already exist without a
    # generation, the recorder must never launder that unstamped
    # board by inventing an identity beside it. Suite status is
    # the truth about the suite alone (2 Jan 2027): a clean
    # suite beside a transient mixed generation moment recorded
    # FAIL, re-recording the same log bytes was refused, and
    # rebind refused a non PASS record, so one transient moment
    # poisoned the record forever. The conflict is named on the
    # record, evaluate_suite_gate stops booking while it stands,
    # and the guarded rebind adopts the settled board generation
    # only when every other proof still holds.
    log_name = os.path.basename(str(log_path)).lower()
    early = log_name.startswith("early") or "_early" in log_name
    source_names = (("early_verdicts.json", "early_slips.json",
                     "early_arbiter_record.json") if early else
                    ("verdicts.json", "slips.json",
                     "arbiter_record.json"))
    try:
        generation_id = board_generation.resolve_from_files(
            run_dir, source_names, early=early)
        if not generation_id:
            board_exists = any(
                os.path.exists(os.path.join(run_dir, name))
                for name in source_names)
            if board_exists:
                rec["generation_conflict"] = (
                    "board artefacts exist without a generation "
                    "identity; the suite recorder will not invent "
                    "one beside an unstamped board, so the board "
                    "producers must stamp one generation first")
            else:
                generation_id = board_generation.begin_generation(
                    run_dir, early=early,
                    run_date=rec["run_date"],
                    reason="suite record before board producers")
    except board_generation.GenerationConflict as exc:
        rec["generation_conflict"] = str(exc)
    else:
        if generation_id:
            rec["generation_id"] = generation_id
    # Board content fingerprint: stamped only when the final
    # board files exist at record time. Pipeline order records
    # the suite result after the report and pre-booking
    # checklist, immediately before booking, so this fingerprint
    # binds the board the booker reads. A suite recorded before
    # the board exists carries no fingerprint and composition
    # refuses until the result is recorded again on the final
    # board.
    # The fingerprint stamps only when both canonical board
    # files already carry this record generation. A stamped
    # side record beside an unstamped canonical board must
    # never give the suite record a board identity.
    fingerprint = None
    if rec.get("generation_id"):
        board_names = board_generation.BOARD_FILES[bool(early)]
        board_generations = []
        for name in board_names:
            try:
                doc = board_generation.load_json_doc(
                    os.path.join(run_dir, name))
            except board_generation.GenerationConflict:
                doc = None
            value = None
            if isinstance(doc, dict):
                for key in board_generation.GENERATION_KEYS:
                    raw = doc.get(key)
                    if isinstance(raw, str) and raw.strip():
                        value = raw.strip()
                        break
            board_generations.append(value)
        if board_generations == [rec["generation_id"]] * 2:
            fingerprint = \
                board_generation.board_content_fingerprint_files(
                    run_dir, early=early)
    if fingerprint is not None:
        rec["board_content_fingerprint"] = fingerprint
    os.makedirs(run_dir, exist_ok=True)
    path = os.path.join(run_dir, SUITE_RECORD_NAME)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)
    return rec


def rebind_suite_record(run_dir, early=False, now=None):
    """Bind an existing suite record to the final board.

    The suite usually runs before the final board exists, so
    its first record carries the generation but no board
    fingerprint. Recording the log again would write a fresh
    recorded time and recompute the code head beside the old
    log, laundering freshness and code identity. This rebind
    is the only second step: it preserves the original
    recorded time and refuses unless the log bytes, the code
    head, the manifest digest, the suite directory, the run
    date and the clean pass status all still match the
    original record, and both board files already carry the
    record generation. It then stamps the final board
    fingerprint and the rebind time beside the original
    recorded time. Returns (record, reasons); reasons empty
    means the rebind was written.
    """
    now = now or datetime.now(timezone.utc)
    path = os.path.join(run_dir, SUITE_RECORD_NAME)
    try:
        with open(path, encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, ["suite record is missing or unreadable "
                      "(%s); record the suite result first, "
                      "then rebind it to the final board" % exc]
    if not isinstance(rec, dict):
        return None, ["suite record is not a JSON object; "
                      "record the suite result again from a "
                      "fresh green run"]
    reasons = []
    if rec.get("status") != "PASS" or rec.get("exit_code") != 0 \
            or isinstance(rec.get("exit_code"), bool):
        reasons.append(
            "suite record is not a clean pass (status=%r, "
            "exit_code=%r); a red suite can never be rebound "
            "onto a board" % (rec.get("status"),
                              rec.get("exit_code")))
    result_line = str(rec.get("result_line") or "")
    if not _OK_RE.match(result_line):
        reasons.append(
            "suite record result line %r is not a clean green "
            "result line; only a recorded green run may be "
            "rebound onto a board" % result_line)
    recorded_at = _parse_recorded_at(rec.get("recorded_at_utc"))
    if recorded_at is None:
        reasons.append(
            "suite record carries no readable recorded time; "
            "its freshness cannot be proven and it must never "
            "be rebound")
    elif recorded_at > now + SUITE_FUTURE_TOLERANCE:
        reasons.append(
            "suite record recorded time is in the future "
            "(%s); a future dated record must never be "
            "rebound" % rec.get("recorded_at_utc"))
    elif now - recorded_at > SUITE_MAX_AGE:
        reasons.append(
            "suite record was recorded over twelve hours ago "
            "(%s); an old record must never be rebound as "
            "fresh evidence" % rec.get("recorded_at_utc"))
    completed_at = _parse_recorded_at(
        rec.get("log_completed_at_utc"))
    completion_error = _completion_freshness_error(
        completed_at, now)
    if completion_error:
        reasons.append(
            "suite log completion time does not prove a "
            "fresh run: " + completion_error)
    run_date = os.path.basename(os.path.abspath(run_dir))
    if rec.get("run_date") != run_date:
        reasons.append(
            "suite record run date %r does not match this run "
            "folder %r" % (rec.get("run_date"), run_date))
    log_name = rec.get("log")
    log_path = os.path.join(run_dir, str(log_name or ""))
    try:
        current_log_hash = _sha256_file(log_path)
    except OSError:
        current_log_hash = None
    if not log_name or current_log_hash is None \
            or current_log_hash != rec.get("suite_log_sha256"):
        reasons.append(
            "suite log bytes no longer match the recorded "
            "log hash; the log changed after recording and "
            "the record is superseded until a fresh suite "
            "run is recorded")
    if log_name:
        actual_completion = _log_completed_at(log_path)
        actual_error = _completion_freshness_error(
            actual_completion, now)
        if actual_error:
            reasons.append(
                "suite log on disk does not prove a fresh "
                "run: " + actual_error)
    baseline = max(
        [when.timestamp() for when in (recorded_at, completed_at)
         if when is not None] or [now.timestamp()])
    for name, mtime, state, detail in _suite_log_states(
            run_dir, SUITE_LOG_NAMES):
        if mtime <= baseline + 5:
            continue
        if state == "red":
            reasons.append(
                "a red suite log %s (%s) was written after "
                "the recorded green run; the later red result "
                "must never be rebound away, run and record a "
                "fresh green suite instead" % (name, detail))
        elif state == "corrupt":
            reasons.append(
                "a corrupt suite log %s was written after the "
                "recorded green run: %s; run and record a "
                "fresh green suite instead" % (name, detail))
    suite_dir = rec.get("suite_dir")
    suite_dir_text = str(suite_dir or "").replace(os.sep, "/")
    if STALE_SUITE_MARKER in suite_dir_text:
        reasons.append(
            "the suite ran in the stale live tree (%s), whose "
            "drift failures say nothing about the board; a "
            "stale tree record must never be rebound, re-run "
            "the suite in the repository checkout" % suite_dir)
    else:
        try:
            provenance = suite_provenance(
                os.path.abspath(os.path.expanduser(
                    str(suite_dir))))
        except (OSError, ValueError,
                subprocess.SubprocessError):
            provenance = {"repo_head": None,
                          "manifest_digest": None}
        if not suite_dir or provenance.get("repo_head") != \
                rec.get("repo_head"):
            reasons.append(
                "code head moved since the suite was recorded "
                "(recorded %r, current %r); an old log must "
                "never bind to a newer head"
                % (rec.get("repo_head"),
                   provenance.get("repo_head")))
        if provenance.get("manifest_digest") != \
                rec.get("manifest_digest"):
            reasons.append(
                "gate module manifest digest changed since the "
                "suite was recorded; the executing files changed "
                "and the record is superseded until a fresh "
                "suite run is recorded")
    generation_id = rec.get("generation_id")
    board_names = board_generation.BOARD_FILES[bool(early)]
    board_generations = []
    for name in board_names:
        try:
            doc = board_generation.load_json_doc(
                os.path.join(run_dir, name))
        except board_generation.GenerationConflict:
            doc = None
        value = None
        if isinstance(doc, dict):
            for key in board_generation.GENERATION_KEYS:
                raw = doc.get(key)
                if isinstance(raw, str) and raw.strip():
                    value = raw.strip()
                    break
        board_generations.append(value)
    # Settled board adoption (2 Jan 2027): a record carrying a
    # generation conflict from a transient mixed moment adopts
    # the board generation only when both board files now carry
    # one valid generation. Differing or absent board
    # generations refuse exactly as before.
    settled = None
    if rec.get("generation_conflict") and len(
            set(board_generations)) == 1 \
            and board_generations[0] \
            and board_generation.valid_generation_id(
                board_generations[0]):
        settled = board_generations[0]
    for name, value in zip(board_names, board_generations):
        expected = settled or generation_id
        if not expected or value != expected:
            reasons.append(
                "%s generation %r does not match the suite "
                "record generation %r; the suite record must "
                "never stamp a board from another generation"
                % (name, value, generation_id))
    fingerprint = \
        board_generation.board_content_fingerprint_files(
            run_dir, early=early)
    if fingerprint is None:
        reasons.append(
            "final board fingerprint cannot be computed; the "
            "board files are missing, empty or malformed")
    if reasons:
        return rec, reasons
    if settled:
        rec["generation_conflict_cleared"] = (
            "guarded rebind adopted the settled board "
            "generation %s after the recorded conflict: %s"
            % (settled, rec.pop("generation_conflict")))
        rec["generation_id"] = settled
    rec["board_content_fingerprint"] = fingerprint
    rec["rebound_at_utc"] = now.isoformat()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)
    return rec, []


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
    ap.add_argument("--rebind-suite-record", action="store_true",
                    help="bind the existing suite record to the "
                         "final board without recording the "
                         "log again; preserves the original "
                         "recorded time and refuses on any "
                         "changed log, head or manifest")
    ap.add_argument("--early", action="store_true",
                    help="rebind against the early board files")
    args = ap.parse_args(argv)
    if args.rebind_suite_record:
        rec, reasons = rebind_suite_record(
            args.run_dir, early=args.early)
        if reasons:
            for reason in reasons:
                print(f"suite rebind: STOP, {reason}")
            return 2
        print("suite rebind: bound the recorded suite result "
              "to the final board fingerprint, original "
              f"recorded time {rec.get('recorded_at_utc')} "
              "preserved")
        return 0 if suite_gate_or_stop(args.run_dir) else 2
    if args.record_suite_log:
        if args.suite_exit_code is None or not args.suite_dir:
            ap.error("--record-suite-log needs --suite-exit-code "
                     "and --suite-dir")
        log_path = args.record_suite_log
        if not os.path.isabs(log_path):
            log_path = os.path.join(args.run_dir, log_path)
        try:
            rec = record_suite_result(args.run_dir, log_path,
                                      args.suite_exit_code,
                                      args.suite_dir)
        except SuiteRecordRefused as exc:
            print(f"suite record: STOP, {exc}")
            return 2
        print(f"suite record: {rec['status']} "
              f"({rec.get('result_line') or 'no result line'}) "
              f"in {os.path.join(args.run_dir, SUITE_RECORD_NAME)}")
    return 0 if suite_gate_or_stop(args.run_dir) else 2


if __name__ == "__main__":
    sys.exit(main())
