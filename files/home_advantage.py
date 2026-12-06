#!/usr/bin/env python3
"""home_advantage.py — D24 home advantage split by crowd regime +
referee-bias flag (Phase 1, Q17).

Qi et al. 2025 (arXiv:2506.11399, DYNAMO): time-varying, team-specific
home-field advantage influenced by referee bias, differing
significantly with and without crowd support; learned structures
improve goal prediction. What G.O.A.T. adopts NOW is the REGIME
SPLIT, not the DYNAMO machinery (DYNAMO needs high-resolution event
data and a causal-discovery implementation — later, if ever).

The split: home advantage in goals is estimated on recent
crowd-present data only, not on a pooled history that includes the
behind-closed-doors period. Supporting (non-arXiv) evidence: Cross &
Uhrig 2023 find HFA (home minus away expected goals) fell by MORE
than 50% without fans across the top four European leagues, and the
home-win probability fell 5.4 points.

What is NOT adopted: team-specific HFA. Heuer & Rubner
(arXiv:0803.0614, 40+ years of Bundesliga) show that beyond the
general home advantage there is "no statistically relevant indication
of a team-specific home fitness" — apparent team-specific HFA is
noise, and DYNAMO's "team-specific" finding on two EPL seasons is
likely the same noise. This module REFUSES team-specific inputs:
home_advantage_for_fixture() raises ValueError on any team argument,
pinned by test.

Referee-bias flag: referee assignment is already in the enrichment,
so a referee-bias flag (this referee's historical home-team
card/penalty tilt vs the league baseline) is recorded. For 1X2 it is
a FLAG ONLY — the methods research rates referees second-order for
the result ("for the result — almost never" decisive) and a
totals/cards feature instead. The lambda adjustment is therefore 0.0
for 1X2 by design; the flag is carried for cards/totals markets and
for the verifier. Any future non-zero referee lambda adjustment
needs a gate fit on our own scored data (D23), not a hand-set value.

Honest limit on the lambda application: the venue-split rates the
engine uses today are estimated on the CURRENT season only (2026–27,
crowd-present throughout), so the regime differential against those
rates is zero — there is nothing to correct, and applying the
no-crowd HFA to current-season rates would double-count. The regime
split therefore bites on (a) historical windows spanning 2020–21
(backtest / D9 fit features) and (b) the recorded packet fields the
verifier cross-checks. home_advantage_for_fixture() returns the
regime HFA and the differential vs the crowd baseline; the PATCHES.md
wiring applies the differential ONLY when the rates' estimation
window is known to include behind-closed-doors matches, and applies
0.0 otherwise. The function never silently adjusts a lambda.

Stdlib only. No I/O, no odds.
"""

from datetime import date, datetime

# Crowd regimes.
CROWD = "crowd"
NO_CROWD = "no_crowd"
PARTIAL = "partial"
REGIMES = (CROWD, PARTIAL, NO_CROWD)

# Home advantage in goals (home lambda add-on), interim priors.
# Crowd baseline 0.25 goals; no-crowd ~half (Cross & Uhrig: HFA fell
# >50% without fans); partial midway. Per-league re-estimation at the
# 30-day gate (D23); a caller may pass a league-level crowd HFA, never
# a team-level one.
HFA_GOALS = {CROWD: 0.25, PARTIAL: 0.18, NO_CROWD: 0.12}

# Behind-closed-doors window for the top European leagues (approx.):
# March 2020 to June 2021. League-specific dates differ (e.g. some
# leagues resumed with partial crowds earlier); callers with exact
# league dates should pass bcd_periods. Never inferred from a team.
BCD_START = date(2020, 3, 1)
BCD_END = date(2021, 6, 30)

# Referee-bias flag thresholds (interim priors): minimum matches
# behind a referee's history, and the tilt vs league baseline that
# raises the flag. Penalty tilt in penalties/match, card tilt in
# yellows/match (home minus away, vs league baseline).
REFEREE_MIN_MATCHES = 30
REFEREE_PENALTY_TILT = 0.05
REFEREE_CARD_TILT = 0.30


