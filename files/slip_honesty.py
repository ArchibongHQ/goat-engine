#!/usr/bin/env python3
"""slip_honesty.py — D8 slip honesty checks (approved by Peter 3 Dec 2026).

Three checks, all REPORT-ONLY: a leg is never removed and no check
re-orders, re-ranks or re-selects a slip on its own. (The one exception
is the opt-in ``edge_winsorized`` rank key at the bottom: it exists so
a config can ask for winsorized-edge ranking, but no config in this
slice does — wiring it in would change which legs a pool takes, which
is selection-adjacent and needs a coordinator decision. See the
"D8 differences" note in HONESTY.md.)

Sources (read before writing this module):
* Moshrefi (2026), arXiv:2607.14430 — cross-game parlays are
  systematically overpriced vs the product of leg prices, overpricing
  growing with leg count (P9 in the arXiv proposals doc).
* Clegg & Cartlidge (2023), arXiv:2306.01740 — a replicated
  "mispricing" strategy's profit came mostly from ONE erroneously
  priced bet (P10).
* Kaunitz, Zhong & Kreiner (2017), arXiv:1710.02824 — bet only when
  one book's price stands far above the cross-bookmaker consensus
  average (P8). The screen is ALREADY LIVE as the verifier's S6 swap
  trigger in goat_verifier_p8.py; this module REUSES it via import
  (``screen_outcome`` / ``derive_fair_odds`` / ``load_consensus``)
  and builds no second screen.
* Calibration/value report §2c: conservatism belongs in calibration
  or in a minimum-edge hurdle, never double-counted inside the
  probability and then again inside EV. The honest estimator below
  therefore shrinks the leg claim ONCE, toward the market anchor,
  and says so.
* Methods report §5: never compare a model probability to a raw
  implied probability without de-vigging; the market anchor here is
  the RAW 1/odds (margin-included) because a single leg carries no
  sibling outcomes to de-vig against — documented as a conservative
  anchor, with a de-vigged anchor as a 30-day-gate refinement once
  D2's de-vigging can supply per-leg fair probabilities.

1. ACCA GAP — the honest hit-rate estimator (first principles)
--------------------------------------------------------------
A slip's CLAIMED hit rate is the product of its legs' claimed win
probabilities, assuming independence:

    claimed = prod(ĉ_i),   ĉ_i = leg "confidence" (points) / 100,
                           falling back to "raw_prob" / 100.

"confidence" is the published claim: it ALREADY carries the interim
band-gap discount (goat_scoring.py: confidence = raw_prob - band gap
- extras), so the honest estimator must NOT apply the band discount
again — that would be the double-counting the calibration report
warns against.

The HONEST estimate starts from the same legs and applies three
separable, individually reported corrections:

(a) Overconfidence shrink (Pitcan 2026: the closing line is the best
    public probability; a model that merely matches it has zero value).
    Each leg is shrunk toward its market anchor:

        p_i* = (1 - s) * ĉ_i + s * a_i,   a_i = 1 / odds_i (raw implied)

    s = SHRINK_TO_MARKET (default 0.20, INTERIM — fitted on G.O.A.T.'s
    own scored picks at the 30-day gate; it may go to 0 if scored data
    shows confidence is already honest).

(b) Correlation (Gaussian-copula equicorrelation). Legs on one slip
    are NOT independent: same-day fixtures share league/day shocks and
    the same model's systematic error. Under an equicorrelated
    Gaussian copula with correlation rho,

        P(all win) = E[ prod_i Phi((Phi^-1(p_i*) + sqrt(rho) Z)
                                   / sqrt(1 - rho)) ],  Z ~ N(0,1),

    evaluated by Simpson quadrature over Z in [-6, 6]. NOTE the
    direction, which matters: for legs with p > 0.5, positive
    correlation RAISES P(all win) above the independence product —
    correlation is not a deflator here. The honest estimate is
    therefore slightly HIGHER than the shrunk product, which makes
    the flag below conservative in the right direction: a slip is
    flagged only when the claim beats even the correlation-adjusted
    honest rate. rho = CORRELATION_RHO (default 0.05, INTERIM —
    measured on scored slips at the 30-day gate).

(c) Leg-count haircut (Moshrefi P9). The book's acca price compounds
    the per-leg margin, so the overpricing grows with leg count:

        honest = copula_product * (1 - h) ** (n - 1)

    h = HAIRCUT_PER_LEG (default 0.005, INTERIM — measured on
    G.O.A.T.'s own booked codes at the 30-day gate, per the plan's
    proof test: "the acca gap is measured, not assumed from another
    market").

FLAG: a slip is flagged "implausibly high" when
claimed >= ACCA_FLAG_RATIO (default 1.5) * honest. The ratio is the
right scale for accas, whose honest rates are routinely sub-1%:
a 2pp absolute gap on a 40-leg ticket is meaningless, a 2x ratio is
not. The gap in points and the ratio are always reported, flagged
or not.

The plan page's literal gap is ALSO reported: implied_prob =
1 / combined_odds (the market-implied slip probability) and
implied_gap_pp = (claimed - implied_prob) * 100, i.e. the gap
between the slip's implied probability and the product of its legs.
See HONESTY.md for the exact differences between the plan wording
and this implementation.

2. OUTLIER-ROBUST EDGES (Clegg & Cartlidge P10)
------------------------------------------------
* winsorize_edges: cap each leg edge at the 5th/95th percentiles of
  the edges it is ranked among (standard two-sided winsorization).
  One extreme leg can no longer dominate a ranking or a mean.
* robust_slip_edge: the slip's mean edge, its winsorized mean edge,
  and the leave-one-out mean edge (drop the max-edge leg), plus the
  top leg's share of the total edge. DOMINATED when the top leg
  contributes more than DOMINANCE_SHARE (default 0.5) of the total
  edge — "no single leg may dominate a claimed edge".
* rank_edge_winsorized: a ranking function for slip_builder's
  RANKERS (opt-in rank key "edge_winsorized"). It caps edges at the
  95th percentile of the pool being ranked, then sorts by capped
  edge, combined score, kickoff — the same tie-break order as
  _rank_edge.

3. CONSENSUS-OUTLIER FLAG AT SLIP LEVEL (Kaunitz P8, reused)
--------------------------------------------------------------
For each leg, the SAME screen the verifier runs as S6
(goat_verifier_p8.screen_outcome, same 10% default threshold, same
full-time 1X2-family scope, same market-id guard) is run against
the loaded consensus (load_consensus). Two directions are flagged:
  * "above_consensus": Bookie stands >= threshold above the
    consensus fair price — the Kaunitz direction (a favourable
    outlier for the bettor).
  * "below_consensus": Bookie stands >= threshold BELOW the
    consensus fair price — the price disagrees strongly the other
    way (a poor price vs consensus, which questions the pick).
    This direction is a D8 extension: Kaunitz/P8 and S6 screen only
    the above direction. It is a FLAG, never a removal and never a
    swap — S6 remains the only consensus-driven swap path.
Legs outside the 1X2 family, legs with no consensus entry, and runs
with no consensus file at all are reported unscreened, never an
error and never a block (the verifier's own rule: a missing file
skips S6 silently).

Stdlib only. No I/O except through load_consensus (caller-supplied
path), no booking, no staking.
"""

