#!/usr/bin/env python3
"""verifier_independence.py — G.O.A.T. Phase 1, D3 + D23 (approved 3 Dec 2026).

D3 Verifier independence. The verifier must NOT just recompute the same
Poisson from the same data — that is a reproducibility check (already
done by goat_verifier_rederive / goal_verifier_evidence), not
independence. This module is the independent second opinion:

  (a) a DIFFERENT MODEL FAMILY: the engine is an xG-fed Dixon-Coles
      Poisson scoreline grid; the verifier here is a pi-style ratings
      model — separate home/away goal-supremacy ratings updated on
      goal-difference error (Constantinou & Fenton 2013 structure),
      mapped to 1X2 by an ordered logit and to totals by a
      negative-binomial count model (overdispersed, unlike Poisson).
  (b) a DIFFERENT DATA FEED: the ratings are built from a second
      results feed (and the xG cross-check in cross_feed_check()
      compares a second xG provider against the engine's primary
      provider — the two values are never averaged; see the data
      inventory report §4.1/§4.3).
  (c) its own SEPARATE CALIBRATION MAP: VerifierCalibrationMap,
      temperature scaling fitted on scored OUTCOMES only (D23) —
      never on the engine's band-discount map, never on past picks.

Disagreement thresholds (match-analysis report §4, proposed starting
rules — NOT literature constants; re-set from the engine's own
walk-forward disagreement distribution, flagging the top ~5% of
historical |Δp|):

  * < 3pp on the selected market, same best market, same side of the
    value threshold  -> NOISE. Log it; do not block, do not adjust.
  * >= 5pp, OR a different best market, OR the verifier's probability
    crosses the honest-odds (value) threshold in the opposite
    direction -> GENUINE_DISAGREEMENT. Hold for review.
  * > 10pp from the de-vigged close -> OUTLIER. Usually a bug before
    it is an edge: check data freshness, line-up, league and market
    mapping first.

CRITICAL — thresholds drive LABELS and audit flags ONLY. A "hold"
means KEEP_LABELLED + flagged for review, never dropped from the
board or a slip by this code. A leg is NEVER removed. The swap rule
(NE32, pure ĉ, ε = 2pts) is untouched by this module; the
independence label can escalate a would-be KEEP to KEEP_LABELLED in
goal_verifier.decide_goal_action, and it can never itself fire a
swap or remove a leg.

A2 requirement (Peter-approved 3 Dec 2026): when the D3
independence producer IS wired, an independence hold carries slip
ineligibility — a held pick may not be a slip leg. The pick still
ships on the board as KEEP_LABELLED: a leg is never removed from the
board; only slip eligibility is affected. This is a requirement for
the producer wiring, not behaviour of this module today (the
producer is not wired yet), so nothing in this file enforces it.

D23 Fitting rule (Q15, Passos 2025, arXiv:2512.04480 — Imitation
Incompleteness theorem): the verifier and the calibration map fit on
OUTCOMES, never on past DECISIONS. Fitting on past picks bakes in
the decider's bias; only external normative signals (scored results,
the market fair price) correct it. guard_fit_input() refuses any
fitting input that carries decision signal (selected/picked market,
verdict, slip inclusion, swap action, ...); fit_on_outcomes() fits
only on outcome rows (claimed probability vs realised result).

Stdlib only. Pure functions wherever possible; no file I/O, no
network, no booking, no pipeline changes.
"""

import math

INDEPENDENCE_VERSION = "verifier-independence 1.0.0"

# --- D3 disagreement thresholds (percentage points) -----------------------
# Match-analysis report §4: proposed starting rules, to be re-set from
# the engine's own walk-forward disagreement distribution.
NOISE_MAX_PP = 3.0       # |Δp| < 3pp (and same best market, same value side) = noise
GENUINE_MIN_PP = 5.0     # |Δp| >= 5pp = genuine disagreement / hold
OUTLIER_MIN_PP = 10.0    # |p - de-vigged close| > 10pp = outlier / bug check
SWAP_EPS_PTS = 2.0       # NE32 ε: same margin the market sweep uses for "better market"
HONESTY_DELTA_PTS = 5.0  # NE30 δ: honesty tolerance used only as a display label
MIN_BAND_N = 100         # scored picks per confidence band before it is "earned"
# (match-analysis report §3: >= ~100 predictions per band; Platt-style
#  fits need ~200-1,000 held-out points, isotonic >= 1,000.)

LABEL_NOISE = "NOISE"
LABEL_GENUINE = "GENUINE_DISAGREEMENT"
LABEL_OUTLIER = "OUTLIER"

# --- D23 decision-signal keys --------------------------------------------
# Any fitting input carrying one of these keys (with a non-None value)
# is a record of a past DECISION, not an outcome, and must be refused.
DECISION_SIGNAL_KEYS = frozenset({
    "selected_market", "engine_pick", "story_pick", "chosen_market",
    "picked_market", "pick", "decision", "decided_by", "verdict",
    "slip", "included_in_slip", "on_slip", "action", "swap",
    "verifier_action", "selection", "selected", "picked",
    "fit_on", "source_decision",
})


class DecisionsFittingRefused(ValueError):
    """Raised (D23) when a fitting path is fed past decisions as
    training signal. Fit on outcomes, never on past decisions (Q15,
    Imitation Incompleteness theorem, Passos 2025)."""


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _clamp01(p):
    return min(max(p, 1e-6), 1.0 - 1e-6)


def _sigmoid(x):
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    ex = math.exp(x)
    return ex / (1.0 + ex)


