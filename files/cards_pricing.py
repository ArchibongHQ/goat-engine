"""Cards and bookings pricing candidate (all-markets slice 6).

Purpose: price every offered cards count line and, only where the
offered description proves the points semantics, bookings points
lines, so the family can compete in selection instead of sitting
record only. This module is a branch candidate. It wires nothing,
moves no register stage, and books nothing by itself.

Why no constants live here: corners pricing carries measured
corners numbers. Cards variance, league mean and shrinkage have
not been measured on held-out data yet, so they are caller
supplied inputs and pricing refuses without them. Copying the
corners variance ratio 1.35 or league mean 4.75 into cards would
invent a measurement that was never taken.

Bookings points are settlement semantics, not folklore. Ten points
for a yellow card and twenty five for a red card price only when
the offered market description states them. Without that text the
outcome records named unpriced and no points value is assumed.

Referee identity and referee card average are separate facts. A
referee factor applies only when the resolved identity matches
the average record and the caller supplies the league referee
mean. An unresolved or mismatched referee is named and applies
no factor, never a silent average.

Under outcomes price for the census and are never selectable,
matching the standing Under ban. Every priced row carries the
exact market name, specifier and outcome triple for booking
identity reload at the landing slot.
"""

import math
import re

__all__ = [
    "MISSING_DATA_REASON", "THIN_SAMPLE_REASON", "MIN_SAMPLE",
    "VARIANCE_RATIO_SOURCE", "REFEREE_IDENTITY_FIELD",
    "REFEREE_AVERAGE_FIELD", "REFEREE_UNRESOLVED_REASON",
    "classify", "is_selectable_outcome", "exact_identity",
    "bookings_points_from_description",
    "settlement_from_description", "price_cards",
]

MISSING_DATA_REASON = "Not publicly available"
THIN_SAMPLE_REASON = "thin_sample_quarantined"
# Last-5 rate source in the batch drivers: min sample 5, smaller
# samples quarantined rather than shrunk into a fake rate.
MIN_SAMPLE = 5
# Honest state until a held-out cards measurement record exists.
# The landing slot replaces this only with that record attached.
VARIANCE_RATIO_SOURCE = "unmeasured_owed"
REFEREE_IDENTITY_FIELD = "referee_identity"
REFEREE_AVERAGE_FIELD = "referee_cards_per_match"
REFEREE_UNRESOLVED_REASON = "referee_unresolved_named_not_averaged"

_LINE_RE = re.compile(r"^(Over|Under)\s+(\d+(?:\.\d+)?)$", re.I)
_YELLOW_PTS_RE = re.compile(
    r"yellow(?:\s+card)?\s*(?:=|:|is|counts?\s+as|worth)?\s*"
    r"(\d+(?:\.\d+)?)\s*(?:booking\s+)?points?", re.I)
_RED_PTS_RE = re.compile(
    r"red(?:\s+card)?\s*(?:=|:|is|counts?\s+as|worth)?\s*"
    r"(\d+(?:\.\d+)?)\s*(?:booking\s+)?points?", re.I)


def classify(market_name):
    """Classify one offered market name into this family or not.

    Inputs: offered market name string.
    Output: "cards", "bookings", or "other". Bookings points
    spellings stay apart from cards count spellings so the census
    never mixes points with card counts.
    Failure behaviour: blank or non-string input returns "other".
    """
    name = str(market_name or "").strip().lower()
    if not name:
        return "other"
    if "booking" in name:
        return "bookings"
    if "card" in name or "sending off" in name:
        return "cards"
    return "other"


def is_selectable_outcome(outcome):
    """True only for lawful direction outcomes in this family.

    Inputs: offered outcome text.
    Output: True for Over lines, False for Under, GG-No, banned
    spellings and anything unparsed. Unparsed is never selectable
    by default, because selection needs a proven direction.
    """
    text = str(outcome or "").strip()
    match = _LINE_RE.match(text)
    return bool(match) and match.group(1).lower() == "over"


def exact_identity(market_name, specifier, outcome):
    """Return the exact booking identity triple, or None.

    Inputs: market name, specifier (may lawfully be empty),
    outcome text.
    Output: (market_name, specifier, outcome) strings, or None
    when market or outcome is absent. A leg without identity
    refuses downstream by name, never by substitution.
    """
    if not market_name or not outcome:
        return None
    return (str(market_name), str(specifier or ""), str(outcome))