import math

try:
    from engine.goat_verifier_p8 import (
        KAUNITZ_DEFAULT_THRESHOLD,
        derive_fair_odds,
        load_consensus,
        screen_outcome,
    )
    _P8_AVAILABLE = True
except ImportError:  # pragma: no cover - staging without the verifier
    KAUNITZ_DEFAULT_THRESHOLD = 0.10
    derive_fair_odds = None
    load_consensus = None
    screen_outcome = None
    _P8_AVAILABLE = False

# Interim parameters — ALL unfitted. Each is measured on G.O.A.T.'s own
# scored picks / booked codes at the 30-day gate (D10/D11 territory);
# until then they are stated defaults, not fitted constants.
SHRINK_TO_MARKET = 0.20   # (a) shrink of each leg claim toward 1/odds
HAIRCUT_PER_LEG = 0.005   # (c) Moshrefi leg-count haircut per extra leg
CORRELATION_RHO = 0.05    # (b) equicorrelation between legs on one slip
ACCA_FLAG_RATIO = 1.5     # flag when claimed >= 1.5 * honest
WINSOR_LO_PCT = 5.0       # winsorization lower percentile
WINSOR_HI_PCT = 95.0      # winsorization upper percentile
DOMINANCE_SHARE = 0.5     # top leg share of total edge -> DOMINATED

