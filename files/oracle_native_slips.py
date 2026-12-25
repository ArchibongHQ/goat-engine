"""Plumbing that invokes imported Oracle slip builders verbatim.

Lane 212, 25 Dec 2026. Peter asked whether GOAT adopted Oracle slip
categories and populates them the way Oracle populates them. The
recorded answer was no: oracle_views.py mirrors the names over the
Arbiter pool by GOAT ranking, and oracle_native_plumbing.
run_native_pipeline has no production caller, so no board has ever
carried a native Oracle slip.

This module is the adoption seam, isolated until the board reflects
it. It imports the imported builders exactly as they sit in
oracle_imported/tools (hfpts_slips_stats, hfpts_slips_v6) and calls
them. It mirrors no population rule. Plumbing here does only what
plumbing may do:

- map Arbiter final verdicts into the chosen-leg shape the imported
  stats builders read, with provenance named on every leg. The
  mapped chance is the Arbiter final confidence, not the native
  stats story chance, because the native chosen population is not
  produced in the run folder today. That gap is named, never
  dressed as native stats evidence.
- enforce GOAT hard rules before any builder sees a leg: no Under,
  no both-teams-to-score No, Both Halves Under 1.5 Yes banned and
  No allowed, simulated fixtures out, Arbiter finals only.
- suppress an identical leg set under a second name, print
  repetition counts as a warning, and keep empty reasons verbatim
  from the imported builders.

GOAT surfaces beside the native layout stay GOAT surfaces: 3 odds
with the Free Trial code and Lottery Stats Best 40 are built by
slip_builder, because the native layout carries neither under
those names. Nothing here books, sends or ships a board.
"""
import math
import os
import sys

FILES_DIR = os.path.dirname(os.path.abspath(__file__))
ORACLE_ROOT = os.path.join(FILES_DIR, "oracle_imported")
if ORACLE_ROOT not in sys.path:
    sys.path.insert(0, ORACLE_ROOT)

from tools import hfpts_slips_stats as _stats  # noqa: E402
from tools import hfpts_slips_v6 as _v6  # noqa: E402
from tools.hfpts_stats_story import STORIES  # noqa: E402

# Display names as printed on the external Oracle board of
# 25 Dec 2026, beside the imported kind keys.
DISPLAY = {
    "STATS_BEST": "Stats Best 40",
    "STATS_BEST_TOP5": "Stats Best 40 (Top 5)",
    "STATS_BEST_TOP10": "Stats Best 40 (Top 10)",
    "STATS_GOALS": "Stats: Goals",
    "STATS_BTTS": "Both teams to score (BTTS)",
    "STATS_TEAM_GOALS": "Stats: Team goals",
    "STATS_RESULT_HANDICAP": "Stats: Result & handicap",
    "STATS_HALVES": "Stats: Halves",
    "STATS_CORRECT_SCORE": "Stats: Correct score",
    "STATS_CORNERS": "Stats: Corners",
    "STATS_CARDS": "Stats: Cards",
    "STATS_SHOTS": "Stats: Shots",
    "STATS_FOULS": "Stats: Fouls",
    "STATS_OFFSIDES": "Stats: Offsides",
    "STATS_PLAYER_SHOTS": "Stats: Player shots",
    "LADDER_OVER15": "Ladder: Over 1.5 goals",
    "LADDER_OVER25": "LADDER: Over 2.5 goals",
    "LADDER_WEH": "Ladder: Either team to win a half",
    "STATS_TOP20": "Top 20",
    "STATS_ODDS100": "100 odds target",
    "STATS_ODDS1000": "1,000 odds target",
    "MORNING_KO": "Morning kickoffs",
    "EVENING_KO": "Evening kickoffs",
    "NONSENIOR": "Women's, youth & reserve",
    "TOP39_PRICE_ONLY": "Top best 40 (price only)",
}
DISPLAY["LADDER_OVER25"] = "Ladder: Over 2.5 goals"

