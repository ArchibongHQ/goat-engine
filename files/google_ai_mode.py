#!/usr/bin/env python3
"""Google AI Mode wiring for GOAT, the way Oracle wired it (24 Dec 2026).

Peter order: wire Google AI Mode in the way Oracle had it set up,
because most residual data was acquired that way and it was working.

This module is plumbing only. It imports the copied Oracle tools in
oracle_imported/tools unmodified and reuses their parsers, validators,
query templates, caps and captcha stop:

- scrape_google_ai: udm=50 surface, one headless Chromium context,
  consent dismiss, webdriver mask, text plus links plus JSON-LD.
- fetch_xg_fallback: residual xG only after the structured
  Understat, FotMob, Sofascore and FBref merge. AI Mode merges LAST,
  tagged src google_ai, low confidence, one point penalty instead of
  the two point missing penalty. Prior cache records are preserved.
- fetch_stats_aimode: last ten results as JSON for fixtures with no
  usable stats only, every row validated in plain code, minimum five
  rows a side, cache per date and event, flags ORACLE_STATS_AIMODE
  on, max 40 live queries, 600 second budget, 45 second timeout,
  captcha stops the run with return code 3 and is never bypassed,
  one browser page at a time.
- fetch_injuries_aimode and fetch_referee_aimode: one shared query
  per fixture serves both. The referee pass runs offline from the
  shared cache, so the injuries budget is the only budget. That is
  how the Oracle orchestrators ran it.

What GOAT plumbing adds, because the import is incomplete and this
machine differs from the HP machine:

- atomic_io was referenced by the copied tools but absent from the
  import. A small shim with the same function is placed in
  sys.modules before the copied tools load. No copied file changes.
- remerge_sidecar_gaps was absent from the import. The transform
  from an ok stats cache entry to the sidecar stats block
  (recentMatchDetails, recentMatchDetails_goals_long, recentGoals,
  form, provenance source aimode) is rebuilt here as plumbing.
- Durable caches live under the run folder google_ai_mode tree, not
  the repo .tmp tree, so a run keeps its evidence and a kill keeps
  progress.
- The browser layer is Oracle code invoked directly, never mirrored:
  fetch_injuries_aimode.LiveAsker for referee and injuries,
  fetch_stats_aimode.StatsAsker for stats, and
  fetch_xg_fallback.fetch_xg_fallback_table for residual xG. Each
  launches headless Chromium with scrape_google_ai._launch_args(),
  the copied Windows user agent, viewport, locale, webdriver mask
  and direct udm=50 navigation. No proxy argument, no executable
  path, no certificate pin, no persistent profile in GOAT code.
  Peter ruling 24 Dec 2026: wired verbatim as Oracle wired it.
  Peter approval 24 Dec 2026 12:59 WAT, escalated 13:00 WAT
  "plumb around this and make it work": explicit VM egress
  plumbing around the verbatim code is approved knowing Google
  captcha-blocks this egress address. Preflight plumbing outside
  Oracle code ensures the local relay on 127.0.0.1:18080 is
  healthy, trusts the VM egress CA in the Chromium NSS database
  under a named entry, and sets the process proxy environment to
  the relay before any Oracle asker starts. Oracle launch calls
  stay byte verbatim. No captcha solver or bypass is added; that
  is not in Oracle code and adding it would be deviation. The
  fetchers own captcha abort applies as designed: collect breaks
  blocked and the CLI exits return code 3. Live sequence run
  24 Dec 2026 through this plumbing: preflight passed, referee
  and injuries tier queried one of 55 selected fixtures, Google
  served unusual-traffic captcha for this VM egress address,
  Oracle abort fired, exit 3, census honest zero. Reachability
  is fixed by the plumbing; Google trust of this egress address
  is not something plumbing around verbatim code can change.
  Alternative egress (HP machine or cloud browser) runs the
  identical sequence; pack for the coordinator is recorded in
  the lane report.

Deviation table, Oracle line against GOAT line, reason each:
  Oracle LiveAsker._start launch(headless, _launch_args) |
  GOAT identical imported call | none, verbatim.
  Oracle StatsAsker(core.LiveAsker) settle loader |
  GOAT identical imported class | none, verbatim.
  Oracle fetch_xg_fallback_table swarm cap concurrency |
  GOAT max_workers=1 | one browser page at a time budget rule;
  same Oracle function, serial cap only.
  Oracle caches under repo .tmp trees |
  GOAT caches under run folder google_ai_mode tree |
  durable run evidence, kill keeps progress.
  Oracle atomic_io present in Oracle repo |
  GOAT sys.modules shim same function | absent from import.
  Oracle remerge_sidecar_gaps present |
  GOAT stats_block_from_cache plumbing | absent from import.
  Oracle sidecar events input shape |
  GOAT sidecar_shape adapts GOAT events | input plumbing only.
  Oracle separate tool budgets |
  GOAT shared cap shrinks later tiers | one live pass budget.
  Oracle system Playwright install |
  GOAT durable workspace venv interpreter | package absent here;
  Playwright own Chromium discovery, no executable path.
  Oracle HP machine direct residential egress, no proxy |
  GOAT VM preflight: relay 127.0.0.1:18080 health ensured,
  egress CA trusted in Chromium NSS db named hatch-egress,
  process proxy environment set to relay | Peter approved
  24 Dec 2026 12:59 WAT explicit VM egress plumbing around
  verbatim Oracle code, knowing Google captcha-blocks this
  egress address; plumbing only, Oracle launch unchanged.

Merge order is a rule, not a preference: structured FotMob,
Sofascore, Understat and FBref records first, AI Mode residual
last, never overwriting a structured record. Every AI Mode value
carries source aimode or google_ai, confidence low and a penalty
label, so no board can present it as measured structured data.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import random
import subprocess
import sys
import time
import types
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

HERE = Path(__file__).resolve().parent
ORACLE_TOOLS = HERE / "oracle_imported" / "tools"

SOURCE_STATS = "aimode"
SOURCE_XG = "google_ai"
SOURCE_SHARED = "google_ai_mode"
CONFIDENCE = "low"
XG_PENALTY_POINTS = 1        # Oracle: estimated xG haircut, missing is 2
MISSING_XG_PENALTY_POINTS = 2
DEFAULT_MAX_QUERIES = 40
DEFAULT_BUDGET_S = 600.0
DEFAULT_TIMEOUT_S = 45.0
DEFAULT_SLEEP_S = 6.0
MAX_EMPTY_STREAK = 3
VENV_PYTHON = Path.home() / "workspace" / "tools" / "google-ai-mode-venv" / "bin" / "python"

_tools: dict[str, Any] = {}


def _install_atomic_io_shim() -> None:
    """atomic_io is referenced by copied Oracle tools, absent import."""
    if "atomic_io" in sys.modules:
        return
    shim = types.ModuleType("atomic_io")

    def atomic_replace_with_retry(src, dst, retries=5):
        for attempt in range(retries):
            try:
                os.replace(src, dst)
                return
            except OSError:
                if attempt == retries - 1:
                    raise
                time.sleep(0.1 * (attempt + 1))

    shim.atomic_replace_with_retry = atomic_replace_with_retry
    sys.modules["atomic_io"] = shim


def oracle_tool(name: str):
    """Import one copied Oracle tool unmodified, cached."""
    if name not in _tools:
        _install_atomic_io_shim()
        if str(ORACLE_TOOLS) not in sys.path:
            sys.path.insert(0, str(ORACLE_TOOLS))
        _tools[name] = __import__(name)
    return _tools[name]


def utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path: Path, default):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    return data if isinstance(data, type(default)) else default


def write_json_atomic(path: Path, payload) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1,
                              sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def cache_root(run_dir) -> Path:
    """Durable cache tree under the run folder, never repo .tmp."""
    return Path(run_dir) / "google_ai_mode"


# ------------------------------------------------------- VM egress plumbing
# Peter approved 24 Dec 2026 12:59 WAT, escalated 13:00 WAT. This
# plumbing sits OUTSIDE Oracle code: relay health, NSS CA trust and
# process proxy environment only. No mirrored browser, no launch
# argument construction, Oracle asker calls unchanged.

RELAY_PROXY_URL = "http://127.0.0.1:18080"
ENSURE_RELAY_SCRIPT = (Path.home() / "workspace" / "tools" /
                       "browser-helper" / "ensure-relay.sh")
EGRESS_CA_PATH = Path("/run/hatch/egress-tls/hatch-egress-ca.pem")
NSSDB_DIR = Path.home() / ".pki" / "nssdb"
EGRESS_CA_NICKNAME = "hatch-egress"
PROXY_ENV_KEYS = ("http_proxy", "https_proxy", "all_proxy",
                  "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")


def _run_cmd(runner, cmd, timeout=90):
    return runner(cmd, capture_output=True, text=True, timeout=timeout)


def _ensure_relay(runner=subprocess.run) -> dict:
    """Ensure the loopback relay is healthy, real HTTPS check inside
    the helper script. Returns a plain status record, no secrets."""
    if not ENSURE_RELAY_SCRIPT.exists():
        return {"ok": False, "detail": "ensure-relay.sh missing at %s"
                % ENSURE_RELAY_SCRIPT}
    try:
        proc = _run_cmd(runner, ["bash", str(ENSURE_RELAY_SCRIPT)],
                        timeout=120)
    except Exception as exc:  # noqa: BLE001 - named, never hidden
        return {"ok": False, "detail": "%s: %s"
                % (type(exc).__name__, exc)}
    tail = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return {"ok": proc.returncode == 0,
            "detail": tail.splitlines()[-1] if tail else
            "exit %d" % proc.returncode}


def _ca_fingerprint(runner, ca_path: Path):
    try:
        proc = _run_cmd(runner, ["openssl", "x509", "-in", str(ca_path),
                                 "-noout", "-fingerprint", "-sha256"],
                        timeout=30)
    except Exception:  # noqa: BLE001
        return None
    for line in (proc.stdout or "").splitlines():
        if "=" in line:
            return line.split("=", 1)[1].strip().upper()
    return None


def _nss_fingerprint(runner, nssdb: Path, nickname: str):
    try:
        proc = _run_cmd(runner, ["certutil", "-L", "-d",
                                 "sql:%s" % nssdb, "-n", nickname],
                        timeout=30)
    except Exception:  # noqa: BLE001
        return None
    lines = (proc.stdout or "").splitlines()
    for i, line in enumerate(lines):
        if "Fingerprint (SHA-256)" in line and i + 1 < len(lines):
            return lines[i + 1].strip().upper()
    return None


def _trust_egress_ca(runner=subprocess.run, ca_path: Path = EGRESS_CA_PATH,
                     nssdb: Path = NSSDB_DIR,
                     nickname: str = EGRESS_CA_NICKNAME) -> dict:
    """Trust the VM egress CA in the Chromium NSS db, idempotent.

    Same fingerprint under the named entry: no write. Different
    certificate under the name (CA rotated): replace it. Missing
    database: create it empty-password, as Chromium expects.
    """
    if not Path(ca_path).exists():
        return {"ok": False, "action": "ca-missing",
                "detail": "egress CA missing at %s" % ca_path}
    want = _ca_fingerprint(runner, Path(ca_path))
    if not want:
        return {"ok": False, "action": "ca-unreadable",
                "detail": "cannot fingerprint %s" % ca_path}
    have = _nss_fingerprint(runner, Path(nssdb), nickname)
    if have == want:
        return {"ok": True, "action": "already-trusted",
                "nickname": nickname, "fingerprint_sha256": want}
    try:
        if not (Path(nssdb) / "cert9.db").exists():
            Path(nssdb).mkdir(parents=True, exist_ok=True)
            proc = _run_cmd(runner, ["certutil", "-N", "--empty-password",
                                     "-d", "sql:%s" % nssdb], timeout=30)
            if proc.returncode != 0:
                return {"ok": False, "action": "nssdb-create-failed",
                        "detail": (proc.stderr or "").strip()[-300:]}
        if have:
            _run_cmd(runner, ["certutil", "-D", "-d", "sql:%s" % nssdb,
                              "-n", nickname], timeout=30)
        proc = _run_cmd(runner, ["certutil", "-A", "-d",
                                 "sql:%s" % nssdb, "-t", "C,,",
                                 "-n", nickname, "-i", str(ca_path)],
                        timeout=30)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "action": "certutil-error",
                "detail": "%s: %s" % (type(exc).__name__, exc)}
    if proc.returncode != 0:
        return {"ok": False, "action": "certutil-add-failed",
                "detail": (proc.stderr or "").strip()[-300:]}
    now = _nss_fingerprint(runner, Path(nssdb), nickname)
    return {"ok": now == want,
            "action": "replaced-rotated-ca" if have else "trusted",
            "nickname": nickname, "fingerprint_sha256": want}


def vm_egress_preflight(env=None, runner=subprocess.run) -> dict:
    """Route 1 egress plumbing around verbatim Oracle code.

    Ensures relay health, trusts the egress CA in the Chromium NSS
    database, then points the process proxy environment at the
    relay. Oracle LiveAsker, StatsAsker and the xG table function
    inherit that environment unchanged; their launch calls are not
    touched. Proxy environment is set only when relay and trust
    both pass, so a failed preflight never half-routes a query.
    """
    env = os.environ if env is None else env
    relay = _ensure_relay(runner)
    trust = _trust_egress_ca(runner)
    record = {"route": "env-proxy-relay-nss",
              "approved": "Peter 24 Dec 2026 12:59 WAT explicit VM "
                          "egress plumbing around verbatim Oracle "
                          "code, escalated 13:00 WAT",
              "relay": relay, "ca_trust": trust,
              "proxy_env": None, "ok": bool(relay["ok"] and trust["ok"])}
    if record["ok"]:
        for key in PROXY_ENV_KEYS:
            env[key] = RELAY_PROXY_URL
        for key in ("no_proxy", "NO_PROXY"):
            current = env.get(key, "")
            parts = [p for p in current.split(",") if p]
            for host in ("localhost", "127.0.0.1"):
                if host not in parts:
                    parts.append(host)
            env[key] = ",".join(parts)
        record["proxy_env"] = RELAY_PROXY_URL
    else:
        record["error"] = ("relay ok=%s (%s); ca trust ok=%s (%s)"
                           % (relay["ok"], relay["detail"],
                              trust["ok"],
                              trust.get("detail") or trust["action"]))
    return record


# ---------------------------------------------------------------- browser

def oracle_asker(kind: str, timeout_s: float = DEFAULT_TIMEOUT_S):
    """Return the imported Oracle asker for one tier, unmodified.

    kind shared: fetch_injuries_aimode.LiveAsker, the referee and
    injuries browser. kind stats: fetch_stats_aimode.StatsAsker,
    LiveAsker with the settle-wait loader. The caller starts, asks
    and closes it. GOAT adds no launch argument, executable path,
    certificate pin or profile. VM egress plumbing (relay health,
    NSS CA trust, process proxy environment) happens in
    vm_egress_preflight before start, outside Oracle code, under
    Peter approval 24 Dec 2026 12:59 WAT. Verbatim means verbatim.
    """
    if kind == "stats":
        return oracle_tool("fetch_stats_aimode").StatsAsker(timeout_s)
    if kind == "shared":
        return oracle_tool("fetch_injuries_aimode").LiveAsker()
    raise ValueError("unknown asker kind %r" % (kind,))


def start_asker(kind: str, timeout_s: float = DEFAULT_TIMEOUT_S):
    """Start one Oracle asker, naming the venv when Playwright absent."""
    asker = oracle_asker(kind, timeout_s)
    try:
        asker.start()
    except Exception as exc:
        raise RuntimeError(
            "%s asker cannot start (%s: %s); run with %s"
            % (kind, type(exc).__name__, exc, VENV_PYTHON)) from exc
    return asker


# ------------------------------------------------------------------- xG

def residual_xg_teams(teams, structured_table) -> list:
    """Teams still missing xG after the structured merge.

    Structured means Understat, FotMob, Sofascore or FBref already
    covered the team. AI Mode only ever sees the residual gap.
    """
    funnel = oracle_tool("xg_funnel")
    table = structured_table if isinstance(structured_table, dict) else {}
    return [t for t in teams if funnel.find_record(table, t) is None]


def merge_xg_tables(structured_table, ai_table) -> dict:
    """Structured first, AI Mode last, structured always wins."""
    merged = dict(structured_table or {})
    funnel = oracle_tool("xg_funnel")
    for key, rec in (ai_table or {}).items():
        if funnel.find_record(merged, key) is not None:
            continue
        row = dict(rec)
        row.setdefault("src", SOURCE_XG)
        row["confidence"] = CONFIDENCE
        row["penalty_points"] = XG_PENALTY_POINTS
        row["label"] = "google_ai low confidence estimate, not measured xG"
        merged[key] = row
    return merged


def collect_xg(teams, structured_table, cache_path: Path,
               ask: Optional[Callable[[str], Optional[str]]],
               max_queries: int = DEFAULT_MAX_QUERIES,
               budget_s: float = DEFAULT_BUDGET_S,
               sleep_s: float = DEFAULT_SLEEP_S,
               sleep: Callable[[float], None] = time.sleep,
               clock: Callable[[], float] = time.monotonic,
               live: bool = False) -> dict:
    """Residual xG through AI Mode prose, Oracle parser, cache kept.

    Prior cache records are preserved: a run that matches nothing is
    a failed run, not a deletion signal. Captcha stops the run.
    ask=None with live=False is offline, preserved cache only.
    live=True invokes imported fetch_xg_fallback_table directly,
    verbatim Oracle browser code, serial cap max_workers=1.
    An injected ask is a test seam only, never production wiring.
    """
    xg_tool = oracle_tool("fetch_xg_fallback")
    core = oracle_tool("fetch_injuries_aimode")
    try:
        from scrape_fixtures import normalise
    except Exception:  # copied scraper deps absent: plain key fallback
        def normalise(name):
            return " ".join(str(name or "").lower().split())
    cache_path = Path(cache_path)
    table = load_json(cache_path, {})
    residual = residual_xg_teams(list(teams), structured_table)
    # Teams already in the AI cache are not re-queried.
    funnel = oracle_tool("xg_funnel")
    todo = [t for t in residual if funnel.find_record(table, t) is None]
    stats = {"teams": len(list(teams)), "residual": len(residual),
             "cached": len(residual) - len(todo), "queried": 0,
             "matched": 0, "over_cap": 0, "blocked": False,
             "deadline": False, "offline": ask is None}
    deadline = clock() + budget_s
    if live and ask is None and todo:
        capped = todo[:max(0, max_queries)]
        stats["over_cap"] += len(todo) - len(capped)
        stats["offline"] = False
        if capped and clock() < deadline:
            stats["queried"] = len(capped)
            fetched = asyncio.run(xg_tool.fetch_xg_fallback_table(
                capped, max_workers=1, wait_ms=4000))
            for key, rec in (fetched or {}).items():
                if funnel.find_record(table, key) is not None:
                    continue
                row = dict(rec)
                row.setdefault("src", SOURCE_XG)
                row["confidence"] = CONFIDENCE
                row["penalty_points"] = XG_PENALTY_POINTS
                row["label"] = ("google_ai low confidence estimate, "
                                "not measured xG")
                table[key] = row
                stats["matched"] += 1
            if fetched:
                write_json_atomic(cache_path, table)
        elif capped:
            stats["deadline"] = True
            stats["over_cap"] += len(capped)
            stats["queried"] = 0
        stats["table"] = table
        stats["merged"] = merge_xg_tables(structured_table, table)
        return stats
    empty_streak = 0
    for team in todo:
        if ask is None:
            continue
        if stats["queried"] >= max_queries:
            stats["over_cap"] += 1
            continue
        if clock() >= deadline:
            stats["deadline"] = True
            stats["over_cap"] += 1
            continue
        if stats["queried"]:
            sleep(max(0.0, sleep_s) + random.uniform(0, 2))
        query = xg_tool._QUERY_TMPL.format(team=team)
        text = ask(query)
        stats["queried"] += 1
        if text is not None and core.is_blocked_page(text):
            stats["blocked"] = True
            print("[google-ai-mode] Google served a captcha or unusual "
                  "traffic page. Stopping. Not bypassed.",
                  file=sys.stderr)
            break
        answer = core.extract_answer(text or "", query) if text else ""
        found = xg_tool._extract_xg_from_text(answer or text or "")
        if not found:
            empty_streak += 1
            if empty_streak >= MAX_EMPTY_STREAK:
                break
            continue
        empty_streak = 0
        key = normalise(team) or team.lower()
        table[key] = {
            "xgf": found["xgf"], "xga": found["xga"], "n": None,
            "div": "", "src": SOURCE_XG, "confidence": CONFIDENCE,
            "penalty_points": XG_PENALTY_POINTS,
            "label": "google_ai low confidence estimate, not measured xG",
            "fetched_at": datetime.now(tz=timezone.utc).date().isoformat(),
        }
        stats["matched"] += 1
        write_json_atomic(cache_path, table)
    if table and not cache_path.exists():
        write_json_atomic(cache_path, table)
    stats["table"] = table
    stats["merged"] = merge_xg_tables(structured_table, table)
    return stats


# ----------------------------------------------------------------- stats

def _usable_stats(event) -> bool:
    """True when structured stats already cover this fixture.

    GOAT events carry gismo season blocks. Oracle sidecar events
    carry recentMatchDetails and recentGoals. Either usable shape
    means AI Mode stats must not run for the fixture. AI Mode stats
    is gap fill only, exactly as Oracle ran it.
    """
    stats = event.get("stats") if isinstance(event, dict) else None
    if not isinstance(stats, dict) or not stats:
        return False
    if stats.get("error") and len(stats) <= 3:
        return False
    for key in ("recentMatchDetails", "recentGoals",
                "stats_season_tables", "stats_season_goals",
                "scoringConceding", "standings"):
        block = stats.get(key)
        if isinstance(block, dict) and block:
            return True
        if isinstance(block, list) and block:
            return True
    return False


def _kickoff_utc(event, date: str) -> str:
    raw = event.get("kickoff_utc")
    if isinstance(raw, str) and raw[:10] == date:
        return raw
    wat = event.get("kickoff_wat") or event.get("kickoff") or ""
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            parsed = datetime.strptime(str(wat)[:19], fmt)
            return (parsed - timedelta(hours=1)).strftime(
                "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            continue
    return date + "T12:00:00Z"


def sidecar_shape(events, date: str) -> list:
    """Adapt GOAT events to the shape Oracle select_fixtures reads.

    Gap fixtures get an empty stats block so the copied selector
    picks them. Covered fixtures keep their stats, so the selector
    skips them. Simulated fixtures stay skipped by the copied
    selector rule.
    """
    out = []
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        out.append({
            "eventId": str(ev.get("eventId") or ev.get("event_id") or ""),
            "home": ev.get("home") or "", "away": ev.get("away") or "",
            "league": ev.get("league") or ev.get("tournament_name") or "",
            "kickoff_utc": _kickoff_utc(ev, date),
            "marketCount": ev.get("marketCount")
            or ev.get("marketCount_listing") or 0,
            "stats": ev.get("stats") if _usable_stats(ev) else {},
        })
    return out


def stats_block_from_cache(entry: dict) -> Optional[dict]:
    """Remerge replacement: ok cache entry to sidecar stats block.

    remerge_sidecar_gaps was absent from the import. This rebuilds
    the minimal block the engine reads, provenance on every row.
    Returns None unless both sides validated ok in the copied
    Oracle validator. Nothing is invented: unknown half-time stays
    null, averages are plain means of validated rows with the
    sample count beside them.
    """
    if not isinstance(entry, dict) or entry.get("status") != "ok":
        return None
    sides = entry.get("sides") or {}
    details, goals_long, recent_goals, form = {}, {}, {}, {}
    for side in ("home", "away"):
        rows = (sides.get(side) or {}).get("rows") or []
        if len(rows) < 5:
            return None
        stamped = []
        for row in rows:
            item = dict(row)
            item["src"] = SOURCE_STATS
            item["confidence"] = CONFIDENCE
            stamped.append(item)
        details[side] = stamped[:5]
        goals_long[side] = stamped[5:10]
        n = len(stamped)
        recent_goals[side] = {
            "scored_avg": round(sum(r["gf"] for r in stamped) / n, 3),
            "conceded_avg": round(sum(r["ga"] for r in stamped) / n, 3),
            "n": n, "src": SOURCE_STATS, "confidence": CONFIDENCE,
        }
        letters = "".join(
            "W" if r["gf"] > r["ga"] else "D" if r["gf"] == r["ga"] else "L"
            for r in stamped[:5])
        form[side] = {
            "last5": letters, "w": letters.count("W"),
            "d": letters.count("D"), "l": letters.count("L"),
            "src": SOURCE_STATS, "confidence": CONFIDENCE,
        }
    return {
        "source": SOURCE_STATS, "confidence": CONFIDENCE,
        "label": "aimode low confidence last-ten results, validated rows only",
        "recentMatchDetails": details,
        "recentMatchDetails_goals_long": goals_long,
        "recentGoals": recent_goals, "form": form,
        "fetchedAt": entry.get("fetchedAt") or utc_now_iso(),
    }


def collect_stats(events, date: str, run_dir,
                  ask: Optional[Callable[[str], Optional[str]]],
                  max_queries: int = DEFAULT_MAX_QUERIES,
                  budget_s: float = DEFAULT_BUDGET_S,
                  timeout_s: float = DEFAULT_TIMEOUT_S,
                  sleep_s: float = DEFAULT_SLEEP_S) -> dict:
    """Gap-fixture stats through the copied Oracle collector.

    Flags mirror Oracle: ORACLE_STATS_AIMODE on by default, max 40,
    budget 600, timeout 45. Captcha returns blocked True; the CLI
    maps that to return code 3. One page at a time through ask.
    """
    stats_tool = oracle_tool("fetch_stats_aimode")
    if not stats_tool.env_on():
        return {"skipped": "ORACLE_STATS_AIMODE=off", "fixtures": 0,
                "ok": 0, "blocked": False}
    shaped = sidecar_shape(events, date)
    fixtures = stats_tool.select_fixtures(shaped, date, now=None)
    cache_dir = cache_root(run_dir) / "stats_aimode"
    result = stats_tool.collect(
        fixtures, date, cache_dir, ask, max_queries=max_queries,
        budget_s=budget_s, sleep_s=sleep_s, query_cost_s=timeout_s)
    result["gap_fixtures"] = [f["eventId"] for f in fixtures]
    result["cache_dir"] = str(cache_dir)
    return result


def apply_stats_cache(events, date: str, run_dir) -> dict:
    """Fill gap events from ok cache entries. Never overwrite stats.

    Returns counts and mutates copies in the returned events list.
    The input list is left alone so callers keep the raw acquire.
    """
    stats_tool = oracle_tool("fetch_stats_aimode")
    cache_dir = cache_root(run_dir) / "stats_aimode"
    out, filled, insufficient, covered = [], 0, 0, 0
    for ev in events or []:
        row = copy.deepcopy(ev) if isinstance(ev, dict) else ev
        if isinstance(row, dict):
            if _usable_stats(row):
                covered += 1
            else:
                eid = str(row.get("eventId") or row.get("event_id") or "")
                entry = load_json(
                    stats_tool.cache_file(cache_dir, date, eid), {})
                if entry:
                    entry = stats_tool.finalize(
                        entry, {"home": row.get("home") or "",
                                "away": row.get("away") or "",
                                "kickoff_utc": _kickoff_utc(row, date)},
                        date)
                block = stats_block_from_cache(entry)
                if block:
                    row["stats"] = block
                    row["stats_source"] = SOURCE_STATS
                    row["stats_confidence"] = CONFIDENCE
                    filled += 1
                elif entry:
                    insufficient += 1
        out.append(row)
    return {"events": out, "filled": filled,
            "insufficient": insufficient, "already_covered": covered}


# ------------------------------------------------- referee and injuries

def collect_referee_injuries(events, date: str, run_dir,
                             ask: Optional[Callable[[str], Optional[str]]],
                             max_queries: int = DEFAULT_MAX_QUERIES,
                             budget_s: float = DEFAULT_BUDGET_S,
                             sleep_s: float = DEFAULT_SLEEP_S) -> dict:
    """One shared query per fixture serves injuries and referee.

    Exactly the Oracle orchestrator shape: the live pass fills the
    shared raw-answer cache under the injuries budget, then referee
    entries parse offline from the same cache with zero new queries.
    Referee store and detail files land in the run folder tree.
    """
    core = oracle_tool("fetch_injuries_aimode")
    referee_tool = oracle_tool("fetch_referee_aimode")
    shaped = sidecar_shape(events, date)
    fixtures = core.select_fixtures(shaped, date)
    root = cache_root(run_dir)
    cache_file = root / "aimode" / ("raw_%s.json" % date)
    deadline = time.monotonic() + budget_s if ask else None
    stats = core.collect_answers(
        fixtures, date, cache_file, ask, max_queries=max_queries,
        sleep_s=sleep_s, deadline=deadline)
    cache = core.load_json(cache_file, {})
    injury_rows = core.build_entries(fixtures, cache)
    referee_rows = referee_tool.build_entries(fixtures, cache)
    store_path = root / "oracle-store" / "referee_assignments.json"
    merged = referee_tool.merge_into_store(referee_rows, date, store_path)
    injury_store = root / "oracle-store" / "injuries.json"
    core.merge_into_store(injury_rows, injury_store)
    write_json_atomic(root / "aimode" / ("referee_%s.json" % date),
                      {"date": date, "source": SOURCE_SHARED,
                       "generatedAt": utc_now_iso(),
                       "entries": referee_rows})
    write_json_atomic(root / "aimode" / ("injuries_%s.json" % date),
                      {"date": date, "source": SOURCE_SHARED,
                       "generatedAt": utc_now_iso(),
                       "entries": injury_rows})
    return {"fixtures": len(fixtures), "collect": stats,
            "injuries": injury_rows, "referee": referee_rows,
            "referee_found": sum(1 for r in referee_rows
                                 if r.get("status") == "found"),
            "referee_merged": merged, "blocked": bool(stats.get("blocked")),
            "cache_file": str(cache_file)}


# ---------------------------------------------------------------- census

def census_fields(events, xg_stats=None, shared=None,
                  stats_result=None) -> dict:
    """Consumption census fields for the AI Mode tier.

    Present counts consumed values with source and confidence.
    Attachment alone never counts. These fields join the board
    data consumption census beside expected goals and referee.
    """
    rows = [e for e in (events or []) if isinstance(e, dict)]
    aimode_stats = [e for e in rows
                    if (e.get("stats") or {}).get("source") == SOURCE_STATS]
    census = {
        "aimode_stats": {
            "present": len(aimode_stats), "of": len(rows),
            "absent": len(rows) - len(aimode_stats),
            "sources": {SOURCE_STATS: len(aimode_stats)}
            if aimode_stats else {},
            "confidence": CONFIDENCE},
    }
    if xg_stats is not None:
        table = xg_stats.get("table") or {}
        census["aimode_xg_teams"] = {
            "present": len(table), "of": xg_stats.get("teams", 0),
            "residual": xg_stats.get("residual", 0),
            "sources": {SOURCE_XG: len(table)} if table else {},
            "confidence": CONFIDENCE,
            "penalty_points": XG_PENALTY_POINTS}
    if shared is not None:
        census["aimode_referee"] = {
            "present": shared.get("referee_found", 0),
            "of": shared.get("fixtures", 0),
            "sources": {SOURCE_SHARED: shared.get("referee_found", 0)}
            if shared.get("referee_found") else {},
            "confidence": CONFIDENCE}
        known = sum(1 for r in shared.get("injuries") or []
                    if r.get("status") != "unknown")
        census["aimode_injuries"] = {
            "present": known, "of": shared.get("fixtures", 0),
            "sources": {SOURCE_SHARED: known} if known else {},
            "confidence": CONFIDENCE}
    if stats_result is not None:
        census["aimode_stats_run"] = {
            "gap_fixtures": len(stats_result.get("gap_fixtures") or []),
            "ok": stats_result.get("ok", 0),
            "queried": stats_result.get("queried", 0),
            "blocked": bool(stats_result.get("blocked")),
            "confidence": CONFIDENCE}
    return census


# -------------------------------------------------------------------- CLI

def _teams_from_events(events) -> list:
    teams = []
    for ev in events or []:
        if isinstance(ev, dict):
            for side in ("home", "away"):
                name = ev.get(side)
                if name and name not in teams:
                    teams.append(name)
    return teams


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Google AI Mode gap fill, Oracle wiring, GOAT plumbing.")
    ap.add_argument("--run-dir", required=True,
                    help="Run folder. Caches land in run-dir/google_ai_mode.")
    ap.add_argument("--date", required=True, help="Run date YYYY-MM-DD.")
    ap.add_argument("--events", help="Events JSON list to gap fill.")
    ap.add_argument("--structured-xg",
                    help="Structured xG table JSON merged before AI Mode.")
    ap.add_argument("--mode", default="all",
                    choices=("all", "stats", "xg", "referee-injuries"))
    ap.add_argument("--max-queries", type=int,
                    default=DEFAULT_MAX_QUERIES)
    ap.add_argument("--budget-s", type=float, default=DEFAULT_BUDGET_S)
    ap.add_argument("--timeout-s", type=float, default=DEFAULT_TIMEOUT_S)
    ap.add_argument("--sleep-s", type=float, default=DEFAULT_SLEEP_S)
    ap.add_argument("--offline", action="store_true",
                    help="Cache only. No browser, no queries.")
    args = ap.parse_args(argv)

    run_dir = Path(args.run_dir)
    events = load_json(Path(args.events), []) if args.events else []
    if isinstance(events, dict):
        events = events.get("events") or []
    structured = (load_json(Path(args.structured_xg), {})
                  if args.structured_xg else {})

    summary = {"date": args.date, "source": SOURCE_SHARED,
               "confidence": CONFIDENCE, "generatedAt": utc_now_iso(),
               "browser_error": None,
               "browser": "oracle verbatim LiveAsker, StatsAsker and "
                          "fetch_xg_fallback_table; VM egress "
                          "plumbing around it (relay health, NSS CA "
                          "trust, process proxy environment), Peter "
                          "approved 24 Dec 2026 12:59 WAT"}
    live_ok = not args.offline
    if live_ok:
        egress = vm_egress_preflight()
        summary["egress_plumbing"] = egress
        if not egress["ok"]:
            live_ok = False
            summary["browser_error"] = ("VM egress preflight failed: "
                                        + egress["error"])
            print("[google-ai-mode] WARN: %s. Cache only."
                  % summary["browser_error"], file=sys.stderr)
    blocked = False
    spent = [0]
    shared = stats_result = xg_stats = None

    def counted(ask):
        def wrapper(query):
            spent[0] += 1
            return ask(query)
        return wrapper

    def tier_ask(kind):
        """Start the verbatim Oracle asker for one tier, or offline."""
        if not live_ok:
            return None, None
        try:
            asker = start_asker(kind, args.timeout_s)
            return asker, counted(asker.ask)
        except Exception as exc:
            summary["browser_error"] = "%s: %s" % (
                type(exc).__name__, exc)
            print("[google-ai-mode] WARN: cannot start %s asker (%s). "
                  "Cache only." % (kind, summary["browser_error"]),
                  file=sys.stderr)
            return None, None

    if args.mode in ("all", "referee-injuries") and events:
        asker, live_ask = tier_ask("shared")
        try:
            shared = collect_referee_injuries(
                events, args.date, run_dir, live_ask,
                max_queries=args.max_queries, budget_s=args.budget_s,
                sleep_s=args.sleep_s)
        finally:
            if asker:
                asker.close()
        summary["referee_injuries"] = {
            k: shared[k] for k in
            ("fixtures", "collect", "referee_found",
             "referee_merged", "blocked")}
        blocked = blocked or shared["blocked"]
    remaining = max(0, args.max_queries - spent[0])
    if args.mode in ("all", "stats") and events and not blocked:
        asker, live_ask = tier_ask("stats") if remaining else (None, None)
        try:
            stats_result = collect_stats(
                events, args.date, run_dir, live_ask,
                max_queries=remaining, budget_s=args.budget_s,
                timeout_s=args.timeout_s, sleep_s=args.sleep_s)
        finally:
            if asker:
                asker.close()
        applied = apply_stats_cache(events, args.date, run_dir)
        events = applied["events"]
        summary["stats"] = {k: v for k, v in stats_result.items()
                            if k != "gap_fixtures"}
        summary["stats"]["gap_fixtures"] = len(
            stats_result.get("gap_fixtures") or [])
        summary["stats_applied"] = {
            k: applied[k] for k in
            ("filled", "insufficient", "already_covered")}
        blocked = blocked or bool(stats_result.get("blocked"))
        write_json_atomic(run_dir / "events_aimode.json", events)
    remaining = max(0, args.max_queries - spent[0])
    if args.mode in ("all", "xg") and events and not blocked:
        xg_stats = collect_xg(
            _teams_from_events(events), structured,
            cache_root(run_dir) / "xg" / "ai_mode_xg.json", None,
            max_queries=remaining, budget_s=args.budget_s,
            sleep_s=args.sleep_s,
            live=bool(live_ok and remaining))
        spent[0] += xg_stats.get("queried", 0)
        summary["xg"] = {k: v for k, v in xg_stats.items()
                         if k not in ("table", "merged")}
        write_json_atomic(cache_root(run_dir) / "xg" /
                          "team_xg_table_merged.json",
                          xg_stats["merged"])
        blocked = blocked or bool(xg_stats.get("blocked"))
    summary["queries_spent"] = spent[0]
    summary["blocked"] = blocked
    summary["census"] = census_fields(events, xg_stats, shared,
                                      stats_result)
    write_json_atomic(run_dir / "google_ai_mode.json", summary)
    print("[google-ai-mode] %s mode=%s queries=%d blocked=%s -> %s"
          % (args.date, args.mode, summary.get("queries_spent", 0),
             blocked, run_dir / "google_ai_mode.json"))
    if blocked:
        print("[google-ai-mode] BLOCKED by Google captcha or unusual "
              "traffic page. Not bypassed.", file=sys.stderr)
        return 3
    if summary.get("browser_error") and not args.offline:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
