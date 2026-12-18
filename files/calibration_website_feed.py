"""Confidence-honesty feed for the website, from scored records only.

Reads daily-runs/*/scores.json, aggregates hit rate vs claimed
confidence, CLV coverage and scored days, writes dated JSON the
website section renders. Interim until 30 scored days: no proven
edge is claimed. Fail-open caller: morning_scoring.

CLV record (B37, 18 Dec 2026): recomputed from per-pick rows through
clv.clv_record, never from cached summary means. One denominator
(headline picks as shipped) for the SportyBet headline tier and for
consensus and sharp beside it; an unmeasured tier is not_available
with a null mean, never a printed 0. Rolling 7/30-day records pool
the same per-pick rows over calendar windows ending at the latest
scored date, so feed, rolling reader and scorecard cannot contradict
each other. Days whose scores.json carries no picks fall back to the
summary counts and are counted in summary_fallback_days.
"""
import glob
import json
import os
import sys
from datetime import date, timedelta
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clv as _clv

TARGET_DAYS = 30
SETTLED = ("W", "L", "P", "V", "U")


def _parse_day(value):
    try:
        y, m, d = (int(part) for part in str(value).split("-"))
        return date(y, m, d)
    except (ValueError, TypeError):
        return None


def _summary_fallback_picks(summary):
    """Synthetic rows carrying only what a summary-only day proves:
    denominator n_picks, headline closes at the summary mean. Tier
    detail the summary never recorded stays not_available."""
    clv = summary.get("clv") or {}
    total = clv.get("n_picks") or 0
    n = clv.get("headline_n")
    if n is None:
        n = clv.get("n_with_closing_price") or 0
    mean_pct = clv.get("mean_clv_pct")
    rows = []
    for i in range(total):
        row = {"in_slip": True}
        if i < n and mean_pct is not None:
            row["clv"] = {"clv": "available", "usable": True,
                          "clv_log": mean_pct / 100.0,
                          "closing_source_tier": "sportybet"}
        rows.append(row)
    return rows


def build(runs_dir):
    days, wins, losses, conf_sum, conf_n = [], 0, 0, 0.0, 0
    shipped_days = 0
    fallback_days = 0
    picks_by_day = {}
    for path in sorted(glob.glob(os.path.join(runs_dir, "*", "scores.json"))):
        try:
            d = json.load(open(path))
        except Exception:
            continue
        s = d.get("summary", {})
        o = s.get("overall", {})
        if not o.get("n_graded"):
            continue
        day = d.get("date")
        days.append(day)
        wins += o.get("n_win", 0)
        losses += o.get("n_loss", 0)
        for b in (d.get("by_confidence_band") or []):
            n = b.get("n_win", 0) + b.get("n_loss", 0)
            claimed = b.get("claimed")
            if claimed is None or not n:
                continue
            conf_sum += claimed * 100 * n
            conf_n += n
        picks = d.get("picks")
        if isinstance(picks, list) and picks:
            head = _clv.headline_picks(picks)
            picks_by_day[day] = head
            if any(p.get("in_slip") is not None for p in picks
                   if isinstance(p, dict)) and any(
                    (p.get("grade") or {}).get("outcome") in SETTLED
                    for p in head):
                shipped_days += 1
        else:
            fallback_days += 1
            picks_by_day[day] = _summary_fallback_picks(s)
    decisive = wins + losses
    all_picks = [p for day in days for p in picks_by_day.get(day, [])]
    record = _clv.clv_record(all_picks, prefiltered=True)
    latest = _parse_day(days[-1]) if days else None
    rolling = {}
    for window, key in ((7, "last_7"), (30, "last_30")):
        window_picks = []
        if latest is not None:
            start = latest - timedelta(days=window - 1)
            for day in days:
                parsed = _parse_day(day)
                if parsed is not None and start <= parsed <= latest:
                    window_picks.extend(picks_by_day.get(day, []))
        rolling[key] = _clv.clv_record(window_picks, prefiltered=True)
    sportybet = record["sportybet"]
    return {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "latest_scored_date": days[-1] if days else None,
        "scored_days": len(days),
        "scored_shipped_days": shipped_days,
        "summary_fallback_days": fallback_days,
        "target_days": TARGET_DAYS,
        "status": "interim" if len(days) < TARGET_DAYS else "fitted",
        "claim": "No proven edge yet. Confidence is interim judgement, "
                 "checked against results daily. Fitted calibration "
                 "after about 30 scored days.",
        "decisive_picks": decisive,
        "hit_rate_pct": round(100 * wins / decisive, 1) if decisive else None,
        "claimed_confidence_pct": round(conf_sum / conf_n, 1) if conf_n else None,
        # Legacy keys, now the SportyBet tier of the one record.
        "clv_coverage_pct": sportybet["coverage_pct"],
        "mean_clv_pct": sportybet["mean_clv_pct"],
        "clv_record": record,
        "clv_rolling": rolling,
        "source": "daily-runs scores.json, headline selections only; "
                  "CLV recomputed from per-pick rows, tiers apart",
    }


def write(runs_dir, *out_paths):
    feed = build(runs_dir)
    for p in out_paths:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump(feed, f, indent=2)
    return feed


if __name__ == "__main__":
    runs = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/workspace/daily-runs")
    here = os.path.dirname(os.path.abspath(__file__))
    print(write(runs, os.path.join(here, "calibration_website.json"),
                os.path.join(here, "..", "app", "web-home", "calibration.json")))
