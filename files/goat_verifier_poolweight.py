#!/usr/bin/env python3
"""goat_verifier_poolweight.py — P1 log-pool-weight gate (Pitcan 2026).

Pitcan (arXiv:2608.11505): a tuned Dixon–Coles model earns log-opinion-
pool weight **0.000** against the margin-free closing price over 7,220
Serie A matches (RPS 0.1972 vs market 0.1905; paired difference +0.0067,
95% CI [0.0046, 0.0088]; the market wins all seven test seasons) — despite
53.4% accuracy. Accuracy alone never justifies a swap; a swap whose
evidence rests on a model/feature must have pool weight w > 0 against the
de-vigged fair price, with a paired-score 95% CI excluding zero.

The gate is the quantitative form of the NO-FLIP gate A4/A8 already
carry. It is fitted on SCORED picks (it needs outcomes), per market
family — the Pitcan null is 1X2-only and does not prove no edge exists
in corners/halves/lower leagues. Three states:
- pass: w > 0 with the bootstrap CI excluding 0 (n >= min_n) — model
  evidence may support a swap.
- blocked: w == 0 (the boundary solution, returned exactly) or the CI
  includes 0, on n >= min_n — model-evidence swaps are downgraded to
  labels. The gate's verdict is recorded; it cannot be overridden
  except by Peter.
- unknown: no weights file, no entry for the family, or n < min_n (the
  pre-30-day state) — swaps proceed under the existing S1–S5 margins
  but the verdict records pool_weight_status "unknown"
  and every model-backed swap is flagged pool_weight_unverified. Blocking
  swaps on an unknown w today would disable S1 before any data exists;
  the gate starts returning verdicts once scored data exists.

A4 interface — DECIDED 7 Dec 2026 (logpool wiring ruling): A4's
logpool_gate.py HAS now landed in the live files, and the orchestrator
does NOT swap one import to it. The gate consumes scored ROWS (1X2
triples + outcomes, plus a market_source label); the live verifier at
swap time holds only pool_weights.json (fitted weights per family) —
it has no scored rows in memory, so the gate cannot be called there
without re-fitting inside the verifier run. The rule is already
enforced at that call site by this module's mirror
(goat_verifier_swap._apply_pool_gate consults pool_weight_status):
same accept condition (w > 0 AND the 95% CI excludes zero, n >= 300)
and same enforcement (blocked swaps downgrade to a label, the
original ships; unknown swaps proceed flagged pool_weight_unverified).
The gate IS wired where rows exist: significance_gate calls
logpool_gate.gate_for_rows in the review path. The two CIs are
different statistics (this module's CI is on w; the gate's is on the
log-loss improvement at fitted w), so a one-import swap would also
silently change WHICH CI gates swaps. Revisit only if the verifier
ever holds scored rows. Pinned by tests/test_decisions_logpool_wiring.py.

The weights file (pool_weights.json, written by the 06:30 review / A4
gate) has shape:
  {"version": "pool_weights 1.0", "date": "YYYY-MM-DD", "min_n": 300,
   "market_source": "proportional",
   "families": {"totals": {"w": 0.12, "ci_low": 0.03, "ci_high": 0.21,
                           "n": 412, "method": "log-opinion-pool"},
                "p_mm": {...}, ...}}
"p_mm" is the entry for the p_mm model itself (S1 evidence); other keys
are market families (S2/S3 model-evidence targets).
"""

import json
import math
import os
import random

DEFAULT_MIN_N = 300
DEFAULT_RESAMPLES = 1000
DEFAULT_SEED = 7


def _precompute_logs(market_probs, model_probs):
    """Precompute log-probabilities once: every w-evaluation below is
    then pure arithmetic over these lists (the naive version recomputed
    logs on every evaluation and took ~40 s for a 200-resample fit)."""
    log_mkt = [[math.log(max(p, 1e-12)) for p in row] for row in market_probs]
    log_mdl = [[math.log(max(p, 1e-12)) for p in row] for row in model_probs]
    return log_mkt, log_mdl


def _logloss_pooled(market_probs, model_probs, outcome_index, w):
    """Mean log-loss of the log-opinion pool at weight w.

    market_probs / model_probs: lists of per-row probability lists (one
    list per outcome); outcome_index: the realised outcome per row.
    pooled log-prob = w * log p_model + (1 - w) * log p_market,
    normalised over outcomes. Rows with a zero probability on the
    realised outcome contribute a large but finite loss (clipped at
    1e-12 — a probability of exactly 0 is a modelling failure, not an
    infinite one, and the clip keeps the search finite)."""
    log_mkt, log_mdl = _precompute_logs(market_probs, model_probs)
    return _loss_from_logs(log_mkt, log_mdl, outcome_index, w)


