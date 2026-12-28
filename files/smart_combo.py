"""Smart Combo selectable arm, lane 4401 candidate.

Purpose: one token grammar and one settlement predicate for
Smart Combo and pre-canned team combo outcomes, priced as a
joint sum over score grid cells. Shadow pricing and grading
each carry a private copy of this predicate today and can
drift; this module is the shared arm the position 19 slot
wires into both, so pricing and grading cannot disagree.

Token grammar, bound here: result tokens home, draw, away,
home/draw, 1x, draw/away, x2, home/away, 12; both-teams-score
tokens gg, yes, ng, no; total tokens over line, under line.
Tokens join with slashes. Every token must parse. One unknown
token, for example corners, cards, a named player or a timing
leg, makes the whole outcome named unpriced. A partial parse
never prices the parsed part alone, and no de-vigged fair
probability is manufactured, because one pre-canned outcome
is not a partition of anything.

Register stage move, selector wiring and caller wiring stay
with the position 19 slot. This module selects nothing by
itself in production and books nothing. It returns a census:
every input row appears once, selectable or refused by name,
so offered equals considered and nothing drops silently.
"""
import re

__all__ = ["parse_tokens", "smart_combo_wins", "selectable_rows"]

_RESULT_TOKENS = {
    "home": lambda h, a: h > a,
    "draw": lambda h, a: h == a,
    "away": lambda h, a: h < a,
    "home/draw": lambda h, a: h >= a,
    "1x": lambda h, a: h >= a,
    "draw/away": lambda h, a: h <= a,
    "x2": lambda h, a: h <= a,
    "home/away": lambda h, a: h != a,
    "12": lambda h, a: h != a,
}
_GG_TOKENS = {
    "gg": lambda h, a: h > 0 and a > 0,
    "yes": lambda h, a: h > 0 and a > 0,
    "ng": lambda h, a: h == 0 or a == 0,
    "no": lambda h, a: h == 0 or a == 0,
}
_TOTAL_RE = re.compile(r"(over|under)\s+(\d+(?:\.\d+)?)")
# Double chance spellings contain the token separator slash, so
# they are protected before splitting and restored after.
_DC_SPELLINGS = ("home/draw", "draw/away", "home/away")
_GRID_MASS_TOLERANCE = 0.02


def parse_tokens(outcome):
    """Return the token list for one outcome, or None.

    Input is the offered outcome text. Output tokens are lower
    case, stripped, in offered order. None means at least one
    token sits outside the bound grammar, so the semantics are
    not proven and nothing may price or grade from a guess.
    """
    text = " ".join(str(outcome or "").split()).lower()
    if not text:
        return None
    for spelling in _DC_SPELLINGS:
        text = text.replace(spelling, spelling.replace("/", "\x00"))
    tokens = [part.strip().replace("\x00", "/")
              for part in text.split("/")]
    if not tokens or any(not token for token in tokens):
        return None
    for token in tokens:
        if token in _RESULT_TOKENS or token in _GG_TOKENS:
            continue
        if _TOTAL_RE.fullmatch(token):
            continue
        return None
    return tokens


def _token_wins(token, home, away):
    """True or False for one proven token at one scoreline."""
    if token in _RESULT_TOKENS:
        return _RESULT_TOKENS[token](home, away)
    if token in _GG_TOKENS:
        return _GG_TOKENS[token](home, away)
    match = _TOTAL_RE.fullmatch(token)
    line = float(match.group(2))
    total = home + away
    return total > line if match.group(1) == "over" else total < line


def smart_combo_wins(outcome, home, away):
    """Settlement truth for one Smart Combo outcome.

    Inputs are the outcome text and the realised home and away
    goals in the market scope. Output is True when every token
    wins, False when any token loses, and None when any token
    is unproven, so the caller refuses by name. Pricing sums
    grid cells through this same predicate, which is what
    keeps the priced number and the graded result one truth.
    """
    tokens = parse_tokens(outcome)
    if tokens is None:
        return None
    return all(_token_wins(token, home, away) for token in tokens)


