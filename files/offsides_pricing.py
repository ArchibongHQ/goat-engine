"""Offsides pricing candidate (lane 4390, lane 4367 slice 5).

Purpose: price every offered offsides leg, total, home and away, from
last-5 for and against rates, so the family can compete in selection
and book on exact identity once its position 19 landing slice wires
register, coverage and selector together. This module alone wires
nothing and changes no live behaviour.

Why a count law: offsides are low counts, so the law and the min
sample quarantine are decisive. The shape follows corners_pricing,
negative binomial with a variance ratio, collapsing to Poisson at
ratio exactly 1. The constants do not follow: no offsides variance
ratio measurement and no offsides league mean were found in the
records read on 28 December 2026, so neither is claimed here. The
league mean is a required caller input and the starting ratio is the
Poisson collapse value, labelled unmeasured in CALIBRATION_RECORD.
A held-out refit is owed before any promoted label, and the proof
bar governs that label only, following the corners precedent of
16 December 2026. A measured ratio below 1 would mean the count is
underdispersed and needs its own law, so it refuses by name instead
of silently collapsing to Poisson.

Direction law: Over lines and at-least ranges are selectable. Under
and GG-No are banned and never selectable. Exact outcomes price for
census and are never selectable, because an exact low count is the
banned direction wearing another spelling. No odds ceiling, floor or
odds-derived selection exists here; offered odds never change a
probability or a selectable flag. Thin samples quarantine and
missing data reads Not publicly available. No rate is invented.
"""

import math
import re

__all__ = [
    "MIN_SAMPLE", "THIN_SAMPLE_REASON", "MISSING_DATA_REASON",
    "VARIANCE_RATIO", "VARIANCE_RATIO_SOURCE", "CALIBRATION_RECORD",
    "SHRINKAGE_K", "classify", "is_selectable_outcome",
    "exact_identity", "prob_over", "prob_exact", "prob_at_least",
    "team_expectations", "price_offsides",
]

# Either team under 3 matches quarantines the fixture. The batch
# drivers already quarantine n equals 2 for these rates; no invented
# rate ever replaces a thin sample.
MIN_SAMPLE = 3
THIN_SAMPLE_REASON = "thin sample quarantined"
MISSING_DATA_REASON = "Not publicly available"

# Starting value only: Poisson collapse, unmeasured for offsides.
# The corners ratio 1.35 is a corners measurement and is not copied.
VARIANCE_RATIO = 1.0
VARIANCE_RATIO_SOURCE = "unmeasured_starting_poisson_collapse"
CALIBRATION_RECORD = {
    "status": "unmeasured",
    "variance_ratio": VARIANCE_RATIO,
    "variance_ratio_source": VARIANCE_RATIO_SOURCE,
    "held_out_refit_owed": True,
    "promoted_label_allowed": False,
}
# Rate shrinkage weight toward the league mean, n/(n+k) shape from
# the count template. A named starting parameter, refit with the
# variance ratio on held-out data before any promoted label.
SHRINKAGE_K = 5.0

_MARKET_SCOPES = {
    "offsides over/under": "total",
    "total offsides over/under": "total",
    "home offsides over/under": "home",
    "home team offsides over/under": "home",
    "away offsides over/under": "away",
    "away team offsides over/under": "away",
}
_OVER_RE = re.compile(r"^over\s+(\d+(?:\.\d+)?)$", re.IGNORECASE)
_UNDER_RE = re.compile(r"^under\s+(\d+(?:\.\d+)?)$", re.IGNORECASE)
_EXACT_RE = re.compile(r"^(?:exactly\s+)?(\d+)$", re.IGNORECASE)
_AT_LEAST_RE = re.compile(
    r"^(\d+)\s*(?:\+|or more)$", re.IGNORECASE)


def classify(market_name):
    """Return "offsides" for an offsides market spelling, else None.

    Inputs: an offered market name, any type. Outputs: the family
    name or None. Failure behaviour: non-string input returns None,
    it never guesses a family for an unreadable name.
    """
    if not isinstance(market_name, str):
        return None
    return "offsides" if "offside" in market_name.lower() else None


def is_selectable_outcome(outcome):
    """True only for the lawful direction: Over lines, at-least ranges.

    Inputs: an offered outcome spelling. Outputs: bool. Failure
    behaviour: Under, GG-No, exact counts and unreadable spellings
    are all False, so a banned direction cannot slip through.
    """
    if not isinstance(outcome, str):
        return False
    text = outcome.strip()
    return bool(_OVER_RE.match(text) or _AT_LEAST_RE.match(text))


