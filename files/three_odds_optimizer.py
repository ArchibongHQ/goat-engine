#!/usr/bin/env python3
"""3 odds hit-rate optimizer (Peter, 20 Dec 2026).

The rollover slip is chosen, not accumulated. Every clean 2 to 5 leg
combination from the Tier 1 Over 1.5 pool is searched and the one
with the highest joint hit probability inside the target band wins.
Fewer strong legs beat more weak legs at the same total odds.

Hard guard (Peter, 20 Dec 2026): no thin leg, no padded leg, ever.
A leg enters only when it is slip-eligible, not NOT_SUPPORTED,
priced, and its claimed probability is coherent with the fair
price. Weakly supported, unverifiable, story-weak and M1 labels
penalty-rank inside the pool and print on the leg; they do not
fence (narrowed 24 Dec 2026, when the wider fence emptied 3 odds
although lawful legs existed inside the 2.10 cap). When no
clean combination reaches the band above the joint floor, the day
is skipped: no slip, no code, reason named. Nothing is filled.

Ranking inside the clean pool only: goal-rich league priority,
team split and form evidence when carried, and Arbiter agreement
when available. Split/form and agreement are ranking only, never
eligibility, probability, odds, product or joint probability,
and their combined bonus is capped at 2 points total (Peter
approved the narrowed recommendation 30 Dec 2026, D32).
Agreement is valid evidence and a ranking bonus
only, never compulsory and never a gate (Peter, 20 Dec 2026): a
GOAT-only clean leg stays eligible, Oracle disagreement is a
warning and rank effect only unless a hard gate fails, and absent
agreement data changes nothing. Priority chooses between good
legs; it never rescues a bad one.

Pure module: no I/O, no booking, no stakes. slip_builder wires it
for three_odds and three_odds_enhanced (paired comparison, same
guard). Scoring by leg count lives here so the scorecard can prove
whether fewer legs really hit more often.

Probability fields are percents (c_hat, confidence, p_model_pct,
p_model, raw_prob, p_market_pct, p_implied, implied_prob, blend,
shadow_score). A value of 0.85 means 0.85 percent, never 85
percent: fraction values are not rescaled, and values outside
zero to one hundred are invalid, never repaired by substitution
from a different probability field.
"""
import math

DEFAULTS = {
    # rule-map: D31 effect=floor
    "target": 3.0,
    # rule-map: D31 effect=ceiling
    "ceiling": 4.0,
    # rule-map: D31 effect=cap
    "cap": 5,
    # Search minimum: combinations of 2 to 5 are searched.
    # rule-map: D31 effect=floor
    "min_legs": 2,
    # Booked minimum: only 3 to 5 leg slips may book.
    # rule-map: D31 effect=floor
    "booked_min_legs": 3,
    # rule-map: D31 effect=floor
    "joint_floor": 0.25,
    # rule-map: D31 effect=cap
    "search_pool": 24,
    # rule-map: D31 effect=reject
    "price_gap_max_pts": 25.0,
    # rule-map: D31 effect=rank
    "agreement_bonus_pts": 2.0,
    # Combined agreement plus split/form ranking cap (D32).
    # rule-map: D32 effect=cap
    "combined_rank_bonus_cap_pts": 2.0,
    # rule-map: D31 effect=floor
    "fifth_min": 70.0,
    "fifth_key": "p_model_pct",
    # Percent field whose product is maximised. None means c_hat.
    # Enhanced passes shadow_score so the A-D blend, boosts and
    # demotion choose the combination, same guard and floor.
    "objective_key": None,
}


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _prob(leg, *keys):
    """(percent value or None, invalid flag) for a probability.

    The first present field wins. A present value outside zero to
    one hundred percent is invalid and never falls through to an
    alias or a different probability, so bad data cannot be
    repaired by substitution. Percent scale only: 0.85 stays 0.85.
    """
    for key in keys:
        if key in leg and leg.get(key) is not None:
            value = _num(leg.get(key))
            # rule-map: D28 effect=reject
            if value is None or not 0.0 < value <= 100.0:
                return None, True
            return value, False
    return None, False


def _pct(leg, *keys):
    return _prob(leg, *keys)[0]


def _signed_final(leg):
    """Arbiter signed final stamp, same reading as leg_parity."""
    if not isinstance(leg, dict):
        return False
    if leg.get("arbiter_final") is True:
        return True
    if leg.get("arbiter_final") is False:
        return False
    return leg.get("source") == "arbiter_final"


def _audit_verdict(leg):
    gv = leg.get("goal_verifier") or {}
    audit = gv.get("evidence_audit") or {}
    return str(audit.get("verdict") or leg.get("audit_verdict")
               or "").strip().upper()


