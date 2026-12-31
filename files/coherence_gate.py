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
2. Labels (C-plus: rank, never block): raw_edge <= 0, calibrated
   value_edge <= 0, or ev_value < 0. ev_value is recomputed on the
   single unconditional basis (F-351) from c_hat (Phase 0 slice 1,
   15 Dec 2026 audit): EV pts = c_hat*odds + P(push) - 100, with
   c_hat the calibrated unconditional win probability. Raw-basis EV
   printed +40.4 on a c_hat 0.0 pick (Zaragoza); that cannot ship.
   raw_prob for a whole-line push market is the value probability
   P(win) + 0.5*P(push); it must never be re-added to the push
   (that double-count inflated EV by the push probability on
   14/14 whole-line AH picks, 12 Dec audit). Headline confidence
   is the calibrated true win probability; value_edge stays on
   the value-probability basis (calibrated win + 0.5*push, or the
   DNB conditional) minus implied, so it remains comparable with
   the de-vigged implied probability.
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
6. Claimed edge: quarantine and the ranking haircut judge the
   claim that was made, not only the number that got printed.
   A Tier 1 synthetic leg prints confidence, value_edge and
   raw_edge on the c_hat basis, so it stamps
   claimed_raw_edge_pts = p_model - p_market before its labels
   are judged, and the haircut judges the larger of raw_edge
   and claimed_raw_edge_pts. Printing on the c_hat basis never
   launders a model claim past the 10 point line.
7. Story-directed: when a story pick is recorded, the shipped market
   must be story-aligned (same market, family, or side) or carry a
   written override reason; fall-through candidates likewise.
   Odds-implied-only basis (lambda_source odds-implied) never ships.
"""
import re

from market_register import display_market_name as _display_market
import claimed_probability as _claimed_probability

EVIDENCE_SLIP_MAX = 5.0
EVIDENCE_SELECTION_MAX = 10.0
BH_PRIOR_MEAN = 0.65
BH_PRIOR_WEIGHT = 10.0
# F-351: claimed raw edge above this quarantines by label (the
# ranking haircut in slip_builder uses the same 10-point line).
RAW_EDGE_QUARANTINE_PTS = 10.0
# F-351 halves shrink: keep only this share of the claimed excess
# over the de-vigged implied probability until 7 scored days prove
# the family (halves claimed edge has repeatedly not realised).
HALVES_SHRINK_KEEP = 0.35
HALVES_FAMILIES = ("halves", "both_halves", "second_half_goals")
# Slice 3 P0 (13 Dec audit item 5): the NE28 thin-data -5 discount
# (goat_scoring.THIN_DISCOUNT) must survive this normalise. Before,
# confidence was recomputed as raw - band only, silently refunding
# the discount: thin median confidence printed 60.1 on 13 Dec.
THIN_DISCOUNT_PTS = 5.0
DATA_FLOOR = 40.0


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


def _selection_key(v):
    """Exact identity of a selection: fixture, market, outcome,
    specifier (line) and odds. Any difference is a different bet."""
    v = v if isinstance(v, dict) else {}
    return {"eventId": v.get("eventId"),
            "market": str(v.get("market") or "").strip(),
            "outcome": str(v.get("outcome") or "").strip(),
            "specifier": str(v.get("specifier") or "").strip(),
            "odds": _num(v.get("odds"))}


def stamp_evidence_audit(audit, selection):
    """Bind an evidence audit to the selection it judged.

    Stamps audited market/outcome/specifier/odds plus the exact
    evidence_key. Call at audit creation; an audit with no stamp
    is unbound and its label is never accepted for a shipped pick
    (18 Dec 2026: 94 of 147 final selections carried an audit of
    a different pick, all marked evidence_audit_stale False)."""
    if isinstance(audit, dict):
        key = _selection_key(selection)
        audit["evidence_key"] = key
        audit["audited_market"] = key["market"]
        audit["audited_outcome"] = key["outcome"]
        audit["audited_specifier"] = key["specifier"]
        audit["audited_odds"] = key["odds"]
    return audit


def _audit_key(audit):
    """Stamped key of an audit, or None when unbound/incomplete."""
    if not isinstance(audit, dict):
        return None
    key = audit.get("evidence_key")
    if not isinstance(key, dict):
        key = {"eventId": audit.get("audited_eventId"),
               "market": audit.get("audited_market"),
               "outcome": audit.get("audited_outcome"),
               "specifier": audit.get("audited_specifier"),
               "odds": audit.get("audited_odds")}
    key = _selection_key(key)
    if not key["market"] or not key["outcome"] \
            or key["odds"] is None:
        return None
    return key


def _audits(v):
    gv = (v or {}).get("goal_verifier") or {}
    out = []
    for name in ("evidence_audit", "swap_target_audit"):
        audit = gv.get(name)
        if isinstance(audit, dict) and audit:
            out.append((name, audit))
    return out


def _key_bound(audit_key, selection_key):
    if audit_key is None:
        return False
    for field in ("market", "outcome", "specifier", "odds"):
        if audit_key[field] != selection_key[field]:
            return False
    # Fixture id binds when stamped; a stamp without it still
    # binds on the exact market key above.
    return not audit_key["eventId"] or \
        audit_key["eventId"] == selection_key["eventId"]


def _bound_audit(v):
    """(name, audit) whose stamp exactly matches the shipped
    selection, else (None, None)."""
    sel = _selection_key(v)
    for name, audit in _audits(v):
        if _key_bound(_audit_key(audit), sel):
            return name, audit
    return None, None


def _downgraded_label(label):
    # A stale or unbound audit cannot support the shipped pick.
    # NOT_SUPPORTED is kept: dropping a negative warning because
    # its key is missing would hide risk.
    return "NOT_SUPPORTED" if label == "NOT_SUPPORTED" \
        else "UNVERIFIABLE"


def apply_evidence_binding(v):
    """Mark stale, downgrade labels, update gate labels in place.

    Idempotent. The pre-downgrade label is preserved on the audit
    and restored if the selection again matches the stamp, so a
    reverted swap judged on its original audit is not punished
    for the swap-target audit, and a third pick (board-gate
    fallthrough) inherits neither audit's SUPPORTED."""
    audits = _audits(v)
    if not audits:
        v["evidence_audit_stale"] = False
        return {"stale": False, "unbound": False, "downgraded": 0,
                "accepted_verdict": None}
    sel = _selection_key(v)
    bound_name, bound_audit = _bound_audit(v)
    stale = bound_audit is None
    unbound = all(_audit_key(a) is None for _n, a in audits)
    downgraded = 0
    for name, audit in audits:
        bound = _key_bound(_audit_key(audit), sel)
        audit["evidence_stale"] = not bound
        original = audit.get("verdict_before_downgrade") \
            or audit.get("verdict")
        if bound:
            if audit.get("verdict") != original:
                audit["verdict"] = original
            accepted = original
        else:
            accepted = _downgraded_label(original)
            if audit.get("verdict") != accepted:
                audit["verdict_before_downgrade"] = original
                audit["verdict"] = accepted
                downgraded += 1
        audit["accepted_verdict"] = accepted
    if bound_audit is not None:
        accepted = bound_audit.get("accepted_verdict")
    else:
        gv = v.get("goal_verifier") or {}
        preferred = "swap_target_audit" \
            if gv.get("action") == "SWAP" else "evidence_audit"
        audit = dict(audits).get(preferred) or audits[0][1]
        accepted = audit.get("accepted_verdict")
    v["evidence_audit_stale"] = stale
    v["evidence_audit_accepted_verdict"] = accepted
    labels = v.get("gate_labels")
    if isinstance(labels, list):
        drop = {"audit_unverifiable", "audit_weakly_supported",
                "audit_not_supported", "evidence_audit_stale",
                "evidence_delta_gt_10"}
        labels = [x for x in labels if x not in drop]
        if stale:
            labels.append("evidence_audit_stale")
        label = {"UNVERIFIABLE": "audit_unverifiable",
                 "WEAKLY_SUPPORTED": "audit_weakly_supported",
                 "NOT_SUPPORTED": "audit_not_supported"}.get(accepted)
        if label:
            labels.append(label)
        delta = evidence_delta(v)
        if delta is not None and delta > EVIDENCE_SELECTION_MAX:
            labels.append("evidence_delta_gt_10")
        v["gate_labels"] = list(dict.fromkeys(labels))
    return {"stale": stale, "unbound": unbound,
            "downgraded": downgraded, "accepted_verdict": accepted,
            "bound_audit": bound_name}