def _loss_from_logs(log_mkt, log_mdl, outcome_index, w):
    """Mean log-loss of the log-opinion pool at weight w, over
    precomputed log-probabilities. Single pass per row with local
    bindings: the bootstrap calls this ~15 times per resample, so
    per-row overhead dominates."""
    total = 0.0
    mw = 1.0 - w
    exp = math.exp
    log = math.log
    n = len(outcome_index)
    for i in range(n):
        lm = log_mkt[i]
        ld = log_mdl[i]
        o = outcome_index[i]
        if len(lm) > 3:
            # Generic path (not expected for 1X2/binary rows).
            pooled = [w * ld[k] + mw * lm[k] for k in range(len(lm))]
            mx = max(pooled)
            denom = sum(exp(v - mx) for v in pooled)
            total += -(pooled[o] - mx - log(denom))
            continue
        # Pooled log-probs for this row (2-3 outcomes in practice).
        v0 = w * ld[0] + mw * lm[0]
        mx = v0
        if len(lm) > 1:
            v1 = w * ld[1] + mw * lm[1]
            if v1 > mx:
                mx = v1
        if len(lm) > 2:
            v2 = w * ld[2] + mw * lm[2]
            if v2 > mx:
                mx = v2
        denom = exp(v0 - mx)
        if len(lm) > 1:
            denom += exp(v1 - mx)
        if len(lm) > 2:
            denom += exp(v2 - mx)
        pooled_o = v0 if o == 0 else (v1 if o == 1 else v2)
        total += -(pooled_o - mx - log(denom))
    return total / n if n else float("inf")


def _fit_w(market_probs, model_probs, outcome_index):
    """Golden-section fit of the pool weight w in [0, 1].

    The log-opinion-pool log-likelihood is concave in w, so golden
    section converges to the optimum in ~15 evaluations instead of a
    1,000-point grid. If the loss is monotone increasing in w, the
    optimum is the w = 0 boundary, returned exactly (as in Pitcan)."""
    log_mkt, log_mdl = _precompute_logs(market_probs, model_probs)
    return _fit_w_logs(log_mkt, log_mdl, outcome_index)


def _fit_w_logs(log_mkt, log_mdl, outcome_index, tol=0.001):
    def loss(w):
        return _loss_from_logs(log_mkt, log_mdl, outcome_index, w)
    lo, hi = 0.0, 1.0
    inv_phi = (math.sqrt(5.0) - 1.0) / 2.0
    inv_phi2 = (3.0 - math.sqrt(5.0)) / 2.0
    a, b = lo, hi
    h = b - a
    c = a + inv_phi2 * h
    d = a + inv_phi * h
    yc, yd = loss(c), loss(d)
    for _ in range(60):
        if yc < yd:
            b, d, yd = d, c, yc
            h = inv_phi * h
            c = a + inv_phi2 * h
            yc = loss(c)
        else:
            a, c, yc = c, d, yd
            h = inv_phi * h
            d = a + inv_phi * h
            yd = loss(d)
        if h < tol:
            break
    w = (a + b) / 2.0
    # Boundary check: the paper's w = 0.000 is a genuine boundary
    # solution — return exactly 0.0 when the loss at 0 beats the interior.
    if loss(0.0) <= loss(w) + 1e-12:
        return 0.0, loss(0.0)
    if loss(1.0) <= loss(w) + 1e-12:
        return 1.0, loss(1.0)
    return round(w, 3), loss(w)


