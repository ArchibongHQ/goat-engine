#!/usr/bin/env python3
"""Closing sweep state (GOAT v2 Phase 1 slice 7).

Restart safe: the due set is re-derived from saved state, never an
in memory timer. Sweep window is 25 to 35 minutes before kickoff,
dedupe by fixture, one capture per fixture per duplicate tick.
Coverage under the bar raises an alarm, measured only over
fixtures whose kickoff has passed, never over fixtures still
ahead: the T-20 sweep and the T-10 retry can still capture a
fixture after the 25 to 35 minute window, so a miss named at
25 minutes is premature (23 Dec 2026, twelve 14:00 fixtures
named missed at 13:37). Missed reasons are named per fixture.
With --run-dir the cumulative captured set is read from the
closing artifacts on disk, never from one tick alone, so a
price already captured cannot be named missed because a
caller passed only the latest tick. A price the
sweep already captured outside this window is absorbed as
captured, never named missed. No price is ever invented: a
fixture with no captured price stays missed and counts.
Closing sweep and closing line value are one pipeline.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

from worker_sequencer import atomic_write_json, read_json

WINDOW_EARLY_MINUTES = 35
WINDOW_LATE_MINUTES = 25
DEFAULT_COVERAGE_BAR = 0.90


def due_fixtures(fixtures, captured, now):
    """Fixtures inside the window and not yet captured."""
    due = []
    for fixture in fixtures:
        kickoff = fixture["kickoff"]
        minutes = (kickoff - now).total_seconds() / 60.0
        if WINDOW_LATE_MINUTES <= minutes <= WINDOW_EARLY_MINUTES:
            if fixture["fixture_id"] not in captured:
                due.append(fixture)
    return due


class ClosingSweep:
    def __init__(self, state_path, coverage_bar=DEFAULT_COVERAGE_BAR):
        self.state_path = state_path
        self.coverage_bar = coverage_bar

    def _load(self):
        return read_json(self.state_path,
                         {"captured": {}, "missed": {}})

    def tick(self, fixtures, now, capture, captured_prices=None):
        """One sweep tick. capture(fixture) -> price or None.

        State is saved after the tick, so a restart re-derives the
        same due set from disk. Duplicate ticks capture once.
        captured_prices carries prices the sweep already captured
        outside this window (the T-20 and T-10 ticks): they are
        absorbed first, so a captured fixture is never named
        missed because its capture fell outside 25 to 35 minutes.
        """
        state = self._load()
        captured = state["captured"]
        first_tick = "initialized_wat" not in state
        if first_tick:
            state["initialized_wat"] = now.isoformat()
        results = []
        for fixture in fixtures:
            fid = fixture["fixture_id"]
            price = (captured_prices or {}).get(fid)
            if price is not None and fid not in captured:
                captured[fid] = {"price": price,
                                 "captured_wat": now.isoformat()}
                state["missed"].pop(fid, None)
                results.append((fid, "captured"))
        attempted = state.setdefault("attempted", {})
        for fixture in due_fixtures(fixtures, captured, now):
            price = capture(fixture)
            if price is None:
                # Still inside the window: pending retry on the
                # next tick, not a miss. A miss is named only
                # once the window closes uncaptured (23 Dec 2026
                # sr:match:77499746, empty book then book back).
                attempted[fixture["fixture_id"]] = now.isoformat()
                state["missed"].pop(fixture["fixture_id"], None)
                results.append((fixture["fixture_id"],
                                "pending_retry"))
            else:
                captured[fixture["fixture_id"]] = {
                    "price": price, "captured_wat": now.isoformat()}
                state["missed"].pop(fixture["fixture_id"], None)
                results.append((fixture["fixture_id"], "captured"))
        # Fixtures whose kickoff has passed uncaptured get a
        # named reason. Before kickoff the T-20 sweep and the
        # T-10 retry still own the fixture, so it stays pending.
        for fixture in fixtures:
            fid = fixture["fixture_id"]
            minutes = (fixture["kickoff"] - now).total_seconds() / 60.0
            if minutes > 0 and fid not in captured:
                # Repair a premature miss recorded before kickoff
                # by an older version; retry still owns it.
                state["missed"].pop(fid, None)
            if minutes <= 0 and fid not in captured \
                    and fid not in state["missed"]:
                if fid in state.get("attempted", {}):
                    state["missed"][fid] = \
                        "no price returned in window"
                elif first_tick:
                    # State created after this window closed: name
                    # that plainly. It still counts as missed, so
                    # late initialisation cannot hide a real miss.
                    state["missed"][fid] = (
                        "window passed before sweep state initialized "
                        "(%.0f min to kickoff)" % minutes)
                else:
                    state["missed"][fid] = (
                        "window passed before capture "
                        "(%.0f min to kickoff)" % minutes)
        atomic_write_json(self.state_path, state)
        return results

    def coverage(self, fixtures, now=None):
        """Coverage over fixtures whose kickoff has passed.

        A fixture still ahead can still be captured by the T-20
        sweep or the T-10 retry, so counting it would name a
        miss before the retry windows run. With no now, every
        fixture counts, as before. A captured fixture always
        counts, even if captured before kickoff.
        """
        state = self._load()
        due = []
        for fixture in fixtures:
            fid = fixture["fixture_id"]
            if fid in state["captured"] or now is None or \
                    (fixture["kickoff"] - now).total_seconds() <= 0:
                due.append(fixture)
        total = len(due)
        got = sum(1 for f in due
                  if f["fixture_id"] in state["captured"])
        ratio = (got / total) if total else 1.0
        due_ids = {f["fixture_id"] for f in due}
        missed = {fid: reason for fid, reason
                  in state["missed"].items()
                  if now is None or fid in due_ids}
        return {"captured": got, "total": total, "ratio": ratio,
                "alarm": ratio < self.coverage_bar,
                "missed": missed}

    def due_after_restart(self, fixtures, now):
        """A fresh instance over the same file sees the same due set."""
        state = self._load()
        return [f["fixture_id"] for f in
                due_fixtures(fixtures, state["captured"], now)]



def cumulative_captured(run_dir):
    """Every fixture id with a price in the closing artifacts.

    Reads closing_prices.json, the tick ledger, and the closing
    odds rows. A missing artifact contributes nothing; a price
    is never invented, only absorbed where one was recorded.
    """
    captured = {}
    prices_path = os.path.join(run_dir, "closing_prices.json")
    try:
        with open(prices_path, encoding="utf-8") as fh:
            prices = (json.load(fh) or {}).get("prices") or {}
        for fid, rows in prices.items():
            if rows:
                captured[fid] = True
    except (OSError, ValueError, AttributeError):
        pass
    ticks_path = os.path.join(run_dir, "closing_sweep_ticks.jsonl")
    try:
        with open(ticks_path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                for fid in row.get("captured_event_ids") or []:
                    captured[fid] = True
    except OSError:
        pass
    odds_dir = os.path.join(run_dir, "closing_odds")
    try:
        names = sorted(os.listdir(odds_dir))
    except OSError:
        names = []
    for name in names:
        if not name.endswith(".jsonl"):
            continue
        try:
            with open(os.path.join(odds_dir, name),
                      encoding="utf-8") as fh:
                for line in fh:
                    try:
                        fid = json.loads(line).get("eventId")
                    except (ValueError, AttributeError):
                        continue
                    if fid:
                        captured[fid] = True
        except OSError:
            continue
    return captured

def main(argv=None):
    """Live CLI run after each closing sweep tick.

    Fixtures JSON: list of {fixture_id, kickoff} with kickoff in
    ISO form. Captured JSON: list of fixture ids, or a map of
    fixture id to price, from the sweep that just ran. State is
    saved on disk, so a restart re-derives the same due set.
    Exit 2 when coverage is under the bar and a window passed.
    """
    ap = argparse.ArgumentParser(description="Closing sweep state, live")
    ap.add_argument("--fixtures", required=True)
    ap.add_argument("--captured")
    ap.add_argument("--run-dir",
                    help="read cumulative captured ids from the "
                         "closing artifacts in this folder")
    ap.add_argument("--state", required=True)
    ap.add_argument("--now", help="ISO time, default now WAT")
    args = ap.parse_args(argv)
    wat = timezone(timedelta(hours=1))
    try:
        with open(args.fixtures, encoding="utf-8") as fh:
            raw = json.load(fh)
        if isinstance(raw, dict):
            raw = raw.get("fixtures") or []
        fixtures = []
        for row in raw:
            kickoff = row.get("kickoff") or row.get("ko")
            if isinstance(kickoff, str):
                kickoff = datetime.fromisoformat(
                    kickoff.replace("Z", "+00:00"))
            if kickoff.tzinfo is None:
                kickoff = kickoff.replace(tzinfo=wat)
            fixtures.append({
                "fixture_id": row.get("fixture_id")
                or row.get("eventId"),
                "kickoff": kickoff})
        captured = {}
        if args.run_dir:
            captured.update(cumulative_captured(args.run_dir))
        if args.captured:
            with open(args.captured, encoding="utf-8") as fh:
                captured_doc = json.load(fh)
            if isinstance(captured_doc, dict):
                captured_doc = (captured_doc.get("captured")
                                or captured_doc)
            if isinstance(captured_doc, list):
                captured.update({fid: True
                                 for fid in captured_doc})
            else:
                captured.update(captured_doc)
        now = (datetime.fromisoformat(args.now.replace("Z", "+00:00"))
               if args.now else datetime.now(wat))
        if now.tzinfo is None:
            now = now.replace(tzinfo=wat)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print("closing_sweep_state: %s" % exc, file=sys.stderr)
        return 1
    sweep = ClosingSweep(args.state)
    results = sweep.tick(
        fixtures, now,
        lambda fixture: captured.get(fixture["fixture_id"]),
        captured_prices=captured)
    coverage = sweep.coverage(fixtures, now=now)
    print(json.dumps({"results": results, "coverage": coverage,
                      "due_after_restart":
                      sweep.due_after_restart(fixtures, now)},
                     sort_keys=True))
    missed = [f for f in fixtures
              if (f["kickoff"] - now).total_seconds() <= 0]
    return 2 if coverage["alarm"] and missed else 0


if __name__ == "__main__":
    sys.exit(main())