def exact_identity(market_name, specifier, outcome):
    """Build the exact booking identity triple for one offered leg.

    Inputs: market name, specifier and outcome as offered. Outputs:
    a dict with those three fields, stripped. Failure behaviour:
    any empty or non-string field raises ValueError naming the
    incomplete identity, because booking on a partial triple could
    load a different leg than the one selected.
    """
    fields = {"market_name": market_name, "specifier": specifier,
              "outcome": outcome}
    for name, value in fields.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                "incomplete exact identity: %s is missing" % name)
    return {name: value.strip() for name, value in fields.items()}


def _check_mu_ratio(mu, variance_ratio):
    """Validate a count mean and variance ratio, or raise ValueError."""
    for name, value in (("mu", mu), ("variance_ratio", variance_ratio)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value):
            raise ValueError("%s must be a finite number" % name)
    if mu < 0:
        raise ValueError("mu must not be negative")
    if variance_ratio < 1.0:
        raise ValueError(
            "variance ratio below 1 is underdispersed and needs its "
            "own count law, owed before use")
    return float(mu), float(variance_ratio)


def prob_exact(mu, count, variance_ratio=VARIANCE_RATIO):
    """Probability the offsides count equals count exactly.

    Inputs: expected count mu, whole count, variance ratio. Outputs:
    a probability in [0, 1]. Failure behaviour: invalid mu, ratio or
    count raises ValueError; ratio below 1 refuses as underdispersed.
    """
    mu, ratio = _check_mu_ratio(mu, variance_ratio)
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise ValueError("count must be a whole number, zero or more")
    if mu == 0.0:
        return 1.0 if count == 0 else 0.0
    if ratio == 1.0:
        return math.exp(-mu + count * math.log(mu)
                        - math.lgamma(count + 1))
    # Negative binomial: variance is ratio times mu, so the size
    # parameter is mu/(ratio-1) and the success share size/(size+mu).
    size = mu / (ratio - 1.0)
    log_p = (math.lgamma(count + size) - math.lgamma(size)
             - math.lgamma(count + 1)
             + size * math.log(size / (size + mu))
             + count * math.log(mu / (size + mu)))
    return math.exp(log_p)


def prob_at_least(mu, threshold, variance_ratio=VARIANCE_RATIO):
    """Probability the offsides count reaches threshold or more.

    Inputs: expected count mu, whole threshold, variance ratio.
    Outputs: a probability in [0, 1], summed from exact cells so the
    tail and the exact prices can never disagree. Failure behaviour
    matches prob_exact.
    """
    mu, ratio = _check_mu_ratio(mu, variance_ratio)
    if isinstance(threshold, bool) or not isinstance(threshold, int) \
            or threshold < 0:
        raise ValueError("threshold must be a whole number, zero or more")
    if threshold == 0:
        return 1.0
    below = sum(prob_exact(mu, k, ratio) for k in range(threshold))
    return min(1.0, max(0.0, 1.0 - below))


def prob_over(mu, line, variance_ratio=VARIANCE_RATIO):
    """Probability the offsides count goes over an offered line.

    Inputs: expected count mu, offered line such as 2.5, variance
    ratio. Outputs: a probability in [0, 1]. A whole-number line
    means strictly over it, so Over 3 needs 4 or more. Failure
    behaviour: invalid line raises ValueError, ratio below 1
    refuses as underdispersed.
    """
    if isinstance(line, bool) or not isinstance(line, (int, float)) \
            or not math.isfinite(line) or line < 0:
        raise ValueError("line must be a finite number, zero or more")
    return prob_at_least(mu, math.floor(line) + 1, variance_ratio)


def _valid_rate(value):
    """True for a usable per-match rate: finite, zero or more, no bool."""
    return not isinstance(value, bool) \
        and isinstance(value, (int, float)) \
        and math.isfinite(value) and value >= 0


def _shrunk(rate, sample, league_mean):
    """Shrink one rate toward the league mean by sample weight."""
    return (sample * rate + SHRINKAGE_K * league_mean) \
        / (sample + SHRINKAGE_K)


def team_expectations(home_for=None, home_against=None, away_for=None,
                      away_against=None, home_sample=None,
                      away_sample=None, league_mean_per_team=None):
    """Expected offsides for home and away, multiplicative shape.

    Inputs: last-5 for and against rates per team, sample sizes, and
    the caller-supplied league mean per team. Each rate shrinks
    toward the league mean, then a team expectation is its shrunk
    for rate times the opponent shrunk against rate over the league
    mean. Outputs: (mu_home, mu_away), or None when any input is
    missing or invalid, so the caller names the gap instead of
    pricing an invented rate. Failure behaviour: never raises on
    bad data, returns None.
    """
    rates = (home_for, home_against, away_for, away_against)
    if not all(_valid_rate(rate) for rate in rates):
        return None
    if not _valid_rate(league_mean_per_team) \
            or league_mean_per_team <= 0:
        return None
    for sample in (home_sample, away_sample):
        if isinstance(sample, bool) \
                or not isinstance(sample, (int, float)) \
                or not math.isfinite(sample) or sample < MIN_SAMPLE:
            return None
    league = float(league_mean_per_team)
    mu_home = (_shrunk(home_for, home_sample, league)
               * _shrunk(away_against, away_sample, league) / league)
    mu_away = (_shrunk(away_for, away_sample, league)
               * _shrunk(home_against, home_sample, league) / league)
    return mu_home, mu_away


