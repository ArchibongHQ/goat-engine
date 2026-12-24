"""Selector market mapping extracted from story_selector.py.

Stage five of the selector extraction, built for the combined
reports DeepSeek recommendations owner lane. This module contains
only the deterministic market name mapping, the market agreement
check, and the leg market and outcome derivation, with no file,
network, environment, or engine state access. The selector
re-exports these names so existing callers keep the same behaviour
while later stages move. Oracle is not touched by this extraction,
and the Arbiter gains no new power from it.
"""

# --- Verifier interface -------------------------------------------------
# The Goal Verifier consumes story picks in the SAME market/outcome/odds/
# specifier shape as engine verdicts, so the two picks are directly
# comparable (agree = same market + same outcome). Story legs carry their
# own internal market names ("H2 Over 0.5", "Team Over", "Total Corners");
# the map below normalises them to the engine's Bookie market names,
# attested on the 2 Dec board (verdicts.json). A story market with no
# engine equivalent on the board keeps its own name (BTTS, Total Shots,
# team shots) -- it can never falsely agree with an engine pick.
# FIX PLAN §6 step 5 + §3(a) (5 Dec 2026, market-level whitelist D-b B2)
# as revised by Amendments A2 + A3 (5 Dec ~09:50/09:52 WAT): cut entries
# REMOVED, H1 Over 0.5 (1st Half Total Over 0.5 only), Total/Team
# Cards, Total/Team Shots, Total/Team Fouls, Total/Team Offsides
# (cards_shots_fouls_offsides). BTTS, Team Over (team_totals) and H2
# Over 0.5 (Second Half Goals Over) are RESTORED (A2). Corner story
# types (Total / Team Corners) STAY. New arms ADDED, Double Chance,
# Goal Bounds, To Qualify, Result & Total Goals ("1X2 & Over/Under";
# the "Or Over X.5" markets map to themselves via the fallthrough below,
# since their engine name IS their book name), and 2nd Half Double
# Chance.
ENGINE_MARKET_FOR_STORY = {
    "Over/Under": "Over/Under",
    # FIX (review F5, 5 Dec 2026): the story's "BTTS" maps to the
    # engine's "GG/NG" (Bookie's market name), the old "BTTS" ->
    # "BTTS" mapping could never match an engine candidate in batches
    # 5/6, so 13 BTTS story picks on the re-run board applied 0 times.
    "BTTS": "GG/NG",
    "Team Over": None,  # home -> "Home O/U", away -> "Away O/U"
    "1X2": "1X2",
    "DNB": "Draw No Bet",
    "AH": "Handicap",
    "Win Either Half": None,  # home -> "Home To Win Either Half", etc.
    "H1 Over 0.5": "1st Half - Over/Under",
    "H2 Over 0.5": "2nd Half - Total",
    "Both Halves Under 1.5 - No": "Both Halves Under X.5",
    # The banned Yes record carries the same offered identity; without
    # this map it read as a differently named market and the exact
    # Both Halves Under X.5 total=1.5 Yes outcome stayed unmodeled.
    "Both Halves Under 1.5 - Yes": "Both Halves Under X.5",
    # F-309: engine candidates carry the book name "Corners -
    # Over/Under"; mapping to "Total Corners" meant a story
    # corners-total leg could never match an engine candidate.
    "Total Corners": "Corners - Over/Under",
    "Team Home Corners": "Home Team Total Corners",
    "Team Away Corners": "Away Team Total Corners",
    "Double Chance": "Double Chance",
    "Goal Bounds": "Goal Bounds",
    "To Qualify": "To Qualify",
    "1X2 & Over/Under": "1X2 & Over/Under",
    "2nd Half - Double Chance": "2nd Half - Double Chance",
    # Phase 1 (10 Dec 2026): the new families' story labels, so the
    # handoff CAN express them. The story arms that produce these picks
    # land in Phase 2; the map lands now so coverage is expressible.
    "Draw or BTTS": "Draw Or GG/NG",
    "Asian Total": "Asian Total",
    "Handicap": "Handicap",
    "Excluded Goals": "Excluded Goals",
    "Double Chance & Total": "Double Chance & Total",
    "Shots on Target": "Shots on Target Over/Under",
    "Anytime Goalscorer": "Anytime Goalscorer",
    # D-27 (10 Dec 2026): the new families' story labels, so the
    # handoff CAN express them. The story arms that produce these picks
    # land in Phase 2; the map lands now so coverage is expressible.
    "Clean Sheet": None,  # home -> "Home Team Clean Sheet", away -> "Away Team Clean Sheet"
    "Win To Nil": None,  # home -> "Home Team Win To Nil", away -> "Away Team Win To Nil"
    "1st Half - Double Chance": "1st Half - Double Chance",
    "1st Half - 1X2": "1st Half - 1X2",
    "2nd Half - 1X2": "2nd Half - 1X2",
    "1st Half - Home O/U": "1st Half - Home O/U",
    "1st Half - Away O/U": "1st Half - Away O/U",
    "2nd Half - Home Team Total": "2nd Half - Home Team Total",
    "2nd Half - Away Team Total": "2nd Half - Away Team Total",
}

