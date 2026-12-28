#!/usr/bin/env python3
"""pi_ratings.py — pi-ratings enrichment for GOAT AI (D5, Phase 1).

Pi-ratings (Constantinou & Fenton 2013, JQAS) as enrichment in every
packet. This module is the E1 publication the CatBoost design
(catboost_pi_ratings_design.md §2) was waiting for: it states the exact
feature contract the D9 fitted model takes, and it is computable now,
from goals-only results history, stdlib only.

Method (per the data-inventory report §pi-ratings, which summarises
Constantinou & Fenton via statometrics.com/academy/models/pi-ratings):
each team carries TWO ratings — a home rating and an away rating.
For a fixture, home team H vs away team A:

    expected goal difference  g_hat = R_H(home) - R_A(away)
    actual goal difference    g     = goals_H - goals_A
    error                     e     = g - g_hat
    dampened error            psi(e) = c * log_b(1 + e)   if e >= 0
                                     = -c * log_b(1 - e)  if e < 0
                               (c = 3, b = 10)
    update (lambda = 0.035, gamma = 0.7):
      R_H(home) += lambda * psi(e);  R_H(away) += gamma * lambda * psi(e)
      R_A(away) -= lambda * psi(e);  R_A(home) -= gamma * lambda * psi(e)

Ratings start at 0 (the league mean). The dampening means a 5-0 win
moves a rating far less than five times a 1-0 win — goal difference is
noisy, and the log dampening is the point of the method. The gamma
spillover says a result at home also tells you something (70% as much)
about the team away from home, and vice versa.

Feature contract (per fixture, pre-kickoff snapshot — ratings are
computed from results STRICTLY before the fixture's kickoff; the
snapshot's as-of timestamp is recorded on the block):
  pi_home        home team's HOME rating (shrunk toward league mean)
  pi_away        away team's AWAY rating (shrunk toward league mean)
  pi_diff        pi_home - pi_away (the single most informative feature)
  pi_expected_gd pi_home_raw - pi_away_raw (predicted goal difference)
  pi_n_home / pi_n_away   matches behind each rating (venue counts)
  thin_data      True when either rating rests on < 10 venue matches
A team with zero prior matches gets the league mean rating exactly
(0.0) and the strongest thin flag; no rating is invented. Thin-data
fixtures still get a prediction (rule 21) — the flag, not a no-bet,
carries the weakness, exactly as the CatBoost design §4 requires.

Hard exclusions (CatBoost design §2.2): NO market odds as inputs, NO
post-kickoff information, NO outcome-derived features. The ratings
take goals only. In particular league points / league position are
NEVER inputs here (D25): ratings_from_results() reads only
home/away team names and goals; a result record carrying extra keys
(points, position or ppg) has them ignored, and the test pins that
changing them cannot change a rating.

E1 BATCH / CLI LAYER (restored 3 Dec 2026 — see FIX note below): the
module ALSO exposes the original E1 (1 Dec 2026) batch API that the
football-data corpus pipeline uses — expected_goals,
expected_goal_diff, damped_step, shrink, compute_ratings,
load_matches, team_block, build_fixture_block, build_coverage,
attach_to_events, and the --date/--run-dir/--fd-dir/--seasons/--attach
CLI, which writes pi_ratings.json + pi_ratings_coverage.json and
attaches per-fixture blocks into a run's events.json. That layer
replays per-division results with Date STRICTLY before the run date
(no look-ahead) and flags a team thin_data below 20 rated matches in
its division (THIN_MATCHES), shrinking toward the league mean with
k=6 (SHRINK_K) — the E1 conventions, which differ from the D5
packet-layer conventions (10-match prior, venue counts). Do not
conflate the two thin/shrink definitions; each layer's tests pin its
own.

ALGORITHM DIVERGENCE, DELIBERATE AND DOCUMENTED: the D5 packet layer
(update_ratings dict form, ratings_from_results) takes the expected
goal difference as the RAW rating difference, g_hat = R_H(home) -
R_A(away), per this module's D5 docstring — the same convention the
verifier's own pi model uses (verifier_independence.update_pi_ratings:
expected GD = home - away + home advantage). The E1 batch layer
(update_ratings pair form, compute_ratings) takes the expected goal
difference through the Constantinou & Fenton expected-goals transform,
g_hat = g^(R_H(home)) - g^(R_A(away)) with g^(R) =
sign(R)*(10^(|R|/3) - 1) — the published algorithm, pinned by the
SmartBet worked example in tests/test_e1_pi_ratings.py (home 0.300 /
away -0.100, 3-0 win -> home 0.359; the raw-difference rule gives
0.3584 and fails that pin). The two layers therefore rate the same
history slightly differently; that is inherited from the two published
designs (E1 1 Dec, D5 Phase 1), not a bug introduced here, and neither
layer's rule was changed by the restore. A future unification is a
design decision for Peter, not a silent edit.

FIX NOTE (3 Dec 2026, suite-fix): Phase 1's D5 rewrite replaced this
module wholesale and dropped the whole E1 batch/CLI surface, while
tests/test_e1_pi_ratings.py still exercises it — so the full
single-process suite errored 23/23 in that module (in chunked runs the
test loaded the 1 Dec copy, which still has the API, and passed).
The restore re-adds the E1 surface verbatim from the 1 Dec
implementation (~/workspace/daily-runs/2026-12-01/pi_ratings.py,
read-only reference) on top of the untouched D5 layer; the test now
resolves the LIVE module first so it tests the code that ships.

Constants were tuned on English football (Constantinou & Fenton) and
may need per-league retuning — that is Phase 2/3 work, not done here.
The constants are named and pinned by tests so a retune is a visible
decision, not a silent edit.

Stdlib only. No I/O, no booking, no odds. Pure functions.
"""