def crowd_regime_for_date(when, bcd_periods=None):
    """Crowd regime for a match date.

    when: date/datetime/ISO string. bcd_periods: optional list of
    (start, end) date pairs (league-specific behind-closed-doors
    windows) overriding the default Mar 2020–Jun 2021 window. Dates
    inside a BCD window -> "no_crowd"; anything else -> "crowd".
    "partial" is never inferred from a date — it must be recorded
    explicitly by the caller (a date alone cannot say a stadium was
    half-full). Returns the regime string.
    """
    if isinstance(when, str):
        when = datetime.fromisoformat(when).date()
    elif isinstance(when, datetime):
        when = when.date()
    if not isinstance(when, date):
        raise ValueError("crowd_regime_for_date: when must be a date, "
                         "datetime or ISO string, got %r" % (when,))
    periods = bcd_periods if bcd_periods is not None else [(BCD_START, BCD_END)]
    for start, end in periods:
        if start <= when <= end:
            return NO_CROWD
    return CROWD


def home_advantage_goals(crowd_regime, league_hfa_crowd=None):
    """Home advantage in goals for a crowd regime.

    league_hfa_crowd: optional LEAGUE-level crowd HFA in goals (a
    re-estimated league value replaces the 0.25 default; the regime
    ratios are then applied to it: partial 0.72x, no-crowd 0.48x —
    the same ratios as the defaults). Team-level values are refused
    by home_advantage_for_fixture(); this function takes no team
    argument at all.
    """
    if crowd_regime not in REGIMES:
        raise ValueError("home_advantage_goals: unknown regime %r (want "
                         "one of %s)" % (crowd_regime, REGIMES))
    base = HFA_GOALS[CROWD] if league_hfa_crowd is None else float(league_hfa_crowd)
    if base <= 0:
        raise ValueError("home_advantage_goals: league_hfa_crowd must be "
                         "> 0, got %r" % (league_hfa_crowd,))
    ratio = HFA_GOALS[crowd_regime] / HFA_GOALS[CROWD]
    return round(base * ratio, 4)


def home_advantage_for_fixture(crowd_regime, league=None,
                               league_hfa_crowd=None, **kwargs):
    """Full D24 home-advantage record for one fixture.

    Accepts league (name, for the record only) and regime. Raises
    ValueError on ANY team-specific argument (team, home_team,
    away_team, team_hfa, ...) — there is no team-specific HFA, and
    a caller passing one is a bug, not a feature.
    Returns {"regime", "league", "hfa_goals", "hfa_vs_crowd_goals",
    "lambda_adjustment_goals", "note"}. hfa_vs_crowd_goals is the
    differential vs the crowd baseline (0.0 for crowd fixtures);
    lambda_adjustment_goals is the differential — the amount a
    lambda built on pooled mixed-regime history would be corrected
    by — and the PATCHES.md wiring applies it ONLY when the rates'
    window is known to include BCD matches (0.0 otherwise).
    """
    banned = {"team", "home_team", "away_team", "team_hfa",
              "home_hfa", "away_hfa", "team_specific_hfa"}
    clash = banned & set(kwargs)
    if clash:
        raise ValueError("home_advantage_for_fixture: team-specific HFA "
                         "is refused (Heuer & Rubner 0803.0614 — "
                         "apparent team-specific HFA is noise); got %s"
                         % (sorted(clash),))
    if kwargs:
        raise ValueError("home_advantage_for_fixture: unexpected "
                         "arguments %s" % (sorted(kwargs),))
    hfa = home_advantage_goals(crowd_regime, league_hfa_crowd)
    crowd_hfa = home_advantage_goals(CROWD, league_hfa_crowd)
    return {
        "regime": crowd_regime,
        "league": league,
        "hfa_goals": hfa,
        "hfa_vs_crowd_goals": round(hfa - crowd_hfa, 4),
        "lambda_adjustment_goals": round(hfa - crowd_hfa, 4),
        "note": ("D24/Q17: HFA split by crowd regime (Cross & Uhrig "
                 "2023: >50% fall without fans). No team-specific HFA. "
                 "Apply lambda_adjustment_goals ONLY when the rates' "
                 "estimation window includes behind-closed-doors "
                 "matches; current-season rates are crowd-present "
                 "throughout, so the adjustment is 0.0 for them."),
    }


