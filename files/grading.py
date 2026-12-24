#!/usr/bin/env python3
"""GOAT AI settlement grading (ORACLE import item 5b).

The grading arithmetic is ORACLE's `tools/settlement/grading.py`, copied
VERBATIM into oracle_grading.py in this directory (HEAD 184ce80d, fetched
via the GitHub MCP read tool; the `ref` parameter accepts branches/tags
only, so the copy is from the default branch at that HEAD). This module is
the GOAT AI ADAPTER: it maps GOAT AI's 17 canonical market families onto
ORACLE's market-type vocabulary and converts ORACLE's Grade into the
(letter, profit_fraction, pnl) rows scoring.py needs.

ORACLE outcome vocabulary (kept verbatim, do not rename):
  outcome words: win / half-win / push / half-loss / loss
  letters:       W   / V        / P    / U        / L
  stake fractions: 1.0 / 0.5 / 0.0 / -0.5 / -1.0
Quarter lines split the stake across the two neighbouring lines
(half-win / half-loss); whole lines push; half lines cannot push.
An invalid line (not a multiple of 0.25) is refused with an explicit
reason, never guessed (oracle_grading.unsettled_reason).

DO NOT COPY from ORACLE: the TS `calibrationFeed.settlePick` (wrong on
Over 2.25 at exactly 2 goals -- it grades a push; the correct grade is
a HALF-LOSS (push + loss averages to -0.5), not a push and not a
half-win; see the test). ORACLE's grade_asian_total gets this right and
is what runs here. (Correction, 1 Dec 2026: this docstring used to say
"half-win" — the code and the test were always right; only the docstring
was wrong. The same error was in ORACLE's own docstrings at HEAD.)

Win Either Half uses ORACLE's `weh_home` / `weh_away` definition: the side
must OUTSCORE the opponent in the 1st half or in the 2nd half. The legacy
`grade_either_half` ("led at HT or at FT") is NOT used -- it mis-grades a
side that only wins the 2nd half and refunds a bet that lost.

Fair-odds / EV helpers (plan SS6 rule 25) are GOAT AI's own and live here
because the validator already asserts them: devig_1x2 (single de-vig only),
dnb_fair_odds, dc_fair_odds_from_1x2 (the DC de-vig x2 trap is tested in
tests/test_item5_grading.py), ev_edge in points.

Market-id grading (D-12, 10 Dec 2026): the grading rule travels with the
market, not with the family label. market_grade_key() derives a canonical
grade key from the pick's own market id/line (family + market shape); a
market whose key has no rule raises NoGradingRuleError -- it fails loudly,
never silently not_gradeable. A market WITH a rule but missing or
unparseable data (no specifier, no half-time score, corrupt line) still
returns not_gradeable with the reason: that is a data refusal, not a
missing rule. to_qualify is the same case (the rule exists; the tie
outcome is unavailable).
"""

import math
import importlib.util
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle_grading as og

# ORACLE letters, verbatim.
RESULT_LETTER = og.RESULT_LETTER
STAKE_FRACTION = {"win": 1.0, "half-win": 0.5, "push": 0.0,
                  "half-loss": -0.5, "loss": -1.0}
# Letters that count as decided (win/loss) for hit rate. Pushes are neither.
DECIDED_LETTERS = frozenset({"W", "L", "V", "U"})
SETTLED_LETTERS = frozenset({"W", "L", "P", "V", "U"})


class NoGradingRuleError(Exception):
    """A market has no grading rule (D-12).

    Raised (never returned as not_gradeable) when a market's grade key
    matches no rule. The scoring run must fail on this -- a new family or
    market shape cannot silently fall through with no grading branch.
    Carries the grade key and the pick's identity so the failure names
    the market that needs a rule.
    """


# Result-&-totals shape patterns, shared by market_grade_key() and the
# grade_goat_pick chain so the two can never disagree about which shape
# a pick is. (D-12: the key IS the rule lookup; a shape the key cannot
# resolve has no rule and must raise, not fall through.)
_R_AND_TOTALS_OR = re.compile(
    r"(Home|Away|Draw)(?: Team)? Or (Over|Under)\s+(?:X\.5|[\d.]+)")
_R_AND_TOTALS_DC = re.compile(
    r"(Home/Draw|Home/Away|Draw/Away)\s*(?:&|and)\s*(Over|Under)\s+([\d.]+)")
_R_AND_TOTALS_AND = re.compile(
    r"(Home|Draw|Away)\s*(?:&|and)\s*(Over|Under)\s+([\d.]+)")


_EXACT_NAME_FAMILY = {
    "1X2": "1x2", "Draw No Bet": "draw_no_bet",
    "Double Chance": "double_chance", "GG/NG": "btts",
    "Home O/U": "team_totals", "Away O/U": "team_totals",
    "Handicap": "handicap_3way", "Goal Bounds": "goal_bounds",
    "Home Team Total Corners": "corners",
    "Away Team Total Corners": "corners",
    "1st Half - Total": "halves", "2nd Half - Total": "halves",
    "1st Half - Over/Under": "halves", "2nd Half - Over/Under": "halves",
    "Home To Win Either Half": "halves", "Away To Win Either Half": "halves",
    "Home To Win Both Halves": "halves", "Away To Win Both Halves": "halves",
    # Booked-leg series (issue 455): booking files before the family
    # stamp carry bound name only; these names are unambiguous.
    "1st Half - Double Chance": "halves",
    "2nd Half - Double Chance": "halves",
    "1st H Res Or Match Res": "halves",
    "1st Half Result or Match Result": "halves",
    "Excluded Goals": "excluded_number_of_goals",
    "Excluded Number of Goals": "excluded_number_of_goals",
    "Over/Under": "totals",
}

def _resolve_family(pick):
    fam = pick.get("market_family")
    if fam == "excluded_goals":
        return "excluded_number_of_goals"
    if fam == "win_to_nil":
        # Win to nil is one clean-sheet shape (D-27); the register
        # family and the story name differ, the grading rule is the
        # clean-sheet branch below. Without this map a win-to-nil pick
        # resolved no grade key and raised instead of grading.
        return "clean_sheet"
    if fam in ("halves_double_chance", "half_double_chance"):
        return "halves"
    if fam and fam != "unknown":
        return fam
    # "unknown" is a missing family, not a family (13 Dec 2026: the
    # Overnight slip's legs were written market_family="unknown" while
    # their verdicts carried the real family, and scoring exited 2 on
    # a Goal Bounds leg whose rule exists). Resolve from the market
    # name below, exactly as for a null family; a name with no rule
    # still resolves None and fails loudly (D-12).
    market = str(pick.get("market") or "")
    if market.startswith("Both Halves Under"):
        return "both_halves"
    if market.startswith("Both Halves Over"):
        return "both_halves"
    return _EXACT_NAME_FAMILY.get(market)


