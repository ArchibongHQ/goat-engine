"""Half/full (halftime/fulltime) joint pricing candidate.

Purpose: price the nine halftime/fulltime outcomes and their
total and both-teams-score combos from the same half tensor
the story selector already builds, so the family can move
from record only to shadow on proof instead of on a label.
Lane 4379 slice 2, position 19 after correct score. This
module alone changes no register stage and books nothing:
register, story probe, selector wiring and booking identity
land together at the slot.

Inputs: a caller-supplied tensor dict keyed by
(h1, a1, h2, a2) goal counts with probability values, as
selector_grid.half_tensor returns it, plus offered rows of
exact market name, specifier and outcome odds. The caller
keeps ownership of lambdas, first-half share and any state
adjustment. This module builds no grid and fetches nothing.

Outputs: one row per offered outcome carrying the exact
identity triple, a joint probability or a named refusal, and
a selectable flag that means lawful direction only. Live
stage is the register's word, never this module's.

Failure behaviour: a missing, malformed, negative,
non-finite or unnormalised tensor refuses every row by
name. Nothing is renormalised silently, no independence
between half and full result is assumed, and no probability
is invented. Under and both-teams-score No price for census
only and are never selectable. Odds are carried for the
caller edge calculation and never gate pricing.
"""

import math
import re

TOKENS = ("Home", "Draw", "Away")
_TOKEN_ALIASES = {"home": "Home", "1": "Home", "draw": "Draw",
                  "x": "Draw", "away": "Away", "2": "Away"}
_SUM_TOLERANCE = 1e-6
_PLAIN_MARKETS = {"halftime/fulltime", "ht/ft"}
_TOTAL_MARKETS = {"halftime/fulltime & total", "ht/ft & total",
                  "halftime/fulltime & 1st half total",
                  "ht/ft & 1st half total"}
_GG_MARKETS = {"halftime/fulltime & both teams score",
               "ht/ft & both teams score",
               "halftime/fulltime & both teams to score",
               "ht/ft & both teams to score"}
_OUTCOME_RE = re.compile(
    r"^\s*(home|draw|away|1|x|2)\s*/\s*(home|draw|away|1|x|2)\s*"
    r"(?:&\s*(over|under)\s+(\d+(?:\.\d+)?)|&\s*(yes|no))?\s*$",
    re.IGNORECASE)


def _tensor_refusal(tensor):
    """Named refusal reason for an unusable tensor, else None.

    A tensor the caller built is renormalised by construction,
    so a sum away from one means the wrong object arrived.
    Refusing beats quietly rescaling somebody else's numbers.
    """
    if not isinstance(tensor, dict) or not tensor:
        return "tensor_missing"
    total = 0.0
    for key, prob in tensor.items():
        if (not isinstance(key, tuple) or len(key) != 4
                or any(isinstance(v, bool)
                       or not isinstance(v, int) or v < 0
                       for v in key)):
            return "tensor_malformed"
        if (isinstance(prob, bool)
                or not isinstance(prob, (int, float))
                or not math.isfinite(prob)):
            return "tensor_malformed"
        if prob < 0:
            return "tensor_negative"
        total += prob
    if abs(total - 1.0) > _SUM_TOLERANCE:
        return "tensor_not_normalised"
    return None


def _result_token(home_goals, away_goals):
    """Home, Draw or Away for one period score."""
    if home_goals > away_goals:
        return "Home"
    if home_goals == away_goals:
        return "Draw"
    return "Away"


def half_full_cells(tensor):
    """Nine joint probabilities keyed by (half, full) tokens.

    Raises ValueError with the named refusal when the tensor
    is unusable, so direct callers fail loudly instead of
    reading a partial joint distribution as a price.
    """
    refusal = _tensor_refusal(tensor)
    if refusal:
        raise ValueError(refusal)
    cells = {(half, full): 0.0
             for half in TOKENS for full in TOKENS}
    for (h1, a1, h2, a2), prob in tensor.items():
        half = _result_token(h1, a1)
        full = _result_token(h1 + h2, a1 + a2)
        cells[(half, full)] += prob
    return cells


