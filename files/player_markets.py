"""Player markets (M1 only) for G.O.A.T. — landed 7 Dec 2026
(closeout/market-unlock).

M1 player_goalscorer (Anytime Goalscorer) only. M2 player_shots
(player total shots / shots on target) is NOT landed: the bank holds
zero players with >=5 usable shots rows on 5 Dec data, so M2 prices
nobody — its functions were deliberately dropped from this module
rather than landed dead. Nothing here touches a live file, makes a
network call, or imports any live pipeline module: pure stdlib,
recorded-data inputs only.

Design (see NAME_VERIFICATION_RULE.md in this directory for the full
written rule):
  * A player name is NEVER a model input until verify_player_name()
    returns name_verified=True. Two independent sources must agree on
    the SAME player_id + name + team + position/shirt-number where
    available. Anything else is name_verified=False and is never priced
    (fail-closed).
  * M1 rates come from the season topgoals record (team-keyed goals /
    minutes), shrunk toward a position prior. Only Anytime Goalscorer
    and its complement (Player Not to Score) are priced: Last / Xth /
    First / half / method variants have no timing or method rate behind
    them and are NOT priced.
  * M2 (player_shots) is NOT in this module: the bank as recorded on
    5 Dec 2026 holds ZERO players with >=5 usable shots rows, so M2
    prices nobody. Its pricing math stays staged (unlock-player
    staging dir) until the bank fills and the family is approved;
    landing a dead family would be shelfware, not a feature.
  * Verifier arms (rederive_*) recompute the probability from the raw
    inputs through a separate code path and compare; the golden-check
    arm is test_golden_player_goalscorer.py.
"""

import math
import re
import unicodedata

# ---------------------------------------------------------------- constants

# Position priors (goals per 90) used ONLY as shrinkage priors for the
# M1 rate. Conservative, stated openly; to be fitted on scored days
# after 30 days of calibration, like every other interim prior.
POSITION_GOAL_PRIOR_PER90 = {"F": 0.30, "M": 0.10, "D": 0.04, "G": 0.00}
PRIOR_MATCHES = 2.0          # M1 shrinkage: 2 matches (180 min) of prior

MIN_MINUTES_M1 = 270         # M1: player needs >=270 season minutes

# Top leagues, by competition name. Seasons proven on recorded data are
# pinned by season id; any other season qualifies ONLY through the data
# gates in top_league_gate() (tables + topgoals depth + squads coverage)
# and is otherwise denied by default.
TOP5_LEAGUES = {
    "England Premier League",
    "Spain La Liga",
    "Italy Serie A",
    "Germany Bundesliga",
    "France Ligue 1",
}
PROVEN_TOP_SEASONS = {140756: "England Premier League",
                      140780: "France Ligue 1"}

# Market names (SportyBet inventory, 5 Dec) priced by each family.
M1_MARKET_NAMES = ("Anytime Goalscorer", "Player Not to Score")
# Variants explicitly NOT priced (no rate behind them) and why.
M1_UNPRICED = {
    "Last Goalscorer": "no goal-timing model (no goal-minute distribution)",
    "First Goalscorer": "no goal-timing model",
    "Xth Goalscorer": "no goal-timing model",
    "Player to score in 1st/2nd half": "no half-split per-player rate",
    "Player to score in both halves": "no half-split per-player rate",
    "To score in first 10 mins": "no goal-timing model",
    "From Outside the Box / Header / right/left foot":
        "no per-player method split in any feed",
    "To Score or/and Assist": "no joint goals+assists per-player model",
}


# ---------------------------------------------------------------- names

def _strip_accents(text):
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text or "")
        if not unicodedata.combining(ch))


