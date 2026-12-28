"""Grid and count pricing extracted from story_selector.py.

Stage two of the selector extraction. This module contains the
Dixon-Coles score grid, half tensor, goal and count leg pricing, and
count distribution helpers. It has no file, network, environment, or
engine state access. The selector re-exports these names so existing
callers keep the same behaviour while later stages move.
"""

import hashlib as _hashlib
import math
import os as _os
import sys as _sys


def _load_selector_maths():
    """Load the pure maths module from this exact tree."""
    here = _os.path.realpath(_os.path.join(
        _os.path.dirname(_os.path.abspath(__file__)), "selector_maths.py"))
    alias = "selector_maths__" + _hashlib.sha1(
        here.encode("utf-8")).hexdigest()[:12]
    existing = _sys.modules.get(alias)
    if existing is not None and _os.path.realpath(
            getattr(existing, "__file__", "")) == here:
        return existing
    import importlib.util
    spec = importlib.util.spec_from_file_location(alias, here)
    mod = importlib.util.module_from_spec(spec)
    _sys.modules[alias] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        if _sys.modules.get(alias) is mod:
            del _sys.modules[alias]
        raise
    return mod


_selector_maths = _load_selector_maths()
poisson_pmf = _selector_maths.poisson_pmf
binom_pmf = _selector_maths.binom_pmf
nb_pmf = _selector_maths.nb_pmf
clip = _selector_maths.clip

SHRINK_K = 6              # shrunk_rate k (hfpts_cs_model.py SHRINK_N)
H1_SHARE = 0.45           # half_tensor default first-half share
RHO_M0 = -0.13            # M0 Dixon-Coles rho (missing cs_model.json -> M0)
GRID_MAX_GOALS = 10       # 11x11 grid

LEAGUE_DEFAULTS = {
    "goals_home": 1.45, "goals_away": 1.20, "corners": 4.75,
    "shots": 12.5, "sot": 4.3, "fouls": 11.5, "cards": 2.1,
    "offsides": 2.0,
}

# Negative-binomial variance ratios (var = mu * VR). Corners 1.1856 is
# measured (Yip et al. 2021, arXiv:2112.13001 -- 20,190 matches, 90 leagues;
# goals 1.0396, i.e. goals are ~Poisson, corners are overdispersed). The
# other families are starting values, tunable only via the A4 gate.
COUNT_VARIANCE_RATIO = {
    "corners": 1.1856, "cards": 1.30, "shots": 1.25,
    "fouls": 1.20, "offsides": 1.15,
}
COUNT_MODEL = "nb"  # "nb" (step 1, live) | "geo_poisson" (step 2, scored)
CORNERS_VR_START = 1.1856  # Yip et al. 2021 measured variance/mean
CORNERS_MARKET_BLEND_W = 0.20  # cross-market odds input weight (paper)


def shrunk_rate(v, n, lg, k=SHRINK_K):
    """(v*n + lg*k) / (n+k) -- shrinkage toward the league mean.

    Research grounding: partial pooling is the standard small-sample fix;
    with n = 5 venue matches and k = 6 the league mean still carries ~55%
    of the weight, which is exactly the protection rule 20 wants against
    raw per-game averages on n = 1 samples.
    """
    return (v * n + lg * k) / (n + k)


def dixon_coles_tau(h, a, lh, la, rho):
    """DC tau correction on the four low scorelines (Dixon & Coles 1997)."""
    if h == 0 and a == 0:
        return 1.0 - lh * la * rho
    if h == 0 and a == 1:
        return 1.0 + lh * rho
    if h == 1 and a == 0:
        return 1.0 + la * rho
    if h == 1 and a == 1:
        return 1.0 - rho
    return 1.0


