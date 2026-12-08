#!/usr/bin/env python3
"""Dual-score calibration-map gate + calibration diagnostics (P5) — staged,
A4 addition.

Approved by Peter 1 Dec 2026 ~19:50 WAT (P5 gate requirement).
Papers (all verified live on arXiv 1 Dec 2026):
- Guo, Pleiss, Sun & Weinberger 2017, "On Calibration of Modern Neural
  Networks", arXiv:1706.04599 — temperature scaling (one parameter on
  logit(p)) calibrates without overfitting.
  https://arxiv.org/abs/1706.04599
- Foulley 2021 (rev. 2024), "More on verification of probability forecasts
  for football outcomes", arXiv:2106.14345 — mean scores hide reliability
  vs discrimination; decompose them.
  https://arxiv.org/abs/2106.14345
- Dimitriadis, Gneiting, Jordan & Vogel 2023, "Evaluating Probabilistic
  Classifiers: The Triptych", arXiv:2301.10803 — reliability diagram + ROC
  + Murphy diagram; MCB/DSC/UNC decomposition of a mean score (CORP/PAV).
  https://arxiv.org/abs/2301.10803
- Błasiok & Nakkiran 2023, "Smooth ECE", arXiv:2309.12236 — binned ECE
  suffers discontinuity/binning arbitrariness; kernel-smoothed ECE is a
  consistent calibration measure. https://arxiv.org/abs/2309.12236
- Foster & Hart 2026, "Proper Calibeating", arXiv:2605.26703 — calibration
  always implies proper calibration, but calibeating need NOT imply proper
  calibeating: beating a forecaster on the quadratic (Brier) rule does not
  guarantee beating it on every proper rule, including log-loss.
  https://arxiv.org/abs/2605.26703 — verified live 1 Dec 2026.
- Wheatcroft 2019, "Evaluating probabilistic forecasts of football matches:
  The case against the Ranked Probability Score", arXiv:1908.08980 — the
  ignorance (log) score identifies perfect forecasts fastest; RPS is the
  football convention for REPORTING, not for decisions.
  https://arxiv.org/abs/1908.08980 — verified live 1 Dec 2026.

THE GATE (this module): a fitted calibration map (at the 30-day gate, the
1-parameter temperature scaling on logit(p) that replaces the interim band
map) ships ONLY if, on HELD-OUT scored rows, it improves on BOTH
    (1) Brier score, AND
    (2) log-loss (ignorance score, the primary gate metric alongside Brier),
each improvement confirmed by a paired 95% bootstrap CI excluding zero,
at n >= minN 300 (same bar as the RPS gate). A map that fails EITHER is
REJECTED and the band map stays. Rationale: Foster & Hart — a Brier-only
win does not guarantee a log-loss win; Wheatcroft — log-loss is the
sharper discriminator, so it is the primary metric, with Brier alongside
it. ADVISORY ONLY — the gate recommends; a human decides; it never
auto-applies.

SCOPE: this module JUDGES a candidate map; it does not fit the production
map. The production fit lives in A8/model_core at the 30-day gate.
``fit_temperature_scale`` here is a REFERENCE fitter (grid search on
log-loss) for the gate's tests and for A8 to check against — nothing in
this module ships a map by itself. Per-family parameters need enough
scored picks per family — do not fit them on <30 days; the gate itself is
run PER FAMILY (``family`` label carried in every report). For 1X2
(3-class) the correct multiclass successor is Dirichlet calibration (Kull
et al. 2019, arXiv:1910.12656); binary temperature/Platt stays correct for
binary markets (O/U, BTTS, DNB) — the binary form is what this module
implements, because a scored pick is a binary won/lost event with one
claimed probability. Isotonic last, if ever (it worsened log-loss on
average in the cited evidence).

DIAGNOSTICS (land now, no fitted model needed): per-family reliability
table, kernel-smoothed ECE, and the Murphy MCB/DSC/UNC decomposition of
the mean Brier score via PAV recalibration. A deliberately miscalibrated
pick set must show up as MCB (miscalibration), not DSC (discrimination).

Stdlib only. No I/O except the optional JSON report writer and the CLI.
No booking, no staking, no Under-direction anything.
"""

