#!/usr/bin/env python3
"""Early-pass acquisition for 3 Dec 2026 (00:00-06:00 WAT kickoffs).
Sweep Bookie Nigeria S2 listing, filter to the early window, SRL guard,
S4 odds per kept event, sportList validation. curl transport, retries <=5
with growing backoff. Writes early_events.json, early_coverage.json,
early_acquire.log into /home/hatch/workspace/daily-runs/2026-12-06/."""
import json, os, subprocess, sys, time
from datetime import datetime, timezone, timedelta

WORK = "/home/hatch/workspace/daily-runs/2026-12-06"
RAW = os.path.join(WORK, "raw")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
TS = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
WAT = timezone(timedelta(hours=1))

LOG_LINES = []
def log(msg):
    print(msg, flush=True)
    LOG_LINES.append(f"{TS()} {msg}")

def curl_get(url, out_path, max_attempts=5):
    """curl GET with retries, growing backoff. Returns (ok, http_code)."""
    backoff = 1.0
    for attempt in range(1, max_attempts + 1):
        r = subprocess.run(
            ["curl", "-s", "-m", "30", "-A", UA, "-o", out_path, "-w", "%{http_code}", url],
            capture_output=True, text=True)
        code = (r.stdout or "").strip()
        if r.returncode == 0 and code == "200":
            try:
                with open(out_path, encoding="utf-8") as f:
                    json.load(f)
                return True, code
            except (OSError, ValueError):
                log(f"  curl {url[:100]} attempt {attempt}: HTTP 200 but unparseable JSON")
        else:
            log(f"  curl {url[:100]} attempt {attempt}: exit={r.returncode} http={code or '?'}")
        if attempt < max_attempts:
            time.sleep(backoff)
            backoff *= 2
    return False, code if 'code' in dir() else "?"

# ---- STEP 1: sweep ----
BASE = ("https://www.sportybet.com/api/ng/factsCenter/pcUpcomingEvents"
        "?sportId=sr%3Asport%3A1&marketId=1%2C18%2C10%2C29%2C11%2C26%2C36%2C14%2C60100"
        "&pageSize=100&pageNum={N}&todayGames=false&timeline=24")
total_num = None
pages_fetched = 0
all_events = []  # (tournament_name, event dict)
for n in range(1, 13):
    path = os.path.join(RAW, f"early_sweep_p{n}.json")
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                page = json.load(f)
            log(f"page {n}: reused existing raw file")
        except ValueError:
            ok, _ = curl_get(BASE.format(N=n), path)
            if not ok:
                log(f"page {n}: FAILED after retries — aborting sweep")
                sys.exit(1)
            page = json.load(open(path, encoding="utf-8"))
    else:
        ok, _ = curl_get(BASE.format(N=n), path)
        if not ok:
            log(f"page {n}: FAILED after retries — aborting sweep")
            sys.exit(1)
        page = json.load(open(path, encoding="utf-8"))
    pages_fetched += 1
    data = page.get("data") or {}
    if n == 1:
        total_num = data.get("totalNum")
    tourns = data.get("tournaments") or []
    n_ev = 0
    for t in tourns:
        for ev in t.get("events") or []:
            all_events.append((t.get("name", ""), ev))
            n_ev += 1
    log(f"page {n}: {len(tourns)} tournaments, {n_ev} events (totalNum={total_num})")
    if n_ev == 0:
        break

