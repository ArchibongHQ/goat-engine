#!/usr/bin/env python3
"""Lawful commercial weather route through MET Norway.

Verified 20 Dec 2026 against official MET Norway FAQ and Terms:
data may be used commercially under CC BY 4.0 with attribution.
The service terms are a binding agreement a human in authority
must read and accept; that acceptance cannot be delegated to an
AI. Therefore this module fetches nothing unless the caller
passes terms_accepted=True and a real contact identity.

Requests identify the app and contact in User-Agent, truncate
coordinates to four decimals, stay sequential for unique stadium
points, cache forecast payloads on disk, honour Expires, and send
If-Modified-Since after expiry. Weather is context only and never
changes a pick.
"""
import json
import math
import os
import re
import stat
import tempfile
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import weather_openmeteo as _shared

ATTRIBUTION = (
    "Weather data from MET Norway, CC BY 4.0 "
    "(https://creativecommons.org/licenses/by/4.0/); "
    "derived kickoff-hour values selected by this product")
GEONAMES_ATTRIBUTION = (
    "Geographic data from GeoNames (https://www.geonames.org/), "
    "CC BY 4.0")
TERMS_BLOCK = (
    "weather_unavailable: blocked_by_terms, MET Norway terms "
    "must be read and accepted by a human in authority and a "
    "real contact identity configured before any fetch")
CONTACT_BLOCK = (
    "weather_unavailable: blocked_by_terms, MET Norway requires "
    "a real contact email, contact website, or public issue "
    "tracker in the identifying User-Agent")
MAX_ATTEMPTS = 3


def _valid_contact(contact):
    contact = str(contact or "").strip()
    if not contact or any(ch.isspace() for ch in contact):
        return None
    if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", contact):
        return contact
    if contact.startswith("https://") and "." in contact:
        return contact
    if re.fullmatch(r"github\.com/[^/\s]+/[^/\s]+", contact):
        return contact
    return None


def user_agent(contact):
    contact = _valid_contact(contact)
    if not contact:
        raise ValueError("valid MET Norway contact identity required")
    return f"DefterWeather/1.0 {contact}"


def _truncate4(value):
    return math.trunc(float(value) * 10000) / 10000.0


def _point(lat, lon):
    return (_truncate4(lat), _truncate4(lon))


def _url(point):
    return (
        "https://api.met.no/weatherapi/locationforecast/2.0/compact"
        f"?lat={point[0]:.4f}&lon={point[1]:.4f}")


