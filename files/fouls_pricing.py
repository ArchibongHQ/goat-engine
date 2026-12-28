"""Fouls pricing candidate (lane 4389, 28 Dec 2026).

Purpose: price every offered total, home and away fouls Over
line so the family can compete in selection and book on exact
identity, per Peter order 28 December 2026 that all markets
are considered and booked. This is a branch candidate only.
Register stage, coverage stage, selector wiring and rule-19
exclusion removal land together at the position 19 slot;
nothing here reaches a board by itself.

Model shape follows corners_pricing.py, constants do not.
Team expectation is multiplicative: fouls for rate times
opponent fouls against rate over the league mean, shrunk
toward the league mean by n/(n+k). Lines price with a
negative binomial count law because match counts spread
wider than Poisson allows.

Honest limits, printed not hidden: LEAGUE_MEAN_PER_TEAM 11.5
and VARIANCE_RATIO 1.20 are the existing selector_grid
recorded values for fouls. The selector_grid header states
only the corners ratio is measured and the other families
are starting values tunable only via the A4 gate, so 1.20
is unmeasured for fouls. A held-out refit on scored fouls
is owed before any promoted label, exactly as the corners
proof bar governs the label and not booking. The corners
constant 1.35 measures a different count and is never used
here. Referee identity and referee average stay separate:
no referee factor enters pricing, an unresolved referee is
named on every row and never silently averaged.

Rules that bind: never Under and never GG-No, so Under
outcomes price for census and are never selectable. Exact
count and range outcomes name outcome_not_a_line in this
candidate; lawful exact pricing is owed at the slot with
the banned direction judge. No odds ceiling, no odds floor,
no league cap, no watchlist after signing. Thin samples
quarantine with no invented rate. A rate above the
rate_quarantine plausibility cap refuses by name. Missing
data reads not_publicly_available. Every row carries the
exact market name, specifier and outcome triple the booking
identity check reloads.
"""

import math
import re

__all__ = [
    "VARIANCE_RATIO", "VARIANCE_RATIO_MEASURED",
    "VARIANCE_RATIO_SOURCE", "LEAGUE_MEAN_PER_TEAM",
    "MIN_SAMPLE", "SHRINKAGE_K", "RATE_MAX_PG",
    "REFEREE_UNRESOLVED_REASON",
    "classify", "classify_market", "is_selectable_outcome",
    "team_expectations", "nb_over_prob",
    "price_fouls", "price_offered",
]

# selector_grid COUNT_VARIANCE_RATIO["fouls"], a starting
# value only, see module header. Refit on held-out scored
# fouls before any promoted label.
VARIANCE_RATIO = 1.20
VARIANCE_RATIO_MEASURED = False
VARIANCE_RATIO_SOURCE = "selector_grid_starting_value"
# selector_grid LEAGUE_DEFAULTS["fouls"], per team.
LEAGUE_MEAN_PER_TEAM = 11.5
# Batch driver census basis: last-5 rates, min sample 5,
# n=2 quarantined. Below 5 verified matches either side, no
# rate is invented and no line prices.
MIN_SAMPLE = 5
# selector_grid SHRINK_K, the shared shrinkage constant.
SHRINKAGE_K = 6.0
# rate_quarantine fouls_pg plausibility cap. A per-game
# average above 35 is corruption, refused never priced.
RATE_MAX_PG = 35.0
REFEREE_UNRESOLVED_REASON = "referee_unresolved_not_averaged"

_TOTAL_MARKETS = ("Fouls Over/Under", "Total Fouls")
_TEAM_MARKETS = {
    "Home Team Total Fouls": "home",
    "Away Team Total Fouls": "away",
}
_LINE_RE = re.compile(r"^(Over|Under)\s+(\d+(?:\.\d+)?)$")


def classify(name):
    """Family for a market name, or "fouls" only for fouls.

    Inputs: market name string. Output: "fouls" when the name
    is a fouls market, otherwise the neighbouring family
    name where one is known, else None. Bookings, cards and
    offsides classify to their own families so the lumped
    register family splits once, per lane 4378. The unplaced
    spellings (throw-in, goal kick, tackle, save, posts and
    crossbars, substitution) return None here and stay named
    unplaced until a coordinator amendment places them.
    Failure behaviour: non-string input returns None, never
    raises."""
    if not isinstance(name, str):
        return None
    lname = " ".join(name.strip().lower().split())
    if "booking" in lname or "card" in lname \
            or "sending off" in lname:
        return "bookings"
    if "foul" in lname:
        return "fouls"
    if "offside" in lname:
        return "offsides"
    return None


def classify_market(name):
    """Alias of classify, matching the candidate family shape
    lane 4375 set for shots on target."""
    return classify(name)


def is_selectable_outcome(outcome):
    """True only for an Over line outcome.

    Inputs: outcome name string. Output: bool. Under is
    banned direction and never selectable, whatever the
    probability. Failure behaviour: unrecognised outcomes
    return False, never raise."""
    match = _LINE_RE.match(str(outcome).strip())
    return bool(match) and match.group(1) == "Over"


