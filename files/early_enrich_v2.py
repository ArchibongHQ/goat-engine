#!/usr/bin/env python3
"""Enrichment v2 for the 1 Dec 2026 daily ORACLE run (P0 + P1, no extra-request items).

Reads events.json (180 fixtures, S4 odds + gismo stats already cached) and:
 (a) match_statistics/{id} for each team's last 5 played matches, for every
     fixture with a corner / shots / fouls / offsides / bookings market
     (team markets only; player props excluded). Aggregates corners/cards/
     shots/fouls/offsides rates with shrinkage to the league mean below 5
     matches; never uses the thin season averages alone.
 (b) stats_match_timeline/{id} for each team's last 10 played matches
     (same fixtures): goal timing by 15-minute band + 1H corner split +
     cross-check of the match_statistics counts.
 (c) sportList validation of the listing sweep.
 (d) Distill additions (also patched into distill.py / acquire.py):
     ignored uniqueteamstats families, funfacts, manager, formation/XI age,
     statscoverage map, 1st-half corner markets.
 (e) ENRICHMENT STANDARD (Stats_to_acquire.txt) for EVERY fixture:
     xG (FotMob, cached team pages), injuries (FotMob squad + gismo
     season-injury list filtered by team + date), referee (attempted,
     FootyMetrics blocked - recorded), goal timing, weather, Elo, rest
     days, PPG/form/positions/H2H, MSport odds comparison. Every value
     carries source + retrieved_at + status (Verified / Conflicting /
     Not publicly available / Insufficient sample / Stale).
     API-Football is NOT used: no key exists anywhere in the workspace
     (checked ~/workspace/custom-connectors/ and the run folder; only
     mentions in docs). Nothing is signed up for, no logins, no stakes.
     Understat returns HTML not JSON (v1 finding) and FBref is no longer
     an xG source, so xG gaps stay "Not publicly available".

Cache rule: raw/gismo/match_statistics_{id}.json and
raw/gismo/timeline_{id}.json are cached forever (played matches never
change); ids already cached are skipped. Pacing 0.15s on new calls.

Outputs: early_enrichment_v2.json, early_coverage_v2.json,
early_enrichment_summary.json, raw/sportlist_20261205.json

D-28 gap-fill orchestrator (10 Dec 2026): every enrichment step reports by
name in early_enrichment_summary.json (status ok/partial/missing/failed,
counts, duration, note) with a top-level `partial` flag that is true when
any step is not ok and a `missing_steps` list naming the steps that
produced nothing. A missing step is recorded as missing, never fatal —
downstream steps still run. The F-230 condition
(season_goals_scored_per_match absent slate-wide) is likewise recorded in
the summary as a partial enrichment_standard step with the family named in
missing_inputs; the gate (gate_enrichment_v2.py check 8) still blocks
analysis when season attack is absent slate-wide, so the board stays
protected while the enrichment chain completes and reports.
Run: python3 enrich_v2.py
"""
import json, os, re, stat, tempfile, time, unicodedata
from datetime import datetime, timezone
from collections import Counter, defaultdict
import requests
import board_generation

# F-273: honour GOAT_RUN_DIR like enrich_v2.py, so WORK is the run
# folder (the early-prep cron exports it before running any script) and
# the coverage date below derives from it.
WORK = os.environ.get("GOAT_RUN_DIR", "/home/hatch/workspace/daily-runs/2026-12-06")
RAW = os.path.join(WORK, "raw")
GISMO_DIR = os.path.join(RAW, "gismo")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"}
PACE = 0.15
GISMO = "https://stats.fn.sportradar.com/sportybet/en/Etc:UTC/gismo/{}"
TS = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
RUN_TS = TS()
_GENERATION_ID = board_generation.begin_generation(
    WORK, early=True,
    run_date=os.path.basename(os.path.normpath(WORK)),
    reason="early enrichment", rotate_if_promoted=True)

session = requests.Session()
session.headers.update(UA)
_last = [0.0]
stats_calls = {"fetched": 0, "cache_hit": 0, "failed": 0, "exception_doc": 0}
timeline_calls = {"fetched": 0, "cache_hit": 0, "failed": 0, "exception_doc": 0}
failures = []
failure_notes = []


# ---------------------------------------------------------------- D-28 gap-fill orchestrator helpers
# Every enrichment step reports by name in early_enrichment_summary.json.
# Statuses: ok (nothing failed), partial (some failed), missing (nothing
# fetched at all), failed (the step aborted). The summary's top-level
# `partial` is true when any step is not ok; `missing_steps` names the
# steps with status missing or failed. A missing step is never fatal —
# the chain records it and keeps going. (Same helpers as enrich_v2.py;
# this script has no lastx/livescore steps, so its STEP_ORDER has five.)
STEP_ORDER = ["match_statistics", "match_timeline",
              "sportlist_validation", "enrichment_standard", "coverage"]
_step_records = {}
_step_started_at = {}


def _step_begin(name):
    _step_started_at[name] = time.time()


def _step_end(name, status, detail=None, note_text=None):
    rec = {"name": name, "status": status,
           "duration_ms": int(round(
               (time.time() - _step_started_at.get(name, time.time())) * 1000))}
    if detail:
        rec["detail"] = detail
    if note_text:
        rec["note"] = note_text
    _step_records[name] = rec
    return rec


def _fetch_step_status(counters, needed):
    """Status for a fetch step from its counters (D-28).

    nothing to fetch -> ok (with a note); nothing failed -> ok;
    some failed -> partial; everything failed -> missing.
    """
    if needed == 0:
        return "ok"
    failed = counters.get("failed", 0)
    if failed == 0:
        return "ok"
    if failed < needed:
        return "partial"
    return "missing"


def build_enrichment_summary(run_date, generated_at, steps):
    """Pure summary builder (D-28): steps is a list of step records in
    STEP_ORDER. `partial` is true when any step is not ok; `missing_steps`
    names the steps that produced nothing (missing or failed)."""
    missing = [s["name"] for s in steps if s["status"] in ("missing", "failed")]
    return {"run": run_date, "generated_at_utc": generated_at,
            "partial": any(s["status"] != "ok" for s in steps),
            "missing_steps": missing, "steps": steps}


def note(msg):
    failure_notes.append(msg)
    if len(failure_notes) > 300:
        failure_notes.pop(0)

def fetch_json(url, timeout=25):
    """GET with 0.15s pacing, one retry on 429/503. Returns parsed JSON or None."""
    for attempt in (1, 2):
        dt = time.time() - _last[0]
        if dt < PACE:
            time.sleep(PACE - dt)
        _last[0] = time.time()
        try:
            r = session.get(url, timeout=timeout)
        except Exception as e:
            note(f"fetch {url[:110]} -> {type(e).__name__}: {e}")
            return None
        if r.status_code in (429, 503) and attempt == 1:
            try:
                w = min(float(r.headers.get("Retry-After") or 1.5), 5.0)
            except ValueError:
                w = 1.5
            time.sleep(w)
            continue
        if r.status_code != 200:
            note(f"fetch {url[:110]} -> HTTP {r.status_code}")
            return None
        try:
            return r.json()
        except ValueError:
            note(f"fetch {url[:110]} -> non-JSON response")
            return None
    return None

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
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".early-enrich-v2-",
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

