#!/usr/bin/env python3
"""Shared SportyBet market flattening (F-353 audit fixes 1-2).

One flattener for acquire Stage 1, inventory widening, repair_s4 and
prep snapshot, so the stored market shape cannot drift between them.

Fix 1 (specifier): the book's market ``specifier`` (line identity,
e.g. ``total=2.5``) is stored on every flattened market. Dropping it
collapsed distinct lines in the inventory-widening merge (357 markets
destroyed on 13 Dec 2026) and forced booking/closing to live-refetch
to recover line identity.

Fix 2 (inactive outcomes): outcomes the book marks inactive
(``isActive`` 0/False/"0") are NOT stored in ``outcomes`` /
``outcomes_probability`` as if live. Their descs are recorded in
``outcomes_inactive`` so the inventory stays honest and auditable.
Booking/closing live-refetch raw payloads and check activity there;
nothing downstream can price an inactive outcome from stored data.
Absent ``isActive`` stays live (older payloads carry no flag).
"""

__all__ = ["flatten_markets", "outcome_is_active", "market_key"]


def outcome_is_active(o):
    """True unless the book explicitly marks the outcome inactive."""
    if not isinstance(o, dict):
        return False
    v = o.get("isActive", 1)
    return v not in (0, False, "0", "false", "False")


def market_key(m):
    """Identity of a stored market row: id + name + desc + specifier.

    Legacy rows stored before F-353 have no specifier key; they key
    with specifier None and an outcomes-desc fingerprint so distinct
    legacy lines never collapse into one another, and a fetched
    specifier row never destroys a legacy row.
    """
    if not isinstance(m, dict):
        return (None, None, None, None)
    spec = m.get("specifier")
    if spec is None and "specifier" not in m:
        outs = m.get("outcomes") or {}
        spec = ("legacy", tuple(sorted(outs.keys())))
    return (m.get("id"), m.get("name"), m.get("desc"), spec)


def flatten_markets(mkts):
    """Flatten raw book markets to the stored shape.

    outcomes: {desc: odds} for ACTIVE outcomes only.
    outcomes_probability: {desc: book probability} when present.
    outcomes_inactive: [desc] the book marked inactive (not priced).
    specifier: line identity string ("" when the book sends none).
    favourite / earlyPayoutMarkets carried when present (F-353 fix 4
    fold-in: main-line and early-payout identity must not be dropped).
    """
    flat = []
    for m in mkts or []:
        if not isinstance(m, dict):
            continue
        outs, probs, inactive = {}, {}, []
        suspended = m.get("status") not in (0, "0", None) or bool(m.get("banned"))
        for o in m.get("outcomes") or []:
            if not isinstance(o, dict):
                continue
            desc = o.get("desc", "")
            if suspended or not outcome_is_active(o):
                inactive.append(desc)
                continue
            try:
                outs[desc] = float(o.get("odds"))
            except (TypeError, ValueError):
                outs[desc] = None
            try:
                probs[desc] = float(o.get("probability"))
            except (TypeError, ValueError):
                pass
        row = {"id": m.get("id"), "name": m.get("name"),
               "desc": m.get("desc"), "group": m.get("group"),
               "status": m.get("status"),
               "specifier": m.get("specifier") or "",
               "outcomes": outs,
               "outcomes_probability": probs,
               "outcomes_inactive": inactive,
               "lastOddsChangeTime": m.get("lastOddsChangeTime")}
        if m.get("favourite") is not None:
            row["favourite"] = m.get("favourite")
        if m.get("earlyPayoutMarkets"):
            row["earlyPayoutMarkets"] = m.get("earlyPayoutMarkets")
        flat.append(row)
    return flat
