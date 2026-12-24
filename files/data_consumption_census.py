#!/usr/bin/env python3
"""Field-level data consumption census (data-parity fix, 24 Dec 2026).

Oracle prints the consumed value beside each selection, so a dead
field is visible on the board face. GOAT printed attached-block
counts, so expected goals zero of 56, attack rating constant 1.0,
corner markets one of 56 and weather values 17 of 56 hid behind
green attachment counts. This census measures, per field a rule
actually consumes: present count, constant count (present values all
identical), absent count and source. Attachment alone never counts
as present: a weather block with null values is absent, an
expected-goals kind of none is absent, a league-prior combined value
is constant, not consumed team data.

Pure functions over verdict rows (and optionally events for corner
market presence). No fetching, no invented values.
"""

__all__ = ["consumption_census", "census_line", "census_alarms"]


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _field(rows, getter, source_getter=None):
    vals, sources = [], {}
    for r in rows:
        v = getter(r)
        if v is not None:
            vals.append(v)
            if source_getter:
                s = source_getter(r) or "not recorded"
                sources[s] = sources.get(s, 0) + 1
    present = len(vals)
    constant = present if present > 1 and len(set(vals)) == 1 else 0
    return {"present": present, "constant": constant,
            "absent": len(rows) - present, "of": len(rows),
            "sources": dict(sorted(sources.items()))}


def _xg_split(v):
    s = v.get("expected_goals_split") or {}
    if s.get("kind") and s.get("kind") != "none" and s.get("total") is not None:
        return round(float(s["total"]), 2)
    # Legacy verdicts: kind none means absent even if a prior printed.
    kind = v.get("xg_kind") or v.get("expected_goals_kind")
    if kind and kind != "none":
        return _num(v.get("xg_total") or v.get("combined_xg"))
    return None


def _weather_values(v):
    w = v.get("weather") or {}
    vals = [w.get("precipitation_mm"), w.get("wind_speed_kmh"),
            w.get("temperature_c")]
    if all(x is None for x in vals):
        return None
    return tuple(vals)


def _referee(v):
    r = v.get("referee")
    if isinstance(r, dict):
        return r.get("name") or r.get("cards_per_match")
    return r


def _corners_value(v):
    if v.get("corners_mu_source") not in (
            "corners_lastxextended", "season_average",
            "corners_gapfill", "corners_gapfill_thin",
            "corners_gapfill_partial", "corners_gapfill_partial_thin",
            "mixed_corners", "mixed_corners_partial",
            "mixed_corners_thin", "mixed_corners_partial_thin",
            "last5_for_only_unverified", "last5_shrunk_thin",
            "gapfill", "backfill"):
        return None
    sample = v.get("corners_sample")
    if isinstance(sample, dict):
        values = [_num(sample.get(side)) for side in ("home", "away")]
        if not any(value is not None and value >= 1 for value in values):
            return None
    return _num(v.get("mu_corners")
                if v.get("mu_corners") is not None
                else v.get("corners_mu"))


def consumption_census(verdicts, events=None):
    """Census dict field -> {present, constant, absent, of, sources}.

    verdicts: list of verdict dicts. events: optional event rows for
    corner-market presence (market names containing corner); without
    events the corner_market field reads verdict corner flags only.
    """
    rows = [v for v in (verdicts or []) if isinstance(v, dict)]
    census = {
        "expected_goals_split": _field(
            rows, _xg_split,
            lambda v: (v.get("expected_goals_split") or {}).get("source")
            or v.get("xg_source")),
        "attack_goals": _field(
            rows, lambda v: _num(v.get("attack_home"))
            if v.get("attack_home_source") not in (None, "league_mean")
            else None,
            lambda v: v.get("attack_home_source")),
        "defence_goals": _field(
            rows, lambda v: _num(v.get("defence_home"))
            if v.get("defence_home_source") not in (None, "league_mean")
            else None,
            lambda v: v.get("defence_home_source")),
        "weather_values": _field(
            rows, _weather_values,
            lambda v: (v.get("weather") or {}).get("source")),
        "referee": _field(
            rows, _referee,
            lambda v: (v.get("referee") or {}).get("source")
            if isinstance(v.get("referee"), dict) else None),
        "injuries": _field(
            rows,
            lambda v: tuple(sorted(
                (side, (v.get("injuries") or {}).get(side, {}).get(
                    "status"))
                for side in ("home", "away")
                if isinstance((v.get("injuries") or {}).get(side), dict)
                and (v.get("injuries") or {}).get(side, {}).get(
                    "status") in ("listed", "found", "none_reported")))
            or None,
            lambda v: "backfill"
            if "injuries" in (v.get("backfill_fields") or [])
            or (v.get("injuries") or {}).get("source") == "backfill"
            else None),
        "corners_statistics": _field(
            rows, _corners_value,
            lambda v: v.get("corners_mu_source")),
        "elo_both_sides": _field(
            rows, lambda v: (round(float(v["elo_home"]), 1),
                             round(float(v["elo_away"]), 1))
            if _num(v.get("elo_home")) is not None
            and _num(v.get("elo_away")) is not None else None),
    }
    if events is not None:
        ev_rows = [e for e in events if isinstance(e, dict)]

        def corner_market(e):
            markets = ((e.get("odds") or {}).get("markets")) or []
            return True if any(
                "corner" in (m.get("name") or "").lower()
                or (m.get("group") or "") == "Corners"
                for m in markets) else None

        census["corner_market"] = _field(ev_rows, corner_market)
    return census


def census_alarms(census):
    """Named alarms: defining field absent slate-wide, or every
    present value constant (league prior wearing team-data clothes)."""
    alarms = []
    for name, f in sorted((census or {}).items()):
        if f["of"] and f["present"] == 0:
            alarms.append(
                "%s absent on all %d fixtures" % (name, f["of"]))
        elif f["constant"] and f["constant"] == f["present"]:
            alarms.append(
                "%s constant on all %d present fixtures "
                "(no per-fixture signal consumed)"
                % (name, f["present"]))
    return alarms


def census_line(verdicts, events=None):
    """One plain board-face line plus alarm sentences. Counts are
    consumed values, never attached blocks."""
    census = consumption_census(verdicts, events)
    parts = []
    for name, f in census.items():
        part = "%s present %d of %d" % (name, f["present"], f["of"])
        if f["constant"]:
            part += ", constant %d" % f["constant"]
        if f["sources"]:
            part += " (%s)" % ", ".join(
                "%s %d" % kv for kv in f["sources"].items())
        parts.append(part)
    line = ("Data consumption census (consumed values, not attached "
            "blocks): " + "; ".join(parts) + ".")
    alarms = census_alarms(census)
    if alarms:
        line += " Alarm: " + "; ".join(alarms) + "."
    return line