# Amendment A3 (5 Dec 2026): the Excluded Number of Goals family
# (canonical key excluded_number_of_goals; Bookie book names
# "Excluded Goals", "Excluded Goals - Home", "Excluded Goals - Away",
# "Excluded Goals - 1st Half") has NO story arm in Stage 1, the Goal
# Bounds story covers goals-count reasoning. An engine pick from that
# family therefore counts as AGREEING with a Goal Bounds story in the
# agreement check below, so it never flag-storms as a disagreement.
# Proof caveat: this family wins most of the time, so it is judged on
# value, not hit rate alone.
GOAL_BOUNDS_AGREEING_ENGINE_MARKETS = frozenset((
    "Excluded Goals", "Excluded Goals - Home", "Excluded Goals - Away",
    "Excluded Goals - 1st Half",
))

# Phase 1 (10 Dec 2026): A3-pattern coverage for the new families.
# Draw-or-BTTS agrees with a BTTS story (the BTTS leg is the value
# driver, the draw leg is the hedge); Asian Totals agrees with an
# Over/Under story (same goals-count reasoning, same distribution).
# Shots on Target and Anytime Goalscorer have no covering story yet , 
# their arms land in Phase 2, so they agree only with their own story
# label (ENGINE_MARKET_FOR_STORY above).
BTTS_AGREEING_ENGINE_MARKETS = frozenset((
    "Draw Or GG/NG",
))
TOTALS_AGREEING_ENGINE_MARKETS = frozenset((
    "Asian Total",
))


def markets_agree(story_market, engine_market):
    """Agreement check (A3): True when the two markets are the same
    market, or when the story market is Goal Bounds and the engine
    market is an Excluded Number of Goals variant (the GB story covers
    that family's goals-count reasoning). Every other pair disagrees
    on the market."""
    if story_market is not None and story_market == engine_market:
        return True
    if story_market == "Goal Bounds":
        return engine_market in GOAL_BOUNDS_AGREEING_ENGINE_MARKETS
    # NB: markets_agree receives the story market AFTER
    # engine_market_for_leg maps it to engine spelling, so the BTTS
    # story arrives as "GG/NG" (ENGINE_MARKET_FOR_STORY maps BTTS ->
    # GG/NG), not as "BTTS". Over/Under maps to itself, so that branch
    # keys on the plain label.
    if story_market == "GG/NG":
        return engine_market in BTTS_AGREEING_ENGINE_MARKETS
    if story_market == "Over/Under":
        return engine_market in TOTALS_AGREEING_ENGINE_MARKETS
    return False

_COUNT_FAMILIES = ("Corners", "Cards", "Shots", "Fouls", "Offsides")


def _fmt_line(line):
    """Render a line the way engine outcomes do: 2.5 -> "2.5", 1.0 -> "1".
    A non-numeric line (Goal Bounds range "1-3") renders as itself."""
    if line is None:
        return None
    try:
        return "%g" % float(line)
    except (TypeError, ValueError):
        return str(line)


def engine_market_for_leg(leg):
    """Engine-style market name for a story leg (see the map above)."""
    market = (leg or {}).get("market")
    if market == "Team Over":
        side = (leg.get("team") or "").lower()
        return "Home O/U" if side == "home" else (
            "Away O/U" if side == "away" else "Team Over")
    if market == "Win Either Half":
        side = (leg.get("team") or "").lower()
        return "Home To Win Either Half" if side == "home" else (
            "Away To Win Either Half" if side == "away"
            else "Win Either Half")
    if market == "Clean Sheet":
        side = (leg.get("team") or "").lower()
        return "Home Team Clean Sheet" if side == "home" else (
            "Away Team Clean Sheet" if side == "away" else "Clean Sheet")
    if market == "Win To Nil":
        side = (leg.get("team") or "").lower()
        return "Home Team Win To Nil" if side == "home" else (
            "Away Team Win To Nil" if side == "away" else "Win To Nil")
    if market in ENGINE_MARKET_FOR_STORY:
        mapped = ENGINE_MARKET_FOR_STORY[market]
        return mapped if mapped is not None else market
    return market


