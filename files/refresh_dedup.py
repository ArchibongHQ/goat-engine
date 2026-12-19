#!/usr/bin/env python3
"""Refresh dedup wiring: fetch each event once, price every waiter.

Staging copy only (19 Dec 2026). Nothing here is merged or live.
No network: batch and per-event fetches are injected.

The shape mirrors refresh_selection_odds.py as read on 19 Dec:
batch listing first (market 1 always rides along for the live
1X2 recompute), per-event fallback for what the batch missed,
exact identity from bookAs wherever the gate left it, HTTP 429
stops the queue, 19411 never prices a leg.

What changes: verdicts group by eventId before any fetch. Ten
legs on one event cost one fetch, and every leg is still priced
on its own exact identity (market name + specifier + outcome)
by the existing _apply_payload. This module only supplies the
payload per verdict. It never prices, never marks gone, and
never stamps a snapshot: that stays in the existing code.
"""
from shared_budget import (RATE_LIMIT_BIZ_CODE, DeadlineExceeded,
                           HardStop429, Priority, exact_leg_key)

SNAPSHOT_ALWAYS_MARKET_IDS = ("1",)  # live 1X2 for D2/D3 recompute


def book_as(verdict):
    """Exact booking identity, wherever the gate left it.

    Same search as refresh_selection_odds._book_as: top level,
    then gated_original_pick, then story_pick.
    """
    for src in (verdict, verdict.get("gated_original_pick") or {},
                verdict.get("story_pick") or {}):
        if isinstance(src, dict) and isinstance(src.get("bookAs"), dict) \
                and src["bookAs"].get("market_id") is not None:
            return src["bookAs"]
    return {}


def _tier(verdict):
    """0 needs refresh (blocks slips), 1 other selection, 2 candidate."""
    if verdict.get("verdict") != "SELECTION":
        return 2
    return 0 if verdict.get("needs_odds_refresh") else 1


def _queue_priority(verdict):
    edge = verdict.get("value_edge")
    edge = edge if isinstance(edge, (int, float)) else -999
    conf = verdict.get("confidence")
    conf = conf if isinstance(conf, (int, float)) else 0
    return (str(verdict.get("kickoff_wat") or "9999"), -edge, -conf)


def plan_refresh_dedup(verdicts, *, include_candidates=False,
                       skip_event_ids=None, snapshot_id=None):
    """Group the refresh queue by event before spending any call.

    Returns market_ids for the batch listing, one group per
    unique event in fetch order (best waiter tier first, then
    kickoff, edge, confidence), and the dedup counts. Verdicts
    already priced by this snapshot, or in skip_event_ids (the
    batch tier already did them), spend no budget.
    """
    skip = set(skip_event_ids or ())
    groups, leg_keys = {}, set()
    leg_instances = 0
    for verdict in verdicts:
        if not isinstance(verdict, dict) or not verdict.get("eventId"):
            continue
        if verdict.get("eventId") in skip:
            continue
        if snapshot_id and verdict.get("odds_snapshot_id") == snapshot_id:
            continue
        if verdict.get("verdict") != "SELECTION" and \
                not include_candidates:
            continue
        identity = book_as(verdict)
        if not identity:
            continue
        leg_instances += 1
        try:
            leg_keys.add(exact_leg_key(
                verdict["eventId"], identity.get("market_name"),
                identity.get("specifier"),
                identity.get("selection_desc")))
        except ValueError:
            pass  # unidentifiable leg: grouped, priced nowhere here
        group = groups.setdefault(str(verdict["eventId"]),
                                  {"event_id": str(verdict["eventId"]),
                                   "waiters": [], "tier": 2})
        group["waiters"].append(verdict)
        group["tier"] = min(group["tier"], _tier(verdict))
    ordered = sorted(
        groups.values(),
        key=lambda g: (g["tier"],
                       min(_queue_priority(v) for v in g["waiters"]),
                       g["event_id"]))
    market_ids = list(SNAPSHOT_ALWAYS_MARKET_IDS)
    for group in ordered:
        for verdict in group["waiters"]:
            mid = book_as(verdict).get("market_id")
            if mid is not None and str(mid) not in market_ids:
                market_ids.append(str(mid))
    return {"market_ids": market_ids, "groups": ordered,
            "leg_instances": leg_instances,
            "unique_legs": len(leg_keys),
            "unique_events": len(ordered)}


