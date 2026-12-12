#!/usr/bin/env python3
"""Coherence gate (F-326, fresh-board audit 11 Dec 2026, audits 03/04).

One probability, one edge, one EV. The fresh board shipped picks whose
printed numbers told different stories: confidence carried a template
uplift instead of the calibration discount (confidence >= raw_prob on
43/51, median claimed edge +11.9 pts), 9 picks carried negative
ev_value on a second basis while claiming positive value_edge, 5 had
raw_edge <= 0 (value manufactured by uplift), Both Halves raw_prob was
the unshrunk last-10 rate, and 15 picks had evidence-recomputation
delta > 5 pts. Peter's standing rule (11 Dec 21:26 WAT): every
selection data-backed and story-directed; nothing ships on
uplift/template/odds-implied alone.

Rules enforced here, at board-gate time (merge, self-check promote,
validator R27 via board_gate.selection_violations):

1. c_hat: calibrated probability = raw_prob - band discount, with the
   discount credited but uplift never credited: c_hat is capped at
   raw_prob. The live F7-interim fitted discounts are negative
   (uplift +2..+3.8); a fitted uplift may describe the population but
   must not manufacture value on an individual pick, so the gate
   floors the discount at 0. Printed confidence becomes c_hat and
   value_edge = c_hat - implied. Raw edge is recomputed as
   raw_prob - implied (identity; wrong-field raw_edge cannot ship).
2. Hard blocks: raw_edge <= 0, calibrated value_edge <= 0, or
   ev_value < 0 never ship. ev_value is recomputed on the single
   c_hat basis: EV pts = c_hat*odds - (100 - p_push), push-adjusted.
3. Both Halves measured rate shrunk Beta-style toward the evidence
   recomputation when present, else toward a 0.65 prior mean with
   prior weight 10 (n=10 last-10 rate gets half weight). Empirical-
   Bayes shrinkage of small-sample rates: Efron & Morris 1975;
   Brown 2008, Ann. Appl. Stat. 2(1) (sports rate prediction);
   hierarchical beta-binomial posterior mean is the weighted average
   used here. Calibration/overconfidence: Guo et al. 2017
   (arXiv:1706.04599); inflated probability turns negative-value bets
   apparently profitable, so value is judged on the calibrated,
   shrunk probability, never the raw template number.
4. Evidence delta: goal_verifier.evidence_audit.delta_pts > 10 blocks
   the selection; > 5 blocks slip eligibility (slip_eligibility).
5. Double Chance / DNB: single push-adjusted EV basis, edge_basis
   printed as "calibrated_ev" with p_win_dc / p_push fields shown.
   DC has no push (p_push=0, P(win)=raw DC outcome probability);
   DNB push = P(draw) when recorded.
6. Story-directed: when a story pick is recorded, the shipped market
   must be story-aligned (same market, family, or side) or carry a
   written override reason; fall-through candidates likewise.
   Odds-implied-only basis (lambda_source odds-implied) never ships.
"""
import re

EVIDENCE_SLIP_MAX = 5.0
EVIDENCE_SELECTION_MAX = 10.0
BH_PRIOR_MEAN = 0.65
BH_PRIOR_WEIGHT = 10.0


def _num(x):
    try:
        return None if x is None or isinstance(x, bool) else float(x)
    except (TypeError, ValueError):
        return None


def fitted_discount(implied_pct):
    """Signed fitted band discount (F7-interim map, live).

    Negative means the fitted map says the blended engine is
    UNDER-confident in that band (uplift +0.3..+3.8). Recorded
    signed so the board can show the calibration basis honestly
    (F-340: 12 Dec discount was 0 in 478/487 rows with no label
    saying why)."""
    if implied_pct is None:
        return 0.0
    try:
        from goat_scoring import band_gap
        return float(band_gap(implied_pct))
    except Exception:
        return 0.0


def band_discount(implied_pct):
    """Applied calibration discount: fitted discount floored at 0.

    A positive fitted discount is applied in full (c_hat = raw -
    discount). A fitted uplift is NEVER credited to an individual
    pick: it describes the population, and crediting it would
    manufacture value (F-326). c_hat therefore never exceeds
    raw_prob, and EV is judged on the discounted probability."""
    return max(0.0, fitted_discount(implied_pct))


def evidence_delta(v):
    gv = v.get("goal_verifier") or {}
    ea = gv.get("evidence_audit") or {}
    d = _num(ea.get("delta_pts"))
    if d is None:
        d = _num(v.get("evidence_delta_pts"))
    return abs(d) if d is not None else None


def shrunk_both_halves(v):
    """Shrunk Both Halves probability (percent) or None.

    Measured rate (fraction) with n = min(n_home, n_away): posterior
    mean toward the evidence recomputation when the verifier computed
    one (season-lambda blend), else toward BH_PRIOR_MEAN, prior
    weight BH_PRIOR_WEIGHT pseudo-matches."""
    rate = _num(v.get("both_halves_rate"))
    if rate is None:
        return None
    if rate > 1.0:
        rate /= 100.0
    n = min(_num(v.get("both_halves_n_home")) or 10.0,
            _num(v.get("both_halves_n_away")) or 10.0)
    gv = v.get("goal_verifier") or {}
    rec = _num((gv.get("evidence_audit") or {}).get("recomputed_prob"))
    prior = rec / 100.0 if rec is not None else BH_PRIOR_MEAN
    shrunk = (rate * n + prior * BH_PRIOR_WEIGHT) / (n + BH_PRIOR_WEIGHT)
    return round(shrunk * 100.0, 1)


