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

Claimed confidence is the mean of the per-pick confidence recorded
on each decisive headline pick, never a confidence-band midpoint
(B27: the midpoint overstated the claim).

Denominators (B50, 18 Dec 2026): one base population per day,
headline picks as shipped (clv.headline_picks). On a stamped day
only in_slip legs count, so an unstamped decisive pick counts in no
denominator; on a legacy unstamped day only unlabelled rows count.
Named denominators derive from that base: decisive headline picks
(win or loss) for the hit rate, the decisive headline picks with a
recorded confidence for claimed confidence, and all headline picks
(pushes and unsettled included) for CLV. Wins and losses are
recomputed from the same headline rows, never read from the summary
when pick rows exist. A summary only day keeps its summary counts
and synthetic CLV rows, named in the denominators block.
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
    per_day = []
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
        picks = d.get("picks")
        if isinstance(picks, list) and picks:
            # One base population for hit rate, claimed confidence
            # and CLV alike (B50).
            head = _clv.headline_picks(picks)
            picks_by_day[day] = head
            day_wins = day_losses = day_pushes = 0
            for pick in head:
                grade = pick.get("grade")
                outcome = (grade.get("outcome")
                           if isinstance(grade, dict) else None)
                if outcome == "W":
                    wins += 1
                    day_wins += 1
                elif outcome == "L":
                    losses += 1
                    day_losses += 1
                elif outcome == "P":
                    day_pushes += 1
                    continue
                else:
                    continue
                conf = pick.get("confidence")
                if isinstance(conf, bool) or not isinstance(conf, (int, float)):
                    continue
                if not 0 <= conf <= 100:
                    continue
                conf_sum += conf
                conf_n += 1
            if any(p.get("in_slip") is not None for p in picks
                   if isinstance(p, dict)) and any(
                    (p.get("grade") or {}).get("outcome") in SETTLED
                    for p in head):
                shipped_days += 1
            # Counts only, same headline population as the aggregate,
            # so the dated chart can draw a daily line without any
            # rate printing below the publishing bars.
            per_day.append({
                "date": day, "wins": day_wins, "losses": day_losses,
                "pushes": day_pushes,
                "decisive_picks": day_wins + day_losses,
                "headline_picks": len(head), "summary_fallback": False})
        else:
            fallback_days += 1
            wins += o.get("n_win", 0)
            losses += o.get("n_loss", 0)
            picks_by_day[day] = _summary_fallback_picks(s)
            per_day.append({
                "date": day, "wins": o.get("n_win", 0),
                "losses": o.get("n_loss", 0),
                "pushes": o.get("n_push", 0),
                "decisive_picks": o.get("n_win", 0) + o.get("n_loss", 0),
                "headline_picks": len(picks_by_day[day]),
                "summary_fallback": True})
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
        # One base population, named denominators (B50). Counts nest:
        # claimed confidence n, then decisive, then CLV denominator,
        # apart from summary only days named in fallback.
        "denominators": {
            "base": "headline picks as shipped",
            "base_definition": "per day, in_slip legs on a stamped day "
                               "(unstamped picks excluded), unlabelled "
                               "rows on a legacy unstamped day",
            "headline_picks": record["denominator"],
            "decisive_picks": decisive,
            "decisive_definition": "headline picks graded win or loss; "
                                   "pushes and unsettled excluded",
            "claimed_confidence_n": conf_n,
            "claimed_confidence_definition": "decisive headline picks "
                                             "with a recorded confidence",
            "clv_denominator": record["denominator"],
            "clv_definition": "all headline picks, pushes and unsettled "
                              "included, same denominator every tier",
            "summary_fallback_days": fallback_days,
            "fallback": "summary only days keep summary win and loss "
                        "counts and synthetic CLV rows; no per-pick "
                        "confidence is claimed for them",
        },
        # Legacy keys, now the SportyBet tier of the one record.
        "clv_coverage_pct": sportybet["coverage_pct"],
        "mean_clv_pct": sportybet["mean_clv_pct"],
        "clv_record": record,
        "clv_rolling": rolling,
        "source": "daily-runs scores.json, headline slip legs only; "
                  "claimed confidence and CLV recomputed from per-pick "
                  "rows, CLV tiers apart",
        # The site gates printing on these fields, so the generator owns
        # them. Regeneration must never drop the gate back to raw numbers.
        "claims_policy": {
            "hit_rate_bar": "300 resolved per bin, 30 scored days, "
                            "confidence interval printed",
            "clv_bar": "80 percent coverage, labelled SportyBet close",
            "publishable": False,
            "reason": "%d scored day%s, per-bin sample and interval not "
                      "published, CLV coverage %s" % (
                          len(days), "" if len(days) == 1 else "s",
                          "%s percent" % sportybet["coverage_pct"]
                          if sportybet["coverage_pct"] is not None
                          else "not published"),
        },
        "per_day": per_day,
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
    runs = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/workspace/daily-runs")
    here = os.path.dirname(os.path.abspath(__file__))
    print(write(runs, os.path.join(here, "calibration_website.json"),
                os.path.join(here, "..", "app", "web-home", "calibration.json")))
