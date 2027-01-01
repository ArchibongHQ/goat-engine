"""Tier 1 ratings prototype — B3 (team attack/defence ratings) + B4
(combined-xG gate). STAGING ONLY. Not wired into the live pipeline.

Approved plan: ~/workspace/scratch/tier1-3odds-improvement-2026-12-04/plan/PLAN.md
(§2.2b, §2.3 steps 1-5, P2/P5/P6/P7, §4 B3+B4) as amended by §9
(AMENDMENT.md): the independent lambda, the disagreement flag, the xG
principle and the home term are built here as a GENERAL fixture-rating
library — Tier 1 is the first consumer (§9.4, §9.5, §9.9, §9.10), not
the only one. B7 (compiler) calls rate_fixture() per fixture; B8
(scoring) reads c_hat / p_model / p_market off its output.

Method (papers, see REPORT.md for citations):
- Dixon & Coles (1997): lambda_h = attack_home x defence_away x league
  mean; lambda_a = attack_away x defence_home x league mean; rho
  correction to the four lowest scorelines; time decay.
- Constantinou & Fenton (2013) pi-ratings: separate home/away attack
  and defence, margin-aware, time-decayed. The rating DESIGN is copied;
  the football-data pi_ratings block in the event packet is a
  goal-difference rating, not attack/defence components, so it is NOT
  used as an input here (recorded in REPORT.md).
- Baio & Blangiardo (2010): shrinkage toward the league mean for
  thin-data teams. Shrinkage form is the pipeline's own
  goat_pricing.halves_rate_shrunk pseudo-count (k=6, quarantine below
  n=3) — reused, not re-implemented.
- Mead et al. (2023) / Wheatcroft (2020): xG / shots-based ratings beat
  goals-based ones. xG is preferred wherever it exists.
- Peeters & van Ours (2020): home advantage ~0.45 goals of goal
  difference, declining over time. Plan P7 starting value: +0.2 home /
  -0.2 away (see the double-counting note in rate_fixture()).
- Gneiting & Raftery (2007) / Niculescu-Mizil & Caruana (2005):
  calibration via the interim band map; no fitted map on small data.

Single-definition reuse (never re-implemented here):
- goat_scoring.band_gap / band_label — the SS15 interim band map.
- goat_scoring.margin_removed_implied — margin removal.
- goat_pricing.halves_rate_shrunk — shrinkage form.
- model_core.dixon_coles_tau — the rho correction.
- slip_builder._OVER25_RE / _OVER15_RE — the totals-reason patterns
  (copied verbatim, cited; the builder owns them).

Never invent a value: a missing input degrades down the fallback ladder
and the degradation is recorded on the output. Missing xG is a fallback,
never a guess.
"""

import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import goat_scoring as gs       # band_gap, band_label, margin_removed_implied
import goat_pricing as gp       # halves_rate_shrunk (shrinkage form)
import model_core as mc         # dixon_coles_tau (rho correction)
from xg_provenance import BACKFILL_XG_LABEL

# ---------------------------------------------------------------- constants
# Plan values. "STARTING VALUE" = unvalidated, labelled, to be fitted on
# scored data (plan §3). Everything else traces to a cited source.
HOME_TERM = 0.2            # P7 starting value (+0.2 home / -0.2 away)
RHO = -0.042               # F6 (8 Dec 2026): FITTED pooled rho — conditional
                           # MLE on 241,559 backfill matches (adamgbor +
                           # football-data, 38 divisions; LL +139.83 vs
                           # rho=0). Replaces the hand-set -0.1. Per-division
                           # values live in files/data/f6_tables.json
                           # (range -0.117..+0.034); the batch drivers use
                           # rho_for(division) there. (rho < 0 inflates 0-0/1-1
                           # in model_core's sign convention; raises
                           # P(Over 1.5) ~+1-1.5pts)
DISAGREE_PTS = 10.0        # STARTING VALUE (plan §2.3 step 4)
SHRINK_K = 6               # pipeline convention (goat_pricing, k=6)
SHAPE_UNDERDOG_MIN = 0.50  # STARTING VALUE (P5)
SHAPE_FAV_MIN = 2.00       # STARTING VALUE (P5)
XG_STRONG = 3.0            # STARTING VALUE (P2 — no paper gives this band)
XG_ACCEPT = 2.5            # STARTING VALUE (P2)
LEAGUE_MEAN_DEFAULT = 2.60  # the live default (on-file §b)
GLOBAL_PRIOR = 0.746       # web §1: 74.6% overall Over 1.5, 75,595 matches
RATING_FLOOR = 0.25        # sanity guard, not a fitted parameter
RATING_CEIL = 3.0          # sanity guard, not a fitted parameter
# Enrichment goals-conceded carries no matches count; the gismo note says
# "median 2 matches across slate". Assumed n=3 (the quarantine boundary:
# the value counts but the prior dominates 2:1). STARTING VALUE.
ENRICHMENT_ASSUMED_N = 3