import argparse
import csv
import json
import math
import os
import stat
import sys
import tempfile
from datetime import datetime, timezone

# Pi-ratings constants (Constantinou & Fenton 2013).
LAMBDA = 0.035   # learning rate: how far one match moves a rating
GAMMA = 0.7      # spillover between a team's home and away ratings
PSI_C = 3.0      # dampening scale
PSI_BASE = 10.0  # dampening log base

# Shrinkage prior for thin histories (CatBoost design §4, same 10-match
# prior as model_core.shrink_to_league_base): weight n / (n + 10).
THIN_PRIOR_N = 10
LEAGUE_MEAN_RATING = 0.0  # ratings start at 0; the league mean is 0

# --- E1 batch/CLI layer constants (1 Dec 2026 E1 conventions) ---
C = PSI_C  # rating-to-goals scale (b=10); same 3.0 as PSI_C, E1 name
DIVISIONS = ("E0", "E1", "E2", "E3", "SC0", "SC1", "SC2", "SC3",
             "D1", "D2", "SP1", "SP2", "I1", "I2", "F1", "F2",
             "N1", "B1", "P1", "T1", "G1")
THIN_MATCHES = 20  # below this many rated matches in-division, thin_data
# (roughly half a season; the paper notes ~2 seasons for full
# convergence, so 20 is the thin flag, not the convergence bar).
STALE_DAYS = 365     # a rating whose last match is older than this is stale
SHRINK_K = 6       # E1 shrink weight k (same k as the B1 venue-split shrink)
DEFAULT_SEASONS = ("2122", "2223", "2324", "2425", "2526", "2627")


def dampened_error(actual_gd, expected_gd, c=PSI_C, base=PSI_BASE):
    """Dampened prediction error psi(e), e = actual - expected GD.

    psi(e) = c * log_base(1 + e) for e >= 0, -c * log_base(1 - e) for
    e < 0. A 1-goal surprise moves ~c*log10(2) = 0.90; a 5-goal
    surprise moves c*log10(6) = 2.33, not 5x — the dampening.
    """
    e = float(actual_gd) - float(expected_gd)
    if e >= 0:
        return float(c) * math.log1p(e) / math.log(float(base))
    return -float(c) * math.log1p(-e) / math.log(float(base))


def new_team_rating():
    """A fresh team: both ratings at the league mean, zero matches."""
    return {"home": LEAGUE_MEAN_RATING, "away": LEAGUE_MEAN_RATING,
            "n_home": 0, "n_away": 0}


def _team(ratings, name):
    if name not in ratings:
        ratings[name] = new_team_rating()
    return ratings[name]


