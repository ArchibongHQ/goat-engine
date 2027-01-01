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
  parallel. The virtual-machine route runs each shard in a separate
  Python child process. That child owns one fresh Oracle asker,
  browser and context. Captcha closes that asker immediately,
  discards the child agent, cools the egress route, and the parent
  supervisor spawns a different Python child on a healthy route, or
  after cooldown inside the stage deadline, resuming exact pending
  queries from the atomic checkpoint. Answered queries never repeat.
  No solver is added and no external cron agent continues the work.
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
The atomic_io shim, the dns_bootstrap shim and the stats remerge
transform remain because those Oracle files were absent from the
import. The dns_bootstrap shim only loads the verbatim Oracle copy
already in oracle_xg, so ensure and chromium_args run as written.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import stat as _stat
import json
import os
import random
import re
import signal
import subprocess
import sys
import time
import types
import uuid
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from xg_provenance import BACKFILL_XG_LABEL

HERE = Path(__file__).resolve().parent
ORACLE_TOOLS = HERE / "oracle_imported" / "tools"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import aimode_backfill_schedule as schedule  # noqa: E402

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


def _install_dns_bootstrap_shim() -> None:
    """dns_bootstrap is referenced by copied Oracle tools.

    tools/scrape_fixtures.py imports it at top level, but it was
    absent from oracle_imported/tools and from the synced run
    folder, so the 31 Dec 2026 offline pass died on import. The
    named shim in oracle_shims loads the verbatim Oracle copy in
    oracle_xg by explicit path. A diagnostic module of the same
    name without ensure and chromium_args never satisfies the
    Oracle import, so it is replaced here, in this process only.
    """
    existing = sys.modules.get("dns_bootstrap")
    if existing is not None and callable(
            getattr(existing, "ensure", None)) and callable(
            getattr(existing, "chromium_args", None)):
        return
    import importlib.util
    path = HERE / "oracle_shims" / "dns_bootstrap.py"
    spec = importlib.util.spec_from_file_location(
        "dns_bootstrap", path)
    if spec is None or spec.loader is None:
        raise ImportError(
            "dns_bootstrap shim absent at %s; sync the gate "
            "manifest set before importing Oracle tools" % path)
    shim = importlib.util.module_from_spec(spec)
    sys.modules["dns_bootstrap"] = shim
    spec.loader.exec_module(shim)


def oracle_tool(name: str):
    """Import one copied Oracle tool unmodified, cached."""
    if name not in _tools:
        _install_atomic_io_shim()
        _install_dns_bootstrap_shim()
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


def load_events_file(path) -> list:
    """Load an events list or the slim {date, events} wrapper.

    The slim projection writes a wrapper object. Reading it with a
    list default silently produced zero fixtures and a backfill
    that consumed nothing while exiting zero on 24 Dec 2026.
    A named events file that cannot be read, or holds no fixture
    list, fails closed by raising ValueError.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(
            "events file %s cannot be read: %s" % (path, exc)) from exc
    if isinstance(data, list):
        events = data
    elif isinstance(data, dict):
        events = data.get("events")
        if events is None:
            events = data.get("fixtures")
    else:
        events = None
    if not isinstance(events, list) or not events or not all(
            isinstance(e, dict) for e in events):
        raise ValueError(
            "events file %s holds no fixture list" % path)
    return events


def write_json_atomic(path: Path, payload) -> None:
    """Unique staging, private mode, file and directory sync."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("%s.tmp-%d-%s" % (
        path.name, os.getpid(), uuid.uuid4().hex))
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False,
                                    indent=1, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        os.chmod(path, 0o600)
        dir_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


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


class _StageClock:
    """Injected stage time that still advances.

    Starts at the injected epoch, then moves with real elapsed
    time, and a queue sleep advances it by the slept span instead
    of waiting in real time. A frozen clock would hang both queue
    executors: a failed query sets a retry time seconds ahead and
    a captcha route cools down for fifteen minutes, and neither
    wake time would ever arrive. Expiry stays governed by the
    injected time, while retry and cooldown waits still finish.
    """

    def __init__(self, epoch):
        self._epoch = float(epoch)
        self._started = time.monotonic()
        self._slept = 0.0

    def __call__(self):
        return (self._epoch + self._slept
                + (time.monotonic() - self._started))

    def sleep(self, seconds):
        self._slept += max(0.0, float(seconds))


def _clock_for(now):
    """Epoch clock for queue executors from an injected stage time.

    The stage time may be a datetime or an epoch number. None keeps
    the real wall clock, which is the production default. An
    injected time must govern task expiry in the queue executors
    too, or a replay or test at a fixed time still expires tasks
    by the wall clock.
    """
    if now is None:
        return time.time
    epoch = now.timestamp() if isinstance(now, datetime) else float(now)
    return _StageClock(epoch)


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


def is_simulated_fixture(event) -> bool:
    """Hard ban only: simulated fixtures never enter backfill.

    Women, youth and reserve fixtures acquired from SportyBet stay
    eligible. Eligibility comes from the acquired list plus hard
    bans, never from a name-pattern selector in a copied tool.
    """
    if not isinstance(event, dict):
        return True
    try:
        from market_register import is_simulated_fixture as _check
        return bool(_check(event))
    except Exception:
        league = str(event.get("league") or
                     event.get("tournament_name") or "")
        if "SRL" in league.upper():
            return True
        for side in ("home", "away"):
            name = str(event.get(side) or "").strip()
            if name.lower().endswith(" srl") or name == "Srl":
                return True
        return False


def eligible_fixtures(fixtures):
    """Acquired fixtures minus simulated hard ban, exclusions named."""
    kept, excluded = [], []
    for fixture in fixtures or []:
        if is_simulated_fixture(fixture):
            excluded.append({
                "eventId": str(fixture.get("eventId") or
                               fixture.get("event_id") or ""),
                "reason": "srl_simulated"})
        else:
            kept.append(fixture)
    return kept, excluded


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


_DEAD_ASK_REFS = []


def _ask_owners(ask):
    """Objects that own the browser behind an ask callable.

    A bound method owner, a close method on the callable itself,
    and closure-captured objects with a close method all count, so
    wrapping a live asker in a lambda cannot hide it from closing.
    """
    owners = []
    owner = getattr(ask, "__self__", None)
    if owner is not None:
        owners.append(owner)
    if callable(getattr(ask, "close", None)):
        owners.append(ask)
    for cell in getattr(ask, "__closure__", None) or ():
        try:
            captured = cell.cell_contents
        except ValueError:
            continue
        if captured is None:
            continue
        if callable(getattr(captured, "close", None)):
            owners.append(captured)
        captured_owner = getattr(captured, "__self__", None)
        if captured_owner is not None:
            owners.append(captured_owner)
    # functools.partial wrappers carry the wrapped callable.
    wrapped = getattr(ask, "func", None)
    if wrapped is not None and wrapped is not ask:
        owners.extend(_ask_owners(wrapped))
    for arg in getattr(ask, "args", None) or ():
        if callable(getattr(arg, "close", None)):
            owners.append(arg)
        arg_owner = getattr(arg, "__self__", None)
        if arg_owner is not None:
            owners.append(arg_owner)
    return owners


class _RouteBlocked(Exception):
    """A route returned captcha or usage limit; stop that route."""


def _close_dead_owner(ask):
    owners = _ask_owners(ask)
    for owner in owners:
        schedule.close_asker(owner)
        if not any(owner is dead for dead in _DEAD_ASK_REFS):
            _DEAD_ASK_REFS.append(owner)
    if not any(ask is dead for dead in _DEAD_ASK_REFS):
        _DEAD_ASK_REFS.append(ask)
    return owners[0] if owners else None


def _owner_dead(ask):
    if any(ask is dead for dead in _DEAD_ASK_REFS):
        return True
    return any(owner is dead for owner in _ask_owners(ask)
               for dead in _DEAD_ASK_REFS)


def _guarded_route_ask(route_ask, state):
    """Ask seam that keeps block notices out of Oracle collectors.

    A captcha or usage-limit answer closes the bound asker, marks
    the route state blocked, and raises instead of handing the
    notice to a collector that would cache it as data. Later calls
    on the same route raise without touching the closed browser.
    """
    if route_ask is None:
        return None

    def ask(query):
        if state.get("blocked") or _owner_dead(route_ask):
            state["blocked"] = True
            raise _RouteBlocked(state.get("kind") or "route_blocked")
        state["calls"] = state.get("calls", 0) + 1
        text = route_ask(query)
        core = oracle_tool("fetch_injuries_aimode")
        if text is not None and schedule.is_usage_limit_answer(text):
            state.update(blocked=True, kind="usage_limit")
            _close_dead_owner(route_ask)
            raise _RouteBlocked("usage_limit")
        if text is not None and core.is_blocked_page(text):
            state.update(blocked=True, kind="captcha")
            _close_dead_owner(route_ask)
            raise _RouteBlocked("captcha")
        return text

    return ask


def run_query_queue(entries, ask_routes, workers=None, now=None):
    """Run ask routes over a full query queue through one scheduler.

    Lane F aimode_backfill_schedule.run_backfill is the only queue
    executor: load-aware shards, one browser page per shard answering
    many queries in sequence, captcha route cooldown and switch,
    checkpoint-shaped task state, no query or budget cap. This
    adapter only binds entries and routes to that executor and
    returns answers by query. Cache writing stays with the Oracle
    collectors that parse answers.
    """
    import aimode_backfill_schedule as sched
    rows = list(entries or [])
    routes_in = [(str(name), ask) for name, ask in (ask_routes or [])
                 if callable(ask)]
    answers, status = {}, {}
    if not rows or not routes_in:
        return {"answers": answers, "status": status,
                "queried": 0, "answered": 0, "blocked_routes": []}
    core = oracle_tool("fetch_injuries_aimode")
    ask_by_route = dict(routes_in)
    pages = workers or worker_count_for_queue(len(rows))
    tasks, buckets = [], {}
    seen_queries = set()
    for index, entry in enumerate(rows):
        query = entry.get("query") if isinstance(entry, dict) else entry
        if not query or str(query) in seen_queries:
            # One page answers each distinct query once. A duplicate
            # entry shares the first entry's answer and status.
            continue
        seen_queries.add(str(query))
        task = sched.GapTask(
            event_id=str((entry.get("eventId") if isinstance(entry, dict)
                          else None) or index),
            field="answer", query=str(query),
            kickoff_utc=(entry.get("kickoff_utc")
                         if isinstance(entry, dict) else None),
            market_count=int((entry.get("marketCount") or 0)
                             if isinstance(entry, dict) else 0),
            severity=int((entry.get("severity") or 1)
                         if isinstance(entry, dict) else 1))
        tasks.append(task)
        buckets[task.task_id] = {}
    routes = [sched.Route(name=name, pages=max(1, int(pages)))
              for name, _ask in routes_in]
    queried = [0]
    clock = _clock_for(now)

    def ask(route_name, task):
        if _owner_dead(ask_by_route[route_name]):
            return {"status": "usage_limit",
                    "error": "usage_limit on route %s: asker closed "
                             "after an earlier block" % route_name}
        queried[0] += 1
        try:
            text = ask_by_route[route_name](task.query)
        except Exception as exc:
            return {"status": "error",
                    "error": "%s: %s" % (type(exc).__name__, exc)}
        if text is not None and schedule.is_usage_limit_answer(text):
            _close_dead_owner(ask_by_route[route_name])
            return {"status": "usage_limit",
                    "error": "usage limit on route %s" % route_name,
                    "cooldown_until": schedule.usage_limit_reset_epoch(
                        text, clock())}
        if text is not None and schedule.is_blocked_answer(text):
            _close_dead_owner(ask_by_route[route_name])
            return {"status": "captcha", "error": "route blocked"}
        if isinstance(text, str) and text.strip():
            return {"status": "answered", "answer": text,
                    "answer_ref": route_name}
        return {"status": "empty", "error": "empty answer"}

    def merge(task, answer):
        buckets[task.task_id]["answer"] = answer
        answers[task.query] = answer
        status[task.query] = {"status": "answered",
                              "route": task.answer_ref}

    try:
        load1 = os.getloadavg()[0]
    except (OSError, AttributeError):
        load1 = 0.0
    sched.run_backfill(
        tasks, routes, ask, merge,
        lambda task: buckets[task.task_id],
        load1=load1, clock=clock,
        sleep=(clock.sleep if isinstance(clock, _StageClock)
               else lambda seconds: None),
        max_rounds=len(tasks) * (len(routes) + 2) + 5)
    blocked = sorted(r.name for r in routes
                     if r.captcha_count or r.usage_limit_count)
    for task in tasks:
        if task.query in answers:
            continue
        if task.status == "unavailable":
            outcome = "empty"
        elif task.last_error and ("captcha" in str(task.last_error)
                                  or "usage_limit" in str(
                                      task.last_error)):
            outcome = "route_blocked"
        elif task.last_error:
            outcome = "error"
        else:
            outcome = task.status
        status.setdefault(task.query, {"status": outcome,
                                       "route": None,
                                       "detail": task.last_error})
    return {"answers": answers, "status": status,
            "queried": queried[0], "answered": len(answers),
            "blocked_routes": blocked,
            "workers": max(1, int(pages)),
            "scheduler": "aimode_backfill_schedule.run_backfill",
            "tasks": [task.task_id for task in tasks]}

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


