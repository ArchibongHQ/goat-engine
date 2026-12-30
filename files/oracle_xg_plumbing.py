"""Plumbing only around verbatim Oracle xG tools in oracle_xg/.

Oracle order restored: Understat, FotMob, Sofascore/FBref merge in
build_xg_table, Google AI Mode residual last with Oracle cap parity
(40 acquire, 60 gapfill), src google_ai low confidence. Bundle xG
validator path is bypassed for xG only.
"""
import hashlib, json, math, os, re, subprocess, sys, time, unicodedata
from pathlib import Path
TOOLS = Path(__file__).resolve().parent / "oracle_xg"
ACQUIRE_CAP = 40
GAPFILL_CAP = 60
ACQUIRE_CAP_ENV = "ORACLE_XG_FALLBACK_MAX_TEAMS"
GAPFILL_CAP_ENV = "ORACLE_GAPFILL_XG_MAX_TEAMS"
AI_MODE_OWNER_ENV = "ORACLE_XG_AI_MODE_OWNER"
ORACLE_AI_MODE_OWNER = "oracle_xg_fallback"
ODDXG_AI_MODE_OWNER = "oddgx_aimode_owner"
CHAIN_LOCK_NAME = ".oracle_xg_chain.lock"
CHAIN_RETRIES = 2
CHAIN_RETRY_DELAY = 0.25


def xg_ai_mode_owner():
    """Single owner of live Google AI Mode xG queries.

    Default is the verbatim Oracle fallback run by run_oracle_chain;
    set ORACLE_XG_AI_MODE_OWNER=oddgx_aimode_owner to delegate back to
    the OddxG pack owner instead (never both).
    """
    raw = str(os.environ.get(AI_MODE_OWNER_ENV)
              or ORACLE_AI_MODE_OWNER).strip().lower()
    if raw in ("oddgx", "oddgx_aimode_owner", "pack", "pack_producer"):
        return ODDXG_AI_MODE_OWNER
    return ORACLE_AI_MODE_OWNER


def oracle_chain_owns_xg_ai_mode():
    return xg_ai_mode_owner() == ORACLE_AI_MODE_OWNER


def _env_cap(name, default):
    try:
        value = int(str(os.environ.get(name, default)).strip())
    except (TypeError, ValueError):
        return default
    return value if value >= 0 else default


def _chain_lock(run_dir, wait_s=60.0):
    """Cross-process exclusive lock around the Oracle chain.

    Serializes the fixed temp-file steps between concurrent chain
    runs on Windows as well as POSIX (msvcrt / fcntl).
    """
    class _Lock:
        def __enter__(self_inner):
            self_inner.path = Path(run_dir) / CHAIN_LOCK_NAME
            self_inner.path.parent.mkdir(parents=True, exist_ok=True)
            self_inner.handle = open(self_inner.path, "a+b")
            try:
                self_inner.handle.seek(0, os.SEEK_END)
                if self_inner.handle.tell() == 0:
                    self_inner.handle.write(b"\0")
                    self_inner.handle.flush()
                self_inner.handle.seek(0)
            except OSError:
                pass
            deadline = time.monotonic() + wait_s
            while True:
                try:
                    self_inner._try_lock()
                    return self_inner
                except OSError:
                    if time.monotonic() >= deadline:
                        self_inner.handle.close()
                        raise
                    time.sleep(0.05)

        def _try_lock(self_inner):
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self_inner.handle.fileno(),
                               msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self_inner.handle.fileno(),
                            fcntl.LOCK_EX | fcntl.LOCK_NB)

        def __exit__(self_inner, exc_type, exc, tb):
            try:
                if os.name == "nt":
                    import msvcrt
                    self_inner.handle.seek(0)
                    msvcrt.locking(self_inner.handle.fileno(),
                                   msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self_inner.handle.fileno(),
                                fcntl.LOCK_UN)
            except OSError:
                pass
            finally:
                try:
                    self_inner.handle.close()
                except OSError:
                    pass
            return False
    return _Lock()


