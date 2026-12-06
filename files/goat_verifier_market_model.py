#!/usr/bin/env python3
"""goat_verifier_market_model.py — p_mm: the market-model probability (C1 §10).

Fits an independent-Poisson goals model (lambda_home, lambda_away) to a
fixture's OWN SportyBet prices (de-vigged 1X2, plus the totals grid where
the fixture offers one), by deterministic least squares. p_mm for any
goal-family market is the fitted model's probability of that outcome.

HONEST LIMIT (design §10, stated here so no caller can miss it): p_mm is
derived from the same bookmaker's prices as the analysis's market input,
so it is NOT fully independent of the market and NOT a second bookmaker.
Its value is a different derivation path — a smooth goals model versus the
analysis's frequency/rate blend — so it catches inconsistent probabilities
(the Bradford class) and overfit edges. It is a check on the analysis,
never a veto over evidence: a D5 disagreement WITH a confirmed two-domain
web fact ships labelled (OD8), it does not swap.

Sanity gate: the fitter must reproduce the de-vigged 1X2 probabilities
within the params' pmm_fit_tol (2 pp) on the fitted grid, else p_mm is
CANNOT_DERIVE, not a number. Deterministic (fixed grid search, no random
numbers, no wall-clock dependence). Stdlib only. ZERO imports from the
analysis path, from validate_board.py, from verify_board.py, or from any
other G.O.A.T. module — this file is self-contained so the verifier's
independence (ORACLE D20) is structural, not a promise.

Research grounding (see research_note.md): Pitcan 2026 (arXiv:2608.11505)
finds a tuned Dixon-Coles model earns pooling weight 0.000 against the
margin-free closing price over 7,220 Serie A matches — a structural goals
model carries no information the close has not absorbed. That is exactly
why p_mm is used here only as a consistency check with a wide 8 pp gap
tolerance, never as a selector and never as a veto.

P3 de-vigging (Goto et al. 2026, arXiv:2604.17194): OO-EPC is consumed
here as an OPT-IN de-vig method (params devig_method), implemented
locally as an exact mirror of E5's ladder.devig_oo_epc (Algorithm 5) and
cross-tested against it. The LIVE default is POWER (D2, 3 Dec 2026,
Peter-approved), implemented locally as an exact mirror of
ladder.devig_power and cross-tested against it — the same power de-vig
the engine's grading/CLV path uses. Proportional is LEGACY, kept only
as the fallback and for backward-compatible params. The 1 Dec P3
default (proportional until OO-EPC wins on 1X2 log-loss) is superseded
for the live path: OO-EPC stays shadow/opt-in until it wins on SportyBet
NG scored fixtures (the P3 test, owned by A4/E5) — the paper's own
Pinnacle gain over multiplicative is only ~0.0002 log-loss, so that
switch is evidence-gated, not assumed. FL-GLM
is NOT fitted now: resolve_fair_price_source() refuses FL-GLM fair
prices until a per-family parameter with a CI excluding 0 exists, and
mm_gap_max is NEVER re-expressed against FL-GLM until the 30-day gate.
Cardozo & Rivero-Wildemauwe 2026 (arXiv:2609.12878) show
favourite-longshot bias is near-zero/unstable in sports (sports
longshots +2.4%/+18.1% pooled, CIs include 0) — the FL-GLM parameter
must be fitted on SportyBet NG football per family, never imported with
an assumed sign.
"""

import math

