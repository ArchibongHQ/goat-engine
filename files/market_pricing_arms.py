"""Exact pricing arms for halves, result-and-totals and combos.

Every probability here is a sum over the existing half tensor. A
cell is (home first-half goals, away first-half goals, home
second-half goals, away second-half goals), so full-time, first-half
and second-half settlement scopes cannot be confused. The module
prices only market names whose settlement meaning is proved by the
name, outcome, specifier and existing settlement rules. Unknown or
uncertain variants return None, which the manifest records as
market_unmodeled. No probability is invented and no shadow family is
promoted by pricing it here.

The market identity is parsed once into a settlement predicate.
Parsing inside the tensor loop would repeat the same regular
expression work for every score cell and slow the story stage.
"""

import math
import re

__all__ = ["price_exact_outcome", "settlement_outcome",
           "PRICING_ARM_FAMILIES"]

PRICING_ARM_FAMILIES = frozenset(
    ("halves", "result_and_totals", "combos", "second_half_goals"))

_SETTLEMENTS = ("p_win", "p_half_win", "p_push", "p_half_loss",
                "p_loss")


def _clean(value):
    return " ".join(str(value or "").strip().split())


def _specifier_line(specifier):
    match = re.fullmatch(
        r"total\s*=\s*(\d+(?:\.\d+)?)", _clean(specifier).lower())
    return float(match.group(1)) if match else None


def _same_line(left, right):
    return left is not None and right is not None and \
        abs(left - right) < 1e-9


def _result(home, away):
    if home > away:
        return "home"
    if away > home:
        return "away"
    return "draw"


def _cover(label):
    text = _clean(label).lower().replace(" or ", "/")
    parts = {part.strip() for part in text.split("/")}
    if not parts or not parts <= {"home", "draw", "away"}:
        return None
    return parts


def _scope_scores(cell, scope):
    h1, a1, h2, a2 = cell
    if scope == "1h":
        return h1, a1
    if scope == "2h":
        return h2, a2
    return h1 + h2, a1 + a2


def _total_settlement(count, direction, line, allow_quarter=False):
    """Win, push, half-win, half-loss or loss for one total part."""
    if line is None or direction not in ("over", "under"):
        return None
    frac = line - math.floor(line)
    if abs(frac - 0.25) < 1e-9 or abs(frac - 0.75) < 1e-9:
        if not allow_quarter:
            return None
        lower = math.floor(line) + (0.0 if frac < 0.5 else 0.5)
        upper = lower + 0.5
        parts = [_total_settlement(count, direction, lower),
                 _total_settlement(count, direction, upper)]
        if parts == ["win", "win"]:
            return "win"
        if parts == ["loss", "loss"]:
            return "loss"
        if "push" in parts and "win" in parts:
            return "half_win"
        if "push" in parts and "loss" in parts:
            return "half_loss"
        return None
    if abs(count - line) < 1e-9:
        return "push"
    won = count > line if direction == "over" else count < line
    return "win" if won else "loss"


def _parse_total_part(part):
    match = re.fullmatch(
        r"(over|under)\s+(\d+(?:\.\d+)?)", _clean(part).lower())
    if not match:
        return None
    return match.group(1), float(match.group(2))


def _split_and(outcome):
    parts = [part.strip() for part in str(outcome or "").split("&")]
    return parts if len(parts) == 2 and all(parts) else None


def _result_predicate(scope, cover):
    def settle(cell):
        return "win" if _result(*_scope_scores(cell, scope)) in cover \
            else "loss"
    return settle


def _combo_total_predicate(scope, result_label, total_part, specifier):
    cover = _cover(result_label)
    parsed = _parse_total_part(total_part)
    if cover is None or parsed is None:
        return None
    direction, line = parsed
    spec_line = _specifier_line(specifier)
    if spec_line is not None and not _same_line(spec_line, line):
        return None
    # Offered combo totals use half lines. Integer and quarter combo
    # push or half-stake settlement is not proved by the market name,
    # so those variants stay unmodelled instead of guessed.
    if abs((line - math.floor(line)) - 0.5) > 1e-9:
        return None

    def settle(cell):
        home, away = _scope_scores(cell, scope)
        if _result(home, away) not in cover:
            return "loss"
        return _total_settlement(home + away, direction, line)
    return settle