def _is_transient_error(exc):
    """PermissionError and Windows sharing/temp races are retryable."""
    if isinstance(exc, PermissionError):
        return True
    if isinstance(exc, OSError):
        winerror = getattr(exc, "winerror", None)
        if winerror in (5, 32, 33):
            return True
        if getattr(exc, "errno", None) in (13, 16, 26):
            return True
    return False


def _is_transient_result(result):
    """A nonzero Oracle step whose stderr shows the fixed-tmp race."""
    if getattr(result, "returncode", 0) == 0:
        return False
    text = ((getattr(result, "stderr", "") or "") + "\n"
            + (getattr(result, "stdout", "") or "")).lower()
    markers = ("winerror 32", "winerror 33", "winerror 5",
               "[errno 13]", "[errno 16]", "permissionerror",
               "being used by another process", "access is denied",
               "cannot access the file", "fixed tmp", ".tmp")
    return any(marker in text for marker in markers)


def chain_status(results):
    """Truthful aggregate: ok only when every chain step exited 0."""
    results = list(results or [])
    failed = []
    for item in results:
        rc = item.get("returncode")
        if item.get("ok") is False or rc != 0 or rc is None:
            failed.append({"cmd": item.get("cmd"), "returncode": rc,
                           "stderr_tail": item.get("stderr_tail", "")})
    ok = bool(results) and not failed
    last = results[-1] if results else {}
    if ok:
        exit_code = 0
    else:
        exit_code = 1
        for item in failed:
            rc = item.get("returncode")
            if isinstance(rc, int) and rc != 0:
                exit_code = rc
                break
    return {"ok": ok, "steps": len(results), "failed": failed,
            "exit_code": exit_code,
            "returncode": exit_code if not ok else 0,
            "last_returncode": last.get("returncode"),
            "stderr_tail": last.get("stderr_tail", "") if last else ""}

def _norm(name):
    try:
        sys.path.insert(0, str(TOOLS))
        from scrape_fixtures import normalise
        return normalise(str(name or ""))
    except Exception:
        return None
