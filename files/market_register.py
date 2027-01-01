"""Expanded market register (F-327, 11 Dec 2026 audit).

Peter's rule: every market a fixture comes with is analysed and
considered. The 11 Dec inventory carried 316 distinct market names;
only 30.7% of rows mapped to the 22-family register and the story
pool priced 17 market types. This module classifies EVERY book
market name into a family with an honest stage:

- "selectable": priced from a data-backed basis (the Dixon-Coles
  score grid / measured rates) and allowed to ship, subject to the
  normal gates. One grid prices all its groupings coherently --
  1X2, totals, team totals, handicaps, BTTS, clean sheet and goal
  bounds are cell sums of the same distribution, so they cannot
  contradict each other (Dixon & Coles 1997; grid-derivation
  practice summarised at predictionengine.app/learn/dixon-coles-
  soccer-model and sekin.in Dixon-Coles write-up, checked 11 Dec).
- "shadow": priced/recorded for proof accumulation, never ships
  until its family proof bar passes (corners extended types while
  the corners NB proof fails; clean sheet; exact-goals variants).
  An unproven market widened straight into selection repeats the
  halves mistake: apparent edge from an uncalibrated model is
  usually model error (footinsights.com, "Can you beat the
  bookmaker with maths?", checked 11 Dec).
- "record_only": counted in coverage with a named reason, not
  priced -- no data basis exists (player props without a player
  model, bookings/cards cut family, timing/specials). Coverage
  denominators are published, never silently dropped (coverage-
  gate auditing practice, dev.to 19.66% coverage audit, checked
  11 Dec).

Unknown names classify record_only/"unmapped" -- counted, never
silent. Classification is name-based and ordered: corners and
player markets are matched before generic handicap/half buckets
(the audit-06 misfiling: Corner Handicap landed in the goals-
handicap bucket, 1H corners in halves).
"""

import re
import re as _re

__all__ = ["classify_market", "register_summary", "STAGES",
           "SELECTABLE_FAMILIES", "SHADOW_FAMILIES", "NON_GOALS",
           "is_gg_no", "is_under_direction", "is_simulated_fixture",
           "display_market_name", "selection_display_label",
           "canonical_market_identity", "effective_market_name"]


def _name_tokens(value):
    return _re.findall(r"[a-z]+", str(value or "").lower())


def _normalised_market(value):
    """Market name in the native judge token form (lane 425).

    Punctuation and whitespace runs become single spaces, so
    "Win-Either-Half", a double-spaced "Win Either Half" and
    "Both Halves - Under 1.5" judge as the plain spellings.
    A decimal line such as 1.5 keeps its dot."""
    text = _re.sub(r"[^a-z0-9.]+", " ",
                   str(value or "").strip().lower())
    return " ".join(token.strip(".") for token in text.split()
                    if token.strip("."))


def _exact_zero_score(tokens):
    """True for a Correct Score outcome that is exact zero only.

    "0:0", "00:00" and "Nil-Nil" judge exact zero, and so do
    the annotated spellings "0:0 draw" and "Nil-Nil (no
    goals)" (lane 425). A combo such as "0:0 or 1:1" names
    another score beside zero, so it is not exact zero only
    and stays lawful."""
    if len(tokens) < 2:
        return False
    head, rest = tokens[:2], tokens[2:]
    zero = head == ["nil", "nil"] or all(
        token.isdigit() and int(token) == 0 for token in head)
    return zero and all(
        token in ("draw", "no", "goal", "goals") for token in rest)


def _has_srl_marker(tokens):
    """SRL as a token, or dotted S.R.L. as consecutive letters.

    Separator variants judge the same (lane 393): "SRL League",
    "Alpha (Srl)" and "Alpha S.R.L." are the simulated marker,
    while a name merely containing the letters, such as
    Srlovci, is not."""
    if "srl" in tokens or "simulated" in tokens:
        return True
    return any(tokens[i:i + 3] == ["s", "r", "l"]
               for i in range(len(tokens) - 2))


