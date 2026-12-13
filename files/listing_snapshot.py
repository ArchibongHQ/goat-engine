"""Listing odds snapshot + freshness cross-check (audit fix 7, 13 Dec 2026).

The sweep requests 9 market ids on the pcUpcomingEvents listing
(1,18,10,29,11,26,36,14,60100) and used to discard the returned
``markets[]`` odds, keeping only ``totalMarketSize``. Those listing
prices are the freshest odds of the run (sweep time), while detail
odds are often prep-cache age. This module keeps the snapshot in a
compact flattened shape and cross-checks the detail inventory
against it: a moved price means the detail body predates (or
postdates) the listing -- recorded honestly on the event, never
used to overwrite detail odds (booking re-checks live anyway).

Pure functions, no I/O: sweep.py and acquire.py are scripts, so the
testable logic lives here.
"""

__all__ = ["flatten_listing_markets", "listing_freshness_check",
           "listing_market_count"]

# A relative move beyond this is a real price change, not float noise.
_MOVE_EPS = 1e-9


def flatten_listing_markets(ev):
    """Listing event -> compact snapshot list (one dict per market).

    Keeps id/name/desc/specifier/status/lastOddsChangeTime and
    outcomes as {desc: odds float}; outcomes the book marks inactive
    (isActive == 0) are named in ``inactive_outcomes`` so a stale or
    suspended listing price is never mistaken for a live one.
    Returns [] when the event carries no listing markets.
    """
    snap = []
    for m in (ev or {}).get("markets") or []:
        if not isinstance(m, dict):
            continue
        outs, inactive = {}, []
        for o in m.get("outcomes") or []:
            if not isinstance(o, dict):
                continue
            desc = o.get("desc", "")
            try:
                outs[desc] = float(o.get("odds"))
            except (TypeError, ValueError):
                outs[desc] = None
            if o.get("isActive") == 0:
                inactive.append(desc)
        snap.append({"id": m.get("id"), "name": m.get("name"),
                     "desc": m.get("desc"),
                     "specifier": m.get("specifier"),
                     "status": m.get("status"),
                     "lastOddsChangeTime": m.get("lastOddsChangeTime"),
                     "outcomes": outs,
                     "inactive_outcomes": inactive})
    return snap


def _key(m):
    return (str(m.get("id")), m.get("specifier") or "")


def listing_freshness_check(snapshot, detail_markets):
    """Compare listing snapshot prices against flattened detail markets.

    Markets match on (id, specifier); when the detail side has no
    specifier (pre-specifier flatten) an id-only match is used only
    if that id is unique on both sides. Returns None when there is
    no snapshot to check against (early-pass fixtures, old
    fixtures.json) -- absence is recorded as absence, never as
    "fresh". Otherwise {compared_outcomes, moved_outcomes,
    max_rel_move, detail_differs_from_listing, moved: [...]} with
    moved capped at 10 entries for the event record.
    """
    if not snapshot:
        return None
    detail = [m for m in (detail_markets or []) if isinstance(m, dict)]
    by_key = {}
    id_counts = {}
    for m in detail:
        by_key.setdefault(_key(m), m)
        id_counts[str(m.get("id"))] = id_counts.get(str(m.get("id")), 0) + 1
    snap_id_counts = {}
    for m in snapshot:
        snap_id_counts[str(m.get("id"))] = \
            snap_id_counts.get(str(m.get("id")), 0) + 1
    compared = moved = 0
    max_rel = 0.0
    moved_rows = []
    for sm in snapshot:
        dm = by_key.get(_key(sm))
        if dm is None and id_counts.get(str(sm.get("id"))) == 1 \
                and snap_id_counts.get(str(sm.get("id"))) == 1:
            dm = by_key.get((str(sm.get("id")), "")) or next(
                (m for m in detail if str(m.get("id")) == str(sm.get("id"))),
                None)
        if dm is None:
            continue
        d_outs = dm.get("outcomes") or {}
        for desc, price in (sm.get("outcomes") or {}).items():
            d_price = d_outs.get(desc)
            if price is None or d_price is None:
                continue
            compared += 1
            rel = abs(d_price - price) / price if price else 0.0
            if rel > _MOVE_EPS:
                moved += 1
                max_rel = max(max_rel, rel)
                if len(moved_rows) < 10:
                    moved_rows.append({
                        "market_id": sm.get("id"), "name": sm.get("name"),
                        "specifier": sm.get("specifier"), "outcome": desc,
                        "listing_odds": price, "detail_odds": d_price})
    return {"compared_outcomes": compared, "moved_outcomes": moved,
            "max_rel_move": round(max_rel, 6),
            "detail_differs_from_listing": bool(moved),
            "moved": moved_rows,
            "note": ("detail odds differ from the fresh listing "
                     "snapshot on %d/%d compared outcomes; detail "
                     "body may be prep-cache age" % (moved, compared))
                    if moved else
                    "detail odds match the listing snapshot on all "
                    "%d compared outcomes" % compared}


def listing_market_count(ev):
    """Listing market count from any fixture-record shape.

    fixtures.json (sweep) carries it as ``markets`` (an int);
    events.json (acquire combine) renames it ``marketCount_listing``;
    the raw listing event calls it ``totalMarketSize``. The Stage-1
    empty-detail retry keyed only on ``marketCount_listing``, which
    does not exist yet at Stage 1 -- the retry never fired (audit
    fix 7). A list-valued ``markets`` is a snapshot, not a count.
    """
    if not isinstance(ev, dict):
        return 0
    for key in ("marketCount_listing", "totalMarketSize", "markets"):
        v = ev.get(key)
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)):
            return int(v)
    return 0
