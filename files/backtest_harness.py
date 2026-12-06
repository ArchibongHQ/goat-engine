#!/usr/bin/env python3
"""Backtest harness for G.O.A.T. — snapshot replay + walk-forward.

ORACLE import item 4 (harness half) — built 1 Dec 2026, staging in
~/workspace/daily-runs/2026-12-01/builds/item4/.

Two replay modes, kept strictly separate because they answer different
questions with different data:

(a) SportyBet-snapshot replay (``replay_snapshot``).
    Replays the combined-score ranking and slip rules over one run
    folder's raw snapshot (events.json + a verdicts file) and, when a
    results file exists, scores the outcome (hit rate, ROI overall and
    by odds band / market family). This is the ONLY replay that can ever
    speak about G.O.A.T.'s own prices, because it replays G.O.A.T.'s own
    SportyBet snapshot.

    ARCHIVE LIMIT, stated plainly: the snapshot archive is ONE day deep
    today (2026-12-01 is the only date folder; there are no results
    files anywhere yet — review finding H4). The harness works on a
    one-day archive now and grows as snapshots accumulate from the
    2 Dec run onward. Do not present a one-day replay as a backtest
    with history behind it: with no results file it reports the ranking
    reproduction only ("unscored — no results yet") and no ROI at all.

(b) football-data method-validation adapter
    (``football_data_method_validation``).
    Replays the Phase 2 mechanical rules over the football-data corpus
    (parsed.json / derived.json, via the existing backtest.py logic,
    imported — never modified) and reports calibration bands + the
    de-vig comparison (Avg closing vs B365 closing).

    LABELLED "method validation only" IN EVERY OUTPUT. The football-data
    corpus carries NO SportyBet odds — only Avg/Max/Betfair consensus
    closing odds — and covered only 26/180 fixtures on 1 Dec. It
    validates the ESTIMATION METHOD and calibrates the gate; it NEVER
    validates G.O.A.T.'s actual prices. Any output that mixed the two
    corpora would be a fabrication.

Walk-forward: as dated snapshots accumulate, ``replay_archive`` runs
``replay_snapshot`` over every date folder in order and concatenates the
scored rows, so the calibration table and the gate see a growing,
time-ordered population with no look-ahead (each day's board is scored
only against that day's results).

Stdlib only. No live calls, no booking, no invented data.
"""

import importlib.util
import json
import os
import sys

# Odds bands, same cut points as football_data/backtest.py.
ODDS_BANDS = [(1.01, 1.30, "1.01-1.30"), (1.30, 1.60, "1.30-1.60"),
              (1.60, 2.00, "1.60-2.00"), (2.00, 2.50, "2.00-2.50"),
              (2.50, 3.50, "2.50-3.50"), (3.50, float("inf"), "3.50+")]

VERDICTS_CANDIDATES = ("verdicts_v6_corrected.json", "verdicts.json")


def odds_band(price):
    if price is None:
        return "no-price"
    for lo, hi, label in ODDS_BANDS:
        if lo <= price < hi:
            return label
    return "no-price"


def _load_json(path):
    with open(path) as f:
        return json.load(f)


def _find_verdicts(run_dir):
    for name in VERDICTS_CANDIDATES:
        p = os.path.join(run_dir, name)
        if os.path.exists(p):
            return p
    return None


