"""Throw-ins shadow pricing candidate (lane 4441, 28 Dec 2026).

Purpose: price every offered full-time total, home, and away
throw-ins line and the throw-ins 1X2, in shadow, so the family
can be measured before it can ever be picked. This is a branch
candidate only. Register stage, coverage stage, selector wiring,
and the lane 4427 slice A data summary land together at the
position 19 sub-slice 13f slot; nothing here reaches a board by
itself.

Shadow contract, the governing rule of this module: every row
carries selectable False, Over and 1X2 included, until the proof
bar reading is recorded and selection-on is decided. Under also
prices for census only and is never selectable in any state,
because Under is a banned direction.

Model shape follows the fouls pricing candidate (lane 4389),
constants do not. Team expectation is multiplicative: throw-ins
for rate times opponent throw-ins against rate over the league
mean, shrunk toward the league mean by n/(n+6). Lines price with
a negative binomial count law because match counts spread wider
than Poisson allows. The 1X2 convolves independent team counts;
independence is named on the row as the basis and a held-out
check is owed at the slot.

Honest limits, printed not hidden: league mean and variance
ratio are measured inputs the caller supplies with provenance.
Missing or invalid values refuse by name as
measured_inputs_owed. Lane 4427 counted a pooled mean of 22.47
per team and a pooled variance ratio near 2.7 on the
28 December 2026 board, but that pooled ratio mixes team and
league differences, so it never ships here as a constant.
Corners constants measure a different count and are never used.

First-half spellings return named unpriced rows: no half split
is measured yet, and no half share is invented from the
full-time count. A zero for or against rate refuses by name as
suspect, because a true zero throw-in match is not credible and
slice A owns the suspect-zero exclusion. Missing data reads
not_publicly_available. Thin samples quarantine. No odds
ceiling, no odds floor, no league cap. Every row carries the
exact market name, specifier, and outcome triple the booking
identity check reloads, and offered equals considered: unmapped
spellings and unknown outcomes name their refusal.
"""

import math
import re

__all__ = [
    "MIN_SAMPLE", "SHRINKAGE_K", "RATE_MAX_PG",
    "classify", "classify_market", "is_selectable_outcome",
    "team_expectations", "nb_over_prob",
    "price_throw_ins", "price_offered",
]

# Last-5 rate basis with min sample 5, the shared count-family
# quarantine. Below 5 verified matches either side, no rate is
# invented and no line prices.
MIN_SAMPLE = 5
# Shared shrinkage constant, as in selector_grid.
SHRINKAGE_K = 6.0
# Plausibility cap per team per match. Lane 4427 observed a
# range of 0 to 48 across 459 values; a rate above 80 is
# corruption, refused by name and never priced.
RATE_MAX_PG = 80.0

_TOTAL_MARKETS = ("Throw-Ins Over/Under", "Total Throw-ins")
_TEAM_MARKETS = {
    "Home Team Throw-Ins Over/Under": "home",
    "Away Team Throw-Ins Over/Under": "away",
}
_1X2_MARKET = "Throw-Ins 1X2"
_1X2_OUTCOMES = {"1": "home", "home": "home",
                 "x": "draw", "draw": "draw",
                 "2": "away", "away": "away"}
_LINE_RE = re.compile(r"^(Over|Under)\s+(\d+(?:\.\d+)?)$")


def classify(name):
    """Family for a market name, or "throw_ins" only for throw-ins.

    Inputs: market name string. Output: "throw_ins" for throw-in
    markets, "goal_kicks" for the neighbouring family, else
    None, so the lumped register family splits once per
    lane 4416. Failure behaviour: non-string input returns
    None, never raises."""
    if not isinstance(name, str):
        return None
    lname = " ".join(name.strip().lower().split())
    if "throw-in" in lname:
        return "throw_ins"
    if "goal kick" in lname:
        return "goal_kicks"
    return None


def classify_market(name):
    """Alias of classify, matching the candidate family shape."""
    return classify(name)


def is_selectable_outcome(outcome):
    """Always False in shadow.

    Inputs: outcome name string. Output: False for every
    outcome, Over included, until selection-on is decided.
    Under stays banned in any later state too. Failure
    behaviour: never raises."""
    return False


def _side(rates, side):
    """Validated (for, against, n, error) for one side.

    Booleans, non-finite, and negative rates refuse as missing,
    because a corrupt rate priced anyway invents a probability.
    A zero rate refuses as suspect and a rate above RATE_MAX_PG
    refuses as corruption, each with its own named error so the
    three states are told apart."""
    d = (rates or {}).get(side) if isinstance(rates, dict) else None
    if not isinstance(d, dict):
        return None, "not_publicly_available"
    f, a, n = d.get("for"), d.get("against"), d.get("n")
    for value in (f, a):
        if (not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not math.isfinite(value) or value < 0):
            return None, "not_publicly_available"
        if value == 0:
            return None, "suspect_zero_rate"
        if value > RATE_MAX_PG:
            return None, "rate_above_plausibility_cap"
    if (not isinstance(n, (int, float)) or isinstance(n, bool)
            or not math.isfinite(n) or n < 0):
        return None, "not_publicly_available"
    return (float(f), float(a), float(n)), None


