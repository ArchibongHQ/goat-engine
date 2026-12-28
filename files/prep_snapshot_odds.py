#!/usr/bin/env python3
"""PRELIMINARY first odds snapshot for 6 Dec 2026 (prep job, 22:00 night before).
Mirrors acquire.py Stage 1 (_stage1_odds + curl_get_json) for the event
endpoint only. Fetches Bookie Nigeria event odds for every kept
fixture EXCEPT early-window fixtures (00:00-06:00 WAT), which belong to
the separate early-pass job and are recorded as skipped_early_pass_window.
PRELIMINARY: final odds are re-fetched by the 02:00 run's odds pass 1.

bizCode rules (exactly as acquire.py curl_get_json):
- bizCode 10000 or absent/null = success; only such bodies are written
  to raw/odds/<match_no>.json.
- bizCode 19411 = evict the cached body, sleep 60s x retry number,
  retry up to 5 times; a 19411 body is NEVER cached as odds.
- any other non-10000 bizCode = evict and reject immediately, no retry.
- transport failures: up to 5 attempts with growing backoff.
Paced ~1s between fixtures. Exit code is 0 on a completed run even
when individual fixtures fail (failures are recorded, never faked).
Run: python3 prep_snapshot_odds.py  (cwd = run folder, GOAT_RUN_DIR exported)
The snapshot document is written through an exclusive temp inode in
the run folder and moved onto its target with os.replace, so a name
planted at the old fixed temp path is never written through.
"""
import json, os, stat, subprocess, sys, tempfile, time
from datetime import datetime, timezone
from urllib.parse import quote

WORK = os.environ.get("GOAT_RUN_DIR") or "/home/hatch/workspace/daily-runs/2026-12-06"
RAW = os.path.join(WORK, "raw")
ODDS_DIR = os.path.join(RAW, "odds")
DATE = "2026-12-06"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
TS = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
SB = "https://www.sportybet.com/api/ng/factsCenter/event?eventId={}&productId=3"
SB_BIZCODE_OK = 10000
SB_BIZCODE_RATE_LIMIT = 19411
ACQUIRE_19411_MAX_RETRIES = 5
ACQUIRE_19411_BASE_BACKOFF_S = 60
PACE_S = 3.0  # raised from 1.0 after run 1 (22:09-22:24 WAT): at 1s pace
# ~30% of fixtures hit bizCode 19411 (60s backoff each), effective
# ~2.9 fixtures/min -> ~3.4h for 599 fixtures. Valid cached bodies
# from run 1 are reused, so the restart resumes where run 1 stopped.

LOG_LINES = []
def log(msg):
    print(msg, flush=True)
    LOG_LINES.append(f"{TS()} {msg}")

_LAST_BIZCODE = {"value": None}

def load_raw_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None

def _evict_cached_body(out_path, url, why):
    try:
        os.remove(out_path)
    except OSError:
        pass
    log(f"  {url[:100]} -> cached body evicted ({why})")

def curl_get_json(url, out_path, max_attempts=5):
    """Mirror of acquire.py curl_get_json (bizCode-aware, 19411-aware)."""
    _LAST_BIZCODE["value"] = None
    if os.path.exists(out_path):
        cached = load_raw_json(out_path)
        if cached is not None:
            if isinstance(cached, dict) and "bizCode" in cached \
                    and cached.get("bizCode") is not None \
                    and cached.get("bizCode") != SB_BIZCODE_OK:
                _evict_cached_body(
                    out_path, url,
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
                ["curl", "-s", "-m", "30", "-A", UA,
                 "-o", out_path, "-w", "%{http_code}", url],
                capture_output=True, text=True, timeout=40)
        except Exception as e:
            log(f"  {url[:100]} -> curl exception: {e}")
            return None
        code = (r.stdout or "").strip()
        if r.returncode == 0 and code == "200":
            js = load_raw_json(out_path)
            if js is None:
                log(f"  {url[:100]} -> HTTP 200 but unparseable JSON")
            else:
                biz = js.get("bizCode") if isinstance(js, dict) else None
                if biz is None or biz == SB_BIZCODE_OK:
                    return js
                if biz == SB_BIZCODE_RATE_LIMIT:
                    rate_limit_retries += 1
                    _evict_cached_body(
                        out_path, url,
                        f"bizCode=19411 (rate-limit retry "
                        f"{rate_limit_retries}/{ACQUIRE_19411_MAX_RETRIES})")
                    if rate_limit_retries > ACQUIRE_19411_MAX_RETRIES:
                        _LAST_BIZCODE["value"] = SB_BIZCODE_RATE_LIMIT
                        log(f"  {url[:100]} -> bizCode=19411 retries "
                            f"exhausted ({ACQUIRE_19411_MAX_RETRIES}); "
                            f"no odds recorded for this event")
                        return None
                    time.sleep(ACQUIRE_19411_BASE_BACKOFF_S * rate_limit_retries)
                    attempt -= 1
                    continue
                _LAST_BIZCODE["value"] = biz
                _evict_cached_body(
                    out_path, url, f"bizCode={biz} rejected")
                log(f"  {url[:100]} -> bizCode={biz} rejected "
                    f"(not {SB_BIZCODE_OK}); no odds recorded")
                return None
        else:
            log(f"  {url[:100]} -> curl exit={r.returncode} http={code or '?'} (attempt {attempt})")
        if attempt < max_attempts:
            time.sleep(backoff)
            backoff *= 2
    return None

