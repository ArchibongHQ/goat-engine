#!/usr/bin/env python3
"""Significance accept-gate for G.O.A.T. calibration changes.

ORACLE import item 4 (gate half) — built 1 Dec 2026, staging in
~/workspace/daily-runs/2026-12-01/builds/item4/.

THE GATE (precise spec, entry 4 — replaces the looser wording)
-------------------------------------------------------------
``significance_accept_gate`` is a verbatim port of ORACLE's
``tools/walkforward_backtest.py:70-104`` (HEAD 184ce80d, verified
identical against the repo 1 Dec 2026):

    Accept iff n >= min_n (300)
             AND |delta| >= effect_size_floor (0.002)
             AND CI_upper < 0,
    bootstrap n=1000, RPS metric (home/draw/away, lower is better),
    ADVISORY ONLY — never auto-applies.

The record source is adapted: ORACLE reads AnalysisRecord +
ResolutionRecord pairs from the GBrain ledger; G.O.A.T. reads item 5's
outcomes dataset (``build_rows`` output — one row per candidate with
1X2 probabilities + outcome). The gate function itself is unchanged.

One deliberate deviation, documented: ORACLE's bootstrap uses the
unseeded global ``random`` module. G.O.A.T. seeds it (``random.Random(7)``,
the same seed ``compare_devig`` uses) so the same inputs always give the
same interval — a gate that changes its answer between runs is not a
gate. At seed 7 the numbers are the ORACLE numbers; the seed only
removes run-to-run jitter.

A second, G.O.A.T.-only extension: ``trials``. Every weight/config
variant the review tried counts as a trial; with trials > 1 the floor
is multiplied by sqrt(trials) and the CI level is Bonferroni-adjusted
to 1 - 0.05/trials. At trials=1 the function IS the ORACLE gate
verbatim. The extension is reported in the output so the reviewer can
see the bar that was actually applied.

TWO BOOTSTRAP NUMBERS, different on purpose — keep both:
- gate: n=1000. The gate bootstraps per-fixture RPS deltas (paired
  diffs, n ~ 300); 1000 resamples give a stable 95% CI on that mean.
- compare_devig (backtest_v6_goat.py): n_boot=2000, seed 7. It
  bootstraps whole-fixture log-loss differences across thousands of
  legs, and the selection among de-vig methods needs the tighter
  interval. Same seed, different resample count, different job.

CONSEQUENCE (review finding H4, unchanged): the 2 Dec 06:30 review
scores ~263 rows (v3 62 + v4 70 + 93 fallback picks + NU4BPM 38 legs,
heavy overlap) — BELOW minN 300. The gate therefore blocks ANY weight
move at that review. It is a measurement/baseline review: it records
hit rate, ROI by band/family, CLV and the baseline RPS, and moves
nothing. The first review that CAN move weights is the first whose
scored population reaches n >= 300 — at ~1,000-1,260 scored rows per
week that is the 3 Dec review at the earliest, and only for the
whole-board population, not per-family slices (which need their own
n >= 300).

A secondary check lives here too: ``gate_check`` (ROI-based, bootstrap
2000, CI must exclude zero) answers the money question — "does the
change make money?" — but it is NOT the weight-move gate. A change
needs the RPS gate to move weights; the ROI check is supporting
evidence only.

P1 (Pitcan 2026, arXiv:2608.11505 — approved 1 Dec 2026): the
log-opinion-pool-weight gate lives in the sibling module
``logpool_gate.py``. It fits the pool weight w of a candidate model
against the de-vigged market fair price by log-loss and requires w > 0
with a paired-score CI excluding zero before that model may influence
any selection. P5 (Foster & Hart 2026; Wheatcroft 2019) lives in
``calibration_gate.py``: a fitted calibration map ships only if it
improves BOTH held-out Brier AND held-out log-loss. Both gates are
advisory-only, run per market family, and never change the RPS accept
decision in this module — the optional ``logpool`` summary block below
is informational only.

Stdlib only. No I/O except the optional JSON report writer and the CLI.
"""

import json
import math
import random