def _ensure_relay(runner=subprocess.run,
                  relay_script: Path = ENSURE_RELAY_SCRIPT) -> dict:
    """Ensure the loopback relay is healthy, real HTTPS check inside
    the helper script. Returns a plain status record, no secrets.

    The script path is injectable so tests prove the plumbing with a
    fixture file instead of depending on this VM home layout, which
    hosted CI does not have. Production keeps the VM default.
    """
    if not Path(relay_script).exists():
        return {"ok": False, "detail": "ensure-relay.sh missing at %s"
                % relay_script}
    try:
        proc = _run_cmd(runner, ["bash", str(relay_script)],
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


def vm_egress_preflight(env=None, runner=subprocess.run,
                        relay_script: Path = ENSURE_RELAY_SCRIPT,
                        ca_path: Path = EGRESS_CA_PATH,
                        nssdb: Path = NSSDB_DIR) -> dict:
    """Route 1 egress plumbing around verbatim Oracle code.

    Ensures relay health, trusts the egress CA in the Chromium NSS
    database, then points the process proxy environment at the
    relay. Oracle LiveAsker, StatsAsker and the xG table function
    inherit that environment unchanged; their launch calls are not
    touched. Proxy environment is set only when relay and trust
    both pass, so a failed preflight never half-routes a query.
    """
    env = os.environ if env is None else env
    relay = _ensure_relay(runner, relay_script=relay_script)
    trust = _trust_egress_ca(runner, ca_path=ca_path, nssdb=nssdb)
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


# ------------------------------------------------- child route agents
# Peter correction 24 Dec 2026: continuation lives in this Python
# code, not an external cron agent. The parent process supervises
# separate Python children. Each child owns one Oracle asker and
# browser. Captcha closes and discards that child agent. A different
# child resumes exact pending queries from checkpoint state.

def _asker_kind_for_tier(tier):
    return "stats" if tier == "stats_gap_thin" else "shared"


def _entry_gap_task(entry):
    tier = str(entry.get("tier") or "shared")
    discriminator = entry.get("side") or entry.get("team") or "shared"
    return schedule.GapTask(
        event_id=str(entry.get("eventId") or entry.get("event_id") or ""),
        field="%s.%s" % (tier, discriminator),
        query=str(entry.get("query") or ""),
        kickoff_utc=entry.get("kickoff_utc"),
        market_count=int(entry.get("marketCount") or
                         entry.get("market_count") or 0),
        # Priority can go negative for a past-kickoff fixture;
        # the checkpoint severity bound is 0 to 1000, so clamp
        # here instead of crashing the live queue write.
        severity=max(0, min(1000, int(entry.get("severity") or 1))))


def write_route_agent_checkpoint(path, entries, routes=None,
                                 metadata=None):
    """Write or resume the exact-query checkpoint atomically.

    Checkpoint date must match the run date or the stale file is
    refused. Existing state is inherited only when event, field,
    exact query and kickoff all match. Changed kickoff starts
    pending with the reason named. Tasks no longer in the entry
    list are named dropped in metadata, never silently deleted.
    Consumed state survives only with reader proof in the row.
    """
    path = Path(path)
    metadata = dict(metadata or {})
    if not metadata.get("date"):
        raise ValueError(
            "route agent checkpoint requires a run date; a dateless "
            "checkpoint cannot refuse stale state")
    checkpoint = schedule.Checkpoint(path)
    old_tasks, old_routes = checkpoint.load(
        expected_date=metadata.get("date"))
    old_by_id = {task.task_id: task for task in old_tasks}
    tasks = []
    seen = set()
    for entry in entries or []:
        task = _entry_gap_task(entry)
        if not task.query or task.task_id in seen:
            continue
        seen.add(task.task_id)
        old = old_by_id.get(task.task_id)
        if old is not None:
            same = (old.event_id == task.event_id
                    and old.field == task.field
                    and old.query == task.query
                    and old.kickoff_utc == task.kickoff_utc)
            if same:
                task.status = old.status
                task.attempts = old.attempts
                task.routes_tried = list(old.routes_tried)
                task.empty_routes = list(old.empty_routes)
                task.next_retry_at = old.next_retry_at
                task.answer_ref = old.answer_ref
                task.answer = old.answer
                task.last_error = old.last_error
                task.fetched_at = old.fetched_at
                task.consumed_by = old.consumed_by
                task.consumed_before_hash = old.consumed_before_hash
                task.consumed_after_hash = old.consumed_after_hash
                if task.status == "consumed" and not task.consumed_by:
                    task.status = "merged"
                if task.answer is not None and (
                        schedule.is_usage_limit_answer(task.answer)
                        or schedule.is_blocked_answer(task.answer)):
                    # A block notice cached as an answer is poison,
                    # never data. Re-ask it on a healthy route.
                    task.status = "pending"
                    task.answer = None
                    task.fetched_at = None
                    task.consumed_by = None
                    task.last_error = (
                        "checkpoint answer was a block notice; "
                        "purged and re-queued")
            else:
                task.last_error = (
                    "checkpoint identity changed (kickoff, exact "
                    "query, event or field); old answer not inherited")
        tasks.append(task)
    dropped = sorted(set(old_by_id) - seen)
    if dropped:
        metadata["dropped_task_ids"] = dropped
    route_rows = list(routes or [])
    if old_routes:
        old_by_name = {route.name: route for route in old_routes}
        merged_routes = []
        for route in route_rows:
            # Cooldown belongs to the egress, not the route name.
            # Renaming vm:shared to vm:stats must not evade a usage
            # limit on the same limited egress.
            same_egress = [old for old in old_routes
                           if old.egress_name == route.egress_name]
            old = old_by_name.get(route.name)
            if old is not None:
                route.healthy = old.healthy
                route.answered_count = old.answered_count
            if same_egress:
                route.cooldown_until = max(
                    [route.cooldown_until]
                    + [row.cooldown_until for row in same_egress])
                route.captcha_count = max(
                    [route.captcha_count]
                    + [row.captcha_count for row in same_egress])
                route.usage_limit_count = max(
                    [route.usage_limit_count]
                    + [getattr(row, "usage_limit_count", 0)
                       for row in same_egress])
            merged_routes.append(route)
        route_rows = merged_routes or old_routes
    checkpoint.save(tasks, route_rows, metadata=metadata)
    return tasks, route_rows

def _nested_bucket(field, answer):
    node = root = {}
    parts = str(field).split(".")
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = answer
    return root


def run_route_agent_worker(checkpoint_path, result_path, agent_id, route,
                           task_ids, asker_factory=None,
                           timeout_s=DEFAULT_TIMEOUT_S, nonce=None,
                           date=None):
    """Child-process entrypoint for one route attempt.

    Creates one fresh Oracle asker for the route kind, asks assigned
    exact queries sequentially on its page, writes each answer to
    the per-agent result file atomically, and returns EXIT_CAPTCHA
    after closing the asker on a blocked page. The parent supervisor
    owns replacement, cooldown and resume.
    """
    checkpoint = schedule.Checkpoint(checkpoint_path)
    tasks, routes = checkpoint.load(expected_date=date)
    nonce = nonce or os.environ.get("AIMODE_AGENT_NONCE")
    by_id = {task.task_id: task for task in tasks}
    assigned = [by_id[task_id] for task_id in task_ids
                if task_id in by_id]
    kind = route.split(":", 1)[1] if ":" in route else "shared"
    if assigned and kind not in ("shared", "stats"):
        kind = _asker_kind_for_tier(assigned[0].field.split(".", 1)[0])
    answers_by_id = {}
    answers_by_query = {}

    def write_result(status, exit_code, pending, error=None,
                     closed=False, empty_ids=None, expired_ids=None,
                     cooldown_until=None):
        payload = {
            "status": status, "exit_code": exit_code,
            "agent_id": agent_id, "route": route, "kind": kind,
            "nonce": nonce,
            "assigned_task_ids": [task.task_id for task in assigned],
            "query_hashes": {task.task_id: schedule.query_hash(
                task.query) for task in assigned},
            "kickoffs": {task.task_id: task.kickoff_utc
                         for task in assigned},
            "answer_hashes": {task_id: schedule.answer_hash(answer)
                              for task_id, answer
                              in answers_by_id.items()},
            "fetched_at": utc_now_iso(),
            "pid": os.getpid(), "closed": closed,
            "profile_dir": os.environ.get("AIMODE_AGENT_PROFILE_DIR"),
            "answers": dict(answers_by_query),
            "answers_by_task_id": dict(answers_by_id),
            "pending_task_ids": [task.task_id for task in pending],
            "pending_queries": [task.query for task in pending],
            "empty_task_ids": list(empty_ids or []),
            "expired_task_ids": list(expired_ids or []),
            "cooldown_until": cooldown_until,
            "error": error,
        }
        write_json_atomic(Path(result_path), payload)
        return payload

    def merge(task, answer):
        answers_by_id[task.task_id] = answer
        answers_by_query[task.query] = answer
        pending = [row for row in assigned
                   if row.task_id not in answers_by_id]
        write_result("running", schedule.EXIT_OK, pending)

    factory = asker_factory or (
        lambda asker_kind: start_asker(asker_kind, timeout_s))
    result = schedule.run_route_agent_attempt(
        assigned, route, agent_id,
        asker_factory=lambda route_name, aid: factory(kind),
        merge=merge,
        bucket_for=lambda task: _nested_bucket(
            task.field, answers_by_id.get(task.task_id)))
    pending = [by_id[task_id] for task_id in result["pending_task_ids"]
               if task_id in by_id]
    payload = write_result(
        result["status"], result["exit_code"], pending,
        error=result.get("error"), closed=result.get("closed"),
        empty_ids=result.get("empty_task_ids"),
        expired_ids=result.get("expired_task_ids"))
    payload["close_failed"] = result.get("close_failed")
    payload["close_errors"] = result.get("close_errors")
    write_json_atomic(Path(result_path), payload)
    return result["exit_code"]


def _signal_process_group(process, sig):
    """Signal the child process group, browser grandchildren too."""
    pid = getattr(process, "pid", None)
    if pid and process.poll() is None:
        try:
            pgid = os.getpgid(pid)
            # Only a session leader child owns its group. Never
            # signal our own group or a reused pid stranger group.
            if pgid == pid and pgid != os.getpgrp():
                os.killpg(pgid, sig)
                return True
        except (ProcessLookupError, PermissionError, OSError):
            pass
    try:
        if sig == signal.SIGKILL:
            process.kill()
        else:
            process.terminate()
        return True
    except Exception:
        return False


class _ChildProcess:
    """Popen wrapper that reads the per-agent atomic result file."""

    def __init__(self, process, result_path, log_handle=None):
        self._process = process
        self._result_path = Path(result_path)
        self._log_handle = log_handle
        self.pid = getattr(process, "pid", None)

    def wait(self, timeout=None):
        try:
            return self._process.wait(timeout=timeout)
        finally:
            if self._log_handle is not None and \
                    self._process.poll() is not None:
                self._log_handle.close()
                self._log_handle = None

    def poll(self):
        return self._process.poll()

    def terminate(self):
        return _signal_process_group(self._process, signal.SIGTERM)

    def kill(self):
        return _signal_process_group(self._process, signal.SIGKILL)

    def result(self):
        if self._result_path.exists() and \
                self._result_path.stat().st_size > 8 * 1024 * 1024:
            return {"binding_error": "child result file too large",
                    "answers": {}, "rejected_task_ids": []}
        return load_json(self._result_path, {})


def _prepare_agent_result_path(result_path):
    """Clear a stale or preplanted result before launch.

    A result file that already exists can never be this child
    output. Symlinks are refused, never followed. Parent folders
    are private.
    """
    result_path = Path(result_path)
    result_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(result_path.parent, 0o700)
    except OSError:
        pass
    if result_path.is_symlink():
        raise ValueError("agent result path is a symlink: %s"
                         % result_path)
    try:
        result_path.unlink()
    except FileNotFoundError:
        pass
    return result_path


_CHILD_ENV_KEYS = (
    "PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE",
    "TZ", "TMPDIR", "DISPLAY", "XDG_RUNTIME_DIR", "SSL_CERT_FILE",
    "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "no_proxy", "NO_PROXY")


def _child_env(agent_id, profile_dir, nonce, base_env=None):
    """Minimal child environment. No parent secrets cross over."""
    base = os.environ if base_env is None else base_env
    env = {key: base[key] for key in _CHILD_ENV_KEYS if key in base}
    for key in PROXY_ENV_KEYS:
        if key in base:
            env[key] = base[key]
    env["AIMODE_AGENT_ID"] = agent_id
    env["AIMODE_AGENT_PROFILE_DIR"] = str(profile_dir)
    env["AIMODE_AGENT_NONCE"] = nonce
    return env


class _ResultProcess:
    """Bind a launched handle result to its assignment.

    Answers survive only for assigned task identifiers, and only
    when agent, route and process nonce match the launch. Anything
    else is rejected by name with the binding error recorded.
    """

    def __init__(self, handle, result_path, assigned, agent_id=None,
                 route=None, nonce=None):
        self._handle = handle
        self._result_path = Path(result_path)
        self._assigned = list(assigned)
        self._agent_id = agent_id
        self._route = route
        self._nonce = nonce
        self.pid = getattr(handle, "pid", None)

    def wait(self, timeout=None):
        return self._handle.wait(timeout=timeout)

    def poll(self):
        poll = getattr(self._handle, "poll", None)
        return poll() if callable(poll) else None

    def terminate(self):
        return self._handle.terminate()

    def kill(self):
        return self._handle.kill()

    def result(self):
        if self._result_path.exists() and \
                self._result_path.stat().st_size > 8 * 1024 * 1024:
            return {"answers": {}, "rejected_task_ids": [
                        task.task_id for task in self._assigned],
                    "binding_error": "child result file too large"}
        result_fn = getattr(self._handle, "result", None)
        result = result_fn() if callable(result_fn) else {}
        if not result:
            result = load_json(self._result_path, {})
        result = dict(result or {})
        assigned_ids = {task.task_id for task in self._assigned}
        errors = []
        if self._agent_id is not None \
                and result.get("agent_id") != self._agent_id:
            errors.append("agent_id mismatch")
        if self._route is not None \
                and result.get("route") != self._route:
            errors.append("route mismatch")
        if self._nonce is not None \
                and result.get("nonce") != self._nonce:
            errors.append("nonce mismatch")
        if set(result.get("assigned_task_ids") or []) != {
                task.task_id for task in self._assigned}:
            errors.append("assigned_task_ids mismatch")
        query_hashes = result.get("query_hashes") or {}
        if not isinstance(query_hashes, dict):
            errors.append("query_hashes missing")
        else:
            for task in self._assigned:
                if query_hashes.get(task.task_id) != \
                        schedule.query_hash(task.query):
                    errors.append("query_hash mismatch for %s"
                                  % task.task_id)
        kickoffs = result.get("kickoffs") or {}
        if not isinstance(kickoffs, dict):
            errors.append("kickoffs missing")
        else:
            for task in self._assigned:
                if kickoffs.get(task.task_id) != task.kickoff_utc:
                    errors.append("kickoff mismatch for %s"
                                  % task.task_id)
        for list_key in ("pending_task_ids", "empty_task_ids",
                         "rejected_task_ids", "expired_task_ids"):
            value = result.get(list_key)
            if value is not None and (
                    not isinstance(value, list)
                    or any(not isinstance(item, str) for item in value)):
                errors.append("%s malformed" % list_key)
                result[list_key] = []
        answers = dict(result.get("answers_by_task_id") or {})
        exact = result.get("answers") or {}
        if isinstance(exact, dict):
            for task in self._assigned:
                if task.task_id not in answers and task.query in exact:
                    answers[task.task_id] = exact[task.query]
                elif task.task_id not in answers \
                        and task.task_id in exact:
                    answers[task.task_id] = exact[task.task_id]
            assigned_queries = {task.query for task in self._assigned}
            for key in exact:
                if key not in assigned_ids \
                        and key not in assigned_queries:
                    answers.setdefault(str(key), exact[key])
        rejected = sorted(str(task_id) for task_id in answers
                          if task_id not in assigned_ids)
        answers = {task_id: answer for task_id, answer
                   in answers.items() if task_id in assigned_ids}
        hashes = result.get("answer_hashes") or {}
        if isinstance(hashes, dict):
            for task_id in list(answers):
                want = hashes.get(task_id)
                if want is not None and want != schedule.answer_hash(
                        answers[task_id]):
                    rejected.append(task_id)
                    del answers[task_id]
                    errors.append("answer_hash mismatch for %s"
                                  % task_id)
        if errors:
            rejected += sorted(answers)
            answers = {}
            result["binding_error"] = "; ".join(errors)
        result["answers"] = answers
        result["rejected_task_ids"] = sorted(set(
            rejected + [str(task_id) for task_id in
                        (result.get("rejected_task_ids") or [])]))
        # Preserve launch identity for the scheduler binding check
        # only when the child actually proved it. On mismatch the
        # scheduler must see the failure, so keep child values.
        return result

def supervise_live_query_queue(entries, run_dir, date, workers=None,
                               deadline_epoch=None,
                               process_launcher=None, now=None,
                               timeout_s=DEFAULT_TIMEOUT_S):
    """Supervise separate Python children over exact live queries.

    Parallel shards are separate child processes. Each child owns a
    fresh Oracle asker, browser, context and isolated worker profile
    directory. Captcha exit closes that child agent, cools the vm
    egress, and a different child resumes pending work on a healthy
    route or after cooldown when the stage deadline allows waiting.
    Answered exact queries persist in the checkpoint and never repeat.
    """
    rows = [entry for entry in entries or [] if entry.get("query")]
    root = cache_root(run_dir)
    checkpoint_path = root / ("route_agent_checkpoint_%s.json" % date)
    kinds = sorted({_asker_kind_for_tier(row.get("tier")) for row in rows})
    worker_total = worker_count_for_queue(len(rows), workers)
    pages = worker_total if len(kinds) <= 1 else 1
    routes = [schedule.Route("vm:%s" % kind, pages=max(1, pages),
                             egress="vm")
              for kind in kinds]
    tasks, routes = write_route_agent_checkpoint(
        checkpoint_path, rows, routes=routes,
        metadata={"date": date, "supervisor_pid": os.getpid()})
    task_by_id = {task.task_id: task for task in tasks}
    entry_by_task = {}
    for row in rows:
        entry_by_task[_entry_gap_task(row).task_id] = row
    # A shard must not mix asker kinds. Scheduler routes already
    # encode kind, but its generic shard choice can assign any task
    # to any route. Partition supervision by kind while launching
    # kind groups through one checkpoint and shared route cooldown.
    # The common live case has shared and stats; each group still
    # gets parallel child shards inside its route pages.
    answers = {task.query: task.answer for task in tasks
               if task.status in schedule.DONE_STATUSES
               and task.answer is not None}
    if not rows:
        return {"status": "complete", "answers": answers,
                "checkpoint": str(checkpoint_path),
                "census": schedule.census(tasks), "agents": [],
                "pending_queries": [], "cooldown_routes": [],
                "expired_task_ids": []}

    def launch(route, task_ids, agent_id, nonce=None):
        result_path = _prepare_agent_result_path(
            root / "agent_results" / ("%s.json" % agent_id))
        profile_dir = root / "agent_profiles" / agent_id
        profile_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(profile_dir, 0o700)
        except OSError:
            pass
        python = str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable
        command = [python, str(HERE / "google_ai_mode.py"),
                   "--worker-mode", "route-agent",
                   "--run-dir", str(run_dir), "--date", str(date),
                   "--agent-checkpoint", str(checkpoint_path),
                   "--agent-result", str(result_path),
                   "--agent-id", agent_id, "--agent-route", route,
                   "--agent-task-ids", ",".join(task_ids),
                   "--timeout-s", str(timeout_s)]
        assigned = [task_by_id[task_id] for task_id in task_ids]
        if process_launcher is not None:
            import inspect as _inspect
            params = _inspect.signature(process_launcher).parameters
            if "nonce" in params or any(
                    param.kind == _inspect.Parameter.VAR_KEYWORD
                    for param in params.values()):
                handle = process_launcher(command, agent_id, route,
                                          task_ids, result_path,
                                          nonce=nonce)
            else:
                handle = process_launcher(command, agent_id, route,
                                          task_ids, result_path)
        else:
            log_path = root / "agent_logs" / ("%s.log" % agent_id)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.chmod(log_path.parent, 0o700)
            except OSError:
                pass
            log_fd = os.open(log_path, os.O_WRONLY | os.O_CREAT
                             | os.O_APPEND, 0o600)
            log_handle = os.fdopen(log_fd, "ab")
            env = _child_env(agent_id, profile_dir, nonce or "")
            process = subprocess.Popen(
                command, cwd=str(profile_dir), env=env,
                stdout=log_handle, stderr=subprocess.STDOUT,
                start_new_session=True)
            handle = _ChildProcess(process, result_path, log_handle)
        return _ResultProcess(handle, result_path, assigned,
                              agent_id=agent_id, route=route,
                              nonce=nonce)

    def merge(task, answer):
        task.answer = answer
        task.status = "answered"
        answers[task.query] = answer

    def bucket_for(task):
        return _nested_bucket(task.field, task.answer)

    try:
        load1 = os.getloadavg()[0]
    except (AttributeError, OSError):
        load1 = 0.0
    # Supervise one kind at a time only when both kinds exist would
    # serialise browsers. Instead, run kind supervisors in threads;
    # each launches separate child processes, so browser work is in
    # children, not parent threads. Checkpoint writes are atomic and
    # each supervisor owns disjoint tasks. Route cooldown is shared
    # through the route objects and final checkpoint save below.
    groups = []
    for kind in kinds:
        group_tasks = [task for task in tasks
                       if _asker_kind_for_tier(
                           task.field.split(".", 1)[0]) == kind]
        group_routes = [route for route in routes
                        if route.name == "vm:%s" % kind]
        groups.append((kind, group_tasks, group_routes))
    clock = _clock_for(now)
    child_timeout = None
    if deadline_epoch is not None:
        child_timeout = max(1.0, deadline_epoch - clock())
        if isinstance(clock, _StageClock):
            child_timeout = min(child_timeout, float(timeout_s))
    results = {}
    group_clocks = []
    route_copies = []
    shared_checkpoint = schedule.Checkpoint(checkpoint_path)

    def run_group(kind, group_tasks, group_routes):
        group_clock = _clock_for(now)
        group_clocks.append(group_clock)
        supervisor_routes = routes
        shard_routes = group_routes
        checkpoint_routes = routes
        if isinstance(group_clock, _StageClock):
            # Route objects are shared between parallel groups,
            # and a captcha stamps the cooldown on every route
            # sharing the egress, using the stamping group clock.
            # Under an injected stage clock that lets one group
            # virtual timeline stamp the other group route far
            # into its future and expire its task unretried. Each
            # group therefore supervises its own route copies and
            # the copies merge back below. On the production wall
            # clock every group reads the same real time and the
            # shared egress cooldown stays shared, as intended.
            copies = {}
            for route in group_routes:
                copied = schedule.Route(
                    route.name, healthy=route.healthy,
                    pages=route.pages,
                    cooldown_until=route.cooldown_until,
                    captcha_count=route.captcha_count,
                    usage_limit_count=route.usage_limit_count,
                    answered_count=route.answered_count,
                    egress=route.egress)
                copies[id(route)] = copied
                route_copies.append((route, copied, (
                    route.captcha_count, route.usage_limit_count,
                    route.answered_count)))
            supervisor_routes = list(copies.values())
            shard_routes = supervisor_routes
            checkpoint_routes = [copies.get(id(route), route)
                                 for route in routes]
        results[kind] = schedule.supervise_route_agents(
            group_tasks, supervisor_routes, launch, merge,
            bucket_for,
            load1=load1, checkpoint=shared_checkpoint,
            checkpoint_state=lambda: (
                tasks, checkpoint_routes,
                {"date": date, "supervisor_pid": os.getpid()}),
            shard_routes=shard_routes, clock=group_clock,
            sleep=(group_clock.sleep
                   if isinstance(group_clock, _StageClock)
                   else time.sleep),
            deadline_epoch=deadline_epoch,
            wait_until_epoch=deadline_epoch,
            child_timeout_s=child_timeout)

    if len(groups) == 1:
        run_group(*groups[0])
    else:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=len(groups)) as pool:
            list(pool.map(lambda group: run_group(*group), groups))
    # Merge injected-clock route copies back into the shared route
    # records, so the final checkpoint and cooldown report carry
    # every group counts and the latest cooldown stamp.
    for route, copied, base_counts in route_copies:
        route.cooldown_until = max(route.cooldown_until,
                                   copied.cooldown_until)
        route.captcha_count += copied.captcha_count - base_counts[0]
        route.usage_limit_count += (copied.usage_limit_count
                                    - base_counts[1])
        route.answered_count += copied.answered_count - base_counts[2]
        route.healthy = route.healthy and copied.healthy
    for task in tasks:
        if task.answer is not None and task.status == "merged":
            task.status = "answered"
    safe_agents = [{key: value for key, value in agent.items()
                    if key != "nonce"}
                   for result in results.values()
                   for agent in result.get("agents", [])]
    shared_checkpoint.save(
        tasks, routes,
        metadata={"date": date, "supervisor_pid": os.getpid(),
                  "agents": safe_agents})
    statuses = [result.get("status") for result in results.values()]
    # Worst group status wins. A complete first group must never
    # mask an unhealthy, deadline or cooldown later group.
    status = "complete"
    for candidate in ("all_routes_unhealthy", "deadline",
                      "all_routes_cooldown", "waiting_retry",
                      "max_rounds"):
        if candidate in statuses:
            status = candidate
            break
    else:
        if not all(value == "complete" for value in statuses):
            status = statuses[0] if statuses else "complete"
    return {"status": status, "answers": answers,
            "checkpoint": str(checkpoint_path),
            "census": schedule.census(tasks),
            "agents": safe_agents,
            "pending_queries": [task.query for task in tasks
                                if task.status in ("pending",
                                                   "in_progress")],
            "cooldown_routes": [
                route.name for route in routes
                if route.cooldown_until > max(
                    [clock()] + [group_clock()
                                 for group_clock in group_clocks])],
            "rejected_task_ids": sorted({
                task_id for result in results.values()
                for task_id in result.get("rejected_task_ids", [])}),
            "expired_task_ids": sorted({
                task_id for result in results.values()
                for task_id in result.get("expired_task_ids", [])})}


# ------------------------------------------------------------------- xG

def residual_xg_teams(teams, structured_table) -> list:
    """Teams still missing xG after the structured merge.

    Structured means Understat, FotMob, Sofascore or FBref already
    covered the team. Backfill queries every team without a structured record.
    """
    funnel = oracle_tool("xg_funnel")
    table = structured_table if isinstance(structured_table, dict) else {}
    return [t for t in teams if funnel.find_record(table, t) is None]


def _injury_players_list(value, max_items=30):
    """Validate cached injury players: names or name/type/reason dicts."""
    if value is None:
        return [], True
    if not isinstance(value, list) or len(value) > max_items:
        return [], False
    out = []
    for item in value:
        if isinstance(item, str):
            name = _plain_name(item)
            if name is None:
                return [], False
            out.append(name)
        elif isinstance(item, dict) and set(item) <= {
                "name", "type", "reason", "status"}:
            name = _plain_name(item.get("name"))
            kind = item.get("type") or item.get("status") or "out"
            reason = item.get("reason") or ""
            if name is None or kind not in (
                    "out", "doubtful", "suspended", "injured",
                    "ruled_out", "questionable"):
                return [], False
            if not isinstance(reason, str) or len(reason) > 200 or \
                    "<" in reason or ">" in reason:
                return [], False
            import aimode_validation as val
            if val.injection_flags(reason):
                return [], False
            out.append({"name": name, "type": kind, "reason": reason})
        else:
            return [], False
    return out, True


def _canonical_hash(value) -> str:
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def _season_from_text(value):
    text = str(value or "")
    match = re.search(r"(20\d{2})\s*[/-]\s*(\d{2,4})", text)
    if not match:
        # Gismo season labels read "Premier League 26/27".
        short = re.search(r"\b(\d{2})\s*/\s*(\d{2})\b", text)
        if short and int(short.group(2)) == int(short.group(1)) + 1:
            return "20%s/%s" % (short.group(1), short.group(2))
        return None
    start, end = int(match.group(1)), match.group(2)
    end_year = int(end) if len(end) == 4 else (start // 100) * 100 + int(end)
    if end_year <= start:
        end_year += 100
    return "%d/%02d" % (start, end_year % 100)


def _expected_xg_scope(event, side, date, candidate_competition=None):
    """Expected competition and season for one side, never answer-led.

    Side scope fields win. Fixture league is next. A cup fixture is
    the one named exception: expected goals scope is the team league
    season, so a non-cup candidate competition is accepted as scope
    only with the expected season still enforced by the validator.
    """
    event = event if isinstance(event, dict) else {}
    competition = (event.get(side + "_xg_competition") or
                   event.get(side + "_competition") or
                   event.get("xg_competition") or
                   event.get("competition") or event.get("league"))
    season = (event.get(side + "_season") or event.get("season") or
              event.get("season_name") or
              ((event.get("stats") or {}).get("ids") or {}).get("season")
              if isinstance(event.get("stats"), dict) else None)
    season = _season_from_text(season) or season
    if not season:
        try:
            day = datetime.strptime(str(date)[:10], "%Y-%m-%d").date()
            start = day.year if day.month >= 8 else day.year - 1
            season = "%d/%02d" % (start, (start + 1) % 100)
        except ValueError:
            season = None
    # Expected goals are a team league-season measure. The answer
    # scope names that league; fixture league text is only a naming
    # variant (Egyptian Premier League against Premier League) or a
    # cup name (Turkiye Kupasi against Super Lig), so exact token
    # equality against the fixture league quarantines true data.
    # Season stays enforced: a prior-season scope still mismatches
    # the expected current season in the validator.
    if candidate_competition and _competition_scope_ok(
            competition, candidate_competition):
        competition = candidate_competition
    return competition, season


_COMPETITION_ALIASES = (
    {"arabian gulf league", "uae pro league"},
    {"botola pro", "botola pro d1"},
)


def _competition_scope_ok(expected, candidate):
    """League-season scope may name the fixture league in variant
    words, or the team league behind a cup fixture. A wholly other
    division is not scope, it is a wrong-competition answer."""
    def tokens(value):
        return {t for t in _fold_team(value).split()
                if t not in ("the", "season", "d1", "d2")
                and not t.isdigit()}
    exp, cand = tokens(expected), tokens(candidate)
    if not exp or not cand:
        return False
    if exp <= cand or cand <= exp:
        return True
    folded_exp, folded_cand = _fold_team(expected), _fold_team(candidate)
    for group in _COMPETITION_ALIASES:
        if folded_exp in group and folded_cand in group:
            return True
    # Cup fixture: expected goals scope is the team league season.
    if exp & {"cup", "kupasi", "copa", "pokal", "coppa"}:
        league_like = cand & {"league", "lig", "liga", "ligue",
                              "premiership", "serie", "bundesliga",
                              "eredivisie", "superliga"}
        return bool(league_like) and not (
            cand & {"cup", "kupasi", "copa", "pokal", "coppa"})
    return False


def _plain_name(value, max_len=80):
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not text or len(text) > max_len or "<" in text or ">" in text:
        return None
    import aimode_validation as val
    if val.injection_flags(text):
        return None
    tokens = text.split()
    if any(not any(ch.isalpha() for ch in token) or
           any(not (ch.isalpha() or ch in "'’.-") for ch in token)
           for token in tokens):
        return None
    return text


def _plain_name_list(value, max_items=30):
    if value is None:
        return [], True
    if not isinstance(value, list) or len(value) > max_items:
        return [], False
    out = []
    for item in value:
        name = _plain_name(item)
        if name is None:
            return [], False
        if name not in out:
            out.append(name)
    return out, True


def _xg_validation_context(event, side):
    """Fixture facts the strict validator needs, from supplied data.

    Competition is the team league scope when the fixture record
    names it. The day fixture league is not forced, because a cup
    fixture correctly uses league-season expected goals. Season,
    aliases, supplied value and gismo or enrichment goals reference
    travel when present. Missing facts stay missing and the record
    must still name team, competition, season, source and as-of.
    """
    event = event if isinstance(event, dict) else {}
    aliases = []
    for key in (side + "_aliases", side + "_team_aliases",
                "team_aliases", "aliases"):
        value = event.get(key)
        if isinstance(value, dict):
            value = value.get(side) or value.get(event.get(side))
        if isinstance(value, (list, tuple)):
            aliases.extend(str(v) for v in value if v)
        elif value:
            aliases.append(str(value))
    existing = None
    current = (event.get("xg") or {}).get(side) or {}
    if isinstance(current, dict) and current.get("xgf") is not None:
        existing = current
    if existing is None:
        fotmob = ((event.get("external") or {}).get("fotmob") or {})
        row = fotmob.get("xg_" + side) or {}
        if isinstance(row, dict) and row.get("xg") is not None:
            existing = row
    if existing is None:
        fd_xg = ((event.get("football_data") or {}).get("xg") or {})
        if fd_xg.get(side + "_season_xg_for") is not None:
            existing = {"xgf": fd_xg.get(side + "_season_xg_for"),
                        "xga": fd_xg.get(
                            side + "_season_xg_against")}
    reference = {}
    recent = ((event.get("stats") or {}).get("recentGoals") or {})
    row = recent.get(side) or {}
    if isinstance(row, dict):
        if row.get("scored_avg") is not None:
            reference["goals_for"] = row.get("scored_avg")
        if row.get("conceded_avg") is not None:
            reference["goals_against"] = row.get("conceded_avg")
    enrichment = ((event.get("enrichment") or {}).get(
        "enrichment") or event.get("enrichment") or {})
    if isinstance(enrichment, dict):
        for section, key, ref_key in (
                ("attacking", "goals_scored_per_match", "goals_for"),
                ("defensive", "goals_conceded_per_match",
                 "goals_against")):
            if ref_key in reference:
                continue
            block = ((enrichment.get(section) or {}).get(side) or {})
            value = block.get(key) if isinstance(block, dict) else None
            if isinstance(value, dict):
                value = value.get("value")
            if value is not None:
                reference[ref_key] = value
    return {
        "competition": (event.get("xg_competition") or
                        event.get("league_scope") or
                        event.get(side + "_league") or
                        event.get("team_league")),
        "season": event.get("season") or event.get("xg_season"),
        "existing": existing,
        "reference": reference or None,
        "aliases": tuple(dict.fromkeys(aliases)),
    }


def _xg_pack_query(team, fixture):
    """Atomic exact expected-goals query for one team side.

    Same template as the live route, so pack answers and route
    answers carry identical proof fields for the validator.
    """
    import aimode_xg as _xg_query_lane
    league = ""
    if isinstance(fixture, dict):
        side = "home" if fixture.get("home") == team else "away"
        league = str(fixture.get(side + "_league")
                     or fixture.get("data_league")
                     or fixture.get("league_scope")
                     or fixture.get("team_league")
                     or fixture.get("league")
                     or fixture.get("competition") or "").strip()
    return _xg_query_lane.QUERY_TEMPLATE.format(
        team=team, league=league or "their league")


def _scope_league(team_scopes, team):
    """League name from a team scope tuple, or None.

    Scopes carry (competition, season) in the xG route; older
    callers may pass a plain league string. Anything else is
    unknown and the query falls back to a generic league phrase,
    never an invented competition.
    """
    scope = (team_scopes or {}).get(team)
    if isinstance(scope, str) and scope.strip():
        return scope.strip()
    if isinstance(scope, (list, tuple)) and scope:
        first = scope[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
    return None


XG_NAME_MAP_VERSION = "xg-name-map-1"

_XG_NAME_SPELLINGS = {
    "matches": ("matches_sample", "matches", "n"),
    "xg_for": ("xg_for_per_match", "xgf_per_match", "xg_for", "xgf"),
    "xg_against": ("xg_against_per_match", "xga_per_match",
                   "xg_against", "xga"),
    "xg_for_total": ("xg_for_total", "xgf_total", "total_xg_for",
                     "xg_for_season_total"),
    "xg_against_total": ("xg_against_total", "xga_total",
                         "total_xg_against",
                         "xg_against_season_total"),
}
_XG_MEASURED_KINDS = {"expected_goals", "expected_goal", "xg",
                      "measured_xg", "measured_expected_goals"}
_XG_GOALS_KINDS = {"goals_estimate", "goal_estimate", "goals",
                   "goals_scored", "goals_conceded"}
_XG_UNAVAILABLE_KINDS = {"unavailable", "not_available", "no_data"}


def _xg_kind_token(value):
    """Fold one basis spelling to its canonical kind, or a marker.

    Returns measured_xg, goals_estimate, unavailable, the folded
    unknown token, or None when no basis is stated. Only a
    recognised expected-goals spelling becomes measured_xg.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    token = re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")
    if token in _XG_MEASURED_KINDS:
        return "measured_xg"
    if token in _XG_GOALS_KINDS:
        return "goals_estimate"
    if token in _XG_UNAVAILABLE_KINDS:
        return "unavailable"
    return token


def _xg_spellings_equal(first, second):
    """True only when two duplicate spellings state the same value.

    A boolean is never a number, so True beside 1.0 conflicts.
    NaN and infinity never collapse, even beside themselves. An
    unparseable value beside a parseable number conflicts; a lone
    unparseable value passes through for the validator to refuse.
    """
    if isinstance(first, bool) or isinstance(second, bool):
        return isinstance(first, bool) and isinstance(second, bool) \
            and first == second
    numbers = [isinstance(v, (int, float)) for v in (first, second)]
    if any(numbers):
        if not all(numbers):
            return False
        return all(v == v and v not in (float("inf"), float("-inf"))
                   for v in (first, second)) \
            and float(first) == float(second)
    return type(first) is type(second) and first == second


def _judge_xg_spellings(canonical, spellings, rec):
    """Judge every stated spelling of one canonical field.

    Returns (value, reasons, conflict). Equal duplicate
    spellings collapse to the stated value; different duplicates
    conflict, never first-wins. Every canonical field here is
    numeric: sample, both per-match rates, and both totals. A
    stated value that is not a finite number, boolean, string,
    list, object, NaN or infinity under any spelling,
    quarantines by its not-numeric name and the value is None,
    so the raw value cannot travel and is never coerced or
    echoed. A lone null is lawful absence where the template
    asks number or null; a null beside a stated spelling
    disagrees with that spelling and conflicts. This is the
    one judgement point: the boundary map below and the answer
    parser both call it, so a rate, sample, or total is judged
    identically however it arrives.
    """
    present = [rec[name] for name in spellings
               if rec.get(name) is not None]
    reasons = []
    bad = False
    if present and any(name in rec and rec[name] is None
                       for name in spellings):
        reasons.append("xg_name_conflict")
        bad = True
    if any(isinstance(value, bool) or
           not isinstance(value, (int, float)) or
           value != value or
           value in (float("inf"), float("-inf"))
           for value in present):
        reasons.append("%s_not_numeric" % canonical)
        bad = True
    conflict = bool(present) and not all(
        _xg_spellings_equal(present[0], value)
        for value in present[1:])
    if not present or bad or conflict:
        return None, reasons, conflict
    return present[0], reasons, conflict


def judge_xg_numeric(rec, canonicals):
    """Judge stated numeric fields in one answer record.

    Returns (values, reasons, stated) for the named canonical
    fields under every spelling, through the same
    _judge_xg_spellings the boundary map uses. The parser
    hands stated values through exactly as written, so a
    string or boolean rate, sample, or total refuses by name
    here instead of arriving as a number, and duplicate
    spellings are visible and conflict-judged, never
    pre-collapsed and never first-wins. A conflict reason
    carries its canonical field after a colon so the parser
    can phrase it per field; stated names the fields with any
    non-null spelling, which is how the parser tells a stated
    invalid rate from a lone null it may derive over.
    """
    rec = rec if isinstance(rec, dict) else {}
    values = {}
    reasons = []
    stated = set()
    for canonical in canonicals:
        spellings = _XG_NAME_SPELLINGS[canonical]
        value, judged, conflict = _judge_xg_spellings(
            canonical, spellings, rec)
        for reason in judged:
            reasons.append(
                "xg_name_conflict:%s" % canonical
                if reason == "xg_name_conflict" else reason)
        if conflict:
            tag = "xg_name_conflict:%s" % canonical
            if tag not in reasons:
                reasons.append(tag)
        if any(rec.get(name) is not None for name in spellings):
            stated.add(canonical)
        values[canonical] = value
    return values, reasons, stated


def judge_xg_totals(rec):
    """Judge stated totals in one answer record, uncoerced.

    Returns (xg_for_total, xg_against_total, reasons) under
    every spelling, through judge_xg_numeric. Conflict
    reasons lose their field tag here, keeping the codes the
    totals route has always printed.
    """
    values, tagged, _stated = judge_xg_numeric(
        rec, ("xg_for_total", "xg_against_total"))
    reasons = []
    for reason in tagged:
        plain = ("xg_name_conflict"
                 if reason.startswith("xg_name_conflict:")
                 else reason)
        if plain not in reasons:
            reasons.append(plain)
    return (values["xg_for_total"], values["xg_against_total"],
            reasons)


def canonical_xg_names(rec):
    """xg-name-map-1: one canonical name map for every caller.

    Pure. Returns (mapped, reasons, unavailable). Template, parser,
    cache, fallback and manifest rows all enter validated_xg_record,
    so mapping here binds the whole caller chain. Equal duplicate
    spellings collapse; different duplicates quarantine by name as
    xg_name_conflict, never first-wins. Totals spellings are
    conflict-judged the same way, and the collapsed total still
    reaches the validator, which judges it against the per-match
    rate and sample. Rate and sample spellings are judged to the
    same standard: equal duplicates collapse, different
    duplicates conflict, and a null beside a stated spelling
    conflicts. A stated sample, rate, or total that is not a
    finite number, boolean, string, list, object, NaN or
    infinity under any spelling, quarantines by name as
    matches_not_numeric, xg_for_not_numeric,
    xg_against_not_numeric, xg_for_total_not_numeric, or
    xg_against_total_not_numeric, never coerced, never echoed,
    and never carried raw into an accepted payload. A lone null
    rate or total stays lawful absence, because the query
    template asks number or null and season total or null.
    Missing basis
    quarantines metric_kind_missing and unknown basis
    metric_kind_mismatch;
    legacy rows without metric proof flip on replay, named.
    Unavailable with null figures short-circuits and never
    becomes zero; beside a stated figure it quarantines, with
    the legacy xg_basis spelling keeping its named reason.
    """
    rec = rec if isinstance(rec, dict) else {}
    mapped = {}
    reasons = []
    for canonical, spellings in _XG_NAME_SPELLINGS.items():
        value, judged, conflict = _judge_xg_spellings(
            canonical, spellings, rec)
        reasons.extend(judged)
        if conflict and "xg_name_conflict" not in reasons:
            reasons.append("xg_name_conflict")
        mapped[canonical] = value
    kinds = []
    kind_sources = []
    for name in ("xg_basis", "metric_kind", "basis"):
        token = _xg_kind_token(rec.get(name))
        # Free-text basis, such as a goals-scored sentence, is not
        # a kind spelling; the validator still reads it as basis.
        if token is not None and (name != "basis" or token in (
                "measured_xg", "goals_estimate", "unavailable")):
            kinds.append(token)
            kind_sources.append(name)
    unavailable = False
    if not kinds:
        mapped["metric_kind"] = None
        reasons.append("metric_kind_missing")
    elif len(set(kinds)) > 1:
        mapped["metric_kind"] = None
        reasons.append("xg_name_conflict")
    elif kinds[0] == "unavailable" and not reasons and all(
            mapped[field] is None for field in (
                "xg_for", "xg_against", "xg_for_total",
                "xg_against_total")):
        mapped["metric_kind"] = None
        unavailable = True
    elif kinds[0] == "unavailable":
        # Lane 6058: plain unavailable beside a stated figure
        # or a judged spelling conflict quarantines, exactly
        # as goals estimate does. The figure is never
        # discarded into a closure.
        mapped["metric_kind"] = None
        reasons.append("metric_kind_mismatch")
        if kind_sources == ["xg_basis"]:
            # Lane 688 legacy template spelling keeps its named
            # unavailable reason beside quarantine; canonical
            # metric_kind unavailable never stamps closure.
            reasons.append("basis_unavailable_named")
    elif kinds[0] == "goals_estimate" and not reasons and all(
            mapped[field] is None for field in (
                "xg_for", "xg_against", "xg_for_total",
                "xg_against_total")):
        # Lane 6022: null rates and totals under goals_estimate
        # state measured expected goals are unavailable. Keep
        # the stated kind for audit. A stated figure still goes
        # to the validator and quarantines under its own name.
        mapped["metric_kind"] = "goals_estimate"
        unavailable = True
    elif kinds[0] in ("measured_xg", "goals_estimate"):
        mapped["metric_kind"] = kinds[0]
    else:
        mapped["metric_kind"] = kinds[0]
        reasons.append("metric_kind_mismatch")
    return mapped, reasons, unavailable


def _stated_text_shape(value):
    """Closed shape and length class for stated free text.

    Flag, note, and conflict text is producer supplied and may
    carry anything, so reasons and cache entries name only the
    shape and a length class, never the text itself.
    """
    if isinstance(value, str):
        size = len(value)
        band = ("0" if size == 0 else "1_50" if size <= 50
                else "51_500" if size <= 500 else "501_plus")
        return "str_len_%s" % band
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (list, tuple)):
        return "list_len_%d" % min(len(value), 999)
    if isinstance(value, dict):
        return "record_keys_%d" % min(len(value), 999)
    if isinstance(value, (int, float)):
        return "number"
    return "other"


# Exact reason codes the boundary and validator emit. A cached
# reason travels verbatim only when it is one of these codes or
# one of the closed shape families below. A prefix is not an
# allowlist: an invented code under a known prefix is producer
# text and is shape-named, never echoed on replay. A code this
# set misses still quarantines; only its wording is shape-named.
_SAFE_REASON_CODES = frozenset({
    "record_missing", "record_not_object", "team_missing",
    "wrong_team", "source_urls_not_list", "source_url_not_string",
    "source_url_missing", "missing_source_url",
    "source_url_not_https", "source_url_has_credentials",
    "source_url_host_not_public_name",
    "source_domain_not_allowlisted",
    "generic_source_url_no_team_page",
    "source_url_instruction_or_oversized",
    "no_allowlisted_source_url", "source_identity_mismatch",
    "basis_unavailable_named", "basis_not_measured",
    "metric_kind_missing", "metric_kind_mismatch",
    "xg_name_conflict", "matches_not_numeric",
    "xg_for_not_numeric", "xg_against_not_numeric",
    "xg_for_total_not_numeric", "xg_against_total_not_numeric",
    "matches_out_of_bounds", "xg_for_out_of_bounds",
    "xg_against_out_of_bounds", "xg_for_total_out_of_bounds",
    "xg_against_total_out_of_bounds", "xg_total_out_of_bounds",
    "xg_for_total_inconsistent", "xg_against_total_inconsistent",
    "xg_for_missing", "xg_against_missing",
    "expected_competition_missing", "expected_season_missing",
    "competition_missing", "competition_mismatch",
    "season_missing", "season_mismatch",
    "sample_size_missing", "sample_size_below_3",
    "sample_size_implausible", "goals_estimate_not_measured_xg",
    "explicit_unavailable:goals_estimate_no_measured_xg",
    "as_of_missing", "as_of_after_kickoff", "as_of_stale",
    "contradicts_reference_xg_for",
    "contradicts_reference_xg_against",
    "fetched_at_invalid", "fetched_at_after_generation",
    "fetched_at_after_kickoff", "fetched_at_before_as_of",
    "generation_stamp_invalid", "instruction_text_in_record_field",
    "oversized_nesting_in_record", "quarantined_in_cache",
    "not_needed_existing", "conflicting_duplicate_payload_quarantined",
    "conflicting_existing_cache_quarantined",
    "conflicting_cache_quarantine_sticky",
    "validator_quarantine_no_candidate",
    "identity_flag:binding_mismatch",
})
_SAFE_REASON_SHAPE = (
    r"(?:str_len_(?:0|1_50|51_500|501_plus)|bool|"
    r"list_len_\d{1,3}|record_keys_\d{1,3}|number|other)")
_SAFE_REASON_PATTERNS = tuple(re.compile(pattern) for pattern in (
    r"(?:identity_flag|source_flag|matches_flag|conflict|"
    r"xg_conflict):present_" + _SAFE_REASON_SHAPE,
    r"duplicate_conflict_quarantined:present_" + _SAFE_REASON_SHAPE,
    r"quarantine_reason_present_" + _SAFE_REASON_SHAPE,
    r"xg_name_conflict:(?:matches|xg_for|xg_against|"
    r"xg_for_total|xg_against_total)",
))


def _safe_quarantine_reason(reason):
    """Keep exact known reason codes, shape-name anything else.

    Cached quarantine reasons are producer-adjacent text. Only
    an exact code this boundary or the validator emits, or a
    closed shape family, travels; every other string, phrase
    or invented code under a known prefix alike, is named by
    shape and length class so it cannot echo on replay.
    """
    text = str(reason or "")
    if text in _SAFE_REASON_CODES or any(
            pattern.fullmatch(text)
            for pattern in _SAFE_REASON_PATTERNS):
        return text
    return "quarantine_reason_present_%s" % _stated_text_shape(text)


def _safe_finite_float(value, bound=1000000.0):
    """Finite float inside a bound, or None without overflow.

    JSON integers are unbounded. Converting one directly can
    raise OverflowError before any named refusal, so magnitude
    is judged on the integer itself first.
    """
    if isinstance(value, bool) or \
            not isinstance(value, (int, float)):
        return None
    if isinstance(value, int) and abs(value) > bound:
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    if number != number or number in (float("inf"),
                                       float("-inf")) or \
            abs(number) > bound:
        return None
    return number


def _parse_fetched_stamp(value):
    """Parse a full fetched stamp, or return None.

    Returns (day, instant, normalized). A date alone stays a
    date. A time must carry Z or an explicit offset and is
    normalized to a UTC instant. Any suffix text, invalid
    time, or naive time refuses, so no fetched text travels
    raw into a record or cache.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            day = datetime.strptime(text, "%Y-%m-%d").date()
        except ValueError:
            return None
        if day.strftime("%Y-%m-%d") != text:
            return None
        return day, None, text
    match = re.fullmatch(
        r"(\d{4}-\d{2}-\d{2})[T ](\d{2}):(\d{2})"
        r"(?::(\d{2})(?:\.(\d{1,6}))?)?"
        r"(Z|[+-]\d{2}:?\d{2})", text)
    if not match:
        return None
    zone = match.group(6)
    if zone == "Z":
        offset_minutes = 0
        zone = "+00:00"
    else:
        digits = zone[1:].replace(":", "")
        offset_minutes = (1 if zone[0] == "+" else -1) * (
            int(digits[:2]) * 60 + int(digits[2:]))
        # Real retrieval zones only, minus 12:00 to plus 14:00.
        # A fictional offset keeps instant arithmetic correct
        # but is not a stamp any retrieval produced.
        if int(digits[2:]) > 59 or \
                not -720 <= offset_minutes <= 840:
            return None
        if ":" not in zone:
            zone = zone[:3] + ":" + zone[3:]
    fraction = (match.group(5) or "0").ljust(6, "0")
    stamp = "%sT%s:%s:%s.%s%s" % (
        match.group(1), match.group(2), match.group(3),
        match.group(4) or "00", fraction, zone)
    try:
        instant = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    instant = instant.astimezone(timezone.utc)
    # Fractional seconds are part of the stated instant and
    # survive normalization, so audit stamps differing only
    # below one second still conflict by exact instant.
    normalized = instant.strftime("%Y-%m-%dT%H:%M:%S")
    if instant.microsecond:
        normalized += ".%06d" % instant.microsecond
    return instant.date(), instant, normalized + "Z"


def _parse_generation_stamp(value):
    """Parse an answered or generation stamp as an exact bound.

    Returns (day, instant, normalized) like the fetched parser,
    or None. The freshness gate allows a date alone, a naive
    Nigerian time, WAT, UTC, GMT, Z, a numeric offset, and a
    same-day time range such as 13:38-13:40. Each form reads
    as the instant it names: naive and range stamps are
    Nigerian time, a range bound is its end, and no form falls
    back to a date prefix that would let a later same-day
    fetch pass. A space-separated range is the cloud batch
    form; a T-separated minus form with an end after its start
    inside six hours is a range, otherwise a numeric offset.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    range_match = re.fullmatch(
        r"(\d{4}-\d{2}-\d{2})([ T])(\d{2}):(\d{2})"
        r"-(\d{2}):(\d{2})"
        r"(?:\s*(WAT|UTC|GMT|Z|[+-]\d{2}:?\d{2}))?", text)
    if range_match:
        start = int(range_match.group(3)) * 60 + \
            int(range_match.group(4))
        end = int(range_match.group(5)) * 60 + \
            int(range_match.group(6))
        if range_match.group(2) == " " or \
                0 < end - start <= 360:
            zone = range_match.group(7) or "WAT"
            end_day = range_match.group(1)
            if end <= start:
                # A range crossing midnight ends the next day.
                try:
                    end_day = (datetime.strptime(
                        end_day, "%Y-%m-%d").date() +
                        timedelta(days=1)).isoformat()
                except ValueError:
                    return None
            return _parse_fetched_stamp(
                "%sT%s:%s:00%s" % (
                    end_day, range_match.group(5),
                    range_match.group(6),
                    {"WAT": "+01:00", "UTC": "Z", "GMT": "Z",
                     "Z": "Z"}.get(zone, zone)))
    fetched = _parse_fetched_stamp(text)
    if fetched is not None:
        return fetched
    match = re.fullmatch(
        r"(\d{4}-\d{2}-\d{2})[T ](\d{2}):(\d{2})"
        r"(?::(\d{2})(?:\.(\d{1,6}))?)?"
        r"(?:\s*(WAT|UTC|GMT))?", text)
    if not match:
        return None
    zone = {"WAT": "+01:00", "UTC": "Z", "GMT": "Z"}.get(
        match.group(6) or "WAT")
    fraction = ("." + match.group(5)) if match.group(5) else ""
    return _parse_fetched_stamp(
        "%sT%s:%s:%s%s%s" % (
            match.group(1), match.group(2), match.group(3),
            match.group(4) or "00", fraction, zone))


def validated_xg_record(record, expected_team, kickoff=None,
                        competition=None, season=None,
                        existing=None, reference=None,
                        aliases=(), expected_competition=None,
                        expected_season=None, generation=None):
    """Lane H validation at the plumbing boundary.

    Returns (payload, reasons). Payload is the clean downstream
    record: values, sample, competition, season, as-of. No source
    tag, no confidence, no penalty. A record without sample, an
    allowlisted non-generic source page, competition or as-of
    quarantines for requery and never reaches analysis. Identity,
    source and sample flags in evidence quarantine by name.
    """
    import aimode_validation as val
    envelope = record if isinstance(record, dict) else {}
    rec = envelope.get("record") if isinstance(
        envelope.get("record"), dict) else envelope
    if not isinstance(rec, dict) or not rec:
        return None, ["record_missing"]
    reasons = []
    for flag in ("identity_flag", "source_flag", "matches_flag",
                 "conflict", "xg_conflict"):
        stated_flag = rec.get(flag) or envelope.get(flag)
        if stated_flag:
            # Flag text is producer supplied. The reason names
            # the flag and a closed shape and length class,
            # never the stated text, in records or cache.
            reasons.append("%s:present_%s" % (
                flag, _stated_text_shape(stated_flag)))
    # A generic flag or note is a source flag on every route,
    # envelope inner record included, judged here at the one
    # boundary so no route can carry it unjudged. The reason
    # names the shape only, never the stated text.
    _holders = [rec] if envelope is rec else [rec, envelope]
    _generic_flag = next(
        (holder.get(name) for holder in _holders
         for name in ("flag", "note") if holder.get(name)), None)
    if _generic_flag and not any(
            holder.get("source_flag") for holder in _holders):
        reasons.append("source_flag:present_%s" %
                       _stated_text_shape(_generic_flag))
    # Acquisition is judged on every route, not only beside an
    # envelope record: the one lawful value is the exact
    # ai_mode the producer writes. Any other stated value
    # quarantines by identity, shape-named, never echoed.
    for holder in _holders:
        if "acquisition" in holder and \
                holder.get("acquisition") != "ai_mode":
            reasons.append("identity_flag:present_%s" %
                           _stated_text_shape(
                               holder.get("acquisition")))
            break
    if rec.get("status") == "quarantined" or \
            envelope.get("status") == "quarantined":
        reasons.extend(_safe_quarantine_reason(reason) for reason in
                       (rec.get("quarantine_reasons") or
                        envelope.get("quarantine_reasons") or
                        ["quarantined_in_cache"]))
    urls = []
    for _key in ("source_urls", "sources"):
        _value = rec.get(_key)
        if _value is None:
            continue
        if not isinstance(_value, list):
            reasons.append("source_urls_not_list")
            continue
        urls.extend(_value)
    if rec.get("source"):
        urls.append(rec["source"])
    if not rec.get("team"):
        reasons.append("team_missing")
    def _fence_extra(value, depth=0):
        if depth > 6:
            reasons.append("oversized_nesting_in_record")
        elif isinstance(value, str):
            if len(value) > 500 or "<" in value or ">" in value or val.injection_flags(value):
                reasons.append("instruction_text_in_record_field")
        elif isinstance(value, dict):
            for _item in value.values():
                _fence_extra(_item, depth + 1)
        elif isinstance(value, (list, tuple)):
            for _item in value:
                _fence_extra(_item, depth + 1)
    for _key, _value in rec.items():
        # Query and fetch stamps are audit fields, not data fields.
        # The exact query text is long by design and must not trip
        # the instruction-text fence meant for answer fields.
        if _key not in ("source_urls", "sources", "source", "binding",
                        "query", "fetched_at", "_evidence", "_raw"):
            _fence_extra(_value)
    if not isinstance(urls, list):
        reasons.append("source_urls_not_list")
        urls = []
    elif any(not isinstance(u, str) for u in urls):
        reasons.append("source_url_not_string")
        urls = [u for u in urls if isinstance(u, str)]
    # xg-name-map-1 binds every caller shape to canonical names
    # before validation. Unavailable short-circuits here: honest
    # missing data, never a zero rate and never consumed.
    mapped, map_reasons, unavailable = canonical_xg_names(rec)
    reasons.extend(map_reasons)
    if unavailable:
        # Lane 6058: team identity is judged before any
        # unavailable close. A wrong team answer never closes
        # the expected team unit, and an unavailable reason
        # never stands beside a quarantine reason.
        if rec.get("team") and not val.same_team(
                expected_team, rec.get("team"), aliases):
            reasons.append("wrong_team")
        if reasons:
            return None, sorted(set(str(r) for r in reasons))
        if mapped.get("metric_kind") == "goals_estimate":
            return None, [
                "explicit_unavailable:goals_estimate_no_measured_xg"]
        return None, ["basis_unavailable_named"]
    candidate = {
        "team": rec.get("team"),
        "competition": rec.get("competition") or rec.get("div"),
        "season": rec.get("season") or _season_from_text(
            rec.get("competition") or rec.get("div")),
        "matches": mapped["matches"],
        "xg_for": mapped["xg_for"],
        "xg_against": mapped["xg_against"],
        "xg_for_total": mapped["xg_for_total"],
        "xg_against_total": mapped["xg_against_total"],
        "source_urls": urls,
        # Data as-of stays separate from fetched-at. Answered or
        # fetched date never substitutes for the data date.
        "as_of": rec.get("as_of") or rec.get("data_as_of") or
        envelope.get("as_of") or envelope.get("data_as_of") or
        str(rec.get("fetched_at") or envelope.get("fetched_at")
            or "")[:10] or None,
        "source_team_match": bool(
            rec.get("source_team_match") or
            envelope.get("source_team_match")),
        "metric_kind": mapped["metric_kind"],
        "basis": rec.get("basis"),
    }
    # Totals with a sample derive the per-match rate at this
    # boundary, the same rule the answer parser applies, only
    # when the rate was left unstated or lone null. A stated
    # invalid or conflicting rate never derives over: its
    # not-numeric or conflict reason is already named above
    # and the rate stays missing for the validator.
    _sample = _safe_finite_float(mapped["matches"], 100000.0)
    if mapped["matches"] is not None and _sample is None and \
            "matches_not_numeric" not in map_reasons:
        reasons.append("matches_out_of_bounds")
    if _sample is not None and _sample > 0:
        for _rate, _total in (("xg_for", "xg_for_total"),
                              ("xg_against", "xg_against_total")):
            _total_value = _safe_finite_float(
                mapped[_total], 1000000.0)
            if mapped[_total] is not None and \
                    _total_value is None and \
                    "%s_not_numeric" % _total not in map_reasons:
                reasons.append("%s_out_of_bounds" % _total)
            if candidate[_rate] is None and \
                    _total_value is not None and \
                    "%s_not_numeric" % _rate not in map_reasons and \
                    "%s_not_numeric" % _total not in map_reasons and \
                    "xg_name_conflict" not in map_reasons:
                candidate[_rate] = _total_value / _sample
    for _rate in ("xg_for", "xg_against"):
        if candidate[_rate] is not None and \
                _safe_finite_float(candidate[_rate]) is None and \
                "%s_not_numeric" % _rate not in map_reasons:
            reasons.append("%s_out_of_bounds" % _rate)
            candidate[_rate] = None
    expected_competition = expected_competition or competition
    expected_season = expected_season or season
    if not expected_competition:
        reasons.append("expected_competition_missing")
    if not expected_season:
        reasons.append("expected_season_missing")
    # Stated fetched_at is a full stamp, bounded in time.
    # Retrieval after generation or kickoff, or before the
    # data as-of, is not evidence for this board. Instants
    # compare as instants, so an offset cannot hide a fetch
    # after kickoff behind a same-day date prefix. Season
    # inference below reads the same bounded stamp.
    _fetched_raw = rec.get("fetched_at") or \
        envelope.get("fetched_at")
    _fetched = _parse_fetched_stamp(_fetched_raw) \
        if _fetched_raw else None
    _fetched_date = _fetched[0] if _fetched else None
    _fetched_instant = _fetched[1] if _fetched else None
    _fetched_normalized = _fetched[2] if _fetched else None
    if _fetched_raw and _fetched is None:
        reasons.append("fetched_at_invalid")
    _explicit_as_of = (rec.get("as_of") or rec.get("data_as_of")
                       or envelope.get("as_of")
                       or envelope.get("data_as_of"))
    if not _explicit_as_of:
        candidate["as_of"] = (_fetched_date.isoformat()
                              if _fetched_date else None)
    _kickoff = _parse_fetched_stamp(str(kickoff)) if kickoff else None
    _kickoff_date = _kickoff[0] if _kickoff else None
    _kickoff_instant = _kickoff[1] if _kickoff else None
    _generation = _parse_generation_stamp(str(generation)) \
        if generation else None
    if generation and _generation is None:
        reasons.append("generation_stamp_invalid")
    if _generation is None and not generation:
        _now = datetime.now(timezone.utc)
        _generation = (_now.date(), _now,
                       _now.strftime("%Y-%m-%dT%H:%M:%SZ"))

    def _after_bound(bound):
        # Precision-aware: two instants compare as instants, so
        # an offset date prefix cannot refuse a fetch that
        # precedes the bound. A date-only side compares by day,
        # so a same-day fetch beside a date bound still passes
        # and a later-day fetch still refuses.
        if _fetched_date is None or bound is None:
            return False
        if _fetched_instant is not None and bound[1] is not None:
            return _fetched_instant > bound[1]
        return _fetched_date > bound[0]

    if _after_bound(_generation):
        reasons.append("fetched_at_after_generation")
    if _after_bound(_kickoff):
        reasons.append("fetched_at_after_kickoff")
    _as_of = _parse_fetched_stamp(str(candidate.get("as_of"))) \
        if candidate.get("as_of") else None
    if _fetched_date is not None and _as_of is not None and \
            _fetched_date < _as_of[0]:
        reasons.append("fetched_at_before_as_of")
    # Named season window, never calendar years alone. A split
    # season such as 2026/27 runs 1 August 2026 to 31 July
    # 2027, the same August start the expected-scope derivation
    # uses, so January 2026 and November 2027 infer nothing
    # for 2026/27. A single-year season runs its calendar year.
    _season_window = None
    _split_season = _season_from_text(expected_season)
    if _split_season:
        _start_year = int(_split_season[:4])
        _season_window = (
            datetime(_start_year, 8, 1).date(),
            datetime(_start_year + 1, 7, 31).date())
    elif expected_season and re.fullmatch(
            r"(?:19|20)\d{2}", str(expected_season).strip()):
        _only_year = int(str(expected_season).strip())
        _season_window = (datetime(_only_year, 1, 1).date(),
                          datetime(_only_year, 12, 31).date())
    if not candidate.get("season") and expected_season and \
            _fetched_date is not None and \
            (_kickoff_date is None or
             _fetched_date <= _kickoff_date) and \
            _season_window is not None and \
            _season_window[0] <= _fetched_date <= _season_window[1] and \
            "fetched_at_after_generation" not in reasons and \
            "fetched_at_before_as_of" not in reasons:
        # Evidence retrieved on a named day inside the expected
        # season window from a club or league page shows the
        # current season. Season unstated in that answer means
        # the expected current season, never a prior or next
        # season: a stated prior season still mismatches below,
        # a fetched day outside the window infers nothing, and
        # a dateless record still quarantines season_missing.
        candidate["season"] = expected_season
    if not candidate.get("season"):
        reasons.append("season_missing")
    verdict = val.validate_xg_record(
        candidate, expected_team=expected_team, kickoff=kickoff,
        competition=expected_competition or competition,
        season=expected_season or season, existing=existing,
        reference=reference, aliases=aliases)
    _verdict_reasons = verdict.get("reasons") or []
    if reasons:
        # Lane 6058: a stated string or alias figure judged
        # above quarantines. The validator closure on the
        # nulled candidate must not ride beside it.
        _verdict_reasons = [
            r for r in _verdict_reasons
            if not str(r).startswith("explicit_unavailable")]
    reasons.extend(_verdict_reasons)
    if verdict.get("status") == "not_needed_existing" and not reasons:
        return None, ["not_needed_existing"]
    if reasons or verdict.get("status") != "accepted":
        return None, sorted(set(str(r) for r in reasons)) or \
            [str(verdict.get("status"))]
    payload = verdict["payload"]
    accepted = {"team": expected_team, "xgf": payload["xg_for"],
                "xga": payload["xg_against"], "n": payload["matches"],
                "competition": payload["competition"],
                "season": payload["season"],
                "as_of": payload["as_of"],
                # Audit-side only: cache keeps the source page and
                # the metric proof so apply can revalidate under
                # xg-name-map-1; the event shape never carries it.
                "metric_kind": "measured_xg",
                "source_urls": [c["url"] for c in
                                verdict["audit"]["source_checks"]
                                if c["ok"]],
                "fetched_at": _fetched_normalized}
    for total in ("xg_for_total", "xg_against_total"):
        if mapped[total] is not None:
            accepted[total] = mapped[total]
    return accepted, []


def merge_xg_tables(structured_table, ai_table) -> dict:
    """Structured first, backfill last, structured always wins.

    Backfill rows are normalised downstream: usable expected-goals
    values only, no google_ai tag, confidence label or penalty.
    """
    merged = dict(structured_table or {})
    funnel = oracle_tool("xg_funnel")
    for key, rec in (ai_table or {}).items():
        if not isinstance(rec, dict):
            continue
        if rec.get("status") == "quarantined" or rec.get("identity_flag"):
            continue
        inner = rec.get("record") if isinstance(
            rec.get("record"), dict) else rec
        if inner.get("status") == "quarantined" or \
                inner.get("identity_flag"):
            continue
        if funnel.find_record(merged, key) is not None:
            continue
        _xgf, _xga = inner.get("xgf"), inner.get("xga")
        if not all(isinstance(v, (int, float)) and
                   not isinstance(v, bool) and 0.05 <= v <= 3.75
                   for v in (_xgf, _xga)):
            continue
        merged[key] = normalise_downstream(dict(inner))
    return merged


def _team_xg_scopes(events, date):
    scopes = {}
    for event in events or []:
        if not isinstance(event, dict):
            continue
        for side in ("home", "away"):
            team = event.get(side) or event.get(side + "_team")
            if team and team not in scopes:
                scopes[team] = _expected_xg_scope(event, side, date)
    return scopes

def _xg_classification_init(stats):
    """Empty answered-unit classification on one producer run.

    Every answered expected-goals team ends accepted, lawfully
    quarantined with validator reasons, unparsed with parser
    reasons, or explicitly unavailable with its reason. The
    25 December 2026 summary named forty quarantined teams and
    left eight answered teams unclassified, so the census could
    only report a defect. These fields are stamped at ingest,
    beside the answer that produced them.
    """
    stats.setdefault("quarantined", [])
    stats.setdefault("quarantine_reasons", {})
    stats.setdefault("lawful_quarantined_reasons", {})
    stats.setdefault("lawful_quarantined_count", 0)
    stats.setdefault("unparsed", [])
    stats.setdefault("unparsed_reasons", {})
    stats.setdefault("unparsed_count", 0)
    stats.setdefault("explicit_unavailable", [])
    stats.setdefault("explicit_unavailable_reasons", {})
    stats.setdefault("explicit_unavailable_count", 0)
    return stats


def _xg_reason_list(reasons, fallback):
    if isinstance(reasons, str):
        reasons = [reasons]
    out = []
    for reason in reasons or []:
        text = str(reason or "").strip()
        if text and text not in out:
            out.append(text)
    return out or ([fallback] if fallback else [])


def _xg_stamp_classification(stats, kind, team, reasons):
    _xg_classification_init(stats)
    if kind == "quarantine":
        names_key = "quarantined"
        reasons_key = "quarantine_reasons"
    elif kind == "unparsed":
        names_key = "unparsed"
        reasons_key = "unparsed_reasons"
    else:
        names_key = "explicit_unavailable"
        reasons_key = "explicit_unavailable_reasons"
    if team not in stats[names_key]:
        stats[names_key].append(team)
    # True reasons only. No fallback reason is invented for a
    # listed team, and the stamped count binds only units
    # that carry recorded reasons, so a reasonless unit stays
    # a census defect instead of lawful evidence.
    stats[reasons_key][team] = _xg_reason_list(reasons, "")
    reasoned = sum(
        1 for values in stats[reasons_key].values() if values)
    if kind == "quarantine":
        stats["lawful_quarantined_reasons"] = dict(
            stats["quarantine_reasons"])
        stats["lawful_quarantined_count"] = reasoned
    elif kind == "unparsed":
        stats["unparsed_count"] = reasoned
    else:
        stats["explicit_unavailable_count"] = reasoned


def _xg_explicit_unavailable_reasons(answer, parsed_record,
                                     reasons):
    """Named explicit unavailable evidence, or an empty list.

    A vague answer with no figure is unparsed, not unavailable.
    Only an unavailable basis, an unavailable validator reason
    or plain unavailable wording earns this class.
    """
    # Lane 6058: quarantine reasons stand. Raw unavailable
    # wording never stamps closure over a quarantined answer.
    _reasons = _xg_reason_list(reasons, "")
    if any("unavailable" not in reason.lower()
           for reason in _reasons):
        return []
    out = []
    if isinstance(parsed_record, dict):
        basis = str(parsed_record.get("xg_basis")
                    or parsed_record.get("basis")
                    or parsed_record.get("status") or "").lower()
        if "unavailable" in basis:
            out.append("explicit_unavailable:xg_basis_unavailable")
    for reason in _reasons:
        if "unavailable" in reason.lower():
            out.append("explicit_unavailable:" + reason)
    text = str(answer or "").lower()
    for phrase in ("not publicly available",
                   "no publicly available",
                   "expected goals unavailable",
                   "expected-goals unavailable",
                   "xg unavailable", "data unavailable",
                   "figure unavailable", "not available for",
                   "no available expected goals"):
        if phrase in text:
            out.append("explicit_unavailable:" + phrase.replace(
                " ", "_"))
            break
    return list(dict.fromkeys(out))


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
               team_priorities=None, team_scopes=None,
               date=None, now=None) -> dict:
    """Expected goals for every team still missing structured data.

    Both teams from every daily fixture enter the queue when their
    structured record is absent. No query cap and no fixed budget
    cap apply by default. now, when given, stamps fetched_at so a
    replay or test fixture never reads as fetched after kickoff;
    production callers leave it unset and the wall clock stamps.
    max_queries and budget_s remain explicit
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
    # Stamp each record as it lands: the injected clock when the
    # caller supplies one, else the wall clock at landing time,
    # exactly as production stamped before the clock existed.
    def fetched_stamp():
        if now is not None:
            return now.strftime("%Y-%m-%dT%H:%M:%SZ")
        return utc_now_iso()
    def _needs_query(team):
        found = funnel.find_record(table, team)
        if found is None:
            return True
        rec = found[1] if isinstance(found[1], dict) else {}
        return rec.get("status") == "quarantined" and not any(
            "conflict" in str(r) for r in rec.get("quarantine_reasons") or [])
    todo = [t for t in residual if _needs_query(t)]
    stats = {"teams": len(teams), "gap": len(residual),
             "residual": len(residual),
             "cached": len(residual) - len(todo), "queried": 0,
             "answered": 0, "parsed": 0, "matched": 0,
             "consumed": 0, "deferred": 0,
             "blocked": False, "route_blocked": False,
             "blocked_routes": [], "deadline": False,
             "offline": ask is None and not ask_routes and not live,
             "route_rejections": [],
             "remaining_teams": []}
    _xg_classification_init(stats)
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
            _scope = ((team_scopes or {}).get(key) or
                      (team_scopes or {}).get(rec.get("team")) or (None, None))
            payload, why = validated_xg_record(
                rec, key, kickoff=date,
                expected_competition=_scope[0],
                expected_season=_scope[1])
            stats["answered"] += 1
            stats["parsed"] += 1
            if payload:
                table[key] = dict(payload, src=SOURCE_XG,
                                  fetched_at=payload.get("fetched_at") or fetched_stamp())
                stats["matched"] += 1
            else:
                table[key] = dict(rec, status="quarantined",
                                  quarantine_reasons=why)
                _xg_stamp_classification(
                    stats, "quarantine", key, why)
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
        # Lane 215: the imported Oracle prose template asks for no
        # team, competition, season, sample, source page or as-of,
        # so every answer it produced quarantined for exactly those
        # missing proof fields and zero sides consumed. The query
        # GOAT sends is plumbing: use the atomic exact JSON template
        # that demands every proof field the validator requires.
        # Oracle code itself is untouched; its prose extractor stays
        # a quarantined-candidate fallback only.
        import aimode_xg as _xg_query_lane
        _league = ((_scope_league(team_scopes, team))
                   or "their league")
        query = _xg_query_lane.QUERY_TEMPLATE.format(
            team=team, league=_league)
        found = None
        # A quarantined candidate from one route is retained,
        # never terminal. Acquisition must not cap at the
        # first rejected answer while another route can still
        # return a record that validates (lane 186 finding 1).
        # The retained candidate classifies the team only
        # after every route has been tried and none accepted.
        quarantine_candidate = None
        candidate_reasons = []
        answered = False
        parser_reasons = []
        validator_reasons = []
        unavailable_reasons = []
        for route_name, route_ask in routes:
            if route_name in blocked_routes or _owner_dead(route_ask):
                blocked_routes.add(route_name)
                continue
            if stats["queried"] and sleep_s:
                sleep(max(0.0, sleep_s))
            text = route_ask(query)
            stats["queried"] += 1
            if text is not None and schedule.is_blocked_answer(text):
                blocked_routes.add(route_name)
                stats["route_blocked"] = True
                continue
            if not text:
                continue
            answered = True
            answer = core.extract_answer(text, query)
            # Metadata JSON answers validate through Lane H. Prose
            # figures with no sample, source page or as-of are a
            # quarantined candidate for requery, never consumed.
            try:
                import aimode_xg as _xg_lane
                parsed_record, _reasons = _xg_lane.parse_answer(
                    answer or text, team)
            except Exception as exc:
                parsed_record = None
                _reasons = ["parser_exception:%s"
                            % type(exc).__name__]
            route_parser_reasons = _xg_reason_list(_reasons, "")
            parser_reasons.extend(route_parser_reasons)
            route_unavailable = _xg_explicit_unavailable_reasons(
                answer or text, parsed_record, _reasons)
            unavailable_reasons.extend(route_unavailable)
            route_validator_reasons = []
            if parsed_record:
                _scope = (team_scopes or {}).get(team) or (None, None)
                payload, _why = validated_xg_record(
                    parsed_record, team, kickoff=date,
                    expected_competition=_scope[0],
                    expected_season=_scope[1])
                if payload:
                    found = payload
                    break
                route_validator_reasons = _xg_reason_list(_why, "")
                validator_reasons.extend(route_validator_reasons)
                if any("unavailable" not in reason.lower()
                       for reason in route_validator_reasons):
                    # Lane 6058: validator quarantine retracts
                    # the phrase stamp taken before it spoke.
                    unavailable_reasons = [
                        reason for reason in unavailable_reasons
                        if reason not in route_unavailable]
                    route_unavailable = []
                route_unavailable = list(dict.fromkeys(
                    route_unavailable
                    + _xg_explicit_unavailable_reasons(
                        answer or text, parsed_record, _why)))
                unavailable_reasons.extend(route_unavailable)
            rejections_before = len(stats["route_rejections"])
            prose = xg_tool._extract_xg_from_text(answer or text)
            if prose:
                reasons = list(dict.fromkeys(
                    route_validator_reasons
                    + ["prose_xg_no_sample_source_as_of"]))
                if quarantine_candidate is None:
                    quarantine_candidate = dict(prose)
                candidate_reasons = list(dict.fromkeys(
                    candidate_reasons + reasons))
                stats["route_rejections"].append({
                    "team": team, "route": route_name,
                    "reasons": reasons})
                continue
            if parsed_record and not route_unavailable:
                # A record parsed and the validator rejected it.
                # That unit is parsed and quarantined with the
                # validator reasons, never unparsed and never
                # silently dropped from the answered count. A
                # later route may still validate, so the
                # candidate is retained and the loop continues.
                reasons = list(dict.fromkeys(
                    route_validator_reasons
                    or route_parser_reasons
                    or ["validator_reason_missing"]))
                if quarantine_candidate is None:
                    quarantine_candidate = {
                        "xgf": parsed_record.get(
                            "xg_for_per_match",
                            parsed_record.get("xgf")),
                        "xga": parsed_record.get(
                            "xg_against_per_match",
                            parsed_record.get("xga")),
                    }
                candidate_reasons = list(dict.fromkeys(
                    candidate_reasons + reasons))
                stats["route_rejections"].append({
                    "team": team, "route": route_name,
                    "reasons": reasons})
                continue
            if len(stats["route_rejections"]) == rejections_before:
                # This route answered and did not accept, but
                # produced no quarantined candidate. Its parser,
                # validator or unavailable reasons still belong
                # in the audit trail, and a later route still
                # gets its chance to validate.
                reasons = list(dict.fromkeys(
                    route_validator_reasons
                    + route_parser_reasons
                    + route_unavailable))
                if reasons:
                    candidate_reasons = list(dict.fromkeys(
                        candidate_reasons + reasons))
                    stats["route_rejections"].append({
                        "team": team, "route": route_name,
                        "reasons": reasons})
        if not found and quarantine_candidate is not None:
            # Every route was tried and none validated. The
            # retained candidate now classifies the team once,
            # with the merged reasons from every rejected
            # candidate on every route.
            found = dict(quarantine_candidate,
                         _quarantine=candidate_reasons)
        if answered:
            stats["answered"] += 1
        if not found:
            if answered:
                if unavailable_reasons:
                    _xg_stamp_classification(
                        stats, "unavailable", team,
                        list(dict.fromkeys(unavailable_reasons)))
                else:
                    reasons = list(dict.fromkeys(
                        parser_reasons))
                    _xg_stamp_classification(
                        stats, "unparsed", team, reasons)
            stats["remaining_teams"].append(team)
            continue
        key = normalise(team) or team.lower()
        if found.get("_quarantine"):
            table[key] = {
                "xgf": found.get("xgf"), "xga": found.get("xga"),
                "n": None,
                "div": "", "src": SOURCE_XG,
                "status": "quarantined",
                "quarantine_reasons": found["_quarantine"],
                "fetched_at": fetched_stamp()[:10],
            }
            stats["parsed"] += 1
            _xg_stamp_classification(
                stats, "quarantine", team, found["_quarantine"])
            stats["remaining_teams"].append(team)
            write_json_atomic(cache_path, table)
            continue
        accepted_record = dict(
            found, src=SOURCE_XG,
            fetched_at=found.get("fetched_at") or fetched_stamp())
        if candidate_reasons:
            # The accepted later route stands. The rejected
            # earlier candidates stay named on the record for
            # audit, and the team counts accepted only, never
            # accepted and quarantined for one answered unit.
            accepted_record["prior_route_rejection_reasons"] = \
                candidate_reasons
        table[key] = accepted_record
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
    sides = entry.get("sides")
    if not isinstance(sides, dict):
        return None
    details, goals_long, recent_goals, form = {}, {}, {}, {}
    for side in ("home", "away"):
        side_block = sides.get(side)
        if not isinstance(side_block, dict):
            return None
        rows = side_block.get("rows")
        if not isinstance(rows, list) or len(rows) < 5 or any(
                not isinstance(row, dict) for row in rows):
            return None
        try:
            stamped = [normalise_downstream(dict(row))
                       for row in rows]
            for row in stamped:
                float(row["gf"])
                float(row["ga"])
        except (TypeError, ValueError, KeyError):
            return None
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
    # Eligibility is the acquired list plus the simulated hard ban.
    # Women, youth and reserve fixtures stay eligible.
    fixtures, _excluded = eligible_fixtures(fixtures)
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
    guard_states = {}
    # Purge block notices cached as answers before this guard.
    for fixture in fixtures:
        entry_path = stats_tool.cache_file(
            cache_dir, date, fixture["eventId"])
        entry = load_json(entry_path, {})
        if not isinstance(entry, dict):
            continue
        changed = False
        sides_block = entry.get("sides")
        if isinstance(sides_block, dict):
            for side, row in list(sides_block.items()):
                if isinstance(row, dict) and (
                        schedule.is_usage_limit_answer(
                            row.get("answer"))
                        or schedule.is_blocked_answer(
                            row.get("answer"))):
                    del entry["sides"][side]
                    changed = True
        misses_block = entry.get("misses")
        if isinstance(misses_block, dict):
            for side, row in list(misses_block.items()):
                if isinstance(row, dict) and (
                        schedule.is_usage_limit_answer(
                            row.get("excerpt"))
                        or schedule.is_blocked_answer(
                            row.get("excerpt"))):
                    del entry["misses"][side]
                    changed = True
        if changed:
            entry["status"] = "insufficient"
            write_json_atomic(entry_path, entry)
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
            state = guard_states.setdefault(route_name, {})
            calls_before = state.get("calls", 0)
            try:
                result = stats_tool.collect(
                    [fixture], date, cache_dir,
                    _guarded_route_ask(route_ask, state),
                    max_queries=per_fixture_cap,
                    budget_s=_oracle_budget(deadline_epoch, budget_s),
                    sleep_s=sleep_s, query_cost_s=timeout_s)
            except _RouteBlocked:
                result = {"queried": 0, "blocked": True}
            queried = max(result.get("queried", 0),
                          state.get("calls", 0) - calls_before)
            aggregate["queried"] += queried
            if queries_left is not None:
                queries_left -= queried
            if state.get("blocked"):
                result["blocked"] = True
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


def merge_usable_stats_rows(existing_rows, usable_rows):
    """Merge truth-gated usable rows into existing rows by date.

    Gismo or existing structured rows win a shared date. Only
    confirmed usable rows consume: unverifiable context rows and
    unvalidated half-time or corners values inside score-confirmed
    rows never enter averages or recent details.
    """
    merged = {}
    for row in usable_rows or []:
        if not isinstance(row, dict):
            continue
        if row.get("truth") not in (None, "confirmed") or row.get("context_only"):
            continue
        date = str(row.get("date") or "")[:10]
        gf = row.get("goals_for", row.get("gf"))
        ga = row.get("goals_against", row.get("ga"))
        if not date or gf is None or ga is None:
            continue
        merged[date] = {"date": date, "gf": float(gf), "ga": float(ga),
                        "opponent": row.get("opponent"),
                        "venue": row.get("venue"),
                        "truth_gated": True, "source": "gapfill",
                        "sample_status": "confirmed"}
    for row in existing_rows or []:
        if not isinstance(row, dict):
            continue
        date = str(row.get("date") or "")[:10]
        if date:
            merged[date] = dict(row)
    return [merged[d] for d in sorted(merged, reverse=True)]


def _stats_block_from_merged(merged_by_side):
    details, goals_long, recent_goals, form = {}, {}, {}, {}
    for side, rows in merged_by_side.items():
        if not rows:
            continue
        details[side] = rows[:5]
        goals_long[side] = rows[5:10]
        n = len(rows)
        recent_goals[side] = {
            "scored_avg": round(sum(float(r["gf"]) for r in rows) / n, 3),
            "conceded_avg": round(sum(float(r["ga"]) for r in rows) / n, 3),
            "n": n, "sample_status": "truth_gated_confirmed"}
        letters = "".join("W" if r["gf"] > r["ga"] else
                          "D" if r["gf"] == r["ga"] else "L"
                          for r in rows[:5])
        form[side] = {"last5": letters, "w": letters.count("W"),
                      "d": letters.count("D"), "l": letters.count("L")}
    if not details:
        return None
    return {"recentMatchDetails": details,
            "recentMatchDetails_goals_long": goals_long,
            "recentGoals": recent_goals, "form": form}


def _shape_name(value):
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "dict"
    if isinstance(value, str):
        return "string"
    if isinstance(value, (int, float)):
        return "number"
    return type(value).__name__.lower()


def _stats_shape_quarantine(quarantined, event_id, side, team,
                            reason):
    quarantined.append({
        "eventId": event_id,
        "side": side,
        "team": team,
        "verdict": "quarantined",
        "reason": reason,
        "counts": {},
    })


def apply_stats_cache(events, date: str, run_dir) -> dict:
    """Fill missing or thin stats subfields. Never overwrite data.

    Lane C truth gate runs before any row is consumed: each side
    block is judged against gismo season fixtures and the form
    sequence already acquired. One conflict quarantines the whole
    block. Fewer than five confirmed rows consumes nothing, even
    as context. Shape validation alone never consumes.
    """
    import aimode_gapfill as gapfill
    stats_tool = oracle_tool("fetch_stats_aimode")
    cache_dir = cache_root(run_dir) / "stats_aimode"
    gismo_matches = gapfill.extract_gismo_matches(events)
    out, filled, insufficient, covered = [], 0, 0, 0
    quarantined = []
    for ev in events or []:
        row = copy.deepcopy(ev) if isinstance(ev, dict) else ev
        if isinstance(row, dict):
            if not stats_gap(row)["gap"]:
                covered += 1
            else:
                eid = str(row.get("eventId") or row.get("event_id") or "")
                entry = load_json(
                    stats_tool.cache_file(cache_dir, date, eid), {})
                # Malformed structured shapes fail closed for
                # the affected fixture or side. They never crash
                # the whole ingest, never get overwritten and
                # never become invented values. Lane 183 found
                # stats.form as a list on fifty-two fixtures,
                # which crashed this apply step.
                existing_stats_raw = row.get("stats")
                if existing_stats_raw is not None and not isinstance(
                        existing_stats_raw, dict):
                    _stats_shape_quarantine(
                        quarantined, eid, None, None,
                        "malformed_existing_stats_%s"
                        % _shape_name(existing_stats_raw))
                    insufficient += 1
                    out.append(row)
                    continue
                if entry and not isinstance(entry, dict):
                    _stats_shape_quarantine(
                        quarantined, eid, None, None,
                        "malformed_stats_cache_entry_%s"
                        % _shape_name(entry))
                    insufficient += 1
                    out.append(row)
                    continue
                if entry:
                    entry = stats_tool.finalize(
                        entry, {"home": row.get("home") or "",
                                "away": row.get("away") or "",
                                "kickoff_utc": _kickoff_utc(row, date)},
                        date)
                    if entry and not isinstance(entry, dict):
                        _stats_shape_quarantine(
                            quarantined, eid, None, None,
                            "malformed_stats_cache_entry_%s"
                            % _shape_name(entry))
                        insufficient += 1
                        out.append(row)
                        continue
                # Per side: one quarantined side never blocks the
                # other, and only judged usable rows consume.
                merged_by_side = {}
                if entry:
                    sides_raw = entry.get("sides")
                    if sides_raw is not None and not isinstance(
                            sides_raw, dict):
                        _stats_shape_quarantine(
                            quarantined, eid, None, None,
                            "malformed_stats_cache_sides_%s"
                            % _shape_name(sides_raw))
                        sides = {}
                    else:
                        sides = sides_raw or {}
                    existing_stats = existing_stats_raw or {}
                    form_raw = existing_stats.get("form")
                    if form_raw is not None and not isinstance(
                            form_raw, dict):
                        _stats_shape_quarantine(
                            quarantined, eid, None, None,
                            "malformed_existing_stats_form_%s"
                            % _shape_name(form_raw))
                        insufficient += 1
                        out.append(row)
                        continue
                    form_block = form_raw or {}
                    details_raw = existing_stats.get(
                        "recentMatchDetails")
                    if details_raw is not None and not isinstance(
                            details_raw, dict):
                        _stats_shape_quarantine(
                            quarantined, eid, None, None,
                            "malformed_existing_stats_"
                            "recent_match_details_%s"
                            % _shape_name(details_raw))
                        details = {}
                    else:
                        details = details_raw or {}
                    for side in ("home", "away"):
                        side_raw = sides.get(side)
                        if side_raw is not None and not isinstance(
                                side_raw, dict):
                            _stats_shape_quarantine(
                                quarantined, eid, side,
                                row.get(side),
                                "malformed_stats_cache_side_%s_%s"
                                % (side, _shape_name(side_raw)))
                            continue
                        rows_raw = (side_raw or {}).get("rows")
                        if rows_raw is not None and not isinstance(
                                rows_raw, list):
                            _stats_shape_quarantine(
                                quarantined, eid, side,
                                row.get(side),
                                "malformed_stats_cache_rows_%s_%s"
                                % (side, _shape_name(rows_raw)))
                            continue
                        rows_in = rows_raw or []
                        if not rows_in:
                            continue
                        form_side = form_block.get(side)
                        form_sequence = ""
                        if form_side is None:
                            pass
                        elif isinstance(form_side, dict):
                            last5 = form_side.get("last5")
                            if isinstance(last5, str):
                                form_sequence = last5
                            elif last5 is not None:
                                _stats_shape_quarantine(
                                    quarantined, eid, side,
                                    row.get(side),
                                    "malformed_existing_stats_"
                                    "form_%s_last5_%s"
                                    % (side, _shape_name(last5)))
                        else:
                            _stats_shape_quarantine(
                                quarantined, eid, side,
                                row.get(side),
                                "malformed_existing_stats_form_"
                                "%s_%s"
                                % (side, _shape_name(form_side)))
                        existing_rows_raw = details.get(side)
                        if existing_rows_raw is not None and (
                                not isinstance(existing_rows_raw,
                                               list)
                                or any(not isinstance(item, dict)
                                       for item in
                                       existing_rows_raw)):
                            _stats_shape_quarantine(
                                quarantined, eid, side,
                                row.get(side),
                                "malformed_existing_stats_rows_"
                                "%s_%s"
                                % (side,
                                   _shape_name(existing_rows_raw)))
                            continue
                        existing_rows = existing_rows_raw or []
                        try:
                            judged = gapfill.judge_stats_block(
                                rows_in, row.get(side) or "",
                                gismo_matches=gismo_matches,
                                form_sequence=form_sequence)
                        except (TypeError, ValueError, KeyError,
                                AttributeError):
                            _stats_shape_quarantine(
                                quarantined, eid, side,
                                row.get(side),
                                "malformed_stats_cache_rows_%s"
                                % side)
                            continue
                        if not isinstance(judged, dict) or \
                                "verdict" not in judged:
                            _stats_shape_quarantine(
                                quarantined, eid, side,
                                row.get(side),
                                "malformed_stats_judgement_%s"
                                % side)
                            continue
                        if judged["verdict"] != "accepted":
                            quarantined.append({
                                "eventId": eid, "side": side,
                                "team": row.get(side),
                                "verdict": judged["verdict"],
                                "counts": judged.get("counts")
                                or {}})
                            continue
                        try:
                            merged = merge_usable_stats_rows(
                                existing_rows,
                                judged.get("usable_rows") or [])
                        except (TypeError, ValueError, KeyError,
                                AttributeError):
                            _stats_shape_quarantine(
                                quarantined, eid, side,
                                row.get(side),
                                "malformed_stats_usable_rows_%s"
                                % side)
                            continue
                        if len(merged) > len(existing_rows):
                            merged_by_side[side] = merged
                block = _stats_block_from_merged(merged_by_side)
                if block:
                    # Merged rows replace thin lists by date; other
                    # supplied subfields win through _fill_missing.
                    # A malformed supplied side is preserved
                    # exactly while the other side may fill.
                    current = copy.deepcopy(existing_stats_raw or {})
                    for key in ("recentMatchDetails",
                                "recentMatchDetails_goals_long",
                                "recentGoals", "form"):
                        cur_raw = current.get(key)
                        if cur_raw is not None and not isinstance(
                                cur_raw, dict):
                            continue
                        cur = cur_raw or {}
                        for side, val in (block.get(key) or {}).items():
                            existing_side = cur.get(side)
                            if key in ("recentMatchDetails",
                                       "recentMatchDetails_"
                                       "goals_long"):
                                if existing_side is not None and \
                                        not isinstance(
                                            existing_side, list):
                                    continue
                            elif existing_side is not None and \
                                    not isinstance(
                                        existing_side, dict):
                                continue
                            if key == "form" and isinstance(
                                    existing_side, dict):
                                last5 = existing_side.get("last5")
                                if last5 is not None and \
                                        not isinstance(last5, str):
                                    continue
                            # Supplied rate with a real sample wins.
                            # Thin or missing subfields fill.
                            if key == "recentGoals" and isinstance(
                                    existing_side, dict):
                                sample = existing_side.get("n")
                                if isinstance(sample, (int, float)) \
                                        and not isinstance(
                                            sample, bool) \
                                        and sample >= 5:
                                    continue
                            cur[side] = val
                        if cur:
                            current[key] = cur
                    row["stats"] = current
                    fields = row.get("backfill_fields")
                    if not isinstance(fields, list):
                        fields = []
                        row["backfill_fields"] = fields
                    if "stats" not in fields:
                        fields.append("stats")
                    filled += 1
                elif entry:
                    insufficient += 1
        out.append(row)
    return {"events": out, "filled": filled, "consumed": filled,
            "insufficient": insufficient, "already_covered": covered,
            "quarantined": quarantined}


# ------------------------------------------------- referee and injuries

def _nested_value(value):
    if isinstance(value, dict) and "value" in value:
        return value.get("value")
    return value


_UNKNOWN_REFEREE_NAMES = {
    "", "unknown", "none", "n a", "na", "tbc", "tbd",
    "not announced", "not publicly announced",
    "referee unknown", "referee not announced",
    "referee not publicly announced"}


def _known_referee_name(value):
    """A stated referee name, or None for an unknown placeholder."""
    value = _nested_value(value)
    if isinstance(value, dict):
        for key in ("name", "referee", "referee_livescore",
                    "referee_gismo", "value"):
            name = _known_referee_name(value.get(key))
            if name:
                return name
        return None
    if not isinstance(value, str):
        return None
    name = " ".join(value.strip().split())
    folded = " ".join(re.sub(r"[^a-z0-9 ]", " ", name.lower()).split())
    return name if folded not in _UNKNOWN_REFEREE_NAMES else None


def _injuries_present(value) -> bool:
    """True only for stated injuries data, never for unknown.

    Lane 6022: unknown, an unknown status, unknown sides and
    empty side lists are missing data. They queue the shared
    query. Explicit none reported, a found or listed status, a
    named player list, or both sides stated counts as present.
    """
    value = _nested_value(value)
    if isinstance(value, str):
        folded = " ".join(
            re.sub(r"[^a-z0-9 ]", " ", value.lower()).split())
        return folded not in {
            "", "unknown", "none", "n a", "na", "tbc", "tbd",
            "not announced", "not publicly announced",
            "injuries unknown"}
    if isinstance(value, (list, tuple)):
        return bool(value) and all(
            _injuries_present(item) if isinstance(item, str)
            else item not in (None, "", [], {})
            for item in value)
    if not isinstance(value, dict) or not value:
        return False
    status = str(value.get("status") or "").strip().lower()
    if status in ("found", "listed", "none_reported"):
        return True
    if status == "unknown":
        return False
    if "home" in value or "away" in value:
        return (_injuries_present(value.get("home"))
                and _injuries_present(value.get("away")))
    if "home_injuries" in value or "away_injuries" in value:
        sides = []
        for side in ("home", "away"):
            side_status = str(
                value.get(side + "_status") or "").strip().lower()
            players = value.get(side + "_injuries")
            sides.append(
                side_status in ("found", "listed", "none_reported")
                or _injuries_present(players))
        return all(sides)
    if "players" in value:
        return _injuries_present(value.get("players"))
    return any(item not in (None, "", [], {})
               for item in value.values())


def referee_injuries_gap(event) -> dict:
    """Referee, card average or injuries missing from acquired data.

    Lane 6012: the card average is its own field. A referee name
    with no average, or a zero average placeholder, queued zero
    times before because this check read name and injuries only.
    Unknown average stays unknown and queues the shared query.
    Lane 6022: unknown referee names, an average with no name,
    and unknown injuries also queue. A numeric string average
    counts present here, matching gap detection.
    """
    event = event if isinstance(event, dict) else {}
    enrichment = event.get("enrichment") or {}
    inner = enrichment.get("enrichment") or {} if isinstance(
        enrichment, dict) else {}
    referee = None
    for cand in (event.get("referee"),
                 inner.get("referee") if isinstance(inner, dict)
                 else None,
                 enrichment.get("referee")
                 if isinstance(enrichment, dict) else None):
        referee = _known_referee_name(cand)
        if referee:
            break
    def _avg_from(block):
        if not isinstance(block, dict):
            return None
        for key in ("cards_per_match", "cards_avg", "avg_cards",
                    "avgYellowCards"):
            value = _nested_value(block.get(key))
            if isinstance(value, bool):
                continue
            if isinstance(value, str):
                try:
                    value = float(value.strip())
                except ValueError:
                    continue
            if (isinstance(value, (int, float))
                    and 0 < value < float("inf")):
                return value
        return None
    card_avg = _avg_from(event.get("referee"))
    if card_avg is None and isinstance(inner, dict):
        card_avg = _avg_from(inner.get("referee"))
    if card_avg is None and isinstance(enrichment, dict):
        prep = enrichment.get("livescore_prep") or {}
        if isinstance(prep, dict):
            card_avg = _avg_from(prep.get("referee_avg"))
    injuries = event.get("injuries")
    if not _injuries_present(injuries) and isinstance(
            enrichment, dict):
        injuries = enrichment.get("injuries")
    if not _injuries_present(injuries):
        stats = event.get("stats") or {}
        injuries = stats.get("stats_season_injuries") if isinstance(
            stats, dict) else None
    reasons = []
    if not referee:
        reasons.append("referee_missing")
    if card_avg is None:
        reasons.append("referee_card_avg_missing")
    if not _injuries_present(injuries):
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
    fixtures, _excluded = eligible_fixtures(fixtures)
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
    guard_states = {}
    cached = load_json(cache_file, {})
    if isinstance(cached, dict):
        poisoned = [key for key, row in cached.items()
                    if isinstance(row, dict) and (
                        schedule.is_usage_limit_answer(row.get("answer"))
                        or schedule.is_blocked_answer(
                            row.get("answer")))]
        if poisoned:
            for key in poisoned:
                del cached[key]
            write_json_atomic(cache_file, cached)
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
            state = guard_states.setdefault(route_name, {})
            calls_before = state.get("calls", 0)
            try:
                result = core.collect_answers(
                    [fixture], date, cache_file,
                    _guarded_route_ask(route_ask, state),
                    max_queries=1 if queries_left is None else min(
                        1, queries_left),
                    sleep_s=sleep_s, deadline=deadline)
            except _RouteBlocked:
                result = {"queried": 0, "blocked": True}
            queried = max(result.get("queried", 0),
                          state.get("calls", 0) - calls_before)
            aggregate["queried"] += queried
            if queries_left is not None:
                queries_left -= queried
            if state.get("blocked"):
                result["blocked"] = True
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
    # Evidence ingestion writes these same detail stores before
    # the collectors run. An offline collector pass with an empty
    # raw cache must never erase accepted evidence entries, and a
    # collector answer must never silently erase found evidence
    # either. Found against none-reported quarantines both by
    # name. An empty side of a found row merges around the other
    # answer's named detail. Same referee with a different cards
    # average, sample, scope or penalties average is a conflict,
    # never an overwrite. Quarantined stays quarantined.
    def _merge_detail(detail_name, audit_rows, kind):
        existing = load_json(
            root / "aimode" / ("%s_%s.json" % (detail_name, date)),
            {})
        merged = {str(r.get("eventId")): r for r in audit_rows
                  if isinstance(r, dict) and r.get("eventId")}
        order = [str(r.get("eventId")) for r in audit_rows
                 if isinstance(r, dict) and r.get("eventId")]

        def _names(value):
            out = set()
            for item in value or []:
                if isinstance(item, dict):
                    item = item.get("name") or ""
                out.add(_fold_team(str(item)))
            return {n for n in out if n}

        def _detail(row):
            if kind == "referee":
                return bool(_fold_team(row.get("referee")))
            return bool(
                _names(row.get("home_injuries")) or
                _names(row.get("away_injuries")) or
                _names(row.get("home_doubtful")) or
                _names(row.get("away_doubtful")) or
                row.get("home_missing_usual_starters") is not None or
                row.get("away_missing_usual_starters") is not None or
                row.get("home_top_scorer_out") is not None or
                row.get("away_top_scorer_out") is not None)

        def _quarantine(eid, reason, entry, audit):
            return {"eventId": eid, "status": "quarantined",
                    "quarantine_reasons": [reason],
                    "conflict": {"existing": entry, "new": audit}}

        def _first(row, keys):
            for key in keys:
                if row.get(key) is not None:
                    return row.get(key)
            return None

        for entry in existing.get("entries") or []:
            if not isinstance(entry, dict) or not entry.get("eventId"):
                continue
            eid = str(entry["eventId"])
            audit = merged.get(eid)
            if audit is None:
                merged[eid] = entry; order.append(eid); continue
            e_status, a_status = entry.get("status"), audit.get("status")
            if "quarantined" in (e_status, a_status):
                keep = entry if e_status == "quarantined" else audit
                other = audit if keep is entry else entry
                if other.get("status") in ("found", "none_reported"):
                    keep = dict(keep)
                    conflict = keep.get("conflict")
                    if not isinstance(conflict, dict):
                        keep["conflict"] = {"existing": entry,
                                            "new": audit}
                    elif other not in (conflict.get("existing"),
                                       conflict.get("new")):
                        also = list(conflict.get("also") or [])
                        if other not in also:
                            also.append(other)
                        keep["conflict"] = dict(conflict, also=also)
                merged[eid] = keep; continue
            if e_status not in ("found", "none_reported"):
                continue
            if a_status not in ("found", "none_reported"):
                merged[eid] = entry; continue
            if e_status != a_status:
                found = entry if e_status == "found" else audit
                if _detail(found):
                    merged[eid] = _quarantine(
                        eid,
                        "conflicting_%s_found_vs_none_reported_"
                        "quarantined" % kind, entry, audit)
                else:
                    merged[eid] = (audit if e_status == "found"
                                   else entry)
                continue
            if e_status == "none_reported":
                merged[eid] = entry; continue
            # Both found.
            if kind == "referee":
                e_name = _fold_team(entry.get("referee"))
                a_name = _fold_team(audit.get("referee"))
                if e_name and a_name and e_name != a_name:
                    merged[eid] = _quarantine(
                        eid, "conflicting_referee_answers_quarantined",
                        entry, audit); continue
                if e_name and not a_name:
                    merged[eid] = entry; continue
                if a_name and not e_name:
                    continue
                if not e_name:
                    continue
                conflict = False
                row = dict(audit)
                for keys in (("cards_avg", "avgYellowCards"),
                             ("cards_sample", "cards_n"),
                             ("cards_scope",),
                             ("penalties_avg", "penaltiesPerMatch")):
                    e_val, a_val = _first(entry, keys), _first(audit, keys)
                    if e_val is not None and a_val is not None and \
                            e_val != a_val:
                        conflict = True
                    elif a_val is None and e_val is not None:
                        row[keys[0]] = e_val
                        if len(keys) > 1:
                            row[keys[1]] = e_val
                merged[eid] = (_quarantine(
                    eid, "conflicting_referee_answers_quarantined",
                    entry, audit) if conflict else row)
                continue
            conflict = any(
                _names(entry.get(k)) and _names(audit.get(k)) and
                _names(entry.get(k)) != _names(audit.get(k))
                for k in ("home_injuries", "away_injuries",
                          "home_doubtful", "away_doubtful"))
            conflict = conflict or any(
                entry.get(k) is not None and audit.get(k) is not None
                and entry.get(k) != audit.get(k)
                for k in ("home_missing_usual_starters",
                          "away_missing_usual_starters",
                          "home_top_scorer_out",
                          "away_top_scorer_out"))
            if conflict:
                merged[eid] = _quarantine(
                    eid, "conflicting_injuries_answers_quarantined",
                    entry, audit); continue
            row = dict(audit)
            for key in ("home_injuries", "away_injuries",
                        "home_doubtful", "away_doubtful",
                        "home_missing_usual_starters",
                        "away_missing_usual_starters",
                        "home_top_scorer_out",
                        "away_top_scorer_out"):
                if not _names(row.get(key)) and _names(entry.get(key)):
                    row[key] = entry[key]
                elif row.get(key) is None and entry.get(key) is not None:
                    row[key] = entry[key]
            for side in ("home", "away"):
                names = _names(row.get(side + "_injuries"))
                row[side + "_count"] = len(names) if names else None
                if names:
                    row[side + "_status"] = "listed"
            row["status"] = "found" if _detail(row) else a_status
            merged[eid] = row
        audit_by_id = {str(r.get("eventId")): r for r in audit_rows
                       if isinstance(r, dict) and r.get("eventId")}
        rows = []
        for eid in order:
            if eid not in merged:
                continue
            row = dict(merged[eid])
            fixture = next((f for f in shaped
                            if str(f.get("eventId")) == eid), {})
            for key in ("home", "away", "league", "source",
                        "fetchedAt", "evidence"):
                if not row.get(key):
                    row[key] = (audit_by_id.get(eid, {}).get(key)
                                or fixture.get(key) or "")
            if kind == "referee":
                row.setdefault("avgYellowCards", row.get("cards_avg"))
                row.setdefault("penaltiesPerMatch",
                               row.get("penalties_avg"))
            else:
                for side in ("home", "away"):
                    names = _names(row.get(side + "_injuries"))
                    row.setdefault(side + "_injuries", [])
                    row.setdefault(side + "_count",
                                   len(names) if names else None)
                    row.setdefault(side + "_status",
                                   "listed" if names else
                                   row.get("status"))
            rows.append(row)
        return rows
    referee_rows_audit = _merge_detail(
        "referee", referee_rows_audit, "referee")
    injury_rows_audit = _merge_detail(
        "injuries", injury_rows_audit, "injuries")
    # Consumer stores merge only after the conflict merge, so a
    # quarantined answer never enters a store as found data.
    store_path = root / "oracle-store" / "referee_assignments.json"
    merged = referee_tool.merge_into_store(
        referee_rows_audit, date, store_path)
    injury_store = root / "oracle-store" / "injuries.json"
    core.merge_into_store(injury_rows_audit, injury_store)
    _normalise_store_file(store_path, "assignments")
    _normalise_store_file(injury_store, "injuries")
    # A conflict quarantine or none-reported merge must not leave
    # a stale found entry consumer-live in either store.
    def _prune_store(path, list_key, rows):
        dead = {(str(r.get("eventId") or ""),
                 _fold_team(r.get("home")), _fold_team(r.get("away")))
                for r in rows if r.get("status") != "found"}
        if not dead:
            return
        payload = load_json(path, {})
        entries = payload.get(list_key) if isinstance(
            payload, dict) else None
        if not isinstance(entries, list):
            return
        kept = [e for e in entries if not isinstance(e, dict) or
                (str(e.get("fixture_id") or ""),
                 _fold_team(e.get("home")),
                 _fold_team(e.get("away"))) not in dead and
                ("", _fold_team(e.get("home")),
                 _fold_team(e.get("away"))) not in {
                    ("", home, away) for _eid, home, away in dead}]
        if len(kept) != len(entries):
            payload[list_key] = kept
            write_json_atomic(path, payload)
    _prune_store(store_path, "assignments", referee_rows_audit)
    _prune_store(injury_store, "injuries", injury_rows_audit)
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
        if not isinstance(text, str) or not text.strip():
            return None
        # A usage limit notice is not data and must not reach an
        # Oracle collector cache as an answer.
        if schedule.is_usage_limit_answer(text):
            return None
        return text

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
    fixtures, _excluded = eligible_fixtures(shaped)
    fixture = next((f for f in fixtures
                    if f["eventId"] == str(event_id)), None)
    if fixture is None:
        raise ValueError("event %s is not in the acquired eligible "
                         "selection for %s" % (event_id, date))
    if not isinstance(answer_text, str) or not answer_text.strip():
        raise ValueError("cloud answer text is empty")
    if schedule.is_blocked_answer(answer_text):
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
            "joined": _joined_consumed(applied["consumed"])[0],
            "consumed": _joined_consumed(applied["consumed"])[1],
            "census": census_fields(applied["events"], funnel={
                "referee_injuries": {
                    "gap": shared["gap"], "queried": shared["queried"],
                    "answered": shared["answered"],
                    "parsed": shared["parsed"],
                    "joined": applied["consumed"]["referee"] +
                    applied["consumed"]["injuries"],
                    "consumed": 0,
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
    fixtures, _excluded = eligible_fixtures(shaped)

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
            "joined": _joined_consumed(applied["consumed"])[0],
            "consumed": _joined_consumed(applied["consumed"])[1],
            "census": census_fields(applied["events"], funnel={
                "referee_injuries": {
                    "gap": shared["gap"], "queried": shared["queried"],
                    "answered": shared["answered"],
                    "parsed": shared["parsed"],
                    "joined": applied["consumed"]["referee"] +
                    applied["consumed"]["injuries"],
                    "consumed": 0,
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
                side=None, team=None, severity=0, gap_reasons=None,
                field=None):
    entry = {"rank": rank, "tier": tier,
             "eventId": fixture.get("eventId"),
             "home": fixture.get("home"), "away": fixture.get("away"),
             "league": fixture.get("league"),
             "data_league": (fixture.get(
                 str(side) + "_league") if side else None)
             or fixture.get("data_league")
             or fixture.get("league_scope")
             or fixture.get("team_league"),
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
    if field:
        entry["field"] = field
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
    gap_fixtures, excluded_stats = eligible_fixtures(gap_fixtures)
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
    shared_fixtures, excluded_shared = eligible_fixtures(
        shared_fixtures)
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
    eligible_shaped, excluded_xg = eligible_fixtures(shaped)
    team_fixture = {}
    team_key = {}
    for fixture in sort_by_priority(eligible_shaped, date, now=now):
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
            _xg_pack_query(team, fixture),
            root / "xg" / "ai_mode_xg.json",
            "Atomic exact JSON query demanding team, competition, "
            "season, sample, source page and as-of; prose answers "
            "quarantine for requery and never consume; structured "
            "record always wins and is not queried",
            side=side, team=team, severity=2,
            gap_reasons=["structured_xg_missing"]))

    # Rate fields tier, lane 230: corners, shots, shots on target
    # and big chances gaps execute through the same pack as every
    # other tier. One atomic exact query per field and team side,
    # deduplicated across fixtures, structured supply closes the
    # gap and is never queried. Answers land through
    # collect_rate_fields and the one apply path.
    import aimode_gapfill as _rate_gapfill
    _enrich_by_id = {str(e.get("eventId") or e.get("event_id") or ""):
                     e.get("enrichment") or {}
                     for e in events or [] if isinstance(e, dict)}
    _rate_gaps = [g for g in _rate_gapfill.detect_gaps(
        list(originals.values()), _enrich_by_id, {}, now=now)
        if g["field"] in _rate_gapfill.RATE_FIELDS]
    _eligible_ids = {f["eventId"] for f in eligible_shaped}
    rate_entries = []
    _rate_by_key = {}
    for gap in _rate_gaps:
        if str(gap["eventId"]) not in _eligible_ids:
            continue
        # Lane 315 Medium 4: competition and season are part of
        # the rate question identity in the pack too, matching
        # the queue dedupe, so a cup fixture is asked its own
        # query instead of quarantining on the league answer.
        key = (gap["field"], str(gap["team"] or "").lower(),
               str(gap.get("competition") or gap.get("league")
                   or "").lower(),
               str(gap.get("season") or "").lower())
        if key in _rate_by_key:
            # Lane 262 High 1: the deduped query serves every
            # fixture this team appears in, and the side is
            # recorded per event because home in one fixture can
            # be away in another.
            _rate_by_key[key]["event_sides"][
                str(gap["eventId"])] = gap["side"]
            continue
        fixture = by_id.get(str(gap["eventId"])) or {}
        entry = _pack_entry(
            len(rate_entries) + 1, "rate_fields", fixture,
            gap["query"], root / "gapfill_answers.json",
            "Rate validator: exact team, competition, season, "
            "sample at least five, per-field bounds, measured "
            "basis, allowlisted source page with identity in "
            "path, fresh as-of; unavailable stays unavailable, "
            "prose quarantines and never consumes",
            side=gap["side"], team=gap["team"],
            severity=gap.get("priority", 0),
            gap_reasons=[gap["reason"]], field=gap["field"])
        entry["event_sides"] = {str(gap["eventId"]): gap["side"]}
        _rate_by_key[key] = entry
        rate_entries.append(entry)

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
        {"tier": "rate_fields",
         "fixtures": len({eid for e in rate_entries
                          for eid in e.get("event_sides") or
                          {e["eventId"]: e.get("side")}}),
         "queries": len(rate_entries), "deferred": 0,
         "note": "corners, shots, shots on target and big "
                 "chances gaps only, one atomic exact query per "
                 "field and team side, structured supply wins",
         "entries": rate_entries},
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
        "excluded_fixtures": list({
            row["eventId"]: row for row in
            excluded_stats + excluded_shared + excluded_xg}.values()),
    }




def collect_rate_fields(events, date: str, run_dir, ask_routes=None,
                        deadline_epoch=None, now=None) -> dict:
    """Execute rate-field gap queries and land validated answers.

    Corners, shots, shots on target and big chances. Gap detection
    is the gap engine, so structured supply closes a field and it
    is never queried. Each answer parses and validates through
    aimode_validation.parse_rate_answer. Accepted entries land in
    gapfill_answers.json with the clean payload as value and the
    source addresses audit side only, for the one apply path to
    revalidate and write. Unavailable and quarantined answers are
    counted by name and write nothing. No answer is estimated and
    no field is capped.
    """
    import aimode_gapfill as _gapfill
    import aimode_validation as _val
    rows = [e for e in events or [] if isinstance(e, dict)]
    enrich_by_id = {str(e.get("eventId") or e.get("event_id") or ""):
                    e.get("enrichment") or {} for e in rows}
    gaps = [g for g in _gapfill.detect_gaps(rows, enrich_by_id, {},
                                             now=now)
            if g["field"] in _gapfill.RATE_FIELDS]
    queue = _gapfill.build_queue(gaps)
    by_id = {str(e.get("eventId") or e.get("event_id") or ""): e
             for e in rows}
    routes = list(ask_routes or [])
    counts = {"gap": len(gaps), "queued": len(queue), "queried": 0,
              "answered": 0, "parsed": 0, "accepted": 0,
              "unavailable": 0, "quarantined": 0, "remaining": [],
              "requeried": 0,
              "equal_copy_quarantined": 0}
    root = cache_root(run_dir)
    root.mkdir(parents=True, exist_ok=True)
    doc = load_json(root / "gapfill_answers.json", {"entries": []})
    entries = [e for e in (doc.get("entries") or [])
               if isinstance(e, dict)]
    index = {(str(e.get("eventId")), e.get("field"), e.get("side")): i
             for i, e in enumerate(entries)}
    for item in queue:
        if deadline_epoch is not None and \
                _clock_for(now)() > deadline_epoch:
            counts["remaining"].append(item["dedupe_key"])
            continue
        answer = None
        for _name, route in routes:
            try:
                answer = route(item["query"])
            except Exception:
                answer = None
            if answer is not None:
                break
        counts["queried"] += 1
        if answer is None:
            counts["remaining"].append(item["dedupe_key"])
            continue
        counts["answered"] += 1
        _requery = {"done": False, "answer": None}
        for event_id in item["event_ids"]:
            event = by_id.get(str(event_id)) or {}
            # Lane 262 High 1 plus lane 315 Low 7: the queue
            # knows the side per event in event_sides, and that
            # recorded side wins. Name derivation is fallback
            # only, and a name matching both sides with no
            # recorded side quarantines by name instead of
            # taking home first. The same team can be home in
            # one fixture and away in the next.
            side = (item.get("event_sides") or {}).get(
                str(event_id))
            if side not in ("home", "away"):
                matches = [candidate
                           for candidate in ("home", "away")
                           if _val.same_team(event.get(candidate),
                                             item.get("team"))]
                if len(matches) == 1:
                    side = matches[0]
                elif len(matches) > 1:
                    counts["quarantined"] += 1
                    counts.setdefault(
                        "quarantine_reasons", []).append({
                            "field": item["field"],
                            "team": item["team"],
                            "eventId": str(event_id),
                            "reasons": [
                                "side_ambiguous_for_event"]})
                    continue
                else:
                    side = None
            if side is None:
                counts["quarantined"] += 1
                counts.setdefault("quarantine_reasons", []).append({
                    "field": item["field"], "team": item["team"],
                    "eventId": str(event_id),
                    "reasons": ["side_unmatched_for_event"]})
                continue
            _kickoff = str(event.get("kickoff_wat")
                           or event.get("kickoff") or "")[:10] or date
            verdict = _val.parse_rate_answer(
                answer, field=item["field"],
                expected_team=item["team"],
                competition=event.get("league") or None,
                season=event.get("season") or None,
                kickoff=_kickoff)
            _equal_confirmed = False
            _first_hash = None
            if "equal_for_against_exact_copy_requery" in \
                    (verdict.get("reasons") or []):
                # C2: one requery per deduped question. The
                # repeated answer is validated in full with the
                # confirmed flag, so allowlisted identity and
                # exact team, competition and season must hold
                # on the repeat itself. No second requery.
                counts["equal_copy_quarantined"] += 1
                if not _requery["done"]:
                    _requery["done"] = True
                    counts["requeried"] += 1
                    counts["queried"] += 1
                    for _name, route in routes:
                        try:
                            _requery["answer"] = route(
                                item["query"])
                        except Exception:
                            _requery["answer"] = None
                        if _requery["answer"] is not None:
                            break
                    if _requery["answer"] is not None:
                        counts["answered"] += 1
                    else:
                        counts["remaining"].append(
                            item["dedupe_key"])
                if _requery["answer"] is not None:
                    _first_hash = (verdict.get("audit") or {}).get(
                        "answer_hash")
                    verdict = _val.parse_rate_answer(
                        _requery["answer"], field=item["field"],
                        expected_team=item["team"],
                        competition=event.get("league") or None,
                        season=event.get("season") or None,
                        kickoff=_kickoff,
                        equal_copy_requery_confirmed=True)
                    _equal_confirmed = (
                        verdict["status"] == "accepted"
                        and verdict["payload"]["for_per_match"]
                        == verdict["payload"]["against_per_match"])
                    if _equal_confirmed:
                        verdict["audit"][
                            "equal_copy_first_answer_hash"] = \
                            _first_hash
            if verdict["status"] == "accepted":
                counts["parsed"] += 1
                counts["accepted"] += 1
                entry = {
                    "eventId": str(event_id), "field": item["field"],
                    "side": side, "status": "accepted",
                    "value": verdict["payload"],
                    "audit": {
                        "validator": "accepted",
                        "source_urls": verdict["audit"].get(
                            "source_urls") or [],
                        "answer_hash": verdict["audit"].get(
                            "answer_hash"),
                        # C2 provenance: repeated equal figure
                        # accepted after one requery. Lane 354
                        # Medium 3: the flag alone is
                        # self-asserted, so the bound record
                        # below ties it to the first answer
                        # hash, the repeat answer hash and a
                        # value hash apply recomputes. Cache
                        # trust boundary named in
                        # aimode_gapfill.equal_copy_requery_record.
                        "equal_copy_requery_confirmed":
                            bool(_equal_confirmed),
                        "equal_copy_first_answer_hash":
                            verdict["audit"].get(
                                "equal_copy_first_answer_hash"),
                        "equal_copy_requery": (
                            _gapfill.equal_copy_requery_record(
                                str(event_id), item["field"], side,
                                verdict["payload"], _first_hash,
                                verdict["audit"].get("answer_hash"))
                            if _equal_confirmed else None)}}
                key = (str(event_id), item["field"], side)
                if key in index:
                    entries[index[key]] = entry
                else:
                    index[key] = len(entries)
                    entries.append(entry)
            elif verdict["status"] == "unavailable":
                counts["parsed"] += 1
                counts["unavailable"] += 1
            else:
                counts["quarantined"] += 1
                counts.setdefault("quarantine_reasons", []).append({
                    "field": item["field"], "team": item["team"],
                    "reasons": verdict["reasons"]})
    write_json_atomic(root / "gapfill_answers.json",
                      {"entries": entries})
    counts["route_blocked"] = bool(counts["remaining"]) and not routes
    # Lane 262 High 1: funnel units differ by layer and are now
    # labelled in the counts themselves. Gap counts fixture
    # sides, queried and answered count deduped queries, parsed,
    # accepted, unavailable and quarantined count event entries.
    counts["units"] = {
        "gap": "fixture_sides", "queued": "deduped_queries",
        "queried": "deduped_queries",
        "answered": "deduped_queries", "parsed": "event_entries",
        "accepted": "event_entries",
        "unavailable": "event_entries",
        "quarantined": "event_entries"}
    counts["gap_fixture_sides"] = counts["gap"]
    counts["queued_deduped_queries"] = counts["queued"]
    counts["queried_deduped_queries"] = counts["queried"]
    counts["answered_deduped_queries"] = counts["answered"]
    counts["parsed_event_entries"] = counts["parsed"]
    counts["accepted_event_entries"] = counts["accepted"]
    counts["unavailable_event_entries"] = counts["unavailable"]
    counts["quarantined_event_entries"] = counts["quarantined"]
    return counts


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
    funnel = oracle_tool("xg_funnel")
    referee_detail = load_json(
        root / "aimode" / ("referee_%s.json" % date), {})
    injuries_detail = load_json(
        root / "aimode" / ("injuries_%s.json" % date), {})
    def _by_id_unique(detail):
        out = {}
        for r in detail.get("entries") or []:
            if not isinstance(r, dict) or not r.get("eventId"):
                continue
            eid = str(r["eventId"])
            if eid in out and out[eid] != r:
                out[eid] = {"eventId": eid, "status": "quarantined",
                            "quarantine_reasons": ["duplicate_cache_entries_conflict"]}
            else:
                out[eid] = r
        return out
    referee_by_id = _by_id_unique(referee_detail)
    injuries_by_id = _by_id_unique(injuries_detail)
    consumed = {"stats": stats_result["filled"], "xg": 0,
                "xg_teams": 0, "referee": 0, "injuries": 0,
                "corners": 0, "shots_for_against": 0,
                "shots_on_target_for_against": 0,
                "big_chances_for_against": 0,
                "halves": 0, "clean_sheets": 0,
                "btts_rate": 0, "home_away_splits": 0,
                "rest_congestion": 0, "lineups_availability": 0}
    for row in rows:
        if not isinstance(row, dict):
            continue
        fields = row.setdefault("backfill_fields", [])
        current_xg = row.get("xg") if isinstance(row.get("xg"), dict) else {}
        filled_xg = dict(current_xg)
        backfill_xg_filled = False
        for side in ("home", "away"):
            if isinstance(filled_xg.get(side), dict) and (
                    filled_xg[side].get("xgf") is not None):
                continue
            team = row.get(side) or row.get(side + "_team") or ""
            # Supplied structured table wins and may land on the
            # event, but it is not backfill and never increments
            # backfill consumed or backfill_fields. Bounds still bind.
            supplied = funnel.find_record(structured_xg or {}, team)
            supplied_record = supplied[1] if supplied else None
            if isinstance(supplied_record, dict) and all(
                    isinstance(supplied_record.get(k), (int, float))
                    and not isinstance(supplied_record.get(k), bool)
                    and 0.05 <= supplied_record.get(k) <= 3.75
                    for k in ("xgf", "xga")):
                filled_xg[side] = normalise_downstream({
                    "xgf": supplied_record.get("xgf"),
                    "xga": supplied_record.get("xga"),
                    "n": supplied_record.get("n"),
                    "competition": supplied_record.get(
                        "competition") or supplied_record.get("div"),
                    "season": supplied_record.get("season"),
                    "src": supplied_record.get("src") or
                    supplied_record.get("source") or "structured"})
                continue
            # Cache rows always validate, whatever source label they
            # claim. A fotmob label in the AI cache is not a trusted
            # structured loader and bypasses nothing.
            found = funnel.find_record(ai_xg, team)
            record = found[1] if found else None
            if record:
                exp_comp, exp_season = _expected_xg_scope(
                    row, side, date, record.get("competition"))
                _ctx = _xg_validation_context(row, side)
                payload, why = validated_xg_record(
                    record, team,
                    kickoff=_kickoff_utc(row, date)[:10],
                    **dict(_ctx,
                           competition=exp_comp or _ctx.get(
                               "competition"),
                           season=exp_season or _ctx.get("season")))
                if payload:
                    filled_xg[side] = {
                        "xgf": payload["xgf"], "xga": payload["xga"],
                        "n": payload["n"],
                        "competition": payload["competition"],
                        "season": payload["season"],
                        "as_of": payload["as_of"],
                        "src": BACKFILL_XG_LABEL}
                    consumed["xg_teams"] += 1
                    backfill_xg_filled = True
                elif why != ["not_needed_existing"]:
                    consumed.setdefault("xg_quarantined", []).append(
                        {"eventId": str(row.get("eventId") or ""),
                         "side": side, "team": team,
                         "reasons": why})
        if filled_xg and filled_xg != current_xg:
            row["xg"] = filled_xg
        if backfill_xg_filled:
            consumed["xg"] += 1
            if "xg" not in fields:
                fields.append("xg")
        eid = str(row.get("eventId") or row.get("event_id") or "")
        if not row.get("referee"):
            entry = referee_by_id.get(eid) or {}
            _avg = entry.get("cards_avg")
            if _avg is None:
                _avg = entry.get("avgYellowCards")
            _sample = entry.get("cards_sample")
            if _sample is None:
                _sample = entry.get("cards_n")
            _pen = entry.get("penalties_avg")
            if _pen is None:
                _pen = entry.get("penaltiesPerMatch")
            _scope = entry.get("cards_scope")
            _ref_ok = (
                _plain_name(entry.get("referee")) is not None and
                (_avg is None or (isinstance(_avg, (int, float)) and
                                  not isinstance(_avg, bool) and
                                  0 <= _avg <= 10)) and
                (_sample is None or (isinstance(_sample, int) and
                                     not isinstance(_sample, bool) and
                                     1 <= _sample <= 1000)) and
                (_pen is None or (isinstance(_pen, (int, float)) and
                                  not isinstance(_pen, bool) and
                                  0 <= _pen <= 5)) and
                (_scope is None or (isinstance(_scope, str) and
                                    len(_scope) <= 300 and
                                    "<" not in _scope and ">" not in _scope and
                                    not __import__("aimode_validation").injection_flags(_scope))))
            if entry.get("status") == "found" and _ref_ok:
                row["referee"] = normalise_downstream({
                    "name": _plain_name(entry["referee"]),
                    "cards_avg": _avg, "cards_sample": _sample,
                    "cards_scope": _scope, "penalties_avg": _pen,
                })
                consumed["referee"] += 1
                if "referee" not in fields:
                    fields.append("referee")
        current_injuries = row.get("injuries")
        if current_injuries in (None, "", [], {}):
            entry = injuries_by_id.get(eid) or {}
            _home_players, _ok_h = _injury_players_list(
                entry.get("home_injuries"))
            _away_players, _ok_a = _injury_players_list(
                entry.get("away_injuries"))
            _status_ok = all(
                entry.get(k) in (None, "found", "none_reported", "listed",
                                 "unknown")
                for k in ("home_status", "away_status"))
            _missing = [entry.get("home_missing_usual_starters"),
                        entry.get("away_missing_usual_starters")]
            _missing_ok = all(v is None or (isinstance(v, int) and
                              not isinstance(v, bool) and 0 <= v <= 11)
                              for v in _missing)
            if entry.get("status") in ("found", "none_reported") and _ok_h and _ok_a and _status_ok and _missing_ok:
                # Shape central availability reads: per-side block
                # with missing_usual_starters. Top-scorer status is
                # unknown and stays absent, never invented.
                # None reported is not a confirmed zero, and a list
                # of names does not prove missing usual starters.
                # Counts stay None unless the entry states a count;
                # missing_usual_starters stays None unless proven.
                row["injuries"] = normalise_downstream({
                    "status": entry["status"],
                    "home": {
                        "players": _home_players,
                        "status": entry.get("home_status") or
                        ("listed" if entry.get("home_injuries")
                         else entry["status"]),
                        "doubtful": entry.get("home_doubtful") or [],
                        "missing_usual_starters":
                            entry.get("home_missing_usual_starters"),
                        "top_scorer_out":
                            entry.get("home_top_scorer_out")},
                    "away": {
                        "players": _away_players,
                        "status": entry.get("away_status") or
                        ("listed" if entry.get("away_injuries")
                         else entry["status"]),
                        "doubtful": entry.get("away_doubtful") or [],
                        "missing_usual_starters":
                            entry.get("away_missing_usual_starters"),
                        "top_scorer_out":
                            entry.get("away_top_scorer_out")},
                    "home_count": len(_home_players)
                    if _home_players else None,
                    "away_count": len(_away_players)
                    if _away_players else None,
                })
                consumed["injuries"] += 1
                if "injuries" not in fields:
                    fields.append("injuries")
        if not fields:
            row.pop("backfill_fields", None)
    # Gap-engine answers: expected goals, corners, halves,
    # clean sheet, BTTS, splits, rest and lineups land through
    # apply_gapfill into enrichment and oracle_stats shapes
    # story and Arbiter read. Entries arrive validated by
    # ingest or the live queue; only accepted or found status
    # writes data, and every field revalidates at this gate
    # and again at the writer. Lane 3452 admits xg here: it
    # was excluded, so an accepted expected-goals gap entry
    # landed nowhere and was not even named as rejected.
    import aimode_gapfill as _gapfill
    gap_answers = load_json(root / "gapfill_answers.json", {})
    entries_by_id = {}
    _gap_fields = {"xg", "corners_for_against", "shots_for_against",
                   "shots_on_target_for_against",
                   "big_chances_for_against", "halves",
                   "clean_sheets", "btts_rate", "home_away_splits",
                   "rest_congestion", "lineups_availability"}
    # Lane 412: one shared present-key identifier reader, so
    # event_id spelling and identifier 0 or false pair with
    # their entry, and conflicting dual identifiers pair with
    # nothing instead of silently picking one spelling.
    _rows_by_id = {}
    for _row in rows:
        if isinstance(_row, dict):
            _row_id = _gapfill.event_identifier(_row)
            if isinstance(_row_id, str):
                _rows_by_id[_row_id] = _row
    _evidence_manifest = load_json(
        root / "aimode" / ("evidence_manifest_%s.json" % date), {})
    # Duplicate manifest identity refuses by name through the
    # rejected side pair. File order never decides which of
    # two rows for one derived entry binds it.
    _manifest_derived = {}
    _manifest_duplicate_keys = set()
    _manifest_malformed_events = set()
    _manifest_malformed_all = False
    for _m in (_evidence_manifest.get("entries") or []):
        if not (isinstance(_m, dict)
                and _m.get("status") == "accepted"
                and _m.get("derived_kind")
                == "profile_truth_gate"):
            continue
        # Manifest identity fields are strings or the row is
        # malformed. An unhashable field, side, or hash shape
        # from untrusted cache JSON must reject the derived
        # side by name, never crash the duplicate key. A
        # malformed row cannot be scoped to one field or side,
        # so it fails closed for its event, or for every
        # derived entry when its own event names nothing.
        _m_event = _gapfill.event_identifier(_m)
        if not isinstance(_m_event, str) or not all(
                isinstance(_m.get(_identity), str)
                for _identity in ("field", "side", "rows_hash",
                                  "value_hash")):
            if isinstance(_m_event, str):
                _manifest_malformed_events.add(_m_event)
            else:
                _manifest_malformed_all = True
            continue
        _key = (_m_event, _m.get("field"),
                _m.get("side"), _m.get("rows_hash"),
                _m.get("value_hash"))
        if _key in _manifest_derived or \
                _key in _manifest_duplicate_keys:
            _manifest_duplicate_keys.add(_key)
            _manifest_derived.pop(_key, None)
        else:
            _manifest_derived[_key] = _m
    def _derived_value_shape_ok(field, value, confirmed):
        """Per-field exact shape and plausible bounds for a
        profile-derived value, lane 315 High 2. Sample counts
        never exceed the confirmed rows they were derived from,
        lane 315 Medium 3."""
        def _num(v):
            return _safe_finite_float(v)
        def _matches(v, low=5):
            return (type(v) is int and low <= v <= confirmed)
        if not isinstance(value, dict):
            return False
        if field == "corners_for_against":
            import aimode_validation as _val
            low, high = _val.RATE_FIELD_BOUNDS[field]
            return (set(value) == {"for", "against", "matches"}
                    and _num(value["for"]) is not None
                    and low <= _num(value["for"]) <= high
                    and _num(value["against"]) is not None
                    and low <= _num(value["against"]) <= high
                    and _matches(value["matches"]))
        if field == "halves":
            keys = {"avg_1h_goals_for", "avg_1h_goals_against",
                    "avg_2h_goals_for", "avg_2h_goals_against",
                    "matches"}
            return (set(value) == keys
                    and all(_num(value[k]) is not None
                            and 0 <= _num(value[k]) <= 4
                            for k in keys - {"matches"})
                    and _matches(value["matches"]))
        if field == "clean_sheets":
            return (set(value) == {"clean_sheet_rate", "matches"}
                    and _num(value["clean_sheet_rate"]) is not None
                    and 0 <= _num(value["clean_sheet_rate"]) <= 1
                    and _matches(value["matches"]))
        if field == "btts_rate":
            return (set(value) == {"btts_rate", "matches"}
                    and _num(value["btts_rate"]) is not None
                    and 0 <= _num(value["btts_rate"]) <= 1
                    and _matches(value["matches"]))
        if field == "home_away_splits":
            if not set(value) <= {"home", "away", "matches"}:
                return False
            if not _matches(value.get("matches")):
                return False
            venues = [value[k] for k in ("home", "away")
                      if k in value]
            if not venues:
                return False
            for venue in venues:
                if not isinstance(venue, dict) or \
                        set(venue) != {"gf", "ga", "matches"}:
                    return False
                if not (_num(venue["gf"]) is not None
                        and 0 <= _num(venue["gf"]) <= 6
                        and _num(venue["ga"]) is not None
                        and 0 <= _num(venue["ga"]) <= 6
                        and type(venue["matches"]) is int
                        and 1 <= venue["matches"]
                        <= value["matches"]):
                    return False
            return True
        return False

    def _derived_entry_ok(entry):
        # Lane 262 Medium 3 generalised by lane 315 High 2 and
        # Medium 3: every profile-derived field, corners, halves,
        # clean sheets, both-teams-to-score rate and splits, must
        # bind to the judged profile rows it was derived from.
        # Team identity matches this fixture side, the value
        # carries the exact per-field shape inside plausible
        # bounds with sample never above confirmed, and the
        # manifest row matches team, confirmed and conflict
        # exactly beside the rows hash and value hash. A
        # self-asserted truth block alone refuses, and a
        # self-authored manifest whose team or counts disagree
        # refuses. Named provenance limit: entry and manifest
        # are both cache files and the judged rows are not
        # persisted for recomputation, so cache-folder write
        # access sits inside the trust boundary. This gate stops
        # stale and forged single-file entries and mismatched
        # pairs. It does not prove rows were judged.
        entry_id = _gapfill.event_identifier(entry)
        if not isinstance(entry_id, str):
            return False
        if _manifest_malformed_all or \
                entry_id in _manifest_malformed_events:
            return False
        event = _rows_by_id.get(entry_id) or {}
        side = entry.get("side")
        import aimode_validation as _val
        if not _val.same_team(event.get(side), entry.get("team")):
            return False
        truth = entry.get("truth") or {}
        derived = entry.get("derived") or {}
        if not (isinstance(truth, dict)
                and type(truth.get("confirmed")) is int
                and truth["confirmed"] >= 5
                and truth.get("conflict") == 0):
            return False
        if not _derived_value_shape_ok(
                entry.get("field"), entry.get("value"),
                truth["confirmed"]):
            return False
        if not (isinstance(derived, dict)
                and derived.get("kind") == "profile_truth_gate"
                and derived.get("confirmed") == truth["confirmed"]
                and derived.get("conflict") == 0
                and isinstance(derived.get("rows_hash"), str)
                and len(derived["rows_hash"]) == 64
                and all(c in "0123456789abcdef"
                        for c in derived["rows_hash"])):
            return False
        expected_hash = _canonical_hash({
            "eventId": entry_id,
            "field": entry.get("field"), "side": side,
            "team": entry.get("team"), "value": entry.get("value"),
            "truth": truth, "rows_hash": derived["rows_hash"]})
        if derived.get("value_hash") != expected_hash:
            return False
        manifest_row = _manifest_derived.get(
            (entry_id, entry.get("field"), side,
             derived["rows_hash"], expected_hash))
        if not isinstance(manifest_row, dict):
            return False
        return (_val.same_team(manifest_row.get("team"),
                               entry.get("team"))
                and manifest_row.get("confirmed")
                == truth["confirmed"]
                and manifest_row.get("conflict") == 0)

    def _gap_entry_ok(entry):
        # Lane 230: rate fields enter only through the rate
        # validator verdict, revalidated here against the fixture
        # side. The truth block shape belongs to profile-derived
        # fields and is never demanded of a rate answer, and a
        # rate answer never borrows it. Legacy truth-derived
        # corners keep their truth gate.
        if not isinstance(entry, dict):
            return False
        entry_id = _gapfill.event_identifier(entry)
        if not isinstance(entry_id, str):
            return False
        if entry.get("field") not in _gap_fields:
            return False
        if entry.get("side") not in ("home", "away"):
            return False
        if entry.get("status") not in ("accepted", "found"):
            return False
        if entry.get("field") in _gapfill.RATE_FIELDS and \
                isinstance(entry.get("audit"), dict):
            import aimode_validation as _val
            audit = entry["audit"]
            if audit.get("validator") != "accepted":
                return False
            event = _rows_by_id.get(entry_id) or {}
            value = entry.get("value")
            if not isinstance(value, dict):
                return False
            record = dict(value,
                          source_urls=audit.get("source_urls") or [])
            verdict = _val.validate_rate_record(
                record, field=entry["field"],
                expected_team=event.get(entry["side"]),
                competition=event.get("league") or None,
                season=event.get("season") or None,
                kickoff=str(event.get("kickoff_wat")
                            or event.get("kickoff") or "")[:10]
                or date,
                # Lane 354 Medium 3: confirmed only when the
                # bound requery record recomputes. A flag with
                # no first hash or no record is self-asserted
                # cache text and the equal figure quarantines.
                equal_copy_requery_confirmed=(
                    _gapfill.equal_copy_binding_ok(entry, event)))
            if verdict["status"] != "accepted":
                return False
            entry["value"] = dict(
                verdict["payload"],
                source_urls=audit.get("source_urls") or [])
            return True
        if entry.get("field") == "xg":
            # Lane 3452: an expected-goals gap entry revalidates
            # against this fixture side through the writer
            # defence, never on accepted status alone. A side
            # already carrying an xgf figure keeps it: structured
            # supply wins and the entry is named rejected, never
            # counted as backfill consumption.
            event = _rows_by_id.get(entry_id) or {}
            _xg_block = event.get("xg")
            existing = (_xg_block.get(entry["side"])
                        if isinstance(_xg_block, dict) else None) \
                or {}
            if isinstance(existing, dict) and \
                    existing.get("xgf") is not None:
                return False
            clean, _reason = _gapfill._clean_xg_value_reason(
                event, entry["side"], entry.get("value"),
                run_date=date)
            if clean is None:
                return False
            entry["value"] = clean
            return True
        if entry.get("field") in ("shots_for_against",
                                  "shots_on_target_for_against",
                                  "big_chances_for_against"):
            return False
        if entry.get("field") in ("corners_for_against", "halves",
                                  "clean_sheets", "btts_rate",
                                  "home_away_splits"):
            return _derived_entry_ok(entry)
        truth = entry.get("truth") or {}
        if not (isinstance(truth, dict)
                and isinstance(truth.get("confirmed"), int)
                and truth["confirmed"] >= 5
                and truth.get("conflict") == 0):
            return False
        value = entry.get("value")
        if not isinstance(value, dict) or not value:
            return False
        stack = [value]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                if len(item) > 20:
                    return False
                stack.extend(item.values())
            elif isinstance(item, list):
                if len(item) > 30:
                    return False
                stack.extend(item)
            elif isinstance(item, bool) or item is None:
                continue
            elif isinstance(item, (int, float)):
                if item != item or abs(item) > 1000:
                    return False
            elif isinstance(item, str):
                if len(item) > 200 or "<" in item or ">" in item:
                    return False
            else:
                return False
        return True
    # Lane 423: grouping and row lookup read the same shared
    # present-key identifier the gate accepted through, string
    # results only, so event_id only, exact 0 or false, string
    # and numeric zero, and None or blank beside a valid
    # spelling land on their row. The old eventId spelling
    # raised KeyError and the truthiness row lookup turned 0
    # and false into an empty string that matched nothing.
    # Attempted gap fields per row, judged or not. The apply
    # contract stamps named defaults for an attempted row:
    # backfill_fields always present as a list, and
    # gapfill_rejected_fields naming every attempted field the
    # gate refused. An unbound entry therefore reads as a
    # named rejection with zero consumption, never as a
    # missing key, and never as invented consumption proof.
    attempted_by_id = {}
    for entry in (gap_answers.get("entries") or []):
        if isinstance(entry, dict) and \
                entry.get("field") in _gap_fields:
            _attempt_id = _gapfill.event_identifier(entry)
            if isinstance(_attempt_id, str):
                attempted_by_id.setdefault(
                    _attempt_id, set()).add(
                        (entry["field"], entry.get("side")))
        if _gap_entry_ok(entry):
            _entry_id = _gapfill.event_identifier(entry)
            if isinstance(_entry_id, str):
                entries_by_id.setdefault(_entry_id, []).append(entry)
    field_label = {"corners_for_against": "corners"}
    # Lane 315 Medium 6: consumed counts fixtures with a landed
    # field, and the side-level counts ride beside it in their
    # own units, never mixed into the fixture number. Joined
    # sides landed in a reader shape; consumed sides are the
    # source the reader picks. Shots and big chances join only.
    consumed_sides = {}
    joined_sides = {}
    # Lane 3452: a fixture whose expected goals already counted
    # through the cache fill above never counts a second time
    # when a gap entry lands its remaining side here.
    _xg_counted_ids = {
        _gapfill.event_identifier(row) for row in rows
        if isinstance(row, dict)
        and "xg" in (row.get("backfill_fields") or [])}
    for row in rows:
        if not isinstance(row, dict):
            continue
        _row_id = _gapfill.event_identifier(row)
        entries = (entries_by_id.get(_row_id)
                   if isinstance(_row_id, str) else None) or []
        attempted = (attempted_by_id.get(_row_id)
                     if isinstance(_row_id, str) else None) or set()
        if not entries:
            if attempted:
                if not isinstance(row.get("backfill_fields"), list):
                    row["backfill_fields"] = []
                row["gapfill_rejected_fields"] = sorted(
                    {field for field, _side in attempted})
                row["gapfill_rejected_field_sides"] = [
                    {"field": field, "side": side}
                    for field, side in sorted(
                        attempted,
                        key=lambda pair: (pair[0],
                                          str(pair[1])))]
            continue
        trace = _gapfill.apply_gapfill(row, entries, run_date=date)
        joined_fields = {t["field"] for t in trace
                         if t.get("joined",
                                  t.get("consumed",
                                        bool(t.get("written_to"))))}
        consumed_fields = {t["field"] for t in trace
                           if t.get("consumed")}
        for t in trace:
            label = field_label.get(t["field"], t["field"])
            if t.get("joined"):
                joined_sides[label] = joined_sides.get(label, 0) + 1
            if t.get("consumed"):
                consumed_sides[label] = \
                    consumed_sides.get(label, 0) + 1
        fields = row.setdefault("backfill_fields", [])
        if not isinstance(fields, list):
            fields = row["backfill_fields"] = []
        _joined_pairs = {
            (t["field"], t.get("side")) for t in trace
            if t.get("joined",
                     t.get("consumed",
                           bool(t.get("written_to"))))}
        _rejected_pairs = sorted(
            attempted - _joined_pairs,
            key=lambda pair: (pair[0], str(pair[1])))
        _rejected = sorted(
            {field for field, _side in _rejected_pairs})
        if _rejected:
            row["gapfill_rejected_fields"] = _rejected
            row["gapfill_rejected_field_sides"] = [
                {"field": field, "side": side}
                for field, side in _rejected_pairs]
        for field in sorted(joined_fields):
            label = field_label.get(field, field)
            if label not in fields:
                fields.append(label)
        for field in sorted(consumed_fields):
            label = field_label.get(field, field)
            if label not in consumed:
                continue
            if field == "corners_for_against":
                # Fixture consumption aligns with census: the
                # lambda reads both sides or neither. One
                # landed side is joined, named in joined_sides
                # and in the rejected pair for the other side,
                # never fixture consumption.
                _consumed_sides_here = {
                    t.get("side") for t in trace
                    if t["field"] == field and t.get("consumed")}
                if _consumed_sides_here != {"home", "away"}:
                    _ngr = ((row.get("enrichment") or {})
                            .get("non_goal_rates") or {})
                    try:
                        import goat_scoring as _gs
                        _readable = all(
                            _gs._ng_side_rates(
                                _ngr.get(_side), "corners",
                                _side)[0] is not None
                            for _side in ("home", "away"))
                    except Exception:
                        _readable = False
                    if not (_consumed_sides_here and _readable):
                        continue
            if label == "xg" and _row_id in _xg_counted_ids:
                continue
            consumed[label] += 1
    return {"events": rows, "consumed": consumed,
            "consumed_sides": consumed_sides,
            "joined_sides": joined_sides,
            "consumed_units": {
                "consumed": "fixtures_with_consumed_field",
                "consumed_sides": "fixture_sides",
                "joined_sides": "fixture_sides"},
            "stats": stats_result}



# ------------------------------------------------- evidence ingestion
# One apply path: cached cloud evidence enters through the same
# validator and truth gates as live answers, lands in the same
# caches, and apply_backfill_to_events is the only event writer.
# Lane B queue/parser and Lane C gap/truth modules are libraries
# this orchestrator calls; they do not write events on their own
# in the pipeline. Profile summaries without rows cannot pass the
# row-level truth gate, so they quarantine by name and corners
# statistics are never counted from market presence.

def _fold_team(name):
    return " ".join(re.sub(r"[^a-z0-9 ]", " ",
                           str(name or "").lower()).split())


def _event_for_fixture(events, fixture_text):
    parts = re.split(r"\s+vs\.?\s+", str(fixture_text or ""),
                     flags=re.I)
    if len(parts) != 2:
        return None
    import aimode_validation as val
    for event in events or []:
        if val.same_team(event.get("home"), parts[0].strip()) and \
                val.same_team(event.get("away"), parts[1].strip()):
            return event
    return None


def _side_for_team(event, team):
    import aimode_validation as val
    for side in ("home", "away"):
        if val.same_team(event.get(side), team):
            return side
    return None


def _team_named_in_key(events, key):
    folded_key = _fold_team(str(key).replace("_", " "))
    best = None
    for event in events or []:
        for side in ("home", "away"):
            team = event.get(side) or ""
            folded = _fold_team(team)
            if folded and folded in folded_key:
                if best is None or len(folded) > len(_fold_team(best)):
                    best = team
    return best


def _event_named_in_key(events, key):
    folded_key = _fold_team(str(key).replace("_", " "))
    for event in events or []:
        home = _fold_team(event.get("home"))
        away = _fold_team(event.get("away"))
        # Key forms name one or both sides, sometimes shortened.
        home_hit = home and (home in folded_key or
                             home.split()[0] in folded_key.split())
        away_hit = away and (away in folded_key or
                             away.split()[0] in folded_key.split())
        if home_hit and away_hit:
            return event
    return None


def _manifest_binding(meta, *, event_id, team, side, field, raw, query=None):
    """Bind one unit to evidence file, event, team, side and field.

    Returns (binding, error). A producer manifest, when present, must
    carry a matching entry with a valid query hash and, when stated,
    answer hash. Without one, ingest generates the binding from the
    file hash and resolved fixture identity and says so plainly.
    """
    meta = meta or {}
    answer_hash = _canonical_hash(raw)
    binding = {"file": meta.get("file"),
               "file_sha256": meta.get("file_sha256"),
               "fetched_at": meta.get("fetched_at"),
               "eventId": str(event_id or ""), "team": team,
               "side": side, "field": field,
               "answer_hash": answer_hash,
               "query": query,
               "query_hash": hashlib.sha256(
                   str(query).encode("utf-8")).hexdigest() if query else None,
               "manifest_source": "generated_at_ingest"}
    if query:
        import aimode_validation as _val
        if not isinstance(query, str) or len(query) > 2000 or _val.injection_flags(query):
            return binding, "evidence_query_instruction_text_quarantined"
    producer = meta.get("producer_manifest")
    if producer is None:
        return binding, None
    for entry in producer:
        if str(entry.get("eventId") or "") != str(event_id or ""):
            continue
        if entry.get("field") != field:
            continue
        if not entry.get("team") or _fold_team(entry["team"]) != _fold_team(team):
            continue
        if entry.get("side") != side:
            continue
        entry_query = entry.get("query")
        entry_qhash = entry.get("query_hash")
        if not isinstance(entry_query, str) or len(entry_query) > 2000:
            continue
        import aimode_validation as _val
        if _val.injection_flags(entry_query):
            continue
        if entry_qhash != hashlib.sha256(
                entry_query.encode("utf-8")).hexdigest():
            continue
        folded_query = _fold_team(entry_query)
        team_tokens = [t for t in _fold_team(team).split()
                       if t not in ("fc", "vs")]
        if team_tokens and not all(t in folded_query.split()
                                   for t in team_tokens):
            continue
        field_words = {"expected_goals": ("expected", "xg"),
                       "referee": ("referee",),
                       "injuries": ("injur", "absence", "absent")}
        if not any(w in folded_query for w in field_words.get(field, ())):
            continue
        binding["query"] = entry_query
        binding["query_hash"] = entry_qhash
        if entry.get("answer_hash") != answer_hash:
            continue
        binding["manifest_source"] = "producer"
        return binding, None
    return binding, "manifest_binding_mismatch_quarantined"


_XG_RATE_SPELLINGS = (_XG_NAME_SPELLINGS["xg_for"] +
                      _XG_NAME_SPELLINGS["xg_against"])
_XG_TOTAL_SPELLINGS = (_XG_NAME_SPELLINGS["xg_for_total"] +
                       _XG_NAME_SPELLINGS["xg_against_total"])
_XG_GENERIC_SCOPES = {"side", "fixture", "all", "team", "match"}
# Cache envelope audit keys beside the record. Any other
# stated key beside an envelope record is producer data the
# validator unwrap would ignore, so it quarantines by
# identity instead of travelling unjudged.
_XG_ENVELOPE_AUDIT_KEYS = {"record", "query", "fetched_at",
                           "binding", "acquisition"}


def _xg_row_stated(rec):
    """True when a row states rates, totals, or a wrapper.

    Presence judges every spelling, so a row stating only
    xg_for or xg_against_per_match is a candidate and a null
    first spelling never hides a numeric alternate. Totals
    spellings count too: a totals-only or lone-null row is a
    candidate whose rates derive at the boundary, never a
    silent drop. A record wrapper counts, so a wrapper with
    no outer team or rates still emits a named identity
    record instead of vanishing from the census.
    """
    return isinstance(rec, dict) and (
        any(rec.get(name) is not None
            for name in _XG_RATE_SPELLINGS + _XG_TOTAL_SPELLINGS)
        or isinstance(rec.get("record"), dict))


def _xg_producer_row(team, value, answered, flag_value=None):
    """Carry one whole stated producer row to the boundary.

    Every spelling of sample, rates, totals, basis, metric,
    season, as-of, source, and proof fields travels exactly
    as stated, so validated_xg_record judges disagreement by
    name instead of a construction pick deciding first-wins
    or dropping proof. The route key names the team; a
    stated inner team or a stated scope naming a different
    competition quarantines by identity_flag, never silently
    overwritten. Competition fills from scope only when
    absent, with scope preserved beside it. A stated flag
    carries to source_flag only when source_flag is absent.
    Stated fetched_at is preserved; otherwise the answered
    day stamps the row. The raw row stays for manifest
    binding.
    """
    row = dict(value)
    if isinstance(row.get("record"), dict):
        # The validator unwraps a record envelope and would
        # judge the inner row alone, ignoring outer stated
        # spellings. A wrapped producer row fails closed.
        row.setdefault("identity_flag",
                       "producer_record_wrapper_unjudged")
    stated_team = row.get("team")
    row["team"] = team
    if stated_team and _fold_team(str(stated_team)) != \
            _fold_team(str(team)):
        row.setdefault("identity_flag",
                       "producer_row_team_mismatch")
    scope = row.get("scope")
    competition = row.get("competition")
    if not competition and scope:
        row["competition"] = scope
    elif competition and isinstance(scope, str) and scope.strip():
        folded_scope = _fold_team(scope)
        folded_comp = _fold_team(str(competition))
        if folded_scope not in _XG_GENERIC_SCOPES and \
                folded_scope != folded_comp and \
                folded_scope not in folded_comp and \
                folded_comp not in folded_scope:
            row.setdefault(
                "identity_flag",
                "producer_scope_competition_mismatch")
    flag = flag_value if flag_value is not None else (
        row.get("flag") or row.get("note"))
    if flag and not row.get("source_flag"):
        row["source_flag"] = flag
    row.setdefault("fetched_at", answered)
    row["_raw"] = value
    return row


def ingest_evidence(events, date: str, run_dir, evidence_dir) -> dict:
    """Ingest cached cloud evidence through validator/truth gates.

    Writes the xG cache and referee/injuries detail stores that
    apply_backfill_to_events reads. Returns per-unit census
    records: gap, queried, answered, parsed, accepted, joined and
    consumed are stamped later by the apply step; quarantined and
    pending units carry named reasons here.
    """
    import aimode_validation as val
    evidence_dir = Path(evidence_dir)
    try:
        evidence_root = evidence_dir.resolve(strict=True)
    except OSError:
        evidence_root = evidence_dir.absolute()
    files = sorted(evidence_dir.glob("cloud-*.json"))
    xg_candidates, referee_rows, profile_rows, stats_rows = [], [], [], []
    pending = []
    file_records, manifest_files = [], []
    MAX_EVIDENCE_FILES, MAX_EVIDENCE_BYTES = 512, 5_000_000
    if len(files) > MAX_EVIDENCE_FILES:
        file_records.append({
            "field": "evidence", "unit_id": str(evidence_dir),
            "answered": 0, "accepted": 0, "still_missing": 1,
            "still_missing_reason": "evidence_file_count_bound_exceeded_%d" % len(files)})
        files = files[:MAX_EVIDENCE_FILES]
    _prev = {"meta": None, "xg": 0, "ref": 0}
    def _tag_previous():
        meta = _prev["meta"]
        if not meta:
            return
        for rec in xg_candidates[_prev["xg"]:]:
            if isinstance(rec, dict):
                rec["_evidence"] = dict(meta)
        for index in range(_prev["ref"], len(referee_rows)):
            row = referee_rows[index]
            if isinstance(row, tuple):
                referee_rows[index] = [row[0], row[1], row[2], dict(meta)]
    for path in files:
        _tag_previous()
        _prev = {"meta": None, "xg": len(xg_candidates),
                 "ref": len(referee_rows)}
        def _file_quarantine(reason):
            file_records.append({
                "field": "evidence", "unit_id": path.name,
                "answered": 1, "accepted": 0, "still_missing": 1,
                "still_missing_reason": reason})
            manifest_files.append({"file": path.name, "status": "quarantined",
                                   "reason": reason})
        try:
            resolved = path.resolve(strict=True)
            _st = path.stat()
            size = _st.st_size
            if not _stat.S_ISREG(_st.st_mode):
                _file_quarantine("evidence_not_regular_file_quarantined")
                continue
        except OSError as exc:
            _file_quarantine("evidence_unreadable_%s" % type(exc).__name__)
            continue
        if evidence_root not in resolved.parents:
            _file_quarantine("evidence_symlink_escape_quarantined")
            continue
        if size > MAX_EVIDENCE_BYTES:
            _file_quarantine("evidence_oversized_%d_bytes_quarantined" % size)
            continue
        try:
            raw_bytes = path.read_bytes()
            def _no_dupes(pairs):
                obj = {}
                for k, v in pairs:
                    if k in obj:
                        raise ValueError("duplicate_json_key")
                    obj[k] = v
                return obj
            data = json.loads(raw_bytes.decode("utf-8"),
                              object_pairs_hook=_no_dupes)
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            _file_quarantine("malformed_evidence_json_%s" % type(exc).__name__)
            continue
        if not isinstance(data, dict):
            _file_quarantine("malformed_evidence_not_object")
            continue
        answered_raw = (data.get("answered_wat") or data.get("fetched_at")
                        or data.get("answered_at")
                        or data.get("generated_at"))
        if not answered_raw:
            # Cache envelopes carry the stamp per record.
            _stamps = [str(v.get("fetched_at") or "")[:10]
                       for v in data.values()
                       if isinstance(v, dict) and v.get("fetched_at")]
            answered_raw = max(_stamps) if _stamps else None
        answered_text = str(answered_raw or "").strip()
        answered = answered_text[:10]
        try:
            # Cloud batches stamp "2026-12-24 13:38-13:40" (West
            # Africa Time range) or an ISO time. Both name the same
            # answered day; anything else stays quarantined.
            if not re.fullmatch(
                    r"\d{4}-\d{2}-\d{2}"
                    r"(?:[ T]\d{2}:\d{2}(?::\d{2})?"
                    r"(?:-\d{2}:\d{2})?"
                    r"(?:\s*(?:WAT|UTC|GMT|Z|[+-]\d{2}:?\d{2}))?)?",
                    answered_text):
                raise ValueError("bad_freshness_format")
            answered_day = datetime.strptime(answered, "%Y-%m-%d").date()
            run_day = datetime.strptime(str(date)[:10], "%Y-%m-%d").date()
            age_days = (run_day - answered_day).days
        except ValueError:
            age_days = None
        if age_days is None or age_days < 0 or age_days > 14:
            _file_quarantine(
                "evidence_freshness_missing_or_stale_quarantined")
            continue
        producer_manifest = data.get("manifest")
        if producer_manifest is not None and (
                not isinstance(producer_manifest, list) or
                any(not isinstance(e, dict) for e in producer_manifest) or
                len(producer_manifest) > 1000):
            _file_quarantine("evidence_manifest_malformed_quarantined")
            continue
        meta = {"file": path.name,
                "file_sha256": hashlib.sha256(raw_bytes).hexdigest(),
                "fetched_at": answered,
                "answered_text": answered_text,
                "producer_manifest": producer_manifest}
        _prev["meta"] = meta
        manifest_files.append({"file": path.name,
                               "file_sha256": meta["file_sha256"],
                               "fetched_at": answered, "status": "read",
                               "producer_manifest": producer_manifest is not None})
        # cache envelopes: {key: {record, fetched_at, query}}
        for key, envelope in data.items():
            if isinstance(envelope, dict) and isinstance(
                    envelope.get("record"), dict):
                if "_xg_" in key.lower() and _xg_row_stated(
                        envelope) and _team_named_in_key(
                        events, key):
                    # The Q-key route below owns this unit and
                    # emits it once with the route team bound.
                    # Counting the envelope route too would
                    # double the census unit as a duplicate.
                    continue
                rec = dict(envelope["record"])
                # The whole envelope is judged. Any key beside
                # the record outside the audit set, null or
                # stated, a nested record wrapper, a spoofed
                # acquisition value, or an audit value that
                # conflicts with the inner record fails closed
                # by identity. The one lawful acquisition
                # shape is the exact ai_mode value the producer
                # writes beside record, fetched_at, and query.
                _audit_conflict = False
                for _audit_key in ("query", "binding"):
                    if envelope.get(_audit_key) is not None and \
                            rec.get(_audit_key) is not None and \
                            envelope[_audit_key] != rec[_audit_key]:
                        _audit_conflict = True
                if envelope.get("fetched_at") and \
                        rec.get("fetched_at"):
                    _outer_stamp = _parse_fetched_stamp(
                        envelope["fetched_at"])
                    _inner_stamp = _parse_fetched_stamp(
                        rec["fetched_at"])
                    # Exact instant agreement, fractional
                    # seconds included. A date beside an
                    # instant is a precision conflict, never
                    # same-day agreement.
                    if _outer_stamp is None or \
                            _inner_stamp is None or \
                            ((_outer_stamp[1] is None) !=
                             (_inner_stamp[1] is None)) or \
                            (_outer_stamp[1] != _inner_stamp[1]
                             if _outer_stamp[1] is not None
                             else _outer_stamp[0]
                             != _inner_stamp[0]):
                        _audit_conflict = True
                if any(name not in _XG_ENVELOPE_AUDIT_KEYS
                       for name in envelope) or \
                        isinstance(rec.get("record"), dict) or \
                        ("acquisition" in envelope and
                         envelope.get("acquisition") != "ai_mode") or \
                        _audit_conflict:
                    rec.setdefault(
                        "identity_flag",
                        "producer_record_wrapper_unjudged")
                rec["_raw"] = envelope["record"]
                if envelope.get("query"):
                    rec.setdefault("query", envelope["query"])
                if envelope.get("binding"):
                    rec.setdefault("binding", envelope["binding"])
                if not rec.get("fetched_at"):
                    _outer_stamp = _parse_fetched_stamp(
                        envelope.get("fetched_at"))
                    rec["fetched_at"] = (
                        _outer_stamp[2] if _outer_stamp
                        else envelope.get("fetched_at")
                        or answered)
                xg_candidates.append(rec)
        for fixture in (data.get("fixtures") if isinstance(data.get("fixtures"), list) else []):
            if not isinstance(fixture, dict):
                continue
            event = _event_for_fixture(events, fixture.get("fixture"))
            fixture_rows = []
            for list_key in ("xg", "teams"):
                stated_list = fixture.get(list_key)
                if isinstance(stated_list, list):
                    fixture_rows.extend(stated_list)
            for rec in fixture_rows:
                if _xg_row_stated(rec):
                    row = dict(rec)
                    if isinstance(row.get("record"), dict):
                        row.setdefault(
                            "identity_flag",
                            "producer_record_wrapper_unjudged")
                    row["_raw"] = rec
                    if fixture.get("query"):
                        row.setdefault("query", fixture["query"])
                    _stated_flag = row.get("flag") or row.get("note")
                    if _stated_flag and not row.get("source_flag"):
                        row["source_flag"] = _stated_flag
                    row.setdefault("fetched_at", answered)
                    if fixture.get("identity_flag"):
                        row.setdefault("identity_flag",
                                       fixture["identity_flag"])
                    xg_candidates.append(row)
            if fixture.get("xg_conflict"):
                profile_rows.append({
                    "field": "expected_goals", "unit_id":
                    fixture.get("fixture"), "answered": 1,
                    "accepted": 0, "still_missing": 2,
                    "still_missing_reason":
                    "duplicate_conflict_quarantined:present_%s"
                    % _stated_text_shape(fixture["xg_conflict"])})
            if any(k in fixture for k in
                   ("referee", "home_out", "away_out", "absences")):
                referee_rows.append((event, fixture, answered))
            for profile in fixture.get("profiles") or []:
                if isinstance(profile, dict):
                    profile_rows.append(_profile_record(
                        event, profile, fixture))
        xg_dict = data.get("xg")
        if isinstance(xg_dict, dict):
            for team, value in xg_dict.items():
                if isinstance(value, (list, tuple)) and len(value) >= 3:
                    xg_candidates.append({
                        "team": team, "xgf": value[0], "xga": value[1],
                        "n": value[2], "fetched_at": answered})
                elif isinstance(value, dict):
                    # Whole stated row: every spelling and proof
                    # field reaches the boundary judgement.
                    xg_candidates.append(_xg_producer_row(
                        team, value, answered))
        if isinstance(data.get("profiles"), list):
            for profile in data["profiles"]:
                if isinstance(profile, dict):
                    if profile.get("status") and not profile.get(
                            "summary"):
                        pending.append("%s profile: %s" % (
                            profile.get("team"),
                            profile.get("status")))
                    else:
                        profile_rows.append(_profile_record(
                            None, profile, {}))
        # Q-numbered keys: Q006_xg_khaitan, Q008_profile_..._summary,
        # Q005_referee_khaitan_tadhamon. Team identity is matched
        # against acquired event sides, never guessed from the key.
        for key, value in data.items():
            if not isinstance(value, dict):
                continue
            lowered = key.lower()
            if "_xg_" in lowered and _xg_row_stated(value):
                team = _team_named_in_key(events, key)
                if team:
                    # Whole stated row, as the xg dict route.
                    # A note still flags the row when no xg_for
                    # is stated, the prior producer meaning.
                    xg_candidates.append(_xg_producer_row(
                        team, value, answered,
                        flag_value=value.get("flag") or
                        value.get("note")))
            elif "_profile_" in lowered:
                team = _team_named_in_key(events, key)
                profile_rows.append(_profile_record(
                    None, {"team": team or key, "summary": value},
                    {}))
            elif "_referee_" in lowered:
                event = _event_named_in_key(events, key)
                if event is not None:
                    referee_rows.append((event, {
                        "fixture": "%s vs %s" % (event.get("home"),
                                                 event.get("away")),
                        "referee": value.get("name") or
                        value.get("referee"),
                        "absences": "none publicly reported"
                        if "none publicly reported" in str(
                            value.get("note") or "") else None},
                        answered))
        if isinstance(data.get("referee"), dict):
            for key, value in data["referee"].items():
                event = _event_named_in_key(events, key)
                if event is None:
                    continue
                fixture = {"fixture": "%s vs %s" % (
                    event.get("home"), event.get("away")),
                    "referee": None}
                if isinstance(value, dict) and value.get("name"):
                    # Season average with its sample travels; career
                    # and last-ten scopes stay named in scope text.
                    fixture.update({
                        "referee": value["name"],
                        "yellow_avg": value.get("season_avg"),
                        "yellow_sample": value.get(
                            "season_matches"),
                        "yellow_scope":
                        "current season %s over %s matches; "
                        "career %s over %s; last ten %s" % (
                            value.get("season_avg"),
                            value.get("season_matches"),
                            value.get("career_yellow_avg"),
                            value.get("career_matches"),
                            value.get("last10_avg"))})
                referee_rows.append((event, fixture, answered))
        for key, value in data.items():
            if key.startswith("injuries_") and isinstance(
                    value, list):
                team = _team_named_in_key(events, key)
                for event in events or []:
                    side = _side_for_team(event, team) if team else None
                    if side:
                        fixture = {"fixture": "%s vs %s" % (
                            event.get("home"), event.get("away")),
                            "referee": None,
                            side + "_out": value}
                        referee_rows.append((event, fixture, answered))
                        break
        for item in data.get("pending_captcha_route") or []:
            pending.append(str(item))
        if isinstance(data.get("profiles"), dict):
            for team, summary in data["profiles"].items():
                profile_rows.append(_profile_record(
                    None, {"team": team, "summary": summary}, {}))
        for team_row in (data.get("teams") if isinstance(data.get("teams"), list) else []):
            if isinstance(team_row, dict) and team_row.get("rows"):
                stats_rows.append(team_row)
            elif _xg_row_stated(team_row):
                row = dict(team_row)
                if isinstance(row.get("record"), dict):
                    row.setdefault(
                        "identity_flag",
                        "producer_record_wrapper_unjudged")
                _stated_flag = row.get("flag") or row.get("note")
                if _stated_flag and not row.get("source_flag"):
                    row["source_flag"] = _stated_flag
                row.setdefault("fetched_at", answered)
                row["_raw"] = team_row
                xg_candidates.append(row)
        if data.get("rows") and data.get("team"):
            stats_rows.append({"team": data["team"],
                               "rows": data["rows"]})
        for item in data.get("remaining") or []:
            pending.append(str(item))
        if data.get("status") == "quarantine_date_conflict":
            profile_rows.append({
                "field": "recent_results",
                "unit_id": data.get("query") or path.name,
                "answered": 1, "accepted": 0, "still_missing": 1,
                "still_missing_reason":
                "quarantine_date_conflict:present_%s"
                % _stated_text_shape(data.get("note"))})
    _tag_previous()
    records = list(file_records)
    manifest_entries = []
    # --- expected goals: dedupe, conflict quarantine, validate
    by_team = {}
    for _candidate_index, rec in enumerate(xg_candidates):
        team = rec.get("team") or ""
        if not team and isinstance(rec.get("record"), dict):
            # A wrapper with no outer team is still one census
            # unit. The inner team names the unit for grouping
            # only; the identity flag already set on the row
            # quarantines it at validation, and an unnamed
            # wrapper groups alone so it emits a named identity
            # record instead of dropping silently.
            team = rec["record"].get("team") or ""
            if team:
                rec.setdefault("team", team)
        if team:
            by_team.setdefault(_fold_team(team), []).append(rec)
        else:
            # A stated row with no team is still one census
            # unit, grouped alone and named at judgement,
            # never dropped by shape.
            by_team.setdefault(
                "__missing_team_%d" % _candidate_index,
                []).append(rec)
    root = cache_root(run_dir)
    cache_path = root / "xg" / "ai_mode_xg.json"
    table = load_json(cache_path, {})
    accepted_xg = {}
    for folded, group in sorted(by_team.items()):
        # Presence and duplicate judgement read every rate
        # spelling through the canonical map, so a null first
        # spelling hides no numeric alternate and an alternate
        # spelling candidate is never read as a null answer.
        # A candidate whose own spellings conflict maps to no
        # pair; alone it reaches validation, which names the
        # conflict, and beside a stated pair it quarantines
        # here with the map reason names carried, no values.
        numeric = [r for r in group if _xg_row_stated(r)]
        # Duplicate judgement compares stated sides by numeric
        # value, never by repr: integer 2 beside float 2.0 is
        # the same figure. A partial candidate stating one
        # side beside a full candidate agrees when its stated
        # side matches and conflicts only when that side
        # differs, so an agreeing partial never quarantines
        # both into a sticky cache entry. An unjudged, flagged,
        # or invalid-spelling candidate beside a stated pair
        # still conflicts by name.
        pairs = []
        mapped_by_id = {}
        map_reason_names = []
        duplicate_conflict = False
        for rec in numeric:
            mapped, map_reasons, _unavailable = \
                canonical_xg_names(rec)
            # Effective pair: stated rate, or lawful total
            # divided by sample where the rate is unstated or
            # lone null. Duplicate judgement compares the
            # figure each candidate would actually carry, so
            # totals and partial-plus-total candidates cannot
            # hide behind an empty stated pair. Magnitude is
            # bounded before conversion, so a huge integer
            # refuses by name instead of overflowing.
            _sample = _safe_finite_float(
                mapped["matches"], 100000.0)
            _invalid = []
            if mapped["matches"] is not None and _sample is None:
                _invalid.append("matches_out_of_bounds")
            _effective = []
            for _rate, _total in (
                    ("xg_for", "xg_for_total"),
                    ("xg_against", "xg_against_total")):
                _rate_value = _safe_finite_float(mapped[_rate])
                if mapped[_rate] is not None and \
                        _rate_value is None:
                    _invalid.append("%s_out_of_bounds" % _rate)
                if _rate_value is not None:
                    _effective.append(_rate_value)
                    continue
                _total_value = _safe_finite_float(
                    mapped[_total], 1000000.0)
                if mapped[_total] is not None and \
                        _total_value is None:
                    _invalid.append("%s_out_of_bounds" % _total)
                _bad_spelling = any(
                    reason == "xg_name_conflict" or
                    reason.endswith("_not_numeric")
                    for reason in map_reasons)
                if mapped[_rate] is None and \
                        _total_value is not None and \
                        _sample is not None and _sample > 0 and \
                        not _bad_spelling:
                    _effective.append(_total_value / _sample)
                else:
                    _effective.append(None)
            pair = tuple(_effective)
            for name in list(map_reasons) + _invalid:
                if name not in map_reason_names:
                    map_reason_names.append(name)
            mapped_by_id[id(rec)] = (
                mapped, pair, map_reasons, _invalid)
            if pair[0] is not None or pair[1] is not None:
                pairs.append(pair)
        for _side_index in (0, 1):
            _stated_side = [pair[_side_index] for pair in pairs
                            if pair[_side_index] is not None]
            if _stated_side and \
                    max(_stated_side) - min(_stated_side) > 1e-9:
                duplicate_conflict = True
        if pairs and len(numeric) > 1:
            for rec in numeric:
                _mapped, _pair, _reasons, _invalid = \
                    mapped_by_id[id(rec)]
                _bad = bool(_invalid) or any(
                    reason == "xg_name_conflict" or
                    reason.endswith("_not_numeric")
                    for reason in _reasons)
                _flagged = any(rec.get(flag) for flag in (
                    "identity_flag", "source_flag", "matches_flag",
                    "conflict", "xg_conflict"))
                _unjudged = _pair == (None, None) and \
                    bool(_reasons or _invalid)
                if _bad or _flagged or _unjudged:
                    # A lone candidate reaches validation and is
                    # named there. Beside a stated pair it
                    # conflicts, unless it is itself the only
                    # stated pair and validation will name it.
                    if len(pairs) > 1 or _pair == (None, None):
                        duplicate_conflict = True
        team = (numeric or group)[0].get("team")
        matches = []
        for candidate_event in events or []:
            found_side = _side_for_team(candidate_event, team)
            if found_side:
                matches.append((candidate_event, found_side))
        bound_ids = {str((r.get("_evidence") or {}).get("eventId") or
                         r.get("eventId") or "") for r in group}
        bound_ids.discard("")
        if bound_ids:
            matches = [m for m in matches
                       if str(m[0].get("eventId") or "") in bound_ids]
        event, side = matches[0] if len(matches) == 1 else (None, None)
        ambiguous = len(matches) > 1
        base = {"field": "expected_goals", "denominator_type": "teams",
                "unit_id": team, "team": team,
                "eventId": str(event.get("eventId") or "")
                if event else None,
                "gap_before": 1, "queried": 1, "answered": 1,
                "parsed": 1}
        if duplicate_conflict:
            # Names and count only; conflicting values are
            # never echoed into the record or the cache.
            reason = ("conflicting_duplicate_answers_quarantined"
                      " candidates=%d" % len(numeric))
            if map_reason_names:
                reason += " " + "; ".join(map_reason_names)
            records.append(dict(base, accepted=0, still_missing=1,
                                still_missing_reason=reason))
            if event is not None:
                table[_fold_team(event.get(side))] = {
                    "status": "quarantined",
                    "quarantine_reasons": [reason],
                    "team": event.get(side),
                    "conflict_candidates": len(numeric)}
            continue
        if not numeric:
            records.append(dict(base, accepted=0, still_missing=1,
                                still_missing_reason=
                                "expected_goals_not_publicly_"
                                "available_null_answer"))
            continue
        def _candidate_complete(rec):
            _mapped, _pair, _reasons, _invalid = \
                mapped_by_id[id(rec)]
            return _pair[0] is not None and _pair[1] is not None
        # Prefer a complete or totals-derivable candidate
        # carrying source and sample metadata. An agreeing
        # partial beside a complete candidate was judged at
        # dedupe and does not enter the validation loop, where
        # its missing side would quarantine the full figure.
        numeric.sort(key=lambda r: (
            _candidate_complete(r),
            bool(r.get("source_urls") or r.get("source")),
            bool(r.get("competition")), bool(
                r.get("n") or r.get("matches") or
                r.get("matches_sample"))),
            reverse=True)
        _complete_candidates = [r for r in numeric
                                if _candidate_complete(r)]
        if event is None:
            records.append(dict(base, accepted=0, still_missing=1,
                                still_missing_reason=
                                "team_missing_identity_quarantine"
                                if not team else
                                "ambiguous_team_event_binding_quarantine"
                                if ambiguous else
                                "team_not_matched_to_acquired_"
                                "fixture_identity_quarantine"))
            continue
        _existing_found = oracle_tool("xg_funnel").find_record(
            table, event.get(side))
        _existing_rec = _existing_found[1] if _existing_found else {}
        if isinstance(_existing_rec, dict) and \
                _existing_rec.get("status") == "quarantined" and any(
                    "conflict" in str(r) for r in
                    _existing_rec.get("quarantine_reasons") or []):
            records.append(dict(base, accepted=0, still_missing=1,
                                still_missing_reason=
                                "conflicting_cache_quarantine_sticky"))
            continue
        payload, why, binding = None, [], None
        # Every duplicate candidate is judged, complete or
        # partial. A partial beside a complete candidate is
        # exempt only from its missing side; its competition,
        # season, source, sample, fetched stamp, and flags
        # must still pass. Accepted payload cores are compared
        # across candidates, so route order and provenance
        # sets never decide between different figures, samples,
        # or as-of dates.
        _judged_payloads = []
        _judgement_failures = []
        _partial_missing = []
        for rec in numeric:
            raw = rec.get("_raw") or {k: v for k, v in rec.items()
                                      if not k.startswith("_")}
            _binding, bind_error = _manifest_binding(
                rec.get("_evidence"), event_id=event.get("eventId"),
                team=event.get(side), side=side,
                field="expected_goals", raw=raw,
                query=rec.get("query"))
            if bind_error:
                _judgement_failures.append(bind_error)
                binding = _binding
                continue
            # A stated binding is judged against the resolved
            # fixture on every route, envelope binding with no
            # inner binding included. Naming another event,
            # team, or side quarantines by identity; the
            # generated binding never silently replaces a
            # stated one that disagrees.
            _stated_binding = rec.get("binding")
            if _stated_binding is not None:
                _binding_event = (
                    _stated_binding.get("eventId")
                    if isinstance(_stated_binding, dict) else None)
                if _binding_event is None and isinstance(
                        _stated_binding, dict):
                    _binding_event = _stated_binding.get("event_id")
                _binding_bad = not isinstance(
                    _stated_binding, dict) or (
                    _binding_event is not None and
                    str(_binding_event) !=
                    str(event.get("eventId") or "")) or (
                    isinstance(_stated_binding, dict) and
                    _stated_binding.get("team") is not None and
                    _fold_team(str(_stated_binding["team"])) !=
                    _fold_team(str(event.get(side) or ""))) or (
                    isinstance(_stated_binding, dict) and
                    _stated_binding.get("side") is not None and
                    _stated_binding["side"] != side)
                if _binding_bad:
                    _judgement_failures.append(
                        "identity_flag:binding_mismatch")
                    binding = _binding
                    continue
            exp_comp, exp_season = _expected_xg_scope(
                event, side, date, rec.get("competition"))
            clean = {k: v for k, v in rec.items()
                     if not k.startswith("_")}
            _generation = ((rec.get("_evidence") or {}).get(
                "answered_text") or
                (rec.get("_evidence") or {}).get("fetched_at")
                or date)
            _payload, _why = validated_xg_record(
                clean, event.get(side),
                kickoff=_kickoff_utc(event, date),
                generation=_generation,
                **dict(_xg_validation_context(event, side),
                       competition=exp_comp or _xg_validation_context(
                           event, side).get("competition"),
                       season=exp_season or _xg_validation_context(
                           event, side).get("season")))
            if _payload:
                _judged_payloads.append((_payload, _binding))
                continue
            if len(numeric) > 1 and not _candidate_complete(rec):
                _partial_missing.extend(
                    reason for reason in _why
                    if reason in ("xg_for_missing",
                                  "xg_against_missing"))
                _why = [reason for reason in _why
                        if reason not in ("xg_for_missing",
                                          "xg_against_missing")]
                if not _why:
                    # Exempt only from its missing side. Stated
                    # sample and as-of agree with the complete
                    # payload core under the same rule a total
                    # partial meets as a complete candidate, so
                    # shape never changes the agreement rule.
                    # An unstated as-of stays exempt: validation
                    # already bounded the fetched stamp it
                    # would read as the data date.
                    _core = (_judged_payloads[0][0]
                             if _judged_payloads else None)
                    _partial_sample = mapped_by_id[
                        id(rec)][0]["matches"]
                    _partial_as_of = (rec.get("as_of") or
                                      rec.get("data_as_of"))
                    if _core is not None and (
                            (_partial_sample is not None and
                             _safe_finite_float(
                                 _partial_sample, 100000.0) !=
                             _safe_finite_float(
                                 _core.get("n"), 100000.0)) or
                            (_partial_as_of is not None and
                             str(_partial_as_of)[:10] !=
                             str(_core.get("as_of") or "")[:10])):
                        _judgement_failures.append(
                            "conflicting_duplicate_payload_"
                            "quarantined")
                        binding = _binding
                    continue
            _judgement_failures.extend(_why)
            binding = _binding
        if _judgement_failures:
            why = list(dict.fromkeys(_judgement_failures))
            payload = None
        elif _judged_payloads:
            def _payload_core(item):
                # Totals presence is shape, not figure: a rates
                # candidate beside an agreeing totals candidate
                # carries the same effective pair, already
                # compared above with tolerance.
                return (item.get("competition"), item.get("season"),
                        item.get("as_of"), item.get("n"))
            _first = _judged_payloads[0][0]
            _payload_conflict = any(
                _payload_core(other) != _payload_core(_first) or
                abs(other["xgf"] - _first["xgf"]) > 1e-9 or
                abs(other["xga"] - _first["xga"]) > 1e-9
                for other, _b in _judged_payloads[1:])
            if _payload_conflict:
                why = ["conflicting_duplicate_payload_quarantined"]
                payload = None
                binding = _judged_payloads[0][1]
            else:
                payload, binding = _judged_payloads[0]
        else:
            why = list(dict.fromkeys(_partial_missing)) or \
                ["validator_quarantine_no_candidate"]
        if binding:
            manifest_entries.append(dict(
                binding, status="accepted" if payload else "quarantined",
                reasons=[] if payload else why))
        if not payload:
            records.append(dict(base, accepted=0, still_missing=1,
                                still_missing_reason=
                                "validator_quarantine: " +
                                "; ".join(why)))
            table[_fold_team(event.get(side))] = {
                "status": "quarantined", "quarantine_reasons": why,
                "team": event.get(side)}
            continue
        key = _fold_team(event.get(side))
        found_existing = oracle_tool("xg_funnel").find_record(
            table, event.get(side))
        if found_existing:
            key, existing = found_existing[0], found_existing[1]
        else:
            existing = table.get(key)
        if isinstance(existing, dict) and existing.get("xgf") is not None \
                and existing.get("status") != "quarantined" and \
                (existing.get("xgf"), existing.get("xga")) != \
                (payload["xgf"], payload["xga"]):
            reason = "conflicting_existing_cache_quarantined"
            table[key] = {
                "status": "quarantined", "quarantine_reasons": [reason],
                "team": event.get(side),
                # Names and count only. Conflicting value sets
                # are never written into the cache conflict
                # block, matching the duplicate quarantine.
                "conflict_candidates": 2,
                "conflict": {"existing_present": True,
                             "new_present": True}}
            records.append(dict(base, accepted=0, still_missing=1,
                                still_missing_reason=reason))
            if manifest_entries:
                manifest_entries[-1]["status"] = "quarantined"
                manifest_entries[-1]["reasons"] = [reason]
            continue
        table[key] = dict(payload, src=SOURCE_XG,
                          fetched_at=payload.get("fetched_at")
                          or utc_now_iso(),
                          binding=binding)
        accepted_xg[key] = payload
        records.append(dict(base, accepted=1, value=payload["xgf"],
                            provenance={"competition":
                                        payload["competition"],
                                        "as_of": payload["as_of"]}))
    write_json_atomic(cache_path, table)
    # --- referee and injuries detail stores
    ref_path = root / "aimode" / ("referee_%s.json" % date)
    inj_path = root / "aimode" / ("injuries_%s.json" % date)
    ref_detail = load_json(ref_path, {"entries": []})
    inj_detail = load_json(inj_path, {"entries": []})
    ref_by_id = {str(r.get("eventId")): r for r in
                 ref_detail.get("entries") or []
                 if isinstance(r, dict) and r.get("eventId")}
    inj_by_id = {str(r.get("eventId")): r for r in
                 inj_detail.get("entries") or []
                 if isinstance(r, dict) and r.get("eventId")}
    seen_referee_rows = set()
    referee_quarantined = set()
    unique_referee_rows = []
    for row in referee_rows:
        event, fixture, answered = row[0], row[1], row[2]
        meta = row[3] if len(row) > 3 else {}
        if not isinstance(fixture, dict):
            continue
        marker = (str((event or {}).get("eventId") or fixture.get("fixture")),
                  _canonical_hash(fixture))
        if marker in seen_referee_rows:
            continue
        seen_referee_rows.add(marker)
        unique_referee_rows.append((event, fixture, answered, meta))
    for event, fixture, answered, meta in unique_referee_rows:
        if event is None:
            records.append({
                "field": "referee", "unit_id": fixture.get("fixture"),
                "answered": 1, "accepted": 0, "still_missing": 1,
                "still_missing_reason": "fixture_not_matched_to_acquired_list"})
            continue
        eid = str(event.get("eventId") or "")
        # Referee: strict name, numeric average and sample, bounded scope.
        raw_name = fixture.get("referee")
        not_announced = isinstance(raw_name, str) and (
            "not publicly announced" in raw_name.lower() or
            raw_name.strip().lower() in ("unknown", "none", ""))
        name = None if not_announced else _plain_name(raw_name)
        avg = fixture.get("yellow_avg")
        sample = fixture.get("yellow_sample")
        scope = fixture.get("yellow_scope")
        ref_errors = []
        if raw_name is not None and not not_announced and name is None:
            ref_errors.append("referee_name_invalid_or_instruction_text")
        if avg is not None and (isinstance(avg, bool) or
                not isinstance(avg, (int, float)) or not 0 <= avg <= 10):
            ref_errors.append("referee_cards_avg_invalid_type_or_bounds")
        if sample is not None and (isinstance(sample, bool) or
                not isinstance(sample, int) or not 1 <= sample <= 1000):
            ref_errors.append("referee_cards_sample_invalid_type_or_bounds")
        if scope is not None and (not isinstance(scope, str) or
                len(scope) > 300 or "<" in scope or ">" in scope or
                val.injection_flags(scope)):
            ref_errors.append("referee_cards_scope_invalid_or_instruction_text")
        if avg is None and fixture.get("yellow_avg_text") and not ref_errors:
            text = fixture["yellow_avg_text"]
            match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(?:-|to)\s*(\d+(?:\.\d+)?)\s*", str(text))
            if match:
                avg = None
                scope = ("range %s not consumed as an average, "
                         "sample not stated" % text)
            else:
                ref_errors.append("referee_cards_avg_text_unparseable")
        binding, bind_error = _manifest_binding(
            meta, event_id=eid,
            team="%s vs %s" % (event.get("home"), event.get("away")),
            side="fixture", field="referee",
            raw=fixture, query=fixture.get("query"))
        if bind_error:
            ref_errors.append(bind_error)
        if name and not ref_errors:
            existing = ref_by_id.get(eid) or {}
            if existing.get("status") == "quarantined":
                records.append({"field": "referee", "eventId": eid,
                    "unit_id": eid, "gap_before": 1, "queried": 1,
                    "answered": 1, "parsed": 1, "accepted": 0,
                    "still_missing": 1,
                    "still_missing_reason": "conflicting_referee_answers_quarantined"})
                manifest_entries.append(dict(binding, status="quarantined",
                    reasons=["conflicting_referee_answers_quarantined"]))
            elif existing.get("status") == "found" and (
                    existing.get("referee") != name or
                    (avg is not None and existing.get("cards_avg") is not None
                     and existing.get("cards_avg") != avg) or
                    (sample is not None and existing.get("cards_sample") is not None
                     and existing.get("cards_sample") != sample)):
                ref_by_id[eid] = {"eventId": eid, "status": "quarantined",
                    "quarantine_reasons": ["conflicting_referee_answers_quarantined"],
                    "conflict": {"existing": existing,
                                 "new": {"referee": name, "cards_avg": avg,
                                         "cards_sample": sample,
                                         "binding": binding}}}
                records.append({"field": "referee", "eventId": eid,
                    "unit_id": eid, "gap_before": 1, "queried": 1,
                    "answered": 1, "parsed": 1, "accepted": 0,
                    "still_missing": 1,
                    "still_missing_reason": "conflicting_referee_answers_quarantined"})
                manifest_entries.append(dict(binding, status="quarantined",
                    reasons=["conflicting_referee_answers_quarantined"]))
            else:
                ref_by_id[eid] = {"eventId": eid, "status": "found",
                    "referee": name, "cards_avg": avg,
                    "cards_sample": sample, "cards_scope": scope,
                    "binding": binding}
                records.append({"field": "referee", "eventId": eid,
                    "unit_id": eid, "gap_before": 1, "queried": 1,
                    "answered": 1, "parsed": 1, "accepted": 1, "value": name})
                manifest_entries.append(dict(binding, status="accepted", reasons=[]))
        else:
            reason = ("; ".join(ref_errors) if ref_errors else
                      "referee_not_publicly_announced")
            if ref_errors:
                _old = ref_by_id.get(eid)
                if _old and _old.get("status") != "quarantined":
                    ref_by_id[eid] = {"eventId": eid, "status": "quarantined",
                        "quarantine_reasons": ref_errors,
                        "conflict": {"existing": _old, "new_status": "invalid"}}
            records.append({"field": "referee", "eventId": eid,
                "unit_id": eid, "gap_before": 1, "queried": 1,
                "answered": 1, "parsed": 1, "accepted": 0,
                "still_missing": 1, "still_missing_reason": reason})
            manifest_entries.append(dict(binding, status="quarantined",
                                         reasons=[reason]))
        # Injuries: strict lists, doubtful separate, conflict quarantine.
        home_out, ok_home = _plain_name_list(fixture.get("home_out"))
        away_out, ok_away = _plain_name_list(fixture.get("away_out"))
        home_doubt, ok_hd = _plain_name_list(fixture.get("home_doubtful"))
        away_doubt, ok_ad = _plain_name_list(fixture.get("away_doubtful"))
        inj_errors = []
        if not (ok_home and ok_away and ok_hd and ok_ad):
            inj_errors.append("injuries_list_invalid_type_or_instruction_text")
        for note_key in ("absences", "home_note", "away_note", "note"):
            note = fixture.get(note_key)
            if isinstance(note, str) and (len(note) > 500 or
                    "<" in note or ">" in note or val.injection_flags(note)):
                inj_errors.append("injuries_note_instruction_text")
            elif note is not None and not isinstance(note, (str, dict)):
                inj_errors.append("injuries_note_invalid_type")
        binding, bind_error = _manifest_binding(
            meta, event_id=eid,
            team="%s vs %s" % (event.get("home"), event.get("away")),
            side="fixture", field="injuries",
            raw=fixture, query=fixture.get("query"))
        if bind_error:
            inj_errors.append(bind_error)
        # Identity-suspicious absence names quarantine by name only;
        # the remaining listed names still travel. Doubtful stays
        # separate from confirmed out.
        def _suspicious_names(value):
            if isinstance(value, str):
                return [value]
            return [str(x) for x in (value or [])]
        suspicious = {str(x) for key in (
            "suspicious_injuries", "quarantined_injuries",
            "identity_suspicious_injuries")
            for x in _suspicious_names(fixture.get(key))}
        quarantined_names = sorted(
            (set(home_out) | set(away_out) | set(home_doubt)
             | set(away_doubt)) & suspicious)
        quarantine_reason = None
        if quarantined_names:
            home_out = [x for x in home_out
                        if x not in quarantined_names]
            away_out = [x for x in away_out
                        if x not in quarantined_names]
            home_doubt = [x for x in home_doubt
                          if x not in quarantined_names]
            away_doubt = [x for x in away_doubt
                          if x not in quarantined_names]
            quarantine_reason = (
                "identity_quarantine: suspicious absence identity "
                "not consumed: " + ", ".join(quarantined_names))
        absences = fixture.get("absences")
        none_reported = bool(
            (isinstance(absences, str) and "none" in absences.lower())
            or (isinstance(absences, dict) and absences and all(
                isinstance(v, str) and "none" in v.lower()
                for v in absences.values()))
            or "none" in str(fixture.get("home_note") or "").lower()
            or "none" in str(fixture.get("away_note") or "").lower())
        unknown = "unknown" in str(fixture.get("note") or "").lower()
        if inj_errors:
            status = "quarantined"
        elif home_out or away_out:
            status = "found"
        elif none_reported and not unknown:
            status = "none_reported"
        else:
            status = "unknown"
        accepted = 0
        reason = None
        if status in ("found", "none_reported"):
            new_entry = {"eventId": eid, "status": status,
                "home_injuries": home_out, "away_injuries": away_out,
                "home_doubtful": home_doubt, "away_doubtful": away_doubt,
                "home_status": "listed" if home_out else status,
                "away_status": "listed" if away_out else status,
                "home_count": len(home_out) if home_out else None,
                "away_count": len(away_out) if away_out else None,
                # Names alone never prove missing usual starters.
                # The count travels only with an explicit proof
                # flag from structured squad data.
                "home_missing_usual_starters":
                    fixture.get("home_missing_usual_starters")
                    if fixture.get(
                        "home_missing_usual_starters_proven")
                    else None,
                "away_missing_usual_starters":
                    fixture.get("away_missing_usual_starters")
                    if fixture.get(
                        "away_missing_usual_starters_proven")
                    else None,
                "home_top_scorer_out":
                    fixture.get("home_top_scorer_out")
                    if fixture.get("home_top_scorer_out_proven")
                    else None,
                "away_top_scorer_out":
                    fixture.get("away_top_scorer_out")
                    if fixture.get("away_top_scorer_out_proven")
                    else None,
                "binding": binding}
            existing = inj_by_id.get(eid)
            if not existing:
                inj_by_id[eid] = new_entry; accepted = 1
            elif existing.get("status") == "quarantined":
                reason = "conflicting_injuries_answers_quarantined"
            else:
                conflict = False
                merged = dict(existing)
                for side_key in ("home_injuries", "away_injuries"):
                    old, new = existing.get(side_key) or [], new_entry[side_key]
                    if old and new and set(old) != set(new):
                        conflict = True
                    elif new and not old:
                        merged[side_key] = new
                if existing.get("status") == "found" and status == "found" and \
                        bool(existing.get("home_injuries")) != bool(home_out) and \
                        bool(existing.get("away_injuries")) != bool(away_out) and \
                        (existing.get("home_injuries") or existing.get("away_injuries")) and \
                        (home_out or away_out):
                    conflict = True
                if (existing.get("status") == "none_reported") != (status == "none_reported"):
                    # none reported against a listed absence is a conflict;
                    # found with one empty side merging is handled above.
                    if status == "found" and (home_out or away_out):
                        conflict = True
                    elif existing.get("status") == "found":
                        conflict = True
                if conflict:
                    inj_by_id[eid] = {"eventId": eid, "status": "quarantined",
                        "quarantine_reasons": ["conflicting_injuries_answers_quarantined"],
                        "conflict": {"existing": existing, "new": new_entry}}
                    reason = "conflicting_injuries_answers_quarantined"
                else:
                    merged["status"] = "found" if (merged.get("home_injuries") or merged.get("away_injuries")) else status
                    merged["home_status"] = "listed" if merged.get("home_injuries") else merged["status"]
                    merged["away_status"] = "listed" if merged.get("away_injuries") else merged["status"]
                    merged["home_count"] = len(merged["home_injuries"]) if merged.get("home_injuries") else None
                    merged["away_count"] = len(merged["away_injuries"]) if merged.get("away_injuries") else None
                    for _pk in ("home_missing_usual_starters",
                                "away_missing_usual_starters",
                                "home_top_scorer_out",
                                "away_top_scorer_out"):
                        if merged.get(_pk) is None:
                            merged[_pk] = new_entry.get(_pk)
                    merged["home_doubtful"] = sorted(set((existing.get("home_doubtful") or []) + home_doubt))
                    merged["away_doubtful"] = sorted(set((existing.get("away_doubtful") or []) + away_doubt))
                    inj_by_id[eid] = merged; accepted = 1
        elif status == "quarantined":
            reason = "; ".join(inj_errors)
            existing = inj_by_id.get(eid)
            if existing and existing.get("status") != "quarantined":
                inj_by_id[eid] = {"eventId": eid, "status": "quarantined",
                    "quarantine_reasons": inj_errors,
                    "conflict": {"existing": existing, "new_status": status}}
        else:
            reason = ("injuries_doubtful_only_not_confirmed_out"
                      if (home_doubt or away_doubt) else
                      "injuries_unknown_not_none_reported")
        records.append({"field": "injuries", "eventId": eid,
            "unit_id": eid, "gap_before": 1, "queried": 1, "answered": 1,
            "parsed": 1, "accepted": accepted,
            "still_missing": 0 if accepted else 1,
            "still_missing_reason": (quarantine_reason if accepted
                                     else reason),
            "value": status if accepted else None})
        manifest_entries.append(dict(binding,
            status="accepted" if accepted else "quarantined",
            reasons=[] if accepted else [reason]))
    write_json_atomic(ref_path, {"date": date, "source": SOURCE_SHARED,
                                 "generatedAt": utc_now_iso(),
                                 "entries": list(ref_by_id.values())})
    write_json_atomic(inj_path, {"date": date, "source": SOURCE_SHARED,
                                 "generatedAt": utc_now_iso(),
                                 "entries": list(inj_by_id.values())})
    manifest = {"date": date, "generatedAt": utc_now_iso(),
                "files": manifest_files,
                "entries": manifest_entries + [
                    {"field": "evidence", "file": f["file"],
                     "status": "quarantined", "reasons": [f["reason"]]}
                    for f in manifest_files
                    if f.get("status") == "quarantined"]}
    write_json_atomic(root / "aimode" / ("evidence_manifest_%s.json" % date),
                      manifest)
    # --- profiles and stats summaries: truth gate or quarantine
    # --- profiles: rows truth-gate, summaries alone quarantine.
    # Accepted rows derive corners, halves, clean sheet, BTTS and
    # splits from confirmed rows only and land as gap answers the
    # one apply path consumes. Unverifiable rows never derive.
    import aimode_gapfill as _gapfill
    _gismo = _gapfill.extract_gismo_matches(events)
    _gap_path = root / "gapfill_answers.json"
    _gap_doc = load_json(_gap_path, {"entries": []})
    _gap_entries = _gap_doc.get("entries") or []
    for _rec in profile_rows:
        _rows = _rec.pop("_rows", []) or []
        _summary = _rec.pop("_summary", {}) or {}
        _side = _rec.pop("_side", None)
        if not _rows or not _side or _rec.get("still_missing_reason"):
            if _rows and not _rec.get("still_missing_reason"):
                _rec["still_missing_reason"] = "profile_side_unmatched"
            records.append(_rec)
            continue
        _judged = _gapfill.judge_stats_block(
            _rows, _rec.get("team") or "", gismo_matches=_gismo)
        if _judged["verdict"] != "accepted":
            _rec["still_missing_reason"] = (
                "profile_truth_gate_%s_confirmed_%d_conflict_%d"
                % (_judged["verdict"], _judged["counts"]["confirmed"],
                   _judged["counts"]["conflict"]))
            records.append(_rec)
            continue
        _confirmed = [r for r in _judged["usable_rows"]
                      if r.get("truth") == "confirmed"]
        def _avg(key, rows=_confirmed):
            vals = [float(r[key]) for r in rows if r.get(key) is not None]
            return (round(sum(vals) / len(vals), 3), len(vals)) if vals else (None, 0)
        _cf, _cn = _avg("corners_for"); _ca, _can = _avg("corners_against")
        _derived = []
        if _cf is not None and _ca is not None and min(_cn, _can) >= 5:
            _derived.append(("corners_for_against",
                             {"for": _cf, "against": _ca,
                              "matches": min(_cn, _can)}))
        _h1f, _hn = _avg("ht_for"); _h1a, _ = _avg("ht_against")
        if _h1f is not None and _h1a is not None and _hn >= 5:
            _gf, _ = _avg("goals_for"); _ga, _ = _avg("goals_against")
            _derived.append(("halves", {
                "avg_1h_goals_for": _h1f, "avg_1h_goals_against": _h1a,
                "avg_2h_goals_for": round(_gf - _h1f, 3),
                "avg_2h_goals_against": round(_ga - _h1a, 3),
                "matches": _hn}))
        _n = len(_confirmed)
        if _n >= 5:
            _derived.append(("clean_sheets", {
                "clean_sheet_rate": round(sum(
                    1 for r in _confirmed
                    if float(r.get("goals_against", r.get("ga", 1))) == 0) / _n, 3),
                "matches": _n}))
            _derived.append(("btts_rate", {
                "btts_rate": round(sum(
                    1 for r in _confirmed
                    if float(r.get("goals_for", r.get("gf", 0))) > 0
                    and float(r.get("goals_against", r.get("ga", 0))) > 0) / _n, 3),
                "matches": _n}))
            _splits = {}
            for _venue, _label in (("H", "home"), ("A", "away")):
                _vr = [r for r in _confirmed
                       if str(r.get("venue") or "").upper()[:1] == _venue]
                if _vr:
                    _splits[_label] = {
                        "gf": round(sum(float(r.get("goals_for", r.get("gf", 0)))
                                        for r in _vr) / len(_vr), 3),
                        "ga": round(sum(float(r.get("goals_against", r.get("ga", 0)))
                                        for r in _vr) / len(_vr), 3),
                        "matches": len(_vr)}
            if _splits:
                _derived.append(("home_away_splits",
                                 dict(_splits, matches=_n)))
        _rows_hash = _canonical_hash(_confirmed)
        for _field, _value in _derived:
            _truth = {"confirmed": _judged["counts"]["confirmed"],
                      "conflict": 0}
            _value_hash = _canonical_hash({
                "eventId": str(_rec.get("eventId")),
                "field": _field, "side": _side,
                "team": _rec.get("team"), "value": _value,
                "truth": _truth, "rows_hash": _rows_hash})
            _entry = {"eventId": _rec.get("eventId"), "field": _field,
                      "side": _side, "team": _rec.get("team"),
                      "value": _value,
                      "status": "accepted",
                      "truth": _truth,
                      "derived": {
                          "kind": "profile_truth_gate",
                          "rows_hash": _rows_hash,
                          "confirmed": _truth["confirmed"],
                          "conflict": 0,
                          "value_hash": _value_hash}}
            if _entry not in _gap_entries:
                _gap_entries.append(_entry)
            _manifest_row = {
                "eventId": str(_rec.get("eventId")),
                "field": _field, "side": _side,
                "team": _rec.get("team"), "status": "accepted",
                "derived_kind": "profile_truth_gate",
                "rows_hash": _rows_hash,
                "confirmed": _truth["confirmed"], "conflict": 0,
                "value_hash": _value_hash}
            if _manifest_row not in manifest["entries"]:
                manifest["entries"].append(_manifest_row)
        if _derived:
            _rec.update({"accepted": 1, "still_missing": 0,
                         "still_missing_reason": None,
                         "value": _cf})
        else:
            _rec["still_missing_reason"] = (
                "profile_rows_no_derivable_field_sample_below_5")
        records.append(_rec)
    write_json_atomic(_gap_path, {"entries": _gap_entries})
    # Lane 262 Medium 3: derived bindings join the evidence
    # manifest the apply gate checks legacy corners against.
    write_json_atomic(
        root / "aimode" / ("evidence_manifest_%s.json" % date),
        manifest)
    for row in stats_rows:
        records.append({
            "field": "recent_results", "unit_id": row.get("team") or row.get("query_team") or row.get("named"),
            "gap_before": 1, "queried": 1, "answered": 1, "parsed": 1, "accepted": 0,
            "still_missing": 1,
            "still_missing_reason":
            "stats_rows_require_truth_gate_both_sides_before_"
            "consumption"})
    deduped, seen_records = [], set()
    for record in records:
        marker = (record.get("field"), record.get("eventId"),
                  record.get("unit_id"), record.get("accepted"),
                  str(record.get("value")),
                  record.get("still_missing_reason"))
        if marker in seen_records:
            continue
        seen_records.add(marker)
        deduped.append(record)
    return {"records": deduped, "pending": pending,
            "files": [str(p) for p in files],
            "manifest": manifest,
            "accepted_xg_teams": len(accepted_xg)}


def _profile_record(event, profile, fixture):
    summary = profile.get("summary") or profile
    if not isinstance(summary, dict):
        summary = {}
    team = _plain_name(profile.get("team"), max_len=100)
    rows = profile.get("matches") or profile.get("rows") or []
    reasons = [] if rows else ["profile_summary_no_rows_truth_gate"]
    if profile.get("identity_flag") or fixture.get("identity_flag"):
        reasons.append("identity_flag_quarantine")
    if profile.get("source_flag"):
        reasons.append("source_flag_quarantine")
    if event is not None and team and \
            _side_for_team(event, team) is None:
        reasons.append("profile_team_not_fixture_side_quarantine")
    corners_sample = summary.get("corners_sample")
    if summary.get("corners_for") is not None and (
            corners_sample is None or corners_sample < 5):
        reasons.append("corners_sample_below_5_or_unstated")
    if summary.get("corners") is None and \
            summary.get("corners_for") is None:
        reasons.append("corners_null")
    return {"field": "corners", "denominator_type": "teams",
            "unit_id": team, "team": team,
            "eventId": str(event.get("eventId") or "")
            if event else None,
            "gap_before": 1, "queried": 1, "answered": 1,
            "parsed": 1, "accepted": 0, "still_missing": 1,
            "still_missing_reason": "; ".join(reasons) or None,
            "_rows": rows, "_summary": summary,
            "_side": _side_for_team(event, team) if event else None}


def _xg_reader_proof(verdict, record, event):
    """Same-generation google_ai reader proof for one xG record.

    Inputs: verdict row, consumption record, analysis event.
    Outputs: True only when record and verdict generations match
    and are non-empty, the verdict stamps proxy kind, google_ai
    side source and side weight in (0, 0.5]. Explicit consumed
    stamps never prove expected goals. Failure is False.
    """
    if not isinstance(verdict, dict) or not isinstance(event, dict):
        return False
    rec_gen = str(record.get("generation_id")
                  or record.get("generation") or "").strip()
    ver_gen = str(verdict.get("generation_id")
                  or verdict.get("generation") or "").strip()
    if not rec_gen or rec_gen != ver_gen:
        return False
    side = _side_for_team(event, record.get("team")
                          or record.get("unit_id"))
    if side is None:
        return False
    if str(verdict.get("xg_kind") or "").lower() != "proxy":
        return False
    side_src = str(verdict.get("xg_%s_source" % side)
                   or "").lower()
    src = str(verdict.get("xg_src")
              or verdict.get("xg_source") or "").lower()
    if side_src != "google_ai" and not (
            not side_src and src == "google_ai"):
        return False
    try:
        weight = float(verdict.get("xg_w_" + side))
    except (TypeError, ValueError):
        return False
    return weight == weight and 0 < weight <= 0.5


def stamp_consumption_records(records, applied_events,
                              verdicts=None, generation_id=None):
    """Stamp joined separately from reader-proven consumed.

    Landed on the event analysis reads is joined, never consumed
    by itself. Consumed needs a verdict reader stamp for the
    field, or a proven reader input: referee cards sample at
    least ten with a cards lambda stamp, injuries proven missing
    usual starters or availability stamp. Referee identity and
    injuries evidence stay visible as identity present and
    evidence only, with a named lawful reason. None reported is
    never confirmed zero.
    """
    by_id = {str(e.get("eventId") or ""): e
             for e in applied_events or [] if isinstance(e, dict)}
    verdict_rows = verdicts
    if isinstance(verdict_rows, dict):
        verdict_rows = verdict_rows.get("verdicts") or []
    verdict_by_id = {
        str(v.get("eventId") or v.get("event_id") or ""): v
        for v in verdict_rows or [] if isinstance(v, dict)}
    field_map = {"expected_goals": "xg", "referee": "referee",
                 "injuries": "injuries",
                 "recent_results": "stats", "corners": "corners"}

    def reader_stamp(verdict, field):
        if not isinstance(verdict, dict):
            return False
        for key in ("consumed_fields", "data_consumption",
                    "consumption"):
            stamp = verdict.get(key)
            if isinstance(stamp, dict) and stamp.get(field):
                return True
            if isinstance(stamp, (list, tuple, set)) and \
                    field in stamp:
                return True
        arbiter = verdict.get("arbiter") or {}
        if isinstance(arbiter, dict):
            for key in ("consumed_fields", "evidence_fields",
                        "data_consumption"):
                stamp = arbiter.get(key)
                if isinstance(stamp, dict) and stamp.get(field):
                    return True
                if isinstance(stamp, (list, tuple, set)) and \
                        field in stamp:
                    return True
        return False

    for record in records or []:
        if generation_id and not record.get("generation_id"):
            record["generation_id"] = generation_id
        if not record.get("accepted"):
            continue
        event_id = str(record.get("eventId") or "")
        event = by_id.get(event_id)
        verdict = verdict_by_id.get(event_id)
        field = record.get("field")
        landed = bool(event and field_map.get(field)
                      in (event.get("backfill_fields") or []))
        if field == "expected_goals" and event:
            xg = event.get("xg") or {}
            side = _side_for_team(event, record.get("team"))
            block = xg.get(side) if side else None
            landed = bool(
                isinstance(block, dict)
                and isinstance(block.get("xgf"), (int, float))
                and not isinstance(block.get("xgf"), bool)
                and isinstance(block.get("xga"), (int, float))
                and not isinstance(block.get("xga"), bool)
                and (str(block.get("src") or block.get("source")
                         or "").lower() != "google_ai"
                     or (str(block.get("kind") or "").lower()
                         == "proxy"
                         and isinstance(block.get("weight"),
                                        (int, float))
                         and not isinstance(block.get("weight"),
                                            bool)
                         and 0 < block["weight"] <= 0.5
                         and block.get("measured") is False))
                and 0.05 <= block["xgf"] <= 4.5
                and 0.05 <= block["xga"] <= 4.5
                and str(block.get("src") or block.get("source")
                        or "").lower() in (
                    "google_ai", "backfill_xg", "gapfill",
                    "backfill", "xg_gapfill", "football-data",
                    "fd_xg_season"))
        record["joined_bucket"] = 1 if landed else 0
        if field == "expected_goals":
            consumed = bool(landed and _xg_reader_proof(
                verdict, record, event))
        else:
            consumed = bool(landed and reader_stamp(verdict, field))
        record["consumed"] = 1 if consumed else 0
        record["consumed_verdict"] = 1 if consumed else 0
        record.pop("lawful_not_joined_reason", None)
        record.pop("lawful_not_joined_count", None)
        record.pop("lawful_not_consumed_reason", None)
        record.pop("lawful_not_consumed_count", None)
        if not landed:
            record["still_missing"] = 1
            record["still_missing_reason"] = (
                "accepted_not_landed_on_analysis_event")
            continue
        record["still_missing"] = 0
        if field == "referee":
            referee = event.get("referee") or {}
            name = referee.get("name") if isinstance(
                referee, dict) else referee
            record["identity_present"] = 1 if name else 0
            sample = None
            if isinstance(referee, dict):
                sample = referee.get("cards_sample")
                if sample is None:
                    sample = referee.get("cards_n")
            try:
                sample = int(sample)
            except (TypeError, ValueError):
                sample = 0
            card_consumed = bool(consumed and sample >= 10)
            record["card_rate_consumed"] = 1 if card_consumed else 0
            if not card_consumed:
                record["consumed"] = 0
                record["consumed_verdict"] = 0
                record["lawful_not_consumed_reason"] = (
                    "referee_identity_only_no_card_sample"
                    if sample == 0 else
                    "referee_card_sample_below_10")
                record["lawful_not_consumed_count"] = 1
        elif field == "injuries":
            injuries = event.get("injuries") or {}
            proven = False
            if isinstance(injuries, dict):
                for side in ("home", "away"):
                    block = injuries.get(side) or {}
                    if isinstance(block, dict) and block.get(
                            "missing_usual_starters") is not None:
                        proven = True
            availability = bool(consumed and proven)
            record["availability_consumed"] = (
                1 if availability else 0)
            if not availability:
                record["consumed"] = 0
                record["consumed_verdict"] = 0
                status = injuries.get("status") if isinstance(
                    injuries, dict) else None
                record["evidence_only"] = 1
                record["lawful_not_consumed_reason"] = (
                    "injuries_none_reported_evidence_only_not_zero"
                    if status == "none_reported" or
                    record.get("value") == "none_reported" else
                    "injuries_names_no_proven_usual_starter_share_"
                    "evidence_only")
                record["lawful_not_consumed_count"] = 1
        elif not consumed:
            # Joined reader fields still need reader proof at the
            # verdict or Arbiter stage. No lawful reason is
            # invented here, so the census defect alarm can fire.
            record["still_missing_reason"] = (
                "joined_reader_proof_missing")
    return records



def collector_consumption_records(shared, stats, xg, applied_events):
    """One per-unit record stream for collector work.

    Evidence records and collector records enter the same census
    stream, keyed by field, event, unit and side. Summary counts
    then reconcile to records instead of hiding behind an
    evidence subset. Joined and consumed are stamped later.
    """
    records = []
    shared = shared or {}
    remaining = set(shared.get("remaining_fixtures") or [])
    for row in shared.get("referee") or []:
        if not isinstance(row, dict):
            continue
        event_id = str(row.get("eventId") or "")
        found = row.get("status") == "found" and row.get("referee")
        records.append({
            "field": "referee", "eventId": event_id,
            "unit_id": event_id, "denominator_type": "fixtures",
            "denominator": shared.get("gap"),
            "gap_before": 1, "queried": 1,
            "answered": 0 if event_id in remaining else 1,
            "parsed": 1 if found else 0,
            "accepted": 1 if found else 0,
            "value": row.get("referee") if found else None,
            "still_missing": 0 if found else 1,
            "still_missing_reason": None if found else
            "referee_not_publicly_announced"})
    for row in shared.get("injuries") or []:
        if not isinstance(row, dict):
            continue
        event_id = str(row.get("eventId") or "")
        status = row.get("status")
        accepted = status in ("found", "none_reported")
        records.append({
            "field": "injuries", "eventId": event_id,
            "unit_id": event_id, "denominator_type": "fixtures",
            "denominator": shared.get("gap"),
            "gap_before": 1, "queried": 1,
            "answered": 0 if event_id in remaining else 1,
            "parsed": 1 if accepted else 0,
            "accepted": 1 if accepted else 0,
            "value": status if accepted else None,
            "still_missing": 0 if accepted else 1,
            "still_missing_reason": None if accepted else
            "injuries_unknown_not_none_reported"})
    stats = stats or {}
    gap_ids = stats.get("gap_fixtures") or []
    if isinstance(gap_ids, int):
        gap_ids = []
    stats_remaining = set(stats.get("remaining_fixtures") or [])
    applied_by_id = {
        str(e.get("eventId") or ""): e
        for e in applied_events or [] if isinstance(e, dict)}
    for event_id in gap_ids:
        event_id = str(event_id)
        event = applied_by_id.get(event_id) or {}
        filled = "stats" in (event.get("backfill_fields") or [])
        answered = event_id not in stats_remaining
        records.append({
            "field": "recent_results", "eventId": event_id,
            "unit_id": event_id, "denominator_type": "fixtures",
            "denominator": len(gap_ids),
            "gap_before": 1, "queried": 1,
            "answered": 1 if answered else 0,
            "parsed": 1 if answered else 0,
            "accepted": 1 if filled else 0,
            "still_missing": 0 if filled else 1,
            "still_missing_reason": None if filled else
            "stats_truth_gate_or_insufficient_rows_quarantine"})
    xg = xg or {}
    remaining_teams = set(xg.get("remaining_teams") or [])
    quarantined_teams = set(xg.get("quarantined") or [])
    quarantine_reasons = xg.get("quarantine_reasons") or \
        xg.get("lawful_quarantined_reasons") or {}
    unparsed_teams = set(xg.get("unparsed") or [])
    unparsed_reasons = xg.get("unparsed_reasons") or {}
    unavailable_teams = set(xg.get("explicit_unavailable") or [])
    unavailable_reasons = xg.get(
        "explicit_unavailable_reasons") or {}
    events = [e for e in applied_events or [] if isinstance(e, dict)]
    denominator = len(events) * 2
    for event in events:
        event_id = str(event.get("eventId") or "")
        blocks = event.get("xg") or {}
        for side in ("home", "away"):
            team = event.get(side) or event.get(side + "_team") or ""
            block = blocks.get(side) if isinstance(blocks, dict) \
                else None
            gapfill = isinstance(block, dict) and \
                block.get("src") == "gapfill" and \
                block.get("xgf") is not None
            supplied = isinstance(block, dict) and \
                block.get("xgf") is not None and not gapfill
            quarantined = team in quarantined_teams
            unparsed = team in unparsed_teams
            unavailable = team in unavailable_teams
            answered = gapfill or quarantined or unparsed \
                or unavailable
            parsed = gapfill or quarantined
            # Recorded reasons only. A listed team with no
            # recorded reason stays reasonless in the record
            # stream, so the census counts it as a defect
            # instead of reading an invented fallback reason
            # as lawful evidence (lane 186 finding 4).
            def _recorded(mapping):
                values = _xg_reason_list(
                    mapping.get(team)
                    if isinstance(mapping, dict) else None, "")
                return [value for value in values if value]

            team_quarantine_reasons = _recorded(
                quarantine_reasons)
            team_unparsed_reasons = _recorded(unparsed_reasons)
            team_unavailable_reasons = _recorded(
                unavailable_reasons)
            record = {
                "field": "expected_goals", "eventId": event_id,
                "unit_id": team, "team": team, "side": side,
                "denominator_type": "teams",
                "denominator": denominator,
                "gap_before": 0 if supplied else 1,
                "queried": 0 if supplied else 1,
                "answered": 1 if answered else 0,
                "parsed": 1 if parsed else 0,
                "accepted": 1 if gapfill else 0,
                "value": block.get("xgf") if gapfill else None,
                "still_missing": 0 if gapfill or supplied else 1,
                "still_missing_reason": None if gapfill else
                "supplied_value_already_present" if supplied else
                "; ".join(team_quarantine_reasons) or None
                if quarantined else
                "; ".join(team_unparsed_reasons) or None
                if unparsed else
                "; ".join(team_unavailable_reasons) or None
                if unavailable else None}
            if quarantined and team_quarantine_reasons:
                record["quarantined"] = [team]
                record["quarantine_reasons"] = {
                    team: team_quarantine_reasons}
                record["lawful_quarantined_count"] = 1
                record["lawful_quarantined_reasons"] = {
                    team: team_quarantine_reasons}
            if unparsed and team_unparsed_reasons:
                record["unparsed"] = [team]
                record["unparsed_count"] = 1
                record["unparsed_reasons"] = {
                    team: team_unparsed_reasons}
            if unavailable and team_unavailable_reasons:
                record["explicit_unavailable"] = [team]
                record["explicit_unavailable_count"] = 1
                record["explicit_unavailable_reasons"] = {
                    team: team_unavailable_reasons}
            records.append(record)
    return records


def _record_stage_totals(records, field):
    """Stage totals over deduplicated per-unit records.

    Evidence ingestion and the offline collectors both record
    the same unit, so a raw sum double-counts collector work
    and the summary claim can never reconcile to the census
    record stream. One unit counts once, at the furthest stage
    any of its records reached.
    """
    rows = [r for r in records or [] if r.get("field") == field]
    totals = {"denominator": max(
        [int(r.get("denominator") or 0) for r in rows] or [0])}
    stages = ("gap_before", "queried", "answered", "parsed",
              "accepted", "joined_bucket", "consumed")
    units = {}
    for row in rows:
        key = (str(row.get("eventId") or ""),
               str(row.get("unit_id") or row.get("team")
                   or row.get("unit") or ""))
        unit = units.setdefault(key, {stage: 0 for stage in stages})
        for stage in stages:
            unit[stage] = max(unit[stage],
                              int(row.get(stage) or 0))
    for stage in stages:
        totals[stage] = sum(unit[stage] for unit in units.values())
    return totals


def merge_backfilled_into_run(events_backfilled, run_dir) -> dict:
    """Merge landed backfill fields into full events.json.

    Batch drivers and the Arbiter bucket read events.json, story
    reads the slim backfilled file. One apply result feeds both:
    only missing fields fill, supplied data always wins.
    """
    run_dir = Path(run_dir)
    full_path = run_dir / "events.json"
    full = load_json(full_path, [])
    if isinstance(full, dict):
        full = full.get("events") or []
    if not full:
        return {"merged": 0, "reason": "no events.json in run dir"}
    by_id = {str(e.get("eventId") or ""): e
             for e in events_backfilled or [] if isinstance(e, dict)}
    merged = 0
    for event in full:
        source = by_id.get(str(event.get("eventId") or ""))
        if not source:
            continue
        changed = False
        for field in ("xg", "referee", "injuries", "backfill_fields",
                      "oracle_stats", "oracle_xg", "gapfill",
                      "gapfill_trace", "lineups"):
            if source.get(field) and not event.get(field):
                event[field] = copy.deepcopy(source[field])
                changed = True
            elif field == "xg" and source.get(field) and \
                    isinstance(event.get(field), dict):
                for side in ("home", "away"):
                    if source[field].get(side) and \
                            not event[field].get(side):
                        event[field][side] = copy.deepcopy(
                            source[field][side])
                        changed = True
        if isinstance(source.get("enrichment"), dict):
            current_enr = event.get("enrichment") if isinstance(
                event.get("enrichment"), dict) else {}
            filled_enr, enr_changed = _fill_missing(
                current_enr, source["enrichment"])
            if enr_changed:
                event["enrichment"] = filled_enr
                changed = True
        if isinstance(source.get("stats"), dict):
            current = event.get("stats") if isinstance(
                event.get("stats"), dict) else {}
            filled_stats, stats_changed = _fill_missing(
                current, source["stats"])
            if stats_changed:
                event["stats"] = filled_stats
                changed = True
        if changed:
            merged += 1
    if merged:
        write_json_atomic(full_path, full)
    return {"merged": merged, "events": len(full)}


def _joined_consumed(applied_consumed, records=None):
    """Split landed counts into joined and reader-proven consumed.

    Apply counts a field when it lands on the analysis event.
    That is joined. Referee identity and injuries evidence are
    consumed only where a stamped record proves a reader used
    them, so without records their consumed count is zero and
    the landed count rides as joined. Other fields keep their
    landed count until their own reader stamp exists.
    """
    joined = dict(applied_consumed or {})
    consumed = dict(joined)
    for field in ("referee", "injuries"):
        proven = {str(r.get("eventId")) for r in records or []
                  if r.get("field") == field and r.get("consumed")
                  and r.get("accepted") and r.get("joined_bucket")
                  and str(r.get("eventId") or "")}
        consumed[field] = len(proven)
    return joined, consumed


def census_fields(events, xg_teams_present=0, xg_teams_total=0,
                  funnel=None, reader_consumed=None) -> dict:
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
        # Landed referee and injuries are joined, not consumed.
        # Reader proof is stamped on consumption records later.
        "backfill_referee": {"present": referee_present, "of": total,
                             "absent": total - referee_present,
                             "joined": consumed["referee"],
                             "consumed": (reader_consumed or {}).get(
                                 "referee", 0)},
        "backfill_injuries": {"present": injuries_present, "of": total,
                              "absent": total - injuries_present,
                              "joined": consumed["injuries"],
                              "consumed": (reader_consumed or {}).get(
                                  "injuries", 0)},
    }
    # Every gap field names its wiring state. Wired fields count
    # consumed only where apply landed them on the event. A field
    # with no reader would read not_implemented here, never zero
    # consumed dressed as a data gap.
    gap_fields = {}
    for field, label in (("corners_for_against", "corners"),
                         ("shots_for_against", "shots_for_against"),
                         ("shots_on_target_for_against",
                          "shots_on_target_for_against"),
                         ("big_chances_for_against",
                          "big_chances_for_against"),
                         ("halves", "halves"),
                         ("clean_sheets", "clean_sheets"),
                         ("btts_rate", "btts_rate"),
                         ("home_away_splits", "home_away_splits"),
                         ("rest_congestion", "rest_congestion"),
                         ("lineups_availability",
                          "lineups_availability")):
        landed = sum(1 for e in rows
                     if label in (e.get("backfill_fields") or []))
        # Lane 315 Medium 6: side counts come from the apply
        # trace, and lambda-field consumed counts fixtures where
        # the lambda can actually read both sides with at least
        # one backfill side consumed. One landed side beside a
        # missing other side is joined, never consumed, because
        # the lambda returns none for that fixture.
        joined_sides = 0
        consumed_sides = 0
        consumed_fixtures = 0
        for e in rows:
            trace = [t for t in (e.get("gapfill_trace") or [])
                     if isinstance(t, dict)
                     and t.get("field") == field]
            joined_sides += sum(1 for t in trace if t.get("joined"))
            side_consumed = sum(1 for t in trace
                                if t.get("consumed"))
            consumed_sides += side_consumed
            if not side_consumed:
                continue
            if field in ("corners_for_against",
                         "shots_on_target_for_against"):
                stem = field[:-len("_for_against")]
                ngr = ((e.get("enrichment") or {})
                       .get("non_goal_rates") or {})
                try:
                    import goat_scoring as _gs
                    readable = all(
                        _gs._ng_side_rates(ngr.get(side), stem,
                                           side)[0] is not None
                        for side in ("home", "away"))
                except Exception:
                    readable = False
                if readable:
                    consumed_fixtures += 1
            elif field not in ("shots_for_against",
                               "big_chances_for_against"):
                consumed_fixtures += 1
        if field in ("shots_for_against", "big_chances_for_against"):
            # Joined is not consumed. No lambda caller reads
            # shots or big chances today, so the census names
            # that state instead of dressing landed as consumed.
            gap_fields[field] = {
                "status": "joined_not_consumed_no_lambda_caller",
                "of": total, "joined": landed, "consumed": 0,
                "joined_fixtures": landed,
                "joined_sides": joined_sides,
                "consumed_fixtures": 0,
                "consumed_sides": 0,
                "units": {
                    "joined": "fixtures_with_landed_field",
                    "joined_sides": "fixture_sides",
                    "consumed": "fixtures_lambda_reads_backfill",
                    "consumed_sides": "fixture_sides"}}
        else:
            # Events landed by an older apply carry no trace.
            # Their fixture count stands as before, named joined,
            # and consumed falls back to it only where no trace
            # exists at all for the field.
            has_trace = any(
                t.get("field") == field
                for e in rows
                for t in (e.get("gapfill_trace") or [])
                if isinstance(t, dict))
            gap_fields[field] = {
                "status": "wired", "of": total,
                "joined": landed,
                "consumed": (consumed_fixtures if has_trace
                             else landed),
                "joined_fixtures": landed,
                "joined_sides": joined_sides,
                "consumed_fixtures": (consumed_fixtures
                                      if has_trace else landed),
                "consumed_sides": consumed_sides,
                "units": {
                    "joined": "fixtures_with_landed_field",
                    "joined_sides": "fixture_sides",
                    "consumed": ("fixtures_lambda_reads_backfill"
                                 if field in (
                                     "corners_for_against",
                                     "shots_on_target_for_against")
                                 else
                                 "fixtures_with_consumed_field"),
                    "consumed_sides": "fixture_sides"}}
    census["gap_fields"] = gap_fields
    if funnel:
        census["backfill_funnel"] = normalise_downstream(funnel)
    return census


def _owner_wait(agent, pack, tasks, reason, refusal):
    """Gate wait state for a refused owner shape, lane 4799.

    Hostile evidence, an unreadable answers file, or an
    inconsistent apply record never raises out of the stage and
    never opens the gate. The summary names the refusal and the
    gate waits with the reason.
    """
    # Lane 4822: a wait names every pending task, the wait exit
    # code, and a census, so the summary never reads as an empty
    # job while tasks sit pending.
    # Lane 4847: pending ids are unique, and the census total
    # counts every task row, idless rows included, so by_field
    # and total never disagree.
    pending = []
    for task in tasks or []:
        if isinstance(task, dict) and task.get("task_id"):
            task_id = str(task["task_id"])
            if task_id not in pending:
                pending.append(task_id)
    by_field = {}
    task_rows = 0
    for task in tasks or []:
        if isinstance(task, dict):
            task_rows += 1
            field = str(task.get("field") or "unknown")
            counts = by_field.setdefault(
                field, {"total": 0, "pending": 0})
            counts["total"] += 1
            counts["pending"] += 1
    census = {"total": task_rows,
              "by_state": {"pending": task_rows},
              "by_field": by_field,
              "funnel": {"answered": 0, "accepted": 0,
                         "joined": 0, "consumed": 0}}
    return {"claimed": False, "owner": agent, "answers": {},
            "refused_unknown_queries": [], "census": census,
            "exit_code": 2,
            "derived": {"accepted": 0, "joined": 0, "consumed": 0},
            "refusal": refusal,
            "gate": {"state": "wait", "pending_task_ids": pending,
                     "reason": reason},
            "pack": pack, "tasks": tasks}


def _evidence_refusal(evidence):
    """Name why owner evidence is not a query to text map."""
    if evidence is None:
        return None
    if not isinstance(evidence, dict):
        return ("owner_evidence_not_object: evidence must be a "
                "JSON object of exact query to verbatim answer "
                "text, got %s" % type(evidence).__name__)
    for query, text in evidence.items():
        if not isinstance(query, str) or not isinstance(text, str):
            return ("owner_evidence_not_object: evidence keys and "
                    "answer values must be text")
    return None


def _read_answers_file(run_dir):
    """Read saved owner answers, refusing non-regular files.

    Lane 4822: a FIFO, device, socket or directory at the
    answers path refuses by name before any open, so the stage
    never hangs waiting on a writer that never comes. Size is
    capped before parse. Returns (saved, refusal); exactly one
    is not None, and a missing file reads as empty answers.
    """
    from aimode_owner_caller import ANSWERS_NAME
    answers_path = os.path.join(str(run_dir), ANSWERS_NAME)
    try:
        info = os.lstat(answers_path)
    except FileNotFoundError:
        return {}, None
    except OSError as exc:
        return None, "owner_answers_unreadable: %s" % exc
    if not _stat.S_ISREG(info.st_mode):
        return None, ("owner_answers_unreadable: saved answers "
                      "path is not a regular file")
    if info.st_size > 16 * 1024 * 1024:
        return None, ("owner_answers_unreadable: saved answers "
                      "file exceeds the 16 MB cap")
    try:
        fd = os.open(answers_path,
                     os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, encoding="utf-8") as handle:
            saved = json.load(handle)
    except (OSError, ValueError) as exc:
        return None, "owner_answers_unreadable: %s" % exc
    return saved, None


def _answers_refusal(run_dir):
    """Name why the saved owner answers file cannot be read."""
    saved, refusal = _read_answers_file(run_dir)
    if refusal:
        return refusal
    if not isinstance(saved, dict) or any(
            not isinstance(q, str) or not isinstance(t, str)
            for q, t in saved.items()):
        return ("owner_answers_unreadable: saved answers must be "
                "a JSON object of exact query to verbatim text")
    return None


def _owner_entry(events, date, run_dir, pack, agent, evidence,
                 generation, now):
    """Claim the owner job at the stage entry, lane 4770.

    PR 1148 entry shape on Muse modules: the deterministic caller
    claims under the atomic lease and ingests shard evidence
    verbatim. An empty pack is proven empty only by the fixture
    universe this stage just saw; zero fixtures waits named and
    never opens the gate by absence. Lane 4799: hostile evidence
    or an unreadable answers file waits named, never raises.
    """
    from aimode_owner_caller import run_caller
    from aimode_owner_pipeline import tasks_from_tiers
    epoch = now.timestamp() if hasattr(now, "timestamp") else now
    tasks = tasks_from_tiers(pack)
    refusal = _evidence_refusal(evidence)
    if refusal:
        return _owner_wait(agent, pack, tasks,
                           "owner_evidence_not_object", refusal)
    refusal = _answers_refusal(run_dir)
    if refusal:
        return _owner_wait(agent, pack, tasks,
                           "owner_answers_unreadable", refusal)
    if not tasks:
        fixture_ids = {str(e.get("eventId") or e.get("event_id"))
                       for e in events or []
                       if isinstance(e, dict)
                       and (e.get("eventId") or e.get("event_id"))}
        if not fixture_ids:
            # Lane 4847: no fixtures waits through the shared
            # wait shape, exit code and census included, never
            # an empty census with no exit code.
            return _owner_wait(
                agent, pack, tasks, "no_fixtures_seen",
                "no_fixtures_seen: owner entry saw no fixtures, "
                "gate waits and never opens by absence")
        pack = dict(pack, producer={
            "board_date": date, "generation": generation,
            "proven_empty": True,
            "fixture_count": len(fixture_ids),
            "total_queries": 0, "task_count": 0})
    try:
        result = run_caller(str(run_dir), date, generation, pack,
                            agent, evidence or {}, now=epoch)
    except (OSError, ValueError) as exc:
        return _owner_wait(agent, pack, tasks, "owner_entry_refused",
                           "owner_entry_refused: %s" % exc)
    result["pack"] = pack
    result["tasks"] = tasks
    return result


def _owner_reconcile(state, date, run_dir, agent, evidence,
                     generation, now, records):
    """Record the funnel from apply records, never from answered.

    Only records matching an owner task enter the shared
    derivation; other collector fields are outside the owner
    census. Accepted, joined and consumed ids re-derive through
    derive_consumed, then the caller records them under the lease.
    Lane 4799: a corrupt answers file or an inconsistent matched
    apply record waits named with the gate shut, never raises.
    """
    if not state or not state.get("claimed"):
        return state
    from aimode_consumed_producer import (FIELD_ALIASES, derive_consumed,
                                          load_joined_events)
    from aimode_owner_caller import ANSWERS_NAME, run_caller
    tasks = state["tasks"]
    matched = []
    for record in records or []:
        if not isinstance(record, dict):
            continue
        field = FIELD_ALIASES.get(str(record.get("field") or ""),
                                  str(record.get("field") or ""))
        event_id = str(record.get("eventId")
                       or record.get("event_id") or "")
        side = record.get("side")
        if any(t["field"] == field and t["event_id"] == event_id
               and not (side and t.get("side")
                        and str(side) != str(t["side"]))
               for t in tasks):
            matched.append(record)
    refusal = _evidence_refusal(evidence) or _answers_refusal(run_dir)
    if refusal:
        reason = refusal.split(":", 1)[0]
        wait = _owner_wait(agent, state["pack"], tasks, reason,
                           refusal)
        wait["claimed"] = state.get("claimed", False)
        if state.get("census"):
            wait["census"] = state["census"]
        return wait
    answers = dict(evidence or {})
    saved, refusal = _read_answers_file(run_dir)
    if refusal:
        reason = refusal.split(":", 1)[0]
        wait = _owner_wait(agent, state["pack"], tasks, reason,
                           refusal)
        wait["claimed"] = state.get("claimed", False)
        return wait
    answers.update(saved or {})
    try:
        derived = derive_consumed(
            tasks, answers, matched,
            joined_events=load_joined_events(str(run_dir)))
    except ValueError as exc:
        wait = _owner_wait(
            agent, state["pack"], tasks,
            "inconsistent_apply_record",
            "inconsistent_apply_record: %s" % exc)
        wait["claimed"] = state.get("claimed", False)
        if state.get("census"):
            wait["census"] = state["census"]
        return wait
    state["derived"] = {key: len(derived[key]) for key in
                        ("accepted", "joined", "consumed")}
    if derived["accepted"] or derived["joined"] or derived["consumed"]:
        epoch = now.timestamp() if hasattr(now, "timestamp") else now
        try:
            result = run_caller(
                str(run_dir), date, generation, state["pack"], agent,
                evidence or {}, consumed_ids=derived["consumed"],
                accepted_ids=derived["accepted"],
                joined_ids=derived["joined"], now=epoch)
        except (OSError, ValueError) as exc:
            wait = _owner_wait(
                agent, state["pack"], tasks,
                "inconsistent_apply_record",
                "inconsistent_apply_record: %s" % exc)
            wait["claimed"] = state.get("claimed", False)
            wait["census"] = state.get("census", {})
            return wait
        for key in ("claimed", "owner", "lease_expires_at",
                    "resumed", "census", "gate", "exit_code"):
            if key in result:
                state[key] = result[key]
    return state


def run_backfill_stage(events, date: str, run_dir,
                       structured_xg=None,
                       cloud_ask=None,
                       live: bool = False,
                       deadline_epoch=None,
                       workers=None, now=None,
                       evidence_dir=None,
                       process_launcher=None,
                       owner_agent=None, owner_evidence=None,
                       owner_generation=None) -> dict:
    """Acquisition and enrichment backfill stage before analysis.

    Order is shared referee and injuries, missing or thin stats,
    then expected goals for both teams where structured data is
    absent. Cloud answers prefetch in parallel same-page batches.
    Live virtual-machine work runs in separate Python child route
    agents supervised here. Captcha closes and discards that child,
    cools the egress, and a different child resumes exact pending
    queries. The parent never owns a browser. Stage deadline bounds
    this pass only. Checkpoint and caches make later passes
    resumable and idempotent.
    """
    structured_xg = structured_xg or {}
    # Gap engine production caller: detect every missing or thin
    # field, build the complete queue and plan same-page batches.
    # The queue file is resumable state for live and cloud agents.
    import aimode_gapfill as _gapfill
    _enrich_by_id = {str(e.get("eventId") or ""): e.get("enrichment") or {}
                     for e in events or [] if isinstance(e, dict)}
    _gaps = _gapfill.detect_gaps(events, _enrich_by_id, {}, now=now)
    _queue = _gapfill.build_queue(_gaps)
    _batches = _gapfill.plan_batches(_queue)
    write_json_atomic(
        cache_root(run_dir) / ("gapfill_queue_%s.json" % date),
        {"date": date, "gaps": len(_gaps), "queue": _queue,
         "batches": _batches,
         "gap_fields": sorted({g["field"] for g in _gaps})})
    evidence = {"records": [], "pending": []}
    if evidence_dir:
        evidence = ingest_evidence(events, date, run_dir,
                                   evidence_dir)
    deadline = stage_deadline_epoch(
        events, date, now=now,
        explicit_deadline_epoch=deadline_epoch)
    cloud_answers = {}
    cloud_queue = {"queried": 0, "answered": 0, "blocked_routes": []}
    entries = []
    owner_state = None
    if cloud_ask is not None or live or owner_agent:
        pack = build_cloud_query_pack(
            events, date, run_dir, structured_xg=structured_xg, now=now)
        entries = [entry for tier in pack["tiers"]
                   for entry in tier["entries"]]
    if owner_agent:
        # Lane 4770: the stage is the production entry, so the
        # owner claims here and its verbatim answers feed the
        # collectors below. No agent named, behaviour unchanged.
        owner_state = _owner_entry(
            events, date, run_dir, pack, owner_agent,
            owner_evidence, owner_generation or date, now)
        cloud_answers.update(owner_state.get("answers") or {})
    if cloud_ask is not None:
        cloud_queue = run_query_queue(
            entries, [("cloud", cloud_ask)], workers=workers,
            now=now)
        for query, text in (cloud_queue["answers"] or {}).items():
            cloud_answers.setdefault(query, text)

    live_answers = {}
    live_queue = {"status": "not_live", "answers": {},
                  "pending_queries": [], "cooldown_routes": [],
                  "agents": [], "census": {}}
    if live:
        egress = vm_egress_preflight()
        live_queue["egress"] = egress
        if egress.get("ok"):
            remaining_entries = [
                entry for entry in entries
                if entry.get("query") not in cloud_answers]
            live_queue = supervise_live_query_queue(
                remaining_entries, run_dir, date, workers=workers,
                deadline_epoch=deadline,
                process_launcher=process_launcher, now=now)
            live_queue["egress"] = egress
            live_answers = live_queue.get("answers") or {}
        else:
            live_queue["status"] = "egress_unavailable"
            live_queue["pending_queries"] = [
                entry.get("query") for entry in entries
                if entry.get("query") not in cloud_answers]

    def cloud_route(query):
        return cloud_answers.get(query)

    def live_route(query):
        return live_answers.get(query)

    shared_routes = []
    stats_routes = []
    xg_routes = []
    if cloud_answers:
        shared_routes.append(("cloud", cloud_route))
        stats_routes.append(("cloud", cloud_route))
        xg_routes.append(("cloud", cloud_route))
    if live:
        # Exact answers from supervised children. Present even when
        # empty so collectors never start a parent-owned browser.
        shared_routes.append(("vm-child", live_route))
        stats_routes.append(("vm-child", live_route))
        xg_routes.append(("vm-child", live_route))
    shared = collect_referee_injuries(
        events, date, run_dir, ask_routes=shared_routes,
        deadline_epoch=deadline, now=now)
    stats = collect_stats(
        events, date, run_dir, ask_routes=stats_routes,
        deadline_epoch=deadline, now=now)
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
        ask_routes=xg_routes, live=False,
        deadline_epoch=deadline, team_priorities=team_priorities,
        team_scopes=_team_xg_scopes(events, date), date=date,
        now=now)
    rate_routes = []
    if cloud_answers:
        rate_routes.append(("cloud", cloud_route))
    if live:
        rate_routes.append(("vm-child", live_route))
    rate_fields = collect_rate_fields(
        events, date, run_dir, ask_routes=rate_routes,
        deadline_epoch=deadline, now=now)
    applied = apply_backfill_to_events(
        events, date, run_dir, structured_xg=structured_xg)
    consumption_records = stamp_consumption_records(
        list(evidence.get("records") or [])
        + collector_consumption_records(
            shared, stats, xg, applied["events"]),
        applied["events"],
        generation_id=owner_generation or date)
    if owner_state is not None:
        owner_state = _owner_reconcile(
            owner_state, date, run_dir, owner_agent, owner_evidence,
            owner_generation or date, now, consumption_records)
    joined_counts, consumed_counts = _joined_consumed(
        applied["consumed"], consumption_records)
    funnel = {
        "referee_injuries": {
            "gap": shared["gap"], "queried": shared["queried"],
            "answered": shared["answered"], "parsed": shared["parsed"],
            "joined": joined_counts["referee"] +
            joined_counts["injuries"],
            "consumed": consumed_counts["referee"] +
            consumed_counts["injuries"],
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
        "rate_fields": {
            "gap": rate_fields["gap"],
            "queried": rate_fields["queried"],
            "answered": rate_fields["answered"],
            "parsed": rate_fields["parsed"],
            "accepted": rate_fields["accepted"],
            "unavailable": rate_fields["unavailable"],
            "quarantined": rate_fields["quarantined"],
            "consumed": sum(applied["consumed"].get(k, 0) for k in (
                "corners", "shots_on_target_for_against")),
            "joined_not_consumed": sum(
                applied["consumed"].get(k, 0) for k in (
                    "shots_for_against",
                    "big_chances_for_against")),
            # Lane 315 Medium 6: fixture counts and side counts
            # are separate units, each labelled where it prints.
            "consumed_sides": sum(
                (applied.get("consumed_sides") or {}).get(k, 0)
                for k in ("corners",
                          "shots_on_target_for_against")),
            "joined_not_consumed_sides": sum(
                (applied.get("joined_sides") or {}).get(k, 0)
                for k in ("shots_for_against",
                          "big_chances_for_against")),
            "remaining": rate_fields["remaining"],
            "units": dict(
                rate_fields.get("units") or {},
                consumed="fixtures_with_consumed_field",
                consumed_sides="fixture_sides",
                joined_not_consumed="fixtures_with_landed_field",
                joined_not_consumed_sides="fixture_sides"),
            "gap_fixture_sides":
                rate_fields.get("gap_fixture_sides"),
            "queued_deduped_queries":
                rate_fields.get("queued_deduped_queries"),
            "queried_deduped_queries":
                rate_fields.get("queried_deduped_queries"),
            "answered_deduped_queries":
                rate_fields.get("answered_deduped_queries"),
            "parsed_event_entries":
                rate_fields.get("parsed_event_entries"),
            "accepted_event_entries":
                rate_fields.get("accepted_event_entries"),
            "unavailable_event_entries":
                rate_fields.get("unavailable_event_entries"),
            "quarantined_event_entries":
                rate_fields.get("quarantined_event_entries"),
            "route_blocked": rate_fields["route_blocked"]},
        "cloud_queue": {"queried": cloud_queue.get("queried", 0),
                        "answered": cloud_queue.get("answered", 0),
                        "blocked_routes": cloud_queue.get(
                            "blocked_routes", []),
                        "workers": cloud_queue.get("workers", 0)},
        "live_child_agents": {
            "status": live_queue.get("status"),
            "answered": len(live_answers),
            "pending_queries": live_queue.get("pending_queries", []),
            "cooldown_routes": live_queue.get("cooldown_routes", []),
            "expired_task_ids": live_queue.get("expired_task_ids", []),
            "rejected_task_ids": live_queue.get(
                "rejected_task_ids", []),
            "agents": live_queue.get("agents", []),
            "checkpoint": live_queue.get("checkpoint"),
            "census": live_queue.get("census", {})},
        "deadline_epoch": deadline,
    }
    teams_total = len(team_priorities)
    teams_present = teams_total - len(residual_xg_teams(
        list(team_priorities), xg["merged"]))
    census = census_fields(applied["events"], teams_present,
                           teams_total, funnel=funnel,
                           reader_consumed=consumed_counts)
    summary = {"date": date, "deadline_epoch": deadline,
               "consumption_records": consumption_records,
               "evidence_pending": evidence.get("pending") or [],
               "evidence_files": evidence.get("files") or [],
               "stats_quarantined": applied["stats"].get(
                   "quarantined") or [],
               "xg_quarantined": applied["consumed"].get(
                   "xg_quarantined") or [],
               "shared": {k: v for k, v in shared.items()
                          if k not in ("injuries", "referee")},
               "stats": dict(stats, census_counts=
                             _record_stage_totals(
                                 consumption_records,
                                 "recent_results")),
               "xg": dict({k: v for k, v in xg.items()
                           if k not in ("table", "merged")},
                          census_counts=_record_stage_totals(
                              consumption_records,
                              "expected_goals")),
               "gap_queue": {"gaps": len(_gaps), "queued": len(_queue),
                             "batches": len(_batches),
                             "fields": sorted({g["field"]
                                               for g in _gaps})},
               "joined": joined_counts,
               "consumed": consumed_counts, "census": census}
    if owner_state is not None:
        summary["acquisition_owner"] = {
            key: owner_state.get(key) for key in (
                "claimed", "owner", "lease_expires_at", "resumed",
                "refused_unknown_queries", "derived", "census",
                "gate", "exit_code", "refusal")}
    write_json_atomic(
        cache_root(run_dir) / ("backfill_summary_%s.json" % date),
        summary)
    return {"events": applied["events"], "summary": summary,
            "census": census, "funnel": funnel,
            "consumption_records": consumption_records}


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
                    choices=("backfill", "all", "stats", "xg", "rate-fields",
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
    ap.add_argument("--owner-agent",
                    help="Identity of the active agent driving AI "
                         "Mode acquisition. Naming one makes the "
                         "backfill stage claim the owner job.")
    ap.add_argument("--owner-evidence",
                    help="JSON map of exact pack query to verbatim "
                         "shard answer text for the owner job.")
    ap.add_argument("--owner-generation",
                    help="Owner job generation. Default the date.")
    ap.add_argument("--evidence-dir",
                    help="Cached cloud evidence folder "
                         "(cloud-*.json) ingested through the "
                         "validator and truth gates before apply.")
    ap.add_argument("--cloud-pack-out",
                    help="Write the full remaining query pack JSON "
                         "and exit. The pack is never truncated by "
                         "a default cap.")
    ap.add_argument("--worker-mode", choices=("route-agent",),
                    help="Internal child route-agent mode. Parent "
                         "supervisor spawns this; cron calls backfill.")
    ap.add_argument("--agent-checkpoint")
    ap.add_argument("--agent-result")
    ap.add_argument("--agent-id")
    ap.add_argument("--agent-route")
    ap.add_argument("--agent-nonce")
    ap.add_argument("--agent-task-ids", default="")
    args = ap.parse_args(argv)
    # Single xG AI Mode owner in production: when the Oracle
    # fallback chain owns live xG queries, this CLI refuses its
    # own xG mode by name instead of issuing duplicate queries.
    if args.mode == "xg" and os.environ.get(
            "ORACLE_XG_AI_MODE_OWNER", "oracle_xg_fallback"
            ).strip().lower() not in (
            "oddgx", "oddgx_aimode_owner", "pack", "pack_producer"):
        print("[google-ai-mode] refused: xG AI Mode queries owned "
              "by oracle_xg_fallback (single owner)")
        return 2

    run_dir = Path(args.run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    if args.worker_mode == "route-agent":
        nonce = args.agent_nonce or os.environ.get(
            "AIMODE_AGENT_NONCE")
        if not (args.agent_checkpoint and args.agent_result and
                args.agent_id and args.agent_route and nonce):
            ap.error("route-agent worker requires checkpoint, result, "
                     "agent id, route and nonce environment")
        return run_route_agent_worker(
            Path(args.agent_checkpoint), Path(args.agent_result),
            args.agent_id, args.agent_route,
            [value for value in args.agent_task_ids.split(",") if value],
            timeout_s=args.timeout_s, nonce=nonce, date=args.date)
    try:
        events = load_events_file(args.events) if args.events else []
    except ValueError as exc:
        print("[google-ai-mode] %s" % exc)
        return 2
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
                 "evidence_kind", "verbatim", "joined", "consumed")}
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
            cloud_summary["joined"], cloud_summary["consumed"] = \
                _joined_consumed(applied["consumed"])
            cloud_summary["census"] = census_fields(
                applied["events"], funnel={
                    "stats_cache": ingested["census"],
                    "joined": applied["consumed"],
                    "consumed": cloud_summary["consumed"]})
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
        owner_evidence = None
        if args.owner_evidence:
            # Lane 4799: a named evidence file that is corrupt or
            # not an object must reach the stage refusal by name,
            # never collapse to empty evidence. A missing file is
            # lawful empty evidence, shards not gathered yet.
            evidence_path = Path(args.owner_evidence)
            if evidence_path.exists():
                try:
                    owner_evidence = json.loads(
                        evidence_path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    owner_evidence = ["owner_evidence_unreadable"]
            else:
                owner_evidence = {}
        result = run_backfill_stage(
            events, args.date, run_dir, structured_xg=structured,
            cloud_ask=cloud_ask, live=not args.offline,
            deadline_epoch=deadline, workers=args.workers,
            evidence_dir=args.evidence_dir,
            owner_agent=args.owner_agent,
            owner_evidence=owner_evidence,
            owner_generation=args.owner_generation)
        summary_merge = merge_backfilled_into_run(
            result["events"], run_dir)
        events_out = Path(args.events_out) if args.events_out else (
            run_dir / "events_backfilled.json")
        write_json_atomic(events_out, result["events"])
        summary = dict(result["summary"])
        summary["events_json_merge"] = summary_merge
        summary["events_out"] = str(events_out)
        summary["generatedAt"] = utc_now_iso()
        write_json_atomic(run_dir / "google_ai_mode.json", summary)
        funnel = result["funnel"]
        queried = sum(funnel[t]["queried"] for t in
                      ("referee_injuries", "stats", "xg",
                       "rate_fields"))
        remaining = sum(len(funnel[t]["remaining"]) for t in
                        ("referee_injuries", "stats", "xg",
                         "rate_fields"))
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
    cloud_answers = (load_json(Path(args.cloud_answers), {})
                     if args.cloud_answers else {})
    cloud_ask = cloud_raw_text_ask(cloud_answers) if cloud_answers else None
    routes = [("cloud", cloud_ask)] if cloud_ask else []
    if not args.offline:
        egress = vm_egress_preflight()
        summary["egress_plumbing"] = egress
        live_answers = {}
        if egress.get("ok"):
            pack = build_cloud_query_pack(
                events, args.date, run_dir, structured_xg=structured)
            tier_name = {"stats": "stats_gap_thin",
                         "referee-injuries": "referee_injuries_shared",
                         "rate-fields": "rate_fields",
                         "xg": "xg_all_fixtures"}[args.mode]
            entries = [entry for tier in pack["tiers"]
                       if tier["tier"] == tier_name
                       for entry in tier["entries"]
                       if entry.get("query") not in cloud_answers]
            live_queue = supervise_live_query_queue(
                entries, run_dir, args.date, workers=args.workers,
                deadline_epoch=deadline, timeout_s=args.timeout_s)
            live_answers = live_queue.get("answers") or {}
            summary["live_child_agents"] = {
                key: live_queue.get(key) for key in
                ("status", "pending_queries", "cooldown_routes",
                 "expired_task_ids", "rejected_task_ids", "agents",
                 "checkpoint", "census")}
        routes.append(("vm-child",
                       lambda query: live_answers.get(query)))
    try:
        if args.mode == "referee-injuries":
            result = collect_referee_injuries(
                events, args.date, run_dir, ask_routes=routes,
                max_queries=args.max_queries, deadline_epoch=deadline,
                sleep_s=args.sleep_s)
            summary["referee_injuries"] = {
                k: v for k, v in result.items()
                if k not in ("injuries", "referee")}
        elif args.mode == "rate-fields":
            summary["rate_fields"] = collect_rate_fields(
                events, args.date, run_dir, ask_routes=routes,
                deadline_epoch=deadline)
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
                live=False,
                team_scopes=_team_xg_scopes(events, args.date),
                date=args.date)
            summary["xg"] = {k: v for k, v in result.items()
                             if k not in ("table", "merged")}
            write_json_atomic(
                cache_root(run_dir) / "xg" / "team_xg_table_merged.json",
                result["merged"])
    finally:
        # Child route agents own and close their browsers. The
        # parent supervisor has no asker to close or reuse.
        pass
    applied = apply_backfill_to_events(
        events, args.date, run_dir, structured_xg=structured)
    events_out = Path(args.events_out) if args.events_out else (
        run_dir / "events_backfilled.json")
    write_json_atomic(events_out, applied["events"])
    summary["events_out"] = str(events_out)
    summary["joined"], summary["consumed"] = _joined_consumed(
        applied["consumed"])
    summary["census"] = census_fields(applied["events"])
    write_json_atomic(run_dir / "google_ai_mode.json", summary)
    print("[google-ai-mode] %s mode=%s joined=%s consumed=%s -> %s"
          % (args.date, args.mode, summary["joined"],
             summary["consumed"], events_out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
