"""Corners coverage SHADOW log (record-only, F-328, 11 Dec 2026).

Audit 6: corner selections were only team Over 3.5 -- total lines,
corner handicaps, 1X2, ranges and team 2.5/5.5 were offered but never
priced in the live pool. This logs EVERY offered corner market priced
from one NB distribution per team (corners_pricing.
price_all_corner_markets; Yip et al. compound-Poisson corners,
variance/mean 1.1856; SmartBet/FootInsights practitioner NB models).

RECORD-ONLY CONTRACT: NB proof bar still fails (held-out ROI -4.4%,
fair CLV -7.2%), so new markets never select/book/ship; rows carry no
in_set/selectable field, no analysis driver imports this module, and
the existing selectable corners path is unchanged. Daily rows feed the
January retest (>=7 held days, Brier<=implied, ROI>=0, fair CLV>=0).
Inventory note: corners were offered on 23/189 fixtures 11 Dec -- the
detail fetch already runs per fixture, so widening is book-side; the
log header records offered-fixture count daily so the constraint is
visible, and acquire.py records corners_market_count per fixture.
"""

import argparse
import json
import os
import sys

import corners_pricing as cp

LOG_NAME = "corners_coverage_shadow.jsonl"


def _corners_markets(event):
    """{market name: {outcome: odds}} for corners markets only."""
    out = {}
    for market in ((event.get("odds") or {}).get("markets")) or []:
        name = market.get("name") or ""
        if "Corner" not in name:
            continue
        book = out.setdefault(name, {})
        outcomes = market.get("outcomes") or {}
        if isinstance(outcomes, dict):
            for desc, odds in outcomes.items():
                if isinstance(odds, (int, float)):
                    book[desc] = odds
        else:
            for outcome in outcomes:
                if isinstance(outcome, dict):
                    desc = outcome.get("desc") or outcome.get("name")
                    odds = outcome.get("odds")
                    if desc and isinstance(odds, (int, float)):
                        book[desc] = odds
    return out


def _load_json(path):
    if os.path.exists(path):
        with open(path) as fh:
            return json.load(fh)
    if os.path.exists(path + ".gz"):
        import gzip
        with gzip.open(path + ".gz", "rt") as fh:
            return json.load(fh)
    return None


def shadow_rows(event_id, markets, ngr):
    rows = cp.price_all_corner_markets(markets, ngr)
    for r in rows:
        r["eventId"] = event_id
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Record-only corners coverage shadow log. "
                    "Never selects, books or ships.")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--date", default=None)
    args = ap.parse_args(argv)
    enrichment = _load_json(os.path.join(args.run_dir,
                                         "enrichment_v2.json")) or {}
    events = _load_json(os.path.join(args.run_dir, "events.json")) or []
    rows, offered = [], 0
    for event in events:
        markets = _corners_markets(event)
        if markets:
            offered += 1
        ngr = (enrichment.get(event.get("eventId")) or {}).get(
            "non_goal_rates")
        rows.extend(shadow_rows(event.get("eventId"), markets, ngr))
    path = os.path.join(args.run_dir, LOG_NAME)
    meta = dict(record_only=True, kind="corners_coverage_shadow",
                date=args.date, rows=len(rows),
                fixtures=len({r["eventId"] for r in rows}),
                corners_offered_fixtures=offered,
                total_fixtures=len(events),
                would_select=sum(1 for r in rows
                                 if r.get("would_select")),
                note="record-only; new corner markets never "
                     "select/book/ship until NB proof passes "
                     "(January retest bar)")
    with open(path, "w") as fh:
        fh.write(json.dumps(meta) + "\n")
        for row in rows:
            fh.write(json.dumps(row) + "\n")
    print("corners coverage shadow: %d rows, %d fixtures, corners "
          "offered %d/%d -> %s"
          % (len(rows), meta["fixtures"], offered, len(events), path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
