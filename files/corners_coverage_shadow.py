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
import fixture_stream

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
    # F-337: stream both inputs. Whole-loading 774MB events.json +
    # enrichment OOM-killed this shadow on 12 Dec (123 fixtures
    # offered corners, no shadow day banked).
    rates = fixture_stream.load_non_goal_rates(
        os.path.join(args.run_dir, "enrichment_v2.json"))
    path = os.path.join(args.run_dir, LOG_NAME)
    tmp = path + ".rows.tmp"
    offered = total = nrows = would = 0
    tvt = {"total": 0, "team": 0, "none": 0}
    tvt_total_ev_pos = tvt_team_ev_pos = 0
    fixtures = set()
    with open(tmp, "w") as fh:
        for event in fixture_stream.iter_json_array(
                os.path.join(args.run_dir, "events.json")):
            if not isinstance(event, dict):
                continue
            total += 1
            markets = _corners_markets(event)
            if markets:
                offered += 1
            for row in shadow_rows(event.get("eventId"), markets,
                                   rates.get(event.get("eventId"))):
                fh.write(json.dumps(row) + "\n")
                nrows += 1
                fixtures.add(row["eventId"])
                would += 1 if row.get("would_select") else 0
                if row.get("kind") == "corners_total_vs_team":
                    tvt[row.get("shadow_nb_ev_winner") or "none"] += 1
                    if (row.get("best_total") or {}).get("ev_pts", 0) > 0:
                        tvt_total_ev_pos += 1
                    if (row.get("best_team") or {}).get("ev_pts", 0) > 0:
                        tvt_team_ev_pos += 1
    failure = None
    if offered > 0 and nrows == 0:
        failure = ("corners_shadow_zero_rows: corners offered on %d "
                   "fixtures but shadow wrote 0 rows" % offered)
    meta = dict(record_only=True, kind="corners_coverage_shadow",
                date=args.date, rows=nrows, fixtures=len(fixtures),
                corners_offered_fixtures=offered, total_fixtures=total,
                would_select=would, failure=failure,
                total_vs_team_shadow=dict(
                    winner_counts=tvt,
                    best_total_ev_positive=tvt_total_ev_pos,
                    best_team_ev_positive=tvt_team_ev_pos),
                nb_flag_enabled=cp.enabled(),
                proof_bar=cp.PROOF_BAR,
                note="record-only; new corner markets never "
                     "select/book/ship until NB proof passes "
                     "(January retest bar)")
    with open(path, "w") as out:
        out.write(json.dumps(meta) + "\n")
        with open(tmp) as fh:
            while True:
                chunk = fh.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
    os.unlink(tmp)
    print("corners coverage shadow: %d rows, %d fixtures, corners "
          "offered %d/%d -> %s"
          % (nrows, len(fixtures), offered, total, path))
    if failure:
        print("FAILURE %s" % failure, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
