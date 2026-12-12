"""Streaming slim fixture loader (closing-driver OOM fix, F-334).

events.json reached 773-811 MB (full market inventory per fixture);
json.load of the whole file in closing_odds, closing_snapshot_driver
and closing_sweep_summary (twice, via maybe_finalize -> compute_summary)
OOM-killed closing ticks, losing closing coverage. Closing code only
needs scalar fixture identity fields (eventId, kickoff, home, away,
league); the nested odds/markets payload is never read there.

Fast path: chunked regex scan for "eventId" anchors, extracting the
scalar identity fields from the window that follows each anchor (they
precede the nested odds payload in every acquire-written fixture).
Peak memory is bounded by chunk + overlap, not the file. Files with
no eventId anchors fall back to incremental per-element JSON parsing
keeping scalar fields only. Missing/corrupt input degrades to []
exactly like the previous whole-file loaders.
"""
import json
import re

_CHUNK = 1 << 20
_OVERLAP = 8192
_ID_RE = re.compile(r'"eventId"\s*:\s*"([^"]+)"')
_FIELD_RES = {
    name: re.compile(r'"%s"\s*:\s*"((?:[^"\\]|\\.)*)"' % name)
    for name in ("home", "away", "league", "kickoff_wat", "kickoff_utc",
                 "kickoff", "level", "competition")
}


def _unescape(text):
    try:
        return json.loads('"' + text + '"')
    except ValueError:
        return text


def _scan(path):
    rows = []
    seen = set()
    buf = ""
    with open(path, encoding="utf-8", errors="replace") as f:
        while True:
            chunk = f.read(_CHUNK)
            if not chunk:
                break
            buf += chunk
            # process anchors fully inside buf minus overlap tail
            limit = len(buf) - _OVERLAP
            last_end = 0
            for m in _ID_RE.finditer(buf):
                if m.start() > limit:
                    break
                eid = m.group(1)
                last_end = m.end()
                if eid in seen:
                    continue
                seen.add(eid)
                window = buf[m.end():m.end() + 4096]
                row = {"eventId": eid}
                for name, rx in _FIELD_RES.items():
                    fm = rx.search(window)
                    if fm:
                        row[name] = _unescape(fm.group(1))
                rows.append(row)
            buf = buf[max(last_end, len(buf) - _OVERLAP):] \
                if len(buf) > _OVERLAP else buf
        # tail
        for m in _ID_RE.finditer(buf):
            eid = m.group(1)
            if eid in seen:
                continue
            seen.add(eid)
            window = buf[m.end():m.end() + 4096]
            row = {"eventId": eid}
            for name, rx in _FIELD_RES.items():
                fm = rx.search(window)
                if fm:
                    row[name] = _unescape(fm.group(1))
            rows.append(row)
    return rows


def _fallback(path):
    """Incremental per-element parse, scalar fields only."""
    dec = json.JSONDecoder()
    rows = []
    with open(path, encoding="utf-8") as f:
        head = f.read(_CHUNK)
        if not head.strip():
            return []
        stripped = head.lstrip()
        offset = len(head) - len(stripped)
        if stripped.startswith("["):
            f.seek(offset + 1)
        elif stripped.startswith("{"):
            bracket = -1
            for key in ('"events"', '"fixtures"', '"verdicts"'):
                idx = head.find(key)
                if idx >= 0:
                    bracket = head.find("[", idx)
                    if bracket >= 0:
                        break
            if bracket < 0:
                return []
            f.seek(bracket + 1)
        else:
            return []
        buf = ""
        pos = 0
        eof = False
        while True:
            while pos < len(buf) and buf[pos] in " \t\r\n,":
                pos += 1
            if pos < len(buf) and buf[pos] == "]":
                break
            if pos >= len(buf):
                if eof:
                    break
                chunk = f.read(_CHUNK)
                if not chunk:
                    eof = True
                    continue
                buf = buf[pos:] + chunk
                pos = 0
                continue
            try:
                item, end = dec.raw_decode(buf, pos)
            except ValueError:
                if eof:
                    raise
                chunk = f.read(_CHUNK)
                if not chunk:
                    eof = True
                    continue
                buf = buf[pos:] + chunk
                pos = 0
                continue
            pos = end
            if isinstance(item, dict):
                rows.append({k: v for k, v in item.items()
                             if not isinstance(v, (dict, list))})
            if pos > _CHUNK:
                buf = buf[pos:]
                pos = 0
    return rows


def load_slim_fixtures(path):
    """Fixture file -> list of scalar-only fixture dicts. [] on error."""
    try:
        rows = _scan(path)
        if rows:
            return rows
        return _fallback(path)
    except (OSError, ValueError):
        return []
