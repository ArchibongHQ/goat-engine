#!/usr/bin/env python3
"""Early-pass stats acquisition for the GOAT AI 2 Dec 2026 early pass.

Replicates acquire.py stages 2-3 (gismo stats + external enrichment)
for the 6 early fixtures in early_events.json (odds already acquired by
the sweep; this script does NOT re-fetch odds).

- Stage 2: gismo match_info + form/funfacts/h2h/next5/team_info/
  avg_squad + season queries. Cache lives in 2026-12-05/raw/gismo,
  pre-populated with a read-only COPY of the 1 Dec cache, so already
  fetched docs are reused and nothing is ever written into 2026-12-03.
- Stage 3: FotMob matches 20261205 + team pages (xG), beyondELO
  (reused raw/beyondelo_teams.json copy), Open-Meteo weather,
  FootyMetrics league rates (best effort).
- Output: early_events_enriched.json (same record shape as events.json:
  eventId/home/away/league/kickoff_wat/marketCount_listing/odds/stats/
  external/sources_used/statscoverage) + early_stats_coverage.json.
- Never fails the run: per-source failures are logged, fields are null.
Run: python3 early_acquire_stats.py
"""
import json, os, re, stat, tempfile, time, unicodedata
from datetime import datetime, timezone
from urllib.parse import quote
import requests

# The run folder is the date. GOAT_RUN_DIR wins, then the folder this
# script was staged into when its name starts with a date, then the
# old fixed folder only as a last resort for a bare checkout. A
# hand edited date in a run folder copy is never the mechanism.
_HERE = os.path.dirname(os.path.abspath(__file__))
WORK = (os.environ.get("GOAT_RUN_DIR")
        or (_HERE if re.match(r"\d{4}-\d{2}-\d{2}", os.path.basename(_HERE))
            else "/home/hatch/workspace/daily-runs/2026-12-06"))
RAW = os.path.join(WORK, "raw")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"}
PACE = 0.15
TS = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

session = requests.Session()
session.headers.update(UA)
_last_call = [0.0]
failures = {}
failure_notes = []

def note(source, msg):
    failures[source] = failures.get(source, 0) + 1
    if len(failure_notes) < 200:
        failure_notes.append(f"[{source}] {msg}")

def fetch(url, timeout=25, source="http"):
    global _last_call
    for attempt in (1, 2):
        dt = time.time() - _last_call[0]
        if dt < PACE:
            time.sleep(PACE - dt)
        _last_call[0] = time.time()
        try:
            r = session.get(url, timeout=timeout)
        except Exception as e:
            note(source, f"{url[:120]} -> {type(e).__name__}: {e}")
            return None, None, None
        if r.status_code in (429, 503) and attempt == 1:
            wait = r.headers.get("Retry-After")
            try:
                w = min(float(wait), 5.0) if wait else 1.5
            except ValueError:
                w = 1.5
            time.sleep(w)
            continue
        if r.status_code != 200:
            note(source, f"{url[:120]} -> HTTP {r.status_code}")
            return r.status_code, None, None
        try:
            return r.status_code, r.json(), r.text
        except ValueError:
            return r.status_code, None, r.text
    return None, None, None

def norm(name):
    if not name:
        return ""
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    s = s.lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    for suf in (" fc", " cf", " sc", " afc", " ac", " u21", " u23", " ii", " b"):
        if s.endswith(suf):
            s = s[: -len(suf)].strip()
    return s

def digits_only(v):
    return (isinstance(v, str) and v.isdigit()) or isinstance(v, int)

def parse_dt(s):
    d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d

def load_raw_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None

