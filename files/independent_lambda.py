#!/usr/bin/env python3
"""independent_lambda.py — F6: the independent lambda (Week 3).

The engine's probabilities are anchored to the bookmaker's own prices
(lambda from the book's de-vigged Over 2.5, 1X2 blended 60/40 toward
the book). This module is the opinion that is NOT the book's opinion:
expected goals from team rates (xG-first where available, goals
otherwise) + Elo as a second opinion, priced through the fitted
Dixon-Coles grid in model_core.py.

Ensemble (FIX-PLAN.md F6, starting weights — Loop-tunable, not fixed):
per-side lambda blend, Elo 45% / DC-model 55% (midpoints of the stated
40-50% / 50-60% ranges). The DC member IS the rolling-npxG member:
its rates are xG-first where xG exists, goals otherwise. Blending
lambdas keeps ONE score matrix (F9 coherence needs it). npxG itself
is NOT separable in the backfill corpus (raw HxG/AxG only, penalties
included) — the xG member is labelled raw-xG, never npxG; where xG is
absent the goals member carries the DC side.

FLAG — default OFF. The old (book-derived) path runs unless the flag
is on. The land-as-active vs infrastructure-flagged-off vs hold
decision belongs to Phase B /review, not to this module. Enable with
the environment variable GOAT_F6_INDEPENDENT_LAMBDA=1 (the repo's
existing env-flag pattern, cf. EARLY_CANDIDATES_ONLY) or by setting
F6_ENABLED = True in a staging harness. No other caller may enable it
silently: is_enabled() is the single gate, and the batch drivers call
it at the substitution point.

Inputs (all already held by the batch drivers — no new acquisition):
  fd_block  — the football-data packet block (teams[].season_rates
              with per-venue goals/xG rates, xg season rates, base
              rates with league means). Uncovered fixtures get no
              independent lambda (provenance says so, never a guess).
  prev_xg   — the preview xG pair (FootyStats/Football Charts via
              F12) where present; the live xG-first source.
  elo       — the beyondelo enrichment dict where present
              ({"home": {"elo": ...}, "away": {"elo": ...}}).
  league_mean — the league mean total goals (already in build_model).

Fitted tables live in files/data/f6_tables.json (rho per division +
pooled fallback, Elo->goal-difference map, starting blend weights,
provenance). This module loads them lazily and fails closed: a missing
or malformed table means the flag reads as OFF (the old path runs),
never a guessed rho.
"""

import json
import math
import os

import model_core as _mc
import tier1_ratings as _t1

__all__ = [
    "F6_ENABLED",
    "is_enabled",
    "rho_for",
    "load_tables",
    "lambdas_for_fixture",
    "model_probabilities",
    "W_ELO_DEFAULT",
    "W_DC_DEFAULT",
]

#: Default: OFF. The old path runs unless the flag is on.
F6_ENABLED = False
#: Env override (repo pattern: EARLY_CANDIDATES_ONLY).
F6_ENV_VAR = "GOAT_F6_INDEPENDENT_LAMBDA"

#: Starting blend weights (midpoints of the F6 ranges — Loop-tunable).
W_ELO_DEFAULT = 0.45
W_DC_DEFAULT = 0.55

#: Pooled rho fallback when no fitted rho exists for the division.
#: The fitted pooled value from the F6 backtest MLE (see f6_tables.json
#: provenance); kept here only as a last-resort constant if the table
#: cannot be read at all — the table is the source of truth.
RHO_POOLED_FALLBACK = -0.042

_TABLES = None
_TABLES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "data", "f6_tables.json")


def load_tables(path=None):
    """Load (and cache) files/data/f6_tables.json.

    Returns the table dict, or None when the file is missing or
    malformed — callers treat None as "flag reads OFF" (fail closed).
    The path argument exists for tests; production always uses the
    bundled path.
    """
    global _TABLES
    if _TABLES is not None and path is None:
        return _TABLES
    target = path or _TABLES_PATH
    try:
        with open(target) as fh:
            table = json.load(fh)
        if not isinstance(table, dict):
            return None
        if "rho_per_division" not in table or "rho_pooled" not in table:
            return None
    except (OSError, ValueError):
        return None
    if path is None:
        _TABLES = table
    return table


