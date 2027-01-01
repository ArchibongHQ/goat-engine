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
from datetime import datetime, timedelta, timezone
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
import booking_links  # noqa: E402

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


# Native row and board position for families 3 to 5. Board
# position is Featured 12 plus the native row number. The emit
# owner places these rows in the 63; plumbing stamps identity so
# no row can go missing or move silently.
NATIVE_ROW = {
    "STATS_CORNERS": 10, "STATS_CARDS": 11, "STATS_SHOTS": 12,
    "STATS_FOULS": 13, "STATS_OFFSIDES": 14,
    "STATS_PLAYER_SHOTS": 15, "LADDER_OVER15": 16,
    "LADDER_OVER25": 17, "LADDER_WEH": 18, "STATS_TOP20": 19,
    "STATS_ODDS100": 20, "STATS_ODDS1000": 21,
    "MORNING_KO": 22, "EVENING_KO": 23, "NONSENIOR": 24,
}
FAMILY345 = tuple(
    kind for kind in DISPLAY if kind in NATIVE_ROW
    and kind != "STATS_TOP20")
# Peter, 1 Jan 2027: cards, fouls and offsides book only where
# the pricing basis is proven first, per side, in numbers.
BASIS_STORIES = ("CARDS", "FOULS", "OFFSIDES")
PLAYER_EXCEPTION_REASON = (
    "census-only named exception: no player model, no per-player "
    "minutes, role, starting status or rate data with provenance; "
    "model built after board proof, never padded")
CLEAN_EV_FLOOR = -0.218
WAT = timezone(timedelta(hours=1))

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
    "fouls": "FOULS",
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
        # No is allowed only at 1.5. An explicit other line is
        # an Under proposition and stays banned in both
        # outcomes. The template market with no line stated
        # keeps the named exception, its specifier carries 1.5
        # in production shape.
        explicit = re.search(r"\b\d+\.\d+\b",
                             market_n + " " + spec_n)
        return bool(explicit) or "yes" in outcome_set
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
            "lower_bound_ev": _num(v.get("lower_bound_ev")),
            "lb_ev": _num(v.get("lb_ev")),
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
    out = []
    for leg in legs:
        if not isinstance(leg, dict):
            continue
        book = leg.get("book_as")
        book = book if isinstance(book, dict) else {}
        market = book.get("market_name") or leg.get("market") \
            or leg.get("_market") or ""
        outcome = book.get("selection_desc") or leg.get("outcome") \
            or leg.get("_outcome") or ""
        specifier = book.get("specifier")
        if specifier is None:
            specifier = leg.get("specifier") or ""
        if (not market or not outcome) \
                and type(leg.get("key")) is str:
            parts = leg["key"].split("|")
            if len(parts) == 3:
                market = market or parts[0]
                specifier = specifier or parts[1]
                outcome = outcome or parts[2]
        try:
            market = booking_links.canonical_market_name(
                str(market), specifier=str(specifier),
                home=leg.get("home"), away=leg.get("away"))
        except Exception:
            market = str(market)
        out.append((str(leg.get("eventId")), str(market),
                    str(specifier), str(outcome)))
    return tuple(sorted(out))


def _suppress_identical(entry, other):
    """Identical leg set under a second name ships once (A9)."""
    if entry["legs"] and other["legs"] and \
            _identity(entry["legs"]) == _identity(other["legs"]):
        entry["empty_reason"] = (
            "identical leg set to %s; alias row shares one "
            "code with zero extra booking calls"
            % other["category"])
        entry["booked_surface"] = False
        entry["alias_of"] = other["category"]
        entry["primary_state"] = "alias"
        return True
    return False



