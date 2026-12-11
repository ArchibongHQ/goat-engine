"""Corners pricing (Batch C, F-313): negative-binomial Over lines.

Why not plain Poisson: corners cluster -- one corner begets another in
the same passage of play -- so the count spread is wider than Poisson
allows (variance locked to the mean). The literature prices corners
with a negative binomial / compound Poisson (Yip, Zou, Hung & Yiu 2021,
arXiv:2112.13001, 20,190 matches: measured corners variance/mean ratio
1.1856; the same ratio the story selector already carries as
COUNT_VARIANCE_RATIO["corners"]). The batch drivers priced corners with
plain Poisson on a fixed line set (team 3.5/4.5, total 7.5/8.5/9.5);
this module prices EVERY offered Over line with the NB law.

Team expectation is multiplicative, per the corner-model literature:
corner-winning rate x opponent corner-conceding rate / league mean,
shrunk toward the league mean by sample size, then split by the
measured home advantage (+0.95 corners/match, goat_scoring
CORNER_HOME_ADVANTAGE; total unchanged). Rates come from the last-5
non_goal_rates already acquired (corners_for / corners_against per
match); either team under 3 matches quarantines the fixture (rule 23,
CORNER_MIN_SAMPLE) -- no candidates, never an invented rate. Game-state
standardisation lives in corners_model.py and applies upstream when
state-mix data exists; it is not re-implemented here.

Over lines only: a corners Under is Under-direction and banned by
rule 17, exactly as the existing drivers treat it. A priced line is
selectable (in_set) only through the same gate as every other family:
confidence at or above the 40% floor (Batch A) and positive calibrated
edge. Lines failing the gate are still priced and recorded -- coverage
(market_coverage.py) distinguishes priced from selectable.

Rollout is flag-gated (GOAT_BATCHC_CORNERS_NB, default off) like the
Phase 1 / D-27 family rollouts: flag off, drivers keep the old Poisson
block byte-identical; flag on, they call price_corners().
"""

import math
import os
import re

import goat_scoring as gs

__all__ = [
    "VARIANCE_RATIO", "LEAGUE_MEAN_PER_TEAM", "CONFIDENCE_FLOOR",
    "enabled", "nb_over_prob", "team_expectations", "price_corners",
]

# Yip et al. 2021 measured corners variance/mean (story_selector
# COUNT_VARIANCE_RATIO["corners"] / CORNERS_VR_START). Starting value,
# re-fit per league on scored corners via the existing A4 gate.
VARIANCE_RATIO = 1.1856
LEAGUE_MEAN_PER_TEAM = 4.75  # story_selector LEAGUE_DEFAULTS["corners"]
CONFIDENCE_FLOOR = 40.0      # Batch A selection floor

_TOTAL_MARKET = "Corners - Over/Under"
_TEAM_MARKETS = (("home", "Home Team Total Corners"),
                 ("away", "Away Team Total Corners"))
_OVER_RE = re.compile(r"^Over\s+(\d+(?:\.\d+)?)$")


def enabled():
    """True when the Batch C NB corners pricing may be used."""
    return os.environ.get("GOAT_BATCHC_CORNERS_NB", "").strip().lower() \
        in ("1", "true", "yes")


def nb_over_prob(mu, line, variance_ratio=VARIANCE_RATIO):
    """Negative-binomial (P(count > line), P(count == line)).

    var = mu * variance_ratio, so size r = mu / (VR - 1) and the
    success prob p = 1 / VR. Whole lines carry push mass; half lines
    return push 0.0. VR <= 1 collapses to Poisson.
    """
    mu = float(mu)
    line = float(line)
    if mu <= 0:
        return 0.0, 0.0
    whole = int(math.floor(line))
    if variance_ratio <= 1.0:
        pmf = math.exp(-mu)
        cdf = pmf
        for k in range(1, whole + 1):
            pmf *= mu / k
            cdf += pmf
        push = pmf if line == whole else 0.0
        return max(0.0, 1.0 - cdf), push
    r = mu / (variance_ratio - 1.0)
    p = 1.0 / variance_ratio
    # P(X=0) = p^r; recurrence P(k+1) = P(k) * (k+r)/(k+1) * (1-p).
    pmf = p ** r
    cdf = pmf
    for k in range(0, whole):
        pmf *= (k + r) / (k + 1.0) * (1.0 - p)
        cdf += pmf
    push = pmf if line == whole else 0.0
    return max(0.0, min(1.0, 1.0 - cdf)), push