def market_grade_key(pick):
    """Canonical grade key for one pick, from the pick's own market id/line.

    The key is the market's identity: its family plus the market shape
    that selects the grading rule (e.g. halves:dc:fh, result_and_totals:or,
    count:cards, excluded:home). The line/specifier is the rule's input,
    not part of the key. Returns None when the market has no grading
    rule -- the caller must raise NoGradingRuleError, never grade it as
    not_gradeable. A market WITH a rule but bad/missing data still gets
    its key here; the rule itself refuses the data with not_gradeable.
    """
    fam = _resolve_family(pick)
    market = str(pick.get("market") or "")
    outcome = str(pick.get("outcome") or "").strip()
    if not fam and market == "1X2":
        return "1x2"
    if not fam and market in ("1st Half - Total", "2nd Half - Total"):
        return "halves:totals:fh" if market.startswith("1st") else "halves:totals:sh"
    if fam == "excluded_goals":
        fam = "excluded_number_of_goals"
    if not fam and market == "Over/Under":
        # D-12 fallback: Tier 1 calibrated-pool legs can be tag-less,
        # but the exact full-time Over/Under market is unambiguously
        # totals. Half-scoped or otherwise named tag-less markets
        # still return None below and fail scoring loudly.
        return "totals"
    if fam == "team_totals":
        # D-27: half-scoped team totals grade from the half's team
        # goals (HT goals for 1H, FT-minus-HT for 2H), never the
        # full-time team goals.
        if "1st Half" in market:
            return "team_totals:fh"
        if "2nd Half" in market:
            return "team_totals:sh"
        return "team_totals"
    # All-markets pricing arms C (24 Dec 2026): half-scoped and
    # compound variants settle on their own scoreline shape, never on
    # the full-time branch their family name alone would select.
    if fam == "asian_handicap" and ("1st Half" in market
                                    or "2nd Half" in market):
        return "asian_handicap:fh" if "1st Half" in market \
            else "asian_handicap:sh"
    if fam == "handicap_3way" and ("1st Half" in market
                                   or "2nd Half" in market):
        return "handicap_3way:fh" if "1st Half" in market \
            else "handicap_3way:sh"
    if fam == "btts" and market in (
            "1st Half - GG/NG", "2nd Half - GG/NG",
            "1st/2nd Half GG/NG", "GG/NG 2+",
            "No Draw Both Teams To Score Y/N"):
        return "btts:variant"
    if "GG in Both Halves" in market:
        return "both_halves:gg"
    if fam in ("1x2", "double_chance", "draw_no_bet", "asian_handicap",
               "totals", "asian_totals", "btts",
               "second_half_goals", "goal_bounds", "handicap_3way",
               "to_qualify",
               # Phase 1 (10 Dec 2026): the four new families. Their
               # rules land in grade_goat_pick below, in this same
               # change — a family must never land rule-less (D-12:
               # scoring exits 2 on a market with no rule).
               "shots_on_target", "draw_or_btts", "anytime_goalscorer"):
        return fam
    if fam == "halves":
        if market in ("1st H Res Or Match Res",
                      "1st Half Result or Match Result"):
            return "halves:ht_or_ft"
        if "Win Both Halves" in market:
            return "halves:wbh"
        if "Win Either Half" in market:
            return "halves:weh"
        if "Double Chance" in market:
            if "1st Half" in market:
                return "halves:dc:fh"
            if "2nd Half" in market:
                return "halves:dc:sh"
            return None
        if "1X2" in market:
            # D-27: half-scoped 1X2 grades from the half-time score,
            # never as a half total.
            if "1st Half" in market:
                return "halves:1x2:fh"
            if "2nd Half" in market:
                return "halves:1x2:sh"
            return None
        if "1st Half" in market:
            return "halves:totals:fh"
        if "2nd Half" in market:
            return "halves:totals:sh"
        return None
    if fam == "both_halves":
        if "Under" in market:
            return "both_halves:under"
        if "Over" in market:
            return "both_halves:over"
        return None
    if fam == "corners":
        return "corners"
    if fam == "cards_shots_fouls_offsides":
        low = market.lower()
        if "card" in low or "booking" in low:
            return "count:cards"
        if "shot" in low:
            return ("count:sot" if ("on target" in low or "sot" in low)
                    else "count:shots")
        if "foul" in low:
            return "count:fouls"
        if "offside" in low:
            return "count:offsides"
        return None
    if fam == "excluded_number_of_goals":
        low = market.lower()
        if "1st half" in low or "first half" in low:
            return "excluded:first_half"
        if "2nd half" in low or "second half" in low:
            return "excluded:second_half"
        if market.endswith(" - Home"):
            return "excluded:home"
        if market.endswith(" - Away"):
            return "excluded:away"
        if market in ("Excluded Goals", "Excluded Number of Goals"):
            return "excluded:match"
        return None
    if fam == "result_and_totals":
        if _R_AND_TOTALS_OR.match(market) and outcome in ("Yes", "No"):
            return "result_and_totals:or"
        if _R_AND_TOTALS_DC.match(outcome):
            return "result_and_totals:dc_and"
        if _R_AND_TOTALS_AND.match(outcome):
            return "result_and_totals:and"
        return None
    if fam == "clean_sheet":
        # D-27: one family, the shape rides in the key (the variant
        # rides in the market name, like excluded_number_of_goals).
        if "Or Any Clean Sheet" in market:
            return "clean_sheet:or_any"
        if "Win to Nil" in market or "Win To Nil" in market:
            if "1st Half" in market or market.startswith("HT "):
                return "clean_sheet:win_to_nil:fh"
            if "2nd Half" in market:
                return "clean_sheet:win_to_nil:sh"
            return "clean_sheet:win_to_nil"
        if "Clean Sheet" in market:
            if "1st Half" in market:
                return "clean_sheet:team:fh"
            if "2nd Half" in market:
                return "clean_sheet:team:sh"
            return "clean_sheet:team"
        return None
    return None


def _no_rule(pick, key, detail):
    """Raise NoGradingRuleError naming the market that needs a rule."""
    raise NoGradingRuleError(
        "no grading rule for market (key=%r, family=%r, market=%r, "
        "outcome=%r, event=%r): %s -- a new market/family needs a "
        "grading rule before it can be scored (D-12)" % (
            key, pick.get("market_family"), pick.get("market"),
            pick.get("outcome"), pick.get("eventId"), detail))


def parse_line(line):
    """Parse and validate an Asian line. Returns float. Raises ValueError."""
    try:
        value = float(line)
    except (TypeError, ValueError):
        raise ValueError(f"invalid Asian line (not a number): {line!r}")
    if math.isnan(value) or math.isinf(value):
        raise ValueError(f"invalid Asian line (not finite): {line!r}")
    if not og.is_settleable_line(value):
        raise ValueError(
            f"invalid Asian line (not a whole/half/quarter line): {line!r} "
            "-- refuse to grade, never guess"
        )
    return value


def _pair(d):
    """(home, away) ints from a {'home':..,'away':..} dict, else None."""
    if not isinstance(d, dict):
        return None
    try:
        h, a = int(d["home"]), int(d["away"])
    except (KeyError, TypeError, ValueError):
        return None
    return (h, a)


def build_match_result(result_row):
    """oracle_grading.MatchResult from one results.json fixture row.

    Counts come from the match_details read in results_fetch.py; a count
    the feed did not supply stays None (never zero-filled) so the market
    is unsettleable with a reason instead of graded on a made-up 0.
    """
    counts = result_row.get("counts") or {}
    cards = counts.get("cards") or {}
    return og.MatchResult(
        home_goals=result_row["home_score"],
        away_goals=result_row["away_score"],
        home_goals_ht=result_row.get("ht_home"),
        away_goals_ht=result_row.get("ht_away"),
        corners=_pair(counts.get("corners")),
        shots_on_target=_pair(counts.get("sot")),
        corners_1h=_pair(counts.get("corners_1h")),
        cards=_pair(cards) if "home" in cards else None,
        cards_1h=(_pair({"home": cards.get("home_1h"), "away": cards.get("away_1h")})
                  if cards.get("home_1h") is not None else None),
        yellow=_pair(cards.get("yellow")),
        red=_pair(cards.get("red")),
        offsides=_pair(counts.get("offsides")),
        fouls=_pair(counts.get("fouls")),
        shots=_pair(counts.get("shots")),
        sot=_pair(counts.get("sot")),
        source=result_row.get("source", "unknown"),
    )


def _spec_value(specifier, key):
    if not specifier:
        return None
    m = re.search(rf"{re.escape(key)}=(-?[\d.]+)", str(specifier))
    return float(m.group(1)) if m else None


def _side_from_outcome(outcome):
    text = (outcome or "").strip()
    if text.startswith("Home"):
        return "home"
    if text.startswith("Away"):
        return "away"
    return None