MAX_GOALS = 12  # scoreline enumeration cap; the Poisson tail beyond is negligible


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def poisson_pmf(k, lam):
    if lam < 0 or k < 0:
        return 0.0
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def devig_oo_epc(odds, k=1):
    """OO-EPC de-vig (Goto, Takeishi & Yairi 2026, arXiv:2604.17194,
    Algorithm 5). Local mirror of E5's ladder.devig_oo_epc — same
    formula, cross-tested against it (see tests). OPT-IN ONLY, never the
    default until it wins on 1X2 log-loss on SportyBet NG scored
    fixtures (the P3 test). Returns (probabilities, used_fallback)."""
    inv = []
    for o in odds:
        f = _num(o)
        if f is None or f <= 1.0:
            raise ValueError("devig_oo_epc: odds must be > 1.0, got %r" % (o,))
        inv.append(1.0 / f)
    sigmas = [math.sqrt(max(0.0, 1.0 - v)) for v in inv]
    denom = sum(sigmas)
    if denom <= 0:
        return devig_proportional_list(odds, k=k), True
    z = (sum(inv) - k) / denom
    if all(z < (v / sg if sg > 0 else float("inf")) for v, sg in zip(inv, sigmas)):
        out = [v - z * sg for v, sg in zip(inv, sigmas)]
        if all(v > 0 for v in out):
            return out, False
    return devig_proportional_list(odds, k=k), True


def devig_proportional_list(odds, k=1):
    """Proportional (multiplicative) de-vig over an odds list."""
    inv = []
    for o in odds:
        f = _num(o)
        if f is None or f <= 1.0:
            raise ValueError("devig_proportional: odds must be > 1.0, got %r" % (o,))
        inv.append(1.0 / f)
    total = sum(inv)
    if total <= 0:
        raise ValueError("devig_proportional: non-positive booksum")
    return [v / total * k for v in inv]


_POWER_MAX_ITER = 100  # ladder.devig_power iteration cap (mirrored)


def devig_power(odds, k=1, return_fallback=False):
    """Power de-vig: p_i = pi_i ** e, e solved so sum(p_i) == k.

    Local mirror of E5's ladder.devig_power — same bisection, cross-tested
    against it (see tests). LIVE method (D2, 3 Dec 2026, Peter-approved):
    e > 1 shrinks small probabilities proportionally more
    (favourite-longshot bias correction). Falls back to proportional if
    no root brackets, exactly as ladder does. Rejects non-finite odds
    (NaN/inf) exactly as ladder._check_odds does — a NaN odd must raise,
    never silently poison the probabilities (D2 review, 6 Dec 2026).
    With return_fallback=True returns (probs, used_fallback) so callers
    can record when the proportional fallback was used (D2 review:
    the meta used to say "power" when it had used proportional)."""
    inv = []
    for o in odds:
        f = _num(o)
        if f is None or not math.isfinite(f) or f <= 1.0:
            raise ValueError(
                "devig_power: odds must be finite and > 1.0, got %r" % (o,))
        inv.append(1.0 / f)
    if sum(inv) <= k:
        probs = devig_proportional_list(odds, k=k)
        return (probs, True) if return_fallback else probs

    def total(e):
        return sum(v ** e for v in inv)

    lo, hi = 1.0, 2.0
    while total(hi) > k and hi < 64.0:
        hi *= 2.0
    if total(hi) > k:
        probs = devig_proportional_list(odds, k=k)
        return (probs, True) if return_fallback else probs
    for _ in range(_POWER_MAX_ITER):
        mid = 0.5 * (lo + hi)
        if total(mid) > k:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    e = 0.5 * (lo + hi)
    out = [v ** e for v in inv]
    s = sum(out)
    probs = [v / s * k for v in out]
    return (probs, False) if return_fallback else probs


def devig_1x2_with_meta(outcomes, method="power"):
    """Margin-removed 1X2 probabilities + the method actually used.

    method: "power" (default, D2 live, 3 Dec 2026) or "proportional"
    (legacy) or "oo_epc" (opt-in, P3 shadow). Returns (probs_dict, meta)
    where meta records method_requested, method_used and fallback
    (OO-EPC falls back to proportional exactly as the paper prescribes
    when its constraint fails; power falls back to proportional only on
    a solver error, and says so). None, meta when unusable."""
    meta = {"method_requested": method, "method_used": None, "fallback": None}
    if not isinstance(outcomes, dict):
        return None, meta
    keys = ("Home", "Draw", "Away")
    odds = []
    for key in keys:
        f = _num(outcomes.get(key))
        if f is None or not math.isfinite(f) or f <= 1.0:
            return None, meta
        odds.append(f)
    if method == "oo_epc":
        probs, fb = devig_oo_epc(odds, k=1)
        meta["method_used"] = "proportional" if fb else "oo_epc"
        meta["fallback"] = "oo-epc-constraint-failed" if fb else None
    elif method == "power":
        try:
            probs, fb = devig_power(odds, k=1, return_fallback=True)
        except Exception as exc:  # noqa: BLE001 (de-vig must never break scoring)
            probs = devig_proportional_list(odds, k=1)
            meta["method_used"] = "proportional"
            meta["fallback"] = "power-error (%s)" % type(exc).__name__
        else:
            meta["method_used"] = "proportional" if fb else "power"
            meta["fallback"] = "power-no-root-fallback" if fb else None
    elif method == "proportional":
        probs = devig_proportional_list(odds, k=1)
        meta["method_used"] = "proportional"
    else:
        raise ValueError("devig_1x2: unknown method %r" % (method,))
    return {key: p for key, p in zip(keys, probs)}, meta


