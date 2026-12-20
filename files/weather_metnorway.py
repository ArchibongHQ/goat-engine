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
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import weather_openmeteo as _shared

ATTRIBUTION = (
    "Weather data from MET Norway, CC BY 4.0 "
    "(https://creativecommons.org/licenses/by/4.0/); "
    "derived kickoff-hour values selected by this product")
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
    if contact.startswith(("https://", "http://")) and "." in contact:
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
    if not path:
        return
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, sort_keys=True)
        os.replace(tmp, path)
    except OSError:
        pass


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
            "temperature_c": instant.get("air_temperature"),
            "precipitation_mm": next_hour.get("precipitation_amount"),
            "wind_speed_kmh": (
                round(float(wind_ms) * 3.6, 1)
                if wind_ms is not None else None),
            "humidity_pct": instant.get("relative_humidity"),
            "attribution": ATTRIBUTION,
            "licence": "CC BY 4.0",
            "derived": True,
        }
    except (TypeError, ValueError) as exc:
        return None, f"weather_unavailable: MET Norway parse failed: {exc}"
    if value["temperature_c"] is None:
        return None, "weather_unavailable: MET Norway temperature missing"
    return value, None


def attach_weather(events, fetcher=None, cache_path=None,
                   forecast_cache_path=None, contact=None,
                   terms_accepted=False, sleep=time.sleep,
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
        else:
            resolved[id(event)] = (None, (
                "weather_unavailable: no stadium coordinates held "
                "or cached; MET Norway route does not geocode"))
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