def dc_grid(lh, la, rho=RHO_M0, p_infl=0.0, max_goals=GRID_MAX_GOALS):
    """Normalised 11x11 Dixon-Coles-type grid G[home][away].

    Returns (grid, version) where version is "M0" (rho only) or "M2" when
    fitted constants were supplied by the caller. Cross-checked against
    GOAT AI ``model_core.scoreline_grid`` in the test suite.
    """
    grid = [[0.0] * (max_goals + 1) for _ in range(max_goals + 1)]
    for h in range(max_goals + 1):
        for a in range(max_goals + 1):
            grid[h][a] = (poisson_pmf(h, lh) * poisson_pmf(a, la)
                          * dixon_coles_tau(h, a, lh, la, rho))
    if p_infl:
        # Diagonal inflation: theta = (1/3, 1/3, 1/3) over the diagonal
        # cells, then renormalise. p_infl = 0.0 (M0) leaves the grid as
        # plain Dixon-Coles.
        for i in range(max_goals + 1):
            grid[i][i] *= (1.0 + p_infl / 3.0)
    tot = sum(sum(row) for row in grid)
    grid = [[v / tot for v in row] for row in grid]
    return grid, ("M2" if p_infl else "M0")


def half_tensor(grid, h1_share=H1_SHARE):
    """P(h1,a1,h2,a2) = G(h,a) x Binom(h1;h,s1) x Binom(a1;a,s1), renormalised.

    ORACLE ``hfpts_cs_model.py::half_tensor`` (lines 103-113). H1_SHARE is
    0.45 by default, the fitted league value when available, else the row's
    own seasonHalves/league p1-over-ft share when in [0.2, 0.7].
    Returns a dict keyed by (h1, a1, h2, a2) with nonzero entries only.
    """
    s1 = clip(h1_share, 0.05, 0.95)
    n = len(grid) - 1
    tensor = {}
    for h in range(n + 1):
        for a in range(n + 1):
            g = grid[h][a]
            if g <= 0:
                continue
            for h1 in range(h + 1):
                ph1 = binom_pmf(h1, h, s1)
                if ph1 <= 0:
                    continue
                for a1 in range(a + 1):
                    p = g * ph1 * binom_pmf(a1, a, s1)
                    if p > 0:
                        tensor[(h1, a1, h - h1, a - a1)] = p
    tot = sum(tensor.values())
    return {k: v / tot for k, v in tensor.items()}


def half_probs_from_tensor(tensor):
    """Half win/draw/lose probabilities from the half tensor.

    Returns dict with p_h1_win_home/away/draw, p_h2_*, p_weh_home/away
    (Win Either Half: the side wins at least one half), p_1h_over05,
    p_2h_over05, p_bhu15_no (Both Halves Under 1.5 - No).
    """
    out = {"p_h1_home": 0.0, "p_h1_draw": 0.0, "p_h1_away": 0.0,
           "p_h2_home": 0.0, "p_h2_draw": 0.0, "p_h2_away": 0.0,
           "p_weh_home": 0.0, "p_weh_away": 0.0,
           "p_1h_over05": 0.0, "p_2h_over05": 0.0, "p_bhu15_no": 0.0}
    for (h1, a1, h2, a2), p in tensor.items():
        if h1 > a1:
            out["p_h1_home"] += p
        elif h1 == a1:
            out["p_h1_draw"] += p
        else:
            out["p_h1_away"] += p
        if h2 > a2:
            out["p_h2_home"] += p
        elif h2 == a2:
            out["p_h2_draw"] += p
        else:
            out["p_h2_away"] += p
        if h1 > a1 or h2 > a2:
            out["p_weh_home"] += p
        if a1 > h1 or a2 > h2:
            out["p_weh_away"] += p
        if h1 + a1 >= 1:
            out["p_1h_over05"] += p
        if h2 + a2 >= 1:
            out["p_2h_over05"] += p
        if not (h1 + a1 < 1.5 and h2 + a2 < 1.5):
            out["p_bhu15_no"] += p
    return out