def outcome_for_leg(leg):
    """Engine-style outcome string for a story leg, or None when the leg
    carries no derivable outcome (never raises). The leg's direction is
    always "over" for selections (rule 17 bans Under legs), except the
    Both-Halves-No leg whose outcome is "No"."""
    if not isinstance(leg, dict):
        return None
    # §3(a) arms carry their outcome explicitly (Double Chance labels,
    # Goal Bounds ranges, RTG combos, OR "Yes"), it is authoritative.
    if leg.get("outcome"):
        return leg["outcome"]
    market = leg.get("market")
    line = _fmt_line(leg.get("line"))
    team = (leg.get("team") or "").lower()
    direction = str(leg.get("direction") or "").strip().lower()
    if market == "Over/Under":
        side = "Under" if direction == "under" else "Over"
        return "%s %s" % (side, line) if line else None
    if market == "BTTS":
        return "No" if direction == "no" else "Yes"
    if market == "Team Over":
        side = "Under" if direction == "under" else "Over"
        return "%s %s" % (side, line) if line else None
    if market == "1X2":
        return {"home": "Home", "away": "Away",
                "draw": "Draw"}.get(team)
    if market == "DNB":
        return {"home": "Home", "away": "Away"}.get(team)
    if market == "AH":
        # Fix 6 adaptation (merge, 5 Dec 2026): the leg's line is the
        # HOME-signed line (Away +1.0 -> hcp=-1), but the outcome string
        # is the book label, which carries the SIDE line ("Away (+1.0)",
        # matching the engine's outcome). The builders store that book
        # label as outcome_label, prefer it. Without a stored label
        # the derivation below is live's exact behaviour (line as-is).
        if leg.get("outcome_label"):
            return leg["outcome_label"]
        if team in ("home", "away") and leg.get("line") is not None:
            return "%s (%+g)" % (team.capitalize(), float(leg["line"]))
        return None
    if market == "Win Either Half":
        return "No" if direction == "no" else "Yes"
    if market in ("Clean Sheet", "Win To Nil"):
        return "No" if direction == "no" else "Yes"
    if market in ("H1 Over 0.5", "H2 Over 0.5"):
        return "Under 0.5" if direction == "under" else "Over 0.5"
    if market == "Both Halves Under 1.5 - No":
        return "No"
    if market == "Both Halves Under 1.5 - Yes":
        return "Yes"
    if market == "Draw or BTTS":
        return "No" if direction == "no" else "Yes"
    if isinstance(market, str) and (
            market.startswith("Total ") or market.startswith("Team ")):
        side = "Under" if direction == "under" else "Over"
        return "%s %s" % (side, line) if line else None
    return None


def exact_identity_for_leg(leg):
    """Raw offered identity for one story leg.

    Returns market_name, specifier and outcome. This is the identity
    every downstream consumer must use: outcome manifest, candidate
    log, Arbiter priced-market manifest and booking. A canonical
    story name such as Team Over is not an offered market name, and
    a leg without an outcome cannot prove which offered outcome was
    priced. Missing pieces stay empty or None, never guessed.
    """
    leg = leg if isinstance(leg, dict) else {}
    market = leg.get("market_name") or engine_market_for_leg(leg)
    specifier = leg.get("specifier")
    if specifier is None:
        specifier = ""
    specifier = str(specifier).strip()
    # The raw Both Halves market carries its 1.5 line in the
    # specifier. The story leg name carries it in words and the
    # builder leaves specifier empty, so exact identity restores it.
    if market == "Both Halves Under X.5" and not specifier:
        specifier = "total=1.5"
    return {"market_name": market, "specifier": specifier,
            "outcome": outcome_for_leg(leg)}


def stamp_exact_identity(leg):
    """Stamp exact offered identity onto a leg in place."""
    if isinstance(leg, dict):
        ident = exact_identity_for_leg(leg)
        leg["market_name"] = ident["market_name"]
        if ident["outcome"] and not leg.get("outcome"):
            leg["outcome"] = ident["outcome"]
        if ident["specifier"] and not leg.get("specifier"):
            leg["specifier"] = ident["specifier"]
    return leg