def leg_reject_reason(leg, cfg):
    """Why a pool leg can never enter the optimizer, or None.

    The no-thin no-pad guard: thin data, gate-failed,
    NOT_SUPPORTED and price-incoherent legs are rejected by name,
    never ranked down and quietly taken as filler. Weak labels
    rank through _label_penalty instead of rejecting.
    """
    if not isinstance(leg, dict) or not leg.get("eventId"):
        return "no_identity"
    if leg.get("thin_data"):
        return "thin_data"
    if leg.get("slip_eligible") is False or \
            leg.get("board_slip_eligible") is False or \
            leg.get("gate_blocked"):
        return "gate_blocked"
    verdict = _audit_verdict(leg)
    # NOT_SUPPORTED fences. UNVERIFIABLE and WEAKLY_SUPPORTED are
    # labels that penalty-rank in _leg_score, never a rejection:
    # the directive register makes labels rank, and the Tier 1
    # spec makes story agreement a tie-break, not a gate. An
    # explicit audit_blocked stamp still rejects, fail closed.
    if verdict == "NOT_SUPPORTED" or leg.get("audit_blocked"):
        return "audit_blocked"
    odds = _num(leg.get("ft_over15_odds")) or _num(leg.get("odds"))
    if odds is None or odds <= 1.0:
        return "no_odds"
    c_hat, bad = _prob(leg, "c_hat", "confidence")
    # rule-map: D28 effect=reject
    if bad or c_hat is None or not 0 < c_hat < 100:
        return "no_probability"
    _p_model, bad = _prob(leg, "p_model_pct", "p_model", "raw_prob")
    if bad:
        return "invalid_probability"
    p_market, bad = _prob(
        leg, "p_market_pct", "p_implied", "implied_prob")
    if bad:
        return "invalid_probability"
    if p_market is not None:
        gap = c_hat - p_market
        # rule-map: D31 effect=reject
        if gap > cfg["price_gap_max_pts"]:
            # Coherence quarantine: claimed chance far above the
            # fair price usually means our number is wrong.
            return "price_gap_quarantine"
    return None


def _split_form_bonus(leg):
    """Team split and form evidence, capped, ranking only.

    Reads optional carried fields; absent data scores zero and is
    never invented. Home and away Over 1.5 rates and recent goal
    form each contribute at most one point.
    """
    bonus = 0.0
    for key in ("home_over15_rate", "away_over15_rate",
                "team_over15_rate"):
        rate = _num(leg.get(key))
        if rate is not None and 0 < rate <= 100.0:
            # rule-map: D32 effect=rank
            rate = rate * 100.0 if rate <= 1 else rate
            # rule-map: D32 effect=rank
            if rate >= 75.0:
                bonus += 1.0
            # rule-map: D32 effect=rank
            elif rate >= 65.0:
                bonus += 0.5
    form = _num(leg.get("recent_goals_per_match"))
    # rule-map: D32 effect=rank
    if form is not None and form >= 3.0:
        bonus += 1.0
    # rule-map: D32 effect=rank
    elif form is not None and form >= 2.7:
        bonus += 0.5
    # rule-map: D32 effect=cap
    return min(bonus, 2.0)


def _label_penalty(leg):
    """Ranking penalty points for audit and story labels.

    The pool stamps tier1_penalty_pts (25 per label: M1,
    story-weak disagreement, weakly supported or unverifiable
    audit). Legs without the stamp are judged from the fields
    they carry, same 25 point scale. NOT_SUPPORTED never reaches
    scoring; leg_reject_reason fences it."""
    stamped = _num(leg.get("tier1_penalty_pts"))
    if stamped is not None:
        return stamped
    labels = leg.get("tier1_labels") or leg.get(
        "speculative_labels") or []
    penalty = 25.0 * len(labels)
    if not labels and _audit_verdict(leg) in (
            "WEAKLY_SUPPORTED", "UNVERIFIABLE"):
        penalty += 25.0
    return penalty


def _leg_score(leg, cfg, agreement_ids, priority_fn, bonus_fn,
               detail=None):
    """Ranking score only; bonuses never alter leg fields.

    Agreement plus split/form share one combined cap, so the
    two non-probability bonuses cannot stack past the cap.
    When ``detail`` is a dict, the external ranking bonus that
    was actually added is recorded there for the searched pool
    proof, so the census can recompute this score from the
    carried inputs instead of trusting a stamped rank key.
    """
    c_hat = _pct(leg, "c_hat", "confidence") or 0.0
    rank_bonus = _split_form_bonus(leg)
    if agreement_ids and str(leg.get("eventId")) in agreement_ids:
        # rule-map: D31 effect=rank
        rank_bonus += cfg["agreement_bonus_pts"]
    # rule-map: D32 effect=cap
    rank_bonus = min(
        rank_bonus, cfg.get("combined_rank_bonus_cap_pts", 2.0))
    score = c_hat + rank_bonus - _label_penalty(leg)
    external_bonus = 0.0
    if bonus_fn is not None:
        try:
            external_bonus = float(bonus_fn(leg) or 0.0)
            if not math.isfinite(external_bonus):
                external_bonus = 0.0
        except Exception:  # noqa: BLE001 ranking never crashes build
            external_bonus = 0.0
    score += external_bonus
    if detail is not None:
        detail["bonus_pts"] = external_bonus
    p_market = _pct(leg, "p_market_pct", "p_implied",
                    "implied_prob")
    if p_market is not None:
        excess = c_hat - p_market
        if excess > 5.0:
            score -= excess - 5.0
    pclass = 3
    if priority_fn is not None:
        try:
            pclass = int(priority_fn(leg)[0])
        except Exception:  # noqa: BLE001
            pclass = 3
    return score, pclass


def _proof_text(value):
    """A proof identity field as text, or None when absent."""
    if value is None:
        return None
    return value if isinstance(value, str) else str(value)


def _proof_eligible(value):
    """Eligibility stamp as True, False or None when absent."""
    if value is True or value is False:
        return value
    return None


