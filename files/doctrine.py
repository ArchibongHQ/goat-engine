#!/usr/bin/env python3
"""Audit doctrine (14 Dec 2026 board audit, Peter 15:39 WAT: fix, decide best).

Three rules, each with its own kill switch (0/off/false/no), plus a
master switch. All default ON; killing one reverts only that rule.

1. Story-first governs selection (GOAT_DOCTRINE_STORY_FIRST).
   The global argmax over every family no longer picks the market:
   argmax runs ONLY inside the story-aligned candidate set (same
   family group as the fixture's story pick, or the exact story
   market/outcome). If no story-aligned non-Under candidate exists,
   fall through to the global non-Under argmax and label it -- every
   fixture is still analysed and the board stays complete.
   Never-Under is preserved: when the unrestricted argmax is
   Under-direction, the pivot prefers a story-aligned NON-handicap
   market first when one is supported (combined score within
   PIVOT_SUPPORT_WINDOW of the best story-aligned candidate); only
   then a story-aligned handicap, then the old global landing.
   (Audit: 12/24 AH picks existed only because the Under pivot
   defaulted to AH cover lines.)

2. EV-aware slip ranking (GOAT_DOCTRINE_EV_RANK).
   Inside the existing penalty tier, legs rank by lower-bound EV
   first: the claimed chance shrunk toward the de-vigged market
   price (weight 0.7 on the claim -- the information test measured
   w-hat = 0, so no forecasting edge is claimed; shrinkage is the
   honesty), minus one standard deviation, priced at the leg odds.
   A negative point-EV leg never fills a clean slip ahead of a
   non-negative-EV leg in the same penalty tier. Ranking only:
   nothing is blocked, every fixture stays on the board, and a slip
   still fills from negative-EV legs when nothing better exists --
   labelled, not hidden. The Lottery ticket is exempt (it is a
   labelled lottery) and says so on the slip.

3. Handicap family cap per slip (GOAT_DOCTRINE_AH_CAP,
   GOAT_DOCTRINE_AH_CAP_PCT, default 35).
   Asian-handicap + 3-way-handicap legs together are at most 35% of
   any slip's legs. Excess handicap legs are replaced by the best
   story-aligned non-handicap alternatives from the eligible pool;
   if none exist, a non-quota slip books short (excess dropped,
   counted) and a quota/band slip keeps its count with the cap
   labelled unmet -- never silently over.
   (Audit: handicap was 47/98 booked slip-leg instances, 48%.)

Master kill switch: GOAT_AUDIT_DOCTRINE=0 disables all three.
No rule here claims an edge: w-hat = 0 stands, printed wherever
these numbers are reported.
"""
import math
import os

MASTER_ENV = "GOAT_AUDIT_DOCTRINE"
STORY_FIRST_ENV = "GOAT_DOCTRINE_STORY_FIRST"
EV_RANK_ENV = "GOAT_DOCTRINE_EV_RANK"
AH_CAP_ENV = "GOAT_DOCTRINE_AH_CAP"
AH_CAP_PCT_ENV = "GOAT_DOCTRINE_AH_CAP_PCT"

DEFAULT_AH_CAP_FRAC = 0.35
# A story-aligned non-handicap pivot landing counts as "supported"
# when its combined score is within this many points of the best
# story-aligned candidate. Wider and weak markets win on doctrine
# alone; narrower and the AH default survives (audit: AH combined
# scores ran ~5-15 pts above the alternatives they displaced).
PIVOT_SUPPORT_WINDOW = 10.0
# Lower-bound EV: shrink claimed chance toward fair price, z=1 sd.
EV_SHRINK_W = 0.7
EV_Z = 1.0
EV_SD_N = 30.0

HANDICAP_FAMILIES = frozenset({
    "ah", "asian_handicap", "handicap", "handicap_3way",
    "result_handicap", "asian_handicap_3way",
})