def _digits_line(value):
    """1.5 -> '15', 2.5 -> '25', 0.5 -> '05' (ORACLE's x10/x100 convention)."""
    if value is None:
        return None
    if abs(value * 10 - round(value * 10)) < 1e-9:
        # Zero-pad: a half line is two digits ('05'), never one ('5').
        # oracle parse_total_line requires >= 2 digits, so '5' made every
        # 0.5-line leg unparseable (8 Dec 2026: 6 fh/sh Over 0.5 legs).
        return str(int(round(value * 10))).zfill(2)
    # Zero-pad to 3 digits as well: 0.25 -> '025' parses as 0.25 in the
    # oracle (len 3 -> n/100); '25' would parse as 2.5.
    return str(int(round(value * 100))).zfill(3)


def _grade_via_leg(market_type, mr, odds, line=None):
    """grade_leg wrapper -> GOAT AI grade dict.

    A leg the oracle cannot settle for lack of data returns
    not_gradeable with the oracle's reason. A leg the oracle has NO
    RULE for raises NoGradingRuleError (D-12): the missing rule must
    be added, never silently counted as ungradeable.
    """
    grade = og.grade_leg(market_type, mr, odds=odds, line=line)
    if grade is None:
        reason = og.unsettled_reason(market_type, mr, line)
        reason = reason or f"market type {market_type!r} has no grading rule"
        if "has no grading rule" in reason:
            raise NoGradingRuleError(
                "no grading rule for oracle market type %r: %s (D-12)"
                % (market_type, reason))
        return {"outcome": "not_gradeable", "outcome_word": None,
                "profit_fraction": None, "profit_units": None,
                "reason": reason}
    letter = og.RESULT_LETTER[grade.outcome]
    frac = STAKE_FRACTION[grade.outcome]
    pnl = grade.pnl
    if pnl is None and odds is not None:
        pnl = profit_units(frac, odds)
    return {"outcome": letter, "outcome_word": grade.outcome,
            "profit_fraction": frac, "profit_units": pnl,
            "reason": None}


def _not_gradeable(reason):
    return {"outcome": "not_gradeable", "outcome_word": None,
            "profit_fraction": None, "profit_units": None, "reason": reason}


def _half_score(mr, market):
    """(home, away) goals in the named half, else None.

    Second-half goals are full-time minus half-time. A missing or
    corrupt half-time score returns None so the caller refuses with a
    reason instead of grading a half market on the full-time score.
    """
    if mr.home_goals_ht is None or mr.away_goals_ht is None:
        return None
    if (mr.home_goals_ht < 0 or mr.away_goals_ht < 0
            or mr.home_goals_ht > mr.home_goals
            or mr.away_goals_ht > mr.away_goals):
        return None
    if "1st Half" in market or market.startswith("HT "):
        return mr.home_goals_ht, mr.away_goals_ht
    if "2nd Half" in market:
        return (mr.home_goals - mr.home_goals_ht,
                mr.away_goals - mr.away_goals_ht)
    return None


def _win_loss(won, odds):
    word = "win" if won else "loss"
    frac = STAKE_FRACTION[word]
    return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
            "profit_fraction": frac,
            "profit_units": profit_units(frac, odds)
            if odds is not None else None,
            "reason": None}