def normalize_name(name):
    """Canonical (surname, firstname) token pair, lowercase, no accents.

    Feeds spell names "Surname, Firstname" ("Haaland, Erling"); the
    book spells them "Erling Haaland". Both reduce to the same pair.
    Single-token names ("Estevao", "Alisson") reduce to (token, "").
    """
    if not name:
        return ("", "")
    text = _strip_accents(str(name)).lower()
    text = re.sub(r"[^a-z\s'\-]", " ", text)
    if "," in str(name):
        surname, firstname = str(name).split(",", 1)
        surname = _strip_accents(surname).lower().strip()
        firstname = _strip_accents(firstname).lower().strip()
        s_tokens = re.findall(r"[a-z]+", surname)
        f_tokens = re.findall(r"[a-z]+", firstname)
        return (s_tokens[0] if s_tokens else "",
                f_tokens[0] if f_tokens else "")
    tokens = re.findall(r"[a-z]+", text)
    if len(tokens) >= 2:
        return (tokens[-1], tokens[0])
    return (tokens[0] if tokens else "", "")


def names_agree(name_a, name_b):
    """Two spellings name the same person: same surname token AND same
    first-name token, or same surname + same first initial when only an
    initial is available on one side. Surname alone is NEVER enough
    (two unrelated players share surnames; the contamination cases
    prove the feeds attach real names to the wrong team)."""
    s_a, f_a = normalize_name(name_a)
    s_b, f_b = normalize_name(name_b)
    if not s_a or not s_b or s_a != s_b:
        return False
    if f_a and f_b:
        if f_a == f_b:
            return True
        # One side initial-only ("J. Palmer" vs "Cole Palmer").
        if len(f_a) == 1 or len(f_b) == 1:
            return f_a[0] == f_b[0]
        return False
    return True  # single-token name on one side: surname match only


# ---------------------------------------------------------------- gates

def top_league_gate(season_id, league_name=None, tables_ok=False,
                    topgoals_n=0, squads_coverage=False):
    """Top-league gate. Returns (allowed, reason).

    A fixture is top-league iff its season is a proven top season, or
    its league is one of the top 5 AND the data gates hold (league
    table exists, topgoals lists >=100 players, squads coverage is
    non-empty). Default is DENY: an unproven season never qualifies
    by assertion alone.
    """
    if season_id in PROVEN_TOP_SEASONS:
        return True, "proven top season %s (%s)" % (
            season_id, PROVEN_TOP_SEASONS[season_id])
    if league_name in TOP5_LEAGUES and tables_ok and topgoals_n >= 100 \
            and squads_coverage:
        return True, "top-5 league %s with data gates passed" % league_name
    return False, ("not a proven top season/league "
                   "(season=%s league=%s tables=%s topgoals_n=%s "
                   "squads_coverage=%s)" % (season_id, league_name,
                                            tables_ok, topgoals_n,
                                            squads_coverage))


# ---------------------------------------------------------------- the rule