def update_ratings(ratings, home_team, away_team, home_goals,
                   away_goals=None, lam=LAMBDA, gamma=GAMMA):
    """Apply one result to ratings.

    TWO calling forms, kept for the two pinned contracts (see module
    docstring on the deliberate divergence):
    - D5 dict form (5 args): update_ratings(ratings, home_team,
      away_team, home_goals, away_goals) — ``ratings`` is the
      {team: {"home","away","n_home","n_away"}} table, mutated in
      place; expected GD is the RAW rating difference. Returns
      {"expected_gd", "actual_gd", "error", "psi"}. Raises
      ValueError on non-integer or negative goals, or on a team
      playing itself.
    - E1 pair form (4 args): update_ratings(home_pair, away_pair,
      home_goals, away_goals) — ``home_pair``/``away_pair`` are
      [pi_home, pi_away] lists, mutated in place; expected GD goes
      through the Constantinou & Fenton expected-goals transform
      (expected_goal_diff). Returns the signed damped step applied
      to the home side's home rating (the away side's away rating
      moves by the exact mirror). A 4-arg call whose first two args
      are not lists is a mistake and raises TypeError, exactly as
      the old 5-arg signature did when away_goals was omitted.
    """
    if away_goals is None:
        if isinstance(ratings, list) and isinstance(home_team, list):
            return _update_ratings_pair(ratings, home_team, away_team,
                                        home_goals, lam, gamma)
        raise TypeError("update_ratings() missing 1 required positional "
                        "argument: 'away_goals'")
    if home_team == away_team:
        raise ValueError("pi_ratings: a team cannot play itself: %r"
                         % (home_team,))
    for name, g in (("home_goals", home_goals),
                    ("away_goals", away_goals)):
        if isinstance(g, bool) or not isinstance(g, int) or g < 0:
            raise ValueError("pi_ratings: %s must be an int >= 0, got %r"
                             % (name, g))
    h = _team(ratings, home_team)
    a = _team(ratings, away_team)
    expected_gd = h["home"] - a["away"]
    actual_gd = home_goals - away_goals
    psi = dampened_error(actual_gd, expected_gd)
    step = float(lam) * psi
    h["home"] += step
    h["away"] += float(gamma) * step
    a["away"] -= step
    a["home"] -= float(gamma) * step
    h["n_home"] += 1
    a["n_away"] += 1
    return {"expected_gd": expected_gd, "actual_gd": actual_gd,
            "error": actual_gd - expected_gd, "psi": psi}


def _update_ratings_pair(home, away, home_goals, away_goals,
                         lam=LAMBDA, gamma=GAMMA):
    """E1 pair form of update_ratings (see above): ``home``/``away``
    are [pi_home, pi_away] lists, mutated in place. Expected GD via
    the expected-goals transform (Constantinou & Fenton 2013, as in
    the 1 Dec E1 implementation); the mirror update keeps the pair
    sum preserved and the league mean at ~0."""
    pred_gd = expected_goal_diff(home[0], away[1])
    obs_gd = home_goals - away_goals
    error = obs_gd - pred_gd
    step = damped_step(error)
    signed = step if error >= 0 else -step
    d_home_h = lam * signed
    d_away_a = -d_home_h
    home[0] += d_home_h
    away[1] += d_away_a
    home[1] += gamma * d_home_h
    away[0] += gamma * d_away_a
    return d_home_h


def _result_sort_key(result):
    """Chronological key: kickoff/date when present, else insertion
    order is NOT assumed — a result without any timestamp sorts last
    only if the caller passes sort=False; see ratings_from_results."""
    for key in ("kickoff", "date", "kickoff_time", "played_at"):
        v = result.get(key)
        if v is not None:
            return (0, str(v))
    return (1, "")


def ratings_from_results(results, sort=True):
    """Build pi-ratings from a chronological results history.

    results: iterable of dicts, each with "home" / "away" team names
    (str) and "home_goals" / "away_goals" (int >= 0). Optional
    "kickoff"/"date" for chronological ordering. Only those five
    fields are read — points, league position or ppg keys on a result
    record are NEVER read (D25; pinned by test).
    sort=True (default) orders by kickoff/date first; sort=False
    trusts the caller's order (use when the caller already sorted, or
    when the history has no timestamps at all).
    Returns {team: {"home", "away", "n_home", "n_away"}}.
    """
    results = list(results)
    if sort:
        results = sorted(results, key=_result_sort_key)
    ratings = {}
    for r in results:
        if not isinstance(r, dict):
            raise ValueError("pi_ratings: each result must be a dict, "
                             "got %r" % (r,))
        update_ratings(ratings, r.get("home"), r.get("away"),
                       r.get("home_goals"), r.get("away_goals"))
    return ratings


def shrink_rating(raw_rating, n, league_mean=LEAGUE_MEAN_RATING,
                  prior_n=THIN_PRIOR_N):
    """Shrink a thin-history rating toward the league mean:
    (n*raw + prior_n*league_mean) / (n + prior_n). n = 0 returns the
    league mean exactly; large n returns ~the raw rating. Same
    10-match prior as model_core.shrink_to_league_base."""
    return ((n * float(raw_rating) + float(prior_n) * float(league_mean))
            / (n + float(prior_n)))