def grade_goat_pick(pick, result_row):
    """Grade one GOAT AI selection against one results.json fixture row.

    Returns {"outcome": W/V/P/U/L | "not_gradeable" | "no_result",
             "outcome_word": ..., "profit_fraction": ..., "profit_units": ...,
             "reason": ...}. A fixture with no result is "no_result";
    a market with a rule but no data is "not_gradeable" with the reason.

    Raises NoGradingRuleError for a market with no grading rule (D-12):
    a new family or market shape must get a rule before it can be scored,
    so it fails loudly instead of going silently ungradeable. Never
    guesses: data refusals (missing specifier, missing half-time score,
    unparseable line, to_qualify's missing tie outcome) still return
    not_gradeable with the reason.
    """
    if result_row is None:
        return {"outcome": "no_result", "outcome_word": None,
                "profit_fraction": None, "profit_units": None,
                "reason": "no final result fetched for this fixture"}
    mr = build_match_result(result_row)
    odds = pick.get("odds")
    fam = _resolve_family(pick)
    market = str(pick.get("market") or "")
    outcome = str(pick.get("outcome") or "").strip()
    spec = pick.get("specifier") or ""
    if fam is None:
        # F-254 (10 Dec 2026): Tier-1 synthetic legs were written with
        # market_family null (market "Over/Under", market_id 18,
        # outcome "Over X.5", specifier "total=X.5") — everything needed
        # to grade them as totals, but the null family fell through to
        # not_gradeable and the 3-odds slip stayed "pending" on the
        # 9 Dec board although every result was known. Market 18 IS the
        # totals market, so a null-family leg on it with an Over/Under
        # X.5 outcome grades as totals. This also grades already-written
        # boards; new legs carry market_family "totals" from
        # _tier1_synthetic_leg. Anything else stays not_gradeable —
        # the fallback never guesses a family.
        if (str(pick.get("market_id")) == "18"
                and re.match(r"^(Over|Under) \d+(\.\d+)?$", outcome)):
            fam = "totals"
        else:
            fam = _resolve_family(pick)
    if fam == "excluded_goals":
        fam = "excluded_number_of_goals"
    try:
        # D-12: the market's grade key is resolved FIRST. A market with
        # no rule fails loudly here, before any branch can return it as
        # silently not_gradeable. The key is resolved from the
        # RESOLVED family (fam), not the pick's raw family: the F-254
        # fallback above sets fam="totals" for a null-family market-18
        # leg, and D-12 landed after F-254 — resolving from the pick
        # would see family None, return no key, and raise on a leg
        # the fallback had just identified. Passing fam through keeps
        # D-12's loud failure for genuinely rule-less markets (a
        # null-family leg on any other market still resolves no key)
        # while the fallback keeps working.
        # Handicap family labels drift by story (RESULT_HANDICAP maps
        # to handicap_3way even for an Asian line). The specifier
        # shape is settlement truth: hcp=x:y is three-way, hcp=<number>
        # is Asian. Route by shape so neither label mis-grades.
        if fam in ("asian_handicap", "handicap_3way") \
                and "handicap" in market.lower():
            # Historical picks may carry no specifier; the outcome
            # label then carries the shape, (0:3) three-way against
            # (+1.0) Asian.
            if re.search(r"hcp=\d+\s*:\s*\d+", str(spec)) or re.search(
                    r"\(\d+\s*:\s*\d+\)", str(outcome)):
                fam = "handicap_3way"
            elif re.search(r"hcp=[+-]?\d", str(spec)) or re.search(
                    r"\([+-]\d", str(outcome)):
                fam = "asian_handicap"
        key = market_grade_key({**pick, "market_family": fam})
        if key is None:
            _no_rule(pick, key, "market shape matches no grading rule")
        if fam == "1x2":
            mt = {"Home": "home", "Draw": "draw", "Away": "away"}.get(outcome)
            if mt is None:
                return _not_gradeable(f"unparseable 1X2 outcome: {outcome!r}")
            return _grade_via_leg(mt, mr, odds)
        if fam == "double_chance":
            mt = {"Home or Draw": "dc_1x", "Home or Away": "dc_12",
                  "Draw or Away": "dc_x2"}.get(outcome)
            if mt is None:
                return _not_gradeable(f"unparseable DC outcome: {outcome!r}")
            return _grade_via_leg(mt, mr, odds)
        if fam == "draw_no_bet":
            side = _side_from_outcome(outcome)
            if side is None:
                return _not_gradeable(f"unparseable DNB outcome: {outcome!r}")
            return _grade_via_leg(f"dnb_{side}", mr, odds)
        if fam == "asian_handicap":
            hcp = _spec_value(spec, "hcp")
            if hcp is None:
                return _not_gradeable(f"AH pick without hcp specifier: {spec!r}")
            side = _side_from_outcome(outcome)
            if side is None:
                return _not_gradeable(f"unparseable AH outcome: {outcome!r}")
            # Bookie hcp is the HOME handicap: Away line is -hcp.
            line = hcp if side == "home" else -hcp
            if not og.is_settleable_line(line):
                return _not_gradeable(
                    f"AH line {line} is not a whole/half/quarter line -- feed bug, refusing to guess")
            _score = (mr.home_goals, mr.away_goals)
            if "1st Half" in market or "2nd Half" in market:
                _score = _half_score(mr, market)
                if _score is None:
                    return _not_gradeable(
                        "half Asian handicap needs a sound half-time "
                        "score")
            goals_for = _score[0] if side == "home" else _score[1]
            goals_against = _score[1] if side == "home" else _score[0]
            word = og.grade_asian_handicap(goals_for, goals_against, line)
            if word is None:
                return _not_gradeable(f"AH line {line} could not be graded")
            frac = STAKE_FRACTION[word]
            return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
                    "profit_fraction": frac,
                    "profit_units": profit_units(frac, odds) if odds is not None else None,
                    "reason": None}
        if fam in ("totals", "asian_totals") or key == "totals":
            total = _spec_value(spec, "total")
            if total is None:
                return _not_gradeable(f"totals pick without total specifier: {spec!r}")
            side = "over" if outcome.startswith("Over") else ("under" if outcome.startswith("Under") else None)
            if side is None:
                return _not_gradeable(f"unparseable totals outcome: {outcome!r}")
            if not og.is_settleable_line(total):
                return _not_gradeable(
                    f"totals line {total} is not a whole/half/quarter line -- feed bug, refusing to guess")
            word = og.grade_asian_total(mr.home_goals + mr.away_goals, total, side)
            if word is None:
                return _not_gradeable(f"totals line {total} could not be graded")
            frac = STAKE_FRACTION[word]
            return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
                    "profit_fraction": frac,
                    "profit_units": profit_units(frac, odds) if odds is not None else None,
                    "reason": None}
        if fam == "team_totals":
            if key in ("team_totals:fh", "team_totals:sh"):
                # D-27: half-scoped team totals grade from the half's
                # team goals via the oracle's fh_/sh_ team legs (the
                # oracle grades the stripped base on the half score; a
                # missing HT score is not_gradeable).
                total = _spec_value(spec, "total")
                if total is None:
                    return _not_gradeable(f"team-total pick without total specifier: {spec!r}")
                side = "over" if outcome.startswith("Over") else ("under" if outcome.startswith("Under") else None)
                if side is None:
                    return _not_gradeable(f"unparseable team-total outcome: {outcome!r}")
                tside = "home" if "Home" in market else ("away" if "Away" in market else None)
                if tside is None:
                    return _not_gradeable(f"team-total market does not name a side: {market!r}")
                prefix = "fh_" if key == "team_totals:fh" else "sh_"
                leg = f"{prefix}team_{tside}_{side}{_digits_line(total)}"
                return _grade_via_leg(leg, mr, odds, line=total)
            total = _spec_value(spec, "total")
            if total is None:
                return _not_gradeable(f"team total pick without total specifier: {spec!r}")
            side = "over" if outcome.startswith("Over") else ("under" if outcome.startswith("Under") else None)
            if side is None:
                return _not_gradeable(f"unparseable team-total outcome: {outcome!r}")
            team_goals = mr.home_goals if "Home" in market else (mr.away_goals if "Away" in market else None)
            if team_goals is None:
                return _not_gradeable(f"team-total market does not name a side: {market!r}")
            if not og.is_settleable_line(total):
                return _not_gradeable(
                    f"team-total line {total} is not a whole/half/quarter line -- feed bug, refusing to guess")
            word = og.grade_asian_total(team_goals, total, side)
            if word is None:
                return _not_gradeable(f"team-total line {total} could not be graded")
            frac = STAKE_FRACTION[word]
            return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
                    "profit_fraction": frac,
                    "profit_units": profit_units(frac, odds) if odds is not None else None,
                    "reason": None}
        if fam == "btts":
            if market in ("1st Half - GG/NG", "2nd Half - GG/NG"):
                _score = _half_score(mr, market)
                if _score is None:
                    return _not_gradeable(
                        "half GG/NG needs a sound half-time score")
                if outcome not in ("Yes", "No"):
                    return _not_gradeable(
                        f"unparseable half GG/NG outcome: {outcome!r}")
                _both = _score[0] >= 1 and _score[1] >= 1
                return _win_loss(_both if outcome == "Yes"
                                 else not _both, odds)
            if market == "1st/2nd Half GG/NG":
                _h1 = _half_score(mr, "1st Half")
                _h2 = _half_score(mr, "2nd Half")
                if _h1 is None or _h2 is None:
                    return _not_gradeable(
                        "1st/2nd Half GG/NG needs a sound half-time "
                        "score")
                _shape = "%s/%s" % (
                    "Yes" if _h1[0] >= 1 and _h1[1] >= 1 else "No",
                    "Yes" if _h2[0] >= 1 and _h2[1] >= 1 else "No")
                if outcome not in ("Yes/Yes", "Yes/No", "No/Yes",
                                   "No/No"):
                    return _not_gradeable(
                        f"unparseable 1st/2nd Half GG/NG outcome: "
                        f"{outcome!r}")
                return _win_loss(outcome == _shape, odds)
            if market == "GG/NG 2+":
                # Both teams score at least twice, never plain BTTS.
                if outcome not in ("Yes", "No"):
                    return _not_gradeable(
                        f"unparseable GG/NG 2+ outcome: {outcome!r}")
                _both2 = mr.home_goals >= 2 and mr.away_goals >= 2
                return _win_loss(_both2 if outcome == "Yes"
                                 else not _both2, odds)
            if market == "No Draw Both Teams To Score Y/N":
                if outcome not in ("Yes", "No"):
                    return _not_gradeable(
                        f"unparseable No Draw BTTS outcome: "
                        f"{outcome!r}")
                _yes = (mr.home_goals >= 1 and mr.away_goals >= 1
                        and mr.home_goals != mr.away_goals)
                return _win_loss(_yes if outcome == "Yes"
                                 else not _yes, odds)
            side = {"Yes": "btts_yes", "No": "btts_no"}.get(outcome)
            if side is None:
                return _not_gradeable(f"unparseable BTTS outcome: {outcome!r}")
            return _grade_via_leg(side, mr, odds)
        if fam == "draw_or_btts":
            # Phase 1 (10 Dec 2026): "Draw Or GG/NG" Yes is the UNION
            # the book prices — draw OR both teams score (P(Yes) =
            # P(draw) + P(BTTS) - P(draw AND BTTS) from the one exact
            # grid). Graded mechanically from the FT scoreline; No is
            # the complement. No line, no push. A 0-0 Yes wins (it is
            # a draw); a 2-0 Yes loses (neither a draw nor BTTS).
            if outcome not in ("Yes", "No"):
                return _not_gradeable(
                    f"unparseable draw-or-btts outcome: {outcome!r}")
            is_draw = mr.home_goals == mr.away_goals
            both_scored = mr.home_goals >= 1 and mr.away_goals >= 1
            won = (is_draw or both_scored) if outcome == "Yes" else not (is_draw or both_scored)
            word = "win" if won else "loss"
            frac = STAKE_FRACTION[word]
            return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
                    "profit_fraction": frac,
                    "profit_units": profit_units(frac, odds) if odds is not None else None,
                    "reason": None}
        if fam == "halves":
            if market in ("1st H Res Or Match Res",
                          "1st Half Result or Match Result"):
                # Sportradar market 1179. Payload marketGuide:
                # "Predict the winning outcome of the 1st Half
                # or Full Time. Only one prediction has to occur
                # for the bet to be a winner." Outcome X wins
                # when the half-time result is X or the
                # full-time result is X. This is not win either
                # half: leading at half-time or full-time is the
                # test, outscoring in the second half alone is
                # not. A missing half-time score is
                # not_gradeable, never graded from full time.
                if outcome not in ("Home", "Draw", "Away"):
                    return _not_gradeable(
                        f"unparseable 1st Half Result or Match "
                        f"Result outcome: {outcome!r}")
                if mr.home_goals_ht is None or mr.away_goals_ht is None:
                    return _not_gradeable(
                        "1st Half Result or Match Result needs "
                        "the half-time score")
                if (mr.home_goals_ht < 0 or mr.away_goals_ht < 0
                        or mr.home_goals_ht > mr.home_goals
                        or mr.away_goals_ht > mr.away_goals):
                    return _not_gradeable(
                        "half-time score exceeds the full-time "
                        "score -- corrupt data, refusing to guess")

                def _res(home, away):
                    return ("Home" if home > away else
                            "Away" if away > home else "Draw")
                won = (_res(mr.home_goals_ht, mr.away_goals_ht)
                       == outcome
                       or _res(mr.home_goals, mr.away_goals)
                       == outcome)
                word = "win" if won else "loss"
                frac = STAKE_FRACTION[word]
                return {"outcome": og.RESULT_LETTER[word],
                        "outcome_word": word,
                        "profit_fraction": frac,
                        "profit_units": profit_units(frac, odds)
                        if odds is not None else None,
                        "reason": None}
            if "Win Both Halves" in market:
                side = "home" if market.startswith("Home") else ("away" if market.startswith("Away") else None)
                if side is None or outcome not in ("Yes", "No"):
                    return _not_gradeable(f"unparseable Win Both Halves market: {market!r}")
                graded = _grade_via_leg(f"wbh_{side}", mr, odds)
                if outcome == "No" and graded.get("outcome") in ("W", "L"):
                    won = graded["outcome"] == "L"
                    graded = {**graded, "outcome": "W" if won else "L",
                              "profit_fraction": (odds - 1) if won and odds else (-1 if not won else None),
                              "profit_units": (odds - 1) if won and odds else (-1 if not won else None)}
                return graded
            if "Win Either Half" in market:
                side = "home" if market.startswith("Home") else ("away" if market.startswith("Away") else None)
                if side is None:
                    return _not_gradeable(f"unparseable Win Either Half market: {market!r}")
                # ORACLE weh_*: outscore in EITHER half (not "led at HT or FT").
                return _grade_via_leg(f"weh_{side}", mr, odds)
            if "Double Chance" in market:
                # 2nd Half Double Chance (14 legs on 8 Dec 2026): a DC pick
                # has no total specifier, so it must be graded BEFORE the
                # totals path demands one. The oracle settles dc_1x/dc_12/
                # dc_x2, and the sh_/fh_ prefix selects the half score.
                dc = {"Home or Draw": "dc_1x", "Home or Away": "dc_12",
                      "Draw or Away": "dc_x2"}.get(outcome)
                if dc is None:
                    return _not_gradeable(
                        f"unparseable halves DC outcome: {outcome!r}")
                prefix = ("fh_" if "1st Half" in market else
                          "sh_" if "2nd Half" in market else None)
                if prefix is None:
                    _no_rule(pick, key,
                             f"halves DC market is neither 1st nor 2nd half: "
                             f"{market!r}")
                return _grade_via_leg(f"{prefix}{dc}", mr, odds)
            if "1X2" in market:
                # D-27: half-scoped 1X2 grades from the half-time score
                # via the oracle's fh_/sh_ prefix legs (home/draw/away).
                # A missing HT score is not_gradeable, never graded
                # from the FT score.
                mt = {"Home": "home", "Draw": "draw", "Away": "away"}.get(outcome)
                if mt is None:
                    return _not_gradeable(f"unparseable halves 1X2 outcome: {outcome!r}")
                prefix = ("fh_" if "1st Half" in market else
                          "sh_" if "2nd Half" in market else None)
                if prefix is None:
                    _no_rule(pick, key,
                             f"halves 1X2 market is neither 1st nor 2nd half: "
                             f"{market!r}")
                return _grade_via_leg(f"{prefix}{mt}", mr, odds)
            total = _spec_value(spec, "total")
            if total is None:
                return _not_gradeable(f"halves pick without total specifier: {spec!r}")
            side = "over" if outcome.startswith("Over") else ("under" if outcome.startswith("Under") else None)
            if side is None:
                return _not_gradeable(f"unparseable halves outcome: {outcome!r}")
            prefix = "fh_" if "1st Half" in market else ("sh_" if "2nd Half" in market else None)
            if prefix is None:
                _no_rule(pick, key,
                         f"halves market is neither 1st nor 2nd half: {market!r}")
            return _grade_via_leg(f"{prefix}{side}{_digits_line(total)}", mr, odds, line=total)
        if fam == "clean_sheet":
            # D-27: Yes only (like BTTS Yes only); the No side is never
            # priced. Or-Any combos grade directly from the FT score
            # (the oracle has no union leg for them); the rest route
            # through the oracle's cs_/wtn_ legs, whose fh_/sh_
            # prefixes grade the half score (a missing HT score is
            # not_gradeable, never graded from the FT score).
            if outcome != "Yes":
                return _not_gradeable(
                    f"Clean Sheet No is not priced (Yes only): {market!r}")
            side = "home" if "Home" in market else ("away" if "Away" in market else None)
            if key == "clean_sheet:or_any":
                if "Draw Or" in market:
                    won = (mr.home_goals == mr.away_goals
                           or mr.home_goals == 0 or mr.away_goals == 0)
                elif side is None:
                    return _not_gradeable(
                        f"unparseable Or-Any-Clean-Sheet market: {market!r}")
                elif side == "home":
                    won = (mr.home_goals > mr.away_goals
                           or mr.home_goals == 0 or mr.away_goals == 0)
                else:
                    won = (mr.away_goals > mr.home_goals
                           or mr.home_goals == 0 or mr.away_goals == 0)
                word = "win" if won else "loss"
                frac = STAKE_FRACTION[word]
                return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
                        "profit_fraction": frac,
                        "profit_units": profit_units(frac, odds) if odds is not None else None,
                        "reason": None}
            if side is None:
                return _not_gradeable(
                    f"clean-sheet market does not name a side: {market!r}")
            _CS_LEG = {
                "clean_sheet:team": "cs_%s",
                "clean_sheet:team:fh": "cs_1h_%s",
                "clean_sheet:team:sh": "sh_cs_%s",
                "clean_sheet:win_to_nil": "wtn_%s",
                "clean_sheet:win_to_nil:fh": "fh_wtn_%s",
                "clean_sheet:win_to_nil:sh": "sh_wtn_%s",
            }
            _tmpl = _CS_LEG.get(key)
            if _tmpl is None:
                _no_rule(pick, key,
                         f"clean-sheet shape matches no grading rule: {market!r}")
            return _grade_via_leg(_tmpl % side, mr, odds)
        if fam == "second_half_goals":
            # 2nd-half goals = FT minus HT (closes F-239; 8 legs on 8 Dec
            # 2026). Needs the HT score: without it the 2nd-half goals are
            # unknowable and the leg stays not_gradeable, never graded
            # from the FT score alone.
            if mr.home_goals_ht is None or mr.away_goals_ht is None:
                return _not_gradeable(
                    "second-half goals need the half-time score")
            if (mr.home_goals_ht < 0 or mr.away_goals_ht < 0
                    or mr.home_goals_ht > mr.home_goals
                    or mr.away_goals_ht > mr.away_goals):
                # A half-time score above the full-time score is corrupt
                # data; grading it off FT-HT arithmetic would silently
                # mis-grade. Fail closed.
                return _not_gradeable(
                    "half-time score exceeds the full-time score -- corrupt data, refusing to guess")
            total = _spec_value(spec, "total")
            if total is None:
                return _not_gradeable(
                    f"second-half-goals pick without total specifier: {spec!r}")
            direction = ("over" if outcome.startswith("Over") else
                         "under" if outcome.startswith("Under") else None)
            if direction is None:
                return _not_gradeable(
                    f"unparseable second-half-goals outcome: {outcome!r}")
            return _grade_via_leg(
                f"sh_{direction}{_digits_line(total)}", mr, odds, line=total)
        if "GG in Both Halves" in market:
            _h1 = _half_score(mr, "1st Half")
            _h2 = _half_score(mr, "2nd Half")
            if _h1 is None or _h2 is None:
                return _not_gradeable(
                    "GG in Both Halves needs a sound half-time score")
            if outcome not in ("Yes", "No"):
                return _not_gradeable(
                    f"unparseable GG in Both Halves outcome: "
                    f"{outcome!r}")
            _yes = (_h1[0] >= 1 and _h1[1] >= 1
                    and _h2[0] >= 1 and _h2[1] >= 1)
            return _win_loss(_yes if outcome == "Yes" else not _yes,
                             odds)
        if fam == "both_halves":
            total = _spec_value(spec, "total")
            if total is None:
                return _not_gradeable(f"both-halves pick without total specifier: {spec!r}")
            direction = "under" if "Under" in market else ("over" if "Over" in market else None)
            if direction is None:
                _no_rule(pick, key, f"unparseable Both Halves market: {market!r}")
            selected = {"Yes": "yes", "No": "no"}.get(outcome)
            if selected is None:
                return _not_gradeable(f"unparseable Both Halves outcome: {outcome!r}")
            return _grade_via_leg(f"bh_{direction}{_digits_line(total)}_{selected}", mr, odds)
        if fam == "corners":
            total = _spec_value(spec, "total")
            if total is None:
                m = re.search(r"Over\s+([\d.]+)|Under\s+([\d.]+)", outcome)
                total = float(m.group(1) or m.group(2)) if m else None
            if total is None:
                return _not_gradeable(f"corners pick without a line: {market!r} {outcome!r}")
            side = "over" if "Over" in outcome else ("under" if "Under" in outcome else None)
            if side is None:
                return _not_gradeable(f"unparseable corners outcome: {outcome!r}")
            scope = "_home" if "Home" in market else ("_away" if "Away" in market else "")
            return _grade_via_leg(f"corners{scope}_{side}_{_digits_line(total)}".replace(".", "_"),
                                  mr, odds, line=total)
        if fam == "cards_shots_fouls_offsides":
            total = _spec_value(spec, "total")
            if total is None:
                m = re.search(r"Over\s+([\d.]+)|Under\s+([\d.]+)", outcome)
                total = float(m.group(1) or m.group(2)) if m else None
            if total is None:
                return _not_gradeable(f"count pick without a line: {market!r} {outcome!r}")
            side = "over" if "Over" in outcome else ("under" if "Under" in outcome else None)
            if side is None:
                return _not_gradeable(f"unparseable count outcome: {outcome!r}")
            stat = None
            low = market.lower()
            if "card" in low or "booking" in low:
                stat = "cards"
            elif "shot" in low:
                stat = "sot" if ("on target" in low or "sot" in low) else "shots"
            elif "foul" in low:
                stat = "fouls"
            elif "offside" in low:
                stat = "offsides"
            if stat is None:
                _no_rule(pick, key,
                         f"count market has no recognised stat: {market!r}")
            scope = "_home" if "Home" in market else ("_away" if "Away" in market else "")
            return _grade_via_leg(f"{stat}{scope}_{side}_{_digits_line(total)}".replace(".", "_"),
                                  mr, odds, line=total)
        if fam == "shots_on_target":
            # Phase 1 (10 Dec 2026): SoT Over/Under, match total or
            # team scope, graded on the result feed's counts.sot pair
            # via the oracle's sot count legs — the same construction
            # as the count branch above (verified: sot_home_over_35,
            # sot_over_85 settle). A fixture whose feed carries no SoT
            # count stays not_gradeable, never graded on a made-up 0.
            # Whole lines push through the oracle, like totals.
            total = _spec_value(spec, "total")
            if total is None:
                m = re.search(r"Over\s+([\d.]+)|Under\s+([\d.]+)", outcome)
                total = float(m.group(1) or m.group(2)) if m else None
            if total is None:
                return _not_gradeable(
                    f"shots-on-target pick without a line: {market!r} {outcome!r}")
            side = "over" if "Over" in outcome else ("under" if "Under" in outcome else None)
            if side is None:
                return _not_gradeable(
                    f"unparseable shots-on-target outcome: {outcome!r}")
            scope = "_home" if "Home" in market else ("_away" if "Away" in market else "")
            return _grade_via_leg(f"sot{scope}_{side}_{_digits_line(total)}".replace(".", "_"),
                                  mr, odds, line=total)
        if fam == "goal_bounds":
            m = re.search(r"(Home|Away)?\s*(\d+)\s*-\s*(\d+)\+?", outcome)
            if not m:
                return _not_gradeable(
                    f"goal-bounds range is ambiguous from the recorded outcome text {outcome!r} -- never guessed")
            scope = {"Home": "home", "Away": "away"}.get(m.group(1), "match")
            lo, hi = int(m.group(2)), int(m.group(3))
            return _grade_via_leg(f"gb_{scope}_{lo}_{hi}", mr, odds)
        if fam == "result_and_totals":
            # Bookie "Result & Total Goals" is an AND: side wins AND total.
            # The side is a plain result (Home/Draw/Away) or a double
            # chance (Home/Draw = 1X, Home/Away = 12, Draw/Away = X2).
            # (F-234: the old regex only accepted a plain side, so the
            # three "Double Chance & Total" legs on 7 Dec 2026 stayed
            # unscored.)
            # OR markets: "X Team Or Over/Under X.5" with outcome Yes/No.
            # The side wins OR the total clears/fails the line (a union).
            # Graded mechanically here; whether such picks may be SELECTED
            # at all is the open rule-17 decision (F-241) -- this branch
            # does not decide it.
            m_or = _R_AND_TOTALS_OR.match(market)
            if m_or and outcome in ("Yes", "No"):
                total = _spec_value(spec, "total")
                if total is None:
                    return _not_gradeable(
                        f"OR market without total specifier: {spec!r}")
                if not og.is_half(total):
                    # A union is strictly W/L only on a half line. On a
                    # whole (or quarter) line the total leg can push, so
                    # the union/No settlement is undefined -- fail closed
                    # instead of complementing a pushable union.
                    return _not_gradeable(
                        f"OR market needs a half line (unions can push on whole lines): {spec!r}")
                side = m_or.group(1).lower()
                direction = m_or.group(2).lower()
                g = _grade_via_leg(
                    f"{side}_or_{direction}{_digits_line(total)}",
                    mr, odds, line=total)
                if g["outcome"] == "not_gradeable":
                    return g
                if outcome == "Yes":
                    return g
                # "No" is the complement of the union: neither condition held.
                flipped = {"W": "L", "L": "W"}.get(g["outcome"])
                if flipped is None:
                    return _not_gradeable(
                        f"OR No market graded {g['outcome']} -- cannot complement")
                word = "win" if flipped == "W" else "loss"
                frac = STAKE_FRACTION[word]
                return {"outcome": flipped, "outcome_word": word,
                        "profit_fraction": frac,
                        "profit_units": profit_units(frac, odds) if odds is not None else None,
                        "reason": None}
            m_dc = _R_AND_TOTALS_DC.match(outcome)
            if m_dc:
                won_side = {
                    "Home/Draw": mr.home_goals >= mr.away_goals,
                    "Home/Away": mr.home_goals != mr.away_goals,
                    "Draw/Away": mr.home_goals <= mr.away_goals,
                }[m_dc.group(1)]
                line = float(m_dc.group(3))
                total = mr.home_goals + mr.away_goals
                won_total = total > line if m_dc.group(2) == "Over" else total < line
                word = "win" if (won_side and won_total) else "loss"
                frac = STAKE_FRACTION[word]
                return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
                        "profit_fraction": frac,
                        "profit_units": profit_units(frac, odds) if odds is not None else None,
                        "reason": None}
            m = _R_AND_TOTALS_AND.match(outcome)
            if not m:
                _no_rule(pick, key,
                         f"result-and-totals outcome not parseable as side AND total: {outcome!r}")
            side = m.group(1).lower()
            won_side = {"home": mr.home_goals > mr.away_goals,
                        "away": mr.away_goals > mr.home_goals,
                        "draw": mr.home_goals == mr.away_goals}[side]
            line = float(m.group(3))
            total = mr.home_goals + mr.away_goals
            won_total = total > line if m.group(2) == "Over" else total < line
            word = "win" if (won_side and won_total) else "loss"
            frac = STAKE_FRACTION[word]
            return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
                    "profit_fraction": frac,
                    "profit_units": profit_units(frac, odds) if odds is not None else None,
                    "reason": None}
        if fam == "handicap_3way":
            # 3-way handicap (market 14 "Handicap", F-235): the (h:a) in
            # the outcome label is a starting score added to the FT
            # scoreline; Home/Draw/Away is then decided on the adjusted
            # score. No push: Draw (h:a) is a payable third outcome, not
            # a refund. The handicap rides in the outcome label
            # ("Away (0:2)") and in the market desc; the pick specifier
            # is driver-dependent (hcp=3:0 vs "") so the outcome text is
            # the reliable source. When a specifier IS present it must
            # agree with the outcome label, else the record is
            # contradictory and the leg is refused, never guessed.
            m = re.match(r"\s*(Home|Draw|Away)\s*\((\d+):(\d+)\)\s*$", outcome)
            if not m:
                return _not_gradeable(
                    f"unparseable handicap_3way outcome: {outcome!r}")
            side = m.group(1).lower()
            hcp_home, hcp_away = int(m.group(2)), int(m.group(3))
            if spec:
                # _spec_value only parses "hcp=<number>"; the 3-way form
                # is "hcp=h:a", so parse it directly here.
                hm = re.search(r"hcp=(\d+):(\d+)", spec)
                if hm and (int(hm.group(1)), int(hm.group(2))) != (hcp_home, hcp_away):
                    return _not_gradeable(
                        f"handicap_3way specifier {spec!r} disagrees with outcome {outcome!r}")
            _score = (mr.home_goals, mr.away_goals)
            if "1st Half" in market or "2nd Half" in market:
                _score = _half_score(mr, market)
                if _score is None:
                    return _not_gradeable(
                        "half three-way handicap needs a sound "
                        "half-time score")
            adj_home = _score[0] + hcp_home
            adj_away = _score[1] + hcp_away
            won_side = ("home" if adj_home > adj_away
                        else "away" if adj_away > adj_home else "draw")
            word = "win" if won_side == side else "loss"
            frac = STAKE_FRACTION[word]
            return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
                    "profit_fraction": frac,
                    "profit_units": profit_units(frac, odds) if odds is not None else None,
                    "reason": None}
        if fam == "excluded_number_of_goals":
            # "Not k" (closes F-236; 7 legs on 8 Dec 2026). The engine's own
            # pricing definition (analyse_batch1.py:754-760,
            # analyse_batch4.py:646-653): the bet wins when the goal count
            # in scope is NOT the named number. Book bands are exhaustive
            # (e.g. 0/1/2/3+), so a top band like '3+' reads as 3 or more --
            # confirmed from the book's outcome ladder for the Koldingq leg
            # (sr:match:72652524, "Excluded Goals - Away" outcomes 0/1/2/3+).
            # Scope is decided by the market suffix. Half variants grade
            # on the HALF total (a 1st Half variant graded on FT goals is
            # a silent mis-grade -- adversarial review 9 Dec 2026); an
            # unrecognised suffix fails closed instead of defaulting to
            # the match total. Top bands are per scope: match 5+,
            # team/half 3+; a '+' that is not the scope's top band is not
            # a real book band.
            low = market.lower()
            if "1st half" in low or "first half" in low:
                scope = "first_half"
            elif "2nd half" in low or "second half" in low:
                scope = "second_half"
            elif market.endswith(" - Home"):
                scope = "home"
            elif market.endswith(" - Away"):
                scope = "away"
            elif market in ("Excluded Goals", "Excluded Number of Goals"):
                scope = "match"
            else:
                _no_rule(pick, key,
                         f"unrecognised excluded-goals market: {market!r}")
            if scope == "first_half":
                if mr.home_goals_ht is None or mr.away_goals_ht is None:
                    return _not_gradeable(
                        "excluded 1st-half goals need the half-time score")
                count = mr.home_goals_ht + mr.away_goals_ht
            elif scope == "second_half":
                if mr.home_goals_ht is None or mr.away_goals_ht is None:
                    return _not_gradeable(
                        "excluded 2nd-half goals need the half-time score")
                if (mr.home_goals_ht > mr.home_goals
                        or mr.away_goals_ht > mr.away_goals):
                    return _not_gradeable(
                        "half-time score exceeds the full-time score -- corrupt data, refusing to guess")
                count = ((mr.home_goals - mr.home_goals_ht)
                         + (mr.away_goals - mr.away_goals_ht))
            elif scope == "home":
                count = mr.home_goals
            elif scope == "away":
                count = mr.away_goals
            else:
                count = mr.home_goals + mr.away_goals
            m = re.fullmatch(r"(\d+)\+?", outcome.strip())
            if not m:
                return _not_gradeable(
                    f"unparseable excluded-goals outcome: {outcome!r}")
            excluded = int(m.group(1))
            top_band = {"match": 5, "home": 3, "away": 3,
                        "first_half": 3, "second_half": 3}[scope]
            if outcome.strip().endswith("+"):
                if excluded != top_band:
                    return _not_gradeable(
                        f"excluded-goals top band for {scope} is {top_band}+, not {outcome!r}")
                won = count < excluded
            else:
                won = count != excluded
            word = "win" if won else "loss"
            frac = STAKE_FRACTION[word]
            return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
                    "profit_fraction": frac,
                    "profit_units": profit_units(frac, odds) if odds is not None else None,
                    "reason": None}
        if fam == "anytime_goalscorer":
            # Phase 1 (10 Dec 2026): registered + mapped but never
            # priced (no player-level pricing model) and never
            # selected, so no such pick can reach grading today. If
            # one ever does, it still cannot be graded: the result
            # feed carries no player-level scorer data. Refuse with
            # the reason, like to_qualify below — never guess, and
            # never fail the run for a market that cannot be scored.
            return _not_gradeable(
                "anytime goalscorer needs player-level scorer results, which the result feed does not carry")
        if fam == "to_qualify":
            return _not_gradeable(
                "to-qualify needs the tie outcome (aggregate / ET / penalties), not one leg's scoreline")
        _no_rule(pick, key, f"unknown market_family: {fam!r}")
    except NoGradingRuleError:
        raise
    except Exception as exc:  # never let a grading bug lose a pick silently
        return _not_gradeable(f"grading failed: {type(exc).__name__}: {exc}")


