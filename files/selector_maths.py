"""Pure selector maths extracted from story_selector.py.

Stage one of the selector extraction. This module contains only
deterministic maths with no file, network, environment, or engine
state access. The selector re-exports these names so existing
callers keep the same behaviour while later stages move.
"""

import math

SHIN_Z_MAX = 0.35
TIME_DECAY_XI = 0.002  # per day; half-life ln(2)/0.002 ~= 347 days



def norm_cdf(x):
    """Standard normal CDF (ORACLE `percentile` normal approximation)."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def poisson_pmf(k, lam):
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam + k * math.log(lam) - math.lgamma(k + 1))


def binom_pmf(k, n, p):
    if n < 0 or k < 0 or k > n:
        return 0.0
    if p <= 0:
        return 1.0 if k == 0 else 0.0
    if p >= 1:
        return 1.0 if k == n else 0.0
    return (math.exp(math.lgamma(n + 1) - math.lgamma(k + 1)
                     - math.lgamma(n - k + 1)
                     + k * math.log(p) + (n - k) * math.log(1 - p)))


def nb_pmf(k, mu, var_ratio):
    """Negative-binomial pmf with mean mu and var = mu * var_ratio.

    ORACLE ``_nb_vec`` (hfpts_stats_story.py:507-510) is the NB pmf with a
    fitted dispersion; here the dispersion is parameterised by the measured
    variance ratio so the research grounding (Yip 2021) is explicit:
    r = mu / (VR - 1), p = r / (r + mu), P(k) = C(k+r-1, k) p^r (1-p)^k.
    A Poisson is the VR -> 1 limit (goals, VR 1.0396, stay near-Poisson).
    """
    if mu <= 0:
        return 1.0 if k == 0 else 0.0
    vr = max(var_ratio, 1.0001)
    r = mu / (vr - 1.0)
    p = r / (r + mu)
    return math.exp(math.lgamma(k + r) - math.lgamma(r) - math.lgamma(k + 1)
                    + r * math.log(p) + k * math.log(1 - p))


def clip(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def time_weight(days_ago, xi=TIME_DECAY_XI):
    """Exponential time weight w(dt) = exp(-xi * dt), dt in days.

    P1 grid point (Pitcan 2026, confirmed in the full text): xi = 0.002/day
    (half-life ~347 days). Starting grid point for the A8 fit; not wired
    into live rate weighting yet (the packet's last-5 sequences carry no
    dates -- see the TIME_DECAY_XI note above)."""
    if days_ago is None:
        return 1.0
    return math.exp(-xi * max(0.0, float(days_ago)))


def devig_proportional(odds):
    """p_i = q_i / sum(q), q_i = 1/odds_i. Assumption-light reference."""
    q = [1.0 / o for o in odds]
    s = sum(q)
    return [x / s for x in q]


def devig_power(odds):
    """p_i = q_i ** k with k solved (bisection) so sum(p) == 1, k > 1.

    Longshots give up more of the vig than favourites -- the
    favourite-longshot-aware correction. Always returns valid probabilities.
    """
    q = [1.0 / o for o in odds]
    if sum(q) <= 1.0:
        return devig_proportional(odds)
    lo, hi = 1.0, 10.0
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if sum(x ** mid for x in q) > 1.0:
            lo = mid
        else:
            hi = mid
    k = 0.5 * (lo + hi)
    return [x ** k for x in q]


def devig_shin(odds):
    """Shin (1992) insider-trading model, solved for z by bisection.

    p_i = (sqrt(z^2 + 4(1-z) q_i^2 / S) - z) / (2(1-z)), z solved so the
    p_i sum to 1. For a two-outcome market Shin == additive. Loads the
    margin onto the longshot (protection against informed money).
    z is CAPPED at SHIN_Z_MAX = 0.35 per ORACLE core.py:134 (patch
    P-E5-B1-4): without the cap, heavy-overround books solve to z -> 1
    and the probabilities collapse onto the longest shot. When the root
    lies beyond the cap, the capped z is used and renormalised (E5's
    documented fallback; the cap binds only on very heavy overrounds).
    """
    q = [1.0 / o for o in odds]
    s = sum(q)
    if s <= 1.0:
        return devig_proportional(odds)

    def probs(z):
        if z >= 1.0:
            return None
        out = []
        for qi in q:
            disc = z * z + 4.0 * (1.0 - z) * qi * qi / s
            out.append((math.sqrt(max(disc, 0.0)) - z) / (2.0 * (1.0 - z)))
        return out

    def gap(z):
        return sum(probs(z)) - 1.0

    if gap(0.0) <= 0:
        return devig_proportional(odds)
    if gap(SHIN_Z_MAX) > 0:
        out = probs(SHIN_Z_MAX)
        tot = sum(out)
        return [x / tot for x in out] if tot > 0 else devig_proportional(odds)
    lo, hi = 0.0, SHIN_Z_MAX
    # sum(probs(z)) decreases as z increases; find z with sum == 1.
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if gap(mid) > 0:
            lo = mid
        else:
            hi = mid
    z = 0.5 * (lo + hi)
    out = probs(z)
    tot = sum(out)
    return [x / tot for x in out] if tot > 0 else devig_proportional(odds)


def legacy_devig_market(odds, market_kind="two_way"):
    """The pre-P3 ORACLE mapping (``hfpts_devig.devig_market``):
    proportional for two-way / multi-winner, Shin for three-way, power
    for many-way. The comparison arm of the per-family validation and
    the fallback a family reverts to if OO-EPC loses on scored GOAT AI
    fixtures (see devig_method_for_family / set_family_devig_method).
    NOT the default."""
    if not odds or any(o is None or o <= 1.0 for o in odds):
        return None
    if len(odds) == 2 or market_kind == "two_way":
        return devig_proportional(odds)
    if len(odds) == 3 or market_kind == "three_way":
        return devig_shin(odds)
    return devig_power(odds)


def implied_prob(odds):
    return 1.0 / odds if odds and odds > 0 else None
