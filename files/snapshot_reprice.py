"""One fresh odds snapshot reprices every selection, or none.

Purpose: the R32 contract as a pure, unwired preparation module. A
board must be priced from one fresh snapshot before validation and
booking: every selection repriced by exact event, market, specifier
and outcome identity, with the verdict, its odds check, the Arbiter
record and final pick, any Double Chance cover stamp, the Arbiter
odds refresh record and every exact identity copy all stamped with
that same snapshot, in the shapes the refresh path already records.
A bucket hash is acquisition provenance, never a snapshot identity,
so a bucket id is refused here instead of being copied upward as if
it priced the board.

Inputs are plain dicts. ``snapshot`` names ``snapshot_id``,
``captured_at`` (timezone aware ISO text) and ``source``. ``prices``
maps ``(eventId, market, specifier, outcome)`` to decimal odds from
that one snapshot, or to a dict carrying ``odds`` plus the
producer's de-vigged ``implied_prob`` percent and ``devig_method``
when the producer priced the complete outcome set. ``now`` is the
validation time, also timezone aware ISO text.

Derived values move with the price, never beside it. A supplied
implied probability replaces the recorded one; otherwise the
recorded implied probability scales by the odds move, which keeps
its de-vig ratio, and the live de-vig fields are cleared by name
because no complete outcome set was read here. Coherence
normalisation and the explicit expected value restamp then
recompute expected value, edges and printed claims at the new
price, and edge gate labels restamp from the refreshed values,
exactly as the refresh path does. A selection whose derived claims
cannot be recomputed from recorded inputs refuses by name.

Failure behaviour: any defect raises ``SnapshotRepriceError`` with a
named reason and the input verdicts are left untouched, because a
half repriced board is exactly the mixed snapshot R32 withholds.
Success returns ``(verdicts, report)`` as new dicts; the caller's
dicts are never mutated either way.
"""

import copy
import math
import re
from datetime import datetime, timezone

SNAPSHOT_WINDOW_SECONDS = 3600.0


class SnapshotRepriceError(ValueError):
    """Named refusal: no selection was repriced."""