# The 1X2 family is the only consensus-screenable scope (S6 v1).
_SCREENABLE_FAMILIES = ("1x2", "draw_no_bet", "double_chance")


def _num(value):
    """Finite float or None (bools are never numbers)."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _clamp01(p):
    """Clamp a probability into the open interval (0, 1) for the
    copula (Phi^-1 is undefined at the endpoints)."""
    return min(max(p, 1e-6), 1.0 - 1e-6)


# ------------------------------------------------------------------- legs

def leg_claimed_prob(leg):
    """A leg's claimed win probability as a fraction (0, 1).

    "confidence" (points) first — it is the published claim and
    already carries the interim band-gap discount — else "raw_prob"
    (points). Returns None when neither is a usable points value;
    such legs are counted as unpriced, never guessed."""
    for key in ("confidence", "raw_prob"):
        pts = _num((leg or {}).get(key))
        if pts is not None and 0.0 < pts <= 100.0:
            return pts / 100.0
    return None


def leg_edge(leg):
    """A leg's edge in points, same rule as slip_builder._edge_of:
    score_breakdown.edge when present, else value_edge, else 0."""
    sb = (leg or {}).get("score_breakdown") or {}
    if isinstance(sb, dict) and sb.get("edge") is not None:
        edge = _num(sb.get("edge"))
        if edge is not None:
            return edge
    edge = _num((leg or {}).get("value_edge"))
    return edge if edge is not None else 0.0


# ------------------------------------------------------- normal machinery

def _phi(x):
    """Standard normal CDF via math.erf."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _phi_inv(p):
    """Standard normal quantile (Acklam's rational approximation,
    max |error| ~1.15e-9). p must be in (0, 1)."""
    a = [-3.969683028665376e+01, 2.209460984245205e+02,
         -2.759285984469534e+02, 1.383577518672690e+02,
         -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02,
         -1.556989798598866e+02, 6.680131188771972e+01,
         -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01,
         -2.400758277161838e+00, -2.549732539343734e+00,
         4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01,
         2.445134137142996e+00, 3.754408661907416e+00]
    p_low = 0.02425
    p_high = 1.0 - p_low
    if p < p_low:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q
                + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    if p <= p_high:
        q = p - 0.5
        r = q * q
        return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r
                + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r
                                + b[4]) * r + 1.0)
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q
             + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)


def copula_all_win(probs, rho=CORRELATION_RHO):
    """P(all legs win) under an equicorrelated Gaussian copula.

    rho = 0 reduces exactly to the independence product. rho > 0 with
    probs > 0.5 raises the joint probability above the product (see
    the module docstring — correlation is not a deflator here).
    Simpson quadrature over Z in [-6, 6], 240 intervals; the
    integrand is smooth, so the quadrature error is negligible
    against the parameter uncertainty in rho itself."""
    probs = [_clamp01(p) for p in probs]
    if not probs:
        return None
    if rho is None or rho <= 0.0:
        out = 1.0
        for p in probs:
            out *= p
        return out
    rho = min(rho, 0.9)
    root_rho = math.sqrt(rho)
    root_1m = math.sqrt(1.0 - rho)
    z_scores = [_phi_inv(p) for p in probs]

    def integrand(z):
        prod = 1.0
        for zs in z_scores:
            prod *= _phi((zs + root_rho * z) / root_1m)
        return prod * math.exp(-0.5 * z * z) / math.sqrt(2.0 * math.pi)

    n, lo, hi = 240, -6.0, 6.0
    h = (hi - lo) / n
    total = integrand(lo) + integrand(hi)
    for i in range(1, n):
        w = 4.0 if i % 2 == 1 else 2.0
        total += w * integrand(lo + i * h)
    return total * h / 3.0


# ---------------------------------------------------------------- acca gap