def raw_half_rates_from_timeline(half_timeline):
    """Re-derive half-win rates from RAW half-level timeline data.

    This is the Bradford regression input (design SS8.3 / review H3): pass 2
    re-derives half-win rates from goals-by-half over each team's last 10
    played matches -- NEVER from the grid and NEVER from the verdicts'
    recorded p_win_h1 / p_win_h2, which are the comparison target.
    ``half_timeline``: {"home": [{"h1": int, "a1": int, "h2": int, "a2": int},
    ...], "away": [...]} with each entry one past match, goals for the
    SUBJECT team first in each half (h1 = subject goals in half 1, a1 =
    opponent goals in half 1). Returns None when the timeline is absent.
    """
    if not half_timeline:
        return None
    out = {}
    for side in ("home", "away"):
        rows = half_timeline.get(side) or []
        rows = [r for r in rows if isinstance(r, dict)]
        if len(rows) < 5:
            out[side] = None
            continue
        n = len(rows)
        out[side] = {
            "n": n,
            "h1_win_rate": sum(1 for r in rows if r.get("h1", 0) > r.get("a1", 0)) / n,
            "h1_over05_rate": sum(1 for r in rows if r.get("h1", 0) + r.get("a1", 0) >= 1) / n,
            "h2_win_rate": sum(1 for r in rows if r.get("h2", 0) > r.get("a2", 0)) / n,
            "h2_over05_rate": sum(1 for r in rows if r.get("h2", 0) + r.get("a2", 0) >= 1) / n,
            "weh_rate": sum(1 for r in rows if r.get("h1", 0) > r.get("a1", 0)
                            or r.get("h2", 0) > r.get("a2", 0)) / n,
        }
    return out


def _split_quarter(line):
    """Split an Asian line into its two half-lines.

    2.25 -> (2.0, 2.5); 2.75 -> (2.5, 3.0); 2.5 -> (2.5, 2.5);
    2.0 -> (2.0, 2.0). Each half-line is priced separately and averaged.
    """
    frac = line - math.floor(line)
    if abs(frac - 0.25) < 1e-9:
        return (float(math.floor(line)), math.floor(line) + 0.5)
    if abs(frac - 0.75) < 1e-9:
        return (math.floor(line) + 0.5, float(math.floor(line) + 1))
    return (float(line), float(line))


def price_total_over_under(grid, line, side="over"):
    """(p_win, p_push) for a total-goals Over/Under line from the grid.

    Integer line: push = P(total == line). Quarter line: each half-line
    priced, then averaged -- the half-win mass lands in p_push as a
    half-refund (see _split_quarter). Under legs are priced for the
    record (evaluated-not-selected, rule 17) and NEVER selected.
    """
    n = len(grid) - 1
    total_p = {}
    for h in range(n + 1):
        for a in range(n + 1):
            total_p[h + a] = total_p.get(h + a, 0.0) + grid[h][a]
    # Tail mass beyond the grid (both teams at 10) is negligible (<1e-6
    # for realistic lambdas) but renormalise the total distribution.
    tot = sum(total_p.values())
    total_p = {k: v / tot for k, v in total_p.items()}

    def _half(l):
        if abs(l - round(l)) < 1e-9:
            li = int(round(l))
            win = sum(p for t, p in total_p.items()
                      if (t > li if side == "over" else t < li))
            push = total_p.get(li, 0.0)
            return win, push
        win = sum(p for t, p in total_p.items()
                  if (t > l if side == "over" else t < l))
        return win, 0.0
    l1, l2 = _split_quarter(line)
    w1, p1 = _half(l1)
    w2, p2 = _half(l2)
    if l1 == l2:
        return w1, p1
    # Quarter line: half the stake on each half-line. A half-line push is
    # a half-refund, so p_push is halved; a half-line win on one half and
    # loss on the other is a half-win -- recorded as 0.5 * (w1 - w2) mass
    # in p_win via the average, with the other half refunded only when the
    # losing half pushes (impossible for .5 lines). The average below is
    # exact for the standard Asian split.
    return 0.5 * (w1 + w2), 0.5 * (p1 + p2)


def price_team_total(grid, line, team="home", side="over"):
    """(p_win, p_push) for a team-goals Over/Under line from the grid."""
    n = len(grid) - 1
    dist = {}
    for h in range(n + 1):
        for a in range(n + 1):
            k = h if team == "home" else a
            dist[k] = dist.get(k, 0.0) + grid[h][a]
    tot = sum(dist.values())
    dist = {k: v / tot for k, v in dist.items()}

    def _half(l):
        if abs(l - round(l)) < 1e-9:
            li = int(round(l))
            win = sum(p for t, p in dist.items()
                      if (t > li if side == "over" else t < li))
            return win, dist.get(li, 0.0)
        return sum(p for t, p in dist.items()
                   if (t > l if side == "over" else t < l)), 0.0
    l1, l2 = _split_quarter(line)
    w1, p1 = _half(l1)
    w2, p2 = _half(l2)
    return (w1, p1) if l1 == l2 else (0.5 * (w1 + w2), 0.5 * (p1 + p2))