import json
import math
import random

MIN_N = 300  # same bar as the RPS gate
GATE_BOOTSTRAP_RESAMPLES = 1000
GATE_SEED = 7  # same seed the RPS gate uses; seeded so the gate is reproducible
_EPS = 1e-12

# D15 (Phase 1, 3 Dec 2026 — Q1, Wheatcroft 2019, arXiv:1908.08980):
# LOG-LOSS is the primary gate metric. This dual-score gate already
# requires BOTH Brier and log-loss to improve (Foster & Hart 2026); D15
# names log-loss the PRIMARY of the two — it is listed first, and it is
# the metric that decides model-vs-market, map shipping and weight
# changes. RPS decides nothing: it is a reporting secondary, kept for
# cross-paper comparison. No RPS target is deleted until the D15
# backtest (panel.discrimination_backtest) runs at n >= 300 — only 1
# scored day exists, so that backtest cannot run yet (see panel.py and
# PATCHES.md).
PRIMARY_GATE_METRIC = "log_loss"
SECONDARY_GATE_METRIC = "brier"
REPORTING_METRIC = "rps"


def _clip(p):
    return min(max(float(p), _EPS), 1.0 - _EPS)


# ── proper scores (binary pick: claimed prob p, outcome y in {0, 1}) ──

def brier_binary(p, y):
    """Brier score for one binary pick: (p - y)^2. Lower is better."""
    return (_clip(p) - float(y)) ** 2


def logloss_binary(p, y):
    """Log-loss (ignorance score, nats) for one binary pick. Lower is
    better. The primary gate metric alongside Brier (Wheatcroft 2019)."""
    p = _clip(p)
    return -(math.log(p) if y else math.log(1.0 - p))


def mean_scores(probs, outcomes):
    """(mean Brier, mean log-loss) over parallel lists. Pushes must be
    excluded by the caller — a push carries no win/loss information."""
    n = len(outcomes)
    if n == 0 or len(probs) != n:
        raise ValueError("mean_scores: mismatched/empty inputs")
    b = sum(brier_binary(p, y) for p, y in zip(probs, outcomes)) / n
    l = sum(logloss_binary(p, y) for p, y in zip(probs, outcomes)) / n
    return b, l


# ── temperature scaling (REFERENCE fitter — production fit is A8's) ──

def apply_temperature_scale(p, T):
    """p_cal = σ(logit(p) / T). T > 1 flattens overconfident forecasts
    toward 0.5; T < 1 sharpens them. Temperature cannot move the base
    rate (it maps 0.5 → 0.5) — a base-rate bias needs a Platt intercept,
    fitted separately (P5 §c.5)."""
    p = _clip(p)
    logit = math.log(p / (1.0 - p))
    z = logit / float(T)
    return 1.0 / (1.0 + math.exp(-z))


def fit_temperature_scale(train_probs, train_outcomes,
                          t_lo=0.5, t_hi=5.0, step=0.01):
    """REFERENCE fitter: grid-search T minimising train log-loss.
    For the gate's tests and for A8 to check the production fit against.
    Does NOT ship a map — the production fit lives in A8/model_core at
    the 30-day gate, judged on held-out rows by ``dual_score_gate``."""
    best_T, best_ll = 1.0, None
    T = t_lo
    while T <= t_hi + 1e-12:
        ll = sum(logloss_binary(apply_temperature_scale(p, T), y)
                 for p, y in zip(train_probs, train_outcomes))
        ll /= len(train_outcomes)
        if best_ll is None or ll < best_ll - 1e-12:
            best_T, best_ll = T, ll
        T += step
    return round(best_T, 2)


# ── the dual-score gate ──────────────────────────────────────────────

def _bootstrap_ci_mean(diffs, n_resamples=GATE_BOOTSTRAP_RESAMPLES,
                       seed=GATE_SEED, level=0.95):
    n = len(diffs)
    rng = random.Random(seed)
    means = []
    for _ in range(n_resamples):
        s = 0.0
        for _ in range(n):
            s += diffs[rng.randrange(n)]
        means.append(s / n)
    means.sort()
    tail = (1.0 - level) / 2.0
    lo = means[int(n_resamples * tail)]
    hi = means[min(int(n_resamples * (1.0 - tail)), n_resamples - 1)]
    return lo, hi


