"""Plumbing only around verbatim Oracle xG tools in oracle_xg/.

Oracle order restored: Understat, FotMob, Sofascore/FBref merge in
build_xg_table, Google AI Mode residual last capped 25, src google_ai
low confidence. Bundle xG validator path is bypassed for xG only.
"""
import hashlib, json, math, os, re, subprocess, sys, unicodedata
from pathlib import Path
TOOLS = Path(__file__).resolve().parent / "oracle_xg"
CAP = 25
def _norm(name):
    # Anti-shadow: load normalise by explicit path from the
    # authoritative oracle_imported copy; never prepend oracle_xg
    # to sys.path, which would shadow hfpts modules in-process.
    try:
        import importlib.util
        if not hasattr(_norm, "_fn"):
            src = TOOLS.parent / "oracle_imported" / "tools" / "scrape_fixtures.py"
            spec = importlib.util.spec_from_file_location(
                "oracle_authoritative_scrape_fixtures", src)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            _norm._fn = module.normalise
        return _norm._fn(str(name or ""))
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
def run_oracle_chain(run_dir, runner=subprocess.run, board_date=None):
    """Run verbatim Oracle tools in Oracle order. AI Mode last, cap 25."""
    run_dir = Path(run_dir); teams = run_dir / ".tmp" / "xg" / "teams_today.txt"
    link = run_dir / "tools"
    if not link.exists():
        try: link.symlink_to(TOOLS, target_is_directory=True)
        except OSError: pass
    env = dict(os.environ, ORACLE_XG_FALLBACK_MAX_TEAMS=str(CAP),
               PYTHONPATH=str(run_dir) + os.pathsep + str(TOOLS))
    cmds = [
        [sys.executable, str(TOOLS / "fetch_xg.py")],
        [sys.executable, str(TOOLS / "fetch_fotmob_xg.py"), "--teams-file", str(teams)] + (["--date", str(board_date)] if board_date else []) + [
         "--out", str(run_dir / ".tmp" / "xg" / "fotmob_xg.json")],
        [sys.executable, str(TOOLS / "fetch_sofascore.py"), "--xg-teams",
         ",".join(teams.read_text(encoding="utf-8").splitlines()) if teams.exists() else "",
         "--xg-out", str(run_dir / ".tmp" / "xg" / "sofascore_xg.json")],
        [sys.executable, str(TOOLS / "fetch_fbref.py")],
        [sys.executable, str(TOOLS / "build_xg_table.py")],
        [sys.executable, str(TOOLS / "fetch_xg_fallback.py"), "--teams-file", str(teams),
         "--residual-from", str(run_dir / ".tmp" / "xg" / "team_xg_table.json"),
         "--out", str(run_dir / ".tmp" / "xg" / "ai_mode_xg.json")],
        [sys.executable, str(TOOLS / "build_xg_table.py")],
    ]
    (run_dir / ".tmp" / "kaggle").mkdir(parents=True, exist_ok=True)
    timeouts = {"fetch_fotmob_xg.py": 1500, "fetch_xg_fallback.py": 900,
                "build_xg_table.py": 180}
    results = []
    for cmd in cmds:
        if Path(cmd[1]).name == "fetch_xg_fallback.py":
            # Cap 25 AFTER residual filter, Oracle order: missing first.
            table = load_table(run_dir)
            valid = [k for k, v in table.items() if isinstance(v, dict) and isinstance(v.get("xgf"), (int, float)) and isinstance(v.get("xga"), (int, float)) and 0.05 <= v["xgf"] <= 3.75 and 0.05 <= v["xga"] <= 3.75]
            covered = {_key(k) for k in valid} | {_key(_norm(k) or "") for k in valid}
            all_teams = teams.read_text(encoding="utf-8").splitlines() if teams.exists() else []
            residual = [x for x in all_teams if _key(x) not in covered and _key(_norm(x) or "") not in covered]
            capped = run_dir / ".tmp" / "xg" / "teams_fallback_capped.txt"
            capped.parent.mkdir(parents=True, exist_ok=True)
            capped.write_text("\n".join(residual[:CAP]) + "\n", encoding="utf-8")
            cmd[cmd.index("--teams-file") + 1] = str(capped)
        try:
            r = runner(cmd, cwd=str(run_dir), env=env, capture_output=True,
                       text=True, timeout=timeouts.get(Path(cmd[1]).name, 900))
            results.append({"cmd": Path(cmd[1]).name, "returncode": r.returncode,
                            "stderr_tail": (getattr(r, "stderr", "") or "")[-500:]})
        except Exception as exc:
            results.append({"cmd": Path(cmd[1]).name, "returncode": None,
                            "error": type(exc).__name__})
    return results