def pool_proof_leg(leg, agreement=False, bonus_pts=None,
                   priority_class=None, reject_reason=None):
    """One admitted leg as carried in the pool proof records.

    Carries the leg identity and every input the guard and the
    ranking read: price, probability fields under their own
    names, label penalty, split and form evidence, agreement,
    the external ranking bonus and priority class actually
    used, and the guard stamps. The funnel census recomputes
    the guard verdict and the ranking from these inputs and
    accounts for every admitted leg as searched, beyond the
    prefix, or rejected with a named reason, so a stamped rank
    key or a clean count on its own earns nothing. Values are
    plain JSON types; a missing input stays None, never
    invented.
    """
    leg = leg if isinstance(leg, dict) else {}
    labels = leg.get("tier1_labels") or leg.get(
        "speculative_labels") or []
    category = leg.get("category")
    category_name = category.get("name") \
        if isinstance(category, dict) else leg.get("category_name")
    if not isinstance(labels, (list, tuple)):
        labels = [labels]
    return {
        "eventId": _proof_text(leg.get("eventId")),
        "market": _proof_text(leg.get("market")),
        "specifier": _proof_text(leg.get("specifier")),
        "outcome": _proof_text(leg.get("outcome")),
        "kickoff_wat": _proof_text(leg.get("kickoff_wat")),
        "league": _proof_text(leg.get("league")),
        "competition": _proof_text(leg.get("competition")),
        "country": _proof_text(leg.get("country")),
        "country_name": _proof_text(leg.get("country_name")),
        "league_country": _proof_text(leg.get("league_country")),
        "category_name": _proof_text(category_name),
        "level": _proof_text(leg.get("level")),
        "odds": _num(leg.get("ft_over15_odds"))
                or _num(leg.get("odds")),
        "c_hat": _num(leg.get("c_hat")),
        "confidence": _num(leg.get("confidence")),
        "p_model_pct": _num(leg.get("p_model_pct")),
        "p_model": _num(leg.get("p_model")),
        "raw_prob": _num(leg.get("raw_prob")),
        "p_market_pct": _num(leg.get("p_market_pct")),
        "p_implied": _num(leg.get("p_implied")),
        "implied_prob": _num(leg.get("implied_prob")),
        "shadow_score": _num(leg.get("shadow_score")),
        "btts_implied": _num(leg.get("btts_implied")),
        "fh_over05_implied": _num(leg.get("fh_over05_implied")),
        "agreement": bool(agreement),
        "bonus_pts": _num(bonus_pts),
        "priority_class": priority_class,
        "tier1_penalty_pts": _num(leg.get("tier1_penalty_pts")),
        "tier1_labels": [str(label) for label in labels],
        "audit_verdict": _audit_verdict(leg),
        "home_over15_rate": _num(leg.get("home_over15_rate")),
        "away_over15_rate": _num(leg.get("away_over15_rate")),
        "team_over15_rate": _num(leg.get("team_over15_rate")),
        "recent_goals_per_match": _num(
            leg.get("recent_goals_per_match")),
        "thin_data": bool(leg.get("thin_data")),
        "slip_eligible": _proof_eligible(
            leg.get("slip_eligible")),
        "board_slip_eligible": _proof_eligible(
            leg.get("board_slip_eligible")),
        "gate_blocked": bool(leg.get("gate_blocked")),
        "audit_blocked": bool(leg.get("audit_blocked")),
        "signed_final": _signed_final(leg),
        "reject_reason": reject_reason,
    }


def _combo_stats(combo, cfg, agreement_ids):
    prod, joint_ch, joint_pm, market = 1.0, 1.0, 1.0, 1.0
    joint_objective = 1.0
    have_pm = have_market = True
    for leg in combo:
        prod *= float(leg["_opt_odds"])
        joint_ch *= leg["_opt_c_hat"] / 100.0
        joint_objective *= leg["_opt_objective"] / 100.0
        p_model = leg.get("_opt_p_model")
        if p_model is None:
            have_pm = False
        else:
            joint_pm *= p_model / 100.0
        p_market = leg.get("_opt_p_market")
        if p_market is None:
            have_market = False
        else:
            market *= p_market / 100.0
    return {
        "legs": list(combo),
        "product": prod,
        "joint_c_hat": joint_ch,
        "joint_objective": joint_objective,
        "joint": joint_pm if have_pm else joint_ch,
        "market_joint": market if have_market else None,
        "leg_count": len(combo),
        "agreement": sum(
            1 for leg in combo
            if agreement_ids
            and str(leg.get("eventId")) in agreement_ids),
        "priority_sum": sum(leg["_opt_pclass"] for leg in combo),
        "score_sum": sum(leg["_opt_score"] for leg in combo),
    }


