"""Plumbing only around verbatim Oracle xG tools in oracle_xg/.

Oracle order restored: Understat, FotMob, Sofascore/FBref merge in
build_xg_table, Google AI Mode residual last capped 25, src google_ai
low confidence. Bundle xG validator path is bypassed for xG only.
"""
import hashlib, json, os, re, subprocess, sys, unicodedata
from pathlib import Path
TOOLS = Path(__file__).resolve().parent / "oracle_xg"
CAP = 25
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
def run_oracle_chain(run_dir, runner=subprocess.run):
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
        [sys.executable, str(TOOLS / "fetch_fotmob_xg.py"), "--teams-file", str(teams),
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
    # Cap 25 enforced in plumbing: fallback teams file sliced.
    all_teams = teams.read_text(encoding="utf-8").splitlines() if teams.exists() else []
    capped = run_dir / ".tmp" / "xg" / "teams_fallback_capped.txt"
    capped.parent.mkdir(parents=True, exist_ok=True)
    capped.write_text("\n".join(all_teams[:CAP]) + "\n", encoding="utf-8")
    cmds[5][cmds[5].index("--teams-file") + 1] = str(capped)
    results = []
    for cmd in cmds:
        r = runner(cmd, cwd=str(run_dir), env=env, capture_output=True, text=True)
        results.append({"cmd": Path(cmd[1]).name, "returncode": r.returncode})
    return results
def load_table(run_dir):
    p = Path(run_dir) / ".tmp" / "xg" / "team_xg_table.json"
    if not p.exists(): return {}
    d = json.loads(p.read_text(encoding="utf-8"))
    return d if isinstance(d, dict) else {}
def apply_table(events, table):
    """Read team_xg_table into event xg bucket, src preserved."""
    by_key = {_key(k): v for k, v in (table or {}).items() if isinstance(v, dict)}
    counts = {"fixtures": 0, "fixtures_both_sides": 0, "by_src": {}, "missing": []}
    for ev in events or []:
        counts["fixtures"] += 1; pair = dict(ev.get("xg") or {}); filled = 0
        for side in ("home", "away"):
            row = by_key.get(_key(ev.get(side))) or {}
            xgf, xga = row.get("xgf"), row.get("xga")
            if isinstance(xgf, (int, float)) and isinstance(xga, (int, float)):
                src = row.get("src") or "unknown"
                pair[side] = {"xgf": float(xgf), "xga": float(xga),
                              "n": row.get("n"), "src": src,
                              "div": row.get("div"),
                              "confidence": "low" if src == "google_ai" else "measured"}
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
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(TOOLS.glob("*.py"))}
