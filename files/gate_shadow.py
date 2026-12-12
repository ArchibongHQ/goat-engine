#!/usr/bin/env python3
"""Gate-audit follow-up (F-340, 12 Dec 2026 gate audit).

The 12 Dec board shipped 41 selections / 591 no-bets. The audit
(~/workspace/scratch/pipeline-fix-2026-12-12/GATE-AUDIT.md) found the
gates are not mainly too strict at the margin: thin data is 86% of
no-bets but counted under four codes (bucket counts are order
artefacts), fall-through rescue was unauditable (33 rescued, 0
shipped, no per-candidate rejection record), and the data=35 cohort
(79 fixtures, one coarse step below the 40 floor, EV>=0, conf>=40,
story-matched, 70% halves-family) is the largest true near-miss pool.

Research basis: selective prediction / abstention (Geifman &
El-Yaniv, NeurIPS 2017; El-Yaniv & Wiener, JMLR 2010) -- coverage is
traded against selective risk and the operating point is read off a
risk-coverage curve measured on held-out/shadow-scored cases, never
set by eye. Conformal abstention (Angelopoulos et al.) calibrates the
threshold on a calibration set resembling production. Betting
evidence (30,632-match study cited in the audit): value is judged
against the obtainable price and CLV arbitrates threshold changes.

Nothing here relaxes a live threshold. This module only:
1. Records ONE primary root cause per no-bet (fixed gate order) plus
   every secondary failure as flags, so one thin-data problem stops
   reporting as four.
2. Annotates the data=35 cohort as a RECORD-ONLY shadow tier,
   family-capped (halves super-family <= 35% of the shadow pool,
   mirroring the live halves guard), so it can be shadow-scored
   against results/CLV. Promotion requires scored proof
   (promotion_verdict) and a parent decision; never automatic.
3. Provides the per-candidate rejection record shape used by
   board_gate.fallthrough_candidate so rescue failure is auditable.
"""
HALVES_FAMILIES = ("halves", "both_halves", "half", "first_half",
                   "second_half")
SHADOW_DATA_SCORE = 35.0
SHADOW_HALVES_CAP = 0.35
PROMOTION_MIN_SCORED = 200

# Fixed gate order for the single primary root cause (audit proposal 2):
# no_markets -> kicked_off -> data (nonsenior_thin/no_data) -> story ->
# coherence/EV -> confidence -> quarantine.
ROOT_CAUSE_ORDER = ("no_markets", "kicked_off", "nonsenior_thin",
                    "no_data", "story_value_conflict", "coherence_gate",
                    "no_value", "longshot_watch", "edge_quarantine")

_CODE_TO_ROOT = {
    "no_markets": "no_markets",
    "kicked_off": "kicked_off", "buffer": "kicked_off",
    "nonsenior_thin": "nonsenior_thin", "d42_non_senior": "nonsenior_thin",
    "d42_no_story": "nonsenior_thin",
    "no_data": "no_data", "data_honesty_gate": "no_data",
    "data_void": "no_data",
    "story_value_conflict": "story_value_conflict",
    "coherence_gate": "coherence_gate",
    "no_value": "no_value", "no_positive_edge": "no_value",
    "odds_check_gate": "no_value",
    "longshot_watch": "longshot_watch",
    "edge_quarantine": "edge_quarantine",
}

_VIOLATION_TO_ROOT = {
    "data_thin": "no_data", "data_score_divergence": "no_data",
    "story_against_without_reason": "story_value_conflict",
    "negative_ev": "coherence_gate", "raw_edge_nonpositive": "coherence_gate",
    "evidence_delta_gt_10": "coherence_gate",
    "odds_implied_only": "coherence_gate",
    "negative_value_edge": "no_value",
    "odds_check_missing_or_stale": "no_value",
    "below_confidence_floor": "longshot_watch",
    "raw_edge_quarantine": "edge_quarantine",
}


def _num(x):
    try:
        return None if x is None or isinstance(x, bool) else float(x)
    except (TypeError, ValueError):
        return None


def data_score(v):
    pub = _num(v.get("data_score_published"))
    if pub is not None:
        return pub
    bd = v.get("score_breakdown") or {}
    return _num(bd.get("data")) if isinstance(bd, dict) else None


def root_cause(v, violations=None):
    """(primary, [secondary...]) — one root cause, rest as flags.

    Thin data is a root cause in its own right: a coherence/story/
    confidence block on a thin fixture is data-primary (12 Dec: ~202
    coherence blocks and 30 story-generic blocks reclassify to data),
    with the surface code kept as a secondary flag. Coverage is
    unchanged; only the accounting stops double-counting."""
    flags = []
    code = v.get("no_bet_reason_code") or ""
    surface = _CODE_TO_ROOT.get(code)
    if surface:
        flags.append(surface)
    for viol in violations or []:
        root = _VIOLATION_TO_ROOT.get(viol)
        if root and root not in flags:
            flags.append(root)
    data = data_score(v)
    thin = bool(v.get("thin_data")) or (data is not None and data < 40)
    level = v.get("level") or "Senior"
    if thin and "no_data" not in flags and "nonsenior_thin" not in flags:
        flags.append("nonsenior_thin" if level != "Senior" else "no_data")
    if not flags:
        flags.append("no_value")
    # Data-primary rule: thin beats every judgement gate below it in
    # the order, but never beats no_markets/kicked_off (fixture not
    # bettable at all) and nonsenior_thin keeps its own label.
    if thin and not any(f in flags for f in ("no_markets", "kicked_off")):
        primary = "nonsenior_thin" if "nonsenior_thin" in flags \
            else "no_data"
    else:
        primary = min(flags, key=ROOT_CAUSE_ORDER.index)
    secondary = [f for f in ROOT_CAUSE_ORDER
                 if f in flags and f != primary]
    return primary, secondary


