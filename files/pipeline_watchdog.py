#!/usr/bin/env python3
"""GOAT AI pipeline watchdog — ALERT-ONLY (observe and log, never restart).

Landed 7 Dec 2026 in the files dir beside acquire.py / enrich_v2.py.

What it does, each tick (every 30 min, driven by the
goat-pipeline-watchdog cron):
  1. Works out which pipeline stage should be running, from the clock
     (WAT) and the coordinator heartbeat, if one exists.
  2. Checks whether that stage is alive:
       (a) the coordinator heartbeat is fresh (<= 15 min old), OR
       (b) the stage's flock is held (someone is running the stage), OR
       (c) the stage's expected output / raw cache dir is growing.
  3. If the stage looks dead AND the coordinator looks dead too, it writes
     ONE alert record (JSON) and ONE alert line to the daily log.
     It takes NO restart action. It never touches booking stages, never
     books, never touches verdicts / slips / codes, never edits MEMORY.md.

Fail-closed: if the signals do not exist or are ambiguous, it logs a quiet
note and does nothing. A quiet tick writes one line to stdout only.

Signals (defined in heartbeat_lock_contract.md, same directory):
  - <run-dir>/coordinator_heartbeat.json — written by the 01:00 run
    coordinator every ~5 min while it is alive.
  - <run-dir>/stage_<name>.lock — flock held by whoever runs the stage.
  - <run-dir>/raw/gismo/ growth — newest mtime / file count (enrich signal).

Usage:
    python3 pipeline_watchdog.py --run-dir ~/workspace/daily-runs/2026-12-06
    python3 pipeline_watchdog.py --run-dir <dir> --date 2026-12-06 \
        --daily-log /path/to/daily-log.md --now 2026-12-06T04:10:00+01:00

Exit codes: 0 = tick complete (whether or not an alert fired);
1 = usage / environment error (run dir missing, bad date).
"""

import argparse
import fcntl
import hashlib
import re
import subprocess
import json
import os
import stat
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reader_wording

# ---------------------------------------------------------------------------
# Constants — follow the 01:00 daily-oracle-pipeline cron stage plan.
# The table MUST match the schedule that is live. The 01:00 move landed
# 6 Dec 2026 and the live pipeline cron fires daily@01:00:00, so this
# 01:00 table is the correct one (verified against the live cron body
# 7 Dec 2026: health 01:00, sweep 01:05, odds 01:10-02:00, enrich
# 02:00-03:15, repair 03:15-03:35, analysis 03:35-04:05, verifier
# 04:05-04:25, booking 04:25-04:40, report 04:45). If the schedule
# ever moves again, this table moves with it -- check_start_move.py
# asserts table == cron stage plan. The 06:00 delivery is unchanged.
# ---------------------------------------------------------------------------

# Africa/Lagos is UTC+1 year-round (no DST).
WAT = timezone(timedelta(hours=1))

# Stage: (start_hhmm, end_hhmm, grace_minutes, raw_growth_dir, final_output)
# grace = how long after stage start a "no output yet" reading is tolerated.
# enrich is long (20–95 min), so its grace is 20 min; the rest get 10.
STAGES = {
    "health":    ("01:00", "01:05", 10, None,            None),
    "sweep":     ("01:05", "01:10", 10, "raw",           "fixtures.json"),
    "odds":      ("01:10", "02:00", 10, "raw/odds",      "coverage.json"),
    "enrich":    ("02:00", "03:15", 20, "raw/gismo",     "enrichment_v2.json"),
    "repair":    ("03:15", "03:35", 10, "raw/gismo",     "coverage_v2.json"),
    "analysis":  ("03:35", "04:05", 10, "analysis_results", "verdicts.json"),
    "verifier":  ("04:05", "04:25", 10, None,            "engine_selfcheck_result_{date}.json"),
}
# Booking (04:25–04:40) and report/delivery (04:45–06:00) are OUT OF SCOPE
# by design (amended plan §D): the watchdog never observes, alerts on, or
# touches booking stages. If the clock is in those windows it logs a quiet
# note and exits.
OUT_OF_SCOPE_WINDOWS = [("04:25", "04:40"), ("04:45", "06:00")]

HEARTBEAT_FILE = "coordinator_heartbeat.json"
HEARTBEAT_STALE_SECS = 15 * 60        # 3 missed ~5-min beats
GROWTH_STALE_SECS = 10 * 60           # no raw-dir growth in 10 min = stalled
WATCHDOG_LOCK_FILE = "pipeline_watchdog.lock"
ALERTS_DIRNAME = "watchdog_alerts"
STATE_FILENAME = "watchdog_state.json"


