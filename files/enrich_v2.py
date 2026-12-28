#!/usr/bin/env python3
"""Enrichment v2 for the 1 Dec 2026 daily ORACLE run (P0 + P1, no extra-request items).

Reads events.json (180 fixtures, S4 odds + gismo stats already cached) and:
 (a) match_statistics/{id} for each team's last 5 played matches, for EVERY
     fixture with played matches (FIX2: the old market gate — target = only
     fixtures offering a corner/shots/fouls/offsides/bookings market, read
     off odds that were 13% present at enrich time — left ~500 fixtures
     un-enriched; the gate is removed, see the target rule below). Aggregates
     corners/cards/shots/fouls/offsides rates with shrinkage to the league
     mean below 5 matches; never uses the thin season averages alone.
     Corner rates are ALSO derived from stats_team_lastxextended (1 call per
     team, league-season filtered) alongside match_statistics.
 (b) stats_match_timeline/{id} for each team's last 10 played matches
     (same fixtures): goal timing by 15-minute band + 1H corner split +
     cross-check of the match_statistics counts.
 (b2) livescore.sportybet.com/en/match/{id} SSR HTML per fixture (FIX2
     follow-up, Peter 5 Dec ~15:06 WAT): referee, stadium + capacity,
     league position, form rating 0-100 + last-5 WDL with goal margins,
     matchday. Parsed stdlib-only, cached by match id. Kept side-by-side
     with the gismo values (never overwriting them) with agreement flags,
     so a later verifier cross-check can compare. Statistics-tab values are
     NOT fetched (client-side; data API unidentified).
 (c) sportList validation of the listing sweep.
 (d) Distill additions (also patched into distill.py / acquire.py):
     ignored uniqueteamstats families, funfacts, manager, formation/XI age,
     statscoverage map, 1st-half corner markets.
 (e) ENRICHMENT STANDARD (Stats_to_acquire.txt) for EVERY fixture:
     xG (FotMob, cached team pages), injuries (FotMob squad + gismo
     season-injury list filtered by team + date), referee (identity from
     gismo match_info.data.referee AND from livescore, plus the season
     referee roster from stats_season_referees — identity-only, it
     carries no cards/game; referee AVERAGES (cards/game) come from the
     22:00 livescore prep file via livescore_join.py where the prep
     resolved the referee), goal
     timing, weather, Elo, rest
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

PARALLEL FETCH (fix 2026-12-06, staging): the four fetch loops below run on
a ThreadPoolExecutor (WORKERS=4, I/O-bound so threads are fine) via
executor.map, which preserves submission order — the result dicts keep the
sorted insertion order the sequential loops produced. Thread-safety: one
requests.Session + one pacing clock per worker (thread-local); per-task
counter dicts merged into the global counters at collect time; note() is
lock-guarded; the livescore run-level `blocked` flag is per-task and OR-ed
at the end. Pacing choice (a): per-worker _last — aggregate rate is
workers/0.15 s in theory; the replay measures the real aggregate rate and
any 429/503 throttling. Throttle abort (fix 2026-12-06, review FINDING 1):
>5% failed in the CURRENT attempt with any 429/503 seen in that attempt
-> stop, halve workers, back off 30 s, retry the remainder PLUS the ids
that failed in the attempt (re-queued, not left as None); a second
trigger records the step as failed in enrichment_summary.json and returns
the partial results instead of aborting the run (D-28, 10 Dec 2026: the
chain never blocks on a missing step — the gap is flagged, not fatal).
Counters reconcile so each id contributes exactly one final
outcome (fetched + cache_hit + failed == needed).
WORK may be overridden with the GOAT_RUN_DIR env var (staging replays);
default is the 6 Dec run folder.

D-28 gap-fill orchestrator (10 Dec 2026): every enrichment step reports by
name in enrichment_summary.json (status ok/partial/missing/failed, counts,
duration, note) with a top-level `partial` flag that is true when any step
is not ok and a `missing_steps` list naming the steps that produced nothing.
A missing step is recorded as missing, never fatal — downstream steps still
run. The F-230 condition (season_goals_scored_per_match absent slate-wide)
is likewise recorded in the summary as a partial enrichment_standard step
with the family named in missing_inputs; the gate (gate_enrichment_v2.py
check 8) still blocks analysis when season attack is absent slate-wide, so
the board stays protected while the enrichment chain completes and reports.

Outputs: enrichment_v2.json, coverage_v2.json, enrichment_summary.json,
raw/sportlist_20261202.json
Run: python3 enrich_v2.py
"""
import json, os, re, time, unicodedata, threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from collections import Counter, defaultdict
import requests
import board_generation

# --- D-25 (10 Dec 2026): head-to-head as a match list --------------------
# rate_quarantine.py distils the gismo versusrecent envelope into the
# D-25 match list (dates, scores, competition ids). Guarded: when this
# file runs from a run-folder copy that does not have rate_quarantine.py
# beside it, the inline fallback below builds the same record shape
# from the played matches, so the output shape never changes.
try:
    import rate_quarantine as _rq
    _RATE_QUARANTINE_AVAILABLE = True
except ImportError:  # pragma: no cover - module lands with this file
    _rq = None
    _RATE_QUARANTINE_AVAILABLE = False

# Audit fixes 4-5: pure derivations over stored-but-unused fields
# (book probability cross-check, odds staleness, season referees/
# topcards distil, typed funfacts). Guarded like rate_quarantine.
try:
    import book_signals as _bs
except ImportError:  # pragma: no cover - module lands with this file
    _bs = None

# Missing screenshot fields plus 13 gismo route rows (20 Dec 2026,
# plan sections 3 to 5, section 9 step 4). Display or shadow only.
# No pricing module reads these keys. Kill switch
# GOAT_MISSING_FIELDS_GISMO=0.
try:
    import gismo_missing_fields as _gmf
except ImportError:  # pragma: no cover - module lands with this file
    _gmf = None

WORK = os.environ.get("GOAT_RUN_DIR", "/home/hatch/workspace/daily-runs/2026-12-06")
RAW = os.path.join(WORK, "raw")
# F-355 APWin xG SHADOW sidecar (22:00 prep, apwin_xg.py): separate
# apwin_xg/apwin_xga fields only, never blended into `xg`, never a
# selection input until shadow validation + Peter promotion.
try:
    with open(os.path.join(WORK, "apwin_xg_shadow.json")) as _fh:
        APWIN_SHADOW = (json.load(_fh) or {}).get("fixtures") or {}
except Exception:
    APWIN_SHADOW = {}
GISMO_DIR = os.path.join(RAW, "gismo")
LIVESCORE_DIR = os.path.join(RAW, "livescore")  # FIX2: livescore SSR HTML cache
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"}
PACE = 0.15
GISMO = "https://stats.fn.sportradar.com/sportybet/en/Etc:UTC/gismo/{}"
TS = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
RUN_TS = TS()
_GENERATION_ID = board_generation.begin_generation(
    WORK, run_date=os.path.basename(os.path.normpath(WORK)),
    reason="main enrichment", rotate_if_promoted=True)

session = requests.Session()
session.headers.update(UA)
# PARALLEL (fix 2026-12-06): thread-local worker state. The module-level
# `session` is kept so existing tests can still stub it; a worker uses it
# only when it is NOT a real requests.Session (i.e. a test fake). Real runs
# get one Session per worker thread (own connection pool, default 10 —
# fine at 4 workers) and one pacing clock per worker (choice (a)).
_tls = threading.local()


def _tls_session():
    s = getattr(_tls, "session", None)
    if s is None:
        if not isinstance(session, requests.Session):
            s = session  # test fake: shared, as the tests expect
        else:
            s = requests.Session()
            s.headers.update(UA)
        _tls.session = s
    return s


def _pace():
    """Per-worker 0.15 s pacing on new calls."""
    last = getattr(_tls, "last", 0.0)
    dt = time.time() - last
    if dt < PACE:
        time.sleep(PACE - dt)
    _tls.last = time.time()


_throttle_lock = threading.Lock()
throttle = {"gismo_429_503": 0, "livescore_429_403_5xx": 0, "retry_after": []}


def _note_throttle(kind, retry_after=None):
    # Lock-guarded: called from worker threads (fetch_json /
    # fetch_livescore_html), so the counter update must be atomic — the
    # lock is what makes it thread-safe (review §5).
    with _throttle_lock:
        throttle[kind] += 1
        if retry_after is not None and len(throttle["retry_after"]) < 50:
            throttle["retry_after"].append(str(retry_after))


def _throttle_count(kind):
    """Lock-guarded read of the throttle counter (fix 2026-12-06 FINDING 1:
    the abort test in _parallel_collect runs on the main thread while
    workers mutate the counter, so it must read under the same lock)."""
    with _throttle_lock:
        return throttle[kind]


stats_calls = {"fetched": 0, "cache_hit": 0, "failed": 0, "exception_doc": 0}
timeline_calls = {"fetched": 0, "cache_hit": 0, "failed": 0, "exception_doc": 0}
# FIX2: lastxextended (1 call/team: league form + corner rates) and livescore
lastx_calls = {"fetched": 0, "cache_hit": 0, "failed": 0, "exception_doc": 0}
livescore_calls = {"fetched": 0, "cache_hit": 0, "failed": 0,
                   "blocked": False}  # FIX-FIRST-2 (RT6): True when a 429/403 survives all retries
failures = []
failure_notes = []
_note_lock = threading.Lock()