def _usable(payload):
    if not isinstance(payload, dict):
        return False
    if payload.get("bizCode") == RATE_LIMIT_BIZ_CODE:
        return False
    data = payload.get("data")
    return isinstance(data, dict) and bool(data.get("markets"))


def execute_refresh_dedup(verdicts, batch_fn, fetch_fn, *,
                          budget=None, include_candidates=False,
                          skip_event_ids=None, snapshot_id=None,
                          deadline=None):
    """Supply one payload per verdict, fetching each event once.

    batch_fn(market_ids) -> ({eventId: (payload, retrieved_at)},
    requests), the existing fetch_listing_batch shape. Events the
    batch missed or left unusable fall back to fetch_fn(event_id)
    once per event, through the shared budget at P1 when given.
    A 429 anywhere stops the run: events not yet supplied stay
    pending and no further fetch is made. A 19411 fallback trips
    the breaker and leaves that event pending for the next run;
    it is never retried inside the cooldown and never priced.

    Returns stats plus supplied: [(verdict, payload, retrieved_at,
    source)] for the caller to price with _apply_payload, one
    exact-identity check per waiter.
    """
    plan = plan_refresh_dedup(
        verdicts, include_candidates=include_candidates,
        skip_event_ids=skip_event_ids, snapshot_id=snapshot_id)
    stats = {"leg_instances": plan["leg_instances"],
             "unique_legs": plan["unique_legs"],
             "unique_events": plan["unique_events"],
             "batch_requests": 0, "fallback_fetches": 0,
             "supplied_events": 0, "pending_event_ids": [],
             "stopped_429": False, "rate_limited": 0}
    supplied, done_events = [], set()
    by_event = {}
    if plan["groups"]:
        by_event, stats["batch_requests"] = batch_fn(plan["market_ids"])
        by_event = by_event or {}
    for group in plan["groups"]:
        got = by_event.get(group["event_id"]) or \
            by_event.get(_original_id(group))
        if got and _usable(got[0]):
            for verdict in group["waiters"]:
                supplied.append((verdict, got[0], got[1], "batch"))
            done_events.add(group["event_id"])
    for group in plan["groups"]:
        if group["event_id"] in done_events:
            continue
        if stats["stopped_429"]:
            stats["pending_event_ids"].append(group["event_id"])
            continue
        if budget is not None:
            try:
                budget.acquire(Priority.ACQUIRE_REFRESH,
                               deadline=deadline)
            except HardStop429:
                stats["stopped_429"] = True
                stats["pending_event_ids"].append(group["event_id"])
                continue
            except DeadlineExceeded:
                stats["pending_event_ids"].append(group["event_id"])
                continue
        stats["fallback_fetches"] += 1
        got = fetch_fn(_original_id(group))
        payload, retrieved_at = got if isinstance(got, tuple) \
            else (got, None)
        if isinstance(payload, dict) and \
                payload.get("http_status") == 429:
            if budget is not None:
                budget.breaker.trip_429()
            stats["stopped_429"] = True
            stats["pending_event_ids"].append(group["event_id"])
            continue
        if isinstance(payload, dict) and \
                payload.get("bizCode") == RATE_LIMIT_BIZ_CODE:
            if budget is not None:
                budget.breaker.trip(budget.now_fn())
            stats["rate_limited"] += 1
            stats["pending_event_ids"].append(group["event_id"])
            continue
        if _usable(payload):
            if budget is not None:
                budget.breaker.success()
            for verdict in group["waiters"]:
                supplied.append((verdict, payload, retrieved_at,
                                 "fallback"))
            done_events.add(group["event_id"])
        else:
            stats["pending_event_ids"].append(group["event_id"])
    stats["supplied_events"] = len(done_events)
    stats["supplied"] = supplied
    stats["plan"] = plan
    return stats


def _original_id(group):
    """Event id in its original type, for existing fetch callers."""
    return group["waiters"][0].get("eventId")
