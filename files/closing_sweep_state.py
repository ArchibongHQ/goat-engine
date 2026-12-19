#!/usr/bin/env python3
"""Closing sweep state (GOAT v2 Phase 1 slice 7).

Restart safe: the due set is re-derived from saved state, never an
in memory timer. Sweep window is 25 to 35 minutes before kickoff,
dedupe by fixture, one capture per fixture per duplicate tick.
Coverage under the bar raises an alarm. Missed reasons are named
per fixture. Closing sweep and closing line value are one pipeline.
"""
import os
from datetime import timedelta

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

    def tick(self, fixtures, now, capture):
        """One sweep tick. capture(fixture) -> price or None.

        State is saved after the tick, so a restart re-derives the
        same due set from disk. Duplicate ticks capture once.
        """
        state = self._load()
        captured = state["captured"]
        results = []
        for fixture in due_fixtures(fixtures, captured, now):
            price = capture(fixture)
            if price is None:
                state["missed"][fixture["fixture_id"]] = \
                    "no price returned in window"
                results.append((fixture["fixture_id"], "missed"))
            else:
                captured[fixture["fixture_id"]] = {
                    "price": price, "captured_wat": now.isoformat()}
                state["missed"].pop(fixture["fixture_id"], None)
                results.append((fixture["fixture_id"], "captured"))
        # Fixtures whose window has passed uncaptured get a named reason.
        for fixture in fixtures:
            fid = fixture["fixture_id"]
            minutes = (fixture["kickoff"] - now).total_seconds() / 60.0
            if minutes < WINDOW_LATE_MINUTES and fid not in captured \
                    and fid not in state["missed"]:
                state["missed"][fid] = (
                    "window passed before capture (%.0f min to kickoff)"
                    % minutes)
        atomic_write_json(self.state_path, state)
        return results

    def coverage(self, fixtures):
        state = self._load()
        total = len(fixtures)
        got = sum(1 for f in fixtures
                  if f["fixture_id"] in state["captured"])
        ratio = (got / total) if total else 1.0
        return {"captured": got, "total": total, "ratio": ratio,
                "alarm": ratio < self.coverage_bar,
                "missed": dict(state["missed"])}

    def due_after_restart(self, fixtures, now):
        """A fresh instance over the same file sees the same due set."""
        state = self._load()
        return [f["fixture_id"] for f in
                due_fixtures(fixtures, state["captured"], now)]
