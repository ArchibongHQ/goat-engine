#!/usr/bin/env python3
"""MSport odds comparison for the G.O.A.T. early pass (GET-only route,
landed 7 Dec 2026 as Item G of the 5 Dec overnight close-out).

WORKING ROUTE (verified live 5 Dec 2026 ~20:20 WAT):
  GET https://www.msport.com/api/ng/facts-center/query/frontend/match/detail?eventId={sr:match:...}
  headers: operId: 2, browser User-Agent.
  -> HTTP 200, bizCode 10000, full market list (491 markets on the live
     probe, 1X2 Home 3.24 / Draw 3.95 / Away 2.13 for Brentford v Man City).

DEAD ROUTE (reproduced in the same probe — do NOT re-add):
  POST same URL with JSON body {"eventId": ...} -> HTTP 403,
  {"bizCode": 19003, "message": "Forbidden"}. There is no POST fallback
  in this module. Bare curl (no browser UA) is also Cloudflare-gated.

Rules honoured:
  * MSport is COMPARISON / ENRICHMENT ONLY — never a fixture source,
    never adds fixtures, never changes a pick on its own. A fixture
    with no price gets {"msport_1x2": None, "error": ...} — never
    treated as evidence.
  * Pacing: >= 0.5 s between requests (<= 2 req/s). Retries: up to 3
    attempts with growing backoff (1 s, 2 s, 4 s) on 429 / 5xx / empty /
    non-JSON responses — the pipeline's 19411-style backoff.
  * Transport: curl (the pipeline rule — urllib truncates/drops
    responses on this egress path). Stdlib only otherwise.
  * Writes only inside out_dir (raw cache + comparison JSON).
  * Best-effort: fetch_all never raises for a per-fixture failure.

Output: early_msport_comparison.json, same record shape as the 1 Dec file
({bizCode, markets_count, msport_1x2, selected_market_price,
selected_market_matched, retrieved_at, source}) plus "markets" (the
wider market set, name/description/outcomes) when present.

Usage (run from the run folder, or pass --events/--out):
  python3 early_msport.py
  python3 early_msport.py --events early_events.json --out <run-folder>
  python3 early_msport.py --event sr:match:72221460   # single, prints JSON
"""
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

URL = "https://www.msport.com/api/ng/facts-center/query/frontend/match/detail"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36")
PACE_SECONDS = 0.5          # <= 2 req/s
MAX_ATTEMPTS = 3
BACKOFF_SECONDS = (1.0, 2.0, 4.0)  # growing, 19411-style

EVENTS_FILE = "early_events.json"  # default --events (run-folder file)
OUT_NAME = "early_msport_comparison.json"  # comparison JSON written inside --out
LABEL = "early_msport"  # DONE-line label (matches the original script)

TS = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def curl_get(eid):
    """One GET. Returns (http_code:int, body:str, curl_exit:int)."""
    r = subprocess.run(
        ["curl", "-s", "-m", "25", "-o", "-", "-w", "\n__HTTP__%{http_code}",
         "-A", UA, "-H", "operId: 2", f"{URL}?eventId={eid}"],
        capture_output=True, timeout=35)
    out = r.stdout.decode("utf-8", "replace")
    body, _, code = out.rpartition("\n__HTTP__")
    try:
        http_code = int(code.strip())
    except ValueError:
        http_code = 0
    return http_code, body, r.returncode


def fetch_event(eid, transport=curl_get, sleep=time.sleep):
    """Fetch one event. Returns (parsed_json_or_None, error_or_None).

    Retries (max 3, growing backoff) on 429 / 5xx / empty / non-JSON.
    A 403 here is NOT retried as a POST — POST is dead (bizCode 19003);
    a 403 is returned as an error after the attempts are spent.
    `transport` is injectable for tests (must return (http_code, body, exit)).
    """
    last_err = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            http_code, body, _exit = transport(eid)
        except Exception as e:  # noqa: BLE001 - transport failure is an error, not a crash
            last_err = f"transport exception: {e}"
            http_code, body = 0, ""
        if body:
            try:
                js = json.loads(body)
            except ValueError:
                last_err = f"non-JSON response (HTTP {http_code})"
                js = None
            else:
                if isinstance(js, dict) and js.get("bizCode") == 10000:
                    return js, None
                last_err = (f"bizCode {js.get('bizCode') if isinstance(js, dict) else None} "
                            f"(HTTP {http_code}): "
                            f"{(js.get('message') if isinstance(js, dict) else None) or body[:120]}")
        else:
            last_err = f"empty response (HTTP {http_code})"
        if attempt < MAX_ATTEMPTS:
            sleep(BACKOFF_SECONDS[attempt - 1])
    return None, last_err


