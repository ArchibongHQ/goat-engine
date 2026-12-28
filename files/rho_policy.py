"""rho_policy.py: the single owner for Dixon-Coles rho values.

Why this exists: three rho values could reach one fixture in one run
(deciding selector, fitted independent lambda, shadow diagnostic)
with no record of which one decided. This module is slice R1 of the
single-owner fix. It returns today's values unchanged, each with its
source named, and no consumer reads it yet, so no pick can move.
Later slices stamp the deciding verdict (R2), remove duplicate
literals (R3), and put the value choice to the owner with replay
evidence (R4). Choosing a governing value is not this module's job.

Values, unchanged from the surfaces they came from:
  deciding  -0.13, the selector grid M0 fallback used while the
            supplied cs_model.json is missing. Not fitted.
  fitted    per-division rho from data/f6_tables.json, else the
            pooled fitted value from the same table. The table is
            read, never copied, so a refit lands in one place.
  shadow    -0.10, the unfitted prior named in the shadow
            pre-registration. Record only, decides nothing.

Failure behaviour: a missing or malformed fitted table returns the
pooled fallback constant with source "pooled-fallback" and a named
failure, exactly where today's fitted surface does that, and never
invents a fitted value. An unknown surface raises ValueError, so
unrelated correlations (slip copula, day effect, serial rho) can
never be merged into this owner by accident.
"""

import json
import math
import os

__all__ = ["rho_for_surface"]

#: Deciding selector value today (selector_grid RHO_M0). Unchanged.
_RHO_DECIDING = -0.13
#: Shadow prior today (dixon_coles_shadow DEFAULT_RHO). Unchanged.
_RHO_SHADOW = -0.10
#: Pooled fitted value, last resort only when the table cannot be
#: read (independent_lambda RHO_POOLED_FALLBACK). Unchanged.
_RHO_POOLED_FALLBACK = -0.042

_TABLE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "data", "f6_tables.json")


def _row(value, source, fitted, failure=None):
    """One answer row: value, source and fitted flag always present."""
    row = {"value": value, "source": source, "fitted": fitted}
    if failure is not None:
        row["failure"] = failure
    return row


def _valid_rho(value):
    """A usable rho number, or None. Booleans and text never count,
    and the range matches the maths core check in model_core."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or not -0.5 <= number <= 0.5:
        return None
    return number


def _fitted_rho(division, table_path):
    """Fitted surface answer, reading the shared table each call so a
    refit or a test table is never masked by a stale cache."""
    try:
        with open(table_path or _TABLE_PATH) as handle:
            table = json.load(handle)
    except (OSError, ValueError) as exc:
        return _row(_RHO_POOLED_FALLBACK, "pooled-fallback", True,
                    failure="fitted_table_unreadable:%s"
                    % type(exc).__name__)
    if not isinstance(table, dict):
        return _row(_RHO_POOLED_FALLBACK, "pooled-fallback", True,
                    failure="fitted_table_not_an_object")
    per_division = table.get("rho_per_division")
    pooled = _valid_rho(table.get("rho_pooled"))
    if not isinstance(per_division, dict) or pooled is None:
        return _row(_RHO_POOLED_FALLBACK, "pooled-fallback", True,
                    failure="fitted_table_malformed")
    if division and division in per_division:
        value = _valid_rho(per_division[division])
        if value is None:
            return _row(_RHO_POOLED_FALLBACK, "pooled-fallback", True,
                        failure="fitted_division_value_malformed")
        return _row(value, "fitted", True)
    return _row(pooled, "pooled", True)


def rho_for_surface(surface, division=None, table_path=None):
    """Return today's rho for one surface, with its source named.

    Inputs: surface is "deciding", "fitted" or "shadow". Division is
    the fitted table key and is read only for the fitted surface.
    Table path exists for tests; production reads the bundled table.
    Output: dict with value, source, fitted, and failure only when
    the fitted table could not be used. Unknown surfaces raise
    ValueError naming the surface.
    """
    if surface == "deciding":
        return _row(_RHO_DECIDING, "m0_missing_cs_model", False)
    if surface == "shadow":
        return _row(_RHO_SHADOW, "shadow_prior_unfitted", False)
    if surface == "fitted":
        return _fitted_rho(division, table_path)
    raise ValueError("unknown rho surface: %r" % (surface,))
