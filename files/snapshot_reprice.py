"""One fresh odds snapshot reprices every selection, or none.

Purpose: the R32 contract as a pure, unwired preparation module. A
board must be priced from one fresh snapshot before validation and
booking: every selection repriced by exact market, specifier and
outcome identity, and the verdict, Arbiter final, odds check and leg
all stamped with that same snapshot. A bucket hash is acquisition
provenance, never a snapshot identity, so a bucket id is refused
here instead of being copied upward as if it priced the board.

Inputs are plain dicts. ``snapshot`` names ``snapshot_id``,
``captured_at`` (timezone aware ISO text) and ``source``. ``prices``
maps ``(event_id, market, specifier, outcome)`` to decimal odds from
that one snapshot. ``now`` is the validation time, also timezone
aware ISO text.

Failure behaviour: any defect raises ``SnapshotRepriceError`` with a
named reason and the input verdicts are left untouched, because a
half repriced board is exactly the mixed snapshot R32 withholds.
Success returns ``(verdicts, report)`` as new dicts; the caller's
dicts are never mutated either way.
"""

import copy
import math
from datetime import datetime, timezone

SNAPSHOT_WINDOW_SECONDS = 3600.0


class SnapshotRepriceError(ValueError):
    """Named refusal: no selection was repriced."""


def _parse_time(value, field):
    """Parse timezone aware ISO text or refuse by field name."""
    if not isinstance(value, str) or not value.strip():
        raise SnapshotRepriceError("snapshot_%s_missing" % field)
    try:
        parsed = datetime.fromisoformat(
            value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise SnapshotRepriceError(
            "snapshot_%s_unreadable" % field) from None
    if parsed.tzinfo is None:
        raise SnapshotRepriceError(
            "snapshot_%s_naive" % field)
    return parsed.astimezone(timezone.utc)


def _check_snapshot(snapshot, now):
    """Return (snapshot_id, captured_at, source) or refuse by name."""
    if not isinstance(snapshot, dict):
        raise SnapshotRepriceError("snapshot_missing")
    snapshot_id = snapshot.get("snapshot_id")
    if not isinstance(snapshot_id, str) or not snapshot_id.strip():
        raise SnapshotRepriceError("snapshot_id_missing")
    snapshot_id = snapshot_id.strip()
    if snapshot_id.lower().startswith("bucket:"):
        raise SnapshotRepriceError(
            "snapshot_id_is_bucket_provenance")
    source = snapshot.get("source")
    if not isinstance(source, str) or not source.strip():
        raise SnapshotRepriceError("snapshot_source_missing")
    captured = _parse_time(snapshot.get("captured_at"), "captured_at")
    checked = _parse_time(now, "now")
    age = (checked - captured).total_seconds()
    if age < 0:
        raise SnapshotRepriceError("snapshot_captured_in_future")
    if age > SNAPSHOT_WINDOW_SECONDS:
        raise SnapshotRepriceError("snapshot_outside_60_minute_window")
    return snapshot_id, captured, source.strip()


def _identity(verdict):
    """Exact booking identity: event, market, specifier, outcome."""
    return (
        str(verdict.get("event_id") or ""),
        str(verdict.get("market") or ""),
        verdict.get("specifier"),
        str(verdict.get("outcome") or ""),
    )


def _stamp(record, snapshot_id, odds, key="odds_snapshot_id"):
    """Stamp one nested record with the snapshot and its price."""
    if isinstance(record, dict):
        record[key] = snapshot_id
        record["odds"] = odds


def reprice_board_snapshot(verdicts, snapshot, prices, now):
    """Reprice every selection from one snapshot, all or nothing.

    Non-selection rows pass through unchanged. Every selection must
    have an exact identity price greater than 1 in ``prices``; a
    missing or unusable price refuses the whole board by name so no
    selection keeps an older snapshot price beside repriced peers.
    """
    snapshot_id, captured, source = _check_snapshot(snapshot, now)
    if not isinstance(prices, dict):
        raise SnapshotRepriceError("snapshot_prices_missing")
    rows = copy.deepcopy(list(verdicts or []))
    selections = [row for row in rows
                  if isinstance(row, dict)
                  and row.get("verdict") == "SELECTION"]
    missing = []
    for row in selections:
        odds = prices.get(_identity(row))
        if isinstance(odds, bool) or not isinstance(odds, (int, float)) \
                or not math.isfinite(odds) or odds <= 1.0:
            missing.append(_identity(row))
    if missing:
        raise SnapshotRepriceError(
            "snapshot_price_missing_for_%d_selection(s): %r"
            % (len(missing), missing))
    checked_at = captured.isoformat().replace("+00:00", "Z")
    for row in selections:
        odds = float(prices[_identity(row)])
        row["odds"] = odds
        row["odds_snapshot_id"] = snapshot_id
        row["odds_source"] = source
        row.pop("needs_odds_refresh", None)
        row.pop("odds_snapshot_carried", None)
        check = row.get("odds_check")
        if not isinstance(check, dict):
            check = {}
            row["odds_check"] = check
        check["snapshot_id"] = snapshot_id
        check["checked_at"] = checked_at
        check["odds"] = odds
        check["source"] = source
        arbiter = row.get("arbiter")
        if isinstance(arbiter, dict):
            arbiter["odds_snapshot_id"] = snapshot_id
            _stamp(arbiter.get("final"), snapshot_id, odds)
            _stamp(arbiter.get("cover_stamp"), snapshot_id, odds,
                   key="snapshot_id")
        _stamp(row.get("final"), snapshot_id, odds)
        _stamp(row.get("leg"), snapshot_id, odds)
    report = {
        "snapshot_id": snapshot_id,
        "source": source,
        "captured_at": checked_at,
        "selections_repriced": len(selections),
        "window_seconds": SNAPSHOT_WINDOW_SECONDS,
    }
    return rows, report
