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
import re
import sys

FILES_DIR = os.path.dirname(os.path.abspath(__file__))
ORACLE_ROOT = os.path.join(FILES_DIR, "oracle_imported")
if ORACLE_ROOT not in sys.path:
    sys.path.insert(0, ORACLE_ROOT)

from tools import hfpts_slips_stats as _stats  # noqa: E402
from tools import hfpts_slips_v6 as _v6  # noqa: E402
from tools.hfpts_stats_story import (  # noqa: E402
    DEFAULT_BAND, DEFAULT_STATS, STORIES, in_band)
from market_register import is_simulated_fixture  # noqa: E402

# The one exact native chance provenance stamp. Producer legs
# carry it, and native labelling below accepts this string only.
# Any other truthy string keeps mapped labelling, so a caller
# cannot launder mapped Arbiter confidence by naming it native.
NATIVE_CHANCE_PROVENANCE = (
    "native stats story chance from imported "
    "hfpts_stats_story.analyse_fixture via oracle_adapter; "
    "not mapped Arbiter confidence")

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

# Native families 1 and 2, Peter 1 Jan 2027: every slip emits
# built in the 63 with one state. Kind to (native row, board
# position, cap). Caps are ceilings, never quotas.
FAMILY12_ROWS = {
    "STATS_BEST": (1, 13, 40),
    "STATS_BEST_TOP5": (2, 14, 5),
    "STATS_BEST_TOP10": (3, 15, 10),
    "STATS_GOALS": (4, 16, 40),
    "STATS_BTTS": (5, 17, 40),
    "STATS_TEAM_GOALS": (6, 18, 40),
    "STATS_RESULT_HANDICAP": (7, 19, 40),
    "STATS_HALVES": (8, 20, 40),
    "STATS_CORRECT_SCORE": (9, 21, 40),
    "STATS_TOP20": (19, 31, 20),
    "TOP39_PRICE_ONLY": (25, 37, 40),
}

# Peter Stats Best decision, 1 Jan 2027: step floor 1.19, no
# 5.00 ceiling. Plumbing passes this band to the imported
# builder for the Stats Best pool only. Family 1 story rows
# pass a ruled band with no floor or ceiling under adopted
# 51 law. Other story families keep the imported band.
STATS_BEST_STEP_FLOOR = 1.19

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
    except (TypeError, ValueError, OverflowError):
        # A huge integer is corrupt data, not a crash: it reads
        # as no number and the final is excluded by name.
        return None
    return number if math.isfinite(number) else None



def _norm(value):
    """Lowercase token form. Punctuation is a separator, never
    part of a direction word, so "No (NG)", "No." and
    "NG - No" judge as the same tokens as "No" and "NG".
    A decimal line such as 1.5 keeps its dot."""
    text = re.sub(r"[^a-z0-9.]+", " ",
                   str(value or "").strip().lower())
    return " ".join(token.strip(".") for token in text.split()
                    if token.strip("."))


def banned_direction(market, outcome, specifier=""):
    """GOAT hard rules judged on market, outcome and specifier.

    Punctuation variants judge by token set, lane 361: a banned
    direction does not become lawful by adding brackets, a full
    stop or a dash. The one named exception is scoped first:
    Both Halves Under 1.5 No is lawful, Yes is banned, in any
    punctuation. Every other Under direction, both-teams-to-
    score No in any spelling, exact zero goals, Correct Score
    0:0 and Win Either Half No are banned. The market name
    alone never bans a lawful Over direction.
    """
    market_n = _norm(market)
    outcome_n = _norm(outcome)
    spec_n = _norm(specifier)
    text = " ".join(x for x in (market_n, outcome_n, spec_n) if x)
    outcome_tokens = outcome_n.split()
    outcome_set = set(outcome_tokens)
    # Separator spellings of a two-letter code judge as the
    # code: "N/G" and "N G" are NG, "G/G" is GG (lane 393).
    if outcome_tokens and all(len(t) == 1 for t in outcome_tokens):
        outcome_set.add("".join(outcome_tokens))
    if "both halves under" in market_n:
        line_15 = "1.5" in text.split() or (
            "x 5" in market_n and "1.5" in spec_n.split())
        if line_15:
            return "yes" in outcome_set
        return "yes" in outcome_set
    if "under" in outcome_set or "under" in spec_n.split():
        return True
    market_tokens = set(market_n.split())
    # An Under proposition affirmed by Yes is Under direction
    # however the market is named, for example market
    # "Under 2.5 Goals" outcome Yes. The No complement is
    # the Over side and stays lawful, as does the Over side
    # of a market naming both Over and Under.
    if "under" in market_tokens and "over" not in market_tokens \
            and "yes" in outcome_set:
        return True
    btts_market = (
        {"both", "teams", "score"} <= market_tokens
        or "btts" in market_tokens
        or {"gg", "ng"} <= market_tokens
        or market_n in ("gg", "ng"))
    if btts_market and outcome_set & {"no", "ng"}:
        return True
    if outcome_tokens in (["no", "goal"], ["no", "goals"],
                          ["0", "goals"], ["zero", "goals"]):
        return True
    # Correct Score exact zero, annotated spellings included:
    # "0:0 draw", "Nil-Nil (no goals)" and "00:00" are exact
    # zero only (lane 425). A "0:0 or 1:1" combo names another
    # score beside zero and stays lawful.
    if {"correct", "score"} <= market_tokens \
            and len(outcome_tokens) >= 2 \
            and (outcome_tokens[:2] == ["nil", "nil"] or all(
                token.isdigit() and int(token) == 0
                for token in outcome_tokens[:2])) \
            and all(token in ("draw", "no", "goal", "goals")
                    for token in outcome_tokens[2:]):
        return True
    if "either half" in market_n and "no" in outcome_set:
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
    unit_raw = str(v.get("confidence_unit")
                   or v.get("confidence_units") or "").strip().lower()
    unit = "%" if unit_raw == "%" else _norm(unit_raw)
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


