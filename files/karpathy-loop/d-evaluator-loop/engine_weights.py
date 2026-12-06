#!/usr/bin/env python3
"""Engine-weight editable surface for the Karpathy Loop (Decision 7, 6 Dec 2026).

Peter approved widening the editable surface (6 Dec 2026 ~12:28 WAT):
the Loop may now propose changes to ENGINE WEIGHTS in staging — named
engine parameters with explicit values — not just the 11 probability
transforms in transforms.py. A proposal only becomes a keep if it beats
the baseline on held-out data (the frozen-evaluator gate, unchanged);
keeps remain proposals in staging and landing a keep is a separate step.

What is in scope (program.md SS1.6 item 1 — scoring/selection weights):
  * The calibration band discounts (PLAN_BANDS in goat_scoring.py):
    one discount per implied-probability band, subtracted from confidence.
  * The corner discount (CORNER_DISCOUNT in goat_scoring.py): a further
    discount on corners picks only.

What is NOT in scope (documented limitation, not a silent gap):
  * The combined-score weights (0.40 Edge / 0.20 Confidence / 0.15 Data /
    0.15 LowVar / 0.10 News) change PICK SELECTION, not the probability
    of a fixed pick, so they cannot be evaluated by log-loss on the
    frozen held-out picks. Evaluating them needs a re-pick: the engine's
    per-candidate component scores, which the Loop DB does not store
    (verdicts carry score_breakdown only for the SELECTED pick, and
    evaluated_families carries only the total combined_score per family,
    not the components). A re-pick harness is a follow-up, not part of
    this change. Combined-score weights are therefore NOT in
    ENGINE_WEIGHTS; proposing one is a validation error, not a crash.

How an engine-weight change is evaluated (the honest mechanism):
  A band/corner discount is subtracted from the pick's confidence, so
  changing it shifts the pick's scored probability by exactly
  (old_discount - new_discount) points. The transform applies that shift
  to p_raw — the same stand-in discipline as band_shift / corner_shift
  in transforms.py (a discount change is a probability change of a known
  size). The maker and the checker both apply it through this module, so
  they agree exactly; the gate (decide) judges the result on log-loss
  and the bootstrap CI exactly as for any transform.

Band assignment: the engine bands by MARGIN-REMOVED implied probability;
the held-out pick rows carry only fair = 1/odds (raw implied). The band
here is determined from fair. Near a band boundary the raw and
margin-removed implieds can fall in different bands, so a pick at a
boundary may be assigned the neighbouring band's discount. This is a
documented approximation: it is deterministic (maker and checker agree),
and the bands are 10 points wide, so only picks within the margin (~2-4
points) of a boundary are affected. The experiment measures whether the
discount change helps; the exact band edge is second-order.

Validation (same hardening as the restart fix pass): the parameter must
be an exact key of ENGINE_WEIGHTS (a dict lookup — no path traversal is
possible, the name is never used as a path), the value must be numeric
and inside [min, max]. A malformed spec raises ValueError, which the
runner logs as CRASH (never evaluated) or VIOLATION (bad params, before
the maker runs). No traversal, no evaluator touch: the parameter names
are engine weights, never file paths.

Stdlib only. No I/O. Pure functions, safe to import from any harness
module. The evaluator never imports this file.
"""

# Current engine values (goat_scoring.py PLAN_BANDS / CORNER_DISCOUNT,
# verified live 6 Dec 2026). The band discounts are in POINTS (percent).
ENGINE_WEIGHTS = {
    # Band discounts: parameter -> {current, min, max}.
    # Range 0-40 points: a discount is a subtraction from confidence, so
    # it is never negative and never larger than the largest band gap.
    "band_discount.0-10": {"current": 33, "min": 0, "max": 40,
                           "description": "PLAN_BANDS 0-10% band discount"},
    "band_discount.10-20": {"current": 23, "min": 0, "max": 40,
                            "description": "PLAN_BANDS 10-20% band discount"},
    "band_discount.20-30": {"current": 18, "min": 0, "max": 40,
                            "description": "PLAN_BANDS 20-30% band discount"},
    "band_discount.30-40": {"current": 15, "min": 0, "max": 40,
                            "description": "PLAN_BANDS 30-40% band discount"},
    "band_discount.40-50": {"current": 11, "min": 0, "max": 40,
                            "description": "PLAN_BANDS 40-50% band discount"},
    "band_discount.50-60": {"current": 11, "min": 0, "max": 40,
                            "description": "PLAN_BANDS 50-60% band discount"},
    "band_discount.60-70": {"current": 9, "min": 0, "max": 40,
                            "description": "PLAN_BANDS 60-70% band discount"},
    "band_discount.70-80": {"current": 12, "min": 0, "max": 40,
                            "description": "PLAN_BANDS 70-80% band discount"},
    "band_discount.80+": {"current": 12, "min": 0, "max": 40,
                          "description": "PLAN_BANDS 80%+ band discount"},
    # Corner discount: a further subtraction on corners picks only.
    "corner_discount": {"current": 4.0, "min": 0, "max": 10,
                        "description": "CORNER_DISCOUNT, corners picks only"},
}