def evidence_delta(v):
    """Delta of the audit bound to the shipped selection only.

    A stale audit's delta describes a different bet; it must not
    label or block this one."""
    _name, audit = _bound_audit(v)
    if audit is None:
        return None
    d = _num(audit.get("delta_pts"))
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
    _name, _audit = _bound_audit(v)
    rec = _num((_audit or {}).get("recomputed_prob"))
    prior = rec / 100.0 if rec is not None else BH_PRIOR_MEAN
    shrunk = (rate * n + prior * BH_PRIOR_WEIGHT) / (n + BH_PRIOR_WEIGHT)
    return round(shrunk * 100.0, 1)



def is_thin(v):
    """Thin on the published (story core-enrichment) basis: the flag,
    the story flag, or a published score under the floor. The legacy
    verdict score alone does not make a fixture thin (F-345: that
    rubric never saw the core enrichment)."""
    if v.get("thin_data") or v.get("story_thin_data"):
        return True
    published = _num(v.get("data_score_published"))
    return published is not None and published < DATA_FLOOR


def _family(v):
    return (v.get("market_family") or v.get("family") or "").lower()


def is_dc_or_dnb(v):
    fam = _family(v)
    market = (v.get("market") or "").lower()
    return fam in ("double_chance", "draw_no_bet") or \
        "double chance" in market or "draw no bet" in market


def is_dnb(v):
    return _family(v) == "draw_no_bet" or \
        "draw no bet" in (v.get("market") or "").lower()


def is_dc(v):
    """Double Chance (incl. half DC and DC & Total combos): win/lose
    only, never a push. A stale p_push carried from a DNB story pick
    must not price a DC leg (14 Dec 2026: Kampala DC 12 carried the
    DNB Home push 25.7%, so EV printed +4.4 against the validator's
    -4.9 and the board was withheld)."""
    return _family(v) == "double_chance" or \
        "double chance" in (v.get("market") or "").lower()


def is_halves(v):
    if _family(v) in HALVES_FAMILIES:
        return True
    market = (v.get("market") or "").lower()
    return "both halves" in market or "half -" in market or \
        market.startswith(("1st half", "2nd half"))


def _pct(x):
    """A probability recorded as fraction (<=1) or percent, as percent."""
    n = _num(x)
    if n is None:
        return None
    return n * 100.0 if n <= 1.0 else n


def push_prob(v):
    """P(push) percent on the single EV basis."""
    if is_dc(v):
        return 0.0
    # A recorded push on a market that cannot push is a stale
    # snapshot from the other engine leg (31 Dec 2026: GG/NG
    # Yes carried p_push 0.201). Pricing it split the win
    # probability and expected value from the lower bound.
    try:
        import metric_definitions as _md
        if not _md.is_push_capable(v):
            return 0.0
    except Exception:  # noqa: BLE001 recorded push stands
        pass
    if is_dnb(v):
        p = _pct(v.get("p_draw"))
        if p is not None:
            return p
    p = _pct(v.get("p_push"))
    return p if p is not None else 0.0


def push_split(v, raw=None):
    """Unconditional (win, push, lose) percents for the shipped leg.

    raw_prob conventions (the audit root cause): a whole-line push
    market records raw_prob = P(win) + 0.5*P(push) (the value
    probability); Draw No Bet records the conditional
    P(win)/(1-P(draw)). Neither is a hit rate. This recovers the
    unconditional split; explicit DNB p_win/p_draw win when present.

    14 Dec 2026 audit: on whole-line picks whose candidate carried
    no p_push (Teplice Home +2.0, Crystal Palace U21 Home 0) the old
    code treated raw_prob as P(win), folding the push mass into
    "Win" (79.0 printed vs true 71.1). The explicit unconditional
    p_win those verdicts do carry recovers the push exactly:
    push = 2*(raw - p_win) on whole lines, and for DNB
    push = 100 - p_win/raw_prob. When neither p_push nor p_win is
    recorded the split is UNKNOWN (known=False): the value
    probability must never be printed as a win probability."""
    if raw is None:
        raw = _num(v.get("raw_prob"))
    if raw is None:
        return None
    try:
        import metric_definitions as _md
        push_capable = _md.is_push_capable(v)
    except Exception:
        push_capable = is_dnb(v)
    push = push_prob(v)
    explicit_win = _pct(v.get("p_win"))
    source = "recorded"
    if is_dnb(v):
        if push:
            win = explicit_win if explicit_win is not None \
                and explicit_win + push <= 100.5 \
                else raw * (100.0 - push) / 100.0
        elif explicit_win is not None and raw > 0:
            # raw is conditional: win+lose = win / (raw/100).
            recovered = 100.0 - explicit_win / (raw / 100.0)
            if 0.5 < recovered < 60.0 \
                    and explicit_win + recovered <= 100.5:
                win, push, source = explicit_win, recovered, \
                    "recovered_from_p_win"
            else:
                return {"win": raw, "push": 0.0, "lose": 100.0 - raw,
                        "known": False, "source": "unknown"}
        else:
            return {"win": raw, "push": 0.0, "lose": 100.0 - raw,
                    "known": False, "source": "unknown"}
    elif push:
        win = raw - 0.5 * push
    elif push_capable:
        if explicit_win is not None:
            recovered = 2.0 * (raw - explicit_win)
            if 0.5 < recovered and explicit_win + recovered <= 100.5:
                win, push, source = explicit_win, recovered, \
                    "recovered_from_p_win"
            elif abs(raw - explicit_win) <= 0.6:
                win, source = explicit_win, "recorded_zero_push"
            else:
                return {"win": raw, "push": 0.0, "lose": 100.0 - raw,
                        "known": False, "source": "unknown"}
        else:
            return {"win": raw, "push": 0.0, "lose": 100.0 - raw,
                    "known": False, "source": "unknown"}
    else:
        win = raw
    win = min(max(win, 0.0), max(0.0, 100.0 - push))
    lose = max(0.0, 100.0 - win - push)
    return {"win": win, "push": push, "lose": lose,
            "known": True, "source": source}


def ev_pts(win_pct, push_pct, odds):
    """EV in points: P(win)*odds + P(push) - 100 (unconditional)."""
    if win_pct is None or not odds:
        return None
    return round(win_pct * float(odds) + (push_pct or 0.0) - 100.0, 1)


def shrink_halves_prob(raw, implied):
    """Halves probability shrunk toward de-vigged implied (F-351).

    Keeps HALVES_SHRINK_KEEP of the claimed excess over implied
    until 7 scored days prove the family; symmetric, so a claim
    below implied also moves toward the market, never past it."""
    if raw is None or implied is None:
        return raw
    return round(implied + HALVES_SHRINK_KEEP * (raw - implied), 1)