def atomic_write(path, data):
    """Write data as JSON to path through an exclusive temp inode.

    Inputs: target path and JSON serialisable data. Outputs: none.
    Failure behaviour: data is serialised first, so unserialisable
    data raises before the target folder is touched. The temp is an
    exclusive mkstemp inode in the target folder, so a planted link
    at the old fixed temp name or at the target is never written
    through. Existing permission bits are preserved with special
    bits masked, a new file gets 0o644, and a failed write removes
    only its own temp, keeps the old target, and re-raises. No
    folder is created, so a missing target folder raises as the old
    fixed name open did. Bytes are json.dump with ensure_ascii
    False and indent 1, exactly as before.
    """
    text = json.dumps(data, ensure_ascii=False, indent=1)
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder,
                               prefix=".early-acquire-stats-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise

events_in = json.load(open(os.path.join(WORK, "early_events.json")))
print(f"early fixtures: {len(events_in)}", flush=True)
os.makedirs(os.path.join(RAW, "gismo"), exist_ok=True)
os.makedirs(os.path.join(RAW, "fotmob"), exist_ok=True)

GISMO = "https://stats.fn.sportradar.com/sportybet/en/Etc:UTC/gismo/{}"
# Audit fix 5: stats_season_referees + stats_season_topcards were
# orphaned dead cache (fetched by a warm step, never stored or read);
# they are season queries now and enrich distils them.
SEASON_QUERIES = ["stats_season_tables", "stats_season_goals", "stats_season_overunder",
                  "stats_season_fixtures", "stats_season_uniqueteamstats",
                  "stats_season_topgoals", "stats_season_topassists", "stats_season_injuries",
                  "stats_season_referees", "stats_season_topcards"]
season_cache = {}
gismo_counts = {"cache_hit": 0, "fetched": 0, "failed": 0}

def gismo(query, source="gismo"):
    if query in season_cache:
        return season_cache[query]
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", query)
    raw_path = os.path.join(RAW, "gismo", f"{safe}.json")
    cached = load_raw_json(raw_path)
    if cached and isinstance(cached, dict) and cached.get("doc"):
        payload = cached["doc"]
        gismo_counts["cache_hit"] += 1
        if query.split("/")[0] in SEASON_QUERIES:
            season_cache[query] = payload
        return payload
    st, js, _ = fetch(GISMO.format(query), timeout=25, source=source)
    payload = None
    if js and isinstance(js, dict) and js.get("doc"):
        payload = js["doc"]
        gismo_counts["fetched"] += 1
        try:
            with open(raw_path, "w") as f:
                json.dump(js, f)
        except OSError:
            pass
    else:
        gismo_counts["failed"] += 1
    if query.split("/")[0] in SEASON_QUERIES:
        season_cache[query] = payload
    return payload