def devig_1x2(outcomes, method="power"):
    """Margin-removed 1X2 probabilities from Home/Draw/Away odds."""
    probs, _meta = devig_1x2_with_meta(outcomes, method=method)
    return probs


def devig_two_way(over_odds, under_odds, method="power"):
    """De-vig an Over/Under pair into P(Over). Same method switch as the
    1X2 path; OO-EPC on two outcomes. Returns (p_over, used_fallback)."""
    over, under = _num(over_odds), _num(under_odds)
    if (over is None or under is None or not math.isfinite(over)
            or not math.isfinite(under) or over <= 1.0 or under <= 1.0):
        return None, False
    if method == "oo_epc":
        probs, fb = devig_oo_epc([over, under], k=1)
        return probs[0], fb
    if method == "power":
        try:
            probs, fb = devig_power([over, under], k=1, return_fallback=True)
        except Exception:  # noqa: BLE001 (de-vig must never break scoring)
            inv_o, inv_u = 1.0 / over, 1.0 / under
            return inv_o / (inv_o + inv_u), True
        return probs[0], fb
    if method == "proportional":
        inv_o, inv_u = 1.0 / over, 1.0 / under
        return inv_o / (inv_o + inv_u), False
    raise ValueError("devig_two_way: unknown method %r" % (method,))


def resolve_fair_price_source(params):
    """The active fair-price source for this run (P3 guard).

    Returns {"source", "devig_method", "fl_glm": {...}}.
    FL-GLM is NEVER used until a per-family parameter with a CI
    excluding 0 exists (fitted at the 30-day gate on SportyBet NG
    football, per family, never with an assumed sign — Cardozo 2026).
    If params ever claims FL-GLM fitted without that evidence, the guard
    falls back to the odds-only method and records a finding instead of
    silently using an unfitted fair price. mm_gap_max is expressed
    against the returned source — today power (default, D2 live) or
    OO-EPC (opt-in) — never against FL-GLM until the gate."""
    fl = (params or {}).get("fl_glm") or {}
    method = (params or {}).get("devig_method") or "power"
    if method not in ("proportional", "power", "oo_epc"):
        return {"source": "power", "devig_method": "power",
                "fl_glm": fl,
                "finding": "devig_method %r is not a known method — fell back to power" % method}
    if isinstance(fl, dict) and fl.get("status") == "fitted":
        per_family = fl.get("per_family") or {}
        ok = [fam for fam, entry in per_family.items()
              if isinstance(entry, dict) and entry.get("ci_excludes_zero") is True
              and entry.get("parameter") is not None]
        if not ok:
            return {"source": method, "devig_method": method, "fl_glm": fl,
                    "finding": "FL-GLM claims fitted but no per-family parameter has a CI "
                               "excluding 0 — FL-GLM fair prices refused; using %s" % method}
        return {"source": "fl_glm", "devig_method": method, "fl_glm": fl,
                "finding": None,
                "fl_glm_families": sorted(ok)}
    return {"source": method, "devig_method": method, "fl_glm": fl, "finding": None}


