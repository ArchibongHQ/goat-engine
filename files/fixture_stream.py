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

Strict mode (F-340): iter_json_array / iter_json_object /
load_gate_events / load_slim_fixtures accept strict=False. The
default keeps the historical degrade-silently behaviour for existing
callers. strict=True instead raises ValueError on a truncated
element, trailing garbage after the closer, a missing closer, and
likewise on missing/empty/wrong-opener input, so a gate can fail
closed rather than treat a corrupt file as a short or empty one.

Slim index (F-340): write_slim_index / load_slim_index cache the
gate rows beside the events file, bound to the source by a streaming
sha256 in the manifest, so a checklist re-check loads the index
instead of re-parsing the whole events file (41-68s against a 120s
checklist timeout). A hash/size mismatch returns None and the caller
falls back to the streaming parse. Wired into the daily path F-341:
acquire.py writes it after the final events.json, run_checklist.py
consumes it and refreshes it on a miss, validate_board.py consumes
it; `python3 fixture_stream.py slim-index <events.json>` is the
standalone producer step. Every consumer is fallback-safe.
"""
import hashlib
import hmac
import json
import os
import re
import tempfile
from datetime import datetime, timezone

_CHUNK = 1 << 20
_OVERLAP = 8192
_ID_RE = re.compile(r'"eventId"\s*:\s*"([^"]+)"')
_STRING_END_RE = re.compile(r'["\\\x00-\x1f]')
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


def _check_trailing(f, rest, wrapper, path):
    """Strict trailing-garbage check after an array closer.

    `rest` is the already-buffered remainder; the rest of `f` is
    streamed in chunks so a huge tail is never held whole. A bare
    top-level array may be followed by whitespace only. A wrapper
    object ({"events": [...]}) may be followed by more object
    members and must end with the wrapper's closing brace."""
    first = None
    last = None

    def scan(text):
        nonlocal first, last
        for ch in text:
            if ch not in " \t\r\n":
                if first is None:
                    first = ch
                last = ch
                if not wrapper:
                    raise ValueError(
                        "trailing garbage after closer in %s" % path)

    scan(rest)
    while True:
        chunk = f.read(_CHUNK)
        if not chunk:
            break
        scan(chunk)
    if wrapper and (first not in (",", "}") or last != "}"):
        raise ValueError(
            "trailing garbage after wrapper array in %s" % path)


def _fallback_strict(f, dec, transform, wrapper, path):
    """Strict per-element parse; `f` is positioned just past '['."""
    rows = []
    buf = ""
    pos = 0
    eof = False

    def fill():
        nonlocal buf, pos, eof
        chunk = f.read(_CHUNK)
        if not chunk:
            eof = True
            return False
        buf = buf[pos:] + chunk
        pos = 0
        return True

    def skip_ws():
        nonlocal pos
        while True:
            while pos < len(buf) and buf[pos] in " \t\r\n":
                pos += 1
            if pos < len(buf) or eof or not fill():
                return

    def decode():
        nonlocal pos
        while True:
            try:
                item, end = dec.raw_decode(buf, pos)
                pos = end
                return item
            except ValueError as exc:
                if eof or not fill():
                    raise ValueError(
                        "truncated or invalid element in %s: %s"
                        % (path, exc)) from exc

    first = True
    while True:
        skip_ws()
        if pos >= len(buf):
            raise ValueError("missing ']' closer in %s" % path)
        if buf[pos] == "]":
            pos += 1
            _check_trailing(f, buf[pos:], wrapper, path)
            return rows
        if not first:
            if buf[pos] != ",":
                raise ValueError(
                    "expected ',' between elements in %s" % path)
            pos += 1
            skip_ws()
            if pos >= len(buf):
                raise ValueError("missing ']' closer in %s" % path)
            if buf[pos] == "]":
                raise ValueError("trailing ',' before ']' in %s" % path)
        item = decode()
        first = False
        if isinstance(item, dict):
            rows.append(transform(item) if transform else
                        {k: v for k, v in item.items()
                         if not isinstance(v, (dict, list))})
        if pos > _CHUNK:
            buf = buf[pos:]
            pos = 0