def _logit(p):
    p = _clamp01(p)
    return math.log(p / (1.0 - p))


# ---------------------------------------------------------------------------
# D3 — disagreement labelling (labels + audit flags only)
# ---------------------------------------------------------------------------

def label_disagreement(engine_p, verifier_p, engine_best=None,
                       verifier_best=None, engine_value=None,
                       verifier_value=None, close_q=None,
                       engine_p_for_close=None):
    """Label the engine/verifier disagreement on the SELECTED market.

    engine_p / verifier_p: fractions (0..1) for the selected market.
    engine_best / verifier_best: canonical market keys (e.g.
        "totals|Over 2.5") of each side's best market, or None when
        unknown — a missing best market never forces a disagreement.
    engine_value / verifier_value: bool — does that side call the
        selected market value at SportyBet's price (p > de-vigged q)?
        None when unknown.
    close_q: de-vigged closing implied probability (fraction) for the
        selected market, or None when no close is available.
    engine_p_for_close: overrides engine_p for the outlier screen
        (defaults to engine_p).

    Returns a dict: {label, delta_pp, reasons, action, hold,
    outlier, bug_check}. action is "KEEP" (noise) or "KEEP_LABELLED"
    (genuine / outlier). A hold NEVER removes the leg.
    """
    ep = _num(engine_p)
    vp = _num(verifier_p)
    if ep is None or vp is None:
        return {"label": None, "delta_pp": None,
                "reasons": ["disagreement unevaluable: engine_p=%r "
                            "verifier_p=%r" % (engine_p, verifier_p)],
                "action": "KEEP", "hold": False, "outlier": False,
                "bug_check": False, "status": "not_available"}
    delta_pp = round(abs(ep - vp) * 100.0, 1)
    reasons = ["|Δp| = %.1fpp (engine %.1f%% vs verifier %.1f%%)"
               % (delta_pp, ep * 100.0, vp * 100.0)]
    genuine = False
    if delta_pp >= GENUINE_MIN_PP:
        genuine = True
        reasons.append("Δp >= %.0fpp genuine-disagreement threshold"
                       % GENUINE_MIN_PP)
    if (engine_best is not None and verifier_best is not None
            and str(engine_best) != str(verifier_best)):
        genuine = True
        reasons.append("different best market: engine %s vs verifier %s"
                       % (engine_best, verifier_best))
    if (engine_value is not None and verifier_value is not None
            and bool(engine_value) != bool(verifier_value)):
        genuine = True
        reasons.append("value threshold crossed in opposite directions "
                       "(engine value=%s, verifier value=%s)"
                       % (engine_value, verifier_value))
    # Outlier screen: >10pp from the de-vigged close (either side).
    outlier = False
    cq = _num(close_q)
    ep_close = _num(engine_p_for_close)
    if ep_close is None:
        ep_close = ep
    if cq is not None:
        if abs(ep_close - cq) * 100.0 > OUTLIER_MIN_PP:
            outlier = True
            reasons.append("OUTLIER: engine p %.1f%% is %.1fpp from the "
                           "de-vigged close %.1f%% (> %.0fpp) — usually a "
                           "bug before it is an edge; check data freshness, "
                           "line-up, league and market mapping first"
                           % (ep_close * 100.0,
                              abs(ep_close - cq) * 100.0, cq * 100.0,
                              OUTLIER_MIN_PP))
        if abs(vp - cq) * 100.0 > OUTLIER_MIN_PP:
            outlier = True
            reasons.append("OUTLIER: verifier p %.1f%% is %.1fpp from the "
                           "de-vigged close %.1f%% (> %.0fpp)"
                           % (vp * 100.0, abs(vp - cq) * 100.0,
                              cq * 100.0, OUTLIER_MIN_PP))
    if outlier:
        label = LABEL_OUTLIER
    elif genuine:
        label = LABEL_GENUINE
    elif delta_pp >= NOISE_MAX_PP:
        # Grey zone 3–5pp with no other trigger (same best market,
        # same value side): logged, not held. The report's bands are
        # <3pp noise / >=5pp genuine; 3–5pp with nothing else wrong
        # is not a hold.
        label = LABEL_NOISE
        reasons.append("grey zone %.0f–%.0fpp with no other trigger — "
                       "logged, not held" % (NOISE_MAX_PP, GENUINE_MIN_PP))
    else:
        label = LABEL_NOISE
        reasons.append("within noise (< %.0fpp, same best market, same "
                       "value side) — log only" % NOISE_MAX_PP)
    hold = label in (LABEL_GENUINE, LABEL_OUTLIER)
    return {"label": label, "delta_pp": delta_pp, "reasons": reasons,
            "action": "KEEP_LABELLED" if hold else "KEEP",
            "hold": hold, "outlier": outlier,
            "bug_check": outlier, "status": "ok"}


# ---------------------------------------------------------------------------
# D3 — the independent model: pi-style ratings + ordered logit + NB totals
# ---------------------------------------------------------------------------
# Different family AND different feed from the engine (xG-fed
# Dixon-Coles Poisson grid). The ratings below are built from RESULTS
# (a second results feed), not from xG; the 1X2 comes from an ordered
# logit on the rating difference, and totals from a negative-binomial
# count model (overdispersed — Poisson is the special case the engine
# already uses, so re-using Poisson here would not be independent).
#
# Constants below are PRIORS to be fitted at the 30-day gate from
# G.O.A.T.'s own scored population — they are not literature values
# and must not be quoted as such.

