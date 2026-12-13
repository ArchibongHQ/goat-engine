#!/usr/bin/env python3
"""MSport odds comparison for the GOAT AI early pass.

Proven route from the 1 Dec workspace (analyse_late.py / evaluate_late.py):
POST https://www.msport.com/api/ng/facts-center/query/frontend/match/detail
with JSON body {"eventId": "sr:match:..."}, headers operId: 2 and a
browser User-Agent. (The task brief says GET ?eventId= — that form was
not the one verified on 1 Dec; POST is used, and a GET fallback is tried
only if POST returns no usable body.)

Output: early_msport_comparison.json, same record shape as the 1 Dec
msport_comparison.json ({bizCode, markets_count, msport_1x2,
selected_market_price, selected_market_matched}); a fixture with no
price gets {"msport_1x2": None, "error": ...} — never treated as evidence.
Raw responses cached under raw/msport/sr_match_<numeric>.json.
Best-effort: never fails the run. curl with retries, 0.15s pacing.
Run: python3 early_msport.py
"""
import json, os, subprocess, time
from datetime import datetime, timezone

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
URL = "https://www.msport.com/api/ng/facts-center/query/frontend/match/detail"
TS = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

def resolve_work_dir(env=None):
    """Run folder for this capture. GOAT_RUN_DIR wins; otherwise the
    folder this script sits in (run folders carry their own copy).

    Slice 6 fix (13 Dec 2026): WORK was hardcoded to the 2026-12-06 run
    folder in the live files, so an unpatched copy read that day's
    fixtures and wrote its comparison there. Never hardcode a run date.
    """
    env = os.environ if env is None else env
    return env.get("GOAT_RUN_DIR") or os.path.dirname(os.path.abspath(__file__))


def main():
    WORK = resolve_work_dir()
    RAW = os.path.join(WORK, "raw", "msport")
    os.makedirs(RAW, exist_ok=True)
    events = json.load(open(os.path.join(WORK, "early_events.json")))
    out = {}

    def curl_json_post(eid):
        body = json.dumps({"eventId": eid})
        for attempt in (1, 2, 3):
            try:
                r = subprocess.run(["curl", "-s", "-m", "25", "-A", UA,
                                    "-H", "Content-Type: application/json",
                                    "-H", "operId: 2", "-d", body, URL],
                                   capture_output=True, timeout=35)
            except Exception as e:
                return None, f"curl exception: {e}"
            if r.stdout:
                try:
                    return json.loads(r.stdout.decode("utf-8")), None
                except ValueError:
                    return None, "non-JSON response"
            time.sleep(0.5 * attempt)
        return None, "empty response after 3 attempts"

    def curl_json_get(eid):
        for attempt in (1, 2):
            try:
                r = subprocess.run(["curl", "-s", "-m", "25", "-A", UA,
                                    "-H", "operId: 2",
                                    f"{URL}?eventId={eid}"],
                                   capture_output=True, timeout=35)
            except Exception as e:
                return None, f"curl exception: {e}"
            if r.stdout:
                try:
                    return json.loads(r.stdout.decode("utf-8")), None
                except ValueError:
                    return None, "non-JSON response"
            time.sleep(0.5 * attempt)
        return None, "empty response after 2 attempts"

    for ev in events:
        eid = ev["eventId"]
        mno = eid.split(":")[-1]
        cache_path = os.path.join(RAW, f"sr_match_{mno}.json")
        js = None
        src = None
        if os.path.exists(cache_path):
            try:
                js = json.load(open(cache_path))
                src = "cache"
            except ValueError:
                js = None
        if js is None:
            js, err = curl_json_get(eid)
            src = "GET"
            if not js or not isinstance(js, dict) or js.get("bizCode") != 10000:
                js2, err2 = curl_json_post(eid)
                src = "GET-then-POST"
                if js2 is not None and isinstance(js2, dict) and js2.get("bizCode") == 10000:
                    js, err = js2, None
                else:
                    err = f"GET failed ({err}); POST fallback failed ({err2})"
            if js is not None and isinstance(js, dict) and js.get("bizCode") == 10000:
                with open(cache_path, "w") as f:
                    json.dump(js, f)
        if not js or not isinstance(js, dict) or js.get("bizCode") != 10000:
            out[eid] = {"bizCode": (js or {}).get("bizCode") if isinstance(js, dict) else None,
                        "markets_count": None, "msport_1x2": None,
                        "selected_market_price": None, "selected_market_matched": None,
                        "error": f"no usable MSport response ({src})",
                        "retrieved_at": TS()}
            print(f"  {ev['home']} v {ev['away']}: NO PRICE ({src})", flush=True)
            time.sleep(0.15)
            continue
        data = js.get("data") or {}
        mkts = data.get("markets") or []
        x12 = None
        for m in mkts:
            if (m.get("description") or "").lower() == "1x2" or (m.get("name") or "").lower() == "1x2":
                outs = {}
                for o in m.get("outcomes") or []:
                    if o.get("isActive") == 1 and o.get("odds"):
                        outs[o.get("description")] = str(o.get("odds"))
                if {"Home", "Draw", "Away"} <= set(outs):
                    x12 = {"Home": outs["Home"], "Draw": outs["Draw"], "Away": outs["Away"]}
                break
        # selected market: the 1X2 favourite price (same convention as 1 Dec file)
        sel_price, sel_matched = None, None
        if x12:
            fav = min(x12, key=lambda k: float(x12[k]))
            sel_price, sel_matched = x12[fav], "1x2"
        out[eid] = {"bizCode": 10000, "markets_count": len(mkts),
                    "msport_1x2": x12, "selected_market_price": sel_price,
                    "selected_market_matched": sel_matched,
                    "retrieved_at": TS(), "source": f"msport match/detail ({src})"}
        if not mkts:
            out[eid]["note"] = ("fixture is listed on MSport (teams/category "
                                "verified) but offers 0 markets at retrieval time "
                                "- no price available, not evidence of anything")
        print(f"  {ev['home']} v {ev['away']}: MSport 1X2={x12} markets={len(mkts)}", flush=True)
        time.sleep(0.15)

    with open(os.path.join(WORK, "early_msport_comparison.json"), "w") as f:
        json.dump(out, f, indent=1)
    n_priced = sum(1 for v in out.values() if v.get("msport_1x2"))
    print(f"DONE early_msport: {n_priced}/{len(events)} priced", flush=True)


if __name__ == "__main__":
    main()