MIN_N = 300
EFFECT_FLOOR = 0.002
CI_LEVEL = 0.95
BOOTSTRAP_RESAMPLES = 2000  # compare_devig / ROI-confirmation number
GATE_BOOTSTRAP_RESAMPLES = 1000  # walkforward gate number (verbatim)
GATE_SEED = 7  # same seed compare_devig uses; ORACLE's gate is unseeded
DEFAULT_SEED = 20261201


# ── RPS (verbatim: walkforward_backtest.py) ──────────────────────────

def rps(probs, outcome):
    """Ranked Probability Score — lower is better (PRD §2.3 primary metric)."""
    outcomes = ["home", "draw", "away"]
    p = [probs.get(o, 0.0) for o in outcomes]
    actual = [1.0 if o == outcome else 0.0 for o in outcomes]
    cum_p = [sum(p[:i + 1]) for i in range(len(p))]
    cum_a = [sum(actual[:i + 1]) for i in range(len(actual))]
    return sum((cp - ca) ** 2 for cp, ca in zip(cum_p, cum_a)) / (len(outcomes) - 1)


# ── The walkforward gate (verbatim: walkforward_backtest.py:70-104) ──

def significance_accept_gate(baseline, candidate, min_n=MIN_N,
                             effect_size_floor=EFFECT_FLOOR, alpha=CI_LEVEL,
                             n_bootstrap=GATE_BOOTSTRAP_RESAMPLES,
                             seed=GATE_SEED):
    """Bootstrap CI on the delta (candidate - baseline).

    Accepts if: n >= min_n AND |delta| >= floor AND CI_upper < 0.
    For RPS: negative delta = improvement.

    [PR-16] min_n raised 30->300 (audit item) — mirrors the TS
    significanceAcceptGate default (packages/engine/src/calibration/index.ts):
    n=30 is too thin to reliably resolve a delta as small as
    effect_size_floor=0.002 via bootstrap CI without mistaking sampling
    noise for a real improvement.

    ADVISORY ONLY: the return value is a recommendation. A human (or the
    review cron's agent, with Peter's standing authority) decides; the
    gate never auto-applies a change.

    Deviation from ORACLE, documented: the bootstrap draws from a seeded
    ``random.Random(seed)`` instead of the unseeded global ``random``,
    so the interval is reproducible. Same algorithm, same numbers at a
    fixed seed.
    """
    n = min(len(baseline), len(candidate))
    if n < min_n:
        return {
            "accept": False, "delta": None, "ci_lower": None, "ci_upper": None,
            "n": n, "effect_size": None,
            "reason": f"INSUFFICIENT_SAMPLES (n={n} < min_n={min_n})",
        }

    delta = sum(c - b for b, c in zip(baseline, candidate)) / n
    effect_size = abs(delta)

    if effect_size < effect_size_floor:
        return {
            "accept": False, "delta": delta, "ci_lower": None, "ci_upper": None,
            "n": n, "effect_size": effect_size,
            "reason": f"BELOW_EFFECT_SIZE_FLOOR (|d|={effect_size:.5f} < floor={effect_size_floor})",
        }

    diffs = [c - b for b, c in zip(baseline, candidate)]
    rng = random.Random(seed)
    boot_deltas = sorted(
        sum(rng.choice(diffs) for _ in range(n)) / n
        for _ in range(n_bootstrap)
    )
    tail = (1 - alpha) / 2
    ci_lower = boot_deltas[int(n_bootstrap * tail)]
    ci_upper = boot_deltas[min(int(n_bootstrap * (1 - tail)), n_bootstrap - 1)]

    accept = ci_upper < 0
    if accept:
        reason = f"ACCEPTED: d={delta:.5f}, 95% CI=[{ci_lower:.5f}, {ci_upper:.5f}], n={n}"
    else:
        reason = (
            f"REJECTED: CI upper {ci_upper:.5f} >= 0 "
            f"— delta not reliably negative at {alpha * 100:.0f}% confidence"
        )

    return {
        "accept": accept,
        "delta": round(delta, 6),
        "ci_lower": round(ci_lower, 6),
        "ci_upper": round(ci_upper, 6),
        "n": n,
        "effect_size": round(effect_size, 6),
        "reason": reason,
    }


# ── Trial-count deflation (G.O.A.T. extension, trials=1 is verbatim) ─

