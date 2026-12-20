#!/usr/bin/env python3
"""Per-run closing-sweep coverage record (D-14).

The T-20 sweep (closing_odds.py), the T-30 snapshot driver
(closing_snapshot_driver.py) and the T-10 retry queue (the same
driver with --retry-missed, fixtures missed at T-20 only) capture
the last pre-kickoff price for every scored candidate. Each tick appends one record to
<run-dir>/closing_sweep_ticks.jsonl; once the day's kickoffs have all
passed, finalize() writes <run-dir>/closing_sweep_summary.json with
explicit counts -- including a missing count of zero, which is a real
number, never an absence of reporting.

Definitions (D-14):
- scored candidate: a fixture with a verdict in verdicts.json or
  early_verdicts.json. (The verdicts file holds SELECTIONs only; a
  fixture analysed with no selection has no verdict and is counted
  separately as acquired_no_verdict.)
- close: a closing_prices.json entry or a closing_odds jsonl row for
  the event with retrieved_at/seen_at strictly before kickoff.
- missing: a scored candidate whose kickoff has passed and which has
  no close in either artifact. An event whose kickoff is still ahead
  is not missing -- its window has not come yet.

Cross-day note: a fixture kicking off 00:00-00:35 has its capture
windows on the previous day, so its close can land in the previous
day's artifacts. finalize() therefore also consults the previous
day's closing_odds jsonl and closing_prices.json for events kicking
off before 01:00.
"""

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    try:
        import msvcrt
    except ImportError:
        msvcrt = None
import gzip
import json
import os
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle_clv as oclv

# Run folders are WAT dates, so the "before 01:00" test is in WAT:
# a 00:00 WAT kickoff is 23:00 UTC the day before.
WAT = ZoneInfo("Africa/Lagos")

TICKS_FILENAME = "closing_sweep_ticks.jsonl"
SUMMARY_FILENAME = "closing_sweep_summary.json"
LOCKFILE_NAME = ".sweep-summary.lock"
# Events kicking off before this hour can have their close in the
# previous day's artifacts (their T-20/T-30 windows fall before
# midnight). Only those events trigger a previous-day lookup.
EARLY_KICKOFF_HOUR = 1


def _utc_now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse_date(name):
    try:
        return datetime.strptime(name, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _load_json_list(path, slim=False):
    if slim:
        import fixture_stream
        return fixture_stream.load_slim_fixtures(path)
    """A verdicts/events file -> list. Missing or corrupt degrades to
    [] (a missing board is normal before it exists)."""
    try:
        with open(path) as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return []
    if isinstance(doc, dict):
        return doc.get("events") or doc.get("verdicts") or doc.get("fixtures") or []
    return doc if isinstance(doc, list) else []


def _load_prices_doc(path):
    """closing_prices.json (plain or .gz) -> {eventId: [entries]}.

    A missing or corrupt file degrades to {} (a missing close file is
    normal before the first capture)."""
    if not os.path.exists(path) and os.path.exists(path + ".gz"):
        path = path + ".gz"
    try:
        opener = gzip.open if path.endswith(".gz") else open
        with opener(path, "rt") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict):
        return {}
    raw = doc.get("prices", doc)
    if not isinstance(raw, dict):
        return {}
    out = {}
    for event_id, entries in raw.items():
        if isinstance(entries, list):
            out[str(event_id)] = [e for e in entries if isinstance(e, dict)]
    return out


def _jsonl_close_events(path, kickoffs):
    """{eventId} with at least one jsonl row strictly before kickoff.

    kickoffs maps eventId -> kickoff datetime. A row with an undated
    or at/after-kickoff seen_at never counts (ORACLE window rule).
    A missing or corrupt file degrades to an empty set.
    """
    if not os.path.exists(path) and os.path.exists(path + ".gz"):
        path = path + ".gz"
    if not os.path.exists(path):
        return set()
    found = set()
    try:
        opener = gzip.open if path.endswith(".gz") else open
        with opener(path, "rt") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                eid = r.get("eventId")
                if not eid or eid in found:
                    continue
                ko = kickoffs.get(eid)
                if ko is None:
                    continue
                seen = oclv.parse_utc(r.get("seen_at"))
                if seen is None or seen >= ko:
                    continue
                found.add(eid)
    except OSError:
        return set()
    return found


