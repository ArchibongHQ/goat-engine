"""Specials remainder census for offered named-event markets.

Purpose: every offered specials or player-combo name ends in one
named state, so the bare register reason for specials can never
reach a board again. A name is owned by a named earlier slice,
named unpriced with the specific missing basis and settlement
evidence owed, banned by direction, or put to Peter when paid
data is the blocker. Nothing here prices, selects or books. A
census row is evidence of consideration, never a probability.
"""

# Owner slice identifiers match the all-markets family order in
# lane 4386. They name where pricing work lives, not a promise
# that the slice has landed.
OWNER_TIMING = "timing_9"
OWNER_WINNING_METHOD = "winning_method_11a"
OWNER_PLAYER_PROPS = "player_props_12"
OWNER_SMART_COMBO = "smart_combo_13b"
OWNER_CARDS = "cards_bookings_6"
OWNER_REMAINDER = "specials_remainder_13e"


def _text(row, key):
    """Return one row field as stripped text, empty when absent."""
    if not isinstance(row, dict):
        return ""
    return str(row.get(key) or "").strip()


def _effective_name(row):
    """Return the offered identity name, desc only when name blank.

    Blank-name rows put the exact market name in desc. Using desc
    only as the fallback keeps distinct markets from collapsing
    into one duplicate identity.
    """
    return _text(row, "name") or _text(row, "desc")


def _banned_direction(name, outcome):
    """Return the banned-direction reason, or empty when lawful.

    Under, GG-No and Both Halves Under 1.5 Yes never select.
    The check reads the whole spelling, because a lawful part
    must not launder a banned part inside a combo outcome.
    """
    text = (name + " " + outcome).lower()
    if "both halves under 1.5" in text and outcome.lower() == "yes":
        return ("banned direction: Both Halves Under 1.5 Yes is "
                "never selected, census only")
    if outcome.lower() in ("under", "gg-no", "ng", "no goal"):
        return ("banned direction: Under or GG-No outcome is "
                "never selected, census only")
    if " gg-no" in text or text.endswith(" ng"):
        return ("banned direction: GG-No part is never selected, "
                "census only")
    return ""


def _classify(row, name, outcome):
    """Return (state, owner_slice, reason) for one offered row.

    Order matters. Owned slices are checked before the remainder
    so timing, winning method and player work is never double
    counted as unowned specials. Unknown spellings stay named
    unpriced with the evidence owed, never guessed.
    """
    lname = name.lower()
    loutcome = outcome.lower()
    text = lname + " " + loutcome

    if isinstance(row, dict) and row.get("requires_paid_data"):
        return ("peter_decision", OWNER_REMAINDER,
                "paid data source is the named blocker for this "
                "special; Peter decision form owed before any "
                "purchase, signup or pricing claim")

    if "winning method" in lname or "overtime" in text \
            or "shootout" in text or "on penalties" in text \
            or "p. s." in lname:
        return ("owned_elsewhere", OWNER_WINNING_METHOD,
                "overtime and shootout outcome pricing is owned "
                "by winning method slice 11a; regular-time, "
                "overtime and penalty mass cannot come from the "
                "full-time score grid alone")

    if "penalty" in lname and "goal" in lname:
        return ("owned_elsewhere", OWNER_TIMING,
                "penalty goal timing and count pricing is owned "
                "by timing slice 9; conversion basis and goal "
                "timing semantics are owed there, not invented "
                "in the specials census")

    if "pre-canned" in lname or "precanned" in lname:
        if _text(row, "player_name"):
            return ("owned_elsewhere", OWNER_PLAYER_PROPS,
                    "pre-canned combo names a player, so player "
                    "props slice 12 owns the player basis; no "
                    "invented player share is used here")
        return ("owned_elsewhere", OWNER_SMART_COMBO,
                "pre-canned combo names no player, so Smart "
                "Combo sub-slice 13b owns the joint predicate; "
                "filing it as a player prop would lie in the "
                "census counts")

    if _text(row, "player_name") or "goalscorer" in lname \
            or lname.startswith("player"):
        return ("owned_elsewhere", OWNER_PLAYER_PROPS,
                "named-player special is owned by player props "
                "slice 12; minutes, role and rate basis are "
                "owed there before any price exists")

    if "penalty awarded" in lname or "penalty awarded" in text:
        return ("named_unpriced", OWNER_REMAINDER,
                "penalty award event model is missing: award "
                "rate basis, VAR overturn settlement semantics "
                "and shootout exclusion must be read from the "
                "offered description per spelling")

    if "penalty missed" in text or "penalty shots missed" in lname \
            or "match penalty scored" in lname \
            or "penalty scored" in lname:
        return ("named_unpriced", OWNER_REMAINDER,
                "penalty conversion event model is missing: "
                "taker identity, conversion rate basis and "
                "retake settlement semantics are owed before "
                "this special can price")

    if "own goal" in text:
        return ("named_unpriced", OWNER_REMAINDER,
                "own goal event model is missing: own-goal rate "
                "basis and scorer attribution settlement "
                "semantics are owed per offered spelling")

    if "woodwork" in text or "post" in lname \
            or "crossbar" in text:
        return ("named_unpriced", OWNER_REMAINDER,
                "woodwork event model is missing: post and "
                "crossbar rate basis and whether a goal from "
                "the rebound settles are owed per spelling")

    if "red card" in text or "sending off" in text:
        return ("owned_elsewhere", OWNER_CARDS,
                "red card and sending-off pricing is owned by "
                "cards and bookings slice 6; referee identity "
                "and card average stay separate there")

    if "both halves under 1.5" in text:
        return ("owned_elsewhere", "halves",
                "Both Halves Under 1.5 No is the allowed "
                "direction and the label prints 1.5; halves "
                "pricing owns the probability, not specials")

    return ("named_unpriced", OWNER_REMAINDER,
            "specials spelling semantics are not proven: the "
            "offered description, settlement rule and event "
            "rate basis for this exact name are owed before "
            "any model is claimed")