def deflated_floor(trials):
    """Effect floor after the trial-count adjustment.

    floor = EFFECT_FLOOR * sqrt(trials). Each tried variant counts;
    trying more variants raises the bar.
    """
    if trials < 1:
        raise ValueError("trials must be >= 1")
    return EFFECT_FLOOR * math.sqrt(trials)


def adjusted_ci_level(trials):
    """Bonferroni-adjusted CI level: 1 - 0.05 / trials."""
    if trials < 1:
        raise ValueError("trials must be >= 1")
    return 1.0 - 0.05 / trials


def bootstrap_ci(values, n_resamples=BOOTSTRAP_RESAMPLES, seed=DEFAULT_SEED,
                 ci_level=CI_LEVEL):
    """Percentile bootstrap CI for the mean of ``values``.

    Seeded (``random.Random(seed)``) so the same inputs always give the
    same interval. Returns (lo, hi, mean). Raises ValueError on empty
    input or an out-of-range level.
    """
    if not values:
        raise ValueError("bootstrap_ci: no values")
    if not 0.0 < ci_level < 1.0:
        raise ValueError("bootstrap_ci: ci_level must be in (0, 1)")
    if n_resamples < 100:
        raise ValueError("bootstrap_ci: n_resamples must be >= 100")
    n = len(values)
    rng = random.Random(seed)
    means = []
    for _ in range(n_resamples):
        s = 0.0
        for _ in range(n):
            s += values[rng.randrange(n)]
        means.append(s / n)
    means.sort()
    alpha = 1.0 - ci_level
    lo_idx = int(alpha / 2.0 * n_resamples)
    hi_idx = min(n_resamples - 1, int((1.0 - alpha / 2.0) * n_resamples))
    return means[lo_idx], means[hi_idx], sum(values) / n


def gate_check(n, effect, values=None, trials=1,
               n_resamples=BOOTSTRAP_RESAMPLES, seed=DEFAULT_SEED):
    """SECONDARY ROI check (not the weight-move gate).

    PASS requires n >= 300, effect >= deflated floor, and a 95%
    bootstrap CI (2000 resamples) that excludes zero. Answers "does the
    change make money?"; the RPS walkforward gate above is what moves
    weights. Returns a dict; never raises on ordinary inputs.
    """
    if trials < 1:
        raise ValueError("trials must be >= 1")
    floor = deflated_floor(trials)
    level = adjusted_ci_level(trials)
    result = {
        "decision": "FAIL",
        "recommendation": "Do not apply the change. Measurement only.",
        "reason": "",
        "n": n,
        "min_n": MIN_N,
        "effect": effect,
        "effect_floor": EFFECT_FLOOR,
        "deflated_effect_floor": round(floor, 6),
        "trials": trials,
        "adjusted_alpha": round(0.05 / trials, 6),
        "ci_level": round(level, 6),
        "ci_lo": None,
        "ci_hi": None,
        "bootstrap_resamples": n_resamples,
        "seed": seed,
        "gate": "secondary ROI check (minN 300, effect floor 0.002, "
                "bootstrap 95% CI, trial-count deflation, never auto-apply)",
    }
    if n < MIN_N:
        result["reason"] = (
            f"insufficient data — measurement only: n={n} scored rows is "
            f"below minN {MIN_N}. No weight move can be recommended on "
            f"this population, whatever the observed effect ({effect:+.4f})."
        )
        return result
    if effect < floor:
        result["reason"] = (
            f"effect below floor: observed effect {effect:+.4f} is below "
            f"the deflated effect floor {floor:.4f} "
            f"(base {EFFECT_FLOOR} x sqrt({trials} trials))."
        )
        return result
    if values is None:
        result["reason"] = (
            "no per-row outcomes supplied — the bootstrap CI cannot be "
            "computed, so the gate cannot pass. Supply per-row ROI values."
        )
        return result
    if len(values) != n:
        result["reason"] = (
            f"per-row values ({len(values)}) do not match n ({n}); "
            "refusing to gate on mismatched inputs."
        )
        return result
    lo, hi, mean = bootstrap_ci(values, n_resamples=n_resamples,
                                seed=seed, ci_level=level)
    result["ci_lo"] = round(lo, 6)
    result["ci_hi"] = round(hi, 6)
    if lo <= 0.0 <= hi:
        result["reason"] = (
            f"95% CI includes zero: [{lo:+.4f}, {hi:+.4f}] at the "
            f"Bonferroni-adjusted level {level:.4f} (trials={trials}). "
            "The effect is indistinguishable from noise."
        )
        return result
    result["decision"] = "PASS"
    result["recommendation"] = (
        "ROI check passed — supporting evidence only. The RPS "
        "walkforward gate is what moves weights; it never auto-applies."
    )
    result["reason"] = (
        f"n={n} >= minN {MIN_N}; effect {effect:+.4f} >= deflated floor "
        f"{floor:.4f}; CI [{lo:+.4f}, {hi:+.4f}] excludes zero at level "
        f"{level:.4f} over {n_resamples} seeded bootstrap resamples."
    )
    return result


