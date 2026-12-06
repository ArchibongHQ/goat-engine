#!/usr/bin/env python3
"""Build consensus_<date>.json for a run folder (S6 input).

INTEGRATION (2 Dec 2026): this is NE3's build_consensus_2dec.py
generalised — same method, no hardcoded date or run folder. The S6
screen needs a consensus file (D1's consensus_line product). Until a
broader board exists (OddsPapi / Pinnacle), the consensus is built
from the two independent books the run actually captured, exactly as
NE3 did for 2 Dec:

  * SportyBet NG 1X2 (events.json, market id "1") — the book being
    screened, included as a member exactly as the 1 Dec fixture did;
  * MSport 1X2 (msport_comparison.json, "msport_1x2") — independent book.

Per book the 1X2 is de-vigged proportionally (p_i = (1/o_i)/sum(1/o_j));
the consensus fair probability per outcome is the MEDIAN across books
(2 books, so the mean of the two de-vigged probabilities); fair odds
are 1/p. n_books = 2, min_books = 2.

Honest limits (NE3, kept):
  * 2 books only — no Pinnacle, no OddsPapi board. The median of 2 is
    the mean, so SportyBet's own price pulls the consensus halfway
    toward itself: detectable edges are HALVED relative to a broad
    board. A leg that screens as an outlier here stands out even
    against a consensus that includes its own book.
  * SportyBet sister countries are NOT counted as books: same
    operator, near-identical prices — not independent books.
  * Fixtures with fewer than 2 books are skipped (load_consensus
    enforces the same gate); the script reports the skip count.

Pipeline step: run BEFORE the Goal Verifier (see PIPELINE_WIRING.md).
If the consensus cannot be built (missing msport file, no fixtures),
the script exits 1 and S6 stays disabled-safe — never a block.

Usage:
    python3 build_consensus.py --run-dir <run folder> [--date YYYY-MM-DD]
        [--out consensus_<date>.json]
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def devig_proportional(odds):
    inv = [1.0 / float(o) for o in odds]
    total = sum(inv)
    return [x / total for x in inv]


def build_consensus(run_dir, date):
    """(fixtures, skipped) from the run's own NG 1X2 + MSport 1X2."""
    with open(os.path.join(run_dir, "events.json")) as fh:
        events = json.load(fh)
    if isinstance(events, dict):
        events = events.get("events") or []
    with open(os.path.join(run_dir, "msport_comparison.json")) as fh:
        msport = json.load(fh)

    outcomes = ("Home", "Draw", "Away")
    fixtures = {}
    skipped = []
    for event in events:
        event_id = event.get("eventId")
        markets = ((event.get("odds") or {}).get("markets") or [])
        ng = None
        for market in markets:
            if str(market.get("id")) == "1":
                outs = market.get("outcomes") or {}
                try:
                    ng = [float(outs[o]) for o in outcomes]
                except (KeyError, TypeError, ValueError):
                    ng = None
                break
        ms = msport.get(event_id) or {}
        ms_1x2 = ms.get("msport_1x2") or {}
        try:
            ms_odds = [float(ms_1x2[o]) for o in outcomes]
        except (KeyError, TypeError, ValueError):
            ms_odds = None
        books = {}
        if ng is not None:
            books["sportybet_ng"] = ng
        if ms_odds is not None:
            books["msport"] = ms_odds
        if len(books) < 2:
            skipped.append(event_id)
            continue
        devigged = {name: devig_proportional(o)
                    for name, o in books.items()}
        fair_probs = {}
        fair_odds = {}
        for i, label in enumerate(outcomes):
            # Median across books (2 books, so the mean of the two
            # de-vigged probabilities).
            p = sum(devigged[b][i] for b in books) / len(books)
            fair_probs[label] = round(p, 6)
            fair_odds[label] = round(1.0 / p, 4)
        fixtures[event_id] = {
            "home": event.get("home"),
            "away": event.get("away"),
            "books": sorted(books),
            "book_odds": {name: {label: books[name][i]
                                 for i, label in enumerate(outcomes)}
                          for name in books},
            "method": "proportional",
            "n_books": len(books),
            "fair_probs": fair_probs,
            "fair_odds": fair_odds,
        }
    return fixtures, skipped


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build S6 consensus file for a run")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--date", default=None,
                    help="run date YYYY-MM-DD (default: run-dir basename)")
    ap.add_argument("--out", default=None,
                    help="output path (default: <run-dir>/consensus_<date>.json)")
    args = ap.parse_args(argv)
    date = args.date or os.path.basename(os.path.abspath(args.run_dir))
    out_path = args.out or os.path.join(
        args.run_dir, "consensus_%s.json" % date)
    from goat_verifier_p8 import load_consensus  # noqa: E402

    try:
        fixtures, skipped = build_consensus(args.run_dir, date)
    except (OSError, ValueError, KeyError) as exc:
        print("build_consensus: cannot build (%s: %s) — S6 stays disabled"
              % (type(exc).__name__, exc))
        return 1
    out = {
        "date": date,
        "method": "proportional",
        "min_books": 2,
        "source": ("GOAT Neural Engine consensus: SportyBet NG 1X2 "
                   "(events.json) + MSport 1X2 (msport_comparison.json), "
                   "proportional de-vig per book, median fair probs. "
                   "2 books only — no Pinnacle/OddsPapi board; "
                   "sister SportyBet countries excluded (same operator)."),
        "fixtures": fixtures,
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
    consensus, status = load_consensus(out_path, expected_date=date,
                                       min_books_floor=2)
    print("built %s: %d fixtures, %d skipped (< 2 books)"
          % (out_path, len(fixtures), len(skipped)))
    print("load_consensus status: %s (fixtures loaded: %d, skipped: %d)"
          % (status, len((consensus or {}).get("fixtures") or {}),
             (consensus or {}).get("skipped_count", -1) if consensus else -1))
    if skipped:
        print("skipped eventIds: %s" % skipped[:10])
    return 0 if status == "loaded" else 1


if __name__ == "__main__":
    raise SystemExit(main())
