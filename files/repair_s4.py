#!/usr/bin/env python3
"""Repair F-206: re-fetch S4 market data for fixtures whose cached raw S4
response is a bizCode 19411 rate-limit body (cached as "success" by
curl_get_json, which never checks bizCode).

Only touches fixtures whose events.json odds have market_count == 0 AND whose
raw/odds/{mno}.json lacks a usable `data` block. A cache file is overwritten
ONLY on a verified-good response (HTTP 200 + bizCode 10000 + data dict with a
`markets` list, which may legitimately be empty). 19411 retries use escalating
120s backoff (mirroring the F-198 booker); pace 2.0s between fixtures.

Re-runnable: already-repaired files are skipped on a later run.
Usage (run folder cwd, GOAT_RUN_DIR exported):
    python3 repair_s4.py
Logs: repair_s4.log ; summary: repair_s4_summary.json
"""
import json
import os
import subprocess
import sys
import time
from urllib.parse import quote

RUN = os.environ.get("GOAT_RUN_DIR", os.getcwd())
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
SB = "https://www.sportybet.com/api/ng/factsCenter/event?eventId={}&productId=3"
# F-robustness (job 3a): the repair budget comes from the single documented
# budget (goat_retry_budget.py) with inline fallback values, so a missing
# copy degrades to the same numbers instead of breaking the repair.
try:
    from goat_retry_budget import PROFILES as _RETRY_PROFILES
    _REPAIR_PROFILE = _RETRY_PROFILES["repair"]
    PACE = _REPAIR_PROFILE["pace_s"]
    MAX_ATTEMPTS = _REPAIR_PROFILE["max_attempts"]
    BACKOFF_19411 = list(_REPAIR_PROFILE["backoff_s"])
except ImportError:  # same numbers as goat_retry_budget.py
    PACE = 2.0
    MAX_ATTEMPTS = 5
    BACKOFF_19411 = [120, 240, 360, 480]  # after attempts 1..4
LOG = os.path.join(RUN, "repair_s4.log")
SUMMARY = os.path.join(RUN, "repair_s4_summary.json")


def log(msg):
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def good_response(js):
    """A usable S4 response: bizCode 10000 + data dict with a markets list."""
    if not isinstance(js, dict):
        return False
    if js.get("bizCode") != 10000:
        return False
    data = js.get("data")
    if not isinstance(data, dict):
        return False
    return isinstance(data.get("markets"), list)


def fetch_one(event_id, raw_path):
    """Fetch S4 for one fixture. Returns (status, detail) where status is
    'ok' | 'failed' and detail describes the outcome. Writes raw_path only
    on a verified-good response (atomic tmp + replace)."""
    url = SB.format(quote(event_id, safe=""))
    tmp_path = raw_path + ".repair_tmp"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            r = subprocess.run(
                ["curl", "-s", "-m", "30", "-A", UA,
                 "-o", tmp_path, "-w", "%{http_code}", url],
                capture_output=True, text=True, timeout=40)
        except Exception as e:
            log(f"  {event_id}: curl exception {e} (attempt {attempt})")
            time.sleep(5)
            continue
        code = (r.stdout or "").strip()
        js = load_json(tmp_path) if r.returncode == 0 and code == "200" else None
        if js is not None and good_response(js):
            os.replace(tmp_path, raw_path)
            return "ok", f"markets={len(js['data']['markets'])}"
        # Failure: classify for backoff. Never write the tmp file into the cache.
        biz = js.get("bizCode") if isinstance(js, dict) else None
        if biz == 19411:
            if attempt < MAX_ATTEMPTS:
                wait = BACKOFF_19411[attempt - 1]
                log(f"  {event_id}: bizCode 19411 (attempt {attempt}) — backoff {wait}s")
                time.sleep(wait)
                continue
            return "failed", "bizCode 19411 after 5 attempts"
        detail = f"bizCode={biz}" if biz is not None else (
            f"curl exit={r.returncode} http={code or '?'}")
        if attempt < MAX_ATTEMPTS:
            time.sleep(5)
            continue
        return "failed", detail
    return "failed", "attempts exhausted"