def honest_hit_rate(legs, shrink=SHRINK_TO_MARKET,
                    haircut_per_leg=HAIRCUT_PER_LEG, rho=CORRELATION_RHO):
    """The honest hit-rate estimate for a slip's legs.

    Returns a dict with claimed (independence product of ĉs), honest
    (shrunk, copula-adjusted, leg-count-haircut), the intermediate
    shrunk product, n_legs / n_priced / n_unpriced, and the parameters
    used — so the report can print the whole derivation, not just a
    number. claimed/honest are None when no leg carries a usable
    claimed probability."""
    claimed_probs, shrunk_probs = [], []
    n_unpriced = 0
    for leg in legs or []:
        c = leg_claimed_prob(leg)
        if c is None:
            n_unpriced += 1
            continue
        odds = _num((leg or {}).get("odds"))
        anchor = 1.0 / odds if odds is not None and odds > 1.0 else c
        shrunk_probs.append((1.0 - shrink) * c + shrink * anchor)
        claimed_probs.append(c)
    n_priced = len(claimed_probs)
    if n_priced == 0:
        return {"claimed": None, "honest": None, "shrunk_product": None,
                "n_legs": len(legs or []), "n_priced": 0,
                "n_unpriced": n_unpriced, "shrink": shrink,
                "haircut_per_leg": haircut_per_leg, "rho": rho,
                "status": "unpriced"}
    claimed = 1.0
    for p in claimed_probs:
        claimed *= p
    joint = copula_all_win(shrunk_probs, rho)
    honest = joint * (1.0 - haircut_per_leg) ** max(n_priced - 1, 0)
    return {"claimed": claimed, "honest": honest,
            "shrunk_product": joint, "n_legs": len(legs or []),
            "n_priced": n_priced, "n_unpriced": n_unpriced,
            "shrink": shrink, "haircut_per_leg": haircut_per_leg,
            "rho": rho, "status": "ok"}


def acca_gap(legs, combined_odds=None, flag_ratio=ACCA_FLAG_RATIO, **kw):
    """The acca-gap check for one slip.

    Returns {"claimed", "honest", "gap_pp", "ratio", "flag",
    "implied_prob", "implied_gap_pp", ...} where gap_pp =
    (claimed - honest) * 100, ratio = claimed / honest, and flag is
    True when claimed >= flag_ratio * honest ("implausibly high").
    implied_prob = 1 / combined_odds when the slip's combined odds
    are given, and implied_gap_pp = (claimed - implied_prob) * 100
    is the plan page's literal gap (implied probability vs product
    of the legs). Extra kwargs pass through to honest_hit_rate
    (shrink / haircut_per_leg / rho)."""
    est = honest_hit_rate(legs, **kw)
    out = dict(est)
    implied = None
    odds = _num(combined_odds)
    if odds is not None and odds > 0:
        implied = 1.0 / odds
    out["implied_prob"] = implied
    claimed, honest = est["claimed"], est["honest"]
    if claimed is None or honest is None or honest <= 0:
        out.update({"gap_pp": None, "ratio": None, "flag": False,
                    "implied_gap_pp": None})
        return out
    out["gap_pp"] = (claimed - honest) * 100.0
    out["ratio"] = claimed / honest
    out["flag"] = claimed >= flag_ratio * honest
    out["implied_gap_pp"] = ((claimed - implied) * 100.0
                             if implied is not None else None)
    return out


# ------------------------------------------------------- outlier-robust edges

def _percentile(sorted_values, pct):
    """Linear-interpolation percentile of an already-sorted list."""
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (pct / 100.0) * (len(sorted_values) - 1)
    lo = int(math.floor(rank))
    hi = int(math.ceil(rank))
    if lo == hi:
        return sorted_values[lo]
    frac = rank - lo
    return sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac


def winsorize_edges(edges, lo_pct=WINSOR_LO_PCT, hi_pct=WINSOR_HI_PCT):
    """Two-sided winsorization: cap each edge at the lo/hi percentiles
    of the list it is ranked among. Returns (capped_edges, lo_cap,
    hi_cap). With fewer than 2 edges there is nothing to winsorize
    and the list is returned unchanged (caps None)."""
    values = [float(e) for e in (edges or [])]
    if len(values) < 2:
        return list(values), None, None
    ordered = sorted(values)
    lo_cap = _percentile(ordered, lo_pct)
    hi_cap = _percentile(ordered, hi_pct)
    capped = [min(max(v, lo_cap), hi_cap) for v in values]
    return capped, lo_cap, hi_cap