def optimize(pool, build=None, agreement_ids=None, priority_fn=None,
             bonus_fn=None, overlap_counts=None):
    """Choose the highest joint-probability clean 3 odds slip.

    pool: rated Tier 1 legs (ft_over15_odds, c_hat, p_model_pct,
    p_market_pct). build: category build config; optimizer keys are
    read from build["optimizer"] when present, else build itself.
    agreement_ids: eventIds both engines picked, or None (shadow).
    Returns the accumulate-shaped dict slip_builder consumes, plus
    optimizer proof fields. book False means skip the day: legs is
    empty so no code can mint, would_be keeps the best clean combo
    for the honest note.
    """
    build = build or {}
    cfg = dict(DEFAULTS)
    for source in (build, build.get("optimizer") or {}):
        for key in DEFAULTS:
            if source.get(key) is not None:
                cfg[key] = source[key]
    if build.get("joint_floor") is not None:
        cfg["joint_floor"] = build["joint_floor"]
    agreement = {str(x) for x in agreement_ids or ()}
    rejected = {}
    rejected_legs = []
    clean = []
    seen = set()
    # A signed Arbiter final wins its fixture. Every other priced
    # option for that fixture is an alternative that must never
    # displace or split the signed pick, even when the signed leg
    # itself fails the guard and the fixture leaves the pool.
    signed_fixtures = {
        str(leg["eventId"]) for leg in pool or []
        if isinstance(leg, dict) and leg.get("eventId")
        and _signed_final(leg)}
    objective_key = cfg.get("objective_key")
    for leg in pool or []:
        reason = leg_reject_reason(leg, cfg)
        if reason:
            rejected[reason] = rejected.get(reason, 0) + 1
            rejected_legs.append(pool_proof_leg(
                leg,
                agreement=isinstance(leg, dict)
                and str(leg.get("eventId")) in agreement,
                reject_reason=reason))
            continue
        eid = str(leg["eventId"])
        if eid in signed_fixtures and not _signed_final(leg):
            # rule-map: D27 effect=finality
            rejected["signed_final_alternative"] = \
                rejected.get("signed_final_alternative", 0) + 1
            rejected_legs.append(pool_proof_leg(
                leg, agreement=eid in agreement,
                reject_reason="signed_final_alternative"))
            continue
        if eid in seen:
            # A second priced option for one fixture stays in the
            # clean pool as an alternative, never combined with
            # itself. It is counted, not rejected.
            rejected["duplicate_fixture"] = \
                rejected.get("duplicate_fixture", 0) + 1
        seen.add(eid)
        entry = dict(leg)
        entry["_opt_odds"] = float(
            _num(leg.get("ft_over15_odds")) or _num(leg.get("odds")))
        entry["_opt_c_hat"] = _pct(leg, "c_hat", "confidence")
        entry["_opt_p_model"] = _pct(
            leg, "p_model_pct", "p_model", "raw_prob")
        entry["_opt_p_market"] = _pct(
            leg, "p_market_pct", "p_implied", "implied_prob")
        objective = None
        if objective_key:
            raw_objective = _num(leg.get(objective_key))
            if raw_objective is not None:
                # A blend score is capped to a percent scale for
                # the product objective. An unscored leg (blend
                # could not be computed) keeps its own c_hat as
                # the objective so the pool mirrors the plain
                # pool instead of dropping the leg.
                objective = min(100.0, max(0.01, raw_objective))
        entry["_opt_objective"] = (
            objective if objective is not None
            else entry["_opt_c_hat"])
        score_detail = {}
        score, pclass = _leg_score(
            leg, cfg, agreement, priority_fn, bonus_fn,
            detail=score_detail)
        entry["_opt_score"] = score
        entry["_opt_pclass"] = pclass
        entry["_opt_agreement"] = eid in agreement
        entry["_opt_bonus_pts"] = score_detail.get(
            "bonus_pts", 0.0)
        clean.append(entry)
    # Highest objective first so the branch-and-bound search finds
    # a strong incumbent on its first dive. The winner is still
    # decided by the full key, never by this order alone. The
    # specifier and price tie-breaks make the ranking a total
    # order, so the census can recompute the exact prefix from
    # the carried inputs and a tied leg beyond the prefix can
    # never be swapped with a tied searched leg after the fact.
    clean.sort(key=lambda leg: (-leg["_opt_objective"],
                                -leg["_opt_score"],
                                leg["_opt_pclass"],
                                str(leg.get("kickoff_wat") or ""),
                                str(leg["eventId"]),
                                str(leg.get("market") or ""),
                                str(leg.get("outcome") or ""),
                                str(leg.get("specifier") or ""),
                                -leg["_opt_odds"]))
    # Exact ranked search_pool prefix (24 by default), never
    # the whole admitted clean pool beyond that prefix.
    # rule-map: D31 effect=cap
    search_pool = int(cfg["search_pool"])
    # rule-map: D31 effect=cap
    search = clean[:search_pool] if search_pool > 0 else []
    target, ceiling = float(cfg["target"]), float(cfg["ceiling"])
    cap = min(int(cfg["cap"]), 5)
    # rule-map: D31 effect=floor
    min_legs = max(2, int(cfg["min_legs"]))
    # rule-map: D31 effect=floor
    booked_min_legs = max(min_legs, int(cfg["booked_min_legs"]))
    # rule-map: D31 effect=floor
    joint_floor = float(cfg["joint_floor"])
    fifth_key = cfg["fifth_key"]
    fifth_min = float(cfg["fifth_min"])
    n = len(search)
    for leg in search:
        fifth = _pct(leg, fifth_key)
        leg["_opt_fifth"] = fifth if fifth is not None else 0.0

    # Searched pool proof (2 Jan 2027): the funnel census must
    # judge the ranked prefix actually searched, not the whole
    # admitted pool beyond it. The proof carries the configured
    # prefix size, the clean pool size, every searched price,
    # the best two to five leg product inside the prefix, and
    # the rank keys of the prefix tail and the best leg beyond
    # the prefix. It also carries every admitted leg by
    # identity with its ranking inputs, split into searched,
    # beyond the prefix, and rejected with a named reason, so
    # the census recomputes the guard and the ranking and
    # accounts for the whole admitted pool. A clean count or a
    # rank key on its own proves nothing. Rank keys sort
    # ascending in the same order clean was sorted: objective
    # and score descending, then priority class, kickoff,
    # identity, market, outcome, specifier and price
    # descending. Nothing here widens the prefix.
    def _rank_key(leg):
        return [-leg["_opt_objective"], -leg["_opt_score"],
                leg["_opt_pclass"],
                str(leg.get("kickoff_wat") or ""),
                str(leg["eventId"]),
                str(leg.get("market") or ""),
                str(leg.get("outcome") or ""),
                str(leg.get("specifier") or ""),
                -leg["_opt_odds"]]

    def _clean_proof_leg(leg):
        return pool_proof_leg(
            leg, agreement=leg["_opt_agreement"],
            bonus_pts=leg["_opt_bonus_pts"],
            priority_class=leg["_opt_pclass"])

    searched_prices = [leg["_opt_odds"] for leg in search]
    searched_maximum = None
    if searched_prices:
        running = 1.0
        for index, price in enumerate(
                sorted(searched_prices, reverse=True)[:5]):
            running *= price
            if index >= 1:
                searched_maximum = (
                    running if searched_maximum is None
                    else max(searched_maximum, running))
        if len(searched_prices) == 1:
            searched_maximum = running
        searched_maximum = round(searched_maximum, 4)
    tail_key = _rank_key(search[-1]) if search else None
    beyond = clean[len(search):]
    best_excluded_key = _rank_key(beyond[0]) if beyond else None
    searched_pool_proof = {
        "search_pool": search_pool,
        "clean_count": len(clean),
        "searched_count": len(search),
        "searched_leg_odds": searched_prices,
        "searched_max_product": searched_maximum,
        "excluded_beyond_prefix_count": len(beyond),
        "prefix_tail_rank_key": tail_key,
        "best_excluded_rank_key": best_excluded_key,
        "no_excluded_outranked_prefix_tail": bool(
            tail_key is not None
            and (best_excluded_key is None
                 or best_excluded_key >= tail_key)),
        "ranking": {
            "objective_key": objective_key,
            "agreement_bonus_pts": float(
                cfg["agreement_bonus_pts"]),
            "combined_rank_bonus_cap_pts": float(
                cfg.get("combined_rank_bonus_cap_pts", 2.0)),
            "price_gap_max_pts": float(cfg["price_gap_max_pts"]),
        },
        "searched_legs": [_clean_proof_leg(leg)
                          for leg in search],
        "beyond_prefix_legs": [_clean_proof_leg(leg)
                               for leg in beyond],
        "rejected_legs": rejected_legs,
        "rejected_count": len(rejected_legs),
    }

    # Suffix bounds for exact branch-and-bound pruning. For the
    # legs from index i on, each list holds, for k additions, the
    # best achievable product or sum ignoring fixture duplicates.
    # Ignoring duplicates only loosens a bound, so a pruned branch
    # can never contain a combination that beats the incumbent
    # key. That is what keeps the best exact on a large pool.
    def _products(values, reverse):
        # rule-map: D31 effect=cap
        picked = sorted(values, reverse=reverse)[:cap]
        out = [1.0]
        for value in picked:
            out.append(out[-1] * value)
        # rule-map: D31 effect=cap
        while len(out) <= cap:
            out.append(None)
        return out

    def _sums(values, reverse):
        # rule-map: D31 effect=cap
        picked = sorted(values, reverse=reverse)[:cap]
        out = [0.0]
        for value in picked:
            out.append(out[-1] + value)
        # rule-map: D31 effect=cap
        while len(out) <= cap:
            out.append(None)
        return out

    # Odds-aware joint bounds. A completion must multiply the
    # product up to the target, so the highest-chance suffix legs
    # alone overstate the joint when they are short priced. For
    # any weight w at or above zero, the best log joint over
    # completions reaching the target is at most the top-k sum of
    # log chance plus w times log odds, minus w times the log
    # product still needed. Each weight gives a valid bound and
    # the smallest bound wins. This is what prunes a large weak
    # day pool, where the floor bound must fall below the floor
    # before the weak-day incumbent can prune a branch.
    weights = (0.0, 0.5, 1.0, 1.5, 2.5)
    suffix = [None] * (n + 1)
    top_objective, top_c_hat, top_p_model = [], [], []
    top_odds, bottom_odds = [], []
    top_score, bottom_pclass = [], []
    weighted = {
        kind: [[] for _weight in weights]
        for kind in ("objective", "c_hat", "p_model")}
    agreement_suffix = 0
    p_model_missing_suffix = 0
    for i in range(n, -1, -1):
        suffix[i] = {
            "objective": _products(top_objective, True),
            "c_hat": _products(top_c_hat, True),
            "p_model": _products(top_p_model, True),
            "odds_top": _products(top_odds, True),
            "odds_bottom": _products(bottom_odds, False),
            "score": _sums(top_score, True),
            "pclass": _sums(bottom_pclass, False),
            "agreement": agreement_suffix,
            "p_model_missing": p_model_missing_suffix,
            "count": n - i,
            "weighted": {
                kind: [_sums(values, True) for values in per_weight]
                for kind, per_weight in weighted.items()},
        }
        # rule-map: D31 effect=cap
        if i == 0:
            break
        leg = search[i - 1]
        log_odds = math.log(leg["_opt_odds"])
        for kind, pct in (
                ("objective", leg["_opt_objective"]),
                ("c_hat", leg["_opt_c_hat"]),
                ("p_model", leg["_opt_p_model"])):
            if pct is None:
                continue
            log_chance = math.log(pct / 100.0)
            for index, weight in enumerate(weights):
                weighted[kind][index] = sorted(
                    weighted[kind][index]
                    + [log_chance + weight * log_odds],
                    # rule-map: D31 effect=cap
                    reverse=True)[:cap]
        top_objective = sorted(
            top_objective + [leg["_opt_objective"] / 100.0],
            # rule-map: D31 effect=cap
            reverse=True)[:cap]
        top_c_hat = sorted(
            top_c_hat + [leg["_opt_c_hat"] / 100.0],
            # rule-map: D31 effect=cap
            reverse=True)[:cap]
        if leg["_opt_p_model"] is not None:
            top_p_model = sorted(
                top_p_model + [leg["_opt_p_model"] / 100.0],
                # rule-map: D31 effect=cap
                reverse=True)[:cap]
        top_odds = sorted(
            # rule-map: D31 effect=cap
            top_odds + [leg["_opt_odds"]], reverse=True)[:cap]
        bottom_odds = sorted(
            # rule-map: D31 effect=cap
            bottom_odds + [leg["_opt_odds"]])[:cap]
        top_score = sorted(
            # rule-map: D31 effect=cap
            top_score + [leg["_opt_score"]], reverse=True)[:cap]
        bottom_pclass = sorted(
            # rule-map: D31 effect=cap
            bottom_pclass + [leg["_opt_pclass"]])[:cap]
        agreement_suffix += 1 if leg["_opt_agreement"] else 0
        if leg["_opt_p_model"] is None:
            p_model_missing_suffix += 1

    best = None
    best_in_band = None
    chosen_legs = []
    used_events = set()
    eps = 1e-12

    def _bound(start, prod, size, min_fifth, joint_objective,
               joint_c_hat, joint_p_model, have_p_model,
               agreement_count, priority_sum, score_sum):
        """Upper bound key for any completion, or None.

        None means no completion from here can reach the band.
        The bound is component by component: the fewest additions
        that can reach the target give the highest joint, the
        closest product to target, the most agreement, the lowest
        priority sum and the highest score sum. A real completion
        key is never above this bound in key order.
        """
        bounds = suffix[start]
        slots = cap - size
        # rule-map: D31 effect=floor
        if min_fifth < fifth_min and size < 5:
            # Any five-leg completion containing a leg below the
            # fifth floor is invalid, so four is the real cap.
            slots = min(slots, 4 - size)
        slots = min(slots, bounds["count"])
        min_add = None
        max_add = None
        for add in range(1, slots + 1):
            # rule-map: D31 effect=floor
            if size + add < min_legs:
                continue
            top = bounds["odds_top"][add]
            bottom = bounds["odds_bottom"][add]
            if top is None or bottom is None:
                continue
            # rule-map: D31 effect=ceiling
            if prod * bottom >= ceiling:
                break
            # rule-map: D31 effect=cap
            max_add = add
            # rule-map: D31 effect=floor
            if min_add is None and prod * top >= target:
                min_add = add
        # rule-map: D31 effect=floor
        if min_add is None or max_add is None or min_add > max_add:
            return None
        distance = None
        for add in range(min_add, max_add + 1):
            low = prod * bounds["odds_bottom"][add]
            gap = 0.0 if low <= target else low - target
            distance = gap if distance is None else min(distance, gap)
        score_bound = max(
            score_sum + bounds["score"][add]
            for add in range(min_add, max_add + 1)
            if bounds["score"][add] is not None)
        priority_bound = min(
            priority_sum + bounds["pclass"][add]
            for add in range(min_add, max_add + 1)
            if bounds["pclass"][add] is not None)
        need = math.log(target / prod)

        def _joint_bound(kind, current):
            best_bound = None
            for add in range(min_add, max_add + 1):
                plain = bounds[kind][add]
                if plain is None:
                    continue
                bound = current * plain
                for index, weight in enumerate(weights):
                    top = bounds["weighted"][kind][index][add]
                    if top is None:
                        continue
                    exponent = top - weight * need
                    if exponent < 0.0:
                        bound = min(
                            bound, current * math.exp(exponent))
                if best_bound is None or bound > best_bound:
                    best_bound = bound
            return best_bound if best_bound is not None else 0.0

        key = (
            _joint_bound("objective", joint_objective),
            -(size + min_add),
            -distance,
            # rule-map: D31 effect=rank
            agreement_count + min(max_add, bounds["agreement"]),
            -priority_bound,
            score_bound,
        )
        # Highest joint the floor test could see from here. The
        # floor joint is the p_model product when every leg has
        # one, else the c_hat product, so both bounds count.
        if have_p_model and not bounds["p_model_missing"]:
            # Every completion carries p_model on every leg, so
            # the floor joint is the p_model product alone.
            # rule-map: D31 effect=floor
            floor_bound = _joint_bound("p_model", joint_p_model)
        elif have_p_model:
            # rule-map: D31 effect=floor
            floor_bound = max(
                _joint_bound("c_hat", joint_c_hat),
                _joint_bound("p_model", joint_p_model))
        else:
            # rule-map: D31 effect=floor
            floor_bound = _joint_bound("c_hat", joint_c_hat)
        # rule-map: D31 effect=floor
        return key, floor_bound

    def _pruned(bound_key, incumbent):
        if incumbent is None:
            return False
        if bound_key[0] < incumbent[0] - eps:
            return True
        return (bound_key[0] <= incumbent[0] + eps
                # rule-map: D31 effect=rank
                and bound_key[1:] <= incumbent[1:])

    def visit(start, prod, size, min_fifth, joint_objective,
              joint_c_hat, joint_p_model, have_p_model,
              agreement_count, priority_sum, score_sum):
        nonlocal best, best_in_band
        # rule-map: D31 effect=cap
        if start >= n or size >= cap:
            return
        for idx in range(start, n):
            leg = search[idx]
            eid = str(leg["eventId"])
            if eid in used_events:
                continue
            new_prod = prod * leg["_opt_odds"]
            # rule-map: D31 effect=ceiling
            if new_prod >= ceiling:
                continue
            new_size = size + 1
            # rule-map: D31 effect=floor
            new_min_fifth = (
                leg["_opt_fifth"] if size == 0
                # rule-map: D31 effect=floor
                else min(min_fifth, leg["_opt_fifth"]))
            # rule-map: D31 effect=floor
            if new_size == 5 and new_min_fifth < fifth_min:
                continue
            new_objective = joint_objective * (
                leg["_opt_objective"] / 100.0)
            new_c_hat = joint_c_hat * (leg["_opt_c_hat"] / 100.0)
            new_have_pm = have_p_model and \
                leg["_opt_p_model"] is not None
            new_p_model = joint_p_model * (
                (leg["_opt_p_model"] or 0.0) / 100.0)
            new_agreement = agreement_count + (
                1 if leg["_opt_agreement"] else 0)
            new_priority = priority_sum + leg["_opt_pclass"]
            new_score = score_sum + leg["_opt_score"]
            # rule-map: D31 effect=floor
            if new_size >= min_legs and new_prod >= target:
                key = (new_objective, -new_size,
                       -abs(new_prod - target), new_agreement,
                       -new_priority, new_score)
                if _pruned(key, best[0] if best else None):
                    continue
                chosen_legs.append(leg)
                stats = _combo_stats(chosen_legs, cfg, agreement)
                chosen_legs.pop()
                if best is None and (
                        best_in_band is None
                        or key > best_in_band[0]):
                    best_in_band = (key, stats)
                # rule-map: D31 effect=floor
                if (new_size >= booked_min_legs
                        and stats["joint"] >= joint_floor and (
                        best is None or key > best[0])):
                    best = (key, stats)
                if new_size >= booked_min_legs:
                    # Adding any leg lowers the joint objective,
                    # so no extension of a bookable in-band
                    # combination can win the key. Below booked
                    # minimum, extension is the only bookable
                    # form and must be searched.
                    continue
            # rule-map: D31 effect=cap
            if new_size >= cap:
                continue
            bound = _bound(
                idx + 1, new_prod, new_size, new_min_fifth,
                new_objective, new_c_hat, new_p_model, new_have_pm,
                new_agreement, new_priority, new_score)
            if bound is None:
                continue
            # rule-map: D31 effect=floor
            bound_key, floor_bound = bound
            # rule-map: D31 effect=floor
            if best is not None:
                if _pruned(bound_key, best[0]):
                    continue
            # rule-map: D31 effect=floor
            elif best_in_band is not None and \
                    floor_bound < joint_floor - eps and \
                    _pruned(bound_key, best_in_band[0]):
                # No floor-passing combination lives in this
                # branch, and none here beats the weak-day best.
                continue
            chosen_legs.append(leg)
            used_events.add(eid)
            visit(idx + 1, new_prod, new_size, new_min_fifth,
                  new_objective, new_c_hat, new_p_model,
                  new_have_pm, new_agreement, new_priority,
                  new_score)
            # rule-map: none-not-a-rule effect=rank reviewer=lane-b-pr1230 reason=restores backtracking search state only
            used_events.remove(eid)
            chosen_legs.pop()

    visit(0, 1.0, 0, 100.0, 1.0, 1.0, 1.0, True, 0, 0, 0.0)
    notes = []
    # rule-map: D31 effect=log
    guard_rejected = {
        # rule-map: D31 effect=log
        reason: count for reason, count in rejected.items()
        if reason != "duplicate_fixture"}
    # rule-map: D31 effect=log
    if guard_rejected:
        notes.append(
            "optimizer guard rejected %d leg(s): %s (no thin, "
            "no padded, never filler)"
            % (sum(guard_rejected.values()),
               ", ".join("%s=%d" % item
                         for item in sorted(
                             guard_rejected.items()))))
    # rule-map: D27 effect=finality
    if rejected.get("duplicate_fixture"):
        notes.append(
            "duplicate fixture alternative(s) kept searchable and "
            "never combined with themselves: %d"
            % rejected["duplicate_fixture"])
    chosen = None
    failed = []
    if best is not None:
        chosen = best[1]
    elif best_in_band is not None:
        chosen = best_in_band[1]
        # rule-map: D31 effect=floor
        if len(chosen["legs"]) < booked_min_legs:
            failed.append(
                "below booked minimum %d legs: best searched "
                "combination has %d leg(s); search minimum is "
                "%d, booked minimum is %d; no slip, no code, "
                "never padded" % (booked_min_legs,
                                  len(chosen["legs"]), min_legs,
                                  booked_min_legs))
        else:
            failed.append(
                "weak day skipped: best in-band combination joint "
                # rule-map: D31 effect=log
                "%.1f%% below %.0f%% floor; no code"
                # rule-map: D31 effect=log
                % (chosen["joint"] * 100.0, joint_floor * 100.0))
    else:
        failed.append(
            "band unreachable: no clean %d to %d leg combination "
            "reaches %.2f inside [%.2f, %.2f); skip day, no code, "
            "never padded" % (min_legs, cap, target, target, ceiling))
    if chosen is None:
        return {"legs": [], "would_be": [], "product": None,
                "book": False, "joint": None, "joint_c_hat": None,
                "joint_objective": None,
                "market_joint": None, "break_even": None,
                "implied": None, "ev": None, "one_in_n": None,
                "leg_count": 0, "overlap": 0,
                "failed_tests": failed, "notes": notes,
                "rejected": rejected, "optimizer": True,
                "searched_pool_proof": searched_pool_proof}
    legs = [{k: v for k, v in leg.items()
             if not k.startswith("_opt_")}
            for leg in chosen["legs"]]
    for leg, raw in zip(legs, chosen["legs"]):
        leg["optimizer_agreement"] = bool(raw["_opt_agreement"])
        leg["optimizer_priority_class"] = raw["_opt_pclass"]
    prod = chosen["product"]
    joint = chosen["joint"]
    overlap = 0
    if overlap_counts:
        overlap = sum(int(overlap_counts.get(str(leg["eventId"]), 0))
                      for leg in legs)
    book = not failed
    if book:
        notes.append(
            "optimizer: %d leg(s) @%.2f chosen from %d search pool "
            "leg(s) for highest joint hit probability; joint %.1f%%, "
            "1-in-%.1f, implied %.1f%%, EV %+.1f%%, overlap %d"
            % (len(legs), prod, len(search), joint * 100.0,
               1.0 / joint if joint else 0.0, 100.0 / prod,
               (joint * prod - 1.0) * 100.0, overlap))
    return {
        "legs": legs if book else [],
        "would_be": legs,
        "product": prod,
        "book": book,
        "joint": round(joint, 4),
        "joint_c_hat": round(chosen["joint_c_hat"], 4),
        "joint_objective": round(chosen["joint_objective"], 4),
        "market_joint": (round(chosen["market_joint"], 4)
                         if chosen["market_joint"] is not None
                         else None),
        "break_even": round(1.0 / prod, 4),
        "implied": round(1.0 / prod, 4),
        "ev": round(joint * prod - 1.0, 4),
        "one_in_n": round(1.0 / joint, 2) if joint else None,
        "leg_count": len(legs),
        "overlap": overlap,
        "failed_tests": failed,
        "notes": notes,
        "rejected": rejected,
        "optimizer": True,
        "searched_pool_proof": searched_pool_proof,
    }


