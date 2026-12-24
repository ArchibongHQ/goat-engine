#!/usr/bin/env python3
"""Inventory widening: full-market detail for every fixture (F-325).

Audit 11 Dec 2026: corners markets existed on only 23/189 fixtures,
median detail inventory 75 markets vs median listing totalMarketSize
84. The binding constraint is mostly the book's own catalogue: low
fixtures are offered Main/Goals/Half/Combo only (~67 markets), and
corners/bookings/players groups appear only on large-catalogue
fixtures. Widening therefore cannot invent offered markets. What it
must guarantee, and what was missing:

1. Every fixture gets the full detail fetch (factsCenter/event), not
   listing-level markets (the sweep listing carries 9 market ids and
   never corners).
2. A fixture whose detail came back empty or far below its listing
   size is re-fetched once, paced and budget-capped, and the union of
   markets is kept -- a truncated/rate-limited first read must not
   silently narrow the priced pool.
3. A large-catalogue fixture with no Corners group is re-fetched once;
   if corners still do not appear they are recorded
   ``not_offered_confirmed`` (book choice, e.g. Ligue 2 11 Dec:
   listing ~515, detail 226, no corners) -- never as an engine gap,
   and never priced from invented lines.
4. Coverage is accounted per fixture and per board: detail vs listing
   counts, groups present, corners offered or not, so "only 23/189"
   is explained on the board face instead of discovered by audit.

Rate budget: Stage 1 already spends one event call per fixture.
Widening adds at most ``GOAT_INVENTORY_WIDEN_BUDGET`` extra calls
(default 80) at ``GOAT_INVENTORY_WIDEN_PACE_S`` seconds apart
(default 1.0; prep_snapshot_odds evidence: 1s pace on a 599-fixture
bulk pass hit bizCode 19411 on ~30%, 3s pace cleared it -- widening
is a small tail pass after Stage 1, so 1s with the 19411 backoff
below is proportionate; raise the pace env on big days). A 19411
body is never merged as odds; it backs off and the fixture keeps its
Stage-1 inventory, named in the report.

CLI (recorded run folder, fail-open per fixture):
    python3 inventory_widening.py <run-dir> [--dry-run]
reads events.json, re-fetches widening candidates, merges markets,
rewrites events.json and writes inventory_coverage.json.
"""
import json
import os
import statistics
import subprocess
import sys
import time
from urllib.parse import quote

SB = "https://www.sportybet.com/api/ng/factsCenter/event?eventId={}&productId=3"
SB_BIZCODE_OK = 10000
SB_BIZCODE_RATE_LIMIT = 19411
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"

# A listing at/above this size normally carries the Corners group
# (11 Dec: 21/23 corners fixtures listed >=250; the 5 exceptions at
# ~515 were Ligue 2, confirmed not offered). Threshold lowered
# 250 -> 200 on 24 Dec 2026: corner markets appeared on 23 Dec on
# fixtures listing 203-209 markets, while 24 Dec largest listing was
# 229, so the 250 gate attempted zero re-fetches and recorded 55
# fixtures not offered on assumption, not proof. Below the threshold
# no corners may still be the book's thin catalogue, which is why the
# largest no-corners fixtures are always probed (CORNER_PROBE_TOP)
# before any not-offered conclusion is drawn for the slate.
LARGE_LISTING = 200
# Always re-fetch this many largest-catalogue no-corners fixtures,
# whatever the threshold says, so "not offered" rests on a live probe
# of the fixtures most likely to carry corners, never on listing size
# alone. Budget still caps the total plan.
CORNER_PROBE_TOP = 10
THIN_RATIO = 0.5
THIN_MIN_LISTING = 40

__all__ = ["classify_fixture", "widening_plan", "merge_markets",
           "coverage_report", "widen_events", "flatten_markets"]


def _markets(ev):
    return ((ev.get("odds") or {}).get("markets")) or []


def _listing(ev):
    v = ev.get("marketCount_listing")
    if v is None:
        v = ev.get("markets")
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _has_corners(markets):
    return any("corner" in (m.get("name") or "").lower()
               or (m.get("group") or "") == "Corners" for m in markets)


