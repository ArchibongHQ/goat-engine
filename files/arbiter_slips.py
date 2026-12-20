"""Final Arbiter slip set, live build.

Owner decision 19 Dec 2026 23:30 WAT: the recommended full set
with trials (slip batch 1A to 10A, Arbiter batch 1A to 5A).
Arbiter final picks are the only booked pool. Engine picks print
unbooked. One name, one definition, one pool. Layout version is
part of every slip key. Live by owner order 20 Dec 2026.
"""
import json
import math
import os

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "arbiter_config.json")

# key, display, group, max legs, target legs or odds target, status, pool tag
_DEFS = [
    ("single_pick", "Single Pick", "core", 1, 1, "trial", None),
    ("double_pick", "Double Pick", "core", 2, 2, "trial", None),
    ("banker_treble", "Banker Treble", "core", 3, 3, "booked", None),
    ("verified_three", "Verified Three", "core", 3, 3, "booked", "verified"),
    ("short_5", "Short 5", "core", 5, 5, "trial", None),
    ("singles_basket_10", "Singles Basket 10", "core", 10, 10, "trial", "singles"),
    ("three_odds", "3 odds", "odds_band", 5, 3.0, "booked", "over_1_5"),
    ("three_odds_enhanced", "3.0 Odds Enhanced", "odds_band", 5, 3.0, "trial", "paired_scoring"),
    ("steady_5", "Steady 5", "odds_band", 8, 5.0, "booked", None),
    ("bold_10", "Bold 10", "odds_band", 12, 10.0, "booked", None),
    ("bold_20", "Bold 20", "odds_band", 16, 20.0, "booked", None),
    ("long_50", "Long 50", "odds_band", 20, 50.0, "booked", None),
    ("long_100", "Long 100+", "odds_band", 30, 100.0, "booked", None),
    ("goal_rush", "Goal Rush", "strategy", 8, 8, "booked", "goals"),
    ("corners_10", "Corners 10", "strategy", 10, 10, "booked", "corners"),
    ("halves_10", "Halves 10", "strategy", 10, 10, "booked", "halves"),
    ("clean_sheet", "Clean Sheet", "strategy", 5, 5, "booked", "clean_sheet_yes"),
    ("plus_line_away_five", "Plus-Line Away Five", "strategy", 5, 5, "booked", "plus_line_away"),
    ("value_picks", "Value Picks", "strategy", 6, 6, "booked", "value"),
    ("ev_plus_six", "EV+ Six", "strategy", 6, 6, "booked", "ev_plus"),
    ("top_3_slip_score", "Top 3 by Slip Score", "step_up", 3, 3, "trial", None),
    ("top_8_slip_score", "Top 8 by Slip Score", "step_up", 8, 8, "trial", None),
    ("lottery_ticket", "Lottery ticket", "step_up", 40, 40, "booked", "lottery"),
    ("feeling_lucky", "Feeling Lucky", "special", 10, 10, "whatsapp_only", None),
    ("nonsenior", "NONSENIOR", "special", 40, 40, "booked", "nonsenior"),
    ("overnight", "Overnight", "special", 40, 40, "early", "overnight"),
    ("xg_10", "xG 10", "special", 10, 10, "booked", "xg"),
]

RETIRED_KEYS = frozenset([
    "steady_2", "strongest_5", "top_3_treble", "three_odds_slip",
    "top_10_singles", "best_value_5", "value_acca_10", "top_best_20",
    "forty_best", "goals", "match_result", "handicap_dnb", "btts",
    "halves", "team_goals", "corners", "cards_stats", "morning",
    "afternoon", "night", "high_odds_acca", "top_5", "non_under_three",
])

# Presentation only. Never booked, never counted as slips.
PRESENTATION = ("no_bet_list", "top_20_board_list", "dashboard_pools")

# User builder is a feature over the Arbiter pool, not a category.
USER_BUILDER = {
    "pool": "arbiter_final_only",
    "max_legs": 50,
    "clean_floor_applies": True,
    "exposure_cap_applies": True,
    "prints": ["joint_probability", "one_in_n", "implied_probability",
               "ev", "overlap_count"],
    "never": ["engine_pick_legs", "under", "gg_no", "padding"],
}


