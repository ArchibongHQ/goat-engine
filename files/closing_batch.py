#!/usr/bin/env python3
"""Closing capture from listing pages, per-event fallback kept.

Staging copy only (19 Dec 2026). Nothing here is merged or live.
No network: the page fetch is injected, so tests run offline.

Why: the closing driver fetches one event per call. A listing
page carries 100 events with the requested markets, chunked by
6 market ids, paced 1 call per 2.0s. 59 due events at 12 market
ids is 2 pages, not 59 calls.

Honest limit: a listing page carries only the markets asked for.
The closing driver captures the full book. Batch closing is a
full-book capture only when the caller passes the complete
market id list and says so. Otherwise it captures the needed
markets and the result says not_full_book, so nobody reads a
thin book as a full one. Events the listing misses stay on the
per-event fallback list. A 19411 page is never an empty page.
HTTP 429 stops everything: no fallback fetch after a 429.
"""
import math

from shared_budget import (LISTING_MARKET_CHUNK, LISTING_PAGE_SIZE,
                           OK_BIZ_CODES, RATE_LIMIT_BIZ_CODE,
                           DeadlineExceeded, HardStop429, Priority)


def plan_closing_listing(due_event_ids, market_ids,
                         chunk=LISTING_MARKET_CHUNK,
                         page_size=LISTING_PAGE_SIZE):
    """Chunk plan and the worst-case page count.

    Pages stop early when every due event is found or the page
    total is reached, so max_pages is a ceiling, not a promise.
    """
    due = list(dict.fromkeys(str(e) for e in due_event_ids if e))
    ids = [str(m) for m in dict.fromkeys(market_ids) if m is not None]
    chunks = [tuple(ids[i:i + chunk])
              for i in range(0, len(ids), chunk)]
    pages_per_chunk = math.ceil(len(due) / page_size) if due else 0
    return {"due": due, "market_ids": ids, "chunks": chunks,
            "max_pages": len(chunks) * pages_per_chunk,
            "per_event_calls_avoided": len(due)}


def _listing_events(payload):
    data = (payload or {}).get("data") or {}
    events = []
    for tourney in data.get("tournaments") or []:
        events.extend((tourney or {}).get("events") or [])
    events.extend(data.get("events") or [])
    return ([e for e in events if isinstance(e, dict)],
            data.get("totalNum"))


def _market_key(market):
    return (str(market.get("id")), str(market.get("name") or ""),
            str(market.get("specifier") or ""))


def _merge_event(prior, event, retrieved_at, conflicts):
    """Merge one listing event into the kept payload for its id.

    Markets dedup by id + name + specifier. The same market with
    different outcomes in two chunks is a conflict: drop that
    market and name it, never pick a price by arrival order.
    retrieved_at moves to the last chunk that contributed, so the
    stamp never claims the assembled book existed earlier.
    """
    markets = {}
    order = []
    if prior:
        for market in prior[0]["data"]["markets"]:
            markets[_market_key(market)] = market
            order.append(_market_key(market))
    for market in event.get("markets") or []:
        if not isinstance(market, dict) or market.get("id") is None:
            continue
        key = _market_key(market)
        if key in markets:
            if markets[key].get("outcomes") != market.get("outcomes"):
                conflicts.add(key)
                markets.pop(key)
                order.remove(key)
            continue
        if key in conflicts:
            continue
        markets[key] = market
        order.append(key)
    payload = {"bizCode": 10000,
               "data": {"markets": [markets[k] for k in order]}}
    return payload, retrieved_at


def fetch_closing_listing(due_event_ids, market_ids, page_fn,
                          budget, *, deadline=None,
                          max_attempts_per_page=4,
                          full_book=False,
                          complete_market_ids=False,
                          now_iso_fn=None):
    """{eventId: (payload, retrieved_at)} for due events found.

    page_fn(chunk_tuple, page_num) -> payload dict, optionally
    with http_status and retrieved_at. Every page attempt takes
    a P0 slot from the shared listing budget, retries included.
    19411 trips the global breaker and retries the same page
    after the cooldown, up to max_attempts_per_page. Other bad
    codes end that chunk. Missing due events are returned for
    the per-event fallback, except after a 429, when the caller
    must not fetch at all this run.
    """
    if full_book and not complete_market_ids:
        raise ValueError(
            "full-book closing needs the complete market id list; "
            "a needed-markets listing is not a full book")
    plan = plan_closing_listing(due_event_ids, market_ids)
    due = set(plan["due"])
    by_event, conflicts = {}, set()
    result = {"by_event": by_event, "missing": [], "requests": 0,
              "pages": 0, "conflicts": [], "stopped_429": False,
              "deadline_hit": False,
              "not_full_book": not full_book,
              "plan": plan}
    if not due or not plan["chunks"]:
        result["missing"] = sorted(due)
        return result
    for chunk in plan["chunks"]:
        page, seen = 1, 0
        while page <= 40:
            payload = None
            for _attempt in range(max_attempts_per_page):
                try:
                    budget.acquire(Priority.CLOSING_BOOKING,
                                   deadline=deadline)
                except DeadlineExceeded:
                    result["deadline_hit"] = True
                    result["missing"] = sorted(due - set(by_event))
                    result["conflicts"] = sorted(conflicts)
                    return result
                except HardStop429:
                    result["stopped_429"] = True
                    result["missing"] = sorted(due - set(by_event))
                    result["conflicts"] = sorted(conflicts)
                    return result
                result["requests"] += 1
                payload = page_fn(chunk, page)
                if isinstance(payload, dict) and \
                        payload.get("http_status") == 429:
                    budget.breaker.trip_429()
                    result["stopped_429"] = True
                    result["missing"] = sorted(due - set(by_event))
                    result["conflicts"] = sorted(conflicts)
                    return result
                if isinstance(payload, dict) and \
                        payload.get("bizCode") == RATE_LIMIT_BIZ_CODE:
                    # Never an empty page. Trip the breaker; the
                    # next acquire waits out the cooldown.
                    budget.breaker.trip(budget.now_fn())
                    payload = None
                    continue
                break
            if not isinstance(payload, dict) or \
                    payload.get("bizCode") not in OK_BIZ_CODES:
                break  # chunk failed; due events fall back per-event
            budget.breaker.success()
            result["pages"] += 1
            retrieved_at = payload.get("retrieved_at") or (
                now_iso_fn() if now_iso_fn else None)
            events, total = _listing_events(payload)
            if not events:
                break
            for event in events:
                eid = event.get("eventId")
                if not eid:
                    continue
                seen += 1
                if str(eid) not in due:
                    continue  # listing carries the whole day; keep due
                by_event[str(eid)] = _merge_event(
                    by_event.get(str(eid)), event, retrieved_at,
                    conflicts)
            if due <= set(by_event):
                break  # every due event found; stop paging this chunk
            if total and seen >= total:
                break
            page += 1
    result["missing"] = sorted(due - set(by_event))
    result["conflicts"] = sorted(conflicts)
    return result
