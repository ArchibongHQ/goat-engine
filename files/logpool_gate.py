#!/usr/bin/env python3
"""Log-opinion-pool-weight gate (P1, Pitcan 2026) — staged, A4 addition.

Approved by Peter 1 Dec 2026 ~19:50 WAT ("P1 log-pool gate into A4/C1 now").
Paper: Yannik Pitcan, "Does a Structural Model Add Anything to the Closing
Price? Calibrated forecasting, incremental information, and match leverage
in the Italian Serie A", arXiv:2608.11505 (stat.AP, submitted 11 Aug 2026),
https://arxiv.org/abs/2608.11505 — verified live on arXiv 1 Dec 2026.

THE TEST (Pitcan §5.5, §6.3): for a candidate model with 1X2 probabilities
p_m and the de-vigged market fair price p_f, fit the logarithmic opinion
pool

    pooled(w) ∝ p_m^w · p_f^(1-w),   w ∈ [0, 1]

by log-loss on scored rows. The fitted weight w is the primary reported
quantity: it asks whether the model carries information the market price
has not already absorbed. Pitcan's result on 7,220 Serie A matches: a
tuned Dixon-Coles model (53.4% accuracy, RPS 0.1972 vs the market's
0.1905; paired RPS diff +0.0067, 95% CI [0.0046, 0.0088]) earns w = 0.000
— a genuine boundary solution on validation and test alike (the log-loss
profile is monotone increasing in w). A shots-on-target variant earns
w = 0.35 against the goals model but still 0.000 against the market.

THE GATE (this module): a candidate model/feature may influence any
selection ONLY if, on held-out scored rows,
    (1) n >= minN 300 (same bar as the RPS gate),
    (2) fitted w > 0 (exactly — the boundary solution is 0.0, never a
        small epsilon), AND
    (3) the paired 95% bootstrap CI on the log-loss improvement
        (market-only minus pooled-at-w) excludes zero.
Accuracy alone never passes: a candidate can beat the market on raw
accuracy and still earn w = 0 (see the mutation test). ADVISORY ONLY —
the gate recommends; a human (Peter) decides; it never auto-applies.
The verdict is recorded in the findings register and cannot be overridden
except by Peter.

PER MARKET FAMILY, NOT GLOBALLY: Pitcan's null is Serie A 1X2 only. It
does not prove no edge exists in corners/halves/lower leagues, so the
gate is run per family (the ``family`` label is carried in every report)
and a w ≈ 0 on 1X2 says nothing about corners.

06:30 REVIEW FRAMING (Pitcan): report calibration slope separately from
sharpness, and report the pool weight of G.O.A.T.'s own judgement vs the
market fair price. ``review_block`` does exactly that: slope/intercept
from an OLS recalibration regression, sharpness (spread of the forecasts),
and w for the judgement probabilities vs the market fair triple.

The market benchmark is the de-vigged fair price (SportyBet NG
proportional de-vig today; OO-EPC under P3/E5 later; Pinnacle via E2
where available). Which de-vig produced the benchmark changes the
benchmark, not the gate — so every report MUST carry ``market_source``,
and the gate refuses to run without one.

Stdlib only. No I/O except the optional JSON report writer and the CLI.
No booking, no staking, no Under-direction anything.

D1 (Phase 1, 3 Dec 2026): the gate above is now ENFORCED, not only
reported — ``may_influence_pick`` / ``apply_gate_to_pick`` /
``gate_and_apply`` below are the enforcement entry points. A model with
w <= 0 cannot change a pick; w > 0 with a clean CI can (by human
decision). Enforcement never removes a leg: a blocked model pick reverts
to the engine pick, unchanged.
"""

import json
import math
import random

MIN_N = 300  # same bar as the RPS significance gate
GATE_BOOTSTRAP_RESAMPLES = 1000
GATE_SEED = 7  # same seed the RPS gate uses; seeded so the gate is reproducible
OUTCOMES = ("home", "draw", "away")
_EPS = 1e-12


# ── scoring helpers ──────────────────────────────────────────────────

def _clip(p):
    return min(max(float(p), _EPS), 1.0 - _EPS)


def _norm(triple):
    s = sum(triple)
    if s <= 0:
        return None
    return tuple(x / s for x in triple)