def _side_rates(ngr, side):
    d = (ngr or {}).get(side) or {}
    pm = d.get("per_match") or []
    rows = [x for x in pm
            if isinstance(x.get("corners_for"), (int, float))
            and isinstance(x.get("corners_against"), (int, float))]
    if not rows:
        return None
    n = d.get("matches_with_data") or len(rows)
    return (sum(x["corners_for"] for x in rows) / len(rows),
            sum(x["corners_against"] for x in rows) / len(rows),
            int(n))


def team_expectations(ngr, league_mean=LEAGUE_MEAN_PER_TEAM):
    """Expected corners per team from last-5 non_goal_rates, or None.

    Multiplicative winning x conceding / league mean, shrunk with
    weight n/(n+5) toward the league mean (the drivers' existing
    shrinkage), then the measured venue split. None when either
    team's sample is under CORNER_MIN_SAMPLE (rule 23 quarantine).
    """
    home = _side_rates(ngr, "home")
    away = _side_rates(ngr, "away")
    if home is None or away is None:
        return None
    n = min(home[2], away[2])
    if n < gs.CORNER_MIN_SAMPLE:
        return None
    w = n / (n + 5.0)
    raw_h = home[0] * away[1] / league_mean
    raw_a = away[0] * home[1] / league_mean
    lam_h = w * raw_h + (1.0 - w) * league_mean
    lam_a = w * raw_a + (1.0 - w) * league_mean
    lam_h, lam_a = gs.corner_venue_adjust(lam_h, lam_a)
    lam_h = max(0.1, lam_h)
    lam_a = max(0.1, lam_a)
    return {"home": lam_h, "away": lam_a, "total": lam_h + lam_a, "n": n}


def _devig_pair(over_odds, under_odds):
    inv_o, inv_u = 1.0 / over_odds, 1.0 / under_odds
    return inv_o / (inv_o + inv_u)


def price_corners(markets, ngr, thin=False):
    """Price every offered corners Over line. Returns candidate dicts
    in the batch-driver shape (label/family/market/specifier/outcome/
    raw/odds/imp/edge/ev/conf_extra/in_set/not_lose/market_name) plus
    confidence/calibrated_edge/model_mu for audit. Empty list when
    there is no corner data or no offered line -- the caller records
    "not priced", never a zero-score silence.
    """
    exp = team_expectations(ngr)
    if exp is None or not markets:
        return []
    plan = [(mname, exp[side], "%s Corners" % side.title())
            for side, mname in _TEAM_MARKETS]
    plan.append((_TOTAL_MARKET, exp["total"], "Total Corners"))
    cands = []
    for mname, mu, tag in plan:
        book = markets.get(mname) or {}
        for outcome in sorted(book):
            m = _OVER_RE.match(outcome)
            if not m:
                continue  # Over only: Under is rule-17 banned
            line = float(m.group(1))
            under_key = "Under %s" % m.group(1)
            odds, under_odds = book.get(outcome), book.get(under_key)
            if not (isinstance(odds, (int, float)) and odds > 1.0
                    and isinstance(under_odds, (int, float))
                    and under_odds > 1.0):
                continue  # dead leg fails closed
            win, push = nb_over_prob(mu, line)
            raw = win + 0.5 * push
            imp = _devig_pair(odds, under_odds)
            conf = round(gs.confidence_from_raw(
                raw * 100.0, imp * 100.0,
                extra_discount_pts=gs.CORNER_DISCOUNT, thin=thin), 1)
            cal_edge = round(gs.calibrated_edge(conf, imp * 100.0), 1)
            cands.append(dict(
                label="%s Over %s" % (tag, m.group(1)),
                family="corners", market=mname,
                specifier="total=%s" % m.group(1), outcome=outcome,
                raw=raw, odds=odds, imp=imp,
                edge=(raw - imp) * 100.0, ev=False,
                conf_extra=gs.CORNER_DISCOUNT,
                in_set=(conf >= CONFIDENCE_FLOOR and cal_edge > 0.0),
                not_lose=raw, market_name=mname,
                confidence=conf, calibrated_edge=cal_edge,
                model_mu=round(mu, 3), p_win=win, p_push=push))
    return cands
