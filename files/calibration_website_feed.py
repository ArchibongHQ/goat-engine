"""Confidence-honesty feed for the website, from scored records only.

Reads daily-runs/*/scores.json, aggregates hit rate vs claimed
confidence, CLV coverage and scored days, writes dated JSON the
website section renders. Interim until 30 scored days: no proven
edge is claimed. Fail-open caller: morning_scoring.
"""
import glob
import json
import os
from datetime import datetime, timezone

TARGET_DAYS = 30


def build(runs_dir):
    days, wins, losses, conf_sum, conf_n = [], 0, 0, 0.0, 0
    clv_n, clv_total, clv_sum, clv_days = 0, 0, 0.0, 0
    for path in sorted(glob.glob(os.path.join(runs_dir, "*", "scores.json"))):
        try:
            d = json.load(open(path))
        except Exception:
            continue
        s = d.get("summary", {})
        o = s.get("overall", {})
        if not o.get("n_graded"):
            continue
        days.append(d.get("date"))
        wins += o.get("n_win", 0)
        losses += o.get("n_loss", 0)
        for b in (d.get("by_confidence_band") or []):
            n = b.get("n_win", 0) + b.get("n_loss", 0)
            claimed = b.get("claimed")
            if claimed is None or not n:
                continue
            conf_sum += claimed * 100 * n
            conf_n += n
        clv = s.get("clv", {})
        clv_total += clv.get("n_picks", 0)
        clv_n += clv.get("n_with_closing_price", 0)
        if clv.get("mean_clv_pct") is not None and clv.get("n_with_closing_price"):
            clv_sum += clv["mean_clv_pct"] * clv["n_with_closing_price"]
            clv_days += clv["n_with_closing_price"]
    decisive = wins + losses
    return {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "latest_scored_date": days[-1] if days else None,
        "scored_days": len(days),
        "target_days": TARGET_DAYS,
        "status": "interim" if len(days) < TARGET_DAYS else "fitted",
        "claim": "No proven edge yet. Confidence is interim judgement, "
                 "checked against results daily. Fitted calibration "
                 "after about 30 scored days.",
        "decisive_picks": decisive,
        "hit_rate_pct": round(100 * wins / decisive, 1) if decisive else None,
        "claimed_confidence_pct": round(conf_sum / conf_n, 1) if conf_n else None,
        "clv_coverage_pct": round(100 * clv_n / clv_total, 1) if clv_total else None,
        "mean_clv_pct": round(clv_sum / clv_days, 2) if clv_days else None,
        "source": "daily-runs scores.json, headline selections only",
    }


def write(runs_dir, *out_paths):
    feed = build(runs_dir)
    for p in out_paths:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump(feed, f, indent=2)
    return feed


if __name__ == "__main__":
    import sys
    runs = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/workspace/daily-runs")
    here = os.path.dirname(os.path.abspath(__file__))
    print(write(runs, os.path.join(here, "calibration_website.json"),
                os.path.join(here, "..", "app", "web-home", "calibration.json")))