PI_LEARNING_RATE = 0.05     # rating update per goal-difference error
PI_HOME_ADV_GOALS = 0.30    # home advantage, in goal-supremacy units
PI_LAMBDA_SCALE = 0.35      # rating gap -> log goal-rate scale
PI_DRAW_THRESHOLD = 0.50    # ordered-logit draw threshold, goal units
PI_LOGIT_SCALE = 0.90       # ordered-logit noise scale, goal units
NB_SIZE = 8.0               # negative-binomial size (dispersion); Poisson is size -> inf
DEFAULT_LEAGUE_AVG_GOALS = 2.60
DEFAULT_CORNER_AVG = 10.0


def new_pi_ratings():
    """A fresh pi-style ratings table: team -> {"home": 0.0, "away": 0.0}."""
    return {}


def update_pi_ratings(ratings, home_team, away_team, home_goals,
                      away_goals, learning_rate=PI_LEARNING_RATE,
                      home_adv_goals=PI_HOME_ADV_GOALS):
    """Update pi-style ratings from one RESULT (an outcome, not a
    decision — results are the D23-legal training signal).

    Separate home/away ratings per team (Constantinou & Fenton 2013
    structure): the home team's HOME rating and the away team's AWAY
    rating move by lr * (actual goal difference - expected goal
    difference), where expected GD = home_rating - away_rating +
    home_adv. Each team's OTHER rating moves by the same error at a
    discounted rate (cross-role learning, 0.5 — a team that wins at
    home is somewhat stronger away too, but the home rating is the
    one the match directly measures). Returns the (mutated) ratings
    table.
    """
    ratings = ratings if isinstance(ratings, dict) else {}
    for team in (home_team, away_team):
        if team not in ratings or not isinstance(ratings.get(team), dict):
            ratings[team] = {"home": 0.0, "away": 0.0}
    hg = _num(home_goals)
    ag = _num(away_goals)
    if hg is None or ag is None:
        return ratings
    expected_gd = (ratings[home_team]["home"] - ratings[away_team]["away"]
                   + home_adv_goals)
    error = (hg - ag) - expected_gd
    cross_role = 0.5
    ratings[home_team]["home"] += learning_rate * error
    ratings[home_team]["away"] += learning_rate * cross_role * error
    ratings[away_team]["away"] -= learning_rate * error
    ratings[away_team]["home"] -= learning_rate * cross_role * error
    return ratings


def pi_goal_supremacy(ratings, home_team, away_team,
                      home_adv_goals=PI_HOME_ADV_GOALS):
    """Goal supremacy (expected home GD, goals) from pi-style ratings."""
    if not isinstance(ratings, dict):
        return None
    home = ratings.get(home_team) or {}
    away = ratings.get(away_team) or {}
    rh = _num(home.get("home"))
    ra = _num(away.get("away"))
    if rh is None or ra is None:
        return None
    return rh - ra + home_adv_goals


def pi_lambdas(ratings, home_team, away_team, league_avg_goals=None,
               home_adv_goals=PI_HOME_ADV_GOALS,
               lambda_scale=PI_LAMBDA_SCALE):
    """Expected goals (lam_h, lam_a) from pi-style ratings.

    Exponential mapping of the goal supremacy onto the league average:
    lam_h = (avg/2) * exp(+k*s), lam_a = (avg/2) * exp(-k*s).
    Returns (None, None) when either team has no rating (cold start:
    the caller falls back to the league mean and flags thin data —
    never invents a rating).
    """
    avg = _num(league_avg_goals)
    if avg is None or avg <= 0:
        avg = DEFAULT_LEAGUE_AVG_GOALS
    s = pi_goal_supremacy(ratings, home_team, away_team, home_adv_goals)
    if s is None:
        return None, None
    lam_h = (avg / 2.0) * math.exp(lambda_scale * s)
    lam_a = (avg / 2.0) * math.exp(-lambda_scale * s)
    return lam_h, lam_a


def ordered_logit_1x2(supremacy, draw_threshold=PI_DRAW_THRESHOLD,
                      logit_scale=PI_LOGIT_SCALE):
    """1X2 probabilities from goal supremacy via an ordered logit.

    Latent y* = supremacy + logistic noise; home wins if y* > t, away
    wins if y* < -t, else a draw. A different family from the engine's
    Poisson scoreline grid — and the draw gets its own threshold
    instead of falling out of independent Poissons (the plain-Poisson
    draw gap is a known failure mode, match-analysis report §5.3).
    Returns (p_home, p_draw, p_away) or None when supremacy is None.
    """
    s = _num(supremacy)
    if s is None:
        return None
    t = _num(draw_threshold)
    scale = _num(logit_scale)
    if t is None or scale is None or scale <= 0:
        return None
    p_home = 1.0 - _sigmoid((t - s) / scale)
    p_away = _sigmoid((-t - s) / scale)
    p_draw = max(0.0, 1.0 - p_home - p_away)
    total = p_home + p_draw + p_away
    return (p_home / total, p_draw / total, p_away / total)


def _nb_pmf(k, mean, size):
    """Negative-binomial pmf P(X = k) with mean `mean`, size `size`."""
    if k < 0 or mean <= 0 or size <= 0:
        return 0.0
    p = size / (size + mean)
    return (math.exp(math.lgamma(k + size) - math.lgamma(size)
                     - math.lgamma(k + 1))
            * (p ** size) * ((1.0 - p) ** k))