def _push_fraction(v):
    """(fraction, problem). Producer p_push is a fraction.

    Absent means no push leg recorded and reads zero. A named
    percent unit follows the confidence unit rule: above one
    and at or below 100, divided by 100. Without a unit, a
    value above one is ambiguous and never guessed as percent.
    """
    if "p_push" not in v or v.get("p_push") is None:
        return 0.0, None
    raw = _num(v.get("p_push"))
    if raw is None:
        return None, "p_push is not a finite number"
    unit_raw = str(v.get("p_push_unit")
                   or v.get("p_push_units") or "").strip().lower()
    unit = "%" if unit_raw == "%" else _norm(unit_raw)
    if unit in ("percent", "percentage", "%"):
        if 1.0 < raw <= 100.0:
            return raw / 100.0, None
        return None, "p_push units percent but value %r" % raw
    if unit and unit not in ("fraction", "probability", "proportion"):
        return None, "p_push units %r are not recognised" % unit
    if 0.0 <= raw <= 1.0:
        return raw, None
    return None, ("p_push %r outside fraction range 0 to 1; "
                  "percent records must name p_push_unit percent"
                  % raw)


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
        if is_simulated_fixture(v):
            excluded.append({
                "fixture": name,
                "reason": "simulated fixture banned "
                          "(srl_simulated); simulated fixtures "
                          "are never analysed, slipped or booked"})
            continue
        event_id = v.get("eventId") or v.get("event_id")
        if not str(event_id or "").strip():
            excluded.append({
                "fixture": name,
                "reason": "missing eventId; fixture identity is "
                          "unproven and never collapsed to None"})
            continue
        book = v.get("bookAs")
        if not isinstance(book, dict):
            # A non-record bookAs is absent, never a crash: the
            # verdict market and outcome fields stand instead.
            book = {}
        market = book.get("market_name") or v.get("market")
        outcome = book.get("selection_desc") or v.get("outcome")
        specifier = book.get("specifier") or v.get("specifier") or ""
        # Exact booking identity is the triple market name,
        # specifier, outcome (lane 4321). Market id is output
        # only, never the key. A leg without market or outcome
        # cannot book and is excluded by name, never guessed.
        market = str(market).strip() if market is not None else ""
        outcome = str(outcome).strip() if outcome is not None else ""
        specifier = str(specifier).strip()
        if not market or not outcome:
            excluded.append({
                "fixture": name,
                "reason": "missing exact booking identity; "
                          "market name and outcome are required, "
                          "specifier may be empty"})
            continue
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
        push, push_problem = _push_fraction(v)
        if push is None:
            excluded.append({"fixture": name,
                             "reason": push_problem})
            continue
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
        # A fractional played count is unproven, never truncated
        # down to a passing integer (lane 361).
        if isinstance(played, bool):
            played = None
        elif isinstance(played, int):
            pass
        elif isinstance(played, float) and played.is_integer():
            played = int(played)
        else:
            played = None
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
            "senior": _norm(level) == "senior",
            "thin": bool(v.get("thin_data")),
            "book_as": {"market_name": market,
                        "specifier": specifier,
                        "selection_desc": outcome},
            "booking_identity": {"market_name": market,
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
        "booking_eligible": False,
        "population": population or
        "imported Oracle builder invoked verbatim",
        "repetition_warning": None,
    }


def _pool_exclusion_records(senior, cfg, band):
    """Senior finals the imported guards keep out, by identity.

    Each record carries eventId plus booking key beside the
    printed line, so attribution in the held artefact follows
    the final identity and never the fixture label alone:
    two events can share one label with different reasons
    (lane 393)."""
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
            fixture = c.get("fixture") or c.get("eventId")
            out.append({
                "eventId": c.get("eventId"),
                "key": c.get("key"),
                "fixture": fixture,
                "reason": "; ".join(reasons),
                "line": "%s: %s" % (fixture, "; ".join(reasons)),
            })
    return out


def _pool_exclusions(senior, cfg, band):
    """Printed pool exclusion lines, identity records beside."""
    return [r["line"]
            for r in _pool_exclusion_records(senior, cfg, band)]


# Shape-authority disable (lane 501, lane 511 step 3): true,
# pointer, path plus digest, digest-only, live-list and source
# string shapes grant no native booking authority. The former
# _proof_ok and _proven_stories helpers are removed, not kept
# beside a resolver. Every native entry prints unbooked until
# journal and reload evidence is resolved per family by a
# resolver that does not exist yet.


def _identity(legs):
    def one(leg):
        book = leg.get("book_as")
        if isinstance(book, dict) and book.get("market_name"):
            triple = (str(book.get("market_name")),
                      str(book.get("specifier") or ""),
                      str(book.get("selection_desc") or ""))
        else:
            triple = (str(leg.get("key") or ""), "", "")
        return (str(leg.get("eventId") or ""), triple)
    return frozenset(one(leg) for leg in legs)


