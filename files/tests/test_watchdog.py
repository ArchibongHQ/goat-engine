#!/usr/bin/env python3
"""Test for pipeline_watchdog.py (amended plan §G, alert-only).

Case (a): flock-held stage lock + live coordinator heartbeat -> zero action
          (stdout "coordinator alive", no alert record, no daily-log line).
Case (b): killed stage + dead coordinator (stale heartbeat) -> alert record
          written with stage + evidence, one daily-log line; a second tick
          writes NO repeat alert.
Case (c): watchdog's own lock already held -> tick exits quietly, no alert.
Case (d): no signals at all (no heartbeat, no stage lock) -> fail-closed,
          no alert ("cannot judge").

Everything runs inside tests/test-fixture/ — never a live run folder.
Run: python3 test_watchdog.py   (exit 0 = all cases PASS)
"""

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
WD = os.path.join(os.path.dirname(HERE), "pipeline_watchdog.py")
HB = os.path.join(os.path.dirname(HERE), "write_heartbeat.py")
FIX = os.path.join(HERE, "test-fixture")
RUN = os.path.join(FIX, "run-2026-12-06")
LOG = os.path.join(FIX, "daily-log.md")
RESULTS = []

WAT = timezone(timedelta(hours=1))


def run_wd(now_iso, extra=None):
    cmd = [sys.executable, WD, "--run-dir", RUN, "--date", "2026-12-06",
           "--daily-log", LOG, "--now", now_iso] + (extra or [])
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60)


def alert_files():
    d = os.path.join(RUN, "watchdog_alerts")
    return sorted(os.listdir(d)) if os.path.isdir(d) else []


def log_lines():
    if not os.path.exists(LOG):
        return []
    with open(LOG, encoding="utf-8") as fh:
        return fh.read().splitlines()


def check(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")


def fresh_fixture():
    shutil.rmtree(FIX, ignore_errors=True)
    os.makedirs(os.path.join(RUN, "raw", "gismo"), exist_ok=True)
    # one gismo cache file, mtime = now (fresh growth)
    p = os.path.join(RUN, "raw", "gismo", "match_statistics_123.json")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("{}")


def write_stale_heartbeat_and_growth(age_secs=3600):
    """Heartbeat last written age_secs ago; gismo files backdated the same."""
    stale = datetime.now(timezone.utc) - timedelta(seconds=age_secs)
    hb = {
        "schema_version": 1, "run_date": "2026-12-06",
        "coordinator": "daily-oracle-pipeline 01:00 run",
        "written_at_utc": stale.isoformat(),
        "written_at_wat": stale.astimezone(WAT).isoformat(),
        "current_stage": "enrich",
        "stage_started_at_utc": (stale - timedelta(minutes=30)).isoformat(),
        "stage_lock": os.path.join(RUN, "stage_enrich.lock"),
        "last_progress_at_utc": stale.isoformat(),
        "last_progress_note": "timelines 1200/9019",
    }
    with open(os.path.join(RUN, "coordinator_heartbeat.json"), "w", encoding="utf-8") as fh:
        json.dump(hb, fh, indent=2)
    old = time.time() - age_secs
    for root, _d, files in os.walk(os.path.join(RUN, "raw")):
        for f in files:
            os.utime(os.path.join(root, f), (old, old))


def main():
    # ---- Case (a): live coordinator + held stage lock -> zero action ----
    fresh_fixture()
    r = subprocess.run([sys.executable, HB, "--run-dir", RUN, "--stage", "enrich",
                        "--note", "timelines 1200/9019"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    # Hold the stage lock in a background Python process that owns the flock
    # directly (no child inherits the fd, so terminate() releases the lock —
    # unlike `flock … sleep`, whose sleep child keeps holding it).
    holder = subprocess.Popen(
        [sys.executable, "-c",
         "import fcntl, time; fd = open(%r, 'w'); "
         "fcntl.flock(fd, fcntl.LOCK_EX); time.sleep(120)"
         % os.path.join(RUN, "stage_enrich.lock")])
    time.sleep(0.5)
    r = run_wd("2026-12-06T02:30:00+01:00")  # enrich window, 30 min in (past 20-min grace)
    holder.terminate()
    holder.wait()
    check("a: exit 0", r.returncode == 0, f"rc={r.returncode} {r.stderr.strip()}")
    check("a: coordinator alive, no action", "coordinator alive" in r.stdout, r.stdout.strip())
    check("a: no alert record", alert_files() == [], str(alert_files()))
    check("a: no daily-log line", log_lines() == [], str(log_lines()))

    # ---- Case (b): killed stage + dead coordinator -> alert ----
    # (lock holder is dead; heartbeat + growth now 60 min stale)
    write_stale_heartbeat_and_growth(3600)
    r = run_wd("2026-12-06T02:40:00+01:00")
    check("b: exit 0", r.returncode == 0, f"rc={r.returncode} {r.stderr.strip()}")
    check("b: ALERT printed", "ALERT" in r.stdout and "enrich" in r.stdout, r.stdout.strip())
    files = alert_files()
    check("b: exactly one alert record", len(files) == 1, str(files))
    rec = {}
    if files:
        with open(os.path.join(RUN, "watchdog_alerts", files[0]), encoding="utf-8") as fh:
            rec = json.load(fh)
    check("b: record names stage enrich", rec.get("stage") == "enrich", json.dumps(rec.get("stage")))
    ev = rec.get("evidence", {})
    check("b: evidence has heartbeat stale + lock free",
          ev.get("heartbeat") == "stale" and ev.get("stage_lock") == "free",
          json.dumps(ev))
    check("b: action_taken is none (alert-only)",
          rec.get("action_taken", "").startswith("none"), rec.get("action_taken", ""))
    lines = [ln for ln in log_lines() if "WATCHDOG ALERT" in ln]
    check("b: one daily-log alert line", len(lines) == 1, str(lines))
    # second tick: no repeat alert
    r2 = run_wd("2026-12-06T02:45:00+01:00")
    check("b2: second tick writes no repeat alert",
          alert_files() == files and "still dead" in r2.stdout, r2.stdout.strip())

    # ---- Case (c): watchdog's own lock held -> quiet exit ----
    import fcntl
    fd = os.open(os.path.join(RUN, "pipeline_watchdog.lock"), os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    r = run_wd("2026-12-06T02:50:00+01:00")
    fcntl.flock(fd, fcntl.LOCK_UN)
    os.close(fd)
    check("c: exit 0 while locked", r.returncode == 0, f"rc={r.returncode}")
    check("c: quiet, no new alert", "already running" in r.stdout and len(alert_files()) == 1,
          r.stdout.strip())

    # ---- Case (d): no signals at all -> fail-closed, no alert ----
    fresh_fixture()  # no heartbeat, no stage lock
    r = run_wd("2026-12-06T02:30:00+01:00")
    check("d: exit 0", r.returncode == 0, f"rc={r.returncode} {r.stderr.strip()}")
    check("d: cannot judge, no action", "cannot judge" in r.stdout, r.stdout.strip())
    check("d: no alert record", alert_files() == [], str(alert_files()))

    failed = [n for n, ok, _ in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} cases PASS")
    print("Detection bound: worst case 50 min for enrich (30-min tick + 20-min "
          "grace), 40 min for other stages (30-min tick + 10-min grace); "
          "heartbeat staleness (15 min) is already satisfied by then.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