# Family groups that count as the same story expression. The story
# selector emits e.g. family=handicap_3way for a RESULT_HANDICAP
# story while candidates carry asian_handicap; both are the handicap
# expression of that story (audit: AH aligned 24/24 on this basis).
FAMILY_GROUPS = (
    frozenset({"ah", "asian_handicap", "handicap", "handicap_3way",
               "result_handicap"}),
    frozenset({"goal_bounds", "excluded_number_of_goals",
               "number_of_goals"}),
    frozenset({"halves", "second_half_goals", "first_half_goals",
               "both_halves", "half_goals"}),
    frozenset({"totals", "asian_totals", "over_under"}),
    frozenset({"team_totals", "home_o_u", "away_o_u"}),
    frozenset({"btts", "both_teams_to_score", "gg_ng"}),
    frozenset({"clean_sheet", "win_to_nil"}),
)

# Clean sheet / win to nil express the dominant-side story: the side
# that keeps a clean sheet is the side the result/handicap story
# backs, so those two families align with result/handicap families.
# Same-side is enforced in story_aligned via the market name (the
# Yes outcome carries no side). Not aligned with goals/BTTS stories:
# a clean sheet is the opposite shape. This is a pair rule, not a
# group: 1x2 / double_chance / draw_no_bet do NOT align with a
# handicap story (or each other) through it -- the group form let a
# 1X2 candidate pass as story-aligned for a handicap pick and broke
# argmax story-only (17 Dec 2026 suite triage).
CLEAN_SHEET_FAMILIES = frozenset({"clean_sheet", "win_to_nil"})
RESULT_FAMILIES = frozenset({
    "1x2", "double_chance", "draw_no_bet", "ah", "asian_handicap",
    "handicap", "handicap_3way", "result_handicap",
})

LOTTERY_CATEGORIES = frozenset({"lottery_ticket"})


def _on(env, name):
    val = (os.environ if env is None else env).get(name)
    if val is None:
        return True
    return str(val).strip().lower() not in ("0", "off", "false", "no", "")


def enabled(env=None):
    """Master switch: GOAT_AUDIT_DOCTRINE=0 kills all three rules."""
    return _on(env, MASTER_ENV)


def story_first_on(env=None):
    return enabled(env) and _on(env, STORY_FIRST_ENV)


def ev_rank_on(env=None):
    return enabled(env) and _on(env, EV_RANK_ENV)


def ah_cap_on(env=None):
    return enabled(env) and _on(env, AH_CAP_ENV)


def ah_cap_frac(env=None):
    raw = (os.environ if env is None else env).get(AH_CAP_PCT_ENV)
    try:
        pct = float(raw)
    except (TypeError, ValueError):
        return DEFAULT_AH_CAP_FRAC
    if pct > 1.0:
        pct /= 100.0
    return min(1.0, max(0.0, pct))


def _num(x):
    return float(x) if isinstance(x, (int, float)) \
        and not isinstance(x, bool) else None


def family_of(leg):
    """Normalised market family of a candidate/verdict/leg dict."""
    if not isinstance(leg, dict):
        return None
    ref = leg.get("ref") if isinstance(leg.get("ref"), dict) else {}
    fam = (leg.get("market_family") or leg.get("family")
           or ref.get("family"))
    if fam:
        return str(fam).strip().lower().replace(" ", "_").replace("-", "_")
    market = str(leg.get("market") or ref.get("market_name")
                 or ref.get("market") or "").lower()
    if "asian handicap" in market:
        return "asian_handicap"
    if "handicap" in market:
        return "handicap_3way"
    return None


def is_handicap(leg):
    return family_of(leg) in HANDICAP_FAMILIES


def families_aligned(fam_a, fam_b):
    if not fam_a or not fam_b:
        return False
    if fam_a == fam_b:
        return True
    if (fam_a in CLEAN_SHEET_FAMILIES and fam_b in RESULT_FAMILIES) or \
            (fam_b in CLEAN_SHEET_FAMILIES and fam_a in RESULT_FAMILIES):
        return True
    return any(fam_a in g and fam_b in g for g in FAMILY_GROUPS)


def _outcome_sides(outcome):
    text = " %s " % str(outcome or "").lower()
    sides = set()
    for side in ("home", "away", "draw"):
        if " %s " % side in text or " %s(" % side in text \
                or text.strip().startswith(side):
            sides.add(side)
    return sides