def _fallback(path, transform=None, strict=False):
    """Incremental per-element parse, scalar fields only.

    strict=True raises ValueError on truncated elements, trailing
    garbage after the array closer, a missing closer, and missing
    array structure; the default returns whatever parsed cleanly
    (or [] via the callers) exactly as before."""
    dec = json.JSONDecoder()
    rows = []
    with open(path, encoding="utf-8") as f:
        head = f.read(_CHUNK)
        if not head.strip():
            if strict:
                raise ValueError("empty fixture file: %s" % path)
            return []
        stripped = head.lstrip()
        offset = len(head) - len(stripped)
        wrapper = False
        if stripped.startswith("["):
            f.seek(offset + 1)
        elif stripped.startswith("{"):
            wrapper = True
            bracket = -1
            for key in ('"events"', '"fixtures"', '"verdicts"'):
                idx = head.find(key)
                if idx >= 0:
                    bracket = head.find("[", idx)
                    if bracket >= 0:
                        break
            if bracket < 0:
                if strict:
                    raise ValueError(
                        "no events/fixtures/verdicts array in %s" % path)
                return []
            f.seek(bracket + 1)
        else:
            if strict:
                raise ValueError(
                    "fixture file does not start with '[' or '{': %s"
                    % path)
            return []
        if strict:
            return _fallback_strict(f, dec, transform, wrapper, path)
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
                rows.append(transform(item) if transform else
                            {k: v for k, v in item.items()
                             if not isinstance(v, (dict, list))})
            if pos > _CHUNK:
                buf = buf[pos:]
                pos = 0
    return rows


def _load_slim_index_fast(path):
    """Scalar fixture rows from the slim index, or None to scan.

    19 Dec 2026 T-30 timeout: _scan regex-reads the whole events
    file (740 MB that day, ~19s idle, minutes under load) and the
    closing tick did it twice, once for the due list and once in
    maybe_finalize, outside the fetch deadline. The index beside
    the source already holds the rows. Trust it only when the
    manifest row count matches, the source size still matches the
    manifest, and the index is at least as new as the source, so
    a source rewritten after indexing falls back to the scan.
    Hashing the source to verify (load_slim_index) costs as much
    as the scan under load, so the gate path keeps the hash and
    this closing-tick path uses size plus mtime. Any problem
    returns None and the caller scans as before."""
    try:
        source = _resolve_source(path)
        index_path = _default_index_path(path)
        if os.path.getmtime(index_path) < os.path.getmtime(source):
            return None
        with open(index_path, encoding="utf-8") as f:
            payload = json.load(f)
        if not isinstance(payload, dict):
            return None
        manifest = payload.get("manifest")
        rows = payload.get("rows")
        if not isinstance(manifest, dict) or not isinstance(rows, list):
            return None
        if manifest.get("rows") != len(rows) or not rows:
            return None
        if manifest.get("source_size") != os.path.getsize(source):
            return None
        if not all(isinstance(row, dict) for row in rows):
            return None
        return [{k: v for k, v in row.items()
                 if not isinstance(v, (dict, list))} for row in rows]
    except (OSError, ValueError):
        return None


def load_slim_fixtures(path, strict=False):
    """Fixture file -> list of scalar-only fixture dicts. [] on error.

    strict=True bypasses the regex fast path (which cannot see
    truncation or trailing garbage) and raises ValueError on a
    truncated element, trailing garbage, a missing closer, or a
    missing/empty file instead of degrading to []."""
    if strict:
        try:
            return _fallback(path, strict=True)
        except OSError as exc:
            raise ValueError(
                "cannot read fixture file %s: %s" % (path, exc)) from exc
    indexed = _load_slim_index_fast(path)
    if indexed:
        return indexed
    try:
        rows = _scan(path)
        if rows:
            return rows
        return _fallback(path)
    except (OSError, ValueError):
        return []