def _scoreless_concept(compact):
    """Scoreless direction by concept, not spelling list.

    A zero word joined to all, draw, score, goal or another
    zero, an empty word joined to score or draw either way, a
    negated or unable scorer, absence of a goal, a both-teams
    zero, or an under direction spelled as a cap or a low
    count all name the same banned direction whatever synonym
    spells it. Lawful NoDraw, DrawNoBet, AtLeastTwoGoals and
    HighScoring carry no banned concept and pass.
    """
    zero_word = r"(?:nil|zero|nought|zilch|nada|love|nothing)"
    zero = r"(?:" + zero_word + r"|0+)"
    empty = r"(?:blank|empty|void|barren|vacant)"
    number = (r"(?:one|two|three|four|five|six|seven|eight"
              r"|nine|ten|[0-9]+)")
    return bool(re.search(
        zero + r"(?:all|draw|scores?|goals?)"
        + r"|" + zero_word + zero_word
        + r"|" + empty + empty
        + r"|all" + zero
        + r"|(?:goals?|draw)" + zero
        + r"|scores?(?:" + zero_word + r"|0+(?![0-9]))"
        + r"(?!(?:a|an|to|vs)(?:one|two|three|four|five|six|seven"
        r"|eight|nine|ten|[1-9])|[1-9])"
        + r"|" + empty + r"(?:scores?|draw|goals?|" + zero + r")"
        + r"|(?:scores?|goals?|draw)" + empty
        + r"|(?:btts|gg|bothteams)"
        + r"(?:no|ng|none|" + empty + r"|" + zero_word + r")"
        + r"|without(?:a|an|any|the)?(?:scores?|scoring|goals?)"
        r"|(?:freeof|freefrom|devoidof|lacking|absent)"
        r"(?:scores?|goals?)"
        r"|(?:scores?|goals?)absent"
        r"|(?:goals?|scoring)drought"
        r"|(?:scores?|goals?)free"
        r"|(?:no|none|neither|nobody|noone)"
        r"(?:team|side|one)?(?:scores?|scored|scoring|goals?)"
        r"|(?:not|never|wont|willnot|doesnot|donot|didnot"
        r"|hasnot|havenot)(?:scores?|scored|scoring|goals?)"
        r"|(?:fail(?:s|ed|ing)?|unable|incapable|powerless)"
        r"(?:to|of)?(?:find|get)?(?:a|an|any)?"
        r"(?:scores?|scoring|goals?)"
        r"|(?:cannot|cant)(?:to)?(?:scores?|scoring|goals?)"
        + r"|(?:below|lessthan|fewerthan|atmost|nomorethan"
        r"|maximum|max)" + number + r"(?:goals?|scores?)"
        + r"|" + number + r"(?:goals?|scores?)(?:maximum|max)"
        + r"|" + number + r"orfewer(?:goals?|scores?)"
        + r"|low(?:scoring|scores?|goals?)"
        r"|few(?:goals?|scores?)"
        # Mutual blank: both or each side empty, a mutual or
        # double clean sheet or shutout, and a shutout draw
        # all name 0-0. One side clean sheet stays lawful.
        + r"|(?:both|each|mutual|double)(?:teams?|sides?)?"
        r"(?:cleansheets?|shutouts?|" + empty + r"|none|"
        + zero_word + r")"
        + r"|(?<!one)(?<!single)(?<!home)(?<!away)"
        r"(?:teams?|sides?)(?:" + empty + r"|none)"
        r"|shutoutdraw"
        + r"|(?:goals?|scores?|draw)none"
        + r"|(?:" + zero + r"|" + empty + r")(?:each|apiece)"
        + r"|" + zero_word + r"(?:home|away)" + zero_word
        + r"|scoresheets?(?:" + empty + r"|" + zero + r")"
        + r"|(?:stalemate|deadlock)" + zero
        + r"|" + zero + r"(?:stalemate|deadlock)"
        # Under direction spelled as a cap: or less, capped
        # at, a goal cap, or up to a count of goals.
        + r"|" + number + r"orless(?:goals?|scores?)"
        + r"|(?:cappedat|upto)" + number + r"(?:goals?|scores?)"
        + r"|(?:goals?|scores?)cappedat" + number
        + r"|(?:goals?|scores?)cap" + number
        # Negated or unable netting is a negated scorer.
        + r"|(?:aint|isnt|arent|wasnt|werent)"
        r"(?:scores?|scored|scoring|goals?)"
        r"|(?:fail(?:s|ed|ing)?|unable|incapable|powerless"
        r"|cannot|cant)(?:to|of)?(?:net|netting)"
        # Low totals and scarce or shy goals name the same
        # under direction; low fouls or minimal cards do not.
        + r"|(?:low|small|tiny|minimal|scarce|sparse"
        r"|fewest|least|lowest)(?:total)?"
        r"(?:goals?|scores?|scoring)"
        + r"|goals?(?:scarce|sparse|shy)|netshy"
        # Twin or kept clean sheets on both sides name 0-0;
        # one side blank is one clean sheet and stays lawful.
        + r"|(?:both|each)(?:teams?|sides?)?keeps?"
        r"(?:cleansheets?|shutouts?)"
        + r"|(?:twin|pairof)(?:cleansheets?|shutouts?)"
        + r"|" + empty + r"(?:stalemate|deadlock)"
        + r"|" + empty + r"(?:home|away)" + empty
        + r"|(?:home|away)" + empty + r"(?:home|away)"
        + empty
        + r"|none(?:none|each|apiece)"
        # Negated future scoring and no chance of scoring.
        + r"|noplayer(?:scores?|scored|scoring|goals?)"
        r"|(?:wont|willnot|not|never)(?:be|goingto)"
        r"(?:scores?|scored|scoring|goals?)"
        + r"|(?:no|" + zero_word + r")chance(?:of)?"
        r"(?:scores?|scoring|goals?)"
        + r"|(?:btts|gg|bothteams)(?:negative|false)"
        # Caps spelled as a limit or ceiling on goals.
        + r"|maximumof" + number + r"(?:goals?|scores?)"
        + r"|(?:goals?|scores?)(?:limit|ceiling)" + number
        + r"|(?:limit|ceiling)(?:of)?" + number
        + r"(?:goals?|scores?)"
        + r"|" + number + r"(?:goals?|scores?)"
        r"(?:limit|ceiling)"
        + r"|capped(?:goals?|scores?)" + number
        + r"|(?:goals?|scores?)capped" + number
        # Negated or unable netting, hit the net included.
        + r"|(?:fail(?:s|ed|ing)?|unable|incapable|powerless"
        r"|cannot|cant)(?:to|of)?hit(?:the)?net"
        r"|(?:never|wont|willnot|not|no)(?:nets?|netting)",
        compact))