# ---------------------------------------------------------------- fair odds / EV
def devig_1x2(home_odds, draw_odds, away_odds):
    """Margin-removed (fair) 1X2 probabilities from book odds.

    p_i = (1 / odds_i) / booksum. Single de-vig: this is the ONLY place
    the margin is removed. Every derived market (DNB, DC) must start
    from THESE probabilities, never by de-vigging its own ladder.
    Returns (p_home, p_draw, p_away); sums to 1.0.
    """
    for name, odds in (("home", home_odds), ("draw", draw_odds), ("away", away_odds)):
        if not odds or float(odds) <= 1.0:
            raise ValueError(f"devig_1x2: invalid {name} odds: {odds!r}")
    inv = [1.0 / float(home_odds), 1.0 / float(draw_odds), 1.0 / float(away_odds)]
    booksum = sum(inv)
    return tuple(v / booksum for v in inv)


# OO-EPC de-vig (P3, Goto et al. 2026, arXiv:2604.17194) — E5 owns the
# implementation (builds/holistic/E5/ladder.py, devig_oo_epc, opt-in).
# A5 consumes it here so the football-data DC/DNB close derivation in
# clv.py can use it. The loader tries a live `ladder` module first
# (the coordinator's live home for E5's module, once integrated), then
# the staged E5 path. It never raises: OO-EPC is opt-in and every
# failure degrades to proportional, saying so.
_E5_LADDER_PATH = ("/home/hatch/workspace/daily-runs/2026-12-01/"
                   "builds/holistic/E5/ladder.py")