def fit_pool_weight(market_probs, model_probs, outcome_index,
                    n_resamples=DEFAULT_RESAMPLES, seed=DEFAULT_SEED):
    """Fit the log-opinion-pool weight w of a model against the market.

    Returns {"w", "ci_low", "ci_high", "n", "logloss_market",
    "logloss_model", "logloss_pooled", "status"} where status is
    "fitted" (n >= 1; the caller applies min_n) or "insufficient_data"
    (n == 0). w is fitted by golden section (the pool log-likelihood is
    concave in w); the w = 0 boundary solution is returned exactly, as
    in Pitcan. The CI is a paired bootstrap (resample rows, refit w,
    percentile 2.5/97.5), seeded for determinism. Accuracy is never an
    input — only log-loss.
    """
    n = len(outcome_index)
    if n == 0 or len(market_probs) != n or len(model_probs) != n:
        return {"w": None, "ci_low": None, "ci_high": None, "n": n,
                "logloss_market": None, "logloss_model": None,
                "logloss_pooled": None, "status": "insufficient_data"}
    best_w, best_loss = _fit_w(market_probs, model_probs, outcome_index)
    log_mkt, log_mdl = _precompute_logs(market_probs, model_probs)
    rng = random.Random(seed)
    boot = []
    idx = list(range(n))
    for _ in range(n_resamples):
        sample = [idx[rng.randrange(n)] for _ in range(n)]
        # Bootstrap refits use a coarser tolerance (0.01): the CI only
        # needs w to two decimals, and this halves the fit cost.
        bw, _bl = _fit_w_logs([log_mkt[i] for i in sample],
                              [log_mdl[i] for i in sample],
                              [outcome_index[i] for i in sample], tol=0.01)
        boot.append(bw)
    boot.sort()
    lo = boot[int(0.025 * len(boot))]
    hi = boot[int(0.975 * len(boot)) - 1] if len(boot) > 1 else boot[0]
    return {
        "w": round(best_w, 3),
        "ci_low": round(lo, 3), "ci_high": round(hi, 3),
        "n": n,
        "logloss_market": round(_logloss_pooled(market_probs, model_probs, outcome_index, 0.0), 5),
        "logloss_model": round(_logloss_pooled(market_probs, model_probs, outcome_index, 1.0), 5),
        "logloss_pooled": round(best_loss, 5),
        "status": "fitted",
    }