def _grid_joint(grid, side, line, over=True):
    """P(side AND total-line) from the scoreline grid (exact joint, no
    independence assumption — the same Fix-1 construction the engine uses
    for Result & Total Goals combos). ``side`` is "Home" / "Draw" / "Away";
    ``over`` selects Over (total > line) vs Under (total < line). Whole
    lines are not offered for these combos (1.5 / 2.5 only), so there is
    no push mass to split."""
    total = 0.0
    for h in range(len(grid)):
        for a in range(len(grid[h])):
            if side == "Home" and not h > a:
                continue
            if side == "Away" and not a > h:
                continue
            if side == "Draw" and not h == a:
                continue
            if over and h + a > line:
                total += grid[h][a]
            elif not over and h + a < line:
                total += grid[h][a]
    return total


def _dc_fair(odds_by_label):
    """Overlap-aware de-vigged fair probabilities for a Double Chance
    market. DC outcomes overlap (1X + 12 + X2 cover each result twice),
    so the three implied probabilities sum to ~2, not 1: each fair
    probability is 2 * q_i / sum(q), q_i = 1/odds_i — the engine's
    construction (analyse_batch4.py DC: ti() then x2). Returns
    {label: p_fair} or None when any odds are missing/invalid."""
    labels = ["Home or Draw", "Home or Away", "Draw or Away"]
    odds = []
    for label in labels:
        o = (odds_by_label or {}).get(label)
        if not isinstance(o, (int, float)) or o <= 1.0:
            return None
        odds.append(o)
    q = [1.0 / o for o in odds]
    tot = sum(q)
    if tot <= 0:
        return None
    return {label: 2.0 * qi / tot for label, qi in zip(labels, q)}


def price_1x2(grid):
    """(p_home, p_draw, p_away) from the goals grid regions."""
    ph = pd_ = pa = 0.0
    n = len(grid) - 1
    for h in range(n + 1):
        for a in range(n + 1):
            if h > a:
                ph += grid[h][a]
            elif h == a:
                pd_ += grid[h][a]
            else:
                pa += grid[h][a]
    return ph, pd_, pa


def price_ah(grid, line, side="home"):
    """(p_win, p_push) for an Asian handicap line from the grid.

    ``line`` is the handicap applied to ``side`` (e.g. home -1.0 means the
    home side must win by > 1; home -0.5 means win outright). The goal
    difference d = home_goals - away_goals (negated for the away side) is
    priced with the same quarter-line split as totals.
    """
    n = len(grid) - 1
    dist = {}
    for h in range(n + 1):
        for a in range(n + 1):
            d = h - a if side == "home" else a - h
            dist[d] = dist.get(d, 0.0) + grid[h][a]
    tot = sum(dist.values())
    dist = {k: v / tot for k, v in dist.items()}

    def _half(l):
        # l is the handicap: a -1.0 line means the side's goals are reduced
        # by 1: win if d + l > 0, i.e. d > 1; push when d + l == 0, d == -l.
        if abs(l - round(l)) < 1e-9:
            win = sum(p for d, p in dist.items() if d + l > 0)
            push = dist.get(int(round(-l)), 0.0)
            return win, push
        return sum(p for d, p in dist.items() if d + l > 0), 0.0
    l1, l2 = _split_quarter(line)
    w1, p1 = _half(l1)
    w2, p2 = _half(l2)
    return (w1, p1) if l1 == l2 else (0.5 * (w1 + w2), 0.5 * (p1 + p2))


