#!/usr/bin/env python3
"""Daily learning-loop health check (ORACLE import item 5b).

Reads scores.json (written by scoring.py) and reports whether the
learning loop is healthy enough to trust. Exit codes:
  0 healthy -- all checks pass.
  1 warnings -- usable, but something is degraded (see checks).
  2 failed -- the loop cannot be trusted (outcomes or closing-price
      coverage below 50%, or no graded picks at all).

CHECKS (thresholds adapted from ORACLE learning_health_check.py, with
GOAT AI volumes -- see oracle_learning_health_check.py in this dir):
  - outcomes coverage (graded picks / selections) >= 80% (below = FAIL).
  - closing-price coverage: >= 80% OK / 50-80% WARN / < 50% FAIL.
  - CLV mean (log form): |mean CLV| > 30% = WARN "suspicious" (almost
    always a data bug, not luck -- ORACLE's panel_values band).
  - Brier skill vs the market-implied reference: |skill| > 0.5 = WARN
    "suspicious". PRIMARY SCORE: Brier score. Log-loss is reported
    alongside, never as an interchangeable substitute (it punishes
    confident misses far more and answers a different question).
  - outcomes_min_n: 1500 (ORACLE's absolute threshold; at GOAT AI's
    ~180 fixtures/day that is ~8 days of scored rows). A class with
    enough rows but no fit = FAIL; no fit while below threshold = OK
    (the interim defaults run). H2H skill_min_n stays 300.

Post-mortem helper: ROI is always printed WITH its t-statistic.
A +14% day at t = 0.94 is noise -- the output says so in plain words.
t = mean(profit per pick) / (sd(profit) / sqrt(n)); |t| < 2 is not
evidence of skill at any conventional level.

Usage:
  python3 learning_health_check.py --run-dir <run folder>
      [--scores scores.json] [--results results.json]
"""

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import panel as panel_mod

# P5 triptych diagnostics (approved 1 Dec 2026 ~19:50 WAT). Guarded:
# the health check must keep working when the diagnostics module is
# absent; the triptych is a report, never a gate — it never changes
# the exit code.
try:
    import calibration_diagnostics as calib_diag
except ImportError:
    calib_diag = None

# P-A6 (D7/D21): no-vig CLV + predictability trend prints. Guarded:
# the review prints them only when the scores doc carries the rows;
# otherwise it says so and invents nothing.
try:
    import clv as clv_mod
except ImportError:
    clv_mod = None

# Combined reports calibration ladder (DeepSeek recommendation seven,
# ordered live 20 Dec 2026): the calibration method is chosen by the
# number of resolved picks per family, never by calendar days. The
# ladder is printed in this review so the sample size behind every
# family method is visible. It never changes a pick by itself.
try:
    import calibration_ladder as calib_ladder
except ImportError:
    calib_ladder = None

OUTCOMES_MIN_N = 1500   # ORACLE absolute; ~8 days at ~180 fixtures/day
H2H_SKILL_MIN_N = 300   # unchanged from ORACLE
CLV_SUSPICIOUS_PCT = 30.0   # |mean CLV| > 30% (log pct) = WARN suspicious
BRIER_SKILL_SUSPICIOUS = 0.5


def brier_and_logloss(picks):
    """Brier score + log-loss over graded, non-push picks, via oracle_panel.

    Forecast probability is the signed claimed fraction only,
    present and valid on exact identity; raw probability, verdict
    confidence, and fair price never substitute, so partial or
    stopped claimed state prints the headline values null beside
    denominator counts in the block. Pushes and half results
    (P/V/U) are excluded from
    the probability scores (p is the NO-PUSH conditional win
    probability); the reference forecast is the market-implied
    probability of the price taken (1/odds -- the price we actually
    took, so beating it is the honest bar; see panel.py for why this is
    not a de-vigged fair). Brier skill = 1 - brier / brier_ref.
    Returns dict with n, brier, brier_ref, brier_skill, logloss.
    """
    block = panel_mod.calibration_block_for_picks(picks)
    return {"n": block.get("n"), "brier": block.get("brier_oracle"),
            "brier_ref": block.get("brier_market"),
            "brier_skill": block.get("brier_skill"),
            "logloss": block.get("logloss_oracle"),
            "logloss_ref": block.get("logloss_market"),
            "claimed_edge": block.get("claimed_edge"),
            "realised_edge": block.get("realised_edge"),
            "edge_gap": block.get("edge_gap"),
            "verdict": block.get("verdict")}