# ---------------------------------------------------------------- D-28 gap-fill orchestrator helpers
# Every enrichment step reports by name in enrichment_summary.json.
# Statuses: ok (nothing failed), partial (some failed), missing (nothing
# fetched at all), failed (the step aborted on throttling). The summary's
# top-level `partial` is true when any step is not ok; `missing_steps`
# names the steps with status missing or failed. A missing step is never
# fatal — the chain records it and keeps going.
STEP_ORDER = ["match_statistics", "match_timeline", "lastxextended",
              "missing_fields_gismo",
              "livescore", "sportlist_validation", "enrichment_standard",
              "coverage"]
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

    throttle_aborted -> failed; nothing to fetch -> ok (with a note);
    nothing failed -> ok; some failed -> partial; everything failed ->
    missing.
    """
    if counters.get("throttle_aborted"):
        return "failed"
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
    with _note_lock:
        failure_notes.append(msg)
        if len(failure_notes) > 300:
            failure_notes.pop(0)


WORKERS = 4  # PARALLEL: fixed at 4 for the first replay; raise only on headroom


def _parallel_collect(label, items, one, counters, throttle_key, total):
    """Run `one(item)` -> (key, value, per-task counters) over `items` on a
    ThreadPoolExecutor and merge the per-task counters into `counters`.
    executor.map preserves submission order, so callers that pass sorted
    items get the same dict insertion order as the sequential loops.
    Throttle abort (fix 2026-12-06, review FINDING 1): the abort test uses
    the CURRENT attempt's failure ratio only (failed/collected in this
    attempt) and the throttle responses seen in this attempt — never
    cumulative counters, which made a clean retry re-trigger the abort
    (a first trigger above 10% could never recover by dilution). On a
    trigger: stop, halve workers, back off 30 s, and retry the
    un-attempted ids PLUS the ids that failed in this attempt (failed ids
    are re-queued, not left as None in `out`); a second trigger records
    the step as failed (counters["throttle_aborted"] = True, ids never
    attempted counted as failed so the invariant still holds) and returns
    the partial `out` instead of aborting the run (D-28, 10 Dec 2026: the
    chain never blocks on a missing step — the caller marks the step
    failed in enrichment_summary.json and downstream steps still run). A short attempt (<100 items) is judged at
    its end, since it never reaches the every-100 check. Counter
    reconciliation: an id that failed in an earlier attempt was already
    counted once as failed; if it fails again it is not counted twice,
    and if it now succeeds the earlier failure count is undone — so each
    id contributes exactly one final outcome and
    `fetched + cache_hit + failed == needed` still holds after a
    throttle retry."""
    out = {}
    remaining = list(items)
    workers = WORKERS
    attempt = 0
    prev_failed_keys = set()
    while remaining:
        attempt += 1
        attempt_collected = 0
        attempt_failed = 0
        attempt_failed_keys = set()
        item_by_key = {_item_key(it): it for it in remaining}
        attempt_throttle_start = _throttle_count(throttle_key)
        ex = ThreadPoolExecutor(max_workers=workers)
        aborted = False
        try:
            for key, value, c in ex.map(one, remaining):
                out[key] = value
                attempt_collected += 1
                was_failed = key in prev_failed_keys
                for k, v in c.items():
                    if k == "blocked":
                        if v:
                            counters["blocked"] = True
                    else:
                        counters[k] = counters.get(k, 0) + v
                if was_failed:
                    # Re-queued id: already counted once as failed in an
                    # earlier attempt. Failing again must not count twice;
                    # succeeding undoes the earlier failure count.
                    if c.get("failed", 0) > 0:
                        counters["failed"] = counters.get("failed", 0) - c["failed"]
                        attempt_failed_keys.add(key)
                    else:
                        counters["failed"] = counters.get("failed", 0) - 1
                        prev_failed_keys.discard(key)
                elif c.get("failed", 0) > 0:
                    attempt_failed_keys.add(key)
                if c.get("failed", 0) > 0:
                    attempt_failed += 1
                if attempt_collected % 100 == 0:
                    print(f"  {label} {len(out)}/{total} fetched={counters['fetched']} "
                          f"cache={counters['cache_hit']} failed={counters['failed']}", flush=True)
                    if (attempt_failed > 0
                            and attempt_failed / attempt_collected > 0.05
                            and _throttle_count(throttle_key) - attempt_throttle_start > 0):
                        aborted = True
                        break
        finally:
            ex.shutdown(wait=True, cancel_futures=aborted)
        if not aborted:
            # End-of-attempt evaluation: a short attempt (<100 items) never
            # reaches the every-100 check, and a ratio that only crosses 5%
            # in the final partial hundred must still trigger the same
            # halve/backoff/retry (or abort on the second attempt).
            if (attempt_collected > 0 and attempt_failed > 0
                    and attempt_failed / attempt_collected > 0.05
                    and _throttle_count(throttle_key) - attempt_throttle_start > 0):
                aborted = True
        if not aborted:
            break
        prev_failed_keys |= attempt_failed_keys
        unattempted = [it for it in remaining if _item_key(it) not in out]
        failed_to_retry = [item_by_key[k] for k in sorted(attempt_failed_keys)
                           if k in item_by_key]
        remaining = unattempted + failed_to_retry
        attempt_throttle = _throttle_count(throttle_key) - attempt_throttle_start
        if attempt >= 2 or not remaining:
            # D-28 (10 Dec 2026): a second throttle trigger no longer
            # aborts the run (was SystemExit 3). The step is recorded as
            # failed (throttle_aborted), the never-attempted ids are
            # counted as failed so fetched + cache_hit + failed == needed
            # still holds, and the partial `out` is returned so the chain
            # keeps going — the caller flags the step in
            # enrichment_summary.json instead of blocking on it.
            counters["throttle_aborted"] = True
            counters["failed"] += len(unattempted)
            print(f"  THROTTLE-ABORT {label}: attempt {attempt}: "
                  f"{attempt_failed}/{attempt_collected} failed with "
                  f"{attempt_throttle} throttle responses; recording step "
                  f"as failed and continuing with partial results "
                  f"({len(out)} of {total} ids)", flush=True)
            return out
        workers = max(1, workers // 2)
        print(f"  THROTTLE {label}: attempt {attempt}: {attempt_failed}/"
              f"{attempt_collected} failed with {attempt_throttle} throttle "
              f"responses; halving workers to {workers}, backing off 30 s, "
              f"retrying {len(remaining)} ({len(failed_to_retry)} failed ids "
              f"re-queued)", flush=True)
        time.sleep(30)
    return out


def _item_key(item):
    """Key of a collect item for the remainder computation: a bare id, or
    the eventId of a (eventId, mid) livescore item."""
    return item[0] if isinstance(item, tuple) else item

def fetch_json(url, timeout=25):
    """GET with 0.15s pacing, one retry on 429/503. Returns parsed JSON or None.
    PARALLEL: pacing and session are per-worker (thread-local); 429/503
    responses are counted in `throttle` for the abort rule."""
    for attempt in (1, 2):
        _pace()
        try:
            r = _tls_session().get(url, timeout=timeout)
        except Exception as e:
            note(f"fetch {url[:110]} -> {type(e).__name__}: {e}")
            return None
        if r.status_code in (429, 503):
            _note_throttle("gismo_429_503", r.headers.get("Retry-After"))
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
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)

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

# --- FIX2 pure helpers (import-safe: stdlib only, no globals, no I/O) ---
# Extracted verbatim by test_fix2_enrich.py (markers FIX2-HELPERS-BEGIN/END).
# Every helper below is a pure function over already-fetched payloads, so the
# regression tests can exec this block standalone without running the
# top-level acquisition code below.
# FIX2-HELPERS-BEGIN
from html.parser import HTMLParser as _Fix2HTMLParser


def _fix2_wdl_for_match(m, uid):
    """W/D/L for team uid in one lastxextended/season-fixture match, or None
    when the match has no FT score (not played / not finished)."""
    try:
        ft = (m.get("periods") or {}).get("ft") or {}
        if ft.get("home") is None or ft.get("away") is None:
            return None
        teams = m.get("teams") or {}
        is_home = (teams.get("home") or {}).get("uid") == uid
        gf = ft["home"] if is_home else ft["away"]
        ga = ft["away"] if is_home else ft["home"]
        return "W" if gf > ga else ("D" if gf == ga else "L")
    except Exception:
        return None


def _fix2_sort_lastx(matches, uid, season_id, ko_uts=None):
    """League-season-filtered played matches for uid, most-recent-first.
    Filter: _seasonid == fixture season (drops cup/Europe ties from league
    form), FT score present, and (when ko_uts is given) kicked off before
    the fixture. Sort: time.uts desc."""
    mine = []
    for m in matches or []:
        if not isinstance(m, dict):
            continue
        if m.get("_seasonid") != season_id:
            continue
        if m.get("canceled") or m.get("postponed"):
            continue
        uts = (m.get("time") or {}).get("uts")
        if not isinstance(uts, (int, float)):
            continue
        if ko_uts is not None and uts >= ko_uts:
            continue
        if _fix2_wdl_for_match(m, uid) is None:
            continue
        mine.append(m)
    mine.sort(key=lambda m: (m.get("time") or {}).get("uts", 0), reverse=True)
    return mine


def derive_form_last5_from_formdoc(form_data, side):
    """Minimal fix for the fl[-5:] bug: stats_match_form lists results
    most-recent-first, so the last 5 are fl[:5], NOT fl[-5:] (which was
    matches 6-10 ago on every fixture). Returns (form5, n) or (None, 0)."""
    try:
        teams = (form_data or {}).get("teams") or {}
        fl = [x.get("type", "?") for x in (teams.get(side) or {}).get("form", [])]
    except Exception:
        return None, 0
    if not fl:
        return None, 0
    return "".join(fl[:5]), min(5, len(fl))


def derive_league_form_last5(lastx_matches, uid, season_id, ko_uts=None, limit=5):
    """Better fix: league form from stats_team_lastxextended (one call per
    team, league-season filtered, most-recent-first). Returns
    {"form5": str|None, "n": int, "matches_considered": int,
     "source": "sportradar gismo stats_team_lastxextended (league-season filtered)"}."""
    mine = _fix2_sort_lastx(lastx_matches, uid, season_id, ko_uts)
    if not mine:
        return {"form5": None, "n": 0, "matches_considered": 0,
                "source": "sportradar gismo stats_team_lastxextended (league-season filtered)"}
    take = mine[:limit]
    return {"form5": "".join(_fix2_wdl_for_match(m, uid) for m in take),
            "n": len(take), "matches_considered": len(mine),
            "source": "sportradar gismo stats_team_lastxextended (league-season filtered)"}


def derive_corner_rates_lastx(lastx_matches, uid, season_id, ko_uts=None, limit=5):
    """Corner rates from stats_team_lastxextended: 1 call/team instead of
    ~5 match_statistics calls. League-season filtered, most-recent-first.
    Returns {"for_avg","against_avg","n","matches_considered","source"} with
    averages None when no match in the window carries corners."""
    mine = _fix2_sort_lastx(lastx_matches, uid, season_id, ko_uts)[:limit]
    fors, ags = [], []
    for m in mine:
        c = m.get("corners") or {}
        if not isinstance(c, dict) or c.get("home") is None or c.get("away") is None:
            continue
        teams = m.get("teams") or {}
        is_home = (teams.get("home") or {}).get("uid") == uid
        fors.append(c["home"] if is_home else c["away"])
        ags.append(c["away"] if is_home else c["home"])
    return {"for_avg": round(sum(fors) / len(fors), 2) if fors else None,
            "against_avg": round(sum(ags) / len(ags), 2) if ags else None,
            "for_n": len(fors), "against_n": len(ags),
            "matches_considered": len(mine),
            "source": "sportradar gismo stats_team_lastxextended (league-season filtered, corners per match)"}


def cup_rate_flag(matches_n, scope_label):
    """Sample-size + competition-scope flag for any competition-scoped rate.
    An n<=2 cup rate must never be presented as a season rate without this
    flag. Returns {"matches": n, "scope": label, "small_sample": bool,
    "label": str}."""
    n = matches_n if isinstance(matches_n, int) else None
    small = bool(n is not None and n <= 2)
    label = f"n={n}" if n is not None else "n=unknown"
    label += f" ({scope_label})" if scope_label else ""
    if small:
        label += " - SMALL SAMPLE: competition-scoped rate, do not read as a season rate"
    return {"matches": n, "scope": scope_label, "small_sample": small, "label": label}


def extract_referee_gismo(match_info_data):
    """Referee identity from gismo match_info.data.referee (name, _id,
    nationality). The old code read match.referee (null) and hardcoded None
    with the false note 'gismo match_info carries no referee identity'.
    Returns {"name","id","nationality"} or None. Referee AVERAGES are a
    separate matter: stats_season_referees is identity-only (no
    cards/game), so averages come from the livescore prep join."""
    try:
        ref = (match_info_data or {}).get("referee") or {}
        if not ref or not ref.get("name"):
            return None
        nat = ref.get("nationality") or {}
        return {"name": ref.get("name"), "id": ref.get("_id"),
                "nationality": nat.get("name") if isinstance(nat, dict) else None}
    except Exception:
        return None


def season_goals_bands(goals_docs, uid):
    """15-min goal-timing bands from cached stats_season_goals (never
    distilled before). goals_docs = ev stats_season_goals list; teams are
    matched on team.uid. Returns dict or None."""
    try:
        for doc in goals_docs or []:
            for t in ((doc or {}).get("data") or {}).get("teams") or []:
                if (t.get("team") or {}).get("uid") == uid:
                    return {"scored_by_band": t.get("scored") or {},
                            "conceded_by_band": t.get("conceded") or {},
                            "scored_total": t.get("scoredsum"),
                            "conceded_total": t.get("concededsum"),
                            "first_goal_count": t.get("firstgoal"),
                            "last_goal_count": t.get("lastgoal"),
                            "avg_minute_first_goal": t.get("average_time_first_goal"),
                            "matches": t.get("matches"),
                            "source": "sportradar gismo stats_season_goals"}
    except Exception:
        return None
    return None


def season_leaders(top_docs, kind, limit=5):
    """Season-wide top scorers / top assisters from cached
    stats_season_topgoals / stats_season_topassists (never distilled before).
    kind: "goals" or "assists". LIMITATION (verified 5 Dec): player entries
    carry NO team uid (their `teams` map is keyed by unique-tournament id),
    so these are SEASON leaders, not per-team scorers. Never present them
    as a team's top scorer. Returns list of {name, goals|assists, matches}."""
    key = "goals" if kind == "goals" else "assists"
    out = []
    try:
        for doc in top_docs or []:
            for p in ((doc or {}).get("data") or {}).get("players") or []:
                total = p.get("total") or {}
                if total.get(key) is None:
                    continue
                pl = p.get("player") or {}
                out.append({"name": pl.get("fullname") or pl.get("name"),
                            "player_id": pl.get("_id"), key: total.get(key),
                            "matches": total.get("matches"),
                            "minutes_played": total.get("minutes_played")})
    except Exception:
        return []
    out.sort(key=lambda x: x.get(key) or 0, reverse=True)
    return out[:limit]


def ou_pct_from_cell(cell):
    """Over % for one over/under cell {"over": n, "under": n}."""
    try:
        o, u = (cell or {}).get("over", 0), (cell or {}).get("under", 0)
        return round(100.0 * o / (o + u), 1) if (o + u) else None
    except Exception:
        return None


def ou_split_rates(ou_entry):
    """Halftime (p1/p2) + home/away O/U splits from stats_season_overunder.
    The old code used only total.ft. Returns
    {"halftime": {"p1": {line: pct}, "p2": {...}},
     "home": {line: pct}, "away": {line: pct},
     "winrate": {...}, "matches": n} or None."""
    if not isinstance(ou_entry, dict):
        return None
    out = {"halftime": {}, "home": {}, "away": {},
           "winrate": ou_entry.get("winrate") or {},
           "matches": ou_entry.get("matches")}
    try:
        for half in ("p1", "p2"):
            for line in ("0.5", "1.5", "2.5", "3.5"):
                out["halftime"].setdefault(half, {})[line] = ou_pct_from_cell(
                    ((ou_entry.get("total") or {}).get(half) or {}).get(line))
        for scope in ("home", "away"):
            for line in ("1.5", "2.5", "3.5"):
                out[scope][line] = ou_pct_from_cell(
                    ((ou_entry.get(scope) or {}).get("ft") or {}).get(line))
    except Exception:
        return None
    return out


def table_splits(table_row):
    """Home/away table splits from stats_season_tables tablerows. The old
    code used only pointsTotal/total/pos. Returns dict or None."""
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


# UTS families distilled as season averages. IGNORED_UTS_FAMILIES (below)
# were already distilled into uniqueteamstats_extra; clean_sheet and
# goals_scored were never distilled at all, so they are added here.
SEASON_AVG_UTS_FAMILIES = ("corner_kicks", "shots_on_goal", "shots_off_goal",
                           "shots_blocked", "ball_possession", "cards_given",
                           "freekicks", "offside", "yellow_cards", "red_cards",
                           "yellowred_cards", "shots_hit_woodwork",
                           "penalty_success_count", "penalty_fail_count",
                           "clean_sheet", "goals_scored", "goals_conceded")


def season_avg_fallback(unique_entry, as_of=None, ko_uts=None,
                        as_of_source=None):
    """Season corner/shots/possession averages from
    stats_season_uniqueteamstats, labelled SEASON AVERAGE — a fallback where
    last-5 is absent, never presented as last-5. Returns dict or None.

    The row carries an as-of stamp (lane 4459 item 5): the payload
    fetch time against fixture kickoff, so a historical replay
    fetched after the board date reads stale_at_or_after_kickoff
    and consumers refuse it instead of pricing on matches played
    after kickoff. No stamp input reads as_of_unknown, never a
    guessed date."""
    if not isinstance(unique_entry, dict):
        return None
    _stamp = _season_average_as_of(as_of, ko_uts)
    out = {"label": "season average (NOT last-5)",
           "source": "sportradar gismo stats_season_uniqueteamstats",
           "as_of": _stamp["as_of"], "as_of_uts": _stamp["as_of_uts"],
           "as_of_source": as_of_source,
           "as_of_status": _stamp["status"]}
    found = False
    for k in SEASON_AVG_UTS_FAMILIES:
        v = unique_entry.get(k) or {}
        if isinstance(v, dict) and ("average" in v or "total" in v):
            out[k] = {"avg": v.get("average"), "total": v.get("total"),
                      "matches": v.get("matches")}
            found = True
    return out if found else None


def book_probabilities_from_event(ev):
    """Book's own per-outcome probability + lastOddsChangeTime from the
    Bookie event payload — ACCEPTED when present, never invented.
    DEPENDENCY (Agent A, acquire fix 1): acquire.py:260-275 flattens each
    market to {id,name,desc,group,status,outcomes{desc:odds}} and drops the
    per-outcome `probability` and the market `lastOddsChangeTime`, so on the
    5 Dec events.json these fields are absent and this returns None with the
    reason recorded. When acquire carries them (market["outcomes_probability"]
    {desc: probability} and/or market["lastOddsChangeTime"]), they are
    plumbed through here unchanged. Keys are "<desc> | <sorted
    outcome descs>" (FIX-FIRST-2, red-team RT5) because desc
    alone is not a market identity — see the keying note below."""
    odds = (ev or {}).get("odds") or {}
    probs, last_change = {}, None
    for m in odds.get("markets") or []:
        if not isinstance(m, dict):
            continue
        op = m.get("outcomes_probability") or m.get("probability_by_outcome")
        if isinstance(op, dict) and op:
            # FIX-FIRST (review F9): drop None values — a dict of Nones
            # is not a probability (the flattener now omits them, but a
            # live payload may still carry them).
            _clean = {k: v for k, v in op.items()
                      if isinstance(v, (int, float))}
            if _clean:
                # FIX-FIRST-2 (red-team RT5): desc is NOT a
                # market identity — verified on the 5 Dec
                # payload, 1,413 Chelsea markets collapse to
                # 334 descs ('Over/Under' x11, 'Player Fouls'
                # x81), and even id is a market-TYPE id (309
                # distinct). Two same-desc markets differ only
                # in their outcome lines, so the key carries
                # the outcome signature. Markets with the same
                # desc AND the same outcome lines are the same
                # market, so sharing a key there loses nothing.
                _desc = m.get("desc") or m.get("name") or "market"
                _sig = ", ".join(sorted(_clean))
                probs[_desc + " | " + _sig] = _clean
        lc = m.get("lastOddsChangeTime")
        if lc is not None and last_change is None:
            last_change = lc
    if odds.get("lastOddsChangeTime") is not None:
        last_change = odds.get("lastOddsChangeTime")
    if not probs and last_change is None:
        return None
    return {"probabilities": probs or None, "last_odds_change_time": last_change,
            "source": "bookie:event per-outcome probability + lastOddsChangeTime"}