def pi_features_for_fixture(ratings, home_team, away_team, as_of=None,
                            league_mean=LEAGUE_MEAN_RATING,
                            prior_n=THIN_PRIOR_N):
    """Pre-kickoff pi-ratings feature block for one fixture.

    ratings: dict from ratings_from_results() (teams absent from it
    are treated as fresh teams at the league mean — promoted/new
    teams, cup ties vs unfamiliar opposition).
    as_of: ISO-8601 timestamp of the snapshot (the ratings were
    computed from results strictly before the fixture's kickoff);
    defaults to now (UTC) when not supplied — callers that can should
    pass the packet build time so the point-in-time claim is
    checkable (D6 as-of rule).
    Returns the packet block (plain dict, JSON-safe). The raw
    (unshrunk) ratings are included alongside the shrunk ones so the
    shrinkage is auditable, never hidden.
    """
    if as_of is None:
        as_of = datetime.now(timezone.utc).isoformat()
    h = (ratings or {}).get(home_team) or new_team_rating()
    a = (ratings or {}).get(away_team) or new_team_rating()
    pi_home_raw = float(h["home"])
    pi_away_raw = float(a["away"])
    pi_home = shrink_rating(pi_home_raw, int(h["n_home"]),
                            league_mean, prior_n)
    pi_away = shrink_rating(pi_away_raw, int(a["n_away"]),
                            league_mean, prior_n)
    thin = int(h["n_home"]) < int(prior_n) or int(a["n_away"]) < int(prior_n)
    return {
        "pi_home": round(pi_home, 4),
        "pi_away": round(pi_away, 4),
        "pi_diff": round(pi_home - pi_away, 4),
        "pi_expected_gd": round(pi_home_raw - pi_away_raw, 4),
        "pi_home_raw": round(pi_home_raw, 4),
        "pi_away_raw": round(pi_away_raw, 4),
        "pi_n_home": int(h["n_home"]),
        "pi_n_away": int(a["n_away"]),
        "thin_data": bool(thin),
        "as_of": as_of,
        "source": "pi-ratings (Constantinou & Fenton 2013)",
        "params": {"lambda": LAMBDA, "gamma": GAMMA, "c": PSI_C,
                   "base": PSI_BASE, "prior_n": prior_n,
                   "league_mean": league_mean},
    }


def attach_pi_ratings(packet, ratings, home_team, away_team, as_of=None):
    """Attach the pi-ratings block to a packet/enrichment dict in
    place under key "pi_ratings". Returns the block. A packet is any
    dict (enrichment record, verdict, feature row); the block carries
    its own as_of, so the packet need not be re-stamped."""
    if not isinstance(packet, dict):
        raise ValueError("attach_pi_ratings: packet must be a dict, got %r"
                         % (packet,))
    block = pi_features_for_fixture(ratings, home_team, away_team,
                                    as_of=as_of)
    packet["pi_ratings"] = block
    return block


# ======================================================================
# E1 batch / CLI layer (1 Dec 2026 E1 implementation, restored 3 Dec
# 2026 — see module docstring). Per-division replay of the
# football-data.co.uk results corpus, per-fixture packet blocks, and
# the standalone CLI. Expected GD here goes through the
# expected-goals transform (Constantinou & Fenton 2013); thin is
# < THIN_MATCHES rated matches in-division; shrinkage uses k=SHRINK_K.
# ======================================================================

def expected_goals(rating):
    """g^(R): expected goal difference implied by one rating.

    g^(R) = sign(R) * (10^(|R|/3) - 1). Small ratings are ~linear
    (r/3 * ln 10); large ones grow faster. Pure function, unit-tested.
    """
    if rating >= 0:
        return (10.0 ** (rating / C)) - 1.0
    return -((10.0 ** (-rating / C)) - 1.0)


def expected_goal_diff(pi_home_home, pi_away_away):
    """Predicted goal difference for a match: home side's home rating
    minus away side's away rating, each through expected_goals()."""
    return expected_goals(pi_home_home) - expected_goals(pi_away_away)


def damped_step(error):
    """psi(e) = 3 * log10(1 + e). An error of 1 goal gives 0.90; 2 goals
    1.43; 3 goals 1.81; 5 goals 2.33 — big scorelines count less than
    proportionally, which is the point of pi-ratings vs raw goal diff."""
    return C * math.log10(1.0 + abs(error))


