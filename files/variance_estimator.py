"""Variance readings for count families, lane 4446 slice 2.

Purpose: emit the three bound readings for one family and one scope on
rows the caller froze from training days. Reading 1 is the raw marginal
ratio (sample variance over mean, the fit_variance_ratio formula).
Reading 2 is the conditional ratio around a supplied pre-match
expectation mu. Reading 3 is the alpha shape, variance equals mu plus
alpha times mu squared, with mu-binned Pearson ratios so a climbing
spread is visible instead of forced into one constant.

This module fits no expectation, reads no held-out day, prices nothing
and stamps nothing fitted. The held-out arm comparison and the fitted
decision belong to later slices judged by someone other than the
producer. A conditional ratio below 1.0 is reported below 1.0, never
clamped, because clamping in silence would price a wider spread than
the data shows.
"""

import math

MIN_USABLE_ROWS = 30
MIN_LEAGUE_TRAINING_MATCHES = 30
LEAGUE_SHRINK_K = 15
MIN_HELDOUT_FIXTURES = 170
MIN_HELDOUT_DAYS = 7
MAX_MU_BINS = 4


def _require_stamp(name, value):
    """Return a non-empty stamp string or raise ValueError.

    An unnamed value must never ship, so family, scope and conditioning
    are required on every reading this module emits.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} stamp is required")
    return value


def _finite_number(value):
    """Return float(value) when it is a finite real number, else None.

    Booleans are refused because True is not a count or an expectation.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _usable_rows(rows):
    """Split caller rows into usable (y, mu) pairs and named exclusions.

    Missing counts stay missing and are never read as zero. Invalid
    counts and expectations are excluded by name with counts, so the
    caller prints exactly what the reading left out.
    """
    usable = []
    excluded = {"missing_count": 0, "missing_mu": 0,
                "invalid_count": 0, "invalid_mu": 0}
    for row in rows or []:
        if not isinstance(row, dict) or row.get("y") is None:
            excluded["missing_count"] += 1
            continue
        if row.get("mu") is None:
            excluded["missing_mu"] += 1
            continue
        y = _finite_number(row["y"])
        if y is None or y < 0:
            excluded["invalid_count"] += 1
            continue
        mu = _finite_number(row["mu"])
        if mu is None or mu <= 0:
            excluded["invalid_mu"] += 1
            continue
        usable.append((y, mu))
    return usable, excluded


