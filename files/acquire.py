#!/usr/bin/env python3
"""Daily acquisition for the 2 Dec 2026 run.
Primary source: Bookie (fixtures already acquired -> fixtures.json).
Stages: 1) S4 odds + market inventory, 2) Sportradar gismo stats,
3) external enrichment (FotMob, beyondELO, Open-Meteo, FootyMetrics),
4) enrichment v2 (enrich_v2.py: match_statistics + timelines + sportList
   + Stats_to_acquire enrichment standard; writes enrichment_v2.json and
   coverage_v2.json). Stage 4 never fails the run - see the block at the
   end of this file.
5) football-data enrichment (football_data_loader.py: runs
   football_data/refresh.py for this run date against events.json and
   attaches the full canonical packet block (league base rates, measured
   Both Halves, shrinkage targets, xG) to each event in events.json;
   writes football_data.json and a football_data summary into
   coverage.json). Stage 5 never fails the run - a refresh failure is
   logged and the v1/v2 outputs above stand.
No bets, no logins, no invented data: a field with no source is null.
Run: python3 acquire.py  (writes events.json, coverage.json, report.md)
"""
import json, os, re, time, unicodedata, sys, uuid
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
RUN_DATE = os.path.basename(WORK)  # "YYYY-MM-DD"; the run folder is the date


def kickoff_on_run_date(kickoff, run_date):
    """True when the kickoff falls on the run date given.

    The run date is a parameter, never a hard coded old date, so a
    later board run keeps its own fixtures instead of excluding
    every fixture for its day.
    """
    return bool(kickoff) and str(kickoff).startswith(run_date)


def kickoff_drop_reason(run_date):
    """The drop code and plain reason for an off date kickoff.

    Both name the run date given, so the exclusion record always
    says which run date the kickoff missed.
    """
    return ("kickoff_not_%s" % run_date,
            "Kickoff is not on the run date %s" % run_date)


RAW = os.path.join(WORK, "raw")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"}
PACE = 0.15
TS = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

# One odds snapshot identity per acquisition run (R32, 2 Jan 2027:
# selections carried no odds_snapshot_id and odds spanned 14.3
# hours, because acquisition stamped only a per-fixture
# retrieved_at). The identity is minted once here and stamped on
# every event whose odds were fetched inside the snapshot window
# around the mint. Cached odds older than the window get no stamp
# and a named reason instead, so the board fails R32 by name and
# must reprice in one fresh snapshot rather than borrow this
# identity for a price it never took. The refresh path mints its
# own snapshot the same way (refresh_selection_odds).
ODDS_SNAPSHOT_WINDOW_SECONDS = 3600.0
ODDS_SNAPSHOT_CAPTURED_AT = TS()
ODDS_SNAPSHOT_ID = "snap-%s-%s" % (
    ODDS_SNAPSHOT_CAPTURED_AT.replace("-", "").replace(":", ""),
    uuid.uuid4().hex[:8])


def _snapshot_stamp(fetched_at, now=None):
    """Snapshot fields for odds fetched at ``fetched_at``.

    Inputs: the fetch time and the judging time, which defaults
    to the real clock. Output: the identity fields when the
    fetch proves the stamp, else a named missing reason and no
    identity. Proof means the fetch time parses, sits inside
    the one snapshot window either side of the mint time
    (fresh fetches follow the mint, cached fetches precede
    it), and is not in the future. A future fetch and a fetch
    after the window end both refuse: the old one sided age
    check stamped both, so a forged future time priced a
    board under this snapshot identity.
    """
    try:
        fetched = datetime.fromisoformat(
            str(fetched_at).replace("Z", "+00:00"))
        captured = datetime.fromisoformat(
            ODDS_SNAPSHOT_CAPTURED_AT.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return {"odds_snapshot_missing_reason":
                "odds_fetch_time_unreadable"}
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=timezone.utc)
    moment_now = now or datetime.now(timezone.utc)
    if moment_now.tzinfo is None:
        moment_now = moment_now.replace(tzinfo=timezone.utc)
    if fetched > moment_now or captured > moment_now:
        return {"odds_snapshot_missing_reason":
                "odds_fetch_time_future"}
    offset = (fetched - captured).total_seconds()
    if offset < -ODDS_SNAPSHOT_WINDOW_SECONDS:
        return {"odds_snapshot_missing_reason":
                "cached_odds_outside_snapshot_window"}
    if offset > ODDS_SNAPSHOT_WINDOW_SECONDS:
        return {"odds_snapshot_missing_reason":
                "odds_fetch_after_snapshot_window"}
    return {"snapshot_id": ODDS_SNAPSHOT_ID,
            "snapshot_captured_at": ODDS_SNAPSHOT_CAPTURED_AT}

session = requests.Session()
session.headers.update(UA)
_last_call = [0.0]
failures = {}          # source -> count
failure_notes = []     # human-readable failure lines (capped)

def note(source, msg):
    failures[source] = failures.get(source, 0) + 1
    if len(failure_notes) < 200:
        failure_notes.append(f"[{source}] {msg}")

def fetch(url, timeout=25, source="http"):
    """GET with pacing and one retry on 429/503. Returns (status, parsed_json_or_None, raw_text_or_None)."""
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


# Fix 1 (5 Dec 2026) — F-198 port: Bookie rate-limits the event endpoint
# with bizCode 19411 inside an HTTP 200 valid-JSON body
# ({"bizCode":19411,"innerMsg":"Rate Limit Exceeded",...}). The old code
# retried only on non-200/unparseable JSON, so a 19411 body was returned as
# a success and Stage 1 cached it as market_count 0 (slice E: 9 of the 15
# "zero-market" IDs hit 19411 on first probe; all cleared on slower retry).
# Rules, mirroring book_main_slips.py bind_live (F-198):
#  * bizCode 10000 (or no bizCode key, e.g. a legacy cache file) -> success.
#  * bizCode 19411 -> rate-limit rejection: evict the cached body, sleep an
#    escalating backoff, retry (max ACQUIRE_19411_MAX_RETRIES). A 19411 body
#    is NEVER cached as an event's odds.
#  * any other bizCode -> rejected immediately (evicted, not returned).
# Backoff base is 60s, not the binder's 120s: Stage 1 is a bulk fetch of
# ~750 events and slice E cleared all 9 flares with a 10s cooldown + 6s
# pacing, so 60s is conservative against the evidence while far cheaper
# than the binder's 120s base. Raise ACQUIRE_19411_BASE_BACKOFF_S to 120
# to match the binder exactly.
SB_BIZCODE_OK = 10000
SB_BIZCODE_RATE_LIMIT = 19411
ACQUIRE_19411_MAX_RETRIES = 5
ACQUIRE_19411_BASE_BACKOFF_S = 60
# FIX-FIRST (review F14): last bizCode curl_get_json rejected, so the
# Stage-1 caller can name the reason in the event's error field instead
# of the generic "no usable response (HTTP None)". Reset on each call.
_LAST_BIZCODE = {"value": None}


def _evict_cached_body(out_path, source, url, why):
    """Delete a cached response body that must never be reused (Fix 1)."""
    try:
        os.remove(out_path)
    except OSError:
        pass
    note(source, f"{url[:120]} -> cached body evicted ({why})")


try:
    from odds_cache import (ODDS_CACHE_MAX_AGE_S,
                            cached_body_age_s,
                            cached_body_fresh)
except ImportError:  # run folder predates odds_cache sync
    ODDS_CACHE_MAX_AGE_S = 4 * 3600

    def cached_body_age_s(path, now=None):
        try:
            return (time.time() if now is None else now) \
                - os.path.getmtime(path)
        except OSError:
            return None

    def cached_body_fresh(path, max_age_s=ODDS_CACHE_MAX_AGE_S,
                          now=None):
        age = cached_body_age_s(path, now=now)
        return age is not None and age <= max_age_s