def shrink(rating, matches, k=SHRINK_K, target=0.0):
    """Shrink a rating toward the league mean (target, 0 by construction)
    with weight n/(n+k). A team with 0 matches shrinks fully to the mean."""
    return target + (rating - target) * (matches / (matches + k))


def _parse_csv_date(s):
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except Exception:
            continue
    return None


def load_matches(fd_dir, seasons=DEFAULT_SEASONS):
    """Read raw/<season>/<division>.csv for every division/season.

    Returns (matches_by_div, stats) where matches_by_div[div] is a list of
    (date, home_fd_name, away_fd_name, home_goals, away_goals) sorted by
    date, and stats records rows read / skipped / files missing. Bad rows
    are skipped and counted, never guessed.
    """
    raw_dir = os.path.join(fd_dir, "raw")
    matches_by_div = {}
    stats = {"rows_read": 0, "rows_skipped": 0, "files_missing": [],
             "files_read": 0}
    for div in DIVISIONS:
        rows = []
        for season in seasons:
            path = os.path.join(raw_dir, season, div + ".csv")
            if not os.path.exists(path):
                stats["files_missing"].append("%s/%s.csv" % (season, div))
                continue
            try:
                with open(path, newline="", encoding="utf-8-sig") as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        try:
                            d = _parse_csv_date(row.get("Date") or "")
                            hg = int(row.get("FTHG"))
                            ag = int(row.get("FTAG"))
                            home = (row.get("HomeTeam") or "").strip()
                            away = (row.get("AwayTeam") or "").strip()
                        except (TypeError, ValueError):
                            stats["rows_skipped"] += 1
                            continue
                        if d is None or not home or not away:
                            stats["rows_skipped"] += 1
                            continue
                        rows.append((d, home, away, hg, ag))
                        stats["rows_read"] += 1
                stats["files_read"] += 1
            except Exception:
                stats["files_missing"].append("%s/%s.csv (unreadable)"
                                              % (season, div))
        rows.sort(key=lambda r: r[0])
        matches_by_div[div] = rows
    return matches_by_div, stats


def compute_ratings(matches_by_div, through_date):
    """Replay every division's matches with Date < through_date.

    Returns {div: {team: {"pi_home":, "pi_away":, "matches":,
    "last_match_date":}}} plus a per-division replay count. Ratings start
    at 0/0; a team first seen mid-replay starts at 0/0 and is thin until
    it has THIN_MATCHES rated matches. Deterministic: same input, same
    output; a match on through_date itself is never replayed (no
    look-ahead — a fixture on the run date never contributes to its own
    rating).
    """
    ratings = {}
    replayed = {}
    for div, rows in matches_by_div.items():
        teams = {}
        n = 0
        for d, home, away, hg, ag in rows:
            if d >= through_date:
                continue
            for team in (home, away):
                if team not in teams:
                    teams[team] = {"r": [0.0, 0.0], "matches": 0,
                                   "last": None}
            update_ratings(teams[home]["r"], teams[away]["r"], hg, ag)
            teams[home]["matches"] += 1
            teams[away]["matches"] += 1
            teams[home]["last"] = d.isoformat()
            teams[away]["last"] = d.isoformat()
            n += 1
        ratings[div] = {team: {"pi_home": round(v["r"][0], 6),
                               "pi_away": round(v["r"][1], 6),
                               "matches": v["matches"],
                               "last_match_date": v["last"],
                               "thin_data": v["matches"] < THIN_MATCHES}
                        for team, v in teams.items()}
        replayed[div] = n
    return ratings, replayed


def team_block(ratings_div, team_fd_name, run_date=None):
    """One team's rating detail for the packet block, or None when the
    team has no rating in this division (never a neighbour's rating).

    ``stale`` is True when the team's last rated match is more than
    STALE_DAYS before the run date — e.g. a team promoted back after years away
    (Ipswich's E2 rating on 1 Dec 2026 rests on matches up to 2023-05-07).
    A stale rating is still published (with its date) but A8 must treat it
    as thin: the rating is old, not wrong, and the date says so.
    """
    if not team_fd_name:
        return None
    rec = (ratings_div or {}).get(team_fd_name)
    if rec is None:
        return None
    n = rec["matches"]
    stale = False
    if run_date and rec.get("last_match_date"):
        try:
            last = datetime.strptime(rec["last_match_date"], "%Y-%m-%d").date()
            run = datetime.strptime(run_date, "%Y-%m-%d").date()
            stale = (run - last).days > STALE_DAYS
        except Exception:
            stale = False
    return {
        "football_data_name": team_fd_name,
        "pi_home": rec["pi_home"],
        "pi_away": rec["pi_away"],
        "pi_home_shrunk": round(shrink(rec["pi_home"], n), 6),
        "pi_away_shrunk": round(shrink(rec["pi_away"], n), 6),
        "matches": n,
        "last_match_date": rec["last_match_date"],
        "thin_data": bool(rec["thin_data"]),
        "stale": stale,
    }


