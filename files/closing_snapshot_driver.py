#!/usr/bin/env python3
"""T-30m odds-only re-snapshot driver (E3 completion; E2 follow-up).

Closes the known gap recorded in the goat-closing-sweep cron: the
per-candidate capture (closing_odds.py, 20-min window, every 5 min)
exists, but the odds-only T-30m re-snapshot (closing_odds_snapshot.py)
has no driver, so closing_prices.json -- the artifact scoring.py prefers
-- is never written by anything.

WHAT THIS DOES, once per 5-min tick (same cadence as the sweep):
  - Selects SELECTION verdicts whose kickoff is 25-35 min away
    (the T-25..35 window; ORACLE worker-sweep shape).
  - Fetches each due event once via the SportyBet factsCenter/event
    endpoint (curl, retries -- the pipeline transport rule) and resolves
    EVERY outcome of EVERY market on the fetched book with
    closing_odds.closing_quote_for (the audited corroboration: partner
    leg present + positive overround), reusing that path instead of
    inventing a second one. FULL-BOOK capture (fix round 3 slice C,
    5 Dec 2026): the due verdicts decide WHICH EVENTS are due, but
    every outcome gets an entry -- the 4 Dec pick-only capture wrote
    exactly one shape per fixture (0 of 196 events in
    closing_prices.json carries more than one distinct shape), so a
    re-run pick on a different shape had no closing price (5 of 110
    matched) and mean CLV was unmeasurable. The fetch already returns
    the whole payload, so full-book costs no extra API call.
  - Merges the entries into <run-dir>/closing_prices.json, stamped
    with retrieved_at + kickoff_utc. Per (market_id, specifier, outcome)
    the LATEST entry strictly before kickoff wins; an entry at/after
    kickoff is never written (defensive guard -- in-window by
    construction, but the guard is the point), and an undated entry is
    never written either (ORACLE rule: undated snapshots are dropped,
    never assumed pre-kickoff).
  - A fetch failure skips the event (retried next tick while still in
    the window); a missing verdicts file exits 0 quietly (normal before
    the board exists). --dry-run prints and writes nothing.

WHY A SECOND CAPTURE BESIDES THE 20-MIN SWEEP: redundancy. The sweep
misses a fixture when its verdicts are not yet written at T-20, when a
tick's fetch fails, or when the cron itself is down; the T-30 snapshot
is a second, earlier capture in a different window, so a close exists
even then. Either capture is a valid SportyBet own close (both strictly
pre-kickoff); scoring.py prefers closing_prices.json, then the jsonl.
A future unification could take the latest pre-kickoff price across
both artifacts -- not needed for correctness of either.

Early-pass verdicts (00:00-06:00 fixtures) live in early_verdicts.json,
not verdicts.json: pass --extra-verdicts early_verdicts.json (repeatable)
so they are snapshotted too.

Usage:
  python3 closing_snapshot_driver.py --run-dir <run folder>
      [--verdicts verdicts.json] [--extra-verdicts early_verdicts.json]
      [--window-min 25] [--window-max 35] [--now 2026-12-02T10:00:00Z]
      [--dry-run] [--out closing_prices.json]
"""

import argparse
import fcntl
import json
import os
import sys
import uuid
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import closing_odds as co_mod
import oracle_clv as oclv

DEFAULT_WINDOW_MIN = 25.0
DEFAULT_WINDOW_MAX = 35.0
DEFAULT_RUN_DIR = "/home/hatch/workspace/daily-runs/2026-12-01"
SNAPSHOT_WINDOW_LABEL = "T-25..35"
# Shared with t30m_snapshot_driver.py: every writer of
# closing_prices.json in a run folder holds this lock for the whole
# read-modify-write tick (M2, security review 2 Dec 2026 — the plain
# open("w") write raced the T-20 sweep and the t30m driver).
LOCKFILE_NAME = ".t30m.lock"


def due_picks(verdicts, now, window_min=DEFAULT_WINDOW_MIN,
              window_max=DEFAULT_WINDOW_MAX):
    """SELECTION verdicts whose kickoff is in (now+min, now+max]."""
    due = []
    for v in verdicts:
        if v.get("verdict") != "SELECTION":
            continue
        ko = oclv.parse_utc(v.get("kickoff_wat") or v.get("kickoff_utc"))
        if ko is None:
            continue
        mins = (ko - now).total_seconds() / 60.0
        if window_min < mins <= window_max:
            due.append((v, ko, mins))
    return due