# ---------------------------------------------------------------- F-robustness (job 3b)
# On 5 Dec enrich_v2.py ran when only 95/720 fixtures had odds and was
# NEVER re-run after the 13:23 repair, so ~500 fixtures carry
# "Not acquired" for corner/shots/cards rates although the gismo calls
# would succeed. The repair therefore ends with a hook, not a hope:
#   1. rebuild_events_odds: put the repaired odds back into events.json
#      (enrich_v2.py reads events.json — re-running enrich against the
#      stale file would re-derive the same thin packets).
#   2. rerun_enrichment: run the run folder's enrich_v2.py, the same
#      way acquire.py Stage 4 does ([sys.executable, enrich_v2.py]).
#      enrich_v2.py is re-runnable (its gismo caches are skipped, not
#      re-fetched) and its FIX2 target rule covers every fixture, so a
#      re-run after a repair fills the packets the first run missed.
# Both steps are recorded in repair_s4_summary.json ("events_odds_rebuilt"
# / "enrich_rerun") so the coordinator can verify the hook ran without
# re-reading the log. A hook failure never fails the repair itself —
# the repair summary stays the source of truth for what was fixed, and
# the hook result says whether the packets caught up.
ENRICH_SCRIPT = "enrich_v2.py"
ENRICH_TIMEOUT_S = 3600


def _flatten_markets(mkts):
    """Flatten one event's markets the way acquire.py Stage 1 does.

    Keeps desc -> odds plus the per-outcome `probability` and each
    market's `lastOddsChangeTime` (Agent B's enrich reads exactly those).
    """
    flat = []
    for m in mkts or []:
        if not isinstance(m, dict):
            continue
        outs, out_probs = {}, {}
        for o in m.get("outcomes") or []:
            desc = o.get("desc", "")
            try:
                outs[desc] = float(o.get("odds"))
            except (TypeError, ValueError):
                outs[desc] = None
            try:
                _pb = float(o.get("probability"))
            except (TypeError, ValueError):
                _pb = None
            if _pb is not None:
                out_probs[desc] = _pb
        flat.append({"id": m.get("id"), "name": m.get("name"),
                     "desc": m.get("desc"), "group": m.get("group"),
                     "status": m.get("status"), "outcomes": outs,
                     "outcomes_probability": out_probs,
                     "lastOddsChangeTime": m.get("lastOddsChangeTime")})
    return flat


def _latest_odds_change(flat):
    latest = None
    for m in flat:
        try:
            v = float(m.get("lastOddsChangeTime"))
        except (TypeError, ValueError):
            continue
        if latest is None or v > latest:
            latest = v
    return latest


def rebuild_events_odds(run_dir, repaired_ids):
    """Put repaired odds back into events.json (atomic). Returns a report.

    For each repaired eventId, re-reads raw/odds/{mno}.json (the file
    fetch_one just verified good) and replaces that event's odds block.
    Only repaired eventIds are touched; every other event is preserved
    byte-for-byte in structure. A missing/unparseable events.json or a
    cache file that went bad again is reported, never fatal.
    """
    from datetime import datetime, timezone
    events_path = os.path.join(run_dir, "events.json")
    events = load_json(events_path)
    if not isinstance(events, list):
        return {"updated": [], "skipped": list(repaired_ids),
                "error": f"events.json unreadable or not a list: {events_path}"}
    by_id = {e.get("eventId"): e for e in events if isinstance(e, dict)}
    updated, skipped = [], []
    for eid in repaired_ids:
        ev = by_id.get(eid)
        mno = eid.split(":")[-1] if ":" in eid else eid
        js = load_json(os.path.join(run_dir, "raw", "odds", f"{mno}.json"))
        if ev is None or not good_response(js):
            skipped.append(eid)
            continue
        flat = _flatten_markets((js.get("data") or {}).get("markets") or [])
        ev["odds"] = {
            "retrieved_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds").replace("+00:00", "Z"),
            "source": "sportybet:event",
            "market_count": len(flat), "markets": flat,
            "market_names": [m["name"] for m in flat],
            "lastOddsChangeTime": _latest_odds_change(flat),
        }
        sc = ev.setdefault("statscoverage", {})
        sc["odds_present"] = bool(len(flat))
        updated.append(eid)
    if updated:
        tmp_path = events_path + ".repair_tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(events, f, ensure_ascii=False, indent=1)
        os.replace(tmp_path, events_path)
    return {"updated": updated, "skipped": skipped, "error": None}