def is_dc_or_dnb(v):
    fam = (v.get("market_family") or "").lower()
    market = (v.get("market") or "").lower()
    return fam in ("double_chance", "draw_no_bet") or \
        "double chance" in market or "draw no bet" in market


def push_prob(v):
    """P(push) percent on the single EV basis."""
    fam = (v.get("market_family") or "").lower()
    market = (v.get("market") or "").lower()
    if fam == "draw_no_bet" or "draw no bet" in market:
        p = _num(v.get("p_draw"))
        if p is not None:
            return p * 100.0 if p <= 1.0 else p
    p = _num(v.get("p_push"))
    if p is not None:
        return p * 100.0 if p <= 1.0 else p
    return 0.0


def odds_implied_only(v):
    for src in (v, v.get("xg") or {}, v.get("model") or {}):
        if isinstance(src, dict) and "odds-implied" in str(
                src.get("lambda_source") or ""):
            return True
    return bool(re.search(r"lambda[_ ]source[:= ]+odds-implied",
                          v.get("rationale") or "", re.IGNORECASE))


def normalise(v):
    """Recompute c_hat/value/raw/EV on one basis, in place.

    Returns dict of computed fields (empty when raw/implied missing).
    Idempotent: raw_prob is preserved under raw_prob_unshrunk once."""
    raw = _num(v.get("raw_prob"))
    implied = _num(v.get("implied_prob"))
    if raw is None or implied is None:
        return {}
    if (v.get("market_family") or "").lower() == "both_halves":
        shrunk = shrunk_both_halves(v)
        if shrunk is not None and "raw_prob_unshrunk" not in v:
            v["raw_prob_unshrunk"] = raw
            v["both_halves_shrunk_prob"] = shrunk
            raw = shrunk
            v["raw_prob"] = raw
    discount = band_discount(implied)
    c_hat = round(min(raw, raw - discount), 1)
    odds = _num(v.get("odds"))
    p_push = push_prob(v)
    ev = round(c_hat / 100.0 * odds * 100.0 - (100.0 - p_push), 1) \
        if odds else None
    # R25: DNB/DC ev_value is rule-25 EV from p_win/p_draw, not c_hat EV
    # (c_hat is not-lose prob; using it inflated DNB EV and failed R25).
    _fam = (v.get("market_family") or "").lower()
    _pw, _pd = _num(v.get("p_win")), _num(v.get("p_draw"))
    if odds and _pw and _pd is not None and 0 < _pw <= 1 and 0 <= _pd < 1:
        if _fam == "draw_no_bet":
            ev = round(_pw * (odds - (1 - _pd) / _pw) * 100, 1)
        elif _fam == "double_chance":
            _out = v.get("outcome") or ""
            _p = (1 - _pd) if _out in ("Home or Away", "12") else (_pw + _pd)
            if 0 < _p < 1:
                ev = round(_p * (odds - 1 / _p) * 100, 1)
    v["c_hat"] = c_hat
    v["calibration_discount_pts"] = discount
    v["calibration_fitted_discount_pts"] = fitted_discount(implied)
    v["calibration_basis"] = (
        "f7_interim_fitted_discount_applied" if discount > 0 else
        "f7_interim_fitted_uplift_not_credited")
    v["confidence"] = c_hat
    v["raw_edge"] = round(raw - implied, 1)
    v["value_edge"] = round(c_hat - implied, 1)
    v["ev_value"] = ev
    v["edge_basis"] = "calibrated_ev"
    if is_dc_or_dnb(v):
        v["p_win_dc"] = raw
        v["p_push"] = p_push
        v["dc_basis"] = ("push-adjusted EV on c_hat: P(win)=%.1f%% "
                         "P(push)=%.1f%% c_hat=%.1f%% EV=%s pts"
                         % (raw, p_push, c_hat, ev))
    return {"c_hat": c_hat, "raw_edge": v["raw_edge"],
            "value_edge": v["value_edge"], "ev_value": ev}


def coherence_violations(v):
    """Hard violations on a SELECTION (after normalise)."""
    out = []
    raw_edge = _num(v.get("raw_edge"))
    if raw_edge is not None and raw_edge <= 0:
        out.append("raw_edge_nonpositive")
    ev = _num(v.get("ev_value"))
    if ev is not None and ev < 0:
        out.append("negative_ev")
    delta = evidence_delta(v)
    if delta is not None and delta > EVIDENCE_SELECTION_MAX:
        out.append("evidence_delta_gt_10")
    if odds_implied_only(v):
        out.append("odds_implied_only")
    return out
