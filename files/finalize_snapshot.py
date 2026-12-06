#!/usr/bin/env python3
"""Finalize the PRELIMINARY snapshot JSON from disk state.

Used ONLY if prep_snapshot_odds.py is stopped before it completes
(e.g. the 01:45 WAT hard stop ahead of the 02:00 run, or a VM restart
killing it): rebuilds snapshot_odds_2026-12-06.json from fixtures.json
+ the valid cached bodies in raw/odds/ — never inventing a value.
A fixture with no valid cached body is recorded as an error row
("not fetched in prep window"), never faked.
Run: python3 finalize_snapshot.py [--dry-run]  (cwd = run folder)
  --dry-run writes /tmp/snapshot_dryrun_2026-12-06.json instead.
"""
import json, os, sys
from datetime import datetime, timezone

WORK = os.environ.get("GOAT_RUN_DIR") or "/home/hatch/workspace/daily-runs/2026-12-06"
DATE = "2026-12-06"
TS = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
SB_BIZCODE_OK = 10000

def load_raw_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None

def market_count(js):
    if not isinstance(js, dict):
        return None
    if js.get("bizCode") not in (None, SB_BIZCODE_OK):
        return None
    data = js.get("data")
    if not data:
        return None
    return len(data.get("markets") or [])

def main():
    dry = "--dry-run" in sys.argv
    fixtures = json.load(open(os.path.join(WORK, "fixtures.json"), encoding="utf-8"))
    rows, failures = [], []
    totals = {"attempted": 0, "with_odds": 0, "zero_markets": 0, "failed": 0,
              "bizCode_19411_exhausted": 0, "skipped_early_pass_window": 0}
    for ev in fixtures:
        eid = ev["eventId"]
        base = {"eventId": eid, "ko": ev.get("ko"), "league": ev.get("league"),
                "home": ev.get("home"), "away": ev.get("away")}
        if ev.get("early_pass_window"):
            totals["skipped_early_pass_window"] += 1
            rows.append({**base, "skipped": "early_pass_window"})
            continue
        mno = eid.split(":")[-1]
        path = os.path.join(WORK, "raw", "odds", f"{mno}.json")
        totals["attempted"] += 1
        mc = market_count(load_raw_json(path)) if os.path.exists(path) else None
        if mc is None:
            totals["failed"] += 1
            err = "not fetched in prep window (bizCode 19411 rate-limit storm; 02:00 run re-fetches)"
            failures.append({"eventId": eid, "error": err})
            rows.append({**base, "error": err})
        else:
            if mc == 0:
                totals["zero_markets"] += 1
            else:
                totals["with_odds"] += 1
            rows.append({**base, "market_count": mc})
    out = {"preliminary": True,
           "date": DATE,
           "generated_at_utc": TS(),
           "note": "PRELIMINARY first odds snapshot (prep job), finalized from "
                   "disk state after the fetcher was stopped early. Final odds "
                   "are re-fetched by the 02:00 run's odds pass 1.",
           "fixtures_in_fixtures_json": len(fixtures),
           "totals": totals,
           "failures": failures,
           "rows": rows}
    dest = ("/tmp/snapshot_dryrun_2026-12-06.json" if dry
            else os.path.join(WORK, f"snapshot_odds_{DATE}.json"))
    tmp = dest + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, dest)
    print(f"wrote {dest}: {totals}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