def _unpriced(leg, reason, scope=None):
    """One named-unpriced output row; the offered leg is never dropped."""
    market = leg.get("market_name") if isinstance(leg, dict) else None
    specifier = leg.get("specifier") if isinstance(leg, dict) else None
    outcome = leg.get("outcome") if isinstance(leg, dict) else None
    try:
        identity = exact_identity(market, specifier, outcome)
    except ValueError:
        identity = None
    return {"market_name": market, "specifier": specifier,
            "outcome": outcome, "identity": identity, "scope": scope,
            "mu": None, "probability": None, "priced": False,
            "selectable": False, "reason": reason}


def price_offsides(offered_legs, variance_ratio=VARIANCE_RATIO, **rates):
    """Price every offered offsides leg, one row per offered leg.

    Inputs: offered legs as dicts with market_name, specifier,
    outcome and optional odds, plus the team_expectations rate
    inputs as keywords. Outputs: a list of rows in offered order.
    Each row carries the exact identity triple, scope, mu,
    probability, priced and selectable flags and a reason. Offered
    equals considered: unknown markets and outcomes stay as named
    unpriced rows. Under and exact outcomes price for census and
    are never selectable. Offered odds never change a probability
    or a selectable flag. Failure behaviour: thin samples and
    missing data return named unpriced rows, never invented rates;
    a variance ratio below 1 raises ValueError as underdispersed.
    """
    _check_mu_ratio(0.0, variance_ratio)
    legs = list(offered_legs or [])
    samples = (rates.get("home_sample"), rates.get("away_sample"))
    thin = any(isinstance(s, (int, float)) and not isinstance(s, bool)
               and math.isfinite(s) and s < MIN_SAMPLE
               for s in samples)
    expectations = None if thin else team_expectations(**rates)
    rows = []
    for leg in legs:
        if not isinstance(leg, dict):
            rows.append(_unpriced(leg, "unknown leg shape"))
            continue
        market = leg.get("market_name")
        scope = _MARKET_SCOPES.get(market.strip().lower()) \
            if isinstance(market, str) else None
        if scope is None:
            rows.append(_unpriced(leg, "unknown market for offsides"))
            continue
        if thin:
            rows.append(_unpriced(
                leg, THIN_SAMPLE_REASON + ": " + MISSING_DATA_REASON,
                scope))
            continue
        if expectations is None:
            rows.append(_unpriced(leg, MISSING_DATA_REASON, scope))
            continue
        mu_home, mu_away = expectations
        mu = {"total": mu_home + mu_away, "home": mu_home,
              "away": mu_away}[scope]
        outcome = leg.get("outcome")
        text = outcome.strip() if isinstance(outcome, str) else ""
        over = _OVER_RE.match(text)
        under = _UNDER_RE.match(text)
        exact = _EXACT_RE.match(text)
        at_least = _AT_LEAST_RE.match(text)
        if over:
            probability = prob_over(
                mu, float(over.group(1)), variance_ratio)
            selectable = True
            reason = "priced, lawful direction"
        elif at_least:
            probability = prob_at_least(
                mu, int(at_least.group(1)), variance_ratio)
            selectable = True
            reason = "priced, lawful direction"
        elif under:
            probability = 1.0 - prob_over(
                mu, float(under.group(1)), variance_ratio)
            selectable = False
            reason = "priced for census, Under direction banned"
        elif exact:
            probability = prob_exact(
                mu, int(exact.group(1)), variance_ratio)
            selectable = False
            reason = "priced for census, exact outcome never selectable"
        else:
            rows.append(_unpriced(leg, "unknown outcome for offsides",
                                  scope))
            continue
        try:
            identity = exact_identity(
                market, leg.get("specifier"), outcome)
        except ValueError:
            rows.append(_unpriced(
                leg, "incomplete exact identity", scope))
            continue
        rows.append({
            "market_name": market, "specifier": leg.get("specifier"),
            "outcome": outcome, "identity": identity, "scope": scope,
            "mu": mu, "probability": probability, "priced": True,
            "selectable": selectable, "reason": reason,
        })
    return rows