def replay_snapshot(run_dir, results_path=None, top_n=40, sharp_close=None):
    """Replay one run folder's snapshot.

    Reads events.json + the verdicts file (prefers
    verdicts_v6_corrected.json, falls back to verdicts.json), reproduces
    the combined-score ranking (top 10 / top 40, one leg per match) and,
    if a results file is present, scores it.

    Results file format: a JSON list of rows, each
    {"eventId": "sr:match:<digits>", "outcome": "W"|"L"|"P",
     "returned": <payout per 1 unit staked>} — "returned" may be omitted
    when outcome + odds are given (W pays the verdict odds, P pays 1.0,
    L pays 0.0). Rows for events with no verdict are ignored and
    counted under "results_unmatched".

    ``sharp_close`` (optional): a mapping {eventId: {"home":..,
    "draw":..,"away":..}} of sharp (Pinnacle) closing 1X2 odds, top
    leagues only, from item 5's sharp capture. When present, scored
    rows carry it as "sharp_close" — accepted and passed through only.
    No CLV is computed here (that lives in item 5's settle/learn
    path), no decision uses it, and the replay is identical with zero
    keys and no sharp data.

    Returns a dict with the ranking reproduction and, when scored, hit
    rate / ROI overall and by odds band and market family. When no
    results file exists, "scored" is False and no ROI is reported.
    """
    events_path = os.path.join(run_dir, "events.json")
    events = _load_json(events_path) if os.path.exists(events_path) else []
    verdicts_path = _find_verdicts(run_dir)
    verdicts = _load_json(verdicts_path) if verdicts_path else []
    selections = [v for v in verdicts if v.get("verdict") == "SELECTION"]
    no_bets = [v for v in verdicts if v.get("verdict") == "NO_BET"]
    ranked = sorted(selections,
                    key=lambda v: (v.get("combined_score") is not None,
                                   v.get("combined_score") or 0),
                    reverse=True)
    seen = set()
    ranked_unique = []
    for v in ranked:  # one leg per match
        if v.get("eventId") not in seen:
            seen.add(v.get("eventId"))
            ranked_unique.append(v)
    out = {
        "run_dir": run_dir,
        "archive_limit": (
            "ONE-DAY ARCHIVE: the snapshot archive is one day deep "
            "(2026-12-01 only; results files do not exist yet). This "
            "replay reproduces one day's ranking; it is not a backtest "
            "with history behind it. It grows as dated snapshots "
            "accumulate from the 2 Dec run."),
        "events": len(events),
        "verdicts_file": os.path.basename(verdicts_path) if verdicts_path else None,
        "verdicts": len(verdicts),
        "selections": len(selections),
        "no_bets": len(no_bets),
        "top_10": [v.get("eventId") for v in ranked_unique[:10]],
        "top_40": [v.get("eventId") for v in ranked_unique[:top_n]],
        "top_10_combined_odds": None,
        "top_40_combined_odds": None,
        "scored": False,
        "results_file": results_path,
    }
    for key, legs in (("top_10", ranked_unique[:10]),
                      ("top_40", ranked_unique[:top_n])):
        prod = 1.0
        ok = True
        for v in legs:
            o = v.get("odds")
            if not o or o <= 1.0:
                ok = False
                break
            prod *= o
        out[f"{key}_combined_odds"] = round(prod, 2) if ok else None

    if results_path is None:
        default = os.path.join(run_dir, "results.json")
        results_path = default if os.path.exists(default) else None
        out["results_file"] = results_path
    if results_path is None:
        out["scoring"] = ("unscored — no results file yet; ranking "
                          "reproduction only, no ROI reported.")
        return out

    rows = _load_json(results_path)
    if isinstance(rows, dict):
        rows = rows.get("rows") or rows.get("scored_rows") or []
    by_event = {r.get("eventId"): r for r in rows if r.get("eventId")}
    scored = []
    unmatched = 0
    for v in selections:
        r = by_event.get(v.get("eventId"))
        if r is None:
            continue
        outcome = str(r.get("outcome", "")).strip().upper()
        if "returned" in r and r["returned"] is not None:
            returned = float(r["returned"])
        elif outcome == "W":
            returned = float(v.get("odds") or 0.0)
        elif outcome == "P":
            returned = 1.0
        elif outcome == "L":
            returned = 0.0
        else:
            continue
        scored.append({"eventId": v.get("eventId"),
                       "market_family": v.get("market_family"),
                       "odds": v.get("odds"),
                       "outcome": outcome, "returned": returned,
                       "combined_score": v.get("combined_score"),
                       "sharp_close": (sharp_close or {}).get(v.get("eventId"))})
    unmatched = len([r for r in rows
                     if r.get("eventId") not in {v.get("eventId") for v in selections}])

    def score(subset):
        n = len(subset)
        if n == 0:
            return {"n": 0, "wins": 0, "pushes": 0, "hit_rate": None, "roi": None}
        wins = sum(1 for s in subset if s["outcome"] == "W")
        pushes = sum(1 for s in subset if s["outcome"] == "P")
        roi = (sum(s["returned"] for s in subset) - n) / n
        return {"n": n, "wins": wins, "pushes": pushes,
                "hit_rate": round(wins / n, 4), "roi": round(roi, 4)}

    by_band = {}
    for s in scored:
        by_band.setdefault(odds_band(s["odds"]), []).append(s)
    by_family = {}
    for s in scored:
        by_family.setdefault(s["market_family"] or "unknown", []).append(s)
    out["scored"] = True
    out["scored_rows"] = len(scored)
    out["results_unmatched"] = unmatched
    out["sharp_rows"] = sum(1 for s in scored if s.get("sharp_close"))
    out["overall"] = score(scored)
    out["by_odds_band"] = {k: score(v) for k, v in sorted(by_band.items())}
    out["by_market_family"] = {k: score(v) for k, v in sorted(by_family.items())}
    return out


def replay_archive(archive_root, results_dir=None):
    """Walk-forward replay over every dated snapshot folder, in order.

    Each day's board is scored only against that day's results (no
    look-ahead). Returns {"days": [per-day replay dicts], "scored_rows":
    total, "overall": {...}} — the concatenated scored population is
    what the calibration table and the significance gate consume.
    """
    days = []
    for name in sorted(os.listdir(archive_root)):
        d = os.path.join(archive_root, name)
        if not os.path.isdir(d) or not os.path.exists(os.path.join(d, "events.json")):
            continue
        rp = None
        if results_dir:
            cand = os.path.join(results_dir, f"results_{name}.json")
            rp = cand if os.path.exists(cand) else None
        days.append(replay_snapshot(d, results_path=rp))
    scored_rows = sum(d.get("scored_rows", 0) for d in days if d.get("scored"))
    return {"archive_root": archive_root,
            "days": days,
            "days_replayed": len(days),
            "scored_rows": scored_rows,
            "archive_limit": (
                "Walk-forward grows one day at a time from the 2 Dec run. "
                "Until results files exist, days replay unscored.")}


