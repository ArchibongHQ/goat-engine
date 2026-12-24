"""Google AI Mode backfill plumbing for GOAT (Peter policy 24 Dec 2026).

Imported Oracle tools in oracle_imported/tools stay unmodified. Their
query templates, parsers and validators judge every answer. GOAT
plumbing owns queueing, caches, route choice and downstream shape.

Policy, superseding the earlier residual-tier limits:
- Fill only data gaps Sportradar, gismo or SportyBet does not supply
  but analysis needs: expected goals for both teams on every daily
  fixture where structured expected goals are absent, recent-results
  stats for missing or thin fixtures, and referee or injuries where
  those fields are missing. Structured, gismo and SportyBet values
  are never overwritten.
- No GOAT query cap and no fixed budget cap. The work queue is sized
  from the actual gap count. A stage deadline can come from the
  acquisition window or the next kickoff outside the thirty-minute
  buffer. Work not reached stays in the resumable cache queue for
  the next pass or another route. It is deferred, never discarded
  as over a cap.
- Priority is earliest future kickoff outside the buffer, then
  market count, then missing or thin severity.
- One browser page answers many queries in sequence. Cloud workers
  each own one sequential same-page batch and batches run in
  parallel. The virtual-machine route invokes Oracle askers
  verbatim. A captcha blocks that route only. The queue switches
  to another lawful route when one exists. No solver is added.
- Provenance stays in acquisition cache and audit metadata only.
  Downstream events, stores, census and analysis fields are
  source-neutral: no google_ai tag, no low-confidence label and no
  confidence penalty or gate from this tier. The data is used.
- Backfill runs after acquisition and enrichment and before
  analysis. apply_backfill_to_events fills only missing fields in
  the exact shapes story analysis and Tier 1 read, and the census
  counts gap, queried, answered, parsed and consumed separately.

Deviation table: Oracle browser and parser code is invoked verbatim.
GOAT differences are run-folder caches, queue sizing from gaps,
per-fixture collector calls so Oracle empty-answer streaks cannot
stop later fixtures, route switching after a route captcha,
approved virtual-machine egress plumbing, cloud raw-text seam, and
source-neutral downstream normalization at the plumbing boundary.
The atomic_io shim and stats remerge transform remain because those
Oracle files were absent from the import.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import random
import re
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

# Cache and audit provenance only. These values must not reach
# downstream events, stores, census or analysis.
SOURCE_STATS = "aimode"
SOURCE_XG = "google_ai"
SOURCE_SHARED = "google_ai_mode"
CONFIDENCE = "low"
AI_SOURCE_TAGS = {SOURCE_STATS, SOURCE_XG, SOURCE_SHARED}
# No query or budget cap by default. None means queue-sized work.
DEFAULT_MAX_QUERIES = None
DEFAULT_BUDGET_S = None
DEFAULT_TIMEOUT_S = 45.0
DEFAULT_SLEEP_S = 0.0
KICKOFF_BUFFER_MINUTES = 30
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


def normalise_downstream(value):
    """Strip AI provenance and penalties at the plumbing boundary.

    Cache and audit records keep provenance. Anything analysis,
    stores or census reads gets plain usable data with no google_ai
    tag, no low-confidence label and no penalty field.
    """
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if key in ("confidence", "penalty_points", "label"):
                continue
            if key in ("src", "source") and item in AI_SOURCE_TAGS:
                continue
            out[key] = normalise_downstream(item)
        return out
    if isinstance(value, list):
        return [normalise_downstream(item) for item in value]
    return value


def _parse_kickoff(event, date):
    raw = _kickoff_utc(event, date) if "_kickoff_utc" in globals() else None
    try:
        return datetime.strptime(raw, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _priority_key(event, date, severity=0, now=None):
    """Future kickoff first, then market count, then severity."""
    now = now or datetime.now(tz=timezone.utc)
    kickoff = _parse_kickoff(event, date)
    buffer = timedelta(minutes=KICKOFF_BUFFER_MINUTES)
    usable = bool(kickoff and kickoff - buffer > now)
    market = event.get("marketCount") or event.get(
        "marketCount_listing") or 0
    try:
        market = float(market)
    except (TypeError, ValueError):
        market = 0.0
    stamp = kickoff.timestamp() if kickoff else float("inf")
    return (0 if usable else 1, stamp, -market, -float(severity or 0),
            str(event.get("eventId") or ""))


def sort_by_priority(events, date, severity_by_id=None, now=None):
    severity_by_id = severity_by_id or {}
    return sorted(
        [e for e in events or [] if isinstance(e, dict)],
        key=lambda e: _priority_key(
            e, date, severity_by_id.get(str(e.get("eventId") or ""), 0),
            now=now))


def stage_deadline_epoch(events, date, now=None,
                         explicit_deadline_epoch=None):
    """Acquisition deadline from explicit window or next kickoff.

    The explicit stage deadline wins. Otherwise the first kickoff
    still outside the thirty-minute buffer bounds this pass. Queue
    priority spends that window on the fixtures that need data
    first. Remaining work stays cached and resumable.
    """
    if explicit_deadline_epoch:
        return float(explicit_deadline_epoch)
    now = now or datetime.now(tz=timezone.utc)
    buffer = timedelta(minutes=KICKOFF_BUFFER_MINUTES)
    deadlines = []
    for event in events or []:
        kickoff = _parse_kickoff(event, date)
        if kickoff and kickoff - buffer > now:
            deadlines.append((kickoff - buffer).timestamp())
    return min(deadlines) if deadlines else None


def _budget_seconds(deadline_epoch=None, budget_s=None, clock=None):
    if deadline_epoch:
        clock = clock or time.time
        return max(0.0, float(deadline_epoch) - clock())
    if budget_s is not None:
        return max(0.0, float(budget_s))
    return None


def _oracle_budget(deadline_epoch=None, budget_s=None):
    seconds = _budget_seconds(deadline_epoch, budget_s)
    # Oracle collectors take a numeric budget. Queue-sized work with
    # no stage deadline gets a horizon far beyond one acquisition
    # pass. The queue itself, not this number, bounds the work.
    return 10 ** 9 if seconds is None else seconds


def worker_count_for_queue(queue_size, workers=None):
    """Parallel same-page workers sized to queue and machine.

    This is resource scheduling, not a data cap. Every queued item
    is assigned to a worker batch and batches drain fully.
    """
    if queue_size <= 0:
        return 0
    if workers:
        return max(1, min(int(workers), queue_size))
    return max(1, min(queue_size, (os.cpu_count() or 4) * 2))


def same_page_batches(entries, workers=None):
    """Partition a queue into sequential same-page worker batches."""
    rows = list(entries or [])
    count = worker_count_for_queue(len(rows), workers)
    batches = [[] for _ in range(count)]
    for index, entry in enumerate(rows):
        batches[index % count].append(entry)
    return [batch for batch in batches if batch]


def run_query_queue(entries, ask_routes, workers=None):
    """Run cloud or agent ask routes over a full query queue.

    Each worker runs one batch in sequence, modelling one browser
    page answering many queries. Batches run in parallel. A captcha
    answer blocks that route for later items in the batch and the
    item is retried on the next lawful route. No solver is used.
    Returns answers by query plus per-query route status. Cache
    writing stays with the Oracle collectors that parse answers.
    """
    from concurrent.futures import ThreadPoolExecutor

    rows = list(entries or [])
    routes = [(str(name), ask) for name, ask in (ask_routes or [])
              if callable(ask)]
    core = oracle_tool("fetch_injuries_aimode")
    answers, status = {}, {}
    if not rows or not routes:
        return {"answers": answers, "status": status,
                "queried": 0, "answered": 0, "blocked_routes": []}
    blocked_routes = set()
    lock = __import__("threading").Lock()

    def run_batch(batch):
        local_blocked = set()
        for entry in batch:
            query = entry.get("query") if isinstance(entry, dict) else entry
            if not query:
                continue
            outcome = "empty"
            for route_name, ask in routes:
                if route_name in local_blocked:
                    continue
                try:
                    text = ask(query)
                except Exception as exc:  # route failure, try next
                    outcome = "error:%s" % type(exc).__name__
                    continue
                if text is not None and core.is_blocked_page(text):
                    local_blocked.add(route_name)
                    with lock:
                        blocked_routes.add(route_name)
                    outcome = "route_blocked"
                    continue
                if isinstance(text, str) and text.strip():
                    with lock:
                        answers[query] = text
                        status[query] = {"status": "answered",
                                         "route": route_name}
                    outcome = "answered"
                    break
                outcome = "empty"
            if outcome != "answered":
                with lock:
                    status.setdefault(query, {"status": outcome,
                                              "route": None})

    batches = same_page_batches(rows, workers)
    if len(batches) == 1:
        run_batch(batches[0])
    else:
        with ThreadPoolExecutor(max_workers=len(batches)) as pool:
            list(pool.map(run_batch, batches))
    return {"answers": answers, "status": status,
            "queried": len(status), "answered": len(answers),
            "blocked_routes": sorted(blocked_routes),
            "workers": len(batches)}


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
    covered the team. Backfill queries every team without a structured record.
    """
    funnel = oracle_tool("xg_funnel")
    table = structured_table if isinstance(structured_table, dict) else {}
    return [t for t in teams if funnel.find_record(table, t) is None]


def merge_xg_tables(structured_table, ai_table) -> dict:
    """Structured first, backfill last, structured always wins.

    Backfill rows are normalised downstream: usable expected-goals
    values only, no google_ai tag, confidence label or penalty.
    """
    merged = dict(structured_table or {})
    funnel = oracle_tool("xg_funnel")
    for key, rec in (ai_table or {}).items():
        if funnel.find_record(merged, key) is not None:
            continue
        merged[key] = normalise_downstream(dict(rec))
    return merged