def _key(name):
    s = unicodedata.normalize("NFKD", str(name or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", s.lower())
def teams_of(events):
    seen, out = set(), []
    for ev in events or []:
        for side in ("home", "away"):
            t = str((ev or {}).get(side) or "").strip()
            if t and _key(t) not in seen:
                seen.add(_key(t)); out.append(t)
    return out
def write_teams_file(events, run_dir):
    p = Path(run_dir) / ".tmp" / "xg" / "teams_today.txt"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(teams_of(events)) + "\n", encoding="utf-8")
    return p
def run_oracle_chain(run_dir, runner=subprocess.run, board_date=None,
                     retries=CHAIN_RETRIES, retry_delay=CHAIN_RETRY_DELAY):
    """Run verbatim Oracle tools in Oracle order.

    AI Mode residual last with Oracle cap parity: 40 acquire
    (ORACLE_XG_FALLBACK_MAX_TEAMS) and 60 gapfill
    (ORACLE_GAPFILL_XG_MAX_TEAMS). The chain is serialized with a
    cross-process lock and transient temp-file races are retried;
    stderr and exit codes stay truthful (exit 1 is never success).
    """
    run_dir = Path(run_dir); teams = run_dir / ".tmp" / "xg" / "teams_today.txt"
    link = run_dir / "tools"
    if not link.exists():
        try: link.symlink_to(TOOLS, target_is_directory=True)
        except OSError: pass
    env = dict(os.environ)
    env.setdefault(ACQUIRE_CAP_ENV, str(ACQUIRE_CAP))
    env.setdefault(GAPFILL_CAP_ENV, str(GAPFILL_CAP))
    env["PYTHONPATH"] = str(run_dir) + os.pathsep + str(TOOLS)
    acquire_cap = _env_cap(ACQUIRE_CAP_ENV, ACQUIRE_CAP)
    owner = xg_ai_mode_owner()
    cmds = [
        [sys.executable, str(TOOLS / "fetch_xg.py")],
        [sys.executable, str(TOOLS / "fetch_fotmob_xg.py"), "--teams-file", str(teams)] + (["--date", str(board_date)] if board_date else []) + [
         "--out", str(run_dir / ".tmp" / "xg" / "fotmob_xg.json")],
        [sys.executable, str(TOOLS / "fetch_sofascore.py"), "--xg-teams",
         ",".join(teams.read_text(encoding="utf-8").splitlines()) if teams.exists() else "",
         "--xg-out", str(run_dir / ".tmp" / "xg" / "sofascore_xg.json")],
        [sys.executable, str(TOOLS / "fetch_fbref.py")],
        [sys.executable, str(TOOLS / "build_xg_table.py")],
    ]
    if owner == ORACLE_AI_MODE_OWNER:
        cmds.extend([
            [sys.executable, str(TOOLS / "fetch_xg_fallback.py"), "--teams-file", str(teams),
             "--residual-from", str(run_dir / ".tmp" / "xg" / "team_xg_table.json"),
             "--out", str(run_dir / ".tmp" / "xg" / "ai_mode_xg.json")],
            [sys.executable, str(TOOLS / "build_xg_table.py")],
        ])
    (run_dir / ".tmp" / "kaggle").mkdir(parents=True, exist_ok=True)
    timeouts = {"fetch_fotmob_xg.py": 1500, "fetch_xg_fallback.py": 900,
                "build_xg_table.py": 180}
    results = []
    with _chain_lock(run_dir):
        for cmd in cmds:
            if Path(cmd[1]).name == "fetch_xg_fallback.py":
                # Acquire cap 40 AFTER residual filter, Oracle order: missing first.
                table = load_table(run_dir)
                valid = [k for k, v in table.items() if isinstance(v, dict) and isinstance(v.get("xgf"), (int, float)) and not isinstance(v.get("xgf"), bool) and isinstance(v.get("xga"), (int, float)) and not isinstance(v.get("xga"), bool) and 0.05 <= v["xgf"] <= 3.75 and 0.05 <= v["xga"] <= 3.75]
                covered = {_key(k) for k in valid} | {_key(_norm(k) or "") for k in valid}
                all_teams = teams.read_text(encoding="utf-8").splitlines() if teams.exists() else []
                residual = [x for x in all_teams if _key(x) not in covered and _key(_norm(x) or "") not in covered]
                capped = run_dir / ".tmp" / "xg" / "teams_fallback_capped.txt"
                capped.parent.mkdir(parents=True, exist_ok=True)
                capped.write_text("\n".join(residual[:acquire_cap]) + "\n", encoding="utf-8")
                cmd[cmd.index("--teams-file") + 1] = str(capped)
            name = Path(cmd[1]).name
            attempts = 0
            last_error = None
            last_result = None
            max_attempts = max(1, int(retries) + 1)
            while attempts < max_attempts:
                attempts += 1
                try:
                    r = runner(cmd, cwd=str(run_dir), env=env, capture_output=True,
                               text=True, timeout=timeouts.get(name, 900))
                except Exception as exc:
                    last_error = exc
                    if (_is_transient_error(exc) and attempts < max_attempts):
                        time.sleep(max(0.0, retry_delay))
                        continue
                    results.append({
                        "cmd": name, "returncode": None, "exit_code": None,
                        "ok": False, "error": type(exc).__name__,
                        "stderr": "%s: %s" % (type(exc).__name__, exc),
                        "stderr_tail": ("%s: %s" % (type(exc).__name__, exc))[-500:],
                        "attempts": attempts})
                    last_result = None
                    break
                rc = r.returncode
                stderr = getattr(r, "stderr", "") or ""
                stdout = getattr(r, "stdout", "") or ""
                last_result = {
                    "cmd": name, "returncode": rc, "exit_code": rc,
                    "ok": rc == 0, "stderr": stderr,
                    "stderr_tail": stderr[-500:],
                    "stdout_tail": stdout[-300:],
                    "attempts": attempts}
                if rc != 0 and _is_transient_result(r) and attempts < max_attempts:
                    time.sleep(max(0.0, retry_delay))
                    continue
                results.append(last_result)
                last_error = None
                break
            if last_result is None and last_error is not None:
                pass
    return results
def load_table(run_dir):
    p = Path(run_dir) / ".tmp" / "xg" / "team_xg_table.json"
    if not p.exists(): return {}
    try: d = json.loads(p.read_text(encoding="utf-8"))
    except Exception: return {}
    return d if isinstance(d, dict) else {}


def _table_counts(table):
    if not isinstance(table, dict):
        return 0
    return sum(1 for v in table.values() if isinstance(v, dict))


def _write_table_atomic(path, table):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".guard.tmp")
    data = json.dumps(table, ensure_ascii=False, sort_keys=True)
    tmp.write_text(data, encoding="utf-8")
    os.replace(tmp, path)


