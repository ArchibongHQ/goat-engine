#!/usr/bin/env python3
"""Purpose: one snapshot selection home for priced board stages.

Every stage that prices, reconciles, gates or verifies a board resolves
its event inventory through resolve_priced_snapshot. When a fresh
events_fresh_<date>.json snapshot exists for the run folder it is the
only inventory source; asking for stale events.json beside a fresh
snapshot is a named refusal, never a silent downgrade.

Inputs: run folder path, optional date, optional requested filename.
Outputs: events mapping keyed by eventId, or a named SnapshotError.
Failure: SnapshotError names the refusal; unreadable snapshots fail
closed instead of silently returning empty inventory.
"""
import glob
import json
import os


class SnapshotError(RuntimeError):
    """Named snapshot selection refusal."""


def fresh_snapshot_paths(run_dir, date=None):
    """List fresh snapshots for run_dir, optionally for one date."""
    if date:
        path = os.path.join(run_dir, "events_fresh_%s.json" % date)
        return [path] if os.path.isfile(path) else []
    return sorted(glob.glob(
        os.path.join(run_dir, "events_fresh_*.json")))


def _load_events_doc(path):
    try:
        with open(path, encoding="utf-8") as handle:
            doc = json.load(handle)
    except Exception as exc:  # noqa: BLE001 - named refusal
        raise SnapshotError(
            "snapshot refusal: cannot read %s: %s"
            % (os.path.basename(path), exc))
    events = doc.get("events", []) if isinstance(doc, dict) else doc
    if not isinstance(events, list):
        raise SnapshotError(
            "snapshot refusal: %s carries no event list"
            % os.path.basename(path))
    return {e["eventId"]: e for e in events
            if isinstance(e, dict) and e.get("eventId")}


def resolve_priced_snapshot(run_dir, date=None, requested=None):
    """Return (events_by_id, source_path) for the priced board.

    Fresh snapshot wins whenever present. requested="events.json" (or
    any non-fresh filename) beside a fresh snapshot raises SnapshotError
    naming the fresh snapshot. With no fresh snapshot the legacy
    events.json path still works for a board priced from it.
    """
    fresh = fresh_snapshot_paths(run_dir, date=date)
    if len(fresh) > 1:
        raise SnapshotError(
            "snapshot refusal: several fresh snapshots exist (%s) and "
            "the run date is not pinned" % ", ".join(
                os.path.basename(p) for p in fresh))
    if fresh:
        chosen = fresh[0]
        base = os.path.basename(requested or "")
        if base and base != os.path.basename(chosen):
            raise SnapshotError(
                "snapshot refusal: requested %s while fresher snapshot "
                "%s exists; stale fallback refused"
                % (base, os.path.basename(chosen)))
        return _load_events_doc(chosen), chosen
    stale = os.path.join(run_dir, "events.json")
    if os.path.isfile(stale):
        return _load_events_doc(stale), stale
    return {}, None


def load_events_by_id(run_dir, date=None, requested=None):
    """Events keyed by eventId through the shared snapshot home."""
    events, _source = resolve_priced_snapshot(
        run_dir, date=date, requested=requested)
    return events