def parse_ko(s):
    """'2026-12-01 20:00:00+01:00' -> aware datetime."""
    d = datetime.fromisoformat(str(s).replace(" ", "T"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d

def played_matches(matches):
    for m in matches or []:
        if m.get("canceled") or m.get("postponed"):
            continue
        periods = m.get("periods")
        result = m.get("result") or {}
        if not periods or result.get("home") is None or result.get("away") is None:
            continue
        yield m

def last_played(matches, uid, ko_uts, limit):
    """Last `limit` played matches for a team (by uid) before kickoff."""
    mine = []
    for m in played_matches(matches):
        teams = m.get("teams", {})
        if (teams.get("home") or {}).get("uid") == uid or (teams.get("away") or {}).get("uid") == uid:
            uts = (m.get("time") or {}).get("uts")
            if isinstance(uts, (int, float)) and uts < ko_uts:
                mine.append(m)
    mine.sort(key=lambda m: (m.get("time") or {}).get("uts", 0), reverse=True)
    return mine[:limit]

# ---------------------------------------------------------------- load v1
print("Loading events.json ...", flush=True)
events = json.load(open(os.path.join(WORK, "early_events_enriched.json")))
print(f"  {len(events)} fixtures", flush=True)
msport = load_raw_json(os.path.join(WORK, "early_msport_comparison.json")) or {}

NON_GOAL_WORDS = ("corner", "shots", "fouls", "offsides", "bookings", "card")
def has_non_goal_market(ev):
    names = []
    for m in (ev.get("odds") or {}).get("markets") or []:
        nm = (m.get("name") or "")
        low = nm.lower()
        if "player" in low:
            continue  # player props are not team-rate markets
        if any(w in low for w in NON_GOAL_WORDS):
            names.append(nm)
    return names

for ev in events:
    ev["_nongoal_markets"] = sorted(set(has_non_goal_market(ev)))
    ev["_has_corner"] = any("corner" in n.lower() for n in ev["_nongoal_markets"])
target = [ev for ev in events if ev["_nongoal_markets"]]
print(f"  target fixtures (team corner/shots/fouls/offsides/bookings market): {len(target)}", flush=True)
print(f"    of which with a corner market: {sum(1 for e in target if e['_has_corner'])}", flush=True)

# season fixtures per event (cached in events.json)
def season_matches(ev):
    try:
        return (ev["stats"].get("stats_season_fixtures") or [{}])[0]["data"].get("matches") or []
    except Exception:
        return []

# FotMob cached team pages: injuries from squad members
fotmob_injuries = {}  # norm name -> {"players": [...], "source":..., "retrieved_at":...}
import glob as _glob
for path in _glob.glob(os.path.join(RAW, "fotmob", "team_*.json")):
    try:
        j = json.load(open(path))
    except Exception:
        continue
    det = j.get("details") or {}
    name = det.get("name")
    if not name:
        continue
    sq = j.get("squad") or {}
    lst = sq.get("squad") if isinstance(sq, dict) else sq
    players = []
    if isinstance(lst, list):
        for grp in lst:
            if not isinstance(grp, dict):
                continue
            for m in grp.get("members") or []:
                if not isinstance(m, dict):
                    continue
                inj = m.get("injury")
                if inj:
                    players.append({
                        "player": m.get("name"),
                        "injury": inj if isinstance(inj, dict) else {"detail": str(inj)},
                        "expected_return": (inj.get("expectedReturn") if isinstance(inj, dict) else None),
                        "position": ((m.get("role") or {}).get("fallback") if isinstance(m.get("role"), dict) else None),
                    })
    fotmob_injuries[norm(name)] = players
print(f"  FotMob cached team pages with >=1 injured player: "
      f"{sum(1 for v in fotmob_injuries.values() if v)} (of {len(fotmob_injuries)} team pages)", flush=True)

# ---------------------------------------------------------------- (a/b) collect match ids
# last 5 (stats) and last 10 (timelines) played matches per team, target fixtures only
need_stats = {}     # match_id -> {"season_id":..., "fixtures": [...eventIds]}
need_timeline = {}
per_fixture_last = {}  # eventId -> {"home": {"last5": [...ids], "last10": [...]}, "away": {...}}
for ev in target:
    ko_uts = parse_ko(ev["kickoff_wat"]).timestamp()
    matches = season_matches(ev)
    ids = (ev.get("stats") or {}).get("ids") or {}
    entry = {}
    for side, uid in (("home", ids.get("home_uid")), ("away", ids.get("away_uid"))):
        if not isinstance(uid, int):
            entry[side] = {"last5": [], "last10": [], "uid": uid}
            continue
        l5 = last_played(matches, uid, ko_uts, 5)
        l10 = last_played(matches, uid, ko_uts, 10)
        entry[side] = {"last5": [m["_id"] for m in l5], "last10": [m["_id"] for m in l10], "uid": uid}
        for m in l5:
            need_stats.setdefault(m["_id"], {"season_id": m.get("_seasonid")})
        for m in l10:
            need_timeline.setdefault(m["_id"], {"season_id": m.get("_seasonid")})
    per_fixture_last[ev["eventId"]] = entry
print(f"  unique match_statistics ids needed: {len(need_stats)}", flush=True)
print(f"  unique timeline ids needed: {len(need_timeline)}", flush=True)

# F-335: side identification repair. 12 Dec root cause: a run-folder OOM
# compacting of match_statistics/timeline docs dropped match.teams, so every
# per_match row failed "team side not identified" (5,972) and matches_with_data
# was 0 slate-wide while corner data existed. Compacting now retains slim team
# uids; identification normalises uid types and falls back to the
# season-fixtures record; failures are counted loudly in coverage.
_side_id_stats = {"identified": 0, "season_fallback": 0, "failed": 0}

def _norm_uid(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None

def _slim_teams(teams):
    out = {}
    for s in ("home", "away"):
        t = (teams or {}).get(s) or {}
        out[s] = {"uid": t.get("uid"), "_id": t.get("_id"), "name": t.get("name")}
    return out

def _compact_stats_doc(data):
    if not isinstance(data, dict):
        return data
    m = data.get("match") or {}
    return {"statistics": data.get("statistics"),
            "match": {"_seasonid": m.get("_seasonid"), "_id": m.get("_id"),
                      "cards": m.get("cards"), "teams": _slim_teams(m.get("teams"))}}

def _compact_timeline_doc(data):
    if not isinstance(data, dict):
        return data
    m = data.get("match") or {}
    return {"match": {"_id": m.get("_id"), "teams": _slim_teams(m.get("teams"))},
            "events": [{"type": e.get("type"), "team": e.get("team"), "time": e.get("time")}
                       for e in (data.get("events") or []) if isinstance(e, dict)]}

def _identify_side(data, uid, season_teams_by_id=None, mid=None):
    """home/away for uid in a past match: stats/timeline match.teams first
    (uid type-normalised), then the season-fixtures record for mid."""
    want = _norm_uid(uid)
    if want is None:
        _side_id_stats["failed"] += 1
        return None
    teams = ((data or {}).get("match") or {}).get("teams") or {}
    for s in ("home", "away"):
        if _norm_uid((teams.get(s) or {}).get("uid")) == want:
            _side_id_stats["identified"] += 1
            return s
    if season_teams_by_id and mid is not None:
        steams = season_teams_by_id.get(mid) or season_teams_by_id.get(_norm_uid(mid)) or {}
        for s in ("home", "away"):
            if _norm_uid((steams.get(s) or {}).get("uid")) == want:
                _side_id_stats["season_fallback"] += 1
                return s
    _side_id_stats["failed"] += 1
    return None

def _season_teams_by_id(ev):
    out = {}
    for m in season_matches(ev):
        if isinstance(m, dict) and m.get("_id") is not None:
            out[m["_id"]] = m.get("teams") or {}
    return out

def gismo_cached(kind, mid, counters):
    """Fetch one gismo doc, cached forever under raw/gismo/. Returns doc[0].data or None."""
    fname = f"{kind}_{mid}.json"
    path = os.path.join(GISMO_DIR, fname)
    cached = load_raw_json(path)
    if cached and isinstance(cached, dict) and cached.get("doc"):
        doc = cached["doc"]
        if isinstance(doc, list) and doc and isinstance(doc[0], dict) and doc[0].get("_doc") != "exception":
            counters["cache_hit"] += 1
            return doc[0].get("data")
        if isinstance(doc, dict) and doc.get("_doc") == "exception":
            counters["cache_hit"] += 1
            return None
        # cached but unusable shape: refetch
    query = f"{kind}/{mid}" if kind == "match_statistics" else f"stats_match_timeline/{mid}"
    js = fetch_json(GISMO.format(query), timeout=25)
    if not js or not isinstance(js, dict) or not js.get("doc"):
        counters["failed"] += 1
        note(f"{kind}/{mid}: no usable response")
        return None
    try:
        with open(path, "w") as f:
            json.dump(js, f)
    except OSError as e:
        note(f"{kind}/{mid}: cache write failed: {e}")
    doc = js["doc"]
    if isinstance(doc, list) and doc and isinstance(doc[0], dict):
        if doc[0].get("_doc") == "exception" or (doc[0].get("data") or {}).get("_doc") == "exception":
            counters["exception_doc"] += 1
            counters["fetched"] += 1
            return None
        counters["fetched"] += 1
        return doc[0].get("data")
    if isinstance(doc, dict) and doc.get("_doc") == "exception":
        counters["exception_doc"] += 1
        counters["fetched"] += 1
        return None
    counters["fetched"] += 1
    return doc if isinstance(doc, dict) else None

_step_begin("match_statistics")  # D-28: step reported by name in early_enrichment_summary.json
print("Fetching match_statistics ...", flush=True)
stats_by_id = {}
for i, mid in enumerate(sorted(need_stats)):
    if not isinstance(mid, int) or mid <= 0:
        stats_calls["failed"] += 1
        note(f"match_statistics/{mid}: invalid match id, skipped")
        continue
    stats_by_id[mid] = _compact_stats_doc(gismo_cached("match_statistics", mid, stats_calls))
    if (i + 1) % 100 == 0:
        print(f"  stats {i+1}/{len(need_stats)} fetched={stats_calls['fetched']} "
              f"cache={stats_calls['cache_hit']} failed={stats_calls['failed']}", flush=True)
print(f"  match_statistics done: fetched={stats_calls['fetched']} cache_hit={stats_calls['cache_hit']} "
      f"failed={stats_calls['failed']} exception_docs={stats_calls['exception_doc']}", flush=True)
_step_end("match_statistics", _fetch_step_status(stats_calls, len(need_stats)),
          detail=dict(stats_calls, needed=len(need_stats)),
          note_text="nothing to fetch" if len(need_stats) == 0 else None)

_step_begin("match_timeline")  # D-28
print("Fetching timelines ...", flush=True)
timeline_by_id = {}
for i, mid in enumerate(sorted(need_timeline)):
    if not isinstance(mid, int) or mid <= 0:
        timeline_calls["failed"] += 1
        note(f"timeline/{mid}: invalid match id, skipped")
        continue
    timeline_by_id[mid] = _compact_timeline_doc(gismo_cached("timeline", mid, timeline_calls))
    if (i + 1) % 100 == 0:
        print(f"  timelines {i+1}/{len(need_timeline)} fetched={timeline_calls['fetched']} "
              f"cache={timeline_calls['cache_hit']} failed={timeline_calls['failed']}", flush=True)
print(f"  timelines done: fetched={timeline_calls['fetched']} cache_hit={timeline_calls['cache_hit']} "
      f"failed={timeline_calls['failed']} exception_docs={timeline_calls['exception_doc']}", flush=True)
_step_end("match_timeline", _fetch_step_status(timeline_calls, len(need_timeline)),
          detail=dict(timeline_calls, needed=len(need_timeline)),
          note_text="nothing to fetch" if len(need_timeline) == 0 else None)

# ---------------------------------------------------------------- parse match_statistics
STAT_NAMES = {
    "corners": "Corner kicks",
    "shots_on_target": "Shots on target",
    "shots_off_target": "Shots off target",
    "shots_blocked": "Shots blocked",
    "goal_attempts": "Goal attempts",
    "fouls": "Fouls",
    "offsides": "Offsides",
    "yellow_cards": "Yellow cards",
    "yellow_red_cards": "Yellow/red cards",
    "red_cards": "Red cards",
    "possession": "Ball possession",
    "free_kicks": "Free kicks",
    "saves": "Saves",
    "throw_ins": "Throw-ins",
    "goal_kicks": "Goal kicks",
    "substitutions": "Substitutions",
    "penalties": "Penalties",
}

def parse_stats_doc(data):
    """-> {"home": {family: value}, "away": {...}, "season_id": int, "match_id": int} or None."""
    if not isinstance(data, dict):
        return None
    st = data.get("statistics") or {}
    values = st.get("values") or {}
    by_name = {}
    for v in values.values():
        if isinstance(v, dict) and v.get("name") and v.get("name") not in by_name:
            by_name[v["name"]] = v.get("value") or {}
    out = {"home": {}, "away": {}, "season_id": (data.get("match") or {}).get("_seasonid"),
           "match_id": (data.get("match") or {}).get("_id")}
    for fam, nm in STAT_NAMES.items():
        val = by_name.get(nm) or {}
        for side in ("home", "away"):
            x = val.get(side)
            out[side][fam] = float(x) if isinstance(x, (int, float)) else None
    # fallback: yellow/red from match.cards if statistics block lacks them
    cards = (data.get("match") or {}).get("cards") or {}
    for side in ("home", "away"):
        c = cards.get(side) or {}
        if out[side]["yellow_cards"] is None and isinstance(c.get("yellow_count"), (int, float)):
            out[side]["yellow_cards"] = float(c["yellow_count"])
        if out[side]["red_cards"] is None and isinstance(c.get("red_count"), (int, float)):
            out[side]["red_cards"] = float(c["red_count"])
    return out

parsed_stats = {}
for mid, data in stats_by_id.items():
    p = parse_stats_doc(data)
    if p is not None:
        parsed_stats[mid] = p

# ---------------------------------------------------------------- parse timelines
BANDS = ["0-15", "16-30", "31-45+", "46-60", "61-75", "76-90+"]

def band_of(minute):
    if minute is None:
        return None
    if minute <= 15:
        return "0-15"
    if minute <= 30:
        return "16-30"
    if minute <= 45:
        return "31-45+"
    if minute <= 60:
        return "46-60"
    if minute <= 75:
        return "61-75"
    return "76-90+"

def parse_timeline_doc(data):
    """-> {"events": [...], "corners": {"home": n, "away": n}, "corners_1h": {...},
            "shots_on_target": {...}, "shots_off_target": {...}, "shots_blocked": {...},
            "offsides": {...}, "cards": {...}, "freekicks": {...},
            "goals": [{"minute": int, "team": "home"/"away"}]} or None."""
    if not isinstance(data, dict):
        return None
    evs = data.get("events") or []
    out = {"n_events": len(evs),
           "corners": {"home": 0, "away": 0}, "corners_1h": {"home": 0, "away": 0},
           "corners_2h": {"home": 0, "away": 0},
           "shots_on_target": {"home": 0, "away": 0}, "shots_off_target": {"home": 0, "away": 0},
           "shots_blocked": {"home": 0, "away": 0}, "offsides": {"home": 0, "away": 0},
           "cards": {"home": 0, "away": 0}, "freekicks": {"home": 0, "away": 0},
           "goals": []}
    for e in evs:
        if not isinstance(e, dict):
            continue
        t = e.get("type")
        team = e.get("team")
        if team not in ("home", "away"):
            continue
        minute = e.get("time")
        minute = minute if isinstance(minute, int) and minute >= 0 else None
        if t == "corner":
            out["corners"][team] += 1
            if minute is not None and minute <= 45:
                out["corners_1h"][team] += 1
            elif minute is not None:
                out["corners_2h"][team] += 1
        elif t == "shotontarget":
            out["shots_on_target"][team] += 1
        elif t == "shotofftarget":
            out["shots_off_target"][team] += 1
        elif t == "shotblocked":
            out["shots_blocked"][team] += 1
        elif t == "offside":
            out["offsides"][team] += 1
        elif t == "card":
            out["cards"][team] += 1
        elif t == "freekick":
            out["freekicks"][team] += 1
        elif t == "goal":
            out["goals"].append({"minute": minute, "team": team})
    return out

parsed_timeline = {}
for mid, data in timeline_by_id.items():
    p = parse_timeline_doc(data)
    if p is not None:
        parsed_timeline[mid] = p

# cross-check: timeline counts vs match_statistics counts, per match
# A family is "suspect" for a match when the timeline contradicts a zero (or
# near-zero) stats value: stats says 0 but the timeline saw the event.
# Suspect family values are excluded from that match's aggregation.
CROSSCHECK_FAMILIES = [
    ("corners", "corners"), ("shots_on_target", "shots_on_target"),
    ("shots_off_target", "shots_off_target"), ("shots_blocked", "shots_blocked"),
    ("offsides", "offsides"), ("cards_total", "cards"),
]
crosscheck = {"matches_compared": 0, "agree": Counter(), "disagree": Counter(),
              "suspect_excluded": Counter()}
suspect = {}  # match_id -> set of stat families excluded
for mid in sorted(set(parsed_stats) & set(parsed_timeline)):
    st = parsed_stats[mid]
    tl = parsed_timeline[mid]
    crosscheck["matches_compared"] += 1
    excl = set()
    for stat_fam, tl_fam in CROSSCHECK_FAMILIES:
        for side in ("home", "away"):
            if stat_fam == "cards_total":
                sv = (st[side].get("yellow_cards") or 0) + (st[side].get("red_cards") or 0)
            else:
                sv = st[side].get(stat_fam)
            tv = tl[tl_fam][side]
            if sv is None:
                continue
            if sv == tv:
                crosscheck["agree"][stat_fam] += 1
            else:
                crosscheck["disagree"][stat_fam] += 1
                # only exclude when stats read 0 (or missing) while timeline saw events:
                # the probe's "0s with suspicion" case
                if sv == 0 and tv > 0:
                    excl.add(stat_fam)
    # fouls: no foul events in timelines; freekicks are the proxy - if stats
    # fouls==0 but >=5 freekicks were taken by that side, treat fouls as suspect
    for side in ("home", "away"):
        if st[side].get("fouls") == 0 and tl["freekicks"][side] >= 5:
            excl.add("fouls")
    if excl:
        suspect[mid] = excl
        for f in excl:
            crosscheck["suspect_excluded"][f] += 1
print(f"  cross-check: {crosscheck['matches_compared']} matches with both stats+timeline; "
      f"suspect exclusions: {dict(crosscheck['suspect_excluded'])}", flush=True)

# league (season) means from the fetched match_statistics population, per season
season_sums = defaultdict(lambda: defaultdict(lambda: [0.0, 0]))
for mid, st in parsed_stats.items():
    sid = st.get("season_id")
    if sid is None:
        continue
    for side in ("home", "away"):
        for fam in STAT_NAMES:
            v = st[side].get(fam)
            if isinstance(v, (int, float)):
                season_sums[sid][fam][0] += v
                season_sums[sid][fam][1] += 1
season_mean = {}
for sid, fams in season_sums.items():
    season_mean[sid] = {f: (s[0] / s[1] if s[1] else None) for f, s in fams.items()}
global_mean = {}
for fam in STAT_NAMES:
    tot = sum(season_sums[s][fam][0] for s in season_sums)
    cnt = sum(season_sums[s][fam][1] for s in season_sums)
    global_mean[fam] = tot / cnt if cnt else None
print(f"  league-mean priors computed for {len(season_mean)} seasons", flush=True)

# ---------------------------------------------------------------- aggregate per-team last-5 rates
def shrink(raw_avg, n, prior, target_n=5):
    """Shrink a thin-sample average toward the league mean. n>=5 -> raw."""
    if raw_avg is None or n == 0:
        return None
    if prior is None:
        return round(raw_avg, 2)
    if n >= target_n:
        return round(raw_avg, 2)
    return round((n * raw_avg + (target_n - n) * prior) / target_n, 2)



def team_rates(ev, side):
    """Last-5 non-goal rates for one team in one fixture, from match_statistics."""
    entry = per_fixture_last.get(ev["eventId"], {}).get(side, {})
    last5 = entry.get("last5", [])
    uid = entry.get("uid")
    _season_teams = _season_teams_by_id(ev)
    # which side was the team in each past match? (home/away flips)
    per_match = []
    for mid in last5:
        st = parsed_stats.get(mid)
        if st is None:
            per_match.append({"match_id": mid, "usable": False, "reason": "no match_statistics data"})
            continue
        tside = _identify_side(stats_by_id.get(mid), uid, _season_teams, mid)
        if tside is None:
            per_match.append({"match_id": mid, "usable": False, "reason": "team side not identified"})
            continue
        oside = "away" if tside == "home" else "home"
        excl = suspect.get(mid, set())
        row = {"match_id": mid, "usable": True, "team_side": tside,
               "excluded_families": sorted(excl)}
        for fam in STAT_NAMES:
            if fam in excl:
                row[fam + "_for"] = None
            else:
                row[fam + "_for"] = st[tside].get(fam)
            if fam in excl:
                row[fam + "_against"] = None
            else:
                row[fam + "_against"] = st[oside].get(fam)
        row["total_corners"] = ((row.get("corners_for") or 0) + (row.get("corners_against") or 0)
                                if row.get("corners_for") is not None and row.get("corners_against") is not None else None)
        per_match.append(row)
    usable = [r for r in per_match if r["usable"]]
    n = len(usable)
    # league prior: the fixture's season id
    sid = (ev.get("stats") or {}).get("ids", {}).get("season_id")
    priors = season_mean.get(sid, {}) if isinstance(sid, int) else {}
    out = {"team": ev["home"] if side == "home" else ev["away"],
           "uid": uid, "matches_considered": len(last5), "matches_with_data": n,
           "match_ids": last5, "per_match": per_match, "status": None}
    if n == 0:
        out["status"] = "Insufficient sample - no usable match_statistics in last 5"
        return out
    out["status"] = "Verified" if n >= 5 else "Insufficient sample - shrunk to league mean"
    for fam in ("corners", "shots_on_target", "shots_off_target", "shots_blocked",
                "goal_attempts", "fouls", "offsides", "yellow_cards", "red_cards",
                "possession", "free_kicks"):
        fors = [r[fam + "_for"] for r in usable if r.get(fam + "_for") is not None]
        ags = [r[fam + "_against"] for r in usable if r.get(fam + "_against") is not None]
        raw_for = sum(fors) / len(fors) if fors else None
        raw_ags = sum(ags) / len(ags) if ags else None
        prior = priors.get(fam, global_mean.get(fam))
        out[fam] = {"for_avg_raw": round(raw_for, 2) if raw_for is not None else None,
                    "for_avg": shrink(raw_for, len(fors), prior),
                    "for_n": len(fors),
                    "against_avg_raw": round(raw_ags, 2) if raw_ags is not None else None,
                    "against_avg": shrink(raw_ags, len(ags), prior),
                    "against_n": len(ags),
                    "league_mean_prior": round(prior, 2) if prior is not None else None}
    # combined expected corners + total-corners hit rates
    totals = [r["total_corners"] for r in usable if r.get("total_corners") is not None]
    if totals:
        cf = out["corners"]["for_avg"]
        ca = out["corners"]["against_avg"]
        out["combined_expected_corners"] = round(cf + ca, 2) if cf is not None and ca is not None else None
        out["total_corners_hit_rates"] = {
            f"over_{line}": round(100.0 * sum(1 for t in totals if t > line) / len(totals), 1)
            for line in (8.5, 9.5, 10.5, 11.5)}
        out["total_corners_n"] = len(totals)
        out["total_corners_avg"] = round(sum(totals) / len(totals), 2)
    # total cards / total shots derived
    y = out["yellow_cards"]["for_avg"]
    r_ = out["red_cards"]["for_avg"]
    out["total_cards_for_avg"] = round(y + r_, 2) if y is not None and r_ is not None else None
    sot = out["shots_on_target"]["for_avg"]
    soff = out["shots_off_target"]["for_avg"]
    blk = out["shots_blocked"]["for_avg"]
    out["total_shots_for_avg"] = round(sum(v for v in (sot, soff, blk) if v is not None), 2) \
        if any(v is not None for v in (sot, soff, blk)) else None
    return out

def team_goal_timing(ev, side):
    """Goal timing by 15-minute band from timelines (last 10), per team."""
    entry = per_fixture_last.get(ev["eventId"], {}).get(side, {})
    last10 = entry.get("last10", [])
    uid = entry.get("uid")
    _season_teams = _season_teams_by_id(ev)
    bands = {b: 0 for b in BANDS}
    bands_conceded = {b: 0 for b in BANDS}
    first_scored, first_conceded = [], []
    goals_for = goals_against = 0
    matches_with_data = 0
    corners_1h_for, corners_1h_against = [], []
    for mid in last10:
        tl = parsed_timeline.get(mid)
        if tl is None:
            continue
        tside = _identify_side(timeline_by_id.get(mid), uid, _season_teams, mid)
        if tside is None:
            continue
        matches_with_data += 1
        oside = "away" if tside == "home" else "home"
        scored_here, conceded_here = [], []
        for g in tl["goals"]:
            if g.get("minute") is None:
                continue
            b = band_of(g["minute"])
            if g["team"] == tside:
                bands[b] += 1
                goals_for += 1
                scored_here.append(g["minute"])
            elif g["team"] == oside:
                bands_conceded[b] += 1
                goals_against += 1
                conceded_here.append(g["minute"])
        if scored_here:
            first_scored.append(min(scored_here))
        if conceded_here:
            first_conceded.append(min(conceded_here))
        corners_1h_for.append(tl["corners_1h"][tside])
        corners_1h_against.append(tl["corners_1h"][oside])
    n = matches_with_data
    return {
        "team": ev["home"] if side == "home" else ev["away"],
        "matches_with_data": n, "matches_considered": len(last10),
        "goals_scored_by_band": bands, "goals_conceded_by_band": bands_conceded,
        "goals_scored_total": goals_for, "goals_conceded_total": goals_against,
        "avg_minute_first_goal_scored": round(sum(first_scored) / len(first_scored), 1) if first_scored else None,
        "avg_minute_first_goal_conceded": round(sum(first_conceded) / len(first_conceded), 1) if first_conceded else None,
        "matches_with_a_goal_scored": len(first_scored),
        "matches_with_a_goal_conceded": len(first_conceded),
        "corners_1h_for_avg": round(sum(corners_1h_for) / len(corners_1h_for), 2) if corners_1h_for else None,
        "corners_1h_against_avg": round(sum(corners_1h_against) / len(corners_1h_against), 2) if corners_1h_against else None,
        "status": "Verified" if n >= 5 else ("Insufficient sample - fewer than 5 timelines" if n else "Not publicly available - no timeline data"),
        "source": "sportradar gismo stats_match_timeline",
        "retrieved_at": RUN_TS,
    }

# halves goal split from season fixtures (no new calls) - available for ALL fixtures
def halves_split(ev, side):
    ids = (ev.get("stats") or {}).get("ids") or {}
    uid = ids.get("home_uid" if side == "home" else "away_uid")
    ko_uts = parse_ko(ev["kickoff_wat"]).timestamp()
    mine = last_played(season_matches(ev), uid, ko_uts, 10) if isinstance(uid, int) else []
    p1_for = p1_ags = p2_for = p2_ags = 0
    # D-18 (10 Dec 2026): count matches in which at least one half had
    # 2+ TOTAL goals (either team: 1H total h1+a1, 2H total
    # (fh-h1)+(fa-a1)) — the measured Both Halves Under 1.5 "No" rate.
    k = 0
    n = 0
    for m in mine:
        periods = m.get("periods") or {}
        ft = periods.get("ft") or {}
        p1 = periods.get("p1") or {}
        if ft.get("home") is None or p1.get("home") is None:
            continue
        is_home = (m.get("teams") or {}).get("home", {}).get("uid") == uid
        fh, fa = ft["home"], ft["away"]
        h1, a1 = p1["home"], p1["away"]
        gf1 = h1 if is_home else a1
        ga1 = a1 if is_home else h1
        p1_for += gf1
        p1_ags += ga1
        p2_for += (fh if is_home else fa) - gf1
        p2_ags += (fa if is_home else fh) - ga1
        if h1 + a1 >= 2 or (fh - h1) + (fa - a1) >= 2:
            k += 1
        n += 1
    if not n:
        return {"matches": 0, "avg_1h_goals_for": None, "avg_2h_goals_for": None,
                "avg_1h_goals_against": None, "avg_2h_goals_against": None,
                "two_plus_goal_half_matches": 0,
                "status": "Not publicly available - no played matches in season file"}
    return {"matches": n,
            "two_plus_goal_half_matches": k,
            "avg_1h_goals_for": round(p1_for / n, 2), "avg_2h_goals_for": round(p2_for / n, 2),
            "avg_1h_goals_against": round(p1_ags / n, 2), "avg_2h_goals_against": round(p2_ags / n, 2),
            "status": "Verified"}

# ---------------------------------------------------------------- distill additions (d)
IGNORED_UTS_FAMILIES = ("ball_possession", "cards_given", "freekicks", "offside",
                        "shots_blocked", "shots_hit_woodwork", "yellowred_cards",
                        "penalty_success_count", "penalty_fail_count")

def season_goals_per_match(unique_entry):
    """Season goals-scored average from one stats_season_uniqueteamstats
    team entry (F-230: the attacking block never wrote this key, so every
    season lambda was None slate-wide and the split fell back to
    halves-only data). Returns the average or None; never invents one."""
    if not isinstance(unique_entry, dict):
        return None
    v = unique_entry.get("goals_scored") or {}
    return v.get("average") if isinstance(v, dict) else None


def find_unique(ev, uid):
    try:
        docs = (ev["stats"] or {}).get("stats_season_uniqueteamstats") or []
        uts = docs[0]["data"]["stats"]["uniqueteams"]
        for v in uts.values():
            if v.get("uniqueteam", {}).get("_id") == uid:
                return v
    except Exception:
        return None
    return None

def find_table_row(ev, uid):
    try:
        for doc in (ev["stats"] or {}).get("stats_season_tables") or []:
            for table in doc["data"].get("tables", []):
                for r in table.get("tablerows") or []:
                    if r.get("team", {}).get("uid") == uid:
                        return r
    except Exception:
        return None
    return None

def table_splits(table_row):
    """Home/away table splits from stats_season_tables tablerows.

    Mirror of enrich_v2.table_splits: the venue-split fields below
    (F-344) read tsplits, which was never defined in this copy, so
    every early enrich run crashed with NameError."""
    if not isinstance(table_row, dict):
        return None
    try:
        def _ppg(pts, played):
            return round(pts / played, 2) if played else None
        return {
            "ppg_home": _ppg(table_row.get("pointsHome"), table_row.get("home")),
            "ppg_away": _ppg(table_row.get("pointsAway"), table_row.get("away")),
            "win_pct_home": round(100.0 * table_row["winHome"] / table_row["home"], 1)
                            if table_row.get("home") else None,
            "win_pct_away": round(100.0 * table_row["winAway"] / table_row["away"], 1)
                            if table_row.get("away") else None,
            "goal_diff_home": table_row.get("goalDiffHome"),
            "goal_diff_away": table_row.get("goalDiffAway"),
            "goals_for_home": table_row.get("goalsForHome"),
            "goals_for_away": table_row.get("goalsForAway"),
            "goals_against_home": table_row.get("goalsAgainstHome"),
            "goals_against_away": table_row.get("goalsAgainstAway"),
            "league_position_home": table_row.get("posHome"),
            "league_position_away": table_row.get("posAway"),
            "played_home": table_row.get("home"),
            "played_away": table_row.get("away"),
        }
    except Exception:
        return None

def distill_additions(ev):
    s = ev.get("stats") or {}
    ids = s.get("ids") or {}
    out = {"uniqueteamstats_extra": {}, "funfacts": [], "manager": {},
           "formation": {}, "xi_age": {}, "avg_squad_players": {}, "statscoverage": {}, "statscoverage_missing": [],
           "first_half_corner_markets": [], "next5": {}}
    # statscoverage
    try:
        sc = (s.get("match_info") or [{}])[0]["data"].get("statscoverage") or {}
        out["statscoverage"] = sc
        out["statscoverage_missing"] = sorted(k for k, v in sc.items() if not v)
    except Exception:
        pass
    # funfacts
    try:
        ff = (s.get("funfacts") or [{}])[0].get("data") or {}
        out["funfacts"] = ff.get("funfacts") or []
    except Exception:
        pass
    for side in ("home", "away"):
        uid = ids.get(f"{side}_uid")
        # ignored uniqueteamstats families (+ the ones distill already had, for cross-check)
        uq = find_unique(ev, uid) if uid else None
        extra = {}
        if uq:
            for k in IGNORED_UTS_FAMILIES:
                v = uq.get(k) or {}
                if isinstance(v, dict):
                    extra[k] = {"avg": v.get("average"), "total": v.get("total"),
                                "matches": v.get("matches")}
            # cross-check values (season averages) for the new rates
            for k in ("corner_kicks", "yellow_cards", "red_cards", "shots_on_goal",
                      "shots_off_goal", "offside", "cards_given"):
                v = uq.get(k) or {}
                if isinstance(v, dict) and "average" in v:
                    extra.setdefault("crosscheck_season_avg", {})[k] = {
                        "avg": v.get("average"), "matches": v.get("matches")}
        out["uniqueteamstats_extra"][side] = extra or None
        # manager
        try:
            ti = (s.get(f"team_info_{side}") or [{}])[0].get("data") or {}
            mgr = ti.get("manager") or {}
            out["manager"][side] = {"name": mgr.get("fullname") or mgr.get("name"),
                                    "id": mgr.get("_id")} if mgr else None
        except Exception:
            out["manager"][side] = None
        # formation + XI age + avg-squad players (audit fix 6,
        # 13 Dec 2026: players[] was acquired verbatim and dropped
        # here. Distilled to identity+position for the report only --
        # player markets are an explicit non-goal (market_register
        # NON_GOALS, no player model), so this never prices anything.)
        try:
            aq = (s.get(f"avg_squad_{side}") or [{}])[0].get("data") or {}
            if isinstance(aq, dict):
                out["formation"][side] = aq.get("formation")
                out["xi_age"][side] = aq.get("averagestartingxiage")
                out["avg_squad_players"][side] = [
                    {"name": p.get("fullname") or p.get("name"),
                     "position": (p.get("position") or {}).get("shortname")
                     or (p.get("position") or {}).get("name")}
                    for p in (aq.get("players") or [])
                    if isinstance(p, dict) and (p.get("name")
                                                 or p.get("fullname"))]
            else:
                out["formation"][side] = None
                out["xi_age"][side] = None
                out["avg_squad_players"][side] = []
        except Exception:
            out["formation"][side] = None
            out["xi_age"][side] = None
            out["avg_squad_players"][side] = []
        # next 5 (congestion context)
        try:
            nx = (s.get(f"next5_{side}") or [{}])[0].get("data") or {}
            matches = nx.get("matches") or nx.get("next") or []
            out["next5"][side] = [{"date": (m.get("time") or {}).get("date"),
                                   "home": ((m.get("teams") or {}).get("home") or {}).get("name"),
                                   "away": ((m.get("teams") or {}).get("away") or {}).get("name")}
                                  for m in matches[:5]] if isinstance(matches, list) else []
        except Exception:
            out["next5"][side] = []
    # 1st-half corner markets (curated in distill v2, previously dropped)
    for m in (ev.get("odds") or {}).get("markets") or []:
        nm = m.get("name") or ""
        if nm in ("1st Half - Home Total Corners", "1st Half - Away Total Corners",
                  "1st Half - Total Corners"):
            out["first_half_corner_markets"].append({"name": nm, "outcomes": m.get("outcomes") or {}})
    return out

def rest_days(ev, side):
    ids = (ev.get("stats") or {}).get("ids") or {}
    uid = ids.get("home_uid" if side == "home" else "away_uid")
    ko_uts = parse_ko(ev["kickoff_wat"]).timestamp()
    if not isinstance(uid, int):
        return None, None
    mine = last_played(season_matches(ev), uid, ko_uts, 1)
    if not mine:
        return None, None
    last_uts = (mine[0].get("time") or {}).get("uts")
    if not isinstance(last_uts, (int, float)):
        return None, None
    return round((ko_uts - last_uts) / 86400, 1), datetime.fromtimestamp(last_uts, tz=timezone.utc).strftime("%Y-%m-%d")

def gismo_injuries_for_team(ev, side):
    """Season injury list filtered to this team (uniqueteam._id == uid) and
    still missing on kickoff day (end date >= kickoff, or no end date)."""
    ids = (ev.get("stats") or {}).get("ids") or {}
    uid = ids.get("home_uid" if side == "home" else "away_uid")
    ko = parse_ko(ev["kickoff_wat"]).date()
    out = []
    try:
        inj = ((ev["stats"] or {}).get("stats_season_injuries") or [{}])[0].get("data") or []
    except Exception:
        inj = []
    for entry in inj if isinstance(inj, list) else []:
        if not isinstance(entry, dict):
            continue
        ut = entry.get("uniqueteam") or {}
        if ut.get("_id") != uid:
            continue
        st = entry.get("status") or {}
        end = (st.get("end") or {}).get("date")
        end_d = None
        if end:
            try:
                end_d = datetime.strptime(end, "%d/%m/%y").date()
            except ValueError:
                pass
        if end_d and end_d < ko:
            continue  # already returned before kickoff
        player = entry.get("player") or {}
        out.append({"player": player.get("fullname") or player.get("name"),
                    "position": ((player.get("position") or {}).get("name") if isinstance(player.get("position"), dict) else None),
                    "status": st.get("status") or st.get("name"),
                    "missing": st.get("missing"), "doubtful": st.get("doubtful"),
                    "start": (st.get("start") or {}).get("date"),
                    "end": end,
                    "comment": st.get("comment") or None})
    return out

def ou_summary(ev, uid):
    try:
        docs = (ev["stats"] or {}).get("stats_season_overunder") or []
        st = docs[0]["data"]["stats"]
        for v in st.values():
            if v.get("team", {}).get("_id") == uid:
                return v
    except Exception:
        return None
    return None

def over_pct(ou, line, half="ft"):
    try:
        cell = ((ou.get("total") or {}).get(half) or {}).get(line) or {}
        o, u = cell.get("over", 0), cell.get("under", 0)
        return round(100.0 * o / (o + u), 1) if (o + u) else None
    except Exception:
        return None

# ---------------------------------------------------------------- (c) sportList validation
_step_begin("sportlist_validation")  # D-28
print("Fetching sportList ...", flush=True)
sportlist = fetch_json("https://www.sportybet.com/api/ng/factsCenter/sportList?productId=3", timeout=25)
sportlist_result = {"retrieved_at": RUN_TS, "source": "bookie:sportList",
                    "status": None, "football_event_size": None,
                    "tournaments_in_sportlist_not_in_sweep": [],
                    "sweep_leagues_not_in_sportlist": [],
                    "notes": []}
if sportlist and isinstance(sportlist, dict) and sportlist.get("bizCode") == 10000:
    with open(os.path.join(RAW, "sportlist_20261205.json"), "w") as f:
        json.dump(sportlist, f)
    football = None
    for sp in sportlist.get("data") or []:
        if (sp.get("id") or "") == "sr:sport:1":
            football = sp
    sl_tournaments = []  # (country, tournament name, eventSize)
    if football:
        sportlist_result["football_event_size"] = football.get("eventSize")
        for cat in football.get("categories") or []:
            for t in cat.get("tournaments") or []:
                sl_tournaments.append({"country": cat.get("name"), "tournament": t.get("name"),
                                       "tournament_id": t.get("id"), "event_size": t.get("eventSize")})
    sweep_leagues = sorted({ev["league"] for ev in events})
    sl_names = {t["tournament"] for t in sl_tournaments if (t.get("event_size") or 0) > 0}
    sportlist_result["tournaments_in_sportlist_not_in_sweep"] = [
        t for t in sl_tournaments if (t.get("event_size") or 0) > 0 and t["tournament"] not in sweep_leagues]
    sportlist_result["sweep_leagues_not_in_sportlist"] = [
        lg for lg in sweep_leagues if lg not in sl_names]
    sportlist_result["status"] = "Verified"
    sportlist_result["notes"].append(
        "sportList is a live snapshot at retrieval time (~03:00 WAT 1 Dec) and its "
        "eventSize counts ALL upcoming events per tournament, not just 1 Dec - so the "
        "96 tournaments in sportList but not in the sweep are expected (their events "
        "fall on other dates; sportList carries no per-date breakdown). The validation "
        "result is the other direction: 0 of the sweep's leagues are missing from "
        "sportList, i.e. the sweep saw every tournament that had 1 Dec events. "
        "Tournament matching is by name only - fixtures.json carries no tournament "
        "id, and names like 'Premier League' repeat across countries, so a name "
        "present anywhere in sportList counts as seen.")
    print(f"  sportList: football events={sportlist_result['football_event_size']}; "
          f"tournaments with events not in sweep={len(sportlist_result['tournaments_in_sportlist_not_in_sweep'])}; "
          f"sweep leagues not in sportList={len(sportlist_result['sweep_leagues_not_in_sportlist'])}", flush=True)
else:
    sportlist_result["status"] = "Failed - no usable sportList response"
    note("sportList: no usable response")
    print("  sportList FAILED", flush=True)
_step_end("sportlist_validation",
          "ok" if sportlist_result["status"] == "Verified" else "missing",
          detail={"status": sportlist_result["status"],
                  "football_event_size": sportlist_result["football_event_size"],
                  "sweep_leagues_not_in_sportlist":
                      len(sportlist_result["sweep_leagues_not_in_sportlist"])},
          note_text=None if sportlist_result["status"] == "Verified"
          else "no usable sportList response")

# ---------------------------------------------------------------- (e) per-fixture enrichment assembly
def val(value, source, status, retrieved_at=RUN_TS, note_text=None):
    d = {"value": value, "source": source, "retrieved_at": retrieved_at, "status": status}
    if note_text:
        d["note"] = note_text
    return d

NPA = "Not publicly available"
_step_begin("enrichment_standard")  # D-28
print("Assembling enrichment_v2.json ...", flush=True)
enrichment = {}
for ev in events:
    s = ev.get("stats") or {}
    ext = ev.get("external") or {}
    ids = s.get("ids") or {}
    ko_uts = parse_ko(ev["kickoff_wat"]).timestamp()
    rec = {"eventId": ev["eventId"], "home": ev["home"], "away": ev["away"],
           "league": ev["league"], "kickoff_wat": ev["kickoff_wat"],
           "has_non_goal_market": bool(ev["_nongoal_markets"]),
           "non_goal_markets": ev["_nongoal_markets"],
           "retrieved_at": RUN_TS}
    # --- non-goal rates + goal timing (target fixtures only, per spec a/b)
    if ev["eventId"] in per_fixture_last:
        rates = {}
        timing = {}
        for side in ("home", "away"):
            rates[side] = team_rates(ev, side)
            timing[side] = team_goal_timing(ev, side)
        # cross-check season averages vs last-5 (corners/cards/shots/offsides)
        add = distill_additions(ev)
        for side in ("home", "away"):
            cc = ((add["uniqueteamstats_extra"] or {}).get(side) or {}).get("crosscheck_season_avg") or {}
            r = rates[side]
            checks = {}
            tol = {"corner_kicks": 2.0, "yellow_cards": 1.5, "red_cards": 0.5,
                   "shots_on_goal": 2.0, "shots_off_goal": 3.0, "offside": 1.5, "cards_given": 1.5}
            fam_map = {"corner_kicks": "corners", "yellow_cards": "yellow_cards",
                       "red_cards": "red_cards", "shots_on_goal": "shots_on_target",
                       "shots_off_goal": "shots_off_target", "offside": "offsides",
                       "cards_given": None}
            for k, season in cc.items():
                rf = fam_map.get(k)
                if not rf or rf not in r or not isinstance(r[rf], dict):
                    continue
                last5 = r[rf].get("for_avg_raw")
                savg = season.get("avg")
                if last5 is None or savg is None:
                    continue
                diff = abs(last5 - savg)
                checks[k] = {"season_avg": savg, "season_matches": season.get("matches"),
                             "last5_avg_raw": last5, "abs_diff": round(diff, 2),
                             "status": "Conflicting" if diff > tol.get(k, 2.0) else "Verified"}
            r["season_crosscheck"] = checks
        rec["non_goal_rates"] = {"source": "sportradar gismo match_statistics (last 5 played matches)",
                                 "retrieved_at": RUN_TS, "home": rates["home"], "away": rates["away"]}
        rec["goal_timing"] = {"source": "sportradar gismo stats_match_timeline (last 10 played matches)",
                              "retrieved_at": RUN_TS, "home": timing["home"], "away": timing["away"]}
    else:
        rec["non_goal_rates"] = {"source": None, "retrieved_at": RUN_TS,
                                 "status": "Not acquired - fixture offers no corner/shots/fouls/offsides/bookings market",
                                 "home": None, "away": None}
        rec["goal_timing"] = {"source": "sportradar gismo stats_match_timeline (last 10 played matches)",
                              "retrieved_at": RUN_TS, "home": None, "away": None,
                              "status": "Not acquired - no non-goal market; halves split below is the fallback"}
    # halves goal split for every fixture (from cached season fixtures, no new calls)
    rec["goal_timing_halves"] = {side: halves_split(ev, side) for side in ("home", "away")}
    rec["goal_timing_halves"]["source"] = "sportradar gismo stats_season_fixtures (cached)"
    rec["goal_timing_halves"]["retrieved_at"] = RUN_TS
    # --- distill additions (d) for every fixture
    rec["distill_additions"] = distill_additions(ev)
    # --- Stats_to_acquire families (e)
    fam = {}
    # match performance
    mp = {}
    for side in ("home", "away"):
        uid = ids.get(f"{side}_uid")
        row = find_table_row(ev, uid) if uid else None
        ou = ou_summary(ev, uid) if uid else None
        tsplits = table_splits(row) if row else None
        rd, last_date = rest_days(ev, side)
        # form last 5 from gismo form doc
        form5 = None
        try:
            teams = (s.get("form") or [{}])[0]["data"]["teams"]
            fl = [x.get("type", "?") for x in teams[side].get("form", [])]
            form5 = "".join(fl[-5:])
        except Exception:
            pass
        # failed-to-score % over last 10 played
        fts = None
        mine = last_played(season_matches(ev), uid, ko_uts, 10) if isinstance(uid, int) else []
        if mine:
            scoreless = 0
            for m in mine:
                ft = (m.get("periods") or {}).get("ft") or {}
                is_h = (m.get("teams") or {}).get("home", {}).get("uid") == uid
                sc = ft.get("home") if is_h else ft.get("away")
                if sc == 0:
                    scoreless += 1
            fts = round(100.0 * scoreless / len(mine), 1)
        mp[side] = {
            "ppg": val(round(row["pointsTotal"] / row["total"], 2) if row and row.get("total") else None,
                       "sportradar gismo stats_season_tables",
                       "Verified" if row else NPA),
            "league_position": val(row.get("pos") if row else None,
                                  "sportradar gismo stats_season_tables",
                                  "Verified" if row else NPA),
            "points": val(row.get("pointsTotal") if row else None,
                          "sportradar gismo stats_season_tables",
                          "Verified" if row else NPA),
            "form_last5": val(form5, "sportradar gismo stats_match_form",
                              "Verified" if form5 else NPA),
            "rest_days": val(rd, "sportradar gismo stats_season_fixtures",
                            "Verified" if rd is not None else NPA,
                            note_text=f"last played {last_date}" if last_date else None),
            "over25_pct": val(over_pct(ou, "2.5") if ou else None,
                              "sportradar gismo stats_season_overunder",
                              "Verified" if ou else NPA),
            "over15_pct": val(over_pct(ou, "1.5") if ou else None,
                              "sportradar gismo stats_season_overunder",
                              "Verified" if ou else NPA),
            "over35_pct": val(over_pct(ou, "3.5") if ou else None,
                              "sportradar gismo stats_season_overunder",
                              "Verified" if ou else NPA),
            "played_home": val((tsplits or {}).get("played_home"), "sportradar gismo stats_season_tables (home split)", "Verified" if tsplits else NPA),
            "played_away": val((tsplits or {}).get("played_away"), "sportradar gismo stats_season_tables (away split)", "Verified" if tsplits else NPA),
            "goals_for_home": val((tsplits or {}).get("goals_for_home"), "sportradar gismo stats_season_tables (home split)", "Verified" if tsplits else NPA),
            "goals_against_home": val((tsplits or {}).get("goals_against_home"), "sportradar gismo stats_season_tables (home split)", "Verified" if tsplits else NPA),
            "goals_for_away": val((tsplits or {}).get("goals_for_away"), "sportradar gismo stats_season_tables (away split)", "Verified" if tsplits else NPA),
            "goals_against_away": val((tsplits or {}).get("goals_against_away"), "sportradar gismo stats_season_tables (away split)", "Verified" if tsplits else NPA),
            "clean_sheet_pct": val(
                round(100.0 * (((ou.get("conceded") or {}).get("ft") or {}).get("cleansheets") or 0) / (ou.get("matches") or 0), 1)
                if ou and ou.get("matches") else None,
                "sportradar gismo stats_season_overunder",
                "Verified" if ou else NPA),
            "failed_to_score_pct_last10": val(fts, "sportradar gismo stats_season_fixtures",
                                              "Verified" if fts is not None else NPA),
        }
    # H2H
    h2h = {"meetings": 0, "home_wins": 0, "draws": 0, "away_wins": 0, "avg_goals": None}
    try:
        hm = list(played_matches((s.get("h2h") or [{}])[0]["data"].get("matches") or []))
        tot = 0
        for m in hm:
            ft = m["periods"]["ft"]
            tot += ft["home"] + ft["away"]
            w = m["result"].get("winner")
            is_home = m["teams"]["home"].get("uid") == ids.get("home_uid")
            if w == "home":
                h2h["home_wins" if is_home else "away_wins"] += 1
            elif w == "away":
                h2h["away_wins" if is_home else "home_wins"] += 1
            else:
                h2h["draws"] += 1
        h2h["meetings"] = len(hm)
        h2h["avg_goals"] = round(tot / len(hm), 2) if hm else None
    except Exception:
        pass
    mp["h2h"] = val(h2h, "sportradar gismo stats_team_versusrecent",
                    "Verified" if h2h["meetings"] else NPA)
    rd_h = mp["home"]["rest_days"]["value"]
    rd_a = mp["away"]["rest_days"]["value"]
    mp["rest_day_differential"] = val(round(rd_h - rd_a, 1) if rd_h is not None and rd_a is not None else None,
                                      "sportradar gismo stats_season_fixtures",
                                      "Verified" if rd_h is not None and rd_a is not None else NPA)
    # strength of schedule last 5: mean opponent PPG from the table
    sos = {}
    for side in ("home", "away"):
        uid = ids.get(f"{side}_uid")
        mine = last_played(season_matches(ev), uid, ko_uts, 5) if isinstance(uid, int) else []
        opps = []
        for m in mine:
            teams = m.get("teams", {})
            opp_uid = (teams.get("away") or {}).get("uid") if (teams.get("home") or {}).get("uid") == uid else (teams.get("home") or {}).get("uid")
            orow = find_table_row(ev, opp_uid) if opp_uid else None
            if orow and orow.get("total"):
                opps.append(orow["pointsTotal"] / orow["total"])
        sos[side] = round(sum(opps) / len(opps), 2) if opps else None
    mp["strength_of_schedule_last5_opponent_ppg"] = {
        side: val(sos[side], "sportradar gismo stats_season_tables",
                  "Verified" if sos[side] is not None else NPA) for side in ("home", "away")}
    fam["match_performance"] = mp
    # attacking / defensive (xG from FotMob; advanced metrics NPA)
    fot = ext.get("fotmob") or {}
    fot_ts = fot.get("retrieved_at") or RUN_TS
    att, dfn = {}, {}
    for side in ("home", "away"):
        xg = fot.get(f"xg_{side}")
        att[side] = {
            # F-230: season attack input, restored — the gismo
            # stats_season_uniqueteamstats payload always carried
            # goals_scored.average, but this block never wrote the key,
            # so every season lambda was None slate-wide. Mirrors the
            # defensive goals_conceded_per_match entry below.
            "goals_scored_per_match": val(
                season_goals_per_match(find_unique(ev, ids.get(f"{side}_uid"))),
                "sportradar gismo stats_season_uniqueteamstats",
                "Verified" if find_unique(ev, ids.get(f"{side}_uid")) else NPA,
                note_text="Season average; thin sample in places (median 2 matches across slate)"),
            "xg": val((xg or {}).get("xg") if isinstance(xg, dict) else None,
                      "fotmob team table xG (season, current 2026/27)",
                      "Verified" if xg and (xg.get("xg") is not None) else NPA,
                      retrieved_at=fot_ts,
                      note_text="Season xG from FotMob league-table xG column; no per-match xG source keyless"),
            "npxg": val(None, "none", NPA,
                        note_text="No keyless source exposes npxG for this slate (Understat returns HTML not JSON; FBref no longer an xG source)"),
            "psxg": val(None, "none", NPA, note_text="No keyless source exposes PSxG for this slate"),
            "big_chances_created": val(None, "none", NPA, note_text="No keyless source exposes big chances for this slate"),
            "field_tilt_pct": val(None, "none", NPA, note_text="No keyless source exposes field tilt"),
            "ppda": val(None, "none", NPA, note_text="No keyless source exposes PPDA"),
            "set_piece_xg": val(None, "none", NPA, note_text="No keyless source exposes set-piece xG"),
            "progressive_passes_carries": val(None, "none", NPA, note_text="No keyless source exposes progressive actions"),
        }
        dfn[side] = {
            "xga": val((xg or {}).get("xg_conceded") if isinstance(xg, dict) else None,
                       "fotmob team table xG conceded (season, current 2026/27)",
                       "Verified" if xg and (xg.get("xg_conceded") is not None) else NPA,
                       retrieved_at=fot_ts),
            "goals_conceded_per_match": val(
                (lambda uq: (uq.get("goals_conceded") or {}).get("average") if uq else None)(
                    find_unique(ev, ids.get(f"{side}_uid"))),
                "sportradar gismo stats_season_uniqueteamstats",
                "Verified" if find_unique(ev, ids.get(f"{side}_uid")) else NPA,
                note_text="Season average; thin sample in places (median 2 matches across slate)"),
        }
    fam["attacking"] = att
    fam["defensive"] = dfn
    # squad availability: FotMob squad injuries (cached) + gismo season list
    sav = {}
    for side in ("home", "away"):
        fm_inj = fotmob_injuries.get(norm(ev[side])) or []
        gi_inj = gismo_injuries_for_team(ev, side)
        fm_names = {p["player"] for p in fm_inj}
        gi_names = {p["player"] for p in gi_inj}
        both = fm_names & gi_names
        sav[side] = {
            "confirmed_injuries_fotmob": val(fm_inj if fm_inj else None,
                                             "fotmob team squad (cached team page, retrieved 1 Dec 2026)",
                                             "Verified" if fm_inj else NPA,
                                             retrieved_at=fot_ts,
                                             note_text=f"{len(fm_inj)} injured player(s) listed; injury field is null for fit players"),
            "confirmed_injuries_gismo": val(gi_inj if gi_inj else None,
                                            "sportradar gismo stats_season_injuries (filtered by team + still missing on 1 Dec)",
                                            "Verified" if gi_inj else NPA,
                                            note_text="Season-level list; entries whose end date passed before kickoff excluded"),
            "injuries_crosscheck": val(
                {"in_both_sources": sorted(both), "fotmob_only": sorted(fm_names - gi_names),
                 "gismo_only": sorted(gi_names - fm_names)},
                "fotmob squad + gismo stats_season_injuries",
                "Verified" if (fm_inj or gi_inj) else NPA,
                note_text="Sources cover different populations (FotMob = current squad status; gismo = season missing-player list); disagreement is coverage, not conflict"),
            "confirmed_suspensions": val(None, "none", NPA,
                                         note_text="No keyless source exposes suspensions for this slate; API-Football (keyed) has no key in the workspace and Sportradar official API needs a trial signup (Peter's call)"),
            "doubtful_players": val([p for p in fm_inj if (p.get("expected_return") or "").lower() == "doubtful"] or None,
                                    "fotmob team squad",
                                    "Verified" if any((p.get("expected_return") or "").lower() == "doubtful" for p in fm_inj) else NPA,
                                    retrieved_at=fot_ts),
            "expected_returns": val([{"player": p["player"], "expected_return": p.get("expected_return")} for p in fm_inj if p.get("expected_return")] or None,
                                   "fotmob team squad", "Verified" if fm_inj else NPA, retrieved_at=fot_ts),
        }
    fam["squad_availability"] = sav
    # match context
    wx = (ext.get("weather") or {})
    wxv = wx.get("value") or {}
    fam["match_context"] = {
        "venue": val((s.get("stadium") or {}).get("name"), "sportradar gismo match_info",
                     "Verified" if (s.get("stadium") or {}).get("name") else NPA),
        "stadium_city_country": val(
            {"city": (s.get("stadium") or {}).get("city"), "country": (s.get("stadium") or {}).get("country"),
             "capacity": (s.get("stadium") or {}).get("capacity")},
            "sportradar gismo match_info", "Verified" if (s.get("stadium") or {}).get("city") else NPA),
        "weather": val(wxv if wxv else None,
                      wx.get("source") or "weather source not recorded",
                      "Verified" if wxv else NPA, retrieved_at=wx.get("retrieved_at") or RUN_TS,
                      note_text=(wxv.get("attribution") or wx.get("attribution")
                                 or "Forecast for kickoff hour")),
        "pitch_surface": val(None, "none", NPA, note_text="No keyless source exposes pitch surface/dimensions"),
        "pitch_dimensions": val(None, "none", NPA, note_text="No keyless source exposes pitch dimensions"),
        "altitude_m": val(wxv.get("elevation_m") if wxv else None,
                         (wx.get("source") or "weather") + " elevation",
                         "Verified" if wxv and wxv.get("elevation_m") is not None else NPA,
                         retrieved_at=wx.get("retrieved_at") or RUN_TS),
        "travel_distance": val(None, "none", NPA, note_text="Not computed - no team base coordinates in any source used"),
    }
    # tactical
    add = rec["distill_additions"]
    tac = {}
    for side in ("home", "away"):
        uq = find_unique(ev, ids.get(f"{side}_uid"))
        tac[side] = {
            "formation": val(add["formation"].get(side), "sportradar gismo stats_team_averagesquad",
                           "Verified" if add["formation"].get(side) else NPA),
            "xi_avg_age": val(add["xi_age"].get(side), "sportradar gismo stats_team_averagesquad",
                            "Verified" if add["xi_age"].get(side) is not None else NPA),
            "avg_squad_players": val(
                add.get("avg_squad_players", {}).get(side) or None,
                "sportradar gismo stats_team_averagesquad",
                "Verified" if add.get("avg_squad_players", {}).get(side) else NPA,
                note_text="Avg-squad identity+position only, report-only. "
                          "Player markets are an explicit non-goal "
                          "(no player-level model) and are not priced."),
            "manager": val((add["manager"].get(side) or {}).get("name") if add["manager"].get(side) else None,
                         "sportradar gismo stats_team_info",
                         "Verified" if add["manager"].get(side) else NPA),
            "possession_pct": val((uq.get("ball_possession") or {}).get("average") if uq else None,
                                  "sportradar gismo stats_season_uniqueteamstats",
                                  "Verified" if uq and (uq.get("ball_possession") or {}).get("average") is not None else NPA),
            "tactical_style": val(None, "none", NPA,
                                  note_text="No keyless source classifies tactical style (possession/direct/counter/press)"),
            "passing_accuracy_pct": val(None, "none", NPA, note_text="No keyless source exposes passing accuracy for this slate"),
            "pressing_intensity": val(None, "none", NPA, note_text="No keyless source exposes pressing metrics (PPDA/press success)"),
        }
    fam["tactical"] = tac
    # betting market
    mkt = {}
    x12 = None
    for m in (ev.get("odds") or {}).get("markets") or []:
        if (m.get("name") or "") == "1X2":
            x12 = m.get("outcomes") or {}
            break
    margin = None
    implied = None
    if x12:
        try:
            inv = {k: 1.0 / float(v) for k, v in x12.items() if v}
            margin = round(sum(inv.values()) - 1, 4)
            implied = {k: round(v / sum(inv.values()) * 100, 1) for k, v in inv.items()}
        except Exception:
            pass
    msp = msport.get(ev["eventId"]) or {}
    mkt = {
        "current_odds_1x2_bookie": val(x12, "bookie:event (Nigeria)",
                                         "Verified" if x12 else NPA,
                                         retrieved_at=(ev.get("odds") or {}).get("retrieved_at") or RUN_TS),
        "market_margin_vig_pct": val(round(margin * 100, 2) if margin is not None else None,
                                     "computed from Bookie 1X2 odds (sum 1/odds - 1)",
                                     "Verified" if margin is not None else NPA),
        "implied_probabilities_1x2_pct": val(implied, "computed from Bookie 1X2 odds",
                                            "Verified" if implied else NPA),
        "msport_1x2_comparison": val(msp.get("msport_1x2") if msp else None, "msport match/detail",
                                    "Verified" if msp and msp.get("msport_1x2") else NPA,
                                    note_text=f"MSport markets: {(msp.get('markets_count') if msp else None)}"),
        "opening_odds": val(None, "none", NPA, note_text="Only the current snapshot was fetched; no odds history was acquired in v1"),
        "closing_line_value": val(None, "none", NPA, note_text="No closing line acquired (matches not yet played at acquisition time)"),
        "market_movement": val(None, "none", NPA, note_text="No odds history acquired in v1"),
    }
    fam["betting_market"] = mkt
    # referee - attempted, not available
    sc = add["statscoverage"]
    fam["referee"] = {
        "referee": val(None, "none", NPA,
                       note_text="Referee identity: gismo match_info.data.referee where present, plus the stats_season_referees season roster (identity-only, no cards/game). Referee averages (cards/game) come from the livescore prep join where the prep resolved the referee."),
        "referee_coverage_flag_gismo": val(sc.get("referee") if sc else None,
                                           "sportradar gismo match_info.statscoverage",
                                           "Verified" if sc else NPA),
    }
    # Elo
    elo = ext.get("elo") or {}
    def elo_val(v):
        if isinstance(v, (int, float)):
            return v
        if isinstance(v, dict):
            for k in ("elo", "rating", "value"):
                if isinstance(v.get(k), (int, float)):
                    return v[k]
        return None
    fam["elo"] = {side: val(elo_val(elo.get(side)), "beyondelo",
                           "Verified" if elo_val(elo.get(side)) is not None else NPA,
                           retrieved_at=elo.get("retrieved_at") or RUN_TS)
                  for side in ("home", "away")}
    # Audit 14 Dec 2026: the Elo reliability meta (rd / is_ranked /
    # last_match_date / matched_name) travels beside the rating --
    # without it the selector cannot weight the blend honestly
    # (beyondELO has no games count) and elo_w stayed 0 everywhere.
    def elo_meta(v):
        if not isinstance(v, dict):
            return None
        meta = {k: v.get(k) for k in ("rd", "is_ranked", "rank",
                                      "last_match_date",
                                      "matched_name", "recorded_at")
                if v.get(k) is not None}
        return meta or None
    fam["elo_meta"] = {side: val(elo_meta(elo.get(side)), "beyondelo",
                                 "Verified" if elo_meta(elo.get(side)) else NPA,
                                 retrieved_at=elo.get("retrieved_at") or RUN_TS,
                                 note_text="rd = rating deviation (source uncertainty); "
                                           "selector weights the Elo blend by rd, "
                                           "zero at/above the 160 ranking threshold")
                       for side in ("home", "away")}
    rec["enrichment"] = fam
    rec["sources_used"] = (ev.get("sources_used") or []) + ["gismo:match_statistics", "gismo:stats_match_timeline",
                                                            "fotmob:squad", "msport:comparison"]
    enrichment[ev["eventId"]] = rec

atomic_write(os.path.join(WORK, "early_enrichment_v2.json"), enrichment)
print(f"  enrichment_v2.json written: {len(enrichment)} fixtures", flush=True)
_step_end("enrichment_standard", "ok", detail={"fixtures": len(enrichment)})
# D-28: the status is amended to partial in the summary section below if
# the F-230 condition holds (season attack absent slate-wide).

# ---------------------------------------------------------------- coverage_v2
_step_begin("coverage")  # D-28
print("Computing coverage_v2.json ...", flush=True)
N = len(events)
NT = len(target)

def cnt(fn, denom_events=events):
    return sum(1 for e in denom_events if fn(e))

def pct_of(c, n):
    return round(100.0 * c / n, 1) if n else 0.0

def enr(e, *path):
    d = enrichment.get(e["eventId"], {})
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d

cov_families = {}
# non-goal rates (target fixtures only; denominator 48, plus share of 180)
for fam_key, label in (("corners", "corners"), ("yellow_cards", "cards (yellow)"),
                       ("red_cards", "cards (red)"), ("shots_on_target", "shots on target"),
                       ("fouls", "fouls"), ("offsides", "offsides")):
    c5 = cnt(lambda e, fk=fam_key: bool(
        (enr(e, "non_goal_rates", "home") or {}).get(fk)
        and (enr(e, "non_goal_rates", "home") or {}).get(fk, {}).get("for_n", 0) >= 5
        and (enr(e, "non_goal_rates", "away") or {}).get(fk)
        and (enr(e, "non_goal_rates", "away") or {}).get(fk, {}).get("for_n", 0) >= 5), target)
    cany = cnt(lambda e, fk=fam_key: bool(
        (enr(e, "non_goal_rates", "home") or {}).get(fk)), target)
    cov_families[label] = {"count_both_teams_ge5_matches": c5, "of_target_fixtures": NT,
                           "pct_of_target": pct_of(c5, NT),
                           "count_any_data": cany, "pct_of_6": pct_of(c5, N),
                           "note": "Denominator is fixtures with the relevant market; the other "
                                   f"{N - NT} fixtures offer no such market, so no rate is acquirable/usable there."}
cov_families["corners_hit_rates"] = {
    "count": cnt(lambda e: bool((enr(e, "non_goal_rates", "home") or {}).get("total_corners_hit_rates")), target),
    "of_target_fixtures": NT, "pct_of_target": pct_of(
        cnt(lambda e: bool((enr(e, "non_goal_rates", "home") or {}).get("total_corners_hit_rates")), target), NT)}
cov_families["goal_timing_bands_15min"] = {
    "count": cnt(lambda e: ((enr(e, "goal_timing", "home") or {}).get("matches_with_data") or 0) >= 5, target),
    "of_target_fixtures": NT,
    "pct_of_target": pct_of(cnt(lambda e: ((enr(e, "goal_timing", "home") or {}).get("matches_with_data") or 0) >= 5, target), NT),
    "count_any_data": cnt(lambda e: ((enr(e, "goal_timing", "home") or {}).get("matches_with_data") or 0) > 0, target),
    "note": "Full 15-min bands come from timelines (target fixtures only). Halves split below covers all fixtures."}
cov_families["goal_timing_halves"] = {
    "count": cnt(lambda e: (enr(e, "goal_timing_halves", "home") or {}).get("matches", 0) > 0),
    "of_6": N, "pct_of_6": pct_of(cnt(lambda e: (enr(e, "goal_timing_halves", "home") or {}).get("matches", 0) > 0), N)}
cov_families["xg"] = {
    "count_any_team": cnt(lambda e: (enr(e, "enrichment", "attacking", "home", "xg", "value") is not None
                                     or enr(e, "enrichment", "attacking", "away", "xg", "value") is not None)),
    "count_both_teams": cnt(lambda e: (enr(e, "enrichment", "attacking", "home", "xg", "value") is not None
                                       and enr(e, "enrichment", "attacking", "away", "xg", "value") is not None)),
    "of_6": N,
    "pct_any_team": pct_of(cnt(lambda e: (enr(e, "enrichment", "attacking", "home", "xg", "value") is not None
                                          or enr(e, "enrichment", "attacking", "away", "xg", "value") is not None)), N)}
cov_families["season_goals_scored_per_match"] = {
    # F-230: the season attack input is a load-bearing model input.
    # Count fixtures where either team has a season goals-scored
    # average; the run fails below when the count is zero slate-wide.
    "count_any_team": cnt(lambda e: (enr(e, "enrichment", "attacking", "home", "goals_scored_per_match", "value") is not None
                                     or enr(e, "enrichment", "attacking", "away", "goals_scored_per_match", "value") is not None)),
    "count_both_teams": cnt(lambda e: (enr(e, "enrichment", "attacking", "home", "goals_scored_per_match", "value") is not None
                                       and enr(e, "enrichment", "attacking", "away", "goals_scored_per_match", "value") is not None)),
    "of_6": N,
    "pct_any_team": pct_of(cnt(lambda e: (enr(e, "enrichment", "attacking", "home", "goals_scored_per_match", "value") is not None
                                          or enr(e, "enrichment", "attacking", "away", "goals_scored_per_match", "value") is not None)), N)}
cov_families["injuries_fotmob_or_gismo"] = {
    "count_any_team": cnt(lambda e: bool(
        (enr(e, "enrichment", "squad_availability", "home", "confirmed_injuries_fotmob", "value")
         or enr(e, "enrichment", "squad_availability", "home", "confirmed_injuries_gismo", "value")
         or enr(e, "enrichment", "squad_availability", "away", "confirmed_injuries_fotmob", "value")
         or enr(e, "enrichment", "squad_availability", "away", "confirmed_injuries_gismo", "value")))),
    "of_6": N,
    "pct_any_team": pct_of(cnt(lambda e: bool(
        (enr(e, "enrichment", "squad_availability", "home", "confirmed_injuries_fotmob", "value")
         or enr(e, "enrichment", "squad_availability", "home", "confirmed_injuries_gismo", "value")
         or enr(e, "enrichment", "squad_availability", "away", "confirmed_injuries_fotmob", "value")
         or enr(e, "enrichment", "squad_availability", "away", "confirmed_injuries_gismo", "value")))), N),
    "note": "Fixture counts as covered if either team has >=1 listed injury in either source. "
            "Absence of a listing is not proof of a fully-fit squad - it means no injury was listed."}
cov_families["injuries_fotmob"] = {
    "count_any_team": cnt(lambda e: bool(
        enr(e, "enrichment", "squad_availability", "home", "confirmed_injuries_fotmob", "value")
        or enr(e, "enrichment", "squad_availability", "away", "confirmed_injuries_fotmob", "value"))),
    "of_6": N,
    "pct_any_team": pct_of(cnt(lambda e: bool(
        enr(e, "enrichment", "squad_availability", "home", "confirmed_injuries_fotmob", "value")
        or enr(e, "enrichment", "squad_availability", "away", "confirmed_injuries_fotmob", "value"))), N)}
cov_families["referee"] = {"count": 0, "of_6": N, "pct_of_6": 0.0,
                           "note": "Not publicly available - see enrichment[].enrichment.referee.referee.note. "
                                   "referee identity via gismo match_info/season roster (identity-only); averages via the livescore prep join."}
cov_families["weather"] = {
    "count": cnt(lambda e: enr(e, "enrichment", "match_context", "weather", "value") is not None),
    "of_6": N, "pct_of_6": pct_of(cnt(lambda e: enr(e, "enrichment", "match_context", "weather", "value") is not None), N)}
cov_families["elo"] = {
    "count_any_team": cnt(lambda e: (enr(e, "enrichment", "elo", "home", "value") is not None
                                     or enr(e, "enrichment", "elo", "away", "value") is not None)),
    "of_6": N,
    "pct_any_team": pct_of(cnt(lambda e: (enr(e, "enrichment", "elo", "home", "value") is not None
                                          or enr(e, "enrichment", "elo", "away", "value") is not None)), N)}
cov_families["formation"] = {
    "count_both_teams": cnt(lambda e: (enr(e, "enrichment", "tactical", "home", "formation", "value") is not None
                                       and enr(e, "enrichment", "tactical", "away", "formation", "value") is not None)),
    "count_any_team": cnt(lambda e: (enr(e, "enrichment", "tactical", "home", "formation", "value") is not None
                                     or enr(e, "enrichment", "tactical", "away", "formation", "value") is not None)),
    "of_6": N,
    "pct_any_team": pct_of(cnt(lambda e: (enr(e, "enrichment", "tactical", "home", "formation", "value") is not None
                                          or enr(e, "enrichment", "tactical", "away", "formation", "value") is not None)), N)}
cov_families["manager"] = {
    "count_both_teams": cnt(lambda e: (enr(e, "enrichment", "tactical", "home", "manager", "value") is not None
                                       and enr(e, "enrichment", "tactical", "away", "manager", "value") is not None)),
    "of_6": N,
    "pct_both_teams": pct_of(cnt(lambda e: (enr(e, "enrichment", "tactical", "home", "manager", "value") is not None
                                            and enr(e, "enrichment", "tactical", "away", "manager", "value") is not None)), N)}
cov_families["funfacts"] = {
    "count": cnt(lambda e: bool((enr(e, "distill_additions", "funfacts") or []))),
    "of_6": N, "pct_of_6": pct_of(cnt(lambda e: bool((enr(e, "distill_additions", "funfacts") or []))), N)}
cov_families["statscoverage_present"] = {
    "count": cnt(lambda e: bool(enr(e, "distill_additions", "statscoverage"))),
    "of_6": N, "pct_of_6": pct_of(cnt(lambda e: bool(enr(e, "distill_additions", "statscoverage"))), N)}
cov_families["rest_days"] = {
    "count_both_teams": cnt(lambda e: (enr(e, "enrichment", "match_performance", "home", "rest_days", "value") is not None
                                       and enr(e, "enrichment", "match_performance", "away", "rest_days", "value") is not None)),
    "of_6": N,
    "pct_both_teams": pct_of(cnt(lambda e: (enr(e, "enrichment", "match_performance", "home", "rest_days", "value") is not None
                                            and enr(e, "enrichment", "match_performance", "away", "rest_days", "value") is not None)), N)}
cov_families["h2h"] = {
    "count_ge1_meeting": cnt(lambda e: ((enr(e, "enrichment", "match_performance", "h2h", "value") or {}).get("meetings") or 0) >= 1),
    "count_ge5_meetings": cnt(lambda e: ((enr(e, "enrichment", "match_performance", "h2h", "value") or {}).get("meetings") or 0) >= 5),
    "of_6": N,
    "pct_ge5": pct_of(cnt(lambda e: ((enr(e, "enrichment", "match_performance", "h2h", "value") or {}).get("meetings") or 0) >= 5), N)}
cov_families["ppg_positions"] = {
    "count_both_teams": cnt(lambda e: (enr(e, "enrichment", "match_performance", "home", "ppg", "value") is not None
                                       and enr(e, "enrichment", "match_performance", "away", "ppg", "value") is not None)),
    "of_6": N,
    "pct_both_teams": pct_of(cnt(lambda e: (enr(e, "enrichment", "match_performance", "home", "ppg", "value") is not None
                                            and enr(e, "enrichment", "match_performance", "away", "ppg", "value") is not None)), N)}
cov_families["first_half_corner_markets"] = {
    "count": cnt(lambda e: bool((enr(e, "distill_additions", "first_half_corner_markets") or []))),
    "of_6": N, "pct_of_6": pct_of(cnt(lambda e: bool((enr(e, "distill_additions", "first_half_corner_markets") or []))), N)}
cov_families["msport_comparison"] = {
    "count": cnt(lambda e: (enr(e, "enrichment", "betting_market", "msport_1x2_comparison", "value") is not None)),
    "of_6": N, "pct_of_6": pct_of(cnt(lambda e: (enr(e, "enrichment", "betting_market", "msport_1x2_comparison", "value") is not None)), N)}
cov_families["uniqueteamstats_extra_families"] = {
    "count_any_team": cnt(lambda e: bool(
        (enr(e, "distill_additions", "uniqueteamstats_extra", "home") or {})
        or (enr(e, "distill_additions", "uniqueteamstats_extra", "away") or {}))),
    "of_6": N,
    "pct_any_team": pct_of(cnt(lambda e: bool(
        (enr(e, "distill_additions", "uniqueteamstats_extra", "home") or {})
        or (enr(e, "distill_additions", "uniqueteamstats_extra", "away") or {}))), N)}
# season cross-check conflicts (corners)
conflicts = Counter()
for ev in target:
    for side in ("home", "away"):
        checks = ((enrichment.get(ev["eventId"], {}).get("non_goal_rates") or {}).get(side) or {}).get("season_crosscheck") or {}
        for k, v in checks.items():
            conflicts[v.get("status")] += 1

coverage = {
    # F-273: the coverage date is the run date (WORK basename), never a
    # literal — the gate's staleness check requires coverage date == run
    # date, and a repair re-run after midnight must still write the run
    # date (RUN_TS is "now" and could be the next day). The rstrip guards
    # a trailing slash on WORK, matching the gate's own handling.
    "date": os.path.basename(WORK.rstrip(os.sep)),
    "generated_at_utc": RUN_TS,
    "events_total": N,
    "target_fixtures_non_goal_market": NT,
    "target_fixtures_with_corner_market": sum(1 for e in target if e["_has_corner"]),
    "match_statistics_calls": dict(stats_calls),
    "match_statistics_unique_ids_needed": len(need_stats),
    "match_statistics_unique_ids_with_data": len(parsed_stats),
    "timeline_calls": dict(timeline_calls),
    "timeline_unique_ids_needed": len(need_timeline),
    "timeline_unique_ids_with_data": len(parsed_timeline),
    "crosscheck": {
        "matches_compared": crosscheck["matches_compared"],
        "agree": dict(crosscheck["agree"]),
        "disagree": dict(crosscheck["disagree"]),
        "suspect_zero_stats_excluded": dict(crosscheck["suspect_excluded"]),
        "note": "agree/disagree counts are per team-side. A 'suspect' exclusion means "
                "match_statistics read 0 while the timeline saw the event; that family's "
                "value for that match is excluded from aggregation (probe §3.1 caveat).",
    },
    "season_crosscheck_last5_vs_season_avg": dict(conflicts),
    "side_identification": dict(_side_id_stats, warning=("F-335: side identification failures present - per_match rates degraded" if _side_id_stats["failed"] else None)),
    "sportlist_validation": sportlist_result,
    "families": cov_families,
    "not_acquired": {
        "referee_averages": "Cards/game come from the livescore prep join where the prep resolved the referee; gismo stats_season_referees is identity-only.",
        "suspensions": "No keyless source for this slate; API-Football has no key in the workspace (checked custom-connectors/ + run folder).",
        "npxg_psxg_big_chances_field_tilt_ppda_set_piece_xg_progressive": "No keyless source for this slate (Understat returns HTML not JSON; FBref no longer an xG source; FotMob team pages expose season xG/xGA only).",
        "xg_gaps": "FotMob covers 0% of the early fixtures (matches API returned HTTP 401 on 1 Dec 2026; cached team pages for Real Potosi and Deportivo Cali carry no xG table). No second keyless xG source exists for this slate; gaps are Not publicly available, never estimated.",
        "opening_odds_clv_movement": "Only the current Bookie snapshot was fetched in v1; no odds history was acquired, so opening/CLV/movement are 'Not publicly available'.",
        "pitch_surface_dimensions_travel": "No keyless source exposes these for this slate.",
        "tactical_style_passing_pressing": "No keyless source classifies style or exposes passing/pressing metrics for this slate.",
        "goal_timing_full_bands_non_target": "15-min bands exist only for the target fixtures (timeline calls scoped to non-goal-market fixtures per spec). All fixtures have the 1H/2H halves split from cached season fixtures.",
    },
    "failures": failure_notes[:300],
}
coverage["generation_id"] = _GENERATION_ID
atomic_write(os.path.join(WORK, "early_coverage_v2.json"), coverage)
_step_end("coverage", "ok", detail={"families": len(cov_families)})

# ---------------------------------------------------------------- D-28 gap-fill orchestrator summary
# F-230: when the season attack input is absent slate-wide, every season
# lambda is None and the split falls back to halves-only data. It used to
# fail the run (SystemExit); D-28 records it instead — the
# enrichment_standard step is marked partial with the missing family
# named, the summary carries partial=true, and the chain completes with
# exit 0. The gate (gate_enrichment_v2.py check 8) still blocks analysis
# when season attack is absent slate-wide, so the board stays protected
# while the enrichment chain completes and reports. Per-fixture gaps stay
# NPA; only a slate-wide absence is recorded here.
_season_attack_missing = (
    cov_families["season_goals_scored_per_match"]["count_any_team"] == 0)
if _season_attack_missing:
    _step_records["enrichment_standard"]["status"] = "partial"
    _step_records["enrichment_standard"]["missing_inputs"] = [
        "season_goals_scored_per_match"]
    _step_records["enrichment_standard"]["note"] = (
        "F-230: season_goals_scored_per_match absent slate-wide "
        "(0/%d fixtures); season attack input missing — recorded here, "
        "not fatal; the gate still blocks analysis (check 8)" % N)
    print("early_enrich_v2: F-230 WARNING — goals_scored_per_match absent "
          "slate-wide (0/%d fixtures); season attack input missing, "
          "recorded as partial in early_enrichment_summary.json" % N, flush=True)
_summary = build_enrichment_summary(
    os.path.basename(WORK), RUN_TS,
    [_step_records[name] for name in STEP_ORDER if name in _step_records])
_summary["generation_id"] = _GENERATION_ID
atomic_write(os.path.join(WORK, "early_enrichment_summary.json"), _summary)
print("early_enrichment_summary.json written: partial=%s missing_steps=%s"
      % (_summary["partial"], _summary["missing_steps"]), flush=True)
print(json.dumps({"match_statistics_calls": stats_calls, "timeline_calls": timeline_calls,
                  "target": NT, "parsed_stats": len(parsed_stats),
                  "parsed_timelines": len(parsed_timeline)}, indent=1), flush=True)
print("DONE enrich_v2", flush=True)