# ── Review entry point ─────────────────────────────────────────────

def _row_outcome(row):
    """Normalised 'home' | 'draw' | 'away' outcome, or None."""
    o = row.get("outcome") or row.get("actualResult") or row.get("result")
    if isinstance(o, dict):
        o = o.get("outcome")
    if not isinstance(o, str):
        return None
    o = o.strip().lower()
    return o if o in ("home", "draw", "away") else None


def _row_probs(row):
    """1X2 probability triple from a build_rows-shaped row, or None."""
    probs = row.get("probabilities") or row.get("probs") or row.get("p_1x2")
    if isinstance(probs, dict):
        try:
            p = {k: float(probs[k]) for k in ("home", "draw", "away")}
        except (KeyError, TypeError, ValueError):
            return None
        if abs(sum(p.values()) - 1.0) > 0.02:
            return None
        return p
    return None


def rps_series(rows):
    """Per-fixture RPS list from build_rows-shaped rows (probabilities +
    outcome). Rows without a usable triple/outcome are skipped — the
    gate must know its n, and a skipped row is not a scored row."""
    series = []
    for row in rows:
        probs = _row_probs(row)
        outcome = _row_outcome(row)
        if probs is None or outcome is None:
            continue
        series.append(rps(probs, outcome))
    return series


def logloss_series(rows):
    """Per-fixture log-loss list from build_rows-shaped rows, via
    ``panel.logloss_1x2`` (D15/P-A1: log-loss is the PRIMARY gate
    metric). Rows without a usable triple/outcome are skipped — the
    gate must know its n, and a skipped row is not a scored row.
    Same shape as ``rps_series``; RPS stays available beside it as
    reporting-only."""
    try:
        import panel as _panel
    except ImportError:
        return None
    series = []
    for row in rows:
        probs = _row_probs(row)
        outcome = _row_outcome(row)
        if probs is None or outcome is None:
            continue
        series.append(_panel.logloss_1x2(
            (probs["home"], probs["draw"], probs["away"]), outcome))
    return series


def logloss_accept_gate(baseline, candidate, min_n=MIN_N,
                        effect_size_floor=EFFECT_FLOOR, alpha=CI_LEVEL,
                        n_bootstrap=GATE_BOOTSTRAP_RESAMPLES,
                        seed=GATE_SEED):
    """Log-loss accept gate (D15/P-A1) — same shape as
    ``significance_accept_gate`` (paired bootstrap CI, min_n 300,
    seeded), but on per-fixture log-loss deltas (candidate minus
    baseline, negative = improvement). The log-loss verdict is the
    ACCEPT/REJECT decision; the RPS gate is kept as reporting-only.
    Returns the same dict shape (accept/delta/ci_lower/ci_upper/n/
    effect_size/reason) so existing callers read it unchanged."""
    n = min(len(baseline), len(candidate))
    if n < min_n:
        return {
            "accept": False, "delta": None, "ci_lower": None, "ci_upper": None,
            "n": n, "effect_size": None,
            "reason": f"INSUFFICIENT_SAMPLES (n={n} < min_n={min_n})",
        }
    delta = sum(c - b for b, c in zip(baseline, candidate)) / n
    effect_size = abs(delta)
    if effect_size < effect_size_floor:
        return {
            "accept": False, "delta": delta, "ci_lower": None, "ci_upper": None,
            "n": n, "effect_size": effect_size,
            "reason": f"BELOW_EFFECT_SIZE_FLOOR (|d|={effect_size:.5f} < floor={effect_size_floor})",
        }
    diffs = [c - b for b, c in zip(baseline, candidate)]
    rng = random.Random(seed)
    boot_deltas = sorted(
        sum(rng.choice(diffs) for _ in range(n)) / n
        for _ in range(n_bootstrap)
    )
    tail = (1 - alpha) / 2
    ci_lower = boot_deltas[int(n_bootstrap * tail)]
    ci_upper = boot_deltas[min(int(n_bootstrap * (1 - tail)), n_bootstrap - 1)]
    accept = ci_upper < 0
    if accept:
        reason = f"ACCEPTED: d={delta:.5f}, 95% CI=[{ci_lower:.5f}, {ci_upper:.5f}], n={n}"
    else:
        reason = (
            f"REJECTED: CI upper {ci_upper:.5f} >= 0 "
            f"— delta not reliably negative at {alpha * 100:.0f}% confidence"
        )
    return {
        "accept": accept,
        "delta": round(delta, 6),
        "ci_lower": round(ci_lower, 6),
        "ci_upper": round(ci_upper, 6),
        "n": n,
        "effect_size": round(effect_size, 6),
        "reason": reason,
        "metric": "log_loss",
    }


