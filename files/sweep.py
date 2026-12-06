#!/usr/bin/env python3
"""Main-pass sweep for 6 Dec 2026 (full day, WAT) — PREP sweep.
Fresh SportyBet Nigeria S2 24h listing (todayGames=false&timeline=24),
paginated to an empty page. Keeps fixtures kicking off 6 Dec WAT
(2026-12-05 23:00 UTC .. 2026-12-06 22:59:59 UTC). Early-window fixtures
(00:00-06:00 WAT) are flagged by kickoff time only (early_pass_window)
-- the separate 22:00 early-pass job owns them; this sweep never reads
early_events.json and never re-adds anything. SRL guard: a fixture is
SRL if its league contains "SRL" or either team name ends in "Srl" --
dropped at the in-scope stage, counted under dropped["srl_simulated"];
hard-stop if one survives.
Writes fixtures.json + sweep summary into the run log.
Run: python3 sweep.py
"""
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

BASE = ("https://www.sportybet.com/api/ng/factsCenter/pcUpcomingEvents"
        "?sportId=sr%3Asport%3A1&marketId=1%2C18%2C10%2C29%2C11%2C26%2C36%2C14%2C60100"
        "&pageSize=100&pageNum={N}&todayGames=false&timeline=24")
total_num = None
pages_fetched = 0
all_events = []
for n in range(1, 13):
    path = os.path.join(RAW, f"sweep_p{n}.json")
    ok, _ = curl_get(BASE.format(N=n), path)
    if not ok:
        log(f"page {n}: FAILED after retries -- aborting sweep")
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

# Early-window flagging is by kickoff time only (the early-pass job runs
# concurrently tonight; early_events.json is never read here). A kept
# fixture kicking off 00:00-06:00 WAT is flagged early_pass_window=True
# and early_pass_done=False; the 02:00 run's own sweep handles re-adding.
EARLY_WIN_START = int(datetime(2026, 12, 5, 23, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
EARLY_WIN_END = int(datetime(2026, 12, 6, 5, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)

WIN_START = int(datetime(2026, 12, 5, 23, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
WIN_END = int(datetime(2026, 12, 6, 22, 59, 59, tzinfo=timezone.utc).timestamp() * 1000)
seen = set()
dropped = {"kickoff_outside_window": 0, "missing_identity": 0, "srl_simulated": 0,
           "duplicate_eventId": 0, "bad_event_id": 0}
kept = []
def is_srl(league, home, away):
    return ("srl" in (league or "").lower()
            or (home or "").strip().lower().endswith(" srl")
            or (away or "").strip().lower().endswith(" srl"))
import re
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
    if not re.match(r"^sr:match:\d+$", eid):
        dropped["bad_event_id"] += 1
        continue
    if is_srl(league, home, away):
        dropped["srl_simulated"] += 1
        continue
    if not (WIN_START <= ko_ms <= WIN_END):
        dropped["kickoff_outside_window"] += 1
        continue
    ko_wat = datetime.fromtimestamp(ko_ms / 1000, tz=WAT).strftime("%Y-%m-%d %H:%M:%S+01:00")
    early_window = EARLY_WIN_START <= ko_ms <= EARLY_WIN_END
    kept.append({"ko": ko_wat, "league": league, "home": home, "away": away,
                 "eventId": eid, "markets": ev.get("totalMarketSize"),
                 "early_pass_window": early_window, "early_pass_done": False})
log(f"sweep events total: {len(all_events)}; kept 6 Dec WAT: {len(kept)}; dropped: {dropped}")
log(f"early-window fixtures among kept (00:00-06:00 WAT): {sum(1 for k in kept if k['early_pass_window'])}")

# No re-add here: early-window fixtures stay in the kept list from the
# live sweep, flagged early_pass_window; the 02:00 run's own sweep
# handles any re-adding of early-pass fixtures.
n_early_readded = 0

surv = [k for k in kept if is_srl(k["league"], k["home"], k["away"])]
if surv:
    log(f"GUARD FAILURE: SRL fixture survived: {surv}")
    sys.exit(2)
log("SRL verification: 0 SRL eventIds in kept fixtures")

def atomic_write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)

atomic_write(os.path.join(WORK, "fixtures.json"), kept)
cov = {"date": "2026-12-06", "run": "prep_sweep", "generated_at_utc": TS(),
       "sweep": {"totalNum": total_num, "pages_fetched": pages_fetched,
                 "events_seen": len(all_events)},
       "events_in_window": len(kept),
       "early_pass_window_count": sum(1 for k in kept if k["early_pass_window"]),
       "early_pass_done_count": sum(1 for k in kept if k["early_pass_done"]),
       "early_readded": n_early_readded,
       "dropped": dropped, "srl_in_fixtures_json": 0}
atomic_write(os.path.join(WORK, "sweep_summary.json"), cov)
with open(os.path.join(WORK, "sweep.log"), "w", encoding="utf-8") as f:
    f.write("\n".join(LOG_LINES) + "\n")
log("DONE")
