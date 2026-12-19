#!/usr/bin/env python3
"""Shadow compare: baseline per-event calls vs batch listing calls.

Reads a run folder verdicts.json, counts unique events and market
ids, reports calls and modelled time at proven pace. No network,
no pick changes, writes only the shadow report it is asked for.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import accel_budget as ab


def shadow(run_dir):
    verdicts = json.load(open(os.path.join(run_dir, "verdicts.json")))
    rows = verdicts if isinstance(verdicts, list) else verdicts.get("verdicts", [])
    events, markets = set(), set()
    for r in rows:
        eid = r.get("eventId") or r.get("event_id") or r.get("fixture_id")
        if eid:
            events.add(str(eid))
        mid = r.get("market_id") or r.get("marketId")
        if mid:
            markets.add(str(mid))
    n = len(events)
    pages = ab.listing_pages(n, sorted(markets) or ["1"])
    return {
        "unique_events": n,
        "market_ids": len(markets),
        "baseline_calls": n,
        "batch_calls": pages,
        "call_cut_x": round(n / pages, 2) if pages else None,
        "batch_modelled_s_at_2s_pace_4s_page": (pages - 1) * 2.0 + 4.0 if pages else 0,
        "rate": "listing 1 call per 2.0s, proven, never faster",
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    args = ap.parse_args()
    print(json.dumps(shadow(args.run_dir), indent=1))
