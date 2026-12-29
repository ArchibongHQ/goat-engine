"""Double Chance Option E pricing: triple claim, cross-checked.

Purpose: one shared claim meaning for Double Chance selections
in snapshot wiring and the refresh bundle reader, per Peter
delegated decision of 29 December 2026. The three Double Chance
outcomes overlap, so their fair probabilities sum to 2, not 1.
The claim is the complete triple margin-removed on that basis:
raw implied probability divided by the margin factor, where
the margin factor is the raw sum divided by 2.

Cross-check: when the home, draw, away partition is complete
in the same snapshot, its margin-removed basic probabilities
derive a second claim for the same outcome. Disagreement by
more than 2 percentage points refuses by name, because crossed
or stale prices must not be averaged away. When the partition
is absent or incomplete, the triple prices alone and the
method label says no-cross-check, so no reader mistakes it
for a cross-checked claim.

Failure behaviour: every defect raises DoubleChanceError with
a named reason and no claim is produced. An incomplete triple,
an unknown outcome, unusable odds, or a triple whose solved
basic probabilities fall outside 0 to 1 all refuse. Nothing
here fetches, books or delivers anything.
"""

import math

CROSS_CHECK_TOLERANCE = 0.02

METHOD_CROSS_CHECKED = (
    "proportional_refresh_double_chance_triple_cross_checked")
METHOD_NO_CROSS_CHECK = (
    "proportional_refresh_double_chance_triple_no_cross_check")

# Canonical Double Chance outcome key to the basic results it
# covers. Aliases are the recorded SportyBet descriptions and
# the compact codes; anything else is unknown and refuses.
_DC_ALIASES = {
    "home or draw": "1x", "1x": "1x", "home/draw": "1x",
    "home or away": "12", "12": "12", "home/away": "12",
    "draw or away": "x2", "x2": "x2", "draw/away": "x2",
}
_DC_COVERS = {"1x": ("home", "draw"), "12": ("home", "away"),
              "x2": ("draw", "away")}
_PARTITION_ALIASES = {
    "home": "home", "1": "home",
    "draw": "draw", "x": "draw",
    "away": "away", "2": "away",
}


class DoubleChanceError(ValueError):
    """Named refusal: no Double Chance claim was produced."""


def _odds(value, label):
    """Usable decimal odds or a named refusal."""
    if isinstance(value, bool) \
            or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or value <= 1.0:
        raise DoubleChanceError(
            "double_chance_odds_unusable: %s %r" % (label, value))
    return float(value)


def _canonical(odds_by_desc, aliases):
    """Map recorded descriptions to canonical keys.

    A description naming no known outcome, or two descriptions
    naming the same outcome with different odds, refuses: the
    triple identity must be exact, never first-match.
    """
    found = {}
    for desc, odds in (odds_by_desc or {}).items():
        key = aliases.get(str(desc or "").strip().lower())
        if key is None:
            continue
        price = _odds(odds, desc)
        if key in found and found[key] != price:
            raise DoubleChanceError(
                "double_chance_outcome_conflict: %s" % key)
        found[key] = price
    return found


def triple_claim(odds_by_desc, outcome_desc):
    """Margin-removed claim percent for one outcome, or refuse.

    Requires the complete triple. Returns (claim_percent,
    outcome_key). The solved basic probabilities must each lie
    in 0 to 1, else the triple is impossible, for example from
    stale or crossed prices, and refuses by name.
    """
    wanted = _DC_ALIASES.get(
        str(outcome_desc or "").strip().lower())
    if wanted is None:
        raise DoubleChanceError(
            "double_chance_outcome_unknown: %r" % (outcome_desc,))
    triple = _canonical(odds_by_desc, _DC_ALIASES)
    missing = [key for key in _DC_COVERS if key not in triple]
    if missing:
        raise DoubleChanceError(
            "double_chance_triple_incomplete: missing %s"
            % ",".join(sorted(missing)))
    raw = {key: 1.0 / price for key, price in triple.items()}
    margin = sum(raw.values()) / 2.0
    fair = {key: value / margin for key, value in raw.items()}
    basic = {
        "home": (fair["1x"] + fair["12"] - fair["x2"]) / 2.0,
        "draw": (fair["1x"] + fair["x2"] - fair["12"]) / 2.0,
        "away": (fair["12"] + fair["x2"] - fair["1x"]) / 2.0,
    }
    if any(not 0.0 <= value <= 1.0 for value in basic.values()) \
            or not 0.0 < fair[wanted] < 1.0:
        raise DoubleChanceError(
            "double_chance_triple_impossible: %r" % (triple,))
    return round(100.0 * fair[wanted], 2), wanted


def partition_claim(odds_by_desc, outcome_key):
    """Partition-derived claim percent, or None if incomplete.

    An absent or incomplete partition is not a refusal; it is
    the no-cross-check state, labelled as such by the caller.
    A complete partition margin-removes in the normal way and
    the Double Chance claim is the sum of its two basic
    probabilities.
    """
    partition = _canonical(odds_by_desc, _PARTITION_ALIASES)
    if any(key not in partition
           for key in ("home", "draw", "away")):
        return None
    raw = {key: 1.0 / price for key, price in partition.items()}
    total = sum(raw.values())
    fair = {key: value / total for key, value in raw.items()}
    return round(
        100.0 * sum(fair[key] for key in _DC_COVERS[outcome_key]),
        2)


def option_e_claim(dc_odds_by_desc, outcome_desc,
                   partition_odds_by_desc=None):
    """Option E claim: (implied_percent, method_label).

    Prices the complete triple, cross-checks against the
    partition when complete, refuses disagreement beyond
    2 percentage points by name, and labels the triple-alone
    state no-cross-check when the partition is absent.
    """
    claim, key = triple_claim(dc_odds_by_desc, outcome_desc)
    derived = partition_claim(partition_odds_by_desc, key)
    if derived is None:
        return claim, METHOD_NO_CROSS_CHECK
    if abs(claim - derived) > 100.0 * CROSS_CHECK_TOLERANCE:
        raise DoubleChanceError(
            "double_chance_cross_check_disagreement: triple "
            "%.2f partition %.2f tolerance %.2f"
            % (claim, derived, 100.0 * CROSS_CHECK_TOLERANCE))
    return claim, METHOD_CROSS_CHECKED
