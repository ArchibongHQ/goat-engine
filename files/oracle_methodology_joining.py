"""Live GOAT joining plumbing around copied Oracle methodology.

Peter approved this plan on 21 December 2026 and ordered that
everything goes live and nothing is shadowed. Copied Oracle code
stays byte identical in the vendored tree. This module is new GOAT
side joining work only. It never rewrites copied logic, never lets
the Arbiter meddle, and never ships an Under or GG-No leg.

The market ladder evaluates every fired story market for one
fixture. A poor price is passed over and the ladder moves to the
next strongly supported market at a fair price, ranked by story
percentile weighted by edge, instead of discarding the fixture.
No bet is read only when no story supported market clears the
value floor. Every swap records its reason.
"""
import math
from collections import defaultdict

# Clean slip lower bound expected value floor approved by Peter.
# Below minus twenty one point eight percent a leg is Lottery only,
# so the ladder treats it as a poor price for a clean selection.
VALUE_FLOOR_EV = -0.218
# Named live decision weight for the copied story methodology vote.
# Twelve parts in a hundred of the distance toward the story leg
# chance may move the GOAT chance, beside the other decision inputs.
STORY_METHODOLOGY_WEIGHT = 0.12
LEAGUE_CORNER_RATE = 10.0


def _num(value):
    return float(value) if isinstance(value, (int, float)) else None


def is_banned_leg(leg):
    """True for Under and GG-No claims, which never ship."""
    market = str((leg or {}).get("market") or "").lower()
    outcome = str((leg or {}).get("outcome") or "").lower()
    direction = str((leg or {}).get("direction") or "").lower()
    if direction == "under" or outcome.startswith("under"):
        return True
    if "under" in market and outcome.startswith("under"):
        return True
    if ("btts" in market or "gg/ng" in market or "both teams" in market) \
            and outcome in ("no", "ng"):
        return True
    return False


def leg_edge(leg):
    """Edge in probability points as a fraction, or None."""
    for key in ("delta_p", "edge"):
        value = _num((leg or {}).get(key))
        if value is not None:
            return value / 100.0 if abs(value) > 1.5 else value
    value = _num((leg or {}).get("value_edge"))
    if value is not None:
        return value / 100.0
    p_stats = _num((leg or {}).get("p_stats"))
    p_fair = _num((leg or {}).get("p_fair"))
    if p_stats is not None and p_fair is not None:
        return p_stats - p_fair
    return None


def leg_ev(leg):
    value = _num((leg or {}).get("ev"))
    if value is not None:
        return value / 100.0 if abs(value) > 1.5 else value
    odds = _num((leg or {}).get("odds"))
    p_win = _num((leg or {}).get("p_win"))
    if p_win is None:
        p_win = _num((leg or {}).get("p_stats"))
    if odds is not None and p_win is not None:
        return odds * p_win - 1.0
    return None


def story_percentile(leg, story_scores=None):
    """Story strength on a zero to one scale for one leg."""
    for key in ("story_percentile", "percentile"):
        value = _num((leg or {}).get(key))
        if value is not None:
            return max(0.0, min(1.0, value / 100.0 if value > 1.5 else value))
    entry = (story_scores or {}).get((leg or {}).get("story")) or {}
    for key in ("percentile", "score", "strength"):
        value = _num(entry.get(key))
        if value is not None:
            return max(0.0, min(1.0, value / 100.0 if value > 1.5 else value))
    return 0.5


def tier_discount(data_100):
    """Confidence discount for thinner data.

    Data tier no longer outranks story strength as a hard sort key.
    Complete data keeps full confidence, thinner data discounts the
    claimed confidence in proportion to the data score.
    """
    value = _num(data_100)
    if value is None:
        return 0.85
    return max(0.70, min(1.0, 0.70 + 0.30 * (value / 100.0)))


def discounted_confidence(confidence, data_100):
    value = _num(confidence)
    if value is None:
        return None
    return round(value * tier_discount(data_100), 4)


