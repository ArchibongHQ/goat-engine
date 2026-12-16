#!/usr/bin/env python3
"""Market breadth shadow stage (issue 457).

16 Dec: median 59 market entries and 235 priced outcomes offered per
selected fixture; median 22 to 26 selectable lines explored, about
9 percent of outcomes. Widely offered but unindexed: Odd/Even,
GG/NG 2+, exact goals, correct score, half markets and more. Most
are sums over the existing Dixon-Coles scoreline grid; no new data
or probability model is needed. Anytime goalscorer, cards, fouls
and offsides need new models and stay out of scope.

This module is the shadow stage the issue acceptance requires:
per-fixture offered-vs-explored parity with unindexed markets named,
and shadow prices for grid-derived markets. Nothing here is
selectable. Promotion per market needs grading keys proven on
settled fixtures and booking bind proven per exact name, specifier
and outcome triple, then a family register entry. GG-No is banned
like Under and is never priced as a candidate; GG-Yes competes.
Corners stay ON in the live pool; this shadow does not touch it.
"""

PROMOTION_GATE = ("grading keys proven on settled fixtures and "
                  "booking bind proven per exact triple, per market, "
                  "before selectable")


def pool_parity(offered_markets, explored_legs):
    """Offered vs explored counts and unindexed offered market names.

    offered_markets: payload entries {name, specifier, outcomes}.
    explored_legs: priced legs {market, outcome}. A market name with
    no explored leg is unindexed for this fixture."""
    offered_outcomes = 0
    offered_names = []
    for entry in offered_markets or []:
        if not isinstance(entry, dict):
            continue
        outcomes = entry.get("outcomes") or {}
        offered_outcomes += len(outcomes)
        name = entry.get("name")
        if name and name not in offered_names:
            offered_names.append(name)
    explored = [leg for leg in explored_legs or []
                if isinstance(leg, dict)]
    explored_names = {leg.get("market") for leg in explored}
    return {
        "offered_entries": len(offered_markets or []),
        "offered_outcomes": offered_outcomes,
        "explored_outcomes": len(explored),
        "explored_pct": round(
            100.0 * len(explored) / offered_outcomes, 1)
        if offered_outcomes else None,
        "unindexed_markets": [n for n in offered_names
                              if n not in explored_names],
        "stage": "shadow",
        "selectable": False,
    }


def shadow_price_grid(grid):
    """Shadow probabilities from a scoreline grid grid[h][a].

    Prices Odd/Even, exact total goals and GG-Yes (both score).
    GG-No is banned and deliberately absent. Raises ValueError when
    the grid does not sum to 1, so a broken grid never prices."""
    total = sum(sum(row) for row in grid or [])
    if not grid or abs(total - 1.0) > 1e-6:
        raise ValueError("scoreline grid must sum to 1, got %r" % total)
    odd = even = gg_yes = 0.0
    exact = {}
    for h, row in enumerate(grid):
        for a, p in enumerate(row):
            if (h + a) % 2:
                odd += p
            else:
                even += p
            exact[h + a] = exact.get(h + a, 0.0) + p
            if h > 0 and a > 0:
                gg_yes += p
    return {
        "stage": "shadow",
        "selectable": False,
        "promotion_gate": PROMOTION_GATE,
        "odd_even": {"Odd": round(odd, 6), "Even": round(even, 6)},
        "exact_total_goals": {k: round(v, 6)
                              for k, v in sorted(exact.items())},
        "gg_yes": round(gg_yes, 6),
    }