def collect_xg(teams, structured_table, cache_path: Path,
               ask: Optional[Callable[[str], Optional[str]]] = None,
               max_queries: Optional[int] = None,
               budget_s: Optional[float] = None,
               sleep_s: float = DEFAULT_SLEEP_S,
               sleep: Callable[[float], None] = time.sleep,
               clock: Callable[[], float] = time.monotonic,
               live: bool = False,
               deadline_epoch: Optional[float] = None,
               ask_routes=None,
               team_priorities=None) -> dict:
    """Expected goals for every team still missing structured data.

    Both teams from every daily fixture enter the queue when their
    structured record is absent. No query cap and no fixed budget
    cap apply by default. max_queries and budget_s remain explicit
    caller controls for tests or a named stage window, never the
    default policy. Cached teams are not re-queried. Empty answers
    do not stop later teams. A captcha blocks that route and the
    remaining queue switches route when another route is supplied.
    """
    xg_tool = oracle_tool("fetch_xg_fallback")
    core = oracle_tool("fetch_injuries_aimode")
    try:
        from scrape_fixtures import normalise
    except Exception:
        def normalise(name):
            return " ".join(str(name or "").lower().split())
    teams = list(dict.fromkeys([t for t in teams or [] if t]))
    priorities = team_priorities or {}
    teams.sort(key=lambda t: priorities.get(t, (0, 0, t)))
    cache_path = Path(cache_path)
    table = load_json(cache_path, {})
    residual = residual_xg_teams(teams, structured_table)
    funnel = oracle_tool("xg_funnel")
    todo = [t for t in residual if funnel.find_record(table, t) is None]
    stats = {"teams": len(teams), "gap": len(residual),
             "residual": len(residual),
             "cached": len(residual) - len(todo), "queried": 0,
             "answered": 0, "parsed": 0, "matched": 0,
             "consumed": 0, "deferred": 0,
             "blocked": False, "route_blocked": False,
             "blocked_routes": [], "deadline": False,
             "offline": ask is None and not ask_routes and not live,
             "remaining_teams": []}
    budget = _budget_seconds(deadline_epoch, budget_s, clock=time.time)
    deadline = None if budget is None else clock() + budget
    if max_queries is not None:
        stats["deferred"] += max(0, len(todo) - max(0, max_queries))
        todo = todo[:max(0, max_queries)]
    if deadline is not None and clock() >= deadline and todo:
        stats["deadline"] = True
        stats["deferred"] += len(todo)
        stats["remaining_teams"] = list(todo)
        todo = []
    if live and ask is None and not ask_routes and todo:
        workers = worker_count_for_queue(len(todo))
        stats["offline"] = False
        stats["queried"] = len(todo)
        stats["workers"] = workers
        fetched = asyncio.run(xg_tool.fetch_xg_fallback_table(
            todo, max_workers=workers, wait_ms=4000))
        for key, rec in (fetched or {}).items():
            if funnel.find_record(table, key) is not None:
                continue
            table[key] = dict(rec)  # cache provenance retained here
            stats["answered"] += 1
            stats["parsed"] += 1
            stats["matched"] += 1
        if fetched:
            write_json_atomic(cache_path, table)
        stats["remaining_teams"] = [
            t for t in todo if funnel.find_record(table, t) is None]
        stats["table"] = table
        stats["merged"] = merge_xg_tables(structured_table, table)
        stats["consumed"] = sum(
            1 for t in residual
            if funnel.find_record(stats["merged"], t) is not None)
        return stats
    routes = list(ask_routes or [])
    if ask is not None:
        routes.insert(0, ("primary", ask))
    blocked_routes = set()
    for team in todo:
        if deadline is not None and clock() >= deadline:
            stats["deadline"] = True
            stats["deferred"] += 1
            stats["remaining_teams"].append(team)
            continue
        query = xg_tool._QUERY_TMPL.format(team=team)
        found = None
        answered = False
        for route_name, route_ask in routes:
            if route_name in blocked_routes:
                continue
            if stats["queried"] and sleep_s:
                sleep(max(0.0, sleep_s))
            text = route_ask(query)
            stats["queried"] += 1
            if text is not None and core.is_blocked_page(text):
                blocked_routes.add(route_name)
                stats["route_blocked"] = True
                continue
            if not text:
                continue
            answered = True
            answer = core.extract_answer(text, query)
            found = xg_tool._extract_xg_from_text(answer or text)
            if found:
                break
        if answered:
            stats["answered"] += 1
        if not found:
            stats["remaining_teams"].append(team)
            continue
        key = normalise(team) or team.lower()
        table[key] = {
            "xgf": found["xgf"], "xga": found["xga"], "n": None,
            "div": "", "src": SOURCE_XG, "confidence": CONFIDENCE,
            "fetched_at": datetime.now(tz=timezone.utc).date().isoformat(),
        }
        stats["parsed"] += 1
        stats["matched"] += 1
        write_json_atomic(cache_path, table)
    stats["blocked_routes"] = sorted(blocked_routes)
    stats["blocked"] = bool(todo and routes and
                             len(blocked_routes) >= len(routes) and
                             not stats["matched"])
    if table and not cache_path.exists():
        write_json_atomic(cache_path, table)
    stats["table"] = table
    stats["merged"] = merge_xg_tables(structured_table, table)
    stats["consumed"] = sum(
        1 for t in residual
        if funnel.find_record(stats["merged"], t) is not None)
    return stats


# ----------------------------------------------------------------- stats

def _stats_side_sample(stats, side):
    for key in ("recentMatchDetails", "recentMatchDetails_long",
                "recentMatchDetails_goals_long"):
        block = stats.get(key)
        rows = block.get(side) if isinstance(block, dict) else None
        if isinstance(rows, list) and rows:
            return len(rows)
    recent = stats.get("recentGoals")
    row = recent.get(side) if isinstance(recent, dict) else None
    if isinstance(row, dict):
        try:
            return int(row.get("n") or 0)
        except (TypeError, ValueError):
            return 0
    return 0


def stats_gap(event) -> dict:
    """Missing or thin recent-results gap for one fixture.

    Season tables alone do not prove recent form is present. A
    fixture is a gap when either side lacks at least five recent
    rows or a recent-goals sample. Existing structured blocks stay
    in place and are only filled where a subfield is missing.
    """
    stats = event.get("stats") if isinstance(event, dict) else None
    if not isinstance(stats, dict) or not stats or (
            stats.get("error") and len(stats) <= 3):
        return {"gap": True, "severity": 3,
                "reasons": ["stats_missing"],
                "samples": {"home": 0, "away": 0}}
    samples = {side: _stats_side_sample(stats, side)
               for side in ("home", "away")}
    reasons = ["%s_recent_sample_%d" % (side, samples[side])
               for side in ("home", "away") if samples[side] < 5]
    if reasons:
        return {"gap": True,
                "severity": 3 if min(samples.values()) == 0 else 2,
                "reasons": reasons, "samples": samples}
    return {"gap": False, "severity": 0, "reasons": [],
            "samples": samples}


def _usable_stats(event) -> bool:
    """True only when recent-results data is not missing or thin."""
    return not stats_gap(event)["gap"]


