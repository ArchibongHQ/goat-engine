"""Own goal shadow pricing for offered named-event markets.

Purpose: every offered own goal row is considered and ends in one
named state, priced in shadow from a measured basis or named
unpriced with the specific missing basis. Selectable is false on
every row by construction. Selection-on needs the proof bar
reading recorded and a Peter gate, per lane 4426. Nothing here
selects or books. A shadow probability is evidence, never a pick.

Two lawful bases, neither invented: a measured own goal rate per
team with denominator and provenance, or a measured own goal
share of goals conceded applied to supplied goals conceded
expectations. Without one, rows stay named unpriced.
"""

import math

# Thin samples quarantine by name. Thirty is the fit refusal floor
# already used by the model core fit scaffold, reused here so a
# handful of harvested rows cannot price a rare event.
MIN_DENOMINATOR = 30


def _text(row, key):
    """Return one row field as stripped text, empty when absent."""
    if not isinstance(row, dict):
        return ""
    return str(row.get(key) or "").strip()


def _basis_lambda(basis):
    """Return (expected own goals, basis kind, refusal reason).

    Inputs: caller supplied measured basis dict, or None.
    Outputs: lambda and kind when the basis is measured and thick
    enough, else a named refusal. No rate or share is invented,
    and a basis without provenance is refused, because an
    unprovenanced number cannot be audited on a board.
    """
    if not isinstance(basis, dict) or not basis:
        return None, "", ("named unpriced: measured own goal rate "
                          "or share basis is missing, no rate "
                          "invented")
    if not str(basis.get("provenance") or "").strip():
        return None, "", ("named unpriced: own goal basis "
                          "provenance is missing, unprovenanced "
                          "numbers are refused")
    denominator = basis.get("denominator")
    if not isinstance(denominator, (int, float)) \
            or isinstance(denominator, bool) \
            or not math.isfinite(denominator):
        return None, "", ("named unpriced: own goal basis "
                          "denominator is missing, coverage "
                          "count owed")
    if denominator < MIN_DENOMINATOR:
        return None, "", ("thin_sample: own goal basis denominator "
                          "below 30, quarantined by name until "
                          "harvest coverage grows")
    kind = str(basis.get("kind") or "").strip().lower()
    if kind == "rate":
        home = basis.get("home_rate")
        away = basis.get("away_rate")
        if not _finite_nonnegative(home) \
                or not _finite_nonnegative(away):
            return None, "", ("named unpriced: measured own goal "
                              "rate per team is missing or "
                              "invalid, no rate invented")
        return home + away, "rate", ""
    if kind == "share":
        share = basis.get("share")
        home = basis.get("home_goals_conceded_expectation")
        away = basis.get("away_goals_conceded_expectation")
        if not _finite_nonnegative(share) or share > 1 \
                or not _finite_nonnegative(home) \
                or not _finite_nonnegative(away):
            return None, "", ("named unpriced: measured own goal "
                              "share or goals conceded expectation "
                              "is missing or invalid, no share "
                              "invented")
        return share * (home + away), "share", ""
    return None, "", ("named unpriced: own goal basis kind is "
                      "unknown, only measured rate or share "
                      "bases price in shadow")


def _finite_nonnegative(value):
    """Return True for a finite non-negative real number."""
    return isinstance(value, (int, float)) \
        and not isinstance(value, bool) \
        and math.isfinite(value) and value >= 0


def _poisson_at_least(lam, count):
    """Return P(X >= count) for a Poisson count with mean lam."""
    if count <= 0:
        return 1.0
    term = math.exp(-lam)
    total = term
    for k in range(1, count):
        term *= lam / k
        total += term
    return max(0.0, min(1.0, 1.0 - total))


def _outcome_probability(outcome, lam):
    """Return (probability, refusal reason) for one outcome.

    Yes and Over read the at-least tail. No and Under read the
    complement for census only. Unknown outcome spellings refuse
    by name, because guessing settlement would invent a rule.
    """
    text = outcome.strip().lower()
    if text == "yes":
        return _poisson_at_least(lam, 1), ""
    if text == "no":
        return math.exp(-lam), ""
    for prefix in ("over", "under"):
        if text.startswith(prefix):
            rest = text[len(prefix):].strip()
            try:
                line = float(rest)
            except ValueError:
                return None, ("named unpriced: own goal line is "
                              "unreadable, settlement spelling "
                              "owed from the offered row")
            if not math.isfinite(line) or line < 0:
                return None, ("named unpriced: own goal line is "
                              "invalid, never priced as zero")
            count = int(math.floor(line)) + 1
            over = _poisson_at_least(lam, count)
            return (over if prefix == "over" else 1.0 - over), ""
    return None, ("named unpriced: own goal outcome spelling is "
                  "unknown, settlement semantics owed from the "
                  "offered description or settled replay")


def price_own_goal_rows(rows, basis=None):
    """Price offered own goal rows in shadow, selectable false.

    Inputs: offered rows with name or desc, specifier, outcome
    and odds, plus a measured basis dict or None.
    Outputs: census dict with one row per offered row, offered
    equals considered, selected zero and booked zero always.
    Failure behaviour: missing basis, thin sample, unknown
    spelling and incomplete identity each name their reason on
    the row. Nothing drops silently and no probability is
    invented. No and Under price for census and are never
    selected. Odds are carried and never gate.
    """
    rows = list(rows or [])
    lam, kind, basis_reason = _basis_lambda(basis)
    out = []
    for row in rows:
        name = _text(row, "name") or _text(row, "desc")
        specifier = _text(row, "specifier")
        outcome = _text(row, "outcome")
        odds = row.get("odds") if isinstance(row, dict) else None
        record = {
            "market_name": name,
            "specifier": specifier,
            "outcome": outcome,
            "odds": odds,
            "probability": None,
            "selectable": False,
            "state": "named_unpriced",
            "reason": "",
            "basis_kind": kind,
            "expected_own_goals": lam,
        }
        if not name or not outcome:
            record["reason"] = ("named unpriced: incomplete exact "
                                "identity, market name and outcome "
                                "are both owed, row kept not "
                                "dropped")
            out.append(record)
            continue
        if "both halves under 1.5" in name.lower() \
                and outcome.lower() == "yes":
            record["state"] = "banned_direction"
            record["reason"] = ("banned direction: Both Halves "
                                "Under 1.5 Yes is never selected, "
                                "census only, 1.5 printed")
            out.append(record)
            continue
        if "own goal" not in name.lower():
            record["reason"] = ("named unpriced: unknown spelling "
                                "for own goal family, owned slice "
                                "or settlement evidence owed, "
                                "never guessed")
            out.append(record)
            continue
        if basis_reason:
            record["reason"] = basis_reason
            out.append(record)
            continue
        probability, reason = _outcome_probability(outcome, lam)
        if probability is None:
            record["reason"] = reason
            out.append(record)
            continue
        record["probability"] = probability
        record["state"] = "priced_shadow"
        if outcome.strip().lower() == "no" \
                or outcome.strip().lower().startswith("under"):
            record["reason"] = ("shadow census only: No and Under "
                                "are never selected, selectable "
                                "false")
        else:
            record["reason"] = ("shadow only: selectable false "
                                "until proof bar reading is "
                                "recorded and Peter gate opens "
                                "selection")
        out.append(record)
    return {
        "rows": out,
        "offered": len(rows),
        "considered": len(out),
        "selected": 0,
        "booked": 0,
    }