def _banned_text(text):
    """Banned direction named in one field on its own words."""
    low = " " + str(text).lower().replace("|", " ") + " "
    if banned_direction(text, text, ""):
        return True
    if ("both teams to score" in low or "btts" in low
            or "gg/ng" in low or "gg / ng" in low) and (
            " no " in low or " ng " in low):
        return True
    # Judge by alphanumeric tokens so spacing or punctuation
    # inside a market name or around a score separator cannot
    # change the verdict, and a lawful score such as 10-0 is
    # never read as 0-0 by substring.
    tokens = re.findall(r"[a-z0-9]+", low)
    token_set = set(tokens)
    # Joined spellings judge the same as spaced ones, so
    # removing every separator cannot change the verdict.
    compact = "".join(tokens)
    if _scoreless_concept(compact):
        return True
    # An exact zero pair in digits, 0-0 or 00:00, is the same
    # scoreless direction. A lawful 10-0 or 0-10 pair carries
    # a non-zero token beside the zero and passes.
    if any(a.isdigit() and int(a) == 0
           and b.isdigit() and int(b) == 0
           for a, b in zip(tokens, tokens[1:])):
        return True
    if any(name in compact for name in (
            "bttsno", "bttsng", "bttsang", "bttsanng",
            "ggno", "ggng", "ggang", "gganng",
            "bothteamstoscoreno", "bothteamstoscoreng",
            "bothteamstoscoreang", "bothteamstoscoreanng",
            "wineitherhalfno", "eitherhalfno",
            "wineitherhalfano", "eitherhalfano",
            "wineitherhalfanno", "eitherhalfanno",
            "nogoal", "noagoal", "noangoal", "zerogoal",
            "zeroagoal", "zeroangoal", "nilgoal", "nilagoal",
            "nilangoal", "goalless", "scoreless", "noscore",
            "zeroscore", "nilscore", "blankscore", "nilnil",
            "zerozero", "correctscoreblank", "nilall",
            "zeroall", "blankdraw", "neitherteamscores",
            "neitherscores", "bothfailtoscore",
            "noonescored", "nonescored", "noughtnought")):
        return True
    if re.search(r"correctscore(?:0+|nil|zero)(?:to|vs|a|an)?"
                 r"(?:0+|nil|zero)(?![0-9])", compact):
        return True
    # Joined Under spellings judge as spaced ones, with a
    # prefix or a Yes or No suffix joined on. The lawful Both
    # Halves Under No complement is removed before judging,
    # never returned lawful early, so a banned direction
    # beside it still refuses. A club name merely containing
    # the letters, Sunderland, is not a market.
    probe = compact.replace("sunderland", "")
    probe = probe.replace("underdog", "")
    # A lawful complement is the No side of a Both Halves Under
    # or Over/Under line, digits or word numbers alike. It is
    # removed only when nothing directional trails it, so a
    # trailing Yes or No cannot hide behind the complement.
    line = (r"(?:[0-9]+(?:point[0-9]+)?"
            r"|(?:zero|one|two|three|four|five|six|seven|eight"
            r"|nine|ten|eleven|twelve|thirteen|fourteen|fifteen"
            r"|sixteen|seventeen|eighteen|nineteen|twenty|thirty"
            r"|forty|fifty|sixty|seventy|eighty|ninety|hundred"
            r"|thousand|million|dozen|quarter|quarters"
            r"|point|half|and|a|an|nil)+)")
    probe = re.sub(
        r"(?:bothhalvesunder|overunder)" + line
        + r"no(?!(?:yes|no|under))", "", probe)
    # Removing a club name, the word underdog or a lawful
    # complement must not join the pieces left behind into a
    # banned spelling that was never judged as a whole.
    if _scoreless_concept(probe):
        return True
    if any(name in probe for name in (
            "bttsno", "bttsng", "bttsang", "bttsanng",
            "ggno", "ggng", "ggang", "gganng",
            "bothteamstoscoreno", "bothteamstoscoreng",
            "bothteamstoscoreang", "bothteamstoscoreanng",
            "wineitherhalfno", "eitherhalfno",
            "wineitherhalfano", "eitherhalfano",
            "wineitherhalfanno", "eitherhalfanno",
            "nogoal", "noagoal", "noangoal", "zerogoal",
            "zeroagoal", "zeroangoal", "nilgoal", "nilagoal",
            "nilangoal", "goalless", "scoreless", "noscore",
            "zeroscore", "nilscore", "blankscore", "nilnil",
            "zerozero", "correctscoreblank", "nilall",
            "zeroall", "blankdraw", "neitherteamscores",
            "neitherscores", "bothfailtoscore",
            "noonescored", "nonescored", "noughtnought")):
        return True
    if re.search(r"correctscore(?:0+|nil|zero)(?:to|vs|a|an)?"
                 r"(?:0+|nil|zero)(?![0-9])", probe):
        return True
    # Any Under left is a banned direction, whatever number,
    # word number or suffix is joined to it. The bare market
    # name alone is not a direction; its outcome judges apart.
    if "under" in probe and not re.fullmatch(
            r"(?:bothhalvesunder|overunder)" + line, probe):
        return True
    if ({"both", "teams", "score"} <= token_set
            or "btts" in token_set
            or "gg" in token_set
            or {"gg", "ng"} <= token_set) \
            and token_set & {"no", "ng"}:
        return True
    pairs = list(zip(tokens, tokens[1:]))
    if ("either", "half") in pairs and "no" in token_set:
        return True
    name_at = None
    for index, pair in enumerate(pairs):
        if pair == ("correct", "score"):
            name_at = index + 2
            break
    if name_at is None and "correctscore" in token_set:
        name_at = tokens.index("correctscore") + 1
    if name_at is not None:
        def is_zero(token):
            return token in ("nil", "zero") or (
                token.isdigit() and int(token) == 0)
        rest = tokens[name_at:]
        if any(is_zero(a) and is_zero(b)
               for a, b in zip(rest, rest[1:])):
            return True
        if any(is_zero(a) and mid in ("to", "vs")
               and is_zero(b)
               for a, mid, b in zip(rest, rest[1:], rest[2:])):
            return True
    return False