def is_simulated_fixture(row):
    """True for Simulated Reality League fixtures (Peter: banned).

    SRL fixtures are not real fixtures. They are never acquired,
    analysed, arbitrated, slipped or booked. One shared classifier
    so every stage drops the same shapes by the named reason
    ``srl_simulated``: league, competition or country naming the
    simulated league in any separator spelling, or a team name
    carrying the SRL marker as a token or dotted letters."""
    if not isinstance(row, dict):
        return False
    for key in ("league", "competition", "country", "country_name",
                "category_name"):
        if _has_srl_marker(_name_tokens(row.get(key))):
            return True
    cat = row.get("category")
    if isinstance(cat, dict) \
            and _has_srl_marker(_name_tokens(cat.get("name"))):
        return True
    for key in ("home", "away", "home_team", "away_team",
                "participant1Name", "participant2Name"):
        if _has_srl_marker(_name_tokens(row.get(key))):
            return True
    return False


_TOTAL_SPEC_RE = _re.compile(r"(?:^|&)total=([0-9]+(?:\.[0-9]+)?)")


def display_market_name(market, specifier=""):
    """Reader-facing market name with the X.5 template resolved.

    Sportradar template names carry a placeholder line: the raw
    name is "Both Halves Under X.5" and the line lives in the
    specifier (total=1.5). Peter, 24 Dec 2026: the market is
    "Both Halves Under 1.5 - No", so every reader surface prints
    the specifier line in place of X.5. The same class covers
    Both Halves Over X.5 and the Home, Draw and Away Team Or
    Over or Under X.5 combos. With no total in the specifier the
    name stands unchanged: a line is never invented. Booking
    identity is untouched; canonical_market_identity below is
    the equality form and specifier and outcome still match
    exactly.
    """
    name = " ".join(str(market or "").split())
    if "X.5" not in name:
        return name
    match = _TOTAL_SPEC_RE.search(str(specifier or ""))
    if match:
        return name.replace("X.5", match.group(1))
    # Story legs carry a bare line instead of a specifier
    # string; a plain number is that line, nothing else is.
    bare = str(specifier or "").strip()
    if _re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", bare):
        return name.replace("X.5", bare)
    return name


def scrub_template_text(text):
    """Reader prose never prints the X.5 template placeholder.

    Stored rationale, evidence strings and family tables can
    carry the raw Sportradar template name. Where the exact
    line is known the generators print it through
    display_market_name; this last-resort scrub names it a line
    market instead of inventing a line the text does not carry.
    """
    return str(text or "").replace(" X.5", " line").replace("X.5", "line")


def selection_display_label(market, specifier="", outcome=""):
    """One reader label for a selection, Peter's wording.

    Yes and No outcomes read "Both Halves Under 1.5 - No". Any
    other outcome follows the display name plainly, as in
    "Over/Under Over 1.5".
    """
    name = display_market_name(market, specifier)
    out = str(outcome or "").strip()
    if not out:
        return name
    if out.lower() in ("yes", "no"):
        return "%s - %s" % (name, out)
    return "%s %s" % (name, out)


def canonical_market_identity(market, specifier=""):
    """Equality form of a market name plus specifier.

    The template spelling and the display spelling are one
    identity: "Both Halves Under X.5" at total=1.5 equals
    "Both Halves Under 1.5" at total=1.5. The specifier stays
    in the identity, so a different line never matches.
    """
    spec = str(specifier or "").strip().lower()
    return (display_market_name(market, specifier).lower(), spec)

# Markers are in normalised market form (lane 433): the GG arm
# judges the same token form as every other register arm, so
# "GG-NG", "GG NG" and a hyphenated or double-spaced
# "Both Teams To Score" carry the marker the plain spellings do.
_GG_MARKERS = ("gg ng", "btts", "both teams to score", "both teams")