def robust_slip_edge(legs):
    """Outlier-robust edge summary for one slip (Clegg & Cartlidge).

    Returns mean edge, winsorized mean edge, leave-one-out mean edge
    (drop the max-edge leg), the top leg's share of the total edge,
    and the DOMINATED flag (top share > DOMINANCE_SHARE). A slip
    with no positive total edge cannot be dominated (share None)."""
    edges = [leg_edge(v) for v in (legs or [])]
    n = len(edges)
    if n == 0:
        return {"n_legs": 0, "mean_edge": None,
                "winsorized_mean_edge": None, "loo_mean_edge": None,
                "top_leg_share": None, "top_leg": None,
                "dominated": False, "lo_cap": None, "hi_cap": None}
    mean_edge = sum(edges) / n
    capped, lo_cap, hi_cap = winsorize_edges(edges)
    winsorized_mean = sum(capped) / n
    top_idx = max(range(n), key=lambda i: edges[i])
    top_leg = legs[top_idx]
    if n > 1:
        loo = (sum(edges) - edges[top_idx]) / (n - 1)
    else:
        loo = None
    total = sum(edges)
    if total > 0 and n >= 2:
        # A one-leg slip cannot be "dominated" by its only leg.
        top_share = edges[top_idx] / total
    else:
        top_share = None
    return {"n_legs": n, "mean_edge": mean_edge,
            "winsorized_mean_edge": winsorized_mean,
            "loo_mean_edge": loo, "top_leg_share": top_share,
            "top_leg": {"eventId": top_leg.get("eventId"),
                        "market": top_leg.get("market"),
                        "outcome": top_leg.get("outcome"),
                        "edge": edges[top_idx]},
            "dominated": bool(top_share is not None
                              and top_share > DOMINANCE_SHARE),
            "lo_cap": lo_cap, "hi_cap": hi_cap}


def rank_edge_winsorized(legs):
    """Rank legs by winsorized edge (desc), then combined score
    (desc), then kickoff — the _rank_edge order with the extreme
    edge capped first. Opt-in rank key "edge_winsorized" for
    slip_builder; no config in this slice uses it."""
    legs = list(legs or [])
    if not legs:
        return []
    edges = [leg_edge(v) for v in legs]
    capped, _lo, _hi = winsorize_edges(edges)
    keyed = sorted(
        zip(capped, legs),
        key=lambda pair: (-pair[0],
                          -(pair[1].get("combined_score") or 0),
                          pair[1]["kickoff_wat"]))
    return [v for _c, v in keyed]


# ------------------------------------------------- consensus-outlier flag

def _family_for_screen(market, outcome=""):
    """Canonical family for a leg's market, reusing the verifier's
    infer_family when importable, else the local 1X2-family clauses
    (which mirror infer_family's "Draw No Bet" / "Double Chance" /
    "1X2" clauses). Only the three 1X2-family values are screenable;
    anything else returns the family name (or None) and the caller
    records the leg unscreenable."""
    try:
        from engine.goat_verifier_rederive import infer_family
        return infer_family(market, outcome)
    except Exception:
        name = market or ""
        if "Draw No Bet" in name or "No Bet" in name:
            return "draw_no_bet"
        if "Double Chance" in name:
            return "double_chance"
        if "1X2" in name:
            return "1x2"
        return None


def _resolve_consensus(consensus):
    """Accept a loaded consensus dict, a path to a consensus file, or
    None. Returns (consensus_dict_or_None, status). A missing /
    unreadable / stale file is "no_consensus"-family, never an
    error — the check is skipped and the slip records the status."""
    if consensus is None:
        return None, "no_consensus"
    if isinstance(consensus, dict):
        return consensus, "loaded"
    if isinstance(consensus, str):
        if not _P8_AVAILABLE:
            return None, "no_consensus"
        loaded, status = load_consensus(consensus)
        return loaded, status
    return None, "no_consensus"