def load_table(run_dir):
    p = Path(run_dir) / ".tmp" / "xg" / "team_xg_table.json"
    if not p.exists(): return {}
    try: d = json.loads(p.read_text(encoding="utf-8"))
    except Exception: return {}
    return d if isinstance(d, dict) else {}
def apply_table(events, table):
    """Read team_xg_table into event xg bucket, src preserved."""
    by_key = {}
    for k, v in (table or {}).items():
        if isinstance(v, dict):
            by_key[_key(k)] = v
            n = _norm(k)
            if n: by_key[_key(n)] = v
    counts = {"fixtures": 0, "fixtures_both_sides": 0, "by_src": {}, "missing": []}
    for ev in events or []:
        counts["fixtures"] += 1; pair = dict(ev.get("xg") or {}); filled = 0
        for side in ("home", "away"):
            row = by_key.get(_key(ev.get(side))) or by_key.get(_key(_norm(ev.get(side)) or "")) or {}
            xgf, xga = row.get("xgf"), row.get("xga")
            if (isinstance(xgf, (int, float)) and not isinstance(xgf, bool) and isinstance(xga, (int, float)) and not isinstance(xga, bool) and math.isfinite(xgf) and math.isfinite(xga) and 0.05 <= xgf <= 3.75 and 0.05 <= xga <= 3.75):
                src = row.get("src")
                src = src if isinstance(src, str) and src else "unknown"
                pair[side] = {"xgf": float(xgf), "xga": float(xga),
                              "n": row.get("n"), "src": src,
                              "div": row.get("div"),
                              "confidence": "low" if src == "google_ai" else ("estimated" if row.get("xga_src") == "estimated" or "proxy" in str(src) else "measured"), "xga_src": row.get("xga_src"), "fetched_at": row.get("fetched_at")}
                counts["by_src"][src] = counts["by_src"].get(src, 0) + 1; filled += 1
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
    return {str(p.relative_to(TOOLS)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(TOOLS.rglob("*.py"))}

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
    if fd_needs_fetch(stamp, time.time() * 1000):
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
    try: payload = json.loads(out.read_text())
    except Exception: pass
    return results, payload

def apply_football_data(events, payload):
    """Merge fd blocks into events, source football-data preserved.

    Malformed payload/features/event/side shapes are rejected by
    name in counts, never crash; matched counts only a block with
    at least one validated side.
    """
    feats = payload.get("features") if isinstance(payload, dict) else None
    if not isinstance(feats, dict):
        feats = {}
    counts = {"fixtures": len(events or []), "matched": 0, "by_src": {},
              "malformed": 0}
    for ev in events or []:
        if not isinstance(ev, dict):
            counts["malformed"] += 1; continue
        block = feats.get(str(ev.get("eventId"))) or feats.get(str(ev.get("id")))
        if not isinstance(block, dict):
            if block is not None: counts["malformed"] += 1
            continue
        validated = {}
        for side in ("home", "away"):
            fd_side = block.get("fd_" + side)
            if not isinstance(fd_side, dict):
                if fd_side is not None: counts["malformed"] += 1
                continue
            xgf, xga = fd_side.get("xg_for"), fd_side.get("xg_against")
            if all(isinstance(v, (int, float)) and not isinstance(v, bool)
                   and math.isfinite(v) and 0.05 <= v <= 3.75
                   for v in (xgf, xga)):
                validated[side] = (float(xgf), float(xga), fd_side.get("elo"))
        if not validated:
            continue
        ev["oracle_football_data"] = block
        if not isinstance(ev.get("statscoverage"), dict):
            ev["statscoverage"] = {}
        ev["statscoverage"]["football_data"] = True
        counts["matched"] += 1
        counts["by_src"]["football-data"] = counts["by_src"].get("football-data", 0) + 1
        if not isinstance(ev.get("xg"), dict):
            ev["xg"] = {}
        for side, (xgf, xga, elo) in validated.items():
            if side not in ev["xg"]:
                ev["xg"][side] = {"xgf": xgf, "xga": xga,
                                  "src": "football-data",
                                  "confidence": "measured", "elo": elo}
    return counts
