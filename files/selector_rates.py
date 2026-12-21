"""Selector rates extracted from story_selector.py.

Stage four of the selector extraction, built for the combined
reports DeepSeek recommendations owner lane. This module contains
only deterministic rate helpers with no file, network, environment,
or engine state access. The selector re-exports these names so
existing callers keep the same behaviour while later stages move.
Oracle is not touched by this extraction, and the Arbiter gains no
new power from it.
"""

ELO_MIN_N = 5
ELO_RD_MAX = 160.0
LOWVAR_MAX_ODDS = 1.55
LOWVAR_MIN_PROB = 0.65
LOWVAR_WEIGHT = 17.5


def _clip(value, low, high):
    return max(low, min(high, value))


def count_lambda(att, dfn, league_mean):
    """Goals-model lambda from shrunk attack x shrunk defence / league mean
    (the lam_mult shape of the old method)."""
    return max(0.05, att * dfn / league_mean)

def elo_weight(n_home, n_away):
    n = min(n_home or 0, n_away or 0)
    if n < ELO_MIN_N:
        return 0.0
    return 0.25 * n / (n + 10.0)

def elo_weight_rd(rd_home, rd_away):
    """Elo blend weight from rating deviation when no games count
    exists (beyondELO publishes rd, not games). Same 0.25 cap as
    the games-count path; weight falls linearly to 0 at the
    source's own 160 ranking threshold, driven by the LESS certain
    side. Missing rd on either side -> 0 (never guessed)."""
    if rd_home is None or rd_away is None:
        return 0.0
    worst = max(float(rd_home), float(rd_away))
    if worst >= ELO_RD_MAX:
        return 0.0
    return 0.25 * (1.0 - worst / ELO_RD_MAX)

def _youth_reserve_marker(name):
    """'u21'/'u23'/'reserve'/... marker in a team name, else None."""
    text = " %s " % " ".join(str(name or "").lower().split())
    for marker in ("u15", "u16", "u17", "u18", "u19", "u20", "u21",
                   "u23", "reserves", "reserve", "youth", "academy"):
        if " %s " % marker in text or text.rstrip().endswith(
                " " + marker):
            return marker
    if text.rstrip().endswith((" ii", " b")):
        return "reserve"
    return None

def elo_effective_weight(feats):
    """(weight, basis, missing_reason) for the Elo blend.

    Games-count path first (unchanged oracle rule) when both sides
    carry n >= ELO_MIN_N; otherwise the rd path when both ratings
    are present, ranked (is_ranked is not False) and rd < 160.
    Every zero carries the reason it is zero -- dead data must say
    why, in the verdict, not fail silently (audit 14 Dec)."""
    if not feats.get("elo_present"):
        missing = [side for side in ("home", "away")
                   if feats.get("elo_" + side) is None]
        return 0.0, None, ("no beyondELO rating for %s"
                           % " and ".join(missing))
    if feats.get("elo_blocked_reason"):
        return 0.0, None, feats["elo_blocked_reason"]
    w = elo_weight(feats.get("elo_n_home"), feats.get("elo_n_away"))
    if w > 0:
        return w, "games", None
    ranked = (feats.get("elo_ranked_home"),
              feats.get("elo_ranked_away"))
    if any(r is False for r in ranked):
        side = "home" if ranked[0] is False else "away"
        return 0.0, None, ("beyondELO marks the %s rating unranked "
                           "(rd %s) -- not blended"
                           % (side, feats.get("elo_rd_" + side)))
    w = elo_weight_rd(feats.get("elo_rd_home"),
                      feats.get("elo_rd_away"))
    if w > 0:
        return w, "rating_deviation", None
    if feats.get("elo_rd_home") is None or feats.get(
            "elo_rd_away") is None:
        return 0.0, None, ("beyondELO block carries neither a games "
                           "count nor rating deviation -- weight "
                           "cannot be set honestly, Elo not blended")
    return 0.0, None, ("rating deviation %s/%s at or above the 160 "
                       "ranking threshold -- Elo not blended"
                       % (feats.get("elo_rd_home"),
                          feats.get("elo_rd_away")))

def elo_implied_1x2(elo_home, elo_away):
    """Elo-implied 1X2 via the logistic (400-point scale, draw share from
    the league base rate). Only the 1X2 regions are rescaled (elo_grid
    keeps the model's score shape inside each result)."""
    if elo_home is None or elo_away is None:
        return None
    p_home_win = 1.0 / (1.0 + 10.0 ** (-(elo_home - elo_away) / 400.0))
    # Draw share: shrink toward the league typical draw rate (~0.25).
    p_draw = 0.25
    ph = p_home_win * (1.0 - p_draw)
    pa = (1.0 - p_home_win) * (1.0 - p_draw)
    return ph, p_draw, pa

def availability_factor(top_scorer_out, missing_usual_starters):
    if top_scorer_out is None and missing_usual_starters is None:
        return 1.0, "no data (neutral)"
    factor = 1.0
    reasons = []
    if top_scorer_out:
        factor *= 0.94
        reasons.append("top scorer out x0.94")
    excess = 0
    if missing_usual_starters is not None:
        excess = max(0, int(missing_usual_starters)
                     - (1 if top_scorer_out else 0) - 1)
    if excess > 0:
        factor *= (0.98 ** excess)
        reasons.append("%d extra starters out x0.98 each" % excess)
    return _clip(factor, 0.90, 1.10), "; ".join(reasons) or "no adjustment"

def availability_opponent_factor(missing_usual_starters, top_scorer_out):
    """Opponent attack multiplier from OUR absences (their attack rises)."""
    if missing_usual_starters is None and top_scorer_out is None:
        return 1.0
    excess = 0
    if missing_usual_starters is not None:
        excess = max(0, int(missing_usual_starters)
                     - (1 if top_scorer_out else 0) - 1)
    return _clip(1.015 ** excess, 0.90, 1.10)

def lowvar_score(odds, raw_prob):
    """LowVar component 0-15. Full marks in the low-variance set
    (raw_prob >= 65% and odds <= ~1.55); scaled down outside it."""
    if raw_prob >= LOWVAR_MIN_PROB and odds <= LOWVAR_MAX_ODDS:
        return LOWVAR_WEIGHT
    prob_part = _clip(raw_prob / LOWVAR_MIN_PROB, 0.0, 1.0)
    odds_part = min(1.0, LOWVAR_MAX_ODDS / odds) if odds else 0.0
    return LOWVAR_WEIGHT * prob_part * odds_part