def _kickoff_utc(event, date: str) -> str:
    raw = event.get("kickoff_utc")
    if isinstance(raw, str) and raw[:10] == date:
        return raw
    wat = str(event.get("kickoff_wat") or event.get("kickoff") or "")
    try:
        parsed = datetime.fromisoformat(wat.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            return parsed.astimezone(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            parsed = datetime.strptime(wat[:19], fmt)
            return (parsed - timedelta(hours=1)).strftime(
                "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            continue
    return date + "T12:00:00Z"


def sidecar_shape(events, date: str) -> list:
    """Adapt GOAT events to the shape Oracle selectors read.

    Missing or thin stats fixtures get an empty stats block so the
    copied selector picks them. Covered fixtures keep their stats.
    Original event fields ride along for gap checks and priority.
    """
    out = []
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        row = dict(ev)
        row.update({
            "eventId": str(ev.get("eventId") or ev.get("event_id") or ""),
            "home": ev.get("home") or "", "away": ev.get("away") or "",
            "league": ev.get("league") or ev.get("tournament_name") or "",
            "kickoff_utc": _kickoff_utc(ev, date),
            "marketCount": ev.get("marketCount")
            or ev.get("marketCount_listing") or 0,
            "stats": ev.get("stats") if _usable_stats(ev) else {},
        })
        out.append(row)
    return out


def stats_block_from_cache(entry: dict) -> Optional[dict]:
    """Ok cache entry to source-neutral sidecar stats block.

    Returns None unless both sides validated ok in the copied
    Oracle validator. Unknown half-time stays null. Averages are
    plain means of validated rows with sample counts beside them.
    """
    if not isinstance(entry, dict) or entry.get("status") != "ok":
        return None
    sides = entry.get("sides") or {}
    details, goals_long, recent_goals, form = {}, {}, {}, {}
    for side in ("home", "away"):
        rows = (sides.get(side) or {}).get("rows") or []
        if len(rows) < 5:
            return None
        stamped = [normalise_downstream(dict(row)) for row in rows]
        details[side] = stamped[:5]
        goals_long[side] = stamped[5:10]
        n = len(stamped)
        recent_goals[side] = {
            "scored_avg": round(sum(r["gf"] for r in stamped) / n, 3),
            "conceded_avg": round(sum(r["ga"] for r in stamped) / n, 3),
            "n": n,
        }
        letters = "".join(
            "W" if r["gf"] > r["ga"] else "D" if r["gf"] == r["ga"] else "L"
            for r in stamped[:5])
        form[side] = {
            "last5": letters, "w": letters.count("W"),
            "d": letters.count("D"), "l": letters.count("L"),
        }
    return {
        "recentMatchDetails": details,
        "recentMatchDetails_goals_long": goals_long,
        "recentGoals": recent_goals, "form": form,
        "fetchedAt": entry.get("fetchedAt") or utc_now_iso(),
    }


def _fill_missing(existing, incoming):
    """Fill absent or empty subfields only. Existing data wins."""
    if not isinstance(existing, dict) or not existing:
        return copy.deepcopy(incoming), True
    out = copy.deepcopy(existing)
    changed = False
    for key, value in (incoming or {}).items():
        current = out.get(key)
        if current in (None, "", [], {}):
            out[key] = copy.deepcopy(value)
            changed = True
        elif isinstance(current, dict) and isinstance(value, dict):
            merged, sub_changed = _fill_missing(current, value)
            if sub_changed:
                out[key] = merged
                changed = True
    return out, changed


def collect_stats(events, date: str, run_dir,
                  ask: Optional[Callable[[str], Optional[str]]] = None,
                  max_queries: Optional[int] = None,
                  budget_s: Optional[float] = None,
                  timeout_s: float = DEFAULT_TIMEOUT_S,
                  sleep_s: float = DEFAULT_SLEEP_S,
                  deadline_epoch: Optional[float] = None,
                  ask_routes=None, now=None) -> dict:
    """Missing or thin stats through the copied Oracle collector.

    The queue is every gap fixture in priority order. Oracle collect
    runs per fixture, so its three-empty streak cannot stop later
    fixtures and a captcha switches route for the remaining queue.
    No query or budget cap applies unless a caller names a stage
    deadline. Cache writes after every answer keep the queue
    resumable.
    """
    stats_tool = oracle_tool("fetch_stats_aimode")
    if not stats_tool.env_on():
        return {"skipped": "ORACLE_STATS_AIMODE=off", "fixtures": 0,
                "gap": 0, "queried": 0, "answered": 0, "parsed": 0,
                "ok": 0, "blocked": False, "remaining_fixtures": []}
    shaped = sidecar_shape(events, date)
    gaps = {f["eventId"]: stats_gap(
        next((e for e in events or []
              if str(e.get("eventId") or e.get("event_id") or "") ==
              f["eventId"]), f)) for f in shaped}
    fixtures = [f for f in shaped if gaps[f["eventId"]]["gap"]]
    fixtures = sort_by_priority(
        fixtures, date,
        {eid: gap["severity"] for eid, gap in gaps.items()}, now=now)
    # Copied selector still decides simulated and date eligibility.
    eligible_ids = {f["eventId"] for f in stats_tool.select_fixtures(
        fixtures, date, now=None)}
    fixtures = [f for f in fixtures if f["eventId"] in eligible_ids]
    cache_dir = cache_root(run_dir) / "stats_aimode"
    routes = list(ask_routes or [])
    if ask is not None:
        routes.insert(0, ("primary", ask))
    aggregate = {"events": len(fixtures), "fixtures": len(fixtures),
                 "gap": len(fixtures), "queried": 0, "cached_sides": 0,
                 "answered": 0, "parsed": 0, "ok": 0,
                 "insufficient": 0, "deferred": 0,
                 "deadline": False, "blocked": False,
                 "route_blocked": False, "blocked_routes": [],
                 "errors": 0, "no_json": 0,
                 "gap_fixtures": [f["eventId"] for f in fixtures],
                 "gap_reasons": {f["eventId"]: gaps[f["eventId"]]["reasons"]
                                 for f in fixtures},
                 "remaining_fixtures": [], "cache_dir": str(cache_dir)}
    blocked_routes = set()
    queries_left = max_queries
    for fixture in fixtures:
        if deadline_epoch and time.time() >= deadline_epoch:
            aggregate["deadline"] = True
            aggregate["deferred"] += 1
            aggregate["remaining_fixtures"].append(fixture["eventId"])
            continue
        if queries_left is not None and queries_left <= 0:
            aggregate["deferred"] += 1
            aggregate["remaining_fixtures"].append(fixture["eventId"])
            continue
        result = None
        route_options = [(name, route_ask) for name, route_ask in routes
                         if name not in blocked_routes] or [(None, None)]
        for route_name, route_ask in route_options:
            per_fixture_cap = 2 if queries_left is None else min(
                2, queries_left)
            result = stats_tool.collect(
                [fixture], date, cache_dir, route_ask,
                max_queries=per_fixture_cap,
                budget_s=_oracle_budget(deadline_epoch, budget_s),
                sleep_s=sleep_s, query_cost_s=timeout_s)
            aggregate["queried"] += result.get("queried", 0)
            if queries_left is not None:
                queries_left -= result.get("queried", 0)
            if result.get("blocked") and route_name:
                blocked_routes.add(route_name)
                aggregate["route_blocked"] = True
                continue
            break
        result = result or {}
        for key in ("cached_sides", "ok", "insufficient", "errors",
                    "no_json"):
            aggregate[key] += result.get(key, 0)
        if result.get("deadline"):
            aggregate["deadline"] = True
        entry = load_json(stats_tool.cache_file(
            cache_dir, date, fixture["eventId"]), {})
        if entry.get("status") == "ok":
            aggregate["answered"] += 1
            aggregate["parsed"] += 1
        else:
            aggregate["remaining_fixtures"].append(fixture["eventId"])
    aggregate["blocked_routes"] = sorted(blocked_routes)
    aggregate["blocked"] = bool(
        routes and len(blocked_routes) >= len(routes) and
        aggregate["remaining_fixtures"] and not aggregate["ok"])
    return aggregate


def apply_stats_cache(events, date: str, run_dir) -> dict:
    """Fill missing or thin stats subfields. Never overwrite data."""
    stats_tool = oracle_tool("fetch_stats_aimode")
    cache_dir = cache_root(run_dir) / "stats_aimode"
    out, filled, insufficient, covered = [], 0, 0, 0
    for ev in events or []:
        row = copy.deepcopy(ev) if isinstance(ev, dict) else ev
        if isinstance(row, dict):
            if not stats_gap(row)["gap"]:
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
                    merged, changed = _fill_missing(
                        row.get("stats") if isinstance(
                            row.get("stats"), dict) else {}, block)
                    if changed:
                        row["stats"] = merged
                        fields = row.setdefault("backfill_fields", [])
                        if "stats" not in fields:
                            fields.append("stats")
                        filled += 1
                    else:
                        covered += 1
                elif entry:
                    insufficient += 1
        out.append(row)
    return {"events": out, "filled": filled, "consumed": filled,
            "insufficient": insufficient, "already_covered": covered}


# ------------------------------------------------- referee and injuries

def _nested_value(value):
    if isinstance(value, dict) and "value" in value:
        return value.get("value")
    return value


def referee_injuries_gap(event) -> dict:
    """Referee or injuries fields missing from acquired data."""
    event = event if isinstance(event, dict) else {}
    enrichment = event.get("enrichment") or {}
    inner = enrichment.get("enrichment") or {} if isinstance(
        enrichment, dict) else {}
    referee = event.get("referee")
    if not referee and isinstance(inner, dict):
        block = inner.get("referee") or {}
        if isinstance(block, dict):
            referee = (_nested_value(block.get("referee")) or
                       _nested_value(block.get("referee_livescore")) or
                       _nested_value(block.get("referee_gismo")))
    injuries = event.get("injuries")
    if injuries in (None, "", [], {}):
        injuries = enrichment.get("injuries") if isinstance(
            enrichment, dict) else None
    if injuries in (None, "", [], {}):
        stats = event.get("stats") or {}
        injuries = stats.get("stats_season_injuries") if isinstance(
            stats, dict) else None
    reasons = []
    if not referee:
        reasons.append("referee_missing")
    if injuries in (None, "", [], {}):
        reasons.append("injuries_missing")
    return {"gap": bool(reasons), "severity": len(reasons),
            "reasons": reasons}


def _normalise_store_file(path: Path, list_key: str) -> None:
    """Strip provenance from a downstream consumer store in place."""
    payload = load_json(path, {})
    rows = payload.get(list_key) if isinstance(payload, dict) else None
    if isinstance(rows, list):
        payload[list_key] = [normalise_downstream(row) for row in rows]
        write_json_atomic(path, payload)


def collect_referee_injuries(events, date: str, run_dir,
                             ask: Optional[Callable[[str], Optional[str]]] = None,
                             max_queries: Optional[int] = None,
                             budget_s: Optional[float] = None,
                             sleep_s: float = DEFAULT_SLEEP_S,
                             deadline_epoch: Optional[float] = None,
                             ask_routes=None, now=None) -> dict:
    """Shared referee and injuries backfill for gap fixtures only.

    One Oracle query per fixture fills the shared raw-answer cache.
    Referee and injury entries parse offline from that cache. The
    queue has no query or budget cap by default, runs in priority
    order, resumes from cache, and switches route after a captcha.
    Detail files keep audit provenance. Consumer stores and returned
    rows are source-neutral.
    """
    core = oracle_tool("fetch_injuries_aimode")
    referee_tool = oracle_tool("fetch_referee_aimode")
    shaped = sidecar_shape(events, date)
    originals = {str(e.get("eventId") or e.get("event_id") or ""): e
                 for e in events or [] if isinstance(e, dict)}
    gaps = {f["eventId"]: referee_injuries_gap(
        originals.get(f["eventId"], f)) for f in shaped}
    fixtures = [f for f in shaped if gaps[f["eventId"]]["gap"]]
    fixtures = sort_by_priority(
        fixtures, date,
        {eid: gap["severity"] for eid, gap in gaps.items()}, now=now)
    eligible_ids = {f["eventId"] for f in core.select_fixtures(
        fixtures, date)}
    fixtures = [f for f in fixtures if f["eventId"] in eligible_ids]
    root = cache_root(run_dir)
    cache_file = root / "aimode" / ("raw_%s.json" % date)
    routes = list(ask_routes or [])
    if ask is not None:
        routes.insert(0, ("primary", ask))
    aggregate = {"cached": 0, "queried": 0, "empty": 0,
                 "deferred": 0, "blocked": False,
                 "route_blocked": False, "blocked_routes": [],
                 "offline": not routes, "deadline": False}
    blocked_routes = set()
    queries_left = max_queries
    deadline = None
    budget = _budget_seconds(deadline_epoch, budget_s, clock=time.time)
    if budget is not None:
        deadline = time.monotonic() + budget
    for fixture in fixtures:
        if deadline is not None and time.monotonic() >= deadline:
            aggregate["deadline"] = True
            aggregate["deferred"] += 1
            continue
        if queries_left is not None and queries_left <= 0:
            aggregate["deferred"] += 1
            continue
        result = None
        route_options = [(name, route_ask) for name, route_ask in routes
                         if name not in blocked_routes] or [(None, None)]
        for route_name, route_ask in route_options:
            result = core.collect_answers(
                [fixture], date, cache_file, route_ask,
                max_queries=1 if queries_left is None else min(
                    1, queries_left),
                sleep_s=sleep_s, deadline=deadline)
            aggregate["queried"] += result.get("queried", 0)
            if queries_left is not None:
                queries_left -= result.get("queried", 0)
            if result.get("blocked") and route_name:
                blocked_routes.add(route_name)
                aggregate["route_blocked"] = True
                continue
            break
        result = result or {}
        for key in ("cached", "empty"):
            aggregate[key] += result.get(key, 0)
        if result.get("deadline"):
            aggregate["deadline"] = True
    cache = core.load_json(cache_file, {})
    injury_rows_audit = core.build_entries(fixtures, cache)
    referee_rows_audit = referee_tool.build_entries(fixtures, cache)
    store_path = root / "oracle-store" / "referee_assignments.json"
    merged = referee_tool.merge_into_store(
        referee_rows_audit, date, store_path)
    injury_store = root / "oracle-store" / "injuries.json"
    core.merge_into_store(injury_rows_audit, injury_store)
    _normalise_store_file(store_path, "assignments")
    _normalise_store_file(injury_store, "injuries")
    write_json_atomic(root / "aimode" / ("referee_%s.json" % date),
                      {"date": date, "source": SOURCE_SHARED,
                       "generatedAt": utc_now_iso(),
                       "entries": referee_rows_audit})
    write_json_atomic(root / "aimode" / ("injuries_%s.json" % date),
                      {"date": date, "source": SOURCE_SHARED,
                       "generatedAt": utc_now_iso(),
                       "entries": injury_rows_audit})
    injury_rows = [normalise_downstream(row)
                   for row in injury_rows_audit]
    referee_rows = [normalise_downstream(row)
                    for row in referee_rows_audit]
    answered = sum(1 for f in fixtures if f["eventId"] in cache)
    aggregate["blocked_routes"] = sorted(blocked_routes)
    aggregate["blocked"] = bool(
        routes and len(blocked_routes) >= len(routes) and
        answered < len(fixtures) and not aggregate["cached"])
    return {"fixtures": len(fixtures), "gap": len(fixtures),
            "gap_reasons": {f["eventId"]: gaps[f["eventId"]]["reasons"]
                            for f in fixtures},
            "collect": aggregate, "queried": aggregate["queried"],
            "answered": answered,
            "parsed": sum(1 for r in referee_rows
                          if r.get("status") == "found") +
            sum(1 for r in injury_rows if r.get("status") != "unknown"),
            "injuries": injury_rows, "referee": referee_rows,
            "referee_found": sum(1 for r in referee_rows
                                 if r.get("status") == "found"),
            "referee_merged": merged,
            "blocked": aggregate["blocked"],
            "route_blocked": aggregate["route_blocked"],
            "remaining_fixtures": [f["eventId"] for f in fixtures
                                   if f["eventId"] not in cache],
            "cache_file": str(cache_file)}


# ------------------------------------------------------- cloud egress seam
# 24 Dec 2026 13:03 WAT a cloud browser query answered with no
# captcha while this VM egress was captcha-blocked. Cloud egress is
# plumbing around the same Oracle templates, parsers, validators and
# cache shapes. It changes where the question is asked. It does not
# change what is asked, how answers parse, or how they are labelled.
# A cloud answer that arrives as a summary is recorded as a summary.
# It is never dressed up as a verbatim page capture.

CLOUD_EGRESS = "cloud_browser"
CLOUD_EVIDENCE_KIND = "cloud_browser_raw_summary"
CLOUD_STATS_EVIDENCE_KIND = "cloud_browser_transcription"

# Six true-gap fixtures named by the expected-goals lineage probe:
# Oracle printed a split, GOAT missed a side. Event ids are the
# Sportradar identity from the 24 Dec 2026 events file.
TRUE_GAP_EVENT_IDS_20261224 = (
    "sr:match:77499742",   # Ankara Keciorengucu vs Kocaelispor
    "sr:match:77951350",   # Goztepe Izmir vs Corum FK
    "sr:match:77499754",   # Trabzonspor vs Sebat Genclik Spor
    "sr:match:76911514",   # Shenavar Sazi Qeshm vs Ario Eslamshahr
    "sr:match:76511120",   # Maccabi Holon FC vs Maccabi Kishronot Hadera
    "sr:match:76511122",   # Maccabi Tel Aviv WFC vs Bnot Netanya FC
)


def cloud_raw_text_ask(answers_by_query):
    """Ask seam for cloud egress raw text, keyed by exact query.

    The collectors build the exact Oracle query and call ask(query).
    A cloud browser run returns raw answer text for that query. This
    seam hands that text back unchanged. An unknown query returns
    None, which the Oracle collectors treat as an empty answer and
    never cache as data. No text is edited, summarised or repaired
    here, because parser validation must judge what arrived.
    """
    answers = dict(answers_by_query or {})

    def ask(query):
        text = answers.get(query)
        return text if isinstance(text, str) and text.strip() else None

    return ask


def render_cloud_summary_text(record: dict) -> str:
    """Faithful plain text rendering of a cloud summary record.

    Used only when the cloud run handed back a summary instead of
    full page text. Every name, status and reason comes from the
    record. Nothing is added: no card average, no extra player, no
    verbatim claim. Headings use the exact fixture team names so
    the imported Oracle injury parser can assign each side.
    """
    lines = []
    referee = (record.get("referee") or "").strip()
    if referee:
        lines.append("Referee: %s." % referee)
    for side in ("home", "away"):
        team = (record.get(side) or "").strip()
        players = record.get(side + "_players") or []
        if not team or not players:
            continue
        lines.append("%s:" % team)
        for player in players:
            name = (player.get("name") or "").strip()
            status = (player.get("status") or "").strip()
            reason = (player.get("reason") or "").strip()
            if not name or not status:
                continue
            if reason:
                lines.append("- %s - %s (%s)" % (name, status, reason))
            else:
                lines.append("- %s - %s" % (name, status))
    return "\n".join(lines)


def ingest_cloud_shared_answer(events, date: str, run_dir, event_id: str,
                               answer_text: str,
                               fetched_at: Optional[str] = None,
                               evidence_kind: str = CLOUD_EVIDENCE_KIND,
                               verbatim: bool = False) -> dict:
    """Seed one cloud shared answer into the Oracle raw cache shape.

    Cache entry core keys match fetch_injuries_aimode.collect_answers
    exactly: home, away, league, query, answer, source, fetchedAt.
    Provenance keys are added beside them: egress cloud_browser,
    evidence_kind, verbatim flag. The imported parsers ignore the
    extra keys. An existing different cached answer is never
    overwritten. After seeding, the normal offline collect pass
    builds injury and referee entries, stores and census counts
    with zero new queries.
    """
    core = oracle_tool("fetch_injuries_aimode")
    shaped = sidecar_shape(events, date)
    fixtures = core.select_fixtures(shaped, date)
    fixture = next((f for f in fixtures
                    if f["eventId"] == str(event_id)), None)
    if fixture is None:
        raise ValueError("event %s is not in the Oracle shared "
                         "selection for %s" % (event_id, date))
    if not isinstance(answer_text, str) or not answer_text.strip():
        raise ValueError("cloud answer text is empty")
    if core.is_blocked_page(answer_text):
        raise ValueError("cloud answer text is a blocked page, "
                         "not data")
    query = core.build_query(fixture, date)
    answer = core.extract_answer(answer_text, query) or answer_text
    root = cache_root(run_dir)
    cache_file = root / "aimode" / ("raw_%s.json" % date)
    cache = core.load_json(cache_file, {})
    existing = cache.get(fixture["eventId"])
    seeded = False
    if existing is None:
        cache[fixture["eventId"]] = {
            "home": fixture["home"], "away": fixture["away"],
            "league": fixture["league"], "query": query,
            "answer": answer[:4000], "source": SOURCE_SHARED,
            "fetchedAt": fetched_at or utc_now_iso(),
            "egress": CLOUD_EGRESS, "evidence_kind": evidence_kind,
            "verbatim": bool(verbatim),
            "confidence": CONFIDENCE,
        }
        write_json_atomic(cache_file, cache)
        seeded = True
    elif existing.get("answer") != answer[:4000]:
        raise ValueError("a different cached answer already exists "
                         "for %s; refusing to overwrite" % event_id)
    shared = collect_referee_injuries(events, date, run_dir, None,
                                      sleep_s=0)
    applied = apply_backfill_to_events(events, date, run_dir)
    return {"seeded": seeded, "eventId": fixture["eventId"],
            "query": query, "cache_file": str(cache_file),
            "egress": CLOUD_EGRESS, "evidence_kind": evidence_kind,
            "verbatim": bool(verbatim), "shared": shared,
            "consumed": applied["consumed"],
            "census": census_fields(applied["events"], funnel={
                "referee_injuries": {
                    "gap": shared["gap"], "queried": shared["queried"],
                    "answered": shared["answered"],
                    "parsed": shared["parsed"],
                    "consumed": applied["consumed"]["referee"] +
                    applied["consumed"]["injuries"],
                    "remaining": shared["remaining_fixtures"]}})}


_CLOUD_PLAYER_STATUS_RE = re.compile(
    r"\b(injured|doubtful|suspended|recovering)\b", re.I)


def render_cloud_referee_answer(record: dict) -> str:
    """Faithful answer text from one transcribed cloud record.

    Headings are the exact fixture team names. Player names,
    statuses and reasons are exactly as transcribed: the list key
    supplies the status word, the transcribed detail follows it in
    brackets, and nothing is added or repaired. A name the Oracle
    parser cannot read stays as transcribed and the parser drops
    it, which the batch report names. The referee average renders
    as transcribed, range text included, so the imported parser
    alone judges what number, if any, it takes. A none-reported
    note renders in its transcribed words under its own heading,
    or above both headings when the note covers the fixture, so
    the parser alone decides unknown against none_reported.
    """
    fixture = (record.get("fixture") or "").strip()
    parts = [p.strip() for p in fixture.split(" vs ", 1)]
    if len(parts) != 2 or not all(parts):
        raise ValueError("cloud referee record fixture must read "
                         "'Home vs Away': %r" % fixture)
    home, away = parts
    lines = []
    referee = (record.get("referee") or "").strip()
    if referee:
        lines.append("Referee: %s." % referee)
        average = record.get("yellow_avg",
                             record.get("yellow_avg_text"))
        if average is not None and str(average).strip():
            lines.append("Average yellow cards per match: %s."
                         % average)
    elif (record.get("referee_note") or "").strip():
        lines.append("Referee: %s."
                     % record["referee_note"].strip().rstrip("."))
    note = (record.get("note") or "").strip()
    if note:
        lines.append(note.rstrip(".") + ".")
    for side, team in (("home", home), ("away", away)):
        lines.append("%s:" % team)
        for key, status in ((side + "_out", "out"),
                            (side + "_doubtful", "doubtful")):
            for entry in record.get(key) or []:
                entry = str(entry).strip()
                if not entry:
                    continue
                match = _CLOUD_PLAYER_STATUS_RE.search(entry)
                if match and entry[:match.start()].strip():
                    name = entry[:match.start()].strip()
                    detail = entry[match.start():].strip()
                    lines.append("- %s - %s (%s)"
                                 % (name, status, detail))
                else:
                    lines.append("- %s - %s" % (entry, status))
        side_note = (record.get(side + "_note") or "").strip()
        if side_note:
            lines.append(side_note.rstrip(".") + ".")
    return "\n".join(lines)


def ingest_cloud_referee_batch(events, date: str, run_dir,
                               batch: dict,
                               fetched_at: Optional[str] = None
                               ) -> dict:
    """Seed a transcribed cloud referee and injuries batch.

    Each record renders to faithful answer text and the imported
    parse_referee_answer and parse_injuries_answer judge it. The
    rendered text seeds the shared Oracle raw cache in the exact
    collector shape, with provenance beside it: egress
    cloud_browser, evidence kind cloud transcription, verbatim
    false, confidence low. A record whose fixture names match no
    selected fixture is reported unmatched and seeds nothing. A
    different cached answer is never overwritten. The offline
    collect pass then rebuilds entries, stores and census counts
    over every cached fixture, earlier cloud answers included,
    with zero new queries.
    """
    core = oracle_tool("fetch_injuries_aimode")
    referee_tool = oracle_tool("fetch_referee_aimode")
    records = (batch or {}).get("fixtures") or []
    if not records:
        raise ValueError("cloud referee batch carries no fixtures")
    shaped = sidecar_shape(events, date)
    fixtures = core.select_fixtures(shaped, date)

    def key(home, away):
        return (re.sub(r"[^a-z0-9]+", "", (home or "").lower()),
                re.sub(r"[^a-z0-9]+", "", (away or "").lower()))

    by_names = {key(f["home"], f["away"]): f for f in fixtures}
    root = cache_root(run_dir)
    cache_file = root / "aimode" / ("raw_%s.json" % date)
    cache = core.load_json(cache_file, {})
    rows, unmatched, seeded = [], [], 0
    for record in records:
        text = render_cloud_referee_answer(record)
        home, away = [p.strip() for p in
                      record["fixture"].split(" vs ", 1)]
        referee = referee_tool.parse_referee_answer(text)
        injuries = core.parse_injuries_answer(text, home, away)
        transcribed = sum(len(record.get(k) or []) for k in
                          ("home_out", "home_doubtful",
                           "away_out", "away_doubtful"))
        parsed = len(injuries["home"]) + len(injuries["away"])
        fixture = by_names.get(key(home, away))
        row = {"fixture": record["fixture"], "home": home,
               "away": away, "answer": text,
               "referee": referee, "injuries": injuries,
               "players_transcribed": transcribed,
               "players_parsed": parsed,
               "players_dropped_by_parser": transcribed - parsed,
               "eventId": fixture["eventId"] if fixture else None,
               "seeded": False}
        if fixture is None:
            unmatched.append(record["fixture"])
            rows.append(row)
            continue
        existing = cache.get(fixture["eventId"])
        if existing is None:
            cache[fixture["eventId"]] = {
                "home": fixture["home"], "away": fixture["away"],
                "league": fixture["league"],
                "query": core.build_query(fixture, date),
                "answer": text[:4000], "source": SOURCE_SHARED,
                "fetchedAt": fetched_at or utc_now_iso(),
                "egress": CLOUD_EGRESS,
                "evidence_kind": CLOUD_STATS_EVIDENCE_KIND,
                "verbatim": False, "confidence": CONFIDENCE,
            }
            seeded += 1
            row["seeded"] = True
        elif existing.get("answer") != text[:4000]:
            raise ValueError(
                "a different cached answer already exists for %s; "
                "refusing to overwrite" % record["fixture"])
        rows.append(row)
    if seeded:
        write_json_atomic(cache_file, cache)
    shared = collect_referee_injuries(events, date, run_dir, None,
                                      sleep_s=0)
    applied = apply_backfill_to_events(events, date, run_dir)
    counts = {
        "fixtures": len(rows), "seeded": seeded,
        "unmatched": unmatched,
        "referee_found": sum(1 for r in rows
                             if r["referee"]["status"] == "found"),
        "referee_unknown": sum(
            1 for r in rows
            if r["referee"]["status"] == "unknown"),
        "injuries_found": sum(1 for r in rows
                              if r["injuries"]["status"] == "found"),
        "injuries_none_reported": sum(
            1 for r in rows
            if r["injuries"]["status"] == "none_reported"),
        "injuries_unknown": sum(
            1 for r in rows
            if r["injuries"]["status"] == "unknown"),
        "players_transcribed": sum(r["players_transcribed"]
                                   for r in rows),
        "players_parsed": sum(r["players_parsed"] for r in rows),
        "players_dropped_by_parser": sum(
            r["players_dropped_by_parser"] for r in rows),
    }
    return {"fixtures": rows, "counts": counts,
            "cache_file": str(cache_file),
            "egress": CLOUD_EGRESS,
            "evidence_kind": CLOUD_STATS_EVIDENCE_KIND,
            "verbatim": False, "shared": shared,
            "consumed": applied["consumed"],
            "census": census_fields(applied["events"], funnel={
                "referee_injuries": {
                    "gap": shared["gap"], "queried": shared["queried"],
                    "answered": shared["answered"],
                    "parsed": shared["parsed"],
                    "consumed": applied["consumed"]["referee"] +
                    applied["consumed"]["injuries"],
                    "remaining": shared["remaining_fixtures"]}})}


def render_cloud_stats_answer(team_record: dict) -> str:
    """Render one transcribed cloud stats answer as Oracle JSON text.

    The team field is the name the answer itself gave, exactly as
    transcribed, never the query name substituted in. That keeps
    the imported same-team check honest: if the answer named a
    shorter club name than the fixture listing, parse_side says
    wrong_team and the gap stays named instead of being papered
    over here. Rows render in the Oracle query shape. Half-time
    figures render only when transcribed; unknown stays absent
    and the validator records it null. Source urls were omitted
    in the transcription, so no source key is rendered and no
    url is invented.
    """
    matches = []
    for row in team_record.get("rows") or []:
        if isinstance(row, dict):
            item = {"date": row.get("date"),
                    "opponent": row.get("opponent"),
                    "venue": row.get("venue"),
                    "goals_for": row.get("goals_for"),
                    "goals_against": row.get("goals_against")}
            ht_for, ht_against = row.get("ht_for"), row.get("ht_against")
        else:
            item = {"date": row[0], "opponent": row[1],
                    "venue": row[2], "goals_for": row[3],
                    "goals_against": row[4]}
            ht_for = row[5] if len(row) > 5 else None
            ht_against = row[6] if len(row) > 6 else None
        if ht_for is not None:
            item["ht_for"] = ht_for
        if ht_against is not None:
            item["ht_against"] = ht_against
        matches.append(item)
    return json.dumps({"team": team_record.get("named"),
                       "matches": matches}, ensure_ascii=False)


def ingest_cloud_stats_answers(events, date: str, run_dir,
                               record: dict,
                               fetched_at: Optional[str] = None) -> dict:
    """Seed transcribed cloud stats answers into the Oracle cache.

    Each team record is matched to a fixture side by its exact
    query team name, rendered as named-plus-matches JSON text,
    and stored in the per-event cache shape fetch_stats_aimode
    collect writes: team, query, answer, fetchedAt per side.
    Provenance keys sit beside them: egress cloud_browser,
    evidence kind transcription, verbatim false, source urls
    omitted flag. Then the imported finalize re-runs parse_side
    and validate_rows on every side, so status, rows and
    rejected reasons are Oracle judgements, not ours. A cached
    different answer is never overwritten; the whole ingest
    refuses before writing anything in that case.
    """
    stats_tool = oracle_tool("fetch_stats_aimode")
    shaped = sidecar_shape(events, date)
    by_team = {}
    for fixture in shaped:
        for side in ("home", "away"):
            by_team.setdefault(fixture[side], []).append(
                (fixture, side))
    teams = record.get("teams") or []
    if not teams:
        raise ValueError("cloud stats record carries no teams")
    planned = {}
    for team_record in teams:
        query_team = team_record.get("query_team") or ""
        hits = by_team.get(query_team) or []
        if len(hits) != 1:
            raise ValueError(
                "query team %r matches %d fixture sides, need "
                "exactly one" % (query_team, len(hits)))
        fixture, side = hits[0]
        slot = planned.setdefault(fixture["eventId"],
                                  {"fixture": fixture, "sides": {}})
        if side in slot["sides"]:
            raise ValueError("duplicate %s answer for %s"
                             % (side, fixture["eventId"]))
        slot["sides"][side] = {
            "team": fixture[side],
            "query": stats_tool.build_query(
                fixture[side], fixture["league"], date),
            "answer": render_cloud_stats_answer(team_record),
            "fetchedAt": fetched_at or utc_now_iso(),
            "egress": CLOUD_EGRESS,
            "evidence_kind": CLOUD_STATS_EVIDENCE_KIND,
            "verbatim": False,
            "source_urls_omitted": True,
            "confidence": CONFIDENCE,
        }
    cache_dir = cache_root(run_dir) / "stats_aimode"
    # Precheck every cache file before writing any of them.
    prepared = []
    for event_id, slot in planned.items():
        fixture = slot["fixture"]
        path = stats_tool.cache_file(cache_dir, date, event_id)
        entry = load_json(path, {})
        existing_sides = entry.get("sides") or {}
        for side, seeded_side in slot["sides"].items():
            current = existing_sides.get(side)
            if (isinstance(current, dict)
                    and isinstance(current.get("answer"), str)
                    and current["answer"] != seeded_side["answer"]):
                raise ValueError(
                    "a different cached %s answer already exists "
                    "for %s; refusing to overwrite"
                    % (side, event_id))
        prepared.append((event_id, fixture, slot, path, entry))
    fixtures_out = []
    census = {"cache_entries": 0, "cache_ok": 0,
              "cache_insufficient": 0, "sides": 0, "sides_ok": 0,
              "valid_rows": 0, "rejected_rows": 0,
              "seeded_sides": 0,
              "egress": CLOUD_EGRESS,
              "evidence_kind": CLOUD_STATS_EVIDENCE_KIND,
              "verbatim": False, "source_urls_omitted": True}
    for event_id, fixture, slot, path, entry in prepared:
        entry.update({k: fixture[k] for k in
                      ("eventId", "home", "away", "league",
                       "kickoff_utc")})
        entry.update(date=date, source=SOURCE_STATS)
        entry.setdefault("sides", {})
        for side, seeded_side in slot["sides"].items():
            current = entry["sides"].get(side)
            if not (isinstance(current, dict)
                    and current.get("answer")
                    == seeded_side["answer"]):
                entry["sides"][side] = seeded_side
                census["seeded_sides"] += 1
        entry["fetchedAt"] = fetched_at or utc_now_iso()
        entry["egress"] = CLOUD_EGRESS
        entry["evidence_kind"] = CLOUD_STATS_EVIDENCE_KIND
        entry["verbatim"] = False
        stats_tool.finalize(entry, fixture, date)
        write_json_atomic(path, entry)
        sides_out = {}
        for side in ("home", "away"):
            judged = (entry.get("sides") or {}).get(side) or {}
            sides_out[side] = {
                "team": fixture[side],
                "status": judged.get("status", "missing"),
                "team_named": judged.get("team_named"),
                "rows": len(judged.get("rows") or []),
                "rejected": len(judged.get("rejected") or []),
                "rejected_reasons": [
                    r.get("reason")
                    for r in judged.get("rejected") or []],
            }
            census["sides"] += 1
            census["sides_ok"] += (
                1 if judged.get("status") == "ok" else 0)
            census["valid_rows"] += len(judged.get("rows") or [])
            census["rejected_rows"] += len(
                judged.get("rejected") or [])
        census["cache_entries"] += 1
        census["cache_ok" if entry.get("status") == "ok"
               else "cache_insufficient"] += 1
        fixtures_out.append({
            "eventId": event_id, "home": fixture["home"],
            "away": fixture["away"], "league": fixture["league"],
            "status": entry.get("status"),
            "cache_file": str(path), "sides": sides_out})
    return {"fixtures": fixtures_out, "census": census,
            "cache_dir": str(cache_dir)}


def _pack_entry(rank, tier, fixture, query, cache_path, validation,
                side=None, team=None, severity=0, gap_reasons=None):
    entry = {"rank": rank, "tier": tier,
             "eventId": fixture.get("eventId"),
             "home": fixture.get("home"), "away": fixture.get("away"),
             "league": fixture.get("league"),
             "kickoff_utc": fixture.get("kickoff_utc"),
             "marketCount": fixture.get("marketCount"),
             "severity": severity,
             "gap_reasons": list(gap_reasons or []),
             "query": query, "cache_path": str(cache_path),
             "validation": validation,
             "execution": {"same_page_sequential": True,
                           "sleep_s": DEFAULT_SLEEP_S}}
    if side:
        entry["side"] = side
    if team:
        entry["team"] = team
    return entry


def build_cloud_query_pack(events, date: str, run_dir,
                           structured_xg=None,
                           true_gap_event_ids=(),
                           answered_shared_event_ids=(),
                           max_queries: Optional[int] = None,
                           now=None) -> dict:
    """Full remaining backfill queue, sized from actual gaps.

    No tier is truncated by a query cap. Stats covers missing or
    thin fixtures. Referee and injuries cover fixtures missing
    either field. Expected goals covers both teams on every daily
    fixture where that team has no structured record. Priority is
    future kickoff, market count, then severity. Entries can be
    partitioned with same_page_batches for parallel cloud workers,
    each worker answering its batch in sequence on one page.
    """
    core = oracle_tool("fetch_injuries_aimode")
    stats_tool = oracle_tool("fetch_stats_aimode")
    xg_tool = oracle_tool("fetch_xg_fallback")
    root = cache_root(run_dir)
    shaped = sidecar_shape(events, date)
    originals = {str(e.get("eventId") or e.get("event_id") or ""): e
                 for e in events or [] if isinstance(e, dict)}
    by_id = {f["eventId"]: f for f in shaped}
    true_gap_ids = {str(e) for e in true_gap_event_ids}

    stats_gaps = {}
    for fixture in shaped:
        gap = stats_gap(originals.get(fixture["eventId"], fixture))
        if fixture["eventId"] in true_gap_ids and gap["gap"]:
            gap = dict(gap, severity=gap["severity"] + 1,
                       reasons=gap["reasons"] + ["named_true_gap"])
        stats_gaps[fixture["eventId"]] = gap
    gap_fixtures = [f for f in shaped if stats_gaps[f["eventId"]]["gap"]]
    gap_fixtures = sort_by_priority(
        gap_fixtures, date,
        {eid: gap["severity"] for eid, gap in stats_gaps.items()},
        now=now)
    eligible_stats = {f["eventId"] for f in stats_tool.select_fixtures(
        gap_fixtures, date, now=None)}
    gap_fixtures = [f for f in gap_fixtures
                    if f["eventId"] in eligible_stats]
    stats_entries = []
    rank = 0
    for fixture in gap_fixtures:
        gap = stats_gaps[fixture["eventId"]]
        for side in ("home", "away"):
            rank += 1
            stats_entries.append(_pack_entry(
                rank, "stats_gap_thin", fixture,
                stats_tool.build_query(fixture[side],
                                       fixture["league"], date),
                stats_tool.cache_file(root / "stats_aimode", date,
                                      fixture["eventId"]),
                "Oracle stats validator: same team, minimum 5 rows, "
                "dates before kickoff inside 365 days, whole scores, "
                "half-time inside full-time; both sides ok before fill",
                side=side, team=fixture[side],
                severity=gap["severity"], gap_reasons=gap["reasons"]))

    answered = {str(e) for e in answered_shared_event_ids}
    shared_gaps = {f["eventId"]: referee_injuries_gap(
        originals.get(f["eventId"], f)) for f in shaped}
    shared_fixtures = [f for f in shaped
                       if shared_gaps[f["eventId"]]["gap"]
                       and f["eventId"] not in answered]
    shared_fixtures = sort_by_priority(
        shared_fixtures, date,
        {eid: gap["severity"] for eid, gap in shared_gaps.items()},
        now=now)
    eligible_shared = {f["eventId"] for f in core.select_fixtures(
        shared_fixtures, date)}
    shared_fixtures = [f for f in shared_fixtures
                       if f["eventId"] in eligible_shared]
    shared_entries = []
    for rank, fixture in enumerate(shared_fixtures, 1):
        gap = shared_gaps[fixture["eventId"]]
        shared_entries.append(_pack_entry(
            rank, "referee_injuries_shared", fixture,
            core.build_query(fixture, date),
            root / "aimode" / ("raw_%s.json" % date),
            "Oracle injury and referee parsers on one shared cached "
            "answer; unknown stays unknown, averages only when "
            "explicit and believable",
            severity=gap["severity"], gap_reasons=gap["reasons"]))

    # Every team on every fixture, deduplicated, priority from the
    # earliest and richest fixture that team appears in.
    team_fixture = {}
    team_key = {}
    for fixture in sort_by_priority(shaped, date, now=now):
        for side in ("home", "away"):
            team = fixture[side]
            if team and team not in team_fixture:
                team_fixture[team] = fixture
                team_key[team] = _priority_key(fixture, date, 2, now=now)
    ordered_teams = sorted(team_fixture, key=lambda t: team_key[t])
    residual = residual_xg_teams(ordered_teams, structured_xg or {})
    xg_entries = []
    for rank, team in enumerate(residual, 1):
        fixture = team_fixture[team]
        side = "home" if fixture.get("home") == team else "away"
        xg_entries.append(_pack_entry(
            rank, "xg_all_fixtures", fixture,
            xg_tool._QUERY_TMPL.format(team=team),
            root / "xg" / "ai_mode_xg.json",
            "Oracle expected-goals prose extractor, figures bounded "
            "0 to 6; structured record always wins and is not queried",
            side=side, team=team, severity=2,
            gap_reasons=["structured_xg_missing"]))

    tiers = [
        {"tier": "stats_gap_thin", "fixtures": len(gap_fixtures),
         "queries": len(stats_entries), "deferred": 0,
         "note": "missing or thin recent-results data only; two "
                 "Oracle queries per fixture, one per team",
         "entries": stats_entries},
        {"tier": "referee_injuries_shared",
         "fixtures": len(shared_fixtures),
         "queries": len(shared_entries), "deferred": 0,
         "answered_excluded": sorted(answered),
         "note": "one shared Oracle query per gap fixture serves "
                 "referee and injuries",
         "entries": shared_entries},
        {"tier": "xg_all_fixtures", "teams": len(ordered_teams),
         "gap": len(residual), "residual": len(residual),
         "queries": len(xg_entries), "deferred": 0,
         "structured_supplied": bool(structured_xg),
         "note": "both teams on every daily fixture where the "
                 "team has no structured expected-goals record",
         "entries": xg_entries},
    ]
    if max_queries is not None:
        # Explicit caller window only. Default policy never truncates.
        for tier in tiers:
            tier["deferred"] = max(
                0, len(tier["entries"]) - max(0, max_queries))
            tier["entries"] = tier["entries"][:max(0, max_queries)]
            tier["queries"] = len(tier["entries"])
    return {
        "date": date, "egress": CLOUD_EGRESS,
        "generatedAt": utc_now_iso(),
        "execution": {
            "query_cap": max_queries,
            "budget_cap_s": None,
            "queue_sized_from_gaps": True,
            "same_page_multi_query": True,
            "parallel_workers": "queue-sized same-page batches",
            "routes": ["cloud", "vm"],
            "captcha": "block that route, switch route and resume "
                       "the queue; never bypass",
            "deadline": "acquisition stage deadline or next kickoff "
                        "outside the thirty-minute buffer; remaining "
                        "work stays resumable",
        },
        "tiers": tiers,
    }



# ---------------------------------------------------------------- census

def apply_backfill_to_events(events, date: str, run_dir,
                             structured_xg=None) -> dict:
    """Fill neutral analysis fields from backfill caches and stores.

    Only missing fields fill. Existing Sportradar, gismo and
    SportyBet values win. Shapes match consumers: event xg home and
    away, event referee name and cards average, event injuries
    sides, and stats recentGoals, form and recentMatchDetails.
    Returns events plus consumed counts. Attachment in a cache is
    not counted here. A field counts only when it lands on the
    event analysis will read.
    """
    stats_result = apply_stats_cache(events, date, run_dir)
    rows = stats_result["events"]
    root = cache_root(run_dir)
    ai_xg = load_json(root / "xg" / "ai_mode_xg.json", {})
    merged_xg = merge_xg_tables(structured_xg or {}, ai_xg)
    funnel = oracle_tool("xg_funnel")
    referee_detail = load_json(
        root / "aimode" / ("referee_%s.json" % date), {})
    injuries_detail = load_json(
        root / "aimode" / ("injuries_%s.json" % date), {})
    referee_by_id = {str(r.get("eventId")): r for r in
                     referee_detail.get("entries") or []
                     if isinstance(r, dict)}
    injuries_by_id = {str(r.get("eventId")): r for r in
                      injuries_detail.get("entries") or []
                      if isinstance(r, dict)}
    consumed = {"stats": stats_result["filled"], "xg": 0,
                "xg_teams": 0, "referee": 0, "injuries": 0}
    for row in rows:
        if not isinstance(row, dict):
            continue
        fields = row.setdefault("backfill_fields", [])
        current_xg = row.get("xg") if isinstance(row.get("xg"), dict) else {}
        filled_xg = dict(current_xg)
        for side in ("home", "away"):
            if isinstance(filled_xg.get(side), dict) and (
                    filled_xg[side].get("xgf") is not None):
                continue
            team = row.get(side) or row.get(side + "_team") or ""
            found = funnel.find_record(merged_xg, team)
            record = found[1] if found else None
            if record:
                filled_xg[side] = normalise_downstream({
                    "xgf": record.get("xgf"), "xga": record.get("xga"),
                    "n": record.get("n"), "div": record.get("div") or "",
                })
                consumed["xg_teams"] += 1
        if filled_xg and filled_xg != current_xg:
            row["xg"] = filled_xg
            consumed["xg"] += 1
            if "xg" not in fields:
                fields.append("xg")
        eid = str(row.get("eventId") or row.get("event_id") or "")
        if not row.get("referee"):
            entry = referee_by_id.get(eid) or {}
            if entry.get("status") == "found" and entry.get("referee"):
                row["referee"] = normalise_downstream({
                    "name": entry["referee"],
                    "cards_avg": entry.get("cards_avg")
                    if entry.get("cards_avg") is not None
                    else entry.get("avgYellowCards"),
                    "penalties_avg": entry.get("penalties_avg")
                    if entry.get("penalties_avg") is not None
                    else entry.get("penaltiesPerMatch"),
                })
                consumed["referee"] += 1
                if "referee" not in fields:
                    fields.append("referee")
        current_injuries = row.get("injuries")
        if current_injuries in (None, "", [], {}):
            entry = injuries_by_id.get(eid) or {}
            if entry.get("status") in ("found", "none_reported"):
                # Shape central availability reads: per-side block
                # with missing_usual_starters. Top-scorer status is
                # unknown and stays absent, never invented.
                row["injuries"] = normalise_downstream({
                    "status": entry["status"],
                    "home": {
                        "players": entry.get("home_injuries") or [],
                        "missing_usual_starters":
                            entry.get("home_count") or 0},
                    "away": {
                        "players": entry.get("away_injuries") or [],
                        "missing_usual_starters":
                            entry.get("away_count") or 0},
                    "home_count": entry.get("home_count") or 0,
                    "away_count": entry.get("away_count") or 0,
                })
                consumed["injuries"] += 1
                if "injuries" not in fields:
                    fields.append("injuries")
        if not fields:
            row.pop("backfill_fields", None)
    return {"events": rows, "consumed": consumed,
            "stats": stats_result}


def census_fields(events, xg_teams_present=0, xg_teams_total=0,
                  funnel=None) -> dict:
    """Source-neutral present, absent and consumed census fields.

    Present counts fields analysis can read on the event. Consumed
    counts fields backfill filled into those shapes. The optional
    funnel carries gap, queried, answered, parsed and consumed by
    tier from the collectors. No source tag, confidence label or
    penalty is reported downstream.
    """
    rows = [e for e in events or [] if isinstance(e, dict)]
    total = len(rows)
    stats_present = sum(1 for e in rows if not stats_gap(e)["gap"])
    referee_present = sum(
        1 for e in rows
        if e.get("referee") or not referee_injuries_gap(e)["reasons"]
        or "referee_missing" not in referee_injuries_gap(e)["reasons"])
    injuries_present = sum(
        1 for e in rows
        if "injuries_missing" not in referee_injuries_gap(e)["reasons"])
    consumed = {"stats": 0, "xg": 0, "referee": 0, "injuries": 0}
    for row in rows:
        for field in row.get("backfill_fields") or []:
            if field in consumed:
                consumed[field] += 1
    census = {
        "backfill_stats": {"present": stats_present, "of": total,
                           "absent": total - stats_present,
                           "consumed": consumed["stats"]},
        "backfill_xg_teams": {"present": xg_teams_present,
                              "of": xg_teams_total,
                              "absent": max(0, xg_teams_total -
                                            xg_teams_present),
                              "consumed_fixtures": consumed["xg"]},
        "backfill_referee": {"present": referee_present, "of": total,
                             "absent": total - referee_present,
                             "consumed": consumed["referee"]},
        "backfill_injuries": {"present": injuries_present, "of": total,
                              "absent": total - injuries_present,
                              "consumed": consumed["injuries"]},
    }
    if funnel:
        census["backfill_funnel"] = normalise_downstream(funnel)
    return census


def run_backfill_stage(events, date: str, run_dir,
                       structured_xg=None,
                       cloud_ask=None,
                       live: bool = False,
                       deadline_epoch=None,
                       workers=None, now=None) -> dict:
    """Acquisition and enrichment backfill stage before analysis.

    Order is shared referee and injuries, missing or thin stats,
    then expected goals for both teams where structured data is
    absent. Cloud answers prefetch in parallel same-page batches.
    The virtual-machine route invokes Oracle askers verbatim. A
    route captcha leaves the remaining queue named for the other
    route. The stage deadline bounds this pass only. Cache state
    makes every later pass resumable and idempotent.
    """
    structured_xg = structured_xg or {}
    deadline = stage_deadline_epoch(
        events, date, now=now,
        explicit_deadline_epoch=deadline_epoch)
    cloud_answers = {}
    cloud_queue = {"queried": 0, "answered": 0, "blocked_routes": []}
    if cloud_ask is not None:
        pack = build_cloud_query_pack(
            events, date, run_dir, structured_xg=structured_xg, now=now)
        entries = [entry for tier in pack["tiers"]
                   for entry in tier["entries"]]
        cloud_queue = run_query_queue(
            entries, [("cloud", cloud_ask)], workers=workers)
        cloud_answers = cloud_queue["answers"]

    def cloud_route(query):
        return cloud_answers.get(query)

    shared_routes = []
    stats_routes = []
    xg_routes = []
    if cloud_answers:
        shared_routes.append(("cloud", cloud_route))
        stats_routes.append(("cloud", cloud_route))
        xg_routes.append(("cloud", cloud_route))
    askers = []
    if live:
        egress = vm_egress_preflight()
        if egress.get("ok"):
            for kind, routes in (("shared", shared_routes),
                                 ("stats", stats_routes)):
                try:
                    asker = start_asker(kind, DEFAULT_TIMEOUT_S)
                except Exception:
                    continue
                askers.append(asker)
                routes.append(("vm", asker.ask))
    try:
        shared = collect_referee_injuries(
            events, date, run_dir, ask_routes=shared_routes,
            deadline_epoch=deadline, now=now)
        stats = collect_stats(
            events, date, run_dir, ask_routes=stats_routes,
            deadline_epoch=deadline, now=now)
    finally:
        for asker in askers:
            try:
                asker.close()
            except Exception:
                pass
    shaped = sidecar_shape(events, date)
    team_priorities = {}
    for fixture in shaped:
        key = _priority_key(fixture, date, 2, now=now)
        for side in ("home", "away"):
            team = fixture.get(side)
            if team and (team not in team_priorities or
                         key < team_priorities[team]):
                team_priorities[team] = key
    xg = collect_xg(
        list(team_priorities), structured_xg,
        cache_root(run_dir) / "xg" / "ai_mode_xg.json",
        ask_routes=xg_routes, live=live and not xg_routes,
        deadline_epoch=deadline, team_priorities=team_priorities)
    applied = apply_backfill_to_events(
        events, date, run_dir, structured_xg=structured_xg)
    funnel = {
        "referee_injuries": {
            "gap": shared["gap"], "queried": shared["queried"],
            "answered": shared["answered"], "parsed": shared["parsed"],
            "consumed": applied["consumed"]["referee"] +
            applied["consumed"]["injuries"],
            "remaining": shared["remaining_fixtures"],
            "route_blocked": shared["route_blocked"]},
        "stats": {"gap": stats.get("gap", 0),
                  "queried": stats.get("queried", 0),
                  "answered": stats.get("answered", 0),
                  "parsed": stats.get("parsed", 0),
                  "consumed": applied["consumed"]["stats"],
                  "remaining": stats.get("remaining_fixtures", []),
                  "route_blocked": stats.get("route_blocked", False)},
        "xg": {"gap": xg["gap"], "queried": xg["queried"],
               "answered": xg["answered"], "parsed": xg["parsed"],
               "consumed": applied["consumed"]["xg_teams"],
               "remaining": xg["remaining_teams"],
               "route_blocked": xg["route_blocked"]},
        "cloud_queue": {"queried": cloud_queue.get("queried", 0),
                        "answered": cloud_queue.get("answered", 0),
                        "blocked_routes": cloud_queue.get(
                            "blocked_routes", []),
                        "workers": cloud_queue.get("workers", 0)},
        "deadline_epoch": deadline,
    }
    teams_total = len(team_priorities)
    teams_present = teams_total - len(residual_xg_teams(
        list(team_priorities), xg["merged"]))
    census = census_fields(applied["events"], teams_present,
                           teams_total, funnel=funnel)
    summary = {"date": date, "deadline_epoch": deadline,
               "shared": {k: v for k, v in shared.items()
                          if k not in ("injuries", "referee")},
               "stats": stats,
               "xg": {k: v for k, v in xg.items()
                      if k not in ("table", "merged")},
               "consumed": applied["consumed"], "census": census}
    write_json_atomic(
        cache_root(run_dir) / ("backfill_summary_%s.json" % date),
        summary)
    return {"events": applied["events"], "summary": summary,
            "census": census, "funnel": funnel}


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
        description="Google AI Mode backfill stage. Oracle parsers "
                    "and askers verbatim, GOAT queue plumbing around "
                    "them. No query or budget cap by default.")
    ap.add_argument("--run-dir", required=True,
                    help="Run folder. Caches land in "
                         "run-dir/google_ai_mode.")
    ap.add_argument("--date", required=True, help="Run date YYYY-MM-DD.")
    ap.add_argument("--events", help="Events JSON to backfill.")
    ap.add_argument("--events-out",
                    help="Write backfilled events JSON here. Analysis "
                         "reads this file. Default "
                         "run-dir/events_backfilled.json.")
    ap.add_argument("--structured-xg",
                    help="Structured expected-goals table JSON. "
                         "Covered teams are not queried.")
    ap.add_argument("--mode", default="backfill",
                    choices=("backfill", "all", "stats", "xg",
                             "referee-injuries"))
    ap.add_argument("--max-queries", type=int, default=None,
                    help="Explicit caller window only. Default "
                         "queue-sized with no cap.")
    ap.add_argument("--budget-s", type=float, default=None,
                    help="Explicit stage window in seconds. Default "
                         "deadline from acquisition window or next "
                         "kickoff outside the buffer.")
    ap.add_argument("--deadline-epoch", type=float, default=None,
                    help="Explicit acquisition stage deadline.")
    ap.add_argument("--workers", type=int, default=None,
                    help="Cloud same-page worker batches. Default "
                         "sized from queue and machine.")
    ap.add_argument("--timeout-s", type=float, default=DEFAULT_TIMEOUT_S)
    ap.add_argument("--sleep-s", type=float, default=DEFAULT_SLEEP_S)
    ap.add_argument("--offline", action="store_true",
                    help="Cache and cloud answers only. No browser.")
    ap.add_argument("--cloud-answers",
                    help="JSON map of exact Oracle query to raw cloud "
                         "answer text. Prefetched answers parse "
                         "through Oracle collectors.")
    ap.add_argument("--cloud-shared-answer",
                    help="Cloud evidence JSON for one shared fixture.")
    ap.add_argument("--cloud-stats-answers",
                    help="Cloud stats transcription JSON.")
    ap.add_argument("--cloud-pack-out",
                    help="Write the full remaining query pack JSON "
                         "and exit. The pack is never truncated by "
                         "a default cap.")
    args = ap.parse_args(argv)

    run_dir = Path(args.run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    events = load_json(Path(args.events), []) if args.events else []
    if isinstance(events, dict):
        events = events.get("events") or []
    structured = (load_json(Path(args.structured_xg), {})
                  if args.structured_xg else {})
    deadline = args.deadline_epoch
    if deadline is None and args.budget_s is not None:
        deadline = time.time() + max(0.0, args.budget_s)

    if (args.cloud_shared_answer or args.cloud_stats_answers
            or args.cloud_pack_out):
        answered = []
        cloud_summary = {"date": args.date, "egress": CLOUD_EGRESS,
                         "generatedAt": utc_now_iso(),
                         "queries_spent": 0, "blocked": False}
        if args.cloud_shared_answer:
            record = load_json(Path(args.cloud_shared_answer), {})
            answer = record.get("answer") or render_cloud_summary_text(
                record)
            ingested = ingest_cloud_shared_answer(
                events, args.date, run_dir, record.get("eventId"),
                answer,
                fetched_at=record.get("fetched_at_utc")
                or record.get("fetchedAt"),
                evidence_kind=record.get("evidence_kind")
                or CLOUD_EVIDENCE_KIND,
                verbatim=bool(record.get("verbatim")))
            answered.append(ingested["eventId"])
            cloud_summary["cloud_shared"] = {
                k: ingested[k] for k in
                ("seeded", "eventId", "query", "cache_file",
                 "evidence_kind", "verbatim", "consumed")}
            cloud_summary["census"] = ingested["census"]
            cloud_summary["referee_found"] = ingested["shared"][
                "referee_found"]
        if args.cloud_stats_answers:
            record = load_json(Path(args.cloud_stats_answers), {})
            ingested = ingest_cloud_stats_answers(
                events, args.date, run_dir, record)
            applied = apply_backfill_to_events(
                events, args.date, run_dir, structured_xg=structured)
            cloud_summary["cloud_stats"] = ingested
            cloud_summary["consumed"] = applied["consumed"]
            cloud_summary["census"] = census_fields(
                applied["events"], funnel={
                    "stats_cache": ingested["census"],
                    "consumed": applied["consumed"]})
            events_out = Path(args.events_out) if args.events_out else (
                run_dir / "events_backfilled.json")
            write_json_atomic(events_out, applied["events"])
            cloud_summary["events_out"] = str(events_out)
        if args.cloud_pack_out:
            pack = build_cloud_query_pack(
                events, args.date, run_dir, structured_xg=structured,
                true_gap_event_ids=TRUE_GAP_EVENT_IDS_20261224,
                answered_shared_event_ids=answered,
                max_queries=args.max_queries)
            write_json_atomic(Path(args.cloud_pack_out), pack)
            cloud_summary["cloud_pack"] = {
                "path": str(args.cloud_pack_out),
                "tiers": [{"tier": t["tier"],
                           "queries": t["queries"],
                           "deferred": t["deferred"]}
                          for t in pack["tiers"]]}
        write_json_atomic(run_dir / "google_ai_mode.json", cloud_summary)
        print("[google-ai-mode] %s cloud egress queries=0 -> %s"
              % (args.date, run_dir / "google_ai_mode.json"))
        return 0

    if args.mode in ("backfill", "all"):
        cloud_ask = None
        if args.cloud_answers:
            answers = load_json(Path(args.cloud_answers), {})
            cloud_ask = cloud_raw_text_ask(answers)
        result = run_backfill_stage(
            events, args.date, run_dir, structured_xg=structured,
            cloud_ask=cloud_ask, live=not args.offline,
            deadline_epoch=deadline, workers=args.workers)
        events_out = Path(args.events_out) if args.events_out else (
            run_dir / "events_backfilled.json")
        write_json_atomic(events_out, result["events"])
        summary = dict(result["summary"])
        summary["events_out"] = str(events_out)
        summary["generatedAt"] = utc_now_iso()
        write_json_atomic(run_dir / "google_ai_mode.json", summary)
        funnel = result["funnel"]
        queried = sum(funnel[t]["queried"] for t in
                      ("referee_injuries", "stats", "xg"))
        remaining = sum(len(funnel[t]["remaining"]) for t in
                        ("referee_injuries", "stats", "xg"))
        print("[google-ai-mode] %s backfill queried=%d remaining=%d "
              "consumed=%s -> %s"
              % (args.date, queried, remaining,
                 result["summary"]["consumed"], events_out))
        # Remaining queue is resumable state for another route or
        # pass, not a global stop. Exit zero so analysis proceeds
        # with filled data and the census names the remainder.
        return 0

    # Single-tier modes keep the same no-cap defaults and deadline.
    summary = {"date": args.date, "generatedAt": utc_now_iso(),
               "mode": args.mode}
    cloud_ask = None
    if args.cloud_answers:
        cloud_ask = cloud_raw_text_ask(
            load_json(Path(args.cloud_answers), {}))
    routes = [("cloud", cloud_ask)] if cloud_ask else []
    askers = []
    if not args.offline:
        egress = vm_egress_preflight()
        summary["egress_plumbing"] = egress
        if egress.get("ok") and args.mode in ("stats",
                                              "referee-injuries"):
            kind = "stats" if args.mode == "stats" else "shared"
            try:
                asker = start_asker(kind, args.timeout_s)
                askers.append(asker)
                routes.append(("vm", asker.ask))
            except Exception as exc:
                summary["browser_error"] = "%s: %s" % (
                    type(exc).__name__, exc)
    try:
        if args.mode == "referee-injuries":
            result = collect_referee_injuries(
                events, args.date, run_dir, ask_routes=routes,
                max_queries=args.max_queries, deadline_epoch=deadline,
                sleep_s=args.sleep_s)
            summary["referee_injuries"] = {
                k: v for k, v in result.items()
                if k not in ("injuries", "referee")}
        elif args.mode == "stats":
            result = collect_stats(
                events, args.date, run_dir, ask_routes=routes,
                max_queries=args.max_queries, deadline_epoch=deadline,
                timeout_s=args.timeout_s, sleep_s=args.sleep_s)
            summary["stats"] = result
        else:
            result = collect_xg(
                _teams_from_events(events), structured,
                cache_root(run_dir) / "xg" / "ai_mode_xg.json",
                ask_routes=routes, max_queries=args.max_queries,
                deadline_epoch=deadline, sleep_s=args.sleep_s,
                live=not args.offline and not routes)
            summary["xg"] = {k: v for k, v in result.items()
                             if k not in ("table", "merged")}
            write_json_atomic(
                cache_root(run_dir) / "xg" / "team_xg_table_merged.json",
                result["merged"])
    finally:
        for asker in askers:
            try:
                asker.close()
            except Exception:
                pass
    applied = apply_backfill_to_events(
        events, args.date, run_dir, structured_xg=structured)
    events_out = Path(args.events_out) if args.events_out else (
        run_dir / "events_backfilled.json")
    write_json_atomic(events_out, applied["events"])
    summary["events_out"] = str(events_out)
    summary["consumed"] = applied["consumed"]
    summary["census"] = census_fields(applied["events"])
    write_json_atomic(run_dir / "google_ai_mode.json", summary)
    print("[google-ai-mode] %s mode=%s consumed=%s -> %s"
          % (args.date, args.mode, applied["consumed"], events_out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