def is_gg_no(market, outcome, family=None):
    """True when the selection is the No side of a GG/BTTS market,
    plain or compound (Peter, 16 Dec 2026 13:24 WAT: GG-No banned
    exactly like Under, only GG-Yes whitelisted). GG-Yes is never
    banned by this check. Half GG/NG mixed outcomes (Yes/No,
    No/Yes) are not flagged; that decision is in the run rules."""
    m = _normalised_market(market)
    o = (outcome or "").strip().lower()
    fam = (family or "").strip().lower()
    oc = _re.sub(r"[^a-z0-9]", "", o)
    tokens = _re.findall(r"[a-z0-9]+", o)
    # Separator spellings judge as the code: "N/G" is NG. An
    # annotated No side judges by its first token, so
    # "No (GG No)" bans. A code-first annotated No side judges
    # by its token prefix, so "GG No (annotation)",
    # "GG-No (annotation)" and "BTTS No (annotation)" ban
    # (lane 436). Mixed "No/Yes", "GG No/Yes" and
    # "GG No or GG Yes" stay unflagged by the docstring
    # decision above.
    code_no_prefix = (
        tokens[:2] in (["gg", "no"], ["btts", "no"])
        and tokens[2:3] != ["yes"]
        and tokens[2:4] != ["or", "yes"]
        and tokens[2:5] not in (["or", "gg", "yes"],
                                ["or", "btts", "yes"]))
    no_side = (oc in ("no", "n", "ng", "ggno", "bttsno")
               or (tokens[:1] == ["no"] and tokens[1:2] != ["yes"])
               or code_no_prefix
               or ("&" in o
                   and oc.endswith(("no", "ggno", "bttsno"))))
    if fam in ("btts", "gg_ng", "both_teams_to_score") and no_side:
        return True
    if not any(marker in m for marker in _GG_MARKERS):
        return False
    return no_side


LOW_GOAL_BOUNDS = ("0-1", "0-2", "0", "1-2")

# Exact zero goal outcomes judge by token list on any market
# spelling (lane 436), as the native judge judges the plural
# forms. The register also judges the singular zero forms.
# Bare "0" is not in this list: it stays scoped to exact and
# multigoals markets below. "No goal or 1 goal" names another
# count beside zero and stays lawful.
_EXACT_ZERO_GOAL_OUTCOMES = (
    ["no", "goal"], ["no", "goals"],
    ["0", "goal"], ["0", "goals"],
    ["zero", "goal"], ["zero", "goals"])