def claimed_raw_edge(v):
    """The originally claimed raw edge (pre-shrink), in points.

    Quarantine judges the claim that was made, so shrinking a
    halves probability toward implied cannot launder a >10-point
    claim out of its label."""
    implied = _num(v.get("implied_prob"))
    unshrunk = _num(v.get("raw_prob_unshrunk"))
    if unshrunk is not None and implied is not None:
        return round(unshrunk - implied, 1)
    claimed = _num(v.get("claimed_raw_edge_pts"))
    if claimed is not None:
        return claimed
    recorded = _num(v.get("raw_edge"))
    if recorded is not None:
        return recorded
    raw = _num(v.get("raw_prob"))
    if raw is not None and implied is not None:
        return round(raw - implied, 1)
    return None


def candidate_ev(c):
    """Corrected EV (points) for a candidate/leg dict, or None.

    One formula everywhere EV is computed for ranking: halves
    claims shrink toward implied first, then the unconditional
    win/push split prices the leg. c carries raw_prob/implied_prob
    in percent, p_push in percent or fraction, p_win/p_draw as
    fractions (DNB)."""
    odds = _num(c.get("odds"))
    if not odds:
        return None
    c_hat = _pct(c.get("c_hat"))
    if c_hat is not None:
        # One probability truth: a stamped c_hat prices the leg,
        # whatever raw_prob/confidence the leg also carries.
        if c.get("push_split_known") is False:
            return None
        if _num(c.get("raw_prob")) is not None:
            split = push_split(c)
            if split is not None and not split.get("known", True):
                return None  # EV unknown until the split is recorded
            if split is not None:
                return ev_pts(c_hat, split["push"], odds)
        return ev_pts(c_hat, push_prob(c), odds)
    raw = _num(c.get("raw_prob"))
    if raw is not None and raw <= 1.0:
        raw *= 100.0
    implied = _num(c.get("implied_prob"))
    if implied is not None and implied <= 1.0:
        implied *= 100.0
    if not odds:
        return None
    if raw is None:
        # No raw probability: confidence is calibrated true win
        # probability (F-351 headline), so EV from it is
        # unconditional: conf*odds + push - 100.
        # Prefer unconditional p_win when present: a candidate's
        # confidence may be the value probability (win + half push),
        # and adding push again would double-count it (F-351).
        pw = _pct(c.get("p_win"))
        conf = pw if pw is not None else _pct(
            c.get("confidence", c.get("conf")))
        if conf is None:
            return None
        return ev_pts(conf, _pct(c.get("p_push")) or 0.0, odds)
    if is_halves(c):
        raw = shrink_halves_prob(raw, implied)
    split = push_split(c, raw=raw)
    if not split.get("known", True):
        return None  # push split unknown: EV unknown, never folded
    # Ranking prices the same c_hat normalise will stamp: raw win
    # less band + thin discounts, never the raw win alone.
    win_cal = round(min(split["win"], max(
        0.0, split["win"] - band_discount(implied)
        - (THIN_DISCOUNT_PTS if is_thin(c) else 0.0))), 1)
    return ev_pts(win_cal, split["push"], odds)


def odds_implied_only(v):
    for src in (v, v.get("xg") or {}, v.get("model") or {}):
        if isinstance(src, dict) and "odds-implied" in str(
                src.get("lambda_source") or ""):
            return True
    return bool(re.search(r"lambda[_ ]source[:= ]+odds-implied",
                          v.get("rationale") or "", re.IGNORECASE))


def _claimed_state(v):
    """Signed claim state for this row identity and engine.

    Returns (obj, identity, engine, status, reason). The claim is
    the single source for signed mirrors. Coherence arithmetic is
    a different number under GOAT names and never repairs it.
    """
    identity = {
        "event_id": v.get("eventId") or v.get("event_id"),
        "market": v.get("market"),
        "outcome": v.get("outcome"),
    }
    if isinstance(v, dict) and "specifier" in v:
        identity["specifier"] = v.get("specifier")
    engine = v.get("chosen_engine")
    if engine is None and isinstance(v.get("arbiter"), dict):
        engine = v["arbiter"].get("chosen_engine")
    stale = _claimed_probability.stale_reason_label(
        v.get("claimed_probability_stale_reason")
        if isinstance(v, dict) else None)
    if stale is not None:
        # Stale wins over top and stamp claims alike, falsy corrupt
        # shapes included. The producer clears both together, so a
        # claim beside a stale value is contradictory.
        return (None, identity, engine, "missing", stale)
    obj = v.get("claimed_probability") if isinstance(v, dict) else None
    if not isinstance(obj, dict):
        stamp = v.get("arbiter") if isinstance(v, dict) else None
        if isinstance(stamp, dict) and isinstance(
                stamp.get("claimed_probability"), dict):
            obj = stamp["claimed_probability"]
    if not isinstance(obj, dict):
        return (None, identity, engine, "missing",
                "claimed_probability_absent")
    status, reason = _claimed_probability.validate_claimed_probability(
        obj, identity, engine)
    return (obj, identity, engine, status, reason)