def snapshot_event(event_id, picks, now, fetch=None):
    """Closing entries for one due event. Returns list of entry dicts.

    FULL-BOOK capture (fix round 3 slice C): every active outcome of
    every market on the fetched book gets an entry, not just the due
    picks -- the due picks only decide that the event is due and stamp
    the kickoff (all picks for one event share it). Entries carry the
    market name alongside market_id so a later match can tell markets
    apart (the old pick-only entries carried no market name).

    fetch: injectable event fetcher (default closing_odds.fetch_event).
    An entry is written only with a retrieved_at strictly before the
    pick's kickoff; picks whose outcome is off the book get no entry
    (missing is not zero).
    """
    fetch = fetch or co_mod.fetch_event
    payload = fetch(event_id)
    if payload is None:
        return []  # retried next tick while still in the window
    if not picks:
        return []  # no due pick: no kickoff to stamp the entries with
    ko = picks[0][1]
    prices = co_mod.book_prices(payload)
    seen_at = now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    entries = []
    for market_id, market_name, spec, outcome, _book_odds in co_mod.iter_book_outcomes(payload):
        pick = {"market": market_name, "market_id": market_id,
                "market_family": co_mod.family_for_market(market_name, market_id),
                "specifier": spec, "outcome": outcome}
        odds, usable, why = co_mod.closing_quote_for(pick, prices)
        if odds is None:
            continue
        if now >= ko:
            continue  # defensive: never stamp a post-kickoff close
        entries.append({
            "market": market_name,
            "market_id": co_mod.resolve_market_id(market_id, market_name, spec, picks),
            "specifier": spec or "",
            "outcome": outcome,
            "odds": odds,
            "retrieved_at": seen_at,
            "kickoff_utc": ko.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "source": "sportybet:close",
            "reference": "sportybet_close",
            "usable": usable,
            "usable_why": why,
            "snapshot_window": SNAPSHOT_WINDOW_LABEL,
        })
    return entries


def _entry_key(entry):
    return (str(entry.get("market_id") or ""),
            str(entry.get("specifier") or ""),
            str(entry.get("outcome") or "").strip())


def merge_closing_prices(existing, event_id, new_entries):
    """Merge new entries into a closing_prices {"prices": {...}} doc.

    Per key the latest retrieved_at strictly before kickoff wins. An
    existing undated entry is always replaced by a stamped pre-kickoff
    one (the stamped price can be placed on the timeline; the undated
    one cannot). Existing entries are otherwise left untouched.
    Returns the merged prices dict.
    """
    prices = dict(existing or {})
    current = list(prices.get(event_id) or [])
    by_key = {}
    for entry in current:
        by_key.setdefault(_entry_key(entry), []).append(entry)
    for entry in new_entries:
        key = _entry_key(entry)
        seen = oclv.parse_utc(entry.get("retrieved_at") or entry.get("seen_at"))
        ko = oclv.parse_utc(entry.get("kickoff_utc"))
        if seen is None or ko is None or seen >= ko:
            continue  # never merge an undated or post-kickoff entry
        rivals = by_key.get(key, [])
        keep = True
        for rival in list(rivals):
            rival_seen = oclv.parse_utc(rival.get("retrieved_at") or rival.get("seen_at"))
            if rival_seen is None or seen >= rival_seen:
                rivals.remove(rival)  # new entry is later (or rival undated)
            else:
                keep = False  # an existing later pre-kickoff entry wins
        if keep:
            rivals.append(entry)
        by_key[key] = rivals
    merged = []
    for key in sorted(by_key):
        merged.extend(sorted(
            by_key[key],
            key=lambda e: oclv.parse_utc(e.get("retrieved_at") or e.get("seen_at"))
            or datetime.min.replace(tzinfo=timezone.utc)))
    if merged:
        prices[event_id] = merged
    return prices


def _acquire_tick_lock(run_dir):
    """Exclusive non-blocking flock on <run-dir>/.t30m.lock.

    Returns the fd on success, None when another tick holds it (the
    caller exits 0 quietly). Mirrors t30m_snapshot_driver.py: the lock
    is held for the whole tick so two writers can never race the
    closing_prices.json read-modify-write.
    """
    os.makedirs(run_dir, exist_ok=True)
    lock_path = os.path.join(run_dir, LOCKFILE_NAME)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def _write_prices_doc(out_path, doc):
    """Atomic closing_prices.json write (tmp + fsync + os.replace)."""
    tmp_path = out_path + ".tmp-%d-%s" % (os.getpid(), uuid.uuid4().hex)
    with open(tmp_path, "w") as f:
        json.dump(doc, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, out_path)


