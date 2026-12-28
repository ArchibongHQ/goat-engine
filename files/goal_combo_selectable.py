"""Goal-only combo selectable arm, lane 4396 candidate.

Purpose: turn priced shadow combo rows into selectable rows
only for proven goal-only And and Or shapes priced from a
joint basis, score grid or half tensor. Every other row is
refused by name in the same census, so offered equals
considered and nothing drops silently. Register stage move,
coverage move and selector wiring stay with the position 19
slot. This module selects nothing by itself and books
nothing. Product of marginals and Frechet interval rows
refuse: a claimed probability must be one joint number.
"""
from market_register import is_under_direction

__all__ = ["classify_shape", "selectable_rows"]

_JOINT_BASES = ("score_grid", "half_tensor")
_COUNT_WORDS = ("corner", "card", "shot", "foul", "offside",
                "booking")
_PLAYER_WORDS = ("player", "goalscorer", "to score &",
                 "pre-canned")


def classify_shape(market, outcome):
    """Return (shape, refusal) for one combo spelling.

    Inputs are the offered market name and outcome text.
    Output shape is goal_only_and, goal_only_or or None, with
    a named refusal for later sub-slices. Unknown spellings
    refuse rather than guess settlement semantics.
    """
    name = " ".join(str(market or "").split())
    low = name.lower()
    text = "%s %s" % (low, str(outcome or "").lower())
    if "smart combo" in low:
        return None, "smart_combo_later_slice"
    if any(word in text for word in _COUNT_WORDS):
        return None, "count_combo_later_slice"
    if any(word in low for word in _PLAYER_WORDS):
        return None, "player_combo_later_slice"
    if "penalty" in low or "overtime" in low or "shootout" in low:
        return None, "specials_later_slice"
    if " or " in low:
        return "goal_only_or", None
    if "&" in name or " and " in low:
        return "goal_only_and", None
    return None, "combo_shape_unproven"


def _banned_component(outcome):
    """True when an And part is Under or GG-No by spelling."""
    parts = [p.strip().lower() for p in
             str(outcome or "").replace("/", "&").split("&")]
    return any(p in ("no", "ng", "gg-no", "btts no") or
               p.startswith("under") for p in parts)


def selectable_rows(rows):
    """Return one census row per input row, selectable or refused.

    Input rows carry family, market, specifier, outcome, odds,
    prob and joint_basis. A row is selectable only when the
    family is combos, the shape is goal-only, the triple is
    complete, odds are valid, probability is priced inside
    the open interval, direction is lawful recomputed through
    is_under_direction, and the joint basis is proven. The
    proof bar rides as tracking label only. Failure behaviour
    is refusal by name, never an invented probability.
    """
    out = []
    for row in rows or []:
        item = dict(row or {})
        item["selectable"] = False
        item["refusal"] = None
        item["proof_bar"] = "combos"
        shape, refusal = classify_shape(item.get("market"),
                                        item.get("outcome"))
        item["shape"] = shape
        prob = item.get("prob")
        odds = item.get("odds")
        if not str(item.get("market") or "").strip() or \
                not str(item.get("outcome") or "").strip() or \
                item.get("specifier") is None:
            item["refusal"] = "exact_triple_incomplete"
        elif item.get("family") != "combos":
            item["refusal"] = "not_combos_family"
        elif refusal:
            item["refusal"] = refusal
        elif _banned_component(item.get("outcome")) or \
                is_under_direction(item.get("market"),
                                   item.get("outcome"), "combos"):
            item["refusal"] = "banned_direction"
        elif item.get("joint_basis") not in _JOINT_BASES:
            item["refusal"] = "joint_basis_unproven"
        elif not isinstance(prob, (int, float)) or \
                isinstance(prob, bool) or not 0 < prob < 1:
            item["refusal"] = "unpriced_or_invalid_probability"
        elif not isinstance(odds, (int, float)) or \
                isinstance(odds, bool) or odds <= 1:
            item["refusal"] = "invalid_odds"
        else:
            item["selectable"] = True
        out.append(item)
    return out