print("STAGE 2: gismo stats", flush=True)
for i, ev in enumerate(events_in):
    mno = ev["eventId"].split(":")[-1]
    stats = {"retrieved_at": TS(), "source": "gismo"}
    mi = gismo(f"match_info/{mno}")
    if not mi:
        stats["match_info"] = None
        stats["error"] = "match_info returned no data"
        ev["stats"] = stats
        print(f"  {ev['home']} v {ev['away']}: match_info FAILED", flush=True)
        continue
    stats["match_info"] = mi
    try:
        mdata = mi[0]["data"]
        match = mdata["match"]
        season_id = match.get("_seasonid")
        teams = match.get("teams", {})
        home = teams.get("home", {})
        away = teams.get("away", {})
        stadium = mdata.get("stadium") or {}
        stats["ids"] = {
            "season_id": season_id,
            "home_id": home.get("_id"), "home_uid": home.get("uid"),
            "away_id": away.get("_id"), "away_uid": away.get("uid"),
            "tournament": (mdata.get("tournament") or {}).get("name"),
            "season": (mdata.get("season") or {}).get("name"),
        }
        stats["stadium"] = {"name": stadium.get("name"), "city": stadium.get("city"),
                            "country": stadium.get("country"), "capacity": stadium.get("capacity"),
                            "googlecoords": stadium.get("googlecoords")}
    except (KeyError, IndexError, TypeError) as e:
        stats["error"] = f"match_info parse failed: {e}"
        ev["stats"] = stats
        print(f"  {ev['home']} v {ev['away']}: match_info parse FAILED: {e}", flush=True)
        continue
    stats["form"] = gismo(f"stats_match_form/{mno}")
    stats["funfacts"] = gismo(f"match_funfacts/{mno}")
    h_uid, a_uid = stats["ids"]["home_uid"], stats["ids"]["away_uid"]
    if digits_only(str(h_uid)) and digits_only(str(a_uid)):
        stats["h2h"] = gismo(f"stats_team_versusrecent/{h_uid}/{a_uid}")
    else:
        stats["h2h"] = None
        note("gismo", f"{mno}: non-numeric uid, h2h skipped")
    for side, uid in (("home", h_uid), ("away", a_uid)):
        if digits_only(str(uid)):
            stats[f"next5_{side}"] = gismo(f"stats_team_nextx/{uid}/5")
            stats[f"team_info_{side}"] = gismo(f"stats_team_info/{uid}")
            stats[f"avg_squad_{side}"] = gismo(f"stats_team_averagesquad/{uid}")
        else:
            stats[f"next5_{side}"] = stats[f"team_info_{side}"] = stats[f"avg_squad_{side}"] = None
    if digits_only(str(season_id)):
        for q in SEASON_QUERIES:
            stats[q] = gismo(f"{q}/{season_id}")
    else:
        for q in SEASON_QUERIES:
            stats[q] = None
        note("gismo", f"{mno}: non-numeric season id, season queries skipped")
    ev["stats"] = stats
    print(f"  gismo {i+1}/{len(events_in)}: {ev['home']} v {ev['away']} "
          f"season={stats['ids'].get('season')} uids={h_uid}/{a_uid}", flush=True)
print(f"  gismo calls: {gismo_counts} (season cache: {len(season_cache)})", flush=True)

# ---------------------------------------------------------------- stage 3a: FotMob (date 20261205)
print("STAGE 3: FotMob", flush=True)
fm_path = os.path.join(RAW, "fotmob", "matches_20261205.json")
fm = load_raw_json(fm_path)
if fm is None:
    st, fm, _ = fetch("https://www.fotmob.com/api/data/matches?date=20261205", timeout=25, source="fotmob")
fotmob_by_team = {}
if fm:
    with open(fm_path, "w") as f:
        json.dump(fm, f)
    for lg in fm.get("leagues", []):
        for m in lg.get("matches", []):
            for side in ("home", "away"):
                t = m.get(side) or {}
                if t.get("id") and t.get("name"):
                    fotmob_by_team.setdefault(norm(t["name"]), {"id": t["id"], "name": t["name"]})
print(f"  FotMob teams indexed: {len(fotmob_by_team)}", flush=True)

fotmob_team_data = {}
for key, t in fotmob_by_team.items():
    tpath = os.path.join(RAW, "fotmob", f"team_{t['id']}.json")
    js = load_raw_json(tpath)
    if js is None:
        st, js, _ = fetch(f"https://www.fotmob.com/api/data/teams?id={t['id']}", timeout=25, source="fotmob:team")
    if js:
        if not os.path.exists(tpath):
            with open(tpath, "w") as f:
                json.dump(js, f)
        fotmob_team_data[key] = js
print(f"  FotMob team pages available: {len(fotmob_team_data)}", flush=True)

