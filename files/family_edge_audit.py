#!/usr/bin/env python3
"""Family-level edge calibration audit (F-327).

Claimed vs realised by market family on scored history: does a
family's claimed confidence/edge survive contact with results and
the closing line? Fresh board 11 Dec 2026: halves+both_halves
70.6% of selections while AH/DC/DNB/team-totals/BTTS priced on
most fixtures selected zero times — either halves edges are
inflated or the others are understated; both cannot be calibrated
right. This audit decides with data, per family, never pooled:
CLV is a reliable edge proxy in some families and misleading in
others (line moves instead of price), so ROI and hit-vs-claimed
lead, CLV is reported with coverage beside them.

Reads the history DB read-only. Non-comparable boards (5-6 Dec
2026, calibration-sample exclusion) are excluded by default.
"""
import argparse
import json
import sqlite3
import statistics

EXCLUDE_DATES = ("2026-12-05", "2026-12-06")
SUPERFAMILIES = {"halves+both_halves": ("halves", "both_halves")}


def _mean(xs):
    return round(statistics.fmean(xs), 4) if xs else None


def audit_rows(rows):
    """rows: dicts with family, confidence, implied_prob, value_edge,
    grade (W/L/push/other), profit_units, clv_pct. Returns per-family
    metrics dict."""
    by = {}
    for r in rows:
        by.setdefault(r.get("family") or "unknown", []).append(r)
    for name, members in SUPERFAMILIES.items():
        merged = [r for m in members for r in by.get(m, [])]
        if merged:
            by[name] = merged
    out = {}
    for fam, rs in sorted(by.items()):
        decisive = [r for r in rs if r.get("grade") in ("W", "L")]
        wins = sum(1 for r in decisive if r["grade"] == "W")
        hit = wins / len(decisive) if decisive else None
        claimed = _mean([r["confidence"] / 100.0 for r in decisive
                         if r.get("confidence") is not None])
        gap = (round(100 * (claimed - hit), 2)
               if claimed is not None and hit is not None else None)
        roi = _mean([r["profit_units"] for r in rs
                     if r.get("profit_units") is not None
                     and r.get("grade") in ("W", "L", "push")])
        clv = [r["clv_pct"] for r in rs if r.get("clv_pct") is not None]
        brier_m = _mean([(r["confidence"] / 100.0
                          - (1 if r["grade"] == "W" else 0)) ** 2
                         for r in decisive
                         if r.get("confidence") is not None])
        def _prob(x):  # stored as percent in verdicts, fraction elsewhere
            return x / 100.0 if x is not None and x > 1 else x
        brier_k = _mean([(_prob(r["implied_prob"])
                          - (1 if r["grade"] == "W" else 0)) ** 2
                         for r in decisive
                         if r.get("implied_prob") is not None])
        verdict = "insufficient_sample"
        if len(decisive) >= 30 and gap is not None:
            if gap > 5 and (roi is None or roi < 0):
                verdict = "claimed_edge_inflated"
            elif gap > 5:
                verdict = "overconfident_but_profitable"
            elif gap < -5:
                verdict = "underconfident"
            else:
                verdict = "calibrated_within_5pts"
        out[fam] = {
            "n": len(rs), "decisive": len(decisive), "wins": wins,
            "hit_rate": round(hit, 4) if hit is not None else None,
            "claimed_conf_mean": claimed,
            "confidence_gap_pts": gap,
            "claimed_value_edge_mean": _mean(
                [r["value_edge"] for r in rs
                 if r.get("value_edge") is not None]),
            "roi_per_pick": roi,
            "clv_mean_pct": _mean(clv), "clv_n": len(clv),
            "clv_coverage": round(len(clv) / len(rs), 3) if rs else None,
            "brier_model": brier_m, "brier_market": brier_k,
            "verdict": verdict,
        }
    return out


def load_rows_dated(db_path, exclude_dates=EXCLUDE_DATES):
    con = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True)
    con.row_factory = sqlite3.Row
    q = """
    SELECT v.run_date, v.market_family AS family, v.confidence,
           v.implied_prob, v.value_edge, g.grade, g.profit_units,
           (SELECT COALESCE(c.clv_pct,
                     CASE WHEN c.close_odds > 0 AND c.odds_taken > 0
                          THEN 100.0 * (c.odds_taken / c.close_odds - 1)
                          END)
              FROM closing_prices c
             WHERE c.fixture_id = v.fixture_id
               AND c.run_date = v.run_date
               AND c.market = v.market AND c.outcome = v.outcome
               AND c.usable = 1 LIMIT 1) AS clv_pct
      FROM verdicts v
      JOIN pick_grades g
        ON g.fixture_id = v.fixture_id AND g.run_date = v.run_date
       AND g.board_version = v.board_version
       AND g.market = v.market AND g.outcome = v.outcome
     WHERE v.board_status = 'delivered_and_scored'
       AND v.verdict = 'SELECTION'
    """
    rows = [dict(r) for r in con.execute(q)
            if r["run_date"] not in exclude_dates]
    con.close()
    return rows


def render_text(report):
    lines = ["Family edge calibration audit (claimed vs realised; "
             "CLV with coverage, never pooled)"]
    for fam, m in sorted(report.items(), key=lambda kv: -kv[1]["n"]):
        lines.append(
            "%s: n=%d decisive=%d hit=%s claimed=%s gap=%spts "
            "claimed_edge=%s roi/pick=%s clv=%s (n=%d, cov=%s) "
            "brier model=%s market=%s -> %s"
            % (fam, m["n"], m["decisive"], m["hit_rate"],
               m["claimed_conf_mean"], m["confidence_gap_pts"],
               m["claimed_value_edge_mean"], m["roi_per_pick"],
               m["clv_mean_pct"], m["clv_n"], m["clv_coverage"],
               m["brier_model"], m["brier_market"], m["verdict"]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", default=None, help="write JSON report here")
    ap.add_argument("--include-noncomparable", action="store_true",
                    help="include 5-6 Dec 2026 boards")
    args = ap.parse_args(argv)
    rows = load_rows_dated(
        args.db, exclude_dates=() if args.include_noncomparable
        else EXCLUDE_DATES)
    report = audit_rows(rows)
    print(render_text(report))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump({"rows": len(rows), "families": report}, f,
                      indent=2, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
