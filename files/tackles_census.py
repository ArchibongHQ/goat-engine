"""Tackles census guard: offered rows considered, never priced.

Purpose: lane 4443 read 4,780 cached gismo match_statistics files across
three days and found no Tackles name, no tackles family in season team
stats, no tackles key in player stats, and no tackle event in timelines.
Tackles therefore have no rate basis today. This module keeps every
offered tackles row in the census with its exact market, specifier, and
outcome triple, selectable false by construction, probability absent,
and the missing basis named. It never proxies a rate from fouls,
possession, or any other stat, and it never drops a row silently.

Inputs: offered rows as mappings with market, specifier, outcome, and
optional odds. Outputs: census rows in offered order. Failure behaviour:
an unknown market spelling raises ValueError naming the spelling, so a
different family can never slip into this census. Incomplete identity
is kept as a named refusal row, not dropped.
"""

MISSING_BASIS = (
    "Not publicly available: no tackles rate in cached gismo payloads "
    "(lane 4443, 4,780 match_statistics files checked); settlement "
    "definition absent, successful tackles only or attempts too; "
    "never a proxy from fouls or possession"
)

BANNED_OUTCOMES = ("under", "no")


def _is_tackles_market(market):
    """True when the offered market name is a tackles spelling."""
    return "tackle" in market.lower()


def census_tackles_rows(offered):
    """Return one census row per offered tackles row, in offered order.

    Every row is selectable false with probability absent. Under and No
    rows also carry the banned direction label. A row with incomplete
    identity is kept and named as a refusal. An unknown market spelling
    raises ValueError naming it.
    """
    rows = []
    for item in offered:
        market = str(item.get("market") or "")
        specifier = str(item.get("specifier") or "")
        outcome = str(item.get("outcome") or "")
        if market and not _is_tackles_market(market):
            raise ValueError(
                "unknown tackles spelling refused by name: %r" % market)
        reasons = [MISSING_BASIS]
        if not market or not specifier or not outcome:
            reasons.append("incomplete identity: market, specifier, and "
                           "outcome must all be present as offered")
        if outcome.strip().lower() in BANNED_OUTCOMES:
            reasons.append("banned direction: Under and No are never "
                           "selectable")
        rows.append({
            "market": market,
            "specifier": specifier,
            "outcome": outcome,
            "odds": item.get("odds"),
            "selectable": False,
            "probability": None,
            "reason": "; ".join(reasons),
        })
    guard_tackles_rows(rows)
    return rows


def guard_tackles_rows(rows):
    """Reject any tackles census row claiming selection or probability.

    Raises ValueError naming the offending triple. Returns the rows
    unchanged when every row is unselectable with probability absent
    and a named reason.
    """
    for row in rows:
        triple = (row.get("market"), row.get("specifier"),
                  row.get("outcome"))
        if row.get("selectable") is not False:
            raise ValueError(
                "tackles census row must be selectable false: %r" % (triple,))
        if row.get("probability") is not None:
            raise ValueError(
                "tackles census row must carry no probability: %r" % (triple,))
        if not row.get("reason"):
            raise ValueError(
                "tackles census row must name its reason: %r" % (triple,))
    return rows