def story_aligned(cand, verdict):
    """True when a candidate expresses the fixture's story: exact
    story market+outcome, or same family group as the story pick
    AND not the opposite side (story Away (0:3) does not align with
    Home (+1.5) -- same family, opposite story; 14 Dec replay)."""
    if not isinstance(cand, dict) or not isinstance(verdict, dict):
        return False
    sp = verdict.get("story_pick")
    if not isinstance(sp, dict) or not sp:
        return False
    ref = cand.get("ref") if isinstance(cand.get("ref"), dict) else {}
    cand_market = cand.get("market") or ref.get("market_name") \
        or ref.get("market")
    cand_outcome = cand.get("outcome") or ref.get("outcome")
    if sp.get("market") and cand_market == sp.get("market") \
            and cand_outcome == sp.get("outcome"):
        return True
    sp_fam = sp.get("family") or sp.get("market_family")
    if sp_fam:
        sp_fam = str(sp_fam).strip().lower().replace(" ", "_") \
            .replace("-", "_")
    elif sp.get("market"):
        sp_fam = family_of({"market": sp.get("market")})
    if not families_aligned(family_of(cand), sp_fam):
        return False
    if family_of(cand) in ("clean_sheet", "win_to_nil") and \
            str(cand.get("outcome") or "").strip().lower() in ("no", "n"):
        # The No side is the opposite shape (opponent scores); it is
        # never the dominant-side clean-sheet expression.
        return False
    story_sides = _outcome_sides(sp.get("outcome"))
    cand_sides = _outcome_sides(cand_outcome)
    if not cand_sides:
        # Yes/No markets carry the side in the market name, not the
        # outcome ("Home Team Clean Sheet" / Yes). Without this a
        # clean-sheet leg aligned with either side's story.
        cand_sides = _outcome_sides(cand_market)
    if story_sides and cand_sides and not (story_sides & cand_sides):
        return False
    return True


def leg_story_aligned(leg):
    """A shipped leg's own story alignment, from its stamped flags."""
    if not isinstance(leg, dict):
        return False
    if leg.get("story_exact_match") or leg.get("story_aligned_fallthrough"):
        return True
    return story_aligned(leg, leg)


def _ah_evidence(pool, score_key):
    """Best handicap candidate in the pool, for the pivot record.

    Rule 18 lands on the dominant team Asian Handicap line when
    one qualifies, else the next strongly supported market. The
    14 Dec doctrine can prefer a supported story-aligned
    non-handicap landing. Either way the record must name the
    handicap evidence, so a shipped board can prove which case
    happened instead of leaving the landing unexplained.
    """
    ah = [c for c in pool if is_handicap(c)]
    if not ah:
        return {"ah_offered": False}
    best = max(ah, key=lambda c: c[score_key])
    return {"ah_offered": True,
            "ah_best_market": best.get("market"),
            "ah_best_outcome": best.get("outcome"),
            "ah_best_family": family_of(best),
            "ah_best_score": best.get(score_key)}