def load_config(path=None):
    with open(path or CONFIG_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def definitions(cfg=None):
    cfg = cfg or load_config()
    trial = cfg["trial"]
    out = []
    for key, display, group, max_legs, target, status, tag in _DEFS:
        out.append({
            "key": key,
            "slip_key": "%s:%s" % (cfg["layout_version"], key),
            "display": display,
            "group": group,
            "max_legs": max_legs,
            "target": target,
            "status": status,
            "pool_tag": tag,
            "pool": "arbiter_final_only",
            "trial": dict(trial) if status == "trial" else None,
        })
    validate_definitions(out)
    return out


def validate_definitions(defs):
    keys, displays = set(), set()
    for d in defs:
        if d["key"] in RETIRED_KEYS:
            raise ValueError("retired key revived: %s" % d["key"])
        if d["key"] in keys or d["display"].lower() in displays:
            raise ValueError("one name one definition broken: %s" % d["key"])
        if d["key"] in PRESENTATION:
            raise ValueError("presentation item booked as slip: %s" % d["key"])
        keys.add(d["key"])
        displays.add(d["display"].lower())
    return True


def leg_identity(leg):
    return (str(leg["event_id"]), leg["market"],
            leg.get("specifier") or "", leg["outcome"])


def _banned(leg):
    outcome = str(leg["outcome"]).strip().lower()
    market = str(leg["market"]).strip().lower()
    return (outcome == "under" or outcome.startswith("under ")
            or outcome in ("gg no", "gg-no")
            or (market in ("gg", "btts") and outcome == "no"))


def _eligible(leg, definition, cfg):
    if leg.get("source") != "arbiter_final":
        return False
    if _banned(leg):
        return False
    tag = definition["pool_tag"]
    if tag and tag not in (leg.get("tags") or []):
        return False
    if definition["key"] != "lottery_ticket":
        ev = leg.get("lower_bound_ev")
        if ev is None or ev < cfg["clean_floor_lower_bound_ev"]:
            return False
    return True


def _ranked(picks):
    # Rank by slip score adjusted for lower-bound value. Slip score
    # alone rewarded near-certain short legs on 20 Dec 2026, so
    # every booked slip leg was below 1.50. The adjustment is the
    # approved Slip Score edge term in spirit: value moves rank,
    # odds alone never does, and no odds floor is introduced.
    def rank_score(pick):
        score = float(pick.get("slip_score") or 0)
        ev = pick.get("lower_bound_ev")
        if isinstance(ev, (int, float)):
            score += 50.0 * max(-0.218, min(0.20, float(ev)))
        return score
    return sorted(picks, key=lambda p: (-rank_score(p),
                                        str(p["event_id"]),
                                        leg_identity(p)))


def slip_metrics(legs, exposure):
    joint = math.prod(float(l["probability"]) for l in legs) if legs else 0.0
    combined = math.prod(float(l["odds"]) for l in legs) if legs else 0.0
    return {
        "joint_probability": joint,
        "one_in_n": (1.0 / joint) if joint > 0 else None,
        "combined_odds": combined,
        "implied_probability": (1.0 / combined) if combined > 0 else None,
        "ev": (joint * combined - 1.0) if legs else None,
        "overlap_count": max((exposure.get(leg_identity(l), 0)
                              for l in legs), default=0),
    }


def build_slips(final_picks, cfg=None):
    """Build the final set from Arbiter final picks only.

    Smallest slips keep legs first under the exposure cap. Thin
    slips ship short and say so. Nothing is padded.
    """
    cfg = cfg or load_config()
    cap = int(cfg["exposure_cap_codes_per_leg"])
    ranked = _ranked([p for p in final_picks
                      if p.get("source") == "arbiter_final"])
    exposure = {}
    slips = []
    for definition in sorted(definitions(cfg),
                             key=lambda d: (d["max_legs"], d["key"])):
        legs, seen_events = [], set()
        for pick in ranked:
            if len(legs) >= definition["max_legs"]:
                break
            if str(pick["event_id"]) in seen_events:
                continue
            if not _eligible(pick, definition, cfg):
                continue
            if exposure.get(leg_identity(pick), 0) >= cap:
                continue
            if definition["group"] == "odds_band" and legs:
                product = math.prod(float(l["odds"]) for l in legs)
                if product >= float(definition["target"]):
                    break
            legs.append(pick)
            seen_events.add(str(pick["event_id"]))
        for leg in legs:
            exposure[leg_identity(leg)] = exposure.get(leg_identity(leg), 0) + 1
        if definition["group"] == "odds_band":
            product = math.prod(float(l["odds"]) for l in legs) if legs else 0.0
            ships_short = product < float(definition["target"])
        else:
            ships_short = len(legs) < int(definition["target"])
        slips.append({
            "key": definition["key"],
            "slip_key": definition["slip_key"],
            "display": definition["display"],
            "group": definition["group"],
            "status": definition["status"],
            "bookable": definition["status"] in ("booked", "trial"),
            "legs": legs,
            "ships_short": ships_short,
            "labelled_lottery": definition["key"] == "lottery_ticket",
            "trial": definition["trial"],
            "metrics": slip_metrics(legs, exposure),
        })
    order = {d["key"]: i for i, d in enumerate(definitions(cfg))}
    return sorted(slips, key=lambda s: order[s["key"]])


def print_engine_picks(engine_picks):
    """Engine picks print for autonomy. They are never booked."""
    return [{"source": p.get("source"), "event_id": p["event_id"],
             "market": p["market"], "outcome": p["outcome"],
             "odds": p["odds"], "booked": False,
             "label": "engine pick, printed only"} for p in engine_picks]


def split_for_booking(legs, cfg=None):
    cfg = cfg or load_config()
    size = int(cfg["max_legs_per_code"])
    return [legs[i:i + size] for i in range(0, len(legs), size)]


def trial_verdict(record, cfg=None):
    """Kill and keep lines for trial slips, from config."""
    cfg = cfg or load_config()
    t = cfg["trial"]
    reasons = []
    if record.get("integrity_fault"):
        reasons.append("integrity_kill_immediate")
    if record.get("duplicate_match_days", 0) >= t["duplicate_match_days_kill"]:
        reasons.append("duplicate_kill")
    if (record.get("singles_equivalent_profit_units", 0)
            < t["kill_singles_equivalent_profit_units"]):
        reasons.append("performance_kill")
    if (record.get("scored_days", 0) >= t["scored_days"]
            and record.get("full_days", 0) < t["min_full_days_of_14"]):
        reasons.append("availability_kill")
    if reasons:
        return {"verdict": "killed", "reasons": reasons}
    if record.get("scored_days", 0) >= t["scored_days"]:
        return {"verdict": "kept_on_probation", "reasons": []}
    return {"verdict": "on_trial", "reasons": []}
