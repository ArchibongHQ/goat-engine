#!/usr/bin/env python3
"""Rolling 7-day / 30-day reader for the Nightly Scorecard (5 Dec 2026).

Reads past days' final scores.json files under a daily-runs root and
aggregates them. Rules, per the scorecard plan:

- FINAL morning numbers only: only days STRICTLY BEFORE the target date
  are read, never the target day itself (its numbers are partial until
  the morning scoring settles them).
- Missing days are skipped and listed in "days_missing", never invented.
- A missing or corrupt scores.json is skipped, never a crash: the day
  lands in "days_missing" and the reader carries on.
- Aggregates reuse each day's summary.overall (the canonical final
  numbers) when present and recompute hit rate / ROI from the summed
  counts, never by averaging rounded per-day rates. When a day has no
  summary, the overall is recomputed from its picks.
- mean_clv is the SportyBet headline tier of clv.clv_record over
  headline picks as shipped (B37): the same denominator and tier
  split as the website feed, recomputed from per-pick rows, never
  pooled across tiers and never read from a cached summary mean.
  "mean_clv" is reported in PERCENT (the number the board prints,
  e.g. 0.33 means +0.33%); "mean_clv_log" keeps the log-form value
  and "mean_clv_pct" repeats the percent. clv_denominator and
  clv_coverage_pct state the coverage beside the mean; consensus and
  sharp ride in clv_record, not_available with a null mean when
  unmeasured. No usable SportyBet close gives None, never zero.

Usage:
  python3 rolling.py --target-date 2026-12-04 [--runs-root .../daily-runs]
  rolling_for_date("2026-12-04")  -> {"last_7": {...}, "last_30": {...},
                                       "days": [{per-day rows}], "days_missing": [...]}
  Each per-day row is {"date", "n_graded", "n_win", "n_loss", "n_push",
  "hit_rate", "profit_units", "roi", "mean_clv" (percent), "mean_clv_log",
  "n_clv"} for one included day of the 30-day window.
"""

import argparse
import json
import os
import sys
from datetime import date, timedelta

RUNS_ROOT_DEFAULT = "/home/hatch/workspace/daily-runs"
SETTLED = ("W", "L", "P", "V", "U")


def _parse_date(value):
    """YYYY-MM-DD -> datetime.date, or None when unparseable."""
    if not isinstance(value, str):
        return None
    try:
        y, m, d = (int(part) for part in value.strip().split("-"))
        return date(y, m, d)
    except (ValueError, TypeError):
        return None


def _is_labelled(p):
    # F-349: gate-labelled board-only rows never enter headline.
    return bool(isinstance(p, dict) and (p.get("labelled") is True
                or p.get("slip_eligible") is False
                or p.get("gate_labels")))


def _overall_from_picks(picks):
    """summary.overall equivalent, recomputed from graded pick rows.
    Headline only (labelled rows excluded, F-349)."""
    picks = ([p for p in picks if p.get("in_slip")]
             if any(p.get("in_slip") is not None for p in picks if isinstance(p,dict))
             else [p for p in picks if not _is_labelled(p)])
    graded = [p for p in picks
              if isinstance(p, dict)
              and isinstance(p.get("grade"), dict)
              and p["grade"].get("outcome") in SETTLED]
    decided = [p for p in graded if p["grade"]["outcome"] in ("W", "L", "V", "U")]
    wins = sum(1 for p in decided if p["grade"]["outcome"] in ("W", "V"))
    profit = sum(p["grade"]["profit_units"] for p in graded
                 if p["grade"].get("profit_units") is not None)
    n_graded = len(graded)
    return {
        "n": len(picks),
        "n_graded": n_graded,
        "n_win": wins,
        "n_loss": sum(1 for p in decided if p["grade"]["outcome"] in ("L", "U")),
        "n_push": sum(1 for p in graded if p["grade"]["outcome"] == "P"),
        "hit_rate": round(wins / len(decided), 4) if decided else None,
        "profit_units": round(profit, 2),
        "roi": round(profit / n_graded, 4) if n_graded else None,
    }


def _load_day_scores(runs_root, day_iso):
    """One day's scores.json, or None when missing / corrupt / unusable.

    Unusable means: not a JSON object, no usable date, the date inside
    the file disagrees with its folder, or it has neither a summary
    overall nor a picks list to recompute one from.
    """
    path = os.path.join(runs_root, day_iso, "scores.json")
    try:
        with open(path) as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    doc_date = doc.get("date") or day_iso
    if doc_date != day_iso:
        return None
    overall = None
    summary = doc.get("summary")
    if isinstance(summary, dict) and isinstance(summary.get("overall"), dict):
        overall = summary["overall"]
    picks = doc.get("picks")
    if overall is None:
        if not isinstance(picks, list):
            return None
        overall = _overall_from_picks(picks)
    if not isinstance(picks, list):
        picks = []
    return {"date": day_iso, "overall": overall, "picks": picks}


def _headline(picks):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import clv as _clv
    return _clv.headline_picks(picks)


