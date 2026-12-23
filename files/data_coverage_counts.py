"""PROD-006: lawful expected goals and weather coverage counts.

Only measured expected goals from a trusted source count as
measured. Proxy and mirrored values are counted apart and never
presented as measured. Weather counts as lawful only when it is
present and either it came from MET Norway with terms accepted and
attribution recorded, or the caller marks the source licence
cleared with attribution recorded. Missing data is labelled
"Not publicly available"; an empty fixture list gives no percentage
claim at all, never zero percent dressed as a measurement.
"""

UNAVAILABLE_LABEL = "Not publicly available"

# Sources whose expected goals values are measured, not modelled by
# us. A "real" kind from any other source is not trusted.
TRUSTED_XG_SOURCES = frozenset({
    "fotmob", "footystats", "football-data", "football_data",
    "understat", "fbref",
})
MET_NORWAY_SOURCES = frozenset({"met-norway", "met_norway", "met-no"})


def _pct(part, whole):
    if not whole:
        return None
    return round(100.0 * part / whole, 1)


def _xg_bucket(fixture):
    kind = str(fixture.get("xg_kind") or "").strip().lower()
    source = str(fixture.get("xg_source") or "").strip().lower()
    if kind in ("real", "measured") and source in TRUSTED_XG_SOURCES:
        return "measured"
    # Alias spellings match xg_provenance, the single home of the
    # kind names: shots-proxy is a shots estimate, copied is a
    # mirrored value. Neither ever counts as measured.
    if kind in ("proxy", "proxy_shots", "shots-proxy"):
        return "proxy"
    if kind in ("mirrored", "copied"):
        return "mirrored"
    return "unavailable"


def _weather_bucket(fixture):
    weather = fixture.get("weather")
    if not isinstance(weather, dict) or not weather:
        return "unavailable"
    source = str(fixture.get("weather_source") or "").strip().lower()
    attribution = str(fixture.get("weather_attribution") or "").strip()
    met_lawful = (
        source in MET_NORWAY_SOURCES
        and fixture.get("weather_terms_accepted") is True
        and bool(attribution))
    cleared_lawful = (
        fixture.get("weather_licence_cleared") is True
        and bool(attribution))
    return "lawful" if (met_lawful or cleared_lawful) else "present_not_lawful"


def coverage_counts(fixtures):
    """Count expected goals and weather coverage over fixtures."""
    rows = [f for f in (fixtures or []) if isinstance(f, dict)]
    total = len(rows)
    xg = {"measured": 0, "proxy": 0, "mirrored": 0, "unavailable": 0}
    weather = {"lawful": 0, "present_not_lawful": 0, "unavailable": 0}
    for fixture in rows:
        xg[_xg_bucket(fixture)] += 1
        weather[_weather_bucket(fixture)] += 1
    xg["measured_pct"] = _pct(xg["measured"], total)
    xg["unavailable_label"] = UNAVAILABLE_LABEL
    weather["measured_pct"] = _pct(weather["lawful"], total)
    weather["unavailable_label"] = UNAVAILABLE_LABEL
    return {"fixtures": total, "xg": xg, "weather": weather}
