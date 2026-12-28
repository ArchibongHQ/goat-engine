#!/usr/bin/env python3
"""Weather by stadium coordinates, batched, cached, retry aware.

Plan section 2.2 and section 9 step 3. The old acquire pass called
geocoding per venue and forecast per fixture. On 20 Dec 2026 that
produced 108 forecast HTTP 429 failures, 367 budget skips and
weather coverage of 0.0 percent on 526 fixtures.

Licence gate first: the licence record for this product says the
Open-Meteo free API is non commercial only and must not be used
until a lawful route is verified or a paid plan is approved. So
``attach_weather`` fetches nothing unless the caller passes
``licence_cleared=True``. Blocked or failed weather is explicit on
every fixture: value None, missing True, and a weather_unavailable
error. Weather is context only. It never changes a pick.

When cleared, coordinates come from the stadium record already
held (``googlecoords`` from match_info), then the on-disk stadium
cache, then one geocoding call per unknown stadium. Forecasts are
batched 50 points per call. HTTP 429 and 503 retry at most three
attempts in total, respecting Retry-After.
"""
import json
import math
import os
import stat
import tempfile
import time
from datetime import datetime, timezone
from urllib.parse import quote

BATCH_SIZE = 50
MAX_ATTEMPTS = 3
RETRY_AFTER_CAP_S = 60.0
ATTRIBUTION = "Weather data by Open-Meteo.com, CC BY 4.0"
# Honest product identity for every weather call. The shared acquire
# session carries a browser like identity header for other sources,
# and a lawful weather call must never carry that spoofed browser
# identity, so every weather fetch sends this header explicitly.
USER_AGENT = "DefterWeather/1.0"
WEATHER_HEADERS = {"User-Agent": USER_AGENT}
LICENCE_BLOCK = (
    "weather_unavailable: blocked_by_licence, the Open-Meteo free "
    "API is non commercial only for this product and no lawful "
    "route or paid plan is cleared on record")


def _valid_point(lat, lon):
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat) and math.isfinite(lon)):
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    if lat == 0.0 and lon == 0.0:
        return None
    return lat, lon


def _coords_from_block(block):
    if not isinstance(block, dict):
        return None
    raw = block.get("googlecoords") or block.get("google_coords")
    if isinstance(raw, str) and "," in raw:
        lat, lon = raw.split(",", 1)
        point = _valid_point(lat.strip(), lon.strip())
        if point:
            return point[0], point[1], "stadium_googlecoords"
    for lat_key, lon_key in (("latitude", "longitude"),
                             ("lat", "lon"), ("lat", "lng")):
        point = _valid_point(block.get(lat_key), block.get(lon_key))
        if point:
            return point[0], point[1], "stadium_coordinates"
    return None


def stadium_coords(event):
    """(lat, lon, source) from data already held, or None.

    Order: stats.stadium, match_info stadium, venue block. No
    fetch, no guessing from a city name here.
    """
    if not isinstance(event, dict):
        return None
    stats = event.get("stats") or {}
    found = _coords_from_block(stats.get("stadium"))
    if found:
        return found
    match_info = stats.get("match_info") or []
    if isinstance(match_info, list) and match_info:
        data = (match_info[0] or {}).get("data") or {}
        found = _coords_from_block(data.get("stadium"))
        if found:
            return found
    return _coords_from_block(event.get("venue"))


def _stadium_key(event):
    stadium = ((event.get("stats") or {}).get("stadium") or {})
    parts = [str(stadium.get(k) or "").strip().lower()
             for k in ("name", "city", "country")]
    return "|".join(parts) if any(parts) else None