def curl_get_json(url, out_path, source="bookie", max_attempts=5,
                  max_age_s=None):
    """curl GET with retries + growing backoff. Returns parsed JSON or None.
    Caches the raw response at out_path; a valid cached file is reused
    inside max_age_s when a limit is given. Past the limit the cached
    body is stale: it is named and refetched live, never reused
    (2 Jan 2027: same day bodies past the 4 hour threshold were
    reused, the Arbiter odds preflight refused them, and
    reacquisition cost about 90 minutes).
    bizCode-aware (Fix 1, F-198 port): a body whose bizCode is not 10000 is
    never returned as a success. 19411 (rate limit) is retried with
    escalating backoff after evicting the cached body; any other non-10000
    bizCode is rejected (and evicted) immediately. Genuine transport
    failures keep the existing 5-attempt behaviour."""
    import subprocess
    _LAST_BIZCODE["value"] = None
    if os.path.exists(out_path) and max_age_s is not None \
            and not cached_body_fresh(out_path, max_age_s):
        age = cached_body_age_s(out_path)
        note(source, f"{url[:120]} -> cached body stale "
                     f"(age {int(age or 0)}s past limit "
                     f"{max_age_s}s); refetching live")
    elif os.path.exists(out_path):
        cached = load_raw_json(out_path)
        if cached is not None:
            # FIX-FIRST (review F14): an explicit null bizCode is the
            # same as a missing one (live path treats both as success) —
            # only a non-null, non-10000 code is rejected.
            if isinstance(cached, dict) and "bizCode" in cached \
                    and cached.get("bizCode") is not None \
                    and cached.get("bizCode") != SB_BIZCODE_OK:
                # A cached 19411 (or other non-10000) body is not odds.
                _evict_cached_body(
                    out_path, source, url,
                    f"cached bizCode={cached.get('bizCode')}")
            else:
                return cached
    backoff = 1.0
    rate_limit_retries = 0
    attempt = 0
    while attempt < max_attempts:
        attempt += 1
        try:
            r = subprocess.run(
                ["curl", "-s", "-m", "30", "-A", UA["User-Agent"],
                 "-o", out_path, "-w", "%{http_code}", url],
                capture_output=True, text=True, timeout=40)
        except Exception as e:
            note(source, f"{url[:120]} -> curl exception: {e}")
            return None
        code = (r.stdout or "").strip()
        if r.returncode == 0 and code == "200":
            js = load_raw_json(out_path)
            if js is None:
                note(source, f"{url[:120]} -> HTTP 200 but unparseable JSON")
            else:
                biz = js.get("bizCode") if isinstance(js, dict) else None
                if biz is None or biz == SB_BIZCODE_OK:
                    return js
                if biz == SB_BIZCODE_RATE_LIMIT:
                    # Rate-limit body: evict it, back off, retry. The retry
                    # does not consume a transport attempt (a 19411 is a
                    # successful HTTP round-trip, not a transport failure).
                    rate_limit_retries += 1
                    _evict_cached_body(
                        out_path, source, url,
                        f"bizCode=19411 (rate-limit retry "
                        f"{rate_limit_retries}/{ACQUIRE_19411_MAX_RETRIES})")
                    if rate_limit_retries > ACQUIRE_19411_MAX_RETRIES:
                        _LAST_BIZCODE["value"] = SB_BIZCODE_RATE_LIMIT
                        note(source, f"{url[:120]} -> bizCode=19411 retries "
                                     f"exhausted ({ACQUIRE_19411_MAX_RETRIES}); "
                                     f"no odds recorded for this event")
                        return None
                    time.sleep(ACQUIRE_19411_BASE_BACKOFF_S * rate_limit_retries)
                    attempt -= 1
                    continue
                _LAST_BIZCODE["value"] = biz
                _evict_cached_body(
                    out_path, source, url, f"bizCode={biz} rejected")
                note(source, f"{url[:120]} -> bizCode={biz} rejected "
                             f"(not {SB_BIZCODE_OK}); no odds recorded")
                return None
        else:
            note(source, f"{url[:120]} -> curl exit={r.returncode} http={code or '?'} (attempt {attempt})")
        if attempt < max_attempts:
            time.sleep(backoff)
            backoff *= 2
    return None

def norm(name):
    """One normaliser for every source: lowercase, strip accents/punct, strip club suffixes."""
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
    return isinstance(v, str) and v.isdigit() or isinstance(v, int)

def parse_dt(s):
    """Parse an ISO datetime; treat naive values as UTC so aware/naive maths never fails."""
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

# Bookie Mexico catalogue is a SUBSET of Nigeria's (live browser check,
# 1 Dec 01:05 WAT): Kenya and Ethiopia domestic leagues are NOT offered on
# Mexico; Jamaica Premier League and Romania Cup ARE. Country comes from
# gismo team countrycode, never from team names. Unverified -> None.
MEXICO_ABSENT_COUNTRIES = {"kenya", "ethiopia"}
MEXICO_CONTINENTAL = ("caf", "champions league", "confederation", "africa",
                      "world cup", "friendly", "international", "nations", "qualification")

def mexico_flag(ev):
    stats = ev.get("stats") or {}
    mi_list = stats.get("match_info") or []
    mi = (mi_list[0].get("data", {}) if mi_list else {}) or {}
    match = mi.get("match") or {}
    teams = match.get("teams") or {}
    hc = ((teams.get("home") or {}).get("countrycode") or {}).get("name", "") or ""
    ac = ((teams.get("away") or {}).get("countrycode") or {}).get("name", "") or ""
    tourn = ((mi.get("tournament") or {}).get("name") or "") or ""
    league_n = norm(ev.get("league"))
    if league_n == "romania cup":
        return True, "Romania Cup confirmed offered on Bookie Mexico (browser check 1 Dec 01:05 WAT)"
    if league_n == "premier league" and hc.lower() == "jamaica" and ac.lower() == "jamaica":
        return True, "Jamaica Premier League confirmed offered on Bookie Mexico (browser check 1 Dec 01:05 WAT)"
    if hc.lower() in MEXICO_ABSENT_COUNTRIES and ac.lower() in MEXICO_ABSENT_COUNTRIES:
        if not any(m in tourn.lower() for m in MEXICO_CONTINENTAL):
            return False, (f"Domestic league in {hc} ({tourn or ev.get('league')}) — "
                           "Kenya/Ethiopia leagues not offered on Bookie Mexico. "
                           "INFORMATIONAL ONLY: booking is against Nigeria Bookie, "
                           "so this does not block the fixture.")
    return None, "Not verified against the Mexico catalogue (informational only; booking is against Nigeria Bookie)"

def atomic_write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)

# ---------------------------------------------------------------- fixtures
fixtures = json.load(open(os.path.join(WORK, "fixtures.json")))
today = []
dropped = {}
excluded_fixtures = []

try:
    import board_presentation as _bp
except ImportError:  # run folder without the module synced yet
    _bp = None


def _placeholder_bindable(r):
    """Priced, active listing markets on a placeholder row.

    The shared probe in board_presentation is the source of
    truth. The fallback keeps the same rule, priced and active,
    so a missing module never drops a real fixture silently.
    """
    if _bp is not None:
        _bp.stamp_placeholder(r)
        return bool(r.get("placeholder_markets_bind"))
    count = 0
    for m in r.get("listing_markets") or []:
        if not isinstance(m, dict):
            continue
        inactive = {str(x) for x in (m.get("inactive_outcomes")
                                     or [])}
        outcomes = m.get("outcomes") or {}
        if isinstance(outcomes, dict) and any(
                str(d) not in inactive
                and isinstance(o, (int, float)) and o > 1
                for d, o in outcomes.items()):
            count += 1
    r["placeholder_id"] = True
    r["placeholder_bindable_markets"] = count
    # Refusal is unconditional for this class. The count is a
    # fact for the exclusion record, never keep proof.
    r["placeholder_markets_bind"] = False
    return False


def _exclusion_record(r, reason_code, reason):
    if _bp is not None:
        return _bp.exclusion_record(r, reason_code, reason)
    return {"eventId": r.get("eventId"), "home": r.get("home"),
            "away": r.get("away"), "league": r.get("league"),
            "kickoff_wat": r.get("kickoff_wat") or r.get("ko"),
            "event_source": r.get("event_source"),
            "market_count": r.get("markets"),
            "bindable_markets":
                r.get("placeholder_bindable_markets") or 0,
            "reason_code": reason_code, "reason": reason}


def _drop(r, reason_code, reason):
    dropped[reason_code] = dropped.get(reason_code, 0) + 1
    excluded_fixtures.append(_exclusion_record(r, reason_code, reason))

# PERMANENT GUARD (Peter, 1 Dec 2026): SRL (simulated) fixtures are NEVER
# acquired, analysed or booked. A fixture is SRL if its league contains
# "SRL" or either team name ends in "Srl". The filter below drops them at
# the in-scope stage; the hard check after the loop stops the run if one
# ever survives (e.g. a new naming variant) instead of letting it be analysed.
def is_srl(r):
    # Same shapes as market_register.is_simulated_fixture, kept
    # local because acquire runs as a staged script. Peter
    # 24 Dec 2026: Simulated Reality fixtures are not real, are
    # banned, and were never instructed to be added anywhere.
    def marked(value):
        tokens = re.findall(r"[a-z]+", str(value or "").lower())
        return ("srl" in tokens or "simulated" in tokens
                or any(tokens[i:i + 3] == ["s", "r", "l"]
                       for i in range(len(tokens) - 2)))
    return (marked(r.get("league"))
            or marked(r.get("competition"))
            or marked(r.get("country") or r.get("category_name"))
            or marked(r.get("home")) or marked(r.get("away")))

for r in fixtures:
    ko = r.get("ko", "")
    if not kickoff_on_run_date(ko, RUN_DATE):
        _drop(r, *kickoff_drop_reason(RUN_DATE))
        continue
    if not r.get("home") or not r.get("away") or not r.get("eventId"):
        _drop(r, "missing_identity",
              "Listed fixture is missing home, away or eventId")
        continue
    if not re.match(r"^sr:match:\d+$", r["eventId"]):
        _drop(r, "bad_event_id",
              "eventId is not a sr:match numeric id")
        continue
    # NE6 fix 8, revised 2 Jan 2027 (R11): 11111111-prefixed
    # eventIds have no Sportradar record and can never settle, so
    # they drop here at acquisition as a named exclusion, priced
    # listing markets or not. The earlier bindable-market
    # exception kept eight sr:match:1111111142104xx fixtures on
    # the 2 Jan 2027 board and they reached verdicts and slips.
    # Oracle rejects the same shape at its scrape boundary
    # (oracle_full EVENT_ID_RE allows 6 to 12 digits; these ids
    # carry 15). The exclusion record keeps the bindable count,
    # so listed still reconciles to in-scope plus excluded.
    if re.match(r"^sr:match:11111111", r["eventId"]):
        _placeholder_bindable(r)
        _drop(r, "phantom_11111111",
              "Placeholder 11111111 id with no Sportradar record; "
              "dropped at acquisition, never analysed or booked")
        continue
    if is_srl(r):
        _drop(r, "srl_simulated",
              "Simulated fixture (SRL), excluded from analysis "
              "by the standing guard")
        continue
    today.append(r)
# Hard verification: zero SRL fixtures may remain in scope.
survivors = [r for r in today if is_srl(r)]
if survivors:
    raise SystemExit(
        "GUARD FAILURE: %d SRL fixture(s) survived the filter: %s"
        % (len(survivors),
           [(r.get("home"), r.get("away"), r.get("eventId")) for r in survivors]))
# Hard verification: no placeholder fixture may remain in scope,
# bindable listing markets or not (R11, 2 Jan 2027).
phantoms = [r for r in today
            if re.match(r"^sr:match:11111111", r["eventId"])]