def _combo_btts_predicate(result_scope, result_label, btts_scope,
                          yes_no):
    cover = _cover(result_label)
    answer = _clean(yes_no).lower()
    if cover is None or answer not in ("yes", "no"):
        return None

    def settle(cell):
        home, away = _scope_scores(cell, result_scope)
        b_home, b_away = _scope_scores(cell, btts_scope)
        won = (_result(home, away) in cover
               and (b_home > 0 and b_away > 0) == (answer == "yes"))
        return "win" if won else "loss"
    return settle


def _predicate(market, outcome, specifier="", desc=""):
    """Settlement predicate for one exact identity, or None.

    Banned directions price here for the evaluated record. Routing
    them away from selection is the caller's register duty.
    """
    name = _clean(market)
    label = _clean(outcome)
    low_name = name.lower()
    low_label = label.lower()

    match = re.fullmatch(r"(1st|2nd) half - 1x2", low_name)
    if match:
        cover = _cover(label)
        if cover is None or len(cover) != 1:
            return None
        return _result_predicate(
            "1h" if match.group(1) == "1st" else "2h", cover)

    match = re.fullmatch(r"(1st|2nd) half - draw no bet", low_name)
    if match:
        scope = "1h" if match.group(1) == "1st" else "2h"
        cover = _cover(label)
        if cover is None or len(cover) != 1 or "draw" in cover:
            return None

        def settle_dnb(cell, scope=scope, cover=cover):
            home, away = _scope_scores(cell, scope)
            if home == away:
                return "push"
            return "win" if _result(home, away) in cover else "loss"
        return settle_dnb

    match = re.fullmatch(r"(1st|2nd) half - double chance", low_name)
    if match:
        cover = _cover(label)
        if cover is None:
            return None
        return _result_predicate(
            "1h" if match.group(1) == "1st" else "2h", cover)

    if low_name in ("1st half - over/under", "2nd half - total",
                    "2nd half - over/under"):
        scope = "1h" if low_name.startswith("1st") else "2h"
        parsed = _parse_total_part(label)
        if parsed is None:
            return None
        direction, line = parsed
        spec_line = _specifier_line(specifier)
        if spec_line is not None and not _same_line(spec_line, line):
            return None

        def settle_total(cell, scope=scope, direction=direction,
                         line=line):
            home, away = _scope_scores(cell, scope)
            return _total_settlement(
                home + away, direction, line, allow_quarter=True)
        return settle_total

    if low_name == "highest scoring half":
        if low_label not in ("1st half", "2nd half", "equal"):
            return None

        def settle_highest(cell, wanted=low_label):
            first = cell[0] + cell[1]
            second = cell[2] + cell[3]
            actual = ("1st half" if first > second else
                      "2nd half" if second > first else "equal")
            return "win" if wanted == actual else "loss"
        return settle_highest

    match = re.fullmatch(r"(home|away) highest scoring half", low_name)
    if match:
        if low_label not in ("1st half", "2nd half", "equal"):
            return None
        side = match.group(1)

        def settle_team_highest(cell, side=side, wanted=low_label):
            first, second = ((cell[0], cell[2]) if side == "home"
                             else (cell[1], cell[3]))
            actual = ("1st half" if first > second else
                      "2nd half" if second > first else "equal")
            return "win" if wanted == actual else "loss"
        return settle_team_highest

    if low_name in ("1st h res or match res",
                    "1st half result or match result"):
        # Sportradar Unified Odds Feed market 1179. The raw
        # SportyBet payload marketGuide states: "Predict the
        # winning outcome of the 1st Half or Full Time. Only one
        # prediction has to occur for the bet to be a winner."
        # Outcome X therefore wins when the half-time result is
        # X or the full-time result is X. The offered identity
        # carries no specifier and voidProbability zero, so a
        # specifier or a cover label is an unproved variant.
        # Outcomes overlap: half-time draw and full-time home
        # pays both Draw and Home. There is no push case.
        if _clean(specifier):
            return None
        cover = _cover(label)
        if cover is None or len(cover) != 1:
            return None
        wanted = next(iter(cover))

        def settle_ht_or_ft(cell, wanted=wanted):
            h1, a1, h2, a2 = cell
            won = (_result(h1, a1) == wanted
                   or _result(h1 + h2, a1 + a2) == wanted)
            return "win" if won else "loss"
        return settle_ht_or_ft

    match = re.fullmatch(r"(home|away) to win either half", low_name)
    if match:
        if low_label not in ("yes", "no"):
            return None
        side = match.group(1)
        wanted = low_label == "yes"

        def settle_weh(cell, side=side, wanted=wanted):
            h1, a1, h2, a2 = cell
            won = ((h1 > a1 or h2 > a2) if side == "home"
                   else (a1 > h1 or a2 > h2))
            return "win" if won == wanted else "loss"
        return settle_weh

    # Half-scoped result and total combos. The imported settlement
    # rule proves HT DC total is first-half scope and 2nd Half DC
    # total is second-half scope for both parts.
    half_total_markets = {
        "ht dc and over/under": "1h",
        "1st half dc and over/under": "1h",
        "2nd half dc and over/under": "2h",
    }
    if low_name in half_total_markets:
        parts = _split_and(label)
        if parts is None:
            return None
        return _combo_total_predicate(
            half_total_markets[low_name], parts[0], parts[1], specifier)

    match = re.fullmatch(r"(1st|2nd) half - 1x2 & total", low_name)
    if match:
        parts = _split_and(label)
        if parts is None:
            return None
        scope = "1h" if match.group(1) == "1st" else "2h"
        return _combo_total_predicate(
            scope, parts[0], parts[1], specifier)

    if low_name in ("1x2 & over/under", "double chance & total"):
        parts = _split_and(label)
        if parts is None:
            return None
        return _combo_total_predicate(
            "ft", parts[0], parts[1], specifier)

    if low_name == "over/under & gg/ng":
        parts = _split_and(label)
        if parts is None:
            return None
        parsed = _parse_total_part(parts[0])
        answer = _clean(parts[1]).lower()
        if parsed is None or answer not in ("yes", "no"):
            return None
        direction, line = parsed
        spec_line = _specifier_line(specifier)
        if spec_line is not None and not _same_line(spec_line, line):
            return None
        if abs((line - math.floor(line)) - 0.5) > 1e-9:
            return None
        wanted = answer == "yes"

        def settle_over_gg(cell, direction=direction, line=line,
                           wanted=wanted):
            home, away = _scope_scores(cell, "ft")
            total = _total_settlement(home + away, direction, line)
            btts = (home > 0 and away > 0) == wanted
            return "win" if total == "win" and btts else "loss"
        return settle_over_gg

    match = re.fullmatch(
        r"(home team|away team|draw) or (over|under) x\.5", low_name)
    if match:
        if low_label not in ("yes", "no"):
            return None
        spec_line = _specifier_line(specifier)
        desc_match = re.search(
            r"\b(?:over|under)\s+(\d+(?:\.\d+)?)\b",
            _clean(desc).lower())
        desc_line = float(desc_match.group(1)) if desc_match else None
        if spec_line is not None and desc_line is not None and \
                not _same_line(spec_line, desc_line):
            return None
        line = spec_line if spec_line is not None else desc_line
        if line is None or abs((line - math.floor(line)) - 0.5) > 1e-9:
            return None
        side = {"home team": "home", "away team": "away",
                "draw": "draw"}[match.group(1)]
        direction = match.group(2)
        wanted = low_label == "yes"

        def settle_or_total(cell, side=side, direction=direction,
                            line=line, wanted=wanted):
            home, away = _scope_scores(cell, "ft")
            total_won = (home + away > line if direction == "over"
                         else home + away < line)
            won = _result(home, away) == side or total_won
            return "win" if won == wanted else "loss"
        return settle_or_total

    match = re.fullmatch(r"(home team|away team|draw) or gg/ng",
                         low_name)
    if match:
        if low_label not in ("yes", "no"):
            return None
        side = {"home team": "home", "away team": "away",
                "draw": "draw"}[match.group(1)]
        wanted = low_label == "yes"

        def settle_or_gg(cell, side=side, wanted=wanted):
            home, away = _scope_scores(cell, "ft")
            won = _result(home, away) == side or (home > 0 and away > 0)
            return "win" if won == wanted else "loss"
        return settle_or_gg

    # Shadow combos. Pricing records proof only. The caller keeps
    # every combo leg ineligible until the family proof bar passes.
    if low_name in ("1x2 & gg/ng", "double chance & gg/ng"):
        parts = _split_and(label)
        if parts is None:
            return None
        return _combo_btts_predicate(
            "ft", parts[0], "ft", parts[1])

    match = re.fullmatch(r"(1st|2nd) half - (?:1x2|dc) & gg/ng",
                         low_name)
    if match:
        parts = _split_and(label)
        if parts is None:
            return None
        scope = "1h" if match.group(1) == "1st" else "2h"
        return _combo_btts_predicate(
            scope, parts[0], scope, parts[1])

    match = re.fullmatch(
        r"dc & (1st|2nd) half both teams score", low_name)
    if match:
        parts = _split_and(label)
        if parts is None:
            return None
        scope = "1h" if match.group(1) == "1st" else "2h"
        # Double chance is full-time scope. Both-teams-to-score is
        # the named half scope. The scopes are deliberately apart.
        return _combo_btts_predicate("ft", parts[0], scope, parts[1])

    return None