def scoreline_grid(lam_h, lam_a):
    """P(home goals = h, away goals = a) for h, a in 0..MAX_GOALS."""
    ph = [poisson_pmf(h, lam_h) for h in range(MAX_GOALS + 1)]
    pa = [poisson_pmf(a, lam_a) for a in range(MAX_GOALS + 1)]
    return [[ph[h] * pa[a] for a in range(MAX_GOALS + 1)]
            for h in range(MAX_GOALS + 1)]


def model_1x2(lam_h, lam_a):
    """Model P(Home win), P(Draw), P(Away win) from the fitted lambdas."""
    grid = scoreline_grid(lam_h, lam_a)
    p_home = p_draw = p_away = 0.0
    for h in range(MAX_GOALS + 1):
        for a in range(MAX_GOALS + 1):
            p = grid[h][a]
            if h > a:
                p_home += p
            elif h == a:
                p_draw += p
            else:
                p_away += p
    return {"Home": p_home, "Draw": p_draw, "Away": p_away}


def model_total_over(lam_h, lam_a, line):
    """Model P(Over line) for a total-goals line.

    Half lines: P(total > line). Whole lines: the push is a refund, value
    = P(win) + 1/2 * P(push) (the same convention as the analysis's
    totals re-derivation). Quarter lines (x.25 / x.75): the stake splits
    across the two neighbouring lines, so the value is the mean of the
    two neighbouring whole/half-line values.
    """
    lam = lam_h + lam_a
    if abs(line - round(line)) < 1e-9:
        whole = int(round(line))
        p_win = 1.0 - sum(poisson_pmf(k, lam) for k in range(whole + 1))
        return p_win + 0.5 * poisson_pmf(whole, lam)
    frac = line - math.floor(line)
    if abs(frac - 0.5) < 1e-9:
        n = int(math.floor(line)) + 1
        return 1.0 - sum(poisson_pmf(k, lam) for k in range(n))
    if abs(frac - 0.25) < 1e-9 or abs(frac - 0.75) < 1e-9:
        lo = math.floor(line) if abs(frac - 0.25) < 1e-9 else line - 0.25
        hi = lo + 0.5
        return 0.5 * (model_total_over(lam_h, lam_a, lo)
                      + model_total_over(lam_h, lam_a, hi))
    return None


def fit_lambdas(target_1x2, totals_points=None, fit_tol=0.02):
    """Fit (lam_h, lam_a) to de-vigged 1X2 (+ optional totals points).

    totals_points: list of (line, model-free target P(Over line)) from the
    fixture's own totals prices (de-vigged Over/Under pairs). Deterministic
    coarse-to-fine grid search: lambdas live on [0.05, 4.0]; the search
    refines from step 0.2 down to 0.01. Least squares over the 1X2 triple
    plus any totals points (each totals point weighted 1, same as one 1X2
    outcome — the 1X2 triple therefore dominates, as specified).

    Returns (lam_h, lam_a, max_abs_error_pp) on success, or
    (None, None, None) when the fit cannot reproduce the de-vigged 1X2
    within fit_tol — the caller must then return CANNOT_DERIVE.
    """
    if target_1x2 is None:
        return None, None, None

    def sse(lh, la):
        m = model_1x2(lh, la)
        err = sum((m[k] - target_1x2[k]) ** 2 for k in ("Home", "Draw", "Away"))
        if totals_points:
            for line, target in totals_points:
                pred = model_total_over(lh, la, line)
                if pred is None:
                    return None
                err += (pred - target) ** 2
        return err

    best = None  # (sse, lam_h, lam_a)
    lo_h, hi_h, lo_a, hi_a = 0.05, 4.0, 0.05, 4.0
    step = 0.2
    for _ in range(6):  # 0.2 -> 0.1 -> 0.05 -> 0.025 -> 0.0125 -> 0.00625
        h = lo_h
        while h <= hi_h + 1e-9:
            a = lo_a
            while a <= hi_a + 1e-9:
                e = sse(h, a)
                if e is not None and (best is None or e < best[0]):
                    best = (e, h, a)
                a += step
            h += step
        if best is None:
            return None, None, None
        step /= 2.0
        lo_h, hi_h = max(0.05, best[1] - step * 4), min(4.0, best[1] + step * 4)
        lo_a, hi_a = max(0.05, best[2] - step * 4), min(4.0, best[2] + step * 4)
    lam_h, lam_a = round(best[1], 2), round(best[2], 2)
    fitted = model_1x2(lam_h, lam_a)
    max_err = max(abs(fitted[k] - target_1x2[k]) for k in ("Home", "Draw", "Away"))
    if max_err > fit_tol:
        return None, None, None
    return lam_h, lam_a, max_err