def is_under_direction(market, outcome, family=None):
    """Under direction shape set, validator parity in one home.

    Never Under and never GG-No. The shape set mirrors the
    board validator: Both Halves Under Yes and Both Halves
    Over No, Or Under combos, GG-No, totals Under, low Goal
    Bounds, To Score In Both Halves No, and To Win Either
    Half No. Lawful shapes stay lawful: GG Yes, mixed half
    GG outcomes Yes/No and No/Yes, Goal Bounds 0-3, and the
    Over side of a totals market named Over or Under. Peter,
    24 Dec 2026 07:08 WAT, stated the Both Halves pair
    plainly: "Both Halves Under 1.5 - Yes" is banned and
    "Both Halves Under 1.5 - No" is not banned and allowed,
    in template spelling (X.5) and display spelling alike.
    Allowed in general is not a Tier 1 Over 1.5 leg: the
    3 odds and Enhanced definition gate still refuses it.
    An outcome that starts with Under is banned on any
    market, the wider slip builder fence that already stood.
    The slip builder and board presentation copies drifted
    from this set and let Home To Score In Both Halves No
    reach a Bold 20 slip on 24 December 2026, so both copies
    delegate here. When the producer lane fence on its own
    branch meets this branch, this helper is the one place
    to point at that fence.
    """
    # The market name normalises once, punctuation and
    # whitespace runs to single spaces like the native judge,
    # before every substring arm below (lane 425). A banned
    # leg does not become lawful by hyphenating the market
    # name or doubling its spaces, and the lawful Both Halves
    # Under 1.5 No exception keeps its plain shape.
    m = _normalised_market(market)
    o = (outcome or "").strip().lower()
    fam = (family or "").strip().lower()
    if o.startswith("under") or o == "u":
        return True
    # The outcome naming GG-No itself is banned whatever label
    # the market carries, the arbiter_card fence shape.
    if o.replace(" ", "").replace("-", "") in ("ggno", "bttsno"):
        return True
    if m in ("gg", "btts") and o in ("no", "ng"):
        return True
    # Compound outcomes carry the banned leg as a token, for
    # example Smart Combo "Home / Over 1.5 / NG" and
    # "Away / Under 2.5". The lawful Over side of an
    # Over/Under market is the bare outcome "Over X.5" and
    # carries neither token.
    if re.search(r"\bunder\b", o) and not o.startswith("over"):
        return True
    if re.search(r"\bng\b", o):
        return True
    # An Under proposition affirmed by Yes is Under direction
    # however the market is named, for example market
    # "Under 2.5 Goals" outcome Yes (lane 393). The No
    # complement is the Over side and stays lawful, as does
    # the Over side of a market naming both Over and Under.
    # Both Halves Under is judged by its own arms below:
    # Yes banned, No allowed.
    market_tokens = set(re.findall(r"[a-z]+", m))
    outcome_tokens = set(re.findall(r"[a-z]+", o))
    outcome_token_list = re.findall(r"[a-z0-9]+", o)
    if "under" in market_tokens and "over" not in market_tokens \
            and "both halves under" not in m \
            and "yes" in outcome_tokens:
        return True
    # Exact zero goals is the Under side in exact clothing:
    # Exact Goals "0", Multigoals "No goal" and Which Team
    # To Score "None" all win only on no goals. The outcome
    # judges by token form (lane 433), so "No-goal",
    # "No goals" and a double-spaced "No  goal" ban like
    # "No goal", while "No goal or 1 goal" names another
    # count beside zero and stays lawful. The token list
    # judges without depending on the market spelling
    # (lane 436), so Multi-Goals and Total Goals ban like
    # Exact Goals. Bare "0" stays scoped to exact and
    # multigoals markets.
    if outcome_token_list in _EXACT_ZERO_GOAL_OUTCOMES \
            or (("exact goals" in m or "multigoals" in m)
                and outcome_token_list == ["0"]):
        return True
    if "which team to score" in m and o == "none":
        return True
    # Correct Score exact zero is Under direction in exact
    # clothing, every separator spelling: "0:0", "0-0",
    # "Nil-Nil", "00:00" and the annotated "0:0 draw" judge
    # as the native judge judges them (lanes 414 and 425).
    # One-sided zero scores and a "0:0 or 1:1" combo, which
    # is not exact zero only, stay lawful.
    if {"correct", "score"} <= market_tokens \
            and _exact_zero_score(re.findall(r"[a-z0-9]+", o)):
        return True
    # Both-halves arms judge by outcome token, never exact
    # equality, so "Yes." and "Yes - both halves" ban like
    # plain Yes (lane 414). The lawful exception is the No
    # token on Both Halves Under, plain or dashed; it carries
    # no yes token and stays lawful.
    if "both halves under" in m and "yes" in outcome_tokens:
        return True
    if "both halves over" in m and "no" in outcome_tokens:
        return True
    # Or Under combos ("Home Team Or Under X.5" / Yes) win on
    # the Under leg alone, so the market name bans them. The
    # totals market named Over or Under is not a combo: its
    # Over side is the lawful side and its Under side is
    # banned by the outcome arm above. Only that exact pairing
    # is exempt, so a combo market stays banned for every
    # outcome, an Over outcome included.
    if "or under" in m and not (
            "over or under" in m and o.startswith("over")):
        return True
    # The No complement of an Or Over market wins only when the
    # result part fails and the total stays Under. The No complement
    # of an Or GG market wins only when the result part fails and
    # GG-No holds. Both are banned direction, not lawful No sides.
    if o == "no" and (" or over " in m or m.endswith(" or gg ng")):
        return True
    if "or under" in o:
        return True
    if is_gg_no(market, outcome, family):
        return True
    if fam in ("totals", "asian_totals", "team_totals") \
            and o.startswith("under"):
        return True
    if ("total" in m or "over under" in m
            or re.search(r"\bo u\b", m)) and "under" in o:
        return True
    if "goal bounds" in m and o.replace(" ", "") \
            in LOW_GOAL_BOUNDS:
        return True
    # Exact-count low ranges are Under by another name: the
    # same low ranges banned on Goal Bounds. Exact zero goal
    # token lists already judged above on any market
    # spelling. Wide 0-anchored ranges such as 0-3 stay
    # lawful, as they do on Goal Bounds. Excluding the open
    # tail ("5+", "3+") settles as below the tail, also
    # Under-direction. Excluding one exact count, including
    # zero, is lawful.
    if ("exact goals" in m or "multigoals" in m
            or "goal range" in m) \
            and o.replace(" ", "") in LOW_GOAL_BOUNDS:
        return True
    if "excluded" in m and o.replace(" ", "").endswith("+"):
        return True
    # Either-half and both-halves scoring No judge by token,
    # with or without the "to": "Win Either Half" outcome
    # "No - Home" and "Home To Win Either Half" outcome "No."
    # ban like plain No, as the native judge bans them
    # (lane 414).
    if "to score in both halves" in m and "no" in outcome_tokens:
        return True
    if "either half" in m and "no" in outcome_tokens:
        return True
    if "result" in m and "total goals" in m and "under" in o:
        return True
    return False