def load_verdicts(run_dir, verdicts_path, extra_paths):
    # A missing main board (normal before ~05:00) is not an error: the
    # early pass's --extra-verdicts may still carry due fixtures.
    if not os.path.exists(verdicts_path):
        verdicts = []
    else:
        with open(verdicts_path) as f:
            verdicts = json.load(f)
        if isinstance(verdicts, dict):
            verdicts = verdicts.get("verdicts") or []
    for extra in extra_paths:
        extra_path = extra if os.path.isabs(extra) else os.path.join(run_dir, extra)
        if not os.path.exists(extra_path):
            continue
        with open(extra_path) as f:
            extra_verdicts = json.load(f)
        if isinstance(extra_verdicts, dict):
            extra_verdicts = extra_verdicts.get("verdicts") or []
        verdicts.extend(extra_verdicts)
    return verdicts


def run(run_dir, verdicts_path, extra_paths, now, window_min, window_max,
        fetch=None):
    """One snapshot tick. Returns (prices_doc, n_events, n_entries)."""
    date = os.path.basename(os.path.normpath(run_dir))
    verdicts = load_verdicts(run_dir, verdicts_path, extra_paths)
    due = due_picks(verdicts, now, window_min, window_max)
    by_event = {}
    for v, ko, mins in due:
        by_event.setdefault(v.get("eventId"), []).append((v, ko, mins))
    out_path = os.path.join(run_dir, "closing_prices.json")
    prices = {}
    if os.path.exists(out_path):
        try:
            with open(out_path) as f:
                prices = json.load(f).get("prices") or {}
        except (OSError, ValueError):
            # A corrupt/unparseable file is QUARANTINED, never silently
            # reset to {} (M2, security review 2 Dec 2026): the prior
            # closes are unrecoverable from a torn file, but the file
            # itself is preserved for forensics and the tick proceeds.
            quarantine = "%s.corrupt-%d-%s" % (
                out_path, os.getpid(), uuid.uuid4().hex)
            try:
                os.replace(out_path, quarantine)
            except OSError:
                pass
            print("snapshot driver: WARNING existing %s unparseable; "
                  "quarantined to %s" % (out_path, quarantine))
            prices = {}
    n_entries = 0
    for event_id, picks in by_event.items():
        entries = snapshot_event(event_id, picks, now, fetch=fetch)
        if entries:
            prices = merge_closing_prices(prices, event_id, entries)
            n_entries += len(entries)
    doc = {"date": date, "source": "sportybet:close", "prices": prices}
    return doc, len(by_event), n_entries


def main(argv=None):
    ap = argparse.ArgumentParser(description="T-30m closing snapshot driver (T-25..35 window).")
    ap.add_argument("--run-dir", default=DEFAULT_RUN_DIR)
    ap.add_argument("--verdicts", default=None)
    ap.add_argument("--extra-verdicts", action="append", default=[],
                    help="additional verdicts file(s), e.g. early_verdicts.json (repeatable)")
    ap.add_argument("--window-min", type=float, default=DEFAULT_WINDOW_MIN)
    ap.add_argument("--window-max", type=float, default=DEFAULT_WINDOW_MAX)
    ap.add_argument("--now", default=None, help="ISO UTC now (default: real now)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out", default=None, help="closing_prices.json path (default <run-dir>/closing_prices.json)")
    args = ap.parse_args(argv)

    verdicts_path = args.verdicts or os.path.join(args.run_dir, "verdicts.json")
    out_path = args.out or os.path.join(args.run_dir, "closing_prices.json")
    # A missing main board is handled inside load_verdicts (empty list +
    # extras); with no board and no extras there is simply nothing due.
    now = (datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now
           else datetime.now(timezone.utc))
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    # Hold the shared tick lock for the whole read-modify-write: run()
    # reads closing_prices.json and main() writes it, and the T-20 sweep
    # and the t30m driver run on the same 5-minute cadence.
    lock_fd = _acquire_tick_lock(args.run_dir)
    if lock_fd is None:
        print("snapshot driver: tick lock held, skipping")
        return 0
    try:
        doc, n_events, n_entries = run(args.run_dir, verdicts_path, args.extra_verdicts,
                                       now, args.window_min, args.window_max)
        print(f"snapshot driver: {n_entries} entries for {n_events} events "
              f"(window T-{args.window_min:.0f}..{args.window_max:.0f}m, now {now.isoformat()})")
        if args.dry_run or not n_entries:
            return 0
        _write_prices_doc(out_path, doc)
        print(f"-> {out_path}")
        return 0
    finally:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(lock_fd)


if __name__ == "__main__":
    sys.exit(main())