def corners_required_margin(line):
    """Required cushion in corners, widening as the line rises."""
    value = _num(line)
    if value is None:
        return 1.0
    if value <= 8.5:
        return 1.0
    if value <= 9.5:
        return 1.5
    return 2.0


def shrunk_corner_average(weaker_side_average, sample_size,
                          league_rate=LEAGUE_CORNER_RATE):
    """Shrink the weaker side average toward the league corner rate."""
    average = _num(weaker_side_average)
    if average is None:
        return None
    n = _num(sample_size) or 5.0
    weight = n / (n + 10.0)
    return weight * average + (1.0 - weight) * league_rate


def corners_line_clears(leg):
    """True when a corners leg clears the widened live margin.

    Legs without corner average evidence are not blocked here,
    because missing evidence is named elsewhere and never invented.
    """
    market = str((leg or {}).get("market") or "").lower()
    if "corner" not in market and (leg or {}).get("story") != "CORNERS":
        return True
    average = _num((leg or {}).get("weaker_side_corner_average"))
    if average is None:
        average = _num((leg or {}).get("corner_average"))
    line = _num((leg or {}).get("line"))
    if average is None or line is None:
        return True
    shrunk = shrunk_corner_average(
        average, (leg or {}).get("corner_sample_size"))
    return (shrunk - line) >= corners_required_margin(line)


def ladder_score(leg, story_scores=None, data_100=None):
    """Story percentile weighted by edge, with tier discount.

    A fairly priced slightly weaker story beats the strongest story
    at a poor price, because edge multiplies the percentile.
    """
    percentile = story_percentile(leg, story_scores)
    edge = leg_edge(leg)
    edge_factor = 1.0 + max(-0.9, min(0.9, (edge or 0.0) * 4.0))
    return round(percentile * edge_factor * tier_discount(data_100), 6)


def poor_price_reason(leg):
    """Named reason a leg price is poor, or None when it clears."""
    if is_banned_leg(leg):
        return "banned direction pivots or reads No bet, never ships"
    if not corners_line_clears(leg):
        return "corners line does not clear the widened live margin"
    ev = leg_ev(leg)
    if ev is not None and ev < VALUE_FLOOR_EV:
        return ("lower bound expected value below the clean floor "
                "Peter approved")
    edge = leg_edge(leg)
    if edge is not None and edge < -0.12:
        return "edge too negative against the fair price"
    return None


def market_ladder(legs, story_scores=None, data_100=None):
    """Rank every fired story market for one fixture, live.

    Returns a record with the chosen leg, the ranked legs, every
    passed over leg with its swap reason, and a No bet reason only
    when no story supported market clears the value floor. The
    fixture is never discarded because its strongest story carried
    a poor price.
    """
    ranked, passed = [], []
    for leg in legs or []:
        if not isinstance(leg, dict):
            continue
        entry = dict(leg)
        entry["ladder_score"] = ladder_score(entry, story_scores, data_100)
        entry["story_percentile"] = story_percentile(entry, story_scores)
        entry["methodology_weight"] = STORY_METHODOLOGY_WEIGHT
        entry["live"] = True
        entry["shadow"] = False
        reason = poor_price_reason(entry)
        if reason:
            entry["swap_reason"] = reason
            passed.append(entry)
        else:
            ranked.append(entry)
    ranked.sort(key=lambda item: -item["ladder_score"])
    passed.sort(key=lambda item: -item["ladder_score"])
    chosen = ranked[0] if ranked else None
    swaps = []
    if chosen is not None:
        for entry in passed:
            swaps.append({
                    "passed_market": entry.get("market"),
                    "passed_outcome": entry.get("outcome"),
                    "passed_odds": entry.get("odds"),
                    "chosen_market": chosen.get("market"),
                    "chosen_outcome": chosen.get("outcome"),
                    "chosen_odds": chosen.get("odds"),
                    "reason": entry["swap_reason"],
                })
    return {
        "chosen": chosen,
        "ranked": ranked,
        "passed_over": passed,
        "swaps": swaps,
        "no_bet": chosen is None,
        "no_bet_reason": ("no story supported market cleared the "
                          "value floor" if chosen is None else None),
        "live": True,
        "shadow": False,
    }