def _family_leg_lawful(leg):
    """Bookable recheck: stamps alone never grant eligibility.

    One exact book_as identity must exist, and no identity
    field present may name a banned direction beside a benign
    one. The internal key may be a code and need not agree.
    """
    if not isinstance(leg, dict):
        return False
    if leg.get("gate_fail"):
        return False
    event_id = leg.get("eventId")
    if isinstance(event_id, bool) \
            or not isinstance(event_id, (str, int)) \
            or not str(event_id).strip():
        return False
    odds = _num(leg.get("odds"))
    chance = _num(leg.get("p_stats"))
    win = _num(leg.get("p_stats_win"))
    if odds is None or odds <= 1.0 or chance is None \
            or not 0.0 < chance <= 1.0 or win is None \
            or not 0.0 < win <= 1.0:
        return False
    book = leg.get("book_as")
    if not isinstance(book, dict):
        book = {}
    if not isinstance(book.get("market_name"), str) \
            or not isinstance(book.get("selection_desc"), str) \
            or not isinstance(book.get("specifier"), (str, type(None))):
        return False
    market = book["market_name"].strip()
    outcome = book["selection_desc"].strip()
    specifier = str(book.get("specifier") or "").strip()
    key = str(leg.get("key") or "").strip()
    if not market or not outcome:
        return False
    fields = [(market, outcome, specifier),
              (str(leg.get("market") or ""),
               str(leg.get("outcome") or ""),
               str(leg.get("specifier") or "")),
              (market, str(leg.get("selection") or ""), specifier),
              (market, str(leg.get("outcome") or ""), specifier),
              (market, key, specifier),
              ("", key, "")]
    lawful_exception = (
        "both halves" in market.lower()
        and "under 1.5" in market.lower()
        and outcome.strip().lower() == "no")
    def strip_exception(text):
        low = str(text).lower()
        for phrase in ("both halves under 1.5 no",
                       "both halves under 1.5|no",
                       "both halves under 1.5"):
            low = low.replace(phrase, " ")
        return low
    if lawful_exception:
        fields = [(m, strip_exception(o), sp)
                  for m, o, sp in fields]
        fields += [(m, o.lower().replace(
            "both halves under 1.5", " "), sp)
            for m, o, sp in fields]
    if any(banned_direction(m, o, sp)
           for m, o, sp in fields if m or o):
        return False
    texts = [market, outcome, key,
             str(leg.get("market") or ""),
             str(leg.get("outcome") or ""),
             str(leg.get("selection") or "")]
    if lawful_exception:
        texts = [strip_exception(t) for t in texts] + [
            t.lower().replace("both halves under 1.5", " ")
            for t in texts]
    return not any(_banned_text(t) for t in texts if t)


def _line_record(leg):
    """Printed line identity for the Stats Best step pair."""
    book = leg.get("book_as")
    if not isinstance(book, dict):
        book = {}
    return {
        "eventId": str(leg.get("eventId")),
        "fixture": leg.get("fixture"),
        "story": leg.get("story"),
        "market_name": book.get("market_name") or leg.get("market"),
        "specifier": book.get("specifier") or leg.get("specifier") or "",
        "outcome": book.get("selection_desc") or leg.get("outcome"),
        "odds": leg.get("odds"),
    }


def _stats_best_pool(senior, legs_all, populate, cfg):
    """Stats Best pool under Peter 1.19 step rule, plumbing only.

    A chosen leg at or above 1.19 enters as itself. Below 1.19
    it steps to the strongest other live story leg of the same
    fixture at or above 1.19, ranked by the imported rank_key,
    banned directions never a step target, both lines recorded
    on the stepped leg. No step available leaves the fixture
    out of this pool only, reason recorded, chosen leg untouched
    for every other row. Returns (pool, census).
    """
    by_event = {}
    for leg in legs_all or []:
        if isinstance(leg, dict) and leg.get("eventId") is not None:
            by_event.setdefault(str(leg["eventId"]), []).append(leg)
    pool, stepped, unstepped, exclusions = [], 0, 0, []
    for chosen_leg in senior:
        odds = _num(chosen_leg.get("odds"))
        if odds is not None and odds >= STATS_BEST_STEP_FLOOR:
            pool.append(chosen_leg)
            unstepped += 1
            continue
        candidates = []
        for leg in by_event.get(str(chosen_leg.get("eventId")), []):
            cand_odds = _num(leg.get("odds"))
            if cand_odds is None or cand_odds < STATS_BEST_STEP_FLOOR:
                continue
            if leg.get("story") not in populate or leg.get("thin"):
                continue
            if leg.get("lean") or leg.get("gate_fail") \
                    or leg.get("stats_skip_reason"):
                continue
            if leg.get("senior") is not True:
                continue
            chance = _num(leg.get("p_stats"))
            win = _num(leg.get("p_stats_win"))
            if chance is None or win is None \
                    or not 0.0 < chance <= 1.0 \
                    or not 0.0 < win <= 1.0:
                continue
            book = leg.get("book_as")
            if not isinstance(book, dict):
                book = {}
            if any(banned_direction(m, o, sp) for m, o, sp in (
                    (book.get("market_name") or "",
                     book.get("selection_desc") or "",
                     book.get("specifier") or ""),
                    (leg.get("market") or "",
                     leg.get("outcome") or "",
                     leg.get("specifier") or ""),
                    ("", leg.get("selection") or "", ""),
                    ("", leg.get("key") or "", "")) if m or o):
                continue
            if not _family_leg_lawful(leg):
                continue
            if not _stats.ranked_ok(leg, cfg):
                continue
            candidates.append(leg)
        if not candidates:
            if not legs_all:
                cause = ("no analysed leg population was "
                         "supplied to check for a step line")
            else:
                cause = ("no lawful other live story line at "
                         "or above 1.19, other lines were "
                         "below 1.19, banned, gated, lean, "
                         "thin or unpriced")
            exclusions.append({
                "eventId": str(chosen_leg.get("eventId")),
                "fixture": chosen_leg.get("fixture"),
                "strongest_line": _line_record(chosen_leg),
                "reason": (
                    cause + "; out of the Stats Best pool "
                    "only under the Stats Best 1.19 rule, "
                    "chosen leg still ships on its other "
                    "rows"),
            })
            continue
        target = min(candidates, key=_stats.rank_key)
        stepped_leg = dict(target)
        stepped_leg["stats_best_step"] = {
            "rule": "Stats Best 1.19 rule: strongest line below "
                    "1.19 steps to the strongest other live "
                    "story line at or above 1.19, no ceiling",
            "original": _line_record(chosen_leg),
            "stepped": _line_record(target),
        }
        pool.append(stepped_leg)
        stepped += 1
    census = {
        "unstepped": unstepped,
        "stepped": stepped,
        "no_step_out_of_pool_only": len(exclusions),
        "pool_only_exclusions": exclusions,
        "excluded_from_board_for_floor_alone": 0,
        "refused_by_5_ceiling": 0,
        "pool_size": len(pool),
        "band": "leg odds at or above 1.19, no ceiling",
    }
    return pool, census