def extract_team_xg(team_json, team_id):
    if not isinstance(team_json, dict) or not team_id:
        return None
    tables = []
    for key in ("table", "overview"):
        block = team_json.get(key)
        if isinstance(block, dict):
            block = block.get("table")
        if isinstance(block, list):
            tables.extend(block)
    for tab in tables:
        try:
            rows = tab["data"]["table"]["xg"]
        except (KeyError, TypeError):
            continue
        if not isinstance(rows, list):
            continue
        for row in rows:
            if row.get("id") == team_id or row.get("teamId") == team_id:
                out = {"xg": row.get("xg"), "xg_conceded": row.get("xgConceded"),
                       "x_points": row.get("xPoints"), "xg_diff": row.get("xgDiff"),
                       "xg_conceded_diff": row.get("xgConcededDiff"),
                       "played": row.get("played"), "scores": row.get("scoresStr"),
                       "position": row.get("position"),
                       "source": "fotmob:team_table_xg"}
                return {k: v for k, v in out.items() if v is not None} or None
    return None

# ---------------------------------------------------------------- stage 3b: beyondELO (reused copy)
elo_by_team = {}
be = load_raw_json(os.path.join(RAW, "beyondelo_teams.json"))
if be is None:
    be = load_raw_json(os.path.join(WORK, "beyondelo_teams.json"))
if be and isinstance(be, dict):
    for t in be.get("data", []):
        elos = t.get("team_elos") or []
        if elos:
            latest = sorted(elos, key=lambda e: e.get("recorded_at", ""))[-1]
            # Audit 14 Dec 2026: beyondELO publishes no games
            # count -- carrying only {elo, recorded_at, rank} made
            # the selector's n>=5 gate zero the Elo weight on
            # 107/107 fixtures. Carry rd (rating deviation, the
            # source's own uncertainty), is_ranked, last_match_date
            # and the matched name so the selector can weight by
            # rd and refuse senior ratings on youth/reserve sides.
            elo_by_team[norm(t.get("name"))] = {
                "elo": latest.get("elo"),
                "recorded_at": latest.get("recorded_at"),
                "rank": t.get("rank"),
                "rd": t.get("rd"),
                "is_ranked": t.get("is_ranked"),
                "last_match_date": t.get("last_match_date"),
                "matched_name": t.get("name")}
print(f"  beyondELO teams indexed: {len(elo_by_team)}", flush=True)

# ---------------------------------------------------------------- stage 3c: weather
# Slice 2, 20 Dec 2026: stadium googlecoords first, on-disk stadium
# cache second, one geocode per unknown stadium last. Forecasts batch
# 50 points per call, 429/503 retry at most 3 attempts respecting
# Retry-After, and every missing fixture says weather_unavailable.
# Lawful routes, verified 20 Dec 2026: MET Norway commercial use
# under CC BY 4.0 after a human in authority accepts its terms and
# GOAT_WEATHER_CONTACT identifies the client, or Open-Meteo paid
# commercial API with GOAT_OPEN_METEO_API_KEY from secure runtime.
# Open-Meteo free API remains non commercial only and never fetches
# for this product. Provider defaults to met-norway.
def _weather_fetcher(url, timeout=25, headers=None):
    dt = time.time() - _last_call[0]
    if dt < PACE:
        time.sleep(PACE - dt)
    _last_call[0] = time.time()
    r = session.get(url, timeout=timeout, headers=headers)
    try:
        data = r.json()
    except ValueError:
        data = None
    return r.status_code, data, dict(r.headers)