def row_roi(row):
    """Per-row ROI contribution (returned - staked) for one scored row.

    Accepts {"returned": float} (payout per 1 unit staked) or
    {"outcome": "W"/"L"/"P", "odds": float}. A push returns 1.0.
    Raises ValueError on a row that carries neither.
    """
    if "returned" in row and row["returned"] is not None:
        return float(row["returned"]) - 1.0
    outcome = str(row.get("outcome", "")).strip().upper()
    odds = row.get("odds")
    if outcome == "W" and odds:
        return float(odds) - 1.0
    if outcome == "P":
        return 0.0
    if outcome == "L":
        return -1.0
    raise ValueError(f"scored row has no usable outcome/returned: {row!r}")


def _sharp_summary(rows):
    """Optional sharp-closing summary (informational ONLY — never a gate
    input, never required).

    Item 5's outcomes dataset may carry per-row ``sharp_clv`` (log CLV
    vs the sharp closing price) and ``clvSourceQuality`` (``TICK_LEVEL``
    when a real SportyBet snapshot exists, ``KICKOFF_PROXY`` for the
    Odds API price). Both fields are OPTIONAL: with zero keys and no
    sharp data this returns None and the gate is unaffected. The gate's
    decision rule stays exactly minN 300 / floor 0.002 / bootstrap
    1000 / RPS / advisory-only.
    """
    vals = []
    by_quality = {}
    for row in rows:
        v = row.get("sharp_clv")
        if v is None:
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        vals.append(v)
        q = str(row.get("clvSourceQuality") or "unknown")
        by_quality.setdefault(q, []).append(v)
    if not vals:
        return None
    return {
        "n_sharp": len(vals),
        "mean_sharp_clv": round(sum(vals) / len(vals), 6),
        "by_quality": {
            q: {"n": len(v), "mean_sharp_clv": round(sum(v) / len(v), 6)}
            for q, v in sorted(by_quality.items())
        },
    }


def _logpool_summary(rows, market_source):
    """Optional P1 log-pool block (informational ONLY — never a gate
    input, never required, never changes the RPS accept decision).

    Runs ``logpool_gate.gate_for_rows`` when a market_source label is
    supplied and the rows carry de-vigged market fair triples under
    "market_probabilities". Returns {"status": "not_available", ...}
    otherwise. The market benchmark defines the test, so the block
    refuses to run without a labelled market_source.
    """
    if market_source is None:
        return {"status": "not_available",
                "reason": ("no market_source supplied — the P1 log-pool "
                           "gate needs a labelled de-vigged market "
                           "benchmark")}
    try:
        from logpool_gate import gate_for_rows as _lp_gate
    except ImportError:
        return {"status": "not_available",
                "reason": "logpool_gate.py not present beside this module"}
    verdict = _lp_gate(rows, market_source=market_source)
    verdict["status"] = "ok"
    return verdict


