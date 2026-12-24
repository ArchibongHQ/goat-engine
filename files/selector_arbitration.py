"""Story arbitration extracted from story_selector.py.

Stage three of the selector extraction, built for the combined
reports DeepSeek recommendations owner lane. This module contains
only deterministic arbitration with no file, network, environment,
or engine state access. The selector re-exports these names so
existing callers keep the same behaviour while later stages move.
The arbitration here is the story arbitration inside the GOAT
selector. It is not the Arbiter, whose job is only to fact-check
and verify, then choose between the GOAT pick and the Oracle pick
whichever aligns best with the data, at whatever odds GOAT or
Oracle chose.
"""

ARBITRATION_LEAD = 0.10   # arbitrate: lead < 0.10 -> second story may lead


def arbitrate(story_score_map, best_delta_by_story):
    """ORACLE ``arbitrate`` (hfpts_stats_story.py:811-820): stories by
    score; on a close call (lead < 0.10) the second story goes first when
    its best line has the larger delta_p. Returns the ordered story list.
    """
    ranked = sorted(
        ((s, v["score"]) for s, v in story_score_map.items()
         if v.get("score") is not None),
        key=lambda kv: kv[1], reverse=True)
    if len(ranked) >= 2:
        lead = ranked[0][1] - ranked[1][1]
        if lead < ARBITRATION_LEAD:
            d0 = best_delta_by_story.get(ranked[0][0], 0.0)
            d1 = best_delta_by_story.get(ranked[1][0], 0.0)
            if d1 > d0:
                ranked[0], ranked[1] = ranked[1], ranked[0]
    return [s for s, _ in ranked]

# Slice 2 P0 (13 Dec 2026): story arbitration is SCORED, not first-hit.
# Every eligible story leg gets an arbitration score blending its
# combined score (0-100) with its story's strength x consistency
# (0-1); legs rank by that score across ALL stories. The old walk
# took the first gated market in arbitration order, so a weak first
# story beat a strong later one (register: chosen pick within 0.05pts
# of the best story-aligned edge on only 14/139 fixtures).
ARBITRATION_COMBINED_W = 0.75

ARBITRATION_STORY_W = 25.0

STORY_FAMILY = {
    "GOALS": "totals", "BTTS": "btts", "TEAM_GOALS": "team_totals",
    "CORNERS": "corners", "RESULT": "1x2", "DOUBLE_CHANCE": "double_chance",
    "HANDICAP": "ah", "HALVES": "halves", "RESULT_TOTALS": "result_and_totals",
    "RESULT_HANDICAP": "handicap_3way", "CLEAN_SHEET": "clean_sheet",
    "WIN_TO_NIL": "win_to_nil", "TO_QUALIFY": "to_qualify",
    "GOAL_BOUNDS": "goal_bounds", "CORRECT_SCORE": "correct_score",
    "DRAW_OR_BTTS": "draw_or_btts", "EXACT_GOALS": "exact_goals",
    "ODD_EVEN": "odd_even",
}

_MARKET_FAMILY_RULES = (
    ("corner", "corners"), ("both teams to score", "btts"),
    ("btts", "btts"), ("double chance", "double_chance"),
    ("draw no bet", "draw_no_bet"), ("asian handicap", "ah"),
    ("handicap", "handicap_3way"), ("1x2", "1x2"),
    ("match result", "1x2"), ("clean sheet", "clean_sheet"),
    ("win to nil", "win_to_nil"), ("to qualify", "to_qualify"),
    ("goal bounds", "goal_bounds"), ("correct score", "correct_score"),
    ("exact goals", "exact_goals"), ("multigoals", "exact_goals"),
    ("goal range", "exact_goals"), ("odd/even", "odd_even"),
    ("1st half", "halves"), ("2nd half", "halves"),
    ("half", "halves"), ("home o/u", "team_totals"),
    ("away o/u", "team_totals"), ("team over", "team_totals"),
    ("team total", "team_totals"), ("or over", "result_and_totals"),
    ("over/under", "totals"), ("total goals", "totals"),
    ("total", "totals"),
)

def family_of_market(market, story=None):
    """Market family for exact-by-family matching. Story wins when
    known (the selector knows what it priced); else name inference."""
    name = " ".join(str(market or "").strip().lower().split())
    # Excluded Goals rides the GOAL_BOUNDS story (A3) but is its own
    # register family; the market name wins over the story here so
    # goal_bounds and excluded_number_of_goals stay distinct.
    if "excluded" in name:
        return "excluded_number_of_goals"
    # Asian Total rides the GOALS story but is its own register
    # family; the market name wins over the story here too.
    if name == "asian total":
        return "asian_totals"
    if story and STORY_FAMILY.get(str(story).upper()):
        return STORY_FAMILY[str(story).upper()]
    if not name:
        return None
    # GG/NG is the book name for BTTS; exact names only, so GG
    # compounds (1X2 & GG/NG, GG/NG 2+, half GG/NG) never read as
    # plain BTTS. Draw Or GG/NG is its own family.
    if name in ("gg/ng", "btts", "both teams to score"):
        return "btts"
    if name == "draw or gg/ng":
        return "draw_or_btts"
    for needle, fam in _MARKET_FAMILY_RULES:
        if needle in name:
            return fam
    return name