def _gate_row(item):
    """Slim event row for checklist/validator (F-339).

    Keeps exactly what the gates read: identity, market NAMES (family
    coverage + inventory presence), statscoverage, and half/H2H
    presence. Outcomes/odds payloads are dropped per fixture, so peak
    memory is bounded by the largest single fixture, not the file.
    """
    row = {k: v for k, v in item.items()
           if not isinstance(v, (dict, list))}
    markets = ((item.get("odds") or {}).get("markets") or [])
    row["odds"] = {"markets": [
        {"name": m.get("name")} for m in markets if isinstance(m, dict)]}
    if isinstance(item.get("statscoverage"), dict):
        row["statscoverage"] = item["statscoverage"]
    # Weather proof is small and the producer-health gate reads it
    # from these slim rows. Dropping it made weather read zero in
    # the checklist even when acquisition had fetched it.
    weather = ((item.get("external") or {}).get("weather")
               or item.get("weather") or {})
    if isinstance(weather, dict) and weather:
        row["weather"] = {
            "value": bool(weather.get("value")),
            "error": weather.get("error"),
            "source": weather.get("source"),
            "status": weather.get("status"),
        }
    stats = item.get("stats") or {}
    if isinstance(stats, dict) and stats:
        slim_stats = {}
        for key in ("stats_season_goals", "stats_season_fixtures"):
            if stats.get(key):
                slim_stats[key] = True
        h2h = []
        for rec in stats.get("h2h") or []:
            if isinstance(rec, dict):
                ms = (rec.get("data") or {}).get("matches")
                if isinstance(ms, list):
                    h2h.append({"data": {"matches": [1] * len(ms)}})
            elif isinstance(rec, list):
                h2h.append([1] * len(rec))
        if h2h:
            slim_stats["h2h"] = h2h
        row["stats"] = slim_stats
    return row


def load_gate_events(path, strict=False):
    """Events file -> slim gate rows, streamed per fixture. [] on error.

    strict=True raises ValueError on a truncated element, trailing
    garbage after the closer, a missing closer, or a missing/empty
    file, so a gate fails closed on a corrupt events file instead
    of reading it as empty."""
    if strict:
        try:
            return _fallback(path, transform=_gate_row, strict=True)
        except OSError as exc:
            raise ValueError(
                "cannot read events file %s: %s" % (path, exc)) from exc
    try:
        return _fallback(path, transform=_gate_row)
    except (OSError, ValueError):
        return []