def screen_slip_consensus(legs, consensus,
                          threshold=KAUNITZ_DEFAULT_THRESHOLD):
    """Slip-level Kaunitz consensus-outlier flag, reusing the live
    S6 screen (goat_verifier_p8.screen_outcome) — same threshold,
    same full-time 1X2-family scope, same market-id guard.

    Per leg: "above_consensus" (Bookie >= threshold above the
    consensus fair price — the Kaunitz direction), "below_consensus"
    (Bookie >= threshold BELOW fair — a D8-only extension; S6
    screens the above direction only), "in_line", or "unscreened"
    with a reason (no consensus mapping / no consensus entry / no
    consensus file). Returns the per-leg screens plus slip counts.
    A leg is flagged, never removed."""
    resolved, status = _resolve_consensus(consensus)
    fixtures = (resolved or {}).get("fixtures") or {} \
        if isinstance(resolved, dict) else {}
    screened = []
    n_above = n_below = n_screened = 0
    for leg in legs or []:
        base = {"eventId": leg.get("eventId"),
                "market": leg.get("market"),
                "outcome": leg.get("outcome"),
                "odds": leg.get("odds")}
        if resolved is None:
            screened.append(dict(base, verdict="unscreened",
                                 reason=f"consensus:{status}",
                                 screen_ran=False))
            continue
        family = _family_for_screen(leg.get("market") or "",
                                    leg.get("outcome") or "")
        if family not in _SCREENABLE_FAMILIES:
            screened.append(dict(base, verdict="unscreened",
                                 reason="no_consensus_mapping",
                                 family=family, screen_ran=False))
            continue
        entry = fixtures.get(leg.get("eventId"))
        if entry is None:
            screened.append(dict(base, verdict="unscreened",
                                 reason="no_consensus_entry",
                                 family=family, screen_ran=False))
            continue
        if not _P8_AVAILABLE:
            screened.append(dict(base, verdict="unscreened",
                                 reason="p8_unavailable",
                                 family=family, screen_ran=False))
            continue
        screen = screen_outcome(
            leg.get("odds"), entry.get("fair_probs") or {}, family,
            leg.get("outcome"), threshold=threshold,
            market_id=(leg.get("market_id") or ""))
        record = dict(base, family=family,
                      consensus_fair_odds=screen.get("consensus_fair_odds"),
                      edge=screen.get("edge"),
                      threshold=threshold,
                      screen_ran=screen.get("screen_ran"),
                      note=screen.get("note"))
        if not screen.get("screen_ran"):
            record["verdict"] = "unscreened"
            record["reason"] = "screen_could_not_run"
        elif screen.get("flag"):
            record["verdict"] = "above_consensus"
            n_above += 1
            n_screened += 1
        elif screen.get("edge") is not None \
                and screen["edge"] <= -threshold:
            record["verdict"] = "below_consensus"
            n_below += 1
            n_screened += 1
        else:
            record["verdict"] = "in_line"
            n_screened += 1
        screened.append(record)
    return {"status": status, "threshold": threshold,
            "n_legs": len(legs or []), "n_screened": n_screened,
            "n_above_consensus": n_above,
            "n_below_consensus": n_below,
            "legs": screened}


# ------------------------------------------------------------------ driver

def honesty_for_slip(slip_name, legs, combined_odds=None, consensus=None):
    """All three D8 checks for one slip. Report-only: the return
    value is diagnostics attached to the slip, never a filter.
    ``consensus`` is a loaded consensus dict, a path, or None."""
    gap = acca_gap(legs, combined_odds=combined_odds)
    edge = robust_slip_edge(legs)
    cons = screen_slip_consensus(legs, consensus)
    flags = []
    if gap.get("flag"):
        flags.append("acca_gap")
    if edge.get("dominated"):
        flags.append("edge_dominated")
    if cons.get("n_above_consensus"):
        flags.append("consensus_outlier_above")
    if cons.get("n_below_consensus"):
        flags.append("consensus_outlier_below")
    return {"slip": slip_name, "acca_gap": gap, "robust_edge": edge,
            "consensus": cons, "flags": flags}