STAGES = ("selectable", "shadow", "record_only")

# family -> (stage, reason)
_FAMILY_STAGE = {
    "1x2": ("selectable", "score grid"),
    "double_chance": ("selectable", "score grid union"),
    "draw_no_bet": ("selectable", "score grid, push-adjusted"),
    "asian_handicap": ("selectable", "score grid margin"),
    "handicap_3way": ("selectable", "score grid margin"),
    "totals": ("selectable", "score grid"),
    "asian_totals": ("selectable", "score grid, push-adjusted"),
    "team_totals": ("selectable", "score grid team margin"),
    "btts": ("selectable", "score grid, Yes side only; GG-No banned"),
    "both_halves": ("selectable", "half tensor shapes selectable; "
                    "Both Halves Under No measured rate only (D-18), "
                    "Both Halves Over Yes evaluated only"),
    "halves": ("selectable", "half tensor / measured rates"),
    "second_half_goals": ("selectable", "half tensor"),
    "result_and_totals": ("selectable", "score grid joint"),
    "goal_bounds": ("selectable", "score grid exact totals"),
    "excluded_number_of_goals": ("selectable", "score grid exact totals"),
    "draw_or_btts": ("selectable", "score grid union"),
    "to_qualify": ("selectable", "derived, labelled cup_tie_derived"),
    "corners": ("shadow", "NB proof bar not met; existing total/team "
                          "Over path unchanged, extended types shadow"),
    "clean_sheet": ("selectable", "score grid P(opponent 0); on by "
                    "Peter 16 Dec 2026, proof tracked not gating"),
    "win_to_nil": ("selectable", "score grid joint; on by Peter "
                   "16 Dec 2026, proof tracked not gating"),
    "exact_goals": ("shadow", "exact-variant grid pricing in "
                    "shadow_market_pricing, family proof bar "
                    "exact-goals not met"),
    "winning_margin": ("shadow", "score-grid margin pricing in "
                       "shadow_market_pricing, family proof bar "
                       "winning-margin not met"),
    "odd_even": ("shadow", "exact-variant grid pricing in "
                 "shadow_market_pricing, family proof bar "
                 "odd-even not met"),
    "which_team_to_score": ("shadow", "score-grid pricing in "
                            "shadow_market_pricing, family proof "
                            "bar which-team-to-score not met"),
    "shots_on_target": ("shadow", "partial count basis, no exact "
                        "variant pricing arm, family proof bar "
                        "shots-on-target not met"),
    "combos": ("shadow", "joint grid or half-tensor pricing in "
               "shadow_market_pricing where semantics parse, "
               "family proof bar combos not met"),
    "gg_ng_2plus": ("shadow", "grid-priced DF-1 record-only, Yes side "
                    "only; GG-No banned"),
    "correct_score": ("record_only", "signal only, never a leg"),
    "ht_ft": ("record_only", "no half-joint proof basis"),
    "player_props": ("record_only", "no player-level model"),
    "anytime_goalscorer": ("record_only", "no player-level model"),
    "cards_shots_fouls_offsides": ("record_only",
                                   "cut family (F-226), no basis"),
    "bookings": ("record_only", "cut family, no basis"),
    "timing": ("record_only", "no timing model"),
    "specials": ("record_only", "no data basis"),
    "winning_method": ("record_only",
                       "no overtime or penalties model; regular-time, "
                       "overtime and penalty outcomes cannot be priced "
                       "from the full-time score grid"),
    "consecutive_goals": ("record_only",
                          "no goal-sequence model; consecutive-goal "
                          "runs cannot be priced from the full-time "
                          "score grid alone"),
    "early_up": ("record_only", "path-dependent, no basis"),
    "unmapped": ("record_only", "unmapped name, counted not priced"),
}

