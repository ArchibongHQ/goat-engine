#!/usr/bin/env python3
"""elo_ratings.py — Elo ratings from scored results (F6, Week 3).

Elo as a second opinion / ensemble member alongside Dixon-Coles.
Elo works where xG data does not exist — most of the SportyBet board
— because it needs only goals and dates.

Method (Hvattum & Arntzen 2010 form, standard Elo):
  expected home score E = 1 / (1 + 10^(-(diff + HFA) / 400)),
  diff = rating_home - rating_away, HFA = home advantage in rating
  points. Result S = 1 / 0.5 / 0 for home win / draw / away win.
  Update: rating += K * (S - E), both sides, chronologically.

Starting values (Loop-tunable, not fitted here): K = 20, HFA = 100,
initial rating 1500. No goal-difference scaling on K in this version
— a flat K is the standard, defensible starting point; a
goal-difference multiplier is a Loop-tunable refinement, recorded in
the F6 landing record as a follow-up, not silently added.

Pure functions + one small state class; stdlib only, no I/O, no
clock. Ratings are per division (a team's rating in E0 never meets
its rating in a cup tie) — the caller keys results by division.

The Elo -> expected-goal-difference map is NOT in this module: it is
a fitted linear map (GD = a + b * elo_diff), fitted per training
block by the caller (see fit_goal_diff_map) and stored in
files/data/f6_tables.json. This module only computes ratings and the
expected score; the map from ratings to lambdas lives in
independent_lambda.py, which owns the ensemble.
"""

import math

__all__ = [
    "K_DEFAULT",
    "HOME_ADVANTAGE_DEFAULT",
    "INITIAL_RATING",
    "expected_score",
    "update_ratings",
    "EloTable",
    "fit_goal_diff_map",
    "expected_goal_diff",
]

#: Starting K-factor (Loop-tunable, not fitted here).
K_DEFAULT = 20.0
#: Starting home advantage in rating points (Loop-tunable).
HOME_ADVANTAGE_DEFAULT = 100.0
#: Rating for a team with no history.
INITIAL_RATING = 1500.0


