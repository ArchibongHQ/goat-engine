#!/usr/bin/env python3
"""Write events_story.json: the story selector's exact projection of
events.json. Pure copy. It reads the same values and drops the raw
gismo families the selector never reads (16 stored, 4 read, checked
against story_selector.py on 20 Dec 2026). It never edits events.json.

Why: on 20 Dec 2026 the story stage was killed by the kernel (rc 137)
loading the full events.json, where season documents repeat inside
every fixture of a league. The slim file keeps peak memory in line
with what the stage actually reads.

The slim pass itself streams: it parses one fixture at a time and
writes its slim row before reading the next, so peak memory holds one
fixture, not the file. Loading the whole file here was killed the
same way on the real 788 MB events.json (20 Dec 2026, rc 137), which
is the failure this step exists to prevent.

Usage: python3 slim_events.py events.json events_story.json
"""
import json
import os
import shutil
import sys

STORY_EVENT_KEYS = (
    "eventId", "date", "kickoff", "kickoff_wat", "home", "away",
    "home_team", "away_team", "league", "odds", "football_data",
    "external", "pi_ratings", "crowd_regime", "referee_history",
    "referee_league_baseline", "statscoverage",
    "xg", "referee", "injuries", "backfill_fields",
)
STORY_STATS_KEYS = ("form", "h2h", "stats_season_goals",
                    "stats_season_injuries", "recentGoals",
                    "recentMatchDetails",
                    "recentMatchDetails_goals_long")

_CHUNK = 1 << 20


def slim_row(ev):
    row = {k: ev[k] for k in STORY_EVENT_KEYS if k in ev}
    st = ev.get("stats") or {}
    row["stats"] = {k: st[k] for k in STORY_STATS_KEYS if k in st}
    return row


def slim_for_story(events):
    events = events.get("events", events) if isinstance(events, dict) else events
    return [slim_row(ev) for ev in events or [] if isinstance(ev, dict)]


class _Reader:
    """Incremental JSON reader: raw_decode one value at a time from a
    refilled buffer, so a huge array never sits in memory whole."""

    def __init__(self, f):
        self._f = f
        self._buf = ""
        self._pos = 0
        self._eof = False
        self._dec = json.JSONDecoder()

    def _fill(self):
        if self._eof:
            return False
        chunk = self._f.read(_CHUNK)
        if not chunk:
            self._eof = True
            return False
        if self._pos:
            self._buf = self._buf[self._pos:]
            self._pos = 0
        self._buf += chunk
        return True

    def peek(self):
        """Next non-space character, or '' at end of file."""
        while True:
            while self._pos < len(self._buf) and \
                    self._buf[self._pos] in " \t\r\n":
                self._pos += 1
            if self._pos < len(self._buf):
                return self._buf[self._pos]
            if not self._fill():
                return ""

    def take(self, char):
        if self.peek() != char:
            raise ValueError(f"expected {char!r} in events file")
        self._pos += 1

    def value(self):
        """Parse and return the next JSON value."""
        self.peek()
        while True:
            try:
                val, end = self._dec.raw_decode(self._buf, self._pos)
                self._pos = end
                return val
            except json.JSONDecodeError:
                if not self._fill():
                    raise


def _stream_array(reader, out):
    """Parse a JSON array at the reader, writing slim rows to out.
    Returns the fixture count."""
    reader.take("[")
    count = 0
    if reader.peek() == "]":
        reader.take("]")
        return 0
    while True:
        ev = reader.value()
        if isinstance(ev, dict):
            if count:
                out.write(",")
            json.dump(slim_row(ev), out, ensure_ascii=False,
                      separators=(",", ":"))
            count += 1
        nxt = reader.peek()
        if nxt == ",":
            reader.take(",")
        elif nxt == "]":
            reader.take("]")
            return count
        else:
            raise ValueError("expected ',' or ']' in events array")


def _stream_events(reader, out):
    """Stream the top level, list or {date, events} dict, writing slim
    rows to out. Returns (date, count)."""
    first = reader.peek()
    if first == "[":
        return None, _stream_array(reader, out)
    if first != "{":
        raise ValueError("events file must be a list or an object")
    reader.take("{")
    date = None
    count = 0
    if reader.peek() == "}":
        reader.take("}")
        return date, count
    while True:
        key = reader.value()
        reader.take(":")
        if key == "events" and reader.peek() == "[":
            count = _stream_array(reader, out)
        else:
            val = reader.value()
            if key == "date":
                date = val
        nxt = reader.peek()
        if nxt == ",":
            reader.take(",")
        elif nxt == "}":
            reader.take("}")
            return date, count
        else:
            raise ValueError("expected ',' or '}' in events object")


def _iter_array(reader):
    reader.take("[")
    if reader.peek() == "]":
        reader.take("]")
        return
    while True:
        yield reader.value()
        nxt = reader.peek()
        if nxt == ",":
            reader.take(",")
        elif nxt == "]":
            reader.take("]")
            return
        else:
            raise ValueError("expected ',' or ']' in events array")


def iter_json_items(path, key="events"):
    """Yield items one at a time from a JSON list file or from the
    named list inside a JSON object file, without loading the whole
    file into memory. Peak memory holds one item. A missing named
    list raises ValueError naming the key, so callers fail closed.
    """
    with open(path, encoding="utf-8") as f:
        reader = _Reader(f)
        first = reader.peek()
        if first == "[":
            yield from _iter_array(reader)
            return
        if first != "{":
            raise ValueError("events file must be a list or an object")
        reader.take("{")
        if reader.peek() == "}":
            raise ValueError(
                f"events file object has no {key!r} list to stream")
        while True:
            name = reader.value()
            reader.take(":")
            if name == key and reader.peek() == "[":
                yield from _iter_array(reader)
                return
            reader.value()
            nxt = reader.peek()
            if nxt == ",":
                reader.take(",")
            elif nxt == "}":
                raise ValueError(
                    f"events file object has no {key!r} list to stream")
            else:
                raise ValueError("expected ',' or '}' in events object")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        raise SystemExit("usage: slim_events.py events.json events_story.json")
    src, dst = argv
    body_tmp = dst + ".body.tmp"
    tmp = dst + ".tmp"
    try:
        with open(src, encoding="utf-8") as f, \
                open(body_tmp, "w", encoding="utf-8") as body:
            date, count = _stream_events(_Reader(f), body)
        with open(tmp, "w", encoding="utf-8") as out:
            out.write('{"date":')
            json.dump(date, out, ensure_ascii=False)
            out.write(',"events":[')
            with open(body_tmp, encoding="utf-8") as body:
                shutil.copyfileobj(body, out, _CHUNK)
            out.write("]}")
        os.replace(tmp, dst)
    finally:
        for path in (body_tmp, tmp):
            if os.path.exists(path):
                os.remove(path)
    print(f"slim_events: {count} fixtures -> {dst} "
          f"({os.path.getsize(dst) / 1e6:.1f} MB, "
          f"full {os.path.getsize(src) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
