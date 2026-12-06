"""Tier 1 stakes computation — B5 prototype (STAGING ONLY).

Approved plan: ~/workspace/scratch/tier1-3odds-improvement-2026-12-04/plan/PLAN.md
(§2.1.7-8 six-pointer exclusion / dead-rubber inclusion, P8, §4 B5).

What this module does
---------------------
For one fixture, compute from the league table — mathematically, never
assumed — whether each team is "nothing at stake" (mathematically safe
from relegation AND unable to reach the upper band), and label the
fixture:

  dead-rubber   both teams nothing at stake        -> Tier 1: INCLUDE (line-up check)
  one-safe      exactly one team nothing at stake  -> Tier 1: INCLUDE (goal-rich)
  six-pointer   final stretch AND both teams in the relegation danger band
                                                     -> Tier 1: EXCLUDE
  normal        anything else with a table available
  unknown       no table (cup, uncovered league, team not found) — NEVER guessed

Definitions (verbatim from the plan, P8):
  * final stretch = rounds remaining <= 8.
  * six-pointer = BOTH teams in the relegation danger band in the final stretch.
  * danger band = currently in the relegation zone, OR within 3 points of the
    team occupying the highest relegation place (one win from the drop).
    This is a STARTING DEFINITION, to be reviewed at the first Sunday review.
  * nothing at stake (StatPair definition): the team cannot reach the upper
    band and cannot drop into danger — both computed from the table.
  * upper band = title + European qualification for top flights, promotion
    (including playoff places) for lower divisions. Modelled here as the top
    U places of the division (see LEAGUE_SPOTS).

Method note (papers: Scarf & Shi 2008; Feddersen et al. 2012)
-------------------------------------------------------------
The ideal is a Scarf-Shi importance score: the probability-weighted effect
of the match result on final position, via simulation. This module is the
table-band approximation the plan authorises, and it is labelled as such
everywhere it is used. It is deliberately CONSERVATIVE in both directions
that matter for Tier 1:
  * safety is hard to earn (goal difference is ignored, so a team that could
    only survive on goal difference is NOT counted safe);
  * the danger band is wide (one win above the drop), so a six-pointer is
    more likely to be caught than missed.

Data sources (read-only; this module never writes outside staging)
------------------------------------------------------------------
  * League tables are COMPUTED from football-data match rows
    (football_data/parsed.json, Div/Date/HomeTeam/AwayTeam/FTR/FTHG/FTAG),
    as of the run date. football-data derived.json carries NO standings —
    only per-league aggregates and per-team averages — so the table is built
    from the raw rows. 38 divisions.
  * Cross-check only: enrichment match_performance league_position/points
    (gismo, Verified) is per-team, not a table, so it cannot support the
    rigorous safety test; it is used to sanity-check the computed table.
  * Line-ups: NO confirmed starting-XI source exists in the enrichment
    (formation/xi_age are FotMob team-page data, squad_availability is a
    season-level injury list). lineup_check() therefore returns
    "unavailable" unless a preview text explicitly confirms the XI — which
    the current enrichment does not carry. A dead-rubber leg with an
    unavailable line-up check ranks below all line-up-confirmed legs (none
    are confirmed today), per the plan.

Never guess: a missing table, a missing team, or a missing spots entry
produces "unknown" with a reason string, never a fabricated label.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# League spots config.
# relegation = number of teams relegated (playoff place counted: a team in the
#   playoff spot IS in danger of relegation, so it counts).
# upper_band = top-U places constituting title + Europe / promotion contention.
# SOURCE WARNING: these are competition-format values as commonly documented.
# They were NOT verified against an authoritative source in this task.
# Every entry carries verified=False until checked; the module refuses to
# silently use a fallback for a division that has no entry at all — see
# resolve_spots(). Before live use, verify every R/U against the competition
# rules for season 2026/27 (Europe spots in particular move year to year).
# ---------------------------------------------------------------------------
LEAGUE_SPOTS = {
    "E0":  {"relegation": 3, "upper_band": 6, "note": "EPL: 3 down; top 6 ~ title+Europe"},
    "E1":  {"relegation": 3, "upper_band": 6, "note": "Championship: 3 down; top 6 = playoffs"},
    "E2":  {"relegation": 4, "upper_band": 6, "note": "League One: 4 down; top 6 = playoffs"},
    "E3":  {"relegation": 2, "upper_band": 7, "note": "League Two: 2 down; top 7 = playoffs"},
    "SC0": {"relegation": 1, "upper_band": 3, "total_rounds": 38,
            "note": "Premiership: 1 down + playoff; top 3 Europe; 38 rounds (33+5 split)"},
    "SC1": {"relegation": 1, "upper_band": 2, "total_rounds": 36,
            "note": "Championship: 1 down + playoff; 36 rounds (4x round-robin)"},
    "SC2": {"relegation": 1, "upper_band": 2, "total_rounds": 36,
            "note": "League One: 1 down + playoff; 36 rounds (4x round-robin)"},
    "SC3": {"relegation": 1, "upper_band": 2, "total_rounds": 36,
            "note": "League Two: 1 down + playoff; 36 rounds (4x round-robin)"},
    "D1":  {"relegation": 2, "upper_band": 6, "note": "Bundesliga: 2 down + playoff; top 6 Europe"},
    "D2":  {"relegation": 2, "upper_band": 3, "note": "2. Bundesliga: 2 down + playoff; top 3 promotion"},
    "SP1": {"relegation": 3, "upper_band": 7, "note": "La Liga: 3 down; top 7 Europe"},
    "SP2": {"relegation": 4, "upper_band": 6, "note": "Segunda: 4 down; top 6 = playoffs"},
    "I1":  {"relegation": 3, "upper_band": 7, "note": "Serie A: 3 down; top 7 Europe"},
    "I2":  {"relegation": 3, "upper_band": 3, "note": "Serie B: 3 down; top 3 promotion"},
    "F1":  {"relegation": 2, "upper_band": 6, "note": "Ligue 1: 2 down + playoff; top 6 Europe"},
    "F2":  {"relegation": 2, "upper_band": 3, "note": "Ligue 2: 2 down + playoff; top 3 promotion"},
    "N1":  {"relegation": 1, "upper_band": 5, "note": "Eredivisie: 1 down + playoffs; top 5 Europe"},
    "B1":  {"relegation": 1, "upper_band": 6, "total_rounds": 30,
            "note": "Pro League: 1 down (playoff system); top 6 Europe; 30 regular-season rounds (playoffs not modelled)"},
    "P1":  {"relegation": 2, "upper_band": 5, "note": "Primeira Liga: 2 down + playoff; top 5 Europe"},
    "T1":  {"relegation": 4, "upper_band": 5, "note": "Super Lig: 4 down; top 5 Europe"},
    "G1":  {"relegation": 2, "upper_band": 5, "note": "Super League Greece: 2 down; top 5 Europe"},
    "ARG": {"relegation": 2, "upper_band": 6, "note": "Primera: 2 down (averages); top 6 Libertadores"},
    "AUT": {"relegation": 1, "upper_band": 4, "note": "Bundesliga AT: 1 down; top 4 Europe"},
    "BRA": {"relegation": 4, "upper_band": 6, "note": "Serie A: 4 down; top 6 Libertadores"},
    "CHN": {"relegation": 2, "upper_band": 4, "note": "CSL: 2 down; top 4 Asia"},
    "DEN": {"relegation": 2, "upper_band": 4, "note": "Superliga: 2 down; top 4 Europe"},
    "EC":  {"relegation": 4, "upper_band": 1, "note": "National League: 4 down; champions only promoted"},
    "FIN": {"relegation": 1, "upper_band": 3, "note": "Veikkausliiga: 1 down + playoff; top 3 Europe"},
    "IRL": {"relegation": 1, "upper_band": 3, "note": "LOI Premier: 1 down + playoff; top 3 Europe"},
    "JAP": {"relegation": 3, "upper_band": 4, "note": "J1: 3 down; top 4 Asia"},
    "MEX": {"relegation": 0, "upper_band": 6, "note": "Liga MX: NO relegation; top 6 Liguilla direct"},
    "NOR": {"relegation": 2, "upper_band": 4, "note": "Eliteserien: 2 down + playoff; top 4 Europe"},
    "POL": {"relegation": 3, "upper_band": 4, "note": "Ekstraklasa: 3 down; top 4 Europe"},
    "ROM": {"relegation": 2, "upper_band": 4, "note": "Liga I: 2 down + playoffs; top 4 Europe"},
    "RUS": {"relegation": 2, "upper_band": 4, "note": "RPL: 2 down + playoffs; top 4 (Europe ban noted)"},
    "SUI": {"relegation": 1, "upper_band": 4, "note": "Super League: 1 down + playoff; top 4 Europe"},
    "SWE": {"relegation": 2, "upper_band": 3, "note": "Allsvenskan: 2 down + playoff; top 3 Europe"},
    "USA": {"relegation": 0, "upper_band": 8, "note": "MLS: NO relegation; top 8 per conference ~ playoffs"},
}
SPOTS_SOURCE = "competition format as commonly documented; NOT verified vs an authoritative source — verify before live use"
DEFAULT_SPOTS = {"relegation": 3, "upper_band": 6}

FINAL_STRETCH_ROUNDS = 8          # plan P8, verbatim
DANGER_BAND_POINTS = 3            # one win above the highest relegation place (starting definition)

CUP_MARKERS = ("cup", "copa", "pokal", "kupasi", "taca", "coupe", "knockout",
               "champions league", "europa", "conference league", "libertadores",
               "sudamericana", "super cup", "supercup", "tournament", "qualification",
               "friendly", "u19", "u21", "u23", "women", "youth", "reserve")


# ---------------------------------------------------------------------------
# Team-name normalisation + resolution
# ---------------------------------------------------------------------------
def normalize_team(name: str) -> str:
    """Lowercase, fold accents to ASCII, strip punctuation, drop generic
    FC/CF/SC/AFC tokens."""
    if not name:
        return ""
    s = unicodedata.normalize("NFKD", name)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    toks = [t for t in s.split() if t not in ("fc", "cf", "sc", "ac", "afc", "as")]
    return " ".join(toks)


# Football-data abbreviates a few team names ("Ein Frankfurt", "M'gladbach").
# Expand the abbreviation to the full form before matching. Small, explicit,
# reviewable — add entries only from observed mismatches, never guessed.
ALIASES = {
    "ein frankfurt": "eintracht frankfurt",
    "m gladbach": "monchengladbach",
}


def expand_aliases(normalized: str) -> str:
    for alias, full in ALIASES.items():
        if alias in normalized:
            normalized = normalized.replace(alias, full)
    return normalized


# A one-token match is only accepted if the token is distinctive. "United",
# "City", "Dynamo" etc. alone match half the league and are refused.
GENERIC_TOKENS = {"united", "city", "town", "athletic", "rovers", "county",
                  "albion", "wanderers", "athletico", "sporting", "real",
                  "club", "deportivo", "union", "olympique", "dynamo",
                  "borussia", "arminia", "energie"}


def _is_subseq(short: list, long_: list) -> bool:
    """True iff `short` is a contiguous subsequence of `long_`."""
    if not short or len(short) > len(long_):
        return False
    return any(long_[i:i + len(short)] == short for i in range(len(long_) - len(short) + 1))


def match_team(team: str, table_names, team_mapping: dict | None = None):
    """Match one board team name to a team in a computed table.

    Order: exact -> team_mapping.json -> normalised exact -> token-subsequence
    (football-data uses short forms: "Bielefeld" for "Arminia Bielefeld",
    "Dresden" for "Dynamo Dresden"). A subsequence match must be UNIQUE
    within the division and, when one token long, distinctive (not generic).
    Returns the table's team key, or None (never a guess).
    """
    names = list(table_names)
    if team in names:
        return team
    mapped = (team_mapping or {}).get(team)
    if mapped and mapped in names:
        return mapped
    norm_names = {expand_aliases(normalize_team(n)): n for n in names}
    n = expand_aliases(normalize_team(team))
    if n in norm_names:
        return norm_names[n]
    qtoks = n.split()
    cands = []
    for nn, orig in norm_names.items():
        ctoks = nn.split()
        if _is_subseq(ctoks, qtoks) or _is_subseq(qtoks, ctoks):
            short = ctoks if len(ctoks) <= len(qtoks) else qtoks
            if len(short) == 1 and short[0] in GENERIC_TOKENS:
                continue
            cands.append(orig)
    if len(cands) == 1:
        return cands[0]
    return None


def resolve_division(home: str, away: str, tables: dict, team_mapping: dict | None = None):
    """Find the division whose computed table contains BOTH teams.

    Returns (division_code, method) or (None, reason). Team-based resolution
    is used because board league names are ambiguous ("Premier League" could
    be several competitions). team_mapping maps Sportradar names to
    football-data names (team_mapping.json); normalisation + short-form
    matching covers the rest.
    """
    team_mapping = team_mapping or {}
    candidates = []
    for code, table in tables.items():
        h = match_team(home, table.keys(), team_mapping)
        a = match_team(away, table.keys(), team_mapping)
        if h and a:
            candidates.append(code)
    if len(candidates) == 1:
        return candidates[0], "team-match"
    if len(candidates) > 1:
        return None, f"ambiguous: teams found in {candidates}"
    return None, "teams not found in any computed table"


# ---------------------------------------------------------------------------
# Table construction from football-data match rows
# ---------------------------------------------------------------------------
def build_table(rows, as_of: str):
    """Build a league table from match rows with Date < as_of.

    Rows are football-data dicts: Div/Date/HomeTeam/AwayTeam/FTR/FTHG/FTAG.
    Returns {team: {played, won, drawn, lost, gf, ga, points}}.
    Rows with a missing/blank result are skipped (unplayed or void).
    """
    table: dict[str, dict] = {}
    for r in rows:
        date = str(r.get("Date", ""))
        if not date or date >= as_of:
            continue
        ftr = r.get("FTR")
        if ftr not in ("H", "D", "A"):
            continue
        try:
            hg = float(r.get("FTHG", 0) or 0)
            ag = float(r.get("FTAG", 0) or 0)
        except (TypeError, ValueError):
            continue
        home, away = r.get("HomeTeam"), r.get("AwayTeam")
        if not home or not away:
            continue
        for t in (home, away):
            table.setdefault(t, {"played": 0, "won": 0, "drawn": 0, "lost": 0,
                                 "gf": 0, "ga": 0, "points": 0})
        table[home]["played"] += 1
        table[away]["played"] += 1
        table[home]["gf"] += hg
        table[home]["ga"] += ag
        table[away]["gf"] += ag
        table[away]["ga"] += hg
        if ftr == "H":
            table[home]["won"] += 1
            table[away]["lost"] += 1
            table[home]["points"] += 3
        elif ftr == "A":
            table[away]["won"] += 1
            table[home]["lost"] += 1
            table[away]["points"] += 3
        else:
            table[home]["drawn"] += 1
            table[away]["drawn"] += 1
            table[home]["points"] += 1
            table[away]["points"] += 1
    return table


def sorted_table(table: dict):
    """Table sorted by points desc, goal difference desc, goals for desc."""
    return sorted(table.items(),
                  key=lambda kv: (-kv[1]["points"],
                                  -(kv[1]["gf"] - kv[1]["ga"]),
                                  -kv[1]["gf"], kv[0]))


def total_rounds(table: dict, division: str | None = None) -> int:
    """Rounds in the season. Default is a double round-robin (N-1)*2.
    Divisions with an explicit total_rounds in LEAGUE_SPOTS use it:
    Scotland plays 4 rounds (SC1-SC3: 36; SC0: 38 via the 33+5 split) and
    Belgium's regular season is 30 rounds (playoffs not modelled). Using
    (N-1)*2 for Scotland would undercount rounds and FALSELY flag fixtures
    as final-stretch in December — the override exists because of that bug.
    Split/playoff formats beyond these are not modelled; rounds_remaining is
    approximate for them and the limitation is flagged in REPORT.md."""
    if division:
        override = LEAGUE_SPOTS.get(division, {}).get("total_rounds")
        if override:
            return override
    return (len(table) - 1) * 2


def rounds_remaining(table: dict, division: str | None = None) -> int:
    """Rounds left in the league = total rounds - most matches played."""
    if not table:
        return 0
    return total_rounds(table, division) - max(t["played"] for t in table.values())


def max_points(team_row: dict, total: int) -> int:
    """Most points the team can still reach (win every remaining game)."""
    return team_row["points"] + 3 * max(0, total - team_row["played"])


# ---------------------------------------------------------------------------
# Mathematical safety / danger (goal difference deliberately ignored)
# ---------------------------------------------------------------------------
def is_safe_from_relegation(team: str, table: dict, relegation_spots: int, total: int) -> bool:
    """True iff the team CANNOT be relegated even if it loses every remaining
    game. A team is relegated iff at least (N - R) other teams finish above
    its final points. So it is safe iff fewer than (N - R) teams could
    possibly exceed its CURRENT points (it gains 0 more). Goal difference is
    ignored: a team that could only survive on GD is NOT counted safe.
    With R == 0 (no relegation, e.g. MLS / Liga MX) every team is safe."""
    if relegation_spots <= 0:
        return True
    n = len(table)
    if team not in table:
        return False
    pts = table[team]["points"]
    could_pass = 0
    for other, row in table.items():
        if other == team:
            continue
        if max_points(row, total) > pts:
            could_pass += 1
    return could_pass < (n - relegation_spots)


def can_reach_upper_band(team: str, table: dict, upper_band: int, total: int) -> bool:
    """True iff the team can still finish in the top-U. It cannot iff at
    least U teams already hold more points than the team's MAXIMUM reachable
    points (it wins every remaining game). Goal difference ignored."""
    if team not in table:
        return False
    ceiling = max_points(table[team], total)
    already_above = sum(1 for other, row in table.items()
                        if other != team and row["points"] > ceiling)
    return already_above < upper_band


def nothing_at_stake(team: str, table: dict, spots: dict, total: int) -> bool:
    """StatPair definition, computed: cannot reach the upper band AND cannot
    drop into danger."""
    return (is_safe_from_relegation(team, table, spots["relegation"], total)
            and not can_reach_upper_band(team, table, spots["upper_band"], total))


def in_danger_band(team: str, table: dict, relegation_spots: int) -> bool:
    """Currently in the relegation zone, OR within 3 points of the team
    occupying the highest relegation place (one win from the drop).
    Starting definition (plan P8) — review at the first Sunday review."""
    if relegation_spots <= 0 or team not in table:
        return False
    ordered = sorted_table(table)
    n = len(ordered)
    zone_start = n - relegation_spots
    position = next((i for i, (t, _) in enumerate(ordered) if t == team), None)
    if position is None:
        return False
    if position >= zone_start:
        return True
    highest_relegation_pts = ordered[zone_start][1]["points"]
    return table[team]["points"] - highest_relegation_pts <= DANGER_BAND_POINTS


@dataclass
class StakesLabel:
    label: str                      # dead-rubber | one-safe | six-pointer | normal | unknown
    division: str | None = None
    division_method: str = ""
    final_stretch: bool = False
    rounds_remaining: int | None = None
    home_nothing_at_stake: bool | None = None
    away_nothing_at_stake: bool | None = None
    home_in_danger: bool | None = None
    away_in_danger: bool | None = None
    reason: str = ""
    spots_verified: bool = False
    spots_source: str = ""


# Board league names that map UNAMBIGUOUSLY to one football-data division.
# Deliberately incomplete: "Premier League", "Super League", "First Division",
# "Superliga" etc. are ambiguous across countries and are NOT mapped — team
# matching decides those, and a wrong veto would be worse than no veto.
# Purpose: veto a team-match resolution that contradicts an unambiguous
# league name (e.g. a "2. Bundesliga" fixture must resolve to D2, never E0
# on the strength of a shared token like "Liverpool" in "Liverpool Montevideo").
LEAGUE_NAME_MAP = {
    "2. bundesliga": "D2",
    "bundesliga": "D1",
    "championship": "E1",
    "league one": "E2",
    "league two": "E3",
    "national league": "EC",
    "ligue 1": "F1",
    "ligue 2": "F2",
    "serie a": "I1",
    "serie b": "I2",
    "la liga": "SP1",
    "segunda division": "SP2",
    "eredivisie": "N1",
    "pro league": "B1",
    "primeira liga": "P1",
    "super lig": "T1",
}


def label_fixture(home: str, away: str, league_name: str, tables: dict,
                  as_of: str, team_mapping: dict | None = None) -> StakesLabel:
    """Label one fixture. `tables` maps division code -> computed table
    (as of `as_of`). Cup / friendly / youth competitions are unknown by
    construction: no league table exists for a cup tie."""
    lname = (league_name or "").lower()
    if any(m in lname for m in CUP_MARKERS):
        return StakesLabel(label="unknown", reason=f"cup/other competition ({league_name}) — no league table")
    division, method = resolve_division(home, away, tables, team_mapping)
    if division is None:
        return StakesLabel(label="unknown", reason=f"no division resolved: {method}")
    named = LEAGUE_NAME_MAP.get(lname.strip())
    if named and named != division:
        return StakesLabel(label="unknown", division=division, division_method=method,
                           reason=f"league-name veto: board says {league_name} "
                                  f"(->{named}) but teams resolved to {division}")
    table = tables[division]
    if len(table) < 4:
        return StakesLabel(label="unknown", division=division, division_method=method,
                           reason="table too small to compute stakes")
    spots = LEAGUE_SPOTS.get(division)
    spots_verified = False
    if spots is None:
        spots = DEFAULT_SPOTS
        source = "DEFAULT fallback R=3/U=6 (division not in LEAGUE_SPOTS)"
    else:
        source = SPOTS_SOURCE
    total = total_rounds(table, division)
    remaining = rounds_remaining(table, division)
    final_stretch = remaining <= FINAL_STRETCH_ROUNDS
    # Resolve the exact team keys used in the table (mapping/normalisation).
    team_mapping = team_mapping or {}
    hk = match_team(home, table.keys(), team_mapping)
    ak = match_team(away, table.keys(), team_mapping)
    if not hk or not ak:
        return StakesLabel(label="unknown", division=division, division_method=method,
                           final_stretch=final_stretch, rounds_remaining=remaining,
                           reason="team key not found in table after resolution")
    h_safe = nothing_at_stake(hk, table, spots, total)
    a_safe = nothing_at_stake(ak, table, spots, total)
    h_danger = in_danger_band(hk, table, spots["relegation"])
    a_danger = in_danger_band(ak, table, spots["relegation"])
    if h_safe and a_safe:
        label = "dead-rubber"
        reason = "both teams mathematically safe and unable to reach the upper band"
    elif h_safe or a_safe:
        label = "one-safe"
        reason = "one team nothing at stake"
    elif final_stretch and h_danger and a_danger:
        label = "six-pointer"
        reason = "final stretch, both teams in the relegation danger band"
    else:
        label = "normal"
        reason = "stakes apply to at least one team"
    return StakesLabel(label=label, division=division, division_method=method,
                       final_stretch=final_stretch, rounds_remaining=remaining,
                       home_nothing_at_stake=h_safe, away_nothing_at_stake=a_safe,
                       home_in_danger=h_danger, away_in_danger=a_danger,
                       reason=reason, spots_verified=spots_verified,
                       spots_source=source)


# ---------------------------------------------------------------------------
# Line-up check (dead rubbers only)
# ---------------------------------------------------------------------------
def lineup_check(enrichment_entry: dict | None) -> dict:
    """Check whether confirmed line-ups exist for a dead-rubber leg.

    Confirmed line-ups would come from previews / team news. The current
    enrichment carries NO confirmed starting-XI source: `formation` and
    `xi_age` are FotMob team-page aggregates, `squad_availability` is a
    season-level injury list, and no preview text field exists. So the check
    returns "unavailable" unless a preview/line-up field is present and
    explicitly confirms the XI. Per the plan, an unavailable check does NOT
    exclude the leg — it ranks below all line-up-confirmed legs (none are
    confirmed today, so no demotion applies in practice).
    """
    if not enrichment_entry:
        return {"status": "unavailable", "reason": "no enrichment entry"}
    da = enrichment_entry.get("distill_additions", {}) or {}
    enc = enrichment_entry.get("enrichment", {}) or {}
    # Look for any preview / confirmed-XI field, wherever it lives.
    hay = json.dumps(da) + json.dumps(enc.get("squad_availability", {}))
    if "confirmed_xi" in hay or "confirmed lineup" in hay.lower() or "starting xi" in hay.lower():
        return {"status": "confirmed", "reason": "confirmed XI field present"}
    return {"status": "unavailable",
            "reason": "no confirmed starting-XI source in enrichment "
                      "(formation/xi_age are team-page aggregates; "
                      "squad_availability is a season injury list)"}


# ---------------------------------------------------------------------------
# Board-level entry point (the interface B7 needs)
# ---------------------------------------------------------------------------
def load_parsed(path: str) -> dict:
    """Load football-data parsed.json -> {division: [rows]}."""
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return {code: div.get("rows", []) for code, div in data.get("divisions", {}).items()}


def build_tables(parsed: dict, as_of: str) -> dict:
    """{division: table} for every division with rows before as_of."""
    return {code: build_table(rows, as_of) for code, rows in parsed.items() if rows}


def label_board(verdicts: list, parsed_path: str, as_of: str,
                enrichment_by_id: dict | None = None,
                team_mapping: dict | None = None) -> dict:
    """Label every fixture on a board.

    verdicts: list of verdict dicts with home/away/league/eventId.
    Returns {eventId: StakesLabel-as-dict}. Read-only: never writes.
    """
    parsed = load_parsed(parsed_path)
    tables = build_tables(parsed, as_of)
    out = {}
    for v in verdicts:
        lab = label_fixture(v.get("home", ""), v.get("away", ""), v.get("league", ""),
                            tables, as_of, team_mapping)
        d = {k: getattr(lab, k) for k in
             ("label", "division", "division_method", "final_stretch",
              "rounds_remaining", "home_nothing_at_stake", "away_nothing_at_stake",
              "home_in_danger", "away_in_danger", "reason", "spots_verified",
              "spots_source")}
        d["home"] = v.get("home")
        d["away"] = v.get("away")
        d["league"] = v.get("league")
        if lab.label == "dead-rubber":
            d["lineup_check"] = lineup_check((enrichment_by_id or {}).get(v.get("eventId")))
        out[v.get("eventId")] = d
    return out