if phantoms:
    raise SystemExit(
        "GUARD FAILURE: %d phantom 11111111 fixture(s) survived the filter: %s"
        % (len(phantoms),
           [(r.get("home"), r.get("away"), r.get("eventId")) for r in phantoms]))
# Exclusion surface, written before any later stage can fail:
# listed = in scope + excluded, every exclusion named. The
# checklist reconciles listed against reported plus these
# records and fails when the counts do not add up.
atomic_write(os.path.join(WORK, "excluded_fixtures.json"), {
    "listed_fixtures": len(fixtures),
    "in_scope_fixtures": len(today),
    "excluded_fixtures": excluded_fixtures,
    "dropped_records_by_reason": dropped,
    # Backward-compatible aliases for older readers.
    "listed": len(fixtures), "kept": len(today),
    "excluded": excluded_fixtures, "dropped": dropped,
})
print(f"events in scope: {len(today)} (dropped: {dropped})", flush=True)
for _rec in excluded_fixtures:
    print(f"  EXCLUDED {_rec.get('eventId')} "
          f"{_rec.get('home')} v {_rec.get('away')} "
          f"[{_rec.get('reason_code')}] {_rec.get('reason')}",
          flush=True)
os.makedirs(os.path.join(RAW, "odds"), exist_ok=True)
os.makedirs(os.path.join(RAW, "gismo"), exist_ok=True)
os.makedirs(os.path.join(RAW, "fotmob"), exist_ok=True)

SB = "https://www.sportybet.com/api/ng/factsCenter/event?eventId={}&productId=3"
try:
    from listing_snapshot import listing_freshness_check, listing_market_count
except ImportError:  # run folder without the module: no cross-check
    listing_freshness_check = None
    def listing_market_count(ev):
        v = (ev or {}).get("markets")
        return int(v) if isinstance(v, (int, float)) else 0
GISMO = "https://stats.fn.sportradar.com/sportybet/en/Etc:UTC/gismo/{}"

# ---------------------------------------------------------------- stage 1: odds
# Coordinator hunk (missing-stats fix round, Fix 5 — closes the Agent A/B gap):
# the flattener used to keep only desc -> odds, dropping the book's own
# per-outcome `probability` and each market's `lastOddsChangeTime`. Agent B's
# enrich reads exactly market["outcomes_probability"] ({desc: probability})
# and market["lastOddsChangeTime"] (enrich_v2.py, _book_probabilities), so
# carry both through. `outcomes` keeps its old shape (desc -> odds) so every
# existing consumer is unaffected.
def _flatten_markets(mkts):
    """Shared flattener (market_flatten.py, F-353): specifier kept,
    inactive outcomes excluded from priced outcomes."""
    from market_flatten import flatten_markets as _flat
    return _flat(mkts)


def _latest_odds_change(flat):
    """Latest market-level lastOddsChangeTime across flattened markets, or None.

    Values are ms-epoch numbers as the book sends them; non-numeric values are
    ignored. Used as the event-level fallback Agent B's enrich reads
    (odds.get("lastOddsChangeTime")) when no per-market value exists."""
    latest = None
    for m in flat:
        v = m.get("lastOddsChangeTime")
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if latest is None or v > latest:
            latest = v
    return latest


print("STAGE 1: Bookie event odds + market inventory", flush=True)
EARLY_IDS = {r["eventId"] for r in today if r.get("early_pass_done")}
def _has_markets(js):
    """True when a Stage-1 body carries usable odds (bizCode OK, data,
    at least one market). A post-kickoff body is bizCode 10000 with
    zero markets — usable as a response, useless as odds."""
    if not isinstance(js, dict):
        return False
    if js.get("bizCode") not in (None, SB_BIZCODE_OK):
        return False
    data = js.get("data") or {}
    return bool(data.get("markets"))
def _odds_fetched_at(path):
    """True fetch time of a cached odds body: the raw file's mtime.
    Audit fix 4: retrieved_at used to be stamped at flatten time, so
    prep-age cached odds read as fresh. A live fetch writes the file,
    a cache hit leaves its original mtime — either way mtime is when
    the body was actually fetched. None when the file is absent."""
    try:
        return datetime.fromtimestamp(
            os.path.getmtime(path), timezone.utc).isoformat(
                timespec="seconds").replace("+00:00", "Z")
    except OSError:
        return None


try:
    from book_signals import (early_payout_summary as _early_payout_summary,
                              listing_identity as _listing_identity,
                              main_line_markets as _main_line_markets)
except ImportError:  # run folder predates book_signals sync
    _early_payout_summary = _main_line_markets = lambda markets: None
    _listing_identity = lambda tournament, event: {}


def _stage1_odds(ev, mno, url, raw_path):
    """Fetch one fixture's Bookie event odds (Fix 1 + red-team RT4).

    Early-pass fixtures reuse the S4 response cached by early_acquire.py
    and are NOT re-fetched — EXCEPT when the cached body carries a
    rejected bizCode (e.g. a 19411 rate-limit flare captured at 22:00):
    that poisoned cache would otherwise stay market_count 0 on every
    later run/repair with no recovery route. On rejection, evict the
    early cache file and fall through to the live fetch (which carries
    the 19411 retry). A missing cache (js None) still just notes it —
    the live path is not a substitute for a never-run early pass.
    F-256 (10 Dec 2026): the main sweep marks early_pass_done=false
    for every fixture, so an early-overlap fixture is live-fetched
    here — after kickoff the event endpoint returns no markets and
    the fixture lands with market_count 0 even though the early pass
    cached a valid body. When the live fetch yields no usable odds
    (no body, rejected bizCode, or 0 markets) and a valid early-pass
    cache exists for the fixture, fall back to that cache. The live
    fetch is still tried first (fresh odds preferred); the cache is
    only a fallback for a fixture the early pass completed.
    Returns (js, st, fetched_at): st is 200 when a body was
    returned; fetched_at is the true fetch time of that body
    (raw cache mtime), or None.
    """
    if ev["eventId"] in EARLY_IDS:
        early_path = os.path.join(RAW, f"early_odds_{mno}.json")
        js = load_raw_json(early_path)
        st = 200 if js is not None else None
        if js is None:
            note("bookie:event", f"{ev['eventId']}: early odds cache missing")
        elif isinstance(js, dict) and js.get("bizCode") not in (None, SB_BIZCODE_OK):
            # FIX-FIRST-2 (red-team RT4): poisoned early cache — evict
            # and retry live instead of recording market_count 0 forever.
            try:
                os.remove(early_path)
            except OSError:
                pass
            note("bookie:event",
                 f"{ev['eventId']}: early odds cache carried rejected "
                 f"bizCode={js.get('bizCode')}; evicted, retrying live")
            js = curl_get_json(url, raw_path, source="bookie:event",
                          max_age_s=ODDS_CACHE_MAX_AGE_S)
            st = 200 if js is not None else None
            return js, st, _odds_fetched_at(raw_path)
        return js, st, _odds_fetched_at(early_path)
    js = curl_get_json(url, raw_path, source="bookie:event",
                          max_age_s=ODDS_CACHE_MAX_AGE_S)
    # Audit fix 7 (13 Dec 2026): the retry keyed on
    # marketCount_listing, which only exists after combine -- at
    # Stage 1 the fixtures.json record carries the count as
    # ``markets`` (int), so the retry never fired. Read every shape.
    _listing_n = listing_market_count(ev)
    if not _has_markets(js) and _listing_n:
        # Listing priced this fixture but detail returned empty
        # (suspension / rate-limit shape): one live retry before
        # recording an empty inventory.
        note("bookie:event",
             f"{ev['eventId']}: detail empty but listing marketCount="
             f"{_listing_n}; retrying once")
        try:
            os.remove(raw_path)  # else retry re-reads cached empty body
        except OSError:
            pass
        js = curl_get_json(url, raw_path, source="bookie:event",
                          max_age_s=ODDS_CACHE_MAX_AGE_S)
    if not _has_markets(js):
        # F-256: live fetch yielded no usable odds — fall back to the
        # early-pass cache when the fixture has a valid one.
        early_path = os.path.join(RAW, f"early_odds_{mno}.json")
        early_js = load_raw_json(early_path)
        if _has_markets(early_js):
            note("bookie:event",
                 f"{ev['eventId']}: live fetch yielded no odds; "
                 f"using early-pass cache "
                 f"({len(early_js['data']['markets'])} markets)")
            return early_js, 200, _odds_fetched_at(early_path)
    return js, 200 if js is not None else None, _odds_fetched_at(raw_path)