def _mu_bins(usable):
    """Pearson ratio per mu bin, equal-count bins sorted by mu.

    Counts ride every bin because a ratio without its denominator is
    not evidence. Bins are capped so small samples stay readable.
    """
    ordered = sorted(usable, key=lambda pair: pair[1])
    n = len(ordered)
    bin_count = min(MAX_MU_BINS, max(1, n // MIN_USABLE_ROWS))
    bins = []
    for index in range(bin_count):
        start = index * n // bin_count
        end = (index + 1) * n // bin_count
        chunk = ordered[start:end]
        if not chunk:
            continue
        pearson = sum((y - mu) ** 2 / mu for y, mu in chunk)
        bins.append({
            "n": len(chunk),
            "mu_min": chunk[0][1],
            "mu_max": chunk[-1][1],
            "mu_mean": sum(mu for _, mu in chunk) / len(chunk),
            "pearson_ratio": pearson / len(chunk),
        })
    return bins


def estimate_variance(rows, family, scope, conditioning, training_days,
                      fitted_params=0, heldout_fixtures=0,
                      heldout_days=0):
    """Return the three variance readings for one family and scope.

    Inputs: rows of {"y": count, "mu": pre-match expectation} frozen by
    the caller from training days; family, scope and conditioning
    stamps; the training day list; the number of fitted expectation
    parameters; held-out fixture and day counts for the size bar only.
    Output: a dict stamping every input beside raw_ratio,
    conditional_ratio, alpha, mu_bins and the refusal or stamp status.
    Failure behaviour: empty stamps raise ValueError; under 30 usable
    rows every reading is None with a named refusal; a conditional
    ratio below 1.0 sets the arm 5 flag and is never clamped.
    """
    family = _require_stamp("family", family)
    scope = _require_stamp("scope", scope)
    conditioning = _require_stamp("conditioning", conditioning)
    if not training_days:
        raise ValueError("training_days stamp is required")
    if fitted_params < 0:
        raise ValueError("fitted_params must not be negative")

    usable, excluded = _usable_rows(rows)
    n = len(usable)
    size_bar_met = (heldout_fixtures >= MIN_HELDOUT_FIXTURES
                    and heldout_days >= MIN_HELDOUT_DAYS)
    out = {
        "family": family,
        "scope": scope,
        "conditioning": conditioning,
        "training_days": list(training_days),
        "n_rows": len(rows or []),
        "n_usable": n,
        "excluded": excluded,
        "fitted_params": fitted_params,
        "heldout_fixtures": heldout_fixtures,
        "heldout_days": heldout_days,
        "raw_ratio": None,
        "conditional_ratio": None,
        "alpha": None,
        "mu_bins": [],
        "shape_hint": None,
        "conditional_below_one": False,
        "clamp_applied": False,
        "arm5_underdispersed_law_required": False,
        "fitted_stamp_allowed": size_bar_met,
        "decision_owed": True,
        "stamp_status": ("size_bar_met_decision_owed" if size_bar_met
                         else "underpowered_no_fitted_stamp"),
        "refusal": None,
    }
    if n < MIN_USABLE_ROWS or n - fitted_params <= 0:
        out["refusal"] = "usable_rows_below_30"
        return out

    counts = [y for y, _ in usable]
    mean = sum(counts) / n
    if mean > 0:
        variance = sum((y - mean) ** 2 for y in counts) / (n - 1)
        out["raw_ratio"] = variance / mean

    pearson = sum((y - mu) ** 2 / mu for y, mu in usable)
    conditional = pearson / (n - fitted_params)
    out["conditional_ratio"] = conditional
    out["conditional_below_one"] = conditional < 1.0
    out["arm5_underdispersed_law_required"] = conditional < 1.0

    # Alpha by least squares through the origin: squared residual minus
    # mu, regressed on mu squared. Negative alpha is reported as read,
    # never floored, for the same reason the ratio is never clamped.
    numerator = sum(mu * mu * ((y - mu) ** 2 - mu) for y, mu in usable)
    denominator = sum(mu ** 4 for _, mu in usable)
    out["alpha"] = numerator / denominator if denominator > 0 else None

    out["mu_bins"] = _mu_bins(usable)
    bins = out["mu_bins"]
    if (out["alpha"] is not None and out["alpha"] > 0
            and len(bins) >= 2
            and bins[-1]["pearson_ratio"] > bins[0]["pearson_ratio"]):
        out["shape_hint"] = "alpha"
    elif conditional < 1.0:
        out["shape_hint"] = "underdispersed"
    else:
        out["shape_hint"] = "constant_ratio"
    return out


def shrink_league_ratio(league_ratio, league_training_matches,
                        pooled_ratio):
    """Shrink one league ratio toward the pooled training ratio.

    Under 30 training matches the league keeps the pooled value and the
    refusal is named. At or above the floor the weight is n over n
    plus 15, matching the bound design. Inputs must be finite numbers;
    anything else raises ValueError rather than emitting a guess.
    """
    league = _finite_number(league_ratio)
    pooled = _finite_number(pooled_ratio)
    if league is None or pooled is None:
        raise ValueError("league and pooled ratios must be finite numbers")
    n = league_training_matches
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        raise ValueError("league_training_matches must be a count")
    if n < MIN_LEAGUE_TRAINING_MATCHES:
        return {
            "value": pooled,
            "weight": 0.0,
            "league_training_matches": n,
            "refusal": "league_training_matches_below_30",
        }
    weight = n / (n + LEAGUE_SHRINK_K)
    return {
        "value": weight * league + (1.0 - weight) * pooled,
        "weight": weight,
        "league_training_matches": n,
        "refusal": None,
    }