def guard_cloud_team_xg_table(run_dir, incoming, incoming_path=None):
    """Refuse empty/shrinking cloud team_xg_table over a larger local one.

    An empty or smaller incoming table never overwrites a larger
    local table. Refusal is named and the local table is left intact;
    the rebuild path remains the verbatim Oracle build_xg_table.py.
    Atomic write happens only for a non-empty, non-shrinking table.
    """
    table_path = Path(run_dir) / ".tmp" / "xg" / "team_xg_table.json"
    rebuild_path = TOOLS / "build_xg_table.py"
    result = {
        "path": str(table_path),
        "rebuild_path": str(rebuild_path),
        "rebuild_command": [sys.executable, str(rebuild_path)],
        "accepted": False, "refused": True,
        "reason": None, "local_rows": 0, "incoming_rows": 0,
    }
    if incoming_path is not None and (isinstance(incoming, (str, os.PathLike))
                                      or incoming is None):
        try:
            incoming = json.loads(Path(incoming_path).read_text(encoding="utf-8"))
        except Exception as exc:
            result["reason"] = "refused_unreadable_incoming_table"
            result["detail"] = "%s: %s" % (type(exc).__name__, exc)
            return result
    elif isinstance(incoming, (str, os.PathLike)):
        try:
            incoming = json.loads(Path(incoming).read_text(encoding="utf-8"))
        except Exception as exc:
            result["reason"] = "refused_unreadable_incoming_table"
            result["detail"] = "%s: %s" % (type(exc).__name__, exc)
            return result
    local = load_table(run_dir)
    local_rows = _table_counts(local)
    incoming_rows = _table_counts(incoming)
    result["local_rows"] = local_rows
    result["incoming_rows"] = incoming_rows
    if not isinstance(incoming, dict):
        result["reason"] = "refused_malformed_incoming_table"
        return result
    if incoming_rows == 0:
        result["reason"] = "refused_empty_incoming_table"
        return result
    if local_rows > incoming_rows:
        result["reason"] = "refused_shrinking_incoming_table"
        return result
    _write_table_atomic(table_path, incoming)
    result.update({"accepted": True, "refused": False, "reason": None})
    return result