def pooled_probs(p_model, p_market, w):
    """Logarithmic opinion pool of two 1X2 triples at weight w.

    pooled ∝ p_model^w · p_market^(1-w), renormalised. w = 0 returns the
    market triple exactly; w = 1 returns the model triple exactly.
    Returns None if either triple is unusable.
    """
    try:
        pm = [float(x) for x in p_model]
        pf = [float(x) for x in p_market]
    except (TypeError, ValueError):
        return None
    if len(pm) != 3 or len(pf) != 3:
        return None
    if any(x <= 0 for x in pm) or any(x <= 0 for x in pf):
        return None
    if abs(sum(pm) - 1.0) > 0.02 or abs(sum(pf) - 1.0) > 0.02:
        return None
    out = []
    for m, f in zip(pm, pf):
        out.append((m ** w) * (f ** (1.0 - w)) if w not in (0.0, 1.0)
                   else (f if w == 0.0 else m))
    return _norm(out)


def _logloss(triple, outcome):
    idx = OUTCOMES.index(outcome)
    return -math.log(_clip(triple[idx]))


def mean_logloss(triples, outcomes):
    """Mean log-loss (ignorance score, nats) of 1X2 triples vs outcomes."""
    if not triples:
        return None
    return sum(_logloss(t, o) for t, o in zip(triples, outcomes)) / len(triples)


def fit_logpool_weight(model_probs, market_probs, outcomes,
                       grid_step=0.01, refine_step=0.001):
    """Fit w ∈ [0, 1] by log-loss on scored rows.

    Grid search at ``grid_step``, then a refine pass around the best grid
    point at ``refine_step``. Returns (w_hat, ll_at_w, ll_market_only).
    The boundary solution is returned as exactly 0.0 when the market-only
    pool wins — as in Pitcan, where the log-loss profile is monotone
    increasing in w and the optimum sits on the boundary.
    """
    n = len(outcomes)
    if n == 0 or len(model_probs) != n or len(market_probs) != n:
        raise ValueError("fit_logpool_weight: mismatched/empty inputs")
    ll_market = mean_logloss(market_probs, outcomes)
    best_w, best_ll = 0.0, ll_market
    steps = int(round(1.0 / grid_step))
    for i in range(steps + 1):
        w = i * grid_step
        pooled = [pooled_probs(m, f, w)
                  for m, f in zip(model_probs, market_probs)]
        if any(p is None for p in pooled):
            continue
        ll = mean_logloss(pooled, outcomes)
        if ll < best_ll - 1e-12:
            best_w, best_ll = w, ll
    if best_w > 0.0:
        lo = max(0.0, best_w - grid_step)
        hi = min(1.0, best_w + grid_step)
        w = lo
        while w <= hi + 1e-12:
            pooled = [pooled_probs(m, f, w)
                      for m, f in zip(model_probs, market_probs)]
            if all(p is not None for p in pooled):
                ll = mean_logloss(pooled, outcomes)
                if ll < best_ll - 1e-12:
                    best_w, best_ll = w, ll
            w += refine_step
    return best_w, best_ll, ll_market


def _bootstrap_ci_mean(diffs, n_resamples=GATE_BOOTSTRAP_RESAMPLES,
                       seed=GATE_SEED, level=0.95):
    """Percentile bootstrap CI for the mean of paired diffs (seeded)."""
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


# ── calibration slope / sharpness (review diagnostics, never gate inputs)

def reliability_slope_intercept(model_probs, outcomes, outcome="home"):
    """OLS recalibration regression of the outcome indicator on the
    model's probability for ``outcome``: y = a + b·p.

    Returns (slope, intercept). A slope near 1 with intercept near 0 is
    calibrated; slope < 1 is overconfident (forecasts too extreme),
    slope > 1 underconfident. Pitcan: the Dixon-Coles model is better
    calibrated than the market on the home-win margin (slope 0.995 vs
    1.103) but less sharp — calibration and sharpness are different
    qualities and are reported separately, never collapsed into one number.
    """
    idx = OUTCOMES.index(outcome)
    ps = [float(t[idx]) for t in model_probs]
    ys = [1.0 if o == outcome else 0.0 for o in outcomes]
    n = len(ps)
    if n < 2:
        return None, None
    mp = sum(ps) / n
    my = sum(ys) / n
    var = sum((p - mp) ** 2 for p in ps)
    if var <= 0:
        return None, None
    cov = sum((p - mp) * (y - my) for p, y in zip(ps, ys))
    slope = cov / var
    return slope, my - slope * mp


