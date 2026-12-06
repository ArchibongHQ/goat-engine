#!/usr/bin/env python3
"""lineup_shrinkage.py — D20 line-ups negative (Phase 1, Q11).

Peters & Pacheco 2022 (arXiv:2210.06327), EPL 2020–22: line-ups plus
historical player data do NOT improve score prediction. The correct
response is to SHRINK lineup-based lambda adjustments hard toward
zero until G.O.A.T.'s own scored data shows they help (P1 gate) —
not to delete team news, and not to keep full-strength adjustments
on the assumption that team news moves lambda materially.

The one positive finding is specific and testable: goalkeeper stats
matter MORE than attackers' stats for predicting goals scored. So
the keeper-quality feature survives — as goals conceded vs expected
per keeper, sample-shrunk — while every other lineup adjustment is
kept at 10% of its nominal size.

What NOT to adopt (probe Q11): the paper's 42% backtest return (two
EPL seasons, an emulation, no closing-line benchmark — a backtest
profit without a market benchmark is not an edge); and "line-ups
don't improve predictions" is EPL 2020–22, not a universal law — the
shrinkage is a prior to be revisited at the gate on our own scored
data, not a permanent ban.

Status in the current scoring path (verified 3 Dec 2026 by grep over
the live files): NO lineup-based lambda adjustment exists anywhere
in the scoring path today — team news enters only via the News score
component (0..100) and rationale text in the batch drivers. There is
therefore nothing live to shrink yet; this module is the guard that
any future lineup adjustment MUST pass through, plus the keeper
feature, and PATCHES.md wires it at the one place a lineup
adjustment would enter (batch-driver team-news handling /
story_selector.stats_lambdas). A lineup adjustment that bypasses
shrink_lineup_adjustment() is a bug, pinned by test.

Stdlib only. No I/O, no odds.
"""

# Interim prior (Q11): keep 10% of any lineup-based lambda adjustment.
# Fitted at the 30-day gate on G.O.A.T.'s own scored data (D23).
LINEUP_KEEP_FRACTION = 0.10

# Keeper feature: per-match goals prevented above expected, shrunk by
# sample size (10-match prior, as in model_core shrinkage), scaled
# into lambda units and capped. A keeper preventing 0.2 goals/match
# above expected cuts the OPPONENT's lambda by 0.10 — material but
# bounded; the cap (±0.15 goals) stops one hot keeper run from
# dominating a fixture.
KEEPER_PRIOR_N = 10
KEEPER_SCALE = 0.5
KEEPER_MAX_SHIFT = 0.15
KEEPER_MIN_MATCHES = 5


def shrink_lineup_adjustment(raw_lambda_shift,
                             keep=LINEUP_KEEP_FRACTION):
    """Shrink one lineup-based lambda shift (goals) toward zero.

    A nominal +0.30 goals from a lineup change becomes +0.03. The
    input is a signed lambda shift in goals; the output keeps the
    sign and 10% of the magnitude. Raises ValueError on non-numeric
    input.
    """
    try:
        shift = float(raw_lambda_shift)
    except (TypeError, ValueError):
        raise ValueError("shrink_lineup_adjustment: raw_lambda_shift must "
                         "be a number, got %r" % (raw_lambda_shift,))
    return shift * float(keep)


def shrink_lineup_adjustments(adjustments, keep=LINEUP_KEEP_FRACTION):
    """Shrink a dict of named lineup adjustments {name: lambda_shift}.
    Returns {name: shrunk_shift} plus "lineup_shrinkage_applied": True
    and the keep fraction, for the rationale. Empty input -> empty
    adjustments (no adjustment invented)."""
    if not isinstance(adjustments, dict):
        raise ValueError("shrink_lineup_adjustments: adjustments must be "
                         "a dict, got %r" % (adjustments,))
    out = {name: shrink_lineup_adjustment(shift, keep=keep)
           for name, shift in adjustments.items()}
    out["_lineup_shrinkage"] = {"keep_fraction": float(keep),
                                "rule": "D20/Q11: line-ups do not improve "
                                        "score prediction — shrunk toward "
                                        "zero until our own scored data "
                                        "shows they help"}
    return out