for ev in today:
    mno = ev["eventId"].split(":")[-1]
    url = SB.format(quote(ev["eventId"], safe=""))
    raw_path = os.path.join(RAW, "odds", f"{mno}.json")
    js, st, fetched_at = _stage1_odds(ev, mno, url, raw_path)
    ev["_match_no"] = mno
    # Fix 1 (defense in depth): a non-10000 bizCode body is never odds, even
    # if it reached here via the early-pass cache (which loads raw JSON
    # directly, bypassing curl_get_json). curl_get_json already filters
    # these on the live path; this catches the early-pass path.
    # FIX-FIRST (review F14): an explicit null bizCode is success, like
    # a missing key (curl_get_json live path) — only a non-null,
    # non-10000 code is rejected.
    if js and isinstance(js, dict) and js.get("data") \
            and js.get("bizCode") in (None, SB_BIZCODE_OK):
        data = js["data"]
        if not os.path.exists(raw_path):
            with open(raw_path, "w") as f:
                json.dump(js, f)
        mkts = data.get("markets") or []
        flat = _flatten_markets(mkts)
        # Audit fix 4: identity fields from the detail payload fill any
        # gap the listing sweep left; early-payout + main-line flags are
        # stored at event level from the raw markets (per-market copies
        # belong to the shared flattener).
        for _k, _v in _listing_identity(None, data).items():
            if ev.get(_k) is None and _v is not None:
                ev[_k] = _v
        ev["odds"] = {"retrieved_at": fetched_at or TS(),
                      **_snapshot_stamp(fetched_at or TS()),
                      "source": "bookie:event",
                      "market_count": len(flat), "markets": flat,
                      "early_payout": _early_payout_summary(mkts),
                      "main_line_markets": _main_line_markets(mkts),
                      "market_names": [m["name"] for m in flat],
                      # F-328: corners offered on 23/189 fixtures
                      # 11 Dec; record per fixture so the inventory
                      # constraint is visible daily (detail fetch
                      # already runs per fixture; widening is
                      # book-side, shadow log tracks the count).
                      "corners_market_count": sum(
                          1 for m in flat
                          if "corner" in (m.get("name") or "").lower()),
                      "lastOddsChangeTime": _latest_odds_change(flat),
                      # Audit fix 7: fresh listing snapshot (sweep)
                      # vs detail odds -- moved prices mean the
                      # detail body is prep-cache age. Recorded,
                      # never used to overwrite detail odds.
                      "listing_snapshot_at": ev.get("listing_snapshot_at"),
                      "listing_freshness": (
                          listing_freshness_check(
                              ev.get("listing_markets"), flat)
                          if listing_freshness_check else None)}
        if not flat:
            ev["odds"]["error"] = (
                "empty detail inventory (listing marketCount=%s)"
                % listing_market_count(ev))
    else:
        err = f"no usable response (HTTP {st})"
        if _LAST_BIZCODE.get("value") is not None and not js:
            # FIX-FIRST (review F14): curl_get_json returned None after a
            # bizCode rejection — name it in the event record; the reason
            # used to survive only in failure_notes (capped at 200).
            err = (f"bizCode={_LAST_BIZCODE['value']} rejected/exhausted; "
                   f"no odds recorded (HTTP {st})")
        if js and isinstance(js, dict) and "bizCode" in js \
                and js.get("bizCode") != SB_BIZCODE_OK:
            # A rejected bizCode body is a failed fetch, not an unpriced
            # fixture: market_count 0 here means "no odds retrieved", and
            # the note records why. (Fix 1.)
            err = (f"bizCode={js.get('bizCode')} rejected; "
                   f"no odds recorded (HTTP {st})")
            note("bookie:event",
                 f"{ev['eventId']}: bizCode={js.get('bizCode')} rejected at "
                 f"Stage 1; no odds recorded")
        ev["odds"] = {"retrieved_at": TS(), "source": "bookie:event",
                      "market_count": 0, "markets": [], "market_names": [],
                      "odds_snapshot_missing_reason":
                          "no_odds_recorded",
                      "error": err}
    # Event-level mirror of the snapshot identity, so merge and
    # slip builders read it without opening the odds block. A
    # missing stamp stays missing here too, with its named reason.
    if ev["odds"].get("snapshot_id"):
        ev["odds_snapshot_id"] = ev["odds"]["snapshot_id"]
        ev["odds_snapshot_captured_at"] = ev["odds"].get(
            "snapshot_captured_at")
    else:
        ev.pop("odds_snapshot_id", None)
        ev.pop("odds_snapshot_captured_at", None)
        ev["odds_snapshot_missing_reason"] = ev["odds"].get(
            "odds_snapshot_missing_reason")
    if (today.index(ev) + 1) % 30 == 0:
        print(f"  odds {today.index(ev)+1}/{len(today)}", flush=True)

# Inventory widening (F-325): re-fetch empty/thin detail and
# large-catalogue no-corners fixtures once, paced and budget-capped,
# merging the market union. Fail-open: a widening failure never loses
# Stage-1 inventory or blocks the run; corners still absent after a
# refetch are the book not offering them, recorded as such.
try:
    import inventory_widening as _iw
    _cov_before = _iw.coverage_report(today)
    print(f"  inventory: corners offered "
          f"{_cov_before['corners_offered_fixtures']}/{_cov_before['fixtures']} "
          f"median detail {_cov_before['median_detail_markets']} "
          f"statuses {_cov_before['statuses']}", flush=True)
    _widen = _iw.widen_events(today)
    print(f"  inventory widening: attempted {_widen['attempted']} "
          f"deferred {_widen['deferred_over_budget']}", flush=True)
    atomic_write(os.path.join(WORK, "inventory_coverage.json"),
                 {"before": {k: v for k, v in _cov_before.items()
                             if k != "rows"},
                  "widening": _widen,
                  "after": {k: v for k, v in
                            _iw.coverage_report(today).items()
                            if k != "rows"}})
except ModuleNotFoundError as _e:
    # Deployment fault, not a data fault (17 Dec 2026: module absent
    # from the manifest, widening silently skipped). Fail closed.
    raise SystemExit(
        f"inventory widening module missing ({_e}) -- run folder is "
        "not synced; re-run sync_run_folder.py and preflight")
except Exception as _e:
    note("inventory_widening", f"widening pass failed (fail-open): {_e}")
    print(f"  inventory widening skipped (fail-open): {_e}", flush=True)

# ---------------------------------------------------------------- stage 2: gismo
print("STAGE 2: Sportradar gismo stats", flush=True)
# Audit fix 5: stats_season_referees + stats_season_topcards were
# orphaned dead cache (fetched by a warm step, never stored or read);
# they are season queries now and enrich distils them.
SEASON_QUERIES = ["stats_season_tables", "stats_season_goals", "stats_season_overunder",
                  "stats_season_fixtures", "stats_season_uniqueteamstats",
                  "stats_season_topgoals", "stats_season_topassists", "stats_season_injuries",
                  "stats_season_referees", "stats_season_topcards"]
season_cache = {}

def gismo(query, source="gismo"):
    """Fetch one gismo query; returns the 'doc' payload or None. Season queries cached.
    Raw responses are cached on disk, so a rerun reuses them instead of refetching."""
    if query in season_cache:
        return season_cache[query]
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", query)
    raw_path = os.path.join(RAW, "gismo", f"{safe}.json")
    cached = load_raw_json(raw_path)
    if cached and isinstance(cached, dict) and cached.get("doc"):
        payload = cached["doc"]
        if query.split("/")[0] in SEASON_QUERIES:
            season_cache[query] = payload
        return payload
    st, js, _ = fetch(GISMO.format(query), timeout=25, source=source)
    payload = None
    if js and isinstance(js, dict) and js.get("doc"):
        payload = js["doc"]
        try:
            with open(raw_path, "w") as f:
                json.dump(js, f)
        except OSError:
            pass
    if query.split("/")[0] in SEASON_QUERIES:
        season_cache[query] = payload
    return payload

for i, ev in enumerate(today):
    mno = ev["_match_no"]
    stats = {"retrieved_at": TS(), "source": "gismo"}
    mi = gismo(f"match_info/{mno}")
    if not mi:
        stats["match_info"] = None
        stats["error"] = "match_info returned no data"
        ev["stats"] = stats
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
        stats["stadium"] = {"_id": stadium.get("_id"), "name": stadium.get("name"), "city": stadium.get("city"),
                            "country": stadium.get("country"), "capacity": stadium.get("capacity"),
                            "googlecoords": stadium.get("googlecoords")}
    except (KeyError, IndexError, TypeError) as e:
        stats["error"] = f"match_info parse failed: {e}"
        ev["stats"] = stats
        continue
    # per-match queries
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
    # season-level (cached)
    if digits_only(str(season_id)):
        for q in SEASON_QUERIES:
            stats[q] = gismo(f"{q}/{season_id}")
    else:
        for q in SEASON_QUERIES:
            stats[q] = None
        note("gismo", f"{mno}: non-numeric season id, season queries skipped")
    ev["stats"] = stats
    if (i + 1) % 30 == 0:
        print(f"  gismo {i+1}/{len(today)} (season cache: {len(season_cache)})", flush=True)

# Checkpoint (11 Dec 2026): stages 1-2 are the expensive, irreplaceable
# part (bookie odds + gismo). Stage 3 is best-effort enrichment fetched
# sequentially; a service restart there used to lose the whole acquire
# because events.json is only written after stage 3. Persist the
# stage-2 state atomically so a restart can reuse it.
try:
    atomic_write(os.path.join(WORK, "events_checkpoint.json"),
                 {"stage": 2, "run_date": RUN_DATE, "events": today})
    print("  checkpoint: events_checkpoint.json (stage 2) written", flush=True)
except Exception as e:
    note("checkpoint", f"stage-2 checkpoint failed: {e}")

# ---------------------------------------------------------------- stage 3a: FotMob
print("STAGE 3: external enrichment (FotMob, beyondELO, Open-Meteo, FootyMetrics)", flush=True)
# Fix 5 (fetch part, 5 Dec 2026): the FotMob date was hardcoded 20261202 —
# wrong for any other run day. It is now the run day (RUN_DATE, from the
# run-folder name). NOTE: FotMob's api/data surface returned HTTP 401 with
# an empty body on every probe 5 Dec ~15:06-15:09 WAT — bare browser UA,
# +Accept, +Referer, full browser header set, www and non-www hosts, and
# the teams endpoint too — so FotMob is BLOCKED as a source until the 401
# is resolved elsewhere. No key/signup workaround is attempted here; a 401
# still degrades gracefully to 0 indexed teams (see the note below).
FOTMOB_DATE = RUN_DATE.replace("-", "")  # YYYYMMDD, e.g. 20261205
FOTMOB_MATCHES_FILE = os.path.join(RAW, "fotmob", f"matches_{FOTMOB_DATE}.json")
st, fm, _ = (None, load_raw_json(FOTMOB_MATCHES_FILE), None)
if fm is None:
    st, fm, _ = fetch(f"https://www.fotmob.com/api/data/matches?date={FOTMOB_DATE}", timeout=25, source="fotmob")
    if fm is None and st == 401:
        note("fotmob", "matches endpoint HTTP 401 (BLOCKED — 5 Dec 2026 probe: "
                       "401 on all header variants, www + non-www, matches + "
                       "teams endpoints; no key attempted); FotMob xG/injuries "
                       "unavailable for this run")