def apply_methodology_vote(goat_chance, leg, story_scores=None):
    """Move a GOAT chance toward the copied story leg chance.

    The named weight means the vote can actually change a decision.
    A missing leg chance changes nothing and invents no price.
    """
    base = _num(goat_chance)
    if base is None:
        return goat_chance
    target = _num((leg or {}).get("p_stats"))
    if target is None:
        target = _num((leg or {}).get("final_p"))
    if target is None or poor_price_reason(leg or {}):
        return base
    weight = STORY_METHODOLOGY_WEIGHT * story_percentile(leg, story_scores)
    return round(base + weight * (target - base), 6)


def ranking_orders(legs, story_scores=None):
    """Both ranking orders, live, for daily scoring.

    Tier first is the copied order. Strength first is the GOAT live
    order with data tier as a confidence discount. Both are scored
    daily and neither rests in shadow.
    """
    items = [dict(leg) for leg in legs or [] if isinstance(leg, dict)]
    for item in items:
        item["ladder_score"] = ladder_score(
            item, story_scores, item.get("data_100"))
    tier_first = sorted(
        items, key=lambda item: (-(_num(item.get("data_100")) or 0.0),
                                 -item["ladder_score"]))
    strength_first = sorted(items, key=lambda item: -item["ladder_score"])
    return {"tier_first": tier_first, "strength_first": strength_first,
            "live": True, "shadow": False}


def daily_scoring_splits(rows):
    """Score settled rows by family, odds band, side, tier, pivot.

    Each row carries result as win or loss, odds, confidence as a
    fraction, family, side, data tier, pivot origin, and corners
    line where relevant. Hit rate against claimed confidence and
    flat return are reported per split so value is proven or cut.
    """
    def band(odds):
        value = _num(odds) or 0.0
        if value < 1.30:
            return "shortest"
        if value < 1.60:
            return "one point three zero to one point five nine"
        if value < 2.00:
            return "one point six zero to one point nine nine"
        return "two point zero zero and above"

    groups = defaultdict(list)
    for row in rows or []:
        if row.get("result") not in ("win", "loss"):
            continue
        groups[("family", str(row.get("family")))].append(row)
        groups[("odds_band", band(row.get("odds")))].append(row)
        groups[("side", str(row.get("side")))].append(row)
        groups[("data_tier", str(row.get("data_tier")))].append(row)
        groups[("pivot_origin", str(row.get("pivot_origin")))].append(row)
        if row.get("corners_line") is not None:
            groups[("corners_line", str(row.get("corners_line")))].append(row)
        groups[("ranking_order", str(row.get("ranking_order")))].append(row)
    out = {}
    for key, items in sorted(groups.items()):
        wins = sum(1 for item in items if item["result"] == "win")
        claimed = [_num(item.get("confidence")) for item in items]
        claimed = [value for value in claimed if value is not None]
        flat = sum((_num(item.get("odds")) or 1.0) - 1.0
                   if item["result"] == "win" else -1.0 for item in items)
        brier = None
        if claimed and len(claimed) == len(items):
            brier = round(sum(
                (value - (1.0 if item["result"] == "win" else 0.0)) ** 2
                for value, item in zip(claimed, items)) / len(items), 6)
        out["%s:%s" % key] = {
            "legs": len(items), "wins": wins,
            "hit_rate": round(wins / len(items), 6),
            "claimed_confidence": (round(sum(claimed) / len(claimed), 6)
                                   if claimed else None),
            "brier": brier,
            "flat_return": round(flat / len(items), 6),
        }
    return out
