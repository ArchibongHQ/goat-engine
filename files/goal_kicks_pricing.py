"""Goal-kicks pricing shadow candidate (lane 4442, 28 Dec 2026).

Purpose: price every offered full-time goal-kicks line and 1X2
for the census, so the family stops sitting record only inside
the lumped cards, shots, fouls and offsides register family.
This is slice C of lane 4427 inside sub-slice 13f, branch
candidate only. Register stage, coverage stage, selector
wiring and the grading harvest land together at the position
19 slot. Nothing here reaches a board by itself.

Shadow first: selectable is False on every row until the
proof bar reading is recorded, the same rule as the other
count families. Under is banned direction and stays never
selectable even after any future selection-on decision.

No constants are invented here. Lane 4427 counted a mean of
8.79 goal kicks per team per match and a pooled variance over
mean of about 1.5 on the 28 December 2026 board, and stated
plainly that the pooled ratio mixes team and league
differences, so it is starting evidence only. League mean,
variance ratio and shrinkage are therefore caller supplied
measured inputs, and pricing refuses by name without them.
Corners constants measure a different count and are never
copied into this family.

Model shape follows the fouls pricing candidate. Team
expectation is multiplicative: goal kicks for rate times
opponent goal kicks against rate over the league mean, shrunk
toward the league mean by n over n plus k. Lines price with a
negative binomial count law because match counts spread wider
than Poisson allows. Inputs are stated plainly because goal
kicks correlate with opponent shots and territory: that
correlation is unmeasured, so no territory term enters the
price, and the 1X2 treats the two team count laws as
independent. Both limits print on every priced row basis.
The held-out check at the slot compares against the market
prior before any promoted label.

First-half spellings return named unpriced rows. No half
split is measured yet, and no half share is invented from
the full-time count. Every row carries the exact market
name, specifier and outcome triple the booking identity
check reloads, and offered equals considered: no outcome is
silently dropped. No odds ceiling, no odds floor, no league
cap, no watchlist after signing. Thin samples quarantine
with no invented rate. Missing data reads
not_publicly_available.
"""

import math
import re

__all__ = [
    "MIN_SAMPLE", "RATE_MAX_PG", "SHADOW",
    "VARIANCE_RATIO_SOURCE",
    "classify", "classify_market", "is_selectable_outcome",
    "team_expectations", "nb_over_prob",
    "price_goal_kicks", "price_offered",
]

# Last-5 rate source in the batch drivers: min sample 5,
# smaller samples quarantined rather than shrunk into a
# fake rate. Same basis as the sibling count families.
MIN_SAMPLE = 5
# Corruption guard, not a measurement. Lane 4427 observed a
# single-match range of 0 to 22 goal kicks per team. A
# per-game average above 40 is not credible and refuses by
# name instead of pricing corruption.
RATE_MAX_PG = 40.0
# Shadow until the proof bar reading is recorded. Selection
# stays off by construction in this candidate.
SHADOW = True
# Honest state until a held-out goal-kicks measurement
# record exists. The landing slot replaces this only with
# that record attached.
VARIANCE_RATIO_SOURCE = "unmeasured_owed"

_LINE_RE = re.compile(r"^(Over|Under)\s+(\d+(?:\.\d+)?)$", re.I)
_1X2_OUTCOMES = {"1": "home", "x": "draw", "2": "away",
                 "home": "home", "draw": "draw", "away": "away"}


def classify(name):
    """Family for a market name, or "goal_kicks" only here.

    Inputs: market name string. Output: "goal_kicks" when the
    name is a goal-kicks market, else None, so neighbouring
    families keep their own names and the lumped register
    family splits once. Failure behaviour: non-string input
    returns None, never raises.
    """
    if not isinstance(name, str):
        return None
    lname = " ".join(name.strip().lower().split())
    if "goal kick" in lname:
        return "goal_kicks"
    return None


def classify_market(name):
    """Alias of classify, matching the candidate family shape."""
    return classify(name)


def is_selectable_outcome(outcome):
    """True only for a lawful direction outcome, before shadow.

    Inputs: outcome name string. Output: True for Over lines
    and 1X2 home, draw and away outcomes, False for Under
    and anything unparsed. Shadow still forces selectable
    False on every priced row in this candidate; this helper
    records direction law only. Failure behaviour: never
    raises.
    """
    text = str(outcome or "").strip()
    match = _LINE_RE.match(text)
    if match:
        return match.group(1).lower() == "over"
    return text.lower() in _1X2_OUTCOMES