def _side(rates, side):
    """Validated (for, against, n, error) for one side.

    Booleans, non-finite and negative rates refuse as
    missing, because a corrupt rate priced anyway invents a
    probability. A rate above RATE_MAX_PG refuses with its
    own named error so corruption is told apart from
    absence."""
    d = (rates or {}).get(side) if isinstance(rates, dict) else None
    if not isinstance(d, dict):
        return None, "not_publicly_available"
    f, a, n = d.get("for"), d.get("against"), d.get("n")
    for value in (f, a):
        if (not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not math.isfinite(value) or value < 0):
            return None, "not_publicly_available"
        if value > RATE_MAX_PG:
            return None, "rate_above_plausibility_cap"
    if (not isinstance(n, (int, float)) or isinstance(n, bool)
            or not math.isfinite(n) or n < 0):
        return None, "not_publicly_available"
    return (float(f), float(a), float(n)), None


def team_expectations(rates, league_mean=LEAGUE_MEAN_PER_TEAM):
    """Expected fouls per team, or None.

    Inputs: rates dict with home and away for, against and
    n, and the per-team league mean. Output: dict with home,
    away, total and n, or None when data is missing, corrupt
    or either side is under MIN_SAMPLE. Failure behaviour:
    None, never an invented rate. price_fouls names the
    reason from the same inputs."""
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


def nb_over_prob(mu, line, variance_ratio=VARIANCE_RATIO):
    """Negative binomial (P(count over line), P(push)).

    Inputs: mean mu, offered line, variance ratio. Output:
    probability pair, push mass only on whole lines.
    Failure behaviour: non-positive mu returns (0.0, 0.0).
    Variance ratio at or below 1 collapses to Poisson."""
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
    pmf = p ** r
    cdf = pmf
    for k in range(0, whole):
        pmf *= (k + r) / (k + 1.0) * (1.0 - p)
        cdf += pmf
    push = pmf if line == whole else 0.0
    return max(0.0, min(1.0, 1.0 - cdf)), push


def _referee_reason(referee):
    """Named referee state for every row, or None.

    A referee dict with resolved True records identity only;
    no factor is applied until one is proven. Anything else
    present but unresolved names the refusal to average.
    No referee input at all is None, not a guessed state."""
    if referee is None:
        return None
    if isinstance(referee, dict) and referee.get("resolved") is True:
        return None
    return REFEREE_UNRESOLVED_REASON


def _unpriced(market, specifier, outcome, reason, referee_reason):
    """One census row for an offered outcome that did not
    price, with the named reason. Offered equals considered:
    no outcome is silently dropped."""
    return {"market": market, "specifier": specifier,
            "outcome": outcome, "priced": False,
            "selectable": False, "prob": None, "push": None,
            "reason": reason, "referee_reason": referee_reason}


def price_fouls(rates, offered, league_mean=LEAGUE_MEAN_PER_TEAM,
                referee=None):
    """Price every offered fouls outcome.

    Inputs: rates as in team_expectations, offered list of
    dicts with market, specifier and outcomes mapping outcome
    name to odds, the league mean, and an optional referee
    dict. Output: one row per offered outcome, in offered
    order, each with the exact market, specifier and outcome
    triple, priced flag, selectable flag, probability, push
    mass and referee reason, or a named unpriced reason.
    Failure behaviour: missing rates name
    not_publicly_available, corrupt rates name
    rate_above_plausibility_cap, thin samples name
    thin_sample_quarantine, unrecognised markets and
    outcomes name their refusal. Under rows price for census
    and are never selectable. Odds are carried for the
    caller edge calculation and never gate pricing or
    selectability."""
    offered = offered or []
    referee_reason = _referee_reason(referee)
    home, home_err = _side(rates, "home")
    away, away_err = _side(rates, "away")
    if home is None or away is None:
        # Corruption outranks absence in the named reason, so
        # a capped rate is never reported as merely missing.
        reason = "rate_above_plausibility_cap" if (
            "rate_above_plausibility_cap" in (home_err, away_err)
        ) else "not_publicly_available"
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
            if classify(market) != "fouls":
                rows.append(_unpriced(market, specifier, outcome,
                                      "not_fouls_family",
                                      referee_reason))
                continue
            match = _LINE_RE.match(str(outcome).strip())
            if match is None:
                rows.append(_unpriced(market, specifier, outcome,
                                      "outcome_not_a_line",
                                      referee_reason))
                continue
            if expectations is None:
                rows.append(_unpriced(market, specifier, outcome,
                                      reason, referee_reason))
                continue
            if market in _TOTAL_MARKETS:
                mu = expectations["total"]
            elif market in _TEAM_MARKETS:
                mu = expectations[_TEAM_MARKETS[market]]
            else:
                rows.append(_unpriced(market, specifier, outcome,
                                      "market_spelling_unmapped",
                                      referee_reason))
                continue
            line = float(match.group(2))
            over_prob, push = nb_over_prob(mu, line)
            if match.group(1) == "Over":
                prob, selectable = over_prob, True
            else:
                # Census price only. Under is banned direction
                # and never selectable, whatever the probability.
                prob = max(0.0, 1.0 - over_prob - push)
                selectable = False
            rows.append({
                "market": market, "specifier": specifier,
                "outcome": outcome, "priced": True,
                "selectable": selectable, "prob": prob,
                "push": push, "mu": mu, "line": line,
                "odds": odds, "reason": None,
                "referee_reason": referee_reason,
            })
    return rows


def price_offered(rates, offered, league_mean=LEAGUE_MEAN_PER_TEAM,
                  referee=None):
    """Alias of price_fouls, matching the candidate family
    shape lane 4375 set for shots on target."""
    return price_fouls(rates, offered, league_mean, referee)