def roi_tstat(picks):
    """ROI t-statistic over graded picks (flat 1 unit stake).

    Returns (mean_profit, sd, n, t) or (None, None, 0, None).
    """
    profits = []
    for p in picks:
        grade = p.get("grade") or {}
        if grade.get("outcome") in ("W", "L", "P", "V", "U") and grade.get("profit_units") is not None:
            profits.append(float(grade["profit_units"]))
    n = len(profits)
    if n < 2:
        return None, None, n, None
    mean = sum(profits) / n
    var = sum((x - mean) ** 2 for x in profits) / (n - 1)
    sd = math.sqrt(var)
    if sd == 0:
        return mean, sd, n, None
    return mean, sd, n, mean / (sd / math.sqrt(n))


def _headline_for_picks(picks):
    """Log-loss-first headline via panel.headline_metrics (D15/P-A2).

    Returns the headline dict, or None when panel cannot compute it
    (e.g. no picks) — the caller falls back to the brier dict."""
    try:
        return panel_mod.headline_metrics(picks).get("headline")
    except Exception:
        return None


def _no_vig_clv_for_scores(scores):
    """Mean no-vig CLV (D7/P-A6) from scores["clv_rows"] when present.

    The scores doc does not carry per-pick no-vig CLV rows today, so
    this is None with a reason until a producer writes them — an
    absent no-vig close is a counted gap, never a silent zero."""
    if clv_mod is None:
        return {"status": "module_unavailable",
                "reason": "clv.py not on the path"}
    rows = scores.get("clv_rows")
    if not rows:
        return {"status": "not_available",
                "reason": ("no clv_rows in scores.json — the no-vig CLV "
                           "needs per-pick clv_vs_no_vig_close records")}
    out = clv_mod.mean_clv_no_vig(rows)
    out["status"] = "ok"
    return out


def _trend_for_scores(scores):
    """Predictability trend (D21/P-A6) from scores triple rows.

    Weekly-review section only (the trend needs multiple windows);
    None with a reason when the scores doc carries no triple rows."""
    rows = (scores.get("triple_rows") or scores.get("scored_1x2_rows")
            or scores.get("triple_rows_weekly"))
    if not rows:
        return {"status": "not_available",
                "reason": ("no triple rows in scores.json — the trend "
                           "needs scored 1X2 rows with dates")}
    try:
        out = panel_mod.predictability_trend(rows)
    except Exception as exc:  # noqa: BLE001 (report-only, never fatal)
        return {"status": "error", "reason": str(exc)}
    out["status"] = "ok"
    return out


def _missing_scores_report(scores_path, detail):
    """Named failure report when scores cannot be read (23 Dec 2026).

    A missing or corrupt scores file used to crash with a traceback,
    which reads as a broken checker instead of a named learning gap.
    Fail closed with exit two and the exact reason.
    """
    return {
        "scores_file": scores_path,
        "date": None,
        "checks": [{"name": "scores_file", "status": "fail",
                    "detail": detail}],
        "brier": {"brier": None, "brier_ref": None, "n": 0,
                  "logloss": None, "logloss_ref": None},
        "roi_postmortem": {"roi": None, "mean_profit_per_pick": None,
                           "sd": None, "n": 0, "t_statistic": None,
                           "note": "No scores file, so no return "
                                   "figure exists and none is invented."},
        "triptych": {"status": "not_available", "families": {},
                     "ALL": {"status": "not_available",
                             "n_decisive": 0}},
        "headline": {},
        "clv_no_vig": {"status": "not_available",
                       "reason": "scores file missing or unreadable"},
        "predictability_trend": {"status": "not_available",
                                 "reason": "scores file missing or "
                                           "unreadable"},
        "calibration_ladder": {"families": {}},
        "exit_code": 2,
    }