def choose_pick(pool, verdict, under_argmax, score_key="combined_score",
                env=None):
    """Story-first argmax over a non-Under candidate pool.

    pool: non-Under candidates with numeric combined scores.
    under_argmax: True when the unrestricted argmax was
    Under-direction (never-Under pivot case).
    Returns (best, record). With the kill switch off this is the
    plain global argmax, record says so.
    """
    if not pool:
        return None, {"selector": "none", "reason": "empty pool"}
    global_best = max(pool, key=lambda c: c[score_key])
    if not story_first_on(env):
        return global_best, {
            "selector": "global_argmax_constrained_non_under",
            "story_first": False, "pool_size": len(pool)}
    aligned = [c for c in pool if story_aligned(c, verdict)]
    if not aligned:
        if not under_argmax:
            # Argmax story only (15 Dec 2026 audit Phase 1): with
            # no story-aligned candidate the argmax does not swap
            # the story-assigned pick for a global-best market.
            # The caller keeps the assigned pick, labelled.
            return None, {
                "selector": "story_first_no_aligned_candidate",
                "story_first": True, "story_aligned_pool": 0,
                "pool_size": len(pool),
                "global_argmax_market": global_best.get("market"),
                "global_argmax_outcome": global_best.get("outcome"),
                "global_argmax_score": global_best.get(score_key),
                "reason": "no story-aligned non-Under candidate; "
                          "argmax story only, assigned pick stands"}
        # Never-Under pivot: a supported non-Under landing must
        # ship even with no story-aligned candidate, labelled.
        rec = {
            "selector": "story_first_fallthrough_global_argmax",
            "story_first": True, "story_aligned_pool": 0,
            "pool_size": len(pool),
            "pivot_landing": ("global_handicap"
                              if is_handicap(global_best)
                              else "global_non_handicap"),
            "reason": "no story-aligned non-Under candidate; "
                      "never-Under pivot fall-through, labelled"}
        rec.update(_ah_evidence(pool, score_key))
        return global_best, rec
    best_aligned = max(aligned, key=lambda c: c[score_key])
    record = {"selector": "story_first_argmax_aligned",
              "story_first": True,
              "story_aligned_pool": len(aligned),
              "pool_size": len(pool),
              "global_argmax_market": global_best.get("market"),
              "global_argmax_outcome": global_best.get("outcome"),
              "global_argmax_score": global_best.get(score_key)}
    if under_argmax:
        record.update(_ah_evidence(pool, score_key))
    if under_argmax and is_handicap(best_aligned):
        # A handicap story has no non-handicap family-aligned
        # candidate by construction, so the pivot landing pool also
        # admits same-side result expressions (1X2 / double chance /
        # draw-no-bet for the story's side): same story, expressed
        # without a handicap line. Opposite-side never qualifies.
        sp = verdict.get("story_pick") or {}
        story_sides = _outcome_sides(sp.get("outcome")) or \
            _outcome_sides(best_aligned.get("outcome"))
        non_ah = [c for c in aligned if not is_handicap(c)]
        seen = {id(c) for c in non_ah}
        for c in pool:
            if id(c) in seen or is_handicap(c):
                continue
            if family_of(c) in ("1x2", "double_chance", "draw_no_bet") \
                    and story_sides and \
                    (_outcome_sides(c.get("outcome")) & story_sides):
                non_ah.append(c)
        if non_ah:
            best_non_ah = max(non_ah, key=lambda c: c[score_key])
            if best_non_ah[score_key] >= \
                    best_aligned[score_key] - PIVOT_SUPPORT_WINDOW:
                record.update({
                    "pivot_landing": "story_aligned_non_handicap",
                    "pivot_support_window": PIVOT_SUPPORT_WINDOW,
                    "displaced_handicap_score":
                        best_aligned.get(score_key)})
                return best_non_ah, record
            record["pivot_non_ah_unsupported"] = {
                "best_non_ah_score": best_non_ah.get(score_key),
                "best_aligned_score": best_aligned.get(score_key),
                "window": PIVOT_SUPPORT_WINDOW}
        record["pivot_landing"] = "story_aligned_handicap"
    elif under_argmax:
        record["pivot_landing"] = "story_aligned_non_handicap"
    return best_aligned, record


def _prob_pct(x):
    """Percent (0-100) or fraction (0-1) -> fraction, else None."""
    v = _num(x)
    if v is None or v <= 0:
        return None
    if v > 1.0:
        v /= 100.0
    return min(0.999, v)


def _c_hat_frac(leg):
    """c_hat as a fraction, 0.0 included: a zero c_hat is a real
    probability (Zaragoza), never a missing field to fall through."""
    v = _num(leg.get("c_hat")) if isinstance(leg, dict) else None
    if v is None or v < 0:
        return None
    return v / 100.0 if v > 1.0 else v