_OVER25_RE = re.compile(r"Over 2\.5 @([\d.]+) P ([\d.]+)% imp ([\d.]+)%")
_OVER15_RE = re.compile(r"Over 1\.5 @([\d.]+) P ([\d.]+)% imp ([\d.]+)%")


# ---------------------------------------------------------------- helpers
def _f(x):
    """float(x) or None — never raise on a bad value, never invent one."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _gv(d, *keys):
    """get nested value from an enrichment dict-of-{value,source,...}."""
    cur = d
    for k in keys:
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    if isinstance(cur, dict) and "value" in cur:
        return cur["value"]
    return cur


def parse_over_line(reason, which):
    """(odds, model_p, implied_p) for one Over line in a totals reason,
    or None when unpriced. Patterns verbatim from slip_builder.py
    L1090-1091; the reason text is the only per-line record the
    analysis stage emits."""
    pat = _OVER25_RE if which == "2.5" else _OVER15_RE
    m = pat.search(reason or "")
    if not m:
        return None
    return (float(m.group(1)), float(m.group(2)), float(m.group(3)))


def ft_over_under(event, line):
    """(over_odds, under_odds) for the live FT Over/Under line, or None.

    Strict lookup: market id "18", name "Over/Under", outcome
    "Over {line}" — same rule as slip_builder.ft_over_1_5_odds, but
    returning the pair so the margin-removed implied probability can
    be computed over the two outcomes of the line."""
    for m in ((event.get("odds") or {}).get("markets") or []):
        if m.get("id") == "18" and m.get("name") == "Over/Under":
            outs = m.get("outcomes") or {}
            if ("Over %s" % line) in outs and ("Under %s" % line) in outs:
                return (float(outs["Over %s" % line]),
                        float(outs["Under %s" % line]))
    return None


def shrink_rating(raw, n, k=SHRINK_K):
    """Shrink a rating toward the league mean (1.0) by pseudo-count.

    Reuses goat_pricing.halves_rate_shrunk(raw, n, 1.0, k): below n=3
    the observed value is quarantined outright and 1.0 is returned
    (the pipeline's min-n discipline). Returns (rating, quarantined).
    """
    rating, quarantined = gp.halves_rate_shrunk(raw, n, 1.0, k=k)
    return max(RATING_FLOOR, min(RATING_CEIL, rating)), quarantined


def p_over15_plain(lam_h, lam_a):
    """Plain independent-Poisson P(Over 1.5)."""
    lam = lam_h + lam_a
    return 1.0 - math.exp(-lam) * (1.0 + lam)


def p_over15_dc(lam_h, lam_a, rho=RHO):
    """Dixon-Coles rho-corrected P(Over 1.5).

    P(<=1 goal) = tau(0,0)*P(0,0) + tau(1,0)*P(1,0) + tau(0,1)*P(0,1)
    with tau from model_core.dixon_coles_tau (rho < 0 inflates 0-0/1-1
    and deflates 1-0/0-1, which raises P(Over 1.5) ~+1-1.5pts at
    typical rates — papers report §1). Falls back to plain Poisson
    if any tau <= 0 (rho too extreme for these lambdas).
    """
    try:
        t00 = mc.dixon_coles_tau(0, 0, lam_h, lam_a, rho)
        t10 = mc.dixon_coles_tau(1, 0, lam_h, lam_a, rho)
        t01 = mc.dixon_coles_tau(0, 1, lam_h, lam_a, rho)
    except ValueError:
        return p_over15_plain(lam_h, lam_a)
    e = math.exp(-(lam_h + lam_a))
    p_le1 = e * (t00 + t10 * lam_h + t01 * lam_a)
    return max(0.0, min(1.0, 1.0 - p_le1))


# ---------------------------------------------------------------- league prior
def league_lookup(league_name, division, league_table):
    """(league_mean_total, over15_prior, status, division_key).

    league_table is the B2 staging table (league_base_rates.json):
    divisions keyed by code with multi_season_over15_pct /
    goals_per_game / status, plus board_leagues keyed by board name.
    Fallbacks, in order: division code -> board league name ->
    global prior 74.6% + default mean 2.60, status no_rate_strict_tier.

    FIX 4 Dec 2026 (lookup bug, B7 REPORT.md §4.4): board_leagues is
    a LIST of row dicts (94 rows, each with a "league" key), not a
    dict keyed by name — `league_name in board` never matched, so the
    board-name fallback NEVER fired and fixtures without a division
    code got the global prior even when the B2 table had a sourced
    rate for their league name. The fallback now scans the list
    (matching row["league"]), mirroring _tier1_competition_excluded
    in the B7 compiler; the dict form is still handled defensively.
    """
    divisions = (league_table or {}).get("divisions", {})
    board = (league_table or {}).get("board_leagues", {})
    entry = None
    key = None
    if division and division in divisions:
        entry, key = divisions[division], division
    elif league_name:
        if isinstance(board, dict):
            entry = board.get(league_name)
            key = league_name if entry is not None else None
        elif isinstance(board, list):
            for row in board:
                if isinstance(row, dict) and row.get("league") == league_name:
                    entry, key = row, league_name
                    break
    if entry is None:
        return LEAGUE_MEAN_DEFAULT, GLOBAL_PRIOR, "no_rate_strict_tier", None
    mean = _f(entry.get("goals_per_game")) or LEAGUE_MEAN_DEFAULT
    rate = _f(entry.get("multi_season_over15_pct"))
    status = entry.get("status") or "no_rate_strict_tier"
    if rate is None:
        rate = GLOBAL_PRIOR
    return mean, rate / 100.0 if rate > 1 else rate, status, key


# ---------------------------------------------------------------- team rates
def _fd_team_rates(fd_teams, side, venue):
    """football-data season_rates for one team at one venue, or None.

    fd_teams is event['football_data']['teams'][side] (or None).
    Returns dict with xg_for/against, goals_for/against (per-match
    averages) and matches at that venue — all None-able, never guessed.
    """
    if not isinstance(fd_teams, dict):
        return None
    sr = fd_teams.get("season_rates") or {}
    suf = "_home" if venue == "home" else "_away"
    n = _f(sr.get("matches" + suf))
    return {
        "xg_for": _f(sr.get("xg_for" + suf)),
        "xg_against": _f(sr.get("xg_against" + suf)),
        "goals_for": _f(sr.get("goals_for" + suf)),
        "goals_against": _f(sr.get("goals_against" + suf)),
        "matches": n,
        "source": "football-data teams",
    }


def _rate_component(xg_val, goals_val, n, league_avg_xg, league_mean_total):
    """One attack/defence rating (relative to league average 1.0).

    Priority (plan §9.9 xG principle): xG-based rating first, then
    goals-based, else 1.0 (league mean). Returns
    (rating, source, quarantined) with source in
    {xg, goals, league_mean}. n is the matches behind the value (None
    -> the value is used unshrunk only if it came with a count; an
    xG/goals value with no count is shrunk as n=3 — see
    ENRICHMENT_ASSUMED_N; recorded by the caller).
    """
    if xg_val is not None and league_avg_xg:
        raw = xg_val / league_avg_xg
        rating, q = shrink_rating(raw, n if n is not None else ENRICHMENT_ASSUMED_N)
        return rating, "xg", q
    if goals_val is not None and league_mean_total:
        raw = goals_val / (league_mean_total / 2.0)
        rating, q = shrink_rating(raw, n if n is not None else ENRICHMENT_ASSUMED_N)
        return rating, "goals", q
    return 1.0, "league_mean", False


def _recent_goals(event, side):
    """Validated recent-goals gap-fill row for one side, or None.

    This is the shape apply_stats_cache lands after the truth gate:
    stats.recentGoals[side] with scored_avg, conceded_avg and n.
    Values are untrusted input at this boundary, so only finite,
    plausible per-match rates with a real sample are returned.
    """
    stats = (event or {}).get("stats") or {}
    if not isinstance(stats, dict):
        return None
    recent = stats.get("recentGoals") or {}
    if not isinstance(recent, dict):
        return None
    row = recent.get(side) or {}
    if not isinstance(row, dict):
        return None
    raw = (row.get("scored_avg"), row.get("conceded_avg"), row.get("n"))
    if any(isinstance(value, bool)
           or not isinstance(value, (int, float)) for value in raw):
        return None
    scored, conceded, n = (_f(raw[0]), _f(raw[1]), _f(raw[2]))
    if scored is None or conceded is None or n is None:
        return None
    if not (0.0 <= scored <= 6.0 and 0.0 <= conceded <= 6.0
            and float(n).is_integer() and 3 <= int(n) <= 100):
        return None
    return {"scored_avg": scored, "conceded_avg": conceded,
            "n": int(n)}


def team_components(event, enrichment, league_mean_total, league_avg_xg):
    """Attack/defence ratings for both teams at their venues.

    Returns {(side, venue): {attack, attack_source, defence,
    defence_source, quarantined, n, fallbacks[]}} for
    (home, home) and (away, away). Fallback ladder per component:
    football-data xg -> football-data goals -> enrichment
    goals_scored (attack) / goals_conceded (defence) -> league
    mean 1.0. Every step down is recorded in fallbacks[].
    """
    enc = (enrichment or {}).get("enrichment", {}) if isinstance(enrichment, dict) else {}
    fd = event.get("football_data") or {}
    fd_teams = fd.get("teams") or {}
    out = {}
    for side, venue in (("home", "home"), ("away", "away")):
        fb = []
        tr = _fd_team_rates(fd_teams.get(side), side, venue)
        avg_xg = None
        if isinstance(fd.get("xg"), dict):
            avg_xg = _f(fd["xg"].get("league_avg_%s_xg" % venue))
        if avg_xg is None and league_avg_xg is not None:
            avg_xg = league_avg_xg.get(venue)
        n = tr["matches"] if tr else None
        attack, a_src, a_q = _rate_component(
            tr["xg_for"] if tr else None,
            tr["goals_for"] if tr else None,
            n, avg_xg, league_mean_total)
        defence, d_src, d_q = _rate_component(
            tr["xg_against"] if tr else None,
            tr["goals_against"] if tr else None,
            n, avg_xg, league_mean_total)
        # Backfill expected goals rate attack and defence before
        # enrichment goals and before football-data goals fallback.
        # Football-data measured xG above still wins. Sample
        # shrinkage by matches covered. A google_ai side keeps its
        # google_ai label here, never relabelled backfill or real.
        _ai = (event.get("xg") or {}).get(side) or {}
        _raw_src = str(_ai.get("src") or _ai.get("source")
                       or "").lower()
        _ai_src = _raw_src if _raw_src in (
            "google_ai", "football-data", "fd_xg_season") \
            else BACKFILL_XG_LABEL
        _ai_n = _f(_ai.get("n")) or ENRICHMENT_ASSUMED_N
        if a_src != "xg" and _f(_ai.get("xgf")) is not None \
                and league_mean_total:
            attack, a_q = shrink_rating(
                _f(_ai.get("xgf")) / (league_mean_total / 2.0), _ai_n)
            if _ai_src == "google_ai":
                attack = 1.0 + (attack - 1.0) * 0.5
            a_src = _ai_src
            fb.append("attack: " + _ai_src + " xgf %.2f over %s matches"
                      % (_f(_ai.get("xgf")), _ai.get("n")))
        if d_src != "xg" and _f(_ai.get("xga")) is not None \
                and league_mean_total:
            defence, d_q = shrink_rating(
                _f(_ai.get("xga")) / (league_mean_total / 2.0), _ai_n)
            if _ai_src == "google_ai":
                defence = 1.0 + (defence - 1.0) * 0.5
            d_src = _ai_src
            fb.append("defence: " + _ai_src + " xga %.2f over %s matches"
                      % (_f(_ai.get("xga")), _ai.get("n")))
        if n is None and _ai_src in (a_src, d_src):
            n = int(_ai_n)
        _recent = _recent_goals(event, side)
        if a_src == "league_mean":
            # Attack fallback, same shape as the defence fallback
            # below: enrichment goals_scored_per_match (season
            # overall, NOT venue-split), same assumed-sample
            # shrinkage. Without it attack sat at exactly 1.0 for
            # every fixture on football-data-empty days (24 Dec
            # 2026, all 56 rated fixtures) although enrichment
            # carried verified goals scored for 44 of 56.
            gf = _gv(enc, "attacking", side,
                     "goals_scored_per_match")
            if gf is not None and league_mean_total:
                raw = gf / (league_mean_total / 2.0)
                attack, a_q = shrink_rating(raw, ENRICHMENT_ASSUMED_N)
                a_src = "goals_scored_enrichment"
                fb.append("attack: fd missing for %s, enrichment "
                          "goals_scored_per_match (season, not "
                          "venue-split; assumed n=3)" % side)
            elif _recent and league_mean_total:
                attack, a_q = shrink_rating(
                    _recent["scored_avg"] / (league_mean_total / 2.0),
                    _recent["n"])
                a_src = "recent_goals_gapfill"
                fb.append("attack: recent goals %.2f over %d matches"
                          % (_recent["scored_avg"], _recent["n"]))
            else:
                fb.append("attack: no xg/goals/scored for %s, league mean 1.0" % side)
        if d_src == "league_mean":
            # Defence-only fallback: enrichment goals_conceded_per_match
            # (season overall, NOT venue-split — recorded as such).
            gc = _gv(enc, "defensive", side, "goals_conceded_per_match")
            if gc is not None and league_mean_total:
                raw = gc / (league_mean_total / 2.0)
                defence, d_q = shrink_rating(raw, ENRICHMENT_ASSUMED_N)
                d_src = "goals_conceded_enrichment"
                fb.append("defence: fd missing for %s — enrichment "
                          "goals_conceded_per_match (season, not "
                          "venue-split; assumed n=3)" % side)
            elif _recent and league_mean_total:
                defence, d_q = shrink_rating(
                    _recent["conceded_avg"]
                    / (league_mean_total / 2.0), _recent["n"])
                d_src = "recent_goals_gapfill"
                fb.append("defence: recent goals conceded %.2f over "
                          "%d matches"
                          % (_recent["conceded_avg"], _recent["n"]))
            else:
                fb.append("defence: no xg/goals/conceded for %s — league mean 1.0" % side)
        if n is None and _recent and "recent_goals_gapfill" in (
                a_src, d_src):
            n = _recent["n"]
        out[(side, venue)] = {
            "attack": attack, "attack_source": a_src,
            "defence": defence, "defence_source": d_src,
            "quarantined": bool(a_q or d_q), "n": n,
            "fallbacks": fb,
        }
    return out


# ---------------------------------------------------------------- combined xG
def expected_goals_split(event, enrichment):
    """Per-fixture expected-goals split with kind, source and reason.

    Oracle (hfpts_story_market.central, read-only reference) prints a
    home/away split from weighted goals models, falling back to venue
    splits: mu_home=(home gf/played + away ga/played)/2. GOAT plumbing
    mirrors that shape from data it already acquires, labelled by what
    it actually is, never as measured xG when it is goals data:
      1. football-data xg block -> kind "xg", source "fd_xg_season"
      1b. neutral backfilled event xg both teams -> kind "xg",
         source per side, google_ai sides named google_ai
      2. football-data goals_for -> kind "goals_estimate",
         source "fd_goals_season"
      3. enrichment attacking goals_scored + defensive
         goals_conceded, Oracle venue formula on season rates ->
         kind "goals_estimate", source "enrichment_goals_rates"
      4. enrichment goals_scored only -> kind "goals_estimate",
         source "enrichment_goals_scored"
      5. nothing -> kind "none", home/away/total None, plain reason.
    No value is invented: a missing side stays missing.
    """
    fd = event.get("football_data") or {}
    xg = fd.get("xg") or {}
    h_xg, a_xg = _f(xg.get("home_season_xg_for")), _f(xg.get("away_season_xg_for"))
    if h_xg is not None and a_xg is not None:
        return {"home": round(h_xg, 2), "away": round(a_xg, 2),
                "total": round(h_xg + a_xg, 2), "kind": "xg",
                "source": "fd_xg_season", "reason": None}
    # Accepted backfill expected-goals pair: structured football-data
    # xG above still wins. Per-side source labels travel with the
    # split, so a google_ai side is named google_ai, never upgraded
    # to backfill or measured real. Oracle central formula on rates.
    pair = event.get("xg") or {}
    ph, pa = pair.get("home") or {}, pair.get("away") or {}
    vals = [_f(ph.get("xgf")), _f(ph.get("xga")),
            _f(pa.get("xgf")), _f(pa.get("xga"))]
    if None not in vals and all(0.05 <= v <= 4.5 for v in vals):
        mu_h = (vals[0] + vals[3]) / 2.0
        mu_a = (vals[2] + vals[1]) / 2.0
        _sources = []
        for _block in (ph, pa):
            _src = str(_block.get("src") or _block.get("source")
                       or "").lower()
            _sources.append(
                _src if _src in ("google_ai", "football-data",
                                 "fd_xg_season")
                else BACKFILL_XG_LABEL)
        _proxy = "google_ai" in _sources
        return {"home": round(mu_h, 2), "away": round(mu_a, 2),
                "total": round(mu_h + mu_a, 2),
                "kind": "proxy" if _proxy else "xg",
                "weight": 0.5 if _proxy else 1.0,
                "source": "+".join(dict.fromkeys(_sources)),
                "reason": None,
                "sample_home": ph.get("n"), "sample_away": pa.get("n")}
    teams = fd.get("teams") or {}
    h = _fd_team_rates(teams.get("home"), "home", "home")
    a = _fd_team_rates(teams.get("away"), "away", "away")
    if h and a and h["goals_for"] is not None and a["goals_for"] is not None:
        return {"home": round(h["goals_for"], 2),
                "away": round(a["goals_for"], 2),
                "total": round(h["goals_for"] + a["goals_for"], 2),
                "kind": "goals_estimate", "source": "fd_goals_season",
                "reason": None}
    enc = (enrichment or {}).get("enrichment", {}) if isinstance(enrichment, dict) else {}
    h_gs = _f(_gv(enc, "attacking", "home", "goals_scored_per_match"))
    a_gs = _f(_gv(enc, "attacking", "away", "goals_scored_per_match"))
    h_gc = _f(_gv(enc, "defensive", "home", "goals_conceded_per_match"))
    a_gc = _f(_gv(enc, "defensive", "away", "goals_conceded_per_match"))
    if None not in (h_gs, a_gs, h_gc, a_gc):
        mu_h, mu_a = (h_gs + a_gc) / 2.0, (a_gs + h_gc) / 2.0
        return {"home": round(mu_h, 2), "away": round(mu_a, 2),
                "total": round(mu_h + mu_a, 2), "kind": "goals_estimate",
                "source": "enrichment_goals_rates", "reason": None}
    if h_gs is not None and a_gs is not None:
        return {"home": round(h_gs, 2), "away": round(a_gs, 2),
                "total": round(h_gs + a_gs, 2), "kind": "goals_estimate",
                "source": "enrichment_goals_scored", "reason": None}
    # Recent-results stats fill only after structured and enrichment
    # rates. It is a goals estimate, never dressed as measured
    # expected goals, and both samples travel with the split.
    recent_home = _recent_goals(event, "home")
    recent_away = _recent_goals(event, "away")
    if recent_home and recent_away:
        mu_h = (recent_home["scored_avg"]
                + recent_away["conceded_avg"]) / 2.0
        mu_a = (recent_away["scored_avg"]
                + recent_home["conceded_avg"]) / 2.0
        return {"home": round(mu_h, 2), "away": round(mu_a, 2),
                "total": round(mu_h + mu_a, 2),
                "kind": "goals_estimate",
                "source": "recent_goals_gapfill", "reason": None,
                "sample_home": recent_home["n"],
                "sample_away": recent_away["n"]}
    missing = [name for name, v in (("home goals scored", h_gs),
                                    ("away goals scored", a_gs))
               if v is None]
    if bool(recent_home) != bool(recent_away):
        _missing_side = "away" if recent_home else "home"
        return {"home": None, "away": None, "total": None,
                "kind": "none", "source": "none",
                "reason": (
                    "recent goals held for %s only; %s recent goals "
                    "not publicly available yet, split needs both teams"
                    % ("home" if recent_home else "away", _missing_side))}
    partial = [side for side in ("home", "away")
               if _f((pair.get(side) or {}).get("xgf")) is not None]
    if partial:
        other = "away" if partial == ["home"] else "home"
        return {"home": None, "away": None, "total": None,
                "kind": "none", "source": "none",
                "reason": ("expected goals held for %s only; %s "
                           "expected goals not publicly available "
                           "yet, split needs both teams"
                           % (partial[0], other))}
    return {"home": None, "away": None, "total": None, "kind": "none",
            "source": "none",
            "reason": ("no expected-goals split: football-data xg and "
                       "goals absent, enrichment missing "
                       + " and ".join(missing or ["goals rates"]))}


def combined_xg(event, enrichment, league_mean_total):
    """Combined expected goals (home xG-for + away xG-for) + band.

    Sources in order: (1) football-data xg block (season xG-for per
    team); (2) football-data teams goals_for (covered divisions);
    (3) league prior = league_mean_total. Returns
    (value, band, source) with band strong >= 3.0, acceptable
    2.5-2.99, reject < 2.5 (P2 — STARTING VALUES, no paper gives
    Over 1.5 rates by combined-xG band).

    DEVIATION RECORDED: the plan says "last 10+ matches". The packet
    carries season-to-date aggregates only (no per-match goal history
    to time-decay or window); the gate therefore uses season xG /
    season goals. Time-decay is a documented v2 gap (REPORT.md).
    """
    fd = event.get("football_data") or {}
    xg = fd.get("xg") or {}
    h_xg = _f(xg.get("home_season_xg_for"))
    a_xg = _f(xg.get("away_season_xg_for"))
    if h_xg is not None and a_xg is not None:
        val, src = h_xg + a_xg, "fd_xg_season"
    else:
        teams = fd.get("teams") or {}
        h = _fd_team_rates(teams.get("home"), "home", "home")
        a = _fd_team_rates(teams.get("away"), "away", "away")
        if h and a and h["goals_for"] is not None and a["goals_for"] is not None:
            val, src = h["goals_for"] + a["goals_for"], "fd_goals_season"
        else:
            split = expected_goals_split(event, enrichment)
            if split["kind"] != "none":
                val, src = split["total"], split["source"]
                if split["kind"] == "proxy" and league_mean_total:
                    val = league_mean_total + (
                        val - league_mean_total) * 0.5
            else:
                val, src = league_mean_total, "league_prior"
    band = "strong" if val >= XG_STRONG else ("acceptable" if val >= XG_ACCEPT else "reject")
    return val, band, src


# ---------------------------------------------------------------- main rating
def rate_fixture(event, verdict, enrichment, league_table):
    """Rate one fixture for Over 1.5 (and, by §9.4, for any totals use).

    Inputs: the event packet (events.json row), the verdict dict
    (verdicts.json row — only its totals reason is read), the
    enrichment entry (enrichment_v2.json row, or None), the B2 league
    table (league_base_rates.json dict, or None).

    Output: a dict with every number B7/B8 need, plus provenance.
    No value is invented: every fallback is recorded in fallbacks[].

    Lambda construction (Dixon-Coles):
        lam_h = attack_h x defence_a x (league_mean/2) + HOME_TERM
        lam_a = attack_a x defence_h x (league_mean/2) - HOME_TERM
    The home term (+0.2/-0.2, P7) is the mechanism by which home
    advantage enters — the league mean is deliberately UNSPLIT
    (league_mean/2 each side) so the term is not double-counted
    against a home/away-split league mean. lam_a floored at 0.05.
    The book-implied lambda (from the totals reason) is a cross-check
    only, never the primary lambda (§9.4).
    """
    eid = event.get("eventId")
    reason = ((verdict or {}).get("evaluated_families") or {}).get("totals") or {}
    reason = reason.get("reason") or ""
    over25 = parse_over_line(reason, "2.5")
    over15 = parse_over_line(reason, "1.5")
    lam_book = None
    m = re.search(r"lambda_total ([\d.]+) \(book-implied ([\d.]+)", reason)
    if m:
        lam_book = _f(m.group(2))

    division = (event.get("football_data") or {}).get("division")
    league_mean, league_prior, league_status, league_key = league_lookup(
        event.get("league"), division, league_table)
    if league_mean <= 0:
        league_mean = LEAGUE_MEAN_DEFAULT

    # League-average xG per venue (for xG-based ratings), if present.
    lg_xg = None
    xg_block = (event.get("football_data") or {}).get("xg") or {}
    h_avg = _f(xg_block.get("league_avg_home_xg"))
    a_avg = _f(xg_block.get("league_avg_away_xg"))
    if h_avg is not None and a_avg is not None:
        lg_xg = {"home": h_avg, "away": a_avg}

    comps = team_components(event, enrichment, league_mean, lg_xg)
    h = comps[("home", "home")]
    a = comps[("away", "away")]
    base = league_mean / 2.0
    lam_h = h["attack"] * a["defence"] * base + HOME_TERM
    lam_a = a["attack"] * h["defence"] * base - HOME_TERM
    lam_a = max(0.05, lam_a)
    lam_h = max(0.05, lam_h)

    p_plain = p_over15_plain(lam_h, lam_a)
    p_model = p_over15_dc(lam_h, lam_a)
    p_model_pct = round(p_model * 100.0, 1)

    # Market band (P1) + live market-implied P for Over 1.5.
    # The Over 2.5 price comes from the odds packet, same strict
    # ft_over_under lookup as Over 1.5. The totals reason text is
    # only a labelled fallback when the packet pair is missing:
    # that prose mentions the Over 2.5 line only when the story
    # happened to pick it, so reading the price from prose marked
    # 18 of 56 fixtures unpriced on 24 Dec 2026 and excluded three
    # lawful legs (packet 1.66, 1.75, 1.98) as above the 2.10 cap.
    # No packet price and no reason price is unpriced, recorded as
    # such, never as above cap. market_band is None when unpriced.
    live25 = ft_over_under(event, "2.5")
    if live25 is not None:
        over25_odds = live25[0]
        over25_odds_source = "odds_packet"
    elif over25 is not None:
        over25_odds = over25[0]
        over25_odds_source = "reason_text_fallback"
    else:
        over25_odds = None
        over25_odds_source = "unpriced"
    market_band = None
    if over25_odds is not None:
        market_band = ("A" if over25_odds < 1.50
                       else ("B" if over25_odds < 1.70 else "C"))
    live = ft_over_under(event, "1.5")
    p_market_pct = None
    ft_odds = None
    if live is not None:
        ft_odds = live[0]
        probs, _ = gs.margin_removed_implied([live[0], live[1]])
        p_market_pct = round(probs[0] * 100.0, 1)
    elif over15 is not None:
        # No live pair (e.g. stale inventory): fall back to the reason's
        # implied P, recorded as such — never guessed from one price.
        p_market_pct = over15[2]
    if p_market_pct is None and over15 is not None:
        p_market_pct = over15[2]

    # Disagreement flag (§2.3 step 4 / §9.5): market is the stronger
    # forecaster; a >10pt gap demotes the leg below all unflagged legs.
    disagree = None
    disagree_pts = None
    if p_market_pct is not None:
        disagree_pts = round(abs(p_model_pct - p_market_pct), 1)
        disagree = disagree_pts > DISAGREE_PTS

    # Calibration discount (§2.3 step 5 / P11): the band is picked by
    # the leg's margin-removed implied probability; the printed
    # confidence is c_hat, never the raw model P. Band map is the
    # single definition in goat_scoring (implied >= 80% falls to the
    # last band, -12pts, by that function's contract).
    c_hat = None
    band_gap = None
    band_label = None
    if p_market_pct is not None:
        band_gap = gs.band_gap(p_market_pct)
        band_label = gs.band_label(p_market_pct)
        c_hat = round(max(1.0, min(99.0, p_model_pct - band_gap)), 1)

    # Mismatch shape test (P5): underdog lambda >= 0.50 OR favourite
    # lambda >= 2.00. Favourite = the side with the larger lambda.
    underdog_lam = round(min(lam_h, lam_a), 2)
    fav_lam = round(max(lam_h, lam_a), 2)
    shape_pass = (underdog_lam >= SHAPE_UNDERDOG_MIN
                  or fav_lam >= SHAPE_FAV_MIN)

    # Combined-xG gate (B4).
    cxg_val, cxg_band, cxg_src = combined_xg(event, enrichment, league_mean)

    fallbacks = []
    for side in (h, a):
        fallbacks.extend(side["fallbacks"])
    if cxg_src == "league_prior":
        fallbacks.append("combined-xg: no team xg/goals — league prior %.2f" % league_mean)
    if live is None:
        fallbacks.append("market: no live Over 1.5 pair — reason implied P used")
    if over25_odds_source == "reason_text_fallback":
        fallbacks.append("market: no Over 2.5 pair in odds packet "
                         "reason text price %.2f used, labelled "
                         "fallback" % over25_odds)
    elif over25_odds_source == "unpriced":
        fallbacks.append("market: Over 2.5 unpriced in odds packet "
                         "and reason text, recorded unpriced, "
                         "not above cap")
    if lam_book is not None:
        fallbacks.append("cross-check: lam_book %.2f vs independent lam %.2f"
                         % (lam_book, lam_h + lam_a))

    return {
        "eventId": eid,
        "home": event.get("home"), "away": event.get("away"),
        "league": event.get("league"),
        "country": event.get("category_name") or event.get("country"),
        "division": division, "league_key": league_key,
        "league_mean_total": round(league_mean, 2),
        "league_over15_prior": round(league_prior, 3),
        "league_status": league_status,
        "lam_h": round(lam_h, 2), "lam_a": round(lam_a, 2),
        "lam_total": round(lam_h + lam_a, 2),
        "lam_book": lam_book,
        "attack_home": round(h["attack"], 2),
        "attack_home_source": h["attack_source"],
        "defence_home": round(h["defence"], 2),
        "defence_home_source": h["defence_source"],
        "attack_away": round(a["attack"], 2),
        "attack_away_source": a["attack_source"],
        "defence_away": round(a["defence"], 2),
        "defence_away_source": a["defence_source"],
        "quarantined": bool(h["quarantined"] or a["quarantined"]),
        "team_n_home": h["n"], "team_n_away": a["n"],
        "combined_xg": round(cxg_val, 2),
        "xg_band": cxg_band, "xg_source": cxg_src,
        "expected_goals_split": expected_goals_split(event, enrichment),
        "p_model_plain_pct": round(p_plain * 100.0, 1),
        "p_model_pct": p_model_pct,
        "p_market_pct": p_market_pct,
        "ft_over15_odds": ft_odds,
        "over25_odds": over25_odds,
        "over25_odds_source": over25_odds_source,
        "market_band": market_band,
        "disagree": disagree, "disagree_pts": disagree_pts,
        "band_label": band_label, "band_gap": band_gap,
        "c_hat": c_hat,
        "underdog_lam": underdog_lam, "fav_lam": fav_lam,
        "shape_pass": shape_pass,
        "fallbacks": fallbacks,
    }


# ---------------------------------------------------------------- ranking
_XG_BAND_RANK = {"strong": 0, "acceptable": 1, "reject": 2}
_MARKET_BAND_RANK = {"A": 0, "B": 1, "C": 2}


def rank_pool(ratings):
    """Sort rated legs by the plan's order (§2.3 step 6): unflagged
    first, then c_hat descending; tie-breaks combined-xG band, market
    band tier, earliest kickoff. Legs without a c_hat sort last.
    Input: list of rate_fixture() dicts (each may carry kickoff_wat).
    """
    def key(r):
        return (
            1 if r.get("disagree") else 0,
            -(r.get("c_hat") if r.get("c_hat") is not None else -1),
            _XG_BAND_RANK.get(r.get("xg_band"), 9),
            _MARKET_BAND_RANK.get(r.get("market_band"), 9),
            str(r.get("kickoff_wat") or ""),
        )
    return sorted(ratings, key=key)


def joint_hit_rate(legs):
    """(joint, market_joint, break_even) for booked legs (§2.5 / §9.1).

    legs: list of dicts with c_hat (percent), p_market_pct (percent)
    and odds. Joint = prod(c_hat); market_joint = prod(margin-removed
    implied P); break_even = 1 / combined odds. Legs from different
    matches are treated as independent (Karlis & Ntzoufras 2003).
    """
    joint = 1.0
    market_joint = 1.0
    prod = 1.0
    for leg in legs:
        joint *= (leg["c_hat"] / 100.0)
        if leg.get("p_market_pct") is not None:
            market_joint *= (leg["p_market_pct"] / 100.0)
        prod *= float(leg["odds"])
    return (round(joint, 4),
            round(market_joint, 4) if legs and all(
                l.get("p_market_pct") is not None for l in legs) else None,
            round(1.0 / prod, 4) if prod > 0 else None)