def sharpness(model_probs, outcome="home"):
    """Spread of the forecasts for ``outcome``: mean squared deviation
    from their own mean. A sharper forecaster issues more extreme, more
    spread-out probabilities. Reported beside the slope, never instead
    of it — the market's advantage in Pitcan is discrimination
    (sharpness), not honesty (calibration)."""
    idx = OUTCOMES.index(outcome)
    ps = [float(t[idx]) for t in model_probs]
    if not ps:
        return None
    mp = sum(ps) / len(ps)
    return sum((p - mp) ** 2 for p in ps) / len(ps)


# ── the gate ─────────────────────────────────────────────────────────

def logpool_gate(model_probs, market_probs, outcomes, family="1x2",
                 market_source=None, min_n=MIN_N,
                 n_bootstrap=GATE_BOOTSTRAP_RESAMPLES, seed=GATE_SEED):
    """P1 log-pool-weight gate for one candidate model on one family.

    ``model_probs`` / ``market_probs``: parallel lists of 1X2 triples
    (home, draw, away); ``outcomes``: parallel "home"/"draw"/"away".
    ``market_source``: REQUIRED label naming the de-vig that produced
    the market benchmark (e.g. "sportybet-ng proportional",
    "pinnacle oddspapi history", "sportybet-ng oo-epc") — the gate
    refuses to run without it, because the benchmark defines the test.

    Accept iff n >= min_n AND w_hat > 0 AND the paired 95% bootstrap CI
    on the log-loss improvement (market-only minus pooled-at-w) lies
    entirely above zero. Advisory only: the return is a recommendation;
    a human decides; the gate never auto-applies. The verdict is recorded
    in the findings register and cannot be overridden except by Peter.
    """
    n = len(outcomes)
    result = {
        "gate": "P1 log-pool-weight gate (Pitcan 2026, arXiv:2608.11505)",
        "family": family,
        "market_source": market_source,
        "accept": False,
        "n": n,
        "min_n": min_n,
        "w": None,
        "ll_market": None,
        "ll_pooled": None,
        "improvement": None,
        "ci_lower": None,
        "ci_upper": None,
        "reason": "",
        "recommendation": (
            "Do not let this model influence any selection. "
            "The gate never auto-applies."),
    }
    if market_source is None:
        result["reason"] = (
            "REFUSED — no market_source label: the de-vigged market "
            "benchmark defines the test, and an unlabelled benchmark is "
            "not a test.")
        return result
    if n < min_n:
        result["reason"] = (
            f"INSUFFICIENT_SAMPLES (n={n} < min_n={min_n}) — measurement "
            "only. A pool weight fitted on fewer rows than the RPS gate "
            "bar is not evidence the model knows anything.")
        return result
    if len(model_probs) != n or len(market_probs) != n:
        result["reason"] = "REFUSED — model/market/outcome lists mismatch."
        return result
    w, ll_pooled, ll_market = fit_logpool_weight(
        model_probs, market_probs, outcomes)
    improvement = ll_market - ll_pooled
    result.update({
        "w": round(w, 4),
        "ll_market": round(ll_market, 6),
        "ll_pooled": round(ll_pooled, 6),
        "improvement": round(improvement, 6),
    })
    if w <= 0.0:
        result["reason"] = (
            f"REJECTED — fitted pool weight w = 0.000 (boundary solution): "
            "the model adds nothing the market price has not already "
            "absorbed, however good its accuracy looks. This is Pitcan's "
            "null result; NO-FLIP is the honest outcome.")
        return result
    diffs = []
    for m, f, o in zip(model_probs, market_probs, outcomes):
        pooled = pooled_probs(m, f, w)
        if pooled is None:
            continue
        diffs.append(_logloss(f, o) - _logloss(pooled, o))
    if len(diffs) != n:
        result["reason"] = "REFUSED — unusable probability triples in input."
        return result
    lo, hi = _bootstrap_ci_mean(diffs, n_resamples=n_bootstrap, seed=seed)
    result["ci_lower"] = round(lo, 6)
    result["ci_upper"] = round(hi, 6)
    if lo > 0:
        result["accept"] = True
        result["reason"] = (
            f"ACCEPTED — w={w:.3f} > 0 and the paired 95% bootstrap CI on "
            f"the log-loss improvement [{lo:.5f}, {hi:.5f}] excludes zero: "
            "the model carries information the market price lacks, on this "
            "family, at this n.")
        result["recommendation"] = (
            "Gate ACCEPTED — the model MAY influence selection, by human "
            "decision only. The gate recommends; it never auto-applies.")
    else:
        result["reason"] = (
            f"REJECTED — w={w:.3f} > 0 but the paired 95% bootstrap CI on "
            f"the log-loss improvement [{lo:.5f}, {hi:.5f}] includes zero: "
            "the apparent information is indistinguishable from noise at "
            f"n={n}.")
    return result