def build_fixture_block(ratings, division, home_fd, away_fd, run_date):
    """The per-fixture pi_ratings packet block (see
    pi_ratings_feature_schema.md). Uncovered fixtures get covered=false
    with an honest reason; numeric features fall back to the league mean
    (0.0) with flags, never a guessed rating."""
    base = {"source": "football-data.co.uk pi-ratings "
                      "(Constantinou & Fenton 2013)",
            "covered": False,
            "division": division,
            "as_of": run_date}
    if not division or division not in ratings:
        base["reason"] = ("fixture not in a football-data division "
                          "(cups, U21/U23, women's and internationals "
                          "are never rated)")
        base["features"] = _fallback_features()
        return base
    home = team_block(ratings.get(division), home_fd, run_date)
    away = team_block(ratings.get(division), away_fd, run_date)
    base["home"] = home
    base["away"] = away
    if home is None or away is None:
        missing = [f"{side} ({name})" for side, name, b in
                   (("home", home_fd, home), ("away", away_fd, away))
                   if b is None]
        base["reason"] = ("team(s) with no pi-rating in %s: %s "
                          "(new to the division — starts at the league "
                          "mean, flagged thin_data)"
                          % (division, ", ".join(missing)))
        base["features"] = _fallback_features(
            home_thin=True, away_thin=True)
        return base
    base["covered"] = True
    hh = home["pi_home_shrunk"]
    ha = home["pi_away_shrunk"]
    ah = away["pi_home_shrunk"]
    aa = away["pi_away_shrunk"]
    base["features"] = {
        "pi_home_home": hh,
        "pi_home_away": ha,
        "pi_away_home": ah,
        "pi_away_away": aa,
        "pi_home_home_raw": home["pi_home"],
        "pi_home_away_raw": home["pi_away"],
        "pi_away_home_raw": away["pi_home"],
        "pi_away_away_raw": away["pi_away"],
        "pi_expected_gd": round(expected_goal_diff(hh, aa), 6),
        "pi_expected_gd_raw": round(
            expected_goal_diff(home["pi_home"], away["pi_away"]), 6),
        "pi_home_supremacy": round(hh - aa, 6),
        "pi_home_supremacy_raw": round(home["pi_home"] - away["pi_away"], 6),
        "pi_home_matches": home["matches"],
        "pi_away_matches": away["matches"],
        "pi_home_thin": bool(home["thin_data"]),
        "pi_away_thin": bool(away["thin_data"]),
        "pi_any_thin": bool(home["thin_data"] or away["thin_data"]),
        "pi_home_stale": bool(home.get("stale")),
        "pi_away_stale": bool(away.get("stale")),
        "pi_any_stale": bool(home.get("stale") or away.get("stale")),
        "pi_covered": True,
    }
    return base


def _fallback_features(home_thin=True, away_thin=True):
    """Learner-safe fallback: league-mean ratings (0.0) with flags.
    The detail objects carry the nulls; the flat features never see NaN."""
    return {
        "pi_home_home": 0.0, "pi_home_away": 0.0,
        "pi_away_home": 0.0, "pi_away_away": 0.0,
        "pi_home_home_raw": None, "pi_home_away_raw": None,
        "pi_away_home_raw": None, "pi_away_away_raw": None,
        "pi_expected_gd": 0.0, "pi_expected_gd_raw": None,
        "pi_home_supremacy": 0.0, "pi_home_supremacy_raw": None,
        "pi_home_matches": 0, "pi_away_matches": 0,
        "pi_home_thin": home_thin, "pi_away_thin": away_thin,
        "pi_any_thin": True,
        "pi_home_stale": False, "pi_away_stale": False,
        "pi_any_stale": False, "pi_covered": False,
    }