def _load_cache(cache_path):
    if not cache_path:
        return {}
    try:
        with open(cache_path, encoding="utf-8") as f:
            doc = json.load(f)
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_cache(cache_path, cache):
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
    if not cache_path:
        return
    folder = os.path.dirname(os.path.abspath(cache_path))
    try:
        mode = stat.S_IMODE(os.lstat(cache_path).st_mode) & 0o777
        if os.path.islink(cache_path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".weather-openmeteo-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, cache_path)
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


def _retry_after_s(headers, attempt):
    raw = None
    if isinstance(headers, dict):
        for key, value in headers.items():
            if str(key).lower() == "retry-after":
                raw = value
                break
    try:
        wait = float(raw)
    except (TypeError, ValueError):
        wait = float(attempt)
    return min(max(wait, 0.0), RETRY_AFTER_CAP_S)


def fetch_with_retry(url, fetcher, sleep=time.sleep, timeout=25,
                     max_attempts=MAX_ATTEMPTS):
    """One URL, at most max_attempts tries.

    ``fetcher(url, timeout, headers)`` returns (status, json,
    headers). The headers always carry the honest product identity,
    never a browser identity inherited from a shared session. Only
    429 and 503 retry, after Retry-After when present. Returns
    (status, json, attempts, error).
    """
    attempts = 0
    while attempts < max_attempts:
        attempts += 1
        try:
            status, data, headers = fetcher(
                url, timeout=timeout, headers=dict(WEATHER_HEADERS))
        except Exception as exc:  # transport failure, named not hidden
            return None, None, attempts, (
                f"{type(exc).__name__}: {exc}")
        if status in (429, 503) and attempts < max_attempts:
            sleep(_retry_after_s(headers, attempts))
            continue
        if status != 200:
            return status, None, attempts, f"HTTP {status}"
        return status, data, attempts, None
    return None, None, attempts, "retry attempts exhausted"


def _forecast_url(points, api_key=None):
    lats = ",".join(f"{p[0]:.5f}" for p in points)
    lons = ",".join(f"{p[1]:.5f}" for p in points)
    host = ("customer-api.open-meteo.com" if api_key
            else "api.open-meteo.com")
    key = f"&apikey={quote(api_key)}" if api_key else ""
    return (f"https://{host}/v1/forecast"
            f"?latitude={lats}&longitude={lons}"
            "&hourly=temperature_2m,precipitation,wind_speed_10m,"
            "relative_humidity_2m&forecast_days=2&timezone=GMT" + key)


def openmeteo_batch(points, fetcher, sleep=time.sleep, timeout=25,
                    api_key=None):
    """Forecast rows for unique points, 50 points per call.

    Returns (rows, errors, calls): rows and errors keyed by point,
    in the same order the points were given. A point with no row
    always has a named error.
    """
    unique = list(dict.fromkeys(points))
    rows, errors, calls = {}, {}, 0
    for start in range(0, len(unique), BATCH_SIZE):
        chunk = unique[start:start + BATCH_SIZE]
        calls += 1
        status, data, _attempts, error = fetch_with_retry(
            _forecast_url(chunk, api_key=api_key), fetcher, sleep=sleep,
            timeout=timeout)
        if error or data is None:
            for point in chunk:
                errors[point] = (
                    f"weather_unavailable: forecast fetch failed "
                    f"after {MAX_ATTEMPTS} attempts max ({error})")
            continue
        batch = data if isinstance(data, list) else [data]
        for point, row in zip(chunk, batch):
            if isinstance(row, dict) and row.get("hourly"):
                rows[point] = row
            else:
                errors[point] = (
                    "weather_unavailable: forecast row missing "
                    "or empty for this point")
        for point in chunk[len(batch):]:
            errors[point] = (
                "weather_unavailable: forecast batch returned "
                f"{len(batch)} rows for {len(chunk)} points")
    return rows, errors, calls


def _geocode(event, fetcher, sleep, timeout, api_key=None):
    stadium = ((event.get("stats") or {}).get("stadium") or {})
    city, country = stadium.get("city"), stadium.get("country")
    if not city:
        return None, "weather_unavailable: no stadium city held"
    query = f"{city}, {country}" if country else str(city)
    host = ("customer-geocoding-api.open-meteo.com" if api_key
            else "geocoding-api.open-meteo.com")
    key = f"&apikey={quote(api_key)}" if api_key else ""
    url = (f"https://{host}/v1/search"
           f"?name={quote(query)}&count=1&language=en&format=json{key}")
    _status, data, _attempts, error = fetch_with_retry(
        url, fetcher, sleep=sleep, timeout=timeout)
    results = (data or {}).get("results") or []
    if error or not results:
        return None, (
            "weather_unavailable: geocode failed for "
            f"{city}, {country}" + (f" ({error})" if error else ""))
    point = _valid_point(results[0].get("latitude"),
                         results[0].get("longitude"))
    if not point:
        return None, (
            f"weather_unavailable: geocode returned no valid "
            f"coordinates for {city}, {country}")
    return (point[0], point[1], "open_meteo_geocode_city"), None


def _kickoff(event):
    raw = str(event.get("ko") or event.get("kickoff_wat")
              or event.get("kickoff") or "")
    try:
        parsed = datetime.fromisoformat(raw.replace(" ", "T"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _value_from_row(event, row, point, coords_source):
    hourly = row.get("hourly") or {}
    times = hourly.get("time") or []
    kickoff = _kickoff(event)
    if not times or kickoff is None:
        return None, ("weather_unavailable: forecast hours or "
                      "kickoff time missing")
    target = kickoff.astimezone(timezone.utc).strftime(
        "%Y-%m-%dT%H:00")
    if target in times:
        idx = times.index(target)
    else:
        def distance(i):
            try:
                when = datetime.fromisoformat(times[i])
            except ValueError:
                return float("inf")
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return abs((when - kickoff).total_seconds())
        idx = min(range(len(times)), key=distance)
    try:
        stadium = ((event.get("stats") or {}).get("stadium") or {})
        venue = ", ".join(str(x) for x in (
            stadium.get("name"), stadium.get("city"),
            stadium.get("country")) if x)
        return {
            "venue": venue or None,
            "latitude": point[0], "longitude": point[1],
            "coords_source": coords_source,
            "elevation_m": row.get("elevation"),
            "kickoff_hour_utc": times[idx],
            "temperature_c": hourly["temperature_2m"][idx],
            "precipitation_mm": hourly["precipitation"][idx],
            "wind_speed_kmh": hourly["wind_speed_10m"][idx],
            "humidity_pct": hourly["relative_humidity_2m"][idx],
            "attribution": ATTRIBUTION,
        }, None
    except (KeyError, IndexError, TypeError) as exc:
        return None, f"weather_unavailable: forecast parse failed: {exc}"


def attach_weather(events, fetcher=None, cache_path=None,
                   licence_cleared=False, sleep=time.sleep,
                   timeout=25, retrieved_at=None, api_key=None):
    """Attach explicit weather to every event. Returns a summary.

    No licence clearance means no fetch at all. That is the
    lawful default until the licence record changes.
    """
    events = [e for e in (events or []) if isinstance(e, dict)]
    stamp = retrieved_at or datetime.now(timezone.utc).isoformat(
        timespec="seconds").replace("+00:00", "Z")
    summary = {"fixtures": len(events), "with_weather": 0,
               "missing": 0, "weather_share": 0.0 if events else None,
               "batch_calls": 0, "geocode_calls": 0,
               "cache_hits": 0, "points": 0,
               "status": "ok" if licence_cleared
               else "blocked_by_licence",
               "licence_cleared": bool(licence_cleared),
               "provider": "open-meteo",
               "commercial_route": bool(api_key),
               "affects_selections": False}
    if not licence_cleared or fetcher is None:
        error = LICENCE_BLOCK if not licence_cleared else (
            "weather_unavailable: no weather fetcher configured")
        for event in events:
            event["weather"] = {"source": "open-meteo",
                                "retrieved_at": stamp, "value": None,
                                "missing": True, "error": error,
                                "status": summary["status"]}
        summary["missing"] = len(events)
        return summary

    cache = _load_cache(cache_path)
    resolved = {}
    for event in events:
        found = stadium_coords(event)
        key = _stadium_key(event)
        if found:
            resolved[id(event)] = found
            if key:
                cache[key] = {"latitude": found[0],
                              "longitude": found[1],
                              "source": found[2]}
            continue
        cached = cache.get(key) if key else None
        point = _valid_point((cached or {}).get("latitude"),
                             (cached or {}).get("longitude"))
        if point:
            summary["cache_hits"] += 1
            resolved[id(event)] = (point[0], point[1],
                                   "stadium_cache")
            continue
        summary["geocode_calls"] += 1
        found, error = _geocode(event, fetcher, sleep, timeout,
                                api_key=api_key)
        if found:
            resolved[id(event)] = found
            if key:
                cache[key] = {"latitude": found[0],
                              "longitude": found[1],
                              "source": found[2]}
        else:
            resolved[id(event)] = (None, None, error)
    _save_cache(cache_path, cache)

    points = [(v[0], v[1]) for v in resolved.values()
              if v[0] is not None]
    summary["points"] = len(set(points))
    rows, errors, calls = openmeteo_batch(
        points, fetcher, sleep=sleep, timeout=timeout,
        api_key=api_key)
    summary["batch_calls"] = calls
    for event in events:
        lat, lon, source = resolved[id(event)]
        if lat is None:
            value, error = None, source
        elif (lat, lon) in errors:
            value, error = None, errors[(lat, lon)]
        else:
            value, error = _value_from_row(
                event, rows[(lat, lon)], (lat, lon), source)
        event["weather"] = {
            "source": "open-meteo", "retrieved_at": stamp,
            "value": value, "missing": value is None,
            "error": error,
            "status": "ok" if value is not None else "missing"}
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