def _measured_ok(league_mean, variance_ratio, measured_source):
    """True only when all three measured inputs are present.

    The league mean must be a positive finite number, the
    variance ratio finite and at least 1 (below 1 is
    underdispersed and this law does not price it), and the
    provenance a non-empty string. Anything else is owed, and
    the caller names it instead of guessing a constant."""
    def num(v):
        return (isinstance(v, (int, float))
                and not isinstance(v, bool) and math.isfinite(v))
    return (num(league_mean) and league_mean > 0
            and num(variance_ratio) and variance_ratio >= 1.0
            and isinstance(measured_source, str)
            and bool(measured_source.strip()))


def team_expectations(rates, league_mean):
    """Expected throw-ins per team, or None.

    Inputs: rates dict with home and away for, against, and n,
    and the measured per-team league mean. Output: dict with
    home, away, total, and n, or None when data is missing,
    corrupt, suspect, or either side is under MIN_SAMPLE.
    Failure behaviour: None, never an invented rate.
    price_throw_ins names the reason from the same inputs."""
    home, _ = _side(rates, "home")
    away, _ = _side(rates, "away")
    if home is None or away is None:
        return None
    n = min(home[2], away[2])
    if n < MIN_SAMPLE:
        return None
    if not (isinstance(league_mean, (int, float))
            and not isinstance(league_mean, bool)
            and math.isfinite(league_mean) and league_mean > 0):
        return None
    w = n / (n + SHRINKAGE_K)
    raw_home = home[0] * away[1] / league_mean
    raw_away = away[0] * home[1] / league_mean
    lam_home = w * raw_home + (1.0 - w) * league_mean
    lam_away = w * raw_away + (1.0 - w) * league_mean
    return {"home": lam_home, "away": lam_away,
            "total": lam_home + lam_away, "n": n}


def _nb_pmf(mu, variance_ratio, cap=400):
    """Negative binomial probabilities for counts 0 to cap.

    Variance ratio 1 collapses to Poisson. The cap sits far
    past any credible throw-in count, so truncated tail mass
    is below float noise at these means."""
    if variance_ratio <= 1.0:
        pmf = [math.exp(-mu)]
        for k in range(1, cap + 1):
            pmf.append(pmf[-1] * mu / k)
        return pmf
    r = mu / (variance_ratio - 1.0)
    p = 1.0 / variance_ratio
    pmf = [p ** r]
    for k in range(0, cap):
        pmf.append(pmf[-1] * (k + r) / (k + 1.0) * (1.0 - p))
    return pmf


def nb_over_prob(mu, line, variance_ratio):
    """Negative binomial (P(count over line), P(push)).

    Inputs: mean mu, offered line, measured variance ratio.
    Output: probability pair, push mass only on whole lines.
    Failure behaviour: non-positive mu returns (0.0, 0.0)."""
    mu = float(mu)
    line = float(line)
    if mu <= 0:
        return 0.0, 0.0
    whole = int(math.floor(line))
    pmf = _nb_pmf(mu, variance_ratio, cap=max(whole, 1))
    cdf = sum(pmf[:whole + 1])
    push = pmf[whole] if line == whole else 0.0
    return max(0.0, min(1.0, 1.0 - cdf)), push


def _1x2_probs(exp, variance_ratio):
    """Home more, draw, away more from independent team counts.

    Independence is the named basis on every 1X2 row. The
    three masses renormalise over the truncated grid so they
    sum to one exactly for the census."""
    home_pmf = _nb_pmf(exp["home"], variance_ratio)
    away_pmf = _nb_pmf(exp["away"], variance_ratio)
    away_cdf = []
    running = 0.0
    for p in away_pmf:
        running += p
        away_cdf.append(running)
    home_more = draw = away_more = 0.0
    for h, ph in enumerate(home_pmf):
        if ph == 0.0:
            continue
        draw += ph * away_pmf[h]
        home_more += ph * (away_cdf[h - 1] if h else 0.0)
        away_more += ph * max(0.0, away_cdf[-1] - away_cdf[h])
    total = home_more + draw + away_more
    if total <= 0:
        return None
    return {"home": home_more / total, "draw": draw / total,
            "away": away_more / total}


