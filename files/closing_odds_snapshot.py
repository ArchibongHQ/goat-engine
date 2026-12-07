#!/usr/bin/env python3
"""Odds-only T-30m re-snapshot for already-analysed Bookie fixtures.

Adapted from ORACLE `tools/closing_odds_snapshot.py` (verbatim copy in
oracle_closing_odds_snapshot.py). G.O.A.T. adaptations: the Bookie
factsCenter/event endpoint is read with curl (pipeline transport rule) and
the odds are parsed from G.O.A.T.'s own events.json market shape
(markets: [{id, name, desc, outcomes: {desc: odds}}]) instead of ORACLE's
_parse_odds.

Usage:
    python3 closing_odds_snapshot.py sr:match:123 sr:match:456
    # prints ONE JSON object: {"sr:match:123": {"1x2": {...}, ...}, ...}
    # event IDs that fail to fetch/parse are simply omitted -- the caller
    # (the 5-min sweep) treats absence as "not captured this tick, will
    # retry next tick if still in the snapshot window."

Snapshot fields (ORACLE's _SNAPSHOT_FIELDS, kept): 1x2, ou15, ou25, ou35,
btts, dc, dnb, ah, ahLadder, tt_home_05, tt_away_05, gb. Fields the
inventory does not carry are None (never invented). FH/HT totals and
integer OU lines are kept as None until the parser learns them -- the day
it does, snapshots start carrying them with no change on this path.
"""

import argparse
import json
import subprocess
import sys
import time
from urllib.parse import quote

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
EVENT_URL = "https://www.sportybet.com/api/ng/factsCenter/event?eventId={eid}&productId=3"
PACE = 0.15

SNAPSHOT_FIELDS = ("1x2", "ou15", "ou25", "ou35", "btts", "dc", "dnb", "ah",
                   "ahLadder", "tt_home_05", "tt_away_05", "gb")


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f > 1.0 else None


def _fetch_event(event_id, timeout=25):
    """Live factsCenter event payload (data object) or None. curl, retries.

    Full Chrome header set (Origin + Referer, as in book_slips_api.py
    get_json and closing_odds.fetch_event) and the 5/10/20/40s retry
    ladder on bizCode 19411, max 5 attempts, plus a 10s pause when a
    19411 survives all attempts. A non-10000 bizCode is rejected, never
    returned as event data (a 19411 payload has no `data` key, so the
    old `doc.get("data", doc)` fallback returned the whole error
    document as if it were event data).
    """
    url = EVENT_URL.format(eid=quote(event_id, safe=""))
    for attempt in range(5):
        try:
            proc = subprocess.run(
                ["curl", "-sS", "--max-time", str(timeout),
                 "-H", f"User-Agent: {UA}", "-H", "Accept: application/json",
                 "-H", "Origin: https://www.sportybet.com",
                 "-H", "Referer: https://www.sportybet.com/ng/", url],
                capture_output=True, text=True, timeout=timeout + 10)
        except (subprocess.TimeoutExpired, OSError):
            if attempt < 4:
                time.sleep(2 * (attempt + 1))
            continue
        if proc.returncode != 0:
            if attempt < 4:
                time.sleep(2 * (attempt + 1))
            continue
        try:
            doc = json.loads(proc.stdout or "")
        except ValueError:
            # Truncated/unparseable body: retry with backoff like a
            # transport error; a GET is safe to retry.
            if attempt < 4:
                time.sleep(2 * (attempt + 1))
                continue
            return None
        if not isinstance(doc, dict):
            return None
        # --- bizCode gate (mirrors closing_odds.fetch_event) ---
        biz = doc.get("bizCode")
        if biz is not None and biz != 10000:
            print(f"_fetch_event {event_id}: rejected bizCode={biz} "
                  f"msg={str(doc.get('message'))[:120]!r}", file=sys.stderr)
            if biz == 19411:
                if attempt < 4:
                    time.sleep([5, 10, 20, 40][attempt])
                else:
                    time.sleep(10)
                continue
            # Any other bizCode is a deterministic error: do not burn
            # the remaining attempts on it.
            return None
        # `data` must be a dict; a payload with no `data` key returns
        # None, never the whole document (the old `doc.get("data", doc)`
        # fallback returned a 19411 error document as event data).
        data = doc.get("data")
        return data if isinstance(data, dict) else None
    return None


