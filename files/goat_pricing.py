"""GOAT Neural Engine - deterministic pricing core (builder NE7).

Standalone module: standard library only, no live-pipeline imports, so the
merge/validator and the engine self-check can both import it by name.

Built for the 3 Dec 2026 run from the 2 Dec board adjudication
(~/workspace/daily-runs/2026-12-02/adjudication/adjudication_report.md).
It fixes, deterministically:

  * defect 1  - AH Away +2.0 derivation: Skellam from the goal lambdas
                (skellam_prob / ah_cover_prob). The Dec 2 batch agents
                overstated three AH Away +2.0 picks by 27-32pts.
  * defect 4* - halves lambdas: min-n + shrinkage to the season prior,
                quarantine below n=3 (halves_rate_shrunk).
                (* halves is defect 5 in the report's systematic list and
                item 4 in its "What must change" list; the build task
                numbers it (4).)
  * defect 13 - AH +1.5 edge field: raw_prob - implied_prob. No function
                is needed for this (plain subtraction); the correction and
                the three batch-5 golden cases are proven in
                test_goat_pricing.py and documented in NOTES.md.
  * defect 14 - DC score totals: the batch-3 agent double-counted Edge
                (the EV-based edge component AND a probability-edge term
                0.3 x 5 x max(0, raw-implied) both entered the total). The
                correction is the single weighted sum of the listed
                breakdown; proven in test_goat_pricing.py, NOTES.md.
  * defect 15 - negative-EV labelling helper (negative_ev_label).

Conventions (read before calling)
-------------------------------
* All probabilities are fractions in [0, 1], NOT percents. The board
  stores percents (raw_prob 89.9 means 0.899); multiply by 100 at the
  boundary. The two EV functions are the exception: they return EV in
  percentage POINTS, because the board's raw_edge field is in points
  (e.g. -2.1 means -2.1pts, matching rule 25 as machine-asserted by
  validate_board.py).
* ``p_win`` is ALWAYS the selected side's win probability: home-win for
  a Home DNB / DC 1X, away-win for an Away DNB / DC X2. ``p_draw`` is
  P(draw). This matches validate_board.py's R25 checks and the recorded
  Dec 2 verdicts (verified against the board in the tests).
* ``margin_removed_implied(odds, overround)`` returns the fair implied
  probability as a fraction: (1 / odds) / overround. It is the single-leg
  form of the early pass's de-vig (the early pass normalises the whole
  1X2 book; for one leg the divisor is that market's overround).
* ``ah_cover_prob`` push convention (mandated by the build task): a
  whole-line push is counted at 0.5 inside ``p_cover``; the full push
  probability is returned separately as ``p_push``. The OUTRIGHT cover
  probability (the number the adjudication quotes, push = refund, not a
  win) is therefore ``p_cover - 0.5 * p_push``. Do not compare ``p_cover``
  directly with the adjudication's ~61/65/51% figures; compare the
  outright cover. See NOTES.md and the golden tests.
* ``line`` in ``ah_cover_prob`` is the goals added to the chosen side
  (positive = head-start). Quarter lines split the stake evenly over the
  two adjacent half/whole lines (grading.py convention).
"""

import math
import os

__all__ = [
    "poisson_over",
    "poisson_under",
    # Slice C P2 (D4): NB corners pricing hooks (new functions only;
    # no existing function is modified).
    "nb_pmf",
    "nb_over",
    "nb_under",
    "skellam_prob",
    "ah_cover_prob",
    "halves_rate_shrunk",
    "dnb_ev",
    "dc_ev",
    "margin_removed_implied",
    "negative_ev_label",
    "push_aware_ev_pts",
    "value_edge_pts",
    "is_uniform_implied_placeholder",
    "dc_margin_removed_implied",
    "repair_verdict_pricing",
    # D2 (Phase 1, 3 Dec 2026): live power de-vig, OO-EPC shadow trial,
    # daily margin measurement. See the D2 section at the end of the file.
    "LIVE_DEVIG_METHOD",
    "SHADOW_DEVIG_METHOD",
    "LEGACY_DEVIG_METHOD",
    "power_devig",
    "power_devig_1x2",
    "devig_live",
    "oo_epc_shadow",
    "measure_margins",
    "devig_trial_record",
]


# ------------------------------------------------------------------ helpers