def normalise(v):
    """Recompute confidence/value/raw/EV on one basis, in place.

    Headline confidence (c_hat) is the calibrated unconditional
    win probability. value_edge is on the value-probability basis
    (calibrated win + 0.5*push; DNB: calibrated conditional) minus
    implied, matching the de-vigged implied basis. EV is the model
    EV P(win)*odds + P(push) - 100 (unconditional, audit basis);
    calibration discount lives in confidence/value_edge. Idempotent: the unshrunk
    claim is preserved under raw_prob_unshrunk and re-normalising
    re-derives from it, never shrinking twice."""
    apply_evidence_binding(v)
    _claim_obj, _claim_identity, _claim_engine, _claim_status, \
        _claim_reason = _claimed_state(v)
    if _claim_obj is not None and _claim_reason in (
            "claimed_probability_identity_mismatch",
            "claimed_probability_engine_mismatch"):
        # Identity or chosen engine moved after signing. Clear the
        # signed object with its stale reason. GOAT coherence must
        # never stand beside a moved pick as if it were the claim.
        if not isinstance(v.get("claimed_probability"), dict):
            v["claimed_probability"] = _claim_obj
        _claimed_probability.clear_claimed_if_changed(
            v, _claim_identity, _claim_engine)
        _claim_obj = None
    if _claim_status == "missing" and _claim_reason in (
            _claimed_probability.STALE_REASONS | {
                "claimed_probability_stale_reason_invalid"}):
        # A stale label stands on the row, lawful or corrupt falsy
        # shapes included. Clear any claim object still stored on
        # the row, stamp, or final pick so the stored row stops
        # being contradictory, and stamp status and reason from the
        # label. The stale field itself stays as it arrived and is
        # never echoed; downstream seams refuse its label by name.
        v.pop("claimed_probability", None)
        v["claimed_probability_status"] = "missing"
        v["claimed_probability_reason"] = _claim_reason
        _stamp = v.get("arbiter")
        if isinstance(_stamp, dict):
            _stamp.pop("claimed_probability", None)
            _stamp["claimed_probability_status"] = "missing"
            _stamp["claimed_probability_reason"] = _claim_reason
            _final = _stamp.get("final_pick")
            if isinstance(_final, dict):
                _final.pop("claimed_probability", None)
                _final["claimed_probability_status"] = "missing"
                _final["claimed_probability_reason"] = _claim_reason
        v.pop("claimed_probability_conflict", None)
        v.pop("signed_confidence_basis", None)
        if v.get("confidence_source") == "arbiter_signed_final":
            for _mirror in ("confidence", "confidence_calibrated",
                            "c_hat", "p_win_pct",
                            "confidence_source", "confidence_scale"):
                v.pop(_mirror, None)
    _signed_mirrors = {
        key: v.get(key) for key in (
            "confidence", "confidence_calibrated", "c_hat",
            "p_win_pct", "confidence_source", "confidence_scale")}
    raw_in = _num(v.get("raw_prob"))
    implied = _num(v.get("implied_prob"))
    if raw_in is None or implied is None:
        return {}
    if implied <= 1.0:
        implied = round(implied * 100.0, 1)
        v["implied_prob"] = implied
    # Overlapping-outcome devig corruption repair (14 Dec 2026):
    # proportional de-vig across non-exclusive outcomes (Double
    # Chance 1X/12/X2, Excluded Goals, Goal Bounds) understates the
    # implied probability by 2-5x (Kampala DC 12 @1.28 recorded
    # implied 35.79%), manufacturing value edge. A de-vigged implied
    # below 75% of the raw 100/odds cannot be a partition price.
    # Repair from the recorded evaluated_families best_line for the
    # same market/outcome (the analysis-stage implied, untouched by
    # the refresh), scaled by the odds move; never invent a margin.
    _odds_now = _num(v.get("odds"))
    if _odds_now and _odds_now > 1.0 and \
            implied < 0.75 * (100.0 / _odds_now):
        for _rec in (v.get("evaluated_families") or {}).values():
            _bl = (_rec or {}).get("best_line") or {} \
                if isinstance(_rec, dict) else {}
            if _bl.get("market") == v.get("market") and \
                    _bl.get("outcome") == v.get("outcome"):
                _bl_impl = _num(_bl.get("implied_prob"))
                _bl_odds = _num(_bl.get("odds"))
                if _bl_impl and _bl_odds and _bl_odds > 1.0 and \
                        _bl_impl >= 0.75 * (100.0 / _bl_odds):
                    _repaired = round(
                        min(99.9, _bl_impl * _bl_odds / _odds_now), 2)
                    v["implied_prob_repaired"] = {
                        "from": implied, "to": _repaired,
                        "source": "evaluated_families best_line "
                                  "implied scaled by odds move"}
                    implied = _repaired
                    v["implied_prob"] = implied
                break
    unshrunk = _num(v.get("raw_prob_unshrunk"))
    claimed = unshrunk if unshrunk is not None else raw_in
    raw = claimed
    if is_halves(v):
        if _family(v) == "both_halves":
            measured = shrunk_both_halves(v)
            if measured is not None:
                raw = measured
        raw = shrink_halves_prob(raw, implied)
        if raw != claimed:
            v["raw_prob_unshrunk"] = claimed
            v["halves_shrunk_prob"] = raw
            if _family(v) == "both_halves":
                v["both_halves_shrunk_prob"] = raw
    v["raw_prob"] = round(raw, 1)
    # Validator R33 canonical basis: claimed and edge_live follow
    # raw_edge (raw_prob - implied) on the shipped, shrunk raw_prob.
    # The pre-shrink claim stays available through raw_prob_unshrunk
    # and claimed_raw_edge() for quarantine labelling, so stamping
    # the pre-shrink claim here only manufactured R33 failures
    # (23 Dec 2026 revised board, six shipped legs).
    v["claimed_raw_edge_pts"] = round(raw - implied, 1)
    split = push_split(v, raw=raw)
    split_known = split.get("known", True)
    v["push_split_known"] = split_known
    # Provenance survives re-normalise: a split recovered from
    # p_win on the first pass reads "recorded" on the second.
    if not (v.get("push_split_source") == "recovered_from_p_win"
            and split.get("source") == "recorded"):
        v["push_split_source"] = split.get("source")
    discount = band_discount(implied)
    thin_discount = THIN_DISCOUNT_PTS if is_thin(v) else 0.0
    v["thin_discount_pts"] = thin_discount
    # Unknown split: split["win"] is the value probability, so the
    # calibrated number stays on the value basis and is labelled
    # as such -- it is not a true win probability (14 Dec audit).
    win_cal = round(min(split["win"],
                        max(0.0, split["win"] - discount
                            - thin_discount)), 1)
    odds = _num(v.get("odds"))
    # EV from c_hat plus the push split, never raw win (15 Dec audit:
    # Zaragoza raw EV +40.4 on c_hat 0.0; c_hat EV is -100).
    ev = ev_pts(win_cal, split["push"], odds) if split_known else None
    if not split_known:
        value_basis = win_cal
    else:
        # Canonical value basis for every market, Draw No Bet
        # included: win plus half push. The conditional Draw
        # No Bet basis disagreed with goat_pricing, the
        # validator and the release gate.
        value_basis = win_cal + 0.5 * split["push"]
    v["c_hat"] = win_cal
    v["c_hat_value_prob"] = round(value_basis, 1)
    v["calibration_discount_pts"] = discount
    v["calibration_fitted_discount_pts"] = fitted_discount(implied)
    v["calibration_basis"] = (
        "f7_interim_fitted_discount_applied" if discount > 0 else
        "f7_interim_fitted_uplift_not_credited") + (
        "+thin_discount_5" if thin_discount else "")
    v["confidence"] = win_cal
    # c_hat is the only confidence: every confidence field carries
    # the same number (15 Dec: confidence_calibrated differed from
    # c_hat by over 5 points on 31 of 69 picks).
    v["confidence_calibrated"] = win_cal
    v["ev_basis"] = "c_hat_plus_push"
    v["confidence_basis"] = (
        "calibrated_unconditional_win_prob" if split_known else
        "calibrated_value_prob_push_split_unknown")
    v["raw_edge"] = round(raw - implied, 1)
    # Edge identity (validator R33, 29 Dec 2026): edge_live is the
    # same raw edge, restamped in the same normalise. Leaving the
    # pre-normalise stamp shipped seven stale edge_live values
    # beside recomputed raw_edge values on the withheld board.
    v["edge_live_pts"] = v["raw_edge"]
    v["value_edge"] = round(value_basis - implied, 1)
    v["ev_value"] = ev
    # Printed claim moves with the recomputed EV at every
    # normalise (swap, refresh, verifier): leaving the old
    # stamp shipped a printed EV describing a superseded pick
    # (validator R33, 24 Dec 2026 Dinamo City).
    v["ev_printed_pts"] = ev
    v["negative_ev"] = bool(ev is not None and ev < 0)
    v["edge_basis"] = "calibrated_ev"
    if v.get("edge_suppressed") or not split_known:
        # A suppressed edge stays suppressed through normalise
        # (validator R33, 29 Dec 2026): recomputing raw and value
        # edges here revived claim fields on a push-split-unknown
        # pick that pricing had suppressed, and it stayed slip
        # eligible. Clear every claim and eligibility together.
        if not split_known:
            v["edge_suppressed"] = True
            v["edge_suppressed_reason"] = "push_split_unknown"
        for _field in ("raw_edge", "value_edge", "edge_live_pts",
                       "claimed_raw_edge_pts", "ev_value",
                       "ev_printed_pts"):
            v[_field] = None
        v["negative_ev"] = None
        v["ev_basis"] = "suppressed"
        v["edge_basis"] = "suppressed"
        # Move lb_ev aside before the audit restamp below, or the
        # restamp overwrites the presuppression value it preserves.
        if v.get("lb_ev") is not None:
            v.setdefault("lb_ev_presuppression", v["lb_ev"])
            v["lb_ev"] = None
        v["slip_eligible"] = False
        v["slip_ineligible_reason"] = (
            "edge suppressed: "
            + str(v.get("edge_suppressed_reason") or "unknown"))
    # Unconditional split, printed wherever confidence is printed.
    # Unknown split: every split field is None -- a fabricated
    # win/lose pair is exactly the folded-push defect.
    if split_known:
        # Validator R33 canonical split: p_win_pct is c_hat, the one
        # win probability feeding EV, and lose is the remainder.
        # Stamping the undiscounted split win here manufactured an
        # R33 failure on every thin or band-discounted leg
        # (23 Dec 2026 revised board, CS Sergipe v AA Coruripe).
        v["p_win_pct"] = round(win_cal, 1)
        v["p_push_pct"] = round(split["push"], 1)
        v["p_lose_pct"] = round(
            max(0.0, 100.0 - win_cal - split["push"]), 1)
        try:
            import metric_definitions as _md
            v["p_conditional_win_pct"] = _md.conditional_win_pct(
                win_cal, split["push"])
        except Exception:
            v["p_conditional_win_pct"] = None
        # p_push stays a fraction on the verdict (driver/merge
        # convention); p_push_pct is the percent form.
        v["p_push"] = round(split["push"] / 100.0, 4)
        v["p_lose"] = round(split["lose"] / 100.0, 4)
        if is_dnb(v):
            # R25 structured split: validator needs p_win/p_draw;
            # a recovered split must be stamped, not left implicit
            # in p_push (15 Dec Omonia DNB fall-through).
            v["p_draw"] = round(split["push"] / 100.0, 4)
    else:
        v["p_win_pct"] = v["p_push_pct"] = v["p_lose_pct"] = None
        v["p_conditional_win_pct"] = None
        v["p_push"] = None
        v["p_lose"] = None
        v["p_win"] = None
    if split_known and (split["push"] or is_dnb(v)):
        # p_win is the selected leg's unconditional win probability
        # on push markets (DNB/AH/whole-line totals). On no-push
        # markets the recorded p_win keeps its driver meaning.
        v["p_win"] = round(split["win"] / 100.0, 4)
    if split_known and is_dc_or_dnb(v):
        v["p_win_dc"] = round(split["win"], 1)
        v["dc_basis"] = ("unconditional EV: P(win)=%.1f%% "
                         "P(push)=%.1f%% P(lose)=%.1f%% "
                         "confidence=%.1f%% EV=%s pts"
                         % (win_cal, split["push"],
                            max(0.0, 100.0 - win_cal - split["push"]),
                            win_cal, ev))
    else:
        # The basis text belongs to the Double Chance or Draw
        # No Bet pick that earned it. When the pick has moved
        # to another market, or the push split is unknown, the
        # stale text is a printed EV claim for a superseded
        # pick (24 Dec 2026: Dinamo City moved from Double
        # Chance at -6.1 to Draw Or Any Clean Sheet at -5.4
        # and dc_basis kept -6.1, failing validator R33).
        # Clear it; a later Double Chance or Draw No Bet
        # normalise restamps it from the shipped pick.
        v.pop("dc_basis", None)
        v.pop("p_win_dc", None)
    # Final-1710 audit: lb_*/direction/market-shrunk stamps are
    # pick-derived; every mutation that recomputes c_hat/EV here
    # (board-gate swap, odds refresh, verifier swap) must restamp
    # them from the shipped pick, or they describe a superseded
    # market/price (38/40 lb_ev identities broken on that board).
    # A missing audit module clears the stamps rather than shipping
    # stale ones: missing is labelled, stale is a false claim.
    try:
        import audit_live_wiring as _alw
        _alw.restamp_selection(v)
    except Exception:  # noqa: BLE001 stamps cleared, never stale
        for _key in ("lb_chance", "lb_ev", "lb_rank_score", "lb_sd",
                     "lb_shrink_weight"):
            v[_key] = None
    if _claim_obj is not None:
        # Signed row: coherence output lives under GOAT names and
        # signed mirrors stay bound to the claimed object. The
        # difference is disclosed, never averaged or overwritten.
        v["goat_coherence_confidence_pct"] = win_cal
        v["goat_coherence_c_hat_pct"] = win_cal
        v["goat_coherence_basis"] = v.get("confidence_basis")
        v["goat_coherence_raw_edge_pts"] = v["raw_edge"]
        v["goat_coherence_value_edge_pts"] = v["value_edge"]
        v["goat_coherence_ev_pct"] = ev
        v["goat_coherence_discount_pts"] = discount
        v["goat_coherence_p_win_pct"] = v["p_win_pct"]
        v["goat_coherence_p_push_pct"] = v["p_push_pct"]
        v["goat_coherence_p_lose_pct"] = v["p_lose_pct"]
        _claim_pct = _num(_claim_obj.get("confidence_pct")) \
            if _claim_status == "present" else None
        if _claim_status == "present" and _claim_pct is not None:
            for _key in ("confidence", "confidence_calibrated",
                         "c_hat", "p_win_pct"):
                v[_key] = _claim_pct
            v["confidence_source"] = "arbiter_signed_final"
            v["confidence_scale"] = _claim_obj.get("scale")
            v["signed_confidence_basis"] = _claim_obj.get("basis")
        else:
            # Invalid claim: mirrors print null with status and
            # reason. The tampered or non-engine number never
            # becomes confidence, c_hat, or signed source truth.
            for _key in ("confidence", "confidence_calibrated",
                         "c_hat", "p_win_pct"):
                v[_key] = None
            v["confidence_source"] = "claimed_probability_invalid"
            v["confidence_scale"] = None
            v["signed_confidence_basis"] = None
            v.pop("claimed_probability_conflict", None)
        v["claimed_probability_status"] = _claim_status
        v["claimed_probability_reason"] = _claim_reason
        if _claim_pct is not None:
            v["claimed_probability_conflict"] = (
                _claimed_probability.conflict_disclosure(
                    _claim_pct, win_cal))
            _push_pct = _num(v.get("p_push_pct")) or 0.0
            v["p_lose_pct"] = round(
                max(0.0, 100.0 - _claim_pct - _push_pct), 1)
    if v.get("edge_suppressed"):
        # Suppression leak fix (review of 167b5117): restamps after
        # the suppression block above revived claims the block had
        # cleared. dc_basis restamped an "EV=... pts" text for a
        # suppressed Double Chance or Draw No Bet pick, the audit
        # restamp revived lb_ev the clean gate ranks on, the signed
        # mirrors carried goat_coherence_ev_pct, and the return
        # dict handed the caller ev_value. Re-clear every claim at
        # the exit so no later stamp can leak one.
        for _field in ("raw_edge", "value_edge", "edge_live_pts",
                       "claimed_raw_edge_pts", "ev_value",
                       "ev_printed_pts", "goat_coherence_raw_edge_pts",
                       "goat_coherence_value_edge_pts",
                       "goat_coherence_ev_pct"):
            if _field in v:
                v[_field] = None
        # Lower-bound and ranking claims leak the same way
        # (review of 670c1003): the audit restamp stamps lb_chance,
        # lb_rank_score, lb_sd, lb_shrink_weight, lb_basis and
        # live_rank_score after suppression, so a suppressed pick
        # could still rank on a withdrawn claim. Null every one.
        # lb_ev_presuppression is recorded only from the
        # pre-restamp value in the suppression block above; a
        # restamp-created lb_ev is cleared here, never relabelled
        # as the presuppression value.
        for _field in ("lb_ev", "lb_chance", "lb_rank_score",
                       "lb_sd", "lb_shrink_weight", "lb_basis",
                       "live_rank_score"):
            v[_field] = None
        v["negative_ev"] = None
        v["ev_basis"] = "suppressed"
        v["edge_basis"] = "suppressed"
        if v.get("dc_basis") is not None:
            v["dc_basis"] = (
                "edge suppressed (%s): no EV or edge claim "
                "is printed for this pick"
                % str(v.get("edge_suppressed_reason") or "unknown"))
        v["slip_eligible"] = False
        ev = None
    return {"c_hat": win_cal, "raw_edge": v["raw_edge"],
            "value_edge": v["value_edge"], "ev_value": ev,
            "p_win_pct": v["p_win_pct"], "p_push_pct": v["p_push_pct"],
            "p_lose_pct": v["p_lose_pct"]}