def count_means(feats, family):
    """(mu_home, mu_away) for a count family (design step 3).

    ORACLE ``count_means`` (hfpts_stats_story.py:346-361): shrunk
    own-"for" x opponent-"against" / league rate; missing "against" =
    league rate (an average opponent). Corners shrink with n/(n+12),
    others n/(n+6).

    SINGLE SHRINK OWNER (lane 4459 audit): this function is the single
    shrink owner for count rates in the selector pricing chain. The
    adapter ships raw rates with per-family n, build_features does not
    shrink, and corners sources enter raw. The one shrink happens
    here, and the effective raw weight n/(n+k) is stamped on the
    counts record so the next audit reads it instead of recomputing
    hidden layers. Before this repair the chain shrank three times
    and this docstring claimed the opposite of the code.

    P2 SERIAL-CORRELATION TERM (Yip et al. 2021 -- the paper's varying
    shape parameter): when the caller supplies a per-match count sequence
    (``feats["counts"][family]["seq_home"]`` / ``seq_away``), the lag-1
    autocorrelation of the sequence measures clustering. Positive serial
    correlation means the rate was accumulated in bursts -- the effective
    sample size is smaller, so the shrink constant k is inflated and the
    rate is pulled harder toward the league mean. A rate earned evenly
    across matches and a rate accumulated in one or two burst matches
    therefore get DIFFERENT lambdas. This uses ONLY the count sequence,
    never the scoreline/game state -- the P6 game-state adjustment (D4,
    Slice C) happens upstream in build_features, before count_means sees
    the rates, and is recorded on ``feats["counts"][family]`` as
    ``state_adj_home`` / ``state_adj_away``.
    """
    c = feats["counts"][family]
    lg = LEAGUE_DEFAULTS[family]
    # Shrink the "for" rates toward the league mean by sample size.
    k = 12 if family == "corners" else 6

    def _k_for(side):
        seq = c.get("seq_%s" % side)
        rho1 = serial_correlation(seq) if seq else 0.0
        # rho1 in [-1, 1]; positive clustering inflates k (more shrinkage).
        k_eff = k / max(0.25, 1.0 - max(0.0, rho1))
        return k_eff, rho1
    k_h, rho_h = _k_for("home")
    k_a, rho_a = _k_for("away")
    fh = shrunk_rate(c["home"], c["n_home"], lg, k=k_h)
    fa = shrunk_rate(c["away"], c["n_away"], lg, k=k_a)
    # Stamp the single shrink so its weight is readable on the record.
    c["shrink_owner"] = "count_means"
    c["k_home"] = k_h
    c["k_away"] = k_a
    c["raw_weight_home"] = c["n_home"] / (c["n_home"] + k_h)
    c["raw_weight_away"] = c["n_away"] / (c["n_away"] + k_a)
    # "Against" rates are not in the packet as a separate field; the
    # opponent's conceded count rate is approximated by the opponent's own
    # "for" rate mirrored through the league mean (recorded assumption --
    # see findings B1-F5). When enrichment supplies against-rates, the
    # caller passes them in feats["counts"][family]["against_home"] etc.
    # Lane 4459: a supplied against rate shrinks symmetrically at the
    # same family k when its n travels with it. Supplied without n it
    # is refused to the league mean and stamped, never divided
    # unshrunk while the for side shrinks.
    def _against(key, n_key):
        value = c.get(key)
        if value is None:
            return lg, "league_mean_labelled"
        n = c.get(n_key)
        if not n:
            return lg, "refused_n_missing"
        return shrunk_rate(value, n, lg, k=k), "shrunk_same_k"
    ah_against, ah_label = _against("against_home", "n_against_home")
    aa_against, aa_label = _against("against_away", "n_against_away")
    c["against_shrink"] = ah_label if ah_label == aa_label else (
        "home:%s away:%s" % (ah_label, aa_label))
    mu_home = fh * ah_against / lg
    mu_away = fa * aa_against / lg
    return max(0.05, mu_home), max(0.05, mu_away)


def serial_correlation(seq):
    """Lag-1 autocorrelation of a per-match count sequence.

    The P2 serial-correlation term: corners arrive in batches with serial
    clustering (Yip et al. 2021). Returns 0.0 for sequences shorter than
    3 or with zero variance. Positive values mean burst/clustered counts.
    """
    if not seq or len(seq) < 3:
        return 0.0
    xs = [float(v) for v in seq]
    mean = sum(xs) / len(xs)
    num = sum((xs[i] - mean) * (xs[i - 1] - mean)
              for i in range(1, len(xs)))
    den = sum((x - mean) ** 2 for x in xs)
    if den <= 0:
        return 0.0
    return clip(num / den, -1.0, 1.0)