# Explicit non-goals (audit fix 6, 13 Dec 2026): player markets are
# the largest offered group by count (81/625 fixtures carry a Players
# group) and are NOT priced -- there is no player-level model (no
# per-player minutes/role/rate basis; avg-squad players[] is identity
# + position only, distilled for the report, never a probability).
# Pricing them from team lambdas alone would invent player shares.
# They stay record_only in coverage denominators, named here so the
# board/report can state the non-goal instead of implying coverage.
# Revisit only with a fitted player model + proof bar, like shadow.
NON_GOALS = {
    "player_props": "explicit non-goal: no player-level model; "
                    "avg-squad players[] is report-only identity data",
    "anytime_goalscorer": "explicit non-goal: no player-level model; "
                          "registered and counted, never priced",
}

SELECTABLE_FAMILIES = frozenset(
    f for f, (s, _) in _FAMILY_STAGE.items() if s == "selectable")
SHADOW_FAMILIES = frozenset(
    f for f, (s, _) in _FAMILY_STAGE.items() if s == "shadow")


def effective_market_name(market):
    """Offered market identity name for one raw market row.

    Some offered rows carry a blank name and put the exact market
    name in desc, for example consecutive-goals markets. Blank name
    plus Yes or No outcome is not an identity: six different markets
    collapse into duplicates. Use desc only when name is blank.
    """
    if not isinstance(market, dict):
        return ""
    for key in ("name", "market_name", "market", "desc"):
        value = str(market.get(key) or "").strip()
        if value:
            return value
    return ""


def _family_for(name, desc=""):
    n = (name or "").strip() or (desc or "").strip()
    lname = n.lower()
    ldesc = (desc or "").lower()
    if not n:
        return "unmapped"
    if "goals in a row" in lname:
        return "consecutive_goals"
    # Team both-halves markets are team markets, not player
    # props: "Home To Score In Both Halves" carries no word
    # "team", so the player rule below misfiled it as
    # record-only while the batch scorer priced it as halves
    # (16 scored record-only contradictions on 24 Dec 2026).
    if lname in ("home to score in both halves",
                 "away to score in both halves"):
        return "both_halves"
    # Smart Combo is a pre-canned joint outcome whose text
    # states its legs (result / total / GG or NG). It is a
    # shadow combo, priced only when the outcome text parses
    # to a proven joint predicate, never a player prop.
    if "smart combo" in lname:
        return "combos"
    # Player / pre-canned first: outcomes name players, no model.
    if (lname.startswith("player") or lname.startswith("h2h")
            or "pre-canned" in lname
            or "goalscorer" in lname or "first to score" in lname
            or "team assists" in lname or "to score" in lname
            and "team" not in lname):
        if "anytime goalscorer" in lname:
            return "anytime_goalscorer"
        return "player_props"
    # Corners before handicap/half buckets (audit 06 misfiling).
    if "corner" in lname:
        return "corners"
    if "booking" in lname or "card" in lname or "sending off" in lname:
        return "bookings"
    if any(k in lname for k in ("foul", "offside", "throw-in",
                                "goal kick", "tackle", "save",
                                "posts and crossbars", "substitution")):
        return "cards_shots_fouls_offsides"
    if "shots on target" in lname or "shot" in lname:
        return "shots_on_target"
    if "clean sheet" in lname:
        return "clean_sheet"
    if "win to nil" in lname or "win to nil" in ldesc:
        return "win_to_nil"
    if "correct score" in lname or "multiscore" in lname:
        return "correct_score"
    if "halftime/fulltime" in lname or "ht/ft" in lname:
        return "ht_ft"
    if lname in ("1x2 - 1up", "1x2 - 2up", "1x2 - never down",
                 "double chance - 1up") or "lead by" in lname:
        return "early_up"
    if any(k in lname for k in ("next goal", "last goal", "xth goal",
                                "goal scored", "early goals",
                                "penalty", "overtime", "p. s.")):
        return "timing" if "goal" in lname else "specials"
    if "handicap" in lname:
        if "asian" in lname or "asian" in ldesc:
            return "asian_handicap"
        return "handicap_3way"
    if n in ("Home O/U", "Away O/U", "1st Half - Home O/U",
             "1st Half - Away O/U", "2nd Half - Home Team Total",
             "2nd Half - Away Team Total") or "team total" in lname:
        return "team_totals"
    if n == "Draw Or GG/NG":
        return "draw_or_btts"
    if "or over" in lname or "or under" in lname or "or gg" in lname \
            or "or any clean sheet" in lname:
        return "result_and_totals"
    if "&" in n:
        return "result_and_totals" if "over/under" in lname \
            or "total" in lname else "combos"
    if "goal bounds" in lname:
        return "goal_bounds"
    if "excluded" in lname:
        return "excluded_number_of_goals"
    if "exact goals" in lname or "multigoals" in lname \
            or "goal range" in lname:
        return "exact_goals"
    if "winning margin" in lname:
        return "winning_margin"
    if "odd/even" in lname:
        return "odd_even"
    if "which team to score" in lname:
        return "which_team_to_score"
    if n == "1X2":
        return "1x2"
    if n == "Double Chance":
        return "double_chance"
    if n == "Draw No Bet":
        return "draw_no_bet"
    if n == "Over/Under":
        return "totals"
    if "asian total" in lname:
        return "asian_totals"
    if n == "GG/NG 2+":
        # DF-1: both teams 2+ is its own shadow family, never the
        # selectable btts family the substring below would claim.
        return "gg_ng_2plus"
    if n in ("GG/NG", "BTTS", "Both Teams To Score") \
            or "gg/ng" in lname or "both teams to score" in lname:
        return "btts"
    if "both halves" in lname or "score in both halves" in lname \
            or "win both halves" in lname or "win either half" in lname \
            or "highest scoring half" in lname:
        return "both_halves" if "both halves" in lname else "halves"
    if "2nd half - total" in lname:
        return "second_half_goals"
    if "ht dc" in lname:
        return "result_and_totals"
    if "half" in lname or "1st h res" in lname:
        return "halves"
    if n == "Winning Method":
        return "winning_method"
    if n == "To Qualify":
        return "to_qualify"
    if "home no bet" in lname or "away no bet" in lname:
        return "double_chance"
    return "unmapped"


