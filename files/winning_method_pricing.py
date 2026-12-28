"""Winning method pricing candidate, lane 4410, slice 11a.

Purpose: price every offered Winning Method outcome, or name why it
cannot be priced. Regular-time mass comes from an independent Poisson
score grid. Overtime and penalties mass needs caller-supplied fitted
inputs with provenance. Nothing here invents a scale or a shootout
prior, because an invented split would look like knowledge the engine
does not have. No paid data, no network, no credential.
"""

import math

_GRID_MAX = 15
_SIDES = ("home", "away", "draw")
_PHASES = {
    "in regular time": "regular",
    "in overtime": "overtime",
    "in extra time": "overtime",
    "on penalties": "penalties",
}


def _poisson_pmf(rate, k):
    """Poisson probability of exactly k events at the given rate."""
    return math.exp(-rate) * rate ** k / math.factorial(k)


def _result_masses(lh, la):
    """Home, draw and away mass from the score grid, plus tail mass.

    The grid truncates at _GRID_MAX goals each side and renormalises.
    Tail mass is returned so callers print what truncation dropped
    instead of hiding it inside the three masses.
    """
    home = draw = away = 0.0
    for h in range(_GRID_MAX + 1):
        ph = _poisson_pmf(lh, h)
        for a in range(_GRID_MAX + 1):
            p = ph * _poisson_pmf(la, a)
            if h > a:
                home += p
            elif h == a:
                draw += p
            else:
                away += p
    total = home + draw + away
    return home / total, draw / total, away / total, 1.0 - total


def _parse_outcome(outcome):
    """Read side and phase from an offered spelling, exactly.

    Returns (side, phase) or None. An unreadable spelling is refused
    by the caller, never guessed, because settlement semantics must
    come from the offered text.
    """
    text = " ".join(str(outcome or "").strip().lower().split())
    for side in _SIDES:
        if text.startswith(side + " "):
            phase = _PHASES.get(text[len(side) + 1:])
            if phase and not (side == "draw" and phase != "regular"):
                return side, phase
            return None
    return None


def _fitted_value(fitted, low, high):
    """Validate a fitted input and return (value, refusal reason).

    A fitted input is a dict with value, source and sample. A bare
    number has no provenance and is refused, so a default can never
    slip in dressed as a fit.
    """
    if fitted is None:
        return None, "fitted input missing, named unpriced"
    if not isinstance(fitted, dict) or not fitted.get("source") \
            or not fitted.get("sample"):
        return None, "fitted input lacks provenance, named unpriced"
    value = fitted.get("value")
    if not isinstance(value, (int, float)) or isinstance(value, bool) \
            or not math.isfinite(value) or not low < value < high:
        return None, "fitted input value out of range, named unpriced"
    return float(value), None


def price_winning_method(offered, lh=None, la=None, overtime_scale=None,
                         shootout_home=None, two_legged=False,
                         to_qualify_home=None):
    """Price offered Winning Method rows, one census row per offer.

    Inputs: offered rows carrying market, specifier, outcome and odds;
    lh and la team goal expectation; overtime_scale and shootout_home
    fitted dicts; two_legged guard flag; optional To Qualify home
    probability for the consistency print.
    Output: list of rows with the exact triple, probability or None,
    selectable flag, and a named reason wherever pricing refused or a
    warning applies. Offered equals considered, nothing drops.
    Failure behaviour: bad inputs refuse per row by name. This function
    never raises on offered data and never invents a split.
    """
    rows = []
    parsed = [_parse_outcome(r.get("outcome")) for r in offered]
    has_overtime_shape = any(p and p[1] != "regular" for p in parsed)

    scale, scale_reason = _fitted_value(overtime_scale, 0.0, 1.0)
    shoot, shoot_reason = _fitted_value(shootout_home, 0.0, 1.0)

    masses = None
    if lh is not None and la is not None and lh > 0 and la > 0:
        masses = _result_masses(float(lh), float(la))

    advance_home = None
    if masses and scale is not None:
        ot_home, ot_draw, ot_away, _ = _result_masses(
            float(lh) * scale, float(la) * scale)
        if shoot is not None:
            advance_home = masses[0] + masses[1] * (
                ot_home + ot_draw * shoot)
    else:
        ot_home = ot_draw = ot_away = None

    for offer, shape in zip(offered, parsed):
        row = {
            "market": offer.get("market"),
            "specifier": offer.get("specifier", ""),
            "outcome": offer.get("outcome"),
            "odds": offer.get("odds"),
            "probability": None,
            "selectable": False,
            "reason": None,
            "tail_mass": masses[3] if masses else None,
            "advance_home": advance_home,
        }
        rows.append(row)
        if two_legged:
            row["reason"] = "two-legged tie skipped and named"
            continue
        if shape is None:
            row["reason"] = "outcome spelling unreadable, named unpriced"
            continue
        if masses is None:
            row["reason"] = "goal expectation Not publicly available"
            continue
        side, phase = shape
        ph, pd, pa, _ = masses
        if phase == "regular":
            row["probability"] = {"home": ph, "draw": pd, "away": pa}[side]
            if side == "draw" and has_overtime_shape:
                row["reason"] = (
                    "draw in regular time overlaps overtime outcomes, "
                    "priced at draw mass, not part of the partition")
        elif scale is None:
            row["reason"] = "overtime " + scale_reason
            continue
        elif phase == "overtime":
            row["probability"] = pd * (ot_home if side == "home"
                                       else ot_away)
        elif shoot is None:
            row["reason"] = "shootout " + shoot_reason
            continue
        else:
            row["probability"] = pd * ot_draw * (
                shoot if side == "home" else 1.0 - shoot)
        odds = offer.get("odds")
        if row["probability"] is not None and isinstance(
                odds, (int, float)) and odds > 1.0:
            row["selectable"] = True
        elif row["probability"] is not None:
            row["reason"] = row["reason"] or "odds missing or not above one"

    if advance_home is not None and to_qualify_home is not None:
        gap = abs(advance_home - float(to_qualify_home))
        if gap > 0.005:
            note = ("advance mass disagreement with To Qualify, "
                    "gap %.4f, printed not reconciled" % gap)
            for row in rows:
                if row["probability"] is not None and not row["reason"]:
                    row["reason"] = note
                    break
    return rows