def parse_odds_snapshot(data):
    """Subset of an event's markets relevant to CLV capture.

    Input: the event `data` object (G.O.A.T. events.json shape). Output:
    {field: {outcome: odds} or None}. Market lookup is by id first, then
    by name/desc, so a renamed market still resolves.
    """
    markets = (data or {}).get("markets") or []
    by_id, by_name = {}, {}
    for m in markets:
        if not isinstance(m, dict):
            continue
        outs = {}
        outcomes = m.get("outcomes")
        if isinstance(outcomes, list):
            # Live payload shape: [{desc, odds, isActive}]. Inactive
            # legs are dropped (int 0 is inactive too -- `0 is False`
            # is False in CPython, so `is False` never matches it).
            for o in outcomes:
                if not isinstance(o, dict):
                    continue
                if o.get("isActive") in (False, 0, "0", "false", "False"):
                    continue
                v = _num(o.get("odds"))
                if v is not None and o.get("desc") is not None:
                    outs[str(o["desc"])] = v
        elif isinstance(outcomes, dict):
            # events.json shape: {desc: odds}.
            for desc, odds in outcomes.items():
                v = _num(odds)
                if v is not None:
                    outs[str(desc)] = v
        if not outs:
            continue
        if m.get("id") is not None:
            by_id[str(m["id"])] = outs
        for nm in (m.get("name"), m.get("desc")):
            if nm:
                by_name[str(nm)] = outs

    def pick(*names, market_id=None):
        if market_id is not None and str(market_id) in by_id:
            return by_id[str(market_id)]
        for nm in names:
            if nm in by_name:
                return by_name[nm]
        return None

    def ou(line):
        # Over/Under market id 18 carries every line in separate market rows;
        # G.O.A.T. events.json flattens them under one id with all outcomes,
        # so select by outcome desc.
        block = pick("Over/Under", market_id="18")
        if not block:
            return None
        out = {}
        for desc, odds in block.items():
            if desc in (f"Over {line}", f"Under {line}"):
                out[desc] = odds
        return out or None

    def gb():
        # Goal Bounds, market id 450001: one row, all ranges as outcomes
        # ("0", "0-1", ..., "1-3", "1-4", ..., "5+"). Was always None
        # (fix round 3 slice C, 5 Dec 2026): the snapshot never carried
        # the family the fixed engine picks most (30 of 110 re-run
        # picks), so a Goal Bounds close could never be read from it.
        block = pick("Goal Bounds", market_id="450001")
        if not block:
            return None
        return dict(block) or None

    ah_ladder = {}
    block = pick("Asian Handicap", "Handicap", market_id="16")
    if block:
        # Outcomes are "Home (+1.5)" / "Away (-0.5)" style; the ladder maps
        # the outcome desc to its price (the line rides in the desc).
        ah_ladder = dict(block)
    out = {
        "1x2": pick("1X2", market_id="1"),
        "ou15": ou("1.5"),
        "ou25": ou("2.5"),
        "ou35": ou("3.5"),
        "btts": pick("GG/NG", "Both Teams To Score", market_id="29"),
        "dc": pick("Double Chance", market_id="10"),
        # DNB is market id "11" live (not "20" -- "20" is Away O/U; the
        # old id resolved DNB picks to the Away team-total block).
        "dnb": pick("Draw No Bet", market_id="11"),
        "ah": ah_ladder or None,
        "ahLadder": ah_ladder or None,
        "tt_home_05": None,
        "tt_away_05": None,
        "gb": gb(),
    }
    # Team totals 0.5: market "Home O/U" / "Away O/U" with outcome Over 0.5.
    for side, key in (("Home", "tt_home_05"), ("Away", "tt_away_05")):
        block = pick(f"{side} O/U")
        if block and "Over 0.5" in block:
            out[key] = {"Over 0.5": block["Over 0.5"]}
    return {k: out.get(k) for k in SNAPSHOT_FIELDS}


def fetch_closing_odds(event_ids):
    """Sequential (not swarmed): a due batch is a handful per 5-min tick."""
    out = {}
    for eid in event_ids:
        data = _fetch_event(eid)
        if data:
            out[eid] = parse_odds_snapshot(data)
        time.sleep(PACE)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Fetch a T-30m odds-only closing snapshot for given Bookie event IDs")
    ap.add_argument("event_ids", nargs="+")
    args = ap.parse_args(argv)
    print(json.dumps(fetch_closing_odds(args.event_ids)))


if __name__ == "__main__":
    main()