# Phase 0 slice 1 (15 Dec 2026 audit): structural truth defects.
# These FAIL the board in board_gate.reason_findings even when
# labelled; a label cannot make three probabilities one.
PROBABILITY_TRUTH_VIOLATIONS = (
    "confidence_field_mismatch", "ev_basis_mismatch",
    "c_hat_zero_shipped", "confidence_fraction_scale_legacy",
    "claimed_mirror_mismatch", "claimed_conflict_hidden",
    "claimed_probability_invalid")
CONFIDENCE_FIELD_TOLERANCE_PTS = 1.0
EV_BASIS_TOLERANCE_PTS = 0.2


def probability_truth_violations(v):
    """One-probability-truth defects on a shipped selection.

    confidence, c_hat and confidence_calibrated must agree within
    1 point; ev_value must equal c_hat*odds + P(push) - 100 (the
    push split normalise stamped); a c_hat of 0 never ships."""
    out = []
    _claim_obj, _cid, _cengine, _cstatus, _creason = _claimed_state(v)
    _goat_c_hat = _num(v.get("goat_coherence_c_hat_pct"))
    if _claim_obj is not None and _creason not in (
            "claimed_probability_identity_mismatch",
            "claimed_probability_engine_mismatch"):
        # Provenance split. Signed mirrors answer to the claimed
        # object. GOAT coherence fields answer to each other. A
        # disclosed conflict is data, a hidden one is a violation.
        if _cstatus != "present":
            out.append("claimed_probability_invalid")
            if any(_num(v.get(_key)) is not None for _key in (
                    "confidence", "confidence_calibrated", "c_hat",
                    "p_win_pct")) and v.get(
                    "confidence_source") == "arbiter_signed_final":
                out.append("claimed_mirror_mismatch")
        _claim_pct = _num(_claim_obj.get("confidence_pct")) \
            if _cstatus == "present" else None
        if _claim_pct is not None:
            for _key in ("confidence", "confidence_calibrated",
                         "c_hat", "p_win_pct"):
                _mirror = _num(v.get(_key))
                if _mirror is not None and abs(
                        _mirror - _claim_pct) > 0.051:
                    out.append("claimed_mirror_mismatch")
                    break
            _goat_pct = _num(v.get("goat_coherence_confidence_pct"))
            if _goat_pct is not None and abs(
                    _goat_pct - _claim_pct) > 0.05:
                _disclosure = v.get("claimed_probability_conflict")
                if not (isinstance(_disclosure, dict)
                        and _disclosure.get("conflict") is True):
                    out.append("claimed_conflict_hidden")
        _goat_fields = [x for x in (
            _num(v.get("goat_coherence_confidence_pct")),
            _goat_c_hat) if x is not None]
        if len(_goat_fields) > 1 and max(_goat_fields) \
                - min(_goat_fields) > CONFIDENCE_FIELD_TOLERANCE_PTS:
            out.append("confidence_field_mismatch")
        if _goat_c_hat is not None and _goat_c_hat <= 0:
            out.append("c_hat_zero_shipped")
        _ev = _num(v.get("ev_value"))
        _odds = _num(v.get("odds"))
        if _ev is not None and _goat_c_hat is not None and _odds:
            _split = push_split(v) if _num(
                v.get("raw_prob")) is not None else None
            if v.get("push_split_known") is False or (
                    _split is not None
                    and not _split.get("known", True)):
                out.append("ev_basis_mismatch")
            else:
                _push = _split["push"] if _split else push_prob(v)
                _expected = ev_pts(_goat_c_hat, _push, _odds)
                if _expected is None or abs(
                        _ev - _expected) > EV_BASIS_TOLERANCE_PTS:
                    out.append("ev_basis_mismatch")
        return out
    # Confidence fields are recorded in percent on every board
    # row. A true 0.7 percent confidence is not a 70 percent
    # fraction: reading it through _pct invented an EV mismatch
    # on Besiktas v Eskisehirspor, 24 Dec 2026.
    fields = [x for x in (_num(v.get("confidence")),
                          _num(v.get("c_hat")),
                          _num(v.get("confidence_calibrated")))
              if x is not None]
    if len(fields) > 1 and max(fields) - min(fields) \
            > CONFIDENCE_FIELD_TOLERANCE_PTS:
        out.append("confidence_field_mismatch")
    c_hat = _num(v.get("c_hat"))
    if c_hat is not None and c_hat <= 0:
        out.append("c_hat_zero_shipped")
    ev = _num(v.get("ev_value"))
    odds = _num(v.get("odds"))
    if ev is not None and c_hat is not None and odds:
        split = push_split(v) if _num(v.get("raw_prob")) is not None \
            else None
        if v.get("push_split_known") is False or (
                split is not None and not split.get("known", True)):
            out.append("ev_basis_mismatch")
        else:
            push = split["push"] if split else push_prob(v)
            expected = ev_pts(c_hat, push, odds)
            if expected is None or abs(ev - expected) \
                    > EV_BASIS_TOLERANCE_PTS:
                out.append("ev_basis_mismatch")
                # Migration guard: a legacy row stamped 0.7 as a
                # fraction meaning 70 percent proves itself when
                # EV matches only the fraction reading. Name it;
                # never silently convert it to percent.
                fraction_expected = ev_pts(c_hat * 100.0, push, odds)
                if 0 < c_hat <= 1 and fraction_expected is not None \
                        and abs(ev - fraction_expected) \
                        <= EV_BASIS_TOLERANCE_PTS:
                    out.append("confidence_fraction_scale_legacy")
    return out