def _prices_close_events(prices, kickoffs):
    """{eventId} with at least one closing_prices entry strictly
    before kickoff. Same window rule as the jsonl path."""
    found = set()
    for eid, entries in prices.items():
        if eid in found:
            continue
        ko = kickoffs.get(eid)
        if ko is None:
            continue
        for e in entries:
            seen = oclv.parse_utc(e.get("retrieved_at") or e.get("seen_at"))
            if seen is None or seen >= ko:
                continue
            found.add(eid)
            break
    return found


def captured_close_events(run_dir, kickoffs, prices=None):
    """{eventId} with a close already in either artifact.

    The T-10 retry queue dedup: a fixture with a strictly
    pre-kickoff entry in closing_prices.json or a strictly
    pre-kickoff row in the T-20 jsonl is done and is never
    refetched. Undated and at/after-kickoff stamps never count, so
    a bad stamp cannot block the retry. Events kicking off before
    01:00 WAT also consult the previous day's artifacts, where
    their earlier capture windows landed. prices, when given, is
    the caller's already-loaded (and checkpoint-absorbed) prices
    dict, so the retry tick does not reread a ~90 MB doc.
    """
    run_dir = os.path.normpath(run_dir)
    date = os.path.basename(run_dir)
    if prices is None:
        prices = _load_prices_doc(os.path.join(run_dir, "closing_prices.json"))
    found = _prices_close_events(prices, kickoffs)
    found |= _jsonl_close_events(
        os.path.join(run_dir, "closing_odds", date + ".jsonl"), kickoffs)
    run_date = _parse_date(date)
    if run_date is not None:
        early_ids = {eid for eid, ko in kickoffs.items()
                     if ko is not None and ko.tzinfo is not None
                     and ko.astimezone(WAT).hour < EARLY_KICKOFF_HOUR}
        if early_ids:
            prev_date = (run_date - timedelta(days=1)).isoformat()
            prev_dir = os.path.join(os.path.dirname(run_dir), prev_date)
            found |= _jsonl_close_events(
                os.path.join(prev_dir, "closing_odds", prev_date + ".jsonl"),
                kickoffs) & early_ids
            found |= _prices_close_events(
                _load_prices_doc(os.path.join(prev_dir, "closing_prices.json")),
                kickoffs) & early_ids
    return found


def next_day_early_paths(run_dir):
    """(early_events.json path, early_verdicts.json path) in the next
    day's run folder, or (None, None) when the run folder is not a
    date. Paths only -- whether the files exist is the caller's
    check (a missing next-day folder is normal before 22:00)."""
    run_dir = os.path.normpath(run_dir)
    date = _parse_date(os.path.basename(run_dir))
    if date is None:
        return None, None
    next_dir = os.path.join(os.path.dirname(run_dir),
                            (date + timedelta(days=1)).isoformat())
    return (os.path.join(next_dir, "early_events.json"),
            os.path.join(next_dir, "early_verdicts.json"))


def load_next_day_early(run_dir):
    """(fixtures, verdicts) from the NEXT day's early-pass files.

    The 22:00 early pass writes early_events.json / early_verdicts.json
    into the next day's run folder. A tick late at night (23:25-23:59)
    reads this day's folder but must still see tomorrow's 00:00-06:00
    fixtures, whose capture windows fall before midnight. Returns
    ([], []) when the next day's folder or files do not exist yet.
    """
    fx_path, v_path = next_day_early_paths(run_dir)
    if fx_path is None:
        return [], []
    return _load_json_list(fx_path, slim=True), _load_json_list(v_path)