def football_data_method_validation(fd_dir, seasons=("2122", "2223", "2324",
                                                     "2425", "2526"),
                                    rules=None):
    """Method-validation adapter over the football-data corpus.

    Imports the existing backtest.py (never modifies it) and runs ONE
    ablation — all rules on — over the given seasons, then reports the
    calibration bands (implied-probability band: estimated mean vs
    actual win rate) and the de-vig comparison (fixture ROI at Avg
    closing vs B365 closing).

    METHOD VALIDATION ONLY: the football-data corpus carries NO SportyBet
    odds — only Avg/Max/Betfair consensus closing odds — and covered
    only 26/180 fixtures on 1 Dec. This validates the estimation method
    and calibrates the gate. It NEVER validates G.O.A.T.'s actual
    prices. That sentence is stamped on every output of this function.
    """
    label = ("METHOD VALIDATION ONLY — football-data odds are Avg/Max/"
             "Betfair consensus closing odds, NOT SportyBet prices. "
             "This corpus validates the estimation method and calibrates "
             "the gate; it NEVER validates G.O.A.T.'s actual prices.")
    backtest_path = os.path.join(fd_dir, "backtest.py")
    if not os.path.exists(backtest_path):
        return {"corpus": "football-data",
                "label": label,
                "status": "not_available",
                "reason": f"backtest.py not found in {fd_dir}"}
    spec = importlib.util.spec_from_file_location("fd_backtest", backtest_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["fd_backtest"] = mod
    spec.loader.exec_module(mod)
    raw_dir = os.path.join(fd_dir, "raw")
    data, fh_share = mod.load_seasons(raw_dir, list(seasons))
    base_rules = {"value_gate": True, "margin": 0.05, "corner_gap": 1.0,
                  "halves_data": True, "h2h": True, "shrinkage": True}
    if rules:
        base_rules.update(rules)
    res = mod.evaluate(data, fh_share, base_rules)
    s = mod.summarise(res)
    bands = {}
    for band, cell in sorted(s.get("band_calib", {}).items()):
        n = cell.get("n", 0)
        if not n:
            continue
        est = cell["est_sum"] / n
        actual = cell["wins"] / n
        bands[band] = {"n": n,
                       "mean_estimated": round(est, 4),
                       "actual_rate": round(actual, 4),
                       "gap_pts": round(100 * (est - actual), 1)}
    fixture = s.get("fixture_pick") or {}
    return {
        "corpus": "football-data",
        "label": label,
        "status": "ok",
        "seasons": list(seasons),
        "matches": s.get("counts", {}).get("matches"),
        "first_half_share": round(fh_share, 4),
        "fixture_pick": fixture,
        "de_vig_comparison": {
            "roi_avg_closing": fixture.get("roi_avg"),
            "roi_b365_closing": fixture.get("roi_b365"),
            "note": ("Avg closing is the primary price, B365 closing the "
                     "secondary; no Pinnacle anywhere in this corpus, per "
                     "the approved spec. Both are consensus closes, not "
                     "SportyBet prices."),
        },
        "calibration_bands": bands,
        "calibration": s.get("calibration", {}),
        "counts": s.get("counts", {}),
    }


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="G.O.A.T. backtest harness.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("replay", help="replay one run folder's snapshot")
    p.add_argument("run_dir")
    p.add_argument("--results", default=None)
    p.add_argument("--top-n", type=int, default=40)
    p.add_argument("--sharp-close", default=None,
                   help="optional JSON of sharp closing 1X2 odds, "
                        "keyed by eventId (passed through only, no CLV here)")
    p.add_argument("--out", default=None)
    p = sub.add_parser("archive", help="walk-forward replay over dated folders")
    p.add_argument("archive_root")
    p.add_argument("--results-dir", default=None)
    p.add_argument("--out", default=None)
    p = sub.add_parser("fd-validate",
                       help="football-data method validation (NOT G.O.A.T. prices)")
    p.add_argument("fd_dir")
    p.add_argument("--seasons", default="2122,2223,2324,2425,2526")
    p.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    if args.cmd == "replay":
        sharp = None
        if args.sharp_close:
            with open(args.sharp_close) as f:
                sharp = json.load(f)
        result = replay_snapshot(args.run_dir, results_path=args.results,
                                 top_n=args.top_n, sharp_close=sharp)
    elif args.cmd == "archive":
        result = replay_archive(args.archive_root, results_dir=args.results_dir)
    else:
        result = football_data_method_validation(
            args.fd_dir, seasons=tuple(args.seasons.split(",")))
    print(json.dumps(result, indent=1))
    if args.out:
        with open(args.out, "w") as f:
            json.dump(result, f, indent=1)
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