def _clv_record(picks, prefiltered=False):
    """clv.clv_record over these picks (lazy import: clv pulls the
    grading stack, which a plain rolling read should not need until
    CLV is actually asked for)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import clv as _clv
    return _clv.clv_record(picks, prefiltered=prefiltered)


def _mean_clv(picks):
    """(mean log-form SportyBet CLV, n usable) over headline picks,
    or (None, 0). Tier and denominator per clv.clv_record (B37)."""
    tier = _clv_record(picks)["sportybet"]
    return tier["mean_clv_log"], tier["n"]


def _day_row(loaded):
    """One per-day row for the rolling table (30-day window)."""
    overall = loaded["overall"]
    record = _clv_record(loaded["picks"])
    mean_log, n_clv = record["sportybet"]["mean_clv_log"], record["sportybet"]["n"]
    return {
        "date": loaded["date"],
        "n_graded": overall.get("n_graded") or 0,
        "n_win": overall.get("n_win") or 0,
        "n_loss": overall.get("n_loss") or 0,
        "n_push": overall.get("n_push") or 0,
        "hit_rate": overall.get("hit_rate"),
        "profit_units": overall.get("profit_units"),
        "roi": overall.get("roi"),
        "mean_clv": round(100.0 * mean_log, 2) if mean_log is not None else None,
        "mean_clv_log": round(mean_log, 4) if mean_log is not None else None,
        "mean_clv_pct": round(100.0 * mean_log, 2) if mean_log is not None else None,
        "n_clv": n_clv,
        "clv_denominator": record["denominator"],
        "clv_coverage_pct": record["sportybet"]["coverage_pct"],
        "clv_record": record,
    }


def _aggregate(days_data, missing):
    """Aggregate a list of loaded days into one rolling summary."""
    n_graded = sum(d["overall"].get("n_graded") or 0 for d in days_data)
    n_win = sum(d["overall"].get("n_win") or 0 for d in days_data)
    n_loss = sum(d["overall"].get("n_loss") or 0 for d in days_data)
    n_push = sum(d["overall"].get("n_push") or 0 for d in days_data)
    profit = sum(d["overall"].get("profit_units") or 0.0 for d in days_data)
    profit = round(profit, 2)
    decided = n_win + n_loss
    record = _clv_record(
        [p for d in days_data for p in _headline(d["picks"])],
        prefiltered=True)
    mean_log = record["sportybet"]["mean_clv_log"]
    n_clv = record["sportybet"]["n"]
    return {
        "days": len(days_data),
        "dates": [d["date"] for d in days_data],
        "days_missing": list(missing),
        "n_graded": n_graded,
        "n_win": n_win,
        "n_loss": n_loss,
        "n_push": n_push,
        "hit_rate": round(n_win / decided, 4) if decided else None,
        "profit_units": profit,
        "roi": round(profit / n_graded, 4) if n_graded else None,
        "mean_clv": round(100.0 * mean_log, 2) if mean_log is not None else None,
        "mean_clv_log": round(mean_log, 4) if mean_log is not None else None,
        "mean_clv_pct": round(100.0 * mean_log, 2) if mean_log is not None else None,
        "n_clv": n_clv,
        "clv_denominator": record["denominator"],
        "clv_coverage_pct": record["sportybet"]["coverage_pct"],
        "clv_record": record,
    }


def rolling_for_date(target_date, runs_root=RUNS_ROOT_DEFAULT):
    """Rolling aggregates for a target date.

    target_date: "YYYY-MM-DD" (or a datetime.date). Only days strictly
    before it are read. Returns {"last_7": {...}, "last_30": {...},
    "days": [per-day rows], "days_missing": [...]} where "days" holds
    one row per included day of the 30-day window (see _day_row) and
    "days_missing" the missing ones in that window. An aggregate with
    no included days still reports its window's missing dates, with
    counts 0 and rates None.
    """
    target = target_date if isinstance(target_date, date) else _parse_date(target_date)
    if target is None:
        raise ValueError("rolling_for_date: unparseable target date %r" % (target_date,))
    out = {}
    included_30 = []
    missing_30 = []
    for window, key in ((7, "last_7"), (30, "last_30")):
        days_data = []
        missing = []
        for offset in range(window, 0, -1):
            day = target - timedelta(days=offset)
            day_iso = day.isoformat()
            loaded = _load_day_scores(runs_root, day_iso)
            if loaded is None:
                missing.append(day_iso)
            else:
                days_data.append(loaded)
        out[key] = _aggregate(days_data, missing)
        if key == "last_30":
            included_30 = [_day_row(d) for d in days_data]
            missing_30 = missing
    out["days"] = included_30
    out["days_missing"] = missing_30
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Rolling 7/30-day scores reader (final morning numbers only).")
    ap.add_argument("--target-date", required=True, help="YYYY-MM-DD; only strictly earlier days are read")
    ap.add_argument("--runs-root", default=RUNS_ROOT_DEFAULT)
    args = ap.parse_args(argv)
    print(json.dumps(rolling_for_date(args.target_date, args.runs_root), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