def arbitration_score(leg, story_score_map, order_rank=None):
    """0.75 x combined + 25 x story score + arbitration-order bonus
    (12 - rank, floored at 0): the story order still breaks close
    calls (the old 5-point tie window), but a far stronger later
    story outscores a weak first hit. Missing story score is
    neutral 0.5, never zero (an unscored story is unknown, not bad)."""
    combined = ((leg or {}).get("score") or {}).get("combined")
    try:
        combined = float(combined)
    except (TypeError, ValueError):
        combined = 0.0
    entry = (story_score_map or {}).get((leg or {}).get("story")) or {}
    story_score = entry.get("score")
    try:
        story_score = float(story_score)
    except (TypeError, ValueError):
        story_score = 0.5
    bonus = 0.0
    if order_rank is not None:
        rank = order_rank.get((leg or {}).get("story"), 12)
        bonus = max(0.0, 12.0 - float(rank))
    return round(ARBITRATION_COMBINED_W * combined
                 + ARBITRATION_STORY_W * story_score + bonus, 4)

def rank_story_legs(legs, story_score_map, arbitration_order=None):
    """All legs ranked by arbitration score (desc); arbitration
    order, then combined, break exact ties. Never first-hit."""
    # Clean sheet / win-to-nil are new stories: they must not steal
    # order bonus from established stories by pushing them down the
    # rank ladder. They share the rank of the next established story.
    order_rank = {}
    _rank = 0
    for _s in arbitration_order or []:
        order_rank[_s] = _rank
        if _s not in ("CLEAN_SHEET", "WIN_TO_NIL"):
            _rank += 1
    # Live market ladder, approved by Peter on 21 December 2026.
    # Every fired story market is evaluated. A poor price is passed
    # over for the next strongly supported market at a fair price,
    # ranked by story percentile weighted by edge, instead of
    # discarding the fixture. Nothing here is shadowed.
    try:
        from oracle_methodology_joining import (
            ladder_score as _ladder_score,
            poor_price_reason as _poor_price_reason)
    except Exception:  # pragma: no cover - joining module is in tree
        _ladder_score = None
        _poor_price_reason = None
    for leg in legs or []:
        if _ladder_score is not None and isinstance(leg, dict):
            leg["ladder_score"] = _ladder_score(leg, story_score_map)
            leg["methodology_live"] = True
            leg["methodology_shadow"] = False
            reason = _poor_price_reason(leg)
            if reason:
                leg["swap_reason"] = reason
    def _key(leg):
        poor = 1 if (_poor_price_reason is not None
                     and _poor_price_reason(leg)) else 0
        ladder = leg.get("ladder_score") or 0.0
        # Poor price legs pass over with their named reason.
        # Among fairly priced legs the arbitration score and the
        # combined score decide together, so the combined score
        # corners discount is honoured, and the ladder adds a
        # bounded bonus of at most ten points. A
        # ladder score can never outrank a materially stronger
        # combined score on its own.
        combined = ((leg or {}).get("score") or {}).get("combined")
        try:
            combined = float(combined)
        except (TypeError, ValueError):
            combined = 0.0
        ranking = (arbitration_score(leg, story_score_map, order_rank)
                   + 0.2 * combined + min(16.0 * ladder, 10.0))
        leg["ladder_ranking_score"] = round(ranking, 4)
        return (poor, -ranking, -ladder,
                order_rank.get(leg.get("story"), 99),
                -(((leg.get("score") or {}).get("combined")) or 0.0))
    ranked = sorted(legs or [], key=_key)
    if ranked and _poor_price_reason is not None:
        chosen = ranked[0]
        for leg in ranked[1:]:
            if leg.get("swap_reason"):
                chosen.setdefault("market_ladder_swaps", []).append({
                    "passed_market": leg.get("market"),
                    "passed_outcome": leg.get("outcome"),
                    "passed_odds": leg.get("odds"),
                    "chosen_market": chosen.get("market"),
                    "chosen_outcome": chosen.get("outcome"),
                    "chosen_odds": chosen.get("odds"),
                    "reason": leg["swap_reason"],
                })
    return ranked