def apply_table(events, table):
    """Read team_xg_table into event xg bucket, src + provenance preserved."""
    import xg_provenance
    by_key = {}
    for k, v in (table or {}).items():
        if isinstance(v, dict):
            by_key[_key(k)] = v
            n = _norm(k)
            if n: by_key[_key(n)] = v
    counts = {"fixtures": 0, "fixtures_both_sides": 0, "by_src": {},
              "by_kind": {}, "missing": []}
    for ev in events or []:
        counts["fixtures"] += 1; pair = dict(ev.get("xg") or {}); filled = 0
        for side in ("home", "away"):
            row = by_key.get(_key(ev.get(side))) or by_key.get(_key(_norm(ev.get(side)) or "")) or {}
            xgf, xga = row.get("xgf"), row.get("xga")
            if (isinstance(xgf, (int, float)) and not isinstance(xgf, bool) and isinstance(xga, (int, float)) and not isinstance(xga, bool) and math.isfinite(xgf) and math.isfinite(xga) and 0.05 <= xgf <= 3.75 and 0.05 <= xga <= 3.75):
                src = row.get("src") or "unknown"
                cls = xg_provenance.classify_xg(source=src)
                kind = cls["kind"]
                measured = bool(cls.get("measured"))
                low_conf = bool(cls.get("low_confidence"))
                if low_conf:
                    confidence = "low"
                elif kind == "real":
                    confidence = "measured"
                elif kind == "mirrored":
                    confidence = "mirrored"
                else:
                    confidence = "estimated"
                pair[side] = {"xgf": float(xgf), "xga": float(xga),
                              "n": row.get("n"), "src": src,
                              "div": row.get("div"),
                              "confidence": confidence,
                              "kind": kind, "xg_kind": kind,
                              "weight": cls["weight"],
                              "measured": measured,
                              "low_confidence": low_conf,
                              "provenance_reason": cls["reason"],
                              "xga_src": row.get("xga_src"), "fetched_at": row.get("fetched_at")}
                counts["by_src"][src] = counts["by_src"].get(src, 0) + 1
                counts["by_kind"][kind] = counts["by_kind"].get(kind, 0) + 1
                filled += 1
            else:
                counts["missing"].append({"eventId": ev.get("eventId"),
                                          "side": side, "team": ev.get(side)})
        if pair:
            ev["xg"] = pair
            if filled == 2:
                ev["oracle_xg"] = pair
                ev.setdefault("statscoverage", {})["xg_present"] = True
        if filled == 2: counts["fixtures_both_sides"] += 1
    return counts


def hash_manifest():
    """Hash Oracle .py files with POSIX keys, tolerant of Windows CRLF.

    Oracle blobs mix LF and CRLF line endings (the manifest hashes
    each committed blob exactly), while core.autocrlf checkout can
    materialize CRLF for LF blobs. Hash the working bytes or their
    LF-normalized form, whichever matches the untouched manifest;
    any real edit matches neither and fails the manifest check.
    """
    try:
        expected_map = json.loads(
            (TOOLS / "HASH_MANIFEST.json").read_text(encoding="utf-8"))
    except Exception:
        expected_map = {}
    out = {}
    for p in sorted(TOOLS.rglob("*.py")):
        raw = p.read_bytes()
        h_raw = hashlib.sha256(raw).hexdigest()
        h_lf = hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
        rel = p.relative_to(TOOLS).as_posix()
        expected = expected_map.get(rel)
        out[rel] = expected if expected in (h_raw, h_lf) else h_lf
    return out

# Football-data verbatim adoption, Peter ruling 30 Dec 2026 commercial risk his.
# Plumbing only: stale catch-up decision mirrors Oracle footballDataFresh.ts
# (20h max age, 3h incomplete retry), slate in, features out, fd source kept.
def fd_needs_fetch(stamp, now_ms):
    try:
        from datetime import datetime
        at = datetime.fromisoformat(str((stamp or {}).get("at")).replace("Z", "+00:00")).timestamp() * 1000
    except Exception:
        return True
    age_h = (now_ms - at) / 3600000
    if age_h < 0: return True
    if (stamp or {}).get("complete") is False and age_h >= 3: return True
    return age_h >= 20