def build_coverage(ratings, replayed, blocks, run_date=None):
    """Coverage report: per division + fixture-level counts."""
    by_division = {}
    total_teams = 0
    total_thin = 0
    total_stale = 0
    for div in DIVISIONS:
        teams = ratings.get(div) or {}
        thin = [t for t, r in teams.items() if r["thin_data"]]
        stale = 0
        if run_date:
            try:
                run = datetime.strptime(run_date, "%Y-%m-%d").date()
                for r in teams.values():
                    last = r.get("last_match_date")
                    if last:
                        d = datetime.strptime(last, "%Y-%m-%d").date()
                        if (run - d).days > STALE_DAYS:
                            stale += 1
            except Exception:
                stale = 0
        n_matches = [r["matches"] for r in teams.values()]
        by_division[div] = {
            "teams_rated": len(teams),
            "thin_teams": len(thin),
            "stale_teams": stale,
            "matches_replayed": replayed.get(div, 0),
            "mean_matches_per_team": (
                round(sum(n_matches) / len(n_matches), 2)
                if n_matches else 0.0),
            "max_matches": max(n_matches) if n_matches else 0,
        }
        total_teams += len(teams)
        total_thin += len(thin)
        total_stale += stale
    fixtures = {"total": len(blocks),
                "covered": sum(1 for b in blocks if b.get("covered")),
                "covered_both_non_thin": sum(
                    1 for b in blocks
                    if b.get("covered")
                    and not (b.get("features") or {}).get("pi_any_thin")),
                "covered_one_thin": sum(
                    1 for b in blocks
                    if b.get("covered")
                    and (b.get("features") or {}).get("pi_any_thin")),
                "covered_any_stale": sum(
                    1 for b in blocks
                    if b.get("covered")
                    and (b.get("features") or {}).get("pi_any_stale")),
                "uncovered": sum(1 for b in blocks
                                 if not b.get("covered"))}
    return {"by_division": by_division,
            "teams_rated": total_teams,
            "thin_teams": total_thin,
            "stale_teams": total_stale,
            "fixtures": fixtures}


def _load_json_quiet(path):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return None