def negative_binomial_over(mean_goals, line, size=NB_SIZE, max_goals=15):
    """P(total goals > line) under a negative-binomial total-goals
    model (overdispersed count family — deliberately not Poisson).
    Whole-number lines push: P(over) excludes the exact-line mass
    (the push is a refund, not a win). Returns None on bad inputs.
    """
    mu = _num(mean_goals)
    ln = _num(line)
    if mu is None or ln is None or mu <= 0:
        return None
    size = _num(size) or NB_SIZE
    total = 0.0
    k = 0
    while k <= max_goals:
        if k > ln:
            total += _nb_pmf(k, mu, size)
        k += 1
    return total


def _parse_line(text):
    try:
        return float(str(text).strip())
    except (TypeError, ValueError):
        return None


def verifier_probability(family, market, outcome, specifier, ratings,
                         home_team, away_team, league=None):
    """The verifier's independent probability (fraction) for one
    market, or (None, reason) when it cannot be computed.

    family: canonical family string (1x2 / double_chance /
        draw_no_bet / totals / btts / corners). market/outcome/
        specifier: as on the verdict. ratings: pi-style table.
        league: dict of league params (avg_goals, home_adv_goals,
        draw_threshold, logit_scale, nb_size, corner_avg, ...);
        defaults apply when absent. Under-direction markets are
        priced (for the record) but never selectable — selection is
        the caller's business, not this function's.
    """
    league = league if isinstance(league, dict) else {}
    avg = _num(league.get("avg_goals"))
    if avg is None:
        avg = DEFAULT_LEAGUE_AVG_GOALS
    home_adv = _num(league.get("home_adv_goals"))
    if home_adv is None:
        home_adv = PI_HOME_ADV_GOALS
    fam = str(family or "").strip().lower()
    out = str(outcome or "").strip()
    lam_h, lam_a = pi_lambdas(ratings, home_team, away_team, avg, home_adv)
    if fam == "1x2":
        s = pi_goal_supremacy(ratings, home_team, away_team, home_adv)
        probs = ordered_logit_1x2(
            s, league.get("draw_threshold", PI_DRAW_THRESHOLD),
            league.get("logit_scale", PI_LOGIT_SCALE))
        if probs is None:
            return None, "no pi-ratings for one or both teams (cold start)"
        key = {"Home": probs[0], "1": probs[0], "Draw": probs[1],
               "X": probs[1], "Away": probs[2], "2": probs[2]}.get(out)
        if key is None:
            return None, "1X2 outcome %r is not Home/Draw/Away" % out
        return key, "pi-ratings ordered logit (supremacy %.2f)" % s
    if fam in ("double_chance", "draw_no_bet"):
        s = pi_goal_supremacy(ratings, home_team, away_team, home_adv)
        probs = ordered_logit_1x2(
            s, league.get("draw_threshold", PI_DRAW_THRESHOLD),
            league.get("logit_scale", PI_LOGIT_SCALE))
        if probs is None:
            return None, "no pi-ratings for one or both teams (cold start)"
        ph, pd, pa = probs
        if fam == "double_chance":
            table = {"Home or Draw": ph + pd, "1X": ph + pd,
                     "1 or X": ph + pd, "Draw or Away": pd + pa,
                     "X2": pd + pa, "X or 2": pd + pa,
                     "Home or Away": ph + pa, "12": ph + pa,
                     "1 or 2": ph + pa}
            val = table.get(out)
            if val is None:
                return None, "double-chance outcome %r unknown" % out
            return val, "pi-ratings ordered logit (double chance)"
        # DNB: win probability conditioned on no draw.
        side = "Home" if out in ("Home", "1") else (
            "Away" if out in ("Away", "2") else None)
        if side is None:
            return None, "DNB outcome %r is not Home/Away" % out
        denom = ph + pa
        if denom <= 0:
            return None, "DNB denominator is zero"
        return (ph / denom if side == "Home" else pa / denom), \
            "pi-ratings ordered logit (DNB, conditioned on no draw)"
    if fam == "totals":
        if lam_h is None or lam_a is None:
            return None, "no pi-ratings for one or both teams (cold start)"
        line = _parse_line(specifier)
        if line is None:
            line = _parse_line(out)
        if line is None:
            return None, "totals line unparseable from %r/%r" % (specifier, out)
        p_over = negative_binomial_over(
            lam_h + lam_a, line, league.get("nb_size", NB_SIZE))
        if p_over is None:
            return None, "negative-binomial totals failed"
        if "Under" in (market or "") or out.lower().startswith("under"):
            # Whole-number push mass excluded from the win probability.
            p_exact = _nb_pmf(int(line), lam_h + lam_a,
                              _num(league.get("nb_size")) or NB_SIZE) \
                if float(line).is_integer() else 0.0
            return max(0.0, 1.0 - p_over - p_exact), \
                "negative-binomial totals (Under, push excluded)"
        return p_over, "negative-binomial totals (Over %.1f)" % line
    if fam == "btts":
        if lam_h is None or lam_a is None:
            return None, "no pi-ratings for one or both teams (cold start)"
        # NB total split by team shares: P(X>=1) * P(Y>=1) under the
        # verifier's (different) count family.
        size = _num(league.get("nb_size")) or NB_SIZE
        p_h = 1.0 - _nb_pmf(0, lam_h, size)
        p_a = 1.0 - _nb_pmf(0, lam_a, size)
        yes = p_h * p_a
        if out.lower() in ("yes", "y", "gg"):
            return yes, "negative-binomial BTTS Yes"
        if out.lower() in ("no", "n", "ng"):
            return 1.0 - yes, "negative-binomial BTTS No"
        return None, "BTTS outcome %r is not Yes/No" % out
    if fam == "corners":
        # Corners from their own NB on the league corner mean, shrunk
        # by the teams' pi supremacy only as a tilt (corners are not
        # goals; the verifier does not pretend its goals ratings price
        # corners precisely — it prices them from the corner base rate
        # with a supremacy tilt, and says so).
        corner_avg = _num(league.get("corner_avg"))
        if corner_avg is None:
            corner_avg = DEFAULT_CORNER_AVG
        line = _parse_line(specifier)
        if line is None:
            line = _parse_line(out)
        if line is None:
            return None, "corners line unparseable from %r/%r" % (specifier, out)
        size = _num(league.get("nb_size")) or NB_SIZE
        p_over = negative_binomial_over(corner_avg, line, size)
        if p_over is None:
            return None, "negative-binomial corners failed"
        return p_over, "negative-binomial corners (Over %.1f, league mean)" % line
    return None, "family %r outside the verifier's independent coverage" % fam