def fit_variance_ratio(totals):
    """Sample variance/mean of a league's historical count totals.

    P2 first-step diagnostic: the check that overdispersion is real on
    GOAT AI's own leagues. ``totals`` is a list of per-match totals for
    one league (corners, or any count family). Returns the measured VR,
    or None when the sample is too small (< 30 matches -- never fit on
    noise). The fitted VR replaces CORNERS_VR_START per league; the
    paper's 1.1856 is a starting value only, never an imported parameter.
    """
    if not totals or len(totals) < 30:
        return None
    xs = [float(v) for v in totals]
    mean = sum(xs) / len(xs)
    if mean <= 0:
        return None
    var = sum((x - mean) ** 2 for x in xs) / (len(xs) - 1)
    return var / mean


def geometric_poisson_pmf(k, mu, var_ratio):
    """P\u00f3lya-Aeppli (geometric-Poisson) pmf -- P2 step 2.

    Compound Poisson: cluster count M ~ Poisson(lambda_c), cluster size
    S ~ Geometric(theta) on {1, 2, ...}. Mean mu = lambda_c / theta;
    variance ratio VR = (2 - theta) / theta, so theta = 2 / (VR + 1) and
    lambda_c = mu * theta. The pmf is computed by Panjer recursion
    (exact, no simulation): f(0) = exp(-lambda_c);
    f(x) = sum_{y=1..x} (lambda_c * y / x) * g_y * f(x - y), where
    g_y = theta * (1 - theta)^(y-1). For VR -> 1 (theta -> 1) this
    collapses to Poisson. Validated against the NB on scored corners by
    compare_count_models; the Bayesian hierarchical fit of the shape
    parameter is the 30-day-gate refinement.
    """
    if mu <= 0:
        return 1.0 if k == 0 else 0.0
    vr = max(var_ratio, 1.0001)
    theta = 2.0 / (vr + 1.0)
    lam_c = mu * theta
    # Panjer recursion up to k.
    f = [0.0] * (k + 1)
    f[0] = math.exp(-lam_c)
    g = [0.0] * (k + 1)
    for y in range(1, k + 1):
        g[y] = theta * ((1.0 - theta) ** (y - 1))
    for x in range(1, k + 1):
        s = 0.0
        for y in range(1, x + 1):
            s += (lam_c * y / x) * g[y] * f[x - y]
        f[x] = s
    return f[k]


def count_distribution(mu_home, mu_away, family, cap=40, model=None,
                       var_ratio=None):
    """Total-count distribution as the convolution of two count pmfs.

    P2 (approved 1 Dec 2026 ~19:50 WAT): Yip et al. 2021
    (arXiv:2112.13001) -- corners arrive in batches with serial
    clustering; geometric-Poisson / compound Poisson beats Poisson
    (variance/mean 1.1856 vs goals 1.0396). ``model`` selects the count
    law: "nb" (step 1, live default -- the gamma-mixed Poisson with
    Yip's measured variance ratio), "geo_poisson" (step 2, P\u00f3lya-Aeppli
    compound Poisson, validated on scored corners), "poisson" (the
    baseline the comparison must beat). ``var_ratio`` overrides the
    per-family default -- pass the per-league fitted value from
    fit_variance_ratio() when GOAT AI's own data supplies one.
    """
    vr = var_ratio or COUNT_VARIANCE_RATIO[family]
    model = model or COUNT_MODEL
    if model == "poisson":
        pmf = lambda kk, mu: poisson_pmf(kk, mu)
    elif model == "geo_poisson":
        pmf = lambda kk, mu: geometric_poisson_pmf(kk, mu, vr)
    else:
        pmf = lambda kk, mu: nb_pmf(kk, mu, vr)
    ph = [pmf(k, mu_home) for k in range(cap + 1)]
    pa = [pmf(k, mu_away) for k in range(cap + 1)]
    tot = [0.0] * (2 * cap + 1)
    for i, x in enumerate(ph):
        for j, y in enumerate(pa):
            tot[i + j] += x * y
    s = sum(tot)
    return [v / s for v in tot]