def gate_check_for_review(scored_rows, candidate_rows=None, trials=1,
                          n_bootstrap=GATE_BOOTSTRAP_RESAMPLES,
                          seed=GATE_SEED, logpool_market_source=None):
    """Gate entry point for the daily 06:30 results review.

    ``scored_rows``: item 5's outcomes dataset (``build_rows`` output) —
    one row per candidate with 1X2 ``probabilities`` + ``outcome``.
    ``candidate_rows``: the same rows re-scored under the PROPOSED
    config (new weights / new band map). Pairs are aligned by row order
    (the gate uses min(n_baseline, n_candidate), as ORACLE does).
    ``trials``: number of weight/config variants the review tried —
    every variant tried counts (G.O.A.T. extension; trials=1 is the
    verbatim ORACLE gate).

    DOCUMENTED: the 2 Dec 06:30 review scores ~263 rows (v3 62 + v4 70
    + 93 fallback picks + NU4BPM 38 legs, with heavy overlap across the
    boards) — BELOW minN 300 — and it has NO candidate config (there is
    nothing to compare against yet). This function therefore returns
    FAIL / measurement-only for that review on two independent grounds:
    n < 300 AND no candidate. The 2 Dec 06:30 review is a
    measurement/baseline review: it records hit rate, ROI by
    band/family, CLV and the baseline RPS, and establishes the baseline
    the gate will judge later reviews against. The first review that
    CAN move weights is the first one whose scored population reaches
    n >= 300 — at ~1,000-1,260 scored rows per week that is the 3 Dec
    review at the earliest, and only for the whole-board population,
    not per-family slices (which need their own n >= 300).

    Returns the walkforward gate result dict plus a "summary" block
    (n, baseline mean RPS, candidate mean RPS, hit rate, ROI) and a
    "recommendation" that always ends in human decision — the gate
    never auto-applies.
    """
    baseline = rps_series(scored_rows)
    # P-A1 (D15): log-loss is the PRIMARY gate metric; RPS is kept
    # beside it as reporting-only (cross-paper comparison).
    baseline_ll = logloss_series(scored_rows)
    n = len(baseline)
    roi_values = []
    for row in scored_rows:
        try:
            roi_values.append(row_roi(row))
        except ValueError:
            pass
    wins = sum(1 for row in scored_rows
               if str(row.get("outcome", "")).strip().upper() == "W"
               or (row.get("returned") is not None
                   and float(row["returned"]) > 1.0))
    summary = {
        "n": n,
        "n_rows_supplied": len(scored_rows),
        "baseline_rps": round(sum(baseline) / n, 6) if n else None,
        "candidate_rps": None,
        "baseline_logloss": (round(sum(baseline_ll) / len(baseline_ll), 6)
                             if baseline_ll else None),
        "candidate_logloss": None,
        "primary_metric": "log_loss",
        "rps_note": ("RPS is reporting-only (D15/P-A1): the log-loss "
                     "gate decides; the RPS gate is reported beside it."),
        "hit_rate": round(wins / len(scored_rows), 4) if scored_rows else None,
        "roi": round(sum(roi_values) / len(roi_values), 4) if roi_values else None,
        "trials": trials,
        "gate_bootstrap_resamples": n_bootstrap,
        "gate_seed": seed,
        # Optional sharp-closing fields (item 5): informational only.
        # None when no row carries sharp_clv — the gate works fully
        # with zero keys and no sharp data.
        "sharp": _sharp_summary(scored_rows),
        # Optional P1 log-pool block: informational only, never a gate
        # input, never changes the RPS accept decision. Runs only when
        # a labelled market_source is supplied.
        "logpool": _logpool_summary(scored_rows, logpool_market_source),
    }
    if candidate_rows is None:
        result = {
            "accept": False, "delta": None, "ci_lower": None,
            "ci_upper": None, "n": n, "effect_size": None,
            "reason": (
                "MEASUREMENT ONLY — no candidate config to compare: the "
                "review records the baseline (RPS, hit rate, ROI, CLV) "
                "and moves no weights."
            ),
            "recommendation": (
                "Do not move any weight. This is a measurement/baseline "
                "review. The gate never auto-applies."
            ),
        }
        if n < MIN_N:
            result["reason"] += (
                f" Independently, n={n} is below minN {MIN_N}, so even a "
                "candidate could not have been accepted at this review."
            )
        result["summary"] = summary
        return result

    candidate = rps_series(candidate_rows)
    candidate_ll = logloss_series(candidate_rows)
    floor = deflated_floor(trials)
    level = adjusted_ci_level(trials)
    # P-A1: the RPS gate is reporting-only; the log-loss gate decides.
    rps_gate = significance_accept_gate(
        baseline, candidate, min_n=MIN_N, effect_size_floor=floor,
        alpha=level, n_bootstrap=n_bootstrap, seed=seed)
    if baseline_ll is None or candidate_ll is None:
        gate = dict(rps_gate)
        gate["reason"] = ("log-loss gate unavailable (panel.py not "
                          "importable) — RPS gate reported, decision "
                          "withheld: " + str(rps_gate.get("reason")))
        gate["accept"] = False
        gate["primary_metric"] = "log_loss"
    else:
        gate = logloss_accept_gate(
            baseline_ll, candidate_ll, min_n=MIN_N,
            effect_size_floor=floor, alpha=level,
            n_bootstrap=n_bootstrap, seed=seed)
    gate["rps_gate"] = rps_gate
    summary["candidate_rps"] = (round(sum(candidate) / len(candidate), 6)
                                if candidate else None)
    summary["candidate_logloss"] = (
        round(sum(candidate_ll) / len(candidate_ll), 6)
        if candidate_ll else None)
    gate["summary"] = summary
    gate["trials"] = trials
    gate["deflated_effect_floor"] = round(floor, 6)
    gate["ci_level"] = round(level, 6)
    gate["recommendation"] = (
        "Gate ACCEPTED — the change MAY be applied, by human decision "
        "only. The gate recommends; it never auto-applies."
        if gate["accept"] else
        "Gate did not accept — do not apply the change. Measurement only."
    )
    return gate