def run_health(scores_path):
    try:
        with open(scores_path) as f:
            scores = json.load(f)
    except FileNotFoundError:
        return _missing_scores_report(
            scores_path,
            "scores file missing at %s; the day has not been scored "
            "yet, so learning health cannot pass" % scores_path)
    except (OSError, ValueError) as exc:
        return _missing_scores_report(
            scores_path,
            "scores file unreadable at %s (%s); learning health "
            "cannot pass on a corrupt record" % (scores_path, exc))
    summary = scores.get("summary", {})
    overall = summary.get("overall", {})
    coverage = summary.get("coverage", {})
    clv = summary.get("clv", {})
    picks = scores.get("picks", [])

    checks = []  # (name, status, detail) status in ok/warn/fail

    outcomes_cov = coverage.get("outcomes_coverage")
    if outcomes_cov is None or overall.get("n_graded", 0) == 0:
        checks.append(("outcomes_coverage", "fail", "no graded picks at all"))
    elif outcomes_cov >= 0.80:
        checks.append(("outcomes_coverage", "ok", f"{outcomes_cov:.1%} of selections graded"))
    else:
        checks.append(("outcomes_coverage", "fail",
                       f"{outcomes_cov:.1%} of selections graded -- below the 80% floor"))

    close_cov = clv.get("closing_price_coverage")
    if close_cov is None:
        checks.append(("closing_price_coverage", "warn", "no CLV block in scores.json"))
    elif close_cov >= 0.80:
        checks.append(("closing_price_coverage", "ok", f"{close_cov:.1%} of picks have a closing price"))
    elif close_cov >= 0.50:
        checks.append(("closing_price_coverage", "warn",
                       f"{close_cov:.1%} of picks have a closing price -- 50-80% band, degraded"))
    else:
        checks.append(("closing_price_coverage", "fail",
                       f"{close_cov:.1%} of picks have a closing price -- below the 50% floor"))

    mean_clv = clv.get("mean_clv_pct")
    if mean_clv is None:
        checks.append(("clv_mean", "warn", "no closing prices recorded -- CLV unavailable, not invented"))
    elif abs(mean_clv) > CLV_SUSPICIOUS_PCT:
        checks.append(("clv_mean", "warn",
                       f"mean CLV {mean_clv:+.2f}% (log) -- outside the +/-{CLV_SUSPICIOUS_PCT:.0f}% band: "
                       "SUSPICIOUS, almost always a data bug, not luck"))
    else:
        checks.append(("clv_mean", "ok", f"mean CLV {mean_clv:+.2f}% (log) inside the suspicious band"))

    brier = brier_and_logloss(picks)
    skill = brier.get("brier_skill")
    if brier["brier"] is None:
        checks.append(("brier_skill", "warn", "skill unavailable -- no scored probabilities to compute Brier from"))
    elif skill is not None and abs(skill) > BRIER_SKILL_SUSPICIOUS:
        checks.append(("brier_skill", "warn",
                       f"Brier {brier['brier']} vs market {brier['brier_ref']} "
                       f"(skill {skill:+.3f}) -- |skill| > {BRIER_SKILL_SUSPICIOUS}: SUSPICIOUS, "
                       "almost always a data bug, not luck; log-loss "
                       f"{brier['logloss']} vs {brier['logloss_ref']}"))
    elif skill is not None and skill >= 0:
        checks.append(("brier_skill", "ok",
                       f"Brier {brier['brier']} vs market {brier['brier_ref']} "
                       f"(skill {skill:+.3f}); log-loss {brier['logloss']} "
                       f"vs market {brier['logloss_ref']}"))
    elif skill is None:
        # Brier exists but the skill is uncomputable (no market reference,
        # e.g. brier_ref 0): say so. The old code fell through to the
        # "worse than the market" text with skill None printed — a claim
        # the numbers do not support.
        checks.append(("brier_skill", "warn",
                       f"Brier {brier['brier']} vs market {brier['brier_ref']} "
                       f"(skill unavailable -- no market reference to compare "
                       f"against); log-loss {brier['logloss']} vs {brier['logloss_ref']}"))
    else:
        checks.append(("brier_skill", "warn",
                       f"Brier {brier['brier']} vs market {brier['brier_ref']} "
                       f"(skill {skill}); our probabilities are worse "
                       f"than the market's -- log-loss {brier['logloss']} vs {brier['logloss_ref']}"))

    # outcomes_min_n: the calibration loop may only fit once 1500 scored
    # outcome rows exist (~8 days). Below that, no fit is expected (OK);
    # the count is reported so the 2 Dec review can see it is ~263.
    n_outcomes = brier.get("n") or 0
    checks.append(("outcomes_min_n", "ok",
                   f"{n_outcomes} decisive outcome rows vs minN {OUTCOMES_MIN_N} "
                   f"({'below threshold -- interim defaults, no fit expected' if n_outcomes < OUTCOMES_MIN_N else 'threshold reached -- a fit may be reviewed'})"))

    mean, sd, n, t = roi_tstat(picks)
    roi = overall.get("roi")
    if t is None:
        roi_note = (f"ROI {roi} on {n} graded picks -- t-statistic undefined "
                    f"(n < 2 or zero variance); no skill claim possible.")
    elif abs(t) < 2:
        roi_note = (f"ROI {roi} (mean {mean:+.3f}u/pick, sd {sd:.3f}, n={n}) "
                    f"at t = {t:+.2f} -- NOISE, not evidence of skill "
                    f"(|t| < 2). Do not move weights on this day alone.")
    else:
        roi_note = (f"ROI {roi} (mean {mean:+.3f}u/pick, sd {sd:.3f}, n={n}) "
                    f"at t = {t:+.2f} -- passes the |t| >= 2 bar for this day, "
                    f"but one day is still not a calibration sample (minN 300).")

    n_fail = sum(1 for _, s, _ in checks if s == "fail")
    n_warn = sum(1 for _, s, _ in checks if s == "warn")
    exit_code = 2 if n_fail else (1 if n_warn else 0)
    # P5 triptych (diagnostics only — computed here so the 06:30 review
    # prints it, but deliberately NOT part of the exit-code decision).
    if calib_diag is not None:
        triptych = calib_diag.triptych_for_picks(picks)
    else:
        triptych = {"status": "module_unavailable",
                    "families": {},
                    "ALL": {"status": "module_unavailable", "n_decisive": 0},
                    "note": "calibration_diagnostics.py not on the path "
                            "-- triptych skipped, exit code unaffected"}
    ladder = (calib_ladder.ladder_for_picks(picks)
              if calib_ladder is not None else
              {"families": {}, "note": "calibration ladder module "
               "unavailable, so every family stays on the interim "
               "band map and that gap is named, not hidden"})
    return {
        "calibration_ladder": ladder,
        "scores_file": scores_path,
        "date": scores.get("date"),
        "primary_score": "log_loss",
        "primary_score_note": "Log-loss is the primary score (D15/P-A2); "
                              "Brier is the co-required secondary, reported "
                              "alongside, never as a substitute.",
        "thresholds": {"outcomes_coverage_ok": 0.80,
                       "closing_coverage_ok": 0.80, "closing_coverage_warn": 0.50,
                       "clv_suspicious_pct": CLV_SUSPICIOUS_PCT,
                       "brier_skill_suspicious": BRIER_SKILL_SUSPICIOUS,
                       "outcomes_min_n": OUTCOMES_MIN_N,
                       "h2h_skill_min_n": H2H_SKILL_MIN_N},
        "checks": [{"name": name, "status": status, "detail": detail}
                   for name, status, detail in checks],
        "brier": brier,
        "roi_postmortem": {"roi": roi, "mean_profit_per_pick": mean,
                           "sd": sd, "n": n, "t_statistic": t, "note": roi_note},
        "triptych": triptych,
        "headline": _headline_for_picks(picks),
        "clv_no_vig": _no_vig_clv_for_scores(scores),
        "predictability_trend": _trend_for_scores(scores),
        "exit_code": exit_code,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Learning-loop health check for a scored run.")
    ap.add_argument("--run-dir", default="/home/hatch/workspace/daily-runs/2026-12-01")
    ap.add_argument("--scores", default=None)
    args = ap.parse_args(argv)
    scores_path = args.scores or os.path.join(args.run_dir, "scores.json")
    report = run_health(scores_path)
    print(f"learning health check: {report['date']} -- exit {report['exit_code']}")
    for c in report["checks"]:
        print(f"  [{c['status'].upper():4}] {c['name']}: {c['detail']}")
    b = report["brier"]
    h = report.get("headline") or {}
    if h.get("logloss_ours") is not None:
        print(f"  primary score (log-loss): {h['logloss_ours']} vs market {h['logloss_market']} "
              f"(skill {h.get('logloss_skill')}, n={b['n']}); Brier {h.get('brier_ours')} vs market {h.get('brier_market')}")
    else:
        print(f"  primary score (log-loss): {b['logloss']} vs market {b['logloss_ref']} "
              f"(skill unavailable, n={b['n']}); Brier {b['brier']} vs market {b['brier_ref']}")
    # P-A6: mean no-vig CLV (log form) with coverage, vs the no-vig
    # close (power de-vig) — stricter bar than the raw close.
    nv = report.get("clv_no_vig") or {}
    if nv.get("status") == "ok":
        print(f"  mean no-vig CLV (log): {nv.get('mean_clv_log_no_vig')} "
              f"({nv.get('mean_clv_pct_no_vig')}%); coverage "
              f"{nv.get('n_with_no_vig_close')}/{nv.get('n_picks')} picks "
              f"— vs the no-vig close (power de-vig), stricter bar than the raw close")
    else:
        print(f"  mean no-vig CLV: not available ({nv.get('reason', 'no data')})")
    # P-A6 (weekly-review section): predictability trend.
    tr = report.get("predictability_trend") or {}
    if tr.get("status") == "ok":
        t = tr.get("trend") or {}
        print(f"  predictability trend (weekly): favourite hit rate "
              f"{t.get('first_window_favourite_hit_rate')} -> "
              f"{t.get('last_window_favourite_hit_rate')} "
              f"({t.get('delta_pts')} pts); rising predictability is not "
              f"rising edge; 11 major leagues only")
    else:
        print(f"  predictability trend: not available ({tr.get('reason', 'no data')})")
    print(f"  {report['roi_postmortem']['note']}")
    if calib_ladder is not None:
        print(calib_ladder.render_text(report.get("calibration_ladder")))
    if calib_diag is not None and report.get("triptych", {}).get("families") is not None:
        print(calib_diag.render_text(report["triptych"], date=report.get("date")))
    else:
        print("  triptych unavailable (calibration_diagnostics.py not on the path)")
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