# ── row-based entry points (build_rows-shaped rows) ──────────────────

def _triple(row, key):
    p = row.get(key)
    if isinstance(p, dict):
        try:
            t = tuple(float(p[k]) for k in OUTCOMES)
        except (KeyError, TypeError, ValueError):
            return None
        if abs(sum(t) - 1.0) > 0.02:
            return None
        return t
    if isinstance(p, (list, tuple)) and len(p) == 3:
        try:
            t = tuple(float(x) for x in p)
        except (TypeError, ValueError):
            return None
        if abs(sum(t) - 1.0) > 0.02:
            return None
        return t
    return None


def _outcome(row):
    o = row.get("outcome") or row.get("actualResult") or row.get("result")
    if isinstance(o, dict):
        o = o.get("outcome")
    if not isinstance(o, str):
        return None
    o = o.strip().lower()
    return o if o in OUTCOMES else None


def gate_for_rows(rows, family="1x2", market_source=None,
                  model_key="probabilities",
                  market_key="market_probabilities",
                  min_n=MIN_N, n_bootstrap=GATE_BOOTSTRAP_RESAMPLES,
                  seed=GATE_SEED):
    """Row-based P1 gate: each row carries the model's 1X2 triple under
    ``model_key`` (default "probabilities" — the candidate's probabilities)
    and the de-vigged market fair triple under ``market_key`` (default
    "market_probabilities"), plus an outcome. Rows missing either triple
    or the outcome are skipped and counted — a skipped row is not a
    scored row. Returns the gate verdict plus a ``review_block`` (Pitcan
    framing: calibration slope/intercept and sharpness for the model's
    home probability, reported separately; and the same for the market).
    """
    model, market, outcomes = [], [], []
    skipped = 0
    for row in rows:
        pm = _triple(row, model_key)
        pf = _triple(row, market_key)
        o = _outcome(row)
        if pm is None or pf is None or o is None:
            skipped += 1
            continue
        model.append(pm)
        market.append(pf)
        outcomes.append(o)
    verdict = logpool_gate(model, market, outcomes, family=family,
                           market_source=market_source, min_n=min_n,
                           n_bootstrap=n_bootstrap, seed=seed)
    m_slope, m_int = reliability_slope_intercept(model, outcomes)
    f_slope, f_int = reliability_slope_intercept(market, outcomes)
    verdict["review_block"] = {
        "rows_supplied": len(rows),
        "rows_scored": len(outcomes),
        "rows_skipped": skipped,
        "model_home_calibration": {
            "slope": round(m_slope, 4) if m_slope is not None else None,
            "intercept": round(m_int, 4) if m_int is not None else None,
        },
        "market_home_calibration": {
            "slope": round(f_slope, 4) if f_slope is not None else None,
            "intercept": round(f_int, 4) if f_int is not None else None,
        },
        "model_home_sharpness": (
            round(sharpness(model), 6) if model else None),
        "market_home_sharpness": (
            round(sharpness(market), 6) if market else None),
        "note": ("Calibration slope and sharpness are reported "
                 "separately (Pitcan): a model can be better calibrated "
                 "than the market and still less sharp, and sharpness is "
                 "where the market's advantage lives."),
    }
    return verdict


# ── D1 enforcement (Phase 1, 3 Dec 2026) ────────────────────────────
# The gate above JUDGES; this section ENFORCES. A model influences a
# pick only through ``may_influence_pick`` / ``apply_gate_to_pick``:
# w <= 0 (or a CI including zero, or n < min_n) means the model-influenced
# pick NEVER ships — the fixture keeps the engine's own pick. A leg is
# NEVER removed: enforcement reverts to the engine pick, it never drops
# the fixture's selection. Advisory-only at the gate level still holds:
# these functions return the decision + record; a human (Peter) may
# override, and the override is recorded, never silent.