try:
    import goat_env as _goat_env
    _goat_env.load()
    _weather_provider = os.environ.get(
        "GOAT_WEATHER_PROVIDER", "met-norway").strip().lower()
    _coords_cache = os.environ.get(
        "GOAT_STADIUM_COORDS_CACHE",
        os.path.join(RAW, "stadium_coords_cache.json"))
    if _weather_provider == "open-meteo":
        import weather_openmeteo as _wx
        _open_meteo_key = os.environ.get("GOAT_OPEN_METEO_API_KEY")
        weather_summary = _wx.attach_weather(
            events_in, fetcher=_weather_fetcher,
            cache_path=_coords_cache,
            licence_cleared=bool(_open_meteo_key),
            api_key=_open_meteo_key,
            retrieved_at=TS())
    elif _weather_provider == "met-norway":
        import weather_metnorway as _wx
        weather_summary = _wx.attach_weather(
            events_in, fetcher=_weather_fetcher,
            cache_path=_coords_cache,
            forecast_cache_path=os.environ.get(
                "GOAT_MET_NORWAY_FORECAST_CACHE",
                os.path.join(RAW, "met_norway_forecast_cache.json")),
            contact=os.environ.get("GOAT_WEATHER_CONTACT"),
            terms_accepted=os.environ.get(
                "GOAT_MET_NORWAY_TERMS_ACCEPTED") == "1",
            geonames_username=os.environ.get(
                "GOAT_GEONAMES_USERNAME"),
            retrieved_at=TS())
    else:
        raise ValueError(
            "unknown GOAT_WEATHER_PROVIDER " + _weather_provider)
except Exception as _wx_e:
    weather_summary = {
        "fixtures": len(events_in), "with_weather": 0,
        "missing": len(events_in), "weather_share": 0.0 if events_in else None,
        "status": "module_unavailable", "affects_selections": False,
        "weather_unavailable": (
            "weather_unavailable: weather module failed: "
            f"{type(_wx_e).__name__}: {_wx_e}")}
    for _ev in events_in:
        _ev["weather"] = {
            "source": os.environ.get(
                "GOAT_WEATHER_PROVIDER", "met-norway"),
            "retrieved_at": TS(),
            "value": None, "missing": True,
            "error": weather_summary["weather_unavailable"],
            "status": "missing"}
if weather_summary.get("with_weather") == 0 and events_in:
    note(weather_summary.get("provider", "weather"),
         weather_summary.get(
        "weather_unavailable",
        "weather_unavailable: 0 fixtures have weather"))
print(f"  weather {weather_summary.get('with_weather')}/"
      f"{weather_summary.get('fixtures')} "
      f"({weather_summary.get('status')}, "
      f"batch calls {weather_summary.get('batch_calls', 0)}, "
      f"cache hits {weather_summary.get('cache_hits', 0)})",
      flush=True)

# ---------------------------------------------------------------- stage 3d: FootyMetrics (best effort)
print("  FootyMetrics league rates (best effort)", flush=True)
fm_rates = {}
try:
    st, _js, html = fetch("https://footymetrics.com/leagues", timeout=25, source="footymetrics")
    league_links = {}
    if html:
        for m in re.finditer(r'href="(/leagues/\d+-[^"]+)"[^>]*>(.*?)</a>', html, flags=re.S):
            name = re.sub(r"<[^>]+>", " ", m.group(2))
            name = re.sub(r"\s+", " ", name).strip()
            if name:
                league_links[norm(name)] = "https://footymetrics.com" + m.group(1)
    print(f"  FootyMetrics leagues indexed: {len(league_links)}", flush=True)
    sb_leagues = sorted({norm(ev["league"]) for ev in events_in})
    matched = {L: league_links[L] for L in sb_leagues if L in league_links}
    print(f"  FootyMetrics league matches: {len(matched)}/{len(sb_leagues)}", flush=True)
    for L, url in list(matched.items())[:40]:
        st, _j2, html2 = fetch(url, timeout=25, source="footymetrics")
        if html2:
            text = re.sub(r"<script.*?</script>", " ", html2, flags=re.S)
            text = re.sub(r"<style.*?</style>", " ", text, flags=re.S)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"\s+", " ", text)
            fm_rates[L] = {"url": url, "text_len": len(text), "snippet": text[:2000]}
except Exception as e:
    note("footymetrics", f"league-rate pass failed: {e}")