def dual_score_gate(baseline_probs, candidate_probs, outcomes,
                    family=None, min_n=MIN_N,
                    n_bootstrap=GATE_BOOTSTRAP_RESAMPLES, seed=GATE_SEED):
    """P5 gate: a fitted calibration map ships only if it improves BOTH
    held-out Brier AND held-out log-loss, each with a paired 95%
    bootstrap CI excluding zero, at n >= minN 300.

    ``baseline_probs``: the current map's claimed probabilities (the
    interim band map today); ``candidate_probs``: the fitted map's;
    ``outcomes``: 1.0 won / 0.0 lost per pick (pushes excluded by the
    caller). Improvement is baseline − candidate (positive = candidate
    better). Advisory only: the return is a recommendation; a human
    decides; the gate never auto-applies. A map that fails either metric
    is REJECTED and the band map stays.
    """
    n = len(outcomes)
    result = {
        "gate": ("P5 dual-score calibration-map gate "
                 "(Foster & Hart 2026, arXiv:2605.26703; "
                 "Wheatcroft 2019, arXiv:1908.08980)"),
        "family": family,
        "primary_metric": PRIMARY_GATE_METRIC,
        "primary_metric_name": "log-loss (ignorance score)",
        "secondary_metric": SECONDARY_GATE_METRIC,
        "reporting_metric": REPORTING_METRIC,
        "accept": False,
        "n": n,
        "min_n": min_n,
        "brier": {},
        "logloss": {},
        "reason": "",
        "recommendation": (
            "Do not ship the fitted map. The band map stays. "
            "The gate never auto-applies."),
    }
    if n < min_n:
        result["reason"] = (
            f"INSUFFICIENT_SAMPLES (n={n} < min_n={min_n}) — measurement "
            "only. A calibration map fitted or judged on fewer rows than "
            "the RPS gate bar is not evidence.")
        return result
    if len(baseline_probs) != n or len(candidate_probs) != n:
        result["reason"] = "REFUSED — baseline/candidate/outcome mismatch."
        return result
    b_base, l_base = mean_scores(baseline_probs, outcomes)
    b_cand, l_cand = mean_scores(candidate_probs, outcomes)
    b_diffs = [brier_binary(b, y) - brier_binary(c, y)
               for b, c, y in zip(baseline_probs, candidate_probs, outcomes)]
    l_diffs = [logloss_binary(b, y) - logloss_binary(c, y)
               for b, c, y in zip(baseline_probs, candidate_probs, outcomes)]
    b_lo, b_hi = _bootstrap_ci_mean(b_diffs, n_resamples=n_bootstrap, seed=seed)
    l_lo, l_hi = _bootstrap_ci_mean(l_diffs, n_resamples=n_bootstrap, seed=seed)
    result["brier"] = {
        "baseline": round(b_base, 6), "candidate": round(b_cand, 6),
        "improvement": round(b_base - b_cand, 6),
        "ci95": [round(b_lo, 6), round(b_hi, 6)],
        "improves": bool(b_lo > 0),
    }
    result["logloss"] = {
        "baseline": round(l_base, 6), "candidate": round(l_cand, 6),
        "improvement": round(l_base - l_cand, 6),
        "ci95": [round(l_lo, 6), round(l_hi, 6)],
        "improves": bool(l_lo > 0),
    }
    b_ok, l_ok = result["brier"]["improves"], result["logloss"]["improves"]
    if b_ok and l_ok:
        result["accept"] = True
        result["reason"] = (
            "ACCEPTED — the fitted map improves BOTH held-out Brier "
            f"(Δ={b_base - b_cand:+.5f}, 95% CI [{b_lo:+.5f}, {b_hi:+.5f}]) "
            f"and held-out log-loss (Δ={l_base - l_cand:+.5f}, 95% CI "
            f"[{l_lo:+.5f}, {l_hi:+.5f}]), CIs excluding zero.")
        result["recommendation"] = (
            "Gate ACCEPTED — the fitted map MAY ship, by human decision "
            "only. The gate recommends; it never auto-applies.")
    elif b_ok and not l_ok:
        result["reason"] = (
            "REJECTED — Brier improves but log-loss does not "
            f"(log-loss 95% CI [{l_lo:+.5f}, {l_hi:+.5f}] includes zero). "
            "Per Foster & Hart, a Brier-only win does not guarantee a "
            "log-loss win. The band map stays.")
    elif l_ok and not b_ok:
        result["reason"] = (
            "REJECTED — log-loss improves but Brier does not "
            f"(Brier 95% CI [{b_lo:+.5f}, {b_hi:+.5f}] includes zero). "
            "Both scores must improve. The band map stays.")
    else:
        result["reason"] = (
            "REJECTED — neither Brier nor log-loss improves reliably "
            f"(Brier 95% CI [{b_lo:+.5f}, {b_hi:+.5f}]; log-loss 95% CI "
            f"[{l_lo:+.5f}, {l_hi:+.5f}]). The band map stays.")
    return result


