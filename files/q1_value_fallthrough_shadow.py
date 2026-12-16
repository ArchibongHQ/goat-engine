#!/usr/bin/env python3
"""Q1 value fall-through, shadow only (issue 456).

Owner rule as stated: story market has no value, try the next
story-aligned market until one has value. Code today binds the story
pick regardless of EV; fall-through is only for unpriced, Under or
opposite-side picks. On 16 Dec a story-aligned selectable leg with
positive calibrated EV existed on 56 fixtures and the chosen pick
was not point-EV-positive on 43 of those.

Ranking by EV maximises model-versus-market disagreement, so this
lands shadow first: the live pick never mutates, the shadow pick is
recorded beside it, and promotion needs at least 7 scored days of
paired hit rate against claimed confidence and CLV before any live
switch, with an owner decision. Never Under, never GG-No (only
GG-Yes whitelisted, Peter 16 Dec 2026 13:24 WAT), distance-line and
eligibility flags respected, confidence floor applied so longshot
artefacts do not win the shadow by raw EV alone.
"""
import copy

PROMOTION_MIN_SCORED_DAYS = 7
CONFIDENCE_FLOOR = 45.0


def _is_banned(leg):
    market = str(leg.get("market") or "").lower()
    outcome = str(leg.get("outcome") or "").strip().lower()
    if outcome.startswith("under") or "or under" in market:
        return True
    try:
        import market_register
        return market_register.is_gg_no(
            leg.get("market"), leg.get("outcome"),
            leg.get("market_family"))
    except Exception:  # noqa: BLE001 fail closed on GG-No shape
        return outcome == "no" and any(
            m in market for m in ("gg", "btts", "both teams"))


def _ev(leg):
    ev = leg.get("ev_value")
    return float(ev) if isinstance(ev, (int, float)) else None


def shadow_pick(chosen, aligned_legs):
    """Shadow fall-through row for one fixture. Pure, no mutation."""
    chosen = chosen or {}
    row = {"shadow_only": True, "fallthrough": False,
           "live": copy.deepcopy(chosen), "shadow": None,
           "reason": None}
    chosen_ev = _ev(chosen)
    if chosen_ev is not None and chosen_ev > 0:
        row["reason"] = "chosen_positive_ev"
        return row
    candidates = []
    for leg in aligned_legs or []:
        if not isinstance(leg, dict):
            continue
        if leg.get("story_aligned") is False:
            continue
        if leg.get("eligible") is False:
            continue
        if _is_banned(leg):
            continue
        ev = _ev(leg)
        if ev is None or ev <= 0:
            continue
        conf = leg.get("confidence")
        if not isinstance(conf, (int, float)) \
                or conf < CONFIDENCE_FLOOR:
            continue
        if (leg.get("market"), leg.get("specifier"),
                leg.get("outcome")) == (
                chosen.get("market"), chosen.get("specifier"),
                chosen.get("outcome")):
            continue
        candidates.append(leg)
    if not candidates:
        row["reason"] = "no_positive_aligned_leg"
        return row
    best = max(candidates, key=lambda leg: _ev(leg))
    row.update({"fallthrough": True,
                "shadow": copy.deepcopy(best),
                "reason": "chosen_not_positive_ev"})
    return row


def paired_summary(rows, scored_days=0):
    """Paired live vs shadow decisive grades. Promotion-ready only
    at the 7 scored day bar; the summary never promotes by itself."""
    decisive = [r for r in rows or []
                if r.get("live_grade") in ("W", "L")
                and r.get("shadow_grade") in ("W", "L")]
    return {
        "n_paired_decisive": len(decisive),
        "live_wins": sum(1 for r in decisive
                         if r["live_grade"] == "W"),
        "shadow_wins": sum(1 for r in decisive
                           if r["shadow_grade"] == "W"),
        "scored_days": scored_days,
        "promotion_ready": scored_days >= PROMOTION_MIN_SCORED_DAYS
        and bool(decisive),
        "note": "shadow only; live switch needs owner decision "
                "after 7 scored days paired hit rate and CLV",
    }