def attach_to_events(run_dir, ratings, fd_dir, run_date):
    """Attach each fixture's pi_ratings block to its event in events.json.

    The (division, football-data team name) per fixture comes from the
    dry-run blocks refresh.py already mapped — this module never re-guesses
    team names. Uncovered fixtures get a covered=false block with the
    reason. Atomic write through an exclusive mkstemp inode in the
    run folder plus os.replace, so a planted link at the old fixed
    temp name or at events.json itself is never written through.
    Existing permission bits are preserved with special bits masked
    and a replaced link gets 0o644. A write failure removes only its
    own temp, keeps the old events.json, prints to stderr and
    returns ((0, 0), []). Returns ((attached, covered), blocks).
    """
    events_path = os.path.join(run_dir, "events.json")
    events = _load_json_quiet(events_path)
    if not isinstance(events, list):
        print("pi_ratings: attach_to_events: %s is missing or not a list; "
              "attached 0 blocks" % events_path, file=sys.stderr)
        return ((0, 0), [])
    dry = _load_json_quiet(os.path.join(fd_dir,
                                        "dryrun_%s.json" % run_date)) or {}
    dry_blocks = {b.get("eventId"): b for b in (dry.get("blocks") or [])
                  if b.get("eventId")}
    attached = 0
    covered = 0
    blocks = []
    for ev in events:
        dry_block = dry_blocks.get(ev.get("eventId")) or {}
        division = dry_block.get("division")
        home_fd = ((dry_block.get("home_team") or {})
                   .get("football_data_name"))
        away_fd = ((dry_block.get("away_team") or {})
                   .get("football_data_name"))
        block = build_fixture_block(ratings, division, home_fd, away_fd,
                                    run_date)
        ev["pi_ratings"] = block
        blocks.append(block)
        attached += 1
        if block.get("covered"):
            covered += 1
    folder = os.path.dirname(os.path.abspath(events_path))
    try:
        st = os.lstat(events_path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(dir=folder, prefix=".events-pi-",
                                        suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(events, f)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, events_path)
    except Exception as exc:
        print("pi_ratings: attach_to_events: could not write %s (%s: %s); "
              "attached 0 blocks" % (events_path, type(exc).__name__, exc),
              file=sys.stderr)
        if tmp_path is not None:
            try:
                os.remove(tmp_path)
            except Exception:
                pass
        return ((0, 0), [])
    return ((attached, covered), blocks)


def build_payload(run_date, seasons, constants, ratings, replayed,
                  load_stats, generated_at):
    """Persist every proof field the verifier and board consume.

    The summary printed by the CLI carried teams_rated and load
    statistics, but pi_ratings.json dropped both. The verifier
    then reported teams_rated missing even though nested ratings
    held hundreds of teams, and missing historical corpus files
    disappeared. One payload builder keeps file and summary in
    agreement. Missing requested corpus files make the status
    degraded, never ok.
    """
    missing = (load_stats or {}).get("files_missing") or []
    return {
        "generated_at": generated_at,
        "run_date": run_date,
        "as_of": run_date,
        "status": "degraded" if missing else "ok",
        "seasons": list(seasons),
        "constants": constants,
        "matches_replayed": sum((replayed or {}).values()),
        "teams_rated": sum(len(v) for v in (ratings or {}).values()
                           if isinstance(v, dict)),
        "load_stats": load_stats or {},
        "ratings": ratings,
    }


def main(argv=None):
    """CLI: compute pi-ratings from the football-data corpus and attach
    them to a run's events. Exits 2 when the corpus is missing (so the
    pipeline can treat pi-ratings as not_available, never fatal)."""
    ap = argparse.ArgumentParser(
        description="Compute pi-ratings from the football-data corpus "
                    "and attach them to a run's events.")
    ap.add_argument("--date", required=True,
                    help="run date YYYY-MM-DD (ratings use matches before this date)")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--fd-dir", default=None,
                    help="football_data dir (default <run-dir>/football_data)")
    ap.add_argument("--seasons", default=",".join(DEFAULT_SEASONS),
                    help="comma-separated seasons to replay (default all in corpus)")
    ap.add_argument("--attach", action="store_true",
                    help="also attach pi_ratings blocks into events.json")
    ap.add_argument("--no-write", action="store_true",
                    help="compute and print the summary without writing outputs")
    args = ap.parse_args(argv)
    run_date = args.date
    try:
        through = datetime.strptime(run_date, "%Y-%m-%d").date()
    except ValueError:
        print("pi_ratings: bad --date %r (need YYYY-MM-DD)" % run_date,
              file=sys.stderr)
        return 2
    fd_dir = args.fd_dir or os.path.join(args.run_dir, "football_data")
    seasons = tuple(s.strip() for s in args.seasons.split(",") if s.strip())
    matches_by_div, load_stats = load_matches(fd_dir, seasons)
    if load_stats["files_read"] == 0:
        print("pi_ratings: no readable corpus CSVs under %s — "
              "nothing to rate" % os.path.join(fd_dir, "raw"),
              file=sys.stderr)
        return 2
    ratings, replayed = compute_ratings(matches_by_div, through)
    summary = {
        "status": "ok",
        "run_date": run_date,
        "as_of": run_date,
        "seasons": list(seasons),
        "constants": {"lambda": LAMBDA, "gamma": GAMMA, "c": C,
                      "thin_matches": THIN_MATCHES, "shrink_k": SHRINK_K},
        "matches_replayed": sum(replayed.values()),
        "teams_rated": sum(len(v) for v in ratings.values()),
        "load_stats": load_stats,
    }
    attached = covered = None
    blocks = []
    if args.attach:
        (attached, covered), blocks = attach_to_events(
            args.run_dir, ratings, fd_dir, run_date)
    if not blocks:
        # Coverage needs fixture blocks; build them from the dry-run even
        # without --attach so the report is still fixture-level.
        dry = _load_json_quiet(os.path.join(fd_dir,
                                            "dryrun_%s.json" % run_date)) or {}
        for b in dry.get("blocks") or []:
            blocks.append(build_fixture_block(
                ratings, b.get("division"),
                ((b.get("home_team") or {}).get("football_data_name")),
                ((b.get("away_team") or {}).get("football_data_name")),
                run_date))
    coverage = build_coverage(ratings, replayed, blocks, run_date)
    summary["coverage"] = coverage
    summary["attached_to_events"] = attached
    summary["covered_in_events"] = covered
    if not args.no_write:
        payload = build_payload(
            run_date, seasons, summary["constants"], ratings,
            replayed, load_stats,
            datetime.now().isoformat(timespec="seconds"))
        with open(os.path.join(args.run_dir, "pi_ratings.json"), "w") as f:
            json.dump(payload, f)
        with open(os.path.join(args.run_dir,
                               "pi_ratings_coverage.json"), "w") as f:
            json.dump({"generated_at": payload["generated_at"],
                       "run_date": run_date, "as_of": run_date,
                       "coverage": coverage}, f, indent=1)
        summary["written"] = [os.path.join(args.run_dir, "pi_ratings.json"),
                              os.path.join(args.run_dir,
                                           "pi_ratings_coverage.json")]
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