def _load_e5_ladder():
    """E5's ladder module, or None when it cannot be loaded."""
    try:
        import ladder as _live_ladder
        if hasattr(_live_ladder, "devig_oo_epc"):
            return _live_ladder
    except Exception:
        pass
    try:
        spec = importlib.util.spec_from_file_location(
            "goat_e5_ladder", _E5_LADDER_PATH)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod if hasattr(mod, "devig_oo_epc") else None
    except Exception:
        return None


def devig_1x2_method(home_odds, draw_odds, away_odds, method="power"):
    """Margin-removed 1X2 probabilities by the named method.

    Returns (p_home, p_draw, p_away, method_used, fallback_reason).
    method="power" (default, D2/P-A4, 3 Dec 2026): power de-vig via E5's
    ladder.devig_power — the LIVE de-vig. method="proportional": the
    legacy behaviour, unchanged — devig_1x2 above is this method.
    method="oo_epc": OO-EPC (Goto, Takeishi & Yairi 2026,
    arXiv:2604.17194, Algorithm 5) via E5's ladder.devig_oo_epc; when
    E5 is unavailable or the OO-EPC constraint fails, it falls back to
    proportional and says so in fallback_reason. OO-EPC becomes the
    default ONLY if it wins the devig trial at n >= 300 AND Peter
    approves (D2). FL-GLM (one fitted parameter per family) is NOT
    here — it is fitted at the 30-day gate, never imported with a sign.
    """
    probs = devig_1x2(home_odds, draw_odds, away_odds)
    if method == "proportional":
        return (*probs, "proportional", None)
    if method == "power":
        ladder = _load_e5_ladder()
        if ladder is None or not hasattr(ladder, "devig_power"):
            return (*probs, "proportional",
                    "power-unavailable (E5 ladder module not found)")
        try:
            pw_probs = ladder.devig_power(
                [home_odds, draw_odds, away_odds], k=1)
        except Exception as exc:  # noqa: BLE001 (de-vig must never break scoring)
            return (*probs, "proportional",
                    f"power-error ({type(exc).__name__})")
        return (float(pw_probs[0]), float(pw_probs[1]),
                float(pw_probs[2]), "power", None)
    if method != "oo_epc":
        raise ValueError(
            f"devig_1x2_method: unknown method {method!r} "
            "(expected 'proportional', 'power' or 'oo_epc')")
    ladder = _load_e5_ladder()
    if ladder is None:
        return (*probs, "proportional",
                "oo-epc-unavailable (E5 ladder module not found)")
    try:
        oo_probs, used_fallback = ladder.devig_oo_epc(
            [home_odds, draw_odds, away_odds], k=1)
    except Exception as exc:  # noqa: BLE001 (de-vig must never break scoring)
        return (*probs, "proportional",
                f"oo-epc-error ({type(exc).__name__})")
    if used_fallback:
        # E5 already fell back to proportional internally; report it.
        return (float(oo_probs[0]), float(oo_probs[1]),
                float(oo_probs[2]), "proportional",
                "oo-epc-constraint-failed")
    return (float(oo_probs[0]), float(oo_probs[1]), float(oo_probs[2]),
            "oo_epc", None)