def extract_1x2(data):
    """1X2 trio from a match/detail data dict, or None if not offered/active."""
    for m in data.get("markets") or []:
        if (m.get("description") or "").lower() == "1x2" or (m.get("name") or "").lower() == "1x2":
            outs = {}
            for o in m.get("outcomes") or []:
                if o.get("isActive") == 1 and o.get("odds"):
                    outs[o.get("description")] = str(o.get("odds"))
            if {"Home", "Draw", "Away"} <= set(outs):
                return {"Home": outs["Home"], "Draw": outs["Draw"], "Away": outs["Away"]}
            return None
    return None


def extract_markets(data):
    """Wider market set: [{name, description, outcomes:[{description, odds, isActive}]}]."""
    out = []
    for m in data.get("markets") or []:
        out.append({
            "name": m.get("name"),
            "description": m.get("description"),
            "outcomes": [
                {"description": o.get("description"),
                 "odds": str(o.get("odds")) if o.get("odds") is not None else None,
                 "isActive": o.get("isActive")}
                for o in m.get("outcomes") or []
            ],
        })
    return out


def record_for(eid, js, err):
    """Build the msport_comparison.json record for one event."""
    if js is None or not isinstance(js, dict) or js.get("bizCode") != 10000:
        return {"bizCode": (js or {}).get("bizCode") if isinstance(js, dict) else None,
                "markets_count": None, "msport_1x2": None,
                "selected_market_price": None, "selected_market_matched": None,
                "error": err or "no usable MSport response",
                "retrieved_at": TS()}
    data = js.get("data") or {}
    mkts = data.get("markets") or []
    x12 = extract_1x2(data)
    sel_price, sel_matched = None, None
    if x12:
        fav = min(x12, key=lambda k: float(x12[k]))
        sel_price, sel_matched = x12[fav], "1x2"
    rec = {"bizCode": 10000, "markets_count": len(mkts),
           "msport_1x2": x12, "selected_market_price": sel_price,
           "selected_market_matched": sel_matched,
           "markets": extract_markets(data),
           "retrieved_at": TS(), "source": "msport match/detail (GET)"}
    if not mkts:
        rec["note"] = ("fixture is listed on MSport (teams/category verified) "
                       "but offers 0 markets at retrieval time - no price "
                       "available, not evidence of anything")
    return rec


def fetch_all(event_ids, out_dir=None, out_name=OUT_NAME, label=LABEL,
                transport=curl_get, sleep=time.sleep):
    """Fetch every eventId. Returns {eventId: record}. Writes raw cache +
    msport_comparison.json only inside out_dir (None = no writes)."""
    raw_dir = os.path.join(out_dir, "raw", "msport") if out_dir else None
    if raw_dir:
        os.makedirs(raw_dir, exist_ok=True)
    out = {}
    for eid in event_ids:
        mno = eid.split(":")[-1]
        cache_path = os.path.join(raw_dir, f"sr_match_{mno}.json") if raw_dir else None
        js, err, src = None, None, None
        if cache_path and os.path.exists(cache_path):
            try:
                with open(cache_path) as f:
                    js = json.load(f)
                src = "cache"
            except ValueError:
                js = None
        if js is None:
            js, err = fetch_event(eid, transport=transport, sleep=sleep)
            src = "GET"
            if js is not None and cache_path:
                with open(cache_path, "w") as f:
                    json.dump(js, f)
        rec = record_for(eid, js, err)
        if src:
            rec["source"] = f"msport match/detail ({src})"
        out[eid] = rec
        print(f"  {eid}: 1X2={rec.get('msport_1x2')} markets={rec.get('markets_count')} "
              f"({src or 'n/a'})", flush=True)
        sleep(PACE_SECONDS)
    if out_dir:
        with open(os.path.join(out_dir, out_name), "w") as f:
            json.dump(out, f, indent=1)
    n_priced = sum(1 for v in out.values() if v.get("msport_1x2"))
    print(f"DONE {label}: {n_priced}/{len(event_ids)} priced", flush=True)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="MSport odds fetch (GET route).")
    ap.add_argument("--event", help="single sr:match: eventId, print record JSON")
    ap.add_argument("--events", default=EVENTS_FILE,
                    help="fixtures.json path (list of {eventId,...}); "
                    "default: early_events.json in the current folder")
    ap.add_argument("--out", default=".",
                    help="run folder to write raw/msport + early_msport_comparison.json into; "
                    "default: current folder")
    args = ap.parse_args(argv)
    if args.event:
        js, err = fetch_event(args.event)
        print(json.dumps(record_for(args.event, js, err), indent=1))
        return 0 if js is not None else 1
    with open(args.events) as f:
        events = json.load(f)
    ids = [e["eventId"] for e in events]
    fetch_all(ids, out_dir=args.out, out_name=OUT_NAME, label=LABEL)
    return 0


if __name__ == "__main__":
    sys.exit(main())