class _Fix2LivescoreText(_Fix2HTMLParser):
    """Collects visible text nodes in document order (stdlib only)."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tokens = []
        self._skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
    def handle_data(self, data):
        if self._skip:
            return
        t = data.strip()
        if t:
            self.tokens.append(t)


def _fix2_livescore_wdl(tokens):
    """Parse a WDL-with-margins token run into [{result, margin}].
    The page renders each match as one chip: a WIN shows its margin ABOVE
    the letter (token order: margin, result) and a LOSS shows its margin
    BELOW the letter (token order: result, margin); a DRAW shows no margin.
    So a margin token attaches BACK to the previous entry only when that
    entry is a loss still without a margin; otherwise it is pending for the
    next result. Stops at the first non W/D/L/margin token."""
    out, pending = [], None
    for t in tokens:
        if t in ("W", "D", "L"):
            out.append({"result": t, "margin": pending})
            pending = None
        elif re.match(r"^[+-]\d+$", t):
            if out and out[-1]["result"] == "L" and out[-1]["margin"] is None:
                out[-1]["margin"] = int(t)
            else:
                pending = int(t)
        else:
            break
    return out


def parse_livescore_html(html_text, home_name, away_name):
    """Parse a saved livescore.sportybet.com match page (SSR HTML, stdlib
    only) into referee / stadium+capacity / league position / form rating
    0-100 + last-5 WDL with goal margins / matchday.
    Statistics-tab values are deliberately NOT parsed here (they load
    client-side; data API unidentified — item-7 browser follow-up).
    Returns {"referee","matchday","stadium","teams":{home/away:{...}},
    "missing":[field names not found]}. Never invents a value: a field that
    is absent lands in "missing" and stays None."""
    result = {"referee": None, "matchday": None,
              "stadium": {"name": None, "city": None, "capacity": None},
              "teams": {"home": {"league_position": None, "form_rating": None,
                                 "form_last5": []},
                        "away": {"league_position": None, "form_rating": None,
                                 "form_last5": []}},
              "missing": []}
    if not html_text:
        result["missing"] = ["referee", "matchday", "stadium", "league_position",
                             "form_rating", "form_last5"]
        return result
    # referee id rides in the referee link href (e.g. refereeId=79902)
    ref_id = None
    m = re.search(r"refereeId=(\d+)", html_text)
    if m:
        ref_id = int(m.group(1))
    p = _Fix2LivescoreText()
    try:
        p.feed(html_text)
    except Exception:
        result["missing"] = ["referee", "matchday", "stadium", "league_position",
                             "form_rating", "form_last5"]
        return result
    toks = p.tokens
    # referee: token after the "Referee" label
    for i, t in enumerate(toks):
        if t == "Referee" and i + 1 < len(toks):
            result["referee"] = {"name": toks[i + 1], "id": ref_id}
            break
    # matchday: "Matchday 14" may be one token or split across tokens
    joined = " ".join(toks)
    m = re.search(r"Matchday\s+(\d+)", joined)
    if m:
        result["matchday"] = int(m.group(1))
    # stadium: "Stadium" <name> "," <city> ... "Capacity" <digits>
    for i, t in enumerate(toks):
        if t == "Stadium" and i + 1 < len(toks):
            result["stadium"]["name"] = toks[i + 1]
            if i + 3 < len(toks) and toks[i + 2] == ",":
                result["stadium"]["city"] = toks[i + 3]
            break
    for i, t in enumerate(toks):
        if t == "Capacity" and i + 1 < len(toks):
            try:
                result["stadium"]["capacity"] = int(
                    toks[i + 1].replace(",", "").replace(" ", ""))
            except ValueError:
                pass
            break
    # per-team blocks: FIRST occurrence of <team name> followed by
    # "League Position" (the page repeats the block lower down).
    for side, name in (("home", home_name), ("away", away_name)):
        if not name:
            continue
        for i, t in enumerate(toks):
            if t != name:
                continue
            j = i + 1
            # team name may repeat (name, name); skip duplicates
            while j < len(toks) and toks[j] == name:
                j += 1
            if j < len(toks) and toks[j] == "League Position" and j + 6 < len(toks):
                try:
                    pos = int(toks[j + 1])
                    of = int(toks[j + 3])
                    result["teams"][side]["league_position"] = {"position": pos, "of": of}
                except ValueError:
                    pass
                k = j + 4
                # "Overall Form" <rating> "/" "100" then WDL tokens to "WDL Direction"
                if k + 4 < len(toks) and toks[k] == "Overall Form":
                    try:
                        result["teams"][side]["form_rating"] = int(toks[k + 1])
                    except ValueError:
                        pass
                    wdl_toks = []
                    for q in range(k + 4, len(toks)):
                        if toks[q] == "WDL Direction":
                            break
                        wdl_toks.append(toks[q])
                    result["teams"][side]["form_last5"] = _fix2_livescore_wdl(wdl_toks)[:5]
                break
    if not result["referee"]:
        result["missing"].append("referee")
    if result["matchday"] is None:
        result["missing"].append("matchday")
    if not result["stadium"]["name"]:
        result["missing"].append("stadium")
    if result["stadium"]["capacity"] is None:
        result["missing"].append("stadium_capacity")
    for side in ("home", "away"):
        if result["teams"][side]["league_position"] is None:
            result["missing"].append(f"league_position_{side}")
        if result["teams"][side]["form_rating"] is None:
            result["missing"].append(f"form_rating_{side}")
        if not result["teams"][side]["form_last5"]:
            result["missing"].append(f"form_last5_{side}")
    return result


def livescore_agreement(livescore, gismo_referee, table_position, form_last5):
    """Cross-check flags: livescore vs the gismo/table/form values we
    already hold. A disagreement is FLAGGED, never silently replaced —
    both values stay in the packet. Each flag is True/False, or None when
    one side is missing. table_position/form_last5 are {home, away} dicts.
    FIX-FIRST (review F11): the form_last5 argument MUST be the
    ALL-COMPETITIONS last-5 — the livescore page shows recent form
    across competitions (StatsHub convention; scope unverified), so
    comparing it against the league-only form flagged a systematic
    false DISAGREES on every fixture."""
    flags = {"referee_agrees_with_gismo": None,
             "league_position_agrees_with_tables": {},
             "form_wdl_agrees_with_form_last5": {}}
    lr = (livescore or {}).get("referee") or {}
    gr = gismo_referee or {}
    if lr.get("name") and gr.get("name"):
        flags["referee_agrees_with_gismo"] = (
            lr.get("name") == gr.get("name")
            or (lr.get("id") is not None and lr.get("id") == gr.get("id")))
    for side in ("home", "away"):
        lp = ((livescore or {}).get("teams") or {}).get(side, {}).get("league_position") or {}
        tp = (table_position or {}).get(side)
        if lp.get("position") is not None and tp is not None:
            flags["league_position_agrees_with_tables"][side] = (lp["position"] == tp)
        lw = ((livescore or {}).get("teams") or {}).get(side, {}).get("form_last5") or []
        fw = (form_last5 or {}).get(side)
        if lw and fw:
            flags["form_wdl_agrees_with_form_last5"][side] = (
                "".join(x.get("result", "?") for x in lw) == fw)
    return flags
# FIX2-HELPERS-END

# ---------------------------------------------------------------- load v1
print("Loading events.json ...", flush=True)
events = json.load(open(os.path.join(WORK, "events.json")))
print(f"  {len(events)} fixtures", flush=True)
# Peter 24 Dec 2026: the named goal-rich list is for the slip
# builder only. Enrichment and analysis order is unchanged by it:
# no league is enriched earlier, deeper or later because of the
# registry, and no league is demoted.
msport = load_raw_json(os.path.join(WORK, "msport_comparison.json")) or {}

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

# season fixtures per event (cached in events.json)
def season_matches(ev):
    try:
        return (ev["stats"].get("stats_season_fixtures") or [{}])[0]["data"].get("matches") or []
    except Exception:
        return []

# FIX2 target rule (replaces the old market gate at old lines 165-175).
# OLD RULE (removed — root cause of the 31/720 coverage on 5 Dec): target =
# fixtures offering a corner/shots/fouls/offsides/bookings market, read off
# the odds already in events.json. At enrich time only 95/720 fixtures had
# any odds, so the target was 31 fixtures — and enrichment was never re-run
# after the odds repair, so ~500 fixtures kept "Not acquired - fixture
# offers no ... market" although the gismo calls would have succeeded.
# NEW RULE: target = every fixture with >=1 played match for either team in
# its (cached) season fixtures before kickoff. "No market" is not "no data":
# season-average corner/shots/possession data exists for fixtures without a
# corner market, and last-5 rates are computable for any team with played
# matches. Fixtures with no played match for either team are the only ones
# excluded (nothing to aggregate). Market presence is still recorded per
# fixture (_nongoal_markets / _has_corner) for downstream use.
def _has_played_matches(ev):
    try:
        ko_uts = parse_ko(ev["kickoff_wat"]).timestamp()
        ids = (ev.get("stats") or {}).get("ids") or {}
        uids = {ids.get("home_uid"), ids.get("away_uid")} - {None}
        for m in played_matches(season_matches(ev)):
            teams = m.get("teams", {})
            if (teams.get("home") or {}).get("uid") in uids or \
               (teams.get("away") or {}).get("uid") in uids:
                uts = (m.get("time") or {}).get("uts")
                if isinstance(uts, (int, float)) and uts < ko_uts:
                    return True
        return False
    except Exception:
        return False

target = [ev for ev in events if _has_played_matches(ev)]
print(f"  target fixtures (FIX2 rule: >=1 played match for either team): {len(target)}", flush=True)
print(f"    of which with a corner market: {sum(1 for e in target if e['_has_corner'])}", flush=True)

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
# last 5 (stats) and last 10 (timelines) played matches per team, FIX2 target fixtures (every fixture with played matches)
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

def gismo_cached(kind, mid, counters, query=None):
    """Fetch one gismo doc, cached forever under raw/gismo/. Returns doc[0].data or None.

    query overrides the route path for sibling families that share
    this memo and cache. The cache file stays kind_mid.json."""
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
    if query is None:
        query = f"{kind}/{mid}" if kind == "match_statistics" else (
            f"stats_team_lastxextended/{mid}" if kind == "lastxextended"
            else f"stats_match_timeline/{mid}")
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

_step_begin("match_statistics")  # D-28: step reported by name in enrichment_summary.json
print("Fetching match_statistics ...", flush=True)
_valid_stats = []
for mid in sorted(need_stats):
    if not isinstance(mid, int) or mid <= 0:
        stats_calls["failed"] += 1
        note(f"match_statistics/{mid}: invalid match id, skipped")
        continue
    _valid_stats.append(mid)


def _one_stats(mid):
    c = {"fetched": 0, "cache_hit": 0, "failed": 0, "exception_doc": 0}
    return (mid, _compact_stats_doc(gismo_cached("match_statistics", mid, c)), c)


stats_by_id = _parallel_collect("stats", _valid_stats, _one_stats, stats_calls,
                                "gismo_429_503", len(need_stats))
print(f"  match_statistics done: fetched={stats_calls['fetched']} cache_hit={stats_calls['cache_hit']} "
      f"failed={stats_calls['failed']} exception_docs={stats_calls['exception_doc']}", flush=True)
_step_end("match_statistics", _fetch_step_status(stats_calls, len(need_stats)),
          detail=dict(stats_calls, needed=len(need_stats)),
          note_text="nothing to fetch" if len(need_stats) == 0 else None)

_step_begin("match_timeline")  # D-28
print("Fetching timelines ...", flush=True)
_valid_timeline = []
for mid in sorted(need_timeline):
    if not isinstance(mid, int) or mid <= 0:
        timeline_calls["failed"] += 1
        note(f"timeline/{mid}: invalid match id, skipped")
        continue
    _valid_timeline.append(mid)


def _one_timeline(mid):
    c = {"fetched": 0, "cache_hit": 0, "failed": 0, "exception_doc": 0}
    return (mid, _compact_timeline_doc(gismo_cached("timeline", mid, c)), c)


timeline_by_id = _parallel_collect("timelines", _valid_timeline, _one_timeline,
                                   timeline_calls, "gismo_429_503", len(need_timeline))
print(f"  timelines done: fetched={timeline_calls['fetched']} cache_hit={timeline_calls['cache_hit']} "
      f"failed={timeline_calls['failed']} exception_docs={timeline_calls['exception_doc']}", flush=True)
_step_end("match_timeline", _fetch_step_status(timeline_calls, len(need_timeline)),
          detail=dict(timeline_calls, needed=len(need_timeline)),
          note_text="nothing to fetch" if len(need_timeline) == 0 else None)

# ---------------------------------------------------------------- FIX2: lastxextended (league form + corner rates, 1 call/team)
_step_begin("lastxextended")  # D-28
print("Fetching stats_team_lastxextended ...", flush=True)
lastx_by_uid = {}
_need_uids = set()
for ev in target:
    ids = (ev.get("stats") or {}).get("ids") or {}
    for uid in (ids.get("home_uid"), ids.get("away_uid")):
        if isinstance(uid, int):
            _need_uids.add(uid)


def _one_lastx(uid):
    c = {"fetched": 0, "cache_hit": 0, "failed": 0, "exception_doc": 0}
    return (uid, gismo_cached("lastxextended", uid, c), c)


lastx_by_uid = _parallel_collect("lastxextended", sorted(_need_uids), _one_lastx,
                                lastx_calls, "gismo_429_503", len(_need_uids))
print(f"  lastxextended done: fetched={lastx_calls['fetched']} cache_hit={lastx_calls['cache_hit']} "
      f"failed={lastx_calls['failed']} exception_docs={lastx_calls['exception_doc']}", flush=True)
_step_end("lastxextended", _fetch_step_status(lastx_calls, len(_need_uids)),
          detail=dict(lastx_calls, needed=len(_need_uids)),
          note_text="nothing to fetch" if len(_need_uids) == 0 else None)

# ---------------------------------------------------------------- missing fields: 13 gismo route rows (display or shadow only)
# Same host and prefix as every route above, same pacing, same raw
# cache memo. Jobs dedupe by query, so a shared season or team is
# fetched once. A failure marks that route record failed or
# exception. It never blocks the board and never moves a price.
_step_begin("missing_fields_gismo")
missing_fields_results = {}
missing_fields_counters = {}
missing_fields_totals = {"needed": 0, "fetched": 0, "cache_hit": 0,
                         "failed": 0, "exception": 0}
_missing_fields_enabled = (
    _gmf is not None
    and os.environ.get("GOAT_MISSING_FIELDS_GISMO", "1") != "0")
if _missing_fields_enabled:
    _mf_descriptors = []
    for _ev in events:
        _ids = (_ev.get("stats") or {}).get("ids") or {}
        try:
            _mid = int(str(_ev.get("eventId") or "").split(":")[-1])
        except (TypeError, ValueError):
            _mid = None
        _prev = []
        _last = per_fixture_last.get(_ev.get("eventId")) or {}
        for _side in ("home", "away"):
            _last5 = (_last.get(_side) or {}).get("last5") or []
            if _last5:
                _prev.append(_last5[0])
        _mf_descriptors.append({
            "event_id": _ev.get("eventId"), "match_id": _mid,
            "season_id": _ids.get("season_id"),
            "home_uid": _ids.get("home_uid"),
            "away_uid": _ids.get("away_uid"),
            "prev_match_ids": _prev})
    _mf_jobs, _mf_skipped = _gmf.build_jobs(_mf_descriptors)
    _mf_calls = {"fetched": 0, "cache_hit": 0, "failed": 0,
                 "exception_doc": 0}
    print(f"  missing_fields_gismo: {len(_mf_jobs)} unique route jobs, "
          f"{_mf_skipped} invalid id skips", flush=True)

    def _one_missing_field(item):
        _query, _job = item
        _c = {"fetched": 0, "cache_hit": 0, "failed": 0,
              "exception_doc": 0}
        _data = gismo_cached(_job["cache_kind"], _job["cache_key"], _c,
                             query=_query)
        if _c["exception_doc"]:
            _outcome = "exception"
        elif _c["failed"]:
            _outcome = "failed"
        elif _c["cache_hit"]:
            _outcome = "cache_hit"
        else:
            _outcome = "fetched"
        _record = _gmf.parse_route_payload(_job["row"], _data, _job.get("params"))
        _record["query"] = _query
        _record["outcome"] = _outcome
        _record["source"] = "sportradar gismo " + _job["template"]
        if _outcome in ("failed", "exception"):
            _record["status"] = _outcome
            _record["value"] = None
        return (_query, _record, _c)

    missing_fields_results = _parallel_collect(
        "missing_fields_gismo",
        [(j["query"], j) for j in _mf_jobs], _one_missing_field,
        _mf_calls, "gismo_429_503", len(_mf_jobs))
    for _job in _mf_jobs:
        _rec = missing_fields_results.get(_job["query"])
        if _rec is None:
            # Throttle abort left this job unattempted. Record it
            # explicit instead of leaving a silent hole.
            _rec = _gmf.parse_route_payload(_job["row"], None)
            _rec.update({"query": _job["query"], "outcome": "failed",
                         "status": "failed",
                         "source": "sportradar gismo " + _job["template"]})
            missing_fields_results[_job["query"]] = _rec
        _row_c = missing_fields_counters.setdefault(
            _job["row"], {"needed": 0, "fetched": 0, "cache_hit": 0,
                          "failed": 0, "exception": 0})
        _row_c["needed"] += 1
        _row_c[_rec["outcome"]] += 1
        missing_fields_totals["needed"] += 1
        missing_fields_totals[_rec["outcome"]] += 1
    _mf_status = _fetch_step_status(
        {"fetched": missing_fields_totals["fetched"],
         "cache_hit": missing_fields_totals["cache_hit"],
         "failed": missing_fields_totals["failed"]
         + missing_fields_totals["exception"]},
        missing_fields_totals["needed"])
    if _mf_calls.get("throttle_aborted"):
        _mf_status = "failed"
    print(f"  missing_fields_gismo done: {missing_fields_totals}",
          flush=True)
    _step_end("missing_fields_gismo", _mf_status,
              detail={"totals": missing_fields_totals,
                      "by_row": missing_fields_counters,
                      "skipped_invalid_ids": _mf_skipped,
                      "shadow_only": True, "display_only": True,
                      "pricing_promotion": "none"},
              note_text="nothing to fetch"
              if missing_fields_totals["needed"] == 0 else None)
else:
    _mf_reason = ("gismo_missing_fields module not importable"
                  if _gmf is None else
                  "disabled by GOAT_MISSING_FIELDS_GISMO=0")
    note("missing_fields_gismo: " + _mf_reason)
    _step_end("missing_fields_gismo", "missing",
              detail={"totals": missing_fields_totals,
                      "shadow_only": True, "display_only": True,
                      "pricing_promotion": "none"},
              note_text=_mf_reason)

# ---------------------------------------------------------------- FIX2: livescore SSR HTML (referee/venue/position/form/matchday)
# FIX2-LIVESCORE-FETCH-BEGIN
LIVESCORE_URL = "https://livescore.sportybet.com/en/match/{}"


def fetch_livescore_html(mid, counters=None):
    # PARALLEL: `counters` is the worker's per-task dict; when None the
    # module-global livescore_calls is used (sequential callers / tests).
    calls = counters if counters is not None else livescore_calls
    """Fetch one livescore match page (SSR HTML), cached forever under
    raw/livescore/match_{mid}.html. Stub-able: tests replace the module-level
    `session` with a fake and call this directly. Returns text or None.
    Gentle pacing (same 0.15s PACE as gismo). A failure is recorded, never
    raised — the fixture is distilled with NPA + reason instead."""
    try:
        mid = int(mid)
    except (TypeError, ValueError):
        calls["failed"] += 1
        note(f"livescore/{mid}: invalid match id, skipped")
        return None
    path = os.path.join(LIVESCORE_DIR, f"match_{mid}.html")
    try:
        if os.path.exists(path) and os.path.getsize(path) > 0:
            with open(path, encoding="utf-8") as f:
                calls["cache_hit"] += 1
                return f.read()
    except OSError as e:
        note(f"livescore/{mid}: cache read failed: {e}")
    _pace()  # PARALLEL: per-worker pacing clock
    # FIX-FIRST-2 (red-team RT6): retry transient failures. One
    # bare session.get per fixture meant a 429/403 mid-run
    # permanently lost livescore for every remaining fixture.
    # Retry 429/403/5xx and network exceptions (max 3 attempts),
    # honouring Retry-After (capped at 120 s) with escalating
    # backoff (5/15/45 s) otherwise. A 429/403 that survives all
    # attempts sets the run-level "blocked" flag so the block is
    # visible in coverage instead of silent per-fixture NPA.
    _resp = None
    for _attempt in range(3):
        try:
            _resp = _tls_session().get(LIVESCORE_URL.format(mid), timeout=25)
        except Exception as e:
            if _attempt == 2:
                calls["failed"] += 1
                note(f"livescore/{mid}: {type(e).__name__}: {e}")
                return None
            time.sleep((5, 15, 45)[_attempt])
            continue
        if _resp.status_code == 200:
            break
        if _resp.status_code in (429, 403) or _resp.status_code >= 500:
            _note_throttle("livescore_429_403_5xx",
                           _resp.headers.get("Retry-After") if hasattr(_resp, "headers") else None)
            if _attempt == 2:
                break
            _retry_after = (_resp.headers.get("Retry-After")
                            if hasattr(_resp, "headers") else None)
            try:
                _wait = (min(float(_retry_after), 120.0)
                         if _retry_after is not None
                         else (5, 15, 45)[_attempt])
            except (TypeError, ValueError):
                _wait = (5, 15, 45)[_attempt]
            time.sleep(_wait)
            continue
        break
    if _resp is None:
        calls["failed"] += 1
        note(f"livescore/{mid}: no response")
        return None
    if _resp.status_code != 200:
        calls["failed"] += 1
        if _resp.status_code in (429, 403):
            calls["blocked"] = True
        note(f"livescore/{mid}: HTTP {_resp.status_code}")
        return None
    text = _resp.text or ""
    if not text:
        calls["failed"] += 1
        note(f"livescore/{mid}: empty response")
        return None
    # FIX-FIRST (review F13): validate before caching — a 200 carrying a
    # bot-wall / error page must never be cached as the fixture's page
    # (the cache has no TTL, so one bad fetch poisons every later run).
    # A real StatsHub match page embeds its own match id and is a large
    # SSR document (saved sample 72221462: 207 KB, id present twice,
    # "League Position" present); a challenge/error page has neither.
    _low = text.lower()
    if (str(mid) not in text or len(text) < 5000
            or "attention required" in _low or "cf-turnstile" in _low
            or "challenge-platform" in _low):
        calls["failed"] += 1
        note(f"livescore/{mid}: unexpected page content (not a match "
             f"page), not cached")
        return None
    try:
        os.makedirs(LIVESCORE_DIR, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    except OSError as e:
        note(f"livescore/{mid}: cache write failed: {e}")
    calls["fetched"] += 1
    return text
# FIX2-LIVESCORE-FETCH-END


def _match_no(ev):
    """Numeric match id from an eventId like 'sr:match:72221462'."""
    try:
        return int(str(ev.get("eventId") or "").split(":")[-1])
    except (TypeError, ValueError):
        return None


_step_begin("livescore")  # D-28
print("Fetching livescore match pages ...", flush=True)
_valid_ls = []
for ev in events:
    mid = _match_no(ev)
    if mid is None:
        livescore_calls["failed"] += 1
        note(f"livescore/{ev.get('eventId')}: no numeric match id")
        continue
    _valid_ls.append((ev["eventId"], mid))


def _one_livescore(item):
    event_id, mid = item
    c = {"fetched": 0, "cache_hit": 0, "failed": 0, "blocked": False}
    return (event_id, fetch_livescore_html(mid, c), c)


livescore_html_by_event = _parallel_collect("livescore", _valid_ls, _one_livescore,
                                            livescore_calls, "livescore_429_403_5xx",
                                            len(events))
print(f"  livescore done: fetched={livescore_calls['fetched']} cache_hit={livescore_calls['cache_hit']} "
      f"failed={livescore_calls['failed']}", flush=True)
_step_end("livescore", _fetch_step_status(livescore_calls, len(events)),
          detail=dict(livescore_calls, needed=len(events)),
          note_text="nothing to fetch" if len(events) == 0 else None)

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
    _match = data.get("match") or {}
    out = {"home": {}, "away": {}, "season_id": _match.get("_seasonid"),
           "match_id": _match.get("_id"),
           # Kickoff epoch seconds, carried so the league-mean prior can
           # apply a per-fixture cutoff (lane 4459 item 5). Absent stays
           # None and the prior builder excludes and counts the row.
           "uts": (_match.get("time") or {}).get("uts")}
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

# League-mean prior rows from the fetched match_statistics population.
# Lane 4459 item 5: no run-wide pool. team_rates builds the prior per
# fixture through prior_cutoff.build_prior, which applies a strict
# kickoff cutoff, suspect-zero exclusion, and labelled fallbacks, and
# prints the denominator. A match played after fixture A kickoff,
# fetched for later fixture B, can no longer enter fixture A prior.
from prior_cutoff import build_prior as _build_prior  # noqa: E402
from prior_cutoff import season_average_as_of as _season_average_as_of  # noqa: E402
prior_rows = [{"match_id": mid, "season_id": st.get("season_id"),
               "uts": st.get("uts"), "home": st.get("home") or {},
               "away": st.get("away") or {}}
              for mid, st in parsed_stats.items()]
print(f"  league-mean prior rows prepared: {len(prior_rows)} matches", flush=True)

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
        # First half corners (21 Dec 2026 archive partials, shadow
        # only): the timeline parser already counts first half
        # corners per played match. A match with no held timeline,
        # or with corners excluded as suspect, contributes no
        # value. Nothing is estimated from the full match count.
        _tl = parsed_timeline.get(mid)
        if _tl is not None and "corners" not in excl:
            row["first_half_corners_for"] = \
                (_tl.get("corners_1h") or {}).get(tside)
            row["first_half_corners_against"] = \
                (_tl.get("corners_1h") or {}).get(oside)
        else:
            row["first_half_corners_for"] = None
            row["first_half_corners_against"] = None
        per_match.append(row)
    usable = [r for r in per_match if r["usable"]]
    n = len(usable)
    # League prior for this fixture only: season pool of matches that
    # kicked off strictly before this fixture, suspect exclusions
    # applied, denominator and fallback label printed on every row.
    sid = (ev.get("stats") or {}).get("ids", {}).get("season_id")
    _ko_uts = parse_ko(ev["kickoff_wat"]).timestamp()
    priors = _build_prior(
        prior_rows, sid if isinstance(sid, int) else None, _ko_uts,
        ("corners", "shots_on_target", "shots_off_target", "shots_blocked",
         "goal_attempts", "fouls", "offsides", "yellow_cards", "red_cards",
         "possession", "free_kicks"),
        suspect=suspect, own_match_ids=last5)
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
        _prior_rec = priors.get(fam) or {}
        prior = _prior_rec.get("value")
        out[fam] = {"for_avg_raw": round(raw_for, 2) if raw_for is not None else None,
                    "for_avg": shrink(raw_for, len(fors), prior),
                    "for_n": len(fors),
                    "against_avg_raw": round(raw_ags, 2) if raw_ags is not None else None,
                    "against_avg": shrink(raw_ags, len(ags), prior),
                    "against_n": len(ags),
                    "league_mean_prior": round(prior, 2) if prior is not None else None,
                    "prior_denominator": _prior_rec.get("denominator", 0),
                    "prior_source": _prior_rec.get("source", "prior_missing"),
                    "prior_cutoff_uts": _prior_rec.get("cutoff_uts"),
                    "prior_suspect_excluded": _prior_rec.get("suspect_excluded", 0),
                    "prior_own_window_overlap": _prior_rec.get("own_window_overlap", 0)}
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
    # First half corners average over the held timeline sample.
    _fh_for = [r["first_half_corners_for"] for r in usable
               if r.get("first_half_corners_for") is not None]
    _fh_against = [r["first_half_corners_against"] for r in usable
                   if r.get("first_half_corners_against") is not None]
    out["first_half_corners"] = {
        "for_avg": round(sum(_fh_for) / len(_fh_for), 2)
        if _fh_for else None,
        "for_n": len(_fh_for),
        "against_avg": round(sum(_fh_against) / len(_fh_against), 2)
        if _fh_against else None,
        "against_n": len(_fh_against),
        "shadow_only": True,
        "source": "sportradar gismo stats_match_timeline first "
                  "half corner counts, last five played matches",
    }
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
                "scope": ev["league"],
                "status": "Not publicly available - no played matches in season file"}
    return {"matches": n, "scope": ev["league"],
            "two_plus_goal_half_matches": k,
            "avg_1h_goals_for": round(p1_for / n, 2), "avg_2h_goals_for": round(p2_for / n, 2),
            "avg_1h_goals_against": round(p1_ags / n, 2), "avg_2h_goals_against": round(p2_ags / n, 2),
            "status": "Verified" + (" - SMALL SAMPLE n<=2: competition-scoped, do not read as a season rate" if n <= 2 else "")}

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

def distill_additions(ev):
    s = ev.get("stats") or {}
    ids = s.get("ids") or {}
    out = {"uniqueteamstats_extra": {}, "funfacts": [],
           "manager": {},
           "formation": {}, "xi_age": {}, "avg_squad_players": {}, "statscoverage": {}, "statscoverage_missing": [],
           "first_half_corner_markets": [], "next5": {},
           # FIX2: distilled from already-cached payloads (never distilled before)
           "season_goals_bands": {}, "top_scorers_season": [],
           "top_assisters_season": [], "pitch_size": None, "travel_distance": None}
    # statscoverage
    try:
        sc = (s.get("match_info") or [{}])[0]["data"].get("statscoverage") or {}
        out["statscoverage"] = sc
        out["statscoverage_missing"] = sorted(k for k, v in sc.items() if not v)
    except Exception:
        pass
    # funfacts strings + typed facts[] kept typed (audit fix 5: the
    # comment claimed the typed array was kept; it was dropped).
    try:
        ff = (s.get("funfacts") or [{}])[0].get("data") or {}
        out["funfacts"] = ff.get("funfacts") or []
    except Exception:
        pass
    out["funfacts_typed"] = (_bs.distil_funfacts_typed(s.get("funfacts"))
                             if _bs else None)
    # Audit fix 5: season referee roster + card leaders (formerly
    # orphaned dead cache). Referee id from match_info for the roster
    # membership check; identity-only, no cards/game invented.
    _ref_id = None
    try:
        _ref_id = (((s.get("match_info") or [{}])[0].get("data") or {})
                   .get("referee") or {}).get("_id")
    except Exception:
        pass
    out["season_referees"] = (
        _bs.distil_season_referees(s.get("stats_season_referees"), _ref_id)
        if _bs else None)
    out["season_topcards"] = (
        _bs.distil_season_topcards(s.get("stats_season_topcards"))
        if _bs else None)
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
            # FIX2: clean_sheet and goals_scored were NEVER distilled at all
            # (present for every team in uniqueteamstats; clean_sheet carries
            # total only, no average — keep as returned, do not invent one)
            for k in ("clean_sheet", "goals_scored"):
                v = uq.get(k) or {}
                if isinstance(v, dict) and ("average" in v or "total" in v):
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
    # FIX2: 15-min goal bands per team (cached stats_season_goals, never
    # distilled before) + season-wide top scorers/assisters (cached
    # stats_season_topgoals/topassists, never distilled before — SEASON
    # leaders, not per-team: the payload carries no team uid per player)
    for side in ("home", "away"):
        uid = ids.get(f"{side}_uid")
        out["season_goals_bands"][side] = season_goals_bands(
            s.get("stats_season_goals") or [], uid) if uid else None
    out["top_scorers_season"] = season_leaders(s.get("stats_season_topgoals") or [], "goals")
    out["top_assisters_season"] = season_leaders(s.get("stats_season_topassists") or [], "assists")
    # FIX2: pitch size + travel distance from the already-fetched match_info
    # (pitchsize present on 141/720 on 5 Dec; distance on 339/725). Units
    # are as returned by gismo and are NOT documented — stored raw, never
    # converted or interpreted as metres.
    try:
        mi = (s.get("match_info") or [{}])[0].get("data") or {}
        out["pitch_size"] = (mi.get("stadium") or {}).get("pitchsize")
        out["travel_distance"] = (mi.get("match") or {}).get("distance")
    except Exception:
        pass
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

def over_pct(ou, line, half="ft", scope="total"):
    """Over % for one line. FIX2: scope/ half were hardcoded to total.ft —
    halftime (p1/p2) and home/away splits from the same cached doc were
    dropped. scope in ("total", "home", "away"); half in ("ft", "p1", "p2")."""
    try:
        cell = ((ou.get(scope) or {}).get(half) or {}).get(line) or {}
        return ou_pct_from_cell(cell)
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
    with open(os.path.join(RAW, "sportlist_20261202.json"), "w") as f:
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
# --- RSS-NEWS-JOIN-BEGIN (Slice B, RSS adapt, 5 Dec 2026) ---
# Load the per-team RSS news file (written by rss_news.py at the 22:00 prep
# fetch / 03:00 join) ONCE, before the per-fixture loop. The consumer
# (rss_news_consumer.py, lands beside this file in the run folder) applies
# ORACLE's consumer rules verbatim (bot-check/squad drops, <=6 rows/team,
# 300-char summaries, 48h freshness gate, conflict/stale/unverified flags).
# Fail-closed, never blocking: a missing/unparseable file, a missing
# consumer module, or a per-fixture join error all degrade to a
# status 'no_news' block with a logged note — the run continues.
_rss_teams = {}
_rss_fetched_at = ""
_rss_consumer = None
try:
    import rss_news_consumer as _rss_consumer
except Exception as _rss_e:
    note("rss_news: rss_news_consumer not importable (%s); news blocks will be no_news" % _rss_e)


def _rss_no_news():
    """Empty `news` block (status 'no_news'); used when there is no RSS
    data for the run or the join failed. Never an error, never a negative."""
    _empty_side = {"rows": [], "stale": 0, "unverified": 0, "conflicts": 0,
                   "supports_recommendation": False, "conflict_entities": [],
                   "stale_summaries": [], "unverified_summaries": [], "dropped": 0}
    return {"source": "rss", "fetched_at": _rss_fetched_at,
            "home": dict(_empty_side), "away": dict(_empty_side),
            "total_rows": 0, "status": "no_news"}


if _rss_consumer is not None:
    _rss_date = os.path.basename(WORK)
    _rss_path = os.path.join(WORK, "rss_news_%s.json" % _rss_date)
    try:
        with open(_rss_path, encoding="utf-8") as _rf:
            _rss_data = json.load(_rf)
        _rss_teams = _rss_data.get("teams") or {}
        _rss_fetched_at = _rss_data.get("fetched_at_utc") or ""
    except Exception as _rss_e:
        note("rss_news: %s missing/unparseable (%s); news blocks will be no_news"
             % (_rss_path, _rss_e))
        _rss_teams = {}
# --- RSS-NEWS-JOIN-END ---
# --- LIVESCORE-PREP-JOIN-BEGIN (Phase B, 5 Dec 2026) ---
# Load livescore_prep_<date>.json (22:00 prep: referee season averages +
# season top cards) and livescore_packet_<date>.json (Phase B: squads,
# player stats, H2H, match-get) ONCE, before the per-fixture loop.
# livescore_join.py lands beside this file in the run folder (same pattern
# as rss_news_consumer.py). Fail-closed, never blocking: a missing or
# unparseable file degrades every fixture to a no_livescore_prep /
# no_livescore_packet block and referee_averages stays NPA — the run
# continues. Livescore never changes a price or a pick.
_ls_prep = None
_ls_prep_note = None
_ls_packet = None
_ls_packet_note = None
try:
    import livescore_join as _ls_join
    _ls_prep, _ls_prep_note = _ls_join.load_livescore_prep(WORK, os.path.basename(WORK))
    _ls_packet, _ls_packet_note = _ls_join.load_livescore_packet(WORK, os.path.basename(WORK))
    if _ls_prep_note:
        note("livescore_prep: %s" % _ls_prep_note)
    if _ls_packet_note:
        note("livescore_packet: %s" % _ls_packet_note)
    # Morning referee fill (20 Dec 2026): prep rows left pending at
    # 22:00 resolve now from the morning match_info identities.
    # Fail-open, kill switch GOAT_REFEREE_FILL=0, rate-limit stop
    # inside the fill; unfilled rows stay pending and neutral.
    if _ls_prep:
        try:
            import livescore_referee as _ls_ref
            _ref_idents = {}
            for _ev in events:
                _mi = ((_ev.get("stats") or {}).get("match_info") or [{}])
                _data = (_mi[0] or {}).get("data") if _mi else None
                if isinstance(_data, dict) and _ev.get("eventId"):
                    _ref_idents[_ev["eventId"]] = \
                        _ls_ref.extract_fixture_identity(_data)
            _ls_prep, _ref_counts = _ls_ref.fill_pending_referee_rows(
                _ls_prep, _ref_idents,
                cache_dir=os.path.join(WORK, "livescore_cache"))
            note("referee morning fill: %s" % _ref_counts)
        except Exception as _ref_e:
            note("referee morning fill skipped (%s); rows stay pending"
                 % _ref_e)
except Exception as _ls_e:
    note("livescore_join: livescore_join not importable (%s); referee averages + top cards will stay NPA" % _ls_e)
    _ls_join = None
# --- LIVESCORE-PREP-JOIN-END ---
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
    # --- non-goal rates + goal timing (target fixtures: FIX2 rule, every
    # fixture with played matches — see the target rule above)
    if ev["eventId"] in per_fixture_last:
        rates = {}
        timing = {}
        for side in ("home", "away"):
            rates[side] = team_rates(ev, side)
            timing[side] = team_goal_timing(ev, side)
        # FIX2 (Fix 3): corner rates from lastxextended alongside the
        # match_statistics path (2 calls/fixture, league-filtered), plus a
        # clearly-labelled SEASON AVERAGE fallback where last-5 is absent.
        # Neither replaces the other: both stay in the packet, each with
        # its own source, so analysis can compare them.
        for side in ("home", "away"):
            uid = ids.get(f"{side}_uid")
            season_id = ids.get("season_id")
            lx_data = lastx_by_uid.get(uid) if isinstance(uid, int) else None
            lx_matches = (lx_data or {}).get("matches") if isinstance(lx_data, dict) else None
            if lx_matches is not None and isinstance(season_id, int):
                rates[side]["corners_lastxextended"] = derive_corner_rates_lastx(
                    lx_matches, uid, season_id, ko_uts)
            else:
                rates[side]["corners_lastxextended"] = {
                    "for_avg": None, "against_avg": None, "for_n": 0, "against_n": 0,
                    "matches_considered": 0,
                    "source": "sportradar gismo stats_team_lastxextended (league-season filtered, corners per match)",
                    "status": "Not publicly available - no lastxextended data for this team/season"}
            uq = find_unique(ev, uid) if isinstance(uid, int) else None
            _as_of = s.get("retrieved_at")
            rates[side]["season_average_fallback"] = season_avg_fallback(
                uq, as_of=_as_of or RUN_TS, ko_uts=ko_uts,
                as_of_source=("stats_retrieved_at" if _as_of
                              else "enrich_run_ts"))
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
                                 "status": "Not acquired - no played matches in season file for either team before kickoff (FIX2 target rule)",
                                 "home": None, "away": None}
        rec["goal_timing"] = {"source": "sportradar gismo stats_match_timeline (last 10 played matches)",
                              "retrieved_at": RUN_TS, "home": None, "away": None,
                              "status": "Not acquired - no played matches; halves split below is the fallback"}
    # halves goal split for every fixture (from cached season fixtures, no new calls)
    rec["goal_timing_halves"] = {side: halves_split(ev, side) for side in ("home", "away")}
    rec["goal_timing_halves"]["source"] = "sportradar gismo stats_season_fixtures (cached)"
    rec["goal_timing_halves"]["retrieved_at"] = RUN_TS
    # --- distill additions (d) for every fixture
    rec["distill_additions"] = distill_additions(ev)
    # Bind `add` here, not only in the per_fixture_last branch above:
    # a non-target fixture never enters that branch, so `add` was
    # unbound when match_context read add["pitch_size"] below
    # (NameError on a zero-target slate), and on a mixed slate a
    # non-target fixture silently reused the previous fixture's `add`.
    add = rec["distill_additions"]
    # --- FIX2 livescore (Peter 5 Dec ~15:06 WAT routing: livescore belongs
    # in ENRICHMENT, not the verifier). SSR HTML per fixture, parsed
    # stdlib-only. Gismo values are NOT overwritten: livescore referee /
    # position / form sit side-by-side with them, and the agreement flags
    # (filled at the end of this fixture's loop, once table position and
    # form_last5 are known) let a later cross-check flag disagreements.
    # Statistics-tab values are NOT included (client-side; data API
    # unidentified — item-7 browser follow-up).
    _ls_html = livescore_html_by_event.get(ev["eventId"])
    _ls = parse_livescore_html(_ls_html, ev["home"], ev["away"])
    rec["livescore"] = {
        "source": "livescore.sportybet.com/en/match/{id} (Sportradar StatsHub, client bookie2, SSR HTML)",
        "retrieved_at": RUN_TS,
        "status": "Verified" if _ls_html and not _ls["missing"] else (
            "Not publicly available - livescore page fetch failed" if not _ls_html
            else "Partial - some livescore fields absent: " + ", ".join(_ls["missing"])),
        "match_id": _match_no(ev),
        "referee": _ls["referee"],
        "matchday": _ls["matchday"],
        "stadium": _ls["stadium"],
        "teams": _ls["teams"],
        "missing_fields": _ls["missing"],
        "agreement": None,  # filled below, after table position + form_last5
        "note": "Overview fields only. Statistics-tab per-match values "
                "(shots/corners/possession) are NOT in this block — they load "
                "client-side and their data API is unidentified.",
    }
    # --- Stats_to_acquire families (e)
    fam = {}
    # match performance
    mp = {}
    for side in ("home", "away"):
        uid = ids.get(f"{side}_uid")
        row = find_table_row(ev, uid) if uid else None
        ou = ou_summary(ev, uid) if uid else None
        rd, last_date = rest_days(ev, side)
        # form last 5 — FIX2 (Fix 2, highest priority). The old code took
        # fl[-5:] on a most-recent-first list = matches 6-10 ago, stale by
        # five matches on EVERY fixture (Villa showed LDLWW, true WDDDD).
        # Better fix (implemented): league form from stats_team_lastxextended
        # — one call per team, filtered to the fixture season, sorted by
        # time.uts desc, take 5. That also strips cup/Europe ties out of
        # league form. Fallback: stats_match_form fl[:5] (minimal fix) with
        # the source recorded, so the packet always says which route the
        # form5 came from. The all-competitions fl[:5] string is kept as a
        # separate cell for cross-checks (e.g. vs livescore WDL).
        form5 = None
        form_source = None
        form_n = 0
        lx_data = lastx_by_uid.get(uid) if isinstance(uid, int) else None
        lx_matches = (lx_data or {}).get("matches") if isinstance(lx_data, dict) else None
        _season_id = ids.get("season_id")
        if lx_matches is not None and isinstance(_season_id, int):
            _lx = derive_league_form_last5(lx_matches, uid, _season_id, ko_uts)
            form5, form_n = _lx["form5"], _lx["n"]
            form_source = _lx["source"]
        form5_all = None
        try:
            teams = (s.get("form") or [{}])[0]["data"]["teams"]
            form5_all, _n_all = derive_form_last5_from_formdoc(
                {"teams": teams}, side)
        except Exception:
            pass
        if form5 is None and form5_all is not None:
            form5, form_n = form5_all, _n_all
            form_source = ("sportradar gismo stats_match_form (all competitions, "
                           "fallback — no lastxextended data for this team/season)")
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
        # FIX2 (Fix 2, cup rates): every competition-scoped rate carries its
        # sample size + scope. An n<=2 cup rate (e.g. CAF OU matches=1,
        # Belgian Cup 0%/100% from a single tie) must never read as a
        # season rate. The flag travels with the over % cells below.
        ou_flag = cup_rate_flag(ou.get("matches") if ou else None, ev["league"])
        ou_splits = ou_split_rates(ou) if ou else None
        tsplits = table_splits(row) if row else None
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
            "form_last5": val(form5, form_source or "sportradar gismo stats_match_form",
                              "Verified" if form5 else NPA,
                              note_text=f"league last-5, n={form_n}" if form5 else None),
            "form_last5_all_comps": val(form5_all, "sportradar gismo stats_match_form",
                                        "Verified" if form5_all else NPA,
                                        note_text="All-competitions last-5 (most-recent-first, fl[:5]); "
                                                  "kept for cross-check vs livescore WDL"),
            "rest_days": val(rd, "sportradar gismo stats_season_fixtures",
                            "Verified" if rd is not None else NPA,
                            note_text=f"last played {last_date}" if last_date else None),
            "over25_pct": val(over_pct(ou, "2.5") if ou else None,
                              "sportradar gismo stats_season_overunder",
                              "Verified" if ou else NPA,
                              note_text=ou_flag["label"] if ou_flag["small_sample"] else None),
            "over15_pct": val(over_pct(ou, "1.5") if ou else None,
                              "sportradar gismo stats_season_overunder",
                              "Verified" if ou else NPA,
                              note_text=ou_flag["label"] if ou_flag["small_sample"] else None),
            "over35_pct": val(over_pct(ou, "3.5") if ou else None,
                              "sportradar gismo stats_season_overunder",
                              "Verified" if ou else NPA,
                              note_text=ou_flag["label"] if ou_flag["small_sample"] else None),
            # FIX2: sample size + competition scope next to every O/U rate
            "over_pct_sample": val({"matches": ou_flag["matches"], "scope": ou_flag["scope"],
                                    "season_id": _season_id,
                                    "small_sample": ou_flag["small_sample"],
                                    "label": ou_flag["label"]},
                                   "sportradar gismo stats_season_overunder",
                                   "Verified" if ou else NPA),
            # FIX2: halftime (p1/p2) + home/away O/U splits — same cached
            # doc, previously only total.ft was used
            "over15_p1_pct": val((ou_splits or {}).get("halftime", {}).get("p1", {}).get("1.5") if ou_splits else None,
                                 "sportradar gismo stats_season_overunder (total, 1st half)",
                                 "Verified" if ou_splits else NPA,
                                 note_text=ou_flag["label"] if ou_flag["small_sample"] else None),
            "over25_p1_pct": val((ou_splits or {}).get("halftime", {}).get("p1", {}).get("2.5") if ou_splits else None,
                                 "sportradar gismo stats_season_overunder (total, 1st half)",
                                 "Verified" if ou_splits else NPA,
                                 note_text=ou_flag["label"] if ou_flag["small_sample"] else None),
            "over15_p2_pct": val((ou_splits or {}).get("halftime", {}).get("p2", {}).get("1.5") if ou_splits else None,
                                 "sportradar gismo stats_season_overunder (total, 2nd half)",
                                 "Verified" if ou_splits else NPA,
                                 note_text=ou_flag["label"] if ou_flag["small_sample"] else None),
            "over25_p2_pct": val((ou_splits or {}).get("halftime", {}).get("p2", {}).get("2.5") if ou_splits else None,
                                 "sportradar gismo stats_season_overunder (total, 2nd half)",
                                 "Verified" if ou_splits else NPA,
                                 note_text=ou_flag["label"] if ou_flag["small_sample"] else None),
            "over25_home_pct": val((ou_splits or {}).get("home", {}).get("2.5") if ou_splits else None,
                                   "sportradar gismo stats_season_overunder (home matches)",
                                   "Verified" if ou_splits else NPA,
                                   note_text=ou_flag["label"] if ou_flag["small_sample"] else None),
            "over25_away_pct": val((ou_splits or {}).get("away", {}).get("2.5") if ou_splits else None,
                                   "sportradar gismo stats_season_overunder (away matches)",
                                   "Verified" if ou_splits else NPA,
                                   note_text=ou_flag["label"] if ou_flag["small_sample"] else None),
            # FIX2: home/away table splits — same cached doc, previously
            # only pointsTotal/total/pos were used
            "ppg_home": val((tsplits or {}).get("ppg_home") if tsplits else None,
                            "sportradar gismo stats_season_tables (home split)",
                            "Verified" if tsplits else NPA),
            "ppg_away": val((tsplits or {}).get("ppg_away") if tsplits else None,
                            "sportradar gismo stats_season_tables (away split)",
                            "Verified" if tsplits else NPA),
            "win_pct_home": val((tsplits or {}).get("win_pct_home") if tsplits else None,
                               "sportradar gismo stats_season_tables (home split)",
                               "Verified" if tsplits else NPA),
            "win_pct_away": val((tsplits or {}).get("win_pct_away") if tsplits else None,
                               "sportradar gismo stats_season_tables (away split)",
                               "Verified" if tsplits else NPA),
            "goal_diff_home": val((tsplits or {}).get("goal_diff_home") if tsplits else None,
                                  "sportradar gismo stats_season_tables (home split)",
                                  "Verified" if tsplits else NPA),
            "goal_diff_away": val((tsplits or {}).get("goal_diff_away") if tsplits else None,
                                  "sportradar gismo stats_season_tables (away split)",
                                  "Verified" if tsplits else NPA),
            "league_position_home": val((tsplits or {}).get("league_position_home") if tsplits else None,
                                        "sportradar gismo stats_season_tables (home split)",
                                        "Verified" if tsplits else NPA),
            "league_position_away": val((tsplits or {}).get("league_position_away") if tsplits else None,
                                        "sportradar gismo stats_season_tables (away split)",
                                        "Verified" if tsplits else NPA),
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
                "Verified" if ou else NPA,
                note_text=ou_flag["label"] if ou_flag["small_sample"] else None),
            "failed_to_score_pct_last10": val(fts, "sportradar gismo stats_season_fixtures",
                                              "Verified" if fts is not None else NPA,
                                              note_text=f"n={len(mine)} played matches" if mine else None),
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
    # D-25: store the head-to-head as a LIST OF MATCHES (dates, scores,
    # competition ids) so the average can always be recomputed from the
    # list. The aggregates above are kept for the card; avg_goals must
    # equal the mean of the stored list's total_goals. qualifying_meetings
    # counts the meetings that may move the expected total (same
    # competition, within 36 months); most_recent is the latest meeting's
    # date. The fallback builds the same record shape when the
    # quarantine module is absent (old run-folder copy).
    try:
        if _RATE_QUARANTINE_AVAILABLE:
            _all, _qual, _info = _rq.distill_h2h(
                s.get("h2h"), ko_uts,
                _rq.fixture_competition_ids(ev, s.get("h2h")))
            h2h["matches"] = _all
            h2h["qualifying_meetings"] = _info["meetings_qualifying"]
            h2h["most_recent"] = _info["most_recent_date"]
        else:
            _recs = []
            for _m in hm:
                _ft = (_m.get("periods") or {}).get("ft") or {}
                _td = (_m.get("time") or {})
                _uts = _td.get("uts")
                _recs.append({
                    "match_id": _m.get("_id"),
                    "kickoff_uts": _uts,
                    "date": _td.get("date"),
                    "competition_tid": _m.get("_tid"),
                    "competition_utid": _m.get("_utid"),
                    "home_goals": _ft.get("home"),
                    "away_goals": _ft.get("away"),
                    "total_goals": (_ft.get("home") or 0) + (_ft.get("away") or 0),
                    "home_uid": ((_m.get("teams") or {}).get("home") or {}).get("uid"),
                    "away_uid": ((_m.get("teams") or {}).get("away") or {}).get("uid"),
                })
            h2h["matches"] = _recs
            h2h["qualifying_meetings"] = None
            h2h["most_recent"] = None
    except Exception:
        h2h["matches"] = []
        h2h["qualifying_meetings"] = None
        h2h["most_recent"] = None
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
            # goals_scored.average (verified on the 7 Dec run: 1799 team
            # entries), but this block never wrote the key, so every
            # season lambda was None slate-wide. Mirrors the defensive
            # goals_conceded_per_match entry below.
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
            # F-355 shadow only: separate field, never blended into xg,
            # never a selection input until Peter promotion.
            "apwin_xg": val(
                ((APWIN_SHADOW.get(ev.get("eventId")) or {}).get(side) or {}).get("apwin_xg"),
                "APWin season xG (method unknown, shadow)",
                "Verified" if ((APWIN_SHADOW.get(ev.get("eventId")) or {}).get(side) or {}).get("apwin_xg") is not None else NPA,
                note_text="F-355 shadow: identity+freshness gated; not used in selections"),
            "npxg": val(None, "none", NPA,
                        note_text="No keyless source exposes npxG for this slate (Understat returns HTML not JSON; FBref no longer an xG source)"),
            "psxg": val(None, "none", NPA, note_text="No keyless source exposes PSxG for this slate"),
            "big_chances_created": val(None, "none", NPA, note_text="No keyless source exposes big chances for this slate"),
            "field_tilt_pct": val(None, "none", NPA, note_text="No keyless source exposes field tilt. Shadow only under its registered promotion bar; no pricing use."),
            "first_half_corners": val(
                (((rec.get("non_goal_rates") or {}).get(side) or {})
                 .get("first_half_corners") or {}).get("for_avg"),
                "sportradar gismo stats_match_timeline first half "
                "corner counts, last five played matches",
                "Verified" if (((rec.get("non_goal_rates") or {})
                                .get(side) or {})
                               .get("first_half_corners") or {})
                .get("for_avg") is not None else NPA,
                note_text="Average first half corners won per match. "
                          "Shadow only under its registered "
                          "promotion bar; no pricing use. The full "
                          "for and against record sits in "
                          "non_goal_rates."),
            "ppda": val(None, "none", NPA, note_text="No keyless source exposes PPDA"),
            "set_piece_xg": val(None, "none", NPA, note_text="No keyless source exposes set-piece xG"),
            "progressive_passes_carries": val(None, "none", NPA, note_text="No keyless source exposes progressive actions"),
        }
        dfn[side] = {
            "xga": val((xg or {}).get("xg_conceded") if isinstance(xg, dict) else None,
                       "fotmob team table xG conceded (season, current 2026/27)",
                       "Verified" if xg and (xg.get("xg_conceded") is not None) else NPA,
                       retrieved_at=fot_ts),
            "apwin_xga": val(
                ((APWIN_SHADOW.get(ev.get("eventId")) or {}).get(side) or {}).get("apwin_xga"),
                "APWin season xGA (method unknown, shadow)",
                "Verified" if ((APWIN_SHADOW.get(ev.get("eventId")) or {}).get(side) or {}).get("apwin_xga") is not None else NPA,
                note_text="F-355 shadow: identity+freshness gated; not used in selections"),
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
        "pitch_surface": val(None, "none", NPA, note_text="No keyless source exposes pitch surface (type) for this slate"),
        "pitch_dimensions": val(add["pitch_size"], "sportradar gismo match_info stadium.pitchsize",
                                "Verified" if add["pitch_size"] else NPA,
                                note_text="FIX2: distilled from already-fetched match_info (was hardcoded NPA). "
                                          "Units as returned by gismo, not documented — stored raw, never interpreted as metres."),
        "altitude_m": val(wxv.get("elevation_m") if wxv else None,
                         (wx.get("source") or "weather") + " elevation",
                         "Verified" if wxv and wxv.get("elevation_m") is not None else NPA,
                         retrieved_at=wx.get("retrieved_at") or RUN_TS),
        "live_context": val(
            __import__("context_live").build_live_context(
                weather=({"status": "present", "value": wxv,
                          "provenance": wx.get("source"),
                          "attribution": wx.get("attribution")}
                         if wxv else None),
                schedule={"status": "present" if add["travel_distance"] is not None else "missing",
                          "value": {"travel_km": add["travel_distance"],
                                    "altitude_m": wxv.get("elevation_m") if wxv else None},
                          "provenance": "held_schedule_and_venue_records"},
                xg={"status": "present", "kind": "apwin_labelled",
                    "value": (APWIN_SHADOW.get(ev.get("eventId")) or {}),
                    "provenance": "APWin season xG/xGA, method unknown, labelled, never blended into xg"}
                if APWIN_SHADOW.get(ev.get("eventId")) else None),
            "context_live live packet: MET Norway weather, held schedule arithmetic, labelled APWin xG provenance; news and results cross check blocked_by_licence, missing stays missing",
            "Verified"),
        "travel_distance": val(add["travel_distance"], "sportradar gismo match_info match.distance",
                               "Verified" if add["travel_distance"] is not None else NPA,
                               note_text="FIX2: distilled from already-fetched match_info (was hardcoded NPA). "
                                         "Unit not documented in the payload — value stored as returned."),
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
    # FIX2 (Fix 5): book's own per-outcome probability + lastOddsChangeTime.
    # Accepted from the event dict when present; on the 5 Dec events.json
    # they are ABSENT because acquire.py:260-275 flattens markets to
    # {id,name,desc,group,status,outcomes{desc:odds}} and drops both fields.
    # Dependency: Agent A (acquire fix 1) must carry per-outcome probability
    # + lastOddsChangeTime through events.json for these cells to populate.
    # Until then they stay NPA with the reason — never invented.
    _book = book_probabilities_from_event(ev)
    # Audit fix 4: consume the stored book probability + lastOddsChangeTime
    # instead of merely storing them — devig cross-check (flag markets
    # whose book probabilities disagree with their own odds) and an
    # odds-staleness bucket aged against the true fetch time.
    _odds = ev.get("odds") or {}
    _xcheck = (_bs.book_probability_crosscheck(_odds.get("markets"))
               if _bs else None)
    _stale = (_bs.odds_staleness(_odds.get("lastOddsChangeTime"),
                                 _odds.get("retrieved_at"))
              if _bs else None)
    _early_payout = _odds.get("early_payout") or (
        _bs.early_payout_summary(_odds.get("markets")) if _bs else None)
    _main_line = _odds.get("main_line_markets") or (
        _bs.main_line_markets(_odds.get("markets")) if _bs else None)
    mkt = {
        "current_odds_1x2_bookie": val(x12, "bookie:event (Nigeria)",
                                         "Verified" if x12 else NPA,
                                         retrieved_at=(ev.get("odds") or {}).get("retrieved_at") or RUN_TS),
        "book_outcome_probabilities": val((_book or {}).get("probabilities") if _book else None,
                                          "bookie:event per-outcome probability (the book's own implied probability per outcome)",
                                          "Verified" if _book and _book.get("probabilities") else NPA,
                                          note_text=None if (_book and _book.get("probabilities")) else
                                          "Not carried by acquire.py (flatten drops per-outcome probability; Agent A fix 1 dependency)"),
        "last_odds_change_time": val((_book or {}).get("last_odds_change_time") if _book else None,
                                     "bookie:event lastOddsChangeTime",
                                     "Verified" if _book and _book.get("last_odds_change_time") is not None else NPA,
                                     note_text=None if (_book and _book.get("last_odds_change_time") is not None) else
                                     "Not carried by acquire.py (flatten drops lastOddsChangeTime; Agent A fix 1 dependency)"),
        "book_probability_crosscheck": val(
            _xcheck, "computed: book outcomes_probability devig vs odds devig",
            "Verified" if _xcheck else NPA,
            note_text=("Flagged markets: book probabilities disagree with "
                       "their own odds beyond the deviation threshold "
                       "(stale/mispriced sanity flag)"
                       if _xcheck and _xcheck["flagged_markets"] else None)),
        "odds_staleness": val(
            _stale, "computed: lastOddsChangeTime aged at true fetch time",
            "Verified" if _stale else NPA),
        "early_payout": val(
            _early_payout, "bookie:event earlyPayoutMarkets (supported only)",
            "Verified" if _early_payout else NPA),
        "main_line_markets": val(
            _main_line or None,
            "bookie:event favourite/farNearOdds main-line flags",
            "Verified" if _main_line else NPA),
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
    # referee — FIX2 (Fix 4). Identity is read from
    # match_info.data.referee (name, _id, nationality); the old code read
    # match.referee (null) and hardcoded None with the FALSE note "gismo
    # match_info carries no referee identity". Corrected: identity is present
    # on ~20% of fixtures (148/720 on 5 Dec). Referee AVERAGES (cards per
    # game) genuinely do not exist in any gismo payload and stay NPA.
    # The livescore referee sits alongside the gismo one (never overwriting
    # it); agreement is flagged in rec["livescore"]["agreement"] below.
    _mi_data = {}
    try:
        _mi_data = (s.get("match_info") or [{}])[0].get("data") or {}
    except Exception:
        _mi_data = {}
    _ref_gismo = extract_referee_gismo(_mi_data)
    _ls_ref = (rec["livescore"] or {}).get("referee")
    sc = add["statscoverage"]
    fam["referee"] = {
        "referee": val(_ref_gismo, "sportradar gismo match_info.data.referee",
                       "Verified" if _ref_gismo else NPA,
                       note_text="Identity only. Referee averages (cards/game) come from the livescore prep join — see referee_averages; the gismo season roster is identity-only."),
        "referee_gismo": val(_ref_gismo, "sportradar gismo match_info.data.referee",
                             "Verified" if _ref_gismo else NPA),
        "referee_livescore": val(_ls_ref, "livescore.sportybet.com match page (SSR)",
                                 "Verified" if _ls_ref else NPA,
                                 note_text="Kept side-by-side with referee_gismo; agreement flagged, never silently replaced."),
        "referee_averages": val(None, "none", NPA,
                                note_text="Awaiting the livescore prep join (referee season averages); stats_season_referees is identity-only and carries no cards/game."),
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
    # FIX2 (Fix 5): 15-min goal bands from cached stats_season_goals (315/725
    # fixtures on 5 Dec; no timeline cost) + season-wide top scorers /
    # assisters from cached stats_season_topgoals / topassists. The leaders
    # are SEASON leaders — the payload carries no team uid per player, so
    # they are never presented as a team's top scorer.
    fam["goal_timing_season_bands"] = {
        side: val(add["season_goals_bands"].get(side),
                  "sportradar gismo stats_season_goals (15-min bands)",
                  "Verified" if add["season_goals_bands"].get(side) else NPA,
                  note_text="Season bands (all competitions in the season file); "
                            "timeline bands in goal_timing are last-10 only")
        for side in ("home", "away")}
    fam["season_leaders"] = {
        "top_scorers": val(add["top_scorers_season"] or None,
                           "sportradar gismo stats_season_topgoals (season leaders)",
                           "Verified" if add["top_scorers_season"] else NPA,
                           note_text="Season-wide top 5 scorers. NOT per-team: the payload carries no team uid per player."),
        "top_assisters": val(add["top_assisters_season"] or None,
                             "sportradar gismo stats_season_topassists (season leaders)",
                             "Verified" if add["top_assisters_season"] else NPA,
                             note_text="Season-wide top 5 assisters. NOT per-team: the payload carries no team uid per player."),
    }
    # --- missing screenshot fields (display or shadow only) ---
    # Position history, conversion, half time venue splits, highest
    # win, manager country, usual lineup and commentary. No pricing
    # reader consumes these keys. Promotion needs its own gate.
    def _mf_record(template, **params):
        if _gmf is None:
            return None
        try:
            return missing_fields_results.get(
                _gmf.query_for(template, **params))
        except Exception:
            return None

    _mf_block = {"shadow_only": True, "display_only": True,
                 "pricing_promotion": "none",
                 "status": "ok" if _missing_fields_enabled else "disabled",
                 "home": {}, "away": {}, "routes": {}}
    _season_id_mf = ids.get("season_id")
    _match_id_mf = _match_no(ev)
    for _side in ("home", "away"):
        _uid = ids.get(f"{_side}_uid")
        _pos_rec = _mf_record(
            "stats_season_teampositionhistory/{season}/{uid}",
            season=_season_id_mf, uid=_uid) \
            if isinstance(_season_id_mf, int) and isinstance(_uid, int) \
            else None
        _position_history = (_pos_rec or {}).get("value") \
            if (_pos_rec or {}).get("status") == "ok" else None
        _conversion = _gmf.conversion_pct(find_unique(ev, _uid)) \
            if _gmf is not None and isinstance(_uid, int) else None
        _ht_splits = _gmf.venue_result_splits(
            season_matches(ev), _uid, ko_uts) \
            if _gmf is not None and isinstance(_uid, int) else None
        _highest = _gmf.highest_win(h2h.get("matches"), _uid) \
            if _gmf is not None and isinstance(_uid, int) else None
        try:
            _team_info = (s.get(f"team_info_{_side}") or [{}])[0].get(
                "data") or {}
        except Exception:
            _team_info = {}
        _manager_country = _gmf.manager_country(_team_info) \
            if _gmf is not None else None
        try:
            _avg_squad = (s.get(f"avg_squad_{_side}") or [{}])[0].get(
                "data") or {}
        except Exception:
            _avg_squad = {}
        _usual = _gmf.usual_lineup(_avg_squad) if _gmf is not None else None
        _squad_rec = _mf_record("stats_team_squad/{uid}", uid=_uid) \
            if isinstance(_uid, int) else None
        _squad_value = (_squad_rec or {}).get("value") \
            if (_squad_rec or {}).get("status") == "ok" else None
        if _usual is None:
            _usual = _squad_value
        # Squad averages fallback: when the average squad record is
        # an empty shell, mean age, height and weight come from the
        # team squad list already fetched. Shadow and display only.
        _squad_averages = _gmf.squad_averages_fallback(
            _avg_squad, _squad_value) if _gmf is not None else None
        _mf_block[_side] = {
            "position_history": _position_history,
            "conversion_pct": _conversion,
            "ht_venue_splits": _ht_splits,
            "highest_win": _highest,
            "manager_country": _manager_country,
            "usual_lineup": _usual,
            "squad_averages": _squad_averages,
            "display_limits": dict(_gmf.DISPLAY_LIMITS)
            if _gmf is not None else {},
        }
        mp[_side]["position_history"] = val(
            _position_history,
            "sportradar gismo stats_season_teampositionhistory",
            "Verified" if _position_history else NPA,
            note_text="Display or shadow only. No pricing promotion.")
        mp[_side]["conversion_pct"] = val(
            (_conversion or {}).get("pct"),
            "computed: goals per shot, stats_season_uniqueteamstats",
            "Verified" if _conversion else NPA,
            note_text=(_conversion or {}).get("note")
            or "Display or shadow only. No pricing promotion.")
        mp[_side]["ht_venue_splits"] = val(
            _ht_splits, "sportradar gismo stats_season_fixtures (cached)",
            "Verified" if _ht_splits else NPA,
            note_text="Half time win draw loss and venue splits. "
                      "Display or shadow only. No pricing promotion.")
        tac[_side]["manager_country"] = val(
            _manager_country, "sportradar gismo stats_team_info",
            "Verified" if _manager_country else NPA,
            note_text="Presentation context only.")
        tac[_side]["usual_lineup"] = val(
            _usual, (_usual or {}).get("source")
            or "sportradar gismo stats_team_averagesquad",
            "Verified" if _usual else NPA,
            note_text="Usual eleven, not confirmed. Display only.")
        tac[_side]["squad_averages"] = val(
            _squad_averages, (_squad_averages or {}).get("source")
            or "sportradar gismo stats_team_squad via "
               "stats_extras.squad_averages",
            "Verified" if _squad_averages else NPA,
            note_text=(_squad_averages or {}).get("fallback_reason")
            or "Squad averages fallback. Shadow and display only.")
    mp["highest_win"] = {
        _side: val(_mf_block[_side]["highest_win"],
                   "sportradar gismo stats_team_versusrecent",
                   "Verified" if _mf_block[_side]["highest_win"] else NPA,
                   note_text="Display only.")
        for _side in ("home", "away")}
    _insights_rec = _mf_record("match_insights/{match}",
                               match=_match_id_mf) \
        if isinstance(_match_id_mf, int) else None
    _commentary = None
    if _gmf is not None:
        _commentary = _gmf.commentary_facts(
            add.get("funfacts") or [], home_name=ev.get("home"),
            away_name=ev.get("away"))
        if _commentary is None and (_insights_rec or {}).get(
                "status") == "ok":
            _commentary = dict((_insights_rec or {}).get("value") or {})
            _commentary["facts"] = [
                str(_fact).replace("{home_competitor}",
                                   str(ev.get("home") or "Home"))
                .replace("{away_competitor}",
                         str(ev.get("away") or "Away"))
                for _fact in (_commentary.get("facts") or [])]
    _mf_block["commentary_facts"] = _commentary
    fam["commentary_facts"] = val(
        _commentary, (_commentary or {}).get("source")
        or "sportradar gismo match_funfacts",
        "Verified" if _commentary else NPA,
        note_text="Selected facts, not balanced evidence. Display only.")
    # Route records that belong to this fixture, by row name. Season
    # and team rows repeat across fixtures by design. The fetch
    # itself was memoised once per query.
    if _gmf is not None:
        _prev_ids = []
        _last = per_fixture_last.get(ev["eventId"]) or {}
        for _side in ("home", "away"):
            _last5 = (_last.get(_side) or {}).get("last5") or []
            if _last5:
                _prev_ids.append(_last5[0])
        _fixture_jobs, _ = _gmf.build_jobs([{
            "event_id": ev["eventId"], "match_id": _match_id_mf,
            "season_id": _season_id_mf, "home_uid": ids.get("home_uid"),
            "away_uid": ids.get("away_uid"),
            "prev_match_ids": _prev_ids}])
        for _job in _fixture_jobs:
            _rec = missing_fields_results.get(_job["query"])
            _mf_block["routes"].setdefault(_job["row"], []).append(
                _rec if _rec is not None else {
                    "row": _job["row"], "query": _job["query"],
                    "status": "disabled" if not _missing_fields_enabled
                    else "failed",
                    "outcome": "disabled" if not _missing_fields_enabled
                    else "failed",
                    "value": None, "shadow_only": True,
                    "display_only": True, "pricing_promotion": "none",
                    "source": "sportradar gismo " + _job["template"]})
    rec["missing_fields_shadow"] = _mf_block
    # Normal display families (21 Dec 2026 archive partials):
    # commentary, league context, match statistics, goal minutes,
    # lineups and transfers, plus the confirmed lineup field,
    # emitted as display only families from data already held on
    # this record. A family that cannot be emitted without
    # inventing a value carries the exact limit on its cell.
    if _gmf is not None:
        _display_families = _gmf.display_families(
            _mf_block, commentary=_commentary,
            usual_by_side={
                _side: _mf_block[_side].get("usual_lineup")
                for _side in ("home", "away")},
            retrieved_at=RUN_TS)
        fam["commentary"] = _display_families["commentary"]
        fam["league_context"] = _display_families["league_context"]
        fam["match_stats"] = _display_families["match_stats"]
        fam["goal_minutes"] = _display_families["goal_minutes"]
        fam["lineups"] = _display_families["lineups"]
        fam["transfers"] = _display_families["transfers"]
        _confirmed = _gmf.confirmed_lineup_by_side(
            _mf_block, retrieved_at=RUN_TS)
        for _side in ("home", "away"):
            tac[_side]["confirmed_lineup"] = _confirmed[_side]
    rec["enrichment"] = fam
    # --- LIVESCORE-PREP-JOIN (per fixture) ---
    # Join the 22:00 livescore prep file (referee season averages +
    # season top cards) and the Phase B packet (squads, player stats,
    # H2H, match-get) into this record. Fail-closed per fixture: a
    # missing file or a per-fixture join error degrades that fixture to
    # NPA cells + a note block — the run continues. Livescore never
    # changes a price or a pick; it is data for the packet and
    # cross-check only. (rec["distill_additions"] is used for the
    # season-usual formation, not the `add` local — `add` is only bound
    # in the per_fixture_last branch, distill_additions is bound for
    # every fixture.)
    if _ls_join is not None:
        _ls_prep_status, _ls_phaseb_status = _ls_join.join_into_record(
            rec, fam["referee"], ev["eventId"], ids.get("season_id"),
            ids.get("home_uid"), ids.get("away_uid"),
            ((rec.get("distill_additions") or {}).get("formation") or {}),
            _ls_prep, _ls_packet, os.path.basename(WORK))
    else:
        rec["livescore_prep"] = {"source": "livescore_prep_%s.json" % os.path.basename(WORK),
                                 "status": "no_livescore_join_module",
                                 "referee_avg": None, "season_topcards": None,
                                 "h2h": None,
                                 "note": "livescore_join not importable — nothing joined"}
        rec["livescore_phaseb"] = {"source": "livescore_packet_%s.json" % os.path.basename(WORK),
                                   "status": "no_livescore_join_module",
                                   "squads": None, "player_stats_prev": None,
                                   "h2h": None, "match_get": None,
                                   "formation_vs_usual": None,
                                   "note": "livescore_join not importable — nothing joined"}
    # --- LIVESCORE-PREP-JOIN-END ---
    # FIX2 livescore agreement flags (both values stay in the packet; a
    # disagreement flags, it never silently replaces the gismo/table/form
    # value). Computed here because table position + form_last5_all_comps
    # are known.
    _table_pos = {side: mp[side]["league_position"]["value"] for side in ("home", "away")}
    # FIX-FIRST (review F11): compare the livescore WDL against the
    # all-competitions last-5 (kept for exactly this cross-check — see
    # the form_last5_all_comps note_text above), not the league-only
    # form_last5. The flag key keeps its old name (packet contract).
    _form5s_all = {side: mp[side]["form_last5_all_comps"]["value"]
                   for side in ("home", "away")}
    rec["livescore"]["agreement"] = livescore_agreement(
        rec["livescore"], _ref_gismo, _table_pos, _form5s_all)
    rec["sources_used"] = (ev.get("sources_used") or []) + ["gismo:match_statistics", "gismo:stats_match_timeline",
                                                            "gismo:stats_team_lastxextended",
                                                            "gismo:missing_fields_shadow",
                                                            "livescore.sportybet.com:match",
                                                            "fotmob:squad", "msport:comparison"]
    # --- RSS-NEWS-JOIN (per fixture; loader block above) ---
    # Attach the `news` block (soft context only — it never changes a price
    # or a pick). Missing file / bad row / bad kickoff all degrade to
    # status 'no_news', never a crash, never a block.
    if _rss_consumer is not None:
        try:
            rec["news"] = _rss_consumer.join_rss_news(rec, _rss_teams, ev["kickoff_wat"], _rss_fetched_at)
        except Exception as _rss_e:
            note("rss_news join failed for %s: %s" % (ev.get("eventId"), _rss_e))
            rec["news"] = _rss_no_news()
    else:
        rec["news"] = _rss_no_news()
    # Restored endpoint families (owner order, 21 Dec 2026): carry the
    # acquisition context block into the enrichment packet so the
    # engine and the full data section consume it or name it missing.
    # Consensus, prediction, and language model families contribute
    # through the capped decision signal the owner approved.
    rec["restored_endpoint_context"] = ev.get(
        "restored_endpoint_context") or {
            "status": "missing",
            "reason": "acquisition restored endpoint stage did not run"}
    rec["restored_decision_signal"] = ev.get(
        "restored_decision_signal") or {
            "score": 0.0, "contributions": [],
            "affects_selections": False}
    enrichment[ev["eventId"]] = rec

atomic_write(os.path.join(WORK, "enrichment_v2.json"), enrichment)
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
# non-goal rates (FIX2 target fixtures; denominator NT, plus share of N)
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
                           "count_any_data": cany, "pct_of_180": pct_of(c5, N),
                           "note": "FIX2: denominator is fixtures with >=1 played match for either team "
                                   "(the old market-gated denominator is gone). The other "
                                   f"{N - NT} fixtures have no played match to aggregate."}
cov_families["corners_hit_rates"] = {
    "count": cnt(lambda e: bool((enr(e, "non_goal_rates", "home") or {}).get("total_corners_hit_rates")), target),
    "of_target_fixtures": NT, "pct_of_target": pct_of(
        cnt(lambda e: bool((enr(e, "non_goal_rates", "home") or {}).get("total_corners_hit_rates")), target), NT)}
cov_families["goal_timing_bands_15min"] = {
    "count": cnt(lambda e: ((enr(e, "goal_timing", "home") or {}).get("matches_with_data") or 0) >= 5, target),
    "of_target_fixtures": NT,
    "pct_of_target": pct_of(cnt(lambda e: ((enr(e, "goal_timing", "home") or {}).get("matches_with_data") or 0) >= 5, target), NT),
    "count_any_data": cnt(lambda e: ((enr(e, "goal_timing", "home") or {}).get("matches_with_data") or 0) > 0, target),
    "note": "FIX2: full 15-min bands come from timelines (target fixtures) AND from cached stats_season_goals (see season_goals_bands). Halves split below covers all fixtures."}
cov_families["goal_timing_halves"] = {
    "count": cnt(lambda e: (enr(e, "goal_timing_halves", "home") or {}).get("matches", 0) > 0),
    "of_180": N, "pct_of_180": pct_of(cnt(lambda e: (enr(e, "goal_timing_halves", "home") or {}).get("matches", 0) > 0), N)}
cov_families["missing_fields_shadow"] = {
    "count_any_team": cnt(lambda e: bool(
        (enr(e, "missing_fields_shadow", "home") or {}).get("ht_venue_splits")
        or (enr(e, "missing_fields_shadow", "away") or {}).get("ht_venue_splits"))),
    "count_position_history_both_teams": cnt(lambda e: bool(
        (enr(e, "missing_fields_shadow", "home") or {}).get("position_history")
        and (enr(e, "missing_fields_shadow", "away") or {}).get("position_history"))),
    "count_commentary": cnt(lambda e: bool(
        enr(e, "missing_fields_shadow", "commentary_facts"))),
    "route_totals": missing_fields_totals,
    "route_by_row": missing_fields_counters,
    "of_180": N,
    "note": "Display or shadow only. No pricing promotion. Route "
            "records carry explicit ok, empty, unparsed_shape, "
            "failed or exception status."}
cov_families["xg"] = {
    "count_any_team": cnt(lambda e: (enr(e, "enrichment", "attacking", "home", "xg", "value") is not None
                                     or enr(e, "enrichment", "attacking", "away", "xg", "value") is not None)),
    "count_both_teams": cnt(lambda e: (enr(e, "enrichment", "attacking", "home", "xg", "value") is not None
                                       and enr(e, "enrichment", "attacking", "away", "xg", "value") is not None)),
    "of_180": N,
    "pct_any_team": pct_of(cnt(lambda e: (enr(e, "enrichment", "attacking", "home", "xg", "value") is not None
                                          or enr(e, "enrichment", "attacking", "away", "xg", "value") is not None)), N)}
cov_families["season_goals_scored_per_match"] = {
    # F-230: the season attack input is a load-bearing model input
    # (batch 5 lam_side, batch 6 packet gf). Count fixtures where
    # either team has a season goals-scored average; the run fails
    # below when the count is zero slate-wide.
    "count_any_team": cnt(lambda e: (enr(e, "enrichment", "attacking", "home", "goals_scored_per_match", "value") is not None
                                     or enr(e, "enrichment", "attacking", "away", "goals_scored_per_match", "value") is not None)),
    "count_both_teams": cnt(lambda e: (enr(e, "enrichment", "attacking", "home", "goals_scored_per_match", "value") is not None
                                       and enr(e, "enrichment", "attacking", "away", "goals_scored_per_match", "value") is not None)),
    "of_180": N,
    "pct_any_team": pct_of(cnt(lambda e: (enr(e, "enrichment", "attacking", "home", "goals_scored_per_match", "value") is not None
                                          or enr(e, "enrichment", "attacking", "away", "goals_scored_per_match", "value") is not None)), N)}
cov_families["injuries_fotmob_or_gismo"] = {
    "count_any_team": cnt(lambda e: bool(
        (enr(e, "enrichment", "squad_availability", "home", "confirmed_injuries_fotmob", "value")
         or enr(e, "enrichment", "squad_availability", "home", "confirmed_injuries_gismo", "value")
         or enr(e, "enrichment", "squad_availability", "away", "confirmed_injuries_fotmob", "value")
         or enr(e, "enrichment", "squad_availability", "away", "confirmed_injuries_gismo", "value")))),
    "of_180": N,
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
    "of_180": N,
    "pct_any_team": pct_of(cnt(lambda e: bool(
        enr(e, "enrichment", "squad_availability", "home", "confirmed_injuries_fotmob", "value")
        or enr(e, "enrichment", "squad_availability", "away", "confirmed_injuries_fotmob", "value"))), N)}
cov_families["referee"] = {"count": cnt(lambda e: (enr(e, "enrichment", "referee", "referee", "value") is not None
                                                   or enr(e, "enrichment", "referee", "referee_livescore", "value") is not None)),
                           "of_180": N,
                           "pct_of_180": pct_of(cnt(lambda e: (enr(e, "enrichment", "referee", "referee", "value") is not None
                                                               or enr(e, "enrichment", "referee", "referee_livescore", "value") is not None)), N),
                           "count_gismo": cnt(lambda e: enr(e, "enrichment", "referee", "referee_gismo", "value") is not None),
                           "count_livescore": cnt(lambda e: enr(e, "enrichment", "referee", "referee_livescore", "value") is not None),
                           "count_averages": cnt(lambda e: enr(e, "enrichment", "referee", "referee_averages", "value") is not None),
                           "note": "FIX2: referee IDENTITY (gismo match_info.data.referee and/or livescore). "
                                   "Referee AVERAGES come from the 22:00 livescore prep file (livescore_join) where the prep resolved them; "
                                   "fixtures without a resolved referee stay NPA — see not_acquired.referee_averages."}
cov_families["livescore"] = {
    "count_any_field": cnt(lambda e: bool(enr(e, "livescore", "referee") or enr(e, "livescore", "matchday") is not None)),
    "count_referee": cnt(lambda e: enr(e, "livescore", "referee") is not None),
    "count_form_rating_both": cnt(lambda e: ((enr(e, "livescore", "teams", "home", "form_rating") is not None)
                                             and (enr(e, "livescore", "teams", "away", "form_rating") is not None))),
    "of_180": N,
    "pct_any_field": pct_of(cnt(lambda e: bool(enr(e, "livescore", "referee") or enr(e, "livescore", "matchday") is not None)), N)}
cov_families["form_last5_league_source"] = {
    "count_lastxextended": cnt(lambda e: "lastxextended" in (enr(e, "enrichment", "match_performance", "home", "form_last5", "source") or "")),
    "count_fallback_formdoc": cnt(lambda e: "fallback" in (enr(e, "enrichment", "match_performance", "home", "form_last5", "source") or "")),
    "of_180": N,
    "note": "FIX2: form_last5 source per fixture — league-filtered lastxextended preferred, stats_match_form fl[:5] fallback."}
cov_families["season_goals_bands"] = {
    "count_any_team": cnt(lambda e: (enr(e, "enrichment", "goal_timing_season_bands", "home", "value") is not None
                                     or enr(e, "enrichment", "goal_timing_season_bands", "away", "value") is not None)),
    "of_180": N,
    "pct_any_team": pct_of(cnt(lambda e: (enr(e, "enrichment", "goal_timing_season_bands", "home", "value") is not None
                                          or enr(e, "enrichment", "goal_timing_season_bands", "away", "value") is not None)), N),
    "note": "FIX2: 15-min bands from cached stats_season_goals (no timeline cost)."}
cov_families["season_leaders"] = {
    "count": cnt(lambda e: bool(enr(e, "enrichment", "season_leaders", "top_scorers", "value"))),
    "of_180": N,
    "pct": pct_of(cnt(lambda e: bool(enr(e, "enrichment", "season_leaders", "top_scorers", "value"))), N),
    "note": "FIX2: season-wide top scorers/assisters from cached topgoals/topassists. NOT per-team (payload has no team uid per player)."}
cov_families["book_outcome_probabilities"] = {
    "count": cnt(lambda e: enr(e, "enrichment", "betting_market", "book_outcome_probabilities", "value") is not None),
    "of_180": N,
    "pct": pct_of(cnt(lambda e: enr(e, "enrichment", "betting_market", "book_outcome_probabilities", "value") is not None), N),
    "note": "FIX2: populated only when acquire.py carries per-outcome probability through events.json (Agent A fix 1 dependency)."}
cov_families["weather"] = {
    "count": cnt(lambda e: enr(e, "enrichment", "match_context", "weather", "value") is not None),
    "of_180": N, "pct_of_180": pct_of(cnt(lambda e: enr(e, "enrichment", "match_context", "weather", "value") is not None), N)}
cov_families["elo"] = {
    "count_any_team": cnt(lambda e: (enr(e, "enrichment", "elo", "home", "value") is not None
                                     or enr(e, "enrichment", "elo", "away", "value") is not None)),
    "of_180": N,
    "pct_any_team": pct_of(cnt(lambda e: (enr(e, "enrichment", "elo", "home", "value") is not None
                                          or enr(e, "enrichment", "elo", "away", "value") is not None)), N)}
cov_families["formation"] = {
    "count_both_teams": cnt(lambda e: (enr(e, "enrichment", "tactical", "home", "formation", "value") is not None
                                       and enr(e, "enrichment", "tactical", "away", "formation", "value") is not None)),
    "count_any_team": cnt(lambda e: (enr(e, "enrichment", "tactical", "home", "formation", "value") is not None
                                     or enr(e, "enrichment", "tactical", "away", "formation", "value") is not None)),
    "of_180": N,
    "pct_any_team": pct_of(cnt(lambda e: (enr(e, "enrichment", "tactical", "home", "formation", "value") is not None
                                          or enr(e, "enrichment", "tactical", "away", "formation", "value") is not None)), N)}
cov_families["manager"] = {
    "count_both_teams": cnt(lambda e: (enr(e, "enrichment", "tactical", "home", "manager", "value") is not None
                                       and enr(e, "enrichment", "tactical", "away", "manager", "value") is not None)),
    "of_180": N,
    "pct_both_teams": pct_of(cnt(lambda e: (enr(e, "enrichment", "tactical", "home", "manager", "value") is not None
                                            and enr(e, "enrichment", "tactical", "away", "manager", "value") is not None)), N)}
cov_families["funfacts"] = {
    "count": cnt(lambda e: bool((enr(e, "distill_additions", "funfacts") or []))),
    "of_180": N, "pct_of_180": pct_of(cnt(lambda e: bool((enr(e, "distill_additions", "funfacts") or []))), N)}
cov_families["statscoverage_present"] = {
    "count": cnt(lambda e: bool(enr(e, "distill_additions", "statscoverage"))),
    "of_180": N, "pct_of_180": pct_of(cnt(lambda e: bool(enr(e, "distill_additions", "statscoverage"))), N)}
cov_families["news"] = {
    "count": cnt(lambda e: (enr(e, "news", "status") == "has_news")),
    "of_180": N, "pct_of_180": pct_of(cnt(lambda e: (enr(e, "news", "status") == "has_news")), N)}
cov_families["restored_endpoint_context"] = {
    "count": cnt(lambda e: isinstance(
        enr(e, "restored_endpoint_context"), dict)
        and len(enr(e, "restored_endpoint_context")) >= 16),
    "of_180": N,
    "pct_of_180": pct_of(cnt(lambda e: isinstance(
        enr(e, "restored_endpoint_context"), dict)
        and len(enr(e, "restored_endpoint_context")) >= 16), N)}
cov_families["rest_days"] = {
    "count_both_teams": cnt(lambda e: (enr(e, "enrichment", "match_performance", "home", "rest_days", "value") is not None
                                       and enr(e, "enrichment", "match_performance", "away", "rest_days", "value") is not None)),
    "of_180": N,
    "pct_both_teams": pct_of(cnt(lambda e: (enr(e, "enrichment", "match_performance", "home", "rest_days", "value") is not None
                                            and enr(e, "enrichment", "match_performance", "away", "rest_days", "value") is not None)), N)}
cov_families["h2h"] = {
    "count_ge1_meeting": cnt(lambda e: ((enr(e, "enrichment", "match_performance", "h2h", "value") or {}).get("meetings") or 0) >= 1),
    "count_ge5_meetings": cnt(lambda e: ((enr(e, "enrichment", "match_performance", "h2h", "value") or {}).get("meetings") or 0) >= 5),
    "of_180": N,
    "pct_ge5": pct_of(cnt(lambda e: ((enr(e, "enrichment", "match_performance", "h2h", "value") or {}).get("meetings") or 0) >= 5), N)}
cov_families["ppg_positions"] = {
    "count_both_teams": cnt(lambda e: (enr(e, "enrichment", "match_performance", "home", "ppg", "value") is not None
                                       and enr(e, "enrichment", "match_performance", "away", "ppg", "value") is not None)),
    "of_180": N,
    "pct_both_teams": pct_of(cnt(lambda e: (enr(e, "enrichment", "match_performance", "home", "ppg", "value") is not None
                                            and enr(e, "enrichment", "match_performance", "away", "ppg", "value") is not None)), N)}
cov_families["first_half_corner_markets"] = {
    "count": cnt(lambda e: bool((enr(e, "distill_additions", "first_half_corner_markets") or []))),
    "of_180": N, "pct_of_180": pct_of(cnt(lambda e: bool((enr(e, "distill_additions", "first_half_corner_markets") or []))), N)}
cov_families["msport_comparison"] = {
    "count": cnt(lambda e: (enr(e, "enrichment", "betting_market", "msport_1x2_comparison", "value") is not None)),
    "of_180": N, "pct_of_180": pct_of(cnt(lambda e: (enr(e, "enrichment", "betting_market", "msport_1x2_comparison", "value") is not None)), N)}
cov_families["uniqueteamstats_extra_families"] = {
    "count_any_team": cnt(lambda e: bool(
        (enr(e, "distill_additions", "uniqueteamstats_extra", "home") or {})
        or (enr(e, "distill_additions", "uniqueteamstats_extra", "away") or {}))),
    "of_180": N,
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
    "target_rule": "FIX2: every fixture with >=1 played match for either team before kickoff (old market gate removed — see enrich_v2.py target rule).",
    "target_fixtures_with_corner_market": sum(1 for e in target if e["_has_corner"]),
    "match_statistics_calls": dict(stats_calls),
    "match_statistics_unique_ids_needed": len(need_stats),
    "match_statistics_unique_ids_with_data": len(parsed_stats),
    "timeline_calls": dict(timeline_calls),
    "timeline_unique_ids_needed": len(need_timeline),
    "timeline_unique_ids_with_data": len(parsed_timeline),
    "lastxextended_calls": dict(lastx_calls),
    "lastxextended_teams_with_data": sum(1 for v in lastx_by_uid.values() if v),
    "livescore_calls": dict(livescore_calls),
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
        "referee_averages": "FIX2 (corrected): referee IDENTITY is available — gismo match_info.data.referee (~20% of fixtures) and livescore match pages. Per-referee AVERAGES (cards/game) now come from the 22:00 livescore prep file (livescore_join) where the prep resolved the referee; the gismo season roster (stats_season_referees) is identity-only, so fixtures without a resolved referee still have no averages.",
        "suspensions": "No keyless source for this slate; API-Football has no key in the workspace (checked custom-connectors/ + run folder).",
        "npxg_psxg_big_chances_field_tilt_ppda_set_piece_xg_progressive": "No keyless source for this slate (Understat returns HTML not JSON; FBref no longer an xG source; FotMob team pages expose season xG/xGA only).",
        "xg_gaps": "FotMob covers 26.7% of fixtures (v1). No second keyless xG source exists for the lower-league slate; gaps are 'Not publicly available', never estimated.",
        "opening_odds_clv_movement": "Only the current Bookie snapshot was fetched in v1; no odds history was acquired, so opening/CLV/movement are 'Not publicly available'.",
        "pitch_surface_dimensions_travel": "FIX2 (partially corrected): pitch DIMENSIONS (stadium.pitchsize) and travel distance (match.distance) are now distilled where the fetched match_info carries them. Pitch SURFACE type is still not in any payload.",
        "tactical_style_passing_pressing": "No keyless source classifies style or exposes passing/pressing metrics for this slate.",
        "goal_timing_full_bands_non_target": "FIX2: 15-min bands now come from two routes — timelines (target fixtures, >=1 played match) AND cached stats_season_goals bands (all fixtures in a season with bands, ~43%). All fixtures keep the 1H/2H halves split from cached season fixtures.",
    },
    "failures": failure_notes[:300],
}
coverage["generation_id"] = _GENERATION_ID
atomic_write(os.path.join(WORK, "coverage_v2.json"), coverage)
_step_end("coverage", "ok", detail={"families": len(cov_families)})

# ---------------------------------------------------------------- D-28 gap-fill orchestrator summary
# F-230: when the season attack input is absent slate-wide, every season
# lambda is None and the split falls back to halves-only data (n=5 on
# the 7 Dec board). It used to fail the run (SystemExit); D-28 records it
# instead — the enrichment_standard step is marked partial with the
# missing family named, the summary carries partial=true, and the chain
# completes with exit 0. The gate (gate_enrichment_v2.py check 8) still
# blocks analysis when season attack is absent slate-wide, so the board
# stays protected while the enrichment chain completes and reports.
# Per-fixture gaps stay NPA; only a slate-wide absence is recorded here.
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
    print("enrich_v2: F-230 WARNING — goals_scored_per_match absent "
          "slate-wide (0/%d fixtures); season attack input missing, "
          "recorded as partial in enrichment_summary.json" % N, flush=True)
_summary = build_enrichment_summary(
    os.path.basename(WORK), RUN_TS,
    [_step_records[name] for name in STEP_ORDER if name in _step_records])
_summary["generation_id"] = _GENERATION_ID
atomic_write(os.path.join(WORK, "enrichment_summary.json"), _summary)
print("enrichment_summary.json written: partial=%s missing_steps=%s"
      % (_summary["partial"], _summary["missing_steps"]), flush=True)
print(json.dumps({"match_statistics_calls": stats_calls, "timeline_calls": timeline_calls,
                  "lastxextended_calls": lastx_calls, "livescore_calls": livescore_calls,
                  "throttle": throttle, "parallel_workers": WORKERS,
                  "target": NT, "parsed_stats": len(parsed_stats),
                  "parsed_timelines": len(parsed_timeline)}, indent=1), flush=True)
print("DONE enrich_v2", flush=True)