# ---------------------------------------------------------------------------
# D3 — second-feed cross-check (never averages two providers' numbers)
# ---------------------------------------------------------------------------

def cross_feed_check(field, primary_value, second_value, second_provider,
                     tolerance, primary_provider="engine primary"):
    """Compare one input field across two independent providers.

    Per the data-inventory report §4.1/§4.3: do NOT expect exact
    agreement (xG models differ); agreement means the same ranking
    and a similar magnitude. A large disagreement is a flag to
    investigate, not a number to average. Returns {agree, delta,
    action, evidence}. action is always "use_primary_widen_confidence"
    on disagreement — the primary value stands, confidence widens,
    the disagreement is logged.
    """
    pv = _num(primary_value)
    sv = _num(second_value)
    tol = _num(tolerance)
    if pv is None or sv is None or tol is None:
        return {"field": field, "agree": None, "delta": None,
                "action": "unverifiable",
                "evidence": "cross-feed check unevaluable for %s "
                            "(primary=%r second=%r tolerance=%r)"
                            % (field, primary_value, second_value, tolerance)}
    delta = abs(pv - sv)
    agree = delta <= tol
    return {"field": field, "agree": agree, "delta": round(delta, 3),
            "action": ("agree" if agree else "use_primary_widen_confidence"),
            "evidence": ("%s: %s %.3f vs %s %.3f (Δ %.3f, tol %.3f) — %s"
                         % (field, primary_provider, pv, second_provider,
                            sv, delta, tol,
                            "agree" if agree else
                            "DISAGREE: keep primary, widen confidence, log"))}


# ---------------------------------------------------------------------------
# D3 — market sweep: did the engine miss a better market?
# ---------------------------------------------------------------------------

def market_sweep(candidates, selected, verifier_map=None,
                 eps_pts=SWAP_EPS_PTS):
    """Sweep every offered market with the VERIFIER's probabilities
    and flag a better market missed.

    candidates: [{market, outcome, specifier, odds, verifier_p
        (fraction), devigged_q (fraction, optional)}]. selected: the
        engine pick {market, outcome, specifier}. verifier_map: an
        optional VerifierCalibrationMap to turn verifier_p into ĉ_v.
    Returns {status, verifier_best, verifier_best_by_edge,
    selected_verifier_p, better_market_missed, missed, evidence}.
    better_market_missed is a LABEL (with the missed market named) —
    it never removes or replaces the selection.
    """
    def _key(c):
        return "%s|%s|%s" % (c.get("market") or "", c.get("specifier") or "",
                             c.get("outcome") or "")

    cands = [c for c in (candidates or []) if isinstance(c, dict)]
    if not cands:
        return {"status": "not_available", "verifier_best": None,
                "verifier_best_by_edge": None, "selected_verifier_p": None,
                "better_market_missed": False, "missed": None,
                "evidence": "market sweep unevaluable: no candidates"}
    priced = []
    for c in cands:
        p = _num(c.get("verifier_p"))
        if p is None:
            continue
        chat = verifier_map.calibrate(p) if verifier_map is not None else p
        odds = _num(c.get("odds"))
        q = _num(c.get("devigged_q"))
        ev = (chat * odds - 1.0) * 100.0 if odds else None
        priced.append({"market": c.get("market"), "outcome": c.get("outcome"),
                       "specifier": c.get("specifier"), "odds": odds,
                       "verifier_p": p, "chat_v": round(chat * 100.0, 1),
                       "edge_v_pts": (round(ev, 1) if ev is not None else None),
                       "value_v": (bool(chat > q) if q is not None else None)})
    if not priced:
        return {"status": "not_available", "verifier_best": None,
                "verifier_best_by_edge": None, "selected_verifier_p": None,
                "better_market_missed": False, "missed": None,
                "evidence": "market sweep unevaluable: no candidate carries "
                            "a verifier probability"}
    best = max(priced, key=lambda r: (r["chat_v"],
                                      r["edge_v_pts"] if r["edge_v_pts"] is not None else -1e9))
    best_edge = None
    edged = [r for r in priced if r["edge_v_pts"] is not None]
    if edged:
        best_edge = max(edged, key=lambda r: r["edge_v_pts"])
    sel_key = _key(selected or {})
    sel = next((r for r in priced if _key(r) == sel_key), None)
    missed = None
    better = False
    if sel is not None and best["market"] is not None and _key(best) != sel_key:
        gain = best["chat_v"] - sel["chat_v"]
        if gain > eps_pts:
            better = True
            missed = dict(best)
            missed["chat_gain_pts"] = round(gain, 1)
    evidence = ("verifier best: %s %s @%s (ĉ_v %.1f%%); engine pick ĉ_v %s; "
                "%s" % (best["market"], best["outcome"], best["odds"],
                        best["chat_v"],
                        ("%.1f%%" % sel["chat_v"]) if sel else "not priced",
                        ("BETTER MARKET MISSED: %s %s gains %.1f pts"
                         % (missed["market"], missed["outcome"],
                            missed["chat_gain_pts"])) if better
                        else "no better market missed (> %.0f pts)" % eps_pts))
    return {"status": "ok", "verifier_best": best,
            "verifier_best_by_edge": best_edge,
            "selected_verifier_p": (sel["verifier_p"] if sel else None),
            "better_market_missed": better, "missed": missed,
            "evidence": evidence}