def settlement_outcome(cell, market, outcome, specifier="", desc=""):
    """Settlement for one half-score cell, or None if unproved."""
    if not isinstance(cell, tuple) or len(cell) != 4:
        return None
    predicate = _predicate(market, outcome, specifier, desc)
    return predicate(cell) if predicate else None


def _line_for(market, outcome, specifier, desc):
    spec_line = _specifier_line(specifier)
    if spec_line is not None:
        return spec_line
    parsed = None
    parts = _split_and(outcome)
    if parts:
        parsed = _parse_total_part(parts[1]) or _parse_total_part(parts[0])
    if parsed:
        return parsed[1]
    parsed = _parse_total_part(outcome)
    if parsed:
        return parsed[1]
    match = re.search(r"\b(?:over|under)\s+(\d+(?:\.\d+)?)\b",
                      _clean(desc).lower())
    return float(match.group(1)) if match else None


def price_exact_outcome(tensor, market, outcome, specifier="",
                        desc=""):
    """Settlement probability vector for one exact offered outcome.

    Returns None for an empty tensor or an unproved variant. The
    vector sums to one. ``p_win`` is outright win mass. Push and
    half settlement mass stay separate for the leg probability and
    expected-value code.
    """
    if not isinstance(tensor, dict) or not tensor:
        return None
    predicate = _predicate(market, outcome, specifier, desc)
    if predicate is None:
        return None
    total = sum(p for p in tensor.values()
                if isinstance(p, (int, float)) and p > 0)
    if total <= 0:
        return None
    vector = {key: 0.0 for key in _SETTLEMENTS}
    for cell, probability in tensor.items():
        if not isinstance(probability, (int, float)) \
                or probability <= 0:
            continue
        settled = predicate(cell)
        if settled is None:
            return None
        vector["p_" + settled] += probability / total
    vector["line"] = _line_for(market, outcome, specifier, desc)
    return vector
