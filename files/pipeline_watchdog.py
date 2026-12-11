#!/usr/bin/env python3
"""G.O.A.T. pipeline watchdog — ALERT-ONLY (observe and log, never restart).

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
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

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


def save_state(run_dir, state):
    path = os.path.join(run_dir, STATE_FILENAME)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, sort_keys=True)
    os.replace(tmp, path)


def write_alert(run_dir, alerts_dir, record):
    os.makedirs(alerts_dir, exist_ok=True)
    fname = "alert_{date}_{stage}_{ts}.json".format(
        date=record["run_date"], stage=record["stage"],
        ts=record["detected_at_utc"].replace(":", "").replace("-", ""))
    path = os.path.join(alerts_dir, fname)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2, sort_keys=True)
    os.replace(tmp, path)
    return path


def append_daily_log(log_path, line):
    os.makedirs(os.path.dirname(log_path) or ".", exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description="G.O.A.T. pipeline watchdog (alert-only)")
    ap.add_argument("--run-dir", required=True, help="run folder, e.g. ~/workspace/daily-runs/2026-12-06")
    ap.add_argument("--date", default=None, help="run date YYYY-MM-DD (default: today in WAT)")
    ap.add_argument("--alerts-dir", default=None, help="alert records dir (default: <run-dir>/watchdog_alerts)")
    ap.add_argument("--daily-log", default=None, help="daily log file (default: ~/memory/<date>.md)")
    ap.add_argument("--now", default=None, help="override now, ISO 8601 with offset (testing only)")
    args = ap.parse_args(argv)

    run_dir = os.path.expanduser(args.run_dir)
    if not os.path.isdir(run_dir):
        print(f"watchdog: run dir not found: {run_dir}", file=sys.stderr)
        return 1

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
