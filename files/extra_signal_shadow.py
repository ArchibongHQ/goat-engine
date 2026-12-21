"""Extra high signal fields, shadow only (21 Dec 2026).

Six enrichment fields are read here into a record only shadow
picture: possession percentage, passing accuracy percentage,
field tilt percentage, first half corners, clean sheet percentage
and failed to score percentage over the last ten matches. Each
field has a pre-registered promotion bar in promotion_bars.json.
Reading a field here is not promotion and moves no price, rank or
pick. A field may be used for pricing only after its bar clears
promotion_bars.evaluate and the owner approves. Until then every
record this module returns says shadow only and pricing use false,
and a missing or not publicly available value stays missing.
"""

# Field name, the enrichment family that carries it, and the
# promotion bar identifier registered for it. The bar identifier
# is the registry name of the dated bar that must clear before
# any pricing use, with owner approval beside it.
EXTRA_SIGNAL_FIELDS = (
    ("possession_pct", "tactical", "extra-possession-pct"),
    ("passing_accuracy_pct", "tactical", "extra-passing-accuracy-pct"),
    ("field_tilt_pct", "attacking", "extra-field-tilt-pct"),
    ("first_half_corners", "attacking", "extra-first-half-corners"),
    ("clean_sheet_pct", "match_performance", "extra-clean-sheet-pct"),
    ("failed_to_score_pct_last10", "match_performance",
     "extra-failed-to-score-pct-last10"),
)


def _side_value(family, side, field):
    block = (family or {}).get(side) if isinstance(family, dict) \
        else None
    cell = block.get(field) if isinstance(block, dict) else None
    if isinstance(cell, dict):
        value = cell.get("value")
        return value if isinstance(value, (int, float)) \
            and not isinstance(value, bool) else None
    return cell if isinstance(cell, (int, float)) \
        and not isinstance(cell, bool) else None


def shadow_record(enrichment):
    """Shadow picture of the six fields for one fixture record.

    The enrichment argument is the families mapping of one
    enrichment record. Values are copied as held, never derived
    or filled. The result is display and measurement only.
    """
    fam = enrichment if isinstance(enrichment, dict) else {}
    fields = {}
    for field, family_name, bar_id in EXTRA_SIGNAL_FIELDS:
        family = fam.get(family_name)
        fields[field] = {
            "home": _side_value(family, "home", field),
            "away": _side_value(family, "away", field),
            "bar_id": bar_id,
            "shadow_only": True,
            "pricing_use": False,
            "promoted": False,
        }
    return {
        "fields": fields,
        "shadow_only": True,
        "pricing_use": False,
        "promotion_rule": (
            "No pricing use before the registered bar for the "
            "field clears and the owner approves."),
    }