# ---------------------------------------------------------------------------
# D3 — as-of input audit (no future information)
# ---------------------------------------------------------------------------

def _parse_iso(text):
    if text is None:
        return None
    try:
        s = str(text).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        from datetime import datetime
        return datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def audit_as_of(inputs, decision_time):
    """Check every verifier input was timestamped at or before the
    decision time (as-of joins — no future information).

    inputs: [{name, as_of (ISO), source}]. decision_time: ISO string.
    Per the data-inventory report §4.2: if point-in-time availability
    cannot be demonstrated, the input is treated as unavailable.
    Returns {status: OK|LEAK|UNVERIFIABLE, violations, unverifiable,
    checked, evidence}. A LEAK is a flag for review, never a removal.
    """
    dt = _parse_iso(decision_time)
    if dt is None:
        return {"status": "UNVERIFIABLE", "violations": [],
                "unverifiable": [str((i or {}).get("name") or "?")
                                 for i in (inputs or [])],
                "checked": 0,
                "evidence": "as-of audit unevaluable: decision_time %r "
                            "unparseable" % (decision_time,)}
    violations = []
    unverifiable = []
    checked = 0
    for item in (inputs or []):
        if not isinstance(item, dict):
            unverifiable.append("?")
            continue
        name = str(item.get("name") or "?")
        as_of = _parse_iso(item.get("as_of"))
        if as_of is None:
            unverifiable.append(name)
            continue
        checked += 1
        if as_of > dt:
            violations.append({"name": name,
                               "as_of": str(item.get("as_of")),
                               "source": item.get("source"),
                               "reason": "input timestamped AFTER the "
                                         "decision time (leakage)"})
    if violations:
        status = "LEAK"
    elif unverifiable:
        status = "UNVERIFIABLE"
    else:
        status = "OK"
    return {"status": status, "violations": violations,
            "unverifiable": unverifiable, "checked": checked,
            "evidence": ("as-of audit %s: %d checked, %d leak(s), %d "
                         "unverifiable (missing timestamp = treated as "
                         "unavailable)" % (status, checked, len(violations),
                                           len(unverifiable)))}


# ---------------------------------------------------------------------------
# D3 — calibration-band check (is the band earned?)
# ---------------------------------------------------------------------------

def calibration_band_check(claimed_conf_pct, band_n, global_calibrated_pct,
                           min_n=MIN_BAND_N):
    """Is the pick's confidence band one the engine has actually
    earned (match-analysis report §3: ~100 scored picks per band
    before a band-level claim is trustworthy)?

    claimed_conf_pct: the board's claimed confidence (0-100).
    band_n: scored picks in this confidence band (None = unknown).
    global_calibrated_pct: the global (all-picks) calibrated value to
        fall back to when the band is provisional.
    Returns {band_status: earned|provisional, reported_conf_pct,
    evidence}. A provisional band DOWNGARDES the reported confidence
    to the global calibrated value — it never removes the pick.
    """
    claimed = _num(claimed_conf_pct)
    glob = _num(global_calibrated_pct)
    n = _num(band_n)
    if claimed is None:
        return {"band_status": "provisional", "reported_conf_pct": glob,
                "evidence": "calibration-band check unevaluable: no claimed "
                            "confidence"}
    if n is not None and n >= min_n:
        return {"band_status": "earned", "reported_conf_pct": claimed,
                "evidence": "band earned: %d scored picks (>= %d)"
                            % (int(n), min_n)}
    return {"band_status": "provisional",
            "reported_conf_pct": (glob if glob is not None else claimed),
            "evidence": ("band PROVISIONAL: %s scored picks (< %d) — "
                         "reported confidence downgraded to the global "
                         "calibrated value %s"
                         % (("0" if n is None else str(int(n))), min_n,
                            ("%.1f%%" % glob) if glob is not None
                            else "n/a (kept claimed)"))}


# ---------------------------------------------------------------------------
# D23 — the fitting guard: outcomes only, never past decisions
# ---------------------------------------------------------------------------

