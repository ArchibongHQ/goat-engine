"""Final Arbiter slip set, live build.

Owner decision 23 Dec 2026 18:22 WAT, extended 28 Dec 2026:
twenty-six active categories, thirteen core and thirteen
optional including the five Best 40 categories. Six categories
are retired and must not build on a new board. Feeling Lucky
remains a separate WhatsApp-only special, not a board category.
Arbiter final picks are the booked pool for the existing
categories. The Best 40 engine pool categories are the owner
named exception, defined here with their pool and ranking named;
their builder landed in slice 3 and builds them from the
persisted engine legs, never from Arbiter finals. Booking
landed in slice 4: a Best 40 row with legs is bookable, an
empty row carries the reason named and no code. One name, one definition, one pool. Layout version is
part of every slip key. Live by owner order 20 Dec 2026.
"""
import json
import math
import os

import arbiter_card
import best40_builder

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "arbiter_config.json")

# key, display, group, max legs, target legs or odds target, status, pool tag
_DEFS = [
    ("single_pick", "Single Pick", "core", 1, 1, "trial", None),
    ("steady_2", "Double Pick", "core", 2, 2, "trial", None),
    ("banker_treble", "Banker Treble", "core", 3, 3, "booked", None),
    ("singles_basket", "Singles Basket", "core", 10, 10, "trial", "singles"),
    ("three_odds", "3 odds", "core", 5, 3.0, "booked", "over_1_5"),
    ("steady_5", "Steady 5", "core", 8, 5.0, "booked", None),
    ("bold_10", "Bold 10", "core", 12, 10.0, "booked", None),
    ("bold_20", "Bold 20", "core", 16, 20.0, "booked", None),
    ("long_50", "Long 50", "core", 20, 50.0, "booked", None),
    ("long_100", "Long 100+", "core", 30, 100.0, "booked", None),
    ("goal_rush", "Goal Rush", "core", 8, 8, "booked", "goals"),
    ("corners_10", "Corners Rush 10", "core", 10, 10, "booked", "corners"),
    ("lottery_ticket", "Lottery ticket", "core", 40, 40, "booked", "lottery"),
    ("three_odds_enhanced", "3.0 Odds Enhanced", "optional", 5, 3.0, "trial", "paired_scoring"),
    ("halves_10", "Halves 10", "optional", 10, 10, "booked", "halves"),
    ("clean_sheet", "Clean Sheet", "optional", 5, 5, "booked", "clean_sheet_yes"),
    ("value_picks", "Value Picks", "optional", 6, 6, "booked", "value"),
    ("ev_plus_six", "EV+ Six", "optional", 6, 6, "booked", "ev_plus"),
    ("nonsenior", "NONSENIOR", "optional", 40, 40, "booked", "nonsenior"),
    ("overnight", "Overnight", "optional", 40, 40, "early", "overnight"),
    ("xg_10", "xG 10", "optional", 10, 10, "booked", "xg"),
    # Best 40 five, Peter 28 Dec 2026. Status booked: built
    # by the slice 3 builder from engine legs and booked in
    # slice 4, never filled from Arbiter finals.
    ("oracle_best_40", "Oracle only Best 40", "optional", 40, 40, "booked", "best40"),
    ("goat_best_40", "GOAT only Best 40", "optional", 40, 40, "booked", "best40"),
    ("oracle_goat_best_40", "Oracle and GOAT Best 40", "optional", 40, 40, "booked", "best40"),
    ("agreement_best_40", "Oracle and GOAT Agreement 40", "optional", 40, 40, "booked", "best40"),
    ("arbiter_best_40", "Arbiter Best 40", "optional", 40, 40, "booked", "best40"),
    ("feeling_lucky", "Feeling Lucky", "special", 10, 10, "whatsapp_only", None),
]

# Best 40 pool and settled ranking per category, Peter
# 28 Dec 2026. Forty is a cap, never a quota, none padded.
BEST40_POOLS = {
    "oracle_best_40": ("oracle", "oracle_rank"),
    "goat_best_40": ("goat", "probability"),
    "oracle_goat_best_40": ("oracle_goat", "hybrid_oracle_goat"),
    "agreement_best_40": ("agreement", "weaker_probability"),
    "arbiter_best_40": ("arbiter_final", "probability"),
}

RETIRED_KEYS = frozenset([
    "strongest_5", "top_3_treble", "three_odds_slip",
    "top_10_singles", "best_value_5", "value_acca_10", "top_best_20",
    "forty_best", "goals", "match_result", "handicap_dnb", "btts",
    "halves", "team_goals", "corners", "cards_stats", "morning",
    "afternoon", "night", "high_odds_acca", "top_5",
    # Retired by Peter on 23 Dec 2026. Historical records remain
    # readable elsewhere; this builder must never revive them.
    "top_3_slip_score", "top_5_slip_score", "top_8_slip_score",
    "non_under_three", "verified_three", "plus_line_away_five",
    "double_pick", "short_5", "singles_basket_10",
])

# Presentation only. Never booked, never counted as slips.
PRESENTATION = ("no_bet_list", "top_20_board_list", "dashboard_pools")