def _unpriced(market, specifier, outcome, reason):
    """One census row for an offered outcome that did not price,
    with the named reason. Offered equals considered: no
    outcome is silently dropped, and shadow keeps selectable
    False on priced and unpriced rows alike."""
    return {"market": market, "specifier": specifier,
            "outcome": outcome, "priced": False,
            "selectable": False, "shadow": True,
            "prob": None, "push": None, "reason": reason}


def price_throw_ins(rates, offered, league_mean=None,
                    variance_ratio=None, measured_source=None):
    """Price every offered throw-ins outcome, in shadow.

    Inputs: rates as in team_expectations, offered list of
    dicts with market, specifier, and outcomes mapping outcome
    name to odds, and the measured league mean, variance
    ratio, and provenance. Output: one row per offered outcome
    in offered order, each with the exact market, specifier,
    and outcome triple, priced flag, selectable always False,
    shadow True, probability and push mass, or a named
    unpriced reason. Failure behaviour: measured inputs owed,
    missing rates, suspect zeros, corrupt rates, and thin
    samples each name their refusal. First-half spellings name
    first_half_basis_owed. Odds are carried for the caller
    edge calculation and never gate pricing."""
    offered = offered or []
    home, home_err = _side(rates, "home")
    away, away_err = _side(rates, "away")
    if not _measured_ok(league_mean, variance_ratio,
                        measured_source):
        reason = "measured_inputs_owed"
        expectations = None
    elif home is None or away is None:
        # Corruption and suspect zeros outrank absence in the
        # named reason, so neither is reported as merely
        # missing.
        reason = next(
            (e for e in (home_err, away_err)
             if e and e != "not_publicly_available"),
            "not_publicly_available")
        expectations = None
    elif min(home[2], away[2]) < MIN_SAMPLE:
        reason = "thin_sample_quarantine"
        expectations = None
    else:
        reason = None
        expectations = team_expectations(rates, league_mean)
        if expectations is None:
            reason = "not_publicly_available"
    rows = []
    for entry in offered:
        if not isinstance(entry, dict):
            continue
        market = entry.get("market") or ""
        specifier = entry.get("specifier") or ""
        outcomes = entry.get("outcomes") or {}
        if not isinstance(outcomes, dict):
            continue
        for outcome, odds in outcomes.items():
            if classify(market) != "throw_ins":
                rows.append(_unpriced(market, specifier, outcome,
                                      "not_throw_ins_family"))
                continue
            if market.strip().lower().startswith("1st half"):
                rows.append(_unpriced(market, specifier, outcome,
                                      "first_half_basis_owed"))
                continue
            if market == _1X2_MARKET:
                side = _1X2_OUTCOMES.get(
                    str(outcome).strip().lower())
                if side is None:
                    rows.append(_unpriced(
                        market, specifier, outcome,
                        "outcome_unknown"))
                    continue
                if expectations is None:
                    rows.append(_unpriced(market, specifier,
                                          outcome, reason))
                    continue
                probs = _1x2_probs(expectations, variance_ratio)
                if probs is None:
                    rows.append(_unpriced(
                        market, specifier, outcome,
                        "not_publicly_available"))
                    continue
                rows.append({
                    "market": market, "specifier": specifier,
                    "outcome": outcome, "priced": True,
                    "selectable": False, "shadow": True,
                    "prob": probs[side], "push": 0.0,
                    "basis": "independent_negative_binomial",
                    "odds": odds, "reason": None,
                })
                continue
            match = _LINE_RE.match(str(outcome).strip())
            if match is None:
                rows.append(_unpriced(market, specifier, outcome,
                                      "outcome_not_a_line"))
                continue
            if market in _TOTAL_MARKETS:
                key = "total"
            elif market in _TEAM_MARKETS:
                key = _TEAM_MARKETS[market]
            else:
                rows.append(_unpriced(market, specifier, outcome,
                                      "market_spelling_unmapped"))
                continue
            if expectations is None:
                rows.append(_unpriced(market, specifier, outcome,
                                      reason))
                continue
            mu = expectations[key]
            line = float(match.group(2))
            over_prob, push = nb_over_prob(mu, line,
                                           variance_ratio)
            banned = match.group(1) == "Under"
            prob = (max(0.0, 1.0 - over_prob - push) if banned
                    else over_prob)
            rows.append({
                "market": market, "specifier": specifier,
                "outcome": outcome, "priced": True,
                "selectable": False, "shadow": True,
                "direction_banned": banned,
                "prob": prob, "push": push, "mu": mu,
                "line": line, "odds": odds, "reason": None,
            })
    return rows


def price_offered(rates, offered, league_mean=None,
                  variance_ratio=None, measured_source=None):
    """Alias of price_throw_ins, matching the candidate family
    shape."""
    return price_throw_ins(rates, offered, league_mean,
                           variance_ratio, measured_source)