# ── diagnostics (land now; no fitted model needed) ───────────────────

def reliability_table(probs, outcomes, n_bins=10):
    """Binned reliability data for the review report: per bin, n,
    mean predicted probability and observed win rate. Bin counts are
    reported so thin bins are visible as thin — with ~180 picks/day,
    fixed 10%-bin ECE is noisy, which is why SmoothECE (below) is the
    honest headline number."""
    bins = [{"n": 0, "pred_sum": 0.0, "win_sum": 0.0}
            for _ in range(n_bins)]
    for p, y in zip(probs, outcomes):
        i = min(int(_clip(p) * n_bins), n_bins - 1)
        bins[i]["n"] += 1
        bins[i]["pred_sum"] += float(p)
        bins[i]["win_sum"] += float(y)
    out = []
    for i, b in enumerate(bins):
        if b["n"] == 0:
            out.append({"bin": [round(i / n_bins, 2),
                                round((i + 1) / n_bins, 2)],
                        "n": 0, "mean_pred": None, "observed_rate": None})
        else:
            out.append({"bin": [round(i / n_bins, 2),
                                round((i + 1) / n_bins, 2)],
                        "n": b["n"],
                        "mean_pred": round(b["pred_sum"] / b["n"], 4),
                        "observed_rate": round(b["win_sum"] / b["n"], 4)})
    return out


def smooth_ece(probs, outcomes, bandwidth=0.05):
    """Kernel-smoothed ECE (Błasiok & Nakkiran 2023, arXiv:2309.12236):
    E[ | E[y | p] − p | ] with E[y | p] estimated by a Gaussian kernel
    around each forecast. No bin edges, no binning arbitrariness — the
    honest headline calibration number while daily pick counts are thin.
    Returns a float in [0, 1]; ~0 is calibrated."""
    n = len(probs)
    if n == 0:
        return None
    total = 0.0
    for i, p in enumerate(probs):
        num = 0.0
        den = 0.0
        for j, q in enumerate(probs):
            z = (float(p) - float(q)) / bandwidth
            k = math.exp(-0.5 * z * z)
            num += k * float(outcomes[j])
            den += k
        cond = num / den if den > 0 else float(outcomes[i])
        total += abs(cond - float(p))
    return total / n


def _pav(values, outcomes):
    """Pool Adjacent Violators: isotonic (non-decreasing) recalibration
    of the outcomes against the sorted forecast values. Returns the
    recalibrated value per row, in the original order. (CORP approach,
    Dimitriadis et al. 2023.)"""
    order = sorted(range(len(values)), key=lambda i: values[i])
    vals = [float(values[i]) for i in order]
    ys = [float(outcomes[i]) for i in order]
    # blocks: [sum_y, count, start_index]
    blocks = []
    for v, y in zip(vals, ys):
        blocks.append([y, 1])
        while len(blocks) >= 2 and (
                blocks[-2][0] / blocks[-2][1]
                > blocks[-1][0] / blocks[-1][1]):
            b2 = blocks.pop()
            b1 = blocks.pop()
            blocks.append([b1[0] + b2[0], b1[1] + b2[1]])
    recal_sorted = []
    for s, c in blocks:
        recal_sorted.extend([s / c] * c)
    out = [0.0] * len(values)
    for pos, i in enumerate(order):
        out[i] = recal_sorted[pos]
    return out