def coherence_violations(v):
    """Gate labels on a SELECTION (after normalise); C-plus labels
    rank by penalty, they never block assignment."""
    out = []
    claimed = claimed_raw_edge(v)
    if claimed is not None and claimed > RAW_EDGE_QUARANTINE_PTS:
        out.append("raw_edge_quarantine")
    # Judge the claim that was made: on a Tier 1 synthetic leg
    # raw_edge is the c_hat value edge, not the raw claim.
    if claimed is not None and claimed <= 0:
        out.append("raw_edge_nonpositive")
    ev = _num(v.get("ev_value"))
    if ev is not None and ev < 0:
        out.append("negative_ev")
    delta = evidence_delta(v)
    if delta is not None and delta > EVIDENCE_SELECTION_MAX:
        out.append("evidence_delta_gt_10")
    if _audits(v):
        stale, _described = audit_stale(v)
        if stale:
            out.append("evidence_audit_stale")
            accepted = v.get("evidence_audit_accepted_verdict")
            if accepted is None:
                gv = v.get("goal_verifier") or {}
                preferred = "swap_target_audit" \
                    if gv.get("action") == "SWAP" \
                    else "evidence_audit"
                audit = dict(_audits(v)).get(preferred) \
                    or _audits(v)[0][1]
                accepted = _downgraded_label(
                    audit.get("verdict_before_downgrade")
                    or audit.get("verdict"))
            label = {"UNVERIFIABLE": "audit_unverifiable",
                     "NOT_SUPPORTED": "audit_not_supported"}.get(
                         accepted)
            if label:
                out.append(label)
    if odds_implied_only(v):
        out.append("odds_implied_only")
    # Only when normalise ran and stamped the split unknown:
    # a verdict that never went through the gate is the
    # validator's R25 WARN territory, not an unlabelled FAIL.
    if v.get("push_split_known") is False:
        out.append("push_split_unknown")
    for viol in probability_truth_violations(v):
        if viol not in out:
            out.append(viol)
    return out