def _banned_token(tokens):
    """True when a part is Under direction or GG-No.

    Judged on the parsed tokens, never assumed from the family:
    a lawful Over part does not launder a banned part.
    """
    return any(token in ("ng", "no") or token.startswith("under")
               for token in tokens)


def _scope(market):
    """Market scope from the name: h1, h2 or ft."""
    low = str(market or "").lower()
    if "1st half" in low or low.startswith("ht "):
        return "h1"
    if "2nd half" in low:
        return "h2"
    return "ft"


def _grid_probability(tokens, grid):
    """Joint probability from grid cells, or a named refusal.

    The grid is rows of home goals over columns of away goals
    for the market scope. Mass must sit inside tolerance of
    one; a thin or broken grid refuses instead of pricing on
    a renormalised guess. The price is the cell sum where the
    predicate wins, never a product of marginals.
    """
    if not grid:
        return None, "grid_missing"
    mass = 0.0
    prob = 0.0
    try:
        for home, row_cells in enumerate(grid):
            for away, cell in enumerate(row_cells):
                if isinstance(cell, bool) \
                        or not isinstance(cell, (int, float)) \
                        or cell < 0:
                    return None, "grid_mass_unproven"
                mass += cell
                if all(_token_wins(t, home, away) for t in tokens):
                    prob += cell
    except TypeError:
        return None, "grid_mass_unproven"
    if abs(mass - 1.0) > _GRID_MASS_TOLERANCE:
        return None, "grid_mass_unproven"
    return prob, None


def selectable_rows(rows):
    """Return one census row per input row, selectable or refused.

    Input rows carry family, market, specifier, outcome, odds,
    grid for full-time scope and half_grid for half scope. A
    row is selectable only when the market is Smart Combo, the
    family stamp is combos where present, the exact market
    specifier outcome triple is complete for booking reload,
    odds are valid, every token parses, the scope grid prices
    a joint probability inside the open interval, and no part
    is banned direction. Banned rows still price for census.
    Failure behaviour is refusal by name on the same row,
    never an invented probability and never a silent drop.
    """
    out = []
    for row in rows or []:
        item = dict(row or {})
        item["selectable"] = False
        item["refusal"] = None
        item["prob"] = None
        item["joint_basis"] = None
        item["proof_bar"] = "combos"
        market = str(item.get("market") or "")
        item["scope"] = _scope(market)
        tokens = parse_tokens(item.get("outcome"))
        item["tokens"] = tokens
        if "smart combo" not in market.lower():
            item["refusal"] = "not_smart_combo"
        elif item.get("family") not in (None, "combos"):
            item["refusal"] = "family_not_combos"
        elif not market.strip() or item.get("specifier") is None \
                or not str(item.get("outcome") or "").strip():
            item["refusal"] = "identity_incomplete"
        elif isinstance(item.get("odds"), bool) \
                or not isinstance(item.get("odds"), (int, float)) \
                or item["odds"] <= 1.0:
            item["refusal"] = "odds_unproven"
        elif tokens is None:
            item["refusal"] = "smart_combo_token_unproven"
        else:
            grid = item.get("grid") if item["scope"] == "ft" \
                else item.get("half_grid")
            if item["scope"] != "ft" and not grid:
                item["refusal"] = "half_grid_missing"
            else:
                prob, refusal = _grid_probability(tokens, grid)
                item["prob"] = prob
                item["refusal"] = refusal
                if prob is not None:
                    item["joint_basis"] = "score_grid"
                    if _banned_token(tokens):
                        item["refusal"] = "banned_direction"
                    elif not 0.0 < prob < 1.0:
                        item["refusal"] = "probability_unproven"
                    else:
                        item["selectable"] = True
        item.pop("grid", None)
        item.pop("half_grid", None)
        out.append(item)
    return out
