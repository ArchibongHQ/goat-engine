"""Merge the night-before early pass into the main run.

The 22:00 early pass sweeps the 00:00-06:00 WAT window and writes
``early_events.json`` (plus the per-fixture odds cache
``raw/early_odds_<match_no>.json``) into the run folder. The main
01:00 sweep uses the same 24-hour listing, but a fixture the listing
drops -- or returns too late -- is silently missing from
``fixtures.json`` and from everything downstream (7 Dec 2026: 9 of
the 11 early fixtures were missing, 98 instead of 107; fixed by hand
that morning). This module is the live fix for that gap:

- :func:`readd_early_fixtures` -- called by sweep.py after the live
  sweep: every early event not already in the kept list is re-added
  in the fixtures.json shape, with the SRL guard and the day-window
  check applied exactly as the live sweep applies them.
- :func:`run_date_windows` -- the day window (previous day 23:00 UTC
  to run day 22:59:59 UTC) and the early window (previous day 23:00
  UTC to run day 05:00 UTC) derived from a run date, so no script in
  this fix carries a hardcoded calendar date.

Import-safe: no module-level I/O, no network. The story-verdicts
half of the merge lives in story_selector.py
(:func:`story_selector.merge_early_story_verdicts`), which already
owns the summary/benchmark writers; merge_main.py is verdicts-only
and is deliberately NOT the place for either half.
"""

import json
import os
import re
import stat
import tempfile
from datetime import datetime, timedelta, timezone

WAT = timezone(timedelta(hours=1))
UTC = timezone.utc

EVENT_ID_RE = re.compile(r"^sr:match:\d+$")

# Fixtures the early pass owns: kickoff 00:00-06:00 WAT on the run date.
EARLY_WINDOW_START_HOUR_WAT = 0
EARLY_WINDOW_END_HOUR_WAT = 6


def parse_run_date(value):
    """Validate a ``YYYY-MM-DD`` run date; returns a date object.

    Raises ValueError on anything else -- a bad date must fail loudly
    here, never silently sweep the wrong day.
    """
    if not isinstance(value, str):
        raise ValueError("run date must be a YYYY-MM-DD string, got %r"
                         % (value,))
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError("run date must be YYYY-MM-DD, got %r" % (value,))
    if parsed.isoformat() != value:
        raise ValueError("run date must be YYYY-MM-DD, got %r" % (value,))
    return parsed


def run_date_windows(run_date):
    """Day + early windows for a run date, as ms-epoch bounds.

    The WAT day runs previous-day 23:00 UTC to run-day 22:59:59 UTC;
    the early window is the first six WAT hours of that day
    (previous-day 23:00 UTC to run-day 04:59:59 UTC -- the same
    bound early_acquire.py filters on). Returns
    ``{"win_start_ms", "win_end_ms", "early_start_ms",
    "early_end_ms"}``.
    """
    day = parse_run_date(run_date)
    prev = day - timedelta(days=1)
    start = datetime(prev.year, prev.month, prev.day, 23, 0, 0,
                     tzinfo=UTC)
    day_end = datetime(day.year, day.month, day.day, 22, 59, 59,
                       tzinfo=UTC)
    early_end = datetime(day.year, day.month, day.day, 4, 59, 59,
                         tzinfo=UTC)
    to_ms = lambda dt: int(dt.timestamp() * 1000)
    return {"win_start_ms": to_ms(start), "win_end_ms": to_ms(day_end),
            "early_start_ms": to_ms(start),
            "early_end_ms": to_ms(early_end)}


def is_srl_record(league, home, away):
    """The SRL guard, shared with sweep.py / acquire.py: a fixture is
    simulated if its league contains "SRL" or either team name ends
    in "Srl"."""
    return ("srl" in (league or "").lower()
            or (home or "").strip().lower().endswith(" srl")
            or (away or "").strip().lower().endswith(" srl"))