def p_mm_for_market(lam_h, lam_a, family, outcome, specifier=None, side=None):
    """p_mm for one market under the fitted lambdas, or None if the market
    is outside the goals model's coverage (corners/cards/shots: the goals
    model says nothing about them — the caller returns CANNOT_DERIVE).

    family: canonical family string. outcome: the selection outcome.
    specifier: the market specifier (line). side: 'home'/'away' for
    team-scoped markets.
    """
    grid = scoreline_grid(lam_h, lam_a)

    def prob(pred):
        total = 0.0
        for h in range(MAX_GOALS + 1):
            for a in range(MAX_GOALS + 1):
                if pred(h, a):
                    total += grid[h][a]
        return total

    if family == "1x2":
        if outcome in ("Home", "1"):
            return prob(lambda h, a: h > a)
        if outcome in ("Draw", "X"):
            return prob(lambda h, a: h == a)
        if outcome in ("Away", "2"):
            return prob(lambda h, a: h < a)
        return None
    if family == "draw_no_bet":
        # DNB pays on a win and pushes on a draw: the model probability
        # is the win probability CONDITIONED on no draw — the same
        # quantity the analysis's raw_prob claims and the same quantity
        # rederive_probability returns from the live 1X2. Comparing the
        # unconditioned P(home win) against a conditioned recorded
        # probability would flag every DNB leg (gap ~20 pp) for no reason.
        ph = prob(lambda h, a: h > a)
        pa = prob(lambda h, a: h < a)
        denom = ph + pa
        if denom <= 0:
            return None
        if outcome in ("Home", "1"):
            return ph / denom
        if outcome in ("Away", "2"):
            return pa / denom
        return None
    if family == "double_chance":
        if outcome in ("Home or Away", "12", "1 or 2"):
            return prob(lambda h, a: h != a)
        if outcome in ("Home or Draw", "1X", "1 or X"):
            return prob(lambda h, a: h >= a)
        if outcome in ("Draw or Away", "X2", "X or 2"):
            return prob(lambda h, a: h <= a)
        return None
    if family in ("totals", "asian_totals"):
        line = _parse_line(specifier)
        if line is None:
            return None
        over = model_total_over(lam_h, lam_a, line)
        if over is None:
            return None
        if str(outcome).strip().lower().startswith("over"):
            return over
        if str(outcome).strip().lower().startswith("under"):
            return 1.0 - over
        return None
    if family == "team_totals":
        line = _parse_line(specifier)
        if line is None:
            return None
        lam = lam_h if side == "home" else lam_a
        if abs(line - round(line)) < 1e-9:
            whole = int(round(line))
            p_win = 1.0 - sum(poisson_pmf(k, lam) for k in range(whole + 1))
            val = p_win + 0.5 * poisson_pmf(whole, lam)
        else:
            n = int(line) + 1
            val = 1.0 - sum(poisson_pmf(k, lam) for k in range(n))
        if str(outcome).strip().lower().startswith("over"):
            return val
        if str(outcome).strip().lower().startswith("under"):
            return 1.0 - val
        return None
    if family == "asian_handicap":
        hcp = _parse_line(specifier)
        if hcp is None:
            return None
        p_win = p_push = 0.0
        for h in range(MAX_GOALS + 1):
            for a in range(MAX_GOALS + 1):
                p = grid[h][a]
                if side == "away":
                    adj, opp = a - hcp, h
                else:
                    adj, opp = h + hcp, a
                if adj > opp:
                    p_win += p
                elif abs(adj - opp) < 1e-9:
                    p_push += p
        return p_win + 0.5 * p_push
    if family == "btts":
        p_both = prob(lambda h, a: h >= 1 and a >= 1)
        if str(outcome).strip().lower() in ("yes", "y", "gg"):
            return p_both
        if str(outcome).strip().lower() in ("no", "n", "ng"):
            return 1.0 - p_both
        return None
    if family == "halves":
        # Win Either Half for one side: P(win H1) or P(win H2) under the
        # match lambdas split evenly across halves (a goals-model
        # approximation — the real D1 check uses raw half-level data).
        # P(X > Y), X ~ Pois(lf/2), Y ~ Pois(la/2), per half, either half:
        lam_f = (lam_h if side != "away" else lam_a) / 2.0
        lam_a2 = (lam_a if side != "away" else lam_h) / 2.0
        p_half = sum(poisson_pmf(x, lam_f)
                     * sum(poisson_pmf(y, lam_a2) for y in range(x))
                     for x in range(MAX_GOALS + 1))
        return 1.0 - (1.0 - p_half) ** 2
    if family == "both_halves":
        # Both Halves Under 1.5 — No: at least one half has >= 2 goals.
        lam_h1 = (lam_h + lam_a) / 2.0
        p_le1 = poisson_pmf(0, lam_h1) + poisson_pmf(1, lam_h1)
        p_no = 1.0 - p_le1 * p_le1
        if str(outcome).strip().lower() == "no":
            return p_no
        if str(outcome).strip().lower() == "yes":
            return 1.0 - p_no
        return None
    if family == "goal_bounds":
        # Outcome "lo-hi": P(total goals in [lo, hi]) under total lambda.
        import re as _re2
        m = _re2.match(r"\s*(\d+)\s*-\s*(\d+)\s*$", str(outcome))
        if not m:
            return None
        lo, hi = int(m.group(1)), int(m.group(2))
        lam = lam_h + lam_a
        return sum(poisson_pmf(k, lam) for k in range(lo, hi + 1))
    if family == "result_and_totals":
        # Outcome e.g. "Home & Over 2.5": P(side wins AND total over line).
        # Whole lines use the push convention (win + 1/2 push); quarter
        # lines split across the neighbouring lines.
        line = _parse_line(specifier)
        if line is None or "Over" not in str(outcome):
            return None
        text = str(outcome)
        if "Home" in text:
            side_pred = lambda h, a: h > a
        elif "Away" in text:
            side_pred = lambda h, a: h < a
        elif "Draw" in text:
            side_pred = lambda h, a: h == a
        else:
            return None

        def _joint_over(ln):
            if abs(ln - round(ln)) < 1e-9:
                whole = int(round(ln))
                p_win = _joint(grid, side_pred, lambda h, a: h + a > whole)
                p_push = _joint(grid, side_pred, lambda h, a: h + a == whole)
                return p_win + 0.5 * p_push
            if abs(ln - math.floor(ln) - 0.5) < 1e-9:
                return _joint(grid, side_pred, lambda h, a: h + a > ln)
            if abs(ln - math.floor(ln) - 0.25) < 1e-9 or \
                    abs(ln - math.floor(ln) - 0.75) < 1e-9:
                lo = math.floor(ln) if abs(ln - math.floor(ln) - 0.25) < 1e-9 else ln - 0.25
                return 0.5 * (_joint_over(lo) + _joint_over(lo + 0.5))
            return None

        return _joint_over(line)
    return None


def _joint(grid, pred_a, pred_b):
    total = 0.0
    for h in range(MAX_GOALS + 1):
        for a in range(MAX_GOALS + 1):
            if pred_a(h, a) and pred_b(h, a):
                total += grid[h][a]
    return total


def _parse_line(text):
    if text is None:
        return None
    import re as _re
    m = _re.search(r"(-?\d+(?:\.\d+)?)", str(text))
    return float(m.group(1)) if m else None


def ev_at_p(prob, odds):
    """Expected value (as a fraction of stake) of a bet at decimal odds
    with win probability prob. None when inputs are unusable."""
    prob, odds = _num(prob), _num(odds)
    if prob is None or odds is None or odds <= 1.0:
        return None
    return prob * odds - 1.0