def append_tick_record(run_dir, record):
    """Append one tick record to closing_sweep_ticks.jsonl.

    Best-effort: a failure to write the record must never kill the
    tick that captured the closes. The record is one JSON line
    (O_APPEND), so concurrent ticks from the two drivers cannot
    interleave mid-line.
    """
    path = os.path.join(run_dir, TICKS_FILENAME)
    line = json.dumps({"tick_at": _utc_now_iso(), **record}) + "\n"
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        try:
            os.write(fd, line.encode("utf-8"))
        finally:
            os.close(fd)
    except OSError as exc:
        print(f"sweep summary: WARNING tick record not written ({exc!r})",
              file=sys.stderr)


def load_tick_records(run_dir):
    """Tick records for a run (corrupt lines skipped, never fatal)."""
    path = os.path.join(run_dir, TICKS_FILENAME)
    records = []
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    records.append(r)
    except OSError:
        return []
    return records


def _kickoff_of(row):
    ko = oclv.parse_utc(row.get("kickoff_wat"))
    if ko is None:
        ko = oclv.parse_utc(row.get("kickoff_utc"))
    return ko


def _fingerprint(run_dir, date):
    """Artifact sizes/mtimes + input counts, so maybe_finalize can
    skip rewriting a summary whose inputs have not changed."""
    fp = {}
    for label, path in (
            ("jsonl", os.path.join(run_dir, "closing_odds", date + ".jsonl")),
            ("prices", os.path.join(run_dir, "closing_prices.json")),
            ("ticks", os.path.join(run_dir, TICKS_FILENAME))):
        try:
            st = os.stat(path)
            fp[label] = {"size": st.st_size, "mtime": st.st_mtime}
        except OSError:
            try:
                st = os.stat(path + ".gz")
                fp[label] = {"size": st.st_size, "mtime": st.st_mtime}
            except OSError:
                fp[label] = None
    return fp