_FAMILY_TO_STORY = {
    "totals": "GOALS", "goals": "GOALS", "over_under": "GOALS",
    "goal_bounds": "GOALS",  # v6 THEMES GOALS_ONLY membership
    "btts": "BTTS", "both_teams_to_score": "BTTS",
    "team_goals": "TEAM_GOALS", "team_totals": "TEAM_GOALS",
    "double_chance": "RESULT_HANDICAP",
    "asian_handicap": "RESULT_HANDICAP",
    "handicap": "RESULT_HANDICAP", "1x2": "RESULT_HANDICAP",
    "result": "RESULT_HANDICAP", "draw_no_bet": "RESULT_HANDICAP",
    "clean_sheet": "RESULT_HANDICAP",
    "halves": "HALVES", "half": "HALVES",
    "correct_score": "CORRECT_SCORE", "multiscores": "CORRECT_SCORE", "corners": "CORNERS",
    "cards": "CARDS", "shots": "SHOTS",
    "shots_on_target": "SHOTS", "fouls": "FOULS",
    "offsides": "OFFSIDES", "player_shots": "PLAYER_SHOTS",
}


def _num(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def banned_direction(market, outcome, specifier=""):
    """GOAT hard rule, one named exception."""
    # Direction lives in the outcome, never the market name:
    # Over/Under is the market, Over 1.5 is the lawful direction.
    text = " ".join(str(x or "") for x in
                    (market, outcome, specifier)).lower()
    direction = " ".join(str(x or "") for x in
                         (outcome, specifier)).lower()
    if "both halves under 1.5" in text:
        return str(outcome or "").strip().lower().endswith("yes")
    if "under" in direction:
        return True
    if "both teams to score" in text and (
            text.rstrip().endswith("no") or " gg no" in text
            or "ng" in text.split()):
        return True
    return False


def chosen_from_arbiter_finals(verdicts):
    """Map Arbiter finals to the imported chosen-leg shape.

    Returns (chosen, excluded) where excluded names every final kept
    out and why. Chance provenance is stamped, never implied native.
    """
    chosen, excluded = [], []
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        name = "%s v %s" % (v.get("home"), v.get("away"))
        if not v.get("arbiter_final"):
            excluded.append({"fixture": name,
                             "reason": "not an Arbiter final"})
            continue
        book = v.get("bookAs") or {}
        market = book.get("market_name") or v.get("market")
        outcome = book.get("selection_desc") or v.get("outcome")
        specifier = book.get("specifier") or v.get("specifier") or ""
        if banned_direction(market, outcome, specifier):
            excluded.append({"fixture": name,
                             "reason": "banned direction %s %s, "
                                       "pivot owed upstream"
                                       % (market, outcome)})
            continue
        odds = _num(v.get("odds"))
        conf = _num(v.get("confidence_calibrated"))
        if conf is None:
            conf = _num(v.get("confidence"))
        if odds is None or odds <= 1.0 or conf is None:
            excluded.append({"fixture": name,
                             "reason": "unpriced or no confidence"})
            continue
        fam = str(v.get("family") or v.get("market_family")
                  or "").lower()
        if not fam:
            fam = str(market or "").lower().replace(" ", "_")
        story = _FAMILY_TO_STORY.get(fam)
        if story is None:
            excluded.append({"fixture": name,
                             "reason": "family %r has no story "
                                       "mapping, named not guessed"
                                       % fam})
            continue
        chance = min(0.99, max(0.01, conf / 100.0))
        push = _num(v.get("p_push")) or 0.0
        if push > 1.0:
            push = push / 100.0
        chosen.append({
            "eventId": str(v.get("eventId")),
            "key": "%s|%s|%s" % (market, specifier, outcome),
            "home": v.get("home"), "away": v.get("away"),
            "league": v.get("league"), "ko": v.get("kickoff_wat"),
            "odds": odds, "mid": str(v.get("market_id") or ""),
            "story": story, "p_stats": chance,
            "p_stats_win": chance, "p_stats_push": push,
            "p_fair": None, "delta_p": None,
            "data_tier": 0, "played_min": None,
            "senior": str(v.get("level") or "Senior") == "Senior",
            "thin": bool(v.get("thin_data")),
            "book_as": {"market_name": market,
                        "specifier": specifier,
                        "selection_desc": outcome},
            "chance_provenance": "arbiter_final_confidence_mapped, "
                                 "not native stats story chance",
        })
    return chosen, excluded


def _entry(kind, legs, reason, booked=True):
    combined = 1.0
    for leg in legs:
        combined *= float(leg["odds"])
    return {
        "category": kind,
        "name": DISPLAY.get(kind, kind),
        "legs": legs,
        "combined_odds": round(combined, 4) if legs else None,
        "empty_reason": reason or None,
        "booked_surface": bool(booked and legs),
        "population": "imported Oracle builder invoked verbatim",
    }


def build_native_categories(chosen, live_stories=None, cfg=None,
                            legs_all=None, nonsenior_chosen=None):
    """Invoke imported builders in board order. Returns entries.

    live_stories defaults to every story the imported engine knows;
    which stories are live for booking is a Peter ruling recorded in
    the lane 212 table, so callers pass the ruled set once it exists.
    cfg min_played defaults to 0 here only because mapped Arbiter
    finals carry no played counts; native chosen legs carry them
    and the imported default of five then applies unchanged.
    """
    cfg = dict(cfg or {})
    cfg.setdefault("min_played", 0)
    live = list(live_stories) if live_stories else list(STORIES)
    senior = [c for c in chosen if c.get("senior")]
    entries = []

    best, reason = _stats.build_best(senior, live, cfg=cfg)
    entries.append(_entry("STATS_BEST", best, reason))
    for kind, n in (("STATS_BEST_TOP5", 5), ("STATS_BEST_TOP10", 10)):
        rung = best[:n]
        entries.append(_entry(
            kind, rung,
            "" if rung else "Stats Best empty, rung empty with it"))
    for story in STORIES:
        legs, reason = _stats.build_story(senior, story, cfg=cfg)
        entries.append(_entry("STATS_" + story, legs, reason))
    for kind in _stats.GOALS_LADDER_KINDS:
        legs, reason = _stats.build_market_ladder(
            legs_all or senior, kind, cfg=cfg)
        entries.append(_entry(kind, legs, reason))
    pool = _stats.standing_pool(senior, cfg=cfg, live=live)
    legs, reason = _stats.build_top20(pool, cfg=cfg)
    entries.append(_entry("STATS_TOP20", legs, reason))
    for kind in ("STATS_ODDS100", "STATS_ODDS1000"):
        legs, reason = _stats.build_target_odds(pool, kind, cfg=cfg)
        entries.append(_entry(kind, legs, reason))
    kickoffs = sorted(c["ko"] for c in senior if c.get("ko"))
    median = kickoffs[len(kickoffs) // 2] if kickoffs else None
    for kind in ("MORNING_KO", "EVENING_KO"):
        legs, reason = _stats.build_ko(
            senior, kind, median, live, cfg=cfg)
        entries.append(_entry(kind, legs, reason))
    legs, reason = _stats.build_nonsenior(
        nonsenior_chosen or [], live, cfg=cfg)
    entries.append(_entry("NONSENIOR", legs, reason))
    price_legs = [dict(c, p_win=c["p_stats_win"],
                       p_hat=c["p_stats"], no_stats=False,
                       dog_or_draw=False)
                  for c in senior if not c.get("thin")]
    legs, reason = _v6.build_top_price_only(price_legs)
    entries.append(_entry("TOP39_PRICE_ONLY", legs, reason,
                          booked=False))

    # Identical leg set under two names is one product, never two.
    # Rungs and the unbooked benchmark are exempt by design.
    exempt = {"STATS_BEST_TOP5", "STATS_BEST_TOP10",
              "TOP39_PRICE_ONLY"}
    seen = {}
    for entry in entries:
        if not entry["legs"] or entry["category"] in exempt:
            continue
        identity = frozenset(
            (str(leg["eventId"]), leg.get("key"))
            for leg in entry["legs"])
        if identity in seen:
            entry["empty_reason"] = (
                "%d qualified leg(s) but 0 shipped: identical leg "
                "set to %s, not booked separately"
                % (len(entry["legs"]), seen[identity]))
            entry["legs"] = []
            entry["combined_odds"] = None
            entry["booked_surface"] = False
        else:
            seen[identity] = entry["category"]

    counts = {}
    for entry in entries:
        if entry["category"] in exempt:
            continue
        for leg in entry["legs"]:
            counts[str(leg["eventId"])] = \
                counts.get(str(leg["eventId"]), 0) + 1
    repeated = {e: n for e, n in counts.items() if n > 1}
    for entry in entries:
        entry["repetition_warning"] = (
            "%d fixture(s) repeat across native categories; "
            "repetition is printed, never hidden" % len(repeated)
            if repeated else None)
    return entries