def _check_rating(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("%s must be a number, got %r" % (name, value))
    if not math.isfinite(value):
        raise ValueError("%s must be finite, got %r" % (name, value))
    return float(value)


def expected_score(rating_home, rating_away, home_advantage=HOME_ADVANTAGE_DEFAULT):
    """Expected home score E in [0, 1] from the rating difference.

    Inputs: rating_home / rating_away (floats); home_advantage
    (float, rating points added to the home side, default 100).
    Output: float = 1 / (1 + 10^(-(diff + HFA) / 400)).
    A 100-point home advantage is worth ~0.14 of expected score at
    level ratings; a 200-point rating gap is worth ~0.24.
    """
    rating_home = _check_rating(rating_home, "rating_home")
    rating_away = _check_rating(rating_away, "rating_away")
    home_advantage = _check_rating(home_advantage, "home_advantage")
    diff = (rating_home + home_advantage) - rating_away
    return 1.0 / (1.0 + 10.0 ** (-diff / 400.0))


def update_ratings(rating_home, rating_away, home_goals, away_goals,
                   k=K_DEFAULT, home_advantage=HOME_ADVANTAGE_DEFAULT):
    """One match's Elo update. Returns (new_home, new_away).

    Inputs: the two ratings (floats); home_goals / away_goals (ints
    >= 0); k (float > 0); home_advantage (float).
    S = 1.0 home win, 0.5 draw, 0.0 away win. new = old + k * (S - E)
    for the home side; the away side moves by the same amount in the
    opposite direction (zero-sum). Draws move both ratings toward
    each other only through the (S - E) term — a draw at level ratings
    moves nothing.
    """
    rating_home = _check_rating(rating_home, "rating_home")
    rating_away = _check_rating(rating_away, "rating_away")
    if not isinstance(home_goals, int) or isinstance(home_goals, bool) or home_goals < 0:
        raise ValueError("home_goals must be an int >= 0, got %r" % (home_goals,))
    if not isinstance(away_goals, int) or isinstance(away_goals, bool) or away_goals < 0:
        raise ValueError("away_goals must be an int >= 0, got %r" % (away_goals,))
    if not isinstance(k, (int, float)) or isinstance(k, bool):
        raise ValueError("k must be a number, got %r" % (k,))
    if not math.isfinite(k) or k <= 0:
        raise ValueError("k must be > 0, got %r" % (k,))
    home_advantage = _check_rating(home_advantage, "home_advantage")
    if home_goals > away_goals:
        s_home = 1.0
    elif home_goals == away_goals:
        s_home = 0.5
    else:
        s_home = 0.0
    e_home = expected_score(rating_home, rating_away, home_advantage)
    delta = k * (s_home - e_home)
    return rating_home + delta, rating_away - delta


class EloTable:
    """Chronological Elo ratings, keyed by division then team.

    Usage: create once per training block; call update() with each
    match in chronological order (the caller owns the ordering);
    call rating() BEFORE update() for the fixture's pre-match rating.
    A team with no history rates INITIAL_RATING (1500) — never an
    error, never a guessed rating from another division.
    """

    def __init__(self, k=K_DEFAULT, home_advantage=HOME_ADVANTAGE_DEFAULT,
                 initial=INITIAL_RATING):
        self.k = k
        self.home_advantage = home_advantage
        self.initial = initial
        self._ratings = {}

    def rating(self, division, team):
        """Pre-match rating (1500 for an unseen team/division)."""
        return self._ratings.get((division, team), self.initial)

    def update(self, division, home_team, away_team, home_goals, away_goals):
        """Apply one match's result. Returns (new_home, new_away)."""
        rh = self.rating(division, home_team)
        ra = self.rating(division, away_team)
        nh, na = update_ratings(rh, ra, home_goals, away_goals,
                                k=self.k,
                                home_advantage=self.home_advantage)
        self._ratings[(division, home_team)] = nh
        self._ratings[(division, away_team)] = na
        return nh, na

    def snapshot(self):
        """{division: {team: rating}} — a copy, for inspection."""
        out = {}
        for (div, team), rating in self._ratings.items():
            out.setdefault(div, {})[team] = rating
        return out


def fit_goal_diff_map(pairs):
    """Least-squares fit of goal difference on Elo difference.

    Input: pairs — list of (elo_diff, actual_goal_diff) with elo_diff
    = rating_home - rating_away (+ home advantage is NOT in elo_diff;
    the intercept absorbs it) and actual_goal_diff = home_goals -
    away_goals. Output: dict {a, b, n} for GD = a + b * elo_diff.
    Returns a=0.0, b=0.0 when n < 30 or the variance is zero — never
    a fitted map from thin data. The intercept a carries the home
    advantage in goal-difference terms (expect a > 0, roughly +0.3).
    """
    rows = [(float(d), float(g)) for (d, g) in pairs]
    n = len(rows)
    if n < 30:
        return {"a": 0.0, "b": 0.0, "n": n,
                "note": "n < 30 — no fitted map, zero map returned"}
    mean_d = sum(d for d, _ in rows) / n
    mean_g = sum(g for _, g in rows) / n
    num = sum((d - mean_d) * (g - mean_g) for d, g in rows)
    den = sum((d - mean_d) ** 2 for d, _ in rows)
    if den <= 1e-12:
        return {"a": mean_g, "b": 0.0, "n": n,
                "note": "zero variance in elo_diff — intercept-only map"}
    b = num / den
    a = mean_g - b * mean_d
    return {"a": a, "b": b, "n": n, "note": None}


def expected_goal_diff(elo_diff, gd_map):
    """Expected home goal difference from an Elo difference and a
    fitted map: GD = a + b * elo_diff. gd_map is a fit_goal_diff_map
    dict ({a, b})."""
    if not isinstance(gd_map, dict) or "a" not in gd_map or "b" not in gd_map:
        raise ValueError("gd_map must be a fit_goal_diff_map dict, got %r"
                         % (gd_map,))
    return float(gd_map["a"]) + float(gd_map["b"]) * float(elo_diff)