def point_ev(leg):
    """Point EV per unit on the engine's own numbers, or None.

    Prefers the stamped ev_value (percent, push-aware); else
    p_win*(odds-1) - p_lose when the push triple is stamped; else
    confidence*odds - 1."""
    if not isinstance(leg, dict):
        return None
    ev = _num(leg.get("ev_value"))
    if ev is not None:
        return ev / 100.0  # ev_value is always points (candidate_ev)
    odds = _num(leg.get("odds"))
    if odds is None or odds <= 1.0:
        return None
    c_hat = _c_hat_frac(leg)
    if c_hat is not None:
        # One probability truth: rank on c_hat plus push split.
        p_push = _prob_pct(leg.get("p_push_pct"))
        if p_push is None:
            p_push = _prob_pct(leg.get("p_push")) or 0.0
        return c_hat * odds + p_push - 1.0
    p_win = _prob_pct(leg.get("p_win_pct"))
    if p_win is not None:
        p_push = _prob_pct(leg.get("p_push_pct")) or 0.0
        p_lose = _prob_pct(leg.get("p_lose_pct"))
        if p_lose is None:
            p_lose = max(0.0, 1.0 - p_win - p_push)
        return p_win * (odds - 1.0) - p_lose
    p = _prob_pct(leg.get("confidence"))
    if p is None:
        p = _prob_pct(leg.get("raw_prob"))
    if p is None:
        return None
    return p * odds - 1.0


def ev_lower_bound(leg):
    """Lower-bound EV per unit, or None when unpriceable.

    Claimed chance shrunk toward the fair (de-vigged) price at
    EV_SHRINK_W, minus EV_Z standard deviations (n=EV_SD_N), priced
    at the leg odds. Push legs scale by the non-push share. This is
    a ranking number, not an edge claim (w-hat = 0)."""
    if not isinstance(leg, dict):
        return None
    odds = _num(leg.get("odds"))
    if odds is None or odds <= 1.0:
        return None
    p = _c_hat_frac(leg)
    if p is None:
        p = _prob_pct(leg.get("confidence"))
    if p is None:
        p = _prob_pct(leg.get("raw_prob"))
    if p is None:
        p = _prob_pct(leg.get("p_win_pct"))
    if p is None:
        return None
    fair = _prob_pct(leg.get("implied_prob"))
    if fair is None:
        fair = _num(leg.get("p_fair_live"))
    if fair is not None and fair > 1.0:
        fair /= 100.0
    if fair is not None and 0 < fair < 1:
        p = EV_SHRINK_W * p + (1.0 - EV_SHRINK_W) * fair
    sd = math.sqrt(max(p * (1.0 - p), 0.0) / EV_SD_N)
    p_lb = max(0.0, p - EV_Z * sd)
    p_push = _prob_pct(leg.get("p_push_pct")) or 0.0
    if p_push:
        # Conditional win chance on the non-push share.
        return (p_lb * (odds - 1.0)
                - max(0.0, 1.0 - p_push - p_lb))
    return p_lb * odds - 1.0


def ev_rank_key(leg):
    """(negative-EV tier, -ev_lower_bound) for slip ranking.
    Unpriceable legs sort after priceable ones in their tier --
    missing is never zero, never first."""
    ev = point_ev(leg)
    lb = ev_lower_bound(leg)
    # Negative calibrated value edge is negative value too, even when
    # confidence*odds arithmetic disagrees: such a leg never fills a
    # clean slip ahead of a non-negative-value leg (data-rich route
    # rule: route-ins never pad negative value).
    value_edge = _num(leg.get("value_edge")) if isinstance(leg, dict) else None
    neg_value = 1 if (value_edge is not None and value_edge < 0) else 0
    neg_tier = 1 if ((ev is not None and ev < 0) or neg_value) else 0
    # Negative calibrated value sorts behind even negative-EV legs
    # with non-negative value: the lower bound must not promote a
    # negative-value leg over them (route-ins never pad negative
    # value, however high the recorded confidence).
    return (neg_tier, neg_value, 1 if lb is None else 0,
            -(lb if lb is not None else 0.0))


def max_handicap_legs(n_legs, frac=None, env=None):
    """Largest handicap count with share <= frac of n_legs."""
    if frac is None:
        frac = ah_cap_frac(env)
    if n_legs <= 0:
        return 0
    return int(math.floor(frac * n_legs + 1e-9))


