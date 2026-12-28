#!/usr/bin/env python3
"""19411-aware S4 repair for the 6 Dec 2026 early pass (F-198 port).

Re-fetches the Bookie NG event endpoint for early fixtures whose
first S4 probe returned bizCode 19411 ("Rate Limit Exceeded") and were
stored as 0 markets. A 19411 body is NEVER odds: it is evicted, never
cached. Retry with escalating backoff (10s/20s/40s) and 6s pacing
between events; events still 19411 after 3 attempts are left for a
later repair round and their raw bodies are evicted.
Phantom 11111111 eventIds are skipped (dropped at staging regardless).
Writes updated early_events.json atomically through an exclusive temp
inode in the run folder, moved onto the target with os.replace, so a
name planted at the old fixed temp path is never written through, plus
refetch_s4.log.
Run: python3 refetch_s4.py
"""
import json, os, stat, subprocess, sys, tempfile, time
from datetime import datetime, timezone
from urllib.parse import quote

WORK = "/home/hatch/workspace/daily-runs/2026-12-06"
RAW = os.path.join(WORK, "raw")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
TS = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
SB = "https://www.sportybet.com/api/ng/factsCenter/event?eventId={}&productId=3"
PHANTOM_PREFIX = "sr:match:11111111"

LOG = []
def log(msg):
    print(msg, flush=True)
    LOG.append(f"{TS()} {msg}")

def fetch_s4(eid, max_attempts=3):
    """Returns (bizCode, parsed_json_or_None). 19411 retried with backoff."""
    url = SB.format(quote(eid, safe=""))
    backoff = 10.0
    for attempt in range(1, max_attempts + 1):
        r = subprocess.run(["curl", "-s", "-m", "30", "-A", UA, url],
                           capture_output=True, text=True)
        if r.returncode != 0 or not r.stdout:
            log(f"  {eid} attempt {attempt}: curl exit={r.returncode}")
        else:
            try:
                js = json.loads(r.stdout)
            except ValueError:
                log(f"  {eid} attempt {attempt}: unparseable JSON")
                js = None
            if js is not None:
                bc = js.get("bizCode")
                if bc == 10000:
                    return bc, js
                if bc == 19411:
                    log(f"  {eid} attempt {attempt}: bizCode 19411 rate limit")
                    if attempt < max_attempts:
                        time.sleep(backoff)
                        backoff *= 2
                    continue
                log(f"  {eid} attempt {attempt}: bizCode {bc} (rejected)")
                return bc, None
        if attempt < max_attempts:
            time.sleep(backoff)
            backoff *= 2
    return 19411, None

def flatten(data):
    flat = []
    for m in data.get("markets") or []:
        outs = {}
        for o in m.get("outcomes") or []:
            try:
                outs[o.get("desc", "")] = float(o.get("odds"))
            except (TypeError, ValueError):
                outs[o.get("desc", "")] = None
        flat.append({"id": m.get("id"), "name": m.get("name"), "desc": m.get("desc"),
                     "group": m.get("group"), "status": m.get("status"), "outcomes": outs})
    return flat

def write_early_events(path, events):
    """Write events as JSON to path atomically through an exclusive inode.

    Inputs: target path and JSON-serialisable events. Output: none.
    Failure: any write or replace error propagates, the old target is
    kept, and only this call's own temp file is removed.
    """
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
            dir=folder, prefix=".refetch-s4-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(events, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise

def main():
    events = json.load(open(os.path.join(WORK, "early_events.json")))
    targets = [e for e in events
               if (e.get("odds") or {}).get("market_count", 0) == 0
               and not str(e.get("eventId", "")).startswith(PHANTOM_PREFIX)]
    log(f"repair targets (real, 0 markets): {len(targets)}")
    repaired, still_limited, other = [], [], []
    for i, e in enumerate(targets, 1):
        eid = e["eventId"]
        mno = eid.split(":")[-1]
        raw_path = os.path.join(RAW, f"early_odds_{mno}.json")
        bc, js = fetch_s4(eid)
        if bc == 10000 and js is not None:
            data = js.get("data") or {}
            mkts = flatten(data)
            with open(raw_path, "w", encoding="utf-8") as f:
                json.dump(js, f, ensure_ascii=False)
            e["odds"] = {"retrieved_at": TS(), "source": "bookie:event",
                         "market_count": len(mkts), "markets": mkts}
            repaired.append((eid, len(mkts)))
            log(f"  [{i}/{len(targets)}] REPAIRED {eid} {e['home']} v {e['away']}: {len(mkts)} markets")
        elif bc == 19411:
            still_limited.append(eid)
            try:
                os.remove(raw_path)
            except OSError:
                pass
            log(f"  [{i}/{len(targets)}] STILL 19411 {eid} {e['home']} v {e['away']} (raw evicted)")
        else:
            other.append((eid, bc))
            log(f"  [{i}/{len(targets)}] OTHER bizCode {bc} {eid} {e['home']} v {e['away']}")
        if i < len(targets):
            time.sleep(6)
    write_early_events(os.path.join(WORK, "early_events.json"), events)
    log(f"DONE repaired={len(repaired)} still_19411={len(still_limited)} other={len(other)}")
    with open(os.path.join(WORK, "refetch_s4.log"), "w", encoding="utf-8") as f:
        f.write("\n".join(LOG) + "\n")
    return 0

if __name__ == "__main__":
    sys.exit(main())
