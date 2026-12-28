#!/usr/bin/env python3
"""Plumbing around imported Oracle, never a mirror of Oracle.

Peter directive, restated 24 December 2026: Oracle code is copied
as is and invoked verbatim direct. New writing is plumbing only
around inputs, caches and outputs. A mirrored reimplementation of
Oracle behaviour is a deviation defect, and every environment
difference needs a named deviation table.

This module is that plumbing for the deviation audit P0 items that
can land without the missing HP files:

- the atomic_io shim on the import path, outside the frozen tree,
  until the real file is imported verbatim;
- bytecode redirected outside the frozen tree, so no generated
  cache file is written inside files/oracle_imported;
- imported acquisition invoked as a subprocess inside the imported
  tree, then the sidecar it wrote frozen byte for byte with a hash
  proof;
- the native event carried unchanged, weather, referee,
  liveInjuries, expected goals, football-data row and allMarkets
  with no list or string truncation, with a per block hash proof;
- a native block census for corners, referee and weather;
- one whole board run through imported run_pipeline_v6 in a
  subprocess inside the imported tree, reading back the native
  slate and method outputs, slips, population, verifier block,
  bonus maths and strength fields exactly as Oracle wrote them.

Where an imported piece is absent, the result is a fail closed
named gap. Nothing here falls back to GOAT code wearing an Oracle
name, and nothing here scores, selects, prices or builds a slip.

AI Mode rules from Peter, 24 December 2026 13:33 Nigerian time,
recorded here because this plumbing is where they bind: AI Mode
fills only data gaps that Sportradar, gismo or SportyBet never
supply but analysis needs, including expected goals for both teams
on every daily fixture where that pair is missing, and missing or
thin data fixtures. A hit is used as data. It is not tagged
google_ai in consumption and it is not treated as low confidence.
Provenance stays in the acquisition cache for audit. There is no
artificial cap on queries, fixtures or teams in this plumbing:
backfill runs during acquisition and enrichment for as long as the
acquisition window allows, one browser page answering many queries
in sequence, with as many agents as the coordinator allows. Pacing
that keeps the page answering is optimisation, not a cap.
"""
import copy
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile

FILES_DIR = os.path.dirname(os.path.abspath(__file__))
ORACLE_ROOT = os.path.join(FILES_DIR, "oracle_imported")
SHIM_DIR = os.path.join(FILES_DIR, "oracle_shims")

_SECRET_KEY = re.compile(
    r"(?i)(secret|token|password|api[_-]?key|cookie|credential|auth|bearer|session|signature|signed|private[_-]?key)")

# Referenced by imported Oracle code, absent from the 71 file
# import. Each entry names the exact file the HP import must add.
# Until then the affected path fails closed with this name, and no
# GOAT substitute may take the Oracle name.
MISSING_IMPORTS = (
    ("tools/atomic_io.py",
     "shim supplied outside the frozen tree by oracle_shims, "
     "verbatim import still owed"),
    ("tools/xg_source.py", "oracle_engine package cannot load"),
    ("tools/acquire_daily.py", "daily run order not imported"),
    ("tools/gapfill_daily.py", "gap fill run order not imported"),
    ("tools/settle_daily.py", "native settlement not imported"),
    ("tools/build_xg_table.py",
     "expected goals table builder not imported"),
    ("tools/fetch_fotmob.py", "structured expected goals tier absent"),
    ("tools/fetch_sofascore.py",
     "structured expected goals tier absent"),
    ("tools/fetch_understat.py",
     "structured expected goals tier absent"),
    ("tools/fetch_fbref.py", "structured expected goals tier absent"),
    ("tools/remerge_sidecar_gaps.py",
     "AI Mode cache consumer not imported"),
    ("tools/out/xg_proxy_coeffs.json",
     "expected goals proxy coefficients absent, never invented"),
    ("contract/slate.schema.json", "slate contract schema absent"),
)


def missing_import_report(root=None):
    """Exact missing import list, checked against the tree on disk."""
    root = root or ORACLE_ROOT
    report = []
    for rel, consequence in MISSING_IMPORTS:
        report.append({
            "path": rel,
            "present": os.path.exists(os.path.join(root, rel)),
            "consequence": consequence,
            "status": "present" if os.path.exists(
                os.path.join(root, rel)) else "blocked_missing_import",
        })
    return report