def apply_handicap_cap(legs, alternatives, frac=None,
                       preserve_count=False, env=None):
    """Cap handicap share at frac of the slip's legs.

    legs: ranked slip legs (best first). alternatives: ranked
    story-aligned non-handicap legs not already in the slip.
    Excess handicap legs (lowest-ranked first) are replaced by
    alternatives; without alternatives they are dropped unless
    preserve_count (quota/band slips), in which case the cap is
    reported unmet. Returns (legs, record); input not mutated.
    """
    legs = list(legs or [])
    record = {"cap_frac": frac if frac is not None else ah_cap_frac(env),
              "legs_before": len(legs),
              "handicap_before": sum(1 for l in legs if is_handicap(l)),
              "replaced": 0, "dropped": 0, "cap_met": True}
    if not ah_cap_on(env) or not legs:
        record["cap_met"] = record["handicap_before"] <= \
            max_handicap_legs(len(legs), record["cap_frac"])
        record["disabled"] = not ah_cap_on(env)
        return legs, record
    cap = max_handicap_legs(len(legs), record["cap_frac"])
    excess = record["handicap_before"] - cap
    if excess <= 0:
        return legs, record
    in_slip = {l.get("eventId") for l in legs}
    alts = [a for a in (alternatives or [])
            if not is_handicap(a) and a.get("eventId") not in in_slip]
    # Lowest-ranked handicap legs are the ones displaced.
    handicap_idx = [i for i, l in enumerate(legs) if is_handicap(l)]
    displaced = handicap_idx[::-1][:excess]
    out = list(legs)
    for i in displaced:
        # Final-1710 audit: preserve_count means quota/band slip.
        # Replacing a displaced leg with a higher-odds alternative
        # raised the combined product out of its band (100 odds
        # shipped 472.06 in [100,200); 1000 odds 5001.20 in
        # [1000,2000)). A band-preserving replacement never raises
        # the product: take the highest-odds alternative at or
        # below the displaced leg's odds (closest product, rank
        # order breaks ties); with none, keep the leg and label
        # the cap unmet rather than break the band definition.
        chosen = None
        if alts and preserve_count:
            displaced_odds = _num(out[i].get("odds"))
            fitting = [a for a in alts
                       if displaced_odds is not None
                       and (_num(a.get("odds")) or 0) <= displaced_odds]
            if fitting:
                chosen = max(
                    fitting,
                    key=lambda a: (_num(a.get("odds")) or 0,
                                   -alts.index(a)))
        elif alts:
            chosen = alts[0]
        if chosen is not None:
            alts.remove(chosen)
            out[i] = chosen
            record["replaced"] += 1
        elif preserve_count:
            record["cap_met"] = False
        else:
            out[i] = None
            record["dropped"] += 1
    out = [l for l in out if l is not None]
    # Dropping shrinks the denominator; re-check and drop further
    # lowest-ranked handicap legs until the share truly fits.
    while not preserve_count and out and \
            sum(1 for l in out if is_handicap(l)) > \
            max_handicap_legs(len(out), record["cap_frac"]):
        for i in range(len(out) - 1, -1, -1):
            if is_handicap(out[i]):
                del out[i]
                record["dropped"] += 1
                break
    record["legs_after"] = len(out)
    record["handicap_after"] = sum(1 for l in out if is_handicap(l))
    record["cap_met"] = record["handicap_after"] <= \
        max_handicap_legs(len(out), record["cap_frac"])
    return out, record


def cap_note(name, record):
    """One board-visible line for a slip's handicap cap outcome."""
    if record.get("disabled"):
        return None
    before = "%d/%d" % (record["handicap_before"], record["legs_before"])
    if not record.get("replaced") and not record.get("dropped"):
        if record.get("cap_met"):
            return ("doctrine handicap cap %.0f%%: %s handicap legs, "
                    "within cap" % (record["cap_frac"] * 100, before))
        return ("doctrine handicap cap %.0f%% UNMET: %s handicap legs, "
                "no story-aligned non-handicap alternative; kept and "
                "labelled" % (record["cap_frac"] * 100, before))
    return ("doctrine handicap cap %.0f%%: %s -> %d/%d handicap legs "
            "(%d replaced by story-aligned non-handicap alternatives, "
            "%d dropped; books short rather than over cap)"
            % (record["cap_frac"] * 100, before,
               record.get("handicap_after", 0),
               record.get("legs_after", record["legs_before"]),
               record.get("replaced", 0), record.get("dropped", 0)))