def _parse_ko(value):
    """Kickoff as an aware datetime, or None. Naive wall time is
    Nigerian time and is stamped +01:00 before any comparison,
    never read as UTC."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(
                value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=WAT)
    try:
        return parsed.astimezone(WAT)
    except (OverflowError, ValueError):
        return None


def _leg_ev(leg):
    """Lower-bound expected value from recorded stamps only.
    Every stamped alias honoured, most conservative wins. No
    push correction, no point substitution, missing fails
    closed."""
    if not isinstance(leg, dict):
        return None
    values = []
    for key in ("lower_bound_ev", "lb_ev", "ev_lower_bound",
                "ev_lb"):
        value = _num(leg.get(key))
        if value is not None:
            values.append(value)
    return min(values) if values else None


def _clean_leg(leg):
    ev = _leg_ev(leg)
    return ev is not None and ev >= CLEAN_EV_FLOOR


def _basis_ok(leg, story):
    """Proven per-side pricing basis, in numbers, or no booking.
    Averages with no proven sample are not a basis and no price
    is borrowed from another family."""
    basis = leg.get("pricing_basis")
    if not isinstance(basis, dict) or basis.get("proven") is not True:
        return False
    for key in ("sample_home", "sample_away"):
        sample = basis.get(key)
        if isinstance(sample, bool) or not isinstance(sample, int) \
                or not 1 <= sample <= 10000:
            return False
    for key in ("rate_home", "rate_away"):
        rate = _num(basis.get(key))
        if rate is None or not 0.0 < rate <= 1000.0:
            return False
    if basis.get("opponent_adjusted") is not True:
        return False
    if basis.get("story") != story:
        return False
    if basis.get("eventId") != leg.get("eventId"):
        return False
    for key in ("provenance_home", "provenance_away"):
        text = basis.get(key)
        if type(text) is not str or not 10 <= len(text.strip()) <= 200 \
                or not text.isprintable():
            return False
    if story == "CARDS":
        referee = basis.get("referee_basis")
        if not ((type(referee) is str
                 and 10 <= len(referee.strip()) <= 200
                 and referee.isprintable())
                or basis.get("referee_not_used") is True):
            return False
    return True


def _honesty(entry, qualified_pool=None, cap=None):
    """Honesty figures from the legs shown, regenerated here so
    every surface prints the same numbers."""
    legs = entry.get("legs") or []
    joint = 1.0
    for leg in legs:
        chance = _num(leg.get("p_stats_win")) \
            if isinstance(leg, dict) else None
        if chance is None or not 0.0 <= chance <= 1.0:
            chance = 0.0
        joint *= chance
    combined = entry.get("combined_odds")
    entry["leg_count"] = len(legs)
    entry["joint_probability"] = round(joint, 6) if legs else None
    entry["one_in_n"] = (
        round(1.0 / joint, 2) if legs and joint > 0 else None)
    entry["implied_probability"] = (
        round(1.0 / combined, 6) if combined else None)
    entry["expected_value"] = (
        round(joint * combined - 1.0, 6)
        if legs and combined else None)
    if qualified_pool is not None:
        entry["qualified_pool"] = qualified_pool
    if cap is not None:
        entry["leg_cap"] = cap
    return entry


def _kickoff_split(senior, cfg, band, populate):
    """Peter median: row-eligible legs only, even midpoint.

    Eligible means the same guards the window rows apply, one
    leg per fixture, parseable kickoff. Returns split datetime,
    eligible legs with kickoffs normalised to Nigerian time,
    refused records and tie count."""
    eligible, refused = [], []
    candidates = [
        c for c in senior
        if c.get("story") in populate and not c.get("lean")
        and _stats.usable(c, band) and _stats.ranked_ok(c, cfg)]
    for leg in _stats._one_per_fixture(candidates):
        parsed = _parse_ko(leg.get("ko"))
        if parsed is None:
            refused.append({
                "eventId": leg.get("eventId"),
                "fixture": leg.get("fixture"),
                "reason": "missing or unparseable kickoff %r; "
                          "refused by name, enters neither "
                          "window row" % (leg.get("ko"),)})
            continue
        eligible.append(dict(leg, ko=parsed.isoformat()))
    times = sorted(_parse_ko(c["ko"]) for c in eligible)
    if not times:
        return None, eligible, refused, 0
    middle = len(times) // 2
    if len(times) % 2:
        split = times[middle]
    else:
        split = times[middle - 1] + (
            times[middle] - times[middle - 1]) / 2
    ties = sum(1 for value in times if value == split)
    return split, eligible, refused, ties


def _bookable_leg(leg):
    """Bookable pool gate judged on story and market identity
    together, so relabelling one field never bypasses it."""
    if not isinstance(leg, dict) or not leg.get("eventId"):
        return False
    story = str(leg.get("story") or "").strip().upper()
    book = leg.get("book_as")
    book = book if isinstance(book, dict) else {}
    market = str(book.get("market_name") or leg.get("market")
                 or leg.get("_market") or "")
    if not market and type(leg.get("key")) is str:
        market = leg["key"].split("|")[0]
    lowered = market.lower()
    if story == "PLAYER_SHOTS" or "player" in lowered:
        return False
    market_story = None
    for name in BASIS_STORIES:
        if name.lower().rstrip("s") in lowered:
            market_story = name
    if "booking" in lowered:
        market_story = "CARDS"
    basis_story = story if story in BASIS_STORIES else market_story
    if basis_story and not _basis_ok(leg, basis_story):
        return False
    if banned_direction(
            market,
            book.get("selection_desc") or leg.get("outcome")
            or leg.get("_outcome") or "",
            book.get("specifier") or leg.get("specifier") or ""):
        return False
    return not is_simulated_fixture(leg)


def _cap(value, default):
    """Lawful leg cap: plain integer 0 to 50, else default."""
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return max(0, min(50, value))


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
    cfg = dict(cfg) if isinstance(cfg, dict) else {}
    cfg_override_keys = sorted(str(k) for k in cfg)
    # Every leg cap validated 0 to 50 before any builder sees
    # cfg. Hostile shapes fall back to the named default and
    # never crash the board build or build a fifty-first leg.
    if "ladder_max" in cfg:
        cfg["ladder_max"] = _cap(cfg.get("ladder_max"), 20)
    if "max_legs" in cfg:
        cfg["max_legs"] = _cap(cfg.get("max_legs"), 40)
    if "nonsenior_max" in cfg:
        cfg["nonsenior_max"] = _cap(cfg.get("nonsenior_max"), 50)
    standing = cfg.get("standing")
    standing = dict(standing) if isinstance(standing, dict) else {}
    if "odds_max_legs" in standing:
        standing["odds_max_legs"] = _cap(
            standing.get("odds_max_legs"), 40)
    if "top_max" in standing:
        standing["top_max"] = min(20, _cap(standing.get("top_max"), 20))
    cfg["standing"] = standing
    if not isinstance(cfg.get("band"), dict):
        cfg.pop("band", None)
    if isinstance(cfg.get("min_played"), bool) or not isinstance(
            cfg.get("min_played"), (int, float)):
        cfg.pop("min_played", None)
    ruling_source = ("redacted: ruling input supplied, "
                     "grants nothing" if ruling else None)
    cfg.setdefault("min_played", DEFAULT_STATS["min_played"])
    band = dict(DEFAULT_BAND, **(cfg.pop("band", None) or {}))
    def _sound(c):
        return isinstance(c, dict) and c.get("eventId") \
            and _num(c.get("odds")) is not None \
            and _num(c.get("p_stats")) is not None \
            and _num(c.get("p_stats_win")) is not None
    raw_chosen = list(chosen or [])
    chosen = [dict(c, book_as=c.get("book_as")
                   if isinstance(c.get("book_as"), dict) else {})
              for c in raw_chosen if _sound(c)]
    # Census selected counts the uncapped supplied population
    # per story, including legs refused for missing chance.
    census_selected = {}
    for leg in raw_chosen:
        if isinstance(leg, dict) and leg.get("senior") \
                and not leg.get("thin"):
            story = str(leg.get("story") or "").strip().upper()
            census_selected[story] = census_selected.get(story, 0) + 1
    senior_all = [c for c in chosen if c.get("senior")]
    senior = [c for c in senior_all
              if not c.get("thin") and _bookable_leg(c)]
    if nonsenior_chosen is None:
        nonsenior_all = [c for c in chosen if not c.get("senior")]
    else:
        nonsenior_all = [c for c in nonsenior_chosen
                         if isinstance(c, dict) and c.get("eventId")]
    nonsenior = [c for c in nonsenior_all
                 if not c.get("thin") and _bookable_leg(c)]
    exclusion_records = _pool_exclusion_records(
        senior_all, cfg, band)
    exclusions = [r["line"] for r in exclusion_records]
    entries = []

    best, reason = _stats.build_best(
        senior, populate, cfg=cfg, band=band)
    best_entry = _entry("STATS_BEST", best, reason, booked=False)
    best_entry["pool_exclusions"] = exclusions
    best_entry["pool_exclusion_identities"] = exclusion_records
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
    for story in STORIES:
        legs, reason = _stats.build_story(
            senior, story, cfg=cfg, band=band)
        selected = census_selected.get(story, 0)
        if story == "PLAYER_SHOTS":
            # Peter, 1 Jan 2027: census-only named exception.
            # The row emits printed in the 63 with no code and
            # no link; selected player legs stay in census.
            entry = _entry("STATS_PLAYER_SHOTS", [],
                           PLAYER_EXCEPTION_REASON, booked=False)
            entry["census"] = {
                "selected": selected, "bookable": 0,
                "state": "census-only named exception"}
            entries.append(entry)
            continue
        if story in BASIS_STORIES:
            # Basis filter ran on the population before ranking
            # and cap, in _bookable_leg. Refused counts the
            # uncapped selected legs held out by that gate.
            kept = legs
            refused = selected - sum(
                1 for c in senior if c.get("story") == story)
            if not legs:
                reason = (
                    "pricing basis not proven first for %s: "
                    "per-side sample, opponent adjustment and "
                    "provenance in numbers are required before "
                    "booking; %d selected leg(s) counted in "
                    "census, Not publicly available at weight "
                    "zero, never borrowed from another family"
                    % (story.lower(), selected))
            elif refused:
                reason = (
                    "%s; %d leg(s) held out, pricing basis not "
                    "proven" % (reason, refused))
        if story == "CORNERS":
            if cfg.get("corners_enabled") is False:
                legs, reason = [], (
                    "corners explicit off value stops the row "
                    "by name; unset and explicit on price corners")
        entry = _entry("STATS_" + story, legs, reason,
                       booked=False)
        entry["census"] = {"selected": selected,
                           "bookable": len(legs)}
        if story == "CORNERS":
            # Failed proof bar governs the promoted label only
            # and never blocks booking.
            entry["proof_label"] = "not_promoted"
            entry["proof_tracked_not_gating"] = True
        if story in ("SHOTS",) + BASIS_STORIES:
            entry["proof_tracked_not_gating"] = True
        entry["booking_proof_reason"] = (
            "prints unbooked: journal and reload evidence has "
            "not been resolved for the family; shape-only "
            "proof grants nothing")
        entries.append(entry)
    for kind in _stats.GOALS_LADDER_KINDS:
        if legs_all is None:
            entry = _entry(
                kind, [],
                "analysed-leg population not supplied (legs_all "
                "absent); ladder not populated from Arbiter "
                "finals", booked=False)
            entries.append(_honesty(entry, qualified_pool=0, cap=20))
        else:
            clean = [
                dict(leg, book_as=leg.get("book_as")
                     if isinstance(leg.get("book_as"), dict)
                     else {})
                for leg in legs_all
                if isinstance(leg, dict) and _clean_leg(leg)
                and leg.get("senior") and not leg.get("thin")
                and _num(leg.get("odds")) is not None
                and _num(leg.get("p_stats")) is not None
                and _bookable_leg(leg)]
            qualified = sum(
                1 for leg in clean
                if _stats.is_ladder_market(leg, kind)
                and _stats.usable(leg, band)
                and _stats.ranked_ok(leg, cfg))
            legs, reason = _stats.build_market_ladder(
                clean, kind, cfg=cfg, band=band)
            entry = _entry(kind, legs, reason, booked=False)
            entries.append(_honesty(
                entry, qualified_pool=qualified,
                cap=int(cfg.get("ladder_max")
                        or _stats.LADDER_MAX)))
    pool = [leg for leg in _stats.standing_pool(
        senior, cfg=cfg, band=band, live=populate)
        if _clean_leg(leg)]
    legs, reason = _stats.build_top20(pool, cfg=cfg)
    top20 = _entry("STATS_TOP20", legs, reason, booked=False)
    _suppress_identical(top20, best_entry)
    entries.append(top20)
    # Clean target rows never take a below-floor leg; below
    # minus 21.8 percent belongs to Lottery only, labelled.
    target_pool = pool
    target_entries = {}
    for kind, target in (("STATS_ODDS100", 100),
                         ("STATS_ODDS1000", 1000)):
        legs, reason = _stats.build_target_odds(
            target_pool, kind, cfg=cfg)
        alias_top20 = False
        if not legs and top20["legs"] and reason and \
                "same" in reason and "STATS_TOP20" in reason \
                and all(_clean_leg(leg) for leg in top20["legs"]):
            # Imported builder empties an identical set; plumbing
            # restores it as alias of the earliest row, sourced
            # from imported Top 20 output, never recomputed.
            legs = list(top20["legs"])
            alias_top20 = True
        entry = _entry(kind, legs, reason, booked=False)
        if alias_top20:
            entry["alias_of"] = "STATS_TOP20"
            entry["primary_state"] = "alias"
        entry["target_odds"] = target
        entry["achieved_odds"] = entry["combined_odds"]
        achieved = entry["achieved_odds"]
        if achieved is not None and achieved < target:
            # Coordinator naming default under Peter delegation:
            # achieved band printed beside target, shortfall
            # named, never padded to the number.
            entry["name"] = (
                "%.2f odds achieved (target %d, shortfall %.2f)"
                % (achieved, target, target - achieved))
            entry["shortfall_reason"] = reason or (
                "qualified pool ran out below target")
        if entry["legs"]:
            entry["target_odds_explanation"] = (
                "Target %d odds is the slip name. Achieved odds "
                "%s are what the legs shown combine to. Neither "
                "number is a promise, not low-variance and not "
                "safe." % (target, achieved))
        else:
            entry["target_odds_explanation"] = (
                "Target %d odds not reached: no qualified legs, "
                "row ships lawful empty, never padded. Not "
                "low-variance and not safe." % target)
        _honesty(entry, qualified_pool=len(target_pool),
                 cap=int(_stats._standing(cfg)["odds_max_legs"]))
        target_entries[kind] = entry
        entries.append(entry)
    _suppress_identical(target_entries["STATS_ODDS1000"],
                        target_entries["STATS_ODDS100"])
    if not target_entries["STATS_ODDS1000"]["legs"]:
        entry = target_entries["STATS_ODDS1000"]
        if entry.get("alias_of"):
            entry["target_odds_explanation"] = (
                "Target 1000 odds is the slip name. Achieved "
                "odds are none because the leg set is identical "
                "to the 100 odds target and ships once. Neither "
                "number is a promise.")
        _honesty(entry, qualified_pool=len(target_pool),
                 cap=int(_stats._standing(cfg)["odds_max_legs"]))
    split, eligible, ko_refused, tie_count = _kickoff_split(
        senior, cfg, band, populate)
    for kind in ("MORNING_KO", "EVENING_KO"):
        if split is None:
            if not senior_all:
                reason = "no fixtures analysed; no median split"
            elif not senior:
                reason = ("all senior legs thin; no row-eligible "
                          "leg moves a split")
            else:
                reason = ("missing or unparseable kickoff on "
                          "every row-eligible leg; refused by "
                          "name, neither window row populated")
            legs = []
        else:
            legs, reason = _stats.build_ko(
                eligible, kind, split.isoformat(), populate,
                cfg=cfg, band=band)
        entry = _entry(kind, legs, reason, booked=False)
        entry["split_point_wat"] = (
            split.strftime("%Y-%m-%d %H:%M Nigerian time")
            if split else None)
        entry["median_population"] = len(eligible)
        entry["row_eligible_count"] = len(eligible)
        entry["tie_count"] = tie_count
        entry["kickoff_refused"] = ko_refused
        entries.append(_honesty(
            entry, qualified_pool=len(eligible),
            cap=int(cfg.get("max_legs") or _stats.DEFAULT_MAX)))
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
    entries.append(_honesty(
        ns_entry, qualified_pool=len(nonsenior), cap=50))
    price_legs = [dict(c, p_win=c["p_stats_win"],
                       p_hat=c["p_stats"], no_stats=False,
                       dog_or_draw=False)
                  for c in senior if not c.get("thin")]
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
    # One primary state per family 3 to 5 row, stamped in
    # plumbing so the 63 emit can place every row built with
    # no missing row and no padding. Identical non-empty sets
    # alias the earliest row; empty rows never alias.
    seen_identity = {}
    for entry in entries:
        kind = entry["category"]
        if kind in NATIVE_ROW:
            entry["native_row"] = NATIVE_ROW[kind]
            entry["board_position"] = 12 + NATIVE_ROW[kind]
        identity = _identity(entry["legs"]) if entry["legs"] else None
        if entry.get("legs"):
            ident = _identity(entry["legs"])
            earliest = seen_identity.get(ident)
            if earliest and earliest != kind:
                entry["alias_of"] = earliest
        if True:
            if kind == "STATS_PLAYER_SHOTS":
                entry["primary_state"] = "named_exception"
            elif entry.get("alias_of"):
                entry["primary_state"] = "alias"
            elif identity is not None and identity in seen_identity:
                entry["alias_of"] = seen_identity[identity]
                entry["primary_state"] = "alias"
            elif entry["legs"]:
                entry["primary_state"] = "bookable"
            else:
                entry["primary_state"] = "lawful_empty"
            if entry.get("primary_state") == "alias" \
                    and isinstance(entry.get("census"), dict):
                entry["census"] = dict(
                    entry["census"], bookable=0,
                    alias_of=entry.get("alias_of"))
            if "leg_count" not in entry:
                _honesty(entry)
        if identity is not None and identity not in seen_identity:
            seen_identity[identity] = kind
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
    # Both rows book through the caller with exact reload;
    # the generic artefact reason above already says so.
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