def _measured(measured):
    """Validated (league_mean, variance_ratio, k) or None.

    All three are caller supplied measurements. A missing,
    non-finite or out-of-range value refuses the whole price
    by name, because borrowing a constant from another
    family would invent a measurement that was never taken.
    Variance ratio below 1 is underdispersed and refuses;
    exactly 1 is the Poisson collapse and prices.
    """
    if not isinstance(measured, dict):
        return None
    mean = measured.get("league_mean")
    ratio = measured.get("variance_ratio")
    k = measured.get("shrinkage_k")
    for value in (mean, ratio, k):
        if (not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not math.isfinite(value)):
            return None
    if mean <= 0 or ratio < 1.0 or k < 0:
        return None
    return float(mean), float(ratio), float(k)


def _side(rates, side):
    """Validated (for, against, n) for one side, or an error.

    Booleans, non-finite and negative rates refuse as
    missing, because a corrupt rate priced anyway invents a
    probability. A rate above RATE_MAX_PG refuses with its
    own named error so corruption is told apart from
    absence.
    """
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


def team_expectations(rates, measured):
    """Expected goal kicks per team, or None.

    Inputs: rates dict with home and away for, against and
    n, and the measured dict from _measured. Output: dict
    with home, away, total and n, or None when inputs are
    missing, corrupt or either side is under MIN_SAMPLE.
    Failure behaviour: None, never an invented rate.
    price_goal_kicks names the reason from the same inputs.
    """
    parsed = _measured(measured)
    home, _ = _side(rates, "home")
    away, _ = _side(rates, "away")
    if parsed is None or home is None or away is None:
        return None
    league_mean, _, k = parsed
    n = min(home[2], away[2])
    if n < MIN_SAMPLE:
        return None
    w = n / (n + k) if n + k > 0 else 1.0
    raw_home = home[0] * away[1] / league_mean
    raw_away = away[0] * home[1] / league_mean
    lam_home = w * raw_home + (1.0 - w) * league_mean
    lam_away = w * raw_away + (1.0 - w) * league_mean
    return {"home": lam_home, "away": lam_away,
            "total": lam_home + lam_away, "n": n}


def _nb_pmf_list(mu, variance_ratio):
    """Count probabilities from zero to a safe upper bound.

    The bound sits twelve standard deviations past the mean
    so the dropped tail is far below census precision. The
    list is renormalised by its own sum at the caller when a
    partition must sum to one.
    """
    sd = math.sqrt(mu * variance_ratio)
    top = int(mu + 12.0 * sd + 50)
    if variance_ratio <= 1.0:
        pmf = math.exp(-mu)
        out = [pmf]
        for count in range(1, top + 1):
            pmf *= mu / count
            out.append(pmf)
        return out
    r = mu / (variance_ratio - 1.0)
    p = 1.0 / variance_ratio
    pmf = p ** r
    out = [pmf]
    for count in range(0, top):
        pmf *= (count + r) / (count + 1.0) * (1.0 - p)
        out.append(pmf)
    return out


def nb_over_prob(mu, line, variance_ratio):
    """Negative binomial (P(count over line), P(push)).

    Inputs: mean mu, offered line, measured variance ratio.
    Output: probability pair, push mass only on whole lines.
    Failure behaviour: non-positive mu returns (0.0, 0.0).
    Variance ratio at 1 collapses to Poisson.
    """
    mu = float(mu)
    line = float(line)
    if mu <= 0:
        return 0.0, 0.0
    whole = int(math.floor(line))
    pmfs = _nb_pmf_list(mu, variance_ratio)
    cdf = sum(pmfs[:whole + 1])
    push = pmfs[whole] if line == whole and whole < len(pmfs) else 0.0
    return max(0.0, min(1.0, 1.0 - cdf)), push


def _1x2_probs(exp, variance_ratio):
    """Home, draw and away count probabilities, summing to one.

    The two team count laws are treated as independent. That
    is a stated limit, not a finding: goal kicks correlate
    with territory, the correlation is unmeasured, and the
    held-out check owes the comparison before selection.
    """
    home = _nb_pmf_list(exp["home"], variance_ratio)
    away = _nb_pmf_list(exp["away"], variance_ratio)
    home = [p / sum(home) for p in home]
    away = [p / sum(away) for p in away]
    draw = sum(h * a for h, a in zip(home, away))
    home_win = 0.0
    away_cdf = 0.0
    for count, h in enumerate(home):
        if count > 0 and count - 1 < len(away):
            away_cdf += away[count - 1]
        home_win += h * away_cdf
    away_win = max(0.0, 1.0 - draw - home_win)
    total = home_win + draw + away_win
    return {"home": home_win / total, "draw": draw / total,
            "away": away_win / total}