def _num(value):
    """Finite float for a recorded number, else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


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
    """Return (snapshot_id, captured_at, age_seconds, source)."""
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
    return snapshot_id, captured, age, source.strip()


def _identity(verdict):
    """Exact booking identity: event, market, specifier, outcome.

    Real verdicts carry ``eventId``; ``event_id`` is a named
    fallback only, and the two disagreeing refuses. Every part
    must be present text, specifier excepted, which is text or
    absent. An empty or malformed identity never matches a price
    key, empty keys included.
    """
    event_id = verdict.get("eventId")
    fallback = verdict.get("event_id")
    if event_id not in (None, "") and fallback not in (None, "") \
            and str(event_id) != str(fallback):
        raise SnapshotRepriceError(
            "snapshot_identity_event_conflict: %r != %r"
            % (event_id, fallback))
    event_id = event_id if event_id not in (None, "") else fallback
    specifier = verdict.get("specifier")
    if specifier is None:
        specifier = ""
    parts = {
        "eventId": event_id,
        "market": verdict.get("market"),
        "specifier": specifier,
        "outcome": verdict.get("outcome"),
    }
    bad = [name for name, value in parts.items()
           if not isinstance(value, str)
           or (name != "specifier" and not value.strip())]
    if bad:
        raise SnapshotRepriceError(
            "snapshot_identity_incomplete: %s" % ",".join(bad))
    return (parts["eventId"], parts["market"], parts["specifier"],
            parts["outcome"])


def _price_entry(value):
    """Return (odds, implied_percent, devig_method) or Nones.

    A plain number is a price only. A dict may also carry the
    producer's de-vigged implied probability, percent or fraction,
    and its de-vig method name.
    """
    implied = None
    method = None
    if isinstance(value, dict):
        implied = _num(value.get("implied_prob"))
        if implied is not None:
            if implied <= 1.0:
                implied = round(implied * 100.0, 4)
            if not 0.0 < implied < 100.0:
                implied = None
        method = value.get("devig_method")
        if not isinstance(method, str) or not method.strip():
            method = None
        value = value.get("odds")
    odds = _num(value)
    if odds is None or odds <= 1.0:
        return None, None, None
    return odds, implied, method


def _check_derived_inputs(row, supplied_implied):
    """Refuse when a derived claim cannot move with the price.

    Every claim the restamp must move names the inputs it needs,
    because each restamp path silently does nothing without them:
    coherence normalisation returns early without ``raw_prob``
    or an implied probability, the explicit expected value
    restamp runs only on ``c_hat``, and the recorded implied
    probability scales only from usable built odds. A claim
    whose inputs are missing would ship stale beside the new
    price, so the whole board refuses by name instead. A row
    carrying no derived claim needs none of these inputs.
    """
    identity = _identity(row)
    built_odds = _num(row.get("odds"))
    # The implied probability can describe the new price only
    # when the producer supplied one for it, or the recorded
    # one can scale from the built odds it was recorded at.
    implied_can_move = supplied_implied is not None or (
        _num(row.get("implied_prob")) is not None
        and built_odds is not None and built_odds > 1.0)
    if _num(row.get("implied_prob")) is not None \
            and not implied_can_move:
        raise SnapshotRepriceError(
            "snapshot_derived_inputs_missing: implied_prob "
            "without built odds or a supplied implied_prob "
            "for %r" % (identity,))
    edge_claims = [field for field in (
        "value_edge", "raw_edge", "claimed_raw_edge_pts")
        if _num(row.get(field)) is not None]
    if edge_claims and _num(row.get("raw_prob")) is None:
        raise SnapshotRepriceError(
            "snapshot_derived_inputs_missing: %s without "
            "raw_prob for %r"
            % (",".join(edge_claims), identity))
    if edge_claims and not implied_can_move:
        raise SnapshotRepriceError(
            "snapshot_derived_inputs_missing: %s without "
            "implied_prob for %r"
            % (",".join(edge_claims), identity))
    ev_claims = [field for field in ("ev_value", "ev_printed_pts")
                 if _num(row.get(field)) is not None]
    if ev_claims and _num(row.get("c_hat")) is None and not (
            _num(row.get("raw_prob")) is not None
            and implied_can_move):
        raise SnapshotRepriceError(
            "snapshot_derived_inputs_missing: %s without "
            "c_hat or raw_prob with implied_prob for %r"
            % (",".join(ev_claims), identity))


def _restamp_derived(row, odds, supplied_implied, devig_method):
    """Recompute implied, coherence, EV, edges and labels.

    Mirrors the refresh path: coherence normalisation first, then
    the explicit expected value restamp so a normalise no-op can
    never ship a stale expected value at the new price, then the
    edge gate label restamp. A missing sibling refuses by name
    instead of leaving stale claims beside fresh odds.
    """
    built_implied = _num(row.get("implied_prob"))
    if built_implied is not None and built_implied <= 1.0:
        built_implied = round(built_implied * 100.0, 4)
    if supplied_implied is not None:
        row["implied_prob"] = supplied_implied
    elif built_implied is not None \
            and (_num(row.get("_built_odds")) or 0.0) > 1.0:
        # The guard refuses an implied claim that cannot scale,
        # so this branch only runs from usable built odds; the
        # bound repeats here so no caller path scales from a
        # price that was never a price.
        row["implied_prob"] = round(
            min(99.9, built_implied * row["_built_odds"] / odds), 4)
    try:
        import coherence_gate
        coherence_gate.normalise(row)
    except Exception as exc:
        raise SnapshotRepriceError(
            "snapshot_coherence_unavailable: %s" % exc) from None
    c_hat = _num(row.get("c_hat"))
    if c_hat is not None:
        push = _num(row.get("p_push_pct"))
        if push is None:
            p_push = _num(row.get("p_push"))
            push = p_push * 100.0 if p_push is not None \
                and p_push <= 1 else 0.0
        row["ev_value"] = round(c_hat * odds + push - 100.0, 1)
        row["negative_ev"] = bool(row["ev_value"] < 0)
        row["ev_basis"] = "c_hat_plus_push"
        row["ev_printed_pts"] = row["ev_value"]
        family = str(row.get("market_family") or "").strip().lower()
        market = str(row.get("market") or "").lower()
        if family in ("double_chance", "draw_no_bet") or (
                not family and ("double chance" in market
                                or "draw no bet" in market)):
            row["dc_basis"] = (
                "unconditional EV: P(win)=%.1f%% "
                "P(push)=%.1f%% P(lose)=%.1f%% "
                "confidence=%.1f%% EV=%+.1f pts"
                % (c_hat, push,
                   max(0.0, 100.0 - c_hat - push),
                   c_hat, row["ev_value"]))
        else:
            row.pop("dc_basis", None)
            row.pop("p_win_dc", None)
        raw = _num(row.get("raw_prob"))
        implied = _num(row.get("implied_prob"))
        if raw is not None and implied is not None:
            row["raw_edge"] = round(raw - implied, 4)
            row["claimed_raw_edge_pts"] = row["raw_edge"]
    implied = _num(row.get("implied_prob"))
    if supplied_implied is not None and devig_method \
            and implied is not None:
        row["p_fair_live"] = round(implied / 100.0, 6)
        row["devig_method_live"] = devig_method
        row["edge_live_pts"] = row.get("raw_edge")
        row.pop("devig_stale_cleared", None)
    elif "p_fair_live" in row or "devig_method_live" in row:
        # No complete outcome set was read here, so the live
        # de-vig claim cannot describe this price. Clear it by
        # name, the refresh path's own stale shape.
        row["p_fair_live"] = None
        row["edge_live_pts"] = None
        row["devig_method_live"] = None
        row["devig_stale_cleared"] = \
            "snapshot reprice read no complete outcome set"
    try:
        from board_gate import restamp_edge_gate_labels
        restamp_edge_gate_labels([row])
    except Exception as exc:
        raise SnapshotRepriceError(
            "snapshot_edge_labels_unavailable: %s" % exc) from None


def _sync_exact_identity_copies(row, odds):
    """Sync priced copies of this exact identity to the new price.

    Slip legs are built downstream from the verdict, so there is
    no verdict leg to stamp. The recorded copies are the priced
    legs and evaluated family lines carrying this market,
    specifier and outcome; they move with the verdict, as the
    refresh path syncs them.
    """
    book = row.get("bookAs") if isinstance(row.get("bookAs"), dict) \
        else {}
    fields = ("odds", "implied_prob", "value_edge", "raw_edge",
              "claimed_raw_edge_pts", "ev_value",
              "odds_age_hours", "odds_retrieved_at",
              "odds_snapshot_id")
    synced = 0

    def sync(copy_row):
        nonlocal synced
        if not isinstance(copy_row, dict):
            return
        for field in ("market", "specifier", "outcome"):
            if str(copy_row.get(field) or "").strip() != str(
                    row.get(field) or "").strip():
                return
        row_id = copy_row.get("market_id")
        book_id = book.get("market_id")
        if row_id not in (None, "") and book_id not in (None, "") \
                and str(row_id) != str(book_id):
            return
        for field in fields:
            if row.get(field) is not None:
                copy_row[field] = copy.deepcopy(row[field])
        copy_row["odds"] = odds
        synced += 1

    families = row.get("evaluated_families") or {}
    if isinstance(families, dict):
        for record in families.values():
            if not isinstance(record, dict):
                continue
            sync(record.get("best_line"))
            for key in ("priced_legs", "priced_lines",
                        "evaluated_lines", "lines", "candidates"):
                rows = record.get(key)
                if isinstance(rows, list):
                    for copy_row in rows:
                        sync(copy_row)
    rows = row.get("priced_legs")
    if isinstance(rows, list):
        for copy_row in rows:
            sync(copy_row)
    return synced


def _stamp_arbiter_surfaces(row, built, odds, snapshot_id, source,
                            checked_at):
    """Stamp the recorded Arbiter surfaces with this snapshot.

    The Arbiter record, its final pick, any Double Chance cover
    stamp and the Arbiter odds refresh record move to the same
    price and snapshot, in the refresh path's shapes. Built odds
    stay beside refreshed odds and drift. A fresh price is not a
    fresh evidence audit: an audit naming another identity or
    other odds stamps stale by name.
    """
    drift = round(odds - built, 4) if built is not None else None
    identity = _identity(row)
    book = row.get("bookAs") if isinstance(row.get("bookAs"), dict) \
        else None
    record = {
        "built_odds": built,
        "refreshed_odds": odds,
        "drift": drift,
        "drift_fraction": (
            round((odds - built) / built, 6)
            if built is not None else None),
        "odds_retrieved_at": checked_at,
        "snapshot_id": snapshot_id,
        "odds_source": source,
        "market": identity[1],
        "specifier": identity[2],
        "outcome": identity[3],
        "bookAs": copy.deepcopy(book),
        "audit_stale_cleared": False,
    }
    audit = ((row.get("goal_verifier") or {})
             .get("evidence_audit") or {})
    if isinstance(audit, dict) and audit:
        audited_odds = _num(audit.get("audited_odds"))
        mismatch = (
            (audit.get("audited_eventId") not in (None, "")
             and str(audit.get("audited_eventId")) != identity[0])
            or (audit.get("audited_market") not in (None, "")
                and str(audit.get("audited_market")) != identity[1])
            or (audit.get("audited_specifier") is not None
                and str(audit.get("audited_specifier")) != identity[2])
            or (audit.get("audited_outcome") not in (None, "")
                and str(audit.get("audited_outcome")) != identity[3]))
        if mismatch:
            row["evidence_audit_stale"] = True
            audit["stale_reason"] = "audit_identity_mismatch"
            audit["bound_audit"] = False
        elif audited_odds is not None and audited_odds != odds:
            row["evidence_audit_stale"] = True
            audit["stale_reason"] = "audited_odds_mismatch_current"
            audit["bound_audit"] = False
        record["audit_stale_after_refresh"] = bool(
            row.get("evidence_audit_stale"))
    row["arbiter_odds_refresh"] = record
    record["exact_identity_copies_synced"] = \
        _sync_exact_identity_copies(row, odds)
    arbiter = row.get("arbiter")
    if isinstance(arbiter, dict):
        arbiter["built_odds"] = built
        arbiter["refreshed_odds"] = odds
        arbiter["odds_drift"] = drift
        arbiter["odds_retrieved_at"] = checked_at
        arbiter["odds_snapshot_id"] = snapshot_id
        arbiter["odds_source"] = source
        final = arbiter.get("final_pick")
        if isinstance(final, dict):
            final["built_odds"] = built
            final["odds"] = odds
            final["odds_drift"] = drift
            final["odds_retrieved_at"] = checked_at
            final["odds_snapshot_id"] = snapshot_id
            final["odds_source"] = source
    cover = row.get("double_chance_cover")
    if isinstance(cover, dict):
        cover["built_odds"] = built
        cover["odds"] = odds
        cover["odds_drift"] = drift
        cover["odds_retrieved_at"] = checked_at
        cover["snapshot_id"] = snapshot_id
        cover["source"] = source
        generation = str(row.get("generation_id") or "").strip()
        if generation:
            cover["generation_id"] = generation
            cover["binding"] = "board_generation_and_snapshot"
    # The Arbiter final odds claim in the rationale moves to the
    # repriced odds, as the refresh path restamps it. The written
    # headline claim stays as written.
    for field in ("rationale", "headline_divergence"):
        text = row.get(field)
        if isinstance(text, str):
            row[field] = re.sub(
                r"(Arbiter final: (?:"
                r"(?!\bWritten headline\b"
                r"|\bChosen engine\b"
                r"|\bThe Arbiter final is\b)[^.]"
                r"|\.(?=\d)|\.(?=\s[A-Z])|\.(?=[A-Z]))*?"
                r" at odds )"
                r"\d+(?:\.\d+)?",
                r"\g<1>%.2f" % odds, text)


def reprice_board_snapshot(verdicts, snapshot, prices, now):
    """Reprice every selection from one snapshot, all or nothing.

    Non-selection rows pass through unchanged. Every selection must
    carry a complete exact identity and an exact identity price
    greater than 1 in ``prices``; a missing identity, a missing or
    unusable price, or derived claims that cannot move with the
    price refuse the whole board by name, so no selection keeps an
    older snapshot price or stale value claim beside repriced
    peers.
    """
    snapshot_id, captured, age, source = _check_snapshot(snapshot, now)
    if not isinstance(prices, dict):
        raise SnapshotRepriceError("snapshot_prices_missing")
    rows = copy.deepcopy(list(verdicts or []))
    selections = [row for row in rows
                  if isinstance(row, dict)
                  and row.get("verdict") == "SELECTION"]
    planned = []
    missing = []
    for row in selections:
        identity = _identity(row)
        odds, implied, method = _price_entry(prices.get(identity))
        if odds is None:
            missing.append(identity)
            continue
        _check_derived_inputs(row, implied)
        planned.append((row, odds, implied, method))
    if missing:
        raise SnapshotRepriceError(
            "snapshot_price_missing_for_%d_selection(s): %r"
            % (len(missing), missing))
    checked_at = captured.isoformat().replace("+00:00", "Z")
    for row, odds, implied, method in planned:
        built = _num(row.get("odds"))
        row["_built_odds"] = built
        row["odds"] = odds
        row["odds_snapshot_id"] = snapshot_id
        row["odds_source"] = source
        row["odds_retrieved_at"] = checked_at
        row["odds_age_hours"] = round(max(0.0, age) / 3600.0, 2)
        row.pop("needs_odds_refresh", None)
        row.pop("odds_snapshot_carried", None)
        book = row.get("bookAs") \
            if isinstance(row.get("bookAs"), dict) else {}
        check = row.get("odds_check")
        check = dict(check) if isinstance(check, dict) else {}
        check.update({
            "checked": True, "book_odds": odds,
            "market": book.get("market_name") or row.get("market"),
            "outcome": book.get("selection_desc")
            or row.get("outcome"),
            "story_odds": check.get("story_odds") or odds,
            "match": True, "odds_source": source,
            "checked_at": checked_at,
            "snapshot_id": snapshot_id})
        row["odds_check"] = check
        _restamp_derived(row, odds, implied, method)
        row.pop("_built_odds", None)
        _stamp_arbiter_surfaces(
            row, built, odds, snapshot_id, source, checked_at)
    report = {
        "snapshot_id": snapshot_id,
        "source": source,
        "captured_at": checked_at,
        "selections_repriced": len(selections),
        "window_seconds": SNAPSHOT_WINDOW_SECONDS,
    }
    return rows, report
