"""Unplaced count spellings census, slot 13f inside position 19.

Throw-in, goal kick, tackle, save, posts and crossbars, and
substitution markets were filed into the lumped
cards_shots_fouls_offsides family, record only, with no
per-spelling census. This module gives every offered leg
carrying one of those spellings one census row: its own
family name, the exact market name, specifier and outcome
triple, and the missing pricing basis named per family.

It prices nothing and invents no rate. A family becomes
selectable only when its own slot lands a measured basis,
or Peter decides a paid basis. Until then every row reads
priced false, selectable false, evidence not publicly
available. Under and GG-No rows are named banned direction
through the register judge and are never selectable.
"""

try:
    from market_register import is_under_direction
except ImportError:  # pragma: no cover - package import shape
    from files.market_register import is_under_direction

# Spelling to family and the basis that family still lacks.
# Order matters: posts and crossbars before save, so a
# crossbar spelling can never file as a goalkeeper save.
SPELLINGS = (
    ("posts and crossbars", "posts_crossbars",
     "no posts or crossbars count history joined per fixture"),
    ("crossbar", "posts_crossbars",
     "no posts or crossbars count history joined per fixture"),
    ("throw-in", "throw_ins",
     "no throw-in count history joined per fixture"),
    ("throw in", "throw_ins",
     "no throw-in count history joined per fixture"),
    ("goal kick", "goal_kicks",
     "no goal kick count history joined per fixture"),
    ("tackle", "tackles",
     "no tackle count history joined per fixture"),
    ("save", "saves",
     "no goalkeeper save count history joined per fixture"),
    ("substitution", "substitutions",
     "no substitution count history joined per fixture"),
)


def _family_for(market):
    """Return (family, missing_basis) or (None, None).

    Matching is on the lowercased market name only, the same
    surface the register classifier reads, so a spelling the
    register lumps is a spelling this census names.
    """
    name = (market or "").strip().lower()
    for spelling, family, basis in SPELLINGS:
        if spelling in name:
            return family, basis
    return None, None


def census_unplaced_counts(legs):
    """One census row per offered leg, offered equals considered.

    Each leg is a mapping with market, specifier and outcome
    keys. A leg missing any identity key is refused by name
    rather than dropped. No row is priced or selectable in
    this slice, whatever its odds.
    """
    rows = []
    for leg in legs or []:
        market = leg.get("market")
        specifier = leg.get("specifier")
        outcome = leg.get("outcome")
        family, basis = _family_for(market)
        row = {
            "market": market,
            "specifier": specifier,
            "outcome": outcome,
            "family": family,
            "priced": False,
            "selectable": False,
            "probability": None,
            "evidence": "not_publicly_available",
            "missing_basis": basis,
            "reason": "named_unpriced_missing_basis",
        }
        if market is None or specifier is None or outcome is None:
            row["reason"] = "incomplete_identity"
        elif family is None:
            row["reason"] = "not_an_unplaced_count_spelling"
        elif is_under_direction(market, outcome, family):
            row["reason"] = "banned_direction"
        rows.append(row)
    return rows