def bookings_points_from_description(description):
    """Parse bookings points semantics from offered text only.

    Inputs: offered market description or settlement text.
    Output: {"yellow": points, "red": points} when both values
    are stated in the text, else None. One stated value is not
    enough, because the other would be assumed.
    Failure behaviour: missing or partial text returns None and
    the caller records the outcome named unpriced.
    """
    text = str(description or "")
    yellow = _YELLOW_PTS_RE.search(text)
    red = _RED_PTS_RE.search(text)
    if not yellow or not red:
        return None
    return {"yellow": float(yellow.group(1)),
            "red": float(red.group(1))}


def settlement_from_description(description):
    """Parse red and second yellow settlement from offered text.

    Inputs: offered market description or settlement text.
    Output: dict with second_yellow and sending_off keys, each
    the stated handling or None when the text is silent. Silence
    is reported, never filled from another bookmaker's rules.
    """
    text = str(description or "").lower()
    second = None
    if "second yellow" in text:
        second = "stated_in_description"
    sending = None
    if "sending off" in text or "sent off" in text:
        sending = "stated_in_description"
    return {"second_yellow": second, "sending_off": sending}


def _finite_positive(value):
    """True for a real positive number, never bool or NaN."""
    return (isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value) and value > 0)


def _count_over_prob(mu, line, variance_ratio):
    """P(count > line) under Poisson or negative binomial law.

    Inputs: expectation mu, offered line, measured variance to
    mean ratio. Ratio at or below 1 collapses to Poisson, which
    must be a measured result for cards, never a default.
    Output: probability in [0, 1]. Lines are half lines in this
    family; whole lines price the strict over mass and push mass
    stays with the settlement layer at landing.
    """
    threshold = int(math.floor(line))
    if variance_ratio <= 1.0:
        term = math.exp(-mu)
        cdf = term
        for k in range(1, threshold + 1):
            term *= mu / k
            cdf += term
        return max(0.0, min(1.0, 1.0 - cdf))
    # Negative binomial matched on mean and variance: size r and
    # success p with var = mu / p = variance_ratio * mu.
    p = 1.0 / variance_ratio
    r = mu * p / (1.0 - p)
    log_term = r * math.log(p)
    term = math.exp(log_term)
    cdf = term
    for k in range(1, threshold + 1):
        term *= (r + k - 1.0) / k * (1.0 - p)
        cdf += term
    return max(0.0, min(1.0, 1.0 - cdf))


def _team_expectation(rate_for, rate_against, sample, league_mean,
                      shrinkage_k):
    """Shrunk multiplicative team expectation, or None.

    Inputs: team cards for rate, opponent cards against rate,
    sample size, measured league mean per team, shrinkage k.
    Output: expectation, or None when any input is missing,
    non-finite, or the sample is below MIN_SAMPLE. No invented
    rate ever leaves this function.
    """
    if not (_finite_positive(rate_for)
            and _finite_positive(rate_against)
            and _finite_positive(league_mean)
            and _finite_positive(shrinkage_k)):
        return None
    if not isinstance(sample, (int, float)) or isinstance(sample, bool):
        return None
    if sample < MIN_SAMPLE:
        return None
    raw = rate_for * rate_against / league_mean
    weight = sample / (sample + shrinkage_k)
    return weight * raw + (1.0 - weight) * league_mean


def _referee_factor(referee, league_referee_mean):
    """Referee multiplier and named state, identity checked first.

    Inputs: referee dict with identity and average fields kept
    apart, plus the caller supplied league referee mean.
    Output: (factor, state). Factor is 1.0 with the unresolved
    reason unless identity resolves, the average record carries
    the same identity, and the league mean is a real number.
    """
    if not isinstance(referee, dict):
        return 1.0, REFEREE_UNRESOLVED_REASON
    identity = referee.get(REFEREE_IDENTITY_FIELD)
    average = referee.get(REFEREE_AVERAGE_FIELD)
    average_identity = referee.get("referee_average_identity")
    if (not identity or average_identity != identity
            or not _finite_positive(average)
            or not _finite_positive(league_referee_mean)):
        return 1.0, REFEREE_UNRESOLVED_REASON
    return average / league_referee_mean, "referee_resolved"