def is_enabled():
    """The single gate. True only when the module flag is on or the
    env var is "1" AND the fitted table loads. A missing table reads
    as OFF — the old path runs, never a guessed rho."""
    if not (F6_ENABLED or os.environ.get(F6_ENV_VAR) == "1"):
        return False
    return load_tables() is not None


def rho_for(division):
    """Fitted Dixon-Coles rho for a division, pooled fallback otherwise.

    Returns (rho, source) with source in {"fitted", "pooled"}.
    Never the hand-set -0.1. When no table loads, the pooled fallback
    constant is returned with source "pooled-fallback" — the batch
    path never reaches this (is_enabled() is False then), but the
    function itself never raises on a missing table.
    """
    table = load_tables()
    if table is None:
        return RHO_POOLED_FALLBACK, "pooled-fallback"
    per_div = table.get("rho_per_division") or {}
    if division and division in per_div:
        return float(per_div[division]), "fitted"
    return float(table.get("rho_pooled", RHO_POOLED_FALLBACK)), "pooled"


def _num(value):
    """Float or None (never a guessed number)."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _dc_lambdas_from_fd(fd_block, enrichment, league_mean):
    """DC-member lambdas from the fd block via the tested
    tier1_ratings construction (team_components: xG-first, goals
    fallback, shrinkage toward 1.0, n<3 quarantine) + the
    rate_fixture lambda formula (attack x defence x league_mean/2
    +/- HOME_TERM). Returns (lh, la, source, xg_available,
    quarantined, provenance) or None when the block has no usable
    rates for either side."""
    if not isinstance(fd_block, dict) or not fd_block.get("covered"):
        return None
    comps = _t1.team_components({"football_data": fd_block},
                                enrichment, league_mean, None)
    home = comps.get(("home", "home"))
    away = comps.get(("away", "away"))
    if home is None or away is None:
        return None
    if home["attack_source"] == "league_mean" \
            and away["attack_source"] == "league_mean" \
            and home["defence_source"] == "league_mean" \
            and away["defence_source"] == "league_mean":
        return None
    base = float(league_mean) / 2.0
    lh = (home["attack"] * away["defence"] * base + _t1.HOME_TERM)
    la = (away["attack"] * home["defence"] * base - _t1.HOME_TERM)
    lh = max(0.05, lh)
    la = max(0.05, la)
    xg_available = (home["attack_source"] == "xg"
                    and away["attack_source"] == "xg")
    source = "fd_rates_xg" if xg_available else "fd_rates_goals"
    prov = []
    for side in (home, away):
        prov.extend(side.get("fallbacks") or [])
    return (lh, la, source, xg_available,
            bool(home["quarantined"] or away["quarantined"]), prov)


def lambdas_for_fixture(fd_block, prev_xg=None, elo=None,
                        league_mean=None, division=None, enrichment=None):
    """The independent lambda ensemble for one fixture.

    Inputs: fd_block (football-data packet block or None), prev_xg
    ((home_xg, away_xg) preview pair or None), elo (beyondelo dict or
    None), league_mean (float total goals, required), division (str,
    for the rho lookup — the caller passes the fd division where
    known, else None for the pooled rho), enrichment (the enrichment
    entry, for the tier1 defence fallback only).
    Output: dict {lambda_home, lambda_away, rho, rho_source,
    dc_source, elo_weight_used, elo_available, xg_available,
    npxg_available (always False in this corpus — penalties are not
    separable; recorded, not hidden), provenance[]}.
    Raises ValueError when league_mean is missing/invalid — the caller
    must not substitute a guessed league mean.
    """
    if league_mean is None or isinstance(league_mean, bool) \
            or not isinstance(league_mean, (int, float)) \
            or not math.isfinite(league_mean) or league_mean <= 0:
        raise ValueError("league_mean must be a positive number, got %r"
                         % (league_mean,))
    provenance = []
    # --- DC member: team rates from the fd block (xG-first) --------
    dc_lh = dc_la = None
    dc_source = None
    xg_available = False
    dc = _dc_lambdas_from_fd(fd_block, enrichment, league_mean)
    if dc is not None:
        dc_lh, dc_la, dc_source, xg_available, quarantined, fb = dc
        if quarantined:
            provenance.append("dc rates quarantined (n<3) — shrunk "
                              "to league mean 1.0")
        provenance.extend(fb)
    # --- Preview-xG override: the live xG-first source -------------
    # PREV_XG is a per-fixture preview pair; where present it replaces
    # the DC member's split (the same 0.6/0.4 blend the book path
    # applies to its split is NOT re-applied here — the independent
    # split is the preview pair itself, recorded as such).
    if prev_xg is not None:
        try:
            pxg_h, pxg_a = float(prev_xg[0]), float(prev_xg[1])
        except (TypeError, ValueError, IndexError):
            pxg_h = pxg_a = None
        if pxg_h is not None and pxg_h > 0 and pxg_a is not None \
                and pxg_a > 0:
            dc_lh, dc_la = max(0.05, pxg_h), max(0.05, pxg_a)
            dc_source = "preview_xg"
            xg_available = True
            provenance.append("dc split from preview xG (F12 feed)")
    if dc_lh is None:
        # No fd coverage and no preview xG: no independent lambda.
        # The caller keeps the book-derived lambdas; this is a
        # recorded abstention, never a league-mean invention.
        return {"lambda_home": None, "lambda_away": None,
                "rho": None, "rho_source": None, "dc_source": None,
                "elo_weight_used": 0.0, "elo_available": False,
                "xg_available": False, "npxg_available": False,
                "abstained": True,
                "provenance": provenance + [
                    "no fd coverage and no preview xG — independent "
                    "lambda abstains; book-derived lambdas stand"]}
    # --- Elo member: Elo diff -> expected GD -> lambdas ------------
    elo_lh = elo_la = None
    elo_available = False
    if isinstance(elo, dict):
        try:
            e_home = elo.get("home") or {}
            e_away = elo.get("away") or {}
            r_home = e_home.get("elo")
            r_away = e_away.get("elo")
            if r_home is not None and r_away is not None:
                table = load_tables()
                gd_map = (table or {}).get("elo_goal_diff_map") or {}
                a = float(gd_map.get("a", 0.0))
                b = float(gd_map.get("b", 0.0))
                gd = a + b * (float(r_home) - float(r_away))
                total = float(league_mean)
                elo_lh = max(0.05, (total + gd) / 2.0)
                elo_la = max(0.05, (total - gd) / 2.0)
                elo_available = True
        except (TypeError, ValueError):
            elo_available = False
    # --- Blend (per-side, in lambda space) -------------------------
    if elo_available:
        w_elo = W_ELO_DEFAULT
        lam_h = W_DC_DEFAULT * dc_lh + w_elo * elo_lh
        lam_a = W_DC_DEFAULT * dc_la + w_elo * elo_la
    else:
        w_elo = 0.0
        lam_h, lam_a = dc_lh, dc_la
        provenance.append("no Elo for this fixture — DC member carries "
                          "100% (graceful degradation)")
    rho, rho_source = rho_for(division)
    return {"lambda_home": round(lam_h, 4), "lambda_away": round(lam_a, 4),
            "rho": rho, "rho_source": rho_source,
            "dc_source": dc_source, "elo_weight_used": w_elo,
            "elo_available": elo_available,
            "xg_available": xg_available,
            "npxg_available": False,
            "abstained": False,
            "provenance": provenance + [
                "blend Elo %.2f / DC %.2f (starting weights, "
                "Loop-tunable)" % (w_elo, 1.0 - w_elo if elo_available
                                   else 1.0)]}


def model_probabilities(lambda_home, lambda_away, rho):
    """The fitted Dixon-Coles grid for a lambda pair: model_core
    .match_probabilities (1X2, Over 1.5/2.5, BTTS). Under stays
    internal-only per rule 17 (the returned dict carries
    p_under_2_5_internal with its flag — never a selection)."""
    return _mc.match_probabilities(lambda_home, lambda_away, rho=rho)
