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
when available. Agreement is valid evidence and a ranking bonus
only, never compulsory and never a gate (Peter, 20 Dec 2026): a
GOAT-only clean leg stays eligible, Oracle disagreement is a
warning and rank effect only unless a hard gate fails, and absent
agreement data changes nothing. Priority chooses between good
legs; it never rescues a bad one.

Pure module: no I/O, no booking, no stakes. slip_builder wires it
for three_odds and three_odds_enhanced (paired comparison, same
guard). Scoring by leg count lives here so the scorecard can prove
whether fewer legs really hit more often.
"""
DEFAULTS = {
    "target": 3.0,
    "ceiling": 4.0,
    "cap": 5,
    "min_legs": 2,
    "joint_floor": 0.25,
    "search_pool": 24,
    "price_gap_max_pts": 25.0,
    "agreement_bonus_pts": 2.0,
    "fifth_min": 70.0,
    "fifth_key": "p_model_pct",
}


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _pct(leg, *keys):
    for key in keys:
        value = _num(leg.get(key))
        if value is not None:
            return value * 100.0 if 0 < value <= 1 else value
    return None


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
    c_hat = _pct(leg, "c_hat", "confidence")
    p_market = _pct(leg, "p_market_pct", "implied_prob")
    if c_hat is None or not 0 < c_hat < 100:
        return "no_probability"
    if p_market is not None:
        gap = c_hat - p_market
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
        if rate is not None:
            rate = rate * 100.0 if 0 < rate <= 1 else rate
            if rate >= 75.0:
                bonus += 1.0
            elif rate >= 65.0:
                bonus += 0.5
    form = _num(leg.get("recent_goals_per_match"))
    if form is not None and form >= 3.0:
        bonus += 1.0
    elif form is not None and form >= 2.7:
        bonus += 0.5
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


def _leg_score(leg, cfg, agreement_ids, priority_fn, bonus_fn):
    c_hat = _pct(leg, "c_hat", "confidence") or 0.0
    score = c_hat + _split_form_bonus(leg) - _label_penalty(leg)
    if bonus_fn is not None:
        try:
            score += float(bonus_fn(leg) or 0.0)
        except Exception:  # noqa: BLE001 ranking never crashes build
            pass
    if agreement_ids and str(leg.get("eventId")) in agreement_ids:
        score += cfg["agreement_bonus_pts"]
    p_market = _pct(leg, "p_market_pct", "implied_prob")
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


def _combo_stats(combo, cfg, agreement_ids):
    prod, joint_ch, joint_pm, market = 1.0, 1.0, 1.0, 1.0
    have_pm = have_market = True
    for leg in combo:
        prod *= float(leg["_opt_odds"])
        joint_ch *= leg["_opt_c_hat"] / 100.0
        p_model = _pct(leg, "p_model_pct", "raw_prob")
        if p_model is None:
            have_pm = False
        else:
            joint_pm *= p_model / 100.0
        p_market = _pct(leg, "p_market_pct", "implied_prob")
        if p_market is None:
            have_market = False
        else:
            market *= p_market / 100.0
    return {
        "legs": list(combo),
        "product": prod,
        "joint_c_hat": joint_ch,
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
    clean = []
    seen = set()
    for leg in pool or []:
        reason = leg_reject_reason(leg, cfg)
        if reason:
            rejected[reason] = rejected.get(reason, 0) + 1
            continue
        eid = str(leg["eventId"])
        if eid in seen:
            # A second priced option for one fixture stays in the
            # clean pool as an alternative, never combined with
            # itself, and still counts as a duplicate fixture.
            rejected["duplicate_fixture"] = \
                rejected.get("duplicate_fixture", 0) + 1
        seen.add(eid)
        entry = dict(leg)
        entry["_opt_odds"] = float(
            _num(leg.get("ft_over15_odds")) or _num(leg.get("odds")))
        entry["_opt_c_hat"] = _pct(leg, "c_hat", "confidence")
        score, pclass = _leg_score(
            leg, cfg, agreement, priority_fn, bonus_fn)
        entry["_opt_score"] = score
        entry["_opt_pclass"] = pclass
        entry["_opt_agreement"] = eid in agreement
        clean.append(entry)
    clean.sort(key=lambda leg: (leg["_opt_pclass"],
                                -leg["_opt_score"],
                                str(leg.get("kickoff_wat") or ""),
                                str(leg["eventId"])))
    # Search the whole admitted clean pool, never a truncated
    # search_pool prefix. Qualification is by exact band and
    # joint floor, not by where a leg ranks.
    search = clean
    target, ceiling = float(cfg["target"]), float(cfg["ceiling"])
    cap = min(int(cfg["cap"]), 5)
    min_legs = max(2, int(cfg["min_legs"]))
    joint_floor = float(cfg["joint_floor"])
    fifth_key = cfg["fifth_key"]
    fifth_min = float(cfg["fifth_min"])
    n = len(search)
    # Suffix upper bound: product of the top k odds from index i on.
    suffix_top = [None] * (n + 1)
    for i in range(n + 1):
        top = sorted((row["_opt_odds"] for row in search[i:]),
                     reverse=True)[:cap]
        prods = [1.0]
        for odds in top:
            prods.append(prods[-1] * odds)
        suffix_top[i] = prods
    best = None
    best_in_band = None
    chosen_legs = []
    used_events = set()

    def visit(start, prod, size, min_fifth):
        nonlocal best, best_in_band
        if start >= n or size >= cap:
            return
        for idx in range(start, n):
            leg = search[idx]
            eid = str(leg["eventId"])
            if eid in used_events:
                continue
            new_prod = prod * leg["_opt_odds"]
            if new_prod >= ceiling:
                continue
            new_size = size + 1
            if new_size > cap:
                return
            pct = _pct(leg, fifth_key)
            if pct is None:
                pct = 0.0
            new_min_fifth = pct if size == 0 else min(min_fifth, pct)
            if new_size == 5 and new_min_fifth < fifth_min:
                continue
            chosen_legs.append(leg)
            used_events.add(eid)
            if new_size >= min_legs and new_prod >= target:
                stats = _combo_stats(chosen_legs, cfg, agreement)
                key = (stats["joint_c_hat"], -new_size,
                       -abs(new_prod - target), stats["agreement"],
                       -stats["priority_sum"], stats["score_sum"])
                if best_in_band is None or key > best_in_band[0]:
                    best_in_band = (key, stats)
                if stats["joint"] >= joint_floor and (
                        best is None or key > best[0]):
                    best = (key, stats)
                # Adding any leg strictly lowers joint_c_hat, so no
                # extension of an in-band combination can win.
            elif new_size < cap:
                remaining = cap - new_size
                tops = suffix_top[idx + 1]
                bound = new_prod * tops[min(remaining,
                                            len(tops) - 1)]
                if new_size < min_legs or bound >= target:
                    visit(idx + 1, new_prod, new_size, new_min_fifth)
            used_events.remove(eid)
            chosen_legs.pop()

    visit(0, 1.0, 0, 100.0)
    notes = []
    if rejected:
        notes.append(
            "optimizer guard rejected %d leg(s): %s (no thin, "
            "no padded, never filler)"
            % (sum(rejected.values()),
               ", ".join("%s=%d" % item
                         for item in sorted(rejected.items()))))
    chosen = None
    failed = []
    if best is not None:
        chosen = best[1]
    elif best_in_band is not None:
        chosen = best_in_band[1]
        failed.append(
            "weak day skipped: best joint %.1f%% below %.0f%% floor; "
            "no code" % (chosen["joint"] * 100.0,
                         joint_floor * 100.0))
    else:
        failed.append(
            "band unreachable: no clean %d to %d leg combination "
            "reaches %.2f inside [%.2f, %.2f); skip day, no code, "
            "never padded" % (min_legs, cap, target, target, ceiling))
    if chosen is None:
        return {"legs": [], "would_be": [], "product": None,
                "book": False, "joint": None, "joint_c_hat": None,
                "market_joint": None, "break_even": None,
                "implied": None, "ev": None, "one_in_n": None,
                "leg_count": 0, "overlap": 0,
                "failed_tests": failed, "notes": notes,
                "rejected": rejected, "optimizer": True}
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
            "optimizer: %d leg(s) @%.2f chosen from %d clean pool "
            "leg(s) for highest joint hit probability; joint %.1f%%, "
            "1-in-%.1f, implied %.1f%%, EV %+.1f%%, overlap %d"
            % (len(legs), prod, len(clean), joint * 100.0,
               1.0 / joint if joint else 0.0, 100.0 / prod,
               (joint * prod - 1.0) * 100.0, overlap))
    return {
        "legs": legs if book else [],
        "would_be": legs,
        "product": prod,
        "book": book,
        "joint": round(joint, 4),
        "joint_c_hat": round(chosen["joint_c_hat"], 4),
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
        joint *= (_pct(leg, "p_model_pct", "c_hat",
                       "confidence") or 0.0) / 100.0
    failed = []
    if len(kept) < max(2, int(cfg["min_legs"])):
        failed.append("recheck left %d leg(s), below minimum; "
                      "no replacement, no code" % len(kept))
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
        if claimed is not None:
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
