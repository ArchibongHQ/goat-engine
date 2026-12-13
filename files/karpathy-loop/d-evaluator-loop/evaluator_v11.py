#!/usr/bin/env python3
"""Evaluator v1.1 reporting layer (Slice 6, 13 Dec 2026).

Human-directed evaluator advance, outside any loop run (program.md §1.5):
the frozen v1.0.5 scoring arithmetic, gate (log-loss, n>=300, bootstrap
1,000/seed 7) and held-out definition are UNCHANGED and imported, never
copied. v1.1 adds reporting breakdowns the pooled baseline hid:

  regime   legacy_pre_story (<=5 Dec) / story_first (6-11 Dec) /
           cplus_every_fixture (>=12 Dec) — pooled log-loss across rule
           regimes is not one engine's score.
  family   per market family (halves/corners calibration failures must
           not hide inside the pool).
  story    pivoted vs not; thin_data is reported under shadow.
  shadow   clean vs thin_data labelled rows (C-plus: labels are ranking
           penalties, so labelled-row performance is scored separately).
  CLV      mean log CLV + coverage over rows carrying clv_log; absent
           CLV is coverage 0.0 and mean None, never imputed.
  RPS      ranked probability score; for binary win/lose rows RPS equals
           the Brier score exactly — labelled as such, not dressed up as
           an ordered-outcome (1X2) RPS the archive cannot support.
  counterfactual  any allow-listed transform scored against the same
           held-out rows with the frozen paired bootstrap.

CLI: python3 evaluator_v11.py [--out evaluator_v11_report.json]
Reads picks through evaluator.load_picks (which re-pins on growth per
Decision 9) and writes the report JSON next to this file.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import evaluator  # noqa: E402  frozen v1.0.5 arithmetic, imported not copied
import transforms  # noqa: E402

EVALUATOR_V11_VERSION = "evaluator-v1.1-2026-12-13"
REGIMES = (
    ("legacy_pre_story", None, "2026-12-05"),
    ("story_first", "2026-12-06", "2026-12-11"),
    ("cplus_every_fixture", "2026-12-12", None),
)


def _regime(date):
    for name, lo, hi in REGIMES:
        if (lo is None or date >= lo) and (hi is None or date <= hi):
            return name
    return "unknown"


def _split(picks, key_fn):
    groups = {}
    for p in picks:
        groups.setdefault(key_fn(p), []).append(p)
    return {k: evaluator.score_picks(v) for k, v in sorted(groups.items())}


def _clv(picks):
    decisive = [p for p in picks if p.get("outcome") in (1, 0)]
    with_clv = [p for p in decisive if p.get("clv_log") is not None]
    return {
        "n_decisive": len(decisive),
        "n_with_clv": len(with_clv),
        "coverage": round(len(with_clv) / len(decisive), 6) if decisive else 0.0,
        "mean_log": (round(sum(p["clv_log"] for p in with_clv) / len(with_clv), 6)
                     if with_clv else None),
        "note": ("CLV is reported with coverage; rows without a closing "
                 "price are excluded, never imputed. Evaluator rows carry "
                 "clv_log=None until closing prices are joined per pick; "
                 "coverage 0.0 means not joined, not zero CLV."),
    }


def counterfactual(picks, spec):
    """Score an allow-listed transform on the same rows (frozen bootstrap)."""
    _, held = evaluator.heldout_split(picks)
    rows = [p for p in held if p.get("outcome") in (1, 0)
            and p.get("p_raw") is not None and p.get("fair") is not None]
    before = [(p["p_raw"], p["outcome"]) for p in rows]
    after = [(transforms.apply_transform(p, spec), p["outcome"]) for p in rows]
    mean, lo, hi = evaluator.paired_bootstrap_ci(before, after)
    return {
        "transform": spec.get("transform"),
        "params": spec.get("params", {}),
        "n_decisive": len(rows),
        "before_logloss": evaluator.score_picks(rows)["logloss_model"],
        "after_logloss": round(evaluator.log_loss(after), 6) if after else None,
        "delta_logloss": mean,
        "bootstrap_ci": [lo, hi],
    }


def build_report(picks):
    _, held = evaluator.heldout_split(picks)
    overall = evaluator.score_picks(held)
    return {
        "evaluator_version": EVALUATOR_V11_VERSION,
        "frozen_arithmetic": evaluator.EVALUATOR_VERSION,
        "gate_metric": "log_loss",
        "gate": {"min_n_decisive": 300,
                 "n_decisive": overall["n_decisive"],
                 "gate_met": overall["n_decisive"] >= 300},
        "heldout_dates": sorted({p["date"] for p in held}),
        "overall": overall,
        "by_regime": _split(held, lambda p: _regime(p["date"])),
        "by_family": _split(held, lambda p: p.get("family") or "unknown"),
        "by_story": _split(held, lambda p: "pivoted" if p.get("pivoted")
                           else "story_direct"),
        "by_shadow": _split(
            held, lambda p: "thin_data" if p.get("thin_data") else "clean"),
        "clv": _clv(held),
        "rps": {
            "model": overall["brier_model"],
            "market": overall["brier_market"],
            "note": ("binary RPS: for win/lose rows the ranked probability "
                     "score equals the Brier score exactly; an ordered "
                     "1X2 RPS needs per-outcome probabilities the archive "
                     "does not carry and is not claimed."),
        },
    }


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    out = os.path.join(HERE, "evaluator_v11_report.json")
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
    picks, src = evaluator.load_picks()
    report = build_report(picks)
    report["source"] = src
    # Standing counterfactuals: P2-201 (held keep) and its shrink component.
    report["counterfactuals"] = {
        "P2-201_temp_shrink": counterfactual(
            picks, {"transform": "temp_shrink",
                    "params": {"T": 1.5, "alpha": 0.5}}),
        "P2-203_shrink_only": counterfactual(
            picks, {"transform": "shrink_to_fair", "params": {"alpha": 0.5}}),
        "H7-RT01_conditional_temperature": counterfactual(
            picks, {"transform": "conditional_temperature",
                    "params": {"temperature_by_date":
                               transforms.conditional_temperature_map(picks)}}),
    }
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    print(f"{EVALUATOR_V11_VERSION}: n={report['overall']['n_decisive']} "
          f"logloss model {report['overall']['logloss_model']} vs market "
          f"{report['overall']['logloss_market']} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
