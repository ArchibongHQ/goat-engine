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
from tools.hfpts_stats_story import (  # noqa: E402
    DEFAULT_BAND, DEFAULT_STATS, STORIES, in_band)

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
    "LADDER_OVER25": "Ladder: Over 2.5 goals",
    "LADDER_WEH": "Ladder: Either team to win a half",
    "STATS_TOP20": "Top 20",
    "STATS_ODDS100": "100 odds target",
    "STATS_ODDS1000": "1,000 odds target",
    "MORNING_KO": "Morning kickoffs",
    "EVENING_KO": "Evening kickoffs",
    "NONSENIOR": "Women's, youth & reserve",
    "TOP39_PRICE_ONLY": "Top best 40 (price only)",
}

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



def _norm(value):
    return " ".join(str(value or "").strip().lower()
                    .replace("_", " ").replace("-", " ")
                    .replace("/", " ").split())


def banned_direction(market, outcome, specifier=""):
    """GOAT hard rules judged on market, outcome and specifier.

    The one named exception is scoped first: Both Halves Under
    1.5 No is lawful, Yes is banned. Every other Under direction,
    both-teams-to-score No in any spelling, exact zero goals,
    Correct Score 0:0 and Win Either Half No are banned. The
    market name alone never bans a lawful Over direction.
    """
    market_n = _norm(market)
    outcome_n = _norm(outcome)
    spec_n = _norm(specifier)
    text = " ".join(x for x in (market_n, outcome_n, spec_n) if x)
    if "both halves under 1.5" in text:
        return outcome_n == "yes" or outcome_n.endswith(" yes")
    tokens = set(text.replace(":", " ").replace("/", " ").split())
    outcome_tokens = set(
        outcome_n.replace(":", " ").replace("/", " ").split())
    if "under" in outcome_tokens or "under" in spec_n.split():
        return True
    btts_market = (
        "both teams to score" in market_n or "gg ng" in market_n
        or market_n in ("gg", "ng", "btts"))
    if btts_market and outcome_n in ("no", "ng", "gg no", "btts no"):
        return True
    if outcome_n in ("no goal", "no goals", "0 goals", "zero goals"):
        return True
    if "correct score" in market_n and outcome_n in (
            "0 0", "0:0", "nil nil"):
        return True
    if ("win either half" in market_n
            or "either half" in market_n) and (
            outcome_n == "no" or outcome_n.endswith(" no")):
        return True
    return False


def _confidence_fraction(v):
    """(fraction, problem). Units are never guessed.

    GOAT verdict confidence is percent. A value at or below one
    is accepted only when the record names fraction units, and
    a percent value must sit above one and at or below 100.
    """
    raw = _num(v.get("confidence_calibrated"))
    if raw is None:
        raw = _num(v.get("confidence"))
    if raw is None:
        return None, "unpriced or no confidence"
    unit = _norm(v.get("confidence_unit") or v.get("confidence_units"))
    if unit in ("fraction", "probability", "proportion"):
        if 0.0 < raw <= 1.0:
            return raw, None
        return None, "confidence units fraction but value %r" % raw
    if unit in ("percent", "percentage", "%"):
        if 1.0 < raw <= 100.0:
            return raw / 100.0, None
        return None, "confidence units percent but value %r" % raw
    if unit:
        return None, "confidence units %r are not recognised" % unit
    if 1.0 < raw <= 100.0:
        return raw / 100.0, None
    return None, ("confidence units unproven for value %r; percent "
                  "records carry values above 1, fraction records "
                  "must name confidence_unit fraction" % raw)