def _data_date_text(v):
    for key in ("data_date", "odds_retrieved_at", "retrieved_at",
                "data_retrieved_at", "kickoff_wat", "kickoff"):
        val = str(v.get(key) or "")
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", val)
        if m:
            months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul",
                      "Aug", "Sep", "Oct", "Nov", "Dec")
            return "%d %s %s" % (int(m.group(3)),
                                 months[int(m.group(2)) - 1], m.group(1))
        m = re.search(r"(\d{1,2} \w{3} \d{4})", val)
        if m:
            return m.group(1)
    return None


_NARRATIVE_RE = re.compile(
    r"\b(form|h2h|head[- ]to[- ]head|season|elo|weather|venue|"
    r"preview|expected goals|model rates|lambda|injuries|lineup|"
    r"news|last[- ](?:5|10)|home record|away record|unbeaten|"
    r"clean sheets?|both teams|over 2\.5 h)\b", re.IGNORECASE)
_PICK_SENTENCE_RE = re.compile(
    r"^\s*(pick|runner-up|research pick)\b|raw probability|"
    r"combined score|calibrated (?:value )?edge|research pick was|"
    r"@\s*\d+\.\d+", re.IGNORECASE)


def _sanitise_narrative(s):
    """Constants must not dress as fixture data (14 Dec audit F4).

    "league mean 2.60" printed on 28/30 rationales across unrelated
    leagues is the global default prior; "book-implied total" equal
    to the model lambda total (30/30) is a tautology, not a
    cross-check; "ppg None" is a leaked null; ".." is a template
    seam. Relabel/strip each, never invent a replacement number."""
    s = re.sub(r"league mean (\d+(?:\.\d+)?)",
               r"league-mean prior \1 (default constant, not "
               r"league-measured)", s, flags=re.IGNORECASE)
    s = re.sub(r"book-implied total n/a where available",
               "book-implied total not recorded", s,
               flags=re.IGNORECASE)
    m = re.search(r"total (\d+(?:\.\d+)?); book-implied total "
                  r"(\d+(?:\.\d+)?) where available", s)
    if m and m.group(1) == m.group(2):
        s = s.replace(m.group(0),
                      "total %s; book-implied total not "
                      "independently recorded" % m.group(1))
    s = s.replace("(ppg None, pos None)",
                  "(ppg/pos Not publicly available)")
    s = re.sub(r"\bNone\b", "Not publicly available", s)
    s = re.sub(r"\.\.(?!\d)", ".", s)
    return s


def fixture_narrative(v):
    """Fixture-level data sentences restored from the pre-assignment
    rationale (Slice 3 P0 item 4). The F-351 template dropped the
    whole data story (0/625 final rationales mentioned form/xG/H2H/
    news/gaps on 13 Dec; median 371 vs 916 chars pre-assignment).
    Only market-independent sentences ride along: pick/runner-up
    sentences, stale odds and old-market text never do."""
    src = v.get("rationale_pre_assignment") or ""
    if not src:
        return ""
    old = str(v.get("pick_changed_from") or "").strip().lower()
    kept, total = [], 0
    for sent in re.split(r"(?<=\.)\s+(?=[A-Z(])", src.strip()):
        s = sent.strip()
        if not s or _PICK_SENTENCE_RE.search(s):
            continue
        # Preview truth (15 Dec 2026 audit): the count is stated
        # once, from previews_found, in gaps_and_sources. A carried
        # preview sentence ("Previews (0 found, 5 Dec...)") is stale
        # template text and contradicted that field on 40/69 picks.
        if re.search(r"\bpreviews?\b", s, re.IGNORECASE):
            continue
        if old and old in s.lower():
            continue
        if not _NARRATIVE_RE.search(s):
            continue
        if total + len(s) > 700 or len(kept) >= 5:
            break
        s = _sanitise_narrative(s)
        kept.append(s if s.endswith(".") else s + ".")
        total += len(s)
    return " ".join(kept)


def audit_stale(v):
    """(stale, described) for the evidence audit vs the final pick.

    Exact-key check: an audit is fresh only when its stamped
    market/outcome/specifier/odds (and fixture, when stamped)
    exactly match the shipped selection. No stamp is unbound and
    counts as stale: the label cannot be proven to belong to
    this pick. No audit at all is not stale."""
    audits = _audits(v)
    if not audits:
        return False, ""
    _name, bound = _bound_audit(v)
    if bound is not None:
        return False, "%s %s" % (v.get("market") or "",
                                 v.get("outcome") or "")
    gv = v.get("goal_verifier") or {}
    preferred = "swap_target_audit" \
        if gv.get("action") == "SWAP" else "evidence_audit"
    audit = dict(audits).get(preferred) or audits[0][1]
    key = _audit_key(audit)
    if key is None:
        return True, "unbound evidence audit (no audited market, " \
            "outcome, specifier and odds stamp)"
    return True, "%s %s %s @%s" % (key["market"], key["outcome"],
                                   key["specifier"], key["odds"])

def gaps_and_sources(v):
    """Data score, divergence resolution, thin discount, and the
    xG/news/preview absence printed on every rationale (item 5:
    xG 0/625, previews 0/625, news rows 23/625 on 13 Dec, none of
    it printed). Absence is stated, never silently omitted."""
    bits = []
    published = _num(v.get("data_score_published"))
    if published is None:
        published = _num((v.get("score_breakdown") or {}).get("data"))
    if published is not None:
        bits.append("Data score %.0f/100 (%s)" % (
            published, v.get("data_score_basis")
            or "story core-enrichment"))
    story = _num(v.get("story_data_100"))
    legacy = _num(v.get("verdict_data_score"))
    div = _num(v.get("data_score_divergence"))
    if div is None and story is not None and legacy is not None:
        div = abs(story - legacy)
    if div is not None and story is not None and legacy is not None:
        bits.append("score divergence %.0f pts (story %.0f vs legacy "
                    "verdict %.0f; published is the story score, "
                    "not averaged)" % (div, story, legacy))
    if is_thin(v):
        bits.append("thin-data penalty -%.1f pts applied to "
                    "confidence (fixed policy constant, not "
                    "fixture calibration)"
                    % (_num(v.get("thin_discount_pts"))
                       or THIN_DISCOUNT_PTS))
    kind = str(v.get("xg_kind") or "none").lower()
    if kind in ("apwin", "shadow", "apwin_shadow") or str(
            v.get("xg_source") or "").lower() == "apwin":
        bits.append("xG: Not publicly available (no engine xG "
                    "input; APWin shadow only, source %s)"
                    % (v.get("xg_source") or "apwin"))
    elif kind in ("", "none"):
        bits.append("xG: Not publicly available (no engine xG input)")
    else:
        bits.append("xG: %s (source %s)" % (
            kind, v.get("xg_source") or "Not publicly available"))
    rows = _num(v.get("news_rows_verified"))
    if rows is None or rows <= 0:
        bits.append("news: no verified news rows")
    else:
        bits.append("news: %.0f verified row(s)" % rows)
    previews = _num(v.get("previews_found"))
    bits.append("previews found: %.0f" % previews
                if previews is not None
                else "previews found: Not publicly available")
    sources = []
    oc = v.get("odds_check") or {}
    if oc.get("odds_source"):
        sources.append("odds %s" % oc["odds_source"])
    for key in ("data_sources", "sources_used", "sources"):
        val = v.get(key)
        if isinstance(val, (list, tuple)) and val:
            sources.extend(str(x) for x in val)
        elif isinstance(val, str) and val:
            sources.append(val)
    bits.append("sources: %s" % (", ".join(dict.fromkeys(sources))
                                 if sources
                                 else "Not publicly available"))
    return "Data & gaps: " + "; ".join(bits) + "."