def _check_lambda(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("%s must be a number, got %r" % (name, value))
    if not math.isfinite(value) or value < 0:
        raise ValueError("%s must be finite and >= 0, got %r" % (name, value))
    return float(value)


def _check_prob(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("%s must be a number, got %r" % (name, value))
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError("%s must be in [0, 1], got %r" % (name, value))
    return float(value)


def _poisson_pmf_list(lam):
    """Poisson pmf values [P(X=0), ..., P(X=K)] with K grown until the
    remaining tail is below 1e-13. Iterative recurrence, no factorial
    overflow for large lam."""
    if lam == 0.0:
        return [1.0]
    pmf = [math.exp(-lam)]
    k = 0
    # Grow until the last term is negligible and the mass is complete.
    while True:
        k += 1
        pmf.append(pmf[-1] * lam / k)
        if k > lam + 40 and pmf[-1] < 1e-15:
            break
        if k > 500:  # pragma: no cover - unreachable for sane lambdas
            break
    return pmf


# ------------------------------------------------------------------ Poisson

def poisson_over(lam, line):
    """P(X > line) for X ~ Poisson(lam).

    ``line`` is normally a half line (0.5, 1.5, 2.5, ...): Over 2.5 is
    P(X >= 3). For an integer line the push mass P(X == line) is
    excluded (it is neither over nor under); use ah-style handling if
    a push value is needed.
    """
    lam = _check_lambda(lam, "lam")
    if isinstance(line, bool) or not isinstance(line, (int, float)):
        raise ValueError("line must be a number, got %r" % (line,))
    if not math.isfinite(line):
        raise ValueError("line must be finite, got %r" % (line,))
    pmf = _poisson_pmf_list(lam)
    # P(X > line) = sum_{k > line} pmf[k]; k integer so k >= floor(line)+1.
    first = math.floor(line) + 1
    if first <= 0:
        return 1.0
    if first >= len(pmf):
        return 0.0
    return sum(pmf[first:])


def poisson_under(lam, line):
    """P(X < line) for X ~ Poisson(lam).

    Under 2.5 is P(X <= 2). For half lines poisson_over + poisson_under
    = 1. For an integer line the push mass P(X == line) is excluded.
    """
    lam = _check_lambda(lam, "lam")
    if isinstance(line, bool) or not isinstance(line, (int, float)):
        raise ValueError("line must be a number, got %r" % (line,))
    if not math.isfinite(line):
        raise ValueError("line must be finite, got %r" % (line,))
    pmf = _poisson_pmf_list(lam)
    # P(X < line) = sum_{k < line} pmf[k]; k integer so k <= ceil(line)-1.
    last = math.ceil(line) - 1
    if last < 0:
        return 0.0
    if last >= len(pmf):
        return 1.0
    return sum(pmf[:last + 1])


def nb_pmf(k, mu, var_ratio):
    """P(X = k) for X ~ NegativeBinomial(mean mu, var = mu * var_ratio).

    Gamma-mixed Poisson: size r = mu / (var_ratio - 1), computed by
    recurrence (no factorial overflow). var_ratio == 1 collapses to
    Poisson. This is the P2/Yip et al. 2021 corners law; the same maths
    lives in story_selector.nb_pmf -- this copy exists so the verifier
    can re-price a corners leg without importing the selector.
    """
    if isinstance(k, bool) or not isinstance(k, int):
        raise ValueError("k must be an int, got %r" % (k,))
    if k < 0:
        raise ValueError("k must be >= 0, got %r" % (k,))
    mu = _check_lambda(mu, "mu")
    if isinstance(var_ratio, bool) or not isinstance(var_ratio, (int, float)):
        raise ValueError("var_ratio must be a number, got %r" % (var_ratio,))
    if not math.isfinite(var_ratio) or var_ratio < 1.0:
        raise ValueError("var_ratio must be >= 1, got %r" % (var_ratio,))
    if mu == 0.0:
        return 1.0 if k == 0 else 0.0
    if var_ratio == 1.0:
        return _poisson_pmf_list(mu)[k] if k < len(_poisson_pmf_list(mu)) else 0.0
    r = mu / (var_ratio - 1.0)
    p0 = (r / (r + mu)) ** r
    if k == 0:
        return p0
    pk = p0
    for i in range(k):
        pk *= (i + r) / (i + 1) * mu / (r + mu)
    return pk


def nb_over(mu, var_ratio, line):
    """P(X > line) for X ~ NB(mu, var_ratio). Half lines only in
    practice (Over 9.5 etc.); an integer line excludes the push mass,
    like poisson_over."""
    mu = _check_lambda(mu, "mu")
    if isinstance(line, bool) or not isinstance(line, (int, float)):
        raise ValueError("line must be a number, got %r" % (line,))
    if not math.isfinite(line):
        raise ValueError("line must be finite, got %r" % (line,))
    first = math.floor(line) + 1
    if first <= 0:
        return 1.0
    # Sum the NB tail to k = 200 (corners totals above that are ~0).
    return sum(nb_pmf(k, mu, var_ratio) for k in range(first, 201))


def nb_under(mu, var_ratio, line):
    """P(X < line) for X ~ NB(mu, var_ratio)."""
    mu = _check_lambda(mu, "mu")
    if isinstance(line, bool) or not isinstance(line, (int, float)):
        raise ValueError("line must be a number, got %r" % (line,))
    if not math.isfinite(line):
        raise ValueError("line must be finite, got %r" % (line,))
    last = math.ceil(line) - 1
    if last < 0:
        return 0.0
    return sum(nb_pmf(k, mu, var_ratio) for k in range(0, last + 1))


# ------------------------------------------------------------------ Skellam

def skellam_prob(lam_h, lam_a, margin):
    """P(home goals - away goals > margin) for independent Poissons.

    D = H - A with H ~ Poisson(lam_h), A ~ Poisson(lam_a). The goal
    difference is Skellam-distributed; this sums the exact joint pmf
    over the (h, a) grid. ``margin`` may be any real: for integer D,
    P(D > 1.5) == P(D >= 2) == P(D > 1).
    """
    lam_h = _check_lambda(lam_h, "lam_h")
    lam_a = _check_lambda(lam_a, "lam_a")
    if isinstance(margin, bool) or not isinstance(margin, (int, float)):
        raise ValueError("margin must be a number, got %r" % (margin,))
    if not math.isfinite(margin):
        raise ValueError("margin must be finite, got %r" % (margin,))
    pmf_h = _poisson_pmf_list(lam_h)
    pmf_a = _poisson_pmf_list(lam_a)
    total = 0.0
    for h, ph in enumerate(pmf_h):
        for a, pa in enumerate(pmf_a):
            if h - a > margin:
                total += ph * pa
    return total


# ------------------------------------------------------- Asian handicap

def _ah_single_line(lam_h, lam_a, line, side):
    """(p_cover, p_push) for one whole or half line.

    M is the chosen side's goal margin (home: D = H - A; away: -D).
    Cover iff M + line > 0; push iff M + line == 0 (only possible on a
    whole line). Push is counted at 0.5 inside p_cover; p_push is the
    full push probability.
    """
    pmf_h = _poisson_pmf_list(lam_h)
    pmf_a = _poisson_pmf_list(lam_a)
    p_win = 0.0
    p_push = 0.0
    for h, ph in enumerate(pmf_h):
        for a, pa in enumerate(pmf_a):
            d = h - a
            m = d if side == "home" else -d
            if m + line > 0:
                p_win += ph * pa
            elif m + line == 0:
                p_push += ph * pa
    return p_win + 0.5 * p_push, p_push


def ah_cover_prob(lam_h, lam_a, line, side):
    """(p_cover, p_push) for an Asian handicap line.

    ``line`` is the goals added to the chosen side (positive = head-start,
    e.g. Away +2.0 is line=2.0, side="away"). ``side`` is "home" or
    "away" ("h"/"a" accepted, case-insensitive).

    * Half lines (x.5): no push is possible; p_push = 0.0 and p_cover is
      the outright cover probability.
    * Whole lines (x.0): a push (exact-margin result) refunds the stake.
      p_push is the full push probability and p_cover counts the push at
      0.5, so the outright cover probability is p_cover - 0.5 * p_push.
    * Quarter lines (x.25 / x.75): the stake splits evenly over the two
      adjacent lines (x.0/x.5 or x.5/(x+1).0, grading.py convention);
      p_cover and p_push are the stake-weighted averages of the legs.

    The Dec 2 adjudication quotes outright cover (push excluded): e.g.
    Antalyaspor Away +2.0, lam 2.05/0.96: p_cover = 0.709, p_push = 0.191,
    outright = 0.709 - 0.5*0.191 = 0.613 (~61%).
    """
    lam_h = _check_lambda(lam_h, "lam_h")
    lam_a = _check_lambda(lam_a, "lam_a")
    if isinstance(line, bool) or not isinstance(line, (int, float)):
        raise ValueError("line must be a number, got %r" % (line,))
    if not math.isfinite(line):
        raise ValueError("line must be finite, got %r" % (line,))
    if not isinstance(side, str):
        raise ValueError("side must be 'home' or 'away', got %r" % (side,))
    s = side.strip().lower()
    if s in ("home", "h"):
        s = "home"
    elif s in ("away", "a"):
        s = "away"
    else:
        raise ValueError("side must be 'home' or 'away', got %r" % (side,))

    frac = abs(line) % 1.0
    if abs(frac - 0.5) < 1e-9 or abs(frac) < 1e-9:
        return _ah_single_line(lam_h, lam_a, line, s)
    if abs(frac - 0.25) < 1e-9 or abs(frac - 0.75) < 1e-9:
        # Quarter line: split over the two adjacent lines. The split is
        # symmetric in |line|: e.g. +1.25 -> +1.0/+1.5, +1.75 -> +1.5/+2.0;
        # sign is preserved by working from the signed line.
        base = math.floor(line) if line >= 0 else math.ceil(line)
        if abs(frac - 0.25) < 1e-9:
            # x.25: legs are x.0 and x.5 (towards +inf from the whole line)
            if line >= 0:
                leg1, leg2 = float(base), base + 0.5
            else:
                leg1, leg2 = float(base), base - 0.5
        else:
            # x.75: legs are x.5 and (x+1).0
            if line >= 0:
                leg1, leg2 = base + 0.5, float(base + 1)
            else:
                leg1, leg2 = base - 0.5, float(base - 1)
        c1, p1 = _ah_single_line(lam_h, lam_a, leg1, s)
        c2, p2 = _ah_single_line(lam_h, lam_a, leg2, s)
        return (c1 + c2) / 2.0, (p1 + p2) / 2.0
    raise ValueError("line must be a whole, half or quarter line, got %r" % (line,))


# The AH blended-basis invariant (F-225): P(home win) + P(away not-lose)
# must equal 100% per fixture. No Poisson grid at the match total can
# reproduce every blended triple exactly (the draw probability absorbs
# the residual), so the gate below is on the worst marginal deviation,
# not on zero — 2 pts, grounded on a 504-case realistic-blend sweep
# (worst 2.51 pts at an extreme 0.6/2.0 split; 6/504 over 2 pts).
AH_BLEND_TOLERANCE = 0.02


def _poisson_1x2(lam_h, lam_a):
    """(P(home win), P(draw), P(away win)) for independent Poissons,
    over the full pmf tails. Same grid the batch builders' local
    p_1x2 computes over 0..12 (tail mass beyond 12 goals is <1e-5 for
    any sane lambda, so the two agree to far below the AH tolerance)."""
    pmf_h = _poisson_pmf_list(lam_h)
    pmf_a = _poisson_pmf_list(lam_a)
    ph = pd = pa = 0.0
    for h, p_h in enumerate(pmf_h):
        for a, p_a in enumerate(pmf_a):
            p = p_h * p_a
            if h > a:
                ph += p
            elif h == a:
                pd += p
            else:
                pa += p
    return ph, pd, pa


def resolve_blended_lambdas(ph, pd, pa, lam_tot):
    """Re-solve the Poisson split (lh, la) whose 1X2 best matches the
    blended (ph, pd, pa) at fixed total lam_tot (F-225).

    The 1X2 family is priced off the blended 1X2 (Poisson + book) while
    Asian Handicap was priced off the pure, unblended Poisson grid — so
    one fixture could claim P(home win) 53.6% and P(away not-lose)
    62.7% at once (Al Sadd, 7 Dec: claimed raw edge +94.5, true edge
    about -13). AH must be priced off the same blended basis: invert
    the blended triple back to lambdas at the same total, then price
    the margin distribution from those lambdas.

    Search: home share sh in [0.05, 0.95], 200 steps, minimising
    |ph_grid - ph| + |pa_grid - pa| — the same grid-search inversion
    the batch builders already use for the thin-halves book calibration.
    Returns (lh, la, dev) where dev = |ph_grid - ph| is the invariant
    deviation |P(home win) + P(away not-lose) - 1| on the re-solved
    grid (P(away not-lose) = 1 - ph_grid there). Callers gate AH
    pricing on dev <= AH_BLEND_TOLERANCE and skip the family (never
    silently price it off the pure grid) when the grid cannot
    reproduce the blend.
    """
    ph = _check_prob(ph, "ph")
    pd = _check_prob(pd, "pd")
    pa = _check_prob(pa, "pa")
    lam_tot = _check_lambda(lam_tot, "lam_tot")
    if lam_tot <= 0:
        raise ValueError("lam_tot must be > 0, got %r" % (lam_tot,))
    if abs(ph + pd + pa - 1.0) > 0.01:
        raise ValueError("blended 1X2 must sum to 1.0, got %.4f" % (ph + pd + pa))
    best = None
    for i in range(201):
        sh = 0.05 + 0.90 * i / 200.0
        lh, la = lam_tot * sh, lam_tot * (1.0 - sh)
        g = _poisson_1x2(lh, la)
        err = abs(g[0] - ph) + abs(g[2] - pa)
        if best is None or err < best[0]:
            best = (err, lh, la, g)
    _err, lh, la, g = best
    # dev is the INVARIANT deviation |P(home win) + P(away not-lose) - 1|
    # on the re-solved grid: P(away not-lose) = 1 - ph_grid there, so it
    # is exactly |ph_grid - ph|. (The away-win deviation |pa_grid - pa|
    # is not part of the invariant — the draw probability absorbs the
    # residual when no grid reproduces all three blended numbers — so
    # it is not gated here.)
    dev = abs(g[0] - ph)
    return lh, la, dev


# ------------------------------------------------------------------ halves

def halves_rate_shrunk(observed_rate, n, season_rate, k=6):
    """Shrink a half-level rate to its season prior.

    Returns (shrunk_rate, quarantined). Shrinkage is the standard
    pseudo-count form: (n * observed + k * season) / (n + k), default
    k=6. The min-n discipline matches cards/shots/fouls (min-n = 5):
    a raw half rate is NEVER used at face value -- it is always shrunk
    toward the season prior, and below n=3 it is quarantined outright:
    the season rate is returned with quarantined=True, i.e. the
    observed freak rate (Frankfurt 1H for 5.0 on n=2, Ouchy 1H for 4.0
    on n=1) contributes nothing. n in [3, 5) is shrunk, not quarantined
    (the k=6 prior already dominates: at n=3 the prior has 2/3 weight).
    """
    if isinstance(observed_rate, bool) or not isinstance(observed_rate, (int, float)):
        raise ValueError("observed_rate must be a number, got %r" % (observed_rate,))
    if isinstance(season_rate, bool) or not isinstance(season_rate, (int, float)):
        raise ValueError("season_rate must be a number, got %r" % (season_rate,))
    if isinstance(n, bool) or not isinstance(n, (int, float)):
        raise ValueError("n must be a number, got %r" % (n,))
    if isinstance(k, bool) or not isinstance(k, (int, float)):
        raise ValueError("k must be a number, got %r" % (k,))
    if not (math.isfinite(observed_rate) and math.isfinite(season_rate)):
        raise ValueError("rates must be finite")
    if observed_rate < 0 or season_rate < 0:
        raise ValueError("rates must be >= 0")
    if n < 0 or k <= 0:
        raise ValueError("need n >= 0 and k > 0, got n=%r k=%r" % (n, k))
    if n < 3:
        return float(season_rate), True
    return (n * observed_rate + k * season_rate) / (n + k), False


# ------------------------------------------------------------------ Both Halves measured rate (D-18)
# D-18 (10 Dec 2026): the Both Halves Under 1.5 "No" probability must
# come from counted half-time scores, never from a Poisson total.
# "No" wins when at least one half has 2+ total goals. The rate is the
# plain mean of the two teams' empirical rates — the share of each
# team's past matches in which at least one half had 2+ total goals.
# Sources, in order:
#   1. football-data measured per-team rates (fd_measured = the
#      packet's "measured_both_halves" block: home_team/away_team
#      dicts with "under_1_5_no_pct" — a 0-1 RATE despite the name,
#      verified on the 10 Dec 2026 packet — and "matches") — season
#      half-time scores, large n.
#   2. goal-timing halves last-10 counts (goal_timing_halves side
#      blocks with "two_plus_goal_half_matches" and "matches") — both
#      sides need matches >= min_n (default 5: the H2H/Bradford floor
#      already used across this codebase; a proportion from 3 matches
#      swings 33 points per match).
# Returns (rate, n_home, n_away, source) with rate a 0-1 probability
# and source "football-data" or "goal-timing halves (last 10)"; or
# None when neither source yields a rate for BOTH teams. Never invents
# a rate: a missing rate means the market is unavailable, not priced
# from the total.

BH_MEASURED_MIN_N = 5


def measured_both_halves_no_rate(goal_timing_halves, fd_measured=None,
                                 min_n=BH_MEASURED_MIN_N):
    # 1. football-data season rates. NOTE: the field is named
    # "under_1_5_no_pct" but the packet stores a 0-1 RATE, not a
    # 0-100 percentage (football_data_loader.compute_team_both_halves
    # returns 1.0 - hits/n; verified on the 10 Dec 2026 packet:
    # 0.7647, not 76.47). Do NOT divide by 100.
    if isinstance(fd_measured, dict):
        rates, ns = [], []
        for side in ("home_team", "away_team"):
            d = fd_measured.get(side)
            if not isinstance(d, dict):
                break
            pct = d.get("under_1_5_no_pct")
            n = d.get("matches")
            if (isinstance(pct, bool) or not isinstance(pct, (int, float))
                    or not 0 <= pct <= 1):
                break
            if (isinstance(n, bool) or not isinstance(n, (int, float))
                    or n < min_n or n <= 0):
                break
            rates.append(pct)
            ns.append(int(n))
        else:
            if len(rates) == 2:
                return (sum(rates) / 2.0, ns[0], ns[1], "football-data")
    # 2. goal-timing halves last-10 counts
    if isinstance(goal_timing_halves, dict):
        rates, ns = [], []
        for side in ("home", "away"):
            d = goal_timing_halves.get(side)
            if not isinstance(d, dict):
                break
            k = d.get("two_plus_goal_half_matches")
            n = d.get("matches")
            if isinstance(k, bool) or not isinstance(k, (int, float)):
                break
            if (isinstance(n, bool) or not isinstance(n, (int, float))
                    or n < min_n or n <= 0 or k < 0 or k > n):
                break
            rates.append(k / n)
            ns.append(int(n))
        else:
            if len(rates) == 2:
                return (sum(rates) / 2.0, ns[0], ns[1],
                        "goal-timing halves (last 10)")
    return None


# ------------------------------------------------------------------ rule 25

def dnb_ev(p_win, p_draw, odds):
    """Draw-no-bet EV in percentage points (rule 25).

    p_win is the selected side's win probability, p_draw is P(draw).
    A draw refunds the stake, so EV = p_win * odds + p_draw * 1 - 1.
    Equivalently p_win * (odds - fair) with fair = (1 - p_draw) / p_win
    -- the form validate_board.py machine-asserts. Returns points, e.g.
    -1.8 means the recorded raw_edge is -1.8.
    """
    p_win = _check_prob(p_win, "p_win")
    p_draw = _check_prob(p_draw, "p_draw")
    if isinstance(odds, bool) or not isinstance(odds, (int, float)):
        raise ValueError("odds must be a number, got %r" % (odds,))
    if not math.isfinite(odds) or odds <= 1.0:
        raise ValueError("odds must be > 1.0, got %r" % (odds,))
    if p_win <= 0:
        raise ValueError("p_win must be > 0 for DNB (need a win probability)")
    if p_win + p_draw > 1.0:
        raise ValueError("p_win + p_draw must be <= 1, got %r" % (p_win + p_draw,))
    return push_aware_ev_pts(p_win, p_draw, odds)


def dc_ev(p_win, p_draw, odds, leg):
    """Double Chance EV in percentage points (rule 25).

    p_win is the selected side's win probability (home for 1X, away for
    X2), p_draw is P(draw). Cover probability by leg:
      "1X": p_win + p_draw          (home or draw)
      "12": 1 - p_draw              (home or away)
      "X2": p_win + p_draw          (draw or away; p_win = away-win prob)
    EV = p_cover * odds - 1, in points. This matches validate_board.py's
    R25 DC check (fair = 1 / p_cover, EV = p_cover * (odds - fair)).
    """
    p_win = _check_prob(p_win, "p_win")
    p_draw = _check_prob(p_draw, "p_draw")
    if isinstance(odds, bool) or not isinstance(odds, (int, float)):
        raise ValueError("odds must be a number, got %r" % (odds,))
    if not math.isfinite(odds) or odds <= 1.0:
        raise ValueError("odds must be > 1.0, got %r" % (odds,))
    if p_win <= 0:
        raise ValueError("p_win must be > 0 for DC (need a win probability)")
    if p_win + p_draw > 1.0:
        raise ValueError("p_win + p_draw must be <= 1, got %r" % (p_win + p_draw,))
    if not isinstance(leg, str):
        raise ValueError('leg must be one of "1X", "12", "X2", got %r' % (leg,))
    leg = leg.strip().upper()
    if leg in ("1X", "X2"):
        p_cover = p_win + p_draw
    elif leg == "12":
        p_cover = 1.0 - p_draw
    else:
        raise ValueError('leg must be one of "1X", "12", "X2", got %r' % (leg,))
    if not 0.0 < p_cover < 1.0:
        raise ValueError("DC cover probability %r is not in (0, 1) -- "
                         "the selection is being treated as certain" % (p_cover,))
    return push_aware_ev_pts(p_cover, 0.0, odds)


# ------------------------------------------------------- margin removal

def margin_removed_implied(odds, overround):
    """Fair implied probability (fraction) for one leg.

    LEGACY / INTERIM (D2, 3 Dec 2026): proportional de-vig, kept for
    back-compat with existing callers. The LIVE de-vig is now the power
    method (``power_devig`` / ``devig_live`` below) — proportional
    understates favourites under favourite–longshot bias (calibration
    research report §2c; NE30 §1.1/§2). Do not use this for any NEW fair
    price; use ``devig_live``. Retained, not removed: existing boards
    and validators quote it, and the OO-EPC shadow trial needs it as
    the legacy comparison arm.

    fair = (1 / odds) / overround, the single-leg form of the early
    pass's de-vig (model_core.margin_remove_1x2 normalises the whole
    1X2 book; overround there is sum(1/odds), i.e. 1 + margin).
    Returns a fraction in (0, 1); multiply by 100 for the board's
    implied_prob percent field. E.g. Frankfurt 1H Over 0.5 @1.24 with
    overround 1.05 -> 0.768, i.e. 76.8%, exactly the recorded
    implied_prob on the Dec 2 board.
    """
    if isinstance(odds, bool) or not isinstance(odds, (int, float)):
        raise ValueError("odds must be a number, got %r" % (odds,))
    if isinstance(overround, bool) or not isinstance(overround, (int, float)):
        raise ValueError("overround must be a number, got %r" % (overround,))
    if not math.isfinite(odds) or odds <= 1.0:
        raise ValueError("odds must be > 1.0, got %r" % (odds,))
    if not math.isfinite(overround) or overround <= 0:
        raise ValueError("overround must be > 0, got %r" % (overround,))
    return (1.0 / odds) / overround


# ------------------------------------------------------- negative EV label

def negative_ev_label(ev):
    """Negative-EV labelling helper (defect 15).

    Input ``ev`` is an EV in percentage points, as returned by dnb_ev /
    dc_ev and as recorded in the board's raw_edge field. Returns exactly
    {"negative_ev": bool, "ev_value": float} -- these field names are the
    contract with the NE6 slip builder. Zero EV is not negative.
    """
    if isinstance(ev, bool) or not isinstance(ev, (int, float)):
        raise ValueError("ev must be a number, got %r" % (ev,))
    if not math.isfinite(ev):
        raise ValueError("ev must be finite, got %r" % (ev,))
    return {"negative_ev": bool(ev < 0), "ev_value": float(ev)}



# ------------------------------------------------- A5/C4 canonical EV
# One EV formula, push-aware, everywhere printed or stored (18 Dec 2026
# audit). p_win is the calibrated outright win probability (c_hat on a
# verdict, percent there, fraction here); a push refunds the stake.
# EV pts = p_win_pct * odds + p_push_pct - 100. No other basis may be
# printed: raw_prob is a pre-calibration diagnostic, never an EV input.

def push_aware_ev_pts(p_win, p_push, odds):
    """Canonical EV in percentage points. Fractions in, points out."""
    p_win = _check_prob(p_win, "p_win")
    p_push = _check_prob(p_push, "p_push")
    if isinstance(odds, bool) or not isinstance(odds, (int, float)):
        raise ValueError("odds must be a number, got %r" % (odds,))
    if not math.isfinite(odds) or odds <= 1.0:
        raise ValueError("odds must be > 1.0, got %r" % (odds,))
    if p_win + p_push > 1.0 + 1e-9:
        raise ValueError("p_win + p_push must be <= 1, got %r"
                         % (p_win + p_push,))
    return (p_win * odds + p_push - 1.0) * 100.0


def value_edge_pts(p_win_pct, p_push_pct, implied_pct):
    """Probability edge in points, push at half credit.

    value_edge = p_win_pct + p_push_pct / 2 - implied_pct. This is the
    only value_edge definition; raw_edge = raw_prob - implied_prob is
    the pre-calibration diagnostic and must not be mixed with it.
    """
    for name, v in (("p_win_pct", p_win_pct), ("p_push_pct", p_push_pct),
                    ("implied_pct", implied_pct)):
        if isinstance(v, bool) or not isinstance(v, (int, float)) \
                or not math.isfinite(v):
            raise ValueError("%s must be a finite number, got %r" % (name, v))
    return float(p_win_pct) + float(p_push_pct) / 2.0 - float(implied_pct)


def is_uniform_implied_placeholder(triple_pct):
    """True for a placeholder 1X2 implied triple such as 34/34/34.

    A real margin-removed triple sums to 100 and spreads with the
    prices. The placeholder seen 18 Dec 2026 (Hay AL Amir Hassan, 1X2
    not offered) is three near-equal values around 34 summing over
    100. Any edge claim built on it is blocked, not repriced.
    """
    try:
        vals = [float(v) for v in triple_pct]
    except (TypeError, ValueError):
        return False
    if len(vals) != 3 or not all(math.isfinite(v) for v in vals):
        return False
    return (max(vals) - min(vals) <= 1.0
            and all(32.0 <= v <= 36.0 for v in vals)
            and sum(vals) >= 101.0)


def dc_margin_removed_implied(odds_1x, odds_12, odds_x2):
    """Margin-removed Double Chance cover probabilities.

    DC covers overlap: each match outcome sits in two covers, so the
    three cover probabilities sum to 2, never 1. With q = 1/odds per
    cover, sum(q) = 2 * (1X2 booksum), so the fair cover is
    2 * q_cover / sum(q). Using 1/odds alone (Hay: 20.0% at odds 5.0)
    keeps the full margin in the implied and is not margin removal.
    Returns cover probs plus the underlying fair 1X2.
    """
    odds = _check_odds_list([odds_1x, odds_12, odds_x2]) \
        if "_check_odds_list" in globals() else None
    if odds is None:  # pragma: no cover - helper defined below
        odds = [float(odds_1x), float(odds_12), float(odds_x2)]
    q = [1.0 / o for o in odds]
    total = sum(q)
    p_1x, p_12, p_x2 = (2.0 * x / total for x in q)
    return {
        "p_1x": p_1x, "p_12": p_12, "p_x2": p_x2,
        "p_home": (p_1x + p_12 - p_x2) / 2.0,
        "p_draw": (p_1x + p_x2 - p_12) / 2.0,
        "p_away": (p_12 + p_x2 - p_1x) / 2.0,
        "margin": total / 2.0 - 1.0,
    }


_DC_OUTCOME_KEY = {
    "home or draw": "p_1x", "1x": "p_1x", "1 or x": "p_1x",
    "home or away": "p_12", "12": "p_12", "1 or 2": "p_12",
    "draw or away": "p_x2", "x2": "p_x2", "x or 2": "p_x2",
}

_EDGE_CLAIM_FIELDS = ("raw_edge", "value_edge", "edge_live_pts",
                      "claimed_raw_edge_pts", "ev_value", "ev_printed_pts")


def _uniform_implied_in_verdict(v):
    for key in ("implied_1x2_pct", "market_1x2_implied_pct",
                "implied_1x2"):
        triple = v.get(key)
        if isinstance(triple, (list, tuple)) \
                and is_uniform_implied_placeholder(triple):
            return True
    fams = v.get("evaluated_families")
    fam = fams.get("1x2") if isinstance(fams, dict) else None
    reason = str(fam.get("reason") or "") if isinstance(fam, dict) else ""
    import re as _re
    m = _re.search(r"implied H ([0-9.]+)% / D ([0-9.]+)% / A ([0-9.]+)%",
                   reason)
    return bool(m) and is_uniform_implied_placeholder(
        [float(m.group(i)) for i in (1, 2, 3)])


def repair_verdict_pricing(verdict, dc_odds=None):
    """Deterministically recompute every EV/edge field on one verdict.

    For reruns that reuse stored verdicts: same input, same output,
    idempotent, input dict untouched. Canonical split p_win_pct =
    c_hat, p_lose_pct = 100 - p_win_pct - p_push_pct. EV and edges
    follow push_aware_ev_pts / value_edge_pts only.

    Edge claims are suppressed (fields set to None, edge_suppressed
    True with a reason, slip_eligible False, lb_ev moved aside) when:
    no odds or no c_hat; the 1X2 implied is the uniform placeholder;
    or a Double Chance pick has no actual DC odds triple to margin
    remove from. Pass dc_odds as {"1X": o, "12": o, "X2": o} or a
    3-tuple in that order to price a DC pick from its real book.
    """
    import copy as _copy
    v = _copy.deepcopy(verdict)
    odds = v.get("odds")
    c_hat = v.get("c_hat")
    push = v.get("p_push_pct")
    push = float(push) if isinstance(push, (int, float)) \
        and not isinstance(push, bool) else 0.0
    reasons = []
    if not isinstance(odds, (int, float)) or isinstance(odds, bool) \
            or odds <= 1.0:
        reasons.append("no_odds")
    if not isinstance(c_hat, (int, float)) or isinstance(c_hat, bool):
        reasons.append("no_c_hat")
    fam = str(v.get("market_family") or "").strip().lower()
    is_dc = fam == "double_chance" or (
        not fam and "double chance" in str(v.get("market") or "").lower())
    # The placeholder is a 1X2 implied triple. It blocks only
    # claims priced from that triple (1X2 and Double Chance).
    # A handicap final priced from its own market was fenced
    # everywhere by a not-offered 1X2 placeholder recorded in
    # evaluated families (31 Dec 2026, The New Saints).
    _market_name = str(v.get("market") or "").strip().lower()
    if _uniform_implied_in_verdict(v) and (
            is_dc or fam == "1x2" or _market_name == "1x2"):
        reasons.append("uniform_implied_placeholder")
    if v.get("push_split_known") is False:
        # 22 Dec 2026: an unknown push split was priced as a zero
        # push chance, inventing an expected value. Suppress the
        # claim until the split is known.
        reasons.append("push_split_unknown")
    if isinstance(c_hat, (int, float)) and not isinstance(c_hat, bool):
        v["p_win_pct"] = float(c_hat)
        v["p_push_pct"] = push
        v["p_lose_pct"] = round(100.0 - float(c_hat) - push, 4)
    if is_dc and not reasons:
        triple = None
        if isinstance(dc_odds, dict):
            triple = [dc_odds.get(k) for k in ("1X", "12", "X2")]
        elif isinstance(dc_odds, (list, tuple)) and len(dc_odds) == 3:
            triple = list(dc_odds)
        key = _DC_OUTCOME_KEY.get(str(v.get("outcome") or "").strip().lower())
        if triple is None or key is None or any(
                not isinstance(o, (int, float)) or isinstance(o, bool)
                or o <= 1.0 for o in triple):
            reasons.append("dc_no_actual_triple")
        else:
            fair = dc_margin_removed_implied(*triple)
            v["implied_prob"] = round(fair[key] * 100.0, 4)
            v["p_fair_live"] = round(fair[key], 6)
            v["devig_method_live"] = "dc_margin_removed"
            v["dc_odds"] = {"1X": triple[0], "12": triple[1],
                            "X2": triple[2]}
            # The de-vig proof names the shipped pick it just
            # priced. Leaving the board leg key in place made
            # the Arbiter stale key clearer wipe this fresh
            # dc_margin_removed stamp on fifteen gen1217
            # replay3 covers whose implied was already exact.
            v["devig_pick_key"] = [
                str(v.get(field) or "") for field in
                ("market", "outcome", "market_id",
                 "specifier")] + [v.get("odds")]
            v.pop("devig_stale_cleared", None)
            v.pop("devig_fallback", None)
            v.pop("devig_partition", None)
    if reasons:
        v["edge_suppressed"] = True
        v["edge_suppressed_reason"] = ";".join(reasons)
        for f in _EDGE_CLAIM_FIELDS:
            v[f] = None
        v["negative_ev"] = None
        if v.get("lb_ev") is not None:
            v.setdefault("lb_ev_presuppression", v["lb_ev"])
            v["lb_ev"] = None
        v["slip_eligible"] = False
        v["slip_ineligible_reason"] = "edge suppressed: " + ";".join(reasons)
        v["ev_basis"] = "suppressed"
        if v.get("dc_basis") is not None:
            v["dc_basis"] = ("edge suppressed (%s): no EV or edge claim "
                             "is printed for this pick"
                             % ";".join(reasons))
        return v
    ev = push_aware_ev_pts(float(c_hat) / 100.0, push / 100.0, float(odds))
    v["edge_suppressed"] = False
    v["edge_suppressed_reason"] = None
    v["ev_basis"] = "push_aware_c_hat"
    v["ev_value"] = round(ev, 4)
    v["ev_printed_pts"] = round(v["ev_value"], 1)
    v["negative_ev"] = bool(ev < 0)
    implied = v.get("implied_prob")
    if isinstance(implied, (int, float)) and not isinstance(implied, bool):
        v["value_edge"] = round(
            value_edge_pts(float(c_hat), push, float(implied)), 4)
        raw = v.get("raw_prob")
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            v["raw_edge"] = round(float(raw) - float(implied), 4)
            v["claimed_raw_edge_pts"] = v["raw_edge"]
            if v.get("edge_live_pts") is not None:
                v["edge_live_pts"] = v["raw_edge"]
    if v.get("dc_basis") is not None or is_dc or fam == "draw_no_bet":
        v["dc_basis"] = (
            "unconditional EV: P(win)=%.1f%% P(push)=%.1f%% "
            "P(lose)=%.1f%% confidence=%.1f%% EV=%+.1f pts"
            % (float(c_hat), push, v["p_lose_pct"], float(c_hat), ev))
    return v


# ── D2 de-vig fix (Phase 1, 3 Dec 2026, Peter-approved) ─────────────
# LIVE de-vig: the POWER method. SHADOW trial: OO-EPC (Goto et al. 2026,
# arXiv:2604.17194), running alongside, NEVER deciding. Bookie margin
# is MEASURED daily per market/league (``measure_margins``) — never
# hard-coded: no margin constant exists anywhere in this module.
#
# Evidence (calibration research report §2c; NE30 §1.1/§2): proportional
# de-vig assumes margin is spread evenly, which understates favourites
# under favourite–longshot bias; power (and Shin) load more margin onto
# longshots. A secondary test on 122,130 matches found power/additive
# closest to unbiased and proportional far off. NE30 §1.1 names the live
# method "power/Shin de-vig (NE29)"; D2 settles it as power live, OO-EPC
# shadow. The beta fitter and the Shin comparison are NE29 remainder
# (gated, NOT built here).
#
# NO SECOND IMPLEMENTATION: the power solver, the OO-EPC solver and Shin
# all live in ladder.py (E5, staged; ``devig_power`` / ``devig_oo_epc`` /
# ``devig_shin``). Everything below DELEGATES to ladder — this module
# adds only the live/shadow policy, the margin measurement and the trial
# record. If ladder.py is absent, the live de-vig FAILS LOUDLY (a clear
# RuntimeError) instead of silently falling back to proportional and
# calling it "power".
#
# RESOLVED (D2, 3 Dec 2026, Peter-approved; P-A3): ladder.b1_method_for()
# now returns "power" as the default — power is live, OO-EPC is shadow.
# The 1 Dec P3 default (OO-EPC replaces proportional) is superseded for
# the LIVE path. This module does not call b1_method_for(); it pins the
# policy constants below and delegates the solving to ladder.

LIVE_DEVIG_METHOD = "shin (3-way) / power"  # P0 LIVE 14 Dec 2026
SHADOW_DEVIG_METHOD = "oo_epc"
LEGACY_DEVIG_METHOD = "proportional"


def _load_ladder():
    """E5's ladder module (devig_power / devig_oo_epc / devig_shin).

    Tries ``import ladder`` first (live dir, same directory as this
    module), then the file beside this module. Returns None when it
    cannot be loaded — the callers fail loudly, never silently.
    """
    try:
        import ladder as _ladder
        if hasattr(_ladder, "devig_power") and hasattr(_ladder, "devig_oo_epc"):
            return _ladder
    except Exception:
        pass
    try:
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "ladder.py")
        if not os.path.exists(path):
            return None
        spec = importlib.util.spec_from_file_location("goat_d2_ladder", path)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if hasattr(mod, "devig_power") and hasattr(mod, "devig_oo_epc"):
            return mod
    except Exception:
        return None
    return None


def _check_odds_list(odds):
    if isinstance(odds, (str, bytes)) or not hasattr(odds, "__iter__"):
        raise ValueError("odds must be a list of book odds, got %r" % (odds,))
    out = [float(o) for o in odds]
    if len(out) < 2:
        raise ValueError("de-vig needs at least 2 outcomes, got %r" % (odds,))
    for o in out:
        if not math.isfinite(o) or o <= 1.0:
            raise ValueError("odds must be finite and > 1.0, got %r" % (odds,))
    return out


def power_devig(odds):
    """LIVE de-vig (D2): power-method fair probabilities for one book.

    p_i = (1/o_i)^e, e solved so sum(p_i) = 1 (ladder.devig_power).
    e > 1 shrinks small probabilities proportionally more, i.e. loads
    more margin onto longshots (favourite–longshot bias correction).
    Returns a list of fractions summing to 1. Delegates to ladder.py —
    this module contains no second power solver. Raises RuntimeError
    if ladder.py is unavailable (fail loudly, never silently
    proportional).
    """
    odds = _check_odds_list(odds)
    ladder = _load_ladder()
    if ladder is None:
        raise RuntimeError(
            "power_devig: ladder.py (E5, devig_power) is unavailable — "
            "the live power de-vig cannot run. Refusing to fall back to "
            "proportional and call it power.")
    return [float(p) for p in ladder.devig_power(odds, k=1)]


def power_devig_1x2(home_odds, draw_odds, away_odds):
    """LIVE de-vig (D2) for a 1X2 book: (p_home, p_draw, p_away)."""
    return tuple(power_devig([home_odds, draw_odds, away_odds]))


def devig_live(odds):
    """The live de-vig entry point (D2): power, with its audit record.

    Returns {"method": "power", "probabilities": [...], "fair_odds":
    [...], "booksum": float, "overround": float, "decides": True}.
    ``overround`` is the MEASURED margin on this book
    (sum(1/odds) - 1) — measured from the odds supplied, never a
    hard-coded constant. Use this for every NEW fair price; the
    proportional ``margin_removed_implied`` above is legacy only.
    """
    odds = _check_odds_list(odds)
    # P0 LIVE (14 Dec 2026 owner override): Shin for 3-way books,
    # power otherwise / on Shin-undefined fallback (devig_shadow method,
    # now deciding). Ladder remains the single solver implementation.
    method = "power"
    probs = None
    if len(odds) == 3:
        ladder = _load_ladder()
        if ladder is not None and hasattr(ladder, "devig_shin"):
            shin = ladder.devig_shin(odds, k=1)
            if shin is not None:
                probs = [float(p) for p in shin]
                method = "shin"
    if probs is None:
        probs = power_devig(odds)
    booksum = sum(1.0 / o for o in odds)
    return {
        "method": method,
        "probabilities": [round(p, 6) for p in probs],
        "fair_odds": [round(1.0 / p, 4) if p > 0 else None for p in probs],
        "booksum": round(booksum, 6),
        "overround": round(booksum - 1.0, 6),
        "decides": True,
        "note": ("Live de-vig is Shin (3-way) / power (P0 LIVE, 14 Dec 2026). "
                 "Overround is measured from these odds, not hard-coded."),
    }


def oo_epc_shadow(odds):
    """OO-EPC SHADOW trial (D2): the shadow de-vig, never deciding.

    Computes the OO-EPC fair probabilities (ladder.devig_oo_epc, Goto
    et al. 2026) alongside the live power de-vig and returns BOTH, so
    the trial record can compare them on scored fixtures. Returns
    {"method": "oo_epc", "probabilities": [...], "used_fallback": bool,
    "fallback_method": str|None, "live_method": "power",
    "live_probabilities": [...], "max_abs_diff": float, "decides":
    False}. ``decides`` is False BY CONSTRUCTION and is asserted in the
    tests: nothing in the pipeline may read the shadow probabilities as
    the fair price. The shadow becomes live ONLY if it wins the trial
    (``devig_trial_record``: log-loss on 1X2 at n >= 300) AND Peter
    approves — the switch is a human decision, never automatic.
    """
    odds = _check_odds_list(odds)
    ladder = _load_ladder()
    if ladder is None:
        raise RuntimeError(
            "oo_epc_shadow: ladder.py (E5, devig_oo_epc) is unavailable — "
            "the shadow trial cannot run.")
    probs, used_fallback = ladder.devig_oo_epc(odds, k=1)
    probs = [float(p) for p in probs]
    _live_rec = devig_live(odds)
    live = _live_rec["probabilities"]
    return {
        "method": SHADOW_DEVIG_METHOD,
        "probabilities": [round(p, 6) for p in probs],
        "used_fallback": bool(used_fallback),
        "fallback_method": LEGACY_DEVIG_METHOD if used_fallback else None,
        "fallback_note": ("OO-EPC constraint failed; E5 fell back to "
                          "proportional internally (Goto et al. prescribe "
                          "this fallback).") if used_fallback else None,
        "live_method": _live_rec["method"],
        "live_probabilities": [round(p, 6) for p in live],
        "max_abs_diff": round(max(abs(a - b) for a, b in zip(probs, live)), 6),
        "decides": False,
        "note": ("SHADOW ONLY — these probabilities must never be used as "
                 "the fair price. Live de-vig: Shin 3-way / power."),
    }


def measure_margins(rows):
    """Daily Bookie margin measurement, per (league, market family).

    ``rows``: dicts with "league", "family" (market family, e.g. "1x2")
    and "odds" (list of book odds for one book). Returns
    {"by_league_family": {(league, family): {"n", "mean_overround",
    "median_overround", "min_overround", "max_overround"}},
    "overall": {...}, "measured_on": <n books>}. Overround per book is
    sum(1/odds) - 1, MEASURED from the day's odds — there is no margin
    constant anywhere in this module to hard-code. Rows with fewer than
    2 valid odds are skipped and counted. This is the D2 daily margin
    record: run it on each day's acquisition and keep the output with
    the run, so a margin drift (or a league whose margin jumps) is
    visible instead of assumed.
    """
    from statistics import median

    groups = {}
    skipped = 0
    for row in rows or []:
        try:
            odds = _check_odds_list((row or {}).get("odds"))
        except (TypeError, ValueError):
            skipped += 1
            continue
        overround = sum(1.0 / o for o in odds) - 1.0
        key = (str((row or {}).get("league") or "unknown"),
               str((row or {}).get("family") or "unknown"))
        groups.setdefault(key, []).append(overround)
    by_key = {}
    all_vals = []
    for key in sorted(groups):
        vals = sorted(groups[key])
        all_vals.extend(vals)
        by_key["%s|%s" % key] = {
            "league": key[0], "family": key[1], "n": len(vals),
            "mean_overround": round(sum(vals) / len(vals), 6),
            "median_overround": round(median(vals), 6),
            "min_overround": round(vals[0], 6),
            "max_overround": round(vals[-1], 6),
        }
    overall = None
    if all_vals:
        vals = sorted(all_vals)
        overall = {"n": len(vals),
                   "mean_overround": round(sum(vals) / len(vals), 6),
                   "median_overround": round(median(vals), 6),
                   "min_overround": round(vals[0], 6),
                   "max_overround": round(vals[-1], 6)}
    return {"by_league_family": by_key, "overall": overall,
            "measured_on": len(all_vals), "rows_skipped": skipped,
            "note": ("Overrounds measured from the supplied odds (D2). "
                     "No margin is hard-coded anywhere.")}


def _logloss_1x2(probs, outcome_index):
    p = max(min(float(probs[outcome_index]), 1.0 - 1e-12), 1e-12)
    return -math.log(p)


def devig_trial_record(scored_rows, min_n=300):
    """Shadow-trial evidence (D2): live power vs shadow OO-EPC vs legacy.

    ``scored_rows``: dicts with "odds" ([home, draw, away] book odds)
    and "outcome" (0/1/2 index, or "home"/"draw"/"away"). For each row
    the three de-vigs are computed and their mean log-loss against the
    outcome recorded. Returns {"n", "min_n", "status", "methods":
    {"power": {"mean_logloss"}, "oo_epc": {...}, "proportional": {...}},
    "winner": str|None, "verdict": str}. Status is "insufficient_data"
    below min_n (the expected state until ~30 scored days exist) — the
    trial then records, it does not judge. At n >= min_n the winner is
    the lowest mean log-loss; but the winner DOES NOT switch the live
    method: a switch needs the winner to be OO-EPC AND Peter's approval
    (P3's test: OO-EPC must win on 1X2 before it becomes the default
    anywhere else). The record states that explicitly.
    """
    idx_of = {"home": 0, "draw": 1, "away": 2}
    totals = {"power": 0.0, "oo_epc": 0.0, "proportional": 0.0}
    n = 0
    skipped = 0
    for row in scored_rows or []:
        try:
            odds = _check_odds_list((row or {}).get("odds"))
            if len(odds) != 3:
                skipped += 1
                continue
            o = (row or {}).get("outcome")
            oi = idx_of[o] if isinstance(o, str) else int(o)
            if oi not in (0, 1, 2):
                skipped += 1
                continue
        except (TypeError, ValueError):
            skipped += 1
            continue
        ladder = _load_ladder()
        if ladder is None:
            raise RuntimeError(
                "devig_trial_record: ladder.py is unavailable.")
        totals["power"] += _logloss_1x2(ladder.devig_power(odds, k=1), oi)
        oo, _fb = ladder.devig_oo_epc(odds, k=1)
        totals["oo_epc"] += _logloss_1x2(oo, oi)
        totals["proportional"] += _logloss_1x2(
            ladder.devig_proportional(odds, k=1), oi)
        n += 1
    methods = {m: (round(t / n, 6) if n else None)
               for m, t in totals.items()}
    result = {"n": n, "min_n": min_n, "rows_skipped": skipped,
              "methods": methods, "winner": None, "status": "ok",
              "live_method": "shin",  # 3-way rows; P0 LIVE
              "shadow_method": SHADOW_DEVIG_METHOD,
              "switch_rule": ("The shadow (OO-EPC) becomes live ONLY if it "
                              "wins this trial at n >= min_n AND Peter "
                              "approves. This record never switches the "
                              "live method by itself.")}
    if n < min_n:
        result["status"] = "insufficient_data"
        result["verdict"] = (
            "Trial recorded, not judged: n=%d < min_n=%d. The live de-vig "
            "stays Shin (3-way); the shadow keeps running." % (n, min_n))
        return result
    winner = min(methods, key=lambda m: methods[m])
    result["winner"] = winner
    if winner == SHADOW_DEVIG_METHOD:
        result["verdict"] = (
            "OO-EPC wins the trial on 1X2 log-loss at n=%d — a switch to "
            "OO-EPC as the live de-vig is now a DECISION FOR PETER, not "
            "an automatic change. Live stays power until he approves." % n)
    else:
        result["verdict"] = (
            "%s wins the trial on 1X2 log-loss at n=%d — live stays "
            "%s; the shadow keeps running." % (winner, n, LIVE_DEVIG_METHOD))
    return result