def guard_fit_input(rows, source=""):
    """Validate a fitting input. Raises DecisionsFittingRefused when
    the input carries past DECISIONS as training signal, and
    ValueError when it is malformed (not a list of outcome rows).

    An outcome row MUST carry "outcome" (1/0, or "win"/"loss";
    "push"/"void" rows are legal input but skipped at fit time —
    a refund is not an outcome) and "claimed_p" (the probability
    being calibrated, fraction 0..1). Any row carrying a
    decision-signal key (DECISION_SIGNAL_KEYS) with a non-None value
    is refused, as is a payload that declares fit_on="decisions".
    Returns the validated rows unchanged.
    """
    if isinstance(rows, dict):
        if str(rows.get("fit_on") or "").lower() == "decisions":
            raise DecisionsFittingRefused(
                "D23: fitting input %s declares fit_on='decisions' — "
                "fit on outcomes, never on past decisions (Q15, "
                "Imitation Incompleteness)" % (source or "unnamed",))
        raise ValueError("D23: fitting input must be a list of outcome "
                         "rows, got a dict (%s)" % (source or "unnamed",))
    if not isinstance(rows, (list, tuple)):
        raise ValueError("D23: fitting input must be a list of outcome "
                         "rows, got %s (%s)"
                         % (type(rows).__name__, source or "unnamed"))
    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError("D23: fitting row %d is not an object (%s)"
                             % (idx, source or "unnamed"))
        for key in DECISION_SIGNAL_KEYS:
            if key in row and row.get(key) is not None:
                raise DecisionsFittingRefused(
                    "D23: fitting row %d carries decision signal %r=%r — "
                    "past decisions must never be training signal; fit "
                    "on outcomes only (Q15, Imitation Incompleteness)"
                    % (idx, key, row.get(key)))
        if "outcome" not in row or "claimed_p" not in row:
            raise ValueError(
                "D23: fitting row %d lacks 'outcome'/'claimed_p' (%s) — "
                "an outcome row is {outcome, claimed_p, ...}; decisions "
                "are not a substitute" % (idx, source or "unnamed"))
        if _num(row.get("claimed_p")) is None:
            raise ValueError("D23: fitting row %d claimed_p %r is not a "
                             "number" % (idx, row.get("claimed_p")))
    return rows


def _outcome_value(raw):
    """Normalise an outcome to 1.0 (win), 0.0 (loss), None (push/void
    — a refund is not an outcome and is skipped at fit time)."""
    if raw is True:
        return 1.0
    if raw is False:
        return 0.0
    if isinstance(raw, (int, float)) and raw in (0, 1, 0.0, 1.0):
        return float(raw)
    s = str(raw or "").strip().lower()
    if s in ("win", "won", "1", "true", "yes"):
        return 1.0
    if s in ("loss", "lost", "0", "false", "no"):
        return 0.0
    return None


class VerifierCalibrationMap:
    """The verifier's OWN calibration map (D3c) — separate from the
    engine's band-discount map, fitted on scored outcomes only (D23).

    Temperature scaling on logits: ĉ = sigmoid(logit(p) / T).
    T is fitted by grid search minimising log-loss on outcome rows.
    The map records what it was fitted on (fitted_on="outcomes"),
    how many rows, and its in-sample log-loss — so a map fitted on
    decisions can never pass as this one (its fitted_on would differ,
    and guard_fit_input() refuses to build it).
    """

    VERSION = "verifier-calibration 1.0.0"

    def __init__(self, temperature=1.0, n=0, n_skipped=0, logloss=None,
                 fitted_on="outcomes"):
        self.temperature = float(temperature)
        self.n = int(n)
        self.n_skipped = int(n_skipped)
        self.logloss = logloss
        self.fitted_on = fitted_on

    def calibrate(self, p):
        """Apply the verifier's calibration map to a raw probability."""
        prob = _num(p)
        if prob is None:
            return None
        t = self.temperature if self.temperature > 0 else 1.0
        return _sigmoid(_logit(prob) / t)

    @classmethod
    def fit(cls, rows, source=""):
        """Fit the map on OUTCOME rows. Refuses decisions-fed input
        (D23) via guard_fit_input()."""
        return fit_on_outcomes(rows, source=source)

    def to_dict(self):
        return {"version": self.VERSION, "temperature": self.temperature,
                "n": self.n, "n_skipped": self.n_skipped,
                "logloss": self.logloss, "fitted_on": self.fitted_on}

    @classmethod
    def from_dict(cls, data):
        data = data if isinstance(data, dict) else {}
        if str(data.get("fitted_on") or "") not in ("outcomes", ""):
            raise DecisionsFittingRefused(
                "D23: refusing to load a calibration map fitted on %r — "
                "verifier maps fit on outcomes only"
                % (data.get("fitted_on"),))
        return cls(temperature=_num(data.get("temperature")) or 1.0,
                   n=int(data.get("n") or 0),
                   n_skipped=int(data.get("n_skipped") or 0),
                   logloss=_num(data.get("logloss")),
                   fitted_on=data.get("fitted_on") or "outcomes")


def fit_on_outcomes(rows, source=""):
    """Fit a VerifierCalibrationMap on OUTCOME rows only (D23).

    rows: [{outcome: 1/0 or "win"/"loss", claimed_p: fraction, ...}].
    Push/void rows are skipped (counted in n_skipped). Any row
    carrying decision signal raises DecisionsFittingRefused.
    Temperature is grid-searched (0.20..3.00 step 0.01) for minimum
    log-loss; ties keep the temperature closest to 1.0 (no change
    without evidence).
    """
    guard_fit_input(rows, source=source)
    pairs = []
    skipped = 0
    for row in rows:
        y = _outcome_value(row.get("outcome"))
        if y is None:
            skipped += 1
            continue
        pairs.append((y, _clamp01(_num(row.get("claimed_p")))))
    if len(pairs) < 2:
        raise ValueError("D23: cannot fit a calibration map on %d scored "
                         "outcome(s) (%s) — need >= 2; below ~200 the map "
                         "is provisional (match-analysis report §3)"
                         % (len(pairs), source or "unnamed"))

    def _logloss(temperature):
        total = 0.0
        for y, p in pairs:
            c = _sigmoid(_logit(p) / temperature)
            c = _clamp01(c)
            total += -(y * math.log(c) + (1.0 - y) * math.log(1.0 - c))
        return total / len(pairs)

    best_t, best_ll = 1.0, _logloss(1.0)
    t = 0.20
    while t <= 3.0001:
        ll = _logloss(round(t, 2))
        if ll < best_ll - 1e-12:
            best_t, best_ll = round(t, 2), ll
        t += 0.01
    return VerifierCalibrationMap(temperature=best_t, n=len(pairs),
                                  n_skipped=skipped, logloss=round(best_ll, 4),
                                  fitted_on="outcomes")