fotmob_by_team = {}
if fm:
    with open(FOTMOB_MATCHES_FILE, "w") as f:
        json.dump(fm, f)
    for lg in fm.get("leagues", []):
        for m in lg.get("matches", []):
            for side in ("home", "away"):
                t = m.get(side) or {}
                if t.get("id") and t.get("name"):
                    fotmob_by_team.setdefault(norm(t["name"]), {"id": t["id"], "name": t["name"]})
print(f"  FotMob teams indexed: {len(fotmob_by_team)}", flush=True)

# FotMob team pages (xG etc.) for joined teams only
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
print(f"  FotMob team pages fetched: {len(fotmob_team_data)}", flush=True)

def extract_team_xg(team_json, team_id):
    """Team-level season xG from FotMob's league-table xG column.

    The team page JSON contains a league table whose 'xg' list has one entry
    PER TEAM (id/teamId, xg, xgConceded, xPoints, ...). The entry matching
    this team's own id is the team's xG. A naive recursive search would grab
    another team's row, so match on id explicitly. Returns None if absent.
    """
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

# ---------------------------------------------------------------- stage 3b: beyondELO
elo_by_team = {}
be = load_raw_json(os.path.join(RAW, "beyondelo_teams.json"))
if be is None:
    st, be, _ = fetch("https://api.beyondelo.com/api/teams", timeout=25, source="beyondelo")
if be and isinstance(be, dict):
    with open(os.path.join(RAW, "beyondelo_teams.json"), "w") as f:
        json.dump(be, f)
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
    # The shared session carries a browser like identity header for
    # other sources. A lawful weather call must never carry that
    # spoofed browser identity, so the honest product identity is
    # set here unless the weather module already named its own.
    weather_headers = dict(headers or {})
    weather_headers.setdefault("User-Agent", "DefterWeather/1.0")
    r = session.get(url, timeout=timeout, headers=weather_headers)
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
            today, fetcher=_weather_fetcher,
            cache_path=_coords_cache,
            licence_cleared=bool(_open_meteo_key),
            api_key=_open_meteo_key,
            retrieved_at=TS())
    elif _weather_provider == "met-norway":
        import weather_metnorway as _wx
        weather_summary = _wx.attach_weather(
            today, fetcher=_weather_fetcher,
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
        "fixtures": len(today), "with_weather": 0,
        "missing": len(today), "weather_share": 0.0 if today else None,
        "status": "module_unavailable", "affects_selections": False,
        "weather_unavailable": (
            "weather_unavailable: weather module failed: "
            f"{type(_wx_e).__name__}: {_wx_e}")}
    for _ev in today:
        _ev["weather"] = {
            "source": os.environ.get(
                "GOAT_WEATHER_PROVIDER", "met-norway"),
            "retrieved_at": TS(),
            "value": None, "missing": True,
            "error": weather_summary["weather_unavailable"],
            "status": "missing"}
if weather_summary.get("with_weather") == 0 and today:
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

# ---------------------------------------------------------------- stage 3d: FootyMetrics league rates (best effort)
print("  FootyMetrics league rates (best effort)", flush=True)
fm_rates = {}   # normalised league name -> raw page text length / parsed rows
try:
    st, _js, html = fetch("https://footymetrics.com/leagues", timeout=25, source="footymetrics")
    league_links = {}
    if html:
        # Anchors contain nested <span>/<img> before the league name, so capture
        # the whole anchor inner HTML and strip tags to get the name.
        for m in re.finditer(r'href="(/leagues/\d+-[^"]+)"[^>]*>(.*?)</a>', html, flags=re.S):
            name = re.sub(r"<[^>]+>", " ", m.group(2))
            name = re.sub(r"\s+", " ", name).strip()
            if name:
                league_links[norm(name)] = "https://footymetrics.com" + m.group(1)
    print(f"  FootyMetrics leagues indexed: {len(league_links)}", flush=True)
    sb_leagues = sorted({norm(ev["league"]) for ev in today})
    matched = {L: league_links[L] for L in sb_leagues if L in league_links}
    print(f"  FootyMetrics league matches: {len(matched)}/{len(sb_leagues)}", flush=True)
    for L, url in list(matched.items())[:40]:
        st, _j2, html2 = fetch(url, timeout=25, source="footymetrics")
        if html2:
            # strip tags to text, keep team rows that mention our teams
            text = re.sub(r"<script.*?</script>", " ", html2, flags=re.S)
            text = re.sub(r"<style.*?</style>", " ", text, flags=re.S)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"\s+", " ", text)
            fm_rates[L] = {"url": url, "text_len": len(text),
                           "snippet": text[:2000]}
except Exception as e:
    note("footymetrics", f"league-rate pass failed: {e}")

# ---------------------------------------------------------------- combine into events.json
print("Combining events.json", flush=True)
events = []
for ev in today:
    hn, an = norm(ev["home"]), norm(ev["away"])
    fm_h = fotmob_by_team.get(hn) or {}
    fm_a = fotmob_by_team.get(an) or {}
    xg_h = extract_team_xg(fotmob_team_data.get(hn, {}), (fm_h or {}).get("id")) if hn in fotmob_team_data else None
    xg_a = extract_team_xg(fotmob_team_data.get(an, {}), (fm_a or {}).get("id")) if an in fotmob_team_data else None
    rec = {
        "eventId": ev["eventId"],
        "home": ev["home"], "away": ev["away"],
        "league": ev["league"], "kickoff_wat": ev["ko"],
        "early_pass_done": bool(ev.get("early_pass_done")),
        "marketCount_listing": ev.get("markets"),
        "bookable_on_mexico": None,
        "bookable_on_mexico_reason": None,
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
        **{k: ev.get(k) for k in (
            "tournament_id", "tournament_name", "category_id",
            "category_name", "home_team_id", "away_team_id", "game_id",
            "venue", "booking_status", "event_source", "top_team",
            "listing_markets", "listing_snapshot_at",
            "placeholder_id", "placeholder_bindable_markets",
            "placeholder_markets_bind") if ev.get(k) is not None},
        "sources_used": ["bookie:listing", "bookie:event", "gismo", "fotmob",
                         "beyondelo", (ev.get("weather") or {}).get("source") or "weather"] + (["footymetrics"] if norm(ev["league"]) in fm_rates else []),
    }
    rec["bookable_on_mexico"], rec["bookable_on_mexico_reason"] = mexico_flag(ev)
    rec["statscoverage"] = {
        "odds_present": bool((ev.get("odds") or {}).get("market_count")),
        "match_info_present": bool((ev.get("stats") or {}).get("match_info")),
        "xg_present": bool(xg_h or xg_a),
        "weather_present": bool((ev.get("weather") or {}).get("value")),
        "elo_present": bool(elo_by_team.get(hn) or elo_by_team.get(an)),
    }
    events.append(rec)

# Restored endpoint families (owner order, 21 Dec 2026): the thirteen
# families an earlier audit marked do not import are restored through
# lawful routes before acquisition completes. Lawful producers write
# restored_endpoint_records.json in the run folder. Identity is the
# Sportradar event identifier, fixture discovery never adds fixtures,
# consensus, prediction, and language model families vote as
# decision makers with named weights, and a missing
# family reads missing with the reason named. Coverage and the
# consumption ledger are written beside events.json.
restored_summary = None
try:
    import restored_endpoint_families as _ref
    _ref_records = {}
    _ref_path = os.path.join(WORK, "restored_endpoint_records.json")
    if os.path.exists(_ref_path):
        with open(_ref_path, encoding="utf-8") as _ref_file:
            _ref_records = json.load(_ref_file)
    # Lawful producers from files already in the run folder fill any
    # family the records file did not carry, so the six decision
    # maker families vote on the next acquisition.
    # Copied Oracle code as is (owner order, 21 Dec 2026): verify
    # every copied file against the hash manifest, then read output
    # records the copied tools wrote before the lawful producers
    # fill any family still missing. Joining work only sits around
    # the copied code. Nothing in the copied tree is edited or
    # disabled here, and a hash fault is named, never hidden.
    import oracle_copy_joining as _copy_joining
    _copy_faults = _copy_joining.verify_copied_files()
    if _copy_faults:
        note("oracle_copy_joining",
             "copied Oracle file faults: %s" % "; ".join(_copy_faults))
    for _family, _rows in _copy_joining.records_from_copied_outputs(
            WORK, events, TS()).items():
        _ref_records.setdefault(_family, _rows)
    import decision_sources as _decision_sources
    for _family, _rows in _decision_sources.records_from_run_files(
            WORK, events, TS()).items():
        _ref_records.setdefault(_family, _rows)
    # ESPN, Sky Sports, and BBC Sport fixture discovery: convert
    # the rows the news route already wrote in this run folder
    # into restored family records through the one shared rss
    # conversion. Context only at weight zero, identity
    # cross-check, no fixture added and no selection moved.
    for _family, _rows in _ref.records_from_rss_news(
            WORK, events, TS(), run_date=RUN_DATE).items():
        _ref_records.setdefault(_family, _rows)
    # Livescore crosscheck rows become identity cross-check
    # records. Context only at weight zero, no fixture added and
    # no selection moved. Producer timing: the crosscheck diff
    # for the run date is written first when absent, so a fresh
    # run date does not read this family missing on every
    # fixture. A producer failure is named and acquisition
    # continues with the family honest missing.
    _livescore_ensure = _ref.ensure_livescore_diff(WORK, RUN_DATE)
    if _livescore_ensure.get("status") not in ("present",
                                               "produced"):
        note("livescore_producer",
             "crosscheck diff not produced: %s"
             % _livescore_ensure.get("reason"))
    for _family, _rows in _ref.records_from_livescore_diff(
            WORK, events, TS(), run_date=RUN_DATE).items():
        _ref_records.setdefault(_family, _rows)
    restored_summary = _ref.attach_restored_context(
        events, _ref_records, retrieved_at=TS())
    atomic_write(os.path.join(
        WORK, "restored_endpoint_coverage.json"), restored_summary)
    for _ev in events:
        _ev.setdefault("sources_used", []).append(
            "restored_endpoint_families")
    print("  restored endpoint families: %d families, %d eligible "
          "fixtures, coverage and consumption ledger written"
          % (restored_summary["families"],
             restored_summary["eligible_fixtures"]), flush=True)