def classify_market(name, desc=""):
    """{family, stage, reason, analysable} for one book market name."""
    fam = _family_for(name, desc)
    stage, reason = _FAMILY_STAGE[fam]
    return {"family": fam, "stage": stage, "reason": reason,
            "analysable": stage in ("selectable", "shadow")}


def register_summary(market_names):
    """Coverage counts over an iterable of (name, desc) or names.

    Returns rows/names by stage and family, plus the unmapped names
    counted explicitly -- the denominator is always published.
    """
    by_stage = {s: {"rows": 0, "names": set()} for s in STAGES}
    by_family = {}
    unmapped = set()
    total = 0
    for item in market_names or []:
        if isinstance(item, (tuple, list)):
            name = item[0] if item else ""
            desc = item[1] if len(item) > 1 else ""
        else:
            name, desc = item, ""
        name = name or ""
        total += 1
        c = classify_market(name, desc)
        by_stage[c["stage"]]["rows"] += 1
        by_stage[c["stage"]]["names"].add(name)
        fam = by_family.setdefault(
            c["family"], {"rows": 0, "names": set(),
                          "stage": c["stage"], "reason": c["reason"]})
        fam["rows"] += 1
        fam["names"].add(name)
        if c["family"] == "unmapped":
            unmapped.add(name)
    return {
        "rows": total,
        "distinct_names": len(set(
            ((i[0] if isinstance(i, (tuple, list)) else i) or "")
            for i in (market_names or []))),
        "by_stage": {s: {"rows": v["rows"],
                         "distinct_names": len(v["names"])}
                     for s, v in by_stage.items()},
        "by_family": {f: {"rows": v["rows"],
                          "distinct_names": len(v["names"]),
                          "stage": v["stage"], "reason": v["reason"]}
                      for f, v in sorted(by_family.items())},
        "unmapped_names": sorted(unmapped),
    }