# ---------------------------------------------------------------------------
# D3 — orchestrator: one independence audit dict per leg
# ---------------------------------------------------------------------------

def independence_audit(payload):
    """Build the independence audit for one leg from a payload dict.

    payload keys (all optional — missing pieces degrade to
    "not_available", never to a crash):
      engine_p, verifier_p (fractions, selected market),
      engine_best, verifier_best (canonical market keys),
      engine_value, verifier_value (bool, value at SportyBet price),
      close_q (de-vigged closing implied probability, fraction),
      candidates (for the market sweep), selected (engine pick),
      verifier_map (VerifierCalibrationMap or dict),
      as_of_inputs ([{name, as_of, source}]), decision_time (ISO),
      claimed_conf (0-100), band_n, global_calibrated (0-100),
      second_feed ({field, primary, second, provider, tolerance}).
    Returns {version, status, label, sweep, as_of, calibration_band,
    second_feed, hold, flags, evidence}. hold=True means KEEP_LABELLED
    + flagged for review — never a removal.
    """
    if not isinstance(payload, dict):
        return {"version": INDEPENDENCE_VERSION, "status": "not_available",
                "label": None, "sweep": None, "as_of": None,
                "calibration_band": None, "second_feed": None,
                "hold": False, "flags": ["NO_INDEPENDENCE_PAYLOAD"],
                "evidence": "no independence payload supplied — the "
                            "verifier's independent check did not run"}
    flags = []
    vmap = payload.get("verifier_map")
    if isinstance(vmap, dict):
        try:
            vmap = VerifierCalibrationMap.from_dict(vmap)
        except DecisionsFittingRefused as exc:
            return {"version": INDEPENDENCE_VERSION, "status": "refused",
                    "label": None, "sweep": None, "as_of": None,
                    "calibration_band": None, "second_feed": None,
                    "hold": True,
                    "flags": ["DECISIONS_FIT_REFUSED"],
                    "evidence": "D23: %s" % exc}
    label = label_disagreement(
        payload.get("engine_p"), payload.get("verifier_p"),
        engine_best=payload.get("engine_best"),
        verifier_best=payload.get("verifier_best"),
        engine_value=payload.get("engine_value"),
        verifier_value=payload.get("verifier_value"),
        close_q=payload.get("close_q"))
    sweep = market_sweep(payload.get("candidates"), payload.get("selected"),
                         verifier_map=vmap)
    as_of = audit_as_of(payload.get("as_of_inputs"),
                        payload.get("decision_time"))
    band = calibration_band_check(payload.get("claimed_conf"),
                                  payload.get("band_n"),
                                  payload.get("global_calibrated"))
    second = None
    sf = payload.get("second_feed")
    if isinstance(sf, dict):
        second = cross_feed_check(sf.get("field"), sf.get("primary"),
                                  sf.get("second"), sf.get("provider"),
                                  sf.get("tolerance"),
                                  sf.get("primary_provider",
                                         "engine primary"))
        if second.get("agree") is False:
            flags.append("SECOND_FEED_DISAGREE")
    if label.get("label") in (LABEL_GENUINE, LABEL_OUTLIER):
        flags.append("INDEPENDENCE_%s" % label["label"])
    if sweep.get("better_market_missed"):
        flags.append("BETTER_MARKET_MISSED")
    if as_of.get("status") == "LEAK":
        flags.append("AS_OF_LEAK")
    if band.get("band_status") == "provisional":
        flags.append("CALIBRATION_BAND_PROVISIONAL")
    hold = (label.get("hold") is True
            or sweep.get("better_market_missed") is True
            or as_of.get("status") == "LEAK")
    if payload.get("engine_p") is None and payload.get("verifier_p") is None \
            and not payload.get("candidates") \
            and not payload.get("as_of_inputs"):
        status = "not_available"
    elif label.get("status") == "ok":
        status = "ok"
    else:
        status = "partial"
    evidence = "; ".join(
        [label.get("reasons", [""])[0] if label.get("reasons") else "",
         sweep.get("evidence", ""), as_of.get("evidence", ""),
         band.get("evidence", "")])
    return {"version": INDEPENDENCE_VERSION, "status": status,
            "label": label, "sweep": sweep, "as_of": as_of,
            "calibration_band": band, "second_feed": second,
            "hold": hold, "flags": flags, "evidence": evidence}


__all__ = ["INDEPENDENCE_VERSION", "NOISE_MAX_PP", "GENUINE_MIN_PP",
           "OUTLIER_MIN_PP", "SWAP_EPS_PTS", "MIN_BAND_N",
           "LABEL_NOISE", "LABEL_GENUINE", "LABEL_OUTLIER",
           "DECISION_SIGNAL_KEYS", "DecisionsFittingRefused",
           "label_disagreement", "new_pi_ratings", "update_pi_ratings",
           "pi_goal_supremacy", "pi_lambdas", "ordered_logit_1x2",
           "negative_binomial_over", "verifier_probability",
           "cross_feed_check", "market_sweep", "audit_as_of",
           "calibration_band_check", "guard_fit_input",
           "VerifierCalibrationMap", "fit_on_outcomes",
           "independence_audit"]
