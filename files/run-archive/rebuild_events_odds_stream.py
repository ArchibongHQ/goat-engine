#!/usr/bin/env python3
"""Streaming rebuild of events.json odds blocks from repaired S4 cache.

Replaces rebuild_events_odds.py (load-all version), which OOM-killed on the
890 MB events.json: loading the whole file expands it to ~3 GB in Python,
and the rebuilt odds blocks grow it further. This version streams one event
at a time (json.JSONDecoder.raw_decode on a refilled buffer), so peak memory
stays under ~100 MB no matter how big the file is.

Reads the INTACT original from events.json.pre-repair (the load-all run
truncated events.json mid-write; the backup is the 06:08 original). Writes
events.json.new, verifies it with a second streaming pass, and only then
replaces events.json. Never touches the backup.

The odds rebuild mirrors acquire.py Stage 1 exactly (same flattening, same
good-response test, same retrieved_at from the cache file's mtime). A
marketless event whose cache is still bad/missing is left as-is and listed
in still_poisoned; a good response with markets == [] is a genuine empty
(market_count 0, no error), same as Stage 1.

Usage: GOAT_RUN_DIR=~/workspace/daily-runs/2026-12-05 python3 rebuild_events_odds_stream.py
"""
import datetime
import json
import os
import sys

RUN = os.environ.get("GOAT_RUN_DIR", os.path.expanduser("~/workspace/daily-runs/2026-12-05"))
RAW = os.path.join(RUN, "raw")
SRC = os.path.join(RUN, "events.json.pre-repair")
DST_TMP = os.path.join(RUN, "events.json.new")
DST = os.path.join(RUN, "events.json")
SUMMARY = os.path.join(RUN, "rebuild_events_odds_summary.json")
CHUNK = 1024 * 1024          # read 1 MB at a time
MAX_BUFFER = 256 * 1024 * 1024  # sanity cap: no single event is this big


def ts_from_mtime(path):
    mtime = os.path.getmtime(path)
    return (datetime.datetime.fromtimestamp(mtime, datetime.timezone.utc)
            .isoformat(timespec="seconds").replace("+00:00", "Z"))


def load_raw_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def good_response(js):
    return (isinstance(js, dict) and js.get("bizCode") == 10000
            and isinstance(js.get("data"), dict)
            and isinstance(js["data"].get("markets"), list))


def flatten(data):
    """Stage 1 flattening, verbatim logic (acquire.py lines 259-271)."""
    flat = []
    for m in data.get("markets") or []:
        outs = {}
        for o in m.get("outcomes") or []:
            try:
                outs[o.get("desc", "")] = float(o.get("odds"))
            except (TypeError, ValueError):
                outs[o.get("desc", "")] = None
        flat.append({"id": m.get("id"), "name": m.get("name"),
                     "desc": m.get("desc"), "group": m.get("group"),
                     "status": m.get("status"), "outcomes": outs})
    return flat


def rebuild_odds(ev):
    """Return (new_odds_dict_or_None, is_genuine_empty).
    None means the cache is still bad/missing: leave the event as-is."""
    mno = ev["eventId"].split(":")[-1]
    if ev.get("early_pass_done"):
        raw_path = os.path.join(RAW, f"early_odds_{mno}.json")
    else:
        raw_path = os.path.join(RAW, "odds", f"{mno}.json")
    js = load_raw_json(raw_path)
    if not good_response(js):
        return None, False
    flat = flatten(js["data"])
    return ({"retrieved_at": ts_from_mtime(raw_path),
             "source": "sportybet:event",
             "market_count": len(flat), "markets": flat,
             "market_names": [m["name"] for m in flat]},
            len(flat) == 0)