def _shape(market):
    """Market shape: half, 1x2, home, away, total, or None.

    Spelling is read from the offered name tokens so the
    exact triple is preserved whatever the catalogue wording,
    while an ambiguous name refuses by name at the caller
    instead of guessing a side.
    """
    lname = " ".join(str(market).strip().lower().split())
    if "1st half" in lname or "first half" in lname:
        return "first_half"
    if "1x2" in lname:
        return "1x2"
    has_home = "home" in lname
    has_away = "away" in lname
    if has_home and has_away:
        return None
    if has_home:
        return "home"
    if has_away:
        return "away"
    return "total"


def _unpriced(market, specifier, outcome, reason):
    """One census row for an offered outcome that did not
    price, with the named reason. Offered equals considered:
    no outcome is silently dropped."""
    return {"market": market, "specifier": specifier,
            "outcome": outcome, "priced": False,
            "selectable": False, "shadow": SHADOW,
            "prob": None, "push": None, "reason": reason}


def price_goal_kicks(rates, offered, measured=None):
    """Price every offered goal-kicks outcome, shadow only.

    Inputs: rates as in team_expectations, offered list of
    dicts with market, specifier and outcomes mapping outcome
    name to odds, and the measured dict. Output: one row per
    offered outcome, in offered order, each with the exact
    market, specifier and outcome triple, priced flag,
    selectable always False while shadow, probability, push
    mass and basis, or a named unpriced reason. Failure
    behaviour: unmeasured inputs name measured_inputs_owed,
    missing rates name not_publicly_available, corrupt rates
    name rate_above_plausibility_cap, thin samples name
    thin_sample_quarantine, first-half spellings name
    first_half_basis_owed. Odds are carried for the caller
    edge calculation and never gate pricing.
    """
    offered = offered or []
    parsed = _measured(measured)
    home, home_err = _side(rates, "home")
    away, away_err = _side(rates, "away")
    if parsed is None:
        reason, expectations = "measured_inputs_owed", None
    elif home is None or away is None:
        # Corruption outranks absence in the named reason, so
        # a capped rate is never reported as merely missing.
        reason = "rate_above_plausibility_cap" if (
            "rate_above_plausibility_cap" in (home_err, away_err)
        ) else "not_publicly_available"
        expectations = None
    elif min(home[2], away[2]) < MIN_SAMPLE:
        reason, expectations = "thin_sample_quarantine", None
    else:
        reason = None
        expectations = team_expectations(rates, measured)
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
        shape = _shape(market)
        for outcome, odds in outcomes.items():
            if classify(market) != "goal_kicks":
                rows.append(_unpriced(market, specifier, outcome,
                                      "not_goal_kicks_family"))
                continue
            if shape == "first_half":
                rows.append(_unpriced(market, specifier, outcome,
                                      "first_half_basis_owed"))
                continue
            if shape is None:
                rows.append(_unpriced(market, specifier, outcome,
                                      "market_spelling_unmapped"))
                continue
            if expectations is None:
                rows.append(_unpriced(market, specifier, outcome,
                                      reason))
                continue
            _, variance_ratio, _ = parsed
            if shape == "1x2":
                side = _1X2_OUTCOMES.get(
                    str(outcome).strip().lower())
                if side is None:
                    rows.append(_unpriced(
                        market, specifier, outcome,
                        "outcome_not_recognised"))
                    continue
                prob = _1x2_probs(expectations, variance_ratio)[side]
                rows.append({
                    "market": market, "specifier": specifier,
                    "outcome": outcome, "priced": True,
                    "selectable": False, "shadow": SHADOW,
                    "prob": prob, "push": 0.0,
                    "mu": expectations["total"], "odds": odds,
                    "reason": None,
                    "basis": "independent_team_count_laws_unmeasured_correlation",
                })
                continue
            match = _LINE_RE.match(str(outcome).strip())
            if match is None:
                rows.append(_unpriced(market, specifier, outcome,
                                      "outcome_not_a_line"))
                continue
            mu = expectations[shape]
            line = float(match.group(2))
            over_prob, push = nb_over_prob(mu, line, variance_ratio)
            if match.group(1).lower() == "over":
                prob = over_prob
            else:
                # Census price only. Under is banned direction
                # and never selectable, whatever the probability.
                prob = max(0.0, 1.0 - over_prob - push)
            rows.append({
                "market": market, "specifier": specifier,
                "outcome": outcome, "priced": True,
                "selectable": False, "shadow": SHADOW,
                "prob": prob, "push": push, "mu": mu,
                "line": line, "odds": odds, "reason": None,
                "basis": "multiplicative_shrunk_negative_binomial",
            })
    return rows


def price_offered(rates, offered, measured=None):
    """Alias of price_goal_kicks, matching the candidate
    family shape."""
    return price_goal_kicks(rates, offered, measured)