def compute_summary(run_dir, now=None):
    """Definitive per-run sweep counts. Does not write anything.

    now (default: real now) is the observation time: only events
    whose kickoff has passed can be missing, and final is True only
    when every known kickoff has passed.
    """
    run_dir = os.path.normpath(run_dir)
    date = os.path.basename(run_dir)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    verdicts = _load_json_list(os.path.join(run_dir, "verdicts.json"))
    verdicts += _load_json_list(os.path.join(run_dir, "early_verdicts.json"))
    fixtures = _load_json_list(os.path.join(run_dir, "events.json"), slim=True)
    fixtures += _load_json_list(os.path.join(run_dir, "early_events.json"), slim=True)

    scored = {}
    for v in verdicts:
        if not isinstance(v, dict) or not v.get("eventId"):
            continue
        ko = _kickoff_of(v)
        scored.setdefault(v["eventId"], {
            "eventId": v["eventId"],
            "kickoff_utc": (ko.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
                            if ko is not None else None),
            "market": v.get("market"),
            "outcome": v.get("outcome"),
            "home": v.get("home"),
            "away": v.get("away"),
            "_ko": ko,
        })
    acquired = {}
    for fx in fixtures:
        if not isinstance(fx, dict) or not fx.get("eventId"):
            continue
        acquired.setdefault(fx["eventId"], {"_ko": _kickoff_of(fx)})
    # A scored candidate's kickoff comes from its verdict; fall back
    # to the fixture list when the verdict carries none.
    kickoffs = {}
    for eid, info in scored.items():
        ko = info["_ko"] or (acquired.get(eid) or {}).get("_ko")
        if ko is not None:
            kickoffs[eid] = ko
    for eid, info in acquired.items():
        if eid not in kickoffs and info["_ko"] is not None:
            kickoffs[eid] = info["_ko"]

    jsonl_path = os.path.join(run_dir, "closing_odds", date + ".jsonl")
    prices_path = os.path.join(run_dir, "closing_prices.json")
    with_close = _jsonl_close_events(jsonl_path, kickoffs)
    with_close |= _prices_close_events(_load_prices_doc(prices_path), kickoffs)

    # Cross-day: events kicking off before 01:00 WAT may have their
    # close in the previous day's artifacts (captured by that day's
    # late ticks). Consult them for those events only. The test is in
    # WAT because run folders are WAT dates: a 00:00 WAT kickoff is
    # 23:00 UTC the day before, so a UTC-hour test would miss it.
    prev_consulted = False
    run_date = _parse_date(date)
    early_ids = set()
    if run_date is not None:
        early_ids = {eid for eid, ko in kickoffs.items()
                     if (ko.tzinfo is not None
                         and ko.astimezone(WAT).date() == run_date
                         and ko.astimezone(WAT).hour < EARLY_KICKOFF_HOUR)}
    if early_ids and run_date is not None:
        prev_dir = os.path.join(os.path.dirname(run_dir),
                                (run_date - timedelta(days=1)).isoformat())
        prev_jsonl = os.path.join(prev_dir, "closing_odds",
                                  (run_date - timedelta(days=1)).isoformat() + ".jsonl")
        prev_prices = os.path.join(prev_dir, "closing_prices.json")
        if os.path.exists(prev_jsonl) or os.path.exists(prev_jsonl + ".gz") \
                or os.path.exists(prev_prices) or os.path.exists(prev_prices + ".gz"):
            prev_consulted = True
            with_close |= _jsonl_close_events(prev_jsonl, kickoffs) & early_ids
            with_close |= _prices_close_events(_load_prices_doc(prev_prices), kickoffs) & early_ids

    passed = {eid for eid, ko in kickoffs.items() if ko <= now}
    scored_missing = sorted(
        eid for eid in scored
        if eid in passed and eid not in with_close)
    scored_with_close = sorted(eid for eid in scored if eid in with_close)
    # E3 (11 Dec 2026): coverage is measured over scored candidates
    # whose kickoff has passed (the due set) -- a fixture still to
    # kick off is not yet coverable, and counting it would understate
    # coverage mid-day. Low coverage means CLV is measured on a
    # biased subset (fixtures that survived rate limiting), so the
    # percentage and the missed list are printed, never buried.
    scored_due = sorted(eid for eid in scored if eid in passed)
    due_with_close = [eid for eid in scored_due if eid in with_close]
    coverage_pct = (round(100.0 * len(due_with_close) / len(scored_due), 1)
                    if scored_due else None)
    no_verdict = sorted(set(acquired) - set(scored))
    no_verdict_with_close = sorted(eid for eid in no_verdict if eid in with_close)

    # T-10 retry aggregate from the tick records: how many fixtures
    # the queue recovered, and which it still missed. Recovered ids
    # are the union across ticks (dedup means a recovered fixture is
    # never recaptured, so the union is the recovered set); still
    # missed is every id a retry tick named missed that no retry
    # tick later captured and that still has no close.
    tick_records = load_tick_records(run_dir)
    t10_ticks = [r for r in tick_records if r.get("driver") == "t10"]
    t10_recovered = sorted({eid for r in t10_ticks
                            for eid in (r.get("captured_event_ids") or [])})
    t10_still_missed = sorted(
        {eid for r in t10_ticks for eid in (r.get("missed_event_ids") or [])}
        - set(t10_recovered) - with_close)
    t10_retry = {
        "ticks": len(t10_ticks),
        "due_events": sum(r.get("due_events") or 0 for r in t10_ticks),
        "queued_events": sum(r.get("queued_events") or 0 for r in t10_ticks),
        "attempted_events": sum(r.get("attempted_events") or 0
                                for r in t10_ticks),
        "captured_events": len(t10_recovered),
        "recovered_event_ids": t10_recovered,
        "skipped_captured_events": len(
            {eid for r in t10_ticks
             for eid in (r.get("skipped_captured_event_ids") or [])}),
        "still_missed_event_ids": t10_still_missed,
        "breaker_skipped": sum(r.get("breaker_skipped") or 0
                               for r in t10_ticks),
        "deadline_ticks": sum(1 for r in t10_ticks if r.get("deadline_hit")),
    }

    all_kos = [ko for ko in kickoffs.values()]
    final = bool(all_kos) and now >= max(all_kos)
    fp = _fingerprint(run_dir, date)
    fp["verdicts"] = len(verdicts)
    fp["fixtures"] = len(fixtures)

    return {
        "date": date,
        "final": final,
        "scored_candidates": len(scored),
        "scored_with_close": len(scored_with_close),
        "scored_due": len(scored_due),
        "scored_due_with_close": len(due_with_close),
        "coverage_pct": coverage_pct,
        "scored_missing": len(scored_missing),
        "scored_missing_events": [
            {k: scored[eid][k] for k in ("eventId", "kickoff_utc", "market",
                                         "outcome", "home", "away")}
            for eid in scored_missing
        ],
        "acquired_fixtures": len(acquired),
        "acquired_no_verdict": len(no_verdict),
        "acquired_no_verdict_events": no_verdict,
        "acquired_no_verdict_with_close": len(no_verdict_with_close),
        "tick_records": len(tick_records),
        "t10_retry": t10_retry,
        "prev_day_artifacts_consulted": prev_consulted,
        "sources": ["closing_odds/<date>.jsonl", "closing_prices.json"]
                   + (["closing_odds/<prev-date>.jsonl", "closing_prices.json (prev day)"]
                      if prev_consulted else []),
        "fingerprint": fp,
    }


