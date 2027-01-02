#!/usr/bin/env python3
"""GOAT AI settlement grading (ORACLE import item 5b).

The grading arithmetic is ORACLE's `tools/settlement/grading.py`, copied
VERBATIM into oracle_grading.py in this directory (HEAD 184ce80d, fetched
via the GitHub MCP read tool; the `ref` parameter accepts branches/tags
only, so the copy is from the default branch at that HEAD). This module is
the GOAT AI ADAPTER: it maps GOAT AI's canonical market families onto
ORACLE's market-type vocabulary and converts ORACLE's Grade into the
(letter, profit_fraction, pnl) rows scoring.py needs. Every family in
the market register has an adapter disposition here: grade from the
result data where the semantics and data are proven, or return
not_gradeable with the named missing basis. The census test pins one
representative offered shape per register family, and the offered
shape audit beside it pins the neighbouring shapes found in the
book. A genuinely unmapped market, and a new shape inside a known
family that matches no audited rule, still raise NoGradingRuleError
under D-12, because a new market meaning must be proven and added
before it can be scored and must never be guessed. That loud
boundary is why board preflight should resolve every selected pick
through this adapter before booking or delivery. Multiscores uses
ORACLE's grade_multiscore rule directly.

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
    "GG/NG 2+": "gg_ng_2plus",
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
    "Multiscores": "correct_score",
    "Correct Score": "correct_score",
    "1st Half - Correct Score": "correct_score",
    "2nd Half - Correct Score": "correct_score",
    "Halftime/fulltime correct score": "correct_score",
    "Exact Goals": "exact_goals",
    "Multigoals": "exact_goals",
    "Winning Margin": "winning_margin",
    "Odd/Even": "odd_even",
    "Which Team To Score": "which_team_to_score",
    "Halftime/Fulltime": "ht_ft",
    "Smart Combo": "combos",
}

def _name_family(market):
    """Family proved by the market name itself, else None.

    Catalogue stamps disagree with settlement identity for known
    shapes: half correct score, half Multigoals and half Odd/Even
    are stamped halves, win-both-halves is stamped both halves,
    half draw no bet is stamped draw no bet, early goals is stamped
    totals, early-payout double chance is stamped double chance,
    and bookings are stamped as a plain count. The name wins for
    these shapes so a stamp can neither mis-grade nor stop scoring
    for a market the adapter already understands.
    """
    low = str(market or "").lower()
    if "player" in low:
        return "player_props"
    if "booking" in low:
        return "bookings"
    if "early goals" in low:
        return "timing"
    if "lead by" in low or "1up" in low or "2up" in low \
            or "never down" in low:
        return "early_up"
    if "corner" in low:
        return "corners"
    if "multiscore" in low or "correct score" in low:
        return "correct_score"
    if ("ht/ft" in low or "halftime/fulltime" in low) \
            and "exact goals" in low:
        return "combos"
    if "win both halves" in low or "win either half" in low \
            or "highest scoring half" in low \
            or ("draw no bet" in low and (
                "1st half" in low or "2nd half" in low
                or "1st h " in low or "2nd h " in low)):
        return "halves"
    if "score in both halves" in low:
        return "both_halves"
    if "smart combo" in low:
        return "combos"
    if "winning margin" in low:
        return "winning_margin"
    if "which team to score" in low:
        return "which_team_to_score"
    if low in ("halftime/fulltime", "ht/ft"):
        return "ht_ft"
    if "exact goals" in low or "multigoals" in low \
            or "goal range" in low:
        return "exact_goals"
    if "goals in a row" in low:
        return "consecutive_goals"
    if "winning method" in low:
        return "winning_method"
    if market in ("Home No Bet", "Away No Bet"):
        return "double_chance"
    if low in ("1st half - double chance",
               "2nd half - double chance"):
        # Market identity wins over a wrong catalogue stamp:
        # 1st Half Double Chance stamped goal_bounds graded
        # Draw or Away as a goal range on 1 Jan 2027.
        return "halves"
    if re.match(r"(home|away)( team)? or "
                r"(gg/ng|over|under)\b", low) \
            or re.match(r"draw or (over|under)\b", low):
        # Draw Or GG/NG keeps its established draw_or_btts family
        # and key. Only the home and away union shapes, which the
        # catalogue stamps as plain both-teams-to-score, resolve
        # here.
        return "result_and_totals"
    if "double chance & total" in low \
            or "double chance and total" in low:
        # The name joins two propositions, so it settles as
        # their intersection, never as the double chance alone
        # or the total alone. A stamp naming only one part,
        # or no stamp at all, cannot route it elsewhere.
        return "result_and_totals"
    if "goal bounds" in low:
        # Team and half variants ride in the name after the
        # dash, as in Goal Bounds - Home. The exact-name map
        # holds only the plain market, so the name itself
        # resolves the family and the branch reads the scope
        # from the same name.
        return "goal_bounds"
    if "clean sheet" in low or "win to nil" in low:
        return "clean_sheet"
    if "excluded" in low and "goal" in low:
        return "excluded_number_of_goals"
    if any(word in low for word in (
            "goal kick", "throw-in", "throw in", "saves",
            "substitution", "crossbar", "tackle")) \
            or "hit the post" in low or "posts" in low:
        return "cards_shots_fouls_offsides"
    if "odd/even" in low:
        return "odd_even"
    return None


def _resolve_family(pick):
    fam = pick.get("market_family")
    market = str(pick.get("market") or "")
    named = _name_family(market)
    if named:
        return named
    if fam == "excluded_goals":
        return "excluded_number_of_goals"
    if fam == "win_to_nil":
        return "clean_sheet"
    if fam in ("halves_double_chance", "half_double_chance"):
        return "halves"
    if fam in ("multiscore", "multiscores"):
        return "correct_score"
    if fam and fam not in ("unknown", "unmapped"):
        return fam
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
    low_market = market.lower()
    # Settlement identity rides in these market names even when a
    # classifier stamps another family. Home No Bet and Away No Bet
    # are stamped double chance in one classifier and draw no bet in
    # another; corner shapes are stamped halves or Asian handicap in
    # places. The name wins so neither stamp can mis-grade.
    if market in ("Home No Bet", "Away No Bet"):
        return "double_chance:no_bet"
    if "corner" in low_market:
        return "corners"
    if fam in ("halves", "asian_handicap", "handicap_3way") and any(
            word in low_market for word in (
                "booking", "card", "foul", "offside", "shot")):
        if "card" in low_market or "booking" in low_market:
            return "count:cards"
        if "shot" in low_market:
            return ("count:sot" if "on target" in low_market
                    else "count:shots")
        if "foul" in low_market:
            return "count:fouls"
        return "count:offsides"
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
    if fam == "gg_ng_2plus":
        return "btts:variant"
    if fam == "btts" and market in (
            "1st Half - GG/NG", "2nd Half - GG/NG",
            "1st/2nd Half GG/NG", "GG/NG 2+",
            "No Draw Both Teams To Score Y/N"):
        return "btts:variant"
    if "GG in Both Halves" in market:
        return "both_halves:gg"
    if fam == "correct_score":
        low = market.lower()
        if "multiscore" in low:
            return "correct_score:multiscores"
        if "halftime/fulltime" in low or "ht/ft" in low:
            return "correct_score:ht_ft"
        if "1st half" in low:
            return "correct_score:fh"
        if "2nd half" in low:
            return "correct_score:sh"
        return "correct_score:exact"
    if fam in ("1x2", "double_chance", "draw_no_bet", "asian_handicap",
               "totals", "asian_totals", "btts",
               "second_half_goals", "goal_bounds", "handicap_3way",
               "to_qualify",
               # Phase 1 (10 Dec 2026): the four new families. Their
               # rules land in grade_goat_pick below, in this same
               # change — a family must never land rule-less (D-12:
               # scoring exits 2 on a market with no rule).
               "shots_on_target", "draw_or_btts", "anytime_goalscorer",
               # Lane 104 (25 Dec 2026): every remaining register
               # family gets a key and a branch below. Scoreline
               # families grade; families whose result basis is not
               # in the feed refuse by name instead of stopping the
               # whole scoring chain.
               "exact_goals", "winning_margin", "odd_even",
               "which_team_to_score", "combos", "ht_ft",
               "player_props", "bookings", "timing", "specials",
               "winning_method", "consecutive_goals", "early_up"):
        return fam
    if fam == "halves":
        if market in ("1st H Res Or Match Res",
                      "1st Half Result or Match Result"):
            return "halves:ht_or_ft"
        if "Win Both Halves" in market:
            return "halves:wbh"
        if "Win Either Half" in market:
            return "halves:weh"
        if "Highest Scoring Half" in market:
            return "halves:highest"
        if "Draw No Bet" in market:
            if "1st Half" in market:
                return "halves:dnb:fh"
            if "2nd Half" in market:
                return "halves:dnb:sh"
            return None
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
        if any(word in market for word in (
                "Total", "Over/Under", "O/U", "Goals")):
            if "1st Half" in market:
                return "halves:totals:fh"
            if "2nd Half" in market:
                return "halves:totals:sh"
        return None
    if fam == "both_halves":
        if "Score In Both Halves" in market:
            return "both_halves:team_score"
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
        # A known count family whose stat is not in the result feed
        # (throw-ins, goal kicks, tackles and similar) refuses by
        # name in the branch below. It must not stop scoring for
        # every other pick on the board.
        return "count:unavailable"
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
        if re.match(r"(Home|Away|Draw)(?: Team)? Or "
                    r"(GG/NG|Any Clean Sheet)$", market) \
                and outcome in ("Yes", "No"):
            return "result_and_totals:or_union"
        if re.fullmatch(r"(Over|Under)\s+[\d.]+\s*&\s*(Yes|No)",
                        outcome):
            return "result_and_totals:total_and_gg"
        if re.fullmatch(
                r"(Home|Draw|Away)/(Home|Draw|Away)\s*&\s*"
                r"(Over|Under)\s+[\d.]+", outcome) and (
                "halftime/fulltime" in market.lower()
                or "ht/ft" in market.lower()):
            return "result_and_totals:ht_ft_and_total"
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


def _bare_side_from_outcome(outcome):
    # Draw-no-bet and half draw-no-bet producers record only the
    # bare side word ("Home", "Away") with no suffix at all. Any
    # word or line after the side word, such as "Home Win" or
    # "Home (-0.5)" on those markets, is not a proven producer
    # shape, and grading it as the side proposition would guess
    # the booked proposition, so it refuses.
    text = (outcome or "").strip()
    if text == "Home":
        return "home"
    if text == "Away":
        return "away"
    return None


_AH_OUTCOME_RE = re.compile(
    r"^(Home|Away)(?: \(([+-]?\d+(?:\.\d+)?)\)"
    r"| ([+-]\d+(?:\.\d+)?))?$")


def _asian_handicap_side_and_line(outcome):
    # Asian handicap producers record the bare side word with the
    # line in the hcp specifier, or the side word, one plain
    # space, and the side's own signed line: parenthesised in the
    # real book spelling ("Home (-0.5)", "Away (+0.5)", the zero
    # line as "Home (0)"), or bare signed in older packets
    # ("Home -0.5", "Away +0.5"). Anything else after the side
    # word, including extra words, a double space, spaces inside
    # the parentheses, or an unsigned bare line, is not a proven
    # producer shape and refuses. Returns (side, written line) or
    # (side, None) for the bare word, and (None, None) when the
    # outcome names no proven shape. The caller compares a
    # written line against the home handicap specifier.
    m = _AH_OUTCOME_RE.match((outcome or "").strip())
    if not m:
        return None, None
    side = "home" if m.group(1) == "Home" else "away"
    written = m.group(2) if m.group(2) is not None else m.group(3)
    return side, (float(written) if written is not None else None)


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


_KNOWN_MISSING_BASIS_PHRASES = (
    "result feed does not carry",
    "result feed did not carry",
    "semantics not proven",
    "meaning is not proven",
    "needs a sound half-time score",
    "needs the half-time score",
    "need the half-time score",
    "needs the tie outcome",
    "half-time score absent",
    "count absent",
    "never supplied",
    "no match_details",
    "colour-blind card total cannot be used",
)


def refusal_kind(reason):
    """Structured refusal kind for one not gradeable reason.

    Known missing basis means the market meaning is proven and the
    result feed simply carries no basis to settle it, so a selected
    pick stays selected with that basis named. Every other refusal
    is a malformed record: an unparseable outcome, a missing or
    invalid specifier or line, an outcome that is not offered, or
    an internal grading failure. Malformed is the default, so a
    new refusal reason can never silently read as a missing basis
    until its basis wording is proven and added above.
    """
    text = str(reason or "").lower()
    if any(phrase in text for phrase in _KNOWN_MISSING_BASIS_PHRASES):
        return "known_missing_basis"
    return "malformed_record"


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
                "reason": reason,
                "refusal_kind": refusal_kind(reason)}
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
            "profit_fraction": None, "profit_units": None,
            "reason": reason, "refusal_kind": refusal_kind(reason)}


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


def _is_first_half(market):
    low = str(market or "").lower()
    return ("1st half" in low or "first half" in low
            or low.startswith(("ht ", "1st h "))
            or " 1st h " in low or " - 1st h " in low)


def _is_second_half(market):
    low = str(market or "").lower()
    return ("2nd half" in low or "second half" in low
            or low.startswith("2nd h ")
            or " 2nd h " in low or " - 2nd h " in low)


def _period_score(mr, market):
    """(home, away) for the market period, or None for a bad half.

    Full time is the default. First-half and HT markets use the
    half-time score. Second-half markets use full time minus half
    time. A missing or corrupt half-time score returns None so the
    caller refuses instead of grading a half market on full time.
    """
    if _is_first_half(market):
        return _half_score(mr, "1st Half")
    if _is_second_half(market):
        return _half_score(mr, "2nd Half")
    return mr.home_goals, mr.away_goals


def _count_pair(mr, stat, market):
    """(home, away) count pair for the market period, else None.

    The result feed carries first-half pairs only for corners and
    cards. A second-half pair is full time minus first half when
    both pairs exist and are sound. Any other half count returns
    None so the caller refuses by name instead of grading a half
    market on the full-time count.
    """
    full = {
        "corners": mr.corners,
        "cards": mr.cards,
        "shots": mr.shots,
        "sot": mr.sot if mr.sot is not None else mr.shots_on_target,
        "fouls": mr.fouls,
        "offsides": mr.offsides,
    }.get(stat)
    if _is_first_half(market):
        return {"corners": mr.corners_1h,
                "cards": mr.cards_1h}.get(stat)
    if _is_second_half(market):
        first = {"corners": mr.corners_1h,
                 "cards": mr.cards_1h}.get(stat)
        if full is None or first is None:
            return None
        second = (full[0] - first[0], full[1] - first[1])
        if second[0] < 0 or second[1] < 0:
            return None
        return second
    return full


def _count_total_grade(mr, stat, market, outcome, spec, odds):
    """Grade an Over or Under count total in its named period."""
    total = _spec_value(spec, "total")
    if total is None:
        match = re.search(r"Over\s+([\d.]+)|Under\s+([\d.]+)", outcome)
        total = float(match.group(1) or match.group(2)) \
            if match else None
    if total is None:
        return _not_gradeable(
            "count pick without a line: %r %r" % (market, outcome))
    side = ("over" if "Over" in outcome
            else "under" if "Under" in outcome else None)
    if side is None:
        return _not_gradeable(
            "unparseable count outcome: %r" % (outcome,))
    if not og.is_settleable_line(total):
        return _not_gradeable(
            "count line %s is not a whole, half or quarter line, "
            "refusing to guess" % (total,))
    pair = _count_pair(mr, stat, market)
    if pair is None:
        stat_label = {
            "corners": "corner", "cards": "card",
            "shots": "shots", "sot": "shots-on-target",
            "fouls": "foul", "offsides": "offside",
        }.get(stat, stat)
        return _not_gradeable(
            "count market %r needs the %s count for its period, "
            "which the result feed did not carry"
            % (market, stat_label))
    value = _goal_quantity(market, pair[0], pair[1])
    word = og.grade_asian_total(value, total, side)
    if word is None:
        return _not_gradeable(
            "count line %s could not be graded" % (total,))
    frac = STAKE_FRACTION[word]
    return {"outcome": og.RESULT_LETTER[word], "outcome_word": word,
            "profit_fraction": frac,
            "profit_units": profit_units(frac, odds)
            if odds is not None else None,
            "reason": None}


def _goal_quantity(market, home, away):
    """Home, away or total goals named by an exact or odd/even market."""
    low = str(market or "").lower()
    if "home" in low and "away" not in low:
        return home
    if "away" in low and "home" not in low:
        return away
    return home + away


def _range_wins(outcome, value):
    """Exact, range or top-band goal-count outcome, else None."""
    label = str(outcome or "").strip().lower()
    if label == "no goal":
        return value == 0
    match = re.fullmatch(r"(\d+)-(\d+)\+", label)
    if match:
        # Goal Bounds top bands are written 1-3+ and 2-3+: the lower
        # bound is the settlement test and the top is open.
        return value >= int(match.group(1))
    match = re.fullmatch(r"(\d+)-(\d+)", label)
    if match:
        return int(match.group(1)) <= value <= int(match.group(2))
    match = re.fullmatch(r"(\d+)\+", label)
    if match:
        return value >= int(match.group(1))
    if re.fullmatch(r"\d+", label):
        return value == int(label)
    return None


def _result_token_wins(token, home, away):
    token = str(token or "").strip().lower()
    return {
        "home": home > away,
        "draw": home == away,
        "away": home < away,
        "home/draw": home >= away,
        "1x": home >= away,
        "draw/away": home <= away,
        "x2": home <= away,
        "home/away": home != away,
        "12": home != away,
    }.get(token)


def _gg_token_wins(token, home, away):
    token = str(token or "").strip().lower()
    if token in ("yes", "gg"):
        return home > 0 and away > 0
    if token in ("no", "ng"):
        return home == 0 or away == 0
    return None


def _smart_combo_wins(outcome, home, away):
    """Pre-canned joint outcome such as Home / Over 1.5 / GG.

    Every token must parse under a proven meaning. One unknown token
    returns None, so the caller refuses by name and never guesses.
    """
    tokens = [part.strip() for part in str(outcome or "").split("/")]
    if not tokens or any(not part for part in tokens):
        return None
    wins = True
    for token in tokens:
        result = _result_token_wins(token, home, away)
        if result is not None:
            wins = wins and result
            continue
        gg = _gg_token_wins(token, home, away)
        if gg is not None:
            wins = wins and gg
            continue
        match = re.fullmatch(r"(over|under)\s+(\d+(?:\.\d+)?)",
                             token.lower())
        if match:
            line = float(match.group(2))
            total = home + away
            wins = wins and (
                total > line if match.group(1) == "over"
                else total < line)
            continue
        return None
    return wins


# Offered Correct Score ladders, from the offered-outcome census in
# files/golden_master/corpus/inputs/events.json: market 45 Correct
# Score names every score in the 0:0 to 4:4 square plus Other, and
# markets 81 and 98, first-half and second-half Correct Score, each
# name the nine scores below plus Other. Other therefore means a
# realised score outside the named ladder for that period, never a
# guessed scoreline. If a future census shows a wider ladder, this
# table and its boundary test must move in the same change.
_CORRECT_SCORE_NAMED = {
    "ft": frozenset((home, away) for home in range(5)
                    for away in range(5)),
    "half": frozenset({
        (0, 0), (1, 1), (2, 2), (1, 0), (2, 0), (2, 1),
        (0, 1), (0, 2), (1, 2)}),
}


def _correct_score_grade(key, market, outcome, mr, odds):
    """Grade Multiscores and Correct Score shapes from the scoreline."""
    if key == "correct_score:multiscores":
        score = _period_score(mr, market)
        if score is None:
            return _not_gradeable(
                "half Multiscores market needs a sound half-time "
                "score")
        word = og.grade_multiscore(score[0], score[1], outcome)
        if word is None:
            return _not_gradeable(
                "unreadable Multiscores outcome: %r" % (outcome,))
        return _win_loss(word == "win", odds)
    if key == "correct_score:ht_ft":
        if "4+" in outcome:
            return _not_gradeable(
                "half-time/full-time correct score outcome %r carries "
                "a 4+ band whose exact settlement meaning is not "
                "proven in the result feed, refusing to guess"
                % (outcome,))
        match = re.fullmatch(
            r"(\d+)\s*[:\-]\s*(\d+)\s+(\d+)\s*[:\-]\s*(\d+)",
            outcome.strip())
        if not match:
            return _not_gradeable(
                "unparseable half-time/full-time correct score "
                "outcome: %r" % (outcome,))
        half = _half_score(mr, "1st Half")
        if half is None:
            return _not_gradeable(
                "half-time/full-time correct score needs a sound "
                "half-time score")
        wanted_half = (int(match.group(1)), int(match.group(2)))
        wanted_full = (int(match.group(3)), int(match.group(4)))
        return _win_loss(
            half == wanted_half
            and (mr.home_goals, mr.away_goals) == wanted_full,
            odds)
    score = _period_score(mr, market)
    if score is None:
        return _not_gradeable(
            "half correct score needs a sound half-time score")
    label = outcome.strip()
    if label.lower() == "other":
        named = _CORRECT_SCORE_NAMED[
            "half" if key in ("correct_score:fh",
                              "correct_score:sh") else "ft"]
        return _win_loss(score not in named, odds)
    match = re.fullmatch(r"(\d+)\s*[:\-]\s*(\d+)", label)
    if not match:
        # A list-shaped Multiscores label can arrive under the wider
        # correct-score family with a shortened market name. The
        # imported Oracle rule is still the exact settlement meaning
        # for that label. Plain Draw and Other stay correct-score
        # outcomes and never widen into Multiscores groups here.
        if "," in outcome or outcome in (
                "Other Homewin", "Other Awaywin"):
            word = og.grade_multiscore(
                mr.home_goals, mr.away_goals, outcome)
            if word is not None and key == "correct_score:exact":
                return _win_loss(word == "win", odds)
        return _not_gradeable(
            "unparseable correct score outcome: %r" % (outcome,))
    return _win_loss(
        score == (int(match.group(1)), int(match.group(2))), odds)


# Known families whose settlement basis is absent from the result
# feed. The rule exists and refuses by name, like to_qualify, so one
# such pick cannot stop scoring, learning, settlement and health for
# the whole board. None of these reasons invents a result.
_UNAVAILABLE_FAMILY_REASONS = {
    "player_props": (
        "player prop needs player-level result data, which the "
        "result feed does not carry"),
    "timing": (
        "timing market needs goal timing or goal order data, which "
        "the result feed does not carry"),
    "specials": (
        "specials market needs its named event result, which the "
        "result feed does not carry"),
    "consecutive_goals": (
        "consecutive-goals market needs the goal sequence, which "
        "the result feed does not carry"),
    "early_up": (
        "early-up market is path dependent and needs the in-play "
        "lead history, which the result feed does not carry"),
}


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
        # Name-first settlement identity, matching market_grade_key:
        # a corner or count market stamped halves or handicap still
        # settles on its count, never on goals.
        low_market = market.lower()
        if "corner" in low_market:
            fam = "corners"
        elif key.startswith("count:"):
            fam = "cards_shots_fouls_offsides"
        if market in ("Home No Bet", "Away No Bet"):
            # The named side is the refund side, whatever family
            # stamp the pick carries. Home No Bet offers Draw and
            # Away and pushes on a home win. Away No Bet offers
            # Home and Draw and pushes on an away win. An outcome
            # the market does not offer refuses before any push.
            offered = (("Draw", "Away") if market == "Home No Bet"
                       else ("Home", "Draw"))
            if outcome not in offered:
                return _not_gradeable(
                    "outcome %r is not offered on %r, refusing to "
                    "guess" % (outcome, market))
            refund_side = "home" if market == "Home No Bet" else "away"
            if _result_token_wins(
                    refund_side, mr.home_goals, mr.away_goals):
                return {"outcome": "P", "outcome_word": "push",
                        "profit_fraction": 0.0,
                        "profit_units": 0.0, "reason": None}
            return _win_loss(
                _result_token_wins(
                    outcome, mr.home_goals, mr.away_goals), odds)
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
            side = _bare_side_from_outcome(outcome)
            if side is None:
                return _not_gradeable(f"unparseable DNB outcome: {outcome!r}")
            return _grade_via_leg(f"dnb_{side}", mr, odds)
        if fam == "asian_handicap":
            hcp = _spec_value(spec, "hcp")
            if hcp is None:
                return _not_gradeable(f"AH pick without hcp specifier: {spec!r}")
            side, written_line = _asian_handicap_side_and_line(outcome)
            if side is None:
                return _not_gradeable(f"unparseable AH outcome: {outcome!r}")
            # Bookie hcp is the HOME handicap: Away line is -hcp.
            line = hcp if side == "home" else -hcp
            if written_line is not None and abs(written_line - line) > 1e-9:
                # The outcome writes the side's own line and the
                # specifier writes the home line, so the two name
                # the same proposition only when they agree on
                # these terms. A disagreement means one record is
                # wrong, and grading either guesses which.
                return _not_gradeable(
                    f"unparseable AH outcome: {outcome!r} written "
                    f"line {written_line} disagrees with hcp "
                    f"specifier {spec!r}, refusing to guess")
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
        if fam in ("btts", "gg_ng_2plus"):
            if fam == "gg_ng_2plus" and market != "GG/NG 2+":
                return _not_gradeable(
                    "gg_ng_2plus stamp on non GG/NG 2+ market %r" % market)
            if "&" in market or "&" in outcome:
                # A combination market stamped as plain both teams
                # to score is mapped and evaluated, never priced as
                # a candidate source. Its combined settlement
                # meaning is not proven in this adapter, so refuse
                # as a known missing basis instead of calling the
                # signed record malformed or guessing one leg.
                return _not_gradeable(
                    "combo outcome semantics not proven for market "
                    "%r and outcome %r, refusing to guess"
                    % (market, outcome))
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
            if key == "halves:highest":
                first = _half_score(mr, "1st Half")
                second = _half_score(mr, "2nd Half")
                if first is None or second is None:
                    return _not_gradeable(
                        "highest-scoring-half market needs a sound "
                        "half-time score")
                if market.startswith("Home "):
                    first_value, second_value = first[0], second[0]
                elif market.startswith("Away "):
                    first_value, second_value = first[1], second[1]
                else:
                    first_value = first[0] + first[1]
                    second_value = second[0] + second[1]
                realised = (
                    "1st half" if first_value > second_value
                    else "2nd half" if second_value > first_value
                    else "equal")
                if outcome.strip().lower() not in (
                        "1st half", "2nd half", "equal"):
                    return _not_gradeable(
                        "unparseable highest-scoring-half outcome: %r"
                        % (outcome,))
                return _win_loss(
                    outcome.strip().lower() == realised, odds)
            if key in ("halves:dnb:fh", "halves:dnb:sh"):
                score = _half_score(
                    mr,
                    "1st Half" if key.endswith(":fh") else "2nd Half")
                if score is None:
                    return _not_gradeable(
                        "half draw-no-bet market needs a sound "
                        "half-time score")
                side = _bare_side_from_outcome(outcome)
                if side is None:
                    return _not_gradeable(
                        "unparseable half draw-no-bet outcome: %r"
                        % (outcome,))
                if score[0] == score[1]:
                    return {"outcome": "P", "outcome_word": "push",
                            "profit_fraction": 0.0,
                            "profit_units": 0.0, "reason": None}
                won = (score[0] > score[1] if side == "home"
                       else score[1] > score[0])
                return _win_loss(won, odds)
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
            if "Win Both Halves" in market \
                    or "Win Either Half" in market:
                # The Oracle leg settles the Yes proposition: win
                # both halves, or outscore in either half. A No
                # outcome is the exact complement through the same
                # win and loss helper, so letter, word, profit
                # fraction and profit units can never disagree.
                # Two outcome spellings name that Yes proposition:
                # the word Yes itself, and the side word when it
                # names the same side the market names, as in the
                # recorded pick market "Home Win Either Half" with
                # outcome "Home". The opposite side word, a market
                # with no side, and every other outcome word refuse
                # below, because their proposition is not proven.
                # The side word must be a separate word, with a
                # space after it, as in every proven producer shape
                # ("Home Win Either Half", "Home To Win Either
                # Half", "Home Team to Win Either Half"). A bare
                # prefix would read a name that merely starts with
                # the letters Home or Away, such as "Homestead Win
                # Either Half", as naming that side and guess the
                # booked proposition.
                side = ("home" if market.startswith("Home ")
                        else "away" if market.startswith("Away ")
                        else None)
                if outcome in ("Yes", "No"):
                    yes = outcome == "Yes"
                elif side is not None and outcome == side.capitalize():
                    yes = True
                else:
                    yes = None
                if side is None or yes is None:
                    return _not_gradeable(
                        "unparseable win-halves market %r outcome "
                        "%r" % (market, outcome))
                leg = ("wbh_%s" if "Win Both Halves" in market
                       else "weh_%s") % side
                graded = _grade_via_leg(leg, mr, odds)
                if graded.get("outcome") not in ("W", "L"):
                    return graded
                yes_won = graded["outcome"] == "W"
                return _win_loss(
                    yes_won if yes else not yes_won,
                    odds)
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
            # Or-Any combos grade directly from the FT score
            # (the oracle has no union leg for them); the rest route
            # through the oracle's cs_/wtn_ legs, whose fh_/sh_
            # prefixes grade the half score (a missing HT score is
            # not_gradeable, never graded from the FT score). A No
            # outcome is the complement of Yes, for a team clean
            # sheet and for win to nil alike, so it grades from
            # the same Yes leg with the result turned over. Any
            # other outcome word refuses by name.
            if outcome not in ("Yes", "No"):
                return _not_gradeable(
                    f"unparseable clean-sheet outcome: {outcome!r}")
            side = "home" if "Home" in market else ("away" if "Away" in market else None)
            if key == "clean_sheet:or_any":
                if outcome not in ("Yes", "No"):
                    return _not_gradeable(
                        "unparseable Or-Any-Clean-Sheet outcome: %r"
                        % (outcome,))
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
                if outcome == "No":
                    won = not won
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
            graded = _grade_via_leg(_tmpl % side, mr, odds)
            if outcome == "Yes" \
                    or graded["outcome"] == "not_gradeable":
                return graded
            # No wins exactly where Yes loses. The stake
            # fraction and profit are rebuilt at this leg's
            # own odds, never negated from the Yes profit.
            flipped = {"W": "L", "L": "W"}.get(graded["outcome"])
            if flipped is None:
                return _not_gradeable(
                    f"clean-sheet No graded {graded['outcome']} "
                    f"-- cannot complement")
            return _win_loss(flipped == "W", odds)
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
            if key == "both_halves:team_score":
                first = _half_score(mr, "1st Half")
                second = _half_score(mr, "2nd Half")
                if first is None or second is None:
                    return _not_gradeable(
                        "score-in-both-halves market needs a sound "
                        "half-time score")
                if outcome not in ("Yes", "No"):
                    return _not_gradeable(
                        "unparseable score-in-both-halves outcome: %r"
                        % (outcome,))
                if market.startswith("Home "):
                    index = 0
                elif market.startswith("Away "):
                    index = 1
                else:
                    return _not_gradeable(
                        "score-in-both-halves market does not name "
                        "a side: %r" % (market,))
                scored_both = first[index] > 0 and second[index] > 0
                return _win_loss(
                    scored_both if outcome == "Yes"
                    else not scored_both, odds)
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
            low = market.lower()
            if "odd/even" in low:
                pair = _count_pair(mr, "corners", market)
                if pair is None:
                    return _not_gradeable(
                        "odd/even corners market needs the corner "
                        "count for its period, which the result "
                        "feed did not carry")
                value = _goal_quantity(market, pair[0], pair[1])
                label = outcome.strip().lower()
                if label not in ("odd", "even"):
                    return _not_gradeable(
                        "unparseable odd/even corners outcome: %r"
                        % (outcome,))
                return _win_loss(
                    value % 2 == (1 if label == "odd" else 0), odds)
            if "handicap" in low:
                handicap = re.fullmatch(
                    r"(Home|Away)\s*\(([+-][\d.]+)\)",
                    outcome.strip())
                if not handicap:
                    return _not_gradeable(
                        "corner handicap outcome %r does not carry "
                        "a signed line, refusing to guess"
                        % (outcome,))
                pair = _count_pair(mr, "corners", market)
                if pair is None:
                    return _not_gradeable(
                        "corner handicap market needs the corner "
                        "count for its period, which the result "
                        "feed did not carry")
                line = float(handicap.group(2))
                if not og.is_settleable_line(line):
                    return _not_gradeable(
                        "corner handicap line %s is not a whole, "
                        "half or quarter line, refusing to guess"
                        % (line,))
                goals_for, goals_against = (
                    (pair[0], pair[1])
                    if handicap.group(1) == "Home"
                    else (pair[1], pair[0]))
                word = og.grade_asian_handicap(
                    goals_for, goals_against, line)
                if word is None:
                    return _not_gradeable(
                        "corner handicap line %s could not be "
                        "graded" % (line,))
                frac = STAKE_FRACTION[word]
                return {"outcome": og.RESULT_LETTER[word],
                        "outcome_word": word,
                        "profit_fraction": frac,
                        "profit_units": profit_units(frac, odds)
                        if odds is not None else None,
                        "reason": None}
            if "last corner" in low or "xth corner" in low \
                    or "first corner" in low:
                return _not_gradeable(
                    "corner order market %r needs the corner "
                    "sequence, which the result feed does not "
                    "carry" % (market,))
            if "1x2" in low or "range" in low:
                pair = _count_pair(mr, "corners", market)
                if pair is None:
                    return _not_gradeable(
                        "corner market %r needs the corner count "
                        "for its period, which the result feed "
                        "did not carry" % (market,))
                if "1x2" in low:
                    won = _result_token_wins(
                        outcome, pair[0], pair[1])
                    if won is None:
                        return _not_gradeable(
                            "unparseable corner 1X2 outcome: %r"
                            % (outcome,))
                    return _win_loss(won, odds)
                value = _goal_quantity(market, pair[0], pair[1])
                won = _range_wins(outcome, value)
                if won is None:
                    return _not_gradeable(
                        "unparseable corner range outcome: %r"
                        % (outcome,))
                return _win_loss(won, odds)
            return _count_total_grade(
                mr, "corners", market, outcome, spec, odds)
        if fam == "cards_shots_fouls_offsides":
            if "player" in market.lower():
                return _not_gradeable(
                    "player count market %r needs player-level "
                    "result data, which the result feed does not "
                    "carry" % (market,))
            stat = None
            low = market.lower()
            if "card" in low or "booking" in low:
                stat = "cards"
            elif "shot" in low:
                stat = ("sot" if ("on target" in low or "sot" in low)
                        else "shots")
            elif "foul" in low:
                stat = "fouls"
            elif "offside" in low:
                stat = "offsides"
            if stat is None:
                return _not_gradeable(
                    "count market %r needs a stat count that the "
                    "result feed does not carry" % (market,))
            return _count_total_grade(
                mr, stat, market, outcome, spec, odds)
        if fam == "shots_on_target":
            # Match total or team scope, graded on the result feed
            # shots-on-target pair in the named period. A half market
            # refuses because the feed carries no half pair, and a
            # missing count never becomes a made-up zero.
            return _count_total_grade(
                mr, "sot", market, outcome, spec, odds)
        if fam == "goal_bounds":
            # Scope rides in the market name for half and team
            # variants, and sometimes in an outcome prefix. Grading
            # a first-half or team bound on the full-time total is a
            # silent mis-grade, so the period and side are resolved
            # before the range test.
            score = _period_score(mr, market)
            if score is None:
                return _not_gradeable(
                    "half goal-bounds market needs a sound "
                    "half-time score")
            label = outcome.strip()
            prefix = re.match(r"(Home|Away)\s+(.+)$", label)
            if prefix:
                value = score[0] if prefix.group(1) == "Home" \
                    else score[1]
                label = prefix.group(2)
            else:
                value = _goal_quantity(market, score[0], score[1])
            won = _range_wins(label, value)
            if won is None:
                return _not_gradeable(
                    "goal-bounds range is ambiguous from the "
                    "recorded outcome text %r, never guessed"
                    % (outcome,))
            return _win_loss(won, odds)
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
            m_union = re.match(
                r"(Home|Away|Draw)(?: Team)? Or "
                r"(GG/NG|Any Clean Sheet)$", market)
            if m_union and outcome in ("Yes", "No"):
                side_won = _result_token_wins(
                    m_union.group(1), mr.home_goals, mr.away_goals)
                other = (
                    mr.home_goals > 0 and mr.away_goals > 0
                    if m_union.group(2) == "GG/NG"
                    else mr.home_goals == 0 or mr.away_goals == 0)
                union = side_won or other
                return _win_loss(
                    union if outcome == "Yes" else not union, odds)
            m_total_gg = re.fullmatch(
                r"(Over|Under)\s+([\d.]+)\s*&\s*(Yes|No)", outcome)
            if m_total_gg:
                line = float(m_total_gg.group(2))
                total = mr.home_goals + mr.away_goals
                total_won = (
                    total > line if m_total_gg.group(1) == "Over"
                    else total < line)
                gg = mr.home_goals > 0 and mr.away_goals > 0
                gg_won = gg if m_total_gg.group(3) == "Yes" else not gg
                return _win_loss(total_won and gg_won, odds)
            m_ht_ft_total = re.fullmatch(
                r"(Home|Draw|Away)/(Home|Draw|Away)\s*&\s*"
                r"(Over|Under)\s+([\d.]+)", outcome)
            if m_ht_ft_total and (
                    "halftime/fulltime" in market.lower()
                    or "ht/ft" in market.lower()):
                # The same outcome text is a double chance joined
                # with a total on a double-chance market. The market
                # name decides which settlement meaning applies.
                half = _half_score(mr, "1st Half")
                if half is None:
                    return _not_gradeable(
                        "half-time/full-time and total market needs "
                        "a sound half-time score")
                half_won = _result_token_wins(
                    m_ht_ft_total.group(1), half[0], half[1])
                full_won = _result_token_wins(
                    m_ht_ft_total.group(2),
                    mr.home_goals, mr.away_goals)
                total_score = (
                    half if "1st half total" in market.lower()
                    else (mr.home_goals, mr.away_goals))
                line = float(m_ht_ft_total.group(4))
                total = total_score[0] + total_score[1]
                total_won = (
                    total > line
                    if m_ht_ft_total.group(3) == "Over"
                    else total < line)
                return _win_loss(
                    half_won and full_won and total_won, odds)
            # Half result and total shapes settle both legs in the
            # named half. HT DC and Over/Under is the half-time
            # double chance joined with the half-time total.
            period_market = market
            if market.lower().startswith("ht dc"):
                period_market = "1st Half"
            period_score = _period_score(mr, period_market)
            if period_score is None:
                return _not_gradeable(
                    "half result-and-total market needs a sound "
                    "half-time score")
            m_or = _R_AND_TOTALS_OR.match(market)
            if m_or and outcome in ("Yes", "No"):
                if period_score != (mr.home_goals, mr.away_goals):
                    side_won = _result_token_wins(
                        m_or.group(1),
                        period_score[0], period_score[1])
                    total = _spec_value(spec, "total")
                    if total is None:
                        return _not_gradeable(
                            "half OR market without total specifier: "
                            "%r" % (spec,))
                    if not og.is_half(total):
                        return _not_gradeable(
                            "half OR market needs a half line: %r"
                            % (spec,))
                    period_total = period_score[0] + period_score[1]
                    total_won = (
                        period_total > total
                        if m_or.group(2) == "Over"
                        else period_total < total)
                    union = side_won or total_won
                    return _win_loss(
                        union if outcome == "Yes" else not union,
                        odds)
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
                won_side = _result_token_wins(
                    m_dc.group(1), period_score[0], period_score[1])
                line = float(m_dc.group(3))
                total = period_score[0] + period_score[1]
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
            won_side = _result_token_wins(
                m.group(1), period_score[0], period_score[1])
            line = float(m.group(3))
            total = period_score[0] + period_score[1]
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
        if fam in ("exact_goals", "odd_even"):
            score = _period_score(mr, market)
            if score is None:
                return _not_gradeable(
                    "half exact-goals or odd/even market needs a "
                    "sound half-time score")
            value = _goal_quantity(market, score[0], score[1])
            if fam == "exact_goals":
                won = _range_wins(outcome, value)
                if won is None:
                    return _not_gradeable(
                        "unparseable exact-goals outcome: %r"
                        % (outcome,))
                return _win_loss(won, odds)
            label = outcome.strip().lower()
            if label not in ("odd", "even"):
                return _not_gradeable(
                    "unparseable odd/even outcome: %r" % (outcome,))
            return _win_loss(
                value % 2 == (1 if label == "odd" else 0), odds)
        if fam == "winning_margin":
            score = _period_score(mr, market)
            if score is None:
                return _not_gradeable(
                    "half winning-margin market needs a sound "
                    "half-time score")
            label = outcome.strip().lower()
            if label == "draw":
                return _win_loss(score[0] == score[1], odds)
            match = re.fullmatch(r"(home|away) by (\d+)(\+)?", label)
            if not match:
                return _not_gradeable(
                    "unparseable winning-margin outcome: %r"
                    % (outcome,))
            margin = (score[0] - score[1]
                      if match.group(1) == "home"
                      else score[1] - score[0])
            wanted = int(match.group(2))
            return _win_loss(
                margin >= wanted if match.group(3)
                else margin == wanted, odds)
        if fam == "which_team_to_score":
            score = _period_score(mr, market)
            if score is None:
                return _not_gradeable(
                    "half which-team-to-score market needs a sound "
                    "half-time score")
            won = {
                "none": score[0] == 0 and score[1] == 0,
                "only home": score[0] > 0 and score[1] == 0,
                "only away": score[1] > 0 and score[0] == 0,
                "both teams": score[0] > 0 and score[1] > 0,
            }.get(outcome.strip().lower())
            if won is None:
                return _not_gradeable(
                    "unparseable which-team-to-score outcome: %r"
                    % (outcome,))
            return _win_loss(won, odds)
        if fam == "combos":
            low = market.lower()
            if "ht/ft" in low or "halftime/fulltime" in low:
                return _not_gradeable(
                    "combo outcome semantics not proven for market "
                    "%r and outcome %r, refusing to guess"
                    % (market, outcome))
            if "smart combo" in low:
                score = _period_score(mr, market)
                if score is None:
                    return _not_gradeable(
                        "half Smart Combo market needs a sound "
                        "half-time score")
                won = _smart_combo_wins(outcome, score[0], score[1])
                if won is None:
                    return _not_gradeable(
                        "combo outcome semantics not proven for %r, "
                        "refusing to guess" % (outcome,))
                return _win_loss(won, odds)
            parts = [part.strip() for part in outcome.split("&")]
            if len(parts) != 2:
                return _not_gradeable(
                    "combo outcome semantics not proven for %r, "
                    "refusing to guess" % (outcome,))
            if "both teams score" in low:
                # A named half both-teams-score leg settles in that
                # half beside the full-time result. A market naming
                # no half settles both legs at full time, never in
                # an assumed second half.
                if "1st half" in low or "2nd half" in low:
                    half_market = (
                        "1st Half" if "1st half" in low
                        else "2nd Half")
                    half = _half_score(mr, half_market)
                    if half is None:
                        return _not_gradeable(
                            "combo with half both-teams-score "
                            "needs a sound half-time score")
                    gg_score = half
                else:
                    gg_score = (mr.home_goals, mr.away_goals)
                result = _result_token_wins(
                    parts[0], mr.home_goals, mr.away_goals)
                gg = _gg_token_wins(
                    parts[1], gg_score[0], gg_score[1])
            else:
                score = _period_score(mr, market)
                if score is None:
                    return _not_gradeable(
                        "half combo needs a sound half-time score")
                result = _result_token_wins(
                    parts[0], score[0], score[1])
                gg = _gg_token_wins(parts[1], score[0], score[1])
            if result is None or gg is None:
                return _not_gradeable(
                    "combo outcome semantics not proven for %r, "
                    "refusing to guess" % (outcome,))
            return _win_loss(result and gg, odds)
        if fam == "correct_score":
            return _correct_score_grade(
                key, market, outcome, mr, odds)
        if fam == "ht_ft":
            half = _half_score(mr, "1st Half")
            if half is None:
                return _not_gradeable(
                    "half-time/full-time market needs a sound "
                    "half-time score")
            parts = [part.strip() for part in outcome.split("/")]
            if len(parts) != 2:
                return _not_gradeable(
                    "unparseable half-time/full-time outcome: %r"
                    % (outcome,))
            half_result = _result_token_wins(
                parts[0], half[0], half[1])
            full_result = _result_token_wins(
                parts[1], mr.home_goals, mr.away_goals)
            if half_result is None or full_result is None:
                return _not_gradeable(
                    "unparseable half-time/full-time outcome: %r"
                    % (outcome,))
            return _win_loss(half_result and full_result, odds)
        if fam == "bookings":
            # Oracle bookings arithmetic: a yellow card counts one
            # booking and a red card counts two. Booking points
            # count ten for a yellow card and twenty-five for a red
            # card. Plain card count is a different market and must
            # never settle either shape. The feed carries no half
            # yellow and red split, so half bookings refuse by name.
            if _is_first_half(market) or _is_second_half(market):
                return _not_gradeable(
                    "half bookings market %r needs the half yellow "
                    "and red card split, which the result feed "
                    "does not carry" % (market,))
            if mr.yellow is None or mr.red is None:
                return _not_gradeable(
                    "bookings market %r needs the yellow and red "
                    "card split, which the result feed did not "
                    "carry" % (market,))
            total = _spec_value(spec, "total")
            if total is None:
                match = re.search(
                    r"Over\s+([\d.]+)|Under\s+([\d.]+)", outcome)
                total = float(match.group(1) or match.group(2)) \
                    if match else None
            side = ("over" if "Over" in outcome
                    else "under" if "Under" in outcome else None)
            if total is None or side is None:
                return _not_gradeable(
                    "unparseable bookings outcome: %r" % (outcome,))
            if not og.is_settleable_line(total):
                return _not_gradeable(
                    "bookings line %s is not a whole, half or "
                    "quarter line, refusing to guess" % (total,))
            if "point" in market.lower():
                pair = (10 * mr.yellow[0] + 25 * mr.red[0],
                        10 * mr.yellow[1] + 25 * mr.red[1])
            else:
                pair = (mr.yellow[0] + 2 * mr.red[0],
                        mr.yellow[1] + 2 * mr.red[1])
            value = _goal_quantity(market, pair[0], pair[1])
            word = og.grade_asian_total(value, total, side)
            if word is None:
                return _not_gradeable(
                    "bookings line %s could not be graded" % (total,))
            frac = STAKE_FRACTION[word]
            return {"outcome": og.RESULT_LETTER[word],
                    "outcome_word": word,
                    "profit_fraction": frac,
                    "profit_units": profit_units(frac, odds)
                    if odds is not None else None,
                    "reason": None}
        if fam == "winning_method":
            label = outcome.strip().lower()
            regular = {
                "home in regular time": mr.home_goals > mr.away_goals,
                "away in regular time": mr.away_goals > mr.home_goals,
                "draw in regular time": mr.home_goals == mr.away_goals,
            }.get(label)
            if regular is not None:
                return _win_loss(regular, odds)
            return _not_gradeable(
                "winning-method outcome %r needs the overtime, "
                "penalties or whole-round result, which the result "
                "feed does not carry" % (outcome,))
        if fam in _UNAVAILABLE_FAMILY_REASONS:
            return _not_gradeable(_UNAVAILABLE_FAMILY_REASONS[fam])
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