def margins(tensor):
    """(half margins, full margins) from the same tensor.

    The reconciliation proof for the slot: these margins must
    equal the half result and 1X2 prices the selector already
    publishes for the fixture, because all three read one
    joint distribution.
    """
    cells = half_full_cells(tensor)
    half = {token: sum(p for (h, _f), p in cells.items()
                       if h == token) for token in TOKENS}
    full = {token: sum(p for (_h, f), p in cells.items()
                       if f == token) for token in TOKENS}
    return half, full


def _parse_outcome(outcome):
    """(half, full, kind, value) for one outcome, else None.

    Kind is None for the plain nine, "over" or "under" with a
    line, or "gg_yes" or "gg_no". Anything else is named
    unparseable by the caller, never guessed.
    """
    match = _OUTCOME_RE.match(outcome or "")
    if not match:
        return None
    half = _TOKEN_ALIASES[match.group(1).lower()]
    full = _TOKEN_ALIASES[match.group(2).lower()]
    if match.group(3):
        return half, full, match.group(3).lower(), \
            float(match.group(4))
    if match.group(5):
        return half, full, "gg_" + match.group(5).lower(), None
    return half, full, None, None


def _joint_probability(tensor, market_key, parsed):
    """Joint cell sum for one parsed outcome on one market.

    Combos add their predicate inside the same tensor walk.
    Multiplying a half/full margin by a total margin would
    assume independence the fixture does not have, which is
    the defect lane 4379 named.
    """
    half_want, full_want, kind, line = parsed
    first_half_total = "1st half total" in market_key
    total = 0.0
    for (h1, a1, h2, a2), prob in tensor.items():
        if _result_token(h1, a1) != half_want:
            continue
        if _result_token(h1 + h2, a1 + a2) != full_want:
            continue
        if kind in ("over", "under"):
            goals = (h1 + a1) if first_half_total \
                else (h1 + h2 + a1 + a2)
            if kind == "over" and not goals > line:
                continue
            if kind == "under" and not goals < line:
                continue
        elif kind in ("gg_yes", "gg_no"):
            both = (h1 + h2 > 0) and (a1 + a2 > 0)
            if both != (kind == "gg_yes"):
                continue
        total += prob
    return total


def price_half_full(tensor, offered):
    """Price every offered half/full outcome or name it.

    Offered rows are dicts with market, specifier and an
    outcomes dict of outcome label to odds. Returns one row
    per outcome in offered order, exact triple preserved,
    so offered equals considered with no silent drop.
    """
    refusal = _tensor_refusal(tensor)
    rows = []
    for entry in offered or []:
        market = entry.get("market", "")
        specifier = entry.get("specifier", "")
        market_key = " ".join(
            str(market).strip().lower().split())
        for outcome, odds in (entry.get("outcomes")
                              or {}).items():
            row = {"market": market, "specifier": specifier,
                   "outcome": outcome, "odds": odds,
                   "prob": None, "priced": False,
                   "selectable": False, "reason": None}
            rows.append(row)
            if refusal:
                row["reason"] = refusal
                continue
            if market_key not in (_PLAIN_MARKETS
                                  | _TOTAL_MARKETS
                                  | _GG_MARKETS):
                row["reason"] = "market_spelling_unmapped"
                continue
            parsed = _parse_outcome(outcome)
            if parsed is None:
                row["reason"] = "outcome_unparseable"
                continue
            kind = parsed[2]
            if market_key in _PLAIN_MARKETS and kind is not None:
                row["reason"] = "outcome_unparseable"
                continue
            if market_key in _TOTAL_MARKETS \
                    and kind not in ("over", "under"):
                row["reason"] = "outcome_unparseable"
                continue
            if market_key in _GG_MARKETS \
                    and kind not in ("gg_yes", "gg_no"):
                row["reason"] = "outcome_unparseable"
                continue
            row["prob"] = _joint_probability(
                tensor, market_key, parsed)
            row["priced"] = True
            # Hard bans: Under and GG-No are census only.
            row["selectable"] = kind not in ("under", "gg_no")
            if not row["selectable"]:
                row["reason"] = "banned_direction_census_only"
    return rows