def dnb_fair_odds(p_win, p_draw):
    """DNB fair odds (rule 25): (1 - P(draw)) / P(win)."""
    if not (0.0 < p_win <= 1.0) or not (0.0 <= p_draw < 1.0):
        raise ValueError(f"dnb_fair_odds: invalid probabilities p_win={p_win!r} p_draw={p_draw!r}")
    if p_win + p_draw > 1.0:
        raise ValueError(f"dnb_fair_odds: p_win + p_draw > 1: {p_win!r} + {p_draw!r}")
    return (1.0 - p_draw) / p_win


def dc_fair_odds_from_1x2(p_home, p_draw, p_away):
    """DC fair odds from the ONCE-de-vigged 1X2 probabilities (rule 25).

    fair 1X = 1 / (P(home) + P(draw)); fair 12 = 1 / (1 - P(draw));
    fair X2 = 1 / (P(draw) + P(away)). DC outcome probabilities sum to
    2, never normalised to 1.

    THE TRAP (ORACLE-measured DC de-vig x2 bug): taking the book's DC
    odds (1X/12/X2), computing their implied probabilities, and dividing
    by a booksum AGAIN removes the margin a second time and understates
    the fair odds (e.g. Coventry v Ipswich 1X2 2.44/3.59/3.03: correct
    fair 12 = 1.376; double-de-vigged = 1.344). This function never does
    that: it starts from the de-vigged 1X2 probabilities and applies no
    further margin removal.
    Returns {"1X": ..., "12": ..., "X2": ...}.
    """
    for name, p in (("p_home", p_home), ("p_draw", p_draw), ("p_away", p_away)):
        if not (0.0 <= p <= 1.0):
            raise ValueError(f"dc_fair_odds_from_1x2: invalid {name}={p!r}")
    if abs((p_home + p_draw + p_away) - 1.0) > 0.01:
        raise ValueError("dc_fair_odds_from_1x2: probabilities do not sum to 1")
    return {
        "1X": 1.0 / (p_home + p_draw),
        "12": 1.0 / (1.0 - p_draw),
        "X2": 1.0 / (p_draw + p_away),
    }