def load_scored_rows(path):
    """Load scored rows from a results JSON file.

    Accepts a bare list of rows, or {"rows": [...]}. Each row follows
    the build_rows contract (probabilities + outcome) and/or the
    ``row_roi`` contract.
    """
    with open(path) as f:
        data = json.load(f)
    if isinstance(data, dict):
        return data.get("rows") or data.get("scored_rows") or []
    return data


def write_report(result, path):
    """Write the gate result as JSON. The only I/O in this module
    besides the CLI loader."""
    with open(path, "w") as f:
        json.dump(result, f, indent=1)
    return path


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        description="Significance accept-gate for G.O.A.T. calibration changes.")
    ap.add_argument("--results", required=True,
                    help="results JSON: list of scored rows, or {\"rows\": [...]}")
    ap.add_argument("--candidate-results", default=None,
                    help="same rows re-scored under the proposed config")
    ap.add_argument("--trials", type=int, default=1,
                    help="number of weight/config variants tried (default 1)")
    ap.add_argument("--out", default=None, help="write the JSON report here")
    ap.add_argument("--resamples", type=int, default=GATE_BOOTSTRAP_RESAMPLES)
    ap.add_argument("--seed", type=int, default=GATE_SEED)
    ap.add_argument("--logpool-market-source", default=None,
                    help="label naming the de-vig that produced the "
                         "market fair triples in the rows "
                         "(e.g. 'sportybet-ng proportional'); enables "
                         "the informational P1 log-pool block")
    args = ap.parse_args(argv)
    rows = load_scored_rows(args.results)
    candidate = (load_scored_rows(args.candidate_results)
                 if args.candidate_results else None)
    result = gate_check_for_review(rows, candidate_rows=candidate,
                                   trials=args.trials,
                                   n_bootstrap=args.resamples, seed=args.seed,
                                   logpool_market_source=args.logpool_market_source)
    print(json.dumps(result, indent=1))
    if args.out:
        write_report(result, args.out)
        print(f"wrote {args.out}")
    # Exit 1 when the gate does not accept: the review cron treats
    # INSUFFICIENT_SAMPLES / MEASUREMENT ONLY as expected at the
    # 2 Dec 06:30 review, not as a process error.
    return 0 if result.get("accept") else 1


if __name__ == "__main__":
    raise SystemExit(main())