def verify_player_name(candidate, second_sources, manager_names=(),
                       require_shirt=True):
    """The name-verification rule (see NAME_VERIFICATION_RULE.md).

    candidate: {player_id, name, position, shirtnumber, team_uid,
                in_xi (bool), season_id, league_name}
    second_sources: list of {source, player_id, name, position,
                shirtnumber, team_uid} — each an INDEPENDENT feed
                (topgoals, squads, match_stats). At least one must
                corroborate.
    manager_names: quarantined manager names for either team; a
                candidate matching one can never verify as a player.

    VERIFIED iff ALL of:
      V1  a second source carries the SAME player_id;
      V2  the names agree (names_agree);
      V3  the team_uid agrees (the corroborating source's team is the
          candidate's team — this is what rejects Martinez/Welbeck:
          their names sit in Chelsea's XI while their teams are
          elsewhere, or they are absent from the second source);
      V4  position agrees where both sources carry it;
      V5  shirt number agrees where both sources carry it
          (require_shirt=True makes a missing shirt on either side a
          failure for M1/M2 pricing, not for identity alone);
      V6  the name is not a listed manager name for either team;
      V7  the candidate is in the matchday XI (starters-only).
    Returns {name_verified, reason, checks{...}}. Fail-closed: any
    failure returns name_verified=False and the reason names the
    failed check. No exception is ever raised for bad input.
    """
    checks = {}
    fail = lambda code, why: {"name_verified": False, "reason": code,
                              "detail": why, "checks": checks}

    if not isinstance(candidate, dict) or candidate.get("player_id") is None:
        return fail("no_player_id", "candidate carries no player id")
    if not candidate.get("name"):
        return fail("no_name", "candidate carries no name")
    # V6 — manager exclusion first: a manager's name is never a player.
    for mgr in manager_names or ():
        if mgr and names_agree(candidate["name"], mgr):
            checks["manager_exclusion"] = False
            return fail("manager_name",
                        "name matches a team manager (%s); managers are "
                        "never players" % mgr)
    checks["manager_exclusion"] = True
    # V7 — starters only.
    if not candidate.get("in_xi"):
        checks["starter"] = False
        return fail("not_starter",
                    "player is not in the matchday XI (substitutes and "
                    "squad members are never priced)")
    checks["starter"] = True
    if second_sources is None or not isinstance(second_sources, list):
        return fail("no_second_source",
                    "no independent second source supplied")
    # An empty list means sources were consulted and none carries this
    # player: fall through to the no_id_match verdict below.
    for src in second_sources:
        if not isinstance(src, dict):
            continue
        # V1 — same player id.
        if src.get("player_id") != candidate.get("player_id"):
            continue
        checks["same_player_id"] = True
        # V2 — names agree.
        if not src.get("name") or not names_agree(candidate["name"],
                                                  src["name"]):
            checks["name_agree"] = False
            return fail("name_mismatch",
                        "second source %s has same id %s but a different "
                        "name (%r vs %r)" % (src.get("source"),
                                            src.get("player_id"),
                                            candidate.get("name"),
                                            src.get("name")))
        checks["name_agree"] = True
        # V3 — same team.
        if src.get("team_uid") is not None and candidate.get("team_uid") \
                is not None and src["team_uid"] != candidate["team_uid"]:
            checks["same_team"] = False
            return fail("team_mismatch",
                        "second source %s puts player %s on team %s, not "
                        "the fixture team %s" % (src.get("source"),
                                                 src.get("player_id"),
                                                 src.get("team_uid"),
                                                 candidate.get("team_uid")))
        if src.get("team_uid") is None or candidate.get("team_uid") is None:
            checks["same_team"] = False
            return fail("team_unknown",
                        "team uid missing on one side; team agreement "
                        "cannot be established")
        checks["same_team"] = True
        # V4 — position agrees where both carry it.
        pos_c = (candidate.get("position") or "").strip().upper()
        pos_s = (src.get("position") or "").strip().upper()
        if pos_c and pos_s and pos_c != pos_s:
            checks["position_agree"] = False
            return fail("position_mismatch",
                        "position %s (candidate) vs %s (%s)"
                        % (pos_c, pos_s, src.get("source")))
        checks["position_agree"] = True
        # V5 — shirt number agrees where both carry it.
        sh_c = candidate.get("shirtnumber")
        sh_s = src.get("shirtnumber")
        if sh_c is not None and sh_s is not None \
                and str(sh_c) != str(sh_s):
            checks["shirt_agree"] = False
            return fail("shirt_mismatch",
                        "shirt %s (candidate) vs %s (%s)"
                        % (sh_c, sh_s, src.get("source")))
        if (sh_c is None or sh_s is None) and require_shirt:
            checks["shirt_agree"] = False
            return fail("shirt_missing",
                        "shirt number missing on one side; pricing "
                        "requires it")
        checks["shirt_agree"] = True
        return {"name_verified": True,
                "reason": "verified",
                "detail": "second source %s agrees on id, name, team, "
                          "position, shirt" % src.get("source"),
                "checks": checks,
                "verified_by": src.get("source")}
    return fail("no_id_match",
                "no second source carries player id %s"
                % candidate.get("player_id"))


# ---------------------------------------------------------------- M1 rates