def recheck_drop(legs, dropped_ids, build=None):
    """Late lineup, news or odds recheck: drop, never replace.

    A weakened leg leaves the slip. No filler takes its place. The
    slip books only when what remains still sits in band above the
    joint floor with at least the minimum legs; else no code.
    """
    build = build or {}
    cfg = dict(DEFAULTS)
    for source in (build, build.get("optimizer") or {}):
        for key in DEFAULTS:
            if source.get(key) is not None:
                cfg[key] = source[key]
    dropped = {str(x) for x in dropped_ids or ()}
    kept = [leg for leg in legs or []
            if str(leg.get("eventId")) not in dropped]
    removed = [leg for leg in legs or []
               if str(leg.get("eventId")) in dropped]
    prod, joint = 1.0, 1.0
    for leg in kept:
        prod *= float(_num(leg.get("ft_over15_odds"))
                      or _num(leg.get("odds")) or 1.0)
        joint *= (_pct(leg, "p_model_pct", "p_model", "c_hat",
                       "confidence") or 0.0) / 100.0
    failed = []
    # rule-map: D31 effect=floor
    booked_min_legs = max(2, int(cfg["booked_min_legs"]))
    # rule-map: D31 effect=floor
    if len(kept) < booked_min_legs:
        failed.append("recheck left %d leg(s), below booked "
                      "minimum %d; no replacement, no code"
                      % (len(kept), booked_min_legs))
    if kept and not float(cfg["target"]) <= prod < float(
            cfg["ceiling"]):
        failed.append("recheck product %.2f outside band; "
                      "no replacement, no code" % prod)
    if kept and joint < float(cfg["joint_floor"]):
        failed.append("recheck joint %.1f%% below floor; "
                      "no replacement, no code" % (joint * 100.0))
    return {"legs": kept if not failed else [],
            "would_be": kept, "removed": removed,
            "product": prod if kept else None,
            "joint": round(joint, 4) if kept else None,
            "book": bool(kept) and not failed,
            "failed_tests": failed,
            "notes": ["recheck dropped %d leg(s) %s; never replaced"
                      % (len(removed),
                         [leg.get("eventId") for leg in removed])]
            if removed else []}