def run_football_data(events, run_dir, board_date, runner=subprocess.run):
    """Seed database, stale catch-up fetch, features join. Fail-open named."""
    import shutil, time
    run_dir = Path(run_dir); root = run_dir / ".tmp"
    fd = root / "football_data_uk"; fd.mkdir(parents=True, exist_ok=True)
    for n in ("matches.jsonl.gz", "manifest.json", "last_run.json", "team_map.json"):
        src = TOOLS / "football_data_uk" / n
        if src.exists() and not (fd / n).exists(): shutil.copyfile(src, fd / n)
    stamp = {}
    try: stamp = json.loads((fd / "last_run.json").read_text())
    except Exception: pass
    results = []
    raw = fd / "raw"
    if fd_needs_fetch(stamp, time.time() * 1000) and not any(raw.rglob("*.csv")):
        results.append({"cmd": "fetch_football_data_uk.py", "skipped": "raw_seed_missing_rebuild_would_shrink"})
    elif fd_needs_fetch(stamp, time.time() * 1000):
        try:
            r = runner([sys.executable, str(TOOLS / "fetch_football_data_uk.py"),
                        "--data-root", str(root), "--budget-s", "540"],
                       cwd=str(run_dir), capture_output=True, text=True, timeout=600)
            results.append({"cmd": "fetch_football_data_uk.py", "returncode": r.returncode})
        except Exception as exc:
            results.append({"cmd": "fetch_football_data_uk.py", "error": type(exc).__name__})
    link = run_dir / "tools"
    if not link.exists():
        try: link.symlink_to(TOOLS, target_is_directory=True)
        except OSError: pass
    slate = root / "football_data_slate.json"
    slate_events=[dict(e, leagueId=e.get("leagueId") or e.get("tournament_id")) for e in events]
    slate.write_text(json.dumps({"events": slate_events}), encoding="utf-8")
    out = fd / f"features_{board_date}.json"
    try:
        r = runner([sys.executable, str(TOOLS / "football_data_features.py"),
                    "--data-root", str(root), "--slate", str(slate),
                    "--as-of", str(board_date), "--out", str(out)],
                   cwd=str(run_dir), env=dict(os.environ, PYTHONPATH=str(run_dir) + os.pathsep + str(TOOLS)),
                   capture_output=True, text=True, timeout=300)
        results.append({"cmd": "football_data_features.py", "returncode": r.returncode,
                        "stdout_tail": (r.stdout or "")[-300:]})
    except Exception as exc:
        results.append({"cmd": "football_data_features.py", "error": type(exc).__name__})
    payload = {}
    if results and results[-1].get("returncode") == 0:
        try: payload = json.loads(out.read_text())
        except Exception: pass
    return results, payload

def apply_football_data(events, payload):
    """Merge fd blocks into events, source football-data preserved."""
    import xg_provenance
    feats = (payload or {}).get("features") or {}
    counts = {"fixtures": len(events or []), "matched": 0, "by_src": {}}
    fd_cls = xg_provenance.classify_xg(source="football-data")
    for ev in events or []:
        block = feats.get(str(ev.get("eventId"))) or feats.get(str(ev.get("id")))
        if not isinstance(block, dict): continue
        ev["oracle_football_data"] = block
        ev.setdefault("statscoverage", {})["football_data"] = True
        counts["matched"] += 1; counts["by_src"]["football-data"] = counts["by_src"].get("football-data", 0) + 1
        for side in ("home", "away"):
            fd_side = block.get("fd_" + side) or {}
            xgf, xga = fd_side.get("xg_for"), fd_side.get("xg_against")
            pair = ev.setdefault("xg", {})
            if side not in pair and isinstance(xgf, (int, float)) and not isinstance(xgf, bool) and isinstance(xga, (int, float)) and not isinstance(xga, bool) and math.isfinite(xgf) and math.isfinite(xga) and 0.05 <= xgf <= 3.75 and 0.05 <= xga <= 3.75:
                pair[side] = {"xgf": float(xgf), "xga": float(xga), "src": "football-data",
                              "confidence": "measured", "elo": fd_side.get("elo"),
                              "kind": fd_cls["kind"], "xg_kind": fd_cls["kind"],
                              "weight": fd_cls["weight"],
                              "measured": bool(fd_cls.get("measured")),
                              "low_confidence": bool(fd_cls.get("low_confidence")),
                              "provenance_reason": fd_cls["reason"]}
    return counts