class StreamReader:
    """Incremental JSON-array reader: yields one top-level element at a time
    without loading the file. The input must be a JSON array."""

    def __init__(self, path):
        self.f = open(path, encoding="utf-8")
        self.buf = ""
        self.eof = False
        self.dec = json.JSONDecoder()

    def _fill(self):
        if self.eof:
            return False
        chunk = self.f.read(CHUNK)
        if not chunk:
            self.eof = True
            return False
        self.buf += chunk
        return True

    def _skip_ws(self):
        while True:
            i = 0
            while i < len(self.buf) and self.buf[i] in " \t\r\n":
                i += 1
            self.buf = self.buf[i:]
            if self.buf or self.eof:
                return
            self._fill()

    def __iter__(self):
        self._skip_ws()
        if not self.buf.startswith("["):
            raise ValueError("input is not a JSON array")
        self.buf = self.buf[1:]
        first = True
        while True:
            self._skip_ws()
            if self.buf.startswith("]"):
                return
            if not first:
                if not self.buf.startswith(","):
                    raise ValueError("expected ',' between array elements")
                self.buf = self.buf[1:]
                self._skip_ws()
                if self.buf.startswith("]"):
                    return
            first = False
            # Parse one event object; refill until the buffer holds it whole.
            while True:
                try:
                    obj, end = self.dec.raw_decode(self.buf)
                    self.buf = self.buf[end:]
                    yield obj
                    break
                except json.JSONDecodeError:
                    if len(self.buf) > MAX_BUFFER:
                        raise ValueError("single array element exceeds buffer cap")
                    if not self._fill():
                        raise ValueError("unexpected EOF inside array element")


def dump_event(out, ev, first):
    """Write one event in the file's indent=2 style (1-space base indent)."""
    s = json.dumps(ev, indent=2)
    s = "\n".join(" " + line for line in s.split("\n"))
    if not first:
        out.write(",\n")
    out.write(s)


def main():
    rebuilt, genuine_empty, still_poisoned = [], [], []
    ids_in, n_in = set(), 0
    with open(DST_TMP, "w", encoding="utf-8") as out:
        out.write("[\n")
        first = True
        for ev in StreamReader(SRC):
            n_in += 1
            ids_in.add(ev["eventId"])
            odds = ev.get("odds") or {}
            if odds.get("market_count", 0) == 0:
                new_odds, is_empty = rebuild_odds(ev)
                if new_odds is not None:
                    ev["odds"] = new_odds
                    rebuilt.append(ev["eventId"])
                    if is_empty:
                        genuine_empty.append(ev["eventId"])
                else:
                    still_poisoned.append(ev["eventId"])
            dump_event(out, ev, first)
            first = False
        out.write("\n]\n")
    print(f"pass 1 done: events={n_in} rebuilt={len(rebuilt)} "
          f"genuine_empty={len(genuine_empty)} still_poisoned={len(still_poisoned)}",
          flush=True)

    # Pass 2: verify the output by streaming it back.
    ids_out, n_out, marketless_out = set(), 0, 0
    rebuilt_set = set(rebuilt)
    checked = 0
    for ev in StreamReader(DST_TMP):
        n_out += 1
        ids_out.add(ev["eventId"])
        if (ev.get("odds") or {}).get("market_count", 0) == 0:
            marketless_out += 1
        if ev["eventId"] in rebuilt_set and checked < 5:
            mno = ev["eventId"].split(":")[-1]
            raw_path = (os.path.join(RAW, f"early_odds_{mno}.json")
                        if ev.get("early_pass_done")
                        else os.path.join(RAW, "odds", f"{mno}.json"))
            js = load_raw_json(raw_path)
            assert js is not None and good_response(js), \
                f"spot-check: bad cache for {ev['eventId']}"
            assert ev["odds"]["market_count"] == len(js["data"].get("markets") or []), \
                f"spot-check: market_count mismatch on {ev['eventId']}"
            checked += 1
    assert n_out == n_in, f"event count changed: {n_in} -> {n_out}"
    assert ids_out == ids_in, "eventId set changed"
    assert marketless_out == len(genuine_empty) + len(still_poisoned), \
        (f"marketless mismatch: file has {marketless_out}, expected "
         f"{len(genuine_empty)} genuine + {len(still_poisoned)} poisoned")
    assert checked == min(5, len(rebuilt)), "spot-check did not cover 5 blocks"
    print(f"pass 2 verified: events={n_out} marketless={marketless_out} "
          f"spot-checks={checked}", flush=True)

    os.replace(DST_TMP, DST)
    summary = {"events_total": n_in, "rebuilt": len(rebuilt),
               "genuine_empty_markets": genuine_empty,
               "still_poisoned": still_poisoned,
               "marketless_remaining": marketless_out}
    with open(SUMMARY, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"rebuild done: rebuilt={len(rebuilt)} genuine_empty={len(genuine_empty)} "
          f"still_poisoned={len(still_poisoned)} marketless_remaining={marketless_out}")
    return 0 if not still_poisoned else 1


if __name__ == "__main__":
    sys.exit(main())