def may_influence_pick(gate_verdict):
    """(allowed, reason) — may this model influence a pick?

    Allowed ONLY when the gate verdict is accept=True (w > 0 AND the
    paired 95% bootstrap CI on the log-loss improvement excludes zero,
    on n >= min_n). Every other state — w = 0 boundary, CI including
    zero, insufficient samples, refused (no market_source) — blocks.
    A model with w <= 0 cannot change a pick, however good its accuracy
    looks; a model with w > 0 and a clean CI can (by human decision).
    """
    if not isinstance(gate_verdict, dict):
        return False, "BLOCKED — no gate verdict supplied."
    if gate_verdict.get("accept") is True:
        return True, (
            "ALLOWED — gate ACCEPTED (w=%.3f > 0, 95%% CI on the log-loss "
            "improvement excludes zero, n=%s >= min_n=%s). The model MAY "
            "influence selection, by human decision only."
            % (gate_verdict.get("w"), gate_verdict.get("n"),
               gate_verdict.get("min_n")))
    return False, (
        "BLOCKED — gate did not accept: %s"
        % (gate_verdict.get("reason") or "no reason recorded"))


def apply_gate_to_pick(engine_pick, model_pick, gate_verdict,
                       family="1x2"):
    """Enforce the gate on one fixture's pick.

    ``engine_pick``: the pick that ships if the model is blocked (the
    engine's own selection — always present; rule 21, every fixture
    gets a selection). ``model_pick``: the pick the model would impose
    (a different market, a different probability, or a swap target).
    Returns a dict: {"pick": <the pick that ships>, "changed": bool,
    "allowed": bool, "gate": <verdict summary>, "record": <audit record>}.
    When blocked, the shipped pick is the engine pick UNCHANGED and
    "changed" is False — the model changed nothing. When allowed, the
    model pick ships and "changed" records whether it differs from the
    engine pick. Neither branch ever removes the leg.
    """
    allowed, why = may_influence_pick(gate_verdict)
    verdict_summary = {
        "family": gate_verdict.get("family", family) if isinstance(gate_verdict, dict) else family,
        "accept": bool(gate_verdict.get("accept")) if isinstance(gate_verdict, dict) else False,
        "w": gate_verdict.get("w") if isinstance(gate_verdict, dict) else None,
        "n": gate_verdict.get("n") if isinstance(gate_verdict, dict) else None,
        "market_source": gate_verdict.get("market_source") if isinstance(gate_verdict, dict) else None,
    }
    if not allowed:
        record = {
            "decision": "model pick BLOCKED by the P1 log-pool-weight gate",
            "reason": why,
            "shipped": "engine pick (unchanged)",
            "leg_removed": False,
        }
        return {"pick": engine_pick, "changed": False, "allowed": False,
                "gate": verdict_summary, "record": record}
    changed = model_pick != engine_pick
    record = {
        "decision": "model pick ALLOWED by the P1 log-pool-weight gate",
        "reason": why,
        "shipped": "model pick" if changed else "engine pick (model agreed)",
        "leg_removed": False,
    }
    return {"pick": model_pick, "changed": changed, "allowed": True,
            "gate": verdict_summary, "record": record}


def gate_and_apply(model_probs, market_probs, outcomes,
                   engine_pick, model_pick, family="1x2",
                   market_source=None, min_n=MIN_N,
                   n_bootstrap=GATE_BOOTSTRAP_RESAMPLES, seed=GATE_SEED):
    """Fit the gate on scored rows AND enforce it on one pick, in one call.

    Convenience wrapper for the proof test and for callers that hold
    scored rows: runs ``logpool_gate`` then ``apply_gate_to_pick``.
    Returns the ``apply_gate_to_pick`` dict with the full gate verdict
    attached under "gate_verdict".
    """
    verdict = logpool_gate(model_probs, market_probs, outcomes,
                           family=family, market_source=market_source,
                           min_n=min_n, n_bootstrap=n_bootstrap, seed=seed)
    out = apply_gate_to_pick(engine_pick, model_pick, verdict, family=family)
    out["gate_verdict"] = verdict
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        description="P1 log-pool-weight gate (Pitcan 2026).")
    ap.add_argument("--results", required=True,
                    help="results JSON: list of rows with model "
                         "'probabilities', market 'market_probabilities' "
                         "and 'outcome'")
    ap.add_argument("--family", default="1x2")
    ap.add_argument("--market-source", required=True,
                    help="label naming the de-vig that produced the "
                         "market benchmark")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    with open(args.results) as f:
        data = json.load(f)
    rows = data.get("rows", data) if isinstance(data, dict) else data
    result = gate_for_rows(rows, family=args.family,
                           market_source=args.market_source)
    print(json.dumps(result, indent=1))
    if args.out:
        with open(args.out, "w") as f:
            json.dump(result, f, indent=1)
        print(f"wrote {args.out}")
    return 0 if result.get("accept") else 1


if __name__ == "__main__":
    raise SystemExit(main())