def _write_summary_doc(out_path, summary):
    tmp_path = out_path + ".tmp-%d-%s" % (os.getpid(), uuid.uuid4().hex)
    with open(tmp_path, "w") as f:
        json.dump(summary, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, out_path)


def _acquire_summary_lock(run_dir):
    """Exclusive non-blocking flock on <run-dir>/.sweep-summary.lock.

    The T-20 and T-30 drivers finalize independently; without this
    lock their atomic writes could interleave (both read the old
    summary, both write). A tick that finds the lock held skips the
    finalize -- the next tick retries.
    """
    os.makedirs(run_dir, exist_ok=True)
    lock_path = os.path.join(run_dir, LOCKFILE_NAME)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        elif msvcrt is not None:
            if os.fstat(fd).st_size == 0:
                os.write(fd, b"0")
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            raise OSError("no file locking available (fcntl/msvcrt)")
    except OSError:
        os.close(fd)
        return None
    return fd


def finalize(run_dir, now=None):
    """Compute the summary and write closing_sweep_summary.json.

    Returns the summary dict, or None when another tick holds the
    summary lock (the next tick retries). The write is atomic
    (tmp + fsync + os.replace).
    """
    run_dir = os.path.normpath(run_dir)
    lock_fd = _acquire_summary_lock(run_dir)
    if lock_fd is None:
        print("sweep summary: summary lock held, skipping finalize",
              file=sys.stderr)
        return None
    try:
        summary = compute_summary(run_dir, now=now)
        summary["finalized_at"] = _utc_now_iso()
        _write_summary_doc(os.path.join(run_dir, SUMMARY_FILENAME), summary)
        return summary
    finally:
        try:
            if fcntl is not None:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            elif msvcrt is not None:
                os.lseek(lock_fd, 0, os.SEEK_SET)
                msvcrt.locking(lock_fd, msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        os.close(lock_fd)


def maybe_finalize(run_dir, now=None, kickoffs=None):
    """Finalize when the day is done and the inputs have changed.

    Returns the summary dict when a fresh finalize happened, else
    None. Cheap on every other tick: the finality check reads only
    the verdicts/fixtures files (small), and the full artifact scan
    runs only once the day is final -- and then only when the
    fingerprint differs from the stored summary.
    """
    run_dir = os.path.normpath(run_dir)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    # Cheap finality check first: no full scan until every kickoff
    # has passed. Callers already holding the rows pass kickoffs to
    # skip reloading verdicts + fixtures every tick (19 Dec 2026:
    # that reload measured ~20s under load, after the fetch deadline).
    if kickoffs is not None:
        kos = [ko for ko in kickoffs if ko is not None]
    else:
        verdicts = _load_json_list(os.path.join(run_dir, "verdicts.json"))
        verdicts += _load_json_list(os.path.join(run_dir, "early_verdicts.json"))
        fixtures = _load_json_list(os.path.join(run_dir, "events.json"), slim=True)
        fixtures += _load_json_list(os.path.join(run_dir, "early_events.json"), slim=True)
        kos = [_kickoff_of(r) for r in verdicts + fixtures
               if isinstance(r, dict)]
        kos = [ko for ko in kos if ko is not None]
    if not kos or now < max(kos):
        return None
    summary_path = os.path.join(run_dir, SUMMARY_FILENAME)
    try:
        with open(summary_path) as f:
            stored = json.load(f)
    except (OSError, ValueError):
        stored = None
    summary = compute_summary(run_dir, now=now)
    if stored is not None and stored.get("fingerprint") == summary.get("fingerprint"):
        return None
    return finalize(run_dir, now=now)


def format_summary_lines(summary):
    """Human-readable coverage block (E3): coverage % over due scored
    candidates plus the missed-fixture list, for the scorecard /
    summary print. Missing fixtures are named, never just counted."""
    pct = summary.get("coverage_pct")
    pct_text = f"{pct:.1f}%" if pct is not None else "n/a (none due yet)"
    lines = [
        f"closing coverage: {pct_text} "
        f"({summary.get('scored_due_with_close', 0)}/"
        f"{summary.get('scored_due', 0)} due scored candidates with a close; "
        f"{summary.get('scored_with_close', 0)}/"
        f"{summary.get('scored_candidates', 0)} scored candidates overall)",
    ]
    missing = summary.get("scored_missing_events") or []
    if missing:
        lines.append(f"missed closing fixtures ({len(missing)}):")
        for m in missing:
            fixture = ""
            if m.get("home") or m.get("away"):
                fixture = f" {m.get('home')} v {m.get('away')}"
            lines.append(
                f"  - {m.get('eventId')}{fixture} "
                f"ko={m.get('kickoff_utc')} market={m.get('market')} "
                f"outcome={m.get('outcome')}")
    else:
        lines.append("missed closing fixtures: none")
    t10 = summary.get("t10_retry") or {}
    if t10.get("ticks"):
        lines.append(
            f"T-10 retry: {t10.get('captured_events', 0)} recovered in "
            f"{t10['ticks']} tick(s), "
            f"{t10.get('skipped_captured_events', 0)} already captured, "
            f"still missed: "
            f"{', '.join(t10.get('still_missed_event_ids') or []) or 'none'}")
    return lines


def main(argv=None):
    """Standalone: python3 closing_sweep_summary.py --run-dir <run folder>
    [--now 2026-12-09T23:00:00Z] [--print-only]. Writes
    closing_sweep_summary.json (unless --print-only)."""
    import argparse
    ap = argparse.ArgumentParser(description="Finalize the closing-sweep summary for a run folder.")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--now", default=None, help="ISO UTC now (default: real now)")
    ap.add_argument("--print-only", action="store_true")
    args = ap.parse_args(argv)
    now = (datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now
           else datetime.now(timezone.utc))
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    if args.print_only:
        summary = compute_summary(args.run_dir, now=now)
        print(json.dumps(summary, indent=1))
        for line in format_summary_lines(summary):
            print(line)
        return 0
    summary = finalize(args.run_dir, now=now)
    if summary is None:
        print("sweep summary: finalize skipped (lock held)")
        return 0
    print(f"sweep summary: {summary['scored_with_close']}/{summary['scored_candidates']} "
          f"scored candidates with a close; missing {summary['scored_missing']} "
          f"(final={summary['final']}) -> {os.path.join(args.run_dir, SUMMARY_FILENAME)}")
    for line in format_summary_lines(summary):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