def _load_transformed_strict(path, transform):
    """Strict streamed events parse, wrapper object included.

    The wrapper is parsed member by member, never searched for a
    key substring, so garbage members, trailing commas, a nested
    object where the events list belongs, non-object rows and
    trailing garbage all refuse. A few exotic shapes refuse here
    where a whole-file parse accepted them, such as nesting past
    the depth cap, a row past the row cap, or a duplicate events
    key whose first list is malformed. Every such difference
    fails closed. An empty events list beside a fixtures list
    yields the fixtures rows, matching the old whole-load
    choice. Wrapper members other than the events lists are
    skipped by scanning, never built, so a huge member cannot
    recreate the whole-load peak. Peak memory is the largest
    single fixture plus the transformed rows.
    """
    dec = json.JSONDecoder()
    with open(path, encoding="utf-8") as handle:
        buf = ""
        pos = 0
        eof = False

        def fill():
            nonlocal buf, pos, eof
            chunk = handle.read(_CHUNK)
            if not chunk:
                eof = True
                return False
            buf = buf[pos:] + chunk
            pos = 0
            return True

        def peek():
            while pos >= len(buf) and not eof:
                if not fill():
                    break
            return buf[pos] if pos < len(buf) else ""

        def skip_ws():
            nonlocal pos
            while True:
                while pos < len(buf) and buf[pos] in " \t\r\n":
                    pos += 1
                if pos < len(buf) or eof or not fill():
                    return

        def decode():
            nonlocal pos
            while True:
                try:
                    value, end = dec.raw_decode(buf, pos)
                except RecursionError:
                    raise ValueError(
                        "value nested too deep in %s" % path)
                except ValueError:
                    # A parse error may mean truncation, so fill
                    # and retry, but only to a named row cap. A
                    # malformed early row in a huge file then
                    # refuses with bounded memory instead of
                    # buffering the whole remainder. The cap is
                    # far above any real fixture row.
                    if len(buf) - pos > (32 << 20):
                        raise ValueError(
                            "events row malformed or over the "
                            "32 MB row cap in %s" % path)
                    if eof or not fill():
                        raise ValueError(
                            "truncated or invalid value in %s"
                            % path)
                    continue
                # A scalar ending at the buffer edge may continue
                # in the next chunk, so refill and decode again.
                if end == len(buf) and not eof and (
                        isinstance(value, (int, float, bool))
                        or value is None):
                    if len(buf) - pos > (32 << 20):
                        raise ValueError(
                            "events row malformed or over the "
                            "32 MB row cap in %s" % path)
                    if fill():
                        continue
                pos = end
                if pos > _CHUNK:
                    buf_trim()
                return value

        def buf_trim():
            nonlocal buf, pos
            buf = buf[pos:]
            pos = 0

        def expect(char):
            nonlocal pos
            skip_ws()
            if peek() != char:
                raise ValueError(
                    "expected %r in %s" % (char, path))
            pos += 1

        def advance():
            nonlocal pos
            char = peek()
            if char:
                pos += 1
                if pos > _CHUNK:
                    buf_trim()
            return char

        def advance_bulk(count):
            nonlocal pos
            pos += count
            if pos > _CHUNK:
                buf_trim()

        def scan_string(keep=0):
            """Scan one JSON string, keeping at most keep chars.

            Returns the kept text, or None when the string is
            longer than keep. Escapes and control characters are
            validated, so a malformed string refuses by name
            instead of being skipped past.
            """
            expect('"')
            kept = []
            total = 0
            while True:
                # Bulk-consume plain text up to the next quote,
                # escape or control character, so skipping a
                # large string is not a character loop.
                # Search from pos in place: slicing the buffer
                # remainder per segment made many small strings
                # or dense escapes quadratic in buffer size.
                match = _STRING_END_RE.search(buf, pos)
                if match is None:
                    segment_len = len(buf) - pos
                    if segment_len:
                        total += segment_len
                        if total <= keep:
                            kept.append(buf[pos:])
                        advance_bulk(segment_len)
                    if eof or not fill():
                        raise ValueError(
                            "truncated string in %s" % path)
                    continue
                plain = match.start() - pos
                if plain:
                    total += plain
                    if total <= keep:
                        kept.append(buf[pos:match.start()])
                    advance_bulk(plain)
                char = advance()
                if not char:
                    raise ValueError(
                        "truncated string in %s" % path)
                if char == '"':
                    return "".join(kept) if total <= keep \
                        else None
                if char == "\\":
                    esc = advance()
                    if esc == "u":
                        digits = "".join(
                            advance() for _ in range(4))
                        if len(digits) < 4 or any(
                                c not in "0123456789abcdefABCDEF"
                                for c in digits):
                            raise ValueError(
                                "invalid string escape in %s"
                                % path)
                        char = chr(int(digits, 16))
                    elif esc in '"\\/bfnrt':
                        char = {'"': '"', "\\": "\\", "/": "/",
                                "b": "\b", "f": "\f", "n": "\n",
                                "r": "\r", "t": "\t"}[esc]
                    else:
                        raise ValueError(
                            "invalid string escape in %s" % path)
                elif ord(char) < 0x20:
                    raise ValueError(
                        "control character in string in %s"
                        % path)
                total += 1
                if total <= keep:
                    kept.append(char)

        def skip_value(depth=0):
            """Skip one JSON value without building it.

            Structure is validated member by member, so garbage
            inside a skipped member refuses exactly as a parsed
            member would. Depth is capped, so hostile nesting
            refuses by name instead of exhausting the stack.
            """
            if depth > 200:
                raise ValueError(
                    "value nested too deep in %s" % path)
            skip_ws()
            char = peek()
            if char == '"':
                scan_string()
                return
            if char == "{":
                advance()
                skip_ws()
                if peek() == "}":
                    advance()
                    return
                while True:
                    skip_ws()
                    if peek() != '"':
                        raise ValueError(
                            "object key is not a string in %s"
                            % path)
                    scan_string()
                    expect(":")
                    skip_value(depth + 1)
                    skip_ws()
                    char = peek()
                    if char == ",":
                        advance()
                        continue
                    if char == "}":
                        advance()
                        return
                    raise ValueError(
                        "expected ',' or '}' in %s" % path)
            if char == "[":
                advance()
                skip_ws()
                if peek() == "]":
                    advance()
                    return
                while True:
                    skip_value(depth + 1)
                    skip_ws()
                    char = peek()
                    if char == ",":
                        advance()
                        continue
                    if char == "]":
                        advance()
                        return
                    raise ValueError(
                        "expected ',' or ']' in %s" % path)
            token = []
            while True:
                char = peek()
                if char and char in \
                        "-+0123456789.eEtruefalsnNaInfinity":
                    token.append(advance())
                    if len(token) > 1024:
                        raise ValueError(
                            "oversized scalar in %s" % path)
                    continue
                break
            text = "".join(token)
            try:
                value = json.loads(text)
            except ValueError:
                raise ValueError(
                    "invalid value %r in %s" % (text, path))
            if isinstance(value, (dict, list, str)):
                raise ValueError(
                    "invalid value %r in %s" % (text, path))

        def parse_rows():
            """Transformed rows from one events array."""
            expect("[")
            rows = []
            skip_ws()
            if peek() == "]":
                expect("]")
                return rows
            while True:
                skip_ws()
                item = decode()
                if not isinstance(item, dict):
                    raise ValueError(
                        "events row is not an object in %s" % path)
                rows.append(transform(item))
                skip_ws()
                char = peek()
                if char == ",":
                    expect(",")
                    continue
                if char == "]":
                    expect("]")
                    return rows
                raise ValueError(
                    "expected ',' or ']' in %s" % path)

        def finish():
            skip_ws()
            if peek() != "":
                raise ValueError(
                    "trailing garbage after events in %s" % path)

        skip_ws()
        char = peek()
        if char == "[":
            rows = parse_rows()
            finish()
            return rows
        if char != "{":
            raise ValueError(
                "events file does not start with '[' or '{': %s"
                % path)
        expect("{")
        by_key = {}
        skip_ws()
        if peek() == "}":
            expect("}")
            finish()
            return []
        while True:
            skip_ws()
            if peek() != '"':
                raise ValueError(
                    "wrapper key is not a string in %s" % path)
            key = scan_string(keep=64)
            expect(":")
            skip_ws()
            if key in ("events", "fixtures"):
                if peek() == "[":
                    by_key[key] = parse_rows()
                elif peek() == "{":
                    raise ValueError(
                        "wrapper %r is not a list in %s"
                        % (key, path))
                else:
                    # A falsy scalar list falls back exactly as
                    # the old whole-load choice fell back. A
                    # truthy non-list refuses by name.
                    value = decode()
                    if value:
                        raise ValueError(
                            "wrapper %r is not a list in %s"
                            % (key, path))
                    by_key[key] = []
            else:
                skip_value()
            skip_ws()
            char = peek()
            if char == ",":
                expect(",")
                continue
            if char == "}":
                expect("}")
                break
            raise ValueError(
                "expected ',' or '}' in %s" % path)
        finish()
        return by_key.get("events") or by_key.get("fixtures") \
            or []