def price_cards(offered, rates, variance_ratio, league_mean,
                shrinkage_k, referee=None, league_referee_mean=None,
                description=""):
    """Price every offered cards and bookings outcome, or name why not.

    Inputs: offered rows as dicts with market_name, specifier and
    outcome; rates dict with home and away yellow_cards_for,
    yellow_cards_against, sample, and optional red rates;
    measured variance_ratio, league_mean per team and
    shrinkage_k; optional referee dict and league referee mean;
    offered description text for bookings points semantics.
    Output: list of rows, one per offered outcome, each with the
    exact identity triple, priced True with probability and
    selectable flag, or priced False with a named reason.
    Offered equals considered: no outcome is dropped silently.
    Failure behaviour: missing measured inputs name every row
    unpriced. Under rows price for census, selectable False.
    Bookings points rows price only when description semantics
    and both yellow and red rates are present.
    """
    rows = []
    measured = (_finite_positive(variance_ratio)
                and _finite_positive(league_mean)
                and _finite_positive(shrinkage_k))
    rates = rates if isinstance(rates, dict) else {}
    home_mu = away_mu = None
    thin = False
    if measured:
        home_mu = _team_expectation(
            rates.get("home_yellow_for"),
            rates.get("away_yellow_against"),
            rates.get("home_sample"), league_mean, shrinkage_k)
        away_mu = _team_expectation(
            rates.get("away_yellow_for"),
            rates.get("home_yellow_against"),
            rates.get("away_sample"), league_mean, shrinkage_k)
        samples = (rates.get("home_sample"), rates.get("away_sample"))
        thin = any(isinstance(s, (int, float))
                   and not isinstance(s, bool) and s < MIN_SAMPLE
                   for s in samples)
    factor, referee_state = _referee_factor(referee,
                                            league_referee_mean)
    points = bookings_points_from_description(description)
    red_home = rates.get("home_red_for")
    red_away = rates.get("away_red_for")
    for row in offered or []:
        if not isinstance(row, dict):
            continue
        market = row.get("market_name") or row.get("market") or ""
        specifier = row.get("specifier") or ""
        outcome = row.get("outcome") or row.get("selection_desc") or ""
        identity = exact_identity(market, specifier, outcome)
        base = {"identity": identity, "market_name": str(market),
                "specifier": str(specifier), "outcome": str(outcome),
                "family": classify(market),
                "referee_state": referee_state}
        match = _LINE_RE.match(str(outcome).strip())
        if identity is None or match is None:
            rows.append({**base, "priced": False,
                         "selectable": False,
                         "reason": "outcome_not_modelled"})
            continue
        if not measured:
            rows.append({**base, "priced": False,
                         "selectable": False,
                         "reason": "measured_inputs_owed"})
            continue
        if home_mu is None or away_mu is None:
            rows.append({**base, "priced": False,
                         "selectable": False,
                         "reason": THIN_SAMPLE_REASON if thin
                         else MISSING_DATA_REASON})
            continue
        name = str(market).lower()
        if "home" in name:
            mu = home_mu * factor
        elif "away" in name:
            mu = away_mu * factor
        else:
            mu = (home_mu + away_mu) * factor
        if base["family"] == "bookings":
            if points is None:
                rows.append({**base, "priced": False,
                             "selectable": False,
                             "reason": "bookings_points_semantics_"
                                       "not_in_offered_description"})
                continue
            if not (_finite_positive(red_home)
                    and _finite_positive(red_away)):
                rows.append({**base, "priced": False,
                             "selectable": False,
                             "reason": MISSING_DATA_REASON})
                continue
            # Points expectation from stated semantics only. The
            # count law runs on the points scale with the same
            # measured variance ratio; the landing slot refits a
            # points law on held-out data before promotion.
            yellow_mu = mu
            red_mu = (red_home + red_away) * factor
            if "home" in name:
                yellow_mu, red_mu = home_mu * factor, red_home * factor
            elif "away" in name:
                yellow_mu, red_mu = away_mu * factor, red_away * factor
            mu = yellow_mu * points["yellow"] + red_mu * points["red"]
        line = float(match.group(2))
        over = _count_over_prob(mu, line, variance_ratio)
        probability = over if match.group(1).lower() == "over" \
            else 1.0 - over
        rows.append({**base, "priced": True,
                     "probability": probability,
                     "expectation": mu,
                     "selectable": is_selectable_outcome(outcome)})
    return rows