except Exception as _ref_e:
    note("restored_endpoint_families",
         "restored endpoint stage failed: %s" % _ref_e)
    restored_summary = {"status": "module_unavailable",
                        "error": str(_ref_e)}

atomic_write(os.path.join(WORK, "events.json"), events)

# Fix 2 (5 Dec 2026) — odds-coverage gate for enrichment.
# On 5 Dec enrich_v2.py ran when only 95/720 fixtures had odds (13.2%) and
# targeted 31 fixtures; the odds were later repaired for 133 fixtures but
# enrichment was never re-run, so ~500 fixtures carry "Not acquired" for
# corner/shots/cards rates although the gismo calls would succeed
# (CONSOLIDATED-INVENTORY.md §2a/§5). This gate stops that sequence.
# Threshold: 0.80 (80%). Interface (for enrich_v2.py / the coordinator):
#   file: coverage.json, key: "odds_coverage_gate"
#   fields: threshold, odds_present_count, events_total, odds_coverage,
#           status ("PASS" | "BLOCKED"), enrich_v2_may_run (bool),
#           analysis_may_proceed (bool), action_if_blocked, rerun_trigger
# FIX-FIRST (review F2, 5 Dec 2026): the first version of this gate
# REFUSED to run enrich_v2.py when BLOCKED — but the batch drivers load
# enrichment_v2.json unguarded at import, so a sub-80% day crashed the
# whole board (no verdicts, no slips, no delivery) instead of producing
# the thin board the 5 Dec run produced. The gate now blocks ANALYSIS,
# not enrichment: enrich_v2.py ALWAYS runs (so enrichment_v2.json always
# exists, thin or not) and the gate record + the GATE-BLOCKED marker file
# say whether the board may be built from it. After ANY odds repair
# lands (repair_s4.py / rebuild_events_odds.py), enrich_v2.py MUST be
# re-run against the repaired events.json — the gate record is the check
# the repair scripts (or the coordinator) re-read, and the 04:15-04:35
# repair + enrich re-run slot performs it.
ODDS_COVERAGE_GATE_THRESHOLD = 0.80


def odds_coverage_gate(events_total, odds_present_count,
                       threshold=ODDS_COVERAGE_GATE_THRESHOLD):
    """Odds-coverage gate for Stage 4 (Fix 2). Returns the gate record dict.
    status is PASS iff odds coverage >= threshold, else BLOCKED."""
    total = events_total or 0
    present = odds_present_count or 0
    coverage = round(present / total, 4) if total else 0.0
    passed = total > 0 and coverage >= threshold
    return {
        "threshold": threshold,
        "odds_present_count": present,
        "events_total": total,
        "odds_coverage": coverage,
        "status": "PASS" if passed else "BLOCKED",
        # FIX-FIRST (review F2): enrichment ALWAYS runs — see the header
        # comment above. This field stays True by design so no consumer
        # can mistake BLOCKED for "no enrichment file exists".
        "enrich_v2_may_run": True,
        # The gate blocks ANALYSIS: the board must not be built from a
        # BLOCKED enrichment until odds are repaired and enrich is
        # re-run (rerun_trigger below).
        "analysis_may_proceed": passed,
        "action_if_blocked": (
            "BLOCKED: enrich_v2.py WILL still run (a thin packet beats "
            "no packet — the batch drivers need enrichment_v2.json to "
            "exist), but do NOT build the board from it. Repair odds "
            "first (repair_s4.py / rebuild_events_odds.py), re-run "
            "enrich_v2.py, and only build once odds_coverage >= 0.80."
        ) if not passed else (
            "PASS: odds coverage is at/above the 80% gate; enrich_v2.py "
            "runs and the board may be built from the enrichment."
        ),
        "rerun_trigger": (
            "After any odds repair lands (repair_s4.py / "
            "rebuild_events_odds.py), enrich_v2.py MUST be re-run against "
            "the repaired events.json before the board is built, and the "
            "odds_coverage_gate in coverage.json re-checked."
        ),
    }

# ---------------------------------------------------------------- coverage
n = len(events)
cov = {
    "date": RUN_DATE,
    "generated_at_utc": TS(),
    "events_after_filters": n,
    "listed_fixtures": len(fixtures),
    "dropped_records_by_reason": dropped,
    "excluded_fixtures": excluded_fixtures,
    "odds_present_share": round(sum(1 for e in events if e["statscoverage"]["odds_present"]) / n, 4),
    "odds_present_count": sum(1 for e in events if e["statscoverage"]["odds_present"]),
    "stats_present_share": round(sum(1 for e in events if e["statscoverage"]["match_info_present"]) / n, 4),
    "stats_present_count": sum(1 for e in events if e["statscoverage"]["match_info_present"]),
    "xg_share": round(sum(1 for e in events if e["statscoverage"]["xg_present"]) / n, 4),
    "weather_share": round(sum(1 for e in events if e["statscoverage"]["weather_present"]) / n, 4),
    "elo_share": round(sum(1 for e in events if e["statscoverage"]["elo_present"]) / n, 4),
    "per_source_failures": failures,
    "failure_notes": failure_notes,
    "footymetrics_leagues_matched": len(fm_rates),
    "fotmob_teams_indexed": len(fotmob_by_team),
    "beyondelo_teams_indexed": len(elo_by_team),
    "season_queries_cached": len(season_cache),
    "bookable_on_mexico": {
        "yes": sum(1 for e in events if e.get("bookable_on_mexico") is True),
        "no": sum(1 for e in events if e.get("bookable_on_mexico") is False),
        "unknown": sum(1 for e in events if e.get("bookable_on_mexico") is None),
        "method": "gismo team countrycode + tournament; Kenya/Ethiopia domestic leagues confirmed absent on Mexico by live browser check 1 Dec 01:05 WAT; Jamaica PL and Romania Cup confirmed present; all else unverified",
        "not_bookable_fixtures": [
            f"{e['league']} | {e['home']} v {e['away']} | {e['kickoff_wat']}"
            for e in events if e.get("bookable_on_mexico") is False
        ],
    },
}
# Fix 2: record the odds-coverage gate in coverage.json (interface for
# enrich_v2.py / the coordinator — see odds_coverage_gate above).
odds_gate = odds_coverage_gate(n, cov["odds_present_count"])
cov["odds_coverage_gate"] = odds_gate
# Slice 2 loud zeros: 0 percent is a named failure record, never a
# quiet share. xg_join later replaces the xG record with the full
# FootyStats, FotMob, APWin shadow order and health event.
cov["weather_summary"] = weather_summary
cov["restored_endpoint_families"] = restored_summary
if n and cov["weather_share"] == 0:
    cov["weather_unavailable"] = weather_summary.get(
        "weather_unavailable",
        "weather_unavailable: 0 fixtures have weather")
if n and cov["xg_share"] == 0:
    cov["xg_enrichment_failed"] = {
        "status": "xg_enrichment_failed", "fixtures": n,
        "real_xg_found": 0, "real_xg_rate": 0.0,
        "sources_tried": ["fotmob_acquire"],
        "fotmob_teams_indexed": len(fotmob_by_team),
        "picks_unchanged": True,
        "disclosure": ("xG enrichment failed at acquire: FotMob "
                       "indexed "
                       f"{len(fotmob_by_team)} teams and 0 of {n} "
                       "fixtures carry xG. The join stage tries "
                       "FootyStats, then FotMob, then APWin shadow "
                       "fallback beside real xG only.")}
# Audit fix 8 (13 Dec 2026): coverage honesty. The shares above are
# present/file-count shares; most gismo families arrive as empty
# shells on a large share of fixtures/teams/seasons (13 Dec:
# averagesquad 911/1250 empty, funfacts 390/625, topgoals 262/334,
# topassists 303/334, injuries 273/334), so present-share overstates
# usable coverage. payload_coverage records the NON-EMPTY payload
# share per family next to the present share. This adds reporting
# only: the odds-coverage gate above is unchanged and remains the
# only analysis-blocking coverage gate.
# Audit fix 9: known-not-called endpoints (KE/GH/ZM sister odds,
# flexiblebet getOddsKey, livescore statistics-tab API) carry a
# recorded reference-only/unavailable decision in coverage.json so
# "not called" is a decision on record, not an oversight; the
# independent cross-book reference is MSport, already wired.
try:
    import coverage_honesty as _ch
    cov["payload_coverage"] = _ch.family_coverage(events)
    cov["known_not_called_endpoints"] = _ch.ENDPOINT_DECISIONS
    cov["cross_book_reference"] = _ch.CROSS_BOOK_REFERENCE
except Exception as _e:
    # Fail-open for acquisition, fail-visible for honesty: the run
    # checklist WARNs when payload_coverage is absent, so a missing
    # module in the run folder cannot silently restore file-count
    # coverage claims.
    note("coverage_honesty", f"payload coverage failed: {_e}")
    cov["payload_coverage"] = None
