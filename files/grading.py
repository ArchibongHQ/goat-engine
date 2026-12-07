#!/usr/bin/env python3
"""G.O.A.T. settlement grading (ORACLE import item 5b).

The grading arithmetic is ORACLE's `tools/settlement/grading.py`, copied
VERBATIM into oracle_grading.py in this directory (HEAD 184ce80d, fetched
via the GitHub MCP read tool; the `ref` parameter accepts branches/tags
only, so the copy is from the default branch at that HEAD). This module is
the G.O.A.T. ADAPTER: it maps G.O.A.T.'s 16 canonical market families onto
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

Fair-odds / EV helpers (plan SS6 rule 25) are G.O.A.T.'s own and live here
because the validator already asserts them: devig_1x2 (single de-vig only),
dnb_fair_odds, dc_fair_odds_from_1x2 (the DC de-vig x2 trap is tested in
tests/test_item5_grading.py), ev_edge in points.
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
    """1.5 -> '15', 2.5 -> '25', 0.5 -> '05' (ORACLE's x10/x100 convention).

    The 0.5 line MUST be two digits: oracle_grading.parse_total_line
    requires >= 2 digits, so the old one-digit '5' made every 0.5 line
    unparseable (fh_over5 / sh_over5 'has no grading rule' -- the
    2-5 Dec halves gap, 108 picks). Zero-padding fixes it here, in the
    adapter, without touching the verbatim ORACLE copy.
    """
    if value is None:
        return None
    if abs(value * 10 - round(value * 10)) < 1e-9:
        return "%02d" % int(round(value * 10))
    return str(int(round(value * 100)))


# ---------------------------------------------------------------------------
# Family-key canonicalisation (weekly-review fix item 7, 6 Dec 2026).
#
# Canonical keys (Peter's ruling ~08:47 WAT, owned by the board-blocker
# taxonomy fix): `excluded_number_of_goals` + `halves`. Grading aligns
# with that taxonomy but never redoes it: it maps drifted spellings onto
# the canonical keys and, when a verdict carries no family at all
# (market_family None -- 33 picks across 2-5 Dec), infers the family
# from the market NAME. An explicit family always wins over inference;
# an unrecognised market stays unknown (never guessed).
# ---------------------------------------------------------------------------
_FAMILY_ALIASES = {
    # Drifted spellings seen in verdicts / evaluated_families.
    "second_half_goals": "halves",
    "second_half": "halves",
    "2nd_half": "halves",
    "half": "halves",
    "excluded_goals": "excluded_number_of_goals",
    "excluded-number-of-goals": "excluded_number_of_goals",
}

# Exact market name -> canonical family, for family-less verdicts.
# Deliberately exact on the name: "1st Half - Over/Under" must NOT
# inherit the full-time totals family (its Over 0.5 is a 1H price).
_MARKET_TO_FAMILY = {
    "1X2": "1x2",
    "Double Chance": "double_chance",
    "Draw No Bet": "draw_no_bet",
    "GG/NG": "btts",
    "Both Teams To Score": "btts",
    "Over/Under": "totals",
    "Asian Total": "asian_totals",
    "Home O/U": "team_totals",
    "Away O/U": "team_totals",
    "Goal Bounds": "goal_bounds",
    "Excluded Goals": "excluded_number_of_goals",
    "Both Halves Under X.5": "both_halves",
    "Both Halves Over X.5": "both_halves",
    "1st Half - Over/Under": "halves",
    "2nd Half - Total": "halves",
    "2nd Half - Over/Under": "halves",
    "1st Half - Double Chance": "halves",
    "2nd Half - Double Chance": "halves",
    "Home To Win Either Half": "halves",
    "Away To Win Either Half": "halves",
    "1st Half - Home O/U": "halves",
    "1st Half - Away O/U": "halves",
    "2nd Half - Home O/U": "halves",
    "2nd Half - Away O/U": "halves",
    "Home To Score In Both Halves": "halves",
    "Away To Score In Both Halves": "halves",
    "To Qualify": "to_qualify",
}


def _infer_family(pick):
    """Canonical family from the market name, or None.

    Name rules first (exact map), then shape rules: a market ending
    " Or Over/Under X.5" is a result-and-totals union; a market whose
    outcome is "Side (+/-line)" is an Asian Handicap (the 3-way form
    uses "(1:0)" and never matches); a "* Team Total Corners" /
    "Corners - Over/Under" market is corners; anything starting
    "1st Half" / "2nd Half" or containing "Win Either Half" / "To Score
    In Both Halves" is halves; anything starting "Both Halves" is
    both_halves. Anything else: None (unknown, never guessed).
    """
    market = str(pick.get("market") or "").strip()
    if not market:
        return None
    fam = _MARKET_TO_FAMILY.get(market)
    if fam:
        return fam
    if market.startswith("Excluded Goals"):
        return "excluded_number_of_goals"
    if market.endswith(" Or Over X.5") or market.endswith(" Or Under X.5"):
        return "result_and_totals"
    if market.startswith("Both Halves"):
        return "both_halves"
    if ("To Win Either Half" in market or "To Score In Both Halves" in market
            or market.startswith(("1st Half", "2nd Half"))):
        return "halves"
    if market.endswith("Team Total Corners") or market in (
            "Corners - Over/Under", "Total Corners", "Corners"):
        return "corners"
    if market == "Handicap" and re.search(
            r"\(([-+]\d+(?:\.\d+)?)\)", str(pick.get("outcome") or "")):
        return "asian_handicap"
    if market in ("1X2 & Over/Under", "Double Chance & Total"):
        return "result_and_totals"
    return None


def _canonical_family(pick):
    """Canonical family for a pick: its market_family (alias-mapped)
    when present, else the market-name inference, else None."""
    fam = pick.get("market_family")
    if fam:
        return _FAMILY_ALIASES.get(str(fam).strip().lower(), fam)
    return _infer_family(pick)


def _invert_grade(grade, odds):
    """Flip a binary Yes/No grade (a 'No' pick wins exactly when the
    'Yes' leg loses). W<->L, V<->U, P stays P; profit recomputed."""
    if grade.get("outcome") not in ("W", "L", "V", "U", "P"):
        return grade
    flip = {"W": "L", "L": "W", "V": "U", "U": "V", "P": "P"}
    word_flip = {"win": "loss", "loss": "win", "half-win": "half-loss",
                 "half-loss": "half-win", "push": "push"}
    frac = grade.get("profit_fraction")
    frac = -frac if frac is not None else None
    return {"outcome": flip[grade["outcome"]],
            "outcome_word": word_flip.get(grade.get("outcome_word"),
                                          grade.get("outcome_word")),
            "profit_fraction": frac,
            "profit_units": profit_units(frac, odds) if (frac is not None and odds is not None) else None,
            "reason": None}


def _grade_via_leg(market_type, mr, odds, line=None):
    """grade_leg wrapper -> G.O.A.T. grade dict."""
    grade = og.grade_leg(market_type, mr, odds=odds, line=line)
    if grade is None:
        reason = og.unsettled_reason(market_type, mr, line)
        return {"outcome": "not_gradeable", "outcome_word": None,
                "profit_fraction": None, "profit_units": None,
                "reason": reason or f"market type {market_type!r} has no grading rule"}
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


def grade_goat_pick(pick, result_row):
    """Grade one G.O.A.T. selection against one results.json fixture row.

    Returns {"outcome": W/V/P/U/L | "not_gradeable" | "no_result",
             "outcome_word": ..., "profit_fraction": ..., "profit_units": ...,
             "reason": ...}. A fixture with no result is "no_result";
    a market with no rule or no data is "not_gradeable" with the reason.
    Never raises on a bad market -- it records, never guesses.
    """
    if result_row is None:
        return {"outcome": "no_result", "outcome_word": None,
                "profit_fraction": None, "profit_units": None,
                "reason": "no final result fetched for this fixture"}
    mr = build_match_result(result_row)
    odds = pick.get("odds")
    fam = _canonical_family(pick)
    market = str(pick.get("market") or "")
    outcome = str(pick.get("outcome") or "").strip()
    spec = pick.get("specifier") or ""
    try:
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
            side = _side_from_outcome(outcome)
            if side is None:
                return _not_gradeable(f"unparseable AH outcome: {outcome!r}")
            if hcp is not None:
                # Bookie hcp is the HOME handicap: Away line is -hcp.
                line = hcp if side == "home" else -hcp
            else:
                # No hcp specifier (family-less verdicts): the outcome
                # itself carries the side's own line, e.g. "Away (+1.5)".
                m = re.search(r"\(([-+]\d+(?:\.\d+)?)\)", outcome)
                if not m:
                    return _not_gradeable(f"AH pick without hcp specifier: {spec!r}")
                line = float(m.group(1))
            if not og.is_settleable_line(line):
                return _not_gradeable(
                    f"AH line {line} is not a whole/half/quarter line -- feed bug, refusing to guess")
            goals_for = mr.home_goals if side == "home" else mr.away_goals
            goals_against = mr.away_goals if side == "home" else mr.home_goals
            word = og.grade_asian_handicap(goals_for, goals_against, line)
            if word is None:
                return _not_gradeable(f"AH line {line} could not be graded")
            frac = STAKE_FRACTION[word]
            return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
                    "profit_fraction": frac,
                    "profit_units": profit_units(frac, odds) if odds is not None else None,
                    "reason": None}
        if fam in ("totals", "asian_totals"):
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
            side = {"Yes": "btts_yes", "No": "btts_no"}.get(outcome)
            if side is None:
                return _not_gradeable(f"unparseable BTTS outcome: {outcome!r}")
            return _grade_via_leg(side, mr, odds)
        if fam == "halves":
            # Win Either Half: the side must OUTSCORE the opponent in
            # the 1st half or in the 2nd half (ORACLE weh_*). Two
            # outcome forms exist: "Yes"/"No" (a "No" pick wins exactly
            # when the Yes leg loses) and the side name itself ("Home"/
            # "Away" — SportyBet's form, and the repo's
            # test_win_either_half_uses_oracle_definition fixture).
            if "Win Either Half" in market:
                side = "home" if market.startswith("Home") else ("away" if market.startswith("Away") else None)
                if side is None:
                    return _not_gradeable(f"unparseable Win Either Half market: {market!r}")
                if outcome in ("Yes", "No"):
                    grade = _grade_via_leg(f"weh_{side}", mr, odds)
                    return grade if outcome == "Yes" else _invert_grade(grade, odds)
                if outcome in ("Home", "Away"):
                    # Side-name form: the outcome names the side whose
                    # weh leg this is (the market name already names
                    # the same side; a mismatch is a verdict-assembly
                    # gap, graded as written, never guessed).
                    return _grade_via_leg(
                        f"weh_{'home' if outcome == 'Home' else 'away'}",
                        mr, odds)
                return _not_gradeable(f"unparseable Win Either Half outcome: {outcome!r}")
            # To Score In Both Halves (Yes/No): the side scores >= 1 in
            # EACH half on its own (ORACLE team_scores_both_halves_*).
            if "To Score In Both Halves" in market:
                side = "home" if market.startswith("Home") else ("away" if market.startswith("Away") else None)
                if side is None:
                    return _not_gradeable(f"unparseable To Score In Both Halves market: {market!r}")
                if outcome not in ("Yes", "No"):
                    return _not_gradeable(f"unparseable To Score In Both Halves outcome: {outcome!r}")
                grade = _grade_via_leg(f"team_scores_both_halves_{side}", mr, odds)
                return grade if outcome == "Yes" else _invert_grade(grade, odds)
            # Halves Double Chance ("1st/2nd Half - Double Chance"):
            # DC on that half's scoreline alone (ORACLE fh_/sh_ dc_* --
            # the fh_/sh_ dispatch grades the half score, never FT).
            if "Double Chance" in market:
                prefix = "fh_" if "1st Half" in market else ("sh_" if "2nd Half" in market else None)
                if prefix is None:
                    return _not_gradeable(f"halves DC market is neither 1st nor 2nd half: {market!r}")
                mt = {"Home or Draw": "dc_1x", "Home or Away": "dc_12",
                      "Draw or Away": "dc_x2"}.get(outcome)
                if mt is None:
                    return _not_gradeable(f"unparseable halves DC outcome: {outcome!r}")
                return _grade_via_leg(f"{prefix}{mt}", mr, odds)
            # Halves totals ("1st Half - Over/Under", "2nd Half - Total",
            # team-scoped "1st/2nd Half - Home/Away O/U"): graded
            # DIRECTLY from the half score (FT minus HT), never through
            # the oracle digit encoding -- that encoding dropped every
            # 0.5 line (fh_over5/sh_over5 'has no grading rule', 108
            # picks on 2-5 Dec). A missing HT score stays not_gradeable.
            total = _spec_value(spec, "total")
            if total is None:
                m = re.search(r"Over\s+([\d.]+)|Under\s+([\d.]+)", outcome)
                total = float(m.group(1) or m.group(2)) if m else None
            if total is None:
                return _not_gradeable(f"halves pick without total specifier: {spec!r}")
            side = "over" if outcome.startswith("Over") else ("under" if outcome.startswith("Under") else None)
            if side is None:
                return _not_gradeable(f"unparseable halves outcome: {outcome!r}")
            if "1st Half" in market:
                half = mr.first_half
            elif "2nd Half" in market:
                half = mr.second_half
            else:
                return _not_gradeable(f"halves market is neither 1st nor 2nd half: {market!r}")
            if half is None:
                return _not_gradeable("half-time score absent -- a half-scoped market cannot be graded from the FT score")
            if "O/U" in market:
                if "Home" in market:
                    goals = half[0]
                elif "Away" in market:
                    goals = half[1]
                else:
                    return _not_gradeable(f"halves team-total market names no side: {market!r}")
            else:
                goals = half[0] + half[1]
            if not og.is_settleable_line(total):
                return _not_gradeable(
                    f"halves line {total} is not a whole/half/quarter line -- feed bug, refusing to guess")
            word = og.grade_asian_total(goals, total, side)
            if word is None:
                return _not_gradeable(f"halves line {total} could not be graded")
            frac = STAKE_FRACTION[word]
            return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
                    "profit_fraction": frac,
                    "profit_units": profit_units(frac, odds) if odds is not None else None,
                    "reason": None}
        if fam == "both_halves":
            total = _spec_value(spec, "total")
            if total is None:
                # The line rides in the market name when the verdict
                # carries it ("Both Halves Under 1.5"); the placeholder
                # name ("Both Halves Under X.5") carries no line and is
                # never guessed -- that is a verdict-assembly gap, not a
                # grading gap (2 picks on 3 Dec).
                m = re.search(r"(?:Over|Under)\s+([\d.]+)", market)
                total = float(m.group(1)) if m else None
            if total is None:
                return _not_gradeable(
                    f"both-halves pick without a line (market {market!r} carries a placeholder, specifier empty) -- never guessed")
            direction = "under" if "Under" in market else ("over" if "Over" in market else None)
            if direction is None:
                return _not_gradeable(f"unparseable Both Halves market: {market!r}")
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
                return _not_gradeable(f"count market has no recognised stat: {market!r}")
            scope = "_home" if "Home" in market else ("_away" if "Away" in market else "")
            return _grade_via_leg(f"{stat}{scope}_{side}_{_digits_line(total)}".replace(".", "_"),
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
            # Union form first: "Home Team Or Over X.5" / "Draw Or Over
            # X.5" / "Away Team Or Under X.5" with outcome Yes/No. The
            # line rides in the specifier (the market name carries the
            # placeholder X.5). Yes wins when the side wins OR the total
            # lands; No wins exactly when neither does.
            um = re.match(r"(Home|Draw|Away)(?:\s+Team)?\s+Or\s+(Over|Under)\s+",
                          market, re.IGNORECASE)
            if um and outcome in ("Yes", "No"):
                line = _spec_value(spec, "total")
                if line is None:
                    m2 = re.search(r"(?:Over|Under)\s+([\d.]+)", market)
                    line = float(m2.group(1)) if m2 else None
                if line is None:
                    return _not_gradeable(
                        f"result-and-totals union without a line (market {market!r}, specifier {spec!r}) -- never guessed")
                side = um.group(1).lower()
                won_side = {"home": mr.home_goals > mr.away_goals,
                            "away": mr.away_goals > mr.home_goals,
                            "draw": mr.home_goals == mr.away_goals}[side]
                total_goals = mr.home_goals + mr.away_goals
                won_total = (total_goals > line if um.group(2).lower() == "over"
                             else total_goals < line)
                won = (won_side or won_total) if outcome == "Yes" else not (won_side or won_total)
                word = "win" if won else "loss"
                frac = STAKE_FRACTION[word]
                return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
                        "profit_fraction": frac,
                        "profit_units": profit_units(frac, odds) if odds is not None else None,
                        "reason": None}
            # Bookie "Result & Total Goals" is an AND: side wins AND total.
            m = re.match(r"(Home|Draw|Away)\s*(?:&|and)\s*(Over|Under)\s+([\d.]+)", outcome)
            if not m:
                return _not_gradeable(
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
        if fam == "excluded_number_of_goals":
            # "Excluded Goals": outcome k wins when the match total is
            # NOT k (P = 1 - P(total = k)); "5+" wins when total <= 4.
            # FT goals only -- no HT score needed.
            total_goals = mr.home_goals + mr.away_goals
            t = outcome.strip()
            if t == "5+":
                won = total_goals <= 4
            elif re.fullmatch(r"\d+", t):
                won = total_goals != int(t)
            else:
                m = re.match(r"(?i)not\s+(\d+)", t)
                if not m:
                    return _not_gradeable(
                        f"unparseable excluded-goals outcome: {outcome!r}")
                won = total_goals != int(m.group(1))
            word = "win" if won else "loss"
            frac = STAKE_FRACTION[word]
            return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
                    "profit_fraction": frac,
                    "profit_units": profit_units(frac, odds) if odds is not None else None,
                    "reason": None}
        if fam == "to_qualify":
            return _not_gradeable(
                "to-qualify needs the tie outcome (aggregate / ET / penalties), not one leg's scoreline")
        return _not_gradeable(f"unknown market_family: {fam!r}")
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