# ---- STEP 2: dedupe + window filter + SRL guard ----
WIN_START = int(datetime(2026, 12, 5, 23, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
WIN_END = int(datetime(2026, 12, 6, 4, 59, 59, tzinfo=timezone.utc).timestamp() * 1000)
seen = set()
dropped = {"kickoff_outside_window": 0, "missing_identity": 0, "srl_simulated": 0, "duplicate_eventId": 0}
kept = []
def is_srl(league, home, away):
    return ("srl" in (league or "").lower()
            or (home or "").strip().lower().endswith(" srl")
            or (away or "").strip().lower().endswith(" srl"))
for league, ev in all_events:
    eid = ev.get("eventId")
    if not eid:
        dropped["missing_identity"] += 1
        continue
    if eid in seen:
        dropped["duplicate_eventId"] += 1
        continue
    seen.add(eid)
    ko_ms = ev.get("estimateStartTime")
    home, away = ev.get("homeTeamName"), ev.get("awayTeamName")
    if not home or not away or not isinstance(ko_ms, int):
        dropped["missing_identity"] += 1
        continue
    if is_srl(league, home, away):
        dropped["srl_simulated"] += 1
        continue
    if not (WIN_START <= ko_ms <= WIN_END):
        dropped["kickoff_outside_window"] += 1
        continue
    ko_wat = datetime.fromtimestamp(ko_ms / 1000, tz=WAT).strftime("%Y-%m-%d %H:%M:%S+01:00")
    kept.append({"eventId": eid, "home": home, "away": away, "league": league,
                 "kickoff_wat": ko_wat,
                 "marketCount_listing": ev.get("totalMarketSize")})
log(f"sweep events total: {len(all_events)}; kept in window: {len(kept)}; dropped: {dropped}")
# hard SRL check
surv = [k for k in kept if is_srl(k["league"], k["home"], k["away"])]
if surv:
    log(f"GUARD FAILURE: SRL fixture survived: {surv}")
    sys.exit(2)

# ---- STEP 3: S4 odds ----
SB = "https://www.sportybet.com/api/ng/factsCenter/event?eventId={}&productId=3"
from urllib.parse import quote
failures = []
events = []
for i, k in enumerate(kept, 1):
    mno = k["eventId"].split(":")[-1]
    raw_path = os.path.join(RAW, f"early_odds_{mno}.json")
    ok, _ = curl_get(SB.format(quote(k["eventId"], safe="")), raw_path)
    if not ok:
        failures.append({"eventId": k["eventId"], "home": k["home"], "away": k["away"],
                         "reason": "S4 fetch failed after 5 attempts"})
        log(f"  S4 FAIL {k['eventId']} {k['home']} v {k['away']}")
        continue
    js = json.load(open(raw_path, encoding="utf-8"))
    data = js.get("data") or {}
    mkts = data.get("markets") or []
    try:
        from market_flatten import flatten_markets
        flat = flatten_markets(mkts)
    except ImportError:
        flat = []
    rec = dict(k)
    rec["odds"] = {"retrieved_at": TS(), "source": "bookie:event",
                   "market_count": len(flat), "markets": flat}
    events.append(rec)
    if i % 10 == 0 or i == len(kept):
        log(f"  odds {i}/{len(kept)}")

def atomic_write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)

atomic_write(os.path.join(WORK, "early_events.json"), events)
log(f"early_events.json: {len(events)} events; S4 failures: {len(failures)}")
# Stamp fixtures.json (prep sweep may predate this pass, 17 Dec 2026):
# without it early_pass_done stays False and main preflight fails.
# Loud on failure: preflight is the backstop, silence is not an option.
try:
    from merge_early_pass import stamp_fixtures_early_flags
    _stamped = stamp_fixtures_early_flags(WORK)
    log(f"early flags stamped on fixtures.json: {_stamped} done")
except Exception as _e:
    log(f"WARNING: early flag stamp failed: {_e} -- main preflight "
        "check (c) will refuse until fixtures are re-swept")
# D-16: per-run sidecar snapshot of this run's early-pass capture
# (gzipped + hash, in <run folder>/sidecar/). Archiving must never
# break the run: failures are logged, not raised.
try:
    from sidecar_archive import archive_sidecar
    _sc = archive_sidecar(os.path.join(WORK, "early_events.json"), WORK)
    log("sidecar: early_events.json snapshot %s" % (
        _sc["snapshot"] if _sc.get("ok") else "FAILED: %s" % _sc.get("error")))
except Exception as _e:
    log("sidecar: early_events.json snapshot failed: %s" % _e)

# ---- STEP 4: sportList validation ----
sl_path = os.path.join(RAW, "early_sportlist.json")
ok, _ = curl_get("https://www.sportybet.com/api/ng/factsCenter/sportList?productId=3", sl_path)
sportlist = {}
if ok:
    sl = json.load(open(sl_path, encoding="utf-8"))
    d = sl.get("data") or {}
    # record top-level totals as returned
    sportlist = {"status": "ok", "raw_keys": list(d.keys()) if isinstance(d, dict) else str(type(d))}
    if isinstance(d, dict):
        for key in ("totalNum", "totalEventNum", "tournamentNum", "eventNum"):
            if key in d:
                sportlist[key] = d[key]
        # count tournaments/events if nested lists present
        sports = d.get("sports") or d.get("list") or []
        if isinstance(sports, list):
            n_t = n_e = 0
            for s in sports:
                for c in s.get("categories") or []:
                    for t in c.get("tournaments") or []:
                        n_t += 1
                        n_e += t.get("totalEventNum", 0) or len(t.get("events") or [])
            sportlist["tournaments_counted"] = n_t
            sportlist["events_counted"] = n_e
    log(f"sportList OK: {sportlist}")
else:
    sportlist = {"status": "FAILED after retries"}
    log("sportList FAILED after retries")

cov = {
    "date": "2026-12-06",
    "run": "early_pass",
    "generated_at_utc": TS(),
    "sweep": {"totalNum": total_num, "pages_fetched": pages_fetched,
              "events_seen": len(all_events)},
    "events_in_window": len(kept),
    "dropped": dropped,
    "s4_failures": failures,
    "early_events_count": len(events),
    "sportlist": sportlist,
}
atomic_write(os.path.join(WORK, "early_coverage.json"), cov)
with open(os.path.join(WORK, "early_acquire.log"), "w", encoding="utf-8") as f:
    f.write("\n".join(LOG_LINES) + "\n")
log("DONE")