# User builder is a feature over the Arbiter pool, not a category.
USER_BUILDER = {
    "pool": "arbiter_final_only",
    "max_legs": 50,
    "clean_floor_applies": False,
    "clean_floor_label_and_penalty": True,
    "exposure_cap_applies": False,
    "overlap_report_only": True,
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
            "gate_class": group,
            "max_legs": max_legs,
            "target": target,
            "status": status,
            "pool_tag": tag,
            "pool": BEST40_POOLS.get(key, ("arbiter_final_only", None))[0],
            "rank_method": BEST40_POOLS.get(key, (None, None))[1],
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
    # One fence, one home: arbiter_card.is_banned_leg, the same
    # classifier the card contract and producers enforce. A second
    # copy here missed Home To Score In Both Halves No on
    # 24 Dec 2026, so a banned final reached the slip pool.
    return arbiter_card.is_banned_leg(leg)


def _excluded_direction(leg):
    # Banned shapes use the shared classifier. Both Halves
    # Under 1.5 Yes is banned there. Both Halves Under 1.5 No
    # is allowed in general slips by owner ruling on
    # 24 Dec 2026, subject to the normal gates. It is never
    # a Tier 1 Over 1.5 leg for 3 odds.
    return _banned(leg)


def _eligible(leg, definition, cfg):
    if leg.get("source") != "arbiter_final":
        return False
    if _excluded_direction(leg):
        return False
    if leg.get("booking_identity_fault"):
        # A final whose booking identity could not bind exactly
        # fails closed by name at the producer and never reaches
        # a slip as a bookable leg.
        return False
    tag = definition["pool_tag"]
    if tag and tag not in (leg.get("tags") or []):
        return False
    # Peter discarded the clean floor as a fence on 24 Dec
    # 2026. Below the floor ranks lower through _ranked and
    # prints as a label. It never excludes a leg here. The
    # Lottery sanity fence lives in the slip builder and
    # booking gate, not in this pool definition.
    return True


def _clean_floor_penalty(pick, cfg=None):
    floor = -0.218
    if isinstance(cfg, dict):
        value = cfg.get("clean_floor_lower_bound_ev")
        if isinstance(value, (int, float)):
            floor = float(value)
    # Push-corrected lb_ev on its recorded basis, one
    # definition in leg_parity. Point EV never stands in:
    # a missing lower bound fails closed at 25 points.
    import leg_parity
    ev = leg_parity.push_corrected_lb_ev(pick)
    if ev is None:
        return 25.0
    return min(50.0, max(0.0, (floor - float(ev)) * 100.0))


def _stamp_clean_floor(leg, cfg=None):
    """Stamp the below-floor label fields on one shipped leg.

    Peter discarded the clean floor as a fence on 24 Dec 2026.
    A leg below minus 21.8 percent lower-bound EV, or with that
    value missing, ships with a ranking penalty and a printed
    label. The stamp is how every surface proves the label
    travelled with the leg, singles included."""
    penalty = _clean_floor_penalty(leg, cfg)
    leg["below_clean_floor"] = penalty > 0
    leg["clean_floor_penalty_pts"] = round(penalty, 4)
    import leg_parity
    leg_parity.stamp_signed_final_lottery_only(leg)
    return leg


def _below_floor_label(key, legs, display=None):
    # Lane 113: the label prints the reader display name the
    # slip face carries, never the internal category key.
    # The shared writer also counts a leg the parity
    # recomputation calls below floor although its stamp
    # missed it, so the label cannot vanish while the audit
    # expects one (25 December 2026).
    import leg_parity
    return leg_parity.lottery_label(key, legs,
                                    display_name=display)


def _ranked(picks, cfg=None):
    return sorted(
        picks,
        key=lambda p: (
            -(float(p.get("slip_score") or 0)
              - _clean_floor_penalty(p, cfg)),
            str(p["event_id"]), leg_identity(p)))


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


def build_slips(final_picks, cfg=None, engine_legs=None):
    """Build the final set from Arbiter final picks only.

    Three Odds allocates first, Lottery second, other core next
    and optional after core. Overlap and exposure counts print
    in the metrics and remove nothing. A leg below the former
    clean floor ships stamped, penalty-ranked and labelled with
    the words negative lb_ev on every category, singles
    included. Thin slips ship short and say so. Nothing is
    padded.
    """
    cfg = cfg or load_config()
    # Overlap and exposure counts are report only since Peter
    # discarded the overlap cap as a fence on 24 Dec 2026. The
    # old exposure cap value in config fences nothing.
    ranked = _ranked([p for p in final_picks
                      if p.get("source") == "arbiter_final"], cfg)
    exposure = {}
    slips = []
    def allocation_rank(definition):
        if definition["key"] == "three_odds":
            return (0, definition["max_legs"], definition["key"])
        if definition["key"] == "lottery_ticket":
            return (1, definition["max_legs"], definition["key"])
        group_rank = {"core": 2, "optional": 3, "special": 4}
        return (group_rank.get(definition["group"], 5),
                definition["max_legs"], definition["key"])

    overlap_exempt = {
        "three_odds_enhanced", "halves_10", "value_picks",
        "clean_sheet", "ev_plus_six", "xg_10", "nonsenior",
        "overnight", "lottery_ticket", "singles_basket",
        "feeling_lucky"}
    best40_rows = None
    if engine_legs is not None:
        # Admission judged before the take, lane 5996 child B,
        # with the same parity admission the booking gate
        # applies, so lawful removals refill in rank order.
        # The probe leg carries confidence and implied percent
        # exactly as the generic builder leg does.
        admit = None
        try:
            import leg_parity as _parity
        except Exception:  # noqa: BLE001 - gate module absent
            _parity = None
        if _parity is not None:
            def admit(category, leg):
                # The probe carries the whole proof, 30 Dec
                # 2026: exact identity, probability, odds and
                # source beside confidence and implied percent.
                # Admission reads the market name for the Draw
                # No Bet and Double Chance push rules and the
                # identity and source for signed final scope;
                # a probe without them refused lawful legs and
                # could not name missing proof.
                probe = {
                    "event_id": leg.get("event_id"),
                    "eventId": leg.get("event_id"),
                    "market": leg.get("market"),
                    "specifier": leg.get("specifier") or "",
                    "outcome": leg.get("outcome"),
                    "market_id": leg.get("market_id"),
                    "probability": leg.get("probability"),
                    "odds": leg.get("odds"),
                    "engine": leg.get("engine"),
                    "source": leg.get("source"),
                    "confidence": round(
                        float(leg["probability"]) * 100.0, 4)}
                if isinstance(leg.get("implied_prob"),
                              (int, float)):
                    probe["implied_prob"] = round(
                        float(leg["implied_prob"]) * 100.0, 4)
                # The probe must carry lower bound ev for the
                # 29 Dec 2026 clean floor; without it every
                # clean leg read missing and refused.
                for _key in ("lb_ev", "lower_bound_ev",
                             "lb_basis", "p_push", "p_push_pct",
                             "p_draw"):
                    if leg.get(_key) is not None:
                        probe[_key] = leg[_key]
                allowed = _parity.slip_admission_ok(
                    category, probe)
                reasons = [] if allowed else \
                    _parity.proof_admission_reasons(
                        category, probe)
                return allowed, reasons
        best40_rows = best40_builder.build_best40(
            engine_legs, final_picks, admit=admit)
    for definition in sorted(definitions(cfg), key=allocation_rank):
        if definition["pool_tag"] == "best40":
            # Best 40 builder slice 3, booking slice 4, Peter
            # 28 Dec 2026. Legs build from the persisted engine
            # pools with the settled ranking, refill and exact
            # agreement. A row with legs is bookable; an empty
            # row is not, and carries no code and no link. No engine legs
            # supplied records empty with the reason named,
            # never filled from Arbiter finals, never padded.
            # Optional class, so this never withholds.
            if best40_rows is None:
                row = {"legs": [], "qualified": 0, "census": {},
                       "notes": [],
                       "shortfall": "no engine legs supplied: "
                                    "Best 40 pool absent, empty "
                                    "with reason named"}
            else:
                row = best40_rows[definition["key"]]
            legs = [_stamp_clean_floor(dict(leg), cfg)
                    for leg in row["legs"]]
            for leg in legs:
                exposure[leg_identity(leg)] = exposure.get(
                    leg_identity(leg), 0) + 1
            slips.append({
                "key": definition["key"],
                "slip_key": definition["slip_key"],
                "display": definition["display"],
                "group": definition["group"],
                "status": definition["status"],
                "bookable": bool(legs),
                "leg_identity_set": sorted(
                    list(leg_identity(leg)) for leg in legs),
                "legs": legs,
                "qualified": row["qualified"],
                "census": row["census"],
                "notes": list(row["notes"]) + (
                    [row["shortfall"]] if row["shortfall"] else []),
                "empty_reason": row["shortfall"] if not legs else None,
                "ships_short": len(legs) < definition["max_legs"],
                "labelled_lottery": False,
                "trial": None,
                "metrics": slip_metrics(legs, exposure),
            })
            continue
        legs, seen_events = [], set()
        for pick in ranked:
            if len(legs) >= definition["max_legs"]:
                break
            if str(pick["event_id"]) in seen_events:
                continue
            if not _eligible(pick, definition, cfg):
                continue
            if definition["key"] in (
                    "three_odds", "three_odds_enhanced", "steady_5",
                    "bold_10", "bold_20", "long_50", "long_100") \
                    and legs:
                product = math.prod(float(l["odds"]) for l in legs)
                if product >= float(definition["target"]):
                    break
            legs.append(_stamp_clean_floor(dict(pick), cfg))
            seen_events.add(str(pick["event_id"]))
        for leg in legs:
            exposure[leg_identity(leg)] = exposure.get(
                leg_identity(leg), 0) + 1
        if definition["key"] in (
                "three_odds", "three_odds_enhanced", "steady_5",
                "bold_10", "bold_20", "long_50", "long_100"):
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
            "notes": ([label] if (label := _below_floor_label(
                definition["key"], legs,
                definition["display"])) else []),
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