def specials_remainder_census(rows):
    """Build the census over offered specials rows.

    Inputs: an iterable of offered row dicts carrying name, desc,
    specifier, outcome and optional fixture_id, player_name and
    requires_paid_data. Outputs: offered and considered counts,
    one row per offered row with exact triple, state, owner
    slice, specific reason and selectable always false, counts
    by state and owner, refusals, and a complete flag. Failure
    behaviour: incomplete identity rows are kept and named in
    refusals, never dropped, and complete reads false.
    """
    offered_rows = list(rows or [])
    entries = []
    refusals = []
    counts_by_state = {}
    counts_by_owner = {}

    for row in offered_rows:
        name = _effective_name(row)
        specifier = _text(row, "specifier")
        outcome = _text(row, "outcome")
        label = name + (" " + outcome if outcome else "")
        if "both halves under 1.5" in label.lower() \
                and "1.5" not in label:
            label = label + " 1.5"

        if not name or not outcome:
            state = "named_unpriced"
            owner = OWNER_REMAINDER
            reason = ("identity incomplete: exact market name "
                      "and outcome are owed before this offered "
                      "row can be classified or booked")
            refusals.append(
                "identity_incomplete: name=%r outcome=%r"
                % (name, outcome))
        else:
            banned = _banned_direction(name, outcome)
            if banned:
                state = "banned_direction"
                owner = OWNER_REMAINDER
                reason = banned
            else:
                state, owner, reason = _classify(row, name, outcome)

        entry = {
            "market_name": name,
            "specifier": specifier,
            "outcome": outcome,
            "fixture_id": _text(row, "fixture_id"),
            "label": label,
            "state": state,
            "owner_slice": owner,
            "reason": reason,
            "selectable": False,
        }
        entries.append(entry)
        counts_by_state[state] = counts_by_state.get(state, 0) + 1
        counts_by_owner[owner] = counts_by_owner.get(owner, 0) + 1

    return {
        "offered": len(offered_rows),
        "considered": len(entries),
        "rows": entries,
        "counts_by_state": counts_by_state,
        "counts_by_owner": counts_by_owner,
        "refusals": refusals,
        "complete": not refusals
        and len(entries) == len(offered_rows),
    }