def mcb_dsc_unc(probs, outcomes):
    """Murphy decomposition of the mean Brier score (binary picks):
    Brier = UNC − DSC + MCB, where UNC is the uncertainty of the base
    rate, DSC the discrimination (resolution) of the recalibrated
    forecasts, and MCB the miscalibration. A deliberately miscalibrated
    pick set shows up as MCB, not DSC — that is the test this exists for.
    (Dimitriadis et al. 2023 triptych; Foulley 2021.)

    The identity holds exactly only when the PAV cross-term vanishes.
    It does NOT vanish when forecasts pooled into one PAV block differ
    (e.g. many picks sharing one confidence value): then Brier exceeds
    UNC − DSC + MCB by twice the cross-term, and ``identity_holds`` is
    False. The residual is reported as ``identity_residual`` (same name
    as calibration_diagnostics.mcb_dsc_unc, whose MCB/DSC are defined
    via brier_recal so its identity is exact by construction) — never
    hidden, never rounded away.
    """
    n = len(outcomes)
    if n == 0:
        raise ValueError("mcb_dsc_unc: no rows")
    ybar = sum(float(y) for y in outcomes) / n
    unc = ybar * (1.0 - ybar)
    q = _pav(probs, outcomes)
    dsc = sum((qi - ybar) ** 2 for qi in q) / n
    mcb = sum((float(p) - qi) ** 2 for p, qi in zip(probs, q)) / n
    brier = sum(brier_binary(p, y) for p, y in zip(probs, outcomes)) / n
    return {
        "brier": round(brier, 6),
        "unc": round(unc, 6),
        "dsc": round(dsc, 6),
        "mcb": round(mcb, 6),
        "identity_holds": abs((unc - dsc + mcb) - brier) < 1e-9,
        "identity_residual": round(brier - (unc - dsc + mcb), 6),
    }


def diagnostics_block(probs, outcomes, family=None):
    """One review-ready diagnostics block per family: reliability table,
    SmoothECE, and the MCB/DSC/UNC split. Pure reporting — never a gate
    input by itself."""
    brier, logloss = mean_scores(probs, outcomes)
    return {
        "family": family,
        "n": len(outcomes),
        "mean_brier": round(brier, 6),
        "mean_logloss": round(logloss, 6),
        "smooth_ece": (round(smooth_ece(probs, outcomes), 6)
                       if probs else None),
        "reliability": reliability_table(probs, outcomes),
        "decomposition": mcb_dsc_unc(probs, outcomes),
    }


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        description="P5 dual-score calibration-map gate.")
    ap.add_argument("--baseline", required=True,
                    help="JSON list of {prob, outcome} under the current map")
    ap.add_argument("--candidate", required=True,
                    help="JSON list of {prob, outcome} under the fitted map")
    ap.add_argument("--family", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    def _load(path):
        with open(path) as f:
            data = json.load(f)
        rows = data.get("rows", data) if isinstance(data, dict) else data
        probs, outcomes = [], []
        for r in rows:
            o = str(r.get("outcome", "")).strip().upper()
            if o == "P":
                continue  # pushes carry no win/loss information
            if o in ("W", "L") and r.get("prob") is not None:
                probs.append(float(r["prob"]))
                outcomes.append(1.0 if o == "W" else 0.0)
        return probs, outcomes

    bp, bo = _load(args.baseline)
    cp, co = _load(args.candidate)
    if bo != co:
        raise SystemExit("baseline and candidate outcomes differ")
    result = dual_score_gate(bp, cp, bo, family=args.family)
    print(json.dumps(result, indent=1))
    if args.out:
        with open(args.out, "w") as f:
            json.dump(result, f, indent=1)
        print(f"wrote {args.out}")
    return 0 if result.get("accept") else 1


if __name__ == "__main__":
    raise SystemExit(main())