def ev_edge(p_win, book_odds, fair_odds):
    """EV edge in POINTS (rule 25): 100 x P(win) x (book odds - fair odds).

    p_win is the probability of the OUTRIGHT winning outcome (for DNB:
    P(win), not the not-lose chance -- the refund is not a win). The
    not-lose edge (P(win)+P(draw) - 1/book odds) overstates value by
    ignoring the refund and must never be used.
    """
    if not (0.0 <= p_win <= 1.0):
        raise ValueError(f"ev_edge: invalid p_win={p_win!r}")
    if book_odds <= 1.0 or fair_odds <= 1.0:
        raise ValueError(f"ev_edge: invalid odds book={book_odds!r} fair={fair_odds!r}")
    return 100.0 * p_win * (float(book_odds) - float(fair_odds))


def profit_units(profit_fraction, odds):
    """Convert a grade's profit_fraction to profit in units (flat 1 stake).

    profit_fraction > 0: fraction of the stake that won at the odds.
    profit_fraction <= 0: fraction of the stake lost (push = 0).
    Same arithmetic as oracle_grading.pnl_units (kept here so scoring.py
    has one conversion for both ORACLE grades and adapter grades).
    """
    if odds is None or float(odds) <= 1.0:
        raise ValueError(f"profit_units: invalid odds {odds!r}")
    pf = float(profit_fraction)
    if pf > 0:
        return pf * (float(odds) - 1.0)
    return pf * 1.0
