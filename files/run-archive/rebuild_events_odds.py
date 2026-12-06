#!/usr/bin/env python3
"""Rebuild events.json odds blocks from repaired S4 cache (5 Dec 2026 recovery).

F-206: Stage 1 cached bizCode 19411 error bodies as good S4 responses, so
625/720 fixtures ended up marketless in events.json. repair_s4.py re-fetched
the poisoned fixtures into the raw cache (RUN/raw/odds/{mno}.json). This
script rebuilds ONLY the `odds` blocks of the marketless events from those
repaired cache files -- no network, no re-fetch, no other field touched.

It mirrors acquire.py Stage 1 (lines 236-275) EXACTLY for the flattening:
  - source cache: early fixtures read RAW/early_odds_{mno}.json (as Stage 1
    does); all others read RAW/odds/{mno}.json.
  - a cache file counts as good only if it is a dict with bizCode 10000 and
    a `data` dict (the same verified-good test repair_s4.py uses).
  - flattening: for each market in data.markets, outcomes {desc: float(odds)
    or None}; flat entry {id, name, desc, group, status, outcomes}.
  - odds block: {retrieved_at, source "sportybet:event", market_count,
    markets, market_names} -- retrieved_at is the cache file's mtime in
    TS() format (UTC ISO, Z suffix), i.e. when the good response was
    actually fetched. No `error` key on a rebuilt block.
  - a marketless event whose cache is still bad/missing is LEFT AS-IS
    (market_count 0, original error kept) and listed in still_poisoned.
  - a good response with markets == [] is a genuine empty: market_count 0,
    no error (same as Stage 1's success branch).

Safety:
  - run ONLY after repair_s4.py has finished (it holds events.json in
    memory; this box OOM-kills a second full load while it runs).
  - backs up events.json to events.json.pre-repair before writing.
  - verifies in-memory BEFORE writing: event count unchanged, eventId set
    unchanged, and 5 rebuilt blocks spot-checked against their raw cache
    (market_count == len(raw markets)).
  - writes events.json with indent=2 (same shape as acquire.py's dump) and
    a summary JSON rebuild_events_odds_summary.json.
  - exit 0 only if still_poisoned is empty; exit 1 otherwise (lists them).

Usage: GOAT_RUN_DIR=~/workspace/daily-runs/2026-12-05 python3 rebuild_events_odds.py
"""
import datetime
import json
import os
import shutil
import sys

RUN = os.environ.get("GOAT_RUN_DIR", os.path.expanduser("~/workspace/daily-runs/2026-12-05"))
RAW = os.path.join(RUN, "raw")
EVENTS = os.path.join(RUN, "events.json")
BACKUP = os.path.join(RUN, "events.json.pre-repair")
SUMMARY = os.path.join(RUN, "rebuild_events_odds_summary.json")


def ts_from_mtime(path):
    mtime = os.path.getmtime(path)
    return (datetime.datetime.fromtimestamp(mtime, datetime.timezone.utc)
            .isoformat(timespec="seconds").replace("+00:00", "Z"))


def load_raw_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def good_response(js):
    return (isinstance(js, dict) and js.get("bizCode") == 10000
            and isinstance(js.get("data"), dict)
            and isinstance(js["data"].get("markets"), list))


def flatten(data):
    """Stage 1 flattening, verbatim logic (acquire.py lines 259-271)."""
    flat = []
    for m in data.get("markets") or []:
        outs = {}
        for o in m.get("outcomes") or []:
            try:
                outs[o.get("desc", "")] = float(o.get("odds"))
            except (TypeError, ValueError):
                outs[o.get("desc", "")] = None
        flat.append({"id": m.get("id"), "name": m.get("name"),
                     "desc": m.get("desc"), "group": m.get("group"),
                     "status": m.get("status"), "outcomes": outs})
    return flat


def main():
    events = json.load(open(EVENTS, encoding="utf-8"))
    assert isinstance(events, list), "events.json is not a top-level list"
    ids_before = {e["eventId"] for e in events}
    n_before = len(events)

    rebuilt, genuine_empty, still_poisoned = [], [], []
    for ev in events:
        odds = ev.get("odds") or {}
        if odds.get("market_count", 0) != 0:
            continue
        mno = ev["eventId"].split(":")[-1]
        if ev.get("early_pass_done"):
            raw_path = os.path.join(RAW, f"early_odds_{mno}.json")
        else:
            raw_path = os.path.join(RAW, "odds", f"{mno}.json")
        js = load_raw_json(raw_path)
        if not good_response(js):
            still_poisoned.append(ev["eventId"])
            continue
        flat = flatten(js["data"])
        ev["odds"] = {"retrieved_at": ts_from_mtime(raw_path),
                      "source": "sportybet:event",
                      "market_count": len(flat), "markets": flat,
                      "market_names": [m["name"] for m in flat]}
        rebuilt.append(ev["eventId"])
        if len(flat) == 0:
            genuine_empty.append(ev["eventId"])

    # Verify in-memory before writing anything.
    assert len(events) == n_before, "event count changed!"
    assert {e["eventId"] for e in events} == ids_before, "eventId set changed!"
    # Spot-check 5 rebuilt blocks against their raw cache.
    checked = 0
    for ev in events:
        if ev["eventId"] in rebuilt[:5]:
            mno = ev["eventId"].split(":")[-1]
            raw_path = (os.path.join(RAW, f"early_odds_{mno}.json")
                        if ev.get("early_pass_done")
                        else os.path.join(RAW, "odds", f"{mno}.json"))
            js = load_raw_json(raw_path)
            assert js is not None and good_response(js)
            assert ev["odds"]["market_count"] == len(js["data"].get("markets") or []), \
                f"market_count mismatch on {ev['eventId']}"
            checked += 1
    assert checked == min(5, len(rebuilt)), "spot-check did not cover 5 blocks"

    shutil.copy2(EVENTS, BACKUP)
    with open(EVENTS, "w", encoding="utf-8") as f:
        json.dump(events, f, indent=2)
    summary = {"events_total": n_before, "rebuilt": len(rebuilt),
               "genuine_empty_markets": genuine_empty,
               "still_poisoned": still_poisoned,
               "marketless_remaining": sum(
                   1 for e in events if (e.get("odds") or {}).get("market_count", 0) == 0)}
    with open(SUMMARY, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"rebuild done: rebuilt={len(rebuilt)} genuine_empty={len(genuine_empty)} "
          f"still_poisoned={len(still_poisoned)} "
          f"marketless_remaining={summary['marketless_remaining']}")
    if still_poisoned:
        print("still-poisoned eventIds: " + ", ".join(still_poisoned))
    return 0 if not still_poisoned else 1


if __name__ == "__main__":
    sys.exit(main())