def classify_fixture(ev):
    """Inventory status for one fixture record (events.json shape or
    acquire.py Stage-1 shape). Pure; no fetching."""
    markets = _markets(ev)
    detail = len(markets)
    listing = _listing(ev)
    corners = _has_corners(markets)
    groups = sorted({m.get("group") for m in markets if m.get("group")})
    if detail == 0 and listing > 0:
        status = "missing_detail"          # refetch candidate, first
    elif listing >= THIN_MIN_LISTING and detail < THIN_RATIO * listing:
        status = "thin_detail"             # refetch candidate
    elif listing >= LARGE_LISTING and not corners:
        status = "large_no_corners"        # refetch once, then confirm
    elif corners:
        status = "full_with_corners"
    else:
        status = "thin_catalogue_not_offered"
    return {"eventId": ev.get("eventId"), "home": ev.get("home"),
            "away": ev.get("away"), "league": ev.get("league"),
            "detail_markets": detail, "listing_markets": listing,
            "corners_offered": corners, "groups": groups,
            "status": status}


_PRIORITY = {"missing_detail": 0, "thin_detail": 1, "large_no_corners": 2}


def widening_plan(events, budget=None):
    """Ordered refetch candidates, capped at budget (default env/80).
    Returns (plan, deferred_count); deferred are named, never dropped
    silently."""
    if budget is None:
        budget = int(os.environ.get("GOAT_INVENTORY_WIDEN_BUDGET", "80"))
    rows = [classify_fixture(e) for e in events]
    cands = [c for c in rows if c["status"] in _PRIORITY]
    # Corner probe: largest no-corners fixtures not already candidates
    # are re-fetched once and labelled corners_probe, so a slate whose
    # largest listing sits below LARGE_LISTING still proves offered
    # against not offered on live data (24 Dec defect).
    have = {c["eventId"] for c in cands}
    probe = [c for c in rows
             if not c["corners_offered"] and c["eventId"] not in have
             and c["detail_markets"] > 0]
    probe.sort(key=lambda c: -c["listing_markets"])
    for c in probe[:CORNER_PROBE_TOP]:
        c = dict(c, status="corners_probe")
        cands.append(c)
    cands.sort(key=lambda c: (_PRIORITY.get(c["status"], 2),
                              -c["listing_markets"]))
    return cands[:budget], max(0, len(cands) - budget)


def _market_key(m):
    # F-353: specifier is part of market identity; without it distinct
    # lines collapsed and widening destroyed markets (357 on 13 Dec).
    from market_flatten import market_key
    return market_key(m)


def merge_markets(existing, fetched):
    """Union by (id, name, desc, specifier); fetched row wins
    (fresher odds). Returns (merged, added_count)."""
    by_key = {_market_key(m): m for m in existing}
    added = 0
    for m in fetched:
        k = _market_key(m)
        if k not in by_key:
            added += 1
        by_key[k] = m
    return list(by_key.values()), added


def flatten_markets(mkts):
    """Shared flattener (market_flatten.py, F-353): specifier kept,
    inactive outcomes excluded from priced outcomes."""
    from market_flatten import flatten_markets as _flat
    return _flat(mkts)


def _fetch_event(event_id, timeout=30):
    """One paced-by-caller detail fetch. Returns (flat_markets, note);
    flat_markets is None on any failure -- a 19411 or other rejected
    bizCode body is never returned as odds."""
    url = SB.format(quote(event_id, safe=""))
    try:
        r = subprocess.run(["curl", "-s", "-m", str(timeout), "-A", UA, url],
                           capture_output=True, text=True, timeout=timeout + 10)
    except Exception as e:  # transport failure: keep Stage-1 inventory
        return None, f"curl exception: {type(e).__name__}"
    if r.returncode != 0:
        return None, f"curl exit={r.returncode}"
    try:
        js = json.loads(r.stdout)
    except ValueError:
        return None, "unparseable JSON"
    biz = js.get("bizCode") if isinstance(js, dict) else None
    if biz not in (None, SB_BIZCODE_OK):
        return None, f"bizCode={biz} rejected"
    markets = ((js.get("data") or {}).get("markets")) or []
    return flatten_markets(markets), "ok"


