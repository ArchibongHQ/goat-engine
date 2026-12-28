"""Claimed window aggregator, calibration slice 2.

Reads slice 1 claimed_numerator counts only, one block per
scored day, and sums numerator, decisive denominator, missing
and invalid across a named window. The present share always
sits beside both counts. The fit is refused by name below the
90 percent claimed present bar, on a legacy uncomputed day
that is not named excluded with its reason, and on an empty
window. Legacy rows carry no numerator and are never
backfilled here. No fit maths in this module; confidence stays
interim judgement until the fit slice proves on held-out days.
"""

CLAIMED_PRESENT_BAR = 0.90

_COUNT_FIELDS = ("present", "missing", "invalid",
                 "decisive_denominator")
_REASON_MAPS = ("missing_reasons", "invalid_reasons",
                "excluded_by_outcome")


def _numerator_block(day):
    """Slice 1 block for one tracker day, or None if legacy."""
    nested = day.get("claimed_confidence_vs_hit_rate")
    if isinstance(nested, dict) and isinstance(
            nested.get("claimed_numerator"), dict):
        return nested["claimed_numerator"]
    if isinstance(day.get("claimed_numerator"), dict):
        return day["claimed_numerator"]
    return None


def _valid_count(value):
    """True for a non-boolean integer count at or above zero."""
    return isinstance(value, int) and not isinstance(value, bool) \
        and value >= 0


def _checked_counts(date, block):
    """Validated slice 1 counts, or a named corrupt refusal."""
    counts = {}
    for field in _COUNT_FIELDS:
        value = block.get(field)
        if not _valid_count(value):
            raise ValueError(
                "claimed_window_counts_corrupt: %s %s" % (date, field))
        counts[field] = value
    if counts["present"] + counts["missing"] + counts["invalid"] \
            != counts["decisive_denominator"]:
        raise ValueError(
            "claimed_window_counts_corrupt: %s reconciliation" % date)
    if block.get("reconciled") is False:
        raise ValueError(
            "claimed_window_counts_corrupt: %s reconciled false" % date)
    for name in _REASON_MAPS:
        table = block.get(name) or {}
        if not isinstance(table, dict) or any(
                not _valid_count(v) for v in table.values()):
            raise ValueError(
                "claimed_window_counts_corrupt: %s %s" % (date, name))
    return counts


def aggregate_claimed_window(days, excluded=None,
                             bar=CLAIMED_PRESENT_BAR):
    """Window totals over slice 1 counts, or a named refusal.

    days are tracker day records in window order. excluded maps
    a date in the window to the reason that day is left out;
    a legacy day with no numerator block must be named there
    or the window refuses. A day marked calibration_eligible
    false is excluded by name and never counted. Returns the
    present numerator, decisive denominator, missing, invalid
    and present share beside both counts, per day rows, merged
    reason maps, and included and excluded dates. Raises
    ValueError naming the refusal on an empty window, a
    duplicate date, a bad exclusion, corrupt counts, a legacy
    uncomputed day, a zero denominator, or a share below bar.
    """
    if isinstance(bar, bool) or not isinstance(bar, (int, float)) \
            or not 0 < bar <= 1:
        raise ValueError("claimed_window_bar_invalid: %r" % (bar,))
    days = list(days or [])
    if not days:
        raise ValueError("claimed_window_empty")
    excluded = dict(excluded or {})
    dates = [day.get("date") if isinstance(day, dict) else None
             for day in days]
    if any(not isinstance(date, str) or not date for date in dates):
        raise ValueError("claimed_window_day_without_date")
    if len(set(dates)) != len(dates):
        raise ValueError("claimed_window_duplicate_date")
    for date, reason in excluded.items():
        if date not in dates:
            raise ValueError(
                "claimed_window_excluded_date_not_in_window: %s" % date)
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(
                "claimed_window_excluded_reason_blank: %s" % date)

    totals = {field: 0 for field in _COUNT_FIELDS}
    merged = {name: {} for name in _REASON_MAPS}
    per_day = []
    included = []
    excluded_rows = []
    legacy = []
    for day in days:
        date = day["date"]
        if date in excluded:
            excluded_rows.append(
                {"date": date, "reason": excluded[date]})
            continue
        if day.get("calibration_eligible") is False:
            excluded_rows.append(
                {"date": date, "reason": "calibration_ineligible"})
            continue
        block = _numerator_block(day)
        if block is None:
            legacy.append(date)
            continue
        counts = _checked_counts(date, block)
        for field in _COUNT_FIELDS:
            totals[field] += counts[field]
        for name in _REASON_MAPS:
            for key, value in (block.get(name) or {}).items():
                merged[name][key] = merged[name].get(key, 0) + value
        denominator = counts["decisive_denominator"]
        per_day.append({
            "date": date,
            "present": counts["present"],
            "decisive_denominator": denominator,
            "missing": counts["missing"],
            "invalid": counts["invalid"],
            "present_share": (counts["present"] / denominator
                              if denominator else None),
            "eligibility": ("eligible"
                            if day.get("calibration_eligible") is True
                            else "unstated"),
        })
        included.append(date)
    if legacy:
        raise ValueError(
            "claimed_window_legacy_uncomputed: %s"
            % ", ".join(legacy))
    if not included:
        raise ValueError("claimed_window_empty: no day counted")
    denominator = totals["decisive_denominator"]
    if denominator == 0:
        raise ValueError(
            "claimed_window_zero_denominator: present 0 of "
            "denominator 0, share null, never passed")
    share = totals["present"] / denominator
    if share < bar:
        raise ValueError(
            "claimed_window_below_bar: present %d of denominator %d, "
            "missing %d, invalid %d, share %.4f below bar %.2f"
            % (totals["present"], denominator, totals["missing"],
               totals["invalid"], share, bar))
    return {
        "bar": bar,
        "present": totals["present"],
        "decisive_denominator": denominator,
        "missing": totals["missing"],
        "invalid": totals["invalid"],
        "present_share": share,
        "meets_bar": True,
        "days_included": included,
        "days_excluded": excluded_rows,
        "per_day": per_day,
        "missing_reasons": merged["missing_reasons"],
        "invalid_reasons": merged["invalid_reasons"],
        "excluded_by_outcome": merged["excluded_by_outcome"],
    }