def _parse_time(raw):
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(str(raw))
        except (TypeError, ValueError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _header(headers, name):
    if not isinstance(headers, dict):
        return None
    for key, value in headers.items():
        if str(key).lower() == name.lower():
            return value
    return None


def _load_json(path):
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_json(path, doc):
    """Write cache JSON through an exclusive temp inode, then replace.

    A crash mid-write never leaves a half-written cache behind, and
    a fixed temp name could be planted as a hardlink or symlink and
    written through, so the temp file is created exclusively in the
    target folder, flushed and fsynced, given the existing file mode
    with special bits masked (0o644 for a new file or a symlink
    target), then moved over the target with os.replace. The byte
    format is unchanged. A failure removes only this temp and keeps
    the old target, under the existing contract: a falsy path
    returns at once and an OSError is swallowed.
    """
    if not path:
        return
    folder = os.path.dirname(os.path.abspath(path))
    try:
        mode = stat.S_IMODE(os.lstat(path).st_mode) & 0o777
        if os.path.islink(path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".weather-metnorway-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except OSError:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def _fetch(url, fetcher, headers, sleep, timeout):
    attempts = 0
    while attempts < MAX_ATTEMPTS:
        attempts += 1
        try:
            status, data, response_headers = fetcher(
                url, timeout=timeout, headers=headers)
        except TypeError:
            # Older injected fetchers accept only url and timeout.
            # They cannot identify the client, so production callers
            # must use the header-aware fetcher in acquire.
            return None, None, {}, attempts, (
                "weather fetcher does not support identifying headers")
        except Exception as exc:
            return None, None, {}, attempts, (
                f"{type(exc).__name__}: {exc}")
        if status in (429, 503) and attempts < MAX_ATTEMPTS:
            sleep(_shared._retry_after_s(response_headers, attempts))
            continue
        return status, data, response_headers or {}, attempts, None
    return None, None, {}, attempts, "retry attempts exhausted"


def _value_from_row(event, row, point, coords_source):
    series = (((row or {}).get("properties") or {})
              .get("timeseries") or [])
    kickoff = _shared._kickoff(event)
    if not series or kickoff is None:
        return None, (
            "weather_unavailable: MET Norway forecast hours or "
            "kickoff time missing")
    candidates = []
    for item in series:
        when = _parse_time((item or {}).get("time"))
        if when is not None:
            candidates.append((abs((when - kickoff).total_seconds()),
                               when, item))
    if not candidates:
        return None, "weather_unavailable: MET Norway times unparsable"
    _distance, when, item = min(candidates, key=lambda x: x[0])
    data = item.get("data") or {}
    instant = ((data.get("instant") or {}).get("details") or {})
    next_hour = ((data.get("next_1_hours") or {}).get("details") or {})
    next_six = ((data.get("next_6_hours") or {}).get("details") or {})
    coords = ((row or {}).get("geometry") or {}).get("coordinates") or []
    elevation = coords[2] if len(coords) > 2 else None
    try:
        wind_ms = instant.get("wind_speed")
        stadium = ((event.get("stats") or {}).get("stadium") or {})
        venue = ", ".join(str(x) for x in (
            stadium.get("name"), stadium.get("city"),
            stadium.get("country")) if x)
        value = {
            "venue": venue or None,
            "latitude": point[0],
            "longitude": point[1],
            "coords_source": coords_source,
            "kickoff_hour_utc": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "elevation_m": elevation,
            "temperature_c": instant.get("air_temperature"),
            # precipitation_mm is the hourly field every reader
            # thresholds on. A 6 hour total must never pose as it.
            "precipitation_mm": next_hour.get("precipitation_amount"),
            "precipitation_6h_mm": next_six.get("precipitation_amount"),
            "precipitation_period_hours": (
                1 if next_hour.get("precipitation_amount") is not None
                else 6 if next_six.get("precipitation_amount") is not None
                else None),
            "wind_speed_kmh": (
                round(float(wind_ms) * 3.6, 1)
                if wind_ms is not None else None),
            "humidity_pct": instant.get("relative_humidity"),
            "attribution": (ATTRIBUTION + "; " + GEONAMES_ATTRIBUTION
                            if coords_source == "geonames_city"
                            else ATTRIBUTION),
            "licence": "CC BY 4.0",
            "derived": True,
        }
    except (TypeError, ValueError) as exc:
        return None, f"weather_unavailable: MET Norway parse failed: {exc}"
    if value["temperature_c"] is None:
        return None, "weather_unavailable: MET Norway temperature missing"
    return value, None


_COUNTRY_ALIASES = {
    "england": "united kingdom", "scotland": "united kingdom",
    "wales": "united kingdom", "northern ireland": "united kingdom",
    "usa": "united states", "united states of america": "united states",
    "korea republic": "south korea", "republic of korea": "south korea",
    "iran": "iran", "russia": "russia", "vietnam": "vietnam",
    "czech republic": "czechia", "holland": "netherlands",
}


def _norm_place(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def _geonames_city(event, username, fetcher, headers, sleep, timeout):
    """City coordinates from GeoNames, or (None, reason).

    GeoNames terms, checked 20 Dec 2026: data and web services are
    CC BY, commercial usage is allowed with credit, free service is
    10,000 credits a day and 1,000 an hour per registered username.
    One search per unknown stadium, cached by the caller. The demo
    username is never used.
    """
    stadium = ((event.get("stats") or {}).get("stadium") or {})
    city, country = stadium.get("city"), stadium.get("country")
    if not city:
        return None, ("weather_unavailable: no stadium coordinates "
                      "or city held")
    query = f"{city}, {country}" if country else str(city)
    url = ("https://secure.geonames.org/searchJSON"
           f"?q={quote(query)}&featureClass=P&maxRows=10"
           f"&username={quote(str(username))}")
    status, data, _headers, _attempts, error = _fetch(
        url, fetcher, headers, sleep, timeout)
    rows = (data or {}).get("geonames") if isinstance(data, dict) else None
    if error or status != 200 or not rows:
        return None, ("weather_unavailable: GeoNames city lookup "
                      f"failed ({error or 'HTTP ' + str(status)})")
    wanted = _COUNTRY_ALIASES.get(_norm_place(country),
                                  _norm_place(country))
    for row in rows:
        if country and _norm_place(row.get("countryName")) != wanted:
            continue
        point = _shared._valid_point(row.get("lat"), row.get("lng"))
        if point:
            return _point(*point), None
    return None, ("weather_unavailable: GeoNames found no populated "
                  f"place matching {city}, {country}")


def attach_weather(events, fetcher=None, cache_path=None,
                   forecast_cache_path=None, contact=None,
                   terms_accepted=False, geonames_username=None,
                   sleep=time.sleep,
                   timeout=25, retrieved_at=None):
    """Attach MET Norway weather or explicit missing reasons."""
    events = [e for e in (events or []) if isinstance(e, dict)]
    stamp = retrieved_at or datetime.now(timezone.utc).isoformat(
        timespec="seconds").replace("+00:00", "Z")
    now = _parse_time(stamp) or datetime.now(timezone.utc)
    valid_contact = _valid_contact(contact)
    summary = {
        "fixtures": len(events), "with_weather": 0, "missing": 0,
        "weather_share": 0.0 if events else None,
        "batch_calls": 0, "forecast_calls": 0, "geocode_calls": 0,
        "cache_hits": 0, "forecast_cache_hits": 0, "points": 0,
        "provider": "met-norway",
        "status": "ok" if terms_accepted and valid_contact
        else "blocked_by_terms",
        "licence": "CC BY 4.0", "attribution": ATTRIBUTION,
        "terms_accepted": bool(terms_accepted),
        "geonames_configured": bool(geonames_username),
        "contact_configured": bool(valid_contact),
        "affects_selections": False,
    }
    if not terms_accepted or not valid_contact or fetcher is None:
        error = (TERMS_BLOCK if not terms_accepted else
                 CONTACT_BLOCK if not valid_contact else
                 "weather_unavailable: no weather fetcher configured")
        for event in events:
            event["weather"] = {
                "source": "met-norway", "retrieved_at": stamp,
                "value": None, "missing": True, "error": error,
                "status": summary["status"],
                "terms_accepted": bool(terms_accepted),
                "contact_configured": bool(valid_contact),
                "licence": "CC BY 4.0",
                "attribution": ATTRIBUTION}
        summary["missing"] = len(events)
        if events:
            summary["weather_unavailable"] = error
        return summary

    coords_cache = _load_json(cache_path)
    forecast_cache = _load_json(forecast_cache_path)
    resolved = {}
    for event in events:
        found = _shared.stadium_coords(event)
        key = _shared._stadium_key(event)
        if found:
            point = _point(found[0], found[1])
            resolved[id(event)] = (point, found[2])
            if key:
                coords_cache[key] = {
                    "latitude": point[0], "longitude": point[1],
                    "source": found[2]}
            continue
        cached = coords_cache.get(key) if key else None
        point = _shared._valid_point(
            (cached or {}).get("latitude"),
            (cached or {}).get("longitude"))
        if point:
            summary["cache_hits"] += 1
            resolved[id(event)] = (_point(*point), "stadium_cache")
        elif geonames_username:
            summary["geocode_calls"] += 1
            point, error = _geonames_city(
                event, geonames_username, fetcher,
                {"User-Agent": user_agent(valid_contact)},
                sleep, timeout)
            if point:
                resolved[id(event)] = (point, "geonames_city")
                if key:
                    coords_cache[key] = {
                        "latitude": point[0], "longitude": point[1],
                        "source": "geonames_city"}
            else:
                resolved[id(event)] = (None, error)
        else:
            resolved[id(event)] = (None, (
                "weather_unavailable: no stadium coordinates held "
                "or cached and no GeoNames username configured "
                "for the lawful city lookup"))
    _save_json(cache_path, coords_cache)

    points = sorted({point for point, _source in resolved.values()
                     if point is not None})
    summary["points"] = len(points)
    rows, errors = {}, {}
    base_headers = {
        "User-Agent": user_agent(valid_contact),
        "Accept-Encoding": "gzip, deflate",
    }
    for point in points:
        cache_key = f"{point[0]:.4f},{point[1]:.4f}"
        cached = forecast_cache.get(cache_key) or {}
        expires = _parse_time(cached.get("expires"))
        if cached.get("payload") and expires and expires > now:
            rows[point] = cached["payload"]
            summary["forecast_cache_hits"] += 1
            continue
        headers = dict(base_headers)
        if cached.get("last_modified"):
            headers["If-Modified-Since"] = cached["last_modified"]
        summary["forecast_calls"] += 1
        status, data, response_headers, _attempts, error = _fetch(
            _url(point), fetcher, headers, sleep, timeout)
        if status == 304 and cached.get("payload"):
            rows[point] = cached["payload"]
            summary["forecast_cache_hits"] += 1
            cached["expires"] = _header(response_headers, "Expires")
            cached["last_modified"] = (
                _header(response_headers, "Last-Modified")
                or cached.get("last_modified"))
            forecast_cache[cache_key] = cached
            continue
        if error or status != 200 or not isinstance(data, dict):
            errors[point] = (
                "weather_unavailable: MET Norway forecast fetch "
                f"failed ({error or 'HTTP ' + str(status)})")
            continue
        rows[point] = data
        forecast_cache[cache_key] = {
            "payload": data,
            "expires": _header(response_headers, "Expires"),
            "last_modified": _header(response_headers, "Last-Modified"),
            "retrieved_at": stamp,
            "attribution": ATTRIBUTION,
        }
    _save_json(forecast_cache_path, forecast_cache)

    for event in events:
        point, source = resolved[id(event)]
        if point is None:
            value, error = None, source
        elif point in errors:
            value, error = None, errors[point]
        else:
            value, error = _value_from_row(
                event, rows[point], point, source)
        event["weather"] = {
            "source": "met-norway", "retrieved_at": stamp,
            "value": value, "missing": value is None,
            "error": error,
            "status": "ok" if value is not None else "missing",
            # The fetch above only ran after the caller asserted
            # human terms acceptance and a valid contact. Stamp
            # that proof on every fixture so coverage readers do
            # not call lawful MET weather present-not-lawful.
            "terms_accepted": True,
            "contact_configured": True,
            "licence": "CC BY 4.0",
            "attribution": ATTRIBUTION}
        if value is not None:
            summary["with_weather"] += 1
    summary["missing"] = summary["fixtures"] - summary["with_weather"]
    if summary["fixtures"]:
        summary["weather_share"] = round(
            summary["with_weather"] / summary["fixtures"], 4)
    if summary["with_weather"] == 0 and summary["fixtures"]:
        summary["weather_unavailable"] = (
            "weather_unavailable: 0 of "
            f"{summary['fixtures']} fixtures have weather; "
            "every fixture carries its named reason")
    return summary
