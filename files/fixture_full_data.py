#!/usr/bin/env python3
"""Exhaustive plain-English renderer for one GOAT fixture event.

Every non-empty leaf of the event dict is printed exactly once:
top-level fields, every enriched key, every gismo block still attached.
Percent-like keys are formatted; everything else raw-escaped.
No truncation, no size cap. Hierarchy is rendered once per
container as a nested tree. Repeating the full ancestor path on
every leaf expanded the 23 Dec 2026 file to 354 MB and made the
dashboard route unusable, so that shape must never return."""
import html

try:
    from sportybet_stats_shadow import derive_shadow_record
except Exception:  # staged run folders may predate the module
    derive_shadow_record = None

try:
    from extra_signal_shadow import shadow_record as _extra_shadow
except Exception:  # staged run folders may predate the module
    _extra_shadow = None

PCT_SUFFIXES = ("_pct", "_share", "_rate")
LABELS = {
    "eventId": "Event ID", "kickoff_wat": "Kickoff (WAT)", "league": "League",
    "odds": "Bookmaker odds (all markets)", "statscoverage": "Coverage record",
    "stats": "Collected statistics", "form": "Recent form (last 5)",
    "form_rating": "Form rating %", "league_position": "League position",
    "form_last5": "Last 5 match results", "h2h": "Head-to-head record",
    "next5": "Next 5 fixtures", "team_info": "Club profile",
    "avg_squad": "Squad averages", "formation": "Formation",
    "manager": "Manager", "stadium": "Stadium", "weather": "Weather",
    "referee": "Referee", "travel_distance": "Travel distance (km)",
    "altitude_m": "Altitude (m)", "rest_days": "Days since last match",
    "xg": "Expected goals (xG)", "psxg": "Post-shot xG (PSxG)",
    "npxg": "Non-penalty xG (nPxG)", "over15_pct": "Over 1.5 goals %",
    "over25_pct": "Over 2.5 goals %", "btts_pct": "Both teams to score %",
    "clean_sheet_pct": "Clean sheet %", "failed_to_score_pct_last10": "Failed to score % (last 10)",
    "yellow_cards": "Yellow cards", "red_cards": "Red cards",
    "corners": "Corners", "conversion_pct": "Average conversion rate %",
    "ht_win_pct": "Half-time win %", "position_history": "League position history",
    "commentary": "Commentary", "league_context": "League context",
    "match_stats": "Match statistics", "goal_minutes": "Goal minutes",
    "lineups": "Lineups", "transfers": "Transfers",
    "confirmed_lineup": "Confirmed lineup",
    "possession_pct": "Possession %",
    "passing_accuracy_pct": "Passing accuracy %",
    "field_tilt_pct": "Field tilt %",
    "first_half_corners": "First half corners",
}


def esc(v):
    return html.escape(str(v if v is not None else ""))


def _empty(v):
    return v is None or v == "" or v == [] or v == {}


def _leaf(key, value, esc_fn=esc):
    if isinstance(key, str) and key.endswith(PCT_SUFFIXES) and isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value:.1f}%"
    return esc_fn(str(value if value is not None else ""))


def _label(key):
    return LABELS.get(key, str(key).replace("_", " ").title())


def _count_leaves(value):
    if _empty(value):
        return 0
    if isinstance(value, dict):
        return sum(_count_leaves(v) for v in value.values())
    if isinstance(value, list):
        return sum(_count_leaves(v) for v in value)
    return 1


def _render_lines(label, value, lines, depth=0, raw_key=None):
    """Indented plain text tree. One line per leaf, container
    labels once. Per leaf HTML tags cost more bytes than the
    values on 23 Dec 2026, so full data is text, not divs."""
    if _empty(value):
        return
    pad = " " * min(depth, 8)
    if isinstance(value, dict):
        lines.append(f"{pad}{label} ({_count_leaves(value)} values)")
        for k, v in value.items():
            _render_lines(_label(k), v, lines, depth + 1, raw_key=k)
    elif isinstance(value, list):
        lines.append(f"{pad}{label} ({_count_leaves(value)} values)")
        for i, item in enumerate(value, 1):
            _render_lines("#%d" % i, item, lines, depth + 1,
                          raw_key=raw_key)
    else:
        lines.append((pad, label, _leaf(raw_key, value, lambda x: x)))


def _render_node(label, value, esc_fn=esc, raw_key=None):
    if _empty(value) or _count_leaves(value) == 0:
        return ""
    lines = []
    _render_lines(label, value, lines, raw_key=raw_key)
    text = "\n".join(
        line if isinstance(line, str)
        else f"{line[0]}{line[1]}: {line[2]}" for line in (lines[1:] if isinstance(value,(dict,list)) else lines))
    return (f'<details class="ff-block"><summary><b>{esc_fn(label)}</b>'
            f' ({_count_leaves(value)} values)</summary>'
            f'<pre class="ff-lines">{esc_fn(text)}</pre></details>')


def render_full_fixture_data(event, esc_fn=esc):
    """HTML string for the full-data section of one fixture."""
    if not isinstance(event, dict):
        return '<div class="full-fixture-data"></div>'
    parts = []
    packet = event.get("sportybet_stats_packet")
    if packet and derive_shadow_record is not None:
        parts.append(_render_node(
            "SportyBet derived stats measurement",
            derive_shadow_record(packet), esc_fn))
    enrichment = event.get("enrichment")
    if _extra_shadow is not None and isinstance(enrichment, dict):
        parts.append(_render_node(
            "Extra high signal fields, shadow only",
            _extra_shadow(enrichment), esc_fn))
    for key in sorted(event.keys()):
        if key in ("odds",):          # already rendered in section (d)
            continue
        parts.append(_render_node(_label(key), event[key], esc_fn,
                                  raw_key=key))
    return '<div class="full-fixture-data">' + "".join(parts) + "</div>"