def _parse_kickoff_wat(value):
    """Parse an early_events ``kickoff_wat`` string
    ("YYYY-MM-DD HH:MM:SS+01:00") to an aware datetime, or None."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=WAT)
    return parsed


def readd_early_fixtures(kept, work_dir, run_date):
    """Re-add early-pass fixtures missing from the live sweep.

    ``kept`` is the sweep's kept list (fixtures.json shape, mutated
    in place and returned); ``work_dir`` is the run folder holding
    ``early_events.json`` and ``raw/early_odds_<match_no>.json``;
    ``run_date`` is the WAT date (``YYYY-MM-DD``).

    Each early record is mapped to the fixtures.json shape
    (``kickoff_wat`` -> ``ko``, ``marketCount_listing`` -> ``markets``)
    and flagged ``early_pass_window=True``. ``early_pass_done`` is
    True exactly when the early odds cache file exists for that
    fixture: the early pass already fetched its odds, so acquire.py
    reuses the cache instead of re-fetching live (acquire.py:373).
    When the cache is missing the flag is False, so acquire.py
    live-fetches -- a missing cache must never strand a fixture
    with no odds. A record already in ``kept`` (same eventId) is
    counted as already-present and never duplicated; SRL, bad-id,
    missing-identity and out-of-window records are dropped with the
    same counters the live sweep uses.

    A missing ``early_events.json`` is a clean no-op (the early pass
    may not have run, or there were no early fixtures). An
    unreadable one is reported in the returned report and the kept
    list is left unchanged -- the sweep must not die at 01:05 over
    the merge; the shortfall is loud in the sweep log and caught
    downstream by the checklist's fixture-count item.

    Returns ``(kept, report)`` where report carries the counts.
    """
    report = {"early_events_found": False, "n_early_total": 0,
              "n_early_readded": 0, "n_early_already_present": 0,
              "n_early_done_true": 0, "n_early_done_false": 0,
              "dropped": {"kickoff_outside_window": 0,
                          "missing_identity": 0, "srl_simulated": 0,
                          "duplicate_eventId": 0, "bad_event_id": 0},
              "error": None}
    early_path = os.path.join(work_dir, "early_events.json")
    if not os.path.exists(early_path):
        return kept, report
    try:
        with open(early_path, encoding="utf-8") as f:
            early_events = json.load(f)
    except (OSError, ValueError) as exc:
        report["error"] = ("early_events.json unreadable (%s: %s) -- "
                           "no fixtures re-added"
                           % (type(exc).__name__, exc))
        return kept, report
    if not isinstance(early_events, list):
        report["error"] = ("early_events.json is not a list -- "
                           "no fixtures re-added")
        return kept, report
    report["early_events_found"] = True
    report["n_early_total"] = len(early_events)
    windows = run_date_windows(run_date)
    seen = {r.get("eventId") for r in kept}
    early_seen = set()
    raw_dir = os.path.join(work_dir, "raw")
    for rec in early_events:
        if not isinstance(rec, dict):
            report["dropped"]["missing_identity"] += 1
            continue
        eid = rec.get("eventId")
        if not eid:
            report["dropped"]["missing_identity"] += 1
            continue
        if eid in early_seen:
            report["dropped"]["duplicate_eventId"] += 1
            continue
        early_seen.add(eid)
        if eid in seen:
            # Already swept live: still stamp the early-pass flags, or
            # preflight/acquire treat a completed early fixture as
            # never done and live-fetch it after kickoff (F-256).
            report["n_early_already_present"] += 1
            mno = eid.split(":")[-1] if isinstance(eid, str) else ""
            done = os.path.exists(
                os.path.join(raw_dir, "early_odds_%s.json" % mno))
            for entry in kept:
                if entry.get("eventId") == eid:
                    entry["early_pass_window"] = True
                    entry["early_pass_done"] = bool(done)
                    break
            report["n_early_done_true" if done
                   else "n_early_done_false"] += 1
            continue
        seen.add(eid)
        home, away = rec.get("home"), rec.get("away")
        league = rec.get("league")
        if not home or not away or not isinstance(eid, str):
            report["dropped"]["missing_identity"] += 1
            continue
        if not EVENT_ID_RE.match(eid):
            report["dropped"]["bad_event_id"] += 1
            continue
        if is_srl_record(league, home, away):
            report["dropped"]["srl_simulated"] += 1
            continue
        ko = _parse_kickoff_wat(rec.get("kickoff_wat"))
        if ko is None:
            report["dropped"]["missing_identity"] += 1
            continue
        ko_ms = int(ko.timestamp() * 1000)
        # The early pass owns 00:00-06:00 WAT only; a record outside
        # that in early_events.json is stale or corrupt, never a
        # fixture this merge should inject into the main board.
        if not (windows["early_start_ms"] <= ko_ms
                <= windows["early_end_ms"]):
            report["dropped"]["kickoff_outside_window"] += 1
            continue
        ko_wat = ko.astimezone(WAT).strftime("%Y-%m-%d %H:%M:%S+01:00")
        mno = eid.split(":")[-1]
        cache_exists = os.path.exists(
            os.path.join(raw_dir, "early_odds_%s.json" % mno))
        done = bool(cache_exists)
        kept.append({"ko": ko_wat, "league": league, "home": home,
                     "away": away, "eventId": eid,
                     "markets": rec.get("marketCount_listing"),
                     "early_pass_window": True,
                     "early_pass_done": done})
        report["n_early_readded"] += 1
        if done:
            report["n_early_done_true"] += 1
        else:
            report["n_early_done_false"] += 1
    return kept, report


def _write_fixtures_atomic(path, fixtures):
    """Write fixtures as JSON to path through an exclusive temp inode.

    Inputs: target path and the fixtures list to store.
    Outputs: none. Failure behaviour: the temp is an exclusive
    mkstemp inode in the target folder, so a planted link at the
    old fixed temp name or at the target is never written through.
    Existing permission bits are preserved with special bits
    masked, a new file gets 0o644, and a failed write removes
    only its own temp, keeps the old target, and re-raises. No
    folder is created. Bytes stay json.dumps ensure_ascii False,
    indent 1, utf-8, no trailing newline, as before.
    """
    data = json.dumps(fixtures, ensure_ascii=False,
                      indent=1).encode("utf-8")
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".merge-early-pass-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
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


def stamp_fixtures_early_flags(work_dir):
    """Stamp early_pass flags onto an existing fixtures.json.

    The prep sweep can write fixtures.json before the early pass runs
    (17 Dec 2026: prep sweep 22:02 WAT, early_events 22:08 WAT), so
    every early fixture kept early_pass_done=False and the main
    preflight failed until a manual re-sweep. The producer fixes it:
    early_acquire calls this after writing early_events.json. A flag
    is set True exactly when the early odds cache exists, the same
    rule readd_early_fixtures applies; no cache leaves False so
    acquire live-fetches. Missing fixtures/early_events is a no-op
    (returns 0); corrupt input raises, never silently unstamped.
    Returns the number of fixtures stamped done.
    """
    fixtures_path = os.path.join(work_dir, "fixtures.json")
    early_path = os.path.join(work_dir, "early_events.json")
    if not (os.path.exists(fixtures_path) and os.path.exists(early_path)):
        return 0
    with open(early_path, encoding="utf-8") as f:
        early_events = json.load(f)
    with open(fixtures_path, encoding="utf-8") as f:
        fixtures = json.load(f)
    if not isinstance(fixtures, list) or not isinstance(early_events, list):
        raise ValueError("fixtures.json / early_events.json is not a list")
    early_ids = {r.get("eventId") for r in early_events
                 if isinstance(r, dict) and r.get("eventId")}
    stamped = 0
    for entry in fixtures:
        if not isinstance(entry, dict) or entry.get("eventId") not in early_ids:
            continue
        mno = entry["eventId"].split(":")[-1]
        done = os.path.exists(os.path.join(
            work_dir, "raw", "early_odds_%s.json" % mno))
        entry["early_pass_window"] = True
        entry["early_pass_done"] = bool(done)
        stamped += 1 if done else 0
    _write_fixtures_atomic(fixtures_path, fixtures)
    return stamped