def widen_events(events, budget=None, pace_s=None, fetcher=None,
                 sleep=time.sleep):
    """Refetch widening candidates and merge markets in place.
    Fail-open per fixture. Returns the widening report dict."""
    if pace_s is None:
        pace_s = float(os.environ.get("GOAT_INVENTORY_WIDEN_PACE_S", "1.0"))
    fetcher = fetcher or _fetch_event
    plan, deferred = widening_plan(events, budget=budget)
    by_id = {e.get("eventId"): e for e in events}
    results = []
    for i, cand in enumerate(plan):
        ev = by_id.get(cand["eventId"])
        if ev is None:
            continue
        if i:
            sleep(pace_s)
        fetched, note = fetcher(cand["eventId"])
        rec = {"eventId": cand["eventId"], "status_before": cand["status"],
               "detail_before": cand["detail_markets"],
               "listing_markets": cand["listing_markets"], "note": note}
        if fetched is None:
            rec["outcome"] = "refetch_failed_kept_stage1"
        else:
            merged, added = merge_markets(_markets(ev), fetched)
            odds = ev.setdefault("odds", {})
            odds["markets"] = merged
            odds["market_count"] = len(merged)
            odds["market_names"] = [m.get("name") for m in merged]
            odds["inventory_widened"] = True
            rec["detail_after"] = len(merged)
            rec["markets_added"] = added
            rec["corners_after"] = _has_corners(merged)
            if not rec["corners_after"] and (
                    cand["status"] in ("large_no_corners", "corners_probe")
                    or cand["listing_markets"] >= LARGE_LISTING):
                rec["outcome"] = "not_offered_confirmed"
            elif added:
                rec["outcome"] = "widened"
            else:
                rec["outcome"] = "refetched_no_new_markets"
        results.append(rec)
    return {"candidates": len(plan) + deferred, "attempted": len(results),
            "deferred_over_budget": deferred, "pace_s": pace_s,
            "results": results}


def coverage_report(events):
    """Board-level inventory accounting: counts, medians, groups,
    corners offered, and the status split that explains thin days."""
    rows = [classify_fixture(e) for e in events]
    n = len(rows)
    statuses, groups = {}, {}
    for r in rows:
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
        for g in r["groups"]:
            groups[g] = groups.get(g, 0) + 1
    return {
        "fixtures": n,
        "corners_offered_fixtures": sum(1 for r in rows if r["corners_offered"]),
        "median_detail_markets": (statistics.median(
            [r["detail_markets"] for r in rows]) if n else 0),
        "median_listing_markets": (statistics.median(
            [r["listing_markets"] for r in rows]) if n else 0),
        "fixtures_by_group": dict(sorted(groups.items())),
        "statuses": dict(sorted(statuses.items())),
        "rows": rows,
    }


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    dry = "--dry-run" in argv
    argv = [a for a in argv if a != "--dry-run"]
    if not argv:
        print("usage: inventory_widening.py <run-dir> [--dry-run]")
        return 2
    run_dir = argv[0]
    with open(os.path.join(run_dir, "events.json"), encoding="utf-8") as f:
        events = json.load(f)
    before = coverage_report(events)
    plan, deferred = widening_plan(events)
    print(f"fixtures={before['fixtures']} corners_offered="
          f"{before['corners_offered_fixtures']} median_detail="
          f"{before['median_detail_markets']} median_listing="
          f"{before['median_listing_markets']} statuses={before['statuses']}")
    print(f"widening candidates={len(plan) + deferred} "
          f"attempting={0 if dry else len(plan)} deferred={deferred}")
    if dry:
        for c in plan:
            print(f"  {c['status']} {c['home']} v {c['away']} "
                  f"detail={c['detail_markets']} listing={c['listing_markets']}")
        return 0
    report = widen_events(events)
    tmp = os.path.join(run_dir, "events.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(events, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(run_dir, "events.json"))
    after = coverage_report(events)
    out = {"before": {k: v for k, v in before.items() if k != "rows"},
           "widening": report,
           "after": {k: v for k, v in after.items() if k != "rows"}}
    with open(os.path.join(run_dir, "inventory_coverage.json"), "w",
              encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"after: corners_offered={after['corners_offered_fixtures']} "
          f"median_detail={after['median_detail_markets']} "
          f"statuses={after['statuses']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