def _suppress_identical(entry, other):
    """Identical leg set under a second name ships once (A9)."""
    if entry["legs"] and other["legs"] and \
            _identity(entry["legs"]) == _identity(other["legs"]):
        entry["alias_of"] = other["category"]
        entry["qualified_count"] = len(entry["legs"])
        entry["empty_reason"] = (
            "%d qualified leg(s) but 0 shipped: identical leg "
            "set to %s, not booked separately"
            % (len(entry["legs"]), other["category"]))
        entry["legs"] = []
        entry["combined_odds"] = None
        entry["booked_surface"] = False
        if "achieved_odds" in entry:
            entry["achieved_odds"] = None
        return True
    return False


def build_native_categories(chosen, live_stories=None, cfg=None,
                            legs_all=None, nonsenior_chosen=None,
                            ruling=None, population_provenance=None):
    """Invoke imported builders in board order. Returns entries.

    Print population and booking permission are separate
    (lane 361, decisions A4 to A7). Every native category
    populates for print from all twelve story families, so the
    held artefact reflects Stats Best, rungs, Top 20, odds
    targets with achieved odds, Morning and Evening, story
    families and the Nonsenior legs even when no
    ruling is recorded. That population is mapped Arbiter
    confidence for population proof, stamped on every entry,
    and is never a booking ruling.

    Booking is disabled for every native entry. A ruling,
    live list, true proof, pointer or digest shape grants
    nothing: journal and reload evidence has not been
    resolved for any family. Mapped non-story
    entries never book from mapped confidence until the native
    chosen population runs. Peter ruled 1 Jan 2027 that
    Nonsenior and the price-only row book with exact reload
    through the booking caller; this artefact itself still
    grants no booking.
    Ladders need the analysed-leg population supplied or stay
    named empty. Band and min-played come from imported
    configuration unless cfg names a mapping decision, and
    explicit overrides are stamped on every entry.
    """
    ruling = dict(ruling or {})
    if live_stories is not None and "live_stories" not in ruling:
        ruling["live_stories"] = list(live_stories)
        ruling.setdefault("source", "explicit live_stories input")
    live = [s for s in (ruling.get("live_stories") or [])
            if s in STORIES]
    # Ruling and live inputs are accepted for caller shape
    # only and grant nothing (shape-authority disable).
    populate = list(STORIES)
    cfg = dict(cfg or {})
    cfg_override_keys = sorted(cfg)
    ruling_source = ("redacted: ruling input supplied, "
                     "grants nothing" if ruling else None)
    cfg.setdefault("min_played", DEFAULT_STATS["min_played"])
    band = dict(DEFAULT_BAND, **(cfg.pop("band", None) or {}))
    # Hostile shapes hold by name downstream, never crash the
    # builder: non-record legs carry no identity and drop here.
    def _record(leg):
        leg = dict(leg)
        if not isinstance(leg.get("book_as"), dict):
            leg["book_as"] = {}
        odds = _num(leg.get("odds"))
        leg["odds"] = odds if odds is not None else 0.0
        if not isinstance(leg.get("key"), str):
            leg["key"] = ""
        if not isinstance(leg.get("eventId"), (str, int)) \
                or isinstance(leg.get("eventId"), bool):
            leg["eventId"] = ""
        leg["story_strength"] = _num(leg.get("story_strength"))
        leg["played_min"] = _num(leg.get("played_min"))
        if not isinstance(leg.get("ko"), str):
            leg["ko"] = None
        leg["p_stats"] = _num(leg.get("p_stats"))
        leg["p_stats_win"] = _num(leg.get("p_stats_win"))
        return leg
    chosen = [_record(c) for c in (chosen or [])
              if isinstance(c, dict)]
    if legs_all is not None:
        legs_all = [_record(l) for l in legs_all
                    if isinstance(l, dict)]
    senior_all = [c for c in chosen if c.get("senior")]
    senior = [c for c in senior_all if not c.get("thin")]
    if nonsenior_chosen is None:
        nonsenior_all = [c for c in chosen if not c.get("senior")]
    else:
        nonsenior_all = [_record(c) for c in nonsenior_chosen
                         if isinstance(c, dict)]
    nonsenior = [c for c in nonsenior_all if not c.get("thin")]
    exclusion_records = _pool_exclusion_records(
        senior_all, cfg, band)
    exclusions = [r["line"] for r in exclusion_records]
    entries = []

    # Stats Best pool under Peter 1.19 step, no ceiling. The
    # imported builder still ranks and caps verbatim; plumbing
    # supplies the stepped pool and the ruled band only.
    best_pool, best_census = _stats_best_pool(
        senior, legs_all, populate, cfg)
    best_band = dict(band, leg_odds_min=STATS_BEST_STEP_FLOOR,
                     leg_odds_max=float("inf"),
                     cs_leg_odds_max=float("inf"),
                     market_floors={})
    best, reason = _stats.build_best(
        best_pool, populate, cfg=cfg, band=best_band)
    best_entry = _entry("STATS_BEST", best, reason, booked=False)
    best_entry["pool_exclusions"] = exclusions
    best_entry["pool_exclusion_identities"] = exclusion_records
    best_census = dict(best_census)
    best_census["stepped"] = sum(
        1 for leg in best if leg.get("stats_best_step"))
    best_census["unstepped"] = len(best) - best_census["stepped"]
    best_census["printed_count"] = len(best)
    printed_ids = {str(leg.get("eventId")) for leg in best}
    best_census["builder_dropped"] = [
        str(leg.get("eventId")) for leg in best_pool
        if str(leg.get("eventId")) not in printed_ids]
    best_entry["stats_best_census"] = best_census
    best_entry["stats_best_steps"] = [
        leg["stats_best_step"] for leg in best
        if isinstance(leg, dict) and leg.get("stats_best_step")]
    entries.append(best_entry)
    for kind, n in (("STATS_BEST_TOP5", 5), ("STATS_BEST_TOP10", 10)):
        rung = best[:n]
        population = ("sliced in plumbing from the imported "
                      "Stats Best ranking; not an imported "
                      "builder output")
        entry = _entry(
            kind, rung,
            "" if rung else "Stats Best empty, rung empty with it",
            booked=False, population=population)
        _suppress_identical(entry, best_entry)
        entries.append(entry)
    # Adopted 51 law: no odds ceilings, floors or odds-derived
    # selection. Family 1 story rows therefore pass a ruled
    # band with no floor or ceiling to the imported builder.
    # Other story families keep the imported band until their
    # own family lane rules it.
    family1_stories = {
        "GOALS", "BTTS", "TEAM_GOALS", "RESULT_HANDICAP",
        "HALVES", "CORRECT_SCORE"}
    ruled_band = dict(band, leg_odds_min=1.0,
                      leg_odds_max=float("inf"),
                      cs_leg_odds_max=float("inf"),
                      market_floors={})
    for story in STORIES:
        legs, reason = _stats.build_story(
            senior, story, cfg=cfg,
            band=ruled_band if story in family1_stories else band)
        entry = _entry("STATS_" + story, legs, reason,
                       booked=False)
        entry["booking_proof_reason"] = (
            "prints unbooked: journal and reload evidence has "
            "not been resolved for the family; shape-only "
            "proof grants nothing")
        entries.append(entry)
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
            entries.append(_entry(kind, legs, reason, booked=False))
    pool = _stats.standing_pool(
        senior, cfg=cfg, band=band, live=populate)
    # Top 20 truncates the same Stats Best ranked pool.
    best_standing = _stats.standing_pool(
        best_pool, cfg=cfg, band=best_band, live=populate)
    legs, reason = _stats.build_top20(best_standing, cfg=cfg)
    top20 = _entry("STATS_TOP20", legs, reason, booked=False)
    _suppress_identical(top20, best_entry)
    entries.append(top20)
    target_entries = {}
    for kind, target in (("STATS_ODDS100", 100),
                         ("STATS_ODDS1000", 1000)):
        legs, reason = _stats.build_target_odds(pool, kind, cfg=cfg)
        entry = _entry(kind, legs, reason, booked=False)
        entry["target_odds"] = target
        entry["achieved_odds"] = entry["combined_odds"]
        entry["target_odds_explanation"] = (
            "Target %d odds is the slip name. Achieved odds %s "
            "are what the legs shown combine to. Neither number "
            "is a promise." % (target, entry["achieved_odds"]))
        target_entries[kind] = entry
        entries.append(entry)
    _suppress_identical(target_entries["STATS_ODDS1000"],
                        target_entries["STATS_ODDS100"])
    if not target_entries["STATS_ODDS1000"]["legs"]:
        entry = target_entries["STATS_ODDS1000"]
        entry["target_odds_explanation"] = (
            "Target 1000 odds is the slip name. Achieved odds "
            "are none because the leg set is identical to the "
            "100 odds target and ships once. Neither number is "
            "a promise.")
    kickoffs = sorted(c["ko"] for c in senior if c.get("ko"))
    median = kickoffs[len(kickoffs) // 2] if kickoffs else None
    for kind in ("MORNING_KO", "EVENING_KO"):
        legs, reason = _stats.build_ko(
            senior, kind, median, populate, cfg=cfg, band=band)
        entries.append(_entry(kind, legs, reason, booked=False))
    # Peter, 1 Jan 2027: nonsenior books with exact reload
    # through the booking caller, superseding decision A5.
    legs, reason = _stats.build_nonsenior(
        nonsenior, populate, cfg=cfg, band=band)
    ns_entry = _entry("NONSENIOR", legs, reason, booked=False)
    if not legs and nonsenior_all:
        names = ", ".join(
            str(c.get("fixture") or c.get("eventId"))
            for c in nonsenior_all)
        ns_entry["empty_reason"] = (
            "%s; nonsenior final(s) named: %s"
            % (reason or "no usable nonsenior pick", names))
    entries.append(ns_entry)
    price_legs = [dict(c, p_win=c["p_stats_win"],
                       p_hat=c["p_stats"])
                  for c in senior if not c.get("thin")
                  and c.get("p_stats") is not None
                  and c.get("p_stats_win") is not None]
    legs, reason = _v6.build_top_price_only(price_legs)
    entries.append(_entry("TOP39_PRICE_ONLY", legs, reason,
                          booked=False))

    # Identical leg set under two booked names is one product,
    # TOP39_PRICE_ONLY included (Peter, 1 Jan 2027).
    exempt = set()
    seen = {}
    for entry in entries:
        if not entry["legs"] or entry["category"] in exempt:
            continue
        if not entry["booked_surface"]:
            continue
        identity = _identity(entry["legs"])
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
    # Native labelling needs the exact producer stamp and the
    # same stamp on every population leg. A truthy string, or
    # the exact string beside mapped legs, stays mapped.
    population_legs = (list(chosen) + list(nonsenior_all)
                       + list(legs_all or []))
    native_population = (
        population_provenance == NATIVE_CHANCE_PROVENANCE
        and all(isinstance(leg, dict)
                and leg.get("chance_provenance")
                == NATIVE_CHANCE_PROVENANCE
                for leg in population_legs))
    for entry in entries:
        entry["ruling_source"] = ruling_source
        entry["cfg_override_keys"] = list(cfg_override_keys)
        entry["print_population"] = True
        if native_population:
            entry["chance_provenance"] = NATIVE_CHANCE_PROVENANCE
            entry["print_population_reason"] = (
                "native chosen population from imported Oracle; "
                "chance is native stats story chance, not mapped "
                "Arbiter confidence; artefact alone is not a "
                "booking ruling")
            entry.setdefault("booking_proof_reason", (
                "native entry prints unbooked in this artefact; "
                "booking needs its own journal and reload path"))
        else:
            entry["print_population_reason"] = (
                "print population from mapped Arbiter finals for "
                "population proof; not a booking ruling and not "
                "native stats chance")
            entry.setdefault("booking_proof_reason", (
                "mapped non-story entry never books from mapped "
                "confidence until the native chosen population "
                "runs; prints unbooked under decision A7"))
    # Families 1 and 2 emit built in the 63, Peter 1 Jan 2027:
    # one state per row, never missing, never padded. Bookable
    # needs legs from the native population. Identical sets
    # alias the earliest row. Empty with a reason is lawful
    # empty. Mapped population legs are a named exception,
    # never bookable from mapped confidence.
    seen_family_sets = {}
    for entry in entries:
        row = FAMILY12_ROWS.get(entry["category"])
        if row is None:
            continue
        native_row, position, cap = row
        entry["native_row"] = native_row
        entry["board_position"] = position
        entry["section"] = "oracle_native"
        entry["cap"] = cap
        # Identical leg sets alias one code, earliest row wins,
        # across every family row, not only the rungs.
        if entry["legs"] and native_population \
                and not entry.get("alias_of"):
            identity = _identity(entry["legs"])
            if identity in seen_family_sets:
                entry["alias_of"] = seen_family_sets[identity]
                entry["qualified_count"] = len(entry["legs"])
                entry["empty_reason"] = (
                    "%d qualified leg(s) but 0 shipped: "
                    "identical leg set to %s, not booked "
                    "separately"
                    % (len(entry["legs"]), entry["alias_of"]))
                entry["legs"] = []
                entry["combined_odds"] = None
            else:
                seen_family_sets[identity] = entry["category"]
        entry["achieved_count"] = len(entry["legs"])
        if entry.get("alias_of"):
            entry["qualified_count"] = cap - max(
                0, cap - entry.get("qualified_count",
                                   len(entry["legs"])))
            entry["shortfall"] = 0
        else:
            entry["shortfall"] = max(0, cap - len(entry["legs"]))
        if entry["category"] == "TOP39_PRICE_ONLY":
            entry["ranking_basis"] = (
                "price only, Oracle definition verbatim: senior "
                "legs in the Top best price band ranked by "
                "calibrated chance to win outright, ties to "
                "the higher price")
        if entry.get("alias_of") and native_population:
            entry["state"] = "alias"
            entry["booking_eligible"] = False
        elif entry.get("alias_of"):
            entry["state"] = "named_exception"
            entry["booking_eligible"] = False
        elif entry["legs"] and native_population and all(
                _family_leg_lawful(leg) for leg in entry["legs"]):
            entry["state"] = "bookable"
            entry["booking_eligible"] = True
            entry["booked_surface"] = True
        elif entry["legs"] and native_population:
            entry["state"] = "named_exception"
            entry["booking_eligible"] = False
            entry["empty_reason"] = (
                "a leg fails identity, chance or banned "
                "direction recheck; row held as named "
                "exception, never bookable on stamps alone")
        elif entry["legs"]:
            entry["state"] = "named_exception"
            entry["booking_eligible"] = False
            entry["empty_reason"] = (
                "mapped Arbiter population; native chosen "
                "population not produced, row prints as named "
                "exception and never books from mapped "
                "confidence")
        else:
            entry["state"] = "lawful_empty"
            entry["booking_eligible"] = False
            if not entry.get("empty_reason"):
                entry["empty_reason"] = (
                    "no qualified legs; short and honest, "
                    "never padded")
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
        entry["booking_eligible"] = False
        entry["held_status"] = (
            "held artefact prints only; booking needs its own "
            "journal path and Peter lift")
    # Coverage is judged per final identity, event plus booking
    # key, never per event alone (lane 361). Duplicate finals
    # collapse to one identity and are counted as duplicates.
    # Peter, 1 Jan 2027: the price-only row books, so a final
    # it carries counts as covered like any other row.
    identities = {}
    for c in chosen:
        identities.setdefault((str(c["eventId"]), c.get("key")), c)
    covered_ids = set()
    benchmark_ids = set()
    for entry in entries:
        target = covered_ids
        for leg in entry["legs"]:
            target.add((str(leg["eventId"]), leg.get("key")))
    covered_ids &= set(identities)
    benchmark_only_ids = (benchmark_ids & set(identities)) - covered_ids
    best = next((e for e in entries
                 if e["category"] == "STATS_BEST"), {})
    # Pool exclusion attribution follows event plus booking
    # key identity from the records, never the fixture label:
    # same-label events keep their own count and reason
    # (lane 393). The label parse remains only as a fallback
    # for an entry built without identity records.
    pool_by_identity = {}
    for record in best.get("pool_exclusion_identities") or []:
        if isinstance(record, dict) and record.get("eventId"):
            pool_by_identity[(str(record["eventId"]),
                              record.get("key"))] = record["line"]
    pool_named = {}
    if not pool_by_identity:
        for line in best.get("pool_exclusions") or []:
            pool_named[line.split(":", 1)[0]] = line
    pool_excluded_ids = {
        identity for identity, c in identities.items()
        if identity in pool_by_identity
        or (c.get("fixture") or c["eventId"]) in pool_named}
    uncovered = []
    for identity, c in identities.items():
        if identity in covered_ids:
            continue
        fixture = c.get("fixture") or c["eventId"]
        parts = []
        if identity in pool_by_identity:
            parts.append(pool_by_identity[identity])
        elif fixture in pool_named:
            parts.append(pool_named[fixture])
        if identity in benchmark_only_ids:
            parts.append(
                "covered only by the price-only row")
        if not parts and not c.get("senior"):
            parts.append(
                "nonsenior final not carried by the nonsenior "
                "category")
        if not parts:
            parts.append(
                "not carried by any native category under the "
                "imported band, min-played and story rules")
        uncovered.append({"fixture": fixture,
                          "eventId": c["eventId"],
                          "key": c.get("key"),
                          "reason": "; ".join(parts)})
    return {
        "generation_id": generation_id,
        "status": ("held native Oracle categories, printed not "
                   "booked; print population is not a booking "
                   "ruling; Issue 1 remains open until merged "
                   "live wiring and a fresh board reflection "
                   "close it"),
        "booked_surface": False,
        "booking_eligible": False,
        "ruling_status": {
            "supplied": bool(ruling),
            "grants_booking": False,
            "reason": ("ruling input redacted and grants "
                       "nothing; journal and reload evidence "
                       "has not been resolved")},
        "cfg_override_keys": sorted(cfg or {}),
        "categories": entries,
        "excluded_finals": excluded,
        "uncovered_finals": uncovered,
        "finals_mapped": len(identities),
        "finals_covered": len(covered_ids),
        "finals_uncovered": len(uncovered),
        "finals_pool_excluded": len(pool_excluded_ids),
        "benchmark_only_finals": len(benchmark_only_ids),
        "duplicate_final_identities": len(chosen) - len(identities),
        "coverage_reconciles": (
            len(identities) == len(covered_ids) + len(uncovered)),
    }