def load_pool_weights(path):
    """Load a pool_weights.json file. Returns the parsed dict, or None
    when the file is absent/unreadable (unknown state, not an error)."""
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (ValueError, OSError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def pool_weight_status(weights, family_key, min_n=DEFAULT_MIN_N):
    """Gate verdict for one family (or "p_mm").

    Returns (status, detail, w) with status in {"pass", "blocked",
    "unknown"}. "pass" needs w > 0 AND ci_low > 0 on n >= min_n.
    "blocked" is w == 0 or the CI including 0 on n >= min_n. Anything
    else (no file, no entry, n < min_n) is "unknown"."""
    if not weights:
        return "unknown", "no pool_weights file — no scored population yet", None
    families = weights.get("families") or {}
    entry = families.get(family_key)
    if not isinstance(entry, dict):
        return "unknown", "no pool-weight entry for %r" % family_key, None
    n = entry.get("n") or 0
    w = entry.get("w")
    if w is None or n < min_n:
        return "unknown", "pool weight for %r is not yet fitted (n=%s, need >= %d)" % (family_key, n, min_n), w
    ci_low = entry.get("ci_low")
    if w == 0:
        return "blocked", "pool weight for %r is 0.000 on n=%d — the model adds nothing to the market (P1)" % (family_key, n), 0.0
    if ci_low is not None and ci_low <= 0:
        return "blocked", "pool weight for %r is %.3f but the 95%% CI [%.3f, %.3f] includes 0 on n=%d — not proven (P1)" % (
            family_key, w, ci_low, entry.get("ci_high"), n), w
    return "pass", "pool weight for %r is %.3f, 95%% CI [%.3f, %.3f] excludes 0 on n=%d (P1)" % (
        family_key, w, ci_low, entry.get("ci_high"), n), w


def calibration_slope(probs, outcomes, max_iter=50):
    """Logistic-regression calibration slope of binary outcomes on
    logit(probability) (Pitcan's framing: slope 0.995 for the model vs
    1.103 for the market on the home-win margin — the market's edge is
    discrimination, not honesty). Returns the slope, or None when it
    cannot be fitted (degenerate probabilities, no variation, no
    convergence). Deterministic Newton iterations, stdlib only."""
    if len(probs) != len(outcomes) or len(probs) < 10:
        return None
    xs, ys = [], []
    for p, y in zip(probs, outcomes):
        if p is None or not (0.0 < p < 1.0) or y not in (0, 1):
            continue
        xs.append(math.log(p / (1.0 - p)))
        ys.append(y)
    if len(xs) < 10 or len(set(ys)) < 2:
        return None
    # Newton for logit(y) = a + b*x. Start at the intercept-only fit.
    mean_y = sum(ys) / len(ys)
    a = math.log(mean_y / (1.0 - mean_y)) if 0.0 < mean_y < 1.0 else 0.0
    b = 1.0
    for _ in range(max_iter):
        ga = gb = haa = hab = hbb = 0.0
        for x, y in zip(xs, ys):
            z = a + b * x
            z = max(-30.0, min(30.0, z))
            p = 1.0 / (1.0 + math.exp(-z))
            w = p * (1.0 - p)
            ga += y - p
            gb += (y - p) * x
            haa += w
            hab += w * x
            hbb += w * x * x
        det = haa * hbb - hab * hab
        if abs(det) < 1e-12:
            return None
        da = (hbb * ga - hab * gb) / det
        db = (haa * gb - hab * ga) / det
        a += da
        b += db
        if abs(da) < 1e-8 and abs(db) < 1e-8:
            return round(b, 3)
    return round(b, 3)


# ── D1 enforcement (Phase 1, 3 Dec 2026) ────────────────────────────
# Mirror of logpool_gate.may_influence_pick / apply_gate_to_pick, over
# the weights-file verdicts this module reads. The two modules must agree:
# "pass" here and accept=True there are the same condition (w > 0 AND the
# 95% CI excludes zero, n >= min_n), and both enforce by reverting to the
# engine pick — never by removing a leg. logpool_gate.py is the 1X2-triple
# gate; this module is the generic outcome-list fitter + weights-file
# reader. DECIDED 7 Dec 2026 (logpool wiring ruling): the planned
# one-import swap does NOT happen — the gate needs scored rows, the live
# verifier holds only the weights file, and the two CIs are different
# statistics (w-CI here, improvement-CI there), so the swap would
# silently change which CI gates swaps. See the module docstring.

def may_influence_pick(weights, family_key, min_n=DEFAULT_MIN_N):
    """(allowed, status, reason) — may a model influence a pick in this family?

    Allowed ONLY on status "pass" from ``pool_weight_status`` (w > 0 AND
    ci_low > 0, n >= min_n). "blocked" (w == 0 or CI includes 0) blocks.
    "unknown" (no file/entry, or n < min_n — the pre-30-day state) ALSO
    blocks model-influenced CHANGES to a pick, but the reason says so
    explicitly: the model is unverified, not disproven. Callers that
    must keep shipping under the existing S1–S5 margins while w is
    unknown should use ``apply_gate_to_pick`` with
    ``allow_unknown=False`` (default) and record
    pool_weight_unverified on every model-backed swap; the pre-D1
    behaviour (swaps proceed, verdict records "unknown") is preserved
    only where the caller explicitly opts in with allow_unknown=True.
    """
    status, detail, w = pool_weight_status(weights, family_key, min_n=min_n)
    if status == "pass":
        return True, status, (
            "ALLOWED — pool weight passes for %r (w=%.3f, CI excludes 0, "
            "n >= %d). The model MAY influence selection, by human "
            "decision only." % (family_key, w, min_n))
    if status == "blocked":
        return False, status, "BLOCKED — " + detail
    return False, status, (
        "BLOCKED (unverified) — " + detail + ". The model has not proven "
        "it adds anything to the market yet; a model-backed change needs "
        "a fitted weight first.")


def apply_gate_to_pick(engine_pick, model_pick, weights, family_key,
                       min_n=DEFAULT_MIN_N, allow_unknown=False):
    """Enforce the pool-weight gate on one fixture's pick.

    Mirrors logpool_gate.apply_gate_to_pick: blocked (including
    "unknown" unless allow_unknown=True) ships the engine pick
    UNCHANGED; allowed ships the model pick. A leg is NEVER removed.
    Returns {"pick", "changed", "allowed", "status", "record"}.
    """
    allowed, status, why = may_influence_pick(weights, family_key, min_n=min_n)
    if not allowed and status == "unknown" and allow_unknown:
        # Explicit opt-in only: the pre-D1 behaviour — swaps proceed
        # under S1–S5, but every model-backed swap is flagged unverified.
        return {"pick": model_pick,
                "changed": model_pick != engine_pick,
                "allowed": True, "status": "unknown (opt-in)",
                "record": {
                    "decision": "model pick ALLOWED under explicit "
                                "unknown-weight opt-in (pre-D1 behaviour)",
                    "reason": why,
                    "pool_weight_unverified": True,
                    "shipped": "model pick (flagged pool_weight_unverified)",
                    "leg_removed": False,
                }}
    if not allowed:
        return {"pick": engine_pick, "changed": False, "allowed": False,
                "status": status,
                "record": {
                    "decision": "model pick BLOCKED by the P1 pool-weight gate",
                    "reason": why,
                    "shipped": "engine pick (unchanged)",
                    "leg_removed": False,
                }}
    return {"pick": model_pick, "changed": model_pick != engine_pick,
            "allowed": True, "status": status,
            "record": {
                "decision": "model pick ALLOWED by the P1 pool-weight gate",
                "reason": why,
                "shipped": ("model pick" if model_pick != engine_pick
                            else "engine pick (model agreed)"),
                "leg_removed": False,
            }}