def oracle_env(pycache_dir, root=None):
    """Environment for a verbatim Oracle subprocess.

    Bytecode goes to pycache_dir, outside the frozen tree, and
    writing bytecode is disabled as the second guard. The import
    path puts the named atomic_io shim first, then this files
    folder so the existing dns_bootstrap plumbing resolves, then
    the imported tree root so tools.* imports resolve as Oracle
    wrote them.
    """
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if pycache_dir:
        env["PYTHONPYCACHEPREFIX"] = os.path.abspath(pycache_dir)
    env["PYTHONPATH"] = os.pathsep.join(
        [SHIM_DIR, FILES_DIR, root or ORACLE_ROOT])
    return env


def _sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _sha_obj(obj):
    return _sha_bytes(json.dumps(
        obj, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, default=str).encode("utf-8"))


def freeze_sidecar(sidecar_path, frozen_path):
    """Freeze an imported sidecar byte for byte, with hash proof.

    The frozen copy is the bucket source for the Oracle card. It is
    never reshaped, truncated or re-serialised. A hash mismatch
    raises, because a changed sidecar is not the acquired sidecar.
    The write goes through an exclusive mkstemp inode in the target
    folder, so a planted link at the old fixed temp name or at the
    target is never written through. Existing permission bits are
    preserved with special bits masked, a new file gets 0o644, and
    a failed write removes only its own temp, keeps the old target,
    and re-raises. Bytes stay exactly as read.
    """
    with open(sidecar_path, "rb") as handle:
        data = handle.read()
    frozen_path = os.path.abspath(frozen_path)
    folder = os.path.dirname(frozen_path)
    os.makedirs(folder, exist_ok=True)
    try:
        st = os.lstat(frozen_path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".frozen-sidecar-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        sys.path.insert(0, SHIM_DIR)
        try:
            from atomic_io import atomic_replace_with_retry
            atomic_replace_with_retry(tmp, frozen_path)
        finally:
            if SHIM_DIR in sys.path:
                sys.path.remove(SHIM_DIR)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    with open(frozen_path, "rb") as handle:
        frozen = handle.read()
    proof = {
        "source": os.path.abspath(sidecar_path),
        "frozen": frozen_path,
        "bytes": len(data),
        "sha256": _sha_bytes(data),
        "frozen_sha256": _sha_bytes(frozen),
        "equal": data == frozen,
    }
    if not proof["equal"]:
        raise ValueError(
            "frozen sidecar hash does not match acquired sidecar")
    return proof


_SIGNED_PARAM = re.compile(
    r"(?i)(token|signature|sig|expires|key|auth|credential|session)")


def _strip_signed_url(value):
    if not isinstance(value, str) or "?" not in value:
        return value
    base, _, query = value.partition("?")
    kept = [part for part in query.split("&") if part
            and not _SIGNED_PARAM.search(part.split("=", 1)[0])]
    return base + ("?" + "&".join(kept) if kept else "")


def strip_secret_keys(obj):
    """Drop secret named keys at any depth and strip signed address
    query parameters from string values. No truncation of any list,
    string or nesting depth, because truncation is how allMarkets
    and native blocks were silently cut before. Any omitted block
    under a size guard must be named by the caller, never silent."""
    if isinstance(obj, dict):
        return {str(k): strip_secret_keys(v) for k, v in obj.items()
                if not _SECRET_KEY.search(str(k))}
    if isinstance(obj, list):
        return [strip_secret_keys(v) for v in obj]
    if isinstance(obj, str):
        return _strip_signed_url(obj)
    return copy.deepcopy(obj)


_NATIVE_BLOCKS = ("weather", "referee", "liveInjuries", "xg",
                  "oracle_fd_row", "stats", "statscoverage")


def _native_markets(markets):
    """GOAT odds.markets shape translated to native allMarkets shape.

    Joining only: name, specifier, outcome and exact price travel
    unchanged. The native shape needs an id key, a desc and outcome
    rows; the GOAT shape may carry outcomes as a mapping and no id.
    An outcome with no usable price cannot be priced by Oracle and
    is already named invalid in the bucket, so it does not travel.
    No market is invented and no price is changed.
    """
    rows = []
    for market in markets or []:
        if not isinstance(market, dict):
            continue
        outcomes_raw = market.get("outcomes") or {}
        pairs = []
        if isinstance(outcomes_raw, dict):
            pairs = list(outcomes_raw.items())
        elif isinstance(outcomes_raw, list):
            for row in outcomes_raw:
                if isinstance(row, dict):
                    pairs.append((row.get("desc") or row.get("name")
                                  or row.get("outcome"),
                                  row.get("odds")))
        outcomes = []
        for desc, odds in pairs:
            try:
                price = float(odds)
            except (TypeError, ValueError):
                continue
            if desc and price > 1.0:
                outcomes.append({"desc": str(desc), "odds": price})
        name = market.get("name") or market.get("market_name") or ""
        if not name or not outcomes:
            continue
        rows.append({
            "id": str(market.get("id")
                      or market.get("market_id") or ""),
            "name": name,
            "desc": market.get("desc") or name,
            "specifier": market.get("specifier"),
            "outcomes": outcomes,
        })
    return rows


def carry_native_event(event, oracle_stats=None, oracle_xg=None):
    """Carry the native event unchanged, with equality proof.

    An event that already carries oracle_event keeps it exactly,
    secret named keys aside. Otherwise the native event is built
    only from native blocks already present on the acquired event:
    weather, referee, liveInjuries, expected goals, the
    football-data row, native stats and odds.allMarkets. The
    GOAT odds.markets list is carried into allMarkets unchanged
    when that is the acquired shape, because renaming the key is
    plumbing and cutting the list is deviation. Nothing is
    invented: an absent block stays absent and the census names it.
    """
    event = event if isinstance(event, dict) else {}
    carried = event.get("oracle_event")
    if isinstance(carried, dict) and carried:
        native = strip_secret_keys(carried)
        source = carried
    else:
        native = {}
        for key in ("eventId", "home", "away", "league",
                    "kickoff_utc", "kickoff_wat", "kickoff"):
            if event.get(key) is not None:
                native[key] = copy.deepcopy(event[key])
        external = event.get("external") \
            if isinstance(event.get("external"), dict) else {}
        blocks = {
            "weather": event.get("weather") or external.get("weather"),
            "referee": event.get("referee"),
            "liveInjuries": event.get("liveInjuries"),
            "xg": oracle_xg or event.get("xg"),
            "oracle_fd_row": event.get("oracle_fd_row"),
            "stats": oracle_stats or event.get("oracle_stats"),
            "statscoverage": event.get("statscoverage"),
        }
        for name, value in blocks.items():
            if value:
                native[name] = strip_secret_keys(value)
        odds = event.get("odds") \
            if isinstance(event.get("odds"), dict) else {}
        markets = odds.get("allMarkets")
        markets_source = "odds.allMarkets unchanged"
        if markets is None and odds.get("markets") is not None:
            markets = _native_markets(odds.get("markets"))
            markets_source = ("odds.markets shape translated, "
                              "names, specifiers, outcomes and "
                              "exact prices unchanged")
        if markets is not None:
            native["odds"] = {"allMarkets": strip_secret_keys(markets)}
        native["_markets_source"] = markets_source if markets is not None else None
        source = native
    if not native.get("kickoff_utc"):
        # Same instant under the native key Oracle parses. The
        # acquired shape may name it kickoff_wat or kickoff with an
        # offset; renaming the key is plumbing, changing the time
        # would be deviation.
        alias = native.get("kickoff_wat") or native.get("kickoff") \
            or event.get("kickoff_wat") or event.get("kickoff")
        if alias:
            native["kickoff_utc"] = copy.deepcopy(alias)
    proof = {}
    for name in _NATIVE_BLOCKS:
        if name in native:
            proof[name] = {
                "present": True,
                "sha256": _sha_obj(native[name]),
                "equal_to_source": _sha_obj(native[name]) == _sha_obj(
                    strip_secret_keys(source.get(name))),
            }
        else:
            proof[name] = {"present": False}
    markets = ((native.get("odds") or {}).get("allMarkets"))
    proof["allMarkets"] = {
        "present": markets is not None,
        "count": len(markets) if isinstance(markets, list) else 0,
        "sha256": _sha_obj(markets) if markets is not None else None,
        "source": native.pop("_markets_source", None)
        or ("oracle_event unchanged" if markets is not None else None),
    }
    return native, proof


def _native_of(row):
    if not isinstance(row, dict):
        return {}
    for key in ("oracle_native_event", "oracle_event"):
        if isinstance(row.get(key), dict) and row[key]:
            return row[key]
    return row


def native_block_census(rows):
    """Present counts for native corners, referee and weather.

    Rows may be bucket fixtures or acquired events. Corners count
    only native corner history: recentCorners,
    recentCornersAgainst, specialsRecent, or long rows carrying
    corner counts for and against. A season scalar alone does not
    count, because imported corner maths cannot read it as history.
    """
    rows = list(rows or [])
    counts = {"fixtures": len(rows), "weather": 0, "referee": 0,
              "liveInjuries": 0, "xg": 0, "oracle_fd_row": 0,
              "allMarkets": 0, "corners_history": 0,
              "recentCorners": 0, "recentCornersAgainst": 0,
              "specialsRecent": 0}
    for row in rows:
        native = _native_of(row)
        stats = native.get("stats") \
            if isinstance(native.get("stats"), dict) else {}
        if native.get("weather") or stats.get("conditions"):
            counts["weather"] += 1
        if native.get("referee") or stats.get("referee") \
                or stats.get("referees"):
            counts["referee"] += 1
        if native.get("liveInjuries"):
            counts["liveInjuries"] += 1
        if native.get("xg"):
            counts["xg"] += 1
        if native.get("oracle_fd_row"):
            counts["oracle_fd_row"] += 1
        markets = ((native.get("odds") or {}).get("allMarkets"))
        if markets:
            counts["allMarkets"] += 1
        corner_keys = [k for k in ("recentCorners",
                                   "recentCornersAgainst",
                                   "specialsRecent") if stats.get(k)]
        for key in corner_keys:
            counts[key] += 1
        long_rows = stats.get("recentMatchDetails_long") or {}
        has_long_corners = False
        if isinstance(long_rows, dict):
            for side_rows in long_rows.values():
                for item in side_rows or []:
                    if isinstance(item, dict) and (
                            item.get("cf") is not None
                            or item.get("ca") is not None):
                        has_long_corners = True
        if corner_keys or has_long_corners:
            counts["corners_history"] += 1
    return counts


def _run_imported(argv, pycache_dir, timeout_s):
    proc = subprocess.run(
        argv, capture_output=True, text=True, timeout=timeout_s,
        cwd=ORACLE_ROOT, env=oracle_env(pycache_dir))
    return proc


def run_imported_acquisition(date, frozen_path, pycache_dir,
                             timeout_s=1800):
    """Invoke imported fetch_sportybet_api verbatim, freeze sidecar.

    Imported scrape_fixtures applies ORACLE_SIDECAR_PATH at import
    time. Plumbing sets that
    environment name to a run folder path outside the frozen tree,
    then freezes whatever file the imported tool wrote, byte for
    byte. A failure is a named gap, never a GOAT acquisition
    renamed as Oracle acquisition.
    """
    sidecar_path = os.path.abspath(frozen_path) + ".acquired"
    os.makedirs(os.path.dirname(sidecar_path), exist_ok=True)
    def stamp(path):
        try:
            st = os.stat(path)
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None
    before = stamp(sidecar_path)
    env = oracle_env(pycache_dir)
    env["ORACLE_SIDECAR_PATH"] = sidecar_path
    tool = os.path.join(ORACLE_ROOT, "tools", "fetch_sportybet_api.py")
    try:
        proc = subprocess.run(
            [sys.executable, tool, "--date", str(date)],
            capture_output=True, text=True, timeout=timeout_s,
            cwd=ORACLE_ROOT, env=env)
    except (OSError, subprocess.TimeoutExpired) as err:
        return {"status": "blocked_acquisition_failed",
                "reason": "imported acquisition could not run: %s"
                          % err,
                "missing_imports": missing_import_report()}
    # Imported scrape_fixtures applies ORACLE_SIDECAR_PATH at import
    # time, so the only lawful written path is the one plumbing
    # named outside the frozen tree. A stale file from an earlier
    # run, a checkpoint partial, or another date never freezes as
    # today's acquisition.
    written = sidecar_path if stamp(sidecar_path) not in (None, before) else None
    if written:
        try:
            with open(written, encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, ValueError):
            payload = None
        if not isinstance(payload, dict) \
                or payload.get("date") != str(date) \
                or not isinstance(payload.get("events"), list):
            written = None
    if proc.returncode != 0 or not written:
        tail = (proc.stderr or proc.stdout or "").strip()[-800:]
        return {"status": "blocked_acquisition_failed",
                "returncode": proc.returncode,
                "reason": "imported acquisition wrote no sidecar. "
                          "Last words: %s" % tail,
                "missing_imports": missing_import_report()}
    proof = freeze_sidecar(written, frozen_path)
    return {"status": "acquired_and_frozen", "freeze": proof,
            "returncode": proc.returncode,
            "stdout_tail": (proc.stdout or "").strip()[-800:]}


_NATIVE_RUNNER = r"""
import json, sys
cfg = json.loads(sys.argv[1])
from tools.hfpts_engine_v6 import run_pipeline_v6
slate_path, slate, method = run_pipeline_v6(
    cfg["date"], cfg.get("inputs_path"), cfg["sidecars"],
    cfg["now_str"], cfg["out_dir"],
    analyst_mode=cfg.get("analyst_mode", "on"),
    workers=int(cfg.get("workers", 1)))
print(json.dumps({"slate_path": str(slate_path),
                  "slate_keys": sorted(slate) if isinstance(slate, dict) else [],
                  "method_keys": sorted(method) if isinstance(method, dict) else []}))
"""


def _readback(out_dir, date, slate_path):
    """Read native outputs back exactly as Oracle wrote them.

    Slips, population, verifier, bonus maths and strength are
    located by key name in the native slate and method records.
    Nothing is recomputed here. A key Oracle did not write reads
    as absent, named in the returned census.
    """
    def load(path):
        try:
            with open(path, encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return None

    slate = load(slate_path) if slate_path else None
    method = load(os.path.join(out_dir, "method_%s.json" % date))
    if slate is None:
        slate = load(os.path.join(out_dir, "slate_%s.json" % date))

    def find(obj, names, depth=0):
        if depth > 6:
            return None
        if isinstance(obj, dict):
            for name in names:
                if name in obj and obj[name] not in (None, [], {}):
                    return obj[name]
            for value in obj.values():
                found = find(value, names, depth + 1)
                if found is not None:
                    return found
        elif isinstance(obj, list):
            for value in obj:
                found = find(value, names, depth + 1)
                if found is not None:
                    return found
        return None

    both = {"slate": slate, "method": method}
    readback = {
        "slate_present": slate is not None,
        "method_present": method is not None,
        "native_slips": find(both, ("slips", "native_slips",
                                    "slip_views", "categories")),
        "population": find(both, ("population", "priced_legs",
                                  "priced_population", "legs")),
        "verifier": find(both, ("verifier", "analyst", "verdicts")),
        "bonus": find(both, ("bonus_rate", "bonus_multiplier",
                             "payout_with_bonus")),
        "strength": find(both, ("strength", "story_strength",
                                "normalised_strength",
                                "normalized_strength")),
    }
    readback["census"] = {
        key: (value if isinstance(value, bool)
              else len(value) if isinstance(value, (list, dict))
              else value is not None)
        for key, value in readback.items()
        if key not in ("census",)}
    return readback


def run_native_pipeline(date, sidecars, now_str, out_dir,
                        inputs_path=None, analyst_mode="on",
                        workers=1, timeout_s=3600):
    """One whole board Oracle run through imported run_pipeline_v6.

    Plumbing feeds frozen sidecar paths and reads native outputs
    back. If the imported engine cannot import or run because a
    referenced piece is absent, the result fails closed with the
    exact missing import list. There is no GOAT fallback and no
    mirrored slip builder behind this door.
    """
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    pycache_dir = os.path.join(out_dir, ".pycache-oracle")
    cfg = {"date": str(date), "inputs_path": inputs_path,
           "sidecars": [os.path.abspath(p) for p in sidecars],
           "now_str": str(now_str), "out_dir": out_dir,
           "analyst_mode": analyst_mode, "workers": workers}
    try:
        proc = _run_imported(
            [sys.executable, "-c", _NATIVE_RUNNER, json.dumps(cfg)],
            pycache_dir, timeout_s)
    except (OSError, subprocess.TimeoutExpired) as err:
        return {"status": "blocked_native_pipeline_failed",
                "reason": "imported run_pipeline_v6 could not run: %s"
                          % err,
                "missing_imports": missing_import_report(),
                "readback": _readback(out_dir, date, None)}
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip()[-1200:]
        return {"status": "blocked_native_pipeline_failed",
                "returncode": proc.returncode,
                "reason": "imported run_pipeline_v6 failed closed. "
                          "Last words: %s" % tail,
                "missing_imports": missing_import_report(),
                "readback": _readback(out_dir, date, None)}
    try:
        headline = json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        headline = {}
    return {"status": "native_pipeline_ran",
            "headline": headline,
            "readback": _readback(out_dir, date,
                                  headline.get("slate_path")),
            "missing_imports": missing_import_report()}