def referee_bias_flag(referee_history, league_baseline=None):
    """Referee-bias flag from per-referee history (Q17).

    referee_history: dict {"matches": n, "home_penalty_rate": ...,
    "away_penalty_rate": ..., "home_yellow_rate": ...,
    "away_yellow_rate": ...} (rates per match). league_baseline:
    same keys (league-average rates); omitted baselines default to
    0.0 tilt, i.e. the flag is judged on the raw home-minus-away
    tilt — recorded as such in the note.
    Returns {"flag": bool, "tilt": {"penalties": ..., "cards": ...},
    "matches": n, "lambda_adjustment_goals": 0.0, "note": ...}.
    Returns {"flag": False, ...} (never None, never a crash) when
    history is absent or matches < REFEREE_MIN_MATCHES — a flag on
    a small sample would be noise. The 1X2 lambda adjustment is
    0.0 by design (flag only; referee is second-order for the
    result, a totals/cards feature instead).
    """
    out = {"flag": False,
           "tilt": {"penalties": None, "cards": None},
           "matches": 0, "lambda_adjustment_goals": 0.0,
           "note": ("D24/Q17 referee-bias flag: 1X2 lambda adjustment "
                    "is 0.0 by design (referee second-order for the "
                    "result); the flag is carried for cards/totals.")}
    if not isinstance(referee_history, dict):
        out["note"] += " No referee history supplied."
        return out
    n = referee_history.get("matches") or referee_history.get("n") or 0
    try:
        n = int(n)
    except (TypeError, ValueError):
        return out
    out["matches"] = n
    if n < REFEREE_MIN_MATCHES:
        out["note"] += " %d matches < %d minimum — no flag." % (
            n, REFEREE_MIN_MATCHES)
        return out
    base = league_baseline or {}
    def _rate(hist, key):
        try:
            return float(hist.get(key)) if hist.get(key) is not None else None
        except (TypeError, ValueError):
            return None
    pen_tilt = None
    hp, ap = _rate(referee_history, "home_penalty_rate"), _rate(referee_history, "away_penalty_rate")
    if hp is not None and ap is not None:
        base_pen = (_rate(base, "home_penalty_rate") or 0.0) - (_rate(base, "away_penalty_rate") or 0.0)
        pen_tilt = (hp - ap) - base_pen
    card_tilt = None
    hy, ay = _rate(referee_history, "home_yellow_rate"), _rate(referee_history, "away_yellow_rate")
    if hy is not None and ay is not None:
        base_card = (_rate(base, "home_yellow_rate") or 0.0) - (_rate(base, "away_yellow_rate") or 0.0)
        card_tilt = (hy - ay) - base_card
    out["tilt"] = {"penalties": pen_tilt, "cards": card_tilt}
    flagged = ((pen_tilt is not None and pen_tilt >= REFEREE_PENALTY_TILT)
               or (card_tilt is not None and card_tilt >= REFEREE_CARD_TILT))
    out["flag"] = bool(flagged)
    if flagged:
        out["note"] += (" Flagged: home tilt penalties %s, cards %s "
                        "(thresholds %.2f / %.2f over %d matches)."
                        % (pen_tilt, card_tilt, REFEREE_PENALTY_TILT,
                           REFEREE_CARD_TILT, n))
    return out