def score_by_leg_count(rows):
    """Hit rate against claimed joint, split by leg count.

    rows: settled slip dicts with leg_count (or legs), claimed_joint
    (or joint) as a fraction, result W or L. Proves whether fewer
    legs hit more often and whether the claim was honest.
    """
    out = {}
    for row in rows or []:
        if row.get("result") not in ("W", "L"):
            continue
        count = row.get("leg_count") or len(row.get("legs") or [])
        if not count:
            continue
        bucket = out.setdefault(int(count), {
            "slips": 0, "won": 0, "claimed_sum": 0.0,
            "claimed_n": 0})
        bucket["slips"] += 1
        bucket["won"] += 1 if row["result"] == "W" else 0
        claimed = _num(row.get("claimed_joint"))
        if claimed is None:
            claimed = _num(row.get("joint"))
        if claimed is not None and 0 < claimed <= 100.0:
            claimed = claimed / 100.0 if claimed > 1 else claimed
            bucket["claimed_sum"] += claimed
            bucket["claimed_n"] += 1
    for bucket in out.values():
        bucket["hit_pct"] = round(
            100.0 * bucket["won"] / bucket["slips"], 1)
        bucket["claimed_pct"] = (
            round(100.0 * bucket["claimed_sum"]
                  / bucket["claimed_n"], 1)
            if bucket["claimed_n"] else None)
        bucket["gap_pts"] = (
            round(bucket["hit_pct"] - bucket["claimed_pct"], 1)
            if bucket["claimed_pct"] is not None else None)
        del bucket["claimed_sum"], bucket["claimed_n"]
    return out