# ---------------------------------------------------------------- combine
events = []
for ev in events_in:
    hn, an = norm(ev["home"]), norm(ev["away"])
    fm_h = fotmob_by_team.get(hn) or {}
    fm_a = fotmob_by_team.get(an) or {}
    xg_h = extract_team_xg(fotmob_team_data.get(hn, {}), (fm_h or {}).get("id")) if hn in fotmob_team_data else None
    xg_a = extract_team_xg(fotmob_team_data.get(an, {}), (fm_a or {}).get("id")) if an in fotmob_team_data else None
    rec = {
        "eventId": ev["eventId"],
        "home": ev["home"], "away": ev["away"],
        "league": ev["league"], "kickoff_wat": ev["kickoff_wat"],
        "marketCount_listing": ev.get("marketCount_listing"),
        "odds": ev.get("odds"),
        "stats": ev.get("stats"),
        "external": {
            "fotmob": {"retrieved_at": TS(), "source": "fotmob",
                       "home": fm_h or None, "away": fm_a or None,
                       "xg_home": xg_h or None, "xg_away": xg_a or None},
            "elo": {"retrieved_at": TS(), "source": "beyondelo",
                    "home": elo_by_team.get(hn), "away": elo_by_team.get(an)},
            "weather": ev.get("weather"),
            "footymetrics_league": fm_rates.get(norm(ev["league"])),
        },
        "sources_used": ["bookie:listing", "bookie:event", "gismo", "fotmob",
                         "beyondelo", (ev.get("weather") or {}).get("source") or "weather"] + (["footymetrics"] if norm(ev["league"]) in fm_rates else []),
    }
    rec["statscoverage"] = {
        "odds_present": bool((ev.get("odds") or {}).get("market_count")),
        "match_info_present": bool((ev.get("stats") or {}).get("match_info")),
        "xg_present": bool(xg_h or xg_a),
        "weather_present": bool((ev.get("weather") or {}).get("value")),
        "elo_present": bool(elo_by_team.get(hn) or elo_by_team.get(an)),
    }
    events.append(rec)

atomic_write(os.path.join(WORK, "early_events_enriched.json"), events)

n = len(events)
cov = {
    "date": "2026-12-06",
    "run": "early_pass",
    "generated_at_utc": TS(),
    "events": n,
    "gismo_calls": gismo_counts,
    "season_queries_cached": len(season_cache),
    "fotmob_teams_indexed": len(fotmob_by_team),
    "fotmob_team_pages": len(fotmob_team_data),
    "beyondelo_teams_indexed": len(elo_by_team),
    "footymetrics_leagues_matched": len(fm_rates),
    "odds_present_count": sum(1 for e in events if e["statscoverage"]["odds_present"]),
    "stats_present_count": sum(1 for e in events if e["statscoverage"]["match_info_present"]),
    "xg_present_count": sum(1 for e in events if e["statscoverage"]["xg_present"]),
    "weather_present_count": sum(1 for e in events if e["statscoverage"]["weather_present"]),
    "elo_present_count": sum(1 for e in events if e["statscoverage"]["elo_present"]),
    "per_source_failures": failures,
    "failure_notes": failure_notes,
    "per_fixture": [
        {"eventId": e["eventId"], "fixture": f"{e['home']} v {e['away']}",
         "league": e["league"], "season": ((e.get("stats") or {}).get("ids") or {}).get("season"),
         "match_info": e["statscoverage"]["match_info_present"],
         "xg": e["statscoverage"]["xg_present"],
         "weather": e["statscoverage"]["weather_present"],
         "elo": e["statscoverage"]["elo_present"],
         "fotmob_home": (e["external"]["fotmob"] or {}).get("home"),
         "fotmob_away": (e["external"]["fotmob"] or {}).get("away")}
        for e in events
    ],
}
atomic_write(os.path.join(WORK, "early_stats_coverage.json"), cov)
print(json.dumps({k: cov[k] for k in ("odds_present_count", "stats_present_count",
      "xg_present_count", "weather_present_count", "elo_present_count",
      "gismo_calls", "per_source_failures")}, indent=1), flush=True)
print("DONE early_acquire_stats", flush=True)
