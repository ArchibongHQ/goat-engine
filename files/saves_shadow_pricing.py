"""Saves shadow pricing, lane 4435, slot 13f first family.

Purpose: price offered Player Saves rows in shadow from last-5 team
saves rates that already arrive in enrichment, per lane 4428 Option A.
Shadow means selectable is False on every row by construction: nothing
here can be selected, booked, or delivered. Selection-on is a Peter
gate after calibration on scored boards and a grading feed that can
score saves, neither of which exists today.

Inputs are caller supplied measured values only. No league mean,
variance ratio, or goalkeeper is invented here. Missing data reads
not_publicly_available. Each GK 1+ Save in Each Half and H2H Player
Saves stay named unpriced: the half split basis and the joint basis do
not exist, and a product of marginals is never a joint price.
"""

import math
import re

# Outcome shape seen 28 December 2026: "Alfonso Pastor (Maritimo) 3+".
_PLAYER_SAVES_RE = re.compile(r"^(?P<name>.+?) \([^)]*\) (?P<line>\d+)\+$")

MIN_SAMPLE = 5
SHRINKAGE_K = 6.0


def _row(src, status, reason=None, probability=None, expectation=None):
    """One census row. Exact triple carried unchanged, never selectable."""
    return {
        "market_name": src.get("market_name"),
        "specifier": src.get("specifier"),
        "outcome": src.get("outcome"),
        "odds": src.get("odds"),
        "status": status,
        "reason": reason,
        "probability": probability,
        "expectation": expectation,
        "selectable": False,
        "shadow": True,
    }


def _tail_probability(expectation, line, variance_ratio):
    """P(N >= line) under a negative binomial count law.

    Variance ratio 1 collapses to Poisson. Ratio below 1 refuses by
    returning None, because underdispersion is unmeasured here.
    """
    if expectation <= 0 or line < 1:
        return None
    if variance_ratio is None:
        variance_ratio = 1.0
    if variance_ratio < 1.0:
        return None
    if variance_ratio == 1.0:
        # Poisson cumulative below the line.
        term = math.exp(-expectation)
        cumulative = term
        for k in range(1, line):
            term *= expectation / k
            cumulative += term
        return max(0.0, min(1.0, 1.0 - cumulative))
    # Negative binomial: variance = ratio * mean.
    r = expectation / (variance_ratio - 1.0)
    p = r / (r + expectation)
    term = p ** r
    cumulative = term
    for k in range(1, line):
        term *= (k - 1 + r) / k * (1.0 - p)
        cumulative += term
    return max(0.0, min(1.0, 1.0 - cumulative))


def price_saves_rows(rows, *, goalkeeper_name=None, goalkeeper_state=None,
                     team_saves_for_rate=None, sample_matches=None,
                     league_mean=None, opponent_sot_rate=None,
                     league_sot_mean=None, variance_ratio=None):
    """Price offered saves rows in shadow. Offered equals considered.

    Returns one census row per offered row, in order. Priced rows carry
    status priced_shadow. Every other row names its reason. Selectable
    is False on every row, always.
    """
    out = []
    for src in rows:
        market = (src.get("market_name") or "").strip()
        outcome = (src.get("outcome") or "").strip()
        if market == "Each GK 1+ Save in Each Half":
            out.append(_row(src, "unpriced", "half_split_basis_missing"))
            continue
        if market == "H2H Player Saves":
            out.append(_row(src, "unpriced", "joint_basis_missing"))
            continue
        if market != "Player Saves":
            out.append(_row(src, "refused", "market_spelling_unmapped"))
            continue
        match = _PLAYER_SAVES_RE.match(outcome)
        if not match:
            out.append(_row(src, "refused", "outcome_spelling_unmapped"))
            continue
        if not goalkeeper_name or match.group("name").strip() != goalkeeper_name:
            out.append(_row(src, "refused", "goalkeeper_identity_mismatch"))
            continue
        if goalkeeper_state == "changed":
            out.append(_row(src, "refused", "goalkeeper_change_quarantine"))
            continue
        if goalkeeper_state != "starter":
            out.append(_row(src, "refused", "goalkeeper_not_starter"))
            continue
        if team_saves_for_rate is None or league_mean is None:
            out.append(_row(src, "unpriced", "not_publicly_available"))
            continue
        if sample_matches is None or sample_matches < MIN_SAMPLE:
            out.append(_row(src, "refused", "thin_sample_quarantine"))
            continue
        n = float(sample_matches)
        weight = n / (n + SHRINKAGE_K)
        expectation = weight * float(team_saves_for_rate) \
            + (1.0 - weight) * float(league_mean)
        if opponent_sot_rate is not None and league_sot_mean:
            expectation *= float(opponent_sot_rate) / float(league_sot_mean)
        probability = _tail_probability(
            expectation, int(match.group("line")), variance_ratio)
        if probability is None:
            out.append(_row(src, "refused", "variance_ratio_underdispersed",
                            expectation=expectation))
            continue
        out.append(_row(src, "priced_shadow", None,
                        probability=probability, expectation=expectation))
    return out