# (lo, hi) implied-probability bounds per band, as fractions. Matches
# PLAN_BANDS in goat_scoring.py (0.00-0.10, ..., 0.80-1.0001).
_BAND_BOUNDS = {
    "0-10": (0.00, 0.10),
    "10-20": (0.10, 0.20),
    "20-30": (0.20, 0.30),
    "30-40": (0.30, 0.40),
    "40-50": (0.40, 0.50),
    "50-60": (0.50, 0.60),
    "60-70": (0.60, 0.70),
    "70-80": (0.70, 0.80),
    "80+": (0.80, 1.0001),
}


def _clip(p):
    return min(max(p, 1e-6), 1.0 - 1e-6)


def band_for_fair(fair):
    """Band label (e.g. '50-60') for a raw implied probability (fair=1/odds).

    Determined from fair because the held-out rows carry no
    margin-removed implied probability (see module docstring). Returns
    None when fair is missing.
    """
    if fair is None:
        return None
    for label, (lo, hi) in _BAND_BOUNDS.items():
        if lo <= fair < hi:
            return label
    return "80+"


def validate_engine_weight_spec(spec):
    """Validate an engine_weight spec. Raises ValueError on any failure.

    spec: the experiment spec dict. Expects spec["transform"] ==
    "engine_weight" and spec["params"] = {"parameter": <name>, "value":
    <number>}. The parameter must be an exact ENGINE_WEIGHTS key (dict
    lookup — no traversal possible) and the value numeric inside
    [min, max]. Returns (parameter, value) on pass.
    """
    params = spec.get("params")
    if not isinstance(params, dict):
        raise ValueError("engine_weight spec params must be an object")
    parameter = params.get("parameter")
    if not isinstance(parameter, str) or parameter not in ENGINE_WEIGHTS:
        raise ValueError(
            f"engine_weight parameter must be one of "
            f"{sorted(ENGINE_WEIGHTS)}, got {parameter!r}")
    if "value" not in params:
        raise ValueError("engine_weight spec missing param 'value'")
    try:
        value = float(params["value"])
    except (TypeError, ValueError):
        raise ValueError(
            f"engine_weight param 'value' must be numeric, "
            f"got {params['value']!r}")
    entry = ENGINE_WEIGHTS[parameter]
    if not entry["min"] <= value <= entry["max"]:
        raise ValueError(
            f"engine_weight {parameter!r} value {value} outside "
            f"[{entry['min']}, {entry['max']}]")
    return parameter, value


def apply_engine_weight(pick, spec):
    """Return the transformed model probability for one pick, or raise.

    Applies the engine-weight change as a probability shift of
    (old_discount - new_discount) points: a smaller discount raises the
    scored probability, a larger one lowers it. Band discounts apply
    only to picks in that band (band from fair); the corner discount
    applies only to corners picks. Picks outside the parameter's scope
    are returned unchanged. Raises ValueError on a malformed spec.
    """
    parameter, value = validate_engine_weight_spec(spec)
    p = pick.get("p_raw")
    if p is None:
        raise ValueError("pick has no p_raw; cannot transform")
    current = ENGINE_WEIGHTS[parameter]["current"]
    shift_points = current - value  # points; +ve = discount reduced = p up
    if parameter == "corner_discount":
        if pick.get("family") == "corners":
            return _clip(p + shift_points / 100.0)
        return p
    band = parameter.split(".", 1)[1]  # e.g. "50-60"
    if band_for_fair(pick.get("fair")) == band:
        return _clip(p + shift_points / 100.0)
    return p