# worst 5 leagues by coverage
from collections import defaultdict
by_league = defaultdict(lambda: {"n": 0, "odds": 0, "stats": 0, "xg": 0, "weather": 0, "elo": 0})
for e in events:
    b = by_league[e["league"]]
    b["n"] += 1
    for k, sk in (("odds", "odds_present"), ("stats", "match_info_present"),
                  ("xg", "xg_present"), ("weather", "weather_present"), ("elo", "elo_present")):
        if e["statscoverage"][sk]:
            b[k] += 1
worst = []
for lg, b in by_league.items():
    score = (b["odds"] + b["stats"] + b["xg"] + b["weather"] + b["elo"]) / (5 * b["n"])
    worst.append((round(score, 2), lg, b))
worst.sort()
cov["worst_5_leagues"] = [{"league": lg, "coverage_score": s, "counts": b} for s, lg, b in worst[:5]]
cov["leagues_total"] = len(by_league)
atomic_write(os.path.join(WORK, "coverage.json"), cov)

report = []
report.append("# Acquisition report — 2 Dec 2026")
report.append(f"Generated: {cov['generated_at_utc']}")
report.append(f"Total events analysed: {n} (Bookie fixtures kicking off 2 Dec WAT)")
report.append(f"Odds coverage: {cov['odds_present_count']}/{n} = {cov['odds_present_share']:.1%}")
report.append(f"Odds-coverage gate (Stage 4, Fix 2): {odds_gate['status']} — coverage {odds_gate['odds_coverage']:.1%} vs threshold {odds_gate['threshold']:.0%} (analysis may proceed: {odds_gate['analysis_may_proceed']})")
report.append(f"Stats (gismo match_info) coverage: {cov['stats_present_count']}/{n} = {cov['stats_present_share']:.1%}")
if cov.get("payload_coverage"):
    # Fix 8: usable (non-empty) share per family, worst first —
    # present/file-count share alone overstates coverage.
    report.extend(_ch.summary_lines(cov["payload_coverage"]))
    report.append("Known-not-called endpoints (fix 9, decision on record in coverage.json): "
                  + "; ".join(f"{d['id']}={d['status']}" for d in cov["known_not_called_endpoints"])
                  + f"; cross-book reference: {cov['cross_book_reference']['source']} (reference-only, never a pick input)")
else:
    report.append("Payload coverage (non-empty share per family): UNAVAILABLE — coverage_honesty module failed; present/file-count shares above overstate usable coverage")
report.append(f"xG enrichment: {cov['xg_share']:.1%} | Weather: {cov['weather_share']:.1%} | Elo: {cov['elo_share']:.1%}")
if cov.get("xg_enrichment_failed"):
    report.append("XG_ENRICHMENT_FAILED: "
                  + cov["xg_enrichment_failed"]["disclosure"])
if cov.get("weather_unavailable_count"):
    _wux = (cov.get("weather_unavailable_examples") or [""])[0]
    report.append(f"weather_unavailable: {cov['weather_unavailable_count']}/{n} fixtures had no weather value (first: {_wux})")
elif cov.get("weather_unavailable"):
    report.append(cov["weather_unavailable"])
report.append(f"Leagues: {cov['leagues_total']} | FotMob teams indexed: {cov['fotmob_teams_indexed']} | beyondELO teams: {cov['beyondelo_teams_indexed']} | FootyMetrics leagues matched: {cov['footymetrics_leagues_matched']}")
report.append(f"Bookie Mexico catalogue (informational only; booking is against Nigeria Bookie, no fixture dropped): confirmed offered={cov['bookable_on_mexico']['yes']} confirmed absent={cov['bookable_on_mexico']['no']} unverified={cov['bookable_on_mexico']['unknown']} (Kenya/Ethiopia domestic leagues not offered on Mexico; Jamaica Premier League and Romania Cup confirmed offered; all else unverified)")
report.append("## 5 leagues with worst coverage")
for w in cov["worst_5_leagues"]:
    report.append(f"- {w['league']}: score {w['coverage_score']} — {w['counts']}")
report.append("## Failures by source")
for k, v in failures.items():
    report.append(f"- {k}: {v} failures")
report.append("## Notes")
report.append("- LiveScore API dead (HTTP 410) — not used. ClubElo unreachable — beyondELO used instead.")
report.append("- Understat getLeagueData returns HTML not JSON — not used; xG from FotMob team pages only.")
report.append("- FBref not used for xG (Opta feed ended Jan 2026). API-Football has no key — not attempted.")
report.append("- SoccerStats is bot-walled on plain requests — goal-timing bands not fetched in this batch run; gismo overunder/uniqueteamstats cover rates instead.")
with open(os.path.join(WORK, "report.md"), "w") as f:
    f.write("\n".join(report) + "\n")
print("\n".join(report), flush=True)
print("DONE", flush=True)

# ---------------------------------------------------------------- stage 4 (v2, endpoint-probe P0/P1): enrichment standard
# Runs enrich_v2.py (gismo match_statistics + stats_match_timeline for
# non-goal-market fixtures, sportList validation, Stats_to_acquire
# enrichment for every fixture) after events.json/coverage.json are
# written, so every future run produces enrichment_v2.json and
# coverage_v2.json as standard practice. Never fails the run: a stage 4
# failure is logged in `failures` and the v1 outputs above stand.
print("STAGE 4: enrichment v2 (match_statistics, timelines, sportList, Stats_to_acquire)", flush=True)
if not odds_gate["analysis_may_proceed"]:
    # FIX-FIRST (review F2): the gate blocks ANALYSIS, not enrichment.
    # enrich_v2.py still runs below (a thin packet beats no packet —
    # the batch drivers load enrichment_v2.json unguarded at import).
    # The board must NOT be built from this enrichment until odds are
    # repaired and enrich is re-run (04:15-04:35 slot); the GATE-BLOCKED
    # marker file + the gate record in coverage.json say so.
    print(f"  *** STAGE 4 GATE BLOCKED: "
          f"{odds_gate['odds_present_count']}/{odds_gate['events_total']} odds "
          f"= {odds_gate['odds_coverage']:.1%} < threshold "
          f"{odds_gate['threshold']:.0%} — enrich_v2.py STILL RUNS, but the "
          f"board must NOT be built from this enrichment ***", flush=True)
    print(f"  {odds_gate['action_if_blocked']}", flush=True)
    print(f"  {odds_gate['rerun_trigger']}", flush=True)
    try:
        with open(os.path.join(WORK, "GATE-BLOCKED"), "w") as _gf:
            _gf.write("odds_coverage_gate BLOCKED: %s/%s odds = %.1f%% < %.0f%%\n"
                      "Do NOT build the board from this enrichment.\n"
                      "Repair odds, re-run enrich_v2.py, re-check the gate.\n"
                      % (odds_gate["odds_present_count"], odds_gate["events_total"],
                         odds_gate["odds_coverage"] * 100, odds_gate["threshold"] * 100))
    except OSError:
        pass
    note("enrich_v2", f"STAGE 4 GATE BLOCKED: "
                      f"{odds_gate['odds_coverage']:.1%} < "
                      f"{odds_gate['threshold']:.0%}; enrich_v2.py runs anyway "
                      f"(thin packet); board build blocked until repair + re-run")
if True:
    try:
        import subprocess
        _r = subprocess.run([sys.executable, os.path.join(WORK, "enrich_v2.py")],
                            capture_output=True, text=True, timeout=7200)
        if _r.stdout:
            print(_r.stdout[-3000:], flush=True)
        if _r.returncode != 0:
            note("enrich_v2", f"enrich_v2.py exited {_r.returncode}: {(_r.stderr or '')[-500:]}")
            print(f"  STAGE 4 FAILED (returncode {_r.returncode}); v1 outputs above are unaffected", flush=True)
        else:
            print("  STAGE 4 done: enrichment_v2.json + coverage_v2.json written", flush=True)
    except Exception as _e:
        note("enrich_v2", f"stage 4 could not run: {_e}")
        print(f"  STAGE 4 could not run: {_e}; v1 outputs above are unaffected", flush=True)