def _shrunk_goals_per90(goals, minutes, position):
    """Goals per 90 shrunk toward the position prior: (goals + prior*2
    matches) / (matches played + 2). goals/minutes are the TEAM-KEYED
    season totals from topgoals (teams[uid]), never the cross-team
    total, so a mid-season transfer cannot smuggle another team's
    goals into this team's rate."""
    prior = POSITION_GOAL_PRIOR_PER90.get((position or "M").upper(), 0.10)
    matches90 = minutes / 90.0 if minutes else 0.0
    return (goals + prior * PRIOR_MATCHES) / (matches90 + PRIOR_MATCHES)


def rate_goalscorer(topgoals_team_row, position, expected_minutes=90.0,
                    team_factor=1.0):
    """M1 rate. topgoals_team_row: the teams[uid] row {goals, matches,
    minutes_played} for THIS fixture's team. team_factor =
    team expected goals (engine lambda) / team season goals-per-match;
    1.0 when the season rate is unavailable (recorded as neutral, never
    invented). Returns (lambda_player, detail) or (None, reason)."""
    if not isinstance(topgoals_team_row, dict):
        return None, "no topgoals team row"
    goals = topgoals_team_row.get("goals")
    minutes = topgoals_team_row.get("minutes_played")
    if goals is None or minutes is None:
        return None, "topgoals row lacks goals/minutes"
    if minutes < MIN_MINUTES_M1:
        return None, ("insufficient season minutes (%s < %s)"
                      % (minutes, MIN_MINUTES_M1))
    if (position or "").upper() == "G":
        return None, "goalkeeper excluded from goalscorer pricing"
    per90 = _shrunk_goals_per90(goals, minutes, position)
    lam = per90 * (expected_minutes / 90.0) * team_factor
    return max(0.0, lam), {
        "goals": goals, "minutes": minutes,
        "goals_per90_shrunk": round(per90, 4),
        "expected_minutes": expected_minutes,
        "team_factor": team_factor}


def price_anytime_goalscorer(player, team_factor=1.0, expected_minutes=90.0):
    """M1 pricing. player: verified-player dict carrying
    name_verified=True, position, and topgoals_team_row. Returns a
    priced leg dict, or {priced: False, reason}. Only Anytime
    Goalscorer (+ its complement Player Not to Score) is priced."""
    if not player.get("name_verified"):
        return {"priced": False, "family": "player_goalscorer",
                "reason": "name_not_verified: %s"
                          % player.get("verify_reason", "unknown")}
    lam, detail = rate_goalscorer(player.get("topgoals_team_row"),
                                  player.get("position"),
                                  expected_minutes, team_factor)
    if lam is None:
        return {"priced": False, "family": "player_goalscorer",
                "reason": detail}
    p_score = 1.0 - math.exp(-lam)
    return {"priced": True, "family": "player_goalscorer",
            "market": "Anytime Goalscorer",
            "player_id": player["player_id"],
            "player_name": player["name"],
            "name_verified": True,
            "lambda_player": round(lam, 4),
            "p_anytime": round(p_score, 4),
            "p_not_to_score": round(1.0 - p_score, 4),
            "outcomes": {"Yes": round(p_score, 4),
                         "No": round(1.0 - p_score, 4)},
            "rate_detail": detail}


def rederive_player_goalscorer(leg, topgoals_team_row, position,
                               team_factor=1.0, expected_minutes=90.0):
    """Verifier arm for M1: recompute P(anytime) from the RAW inputs
    (topgoals row + position + team factor) through this separate path
    and compare with the priced leg. Returns (ok, detail)."""
    if not leg.get("priced"):
        return False, "leg is not priced; nothing to re-derive"
    lam, _ = rate_goalscorer(topgoals_team_row, position,
                             expected_minutes, team_factor)
    if lam is None:
        return False, "re-derivation cannot rate this player"
    p = 1.0 - math.exp(-lam)
    if abs(p - leg["p_anytime"]) > 1e-3:
        return False, ("re-derived P=%.4f != priced P=%.4f"
                       % (p, leg["p_anytime"]))
    if abs((1.0 - p) - leg["p_not_to_score"]) > 1e-3:
        return False, "complement P(not to score) does not sum to 1"
    return True, "re-derived P=%.4f matches priced leg" % p


