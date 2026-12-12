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


def _open_maybe_gz(path):
    import gzip
    import os
    if os.path.exists(path):
        return open(path, encoding="utf-8")
    if os.path.exists(path + ".gz"):
        return gzip.open(path + ".gz", "rt", encoding="utf-8")
    return None


def _iter_container(path, opener):
    """Incrementally yield (key, value) from a top-level JSON array
    (key=None) or object (key=str), one element at a time. Peak
    memory is bounded by the largest single element, never the
    whole file (F-336: corners shadows whole-loaded 774MB
    events.json + 75MB enrichment and OOM-killed, banking no
    shadow day). Missing/corrupt input yields nothing."""
    fh = _open_maybe_gz(path)
    if fh is None:
        return
    dec = json.JSONDecoder()
    with fh:
        buf = ""
        pos = 0
        eof = False

        def fill():
            nonlocal buf, pos, eof
            chunk = fh.read(_CHUNK)
            if not chunk:
                eof = True
                return False
            buf = buf[pos:] + chunk
            pos = 0
            return True

        def skip_ws_commas():
            nonlocal pos
            while True:
                while pos < len(buf) and buf[pos] in " \t\r\n,":
                    pos += 1
                if pos < len(buf) or eof or not fill():
                    return

        def decode():
            nonlocal pos
            while True:
                try:
                    value, end = dec.raw_decode(buf, pos)
                    pos = end
                    return value
                except ValueError:
                    if eof or not fill():
                        raise

        try:
            skip_ws_commas()
            if pos >= len(buf) or buf[pos] != opener:
                return
            pos += 1
            closer = "]" if opener == "[" else "}"
            while True:
                skip_ws_commas()
                if pos >= len(buf) or buf[pos] == closer:
                    return
                if opener == "{":
                    key = decode()
                    skip_ws_commas()
                    if pos < len(buf) and buf[pos] == ":":
                        pos += 1
                    skip_ws_commas()
                    yield key, decode()
                else:
                    yield None, decode()
                if pos > _CHUNK:
                    buf = buf[pos:]
                    pos = 0
        except (OSError, ValueError):
            return


def iter_json_array(path):
    """Yield elements of a top-level JSON array file one at a time
    (events.json shape; .gz sibling honoured)."""
    for _key, value in _iter_container(path, "["):
        yield value


def iter_json_object(path):
    """Yield (key, value) of a top-level JSON object file one entry
    at a time (enrichment_v2.json shape; .gz sibling honoured)."""
    yield from _iter_container(path, "{")


_NGR_ROW_FIELDS = ("corners_for", "corners_against", "shots_blocked_for",
                   "goal_attempts_for", "throw_ins_for",
                   "shots_on_target_for", "shots_on_target_against",
                   "cards_for", "cards_against")


def _slim_ngr(ngr):
    if not isinstance(ngr, dict):
        return None
    out = {}
    for side in ("home", "away"):
        d = ngr.get(side) or {}
        if not isinstance(d, dict):
            continue
        slim = {"matches_with_data": d.get("matches_with_data"),
                "per_match": [
                    {k: row[k] for k in _NGR_ROW_FIELDS
                     if isinstance(row.get(k), (int, float))}
                    for row in (d.get("per_match") or [])
                    if isinstance(row, dict)]}
        for keep in ("corners_lastxextended", "season_average_fallback",
                     "corners"):
            if isinstance(d.get(keep), dict):
                slim[keep] = d[keep]
        out[side] = slim
    return out or None


def load_non_goal_rates(path):
    """{eventId: slim non_goal_rates} streamed from enrichment_v2.json.

    Only the fields corners pricing/pressure read survive; the rest
    of each fixture's enrichment is parsed one entry at a time and
    discarded, so peak memory is one entry plus the slim map."""
    rates = {}
    for eid, entry in iter_json_object(path):
        if isinstance(entry, dict):
            slim = _slim_ngr(entry.get("non_goal_rates"))
            if slim:
                rates[eid] = slim
    return rates