def blend_corners_with_market(mu_model, mu_market, w=CORNERS_MARKET_BLEND_W):
    """Blend the model corner total toward the market-implied total.

    P2 cross-market input: mu_final = (1-w) * mu_model + w * mu_market,
    w = 0.20. Returns (mu_final, {"mu_model", "mu_market", "w"}).
    When mu_market is None the model value stands unchanged.
    """
    if mu_market is None:
        return mu_model, {"mu_model": mu_model, "mu_market": None, "w": 0.0}
    mu_final = (1.0 - w) * mu_model + w * mu_market
    return mu_final, {"mu_model": mu_model, "mu_market": mu_market, "w": w}


def compare_count_models(scored_legs):
    """P2 test gate: log-loss of NB / geo-Poisson vs plain Poisson on
    scored corner legs, same fixtures.

    ``scored_legs``: iterable of {"mu_home", "mu_away", "line",
    "outcome_total": int, "side": "over"|"under", "var_ratio": float,
    "family": str}. Returns {model: {"logloss": float, "n": int},
    "nb_wins": bool, "geo_wins": bool, "tail_win": {...}} where the tail
    split reports log-loss on high-count legs (total >= 13) separately --
    the paper's win is expected to concentrate in the tails. A model
    wins only on the scored GOAT AI data, never by assertion.
    """
    models = ("poisson", "nb", "geo_poisson")
    acc = {m: [0.0, 0] for m in models}
    tail = {m: [0.0, 0] for m in models}
    for row in scored_legs:
        fam = row.get("family", "corners")
        vr = row.get("var_ratio") or COUNT_VARIANCE_RATIO[fam]
        line = row["line"]
        total = row["outcome_total"]
        won = (total > line) if row.get("side", "over") == "over" else (total < line)
        for m in models:
            dist = count_distribution(row["mu_home"], row["mu_away"], fam,
                                      model=m, var_ratio=vr)
            p_win, _push = price_count_over_under(dist, line, row.get("side", "over"))
            p = p_win if won else (1.0 - p_win)
            ll = -math.log(max(p, 1e-12))
            acc[m][0] += ll
            acc[m][1] += 1
            if total >= 13:
                tail[m][0] += ll
                tail[m][1] += 1
    out = {}
    for m in models:
        tot, n = acc[m]
        ttot, tn = tail[m]
        out[m] = {"logloss": (tot / n if n else None), "n": n,
                  "tail_logloss": (ttot / tn if tn else None), "tail_n": tn}
    losses = {m: out[m]["logloss"] for m in models if out[m]["logloss"] is not None}
    out["nb_wins"] = bool(losses and losses.get("nb") is not None
                          and losses["nb"] == min(losses.values()))
    out["geo_wins"] = bool(losses and losses.get("geo_poisson") is not None
                           and losses["geo_poisson"] == min(losses.values()))
    return out


def price_count_over_under(dist, line, side="over"):
    """(p_win, p_push) for a count Over/Under line from a total distribution."""
    def _half(l):
        if abs(l - round(l)) < 1e-9:
            li = int(round(l))
            win = sum(p for t, p in enumerate(dist)
                      if (t > li if side == "over" else t < li))
            return win, dist[li] if li < len(dist) else 0.0
        return sum(p for t, p in enumerate(dist)
                   if (t > l if side == "over" else t < l)), 0.0
    l1, l2 = _split_quarter(line)
    w1, p1 = _half(l1)
    w2, p2 = _half(l2)
    return (w1, p1) if l1 == l2 else (0.5 * (w1 + w2), 0.5 * (p1 + p2))


# --- Exact goal-count variants (24 Dec 2026 all-markets arms B) ---
# Goal Bounds, Excluded Goals, Exact Goals, Multigoals, Goal Range
# and Odd/Even all settle on one count: goals in a scope. The scope
# is a period (full time, first half, second half) and a side (match
# total, home, away). Full-time scopes are marginals of the score
# grid. Half scopes are marginals of the half tensor, which is the
# same grid split by the first-half share. No other basis is used,
# and a name that is not a goals count returns no scope at all, so a
# corners or cards count can never be priced as goals.