def _hhmm(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def stage_for_clock(now_wat):
    """Stage the clock says should be running, or None outside the window."""
    mins = now_wat.hour * 60 + now_wat.minute
    for name, (start, end, _g, _d, _o) in STAGES.items():
        if _hhmm(start) <= mins < _hhmm(end):
            return name
    return None


def in_out_of_scope(now_wat):
    mins = now_wat.hour * 60 + now_wat.minute
    for start, end in OUT_OF_SCOPE_WINDOWS:
        if _hhmm(start) <= mins < _hhmm(end):
            return True
    return False


def try_flock_free(path):
    """True if a non-blocking exclusive flock on path SUCCEEDS (nobody holds it).

    Returns None if the lock file does not exist (no signal at all).
    The lock is released immediately; the watchdog never holds a stage lock.
    """
    if not os.path.exists(path):
        return None
    fd = os.open(path, os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return True
    except BlockingIOError:
        return False
    finally:
        os.close(fd)


def dir_growth_stats(path):
    """(file_count, newest_mtime_epoch or None) for a directory tree."""
    if not path or not os.path.isdir(path):
        return 0, None
    count = 0
    newest = None
    for _root, _dirs, files in os.walk(path):
        for f in files:
            count += 1
            try:
                mt = os.path.getmtime(os.path.join(_root, f))
            except OSError:
                continue
            if newest is None or mt > newest:
                newest = mt
    return count, newest


def read_heartbeat(run_dir):
    """(heartbeat_dict or None, age_seconds or None, error or None)."""
    path = os.path.join(run_dir, HEARTBEAT_FILE)
    if not os.path.exists(path):
        return None, None, "missing"
    try:
        with open(path, "r", encoding="utf-8") as fh:
            hb = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, None, f"unreadable: {exc}"
    ts = hb.get("written_at_utc")
    if not ts:
        return hb, None, "no written_at_utc field"
    try:
        written = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return hb, None, f"bad written_at_utc: {ts!r}"
    return hb, time.time() - written.timestamp(), None


def load_state(run_dir):
    path = os.path.join(run_dir, STATE_FILENAME)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _write_bytes_exclusive(path, data):
    """Save bytes through a fresh exclusive temp inode plus replace.

    A fixed temp name can be planted as a hardlink or symlink and
    opened for writing would truncate the outside file. mkstemp makes
    a fresh inode in the target folder so os.replace swaps the target
    name itself, preserves the existing target permission bits when
    present (a symlink target gets 0o644, never the outside file
    mode, and setuid, setgid or sticky bits are never carried
    over), and unlinks the temp on any failure. Bytes, never text,
    so existing content that is not valid UTF-8 survives a rewrite
    byte for byte instead of raising and losing the new content.
    """
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(
        dir=folder, prefix=".%s." % os.path.basename(path),
        suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        if os.path.islink(path) or not os.path.exists(path):
            # A symlink target must not pass the outside file mode to
            # the new file. os.stat follows the link, so guard first.
            mode = 0o644
        else:
            # Permission bits only: S_IMODE also keeps setuid,
            # setgid and sticky, which a planted regular target
            # must not pass to the new file.
            mode = stat.S_IMODE(os.stat(path).st_mode) & 0o777
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        tmp = None
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _write_text_exclusive(path, text):
    """Save text as UTF-8 through the exclusive bytes writer."""
    _write_bytes_exclusive(path, text.encode("utf-8"))


def _write_json_exclusive(path, payload):
    """Save JSON through the exclusive text writer.

    Serialising first means an unserialisable payload raises before
    any temp exists, so the old target stands and nothing is left
    behind.
    """
    _write_text_exclusive(
        path, json.dumps(payload, indent=2, sort_keys=True))


def save_state(run_dir, state):
    path = os.path.join(run_dir, STATE_FILENAME)
    _write_json_exclusive(path, state)


def write_alert(run_dir, alerts_dir, record):
    os.makedirs(alerts_dir, exist_ok=True)
    fname = "alert_{date}_{stage}_{ts}.json".format(
        date=record["run_date"], stage=record["stage"],
        ts=record["detected_at_utc"].replace(":", "").replace("-", ""))
    path = os.path.join(alerts_dir, fname)
    _write_json_exclusive(path, record)
    return path


def append_daily_log(log_path, line):
    """Append one line to the daily log without following a link.

    The normal case appends in place: the target is opened with
    no-follow, so a planted symlink raises instead of receiving the
    line, and content and mode stay as they were. A symlink,
    hardlink or special mode bits fall back to the exclusive
    writer, which swaps the name itself, keeps the outside file,
    and masks setuid, setgid and sticky. A symlink log starts
    fresh with this line, because its old content belongs to the
    outside file. A hardlink log keeps its old content, read as
    bytes before the name is swapped, so non-UTF8 old content
    cannot raise and lose the line. The old content is read
    through a no-follow open whose inode must match the append
    open, so a name swapped between the two opens is refused
    instead of read.
    """
    os.makedirs(os.path.dirname(log_path) or ".", exist_ok=True)
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
    # No-follow refuses a planted symlink. Non-block keeps a
    # planted fifo from hanging the tick before the regular file
    # check below can refuse it.
    flags |= getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(log_path, flags, 0o644)
    except OSError:
        if not os.path.islink(log_path):
            raise
        _write_text_exclusive(log_path, line + "\n")
        return
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise OSError("daily log is not a regular file: %s"
                          % log_path)
        if info.st_nlink > 1 or stat.S_IMODE(info.st_mode) & 0o7000:
            read_flags = os.O_RDONLY
            read_flags |= getattr(os, "O_NOFOLLOW", 0)
            read_flags |= getattr(os, "O_NONBLOCK", 0)
            read_fd = os.open(log_path, read_flags)
            try:
                read_info = os.fstat(read_fd)
                if (read_info.st_dev, read_info.st_ino) != (
                        info.st_dev, info.st_ino):
                    raise OSError(
                        "daily log changed during append: %s"
                        % log_path)
                chunks = []
                while True:
                    chunk = os.read(read_fd, 65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                old = b"".join(chunks)
            finally:
                os.close(read_fd)
            os.close(fd)
            fd = None
            _write_bytes_exclusive(
                log_path, old + (line + "\n").encode("utf-8"))
            return
        data = (line + "\n").encode("utf-8")
        while data:
            data = data[os.write(fd, data):]
    finally:
        if fd is not None:
            os.close(fd)



# --- Q74 semantic board check (line 224, 18 Dec 2026) -----------------
# The dead-stage tick above never proves the board itself is sound.
# This check runs at or before 06:30 WAT (the 06:25 withheld watcher
# cron calls it), reads the shipped bundle and board state, and
# writes one timestamped record in watchdog_alerts/ on OK and alert
# alike. Silence is not an alert, and a late check is recorded late,
# never backdated. The pure semantic rules mirror boardWatchdog in
# app/beta-ops/src/watchdog.mjs: missing, withheld, codeless, blank
# code, stale date or a missing ledger commitment all alert.
RUNBOOK_ROUTE = ("app/qqueue/infra-obs/docs/RUNBOOKS.md "
                 "section board-missing: check fixtures and "
                 "selections, then bundle publish state; manual "
                 "re-run from the engine runbook, record the cause")


def _load_json_or_none(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _parse_iso(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(
            str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _artefact_hashes(run_dir, run_date):
    """Provenance hashes for stage artefacts. Hashes only: codes,
    chat ids and message ids never enter the watchdog record."""
    hashes = {}
    for name in ("codes.json", "checklist.json",
                 "withheld_%s.json" % run_date, "report.html",
                 "suite_result.json", "verdicts.json", "slips.json"):
        path = os.path.join(run_dir, name)
        try:
            h = hashlib.sha256()
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            hashes[name] = h.hexdigest()
        except OSError:
            hashes[name] = None
    return hashes


def semantic_checks_for(run_dir, run_date, delivery_ledger_path=None,
                        now=None):
    """(checks, board_identity) for the shipped board state.

    One record names every failure class together: withheld state,
    codes, final checklist blockers and freshness, suite gate, and
    delivery completeness. A withheld board no longer returns
    early and hides the checklist, suite or delivery state behind
    it (24 Dec 2026: the watcher record named withheld only while
    the final checklist was blocked and the alert itself failed).
    """
    checks = []

    def check(name, ok, detail):
        checks.append({"name": name,
                       "result": "pass" if ok else "fail",
                       "detail": detail})
        return ok

    withheld = _load_json_or_none(os.path.join(
        run_dir, "withheld_%s.json" % run_date))
    is_withheld = isinstance(withheld, dict) and \
        withheld.get("status") == "withheld"
    codes_doc = _load_json_or_none(os.path.join(run_dir, "codes.json"))
    codes = {}
    loadable = []
    if isinstance(codes_doc, dict):
        codes = codes_doc.get("codes") if isinstance(
            codes_doc.get("codes"), dict) else {}
        loadable = [c for c in codes.values()
                    if isinstance(c, str) and c.strip()]
    check("board_present", isinstance(codes_doc, dict),
          "codes.json present" if isinstance(codes_doc, dict)
          else "codes.json missing or unreadable")
    check("board_not_withheld", not is_withheld,
          "withheld_%s.json status withheld" % run_date if is_withheld
          else "no withheld record in force")
    if isinstance(codes_doc, dict):
        check("codes_present", bool(loadable),
              "%d loadable code(s)" % len(loadable))
        check("codes_date_matches",
              str(codes_doc.get("date") or run_date) == run_date,
              "codes.json date %s, run date %s"
              % (codes_doc.get("date"), run_date))

    checklist = _load_json_or_none(os.path.join(
        run_dir, "checklist.json"))
    if not isinstance(checklist, dict):
        check("checklist_not_blocked", False,
              "checklist.json missing or unreadable; final gate "
              "state unproven")
        check("checklist_current", False,
              "checklist.json missing; freshness unproven, stale "
              "proof cannot clear the board")
    else:
        final_gate = checklist.get("final_gate") or {}
        blocked = bool(final_gate.get("blocked"))
        blockers = [str(item.get("id")) for item in
                    checklist.get("items") or []
                    if isinstance(item, dict)
                    and item.get("blocking")
                    and str(item.get("status")).upper() == "FAIL"]
        detail = ("final gate blocked by %s"
                  % (", ".join(blockers[:12]) or "unnamed blockers")
                  if blocked else "final gate not blocked")
        if final_gate.get("final") is not True:
            detail += "; checklist is not a final checklist"
        check("checklist_not_blocked",
              not blocked and final_gate.get("final") is True,
              detail)
        generated = _parse_iso(checklist.get("generated_at_utc")
                               or checklist.get("generated_at"))
        newest_name, newest_at = None, None
        codes_at = _parse_iso(
            codes_doc.get("generated_at_utc")
            if isinstance(codes_doc, dict) else None)
        if codes_at:
            newest_name, newest_at = "codes.json", codes_at
        for name in ("report.html", "codes.json"):
            try:
                mtime = datetime.fromtimestamp(
                    os.path.getmtime(os.path.join(run_dir, name)),
                    tz=timezone.utc)
            except OSError:
                continue
            # File mtimes in synthetic fixtures are write time, not
            # board time; only a report rebuilt after booking is a
            # freshness floor, and only against a stamped checklist.
            if name == "report.html" and generated and (
                    newest_at is None or mtime > newest_at):
                newest_name, newest_at = name, mtime
        if generated is None:
            check("checklist_current", False,
                  "checklist has no generated_at_utc; freshness "
                  "unproven, stale proof cannot clear the board")
        elif newest_at and generated < newest_at:
            check("checklist_current", False,
                  "stale checklist: generated %s before %s at %s; "
                  "re-run the final checklist on the final "
                  "artefacts" % (generated.isoformat(), newest_name,
                                 newest_at.isoformat()))
        else:
            check("checklist_current", True,
                  "checklist generated %s, at or after final "
                  "artefacts" % generated.isoformat())

    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import suite_gate
        try:
            allowed, reasons = suite_gate.evaluate_suite_gate(
                run_dir, now=now, run_date=run_date)
        except TypeError:
            # Exact-head suite binding is prepared separately.
            # Until it merges, the older gate derives the run
            # date from the run folder name.
            allowed, reasons = suite_gate.evaluate_suite_gate(
                run_dir, now=now)
        check("suite_gate", allowed,
              "suite gate open" if allowed else
              "suite gate stops booking: %s"
              % "; ".join(reasons)[:500])
    except Exception as exc:  # watchdog must still write its record
        check("suite_gate", False,
              "suite gate unreadable: %r" % (exc,))

    if delivery_ledger_path and not is_withheld \
            and isinstance(codes_doc, dict) and loadable:
        try:
            import delivery_ledger
            verdict = delivery_ledger.delivery_completeness(
                delivery_ledger_path, run_date,
                board_generated_at=codes_doc.get("generated_at_utc"),
                expected_channel_kinds=("telegram", "whatsapp",
                                        "main"))
            missing = verdict.get("missing") or []
            named = sorted({
                "%s/%s (%s)" % (
                    delivery_ledger.channel_kind(
                        item.get("channel")),
                    item.get("family"), item.get("status"))
                for item in missing if isinstance(item, dict)})
            check("delivery_complete", bool(verdict.get("ok")),
                  "Telegram, WhatsApp, main and Feeling Lucky "
                  "receipts complete" if verdict.get("ok") else
                  "missing delivery receipts: %s"
                  % (", ".join(named) or "unnamed"))
        except Exception as exc:
            check("delivery_complete", False,
                  "delivery completeness unreadable: %r" % (exc,))

    ledger_ok = False
    ledger_path = os.path.join(run_dir, "bundle_ledger.jsonl")
    try:
        with open(ledger_path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if entry.get("kind") == "bundle_commitment" and \
                        entry.get("date") == run_date:
                    ledger_ok = True
    except OSError:
        ledger_ok = False
    check("ledger_commitment_today", ledger_ok,
          "bundle commitment for %s %s"
          % (run_date, "present" if ledger_ok else "missing"))
    if is_withheld:
        identity = "withheld"
    elif not isinstance(codes_doc, dict):
        identity = "missing"
    else:
        identity = "board %s, %d loadable code(s)" % (run_date,
                                                      len(loadable))
    return checks, identity


def _telegram_alert_sender(run_dir, run_date):
    """Alert on the existing Telegram delivery channel."""
    def send(text):
        alert_path = os.path.join(run_dir, "watchdog_alert_text.txt")
        # Exclusive temp plus replace: a planted symlink or
        # hardlink at the alert text name must not let the alert
        # truncate the outside file.
        _write_text_exclusive(alert_path, text)
        here = os.path.dirname(os.path.abspath(__file__))
        proc = subprocess.run(
            [sys.executable, os.path.join(here, "send_telegram.py"),
             "send-text", "--file", alert_path,
             "--run-date", run_date, "--run-dir", run_dir,
             "--artifact", "watchdog_alert"],
            capture_output=True, text=True, timeout=120)
        out = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0:
            raise RuntimeError("send_telegram exit %d: %s"
                               % (proc.returncode, out[-500:]))
        match = re.search(r"message[_ ]id[:= ]+(\d+)", out,
                          re.IGNORECASE)
        return match.group(1) if match else out.strip()[-120:]
    return send


DEFAULT_DELIVERY_LEDGER = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/hidden_files/"
    "delivery_ledger.json")


def _ledger_state(delivery_ledger_path, run_date):
    """Delivery ledger counts for the day. Counts only: chat ids,
    message ids and codes never enter the watchdog record."""
    if not delivery_ledger_path:
        return {"present": False, "entries_today": 0, "by_status": {},
                "reason": "delivery ledger path not wired in this call"}
    doc = _load_json_or_none(delivery_ledger_path)
    entries = doc.get("entries") if isinstance(doc, dict) else None
    if not isinstance(entries, dict):
        return {"present": False, "entries_today": 0, "by_status": {},
                "reason": "delivery ledger missing or unreadable"}
    by_status = {}
    for entry in entries.values():
        if isinstance(entry, dict) and entry.get("run_date") == run_date:
            status = str(entry.get("status") or "UNKNOWN")
            by_status[status] = by_status.get(status, 0) + 1
    return {"present": True,
            "entries_today": sum(by_status.values()),
            "by_status": by_status,
            "reason": "delivery ledger read, counts only"}


def _default_health_runner(run_dir, run_date):
    """Run the pipeline health check, return (exit_code, reason).

    The 06:05 health job failed on 19 Dec 2026 with no reason on
    record. The watchdog summary now carries the result and the
    reason lines, so a failed check is never unexplained silence.
    """
    def run():
        here = os.path.dirname(os.path.abspath(__file__))
        proc = subprocess.run(
            [sys.executable, os.path.join(here, "pipeline_health.py"),
             "check", "--runs-root",
             os.path.dirname(os.path.abspath(run_dir)),
             "--date", run_date],
            capture_output=True, text=True, timeout=120)
        out = ((proc.stdout or "") + (proc.stderr or "")).strip()
        lines = [ln for ln in out.splitlines() if ln.strip()]
        reason = "; ".join(lines[-3:])[:500] or "no health output"
        return proc.returncode, reason
    return run


def _health_state(health_runner):
    if health_runner is None:
        return {"result": "not_run", "exit_code": None,
                "reason": "health check not wired in this call"}
    try:
        exit_code, reason = health_runner()
    except Exception as exc:
        return {"result": "fail", "exit_code": None,
                "reason": "health check error: %r" % (exc,)}
    return {"result": "pass" if exit_code == 0 else "fail",
            "exit_code": exit_code, "reason": str(reason)[:500]}


def _write_json_atomic(path, record):
    _write_json_exclusive(path, record)



def _prior_alert_sent(alerts_dir, run_date):
    """First same-day record that already sent the alert, or None.

    Dedupe guard: the 06:25 watcher and a manual re-run must never
    send the same day alert twice. A prior send failure does not
    dedupe, so a re-run after a failed send still alerts.
    """
    if not os.path.isdir(alerts_dir):
        return None
    for name in sorted(os.listdir(alerts_dir)):
        if not (name.startswith("alert_%s_" % run_date)
                or name.startswith("semantic_%s_" % run_date)):
            continue
        doc = _load_json_or_none(os.path.join(alerts_dir, name))
        sent = doc.get("alert_sent") if isinstance(doc, dict) else None
        if isinstance(sent, dict) and sent.get("message_id"):
            return {"record": name,
                    "message_id": str(sent["message_id"])}
    return None


def semantic_check(run_dir, run_date, now_wat, alert_sender=None,
                   alerts_dir=None, delivery_ledger_path=None,
                   health_runner=None):
    """Run the Q74 check, write the summary, alert on failure.

    Returns (record, record_path). Every run writes a dated result
    summary in watchdog_alerts/ (summary_<date>_<time>.json, plus the
    semantic_<date>_<time>.json record kept for existing readers).
    An alert artifact (alert_<date>_<time>.json) is written only on
    semantic failure, and the existing Telegram sender is the only
    send path. The summary carries the semantic state: board
    shipped, withheld or missing, delivery ledger counts, and the
    pipeline health result with its reason.
    """
    checks, identity = semantic_checks_for(
        run_dir, run_date,
        delivery_ledger_path=delivery_ledger_path, now=now_wat)
    health = _health_state(health_runner)
    if health["result"] == "fail":
        checks.append({"name": "pipeline_health", "result": "fail",
                       "detail": health["reason"]})
    elif health["result"] == "pass":
        checks.append({"name": "pipeline_health", "result": "pass",
                       "detail": health["reason"]})
    failed = [c for c in checks if c["result"] == "fail"]
    board = ("withheld" if identity == "withheld"
             else "missing" if identity == "missing" else "shipped")
    deadline = now_wat.replace(hour=6, minute=30, second=0,
                               microsecond=0)
    record = {
        "watchdog": "pipeline_watchdog.py semantic board check (Q74)",
        "run_date": run_date,
        "checked_at_wat": now_wat.strftime("%Y-%m-%d %H:%M:%S WAT"),
        "deadline_wat": "%s 06:30 WAT" % run_date,
        "late": now_wat > deadline,
        "status": "alert" if failed else "ok",
        "semantic_checks": checks,
        "board_identity": identity,
        "semantic_state": {
            "board": board,
            "ledger": _ledger_state(delivery_ledger_path, run_date),
            "health": health,
            "artefact_sha256": _artefact_hashes(run_dir, run_date),
        },
        "runbook_route": RUNBOOK_ROUTE,
    }
    alerts_dir = alerts_dir or os.path.join(run_dir, ALERTS_DIRNAME)
    prior = _prior_alert_sent(alerts_dir, run_date) if failed else None
    if failed and prior:
        record["alert_deduped"] = {
            "channel": "telegram",
            "prior_record": prior["record"],
            "message_id": prior["message_id"],
            "reason": "same-day watchdog alert already sent; "
                      "re-run writes a summary, never a second alert"}
    elif failed:
        sender = alert_sender or _telegram_alert_sender(
            run_dir, run_date)
        text = ("GOAT board watchdog alert %s Nigerian time: "
                "%s. Failed: %s. Runbook: %s"
                % (record["checked_at_wat"], identity,
                   "; ".join("%s (%s)" % (c["name"], c["detail"])
                             for c in failed),
                   RUNBOOK_ROUTE))
        # Lane 119: the alert is channel text, so recorded
        # detail cleans and scans whole at this producer. A
        # wording failure falls back to a generic alert, so
        # the failure is never silenced by its own wording.
        try:
            text = reader_wording.clean_and_scan_channel(
                text, "telegram")
        except reader_wording.ReaderWordingError:
            text = reader_wording.clean_and_scan_channel(
                "GOAT board watchdog alert. One or more board "
                "checks failed and the recorded detail could "
                "not be printed in full words. Runbook: %s"
                % RUNBOOK_ROUTE, "telegram")
        try:
            message_id = sender(text)
            record["alert_sent"] = {"channel": "telegram",
                                    "message_id": str(message_id)}
        except Exception as exc:
            record["alert_send_failed"] = {
                "channel": "telegram", "error": repr(exc)}
    os.makedirs(alerts_dir, exist_ok=True)
    stamp = now_wat.strftime("%H%M%S")
    path = os.path.join(alerts_dir,
                        "semantic_%s_%s.json" % (run_date, stamp))
    record["summary_path"] = os.path.join(
        alerts_dir, "summary_%s_%s.json" % (run_date, stamp))
    record["alert_path"] = (
        os.path.join(alerts_dir, "alert_%s_%s.json" % (run_date, stamp))
        if failed else None)
    _write_json_atomic(path, record)
    _write_json_atomic(record["summary_path"], record)
    if failed:
        _write_json_atomic(record["alert_path"], record)
    return record, path


def main(argv=None):
    ap = argparse.ArgumentParser(description="GOAT AI pipeline watchdog (alert-only)")
    ap.add_argument("--run-dir", required=True, help="run folder, e.g. ~/workspace/daily-runs/2026-12-06")
    ap.add_argument("--date", default=None, help="run date YYYY-MM-DD (default: today in WAT)")
    ap.add_argument("--alerts-dir", default=None, help="alert records dir (default: <run-dir>/watchdog_alerts)")
    ap.add_argument("--daily-log", default=None, help="daily log file (default: ~/memory/<date>.md)")
    ap.add_argument("--now", default=None, help="override now, ISO 8601 with offset (testing only)")
    ap.add_argument("--delivery-ledger", default=DEFAULT_DELIVERY_LEDGER,
                    help="delivery ledger for summary counts (semantic)")
    ap.add_argument("--no-health", action="store_true",
                    help="skip the pipeline health check in the summary")
    ap.add_argument("--semantic", action="store_true",
                    help="Q74 semantic board check: write the 06:30 WAT "
                         "record in watchdog_alerts/ and alert on failure")
    args = ap.parse_args(argv)

    run_dir = os.path.expanduser(args.run_dir)
    if not os.path.isdir(run_dir) and not args.semantic:
        print(f"watchdog: run dir not found: {run_dir}", file=sys.stderr)
        return 1
    if args.semantic:
        # A missing run folder is a missing board: the record and
        # the alert are the point, so create the folder to hold them.
        os.makedirs(run_dir, exist_ok=True)

    now = (datetime.fromisoformat(args.now) if args.now
           else datetime.now(WAT))
    if now.tzinfo is None:
        now = now.replace(tzinfo=WAT)
    now_wat = now.astimezone(WAT)
    run_date = args.date or now_wat.strftime("%Y-%m-%d")
    now_utc = now.astimezone(timezone.utc)
    alerts_dir = args.alerts_dir or os.path.join(run_dir, ALERTS_DIRNAME)
    daily_log = args.daily_log or os.path.expanduser(
        f"~/memory/{run_date}.md")

    # --- single-instance guard (same pattern as the backfill watchdog) ---
    lock_path = os.path.join(run_dir, WATCHDOG_LOCK_FILE)
    lock_fd = os.open(lock_path, os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("watchdog: another tick is already running; exiting quietly")
        os.close(lock_fd)
        return 0

    try:
        if args.semantic:
            record, path = semantic_check(
                run_dir, run_date, now_wat, alerts_dir=alerts_dir,
                delivery_ledger_path=args.delivery_ledger,
                health_runner=None if args.no_health else
                _default_health_runner(run_dir, run_date))
            print("watchdog semantic [%s]: %s, summary %s"
                  % (record["checked_at_wat"], record["status"],
                     record["summary_path"]))
            return 0
        return tick(run_dir, run_date, now_wat, now_utc, alerts_dir, daily_log)
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)


def tick(run_dir, run_date, now_wat, now_utc, alerts_dir, daily_log):
    stamp = now_wat.strftime("%H:%M")

    # Outside the pipeline window (before 01:00 / after 06:00): nothing to watch.
    if stage_for_clock(now_wat) is None and not in_out_of_scope(now_wat):
        print(f"watchdog [{stamp} WAT]: outside pipeline window (01:00-06:00); no action")
        return 0
    if in_out_of_scope(now_wat):
        print(f"watchdog [{stamp} WAT]: booking/report window — out of scope by design; no action")
        return 0

    stage = stage_for_clock(now_wat)
    start, _end, grace, growth_dir, final_output = STAGES[stage]
    stage_start = now_wat.replace(hour=int(start.split(":")[0]),
                                  minute=int(start.split(":")[1]),
                                  second=0, microsecond=0)
    mins_into_stage = (now_wat - stage_start).total_seconds() / 60.0

    # --- signal 1: coordinator heartbeat ---
    hb, hb_age, hb_err = read_heartbeat(run_dir)
    coordinator_alive = hb_age is not None and hb_age <= HEARTBEAT_STALE_SECS

    # The heartbeat names the stage the coordinator thinks it is running.
    # If it disagrees with the clock, trust the heartbeat's stage when the
    # clock is within grace of either window; otherwise trust the clock.
    hb_stage = (hb or {}).get("current_stage")
    if hb_stage in STAGES and hb_stage != stage:
        alt_start = STAGES[hb_stage][0]
        alt_mins = (now_wat - now_wat.replace(
            hour=int(alt_start.split(":")[0]),
            minute=int(alt_start.split(":")[1]),
            second=0, microsecond=0)).total_seconds() / 60.0
        if -grace <= alt_mins < 120:
            stage = hb_stage
            start, _end, grace, growth_dir, final_output = STAGES[stage]
            stage_start = now_wat.replace(hour=int(start.split(":")[0]),
                                          minute=int(start.split(":")[1]),
                                          second=0, microsecond=0)
            mins_into_stage = alt_mins

    # --- signal 2: stage flock (held = stage process alive) ---
    lock_free = try_flock_free(os.path.join(run_dir, f"stage_{stage}.lock"))

    # --- signal 3: output growth / freshness ---
    growth_path = os.path.join(run_dir, growth_dir) if growth_dir else None
    gcount, gnewest = dir_growth_stats(growth_path)
    growth_age = (time.time() - gnewest) if gnewest else None
    growth_fresh = growth_age is not None and growth_age <= GROWTH_STALE_SECS
    final_name = (final_output or "").format(date=run_date)
    final_path = os.path.join(run_dir, final_name) if final_name else None
    final_exists = bool(final_path and os.path.exists(final_path))

    evidence = {
        "stage": stage,
        "clock_stage": stage_for_clock(now_wat),
        "heartbeat_stage": hb_stage,
        "minutes_into_stage": round(mins_into_stage, 1),
        "heartbeat": ("fresh" if coordinator_alive else
                      ("stale" if hb_age is not None else hb_err)),
        "heartbeat_age_secs": (round(hb_age) if hb_age is not None else None),
        "stage_lock": ("free" if lock_free is True else
                       ("held" if lock_free is False else "no lock file")),
        "growth_dir": growth_dir,
        "growth_file_count": gcount,
        "growth_age_secs": (round(growth_age) if growth_age is not None else None),
        "growth_fresh": growth_fresh,
        "final_output": final_name,
        "final_output_exists": final_exists,
    }

    # --- decision ladder (fail-closed) ---
    # 1. Coordinator alive -> it owns the stage (it restarted stages after
    #    the 04:47 VM restart on 6 Dec). Do nothing, whatever the stage looks
    #    like from outside.
    if coordinator_alive:
        print(f"watchdog [{stamp} WAT]: stage {stage} — coordinator alive "
              f"(heartbeat {round(hb_age)}s old); no action")
        return 0

    # 2. Inside the grace period -> a long stage legitimately shows no
    #    output yet. Do nothing.
    if mins_into_stage < grace:
        print(f"watchdog [{stamp} WAT]: stage {stage} — {mins_into_stage:.0f} min in, "
              f"inside {grace}-min grace; no action")
        return 0

    # 3. No signals at all (no heartbeat file AND no stage lock file):
    #    the contract has not landed for this run. Cannot judge -> do nothing.
    if hb is None and hb_err == "missing" and lock_free is None:
        print(f"watchdog [{stamp} WAT]: stage {stage} — no heartbeat and no "
              f"stage lock file; contract signals absent, cannot judge; no action")
        return 0

    # 4. Stage lock held -> the stage process is alive, even if the
    #    coordinator heartbeat is stale (e.g. coordinator busy mid-stage).
    if lock_free is False:
        print(f"watchdog [{stamp} WAT]: stage {stage} — stage lock held "
              f"(process alive); heartbeat stale but stage running; no action")
        return 0

    # 5. Growth fresh -> the stage is producing output; not dead.
    if growth_fresh:
        print(f"watchdog [{stamp} WAT]: stage {stage} — raw output growing "
              f"(newest {round(growth_age)}s ago); no action")
        return 0

    # 5b. Final output already written during this stage's window -> the
    #     stage finished; nothing to alert on.
    if final_exists:
        final_mtime = os.path.getmtime(final_path)
        if final_mtime >= stage_start.timestamp():
            print(f"watchdog [{stamp} WAT]: stage {stage} — final output "
                  f"{final_name} already written; no action")
            return 0

    # 6. All death signals agree: heartbeat stale/missing, stage lock free,
    #    no fresh output, past grace. ALERT (and only alert).
    last_seen = None
    if gnewest:
        last_seen = datetime.fromtimestamp(gnewest, tz=timezone.utc).isoformat()
    elif hb_age is not None and hb:
        last_seen = hb.get("written_at_utc")

    state = load_state(run_dir)
    already_alerted = stage in state and state[stage].get("run_date") == run_date
    if already_alerted:
        print(f"watchdog [{stamp} WAT]: stage {stage} — still dead "
              f"(alerted {state[stage]['alerted_at_wat']}); no repeat alert")
        return 0

    record = {
        "watchdog": "pipeline_watchdog.py (alert-only)",
        "run_date": run_date,
        "stage": stage,
        "detected_at_wat": now_wat.isoformat(),
        "detected_at_utc": now_utc.isoformat(),
        "last_seen_utc": last_seen,
        "evidence": evidence,
        "action_taken": "none — alert-only watchdog; no restart, no booking, no file edits",
        "recommended_action": (
            "Coordinator (or on-call agent): check the run log, restart "
            f"{stage} from cache under its stage flock, verify the stage "
            "lock is held and raw output is growing again."),
    }
    alert_path = write_alert(run_dir, alerts_dir, record)
    state[stage] = {"run_date": run_date,
                    "alerted_at_wat": now_wat.isoformat(),
                    "alert_file": alert_path}
    save_state(run_dir, state)
    append_daily_log(
        daily_log,
        f"- {stamp} WAT — PIPELINE WATCHDOG ALERT: stage '{stage}' looks dead "
        f"(heartbeat {evidence['heartbeat']}, stage lock "
        f"{evidence['stage_lock']}, last output "
        f"{round(growth_age) if growth_age is not None else 'never'}s ago). "
        f"Alert record: {alert_path}. No restart taken (alert-only).")
    print(f"watchdog [{stamp} WAT]: ALERT stage {stage} dead — record {alert_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