def keeper_lambda_shift(goals_conceded, xg_faced, matches,
                        prior_n=KEEPER_PRIOR_N, scale=KEEPER_SCALE,
                        cap=KEEPER_MAX_SHIFT):
    """Lambda shift for the OPPONENT from one keeper's quality.

    goals_conceded / xg_faced: the keeper's totals over `matches`
    matches (goals conceded vs expected goals faced — PSxG-style;
    xG faced is the fallback when PSxG is unavailable, recorded in
    the note). prevented_per_match = (xg_faced - conceded) / matches,
    shrunk by n / (n + prior_n); shift = -scale * prevented, clipped
    to ±cap. Positive prevented (keeper saves above expected) gives a
    NEGATIVE shift on the opponent's lambda.
    Returns None when keeper data is absent (any input None) or
    matches < KEEPER_MIN_MATCHES — no keeper adjustment is invented,
    and the fixture proceeds without one. Raises ValueError on
    negative inputs.
    """
    if goals_conceded is None or xg_faced is None or matches is None:
        return None
    try:
        conceded = float(goals_conceded)
        faced = float(xg_faced)
        n = float(matches)
    except (TypeError, ValueError):
        raise ValueError("keeper_lambda_shift: goals_conceded/xg_faced/"
                         "matches must be numbers, got %r / %r / %r"
                         % (goals_conceded, xg_faced, matches))
    if conceded < 0 or faced < 0 or n < 0:
        raise ValueError("keeper_lambda_shift: inputs must be >= 0, got "
                         "%r / %r / %r" % (conceded, faced, n))
    if n < KEEPER_MIN_MATCHES:
        return None
    prevented_pg = (faced - conceded) / n
    shrunk = prevented_pg * (n / (n + float(prior_n)))
    shift = -float(scale) * shrunk
    return max(-float(cap), min(float(cap), shift))


def apply_lineup_news(lambda_home, lambda_away,
                      lineup_shift_home=0.0, lineup_shift_away=0.0,
                      keeper_shift_home=None, keeper_shift_away=None):
    """Apply D20-disciplined team news to (lambda_home, lambda_away).

    lineup_shift_*: nominal lineup-based lambda shifts in goals —
    shrunk to 10% here, never applied raw. keeper_shift_*: the
    OPPONENT-facing keeper shifts from keeper_lambda_shift() (already
    sample-shrunk; NOT further shrunk — the keeper is the one usable
    lineup feature). keeper_shift_home is the HOME keeper's effect on
    the AWAY lambda; keeper_shift_away is the AWAY keeper's effect on
    the HOME lambda. None keeper shifts apply 0.0.
    Returns (lambda_home, lambda_away, report) with lambdas floored
    at 0.05 (as in model_core) and a report dict for the rationale.
    """
    lh = float(lambda_home) + shrink_lineup_adjustment(lineup_shift_home)
    la = float(lambda_away) + shrink_lineup_adjustment(lineup_shift_away)
    if keeper_shift_away is not None:
        lh += float(keeper_shift_away)
    if keeper_shift_home is not None:
        la += float(keeper_shift_home)
    lh = max(0.05, lh)
    la = max(0.05, la)
    report = {
        "lineup_shift_home_applied": round(
            shrink_lineup_adjustment(lineup_shift_home), 4),
        "lineup_shift_away_applied": round(
            shrink_lineup_adjustment(lineup_shift_away), 4),
        "keeper_shift_home_on_away_lambda": keeper_shift_home,
        "keeper_shift_away_on_home_lambda": keeper_shift_away,
        "rule": "D20/Q11",
    }
    return lh, la, report