def _flatten_markets(mkts):
    """Shared flattener (market_flatten.py, F-353)."""
    from market_flatten import flatten_markets as _flat
    return _flat(mkts)

def main():
    os.makedirs(ODDS_DIR, exist_ok=True)
    fixtures = json.load(open(os.path.join(WORK, "fixtures.json"), encoding="utf-8"))
    log(f"PRELIMINARY snapshot: {len(fixtures)} fixtures in fixtures.json")
    rows = []
    failures = []
    totals = {"attempted": 0, "with_odds": 0, "zero_markets": 0, "failed": 0,
              "bizCode_19411_exhausted": 0, "skipped_early_pass_window": 0}
    for i, ev in enumerate(fixtures):
        eid = ev["eventId"]
        if ev.get("early_pass_window"):
            totals["skipped_early_pass_window"] += 1
            rows.append({"eventId": eid, "ko": ev.get("ko"), "league": ev.get("league"),
                         "home": ev.get("home"), "away": ev.get("away"),
                         "skipped": "early_pass_window"})
            continue
        mno = eid.split(":")[-1]
        url = SB.format(quote(eid, safe=""))
        raw_path = os.path.join(ODDS_DIR, f"{mno}.json")
        totals["attempted"] += 1
        js = curl_get_json(url, raw_path)
        if js and isinstance(js, dict) and js.get("data") \
                and js.get("bizCode") in (None, SB_BIZCODE_OK):
            data = js["data"]
            mkts = data.get("markets") or []
            flat = _flatten_markets(mkts)
            mc = len(flat)
            if mc == 0:
                totals["zero_markets"] += 1
            else:
                totals["with_odds"] += 1
            rows.append({"eventId": eid, "ko": ev.get("ko"), "league": ev.get("league"),
                         "home": ev.get("home"), "away": ev.get("away"),
                         "market_count": mc})
        else:
            err = "no usable response"
            if _LAST_BIZCODE.get("value") is not None and not js:
                err = (f"bizCode={_LAST_BIZCODE['value']} rejected/exhausted; "
                       f"no odds recorded")
                if _LAST_BIZCODE["value"] == SB_BIZCODE_RATE_LIMIT:
                    totals["bizCode_19411_exhausted"] += 1
            elif js and isinstance(js, dict) and "bizCode" in js \
                    and js.get("bizCode") != SB_BIZCODE_OK:
                err = (f"bizCode={js.get('bizCode')} rejected; "
                       f"no odds recorded")
            totals["failed"] += 1
            failures.append({"eventId": eid, "error": err})
            rows.append({"eventId": eid, "ko": ev.get("ko"), "league": ev.get("league"),
                         "home": ev.get("home"), "away": ev.get("away"),
                         "error": err})
        if (i + 1) % 50 == 0:
            log(f"  snapshot {i + 1}/{len(fixtures)} "
                f"(with_odds={totals['with_odds']} failed={totals['failed']} "
                f"skipped_early={totals['skipped_early_pass_window']})")
        time.sleep(PACE_S)
    out = {"preliminary": True,
           "date": DATE,
           "generated_at_utc": TS(),
           "note": "PRELIMINARY first odds snapshot (prep job). Final odds are "
                   "re-fetched by the 02:00 run's odds pass 1.",
           "fixtures_in_fixtures_json": len(fixtures),
           "totals": totals,
           "failures": failures,
           "rows": rows}
    target = os.path.join(WORK, f"snapshot_odds_{DATE}.json")
    folder = os.path.dirname(os.path.abspath(target))
    try:
        st = os.lstat(target)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=folder,
                                   prefix=".prep-snapshot-odds-",
                                   suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, target)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise
    with open(os.path.join(WORK, "prep_snapshot_odds.log"), "w", encoding="utf-8") as f:
        f.write("\n".join(LOG_LINES) + "\n")
    log(f"DONE snapshot: {totals}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