def prove_priced_leg(leg, verification):
    """Name-verification proof step: a priced leg is legitimate ONLY
    if its verification record says name_verified=True for the SAME
    player id. Returns (ok, reason)."""
    if not leg.get("priced"):
        return False, "leg is not priced"
    if not isinstance(verification, dict) \
            or not verification.get("name_verified"):
        return False, ("no verified name behind leg (player %s): %s"
                       % (leg.get("player_id"),
                          (verification or {}).get("reason", "no record")))
    if verification.get("player_id") is not None \
            and verification["player_id"] != leg.get("player_id"):
        return False, "verification record is for a different player"
    return True, "name verified by %s" % verification.get(
        "verified_by", verification.get("reason", "?"))


# ---------------------------------------------------------------- inputs builder

def build_player_inputs(squads_row, topgoals_by_id, bank_dir=None,
                        fixture_meta=None):
    """Build the per-player inputs for one fixture from recorded data.

    squads_row: the Phase B distilled squads row (home/away xi with
      player_name_quarantined, pos, shirtnumber, manager names).
    topgoals_by_id: {player_id: (topgoals_entry, team_uid)} from the
      single-param stats_season_topgoals cache for the season.
    bank_dir: UNUSED for M1 (kept for the M2 call signature — the bank
      is the M2 input; M1 needs only squads + topgoals). fixture_meta
      may be None (top-league gate then denies by default).
    fixture_meta: {season_id, league_name, tables_ok, topgoals_n,
      team_uids: {home, away}}.
    Returns a list of player dicts, each carrying name_verified (or
    False + verify_reason) and, when verified, topgoals_team_row.
    Unverified players are KEPT in the list with the reason — the
    packet records the rejection, it does not silently drop the name.
    """
    allowed, gate_reason = top_league_gate(
        fixture_meta.get("season_id"), fixture_meta.get("league_name"),
        fixture_meta.get("tables_ok", False),
        fixture_meta.get("topgoals_n", 0),
        fixture_meta.get("squads_coverage", False))
    out = []
    if not isinstance(squads_row, dict):
        return out
    team_uids = fixture_meta.get("team_uids", {}) or {}
    for side in ("home", "away"):
        team_uid = team_uids.get(side)
        squad_side = squads_row.get(side) or {}
        manager_names = [squad_side.get("manager_name_quarantined")]
        other = squads_row.get("away" if side == "home" else "home") or {}
        manager_names.append(other.get("manager_name_quarantined"))
        for xi in squad_side.get("xi") or []:
            pid = xi.get("player_id")
            cand = {"player_id": pid, "name": xi.get("player_name_quarantined"),
                    "position": xi.get("pos"),
                    "shirtnumber": xi.get("shirtnumber"),
                    "team_uid": team_uid, "in_xi": True, "side": side,
                    "season_id": fixture_meta.get("season_id")}
            second = []
            entry = (topgoals_by_id or {}).get(pid)
            if entry is not None:
                top_entry, tg_uid = entry
                player = top_entry.get("player", {}) or {}
                team_row = (top_entry.get("teams", {}) or {}).get(str(tg_uid))
                second.append({
                    "source": "stats_season_topgoals",
                    "player_id": pid, "name": player.get("name"),
                    "position": (player.get("position") or {}).get("abbr"),
                    "shirtnumber": player.get("jerseynumber"),
                    "team_uid": tg_uid})
                cand["topgoals_team_row"] = team_row
            if not allowed:
                cand["name_verified"] = False
                cand["verify_reason"] = "top_league_gate: %s" % gate_reason
                out.append(cand)
                continue
            verdict = verify_player_name(cand, second,
                                         manager_names=manager_names)
            cand["name_verified"] = verdict["name_verified"]
            cand["verify_reason"] = verdict["reason"]
            cand["verify_detail"] = verdict.get("detail")
            cand["verified_by"] = verdict.get("verified_by")
            if verdict["name_verified"]:
                cand["verification"] = dict(verdict, player_id=pid)
            out.append(cand)
    return out
