"""Issue 7 scoring guard sequence, historical and fresh routes apart (J).

Purpose: keep the two scoring routes strictly separate and guard them
with fakes and isolated copies only. The historical route scores the
24 December 2026 board: fresh fetch into an isolated copy, second source
cross-check, disputed fixtures held out by name, stale fetch reuse
refused, input hashes frozen, tracker moves by exactly one row proven by
hash change and row readback, a second run for the same date refused.
The fresh route scores the closeout board after real results: unfinished,
postponed and void fixtures held out by name, output reconciled to
shipped legs per category and in total, hit rate against claimed
confidence reported first and closing line value second. Neither route
writes the real tracker or fetches over the network.

Public API:
  HISTORICAL, FRESH, TRACKER_EXPECTED_BEFORE.
  read_tracker(path), freeze_inputs(mapping), fetch_results(...).
  historical_route(...), fresh_route(...), second_reader_reconcile(...).

Failures: never raises on malformed input; every guard failure returns
{"ok": False, "stopped": [named reasons]} before the tracker is touched.
"""
import hashlib
import json
import os
import tempfile

HISTORICAL = "historical"
FRESH = "fresh"
TRACKER_EXPECTED_BEFORE = 21
STOP_CONDITIONS = ("stale_fetch_reuse", "disputed_without_holdout",
                   "identity_by_team_name", "input_hash_changed",
                   "second_run_same_date", "tracker_delta_not_one",
                   "output_not_reconciled", "route_conflated")


def _sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def read_tracker(path):
    """Read tracker rows, latest scored date and file hash.

    Inputs: tracker JSON path (object with "days" list). Outputs:
    {"ok", "rows", "latest_date", "sha256", "days"}. Failures: never
    raises; missing or malformed tracker reports ok False.
    """
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except (OSError, TypeError):
        return {"ok": False, "reason": "tracker_unreadable", "rows": 0}
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {"ok": False, "reason": "tracker_malformed", "rows": 0}
    days = doc.get("days") if isinstance(doc, dict) else None
    if not isinstance(days, list):
        return {"ok": False, "reason": "tracker_malformed", "rows": 0}
    dates = [d.get("date") for d in days
             if isinstance(d, dict) and isinstance(d.get("date"), str)]
    return {"ok": True, "rows": len(days),
            "latest_date": max(dates) if dates else None,
            "sha256": _sha_bytes(raw), "days": days}


def freeze_inputs(mapping):
    """Freeze and hash named inputs before a scoring run.

    Inputs: mapping name -> bytes or text. Outputs: dict name -> sha256.
    Failures: never raises; non-text values are hashed via repr.
    """
    mapping = mapping if isinstance(mapping, dict) else {}
    frozen = {}
    for name, value in mapping.items():
        if isinstance(value, bytes):
            blob = value
        elif isinstance(value, str):
            blob = value.encode("utf-8")
        else:
            blob = json.dumps(value, sort_keys=True, default=str).encode()
        frozen[str(name)] = _sha_bytes(blob)
    return frozen


def fetch_results(rows, *, source, fetched_at, stale=False):
    """Represent one fake answers fetch with provenance and hash.

    Inputs: result rows list, source name, fetch timestamp, stale flag.
    Outputs: result document with results, source, fetched_at, sha256.
    Failures: never raises; malformed rows become unmatched entries.
    """
    clean = []
    for row in rows if isinstance(rows, list) else []:
        row = row if isinstance(row, dict) else {}
        event = row.get("event_id")
        clean.append({
            "event_id": str(event) if event else None,
            "home": row.get("home"), "away": row.get("away"),
            "status": str(row.get("status") or "unknown").lower(),
            "home_goals": row.get("home_goals"),
            "away_goals": row.get("away_goals"),
            "result": row.get("result"),
        })
    payload = {"source": source, "fetched_at": fetched_at,
               "results": clean}
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    payload["sha256"] = _sha_bytes(blob.encode("utf-8"))
    payload["stale"] = bool(stale)
    return payload