_NON_GOAL_COUNT_WORDS = (
    "corner", "card", "booking", "shot", "foul", "offside",
    "throw-in", "substitution", "goal kick", "tackle", "save",
    "player", "sending off")


def goal_count_scope(market_name):
    """(period, side) for a goals-count market name, or None.

    Period is "ft", "h1" or "h2". Side is "total", "home" or
    "away". Half-time spellings ("HT Home Total Odd/Even") are the
    first half. A non-goals count market returns None.
    """
    name = " ".join(str(market_name or "").strip().lower().split())
    if not name or any(word in name for word in _NON_GOAL_COUNT_WORDS):
        return None
    if ("1st half" in name or "first half" in name
            or "half-time" in name or "halftime" in name
            or name.startswith("ht ") or " ht " in name):
        period = "h1"
    elif "2nd half" in name or "second half" in name:
        period = "h2"
    else:
        period = "ft"
    if "home" in name:
        side = "home"
    elif "away" in name:
        side = "away"
    else:
        side = "total"
    return period, side


def goal_count_distribution(grid, market_name, h1_share=None):
    """{count: probability} for the market scope, or None.

    Full time reads the score grid marginal. A half reads the half
    tensor marginal at the caller's first-half share, defaulting to
    the selector default share. The distribution sums to one.
    """
    scope = goal_count_scope(market_name)
    if scope is None or not grid:
        return None
    period, side = scope
    dist = {}
    if period == "ft":
        for h, row in enumerate(grid):
            for a, p in enumerate(row):
                count = h + a if side == "total" else (
                    h if side == "home" else a)
                dist[count] = dist.get(count, 0.0) + p
    else:
        share = H1_SHARE if h1_share is None else h1_share
        for (h1, a1, h2, a2), p in half_tensor(grid, share).items():
            if period == "h1":
                count = h1 + a1 if side == "total" else (
                    h1 if side == "home" else a1)
            else:
                count = h2 + a2 if side == "total" else (
                    h2 if side == "home" else a2)
            dist[count] = dist.get(count, 0.0) + p
    total = sum(dist.values())
    if total <= 0:
        return None
    return {count: p / total for count, p in sorted(dist.items())}


def goal_count_outcome_probability(dist, family, outcome):
    """Win probability of one exact-count outcome, or None.

    Settlement shapes, all win or lose with no push:
    - exact and goal bounds: "2" is exactly two, "3+" is at least
      three, "1-3" is one to three, "1-5+" is at least one (the
      range runs into the open tail), "No goal" is exactly zero.
    - excluded: "2" is not exactly two, "5+" is not five or more,
      which settles as four or fewer.
    - odd or even: parity of the scope count.
    An outcome shape outside this set returns None. It is named
    unmodeled by the caller, never guessed.
    """
    if not dist:
        return None
    label = " ".join(str(outcome or "").strip().lower().split())
    if family == "odd_even":
        if label not in ("odd", "even"):
            return None
        want = 1 if label == "odd" else 0
        return sum(p for count, p in dist.items()
                   if count % 2 == want)
    if label == "no goal":
        return dist.get(0, 0.0)
    try:
        if family == "excluded_number_of_goals":
            if label.endswith("+"):
                tail = int(label[:-1])
                return sum(p for count, p in dist.items()
                           if count < tail)
            exact = int(label)
            return 1.0 - dist.get(exact, 0.0)
        if "-" in label:
            lo_text, hi_text = label.split("-", 1)
            lo = int(lo_text)
            if hi_text.endswith("+"):
                int(hi_text[:-1])
                return sum(p for count, p in dist.items()
                           if count >= lo)
            hi = int(hi_text)
            if hi < lo:
                return None
            return sum(p for count, p in dist.items()
                       if lo <= count <= hi)
        if label.endswith("+"):
            tail = int(label[:-1])
            return sum(p for count, p in dist.items()
                       if count >= tail)
        return dist.get(int(label), 0.0)
    except ValueError:
        return None
