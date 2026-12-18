"""Confidence-honesty feed for the website, from scored records only.

Reads daily-runs/*/scores.json, aggregates hit rate vs claimed
confidence, CLV coverage and scored days, writes dated JSON the
website section renders. Interim until 30 scored days: no proven
edge is claimed. Fail-open caller: morning_scoring.

Claimed confidence is the mean of the per-pick confidence recorded
on each decisive headline pick (win or loss, slip legs as shipped;
board-only labelled picks carry in_slip False and stay out, early
days predate the flag and every pick was headline). It is never a
confidence-band midpoint: that overstated the claim (66.3 against a
recomputed 66.2 over 2,620 decisive picks at 17 scored days).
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
        for pick in (d.get("picks") or []):
            if pick.get("in_slip") is False:
                continue
            grade = pick.get("grade")
            if not isinstance(grade, dict) or grade.get("outcome") not in ("W", "L"):
                continue
            conf = pick.get("confidence")
            if isinstance(conf, bool) or not isinstance(conf, (int, float)):
                continue
            if not 0 <= conf <= 100:
                continue
            conf_sum += conf
            conf_n += 1
        clv = s.get("clv", {})
        clv_total += clv.get("n_picks", 0)
        clv_n += clv.get("n_with_closing_price", 0)
        if clv.get("mean_clv_pct") is not None and clv.get("n_with_closing_price"):
            clv_sum += clv["mean_clv_pct"] * clv["n_with_closing_price"]
            clv_days += clv["n_with_closing_price"]
    decisive = wins + losses
    clv_coverage = round(100 * clv_n / clv_total, 1) if clv_total else None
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
        "wins": wins,
        "losses": losses,
        "hit_rate_pct": round(100 * wins / decisive, 1) if decisive else None,
        "hit_rate_denominator": "decisive headline picks (win or loss; "
                                "pushes and unsettled excluded)",
        "claimed_confidence_pct": round(conf_sum / conf_n, 1) if conf_n else None,
        "claimed_confidence_n": conf_n,
        "claimed_confidence_denominator": "decisive headline picks with a "
                                          "recorded confidence (mean of "
                                          "per-pick confidence, not band "
                                          "midpoints)",
        "clv_coverage_pct": clv_coverage,
        "mean_clv_pct": round(clv_sum / clv_days, 2) if clv_days else None,
        "source": "daily-runs scores.json, headline slip legs only; "
                  "claimed confidence recomputed from per-pick confidence",
        # The site gates printing on these fields, so the generator owns
        # them. Regeneration must never drop the gate back to raw numbers.
        "claims_policy": {
            "hit_rate_bar": "300 resolved per bin, 30 scored days, "
                            "confidence interval printed",
            "clv_bar": "80 percent coverage, labelled soft",
            "publishable": False,
            "reason": "%d scored day%s, per-bin sample and interval not "
                      "published, CLV coverage %s" % (
                          len(days), "" if len(days) == 1 else "s",
                          "%s percent" % clv_coverage
                          if clv_coverage is not None else "not published"),
        },
        "per_bin_min_resolved": None,
        "hit_rate_ci": None,
    }


def write(runs_dir, *out_paths):
    feed = build(runs_dir)
    for p in out_paths:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump(feed, f, indent=2)
            f.write("\n")
    return feed


if __name__ == "__main__":
    import sys
    runs = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/workspace/daily-runs")
    here = os.path.dirname(os.path.abspath(__file__))
    print(write(runs, os.path.join(here, "calibration_website.json"),
                os.path.join(here, "..", "app", "web-home", "calibration.json")))