def annotate_root_causes(verdicts):
    """Stamp no_bet_root_cause / no_bet_secondary_causes on NO_BETs.

    Returns {root_cause: count} — the single-cause board accounting."""
    counts = {}
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "NO_BET":
            continue
        violations = (v.get("gated_original_pick") or {}).get(
            "violations") or v.get("gate_violations") or []
        primary, secondary = root_cause(v, violations)
        v["no_bet_root_cause"] = primary
        v["no_bet_secondary_causes"] = secondary
        counts[primary] = counts.get(primary, 0) + 1
    return counts


def _gated_pick(v):
    pick = v.get("gated_original_pick") or {}
    return pick if isinstance(pick, dict) else {}


def shadow_eligible(v):
    """Data=35 near-miss: blocked on data alone, everything else pass.

    Exact audit cohort: published data score == 35, gated pick EV>=0,
    confidence>=40, story candidate matched. Record-only; the live
    thin-data rule is untouched and these never ship or reach slips."""
    if v.get("verdict") != "NO_BET":
        return False
    if data_score(v) != SHADOW_DATA_SCORE:
        return False
    pick = _gated_pick(v)
    ev = _num(v.get("ev_value", pick.get("ev_value")))
    conf = _num(pick.get("confidence", v.get("confidence")))
    if ev is None or ev < 0 or conf is None or conf < 40:
        return False
    return True


def annotate_shadow_tier(verdicts):
    """Annotate the data=35 shadow tier in place; return its report.

    Family cap: halves super-family at most SHADOW_HALVES_CAP of
    the PROOF sample (the cohort is 70% halves; uncapped proof
    would measure halves, not the data band). Every eligible row is
    admitted record-only so shadow scoring banks the full cohort;
    excess halves are labelled proof_capped_out and do not count
    toward promotion, ranked by EV so the strongest halves count.
    Admission never changes the verdict: every shadow row remains
    NO_BET."""
    pool = [v for v in verdicts or []
            if isinstance(v, dict) and shadow_eligible(v)]
    def _ev(v):
        return _num(v.get("ev_value",
                           _gated_pick(v).get("ev_value"))) or 0.0
    def _family(v):
        return str(_gated_pick(v).get("market_family")
                   or v.get("market_family") or "").lower()
    halves = sorted((v for v in pool if _family(v) in HALVES_FAMILIES),
                    key=_ev, reverse=True)
    other = [v for v in pool if _family(v) not in HALVES_FAMILIES]
    # cap: halves <= 35% of admitted => halves <= other*35/65
    max_halves = int(len(other) * SHADOW_HALVES_CAP
                     / (1.0 - SHADOW_HALVES_CAP)) if other else 0
    counted = set(id(v) for v in other + halves[:max_halves])
    admitted, capped = pool, halves[max_halves:]
    for v in admitted:
        v["shadow_tier"] = {
            "tier": "data35", "record_only": True,
            "family": _family(v) or None,
            "data_score": data_score(v),
            "ev_value": _ev(v),
            "confidence": _num(_gated_pick(v).get("confidence")),
            "proof_counted": id(v) in counted,
            "promotion": "scored proof only: >=%d shadow picks, hit "
                         "rate >= claimed confidence, CLV >= 0, then "
                         "parent decision" % PROMOTION_MIN_SCORED}
    for v in capped:
        v["shadow_tier"]["proof_capped_out"] = True
        v["shadow_tier"]["cap_reason"] = (
            "halves super-family cap %.0f%% of proof sample"
            % (SHADOW_HALVES_CAP * 100))
    return {"eligible": len(pool), "admitted": len(admitted),
            "proof_counted": len(counted),
            "proof_capped_out": len(capped),
            "halves_proof_counted": min(len(halves), max_halves),
            "record_only": True}


def promotion_verdict(scored):
    """Shadow promotion proof bar. `scored`: rows with claimed_conf,
    won (bool/None push), clv_pct. Returns verdict dict; promotion is
    NEVER automatic — eligible only means a parent decision may be
    taken. Bars (audit proposal 4): >=200 scored, hit rate meets
    claimed confidence, mean CLV >= 0."""
    rows = [r for r in scored or [] if isinstance(r, dict)
            and r.get("won") is not None]
    n = len(rows)
    claimed = [(_num(r.get("claimed_conf")) or 0.0) for r in rows]
    hit = (sum(1 for r in rows if r.get("won")) / n * 100.0) if n else None
    mean_claimed = (sum(claimed) / n) if n else None
    clvs = [_num(r.get("clv_pct")) for r in rows]
    clvs = [c for c in clvs if c is not None]
    mean_clv = (sum(clvs) / len(clvs)) if clvs else None
    bars = {
        "scored_n": n, "min_scored": PROMOTION_MIN_SCORED,
        "hit_rate_pct": None if hit is None else round(hit, 2),
        "mean_claimed_pct": None if mean_claimed is None
        else round(mean_claimed, 2),
        "mean_clv_pct": None if mean_clv is None else round(mean_clv, 3),
        "clv_n": len(clvs)}
    bars["eligible_for_parent_decision"] = bool(
        n >= PROMOTION_MIN_SCORED and hit is not None
        and mean_claimed is not None and hit >= mean_claimed
        and mean_clv is not None and mean_clv >= 0)
    bars["auto_promote"] = False
    return bars