def _cross_check(primary, secondary):
    if not isinstance(secondary, dict) or \
            not isinstance(secondary.get("results"), list):
        return ["second_source_missing"], []
    by_event = {}
    for row in secondary.get("results") or []:
        if isinstance(row, dict) and row.get("event_id"):
            by_event[str(row["event_id"])] = row
    disputed = []
    for row in primary.get("results") or []:
        event = row.get("event_id")
        other = by_event.get(str(event))
        if other is None:
            disputed.append(str(event))
            continue
        if (other.get("home_goals") != row.get("home_goals") or
                other.get("away_goals") != row.get("away_goals")):
            disputed.append(str(event))
    return [], disputed


def _append_tracker_row(tracker_path, board_date, record):
    """Append exactly one tracker row in the isolated copy only."""
    with open(tracker_path, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    days = doc.setdefault("days", [])
    if any(isinstance(d, dict) and d.get("date") == board_date
           for d in days):
        return False, "second_run_same_date"
    days.append({"date": board_date, "route": record.get("route"),
                 "generation": record.get("generation_id"),
                 "hits": record.get("hits"),
                 "legs": record.get("legs")})
    fd, tmp = tempfile.mkstemp(
        dir=os.path.dirname(os.path.abspath(tracker_path)),
        prefix=os.path.basename(tracker_path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, sort_keys=True)
        os.replace(tmp, tracker_path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return True, None


def _rate(numerator, denominator):
    if not denominator:
        return None
    return round(float(numerator) / float(denominator), 6)


def _score_rows(results, legs, claimed_confidences, closing_lines,
                exclude_events=None):
    """Score finished legs; return scored, held_out, void, metrics."""
    exclude_events = set(exclude_events or ())
    by_event = {}
    for row in results.get("results") or []:
        if isinstance(row, dict) and row.get("event_id"):
            by_event[str(row["event_id"])] = row
    scored, held_out, void, hits = [], [], [], 0
    claimed_sum = 0.0
    clv_values = []
    for leg in legs if isinstance(legs, list) else []:
        leg = leg if isinstance(leg, dict) else {}
        event = str(leg.get("event_id") or "")
        row = by_event.get(event)
        if event in exclude_events:
            held_out.append({"event_id": event, "state": "disputed"})
            continue
        if event and row and row.get("status") in ("postponed", "void",
                                                   "cancelled"):
            void.append({"event_id": event, "state": row.get("status")})
            continue
        if row is None or row.get("status") != "finished":
            held_out.append({"event_id": event,
                             "state": (row or {}).get("status",
                                                      "unfinished")})
            continue
        outcome = leg.get("outcome")
        hit = outcome == row.get("result") if outcome is not None else None
        if hit is None and "won" in leg:
            hit = leg.get("won") is True
        scored.append({"event_id": event, "hit": bool(hit)})
        if hit:
            hits += 1
        confidence = claimed_confidences.get(event)
        if isinstance(confidence, (int, float)):
            claimed_sum += float(confidence)
        clv = closing_lines.get(event)
        if isinstance(clv, (int, float)):
            clv_values.append(float(clv))
    metrics = {
        "hit_rate_against_claimed_confidence": _rate(hits, len(scored)),
        "claimed_confidence_mean": (round(claimed_sum / len(scored), 6)
                                    if scored else None),
        "closing_line_value_mean": (round(sum(clv_values) /
                                          len(clv_values), 6)
                                    if clv_values else None),
        "order": ["hit_rate_against_claimed_confidence",
                  "closing_line_value"],
    }
    return scored, held_out, void, metrics


def _reconcile_legs(shipped_legs, scored, held_out, void):
    shipped_count = len(shipped_legs) if isinstance(shipped_legs, list) \
        else 0
    total = len(scored) + len(held_out) + len(void)
    return shipped_count == total, {
        "shipped": shipped_count, "scored": len(scored),
        "held_out": len(held_out), "void": len(void),
    }


def historical_route(iso_tracker_path, *, board_date="2026-12-24",
                     primary, secondary, shipped_legs,
                     claimed_confidences=None, closing_lines=None,
                     route=HISTORICAL, expected_before=None):
    """Run the historical 24 December scoring guards on an isolated copy.

    Inputs: isolated tracker path, board date, primary and secondary
    fetched results, shipped legs list, confidence and closing line
    maps, route name. Outputs: verdict dict with ok, stopped and
    tracker before/after counts and hashes. Failures: never raises;
    any guard stops before the tracker write.
    """
    claimed_confidences = claimed_confidences or {}
    closing_lines = closing_lines or {}
    before = read_tracker(iso_tracker_path)
    if not before.get("ok"):
        return {"ok": False, "route": route,
                "stopped": [before.get("reason", "tracker_unreadable")]}
    stopped = []
    if route != HISTORICAL:
        stopped.append("route_conflated")
    if not isinstance(primary, dict) or primary.get("stale") is True:
        stopped.append("stale_fetch_reuse")
    if expected_before is not None and before["rows"] != expected_before:
        stopped.append("tracker_baseline_unexpected")
    if any(leg.get("identity_by") == "team_name"
           for leg in shipped_legs or [] if isinstance(leg, dict)):
        stopped.append("identity_by_team_name")
    source_missing, disputed = _cross_check(primary or {}, secondary)
    stopped.extend(source_missing)
    if stopped:
        return {"ok": False, "route": route, "stopped": stopped,
                "disputed": disputed, "tracker_before": before}
    frozen = freeze_inputs({"primary": primary, "secondary": secondary,
                            "legs": shipped_legs})
    scored, held_out, void, metrics = _score_rows(
        primary, shipped_legs, claimed_confidences, closing_lines,
        exclude_events=disputed)
    balanced, reconciliation = _reconcile_legs(
        shipped_legs, scored, held_out, void)
    if not balanced:
        return {"ok": False, "route": route,
                "stopped": ["output_not_reconciled"],
                "reconciliation": reconciliation}
    frozen_after = freeze_inputs({"primary": primary, "secondary": secondary,
                                  "legs": shipped_legs})
    if frozen_after != frozen:
        return {"ok": False, "route": route,
                "stopped": ["input_hash_changed"]}
    record = {"route": route, "generation_id": "historical-%s" % board_date,
              "hits": sum(1 for r in scored if r["hit"]),
              "legs": len(scored)}
    written, reason = _append_tracker_row(iso_tracker_path, board_date,
                                          record)
    if not written:
        return {"ok": False, "route": route, "stopped": [reason],
                "tracker_before": before}
    after = read_tracker(iso_tracker_path)
    if after["rows"] != before["rows"] + 1 or \
            after["sha256"] == before["sha256"]:
        return {"ok": False, "route": route,
                "stopped": ["tracker_delta_not_one"],
                "tracker_before": before, "tracker_after": after}
    readback = [d for d in after["days"]
                if isinstance(d, dict) and d.get("date") == board_date]
    if len(readback) != 1:
        return {"ok": False, "route": route,
                "stopped": ["tracker_delta_not_one"],
                "tracker_before": before, "tracker_after": after}
    return {
        "ok": True, "route": route, "board_date": board_date,
        "stopped": [], "disputed": disputed,
        "scored": scored, "held_out": held_out, "void": void,
        "metrics": metrics, "reconciliation": reconciliation,
        "input_hashes": frozen,
        "tracker_before": {"rows": before["rows"],
                           "latest_date": before["latest_date"],
                           "sha256": before["sha256"]},
        "tracker_after": {"rows": after["rows"],
                          "latest_date": after["latest_date"],
                          "sha256": after["sha256"]},
        "tracker_row_readback": readback[0],
    }


def fresh_route(iso_tracker_path, *, board_date, generation_id,
                results, shipped_legs, claimed_confidences=None,
                closing_lines=None, route=FRESH, expected_before=None):
    """Run the fresh closeout board scoring guards on an isolated copy.

    Inputs: isolated tracker path, board date and generation id, fresh
    fetched results, shipped legs list, confidence and closing line
    maps, route name. Outputs: verdict dict. Unfinished, postponed and
    void fixtures are named and held out. Failures: never raises.
    """
    claimed_confidences = claimed_confidences or {}
    closing_lines = closing_lines or {}
    before = read_tracker(iso_tracker_path)
    if not before.get("ok"):
        return {"ok": False, "route": route,
                "stopped": [before.get("reason", "tracker_unreadable")]}
    stopped = []
    if route != FRESH:
        stopped.append("route_conflated")
    if not isinstance(results, dict) or results.get("stale") is True:
        stopped.append("stale_fetch_reuse")
    if not generation_id:
        stopped.append("generation_missing")
    if expected_before is not None and before["rows"] != expected_before:
        stopped.append("tracker_baseline_unexpected")
    if any(leg.get("identity_by") == "team_name"
           for leg in shipped_legs or [] if isinstance(leg, dict)):
        stopped.append("identity_by_team_name")
    if stopped:
        return {"ok": False, "route": route, "stopped": stopped,
                "tracker_before": before}
    frozen = freeze_inputs({"results": results, "legs": shipped_legs})
    scored, held_out, void, metrics = _score_rows(
        results, shipped_legs, claimed_confidences, closing_lines)
    balanced, reconciliation = _reconcile_legs(
        shipped_legs, scored, held_out, void)
    if not balanced:
        return {"ok": False, "route": route,
                "stopped": ["output_not_reconciled"],
                "reconciliation": reconciliation}
    record = {"route": route, "generation_id": generation_id,
              "hits": sum(1 for r in scored if r["hit"]),
              "legs": len(scored)}
    written, reason = _append_tracker_row(iso_tracker_path, board_date,
                                          record)
    if not written:
        return {"ok": False, "route": route, "stopped": [reason],
                "tracker_before": before}
    after = read_tracker(iso_tracker_path)
    if after["rows"] != before["rows"] + 1 or \
            after["sha256"] == before["sha256"]:
        return {"ok": False, "route": route,
                "stopped": ["tracker_delta_not_one"],
                "tracker_before": before, "tracker_after": after}
    readback = [d for d in after["days"]
                if isinstance(d, dict) and d.get("date") == board_date]
    if len(readback) != 1:
        return {"ok": False, "route": route,
                "stopped": ["tracker_delta_not_one"],
                "tracker_before": before, "tracker_after": after}
    return {
        "ok": True, "route": route, "board_date": board_date,
        "generation_id": generation_id, "stopped": [],
        "scored": scored, "held_out": held_out, "void": void,
        "metrics": metrics, "reconciliation": reconciliation,
        "input_hashes": frozen,
        "tracker_before": {"rows": before["rows"],
                           "latest_date": before["latest_date"],
                           "sha256": before["sha256"]},
        "tracker_after": {"rows": after["rows"],
                          "latest_date": after["latest_date"],
                          "sha256": after["sha256"]},
        "tracker_row_readback": readback[0],
    }


def second_reader_reconcile(results, tracker_path):
    """Recompute scoring verdict counts from frozen inputs.

    Inputs: list of route verdicts, isolated tracker path. Outputs:
    {"ok", "mismatches", "counts"}. Failures: never raises; malformed
    rows mismatch by name.
    """
    if not isinstance(results, list):
        return {"ok": False, "mismatches": ["results_not_a_list"],
                "counts": {}}
    tracker = read_tracker(tracker_path)
    mismatches = []
    counts = {"routes": 0, "scored": 0, "held_out": 0, "void": 0}
    for result in results:
        result = result if isinstance(result, dict) else {}
        if result.get("ok") is not True:
            mismatches.append("route_not_ok:%s" % result.get("route"))
            continue
        counts["routes"] += 1
        scored = result.get("scored") or []
        held = result.get("held_out") or []
        void = result.get("void") or []
        counts["scored"] += len(scored)
        counts["held_out"] += len(held)
        counts["void"] += len(void)
        recon = result.get("reconciliation") or {}
        if recon.get("shipped") != len(scored) + len(held) + len(void):
            mismatches.append("output_not_reconciled:%s"
                              % result.get("route"))
        if result.get("route") not in (HISTORICAL, FRESH):
            mismatches.append("route_not_named:%s" % result.get("route"))
        after = result.get("tracker_after") or {}
        before = result.get("tracker_before") or {}
        if after.get("rows") != before.get("rows", -99) + 1:
            mismatches.append("tracker_delta_not_one:%s"
                              % result.get("route"))
    counts["tracker_rows"] = tracker.get("rows") if tracker.get("ok") \
        else None
    return {"ok": not mismatches, "mismatches": mismatches,
            "counts": counts}
