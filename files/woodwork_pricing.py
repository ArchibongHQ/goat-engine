"""Woodwork (posts and crossbars) pricing candidate, lane 4430.

Shadow first. Every row is selectable false until the proof bar reading is
recorded and the settlement questions in lane 4426 are evidenced from the
offered description or settled replay. Under shapes price for census only.

One count model, two readings. Expected hits per team come from the caller
supplied measured season average, shrunk toward a caller supplied measured
league mean by matches played. No rate, league mean, shrinkage weight or
variance ratio is invented here. Missing or unprovenanced measured inputs
refuse by name. Count law is Poisson at variance ratio one, negative
binomial above one, refused below one.

Offered spellings are only the four lane 4426 saw on 28 December 2026.
Unknown spellings stay named unpriced rows, so offered equals considered.
"""

import math
import re

OU_MARKETS = {"posts and crossbars o/u", "posts and crossbars over/under"}
ONE_X_TWO_MARKETS = {"1x2 posts and crossbars", "posts and crossbars 1x2"}
MIN_MATCHES = 5
MAX_AVG = 5.0
SETTLEMENT_QUESTIONS = (
    "frame_and_in",
    "penalty_frame",
    "post_then_crossbar",
    "deflected_onto_frame",
    "extra_time_shootout_exclusion",
    "hits_or_shots_that_hit",
)


def _pmf(k, mean, variance_ratio):
    """Count probability for one team or the match total.

    Inputs are a count, a positive mean and a variance ratio at or above
    one. Output is a probability in the unit interval. Poisson at ratio
    one, negative binomial above one with variance ratio times mean.
    """
    if mean <= 0:
        return 1.0 if k == 0 else 0.0
    if variance_ratio == 1.0:
        return math.exp(-mean + k * math.log(mean) - math.lgamma(k + 1))
    r = mean / (variance_ratio - 1.0)
    p = r / (r + mean)
    return math.exp(
        math.lgamma(k + r) - math.lgamma(r) - math.lgamma(k + 1)
        + r * math.log(p) + k * math.log1p(-p)
    )


def _over_probability(line, mean, variance_ratio):
    """Probability the count is strictly above a half line.

    The line must be a half line such as 0.5 or 1.5, so no push mass
    exists and Over plus Under sums to one by construction.
    """
    floor = math.floor(line)
    cdf = sum(_pmf(k, mean, variance_ratio) for k in range(floor + 1))
    return min(1.0, max(0.0, 1.0 - cdf))


def _shrunk(avg, matches, league_mean, shrinkage_matches):
    """Season average shrunk toward the league mean by matches played."""
    return (avg * matches + league_mean * shrinkage_matches) / (
        matches + shrinkage_matches
    )


def _input_refusal(inputs):
    """Name why measured inputs cannot price, or return None.

    Failure behaviour is refusal by name, never a guessed substitute.
    """
    if not str(inputs.get("provenance") or "").strip():
        return "measured_inputs_owed"
    for key in ("home_avg", "away_avg"):
        value = inputs.get(key)
        if value is None:
            return "not_publicly_available"
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return "not_publicly_available"
        if not math.isfinite(value) or value < 0 or value > MAX_AVG:
            return "rate_out_of_bounds"
    league_mean = inputs.get("league_mean")
    shrinkage = inputs.get("shrinkage_matches")
    if league_mean is None or shrinkage is None:
        return "measured_inputs_owed"
    if not (math.isfinite(league_mean) and 0 < league_mean <= MAX_AVG):
        return "measured_inputs_owed"
    if not (math.isfinite(shrinkage) and shrinkage >= 0):
        return "measured_inputs_owed"
    variance_ratio = inputs.get("variance_ratio", 1.0)
    if not math.isfinite(variance_ratio):
        return "measured_inputs_owed"
    if variance_ratio < 1.0:
        return "variance_ratio_underdispersed"
    for key in ("home_matches", "away_matches"):
        matches = inputs.get(key)
        if matches is None:
            return "not_publicly_available"
        if matches < MIN_MATCHES:
            return "thin_sample_quarantined"
    return None


def _parse_line(outcome, specifier):
    """Read a half line from the outcome text or the specifier.

    Returns the line as a float, or None when no half line is present.
    """
    for text in (outcome, specifier):
        match = re.search(r"(\d+(?:\.\d+)?)", str(text or ""))
        if match:
            line = float(match.group(1))
            if abs(line - math.floor(line) - 0.5) < 1e-9:
                return line
            return None
    return None


def price_woodwork_rows(offered, inputs):
    """Price every offered woodwork row, or name why it stays unpriced.

    Inputs: offered rows with market, specifier, outcome and odds, plus
    measured inputs carrying provenance. Output: one census row per
    offered row, exact triple carried, probability or named reason,
    selectable false on every row while shadow first stands.
    """
    refusal = _input_refusal(inputs)
    home_lam = away_lam = None
    variance_ratio = inputs.get("variance_ratio", 1.0)
    if refusal is None:
        home_lam = _shrunk(inputs["home_avg"], inputs["home_matches"],
                           inputs["league_mean"], inputs["shrinkage_matches"])
        away_lam = _shrunk(inputs["away_avg"], inputs["away_matches"],
                           inputs["league_mean"], inputs["shrinkage_matches"])

    rows = []
    for item in offered:
        market = str(item.get("market") or "")
        specifier = str(item.get("specifier") or "")
        outcome = str(item.get("outcome") or "")
        row = {
            "market": market,
            "specifier": specifier,
            "outcome": outcome,
            "odds": item.get("odds"),
            "probability": None,
            "selectable": False,
            "status": "unpriced",
            "reason": None,
            "settlement_unproven": True,
            "settlement_questions": SETTLEMENT_QUESTIONS,
            "basis": "season_average_shrunk",
        }
        key = market.strip().lower()
        if key not in OU_MARKETS and key not in ONE_X_TWO_MARKETS:
            row["reason"] = "market_spelling_unmapped"
            rows.append(row)
            continue
        if refusal is not None:
            row["reason"] = refusal
            rows.append(row)
            continue
        if key in OU_MARKETS:
            lowered = outcome.strip().lower()
            line = _parse_line(outcome, specifier)
            if line is None:
                row["reason"] = "outcome_line_unproven"
            elif lowered.startswith("over"):
                row["probability"] = _over_probability(
                    line, home_lam + away_lam, variance_ratio)
                row["status"] = "priced_shadow"
            elif lowered.startswith("under"):
                row["probability"] = 1.0 - _over_probability(
                    line, home_lam + away_lam, variance_ratio)
                row["status"] = "priced_census_only"
            else:
                row["reason"] = "outcome_not_a_line"
        else:
            side = outcome.strip().lower()
            side = {"1": "home", "home": "home", "x": "draw", "draw": "draw",
                    "2": "away", "away": "away"}.get(side)
            if side is None:
                row["reason"] = "outcome_side_unproven"
            else:
                masses = {"home": 0.0, "draw": 0.0, "away": 0.0}
                for home_hits in range(31):
                    home_p = _pmf(home_hits, home_lam, variance_ratio)
                    for away_hits in range(31):
                        p = home_p * _pmf(away_hits, away_lam, variance_ratio)
                        if home_hits > away_hits:
                            masses["home"] += p
                        elif home_hits == away_hits:
                            masses["draw"] += p
                        else:
                            masses["away"] += p
                total = sum(masses.values())
                row["probability"] = masses[side] / total if total > 0 else None
                row["status"] = "priced_shadow" if total > 0 else "unpriced"
                if total <= 0:
                    row["reason"] = "joint_mass_empty"
        rows.append(row)
    return rows