def rerun_enrichment(run_dir, timeout=ENRICH_TIMEOUT_S):
    """Re-run enrich_v2.py in the run folder. Returns a result dict.

    Same invocation acquire.py Stage 4 uses. The run folder's own
    enrich_v2.py copy carries that folder's WORK, so the re-run reads
    the just-rebuilt events.json. A timeout or non-zero exit is reported
    (with the output tail), never raised — the caller records it.
    """
    import subprocess
    script = os.path.join(run_dir, ENRICH_SCRIPT)
    if not os.path.exists(script):
        return {"ran": False, "returncode": None, "timed_out": False,
                "reason": f"{ENRICH_SCRIPT} not found in {run_dir}"}
    try:
        r = subprocess.run(
            [sys.executable, script],
            cwd=run_dir, capture_output=True, text=True, timeout=timeout)
        tail = lambda s: (s or "")[-1000:]
        return {"ran": True, "returncode": r.returncode,
                "timed_out": False,
                "stdout_tail": tail(r.stdout), "stderr_tail": tail(r.stderr)}
    except subprocess.TimeoutExpired as e:
        tail = lambda s: (s or "")[-1000:]
        out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        err = e.stderr.decode() if isinstance(e.stderr, bytes) else (e.stderr or "")
        return {"ran": True, "returncode": None, "timed_out": True,
                "stdout_tail": tail(out), "stderr_tail": tail(err)}


def main():
    # Memory-lean target derivation (restart 5 Dec ~08:52 WAT): the first
    # repair run died OOM holding events.json (890 MB) after a second full
    # load of that file spiked memory. Rebuilding the target list from
    # events.json would load it again; instead scan the raw cache directly
    # -- a bad cache file IS a poisoned fixture (events.json was built from
    # these same files, so market_count == 0 iff the cache file is not a
    # good response). One small file at a time, no whole-file load.
    # eventId is sr:match:{mno} from the filename. Re-runnable: already
    # repaired (good) files are skipped.
    targets = []
    odds_dir = os.path.join(RUN, "raw", "odds")
    for fname in sorted(os.listdir(odds_dir)):
        if not fname.endswith(".json"):
            continue
        mno = fname[:-5]
        raw_path = os.path.join(odds_dir, fname)
        if good_response(load_json(raw_path)):
            continue  # already repaired
        targets.append((f"sr:match:{mno}", raw_path))
    log(f"repair start (cache-scan targets): {len(targets)} poisoned "
        f"fixtures to re-fetch")
    repaired, still_failed, genuine_empty = [], [], []
    for i, (eid, raw_path) in enumerate(targets, 1):
        status, detail = fetch_one(eid, raw_path)
        if status == "ok":
            repaired.append(eid)
            if detail == "markets=0":
                genuine_empty.append(eid)
        else:
            still_failed.append({"eventId": eid, "detail": detail})
            log(f"  {eid}: FAILED — {detail}")
        if i % 25 == 0:
            log(f"progress {i}/{len(targets)}: repaired={len(repaired)} "
                f"failed={len(still_failed)}")
        time.sleep(PACE)
    summary = {
        "targets": len(targets),
        "repaired": len(repaired),
        "repaired_event_ids": repaired,
        "genuine_empty_markets": genuine_empty,
        "still_failed": still_failed,
    }
    # F-robustness (job 3b): the re-run hook. After ANY odds repair the
    # enrichment must re-run so the fixed odds feed the packets (on 5 Dec
    # it never did). Rebuild events.json odds first — enrich reads that
    # file — then run enrich_v2.py. Recorded in the summary either way.
    if repaired:
        rebuild = rebuild_events_odds(RUN, repaired)
        log(f"enrich hook: events.json odds rebuilt for "
            f"{len(rebuild['updated'])}/{len(repaired)} repaired fixtures"
            + (f" (skipped: {rebuild['skipped']})" if rebuild["skipped"] else "")
            + (f" (ERROR: {rebuild['error']})" if rebuild["error"] else ""))
        enrich = rerun_enrichment(RUN)
        if enrich["ran"] and not enrich["timed_out"] \
                and enrich["returncode"] == 0:
            log("enrich hook: enrich_v2.py re-ran cleanly "
                f"(returncode 0); packets now reflect the repaired odds")
        else:
            log(f"enrich hook: enrich_v2.py re-run did NOT complete cleanly: "
                f"{ {k: v for k, v in enrich.items() if k not in ('stdout_tail', 'stderr_tail')} } "
                f"— re-run enrich_v2.py by hand; the repair itself stands")
        summary["events_odds_rebuilt"] = rebuild
        summary["enrich_rerun"] = enrich
    else:
        summary["events_odds_rebuilt"] = {"updated": [], "skipped": [],
                                          "error": None}
        summary["enrich_rerun"] = {"ran": False, "returncode": None,
                                   "timed_out": False,
                                   "reason": "no fixtures repaired"}
    with open(SUMMARY, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    log(f"repair done: repaired={len(repaired)} "
        f"(genuine empty markets={len(genuine_empty)}) "
        f"still_failed={len(still_failed)}")
    if still_failed:
        log("still-failed eventIds: " + ", ".join(s["eventId"] for s in still_failed))
    return 0 if not still_failed else 1


if __name__ == "__main__":
    sys.exit(main())