def load_transformed_events(path, transform, strict=True):
    """Events file -> one transformed row per fixture, streamed.

    Inputs: events file path (bare array or events/fixtures
    wrapper), a per-fixture transform, and strict mode. Outputs:
    the transformed rows in file order. Peak memory is bounded by
    the largest single fixture plus the transformed rows, never
    the whole file, so a full day events file far larger than any
    whole-load cap still reads. Failure: strict mode raises
    ValueError naming a truncated or malformed file, wrapper
    included, instead of returning a short list a gate could
    mistake for the whole day; non-strict returns whatever
    parsed.
    """
    if strict:
        try:
            return _load_transformed_strict(path, transform)
        except OSError as exc:
            raise ValueError(
                "cannot read events file %s: %s" % (path, exc)) \
                from exc
    try:
        return _fallback(path, transform=transform)
    except (OSError, ValueError):
        return []


def _default_index_path(events_path):
    return os.fspath(events_path) + ".slim.json"


def _resolve_source(events_path):
    """Actual source file: the path itself, else its .gz sibling."""
    path = os.fspath(events_path)
    if os.path.exists(path):
        return path
    if os.path.exists(path + ".gz"):
        return path + ".gz"
    return path


def _hash_file(path):
    """(sha256 hexdigest, size) streamed in chunks, never whole-file."""
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def write_slim_index(events_path, index_path=None):
    """Write gate rows + manifest beside the events file; return manifest.

    The index is {"manifest": {...}, "rows": [...]} where rows are
    exactly the load_gate_events transform and the manifest binds
    them to the source: source_sha256 (streaming hash), source_size,
    rows (count) and generated_at (UTC ISO-8601). The source is
    parsed strictly and re-hashed afterwards, so a corrupt or
    concurrently-changing source raises instead of blessing a stale
    or partial index. The write is atomic (temp file in the same
    directory, fsync, os.replace)."""
    events_path = os.fspath(events_path)
    index_path = (os.fspath(index_path) if index_path is not None
                  else _default_index_path(events_path))
    source = _resolve_source(events_path)
    sha256, size = _hash_file(source)
    if source.endswith(".gz") and source != events_path:
        rows = [_gate_row(item)
                for item in iter_json_array(events_path, strict=True)
                if isinstance(item, dict)]
    else:
        rows = load_gate_events(events_path, strict=True)
    sha256_after, size_after = _hash_file(source)
    if (sha256_after, size_after) != (sha256, size):
        raise ValueError(
            "events file changed while indexing: %s" % events_path)
    manifest = {
        "version": 2,
        "source_sha256": sha256,
        "source_size": size,
        "rows": len(rows),
        "generated_at": datetime.now(timezone.utc)
        .isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    payload = {"manifest": manifest, "rows": rows}
    directory = os.path.dirname(os.path.abspath(index_path))
    fd, tmp_path = tempfile.mkstemp(
        dir=directory, prefix=".slim-index-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False,
                      separators=(",", ":"))
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, index_path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    return dict(manifest, index_path=index_path)


def load_slim_index(events_path, index_path=None):
    """Gate rows from the slim index, or None to fall back to parsing.

    Returns None (never raises) when the index or source is missing
    or corrupt, when the manifest does not describe the rows, or
    when the source size/sha256 no longer matches the manifest --
    the caller then streams the events file as before."""
    events_path = os.fspath(events_path)
    index_path = (os.fspath(index_path) if index_path is not None
                  else _default_index_path(events_path))
    source = _resolve_source(events_path)
    try:
        with open(index_path, encoding="utf-8") as f:
            payload = json.load(f)
        if not isinstance(payload, dict):
            return None
        manifest = payload.get("manifest")
        rows = payload.get("rows")
        if not isinstance(manifest, dict) or not isinstance(rows, list):
            return None
        if manifest.get("version") != 2:
            return None
        if manifest.get("rows") != len(rows):
            return None
        if not all(isinstance(row, dict) for row in rows):
            return None
        expected_sha = manifest.get("source_sha256")
        expected_size = manifest.get("source_size")
        if not isinstance(expected_sha, str) \
                or not isinstance(expected_size, int):
            return None
        if os.path.getsize(source) != expected_size:
            return None
        sha256, size = _hash_file(source)
        if size != expected_size:
            return None
        if not hmac.compare_digest(sha256, expected_sha):
            return None
        return rows
    except (OSError, ValueError):
        return None


def ensure_slim_index(events_path, index_path=None):
    """Best-effort producer step: write/refresh the slim index.

    Returns the manifest, or None when the source is missing/corrupt
    or the write fails. Never raises: the index is a cache bound to
    the source by sha256, so a failed refresh only means consumers
    stream-parse as before (F-341 daily wiring)."""
    try:
        return write_slim_index(events_path, index_path)
    except (OSError, ValueError):
        return None


def load_gate_events_cached(events_path, refresh_index=False):
    """(gate rows, source) preferring the sha256-bound slim index.

    source is "slim_index" on a verified index hit, else "stream"
    after the streaming parse. Any index problem (missing, corrupt,
    stale hash after a later events.json rewrite) falls back to the
    stream, so wiring the index in can never serve stale rows or
    fail a gate that streaming would have passed. With
    refresh_index=True a stream parse also rewrites the index
    best-effort, so the next consumer (the validator subprocess the
    checklist spawns, checklist re-runs) hits the index instead of
    re-parsing 41-68s of events.json against the 120s timeout."""
    rows = load_slim_index(events_path)
    if rows:
        return rows, "slim_index"
    rows = load_gate_events(events_path)
    if rows and refresh_index:
        ensure_slim_index(events_path)
    return rows, "stream"


def _open_maybe_gz(path):
    import gzip
    import os
    if os.path.exists(path):
        return open(path, encoding="utf-8")
    if os.path.exists(path + ".gz"):
        return gzip.open(path + ".gz", "rt", encoding="utf-8")
    return None


def _iter_container(path, opener, strict=False):
    """Incrementally yield (key, value) from a top-level JSON array
    (key=None) or object (key=str), one element at a time. Peak
    memory is bounded by the largest single element, never the
    whole file (F-337: corners shadows whole-loaded 774MB
    events.json + 75MB enrichment and OOM-killed, banking no
    shadow day). Missing/corrupt input yields nothing, unless
    strict=True, which raises ValueError on a truncated element,
    trailing garbage after the closer, a missing closer, or
    missing/empty/wrong-opener input (after yielding any elements
    that parsed cleanly before the defect)."""
    path = os.fspath(path)
    fh = _open_maybe_gz(path)
    if fh is None:
        if strict:
            raise ValueError("missing file: %s" % path)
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

        def skip_ws():
            nonlocal pos
            while True:
                while pos < len(buf) and buf[pos] in " \t\r\n":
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

        closer = "]" if opener == "[" else "}"
        try:
            if strict:
                skip_ws()
                if pos >= len(buf):
                    raise ValueError(
                        "empty file, missing '%s' opener: %s"
                        % (opener, path))
                if buf[pos] != opener:
                    raise ValueError(
                        "expected '%s' opener in %s" % (opener, path))
                pos += 1
                first = True
                while True:
                    skip_ws()
                    if pos >= len(buf):
                        raise ValueError(
                            "missing '%s' closer in %s" % (closer, path))
                    if buf[pos] == closer:
                        pos += 1
                        _check_trailing(fh, buf[pos:], False, path)
                        return
                    if not first:
                        if buf[pos] != ",":
                            raise ValueError(
                                "expected ',' between elements in %s"
                                % path)
                        pos += 1
                        skip_ws()
                        if pos >= len(buf):
                            raise ValueError(
                                "missing '%s' closer in %s"
                                % (closer, path))
                        if buf[pos] == closer:
                            raise ValueError(
                                "trailing ',' before '%s' in %s"
                                % (closer, path))
                    if opener == "{":
                        key = decode()
                        if not isinstance(key, str):
                            raise ValueError(
                                "object key is not a string in %s" % path)
                        skip_ws()
                        if pos >= len(buf) or buf[pos] != ":":
                            raise ValueError(
                                "expected ':' after object key in %s"
                                % path)
                        pos += 1
                        skip_ws()
                        if pos >= len(buf):
                            raise ValueError(
                                "truncated element in %s" % path)
                        yield key, decode()
                    else:
                        yield None, decode()
                    first = False
                    if pos > _CHUNK:
                        buf = buf[pos:]
                        pos = 0
            skip_ws_commas()
            if pos >= len(buf) or buf[pos] != opener:
                return
            pos += 1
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
        except (OSError, ValueError, EOFError) as exc:
            if strict:
                if isinstance(exc, ValueError) and str(exc).startswith(
                        ("missing", "trailing", "expected", "empty",
                         "object key", "truncated")):
                    raise
                raise ValueError(
                    "truncated or invalid element in %s: %s"
                    % (path, exc)) from exc
            return


def iter_json_array(path, strict=False):
    """Yield elements of a top-level JSON array file one at a time
    (events.json shape; .gz sibling honoured). strict=True raises
    ValueError on a truncated element, trailing garbage after ']',
    or a missing ']' instead of silently stopping."""
    for _key, value in _iter_container(path, "[", strict=strict):
        yield value


def iter_json_object(path, strict=False):
    """Yield (key, value) of a top-level JSON object file one entry
    at a time (enrichment_v2.json shape; .gz sibling honoured).
    strict=True raises ValueError on a truncated element, trailing
    garbage after '}', or a missing '}' instead of silently
    stopping."""
    yield from _iter_container(path, "{", strict=strict)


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


def _main(argv=None):
    """Producer CLI for the daily cron path (F-341).

    slim-index <events.json>: write/refresh events.json.slim.json;
    prints the manifest as JSON, exit 0. A missing/corrupt source
    exits 2 naming the failure -- the caller logs it and continues,
    consumers stream-parse as before.
    check <events.json>: exit 0 only when a verified slim index is
    in place for the current source bytes, else exit 1."""
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2 or argv[0] not in ("slim-index", "check"):
        print("usage: fixture_stream.py slim-index|check <events.json>",
              file=sys.stderr)
        return 2
    command, events_path = argv
    if command == "check":
        rows = load_slim_index(events_path)
        if rows:
            print("slim index verified: %d gate rows for %s"
                  % (len(rows), events_path))
            return 0
        print("no verified slim index for %s (consumers stream-parse)"
              % events_path)
        return 1
    manifest = ensure_slim_index(events_path)
    if manifest is None:
        print("slim index NOT written for %s: source missing/corrupt "
              "or write failed; consumers stream-parse" % events_path,
              file=sys.stderr)
        return 2
    print(json.dumps(manifest, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