def chosen_from_arbiter_finals(verdicts):
    """Map Arbiter finals to the imported chosen-leg shape.

    Returns (chosen, excluded) where excluded names every final
    kept out and why. Chance, data tier and story strength
    provenance are stamped, never implied native. Unknown data
    tier ranks worst, never best. Missing played counts stay
    missing, so the imported min-played rule can refuse them.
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
        event_id = v.get("eventId") or v.get("event_id")
        if not str(event_id or "").strip():
            excluded.append({
                "fixture": name,
                "reason": "missing eventId; fixture identity is "
                          "unproven and never collapsed to None"})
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
        chance, problem = _confidence_fraction(v)
        if odds is None or odds <= 1.0 or chance is None:
            excluded.append({"fixture": name,
                             "reason": problem if odds is not None
                             and odds > 1.0 else
                             "unpriced or no confidence"})
            continue
        fam = str(v.get("family") or v.get("market_family")
                  or "").lower()
        if not fam:
            fam = str(market or "").lower().replace(" ", "_")
        level = str(v.get("level") or "").strip()
        if not level:
            excluded.append({
                "fixture": name,
                "reason": "level unproven; seniority is never "
                          "assumed for the native pool"})
            continue
        story = _FAMILY_TO_STORY.get(fam)
        if story is None:
            excluded.append({"fixture": name,
                             "reason": "family %r has no story "
                                       "mapping, named not guessed"
                                       % fam})
            continue
        chance = min(0.99, max(0.01, chance))
        push = _num(v.get("p_push")) or 0.0
        if push > 1.0:
            push = push / 100.0
        tier_raw = v.get("data_tier")
        if isinstance(tier_raw, bool) or tier_raw not in (0, 1, 2):
            tier, tier_why = 2, (
                "unknown data tier ranked worst (2), never best")
        else:
            tier, tier_why = int(tier_raw), "recorded data tier"
        strength = _num(v.get("story_strength"))
        played = v.get("played_min")
        if played is None:
            played = v.get("min_played")
        played = int(played) if isinstance(played, (int, float)) \
            and not isinstance(played, bool) else None
        chosen.append({
            "eventId": str(event_id),
            "fixture": name,
            "key": "%s|%s|%s" % (market, specifier, outcome),
            "home": v.get("home"), "away": v.get("away"),
            "league": v.get("league"), "ko": v.get("kickoff_wat"),
            "odds": odds, "mid": str(v.get("market_id") or ""),
            "story": story, "p_stats": chance,
            "p_stats_win": chance, "p_stats_push": push,
            "p_fair": None, "delta_p": None,
            "data_tier": tier, "data_tier_provenance": tier_why,
            "story_strength": strength,
            "story_strength_provenance": (
                "recorded" if strength is not None else
                "absent; ranking falls back to mapped chance, "
                "never invented story strength"),
            "played_min": played,
            "senior": level == "Senior",
            "thin": bool(v.get("thin_data")),
            "book_as": {"market_name": market,
                        "specifier": specifier,
                        "selection_desc": outcome},
            "chance_provenance": "arbiter_final_confidence_mapped, "
                                 "not native stats story chance",
        })
    return chosen, excluded


def _entry(kind, legs, reason, booked=True, population=None):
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
        "population": population or
        "imported Oracle builder invoked verbatim",
        "repetition_warning": None,
    }


def _pool_exclusions(senior, cfg, band):
    """Named senior finals the imported guards keep out."""
    out = []
    need = cfg.get("min_played")
    need = DEFAULT_STATS["min_played"] if need is None else int(need)
    for c in senior:
        reasons = []
        if c.get("thin"):
            reasons.append("thin data")
        if not in_band(c, band):
            reasons.append("odds %s outside imported band %s to %s"
                           % (c.get("odds"), band.get("leg_odds_min"),
                              band.get("leg_odds_max")))
        played = c.get("played_min")
        if need > 0 and (played is None or played < need):
            reasons.append(
                "played_min %s below imported min_played %d"
                % ("unknown" if played is None else played, need))
        if reasons:
            out.append("%s: %s" % (
                c.get("fixture") or c.get("eventId"),
                "; ".join(reasons)))
    return out


def build_native_categories(chosen, live_stories=None, cfg=None,
                            legs_all=None, nonsenior_chosen=None,
                            ruling=None):
    """Invoke imported builders in board order. Returns entries.

    Defaults fail closed and never pre-empt Peter rulings.
    Without a recorded ruling input, live stories are the
    imported empty set, story categories print unbooked,
    nonsenior finals are named excluded, and no native entry is
    a booked surface. A ruling is a dict naming live_stories,
    nonsenior_booked and its source. Explicit live_stories is
    treated as that recorded ruling input for compatibility.
    Band and min-played come from imported configuration unless
    cfg names a mapping decision. Thin finals never enter the
    senior pool and are named in pool_exclusions.
    """
    ruling = dict(ruling or {})
    if live_stories is not None and "live_stories" not in ruling:
        ruling["live_stories"] = list(live_stories)
        ruling.setdefault("source", "explicit live_stories input")
    live = [s for s in (ruling.get("live_stories") or [])
            if s in STORIES]
    nonsenior_booked = ruling.get("nonsenior_booked") is True
    cfg = dict(cfg or {})
    # Explicit caller overrides are stamped on every entry,
    # never silent: a reader can always tell imported defaults
    # from a caller-named ruling or mapping decision.
    cfg_override_keys = sorted(cfg)
    ruling_source = ruling.get("source")
    cfg.setdefault("min_played", DEFAULT_STATS["min_played"])
    band = dict(DEFAULT_BAND, **(cfg.pop("band", None) or {}))
    chosen = list(chosen or [])
    senior_all = [c for c in chosen if c.get("senior")]
    senior = [c for c in senior_all if not c.get("thin")]
    if nonsenior_chosen is None:
        nonsenior_all = [c for c in chosen if not c.get("senior")]
    else:
        nonsenior_all = list(nonsenior_chosen)
    nonsenior = [c for c in nonsenior_all if not c.get("thin")]
    exclusions = _pool_exclusions(senior_all, cfg, band)
    entries = []

    best, reason = _stats.build_best(
        senior, live, cfg=cfg, band=band)
    best_entry = _entry("STATS_BEST", best, reason,
                        booked=bool(live))
    best_entry["pool_exclusions"] = exclusions
    entries.append(best_entry)
    best_identity = frozenset(
        (str(l["eventId"]), l.get("key")) for l in best)
    for kind, n in (("STATS_BEST_TOP5", 5), ("STATS_BEST_TOP10", 10)):
        rung = best[:n]
        identity = frozenset(
            (str(l["eventId"]), l.get("key")) for l in rung)
        population = ("sliced in plumbing from the imported "
                      "Stats Best ranking; not an imported "
                      "builder output")
        if rung and identity == best_identity:
            entries.append(_entry(
                kind, [],
                "%d qualified leg(s) but 0 shipped: identical "
                "leg set to STATS_BEST, not booked separately"
                % len(rung), booked=False, population=population))
        else:
            entries.append(_entry(
                kind, rung,
                "" if rung else
                "Stats Best empty, rung empty with it",
                booked=bool(live), population=population))
    for story in STORIES:
        legs, reason = _stats.build_story(
            senior, story, cfg=cfg, band=band)
        entries.append(_entry(
            "STATS_" + story, legs, reason,
            booked=story in live))
    for kind in _stats.GOALS_LADDER_KINDS:
        if legs_all is None:
            entries.append(_entry(
                kind, [],
                "analysed-leg population not supplied (legs_all "
                "absent); ladder not populated from Arbiter "
                "finals", booked=False))
        else:
            legs, reason = _stats.build_market_ladder(
                legs_all, kind, cfg=cfg, band=band)
            entries.append(_entry(
                kind, legs, reason, booked=bool(live)))
    pool = _stats.standing_pool(
        senior, cfg=cfg, band=band, live=live)
    legs, reason = _stats.build_top20(pool, cfg=cfg)
    entries.append(_entry("STATS_TOP20", legs, reason,
                          booked=bool(live)))
    for kind in ("STATS_ODDS100", "STATS_ODDS1000"):
        legs, reason = _stats.build_target_odds(pool, kind, cfg=cfg)
        entries.append(_entry(kind, legs, reason,
                              booked=bool(live)))
    kickoffs = sorted(c["ko"] for c in senior if c.get("ko"))
    median = kickoffs[len(kickoffs) // 2] if kickoffs else None
    for kind in ("MORNING_KO", "EVENING_KO"):
        legs, reason = _stats.build_ko(
            senior, kind, median, live, cfg=cfg, band=band)
        entries.append(_entry(kind, legs, reason,
                              booked=bool(live)))
    # Decision A5, adopted 25 Dec 2026 under Peter delegation:
    # nonsenior prints only. Legs populate so the board record
    # shows them, booked_surface stays false, and only a future
    # recorded ruling input can book them.
    legs, reason = _stats.build_nonsenior(
        nonsenior, live, cfg=cfg, band=band)
    ns_entry = _entry(
        "NONSENIOR", legs, reason,
        booked=bool(nonsenior_booked and live))
    if legs and not ns_entry["booked_surface"]:
        ns_entry["print_only_reason"] = (
            "nonsenior native slip prints only and never books "
            "under decision A5; a future recorded Peter ruling "
            "is required before any nonsenior booking")
    if not legs and nonsenior_all:
        names = ", ".join(
            str(c.get("fixture") or c.get("eventId"))
            for c in nonsenior_all)
        ns_entry["empty_reason"] = (
            "%s; nonsenior final(s) named: %s"
            % (reason or "no usable nonsenior pick", names))
    entries.append(ns_entry)
    price_legs = [dict(c, p_win=c["p_stats_win"],
                       p_hat=c["p_stats"], no_stats=False,
                       dog_or_draw=False)
                  for c in senior if not c.get("thin")]
    legs, reason = _v6.build_top_price_only(price_legs)
    entries.append(_entry("TOP39_PRICE_ONLY", legs, reason,
                          booked=False))

    # Identical leg set under two booked names is one product.
    # The unbooked benchmark is exempt because it never books.
    # Rungs were already suppressed against Stats Best above and
    # stay in this check against every other booked entry.
    exempt = {"TOP39_PRICE_ONLY"}
    seen = {}
    for entry in entries:
        if not entry["legs"] or entry["category"] in exempt:
            continue
        if not entry["booked_surface"]:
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
    for entry in entries:
        if not entry["legs"]:
            entry["repetition_warning"] = None
            continue
        repeated = {str(l["eventId"]) for l in entry["legs"]
                    if counts.get(str(l["eventId"]), 0) > 1}
        entry["repetition_warning"] = (
            "%d fixture(s) in this category repeat across native "
            "categories; repetition is printed, never hidden"
            % len(repeated) if repeated else None)
    for entry in entries:
        entry["ruling_source"] = ruling_source
        entry["cfg_override_keys"] = list(cfg_override_keys)
    return entries


def build_held_artefact(verdicts, generation_id=None, ruling=None,
                        cfg=None, legs_all=None):
    """Held native categories for one generation. Never booked.

    Generation writes this beside slips.json so the board record
    reflects native population, empty reasons and every Arbiter
    final covered or named uncovered. Booked surfaces stay off
    in the held artefact even when a ruling input is supplied;
    booking needs its own journal path and Peter lift.
    """
    chosen, excluded = chosen_from_arbiter_finals(verdicts)
    entries = build_native_categories(
        chosen, cfg=cfg, legs_all=legs_all, ruling=ruling)
    for entry in entries:
        entry["booked_surface"] = False
    covered = {str(leg["eventId"]) for entry in entries
               for leg in entry["legs"]}
    best = next((e for e in entries
                 if e["category"] == "STATS_BEST"), {})
    pool_named = {}
    for line in best.get("pool_exclusions") or []:
        pool_named[line.split(":", 1)[0]] = line
    uncovered = []
    for c in chosen:
        if str(c["eventId"]) in covered:
            continue
        fixture = c.get("fixture") or c["eventId"]
        if fixture in pool_named:
            reason = pool_named[fixture]
        elif not c.get("senior"):
            reason = ("nonsenior final not carried by the "
                      "print-only nonsenior category under "
                      "decision A5")
        elif not (ruling or {}).get("live_stories"):
            reason = ("no live story ruling recorded; native "
                      "categories print held and unbooked")
        else:
            reason = ("not carried by any native category under "
                      "the imported band, min-played and live "
                      "story rules")
        uncovered.append({"fixture": fixture,
                          "eventId": c["eventId"],
                          "reason": reason})
    return {
        "generation_id": generation_id,
        "status": ("held native Oracle categories, printed not "
                   "booked; Issue 1 remains open until Peter "
                   "rulings, merged live wiring and a fresh "
                   "board reflection close it"),
        "booked_surface": False,
        "ruling_input": ruling,
        "cfg_override_keys": sorted(cfg or {}),
        "categories": entries,
        "excluded_finals": excluded,
        "uncovered_finals": uncovered,
        "finals_mapped": len(chosen),
        "finals_covered": len(covered),
    }