# ---------------------------------------------------------------- stage 5: football-data enrichment
# Runs football_data/refresh.py for this run date (dry-run against
# events.json) via football_data_loader.py, builds the canonical packet
# block per fixture (Use 1 league base rates from derived.json; Use 2
# measured Both Halves rates from HTHG/HTAG, league + per-team; Use 3
# shrinkage targets — true season-long league means for corners, cards,
# shots, shots on target and fouls; Use 4 HxG/AxG where FotMob lacks
# it), attaches the block to each event in events.json (so it is IN the
# analysis packet), writes football_data.json, and merges a football_data
# summary into coverage.json. Never fails the run: any loader/refresh
# failure returns football_data: not_available, is logged in `failures`,
# and the v1/v2 outputs above stand. A fixture with no block is
# "not covered" — never guessed. Stale divisions (>3 days) are flagged
# on the block and never treated as fresh. 38 divisions, not 22.
# (ORACLE import item 4; first live use: the 2 Dec run.)
print("STAGE 5: football-data enrichment (refresh.py dry-run)", flush=True)
try:
    sys.path.insert(0, WORK)  # football_data_loader.py lives beside acquire.py
    from football_data_loader import (load_football_data,
                                      write_football_data_json,
                                      attach_to_events)
    _fd = load_football_data(RUN_DATE, WORK)
    _fd_path = write_football_data_json(WORK, _fd)
    if _fd["status"] == "ok":
        _attached, _covered = attach_to_events(WORK, _fd)
        cov = _fd.get("coverage") or {}
        print(f"  STAGE 5 done: football_data.json written; "
              f"{_attached} blocks attached into events.json "
              f"({_covered} covered, {cov.get('covered')}/{cov.get('fixtures')} fixtures, "
              f"stale divisions: {cov.get('stale_divisions') or 'none'})", flush=True)
        try:
            with open(os.path.join(WORK, "coverage.json")) as _f:
                _cov_doc = json.load(_f)
            _cov_doc["football_data"] = {
                "status": "ok",
                "covered": cov.get("covered"),
                "fixtures": cov.get("fixtures"),
                "coverage_pct": cov.get("coverage_pct"),
                "by_division": cov.get("by_division"),
                "stale_divisions": cov.get("stale_divisions"),
            }
            with open(os.path.join(WORK, "coverage.json"), "w") as _f:
                json.dump(_cov_doc, _f, indent=1)
        except Exception as _ce:
            note("football_data", f"coverage.json merge failed: {_ce}")
        # E1 proof (holistic plan item E1): emit one FD-USE<n> log line per
        # football-data use and write football_data_proof.json into the run
        # folder, via verify_football_data_uses.py (lives beside acquire.py).
        # Best-effort only: a proof failure is logged, never fails the run.
        # The 1 Dec lesson: the run folder once claimed Stage 5 was wired
        # while carrying zero football-data artifacts — the proof file is
        # what makes that sentence checkable from now on.
        try:
            _vscript = os.path.join(WORK, "verify_football_data_uses.py")
            if os.path.exists(_vscript):
                _vp = subprocess.run(
                    [sys.executable, _vscript, WORK, "--date", RUN_DATE,
                     "--write-proof"], capture_output=True, text=True,
                    timeout=600)
                print(_vp.stdout[-2000:], flush=True)
                if _vp.returncode != 0:
                    note("football_data",
                         f"fd proof verification exited {_vp.returncode}")
            else:
                # Issue #489: fail loudly, checklist-visible, never a
                # quiet note. The missing proof file keeps acq-fd-proof
                # at WARN/FAIL on the checklist face.
                for _n in range(1, 7):
                    print(f"FD-USE{_n}: FAIL - "
                          "verify_football_data_uses.py not beside "
                          "acquire.py; proof not emitted (issue #489)",
                          flush=True)
                note("football_data",
                     "verify_football_data_uses.py not beside acquire.py; "
                     "FD-USE proof lines not emitted")
        except Exception as _ve:
            note("football_data", f"fd proof emit failed (non-fatal): {_ve}")
    else:
        note("football_data", f"football_data not_available: {_fd.get('reason')}")
        print(f"  STAGE 5 not_available: {_fd.get('reason')}; "
              "v1/v2 outputs above are unaffected", flush=True)
        # E1 proof: a failed Stage 5 is six failed uses, stated plainly.
        for _n in range(1, 7):
            print(f"FD-USE{_n}: FAIL — football-data not_available: "
                  f"{_fd.get('reason')}", flush=True)
except Exception as _e:
    note("football_data", f"stage 5 could not run: {_e}")
    print(f"  STAGE 5 could not run: {_e}; v1 outputs above are unaffected", flush=True)

# ---------------------------------------------------------------- stage 5b: pi-ratings enrichment (P4, approved 1 Dec ~19:50 WAT)
# Computes pi-ratings in-house from the football-data corpus
# (pi_ratings.py, Constantinou & Fenton 2013) and attaches a pi_ratings
# block to each event in events.json, beside beyondELO. Enrichment only:
# no fitted model, no selection influence — the CatBoost fit that consumes
# these features belongs to A8 and happens only at the 30-day gate.
# Best-effort like Stage 5: any failure is logged in `failures` and the
# run continues with the v1/v2 + Stage 5 outputs standing.
print("STAGE 5b: pi-ratings enrichment (football-data corpus replay)", flush=True)
try:
    _pi_script = os.path.join(WORK, "pi_ratings.py")
    if os.path.exists(_pi_script):
        _pi = subprocess.run(
            [sys.executable, _pi_script, "--date", RUN_DATE,
             "--run-dir", WORK, "--attach"],
            capture_output=True, text=True, timeout=1200)
        if _pi.returncode == 0:
            try:
                _pi_sum = json.loads(_pi.stdout)
                print(f"  STAGE 5b done: pi-ratings computed "
                      f"({_pi_sum.get('matches_replayed')} matches replayed, "
                      f"{_pi_sum.get('teams_rated')} teams rated, "
                      f"{(_pi_sum.get('coverage') or {}).get('fixtures', {}).get('covered')} "
                      f"fixtures covered, "
                      f"{_pi_sum.get('covered_in_events')} attached into events.json)",
                      flush=True)
            except Exception:
                print("  STAGE 5b done: pi-ratings computed "
                      "(summary unparsable, see output tail)", flush=True)
                print(_pi.stdout[-1000:], flush=True)
        else:
            note("football_data",
                 f"pi-ratings exited {_pi.returncode}: {(_pi.stderr or '')[-300:]}")
            print(f"  STAGE 5b FAILED (returncode {_pi.returncode}); "
                  "v1/v2 + Stage 5 outputs above are unaffected", flush=True)
    else:
        note("football_data",
             "pi_ratings.py not beside acquire.py; pi-ratings not computed")
        print("  STAGE 5b skipped: pi_ratings.py not beside acquire.py",
              flush=True)
except Exception as _e:
    note("football_data", f"stage 5b could not run: {_e}")
    print(f"  STAGE 5b could not run: {_e}; v1/v2 + Stage 5 outputs above "
          "are unaffected", flush=True)

# ---------------------------------------------------------------- stage 5c: Football Charts enrichment (D2, approved 1 Dec ~19:35 WAT)
# Offline enrichment tables, never a live call. Runs only where
# football-data has no coverage (merge_blocks enforces it).
# File-based like Stage 5's attach_to_events: events.json is reloaded fresh
# here — the in-memory `events` list is stale after Stage 5/5b attached
# their blocks to the file, so attaching to it would clobber them.
# ev["football_data"] is NOT replaced. Best-effort like Stage 5: any
# failure is logged in `failures` and the run continues with the v1/v2 +
# Stage 5/5b outputs standing.
print("STAGE 5c: Football Charts enrichment (offline tables)", flush=True)
try:
    sys.path.insert(0, os.path.dirname(WORK))  # databases/ root for the import
    from databases.football_charts import fixture_block as fc_block
    _fc_dir = os.path.join(os.path.dirname(WORK), "databases", "football_charts")
    _fc_derived = fc_block.load_derived(_fc_dir)
    if _fc_derived is None:
        note("football_charts", "football_charts: not_available (derived_fc.json not found)")
        print("  STAGE 5c not_available: derived_fc.json not found; "
              "v1/v2 + Stage 5/5b outputs above are unaffected", flush=True)
    else:
        _fc_events = load_raw_json(os.path.join(WORK, "events.json")) or []

        def _fc_country_of(_ev):
            try:
                _m = _ev["stats"]["match_info"][0]["data"]["match"]
                _t = _m.get("teams") or {}
                for _side in ("home", "away"):
                    _cc = (_t.get(_side) or {}).get("countrycode") or {}
                    _name = _cc.get("name") if isinstance(_cc, dict) else _cc
                    if _name:
                        return _name
            except Exception:
                return None
            return None

        _fc_blocks = fc_block.build_blocks_for_events(_fc_events, _fc_derived, _fc_country_of)
        _fc_attached = 0
        _fc_covered = 0
        for _ev in _fc_events:
            _fd_blk = _ev.get("football_data") or {"covered": False}
            _merged, _src = fc_block.merge_blocks(_fd_blk, _fc_blocks.get(_ev["eventId"]))
            _ev["football_charts"] = _fc_blocks.get(_ev["eventId"])
            _fc_attached += 1
            if (_fc_blocks.get(_ev["eventId"]) or {}).get("covered"):
                _fc_covered += 1
        atomic_write(os.path.join(WORK, "events.json"), _fc_events)
        print(f"  STAGE 5c done: {_fc_attached} football_charts blocks attached "
              f"into events.json ({_fc_covered} covered)", flush=True)
except Exception as _e:
    note("football_charts", f"stage 5c could not run: {_e}")
    print(f"  STAGE 5c could not run: {_e}; v1/v2 + Stage 5/5b outputs above "
          "are unaffected", flush=True)

# D-16: per-run sidecar snapshot of the run's final events.json
# (gzipped + hash, in <run folder>/sidecar/). Placed at the end so it
# captures the final form (stage 5c above may rewrite events.json).
# Archiving must never break the run: failures are printed, not raised.
try:
    from sidecar_archive import archive_sidecar
    _sc = archive_sidecar(os.path.join(WORK, "events.json"), WORK, RUN_DATE)
    if _sc.get("ok"):
        print("  sidecar: events.json snapshot %s" % _sc["snapshot"], flush=True)
    else:
        print("  sidecar: events.json snapshot FAILED: %s" % _sc.get("error"),
              flush=True)
except Exception as _e:
    print("  sidecar: events.json snapshot failed: %s" % _e, flush=True)

# F-341: producer step for the slim gate index. Write
# events.json.slim.json (gate rows bound to the final events.json by
# sha256) so run_checklist.py / validate_board.py load the index
# instead of re-parsing ~774MB (41-68s against the 120s checklist
# validator timeout). Placed after the sidecar so it binds the final
# form; if a later stage rewrites events.json the hash mismatch makes
# consumers stream-parse and the checklist refreshes the index.
# Best-effort like the sidecar: failures are printed, never raised.
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from fixture_stream import ensure_slim_index
    _slim = ensure_slim_index(os.path.join(WORK, "events.json"))
    if _slim:
        print("  slim index: %s (%d gate rows)"
              % (_slim["index_path"], _slim["rows"]), flush=True)
    else:
        print("  slim index: NOT written (source missing/corrupt or "
              "write failed); checklist/validator stream-parse",
              flush=True)
except Exception as _e:
    print("  slim index: failed: %s; checklist/validator stream-parse"
          % _e, flush=True)