def regenerate_rationale(v, labels=None):
    """Canonical rationale from the final assigned fields (F-351).

    The upstream rationale described the pre-story market, carried
    stale THIN DATA wording and old retrieval dates. This text
    describes the assigned market only, with the current data
    date, THIN DATA wording iff the thin flag is set, and numbers
    identical to the final fields. The original is preserved by
    the caller under rationale_pre_assignment."""
    split = push_split(v)
    odds = _num(v.get("odds"))
    parts = ["Analysis pick: %s %s%s." % (
        _display_market(v.get("market"), v.get("specifier"))
        or "Not publicly available",
        v.get("outcome") or "",
        (" @ %.2f" % odds) if odds else "")]
    conf = _pct(v.get("c_hat"))
    if conf is None:
        conf = _num(v.get("confidence"))
    split_known = split is not None and split.get("known", True)
    if conf is not None:
        if split_known:
            parts.append("Confidence (c_hat) %.1f%% is interim "
                         "confidence, not yet fitted calibration, "
                         "on the unconditional win basis." % conf)
        else:
            parts.append("Confidence (c_hat) %.1f%% is interim "
                         "confidence, not yet fitted calibration, "
                         "on the value-probability basis (win/push/"
                         "lose split not recorded; not a true win "
                         "probability)." % conf)
    if split is not None and split_known:
        # Printed split reconciles with c_hat: win is c_hat, push is
        # the recorded split, lose is the remainder. The raw split
        # win (Zaragoza 3.6 against c_hat 0.0) never prints as Win.
        _win = conf if conf is not None else split["win"]
        _lose = max(0.0, 100.0 - _win - split["push"])
        if split["push"]:
            cond = None
            try:
                import metric_definitions as _md
                cond = _md.conditional_win_pct(_win,
                                               split["push"])
            except Exception:
                pass
            parts.append("Unconditional payoff split: win %.1f%%, "
                         "push %.1f%%, lose %.1f%%."
                         % (_win, split["push"], _lose))
            if cond is not None:
                parts.append("Conditional on no push: win %.1f%% "
                             "(conditional basis)." % cond)
        else:
            parts.append("Win %.1f%%, lose %.1f%% (unconditional; "
                         "no push outcome, so conditional = "
                         "unconditional)."
                         % (_win, _lose))
    elif split is not None:
        parts.append("Push-capable market but the win/push/lose "
                     "split is not recorded: the value probability "
                     "%.1f%% is not a win probability and push is "
                     "not folded into Win; EV is unknown until the "
                     "split is recorded." % split["win"])
    implied = _num(v.get("implied_prob"))
    if implied is not None:
        # Print the exact basis value_edge arithmetic uses, so the
        # sentence reconciles: c_hat_value_prob - implied = edge.
        value_prob = _num(v.get("c_hat_value_prob"))
        ev = _num(v.get("ev_value"))
        basis = ("interim conditional win probability"
                 if is_dnb(v) else
                 "interim win + half push" if split_known
                 and split["push"] else
                 "interim win probability")
        parts.append(
            "Value probability %.1f%% (%s); implied %.1f%% "
            "(de-vigged, same basis); value edge %+.1f pts "
            "(= value probability - implied), raw edge %+.1f pts, "
            "EV %s."
            % (value_prob if value_prob is not None else 0.0, basis,
               implied, _num(v.get("value_edge")) or 0.0,
               _num(v.get("raw_edge")) or 0.0,
               ("%+.1f pts (c_hat plus push split)" % ev)
               if ev is not None else "unknown"))
    # Reconciling sentence: a pick whose own numbers argue against
    # it must say why it still ships (14 Dec audit F3).
    _ev = _num(v.get("ev_value"))
    if (_ev is not None and _ev < 0) or (conf is not None
                                         and conf < 50.0) or \
            "story_unaligned" in (labels or []):
        parts.append("This is an analysis pick: negative EV, low "
                     "confidence or story disagreement keeps it "
                     "on the watchlist, out of slips, unless the "
                     "slip gates pass. It is not a value claim.")
    _src = v.get("rationale_pre_assignment") or v.get("rationale") or ""
    _lam = re.search(r"lambda H (\d+(?:\.\d+)?) / A (\d+(?:\.\d+)?)",
                     _src) or re.search(
        r"\u03bb\s*(\d+(?:\.\d+)?)\s*[-\u2013]\s*(\d+(?:\.\d+)?)",
        _src)
    if _lam:
        parts.append("Model lambda H %s / A %s."
                     % (_lam.group(1), _lam.group(2)))
    sp = v.get("story_pick") or {}
    if isinstance(sp, dict) and sp.get("market") and (
            sp.get("slip_eligible") is True
            or sp.get("gate_pass") is True):
        # Q16: story pick shown only when it passes the slip gates.
        parts.append("Story pick (passes slip gates): %s %s."
                     % (sp.get("market"), sp.get("outcome") or ""))
    if is_thin(v):
        parts.append("THIN DATA: thin-data flag is set for this fixture.")
    narrative = fixture_narrative(v)
    if narrative:
        parts.append("Fixture data: " + narrative)
    parts.append(gaps_and_sources(v))
    stale, described = audit_stale(v)
    apply_evidence_binding(v)
    _name, ea = _bound_audit(v)
    ea = ea or {}
    if _audits(v) and stale:
        parts.append("Evidence audit stale: described %s, not the "
                     "assigned %s %s; label downgraded to %s and "
                     "excluded from this rationale."
                     % (described,
                        _display_market(v.get("market"),
                                        v.get("specifier")),
                        v.get("outcome") or "",
                        v.get("evidence_audit_accepted_verdict")))
    elif ea and ea.get("verdict"):
        delta = _num(ea.get("delta_pts"))
        parts.append("Evidence audit (%s %s): %s%s."
                     % (_display_market(v.get("market"),
                                        v.get("specifier")),
                        v.get("outcome") or "",
                        ea["verdict"],
                        (" (delta %.1f pts)" % delta)
                        if delta is not None else ""))
    date = _data_date_text(v)
    parts.append("Data date: %s." % (date or "Not publicly available"))
    if labels:
        parts.append("Gate labels (ranking penalty only): %s."
                     % ", ".join(labels))
    return " ".join(parts)


def leg_labels(leg, aligned=None):
    """Gate labels computed for one leg's own numbers (F-351).

    Non-verdict family/Tier 1 legs must not inherit the fixture
    verdict's labels: every label here is judged on the leg's
    market, confidence, edges and EV. aligned=False adds
    story_unaligned; aligned=None leaves story judgement to the
    caller."""
    out = []
    claimed = claimed_raw_edge(leg)
    if claimed is not None and claimed > RAW_EDGE_QUARANTINE_PTS:
        out.append("raw_edge_quarantine")
    val = _num(leg.get("value_edge"))
    if val is not None and val <= 0:
        out.append("negative_value_edge")
    conf = _pct(leg.get("c_hat"))
    if conf is None:
        conf = _num(leg.get("confidence"))
    if conf is None or conf < 40.0:
        out.append("below_confidence_floor")
    # Judge the claim that was made (see coherence_violations).
    if claimed is not None and claimed <= 0:
        out.append("raw_edge_nonpositive")
    # Ranking EV always recomputes from c_hat; a stale raw-basis
    # ev_value carried on the leg must not price or rank it.
    ev = candidate_ev(leg)
    if ev is not None:
        leg["ev_value"] = ev
        leg["ev_basis"] = "c_hat_plus_push"
    else:
        ev = _num(leg.get("ev_value"))
    if ev is not None and ev < 0:
        out.append("negative_ev")
    if leg.get("thin_data"):
        out.append("data_thin")
    if aligned is False:
        out.append("story_unaligned")
    return list(dict.fromkeys(out))
