#!/usr/bin/env python3
"""AI Mode backfill scheduling: gap scan early, fill while enrichment runs.

Plain words: fixture acquisition finishes, we immediately list every data
gap Sportradar, gismo and SportyBet do not supply (expected goals for both
teams, referee, injuries, recent results and the rest), and AI Mode starts
answering that list in parallel shards while the normal enrichment stages
keep running. Analysis does not wait for the whole list. It waits only for
fixtures whose kickoff buffer deadline falls inside the named analysis
deadline. Answers that land after analysis starts still merge before the
Arbiter and before slips, as long as the fixture is outside its kickoff
buffer. Nothing is capped at 40 queries or 600 seconds. The queue is as
long as the gap list is. Worker count comes from machine load and route
health, not from an arbitrary number. One browser page answers many
queries in sequence inside a shard. Many shards run at once across agents
and egress routes. A captcha on one route switches that task to another
healthy route. It never stops the whole backfill.

This module is scheduling plumbing only. It does not ask Google anything.
The caller injects an ask function (cloud raw-text seam, verbatim Oracle
asker on a healthy route, or a test fixture) and a merge function that
writes the parsed answer into the bucket. Consumption is only counted
when the merged field is read back from the bucket, never on attachment.

Daily timing this plugs into (Nigerian time, from crons/ in this repo):
  22:00 prep and early pass, 01:00 main pipeline (acquire, enrich,
  analyse, Arbiter, slips, book), 02:00 FotMob expected-goals refresh,
  06:45 morning scoring, 12:00 midday refresh. The gap scan belongs
  immediately after fixture acquisition inside the 01:00 pipeline and
  the 22:00 early pass, so backfill overlaps enrichment instead of
  starting after it.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import fcntl
import inspect
import re
import secrets
import subprocess
import threading
import hashlib
import json
import math
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

KICKOFF_BUFFER = timedelta(minutes=30)
LOAD_CEILING = 8.0          # Peter load cap for board work
LOAD_PER_WORKER = 0.5       # headroom each browser shard is assumed to use
ROUTE_COOLDOWN_S = 900.0    # a captcha route rests, then is retried
BACKOFF_BASE_S = 6.0        # Oracle pacing floor between queries
BACKOFF_CAP_S = 300.0
EXIT_OK = 0
EXIT_CHILD_CRASH = 70       # child died; parent resumes pending work
EXIT_CAPTCHA = 75           # route blocked; close agent, cool route, replace
EXIT_USAGE_LIMIT = 76       # usage limit; close agent, wait or switch route
USAGE_LIMIT_MARKERS = ("usage limit", "unlock more ai mode access",
                       "ai mode access limit", "ai mode limit",
                       "rate limit exceeded", "rate limited",
                       "quota exceeded", "too many requests",
                       "reached the limit", "reached your limit")
BLOCKED_MARKERS = ("unusual traffic", "detected unusual",
                   "i'm not a robot", "i’m not a robot",
                   "are you a robot", "verify you are human",
                   "complete the captcha", "solve the captcha")
_ROUTE_LOCK = threading.RLock()
DONE_STATUSES = ("answered", "merged", "consumed", "unavailable",
                 "quarantined", "late_unmerged")
TASK_STATUSES = ("pending", "in_progress") + DONE_STATUSES
MAX_ANSWER_BYTES = 262144
CHECKPOINT_SCHEMA = 1
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

STAGE_PLAN = (
    {"stage": "acquire_fixtures", "when": "pipeline start",
     "note": "SportyBet fixture universe and odds packet land first."},
    {"stage": "aimode_gap_scan", "when": "immediately after acquisition",
     "note": "List every gap Sportradar, gismo and SportyBet do not "
             "supply. Queue is the full gap list, no cap."},
    {"stage": "aimode_backfill_shards", "when": "starts at gap scan",
     "note": "Parallel shards by kickoff priority. One page answers "
             "many queries in sequence per shard."},
    {"stage": "enrichment", "when": "concurrent with backfill",
     "note": "Normal enrichment stages never wait for AI Mode."},
    {"stage": "analysis_gate", "when": "named analysis deadline",
     "note": "Waits only for pending gaps whose kickoff buffer "
             "deadline falls inside the named deadline."},
    {"stage": "late_merge_before_arbiter", "when": "before Arbiter",
     "note": "Answers landed since analysis merge if the fixture is "
             "still outside its kickoff buffer."},
    {"stage": "late_merge_before_slips", "when": "before slips",
     "note": "Last merge point. Later answers are recorded, not used "
             "for that fixture today."},
)


def _parse_time(value):
    if value is None or isinstance(value, datetime):
        return value
    text = str(value).strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _iso(value):
    return value.astimezone(timezone.utc).isoformat() if value else None


def _canonical_hash(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def query_hash(query):
    return hashlib.sha256(str(query).encode("utf-8")).hexdigest()


def answer_hash(answer):
    return None if answer is None else _canonical_hash(answer)


def answer_size(answer):
    if answer is None:
        return 0
    return len(json.dumps(answer, ensure_ascii=False,
                          default=str).encode("utf-8"))


@dataclass
class GapTask:
    event_id: str
    field: str                 # dotted bucket field, e.g. "xg.home"
    query: str
    kickoff_utc: str = None
    market_count: int = 0
    severity: int = 1          # higher fills first inside one kickoff
    status: str = "pending"    # pending|in_progress|answered|merged|consumed|quarantined|late_unmerged
    attempts: int = 0
    routes_tried: list = field(default_factory=list)
    empty_routes: list = field(default_factory=list)
    next_retry_at: float = 0.0
    answer_ref: str = None
    answer: object = None
    agent_id: str = None
    last_error: str = None
    fetched_at: str = None
    consumed_by: str = None
    consumed_before_hash: str = None
    consumed_after_hash: str = None
    consumed_readback_hash: str = None

    @property
    def task_id(self):
        raw = "%s|%s|%s" % (self.event_id, self.field,
                            " ".join(self.query.lower().split()))
        return hashlib.sha256(raw.encode()).hexdigest()[:20]

    @property
    def kickoff(self):
        return _parse_time(self.kickoff_utc)

    @property
    def deadline(self):
        """Last moment an answer can still merge for this fixture."""
        return self.kickoff - KICKOFF_BUFFER if self.kickoff else None


def build_queue(gaps):
    """Full gap list to deduped priority queue. No cap of any kind.

    gaps: iterable of dicts with event_id, field, query and optional
    kickoff_utc, market_count, severity. Duplicate event, field and
    normalised query collapse to one task. Priority is earliest kickoff
    first, then severity, then market count, so the fixtures analysis
    needs soonest fill first.
    """
    seen = {}
    for gap in gaps:
        task = GapTask(
            event_id=str(gap["event_id"]), field=str(gap["field"]),
            query=str(gap["query"]), kickoff_utc=gap.get("kickoff_utc"),
            market_count=int(gap.get("market_count") or 0),
            severity=int(gap.get("severity") or 1))
        seen.setdefault(task.task_id, task)
    far = datetime.max.replace(tzinfo=timezone.utc)
    return sorted(seen.values(),
                  key=lambda t: (t.kickoff or far, -t.severity,
                                 -t.market_count, t.event_id, t.field))


@dataclass
class Route:
    name: str                  # "cloud", "vm", "hp", any egress label
    healthy: bool = True
    pages: int = 1             # browser pages this route can run at once
    cooldown_until: float = 0.0
    captcha_count: int = 0
    usage_limit_count: int = 0
    answered_count: int = 0
    egress: str = None         # vm:stats and vm:shared share vm egress

    @property
    def egress_name(self):
        return self.egress or self.name.split(":", 1)[0]

    def available(self, now):
        return self.healthy and now >= self.cooldown_until and self.pages > 0


def worker_count(tasks, routes, load1, now):
    """Shards to run now, from load headroom and healthy route pages.

    No fixed cap: a quiet machine with many healthy routes runs many
    shards, a loaded machine runs fewer, and the queue length itself is
    the only other bound. At or above the load ceiling one shard still
    runs so backfill never fully stalls behind other work.
    """
    pending = sum(1 for t in tasks if t.status == "pending")
    if pending == 0:
        return 0
    pages = sum(r.pages for r in routes if r.available(now))
    if pages == 0:
        return 0
    headroom = max(0.0, LOAD_CEILING - float(load1))
    by_load = int(math.floor(headroom / LOAD_PER_WORKER)) or 1
    # Not bounded by pending count: one pending task may still need a
    # second route shard to rotate onto after an empty or captcha.
    # Idle shards are filtered out by shard_queue.
    return max(1, min(pages, by_load))


def shard_queue(tasks, routes, load1, now):
    """Split pending tasks into worker shards, round robin by priority.

    Each shard is one browser page answering its queries in sequence.
    Shards are assigned to healthy routes in turn. Returns a list of
    {"route": name, "tasks": [GapTask, ...]}.
    """
    count = worker_count(tasks, routes, load1, now)
    if count == 0:
        return []
    healthy = [r for r in routes if r.available(now)]
    slots = []
    for route in healthy:
        slots.extend([route.name] * route.pages)
    shards = [{"route": slots[i % len(slots)], "tasks": []}
              for i in range(count)]
    pending = [t for t in tasks if t.status == "pending"
               and t.next_retry_at <= now]
    for task in pending:
        # Prefer a route this task has not already answered empty on,
        # then the least loaded shard. Without this a task can be
        # reassigned to the same empty route forever.
        choice = min(shards, key=lambda s: (
            s["route"] in task.empty_routes, len(s["tasks"])))
        choice["tasks"].append(task)
    return [s for s in shards if s["tasks"]]


_TASK_KEYS = {
    "event_id", "field", "query", "kickoff_utc", "market_count",
    "severity", "status", "attempts", "routes_tried", "empty_routes",
    "next_retry_at", "answer_ref", "answer", "agent_id", "last_error",
    "fetched_at", "consumed_by", "consumed_before_hash",
    "consumed_after_hash", "consumed_readback_hash",
    "task_id", "query_hash", "answer_hash"}
_ROUTE_KEYS = {"name", "healthy", "pages", "cooldown_until",
               "captcha_count", "usage_limit_count",
               "answered_count", "egress"}
_checkpoint_locks = {}
_checkpoint_locks_guard = threading.Lock()


def _checkpoint_lock(path):
    key = str(Path(path).resolve())
    with _checkpoint_locks_guard:
        return _checkpoint_locks.setdefault(key, threading.RLock())


def _valid_date(value):
    if not isinstance(value, str) or not _DATE_RE.match(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def _bad(message):
    raise ValueError("checkpoint refused: %s" % message)


def _check_str(value, name, limit=20000, allow_none=False):
    if value is None and allow_none:
        return
    if not isinstance(value, str) or len(value) > limit:
        _bad("%s must be a bounded string" % name)


def _check_int(value, name, low, high):
    if isinstance(value, bool) or not isinstance(value, int) \
            or not low <= value <= high:
        _bad("%s out of bounds" % name)


def _check_number(value, name, low=0.0, high=4102444800.0):
    if isinstance(value, bool) \
            or not isinstance(value, (int, float)) \
            or not math.isfinite(float(value)) \
            or not low <= float(value) <= high:
        _bad("%s out of bounds" % name)


def _validate_task_row(row):
    if not isinstance(row, dict) or set(row) != _TASK_KEYS:
        _bad("task row keys do not match schema")
    _check_str(row["event_id"], "event_id", 500)
    _check_str(row["field"], "field", 500)
    _check_str(row["query"], "query")
    if row["kickoff_utc"] is not None:
        _check_str(row["kickoff_utc"], "kickoff_utc", 100)
        try:
            _parse_time(row["kickoff_utc"])
        except Exception:
            _bad("kickoff_utc is not a time")
    _check_int(row["market_count"], "market_count", 0, 100000)
    _check_int(row["severity"], "severity", 0, 1000)
    if row["status"] not in TASK_STATUSES:
        _bad("unknown task status %r" % (row["status"],))
    _check_int(row["attempts"], "attempts", 0, 10000)
    for key in ("routes_tried", "empty_routes"):
        if not isinstance(row[key], list) or len(row[key]) > 100:
            _bad("%s must be a bounded list" % key)
        for item in row[key]:
            _check_str(item, key, 200)
    _check_number(row["next_retry_at"], "next_retry_at")
    for key in ("answer_ref", "agent_id", "last_error", "fetched_at",
                "consumed_by"):
        _check_str(row[key], key, 2000, allow_none=True)
    if answer_size(row["answer"]) > MAX_ANSWER_BYTES:
        _bad("answer exceeds %d bytes" % MAX_ANSWER_BYTES)
    task = GapTask(**{k: row[k] for k in _TASK_KEYS
                      if k not in ("task_id", "query_hash",
                                   "answer_hash")})
    if row["task_id"] != task.task_id:
        _bad("task_id does not bind event, field and query")
    if row["query_hash"] != query_hash(row["query"]):
        _bad("query_hash mismatch for %s" % row["task_id"])
    if row["answer_hash"] != answer_hash(row["answer"]):
        _bad("answer_hash mismatch for %s" % row["task_id"])
    if row["fetched_at"] is not None:
        try:
            _parse_time(row["fetched_at"])
        except Exception:
            _bad("fetched_at is not a time")
    if row["answer"] is not None and not row["fetched_at"]:
        _bad("answered task %s has no fetched_at" % row["task_id"])
    if row["status"] == "consumed":
        if row["answer"] is None or not row["consumed_by"] \
                or not _HASH_RE.match(row["consumed_before_hash"] or "") \
                or not _HASH_RE.match(row["consumed_after_hash"] or "") \
                or row["consumed_readback_hash"] != row["answer_hash"]:
            _bad("consumed task %s has no reader proof bound to "
                 "its answer" % row["task_id"])
    return task


def _validate_route_row(row):
    if not isinstance(row, dict) or set(row) != _ROUTE_KEYS:
        _bad("route row keys do not match schema")
    _check_str(row["name"], "route name", 200)
    if not isinstance(row["healthy"], bool):
        _bad("route healthy must be boolean")
    _check_int(row["pages"], "route pages", 0, 1024)
    _check_number(row["cooldown_until"], "route cooldown_until")
    _check_int(row["captcha_count"], "captcha_count", 0, 100000)
    _check_int(row["usage_limit_count"], "usage_limit_count", 0, 100000)
    _check_int(row["answered_count"], "answered_count", 0, 1000000)
    _check_str(row["egress"], "egress", 200, allow_none=True)
    return Route(**row)


def stamp_consumed_by_reader(task, reader, before, after,
                             readback=None):
    """Stamp consumed only from a real reader readback.

    The scheduler wrapping its own answer in a bucket is attachment,
    not consumption. A reader such as story selection, Tier 1,
    ratings, Arbiter or report must name itself and show the value
    it read changed from before to after. Returns True when stamped.
    """
    if task.status not in ("answered", "merged"):
        return False
    if not isinstance(reader, str) or not reader.strip():
        return False
    if task.answer is None:
        return False
    if after is None or _canonical_hash(before) == _canonical_hash(after):
        return False
    # The value the reader actually read must be this task answer.
    # Derived after values are fine only with that readback named.
    seen = task.answer if readback is None and after == task.answer \
        else readback
    if seen is None or _canonical_hash(seen) != answer_hash(task.answer):
        return False
    task.status = "consumed"
    task.consumed_by = reader.strip()
    task.consumed_before_hash = _canonical_hash(before)
    task.consumed_after_hash = _canonical_hash(after)
    task.consumed_readback_hash = answer_hash(task.answer)
    return True


class Checkpoint:
    """Resumable queue state on disk, written atomically under lock.

    Strict schema on load: exact keys, types, status enum, bounded
    attempts and answer size, task, query and answer hashes, run
    date binding and reader proof for consumed rows. A tampered,
    stale or legacy checkpoint is refused by name, never trusted.
    """

    def __init__(self, path):
        self.path = Path(path)
        self.lock = _checkpoint_lock(self.path)

    def save(self, tasks, routes, metadata=None):
        metadata = dict(metadata or {})
        if "date" in metadata and metadata["date"] is not None \
                and not _valid_date(metadata["date"]):
            _bad("metadata date must be YYYY-MM-DD")
        rows = []
        for task in tasks:
            if answer_size(task.answer) > MAX_ANSWER_BYTES:
                _bad("answer exceeds %d bytes" % MAX_ANSWER_BYTES)
            if task.status == "consumed" and not task.consumed_by:
                _bad("consumed task %s has no reader proof"
                     % task.task_id)
            rows.append(dict(
                asdict(task), task_id=task.task_id,
                query_hash=query_hash(task.query),
                answer_hash=answer_hash(task.answer)))
        with _ROUTE_LOCK:
            route_rows = [asdict(route) for route in routes]
        payload = {
            "schema": CHECKPOINT_SCHEMA, "tasks": rows,
            "routes": route_rows,
            "metadata": metadata,
            "event_set_hash": _canonical_hash(sorted(
                {task.event_id for task in tasks})),
            "saved_at": _iso(datetime.now(timezone.utc))}
        # Validate our own payload before it reaches disk.
        for row in rows:
            _validate_task_row(row)
        for row in payload["routes"]:
            _validate_route_row(row)
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            lock_path = self.path.with_name(self.path.name + ".lock")
            with open(lock_path, "a+") as lock_handle:
                fcntl.flock(lock_handle, fcntl.LOCK_EX)
                tmp = self.path.with_name(
                    "%s.tmp-%d-%s" % (self.path.name, os.getpid(),
                                      uuid.uuid4().hex))
                try:
                    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT
                                 | os.O_EXCL, 0o600)
                    with os.fdopen(fd, "w", encoding="utf-8") as handle:
                        handle.write(json.dumps(payload, indent=1))
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.replace(tmp, self.path)
                    os.chmod(self.path, 0o600)
                    dir_fd = os.open(self.path.parent, os.O_RDONLY)
                    try:
                        os.fsync(dir_fd)
                    finally:
                        os.close(dir_fd)
                finally:
                    try:
                        tmp.unlink()
                    except FileNotFoundError:
                        pass
        return payload

    def load_state(self, expected_date=None):
        if not self.path.exists():
            return {"tasks": [], "routes": [], "metadata": {}}
        if self.path.is_symlink():
            _bad("checkpoint path is a symlink")
        if self.path.stat().st_size > 64 * 1024 * 1024:
            _bad("checkpoint file too large")
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except ValueError as exc:
            _bad("checkpoint is not valid JSON (%s)" % exc)
        if not isinstance(payload, dict) or set(payload) != {
                "schema", "tasks", "routes", "metadata",
                "event_set_hash", "saved_at"}:
            _bad("top-level keys do not match schema")
        if payload["schema"] != CHECKPOINT_SCHEMA:
            _bad("unsupported checkpoint schema %r"
                 % (payload["schema"],))
        if not isinstance(payload["tasks"], list) \
                or not isinstance(payload["routes"], list) \
                or not isinstance(payload["metadata"], dict):
            _bad("tasks, routes and metadata have wrong types")
        metadata = payload["metadata"]
        date = metadata.get("date")
        if date is not None and not _valid_date(date):
            _bad("metadata date must be YYYY-MM-DD")
        if expected_date is not None and date != expected_date:
            _bad("stale checkpoint date %r, expected %r"
                 % (date, expected_date))
        tasks = [_validate_task_row(row) for row in payload["tasks"]]
        if len({task.task_id for task in tasks}) != len(tasks):
            _bad("duplicate task_id rows")
        for row in payload["routes"]:
            _validate_route_row(row)
        want = _canonical_hash(sorted({task.event_id
                                       for task in tasks}))
        if payload["event_set_hash"] != want:
            _bad("event_set_hash mismatch")
        return payload

    def load(self, expected_date=None):
        payload = self.load_state(expected_date=expected_date)
        tasks = [_validate_task_row(row)
                 for row in payload.get("tasks", [])]
        for task in tasks:
            if task.status == "in_progress":
                task.status = "pending"
                task.agent_id = None
        routes = [_validate_route_row(row)
                  for row in payload.get("routes", [])]
        return tasks, routes

def backoff_seconds(attempts, task_id):
    """Exponential backoff with deterministic jitter, pacing floor kept."""
    base = min(BACKOFF_CAP_S, BACKOFF_BASE_S * (2 ** max(0, attempts - 1)))
    jitter = (int(task_id[:4], 16) % 200) / 100.0
    return base + jitter


def analysis_gate(tasks, now, named_deadline):
    """Decide what analysis waits for. Returns a plain decision dict.

    Analysis waits only for pending gaps whose kickoff buffer deadline
    falls at or before the named analysis deadline. Fixtures kicking
    off later never block analysis. Their backfill keeps running and
    merges late before the Arbiter or slips. Fixtures already inside
    the buffer do not block either, because waiting cannot make their
    answer usable today.
    """
    now = _parse_time(now)
    named_deadline = _parse_time(named_deadline)
    blocking, continuing, expired = [], [], []
    for task in tasks:
        if task.status not in ("pending", "in_progress"):
            continue
        deadline = task.deadline
        if deadline is not None and deadline <= now:
            expired.append(task.task_id)
        elif deadline is not None and deadline <= named_deadline:
            blocking.append(task.task_id)
        else:
            continuing.append(task.task_id)
    wait_until = named_deadline if blocking else now
    return {"wait": bool(blocking),
            "wait_until_utc": _iso(wait_until),
            "blocking_task_ids": blocking,
            "continuing_task_ids": continuing,
            "expired_task_ids": expired}


def late_merge_allowed(task, now, stage):
    """An answer merges late only before Arbiter or slips and outside
    the kickoff buffer. Anything later is recorded, never silently used."""
    if stage not in ("before_arbiter", "before_slips", "analysis"):
        return False
    deadline = task.deadline
    return deadline is None or _parse_time(now) < deadline


def _read_dotted(bucket, dotted):
    node = bucket
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def census(tasks):
    counts = {"gap": len(tasks), "pending": 0, "answered": 0,
              "merged": 0, "consumed": 0, "late_unmerged": 0,
              "expired": 0, "quarantined": 0, "unavailable": 0}
    for task in tasks:
        if task.status in ("pending", "in_progress"):
            counts["pending"] += 1
        elif task.status in counts:
            counts[task.status] += 1
    counts["expired"] = counts["late_unmerged"]
    return counts


def is_blocked_answer(value):
    """True when an asker result is a captcha or blocked page.

    A bare captcha word inside lawful structured JSON is data, not
    a block. Strong challenge phrases block. Bare captcha or
    recaptcha blocks only a short non-JSON page, never an answer
    that parses as JSON or long prose mentioning the word.
    """
    if isinstance(value, dict):
        return value.get("status") in ("captcha", "blocked",
                                       "route_blocked")
    raw = str(value or "").strip()
    text = raw.lower()
    if raw[:1] in ("{", "["):
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict) and parsed.get("status") in (
                "captcha", "blocked", "route_blocked"):
            return True
        if isinstance(parsed, (dict, list)):
            # Bare captcha word in lawful JSON is data. Strong
            # challenge phrases are a block payload, not data.
            return any(marker in text for marker in BLOCKED_MARKERS)
    if any(marker in text for marker in BLOCKED_MARKERS):
        return True
    if ("captcha" in text or "recaptcha" in text) \
            and len(raw) <= 300:
        return True
    return False


def _normalise_notice_text(value):
    text = str(value or "").lower().replace("-", " ").replace("_", " ")
    return " ".join(text.split())


def is_usage_limit_answer(value, _depth=0):
    """True when AI Mode refused for usage limit, not with data.

    The 24 Dec 2026 answer was "Unlock more AI Mode access. Your
    usage limit resets at 14:04 WAT." That text must never be parsed
    or consumed as fixture data. Wording variants, nested rows, any
    text-bearing field and a 429 code in any shape count too. A
    genuine answer that merely mentions a usage limit is discarded
    with its route: fail closed, named here so nobody mistakes it
    for proof the route was limited.
    """
    if _depth > 6:
        return False
    if isinstance(value, dict):
        status = _normalise_notice_text(value.get("status"))
        if status in ("usage limit", "rate limited", "rate limit"):
            return True
        for key in ("code", "status_code", "error_code"):
            if str(value.get(key) or "").strip() == "429":
                return True
        return any(is_usage_limit_answer(nested, _depth + 1)
                   for nested in value.values())
    if isinstance(value, (list, tuple)):
        return any(is_usage_limit_answer(item, _depth + 1)
                   for item in value)
    text = _normalise_notice_text(value)
    return any(marker in text for marker in USAGE_LIMIT_MARKERS)


def usage_limit_reset_epoch(value, now_epoch):
    """Reset epoch stated by a usage-limit answer, or None.

    Reads clock times with optional am or pm, seconds, tomorrow and
    a stated date, plus compound and compact durations such as
    "1 hour 30 minutes", "1h30m" and "2 days". West Africa Time is
    UTC+1. A stated clock time already past today means its next
    occurrence, so a route is never retried before its reset. Zero
    or unparseable durations return None and the caller applies the
    standard route cooldown instead of retrying at once.
    """
    if isinstance(value, dict):
        for key in ("cooldown_until", "reset_at_epoch", "reset_epoch"):
            stated = value.get(key)
            if isinstance(stated, str):
                try:
                    stated = float(stated)
                except ValueError:
                    stated = None
            if isinstance(stated, (int, float)) and stated > now_epoch:
                return float(stated)
        for nested in value.values():
            found = usage_limit_reset_epoch(nested, now_epoch)
            if found is not None:
                return found
        return None
    if isinstance(value, (list, tuple)):
        for nested in value:
            found = usage_limit_reset_epoch(nested, now_epoch)
            if found is not None:
                return found
        return None
    text = _normalise_notice_text(value)
    match = re.search(r"resets? in (.+?)(?:\.|$)", text)
    if match:
        total = 0.0
        for amount, unit in re.findall(
                r"(\d+(?:\.\d+)?)\s*(days?|hours?|hrs?|h|minutes?|"
                r"mins?|m|seconds?|secs?|s)(?![a-z])", match.group(1)):
            scale = 86400 if unit.startswith("day") else \
                3600 if unit.startswith(("hour", "hr")) or unit == "h" \
                else 60 if unit.startswith(("minute", "min")) \
                or unit == "m" else 1
            total += float(amount) * scale
        return now_epoch + total if total > 0 else None
    match = re.search(
        r"resets? (?:on )?(?:(\d{1,2}) "
        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
        r"(?: (\d{4}))? )?"
        r"(tomorrow )?(?:at )?(\d{1,2}):(\d{2})"
        r"(?::(\d{2}))?\s*(am|pm)?\s*(wat|utc|gmt)?", text)
    if not match:
        return None
    hour, minute = int(match.group(5)), int(match.group(6))
    second = int(match.group(7) or 0)
    meridiem = match.group(8)
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem == "pm" else 0)
    if hour > 23 or minute > 59 or second > 59:
        return None
    offset = 3600 if (match.group(9) or "wat") == "wat" else 0
    now_dt = datetime.fromtimestamp(now_epoch, tz=timezone.utc)
    reset_dt = now_dt.replace(hour=hour, minute=minute, second=second,
                              microsecond=0)
    if match.group(1):
        month = ("jan feb mar apr may jun jul aug sep oct nov dec"
                 .split().index(match.group(2)) + 1)
        try:
            reset_dt = reset_dt.replace(
                month=month, day=int(match.group(1)),
                year=int(match.group(3)) if match.group(3)
                else reset_dt.year)
        except ValueError:
            return None
        if not match.group(3) and \
                reset_dt.timestamp() - offset <= now_epoch:
            try:
                reset_dt = reset_dt.replace(year=reset_dt.year + 1)
            except ValueError:
                return None
    reset = reset_dt.timestamp() - offset
    if match.group(4):
        reset += 86400
    while reset <= now_epoch:
        reset += 86400
    return reset


def _sane_cooldown(value, now_epoch):
    """Child-stated cooldown checked before the parent trusts it.

    Past, non-numeric or absurd values become the standard route
    cooldown from now. A route is never relaunched at once because
    a child result said so, and never parked for years either.
    """
    try:
        stated = float(value)
    except (TypeError, ValueError):
        stated = None
    if stated is None or stated != stated or stated in (
            float("inf"), float("-inf")) or stated <= now_epoch:
        return now_epoch + ROUTE_COOLDOWN_S
    return min(stated, now_epoch + 86400)


def close_asker(asker):
    """Close page, context, browser and asker, best effort, once each.

    Imported Oracle askers expose close(), which closes their browser
    and Playwright driver. Other askers may expose public page,
    context or browser objects. Private Oracle internals are not
    touched. A blocked asker is discarded by the caller after this.
    """
    if asker is None:
        return {"closed": False, "close_failed": True,
                "errors": ["no asker to close"]}
    errors = []
    closed_any = False
    seen = set()
    targets = []
    for attr in ("page", "context", "browser"):
        target = getattr(asker, attr, None)
        if target is not None and id(target) not in seen:
            targets.append(target)
            seen.add(id(target))
    if id(asker) not in seen:
        targets.append(asker)
    attempted = 0
    for target in targets:
        close = getattr(target, "close", None)
        if not callable(close):
            continue
        attempted += 1
        try:
            result = close()
            if inspect.isawaitable(result):
                import asyncio
                asyncio.run(result)
            closed_any = True
        except Exception as exc:  # close failure never reuses agent
            errors.append("%s: %s" % (type(exc).__name__, exc))
    if attempted == 0:
        errors.append("no close method on asker, page, context "
                      "or browser")
    closed = attempted > 0 and not errors
    return {"closed": closed, "close_failed": not closed,
            "errors": errors}


def _expire_tasks(tasks, now_dt):
    expired = []
    for task in tasks:
        if task.status in ("pending", "in_progress"):
            if task.deadline is not None and task.deadline <= now_dt:
                task.status = "late_unmerged"
                task.agent_id = None
                task.last_error = "expired inside thirty-minute kickoff buffer"
                expired.append(task.task_id)
    return expired


def run_route_agent_attempt(tasks, route_name, agent_id, asker_factory,
                            merge, bucket_for, *, clock=time.time,
                            stage="analysis", checkpoint=None,
                            all_tasks=None, routes=None, metadata=None):
    """One Python route agent attempt over one sequential shard.

    The agent creates exactly one fresh asker and browser. It asks
    its assigned exact queries in sequence on that page. Answered
    work is checkpointed before the next query. Captcha closes the
    asker immediately, leaves the current and remaining queries
    pending, and returns EXIT_CAPTCHA. The parent must discard this
    agent and spawn a different child process. No solver, no cap.
    """
    assigned = list(tasks or [])
    answers = {}
    answered_ids = []
    empty_ids = []
    status = "complete"
    exit_code = EXIT_OK
    error = None
    asker = None
    close_record = {"closed": False, "errors": []}
    cooldown_until = None
    now_dt = datetime.fromtimestamp(clock(), tz=timezone.utc)
    expired_ids = _expire_tasks(assigned, now_dt)
    live = [t for t in assigned if t.status in ("pending", "in_progress")]
    try:
        if live:
            asker = asker_factory(route_name, agent_id)
            ask = getattr(asker, "ask", asker)
            if not callable(ask):
                raise TypeError("asker_factory returned no callable ask")
            for task in live:
                now_dt = datetime.fromtimestamp(clock(), tz=timezone.utc)
                if task.deadline is not None and task.deadline <= now_dt:
                    task.status = "late_unmerged"
                    task.agent_id = None
                    expired_ids.append(task.task_id)
                    continue
                task.status = "in_progress"
                task.agent_id = agent_id
                task.attempts += 1
                if route_name not in task.routes_tried:
                    task.routes_tried.append(route_name)
                try:
                    raw = ask(task.query)
                except Exception as exc:
                    status = "crash"
                    exit_code = EXIT_CHILD_CRASH
                    error = "%s: %s" % (type(exc).__name__, exc)
                    task.status = "pending"
                    task.agent_id = None
                    task.last_error = "child crash: %s" % error
                    task.next_retry_at = clock()
                    break
                if is_usage_limit_answer(raw):
                    status = "usage_limit"
                    exit_code = EXIT_USAGE_LIMIT
                    error = "usage limit on route %s" % route_name
                    task.status = "pending"
                    task.agent_id = None
                    task.last_error = error
                    task.next_retry_at = clock()
                    cooldown_until = usage_limit_reset_epoch(
                        raw, clock()) or clock() + ROUTE_COOLDOWN_S
                    # Close before checkpointing or returning. This
                    # browser and agent are never reused. The parent
                    # switches route now or waits until the reset.
                    close_record = close_asker(asker)
                    asker = None
                    break
                if is_blocked_answer(raw):
                    status = "captcha"
                    exit_code = EXIT_CAPTCHA
                    error = "captcha on route %s" % route_name
                    task.status = "pending"
                    task.agent_id = None
                    task.last_error = error
                    task.next_retry_at = clock()
                    # Close before checkpointing or returning. This
                    # browser and agent are never reused.
                    close_record = close_asker(asker)
                    asker = None
                    break
                if isinstance(raw, dict):
                    raw_status = raw.get("status")
                    answer = raw.get("answer")
                    answer_ref = raw.get("answer_ref")
                    raw_error = raw.get("error")
                else:
                    raw_status = "answered" if str(raw or "").strip() \
                        else "empty"
                    answer = raw
                    answer_ref = None
                    raw_error = None
                if raw_status == "answered" and answer is not None \
                        and str(answer).strip() != "" \
                        and answer_size(answer) > MAX_ANSWER_BYTES:
                    task.status = "quarantined"
                    task.agent_id = None
                    task.last_error = (
                        "answer_too_large: %d bytes over %d bound"
                        % (answer_size(answer), MAX_ANSWER_BYTES))
                elif raw_status == "answered" and answer is not None \
                        and str(answer).strip() != "":
                    answers[task.task_id] = answer
                    task.answer = answer
                    task.answer_ref = answer_ref
                    task.fetched_at = _iso(datetime.fromtimestamp(
                        clock(), tz=timezone.utc))
                    merge(task, answer)
                    # Merged only. Consumed needs a real reader
                    # readback through stamp_consumed_by_reader.
                    task.status = "merged"
                    task.agent_id = None
                    task.last_error = None
                    answered_ids.append(task.task_id)
                elif raw_status == "empty" or not str(answer or "").strip():
                    task.status = "pending"
                    task.agent_id = None
                    if route_name not in task.empty_routes:
                        task.empty_routes.append(route_name)
                    task.last_error = str(raw_error or
                                          "empty on route %s" % route_name)
                    task.next_retry_at = clock()
                    empty_ids.append(task.task_id)
                else:
                    task.status = "pending"
                    task.agent_id = None
                    task.last_error = str(raw_error or raw_status)
                    task.next_retry_at = clock() + backoff_seconds(
                        task.attempts, task.task_id)
                if checkpoint is not None:
                    checkpoint.save(all_tasks or assigned, routes or [],
                                    metadata=metadata or {})
    except Exception as exc:
        status = "crash"
        exit_code = EXIT_CHILD_CRASH
        error = "%s: %s" % (type(exc).__name__, exc)
        for task in live:
            if task.status == "in_progress":
                task.status = "pending"
                task.agent_id = None
                task.last_error = "child crash: %s" % error
                task.next_retry_at = clock()
    finally:
        if asker is not None:
            close_record = close_asker(asker)
            asker = None
    pending = [t for t in assigned
               if t.status in ("pending", "in_progress")]
    for task in pending:
        task.status = "pending"
        task.agent_id = None
    if checkpoint is not None:
        checkpoint.save(all_tasks or assigned, routes or [],
                        metadata=metadata or {})
    return {"status": status, "exit_code": exit_code,
            "agent_id": agent_id, "route": route_name,
            "pid": os.getpid(), "closed": close_record["closed"],
            "close_failed": close_record.get("close_failed", False),
            "close_errors": close_record["errors"],
            "answers": answers, "answered_task_ids": answered_ids,
            "empty_task_ids": empty_ids,
            "pending_task_ids": [t.task_id for t in pending],
            "pending_queries": [t.query for t in pending],
            "expired_task_ids": expired_ids, "error": error,
            "cooldown_until": (cooldown_until if cooldown_until
                               else clock() + ROUTE_COOLDOWN_S
                               if status == "captcha" else None)}


def supervise_route_agents(tasks, routes, child_launcher, merge,
                           bucket_for, *, load1=0.0, clock=time.time,
                           sleep=time.sleep, checkpoint=None,
                           stage="analysis", max_rounds=None,
                           wait_until_epoch=None, child_timeout_s=None,
                           checkpoint_state=None, shard_routes=None,
                           deadline_epoch=None):
    """Parent supervisor for separate Python route-agent children.

    child_launcher(route_name, task_ids, agent_id, nonce=nonce)
    starts one child process and returns a process handle with
    wait(), terminate(), kill() and optionally result(). The result
    is accepted only when agent, route, process nonce and process
    identifier match the launch record, and only for assigned task
    identifiers. Extra or unbound answers are rejected by name.
    Exit code outranks child status text. Parent clock owns
    cooldown and expiry. Captcha exit cools the whole egress and
    the next round spawns a different agent on a healthy route.
    Crash exit resumes exact pending tasks with a different agent.
    Merged is not consumed: consumed needs a real reader readback.
    """
    route_by_name = {r.name: r for r in routes}
    agents = []

    def save_checkpoint(status=None):
        if checkpoint is None:
            return
        # One lock around snapshot and save: kind supervisors share
        # one checkpoint and must not snapshot mixed task state.
        with checkpoint.lock:
            _save_checkpoint_locked(status)

    def _save_checkpoint_locked(status=None):
        # Nonce never reaches disk: a child reads the checkpoint,
        # so a stored nonce would let it forge a bound result.
        safe_agents = [{key: value for key, value in record.items()
                        if key != "nonce"} for record in agents]
        if checkpoint_state is not None:
            state_tasks, state_routes, state_metadata = checkpoint_state()
            metadata = dict(state_metadata or {})
            metadata.setdefault("agents", safe_agents)
            if status:
                metadata["status"] = status
            checkpoint.save(state_tasks, state_routes, metadata=metadata)
        else:
            metadata = {"agents": safe_agents}
            if status:
                metadata["status"] = status
            checkpoint.save(tasks, routes, metadata=metadata)

    expired_ids = []
    rejected_ids = []
    crash_streak = {}
    launch_failures = {}
    rounds = 0
    final_status = "complete"
    while True:
        now = clock()
        now_dt = datetime.fromtimestamp(now, tz=timezone.utc)
        expired_ids.extend(_expire_tasks(tasks, now_dt))
        pending = [t for t in tasks
                   if t.status in ("pending", "in_progress")]
        if not pending:
            final_status = "complete"
            break
        if deadline_epoch is not None and now >= deadline_epoch:
            final_status = "deadline"
            break
        active_routes = shard_routes or routes
        if active_routes and all(not route.healthy
                                 for route in active_routes):
            final_status = "all_routes_unhealthy"
            break
        with _ROUTE_LOCK:
            shards = shard_queue(tasks, active_routes, load1, now)
        if not shards:
            cooling = [r for r in active_routes
                       if not r.healthy or r.cooldown_until > now]
            wake_values = [r.cooldown_until for r in cooling
                           if r.cooldown_until > now]
            wake_values += [t.next_retry_at for t in pending
                            if t.next_retry_at > now]
            wake = min(wake_values) if wake_values else None
            if wake is not None and wait_until_epoch is not None \
                    and wake <= wait_until_epoch:
                sleep(max(0.0, wake - now))
                continue
            final_status = ("all_routes_unhealthy" if active_routes
                            and all(not route.healthy
                                    for route in active_routes)
                            else "all_routes_cooldown" if cooling
                            else "waiting_retry")
            break
        handles = []
        for shard in shards:
            agent_id = "agent-%s" % uuid.uuid4().hex
            nonce = secrets.token_hex(32)
            task_ids = [t.task_id for t in shard["tasks"]]
            for task in shard["tasks"]:
                task.status = "in_progress"
                task.agent_id = agent_id
            record = {"agent_id": agent_id, "route": shard["route"],
                      "task_ids": task_ids, "status": "running",
                      "nonce": nonce, "started_at": clock(),
                      "rejected_task_ids": []}
            agents.append(record)
            try:
                save_checkpoint()
            except Exception:
                for _shard, _record, _handle in handles:
                    if _handle is not None:
                        try:
                            _handle.terminate()
                        except Exception:
                            pass
                        try:
                            _handle.wait(timeout=5)
                        except Exception:
                            try:
                                _handle.kill()
                            except Exception:
                                pass
                raise
            try:
                params = inspect.signature(child_launcher).parameters
                if "nonce" in params or any(
                        param.kind == inspect.Parameter.VAR_KEYWORD
                        for param in params.values()):
                    handle = child_launcher(shard["route"], task_ids,
                                            agent_id, nonce=nonce)
                else:
                    handle = child_launcher(shard["route"], task_ids,
                                            agent_id)
            except Exception as exc:
                handle = None
                record.update(status="crash", exit_code=EXIT_CHILD_CRASH,
                              error="%s: %s" % (type(exc).__name__, exc))
                # Repeated launch failure is a broken route, not a
                # reason to spin forever spawning dead children.
                streak = launch_failures.get(shard["route"], 0) + 1
                launch_failures[shard["route"]] = streak
                route = route_by_name.get(shard["route"])
                with _ROUTE_LOCK:
                    if route is not None and streak >= 2:
                        route.healthy = False
                        record["route_unhealthy"] = True
                    # First failure retries at once with a different
                    # agent. Second consecutive failure marks the
                    # route unhealthy above and the loop stops.
                for task in shard["tasks"]:
                    task.status = "pending"
                    task.agent_id = None
                    task.last_error = "child launch crash: %s" % record["error"]
                    task.next_retry_at = clock()
            if handle is not None:
                launch_failures[shard["route"]] = 0
            handles.append((shard, record, handle))
        try:
            for handle_index, (shard, record, handle) in \
                    enumerate(handles):
                if handle is None:
                    continue
                try:
                    timeout = child_timeout_s
                    if deadline_epoch is not None:
                        remaining = deadline_epoch - clock()
                        timeout = remaining if timeout is None else min(
                            timeout, remaining)
                    if timeout is None:
                        exit_code = handle.wait()
                    elif timeout <= 0:
                        raise subprocess.TimeoutExpired(
                            cmd=record["agent_id"], timeout=timeout)
                    else:
                        exit_code = handle.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    record["timeout"] = True
                    try:
                        handle.terminate()
                        exit_code = handle.wait(timeout=5)
                    except Exception:
                        try:
                            handle.kill()
                        except Exception:
                            pass
                        try:
                            exit_code = handle.wait(timeout=5)
                        except Exception:
                            exit_code = EXIT_CHILD_CRASH
                    if exit_code == 0:
                        exit_code = EXIT_CHILD_CRASH
                    poll = getattr(handle, "poll", None)
                    if callable(poll) and poll() is None:
                        record["surviving_pid"] = getattr(handle, "pid",
                                                          None)
                except Exception as exc:
                    exit_code = EXIT_CHILD_CRASH
                    record["error"] = "%s: %s" % (type(exc).__name__, exc)
                result = {}
                result_fn = getattr(handle, "result", None)
                if callable(result_fn):
                    try:
                        result = result_fn() or {}
                    except Exception as exc:
                        result = {"error": "%s: %s" %
                                  (type(exc).__name__, exc)}
                if not isinstance(result, dict):
                    result = {"error": "child result is not an object"}
                if exit_code is None:
                    exit_code = EXIT_CHILD_CRASH
                # Exit code from the operating system outranks any
                # status text the child wrote about itself.
                status = ("captcha" if exit_code == EXIT_CAPTCHA else
                          "usage_limit"
                          if exit_code == EXIT_USAGE_LIMIT else
                          "complete" if exit_code == 0 else "crash")
                binding_errors = []
                if result.get("agent_id") != record["agent_id"]:
                    binding_errors.append("agent_id mismatch")
                if result.get("route") != shard["route"]:
                    binding_errors.append("route mismatch")
                if result.get("nonce") != record["nonce"]:
                    binding_errors.append("nonce mismatch")
                handle_pid = getattr(handle, "pid", None)
                if handle_pid is not None \
                        and result.get("pid") != handle_pid:
                    binding_errors.append("pid mismatch")
                if result.get("binding_error"):
                    binding_errors.append(str(result["binding_error"]))
                for list_key in ("pending_task_ids", "empty_task_ids",
                                 "rejected_task_ids", "expired_task_ids"):
                    value = result.get(list_key)
                    if value is not None and (
                            not isinstance(value, list)
                            or any(not isinstance(item, str)
                                   for item in value)):
                        binding_errors.append("%s malformed" % list_key)
                        result[list_key] = []
                assigned_claim = result.get("assigned_task_ids")
                if not isinstance(assigned_claim, list) \
                        or any(not isinstance(item, str)
                               for item in assigned_claim) \
                        or len(assigned_claim) != len(record["task_ids"]) \
                        or set(assigned_claim) != set(record["task_ids"]):
                    binding_errors.append("assigned_task_ids mismatch")
                answers_claim = result.get("answers") \
                    if isinstance(result.get("answers"), dict) else {}
                query_hashes = result.get("query_hashes")
                if not isinstance(query_hashes, dict):
                    binding_errors.append("query_hashes missing")
                    query_hashes = {}
                else:
                    by_task = {task.task_id: task
                               for task in shard["tasks"]}
                    for task in shard["tasks"]:
                        if query_hashes.get(task.task_id) != \
                                query_hash(task.query):
                            binding_errors.append(
                                "query_hash mismatch for %s" % task.task_id)
                    kickoffs = result.get("kickoffs")
                    if not isinstance(kickoffs, dict):
                        binding_errors.append("kickoffs missing")
                    else:
                        for task in shard["tasks"]:
                            if kickoffs.get(task.task_id) != \
                                    task.kickoff_utc:
                                binding_errors.append(
                                    "kickoff mismatch for %s"
                                    % task.task_id)
                    answer_hashes = result.get("answer_hashes")
                    if answers_claim and not isinstance(answer_hashes, dict):
                        binding_errors.append("answer_hashes missing")
                    elif isinstance(answer_hashes, dict):
                        for task_id, answer in answers_claim.items():
                            if task_id in by_task and answer_hashes.get(
                                    task_id) != answer_hash(answer):
                                binding_errors.append(
                                    "answer_hash mismatch for %s" % task_id)
                answers = result.get("answers") or {}
                if not isinstance(answers, dict):
                    binding_errors.append("answers is not an object")
                    answers = {}
                assigned_ids = set(record["task_ids"])
                rejected = [str(task_id) for task_id in answers
                            if task_id not in assigned_ids]
                rejected += [str(task_id) for task_id in
                             (result.get("rejected_task_ids") or [])]
                if binding_errors:
                    rejected += [str(task_id) for task_id in answers
                                 if task_id in assigned_ids]
                    answers = {}
                    if status == "complete":
                        status = "crash"
                record.update(
                    status=status, exit_code=exit_code,
                    pid=handle_pid if handle_pid is not None
                    else result.get("pid"),
                    closed=result.get("closed"),
                    close_failed=result.get("close_failed"),
                    close_errors=result.get("close_errors"),
                    pending_task_ids=[task_id for task_id in
                                      (result.get("pending_task_ids") or [])
                                      if task_id in assigned_ids],
                    rejected_task_ids=sorted(set(rejected)),
                    binding_error="; ".join(binding_errors) or None,
                    error=result.get("error") or record.get("error"))
                rejected_ids.extend(record["rejected_task_ids"])
                by_id = {t.task_id: t for t in shard["tasks"]}
                answered_now = 0
                for task_id, answer in list(answers.items()):
                    if answer is None or (isinstance(answer, str)
                                          and not answer.strip()) \
                            or is_blocked_answer(answer) \
                            or is_usage_limit_answer(answer):
                        if is_blocked_answer(answer):
                            status = "captcha"
                            record["status"] = "captcha"
                        elif is_usage_limit_answer(answer) \
                                and status != "captcha":
                            status = "usage_limit"
                            record["status"] = "usage_limit"
                            record["notice_in_answers"] = sorted(set(
                                record.get("notice_in_answers") or []
                                + [task_id]))
                            if not result.get("cooldown_until"):
                                result["cooldown_until"] = \
                                    usage_limit_reset_epoch(
                                        answer, clock())
                        record["rejected_task_ids"] = sorted(set(
                            record["rejected_task_ids"] + [task_id]))
                        rejected_ids.append(task_id)
                        del answers[task_id]
                for task_id, answer in answers.items():
                    task = by_id.get(task_id)
                    if task is None or task.status in DONE_STATUSES:
                        continue
                    if answer_size(answer) > MAX_ANSWER_BYTES:
                        task.status = "quarantined"
                        task.agent_id = None
                        task.last_error = "answer_too_large"
                        record["rejected_task_ids"] = sorted(set(
                            record["rejected_task_ids"] + [task_id]))
                        rejected_ids.append(task_id)
                        continue
                    task.answer = answer
                    # Parent clock owns fetched time. Child time text
                    # is not trusted for freshness.
                    task.fetched_at = _iso(datetime.fromtimestamp(
                        clock(), tz=timezone.utc))
                    try:
                        merge(task, answer)
                    except Exception as exc:
                        task.answer = None
                        task.fetched_at = None
                        task.status = "pending"
                        task.agent_id = None
                        task.last_error = "merge failed: %s: %s" % (
                            type(exc).__name__, exc)
                        record["error"] = task.last_error
                        if status == "complete":
                            status = "crash"
                            record["status"] = "crash"
                        continue
                    # Merged only. Bucket readback by the scheduler
                    # itself is attachment, never consumption proof.
                    task.status = "merged"
                    task.agent_id = None
                    task.last_error = None
                    answered_now += 1
                route = route_by_name.get(shard["route"])
                unexplained = [task for task in shard["tasks"]
                               if task.status not in DONE_STATUSES
                               and task.task_id not in {
                                   item for item in
                                   (result.get("empty_task_ids") or [])
                                   if isinstance(item, str)}]
                if status == "complete" and unexplained \
                        and not binding_errors:
                    # Complete with unexplained pending is no progress.
                    # Treat as crash so backoff and the unhealthy stop
                    # bound child spawning.
                    status = "crash"
                    record["status"] = "crash"
                    record["error"] = record.get("error") or (
                        "child complete with unexplained pending tasks")
                if status in ("usage_limit", "captcha"):
                    # Sibling shards still asking on the same blocked
                    # egress stop now. Their unanswered work stays
                    # pending for a different agent or the reset.
                    _egress = route.egress_name if route else \
                        shard["route"].split(":", 1)[0]
                    for _sib_shard, _sib_record, _sib_handle in \
                            handles[handle_index + 1:]:
                        if _sib_handle is None:
                            continue
                        _sib_route = route_by_name.get(_sib_shard["route"])
                        _sib_egress = (_sib_route.egress_name
                                       if _sib_route else
                                       _sib_shard["route"].split(
                                           ":", 1)[0])
                        if _sib_egress == _egress:
                            try:
                                _sib_handle.terminate()
                                _sib_record["terminated_sibling"] = True
                            except Exception:
                                pass
                if status == "usage_limit":
                    cooldown_until = _sane_cooldown(
                        result.get("cooldown_until"), clock())
                    if result.get("closed") is not True:
                        record["close_unproven"] = True
                    egress = route.egress_name if route else \
                        shard["route"].split(":", 1)[0]
                    with _ROUTE_LOCK:
                        for candidate in routes:
                            if candidate.egress_name == egress:
                                candidate.usage_limit_count += 1
                                candidate.cooldown_until = max(
                                    candidate.cooldown_until,
                                    cooldown_until)
                    record["cooldown_until"] = cooldown_until
                    record["discarded"] = True
                    crash_streak[shard["route"]] = 0
                elif status == "captcha":
                    # Parent clock owns cooldown. Child cooldown text
                    # can neither stall the queue nor defeat cooling.
                    cooldown_until = clock() + ROUTE_COOLDOWN_S
                    egress = route.egress_name if route else \
                        shard["route"].split(":", 1)[0]
                    with _ROUTE_LOCK:
                        for candidate in routes:
                            if candidate.egress_name == egress:
                                candidate.captcha_count += 1
                                candidate.cooldown_until = max(
                                    candidate.cooldown_until, cooldown_until)
                    record["cooldown_until"] = cooldown_until
                    record["discarded"] = True
                elif status == "crash":
                    streak = crash_streak.get(shard["route"], 0) + 1
                    if answered_now:
                        streak = 0
                    crash_streak[shard["route"]] = streak
                    record["discarded"] = True
                    if streak >= 3 and route is not None or (
                            streak >= 2 and route is not None
                            and "unexplained pending" in str(
                                record.get("error") or "")):
                        with _ROUTE_LOCK:
                            route.healthy = False
                        record["route_unhealthy"] = True
                    elif streak >= 2 and route is not None:
                        with _ROUTE_LOCK:
                            route.cooldown_until = max(
                                route.cooldown_until,
                                clock() + min(BACKOFF_CAP_S,
                                              BACKOFF_BASE_S
                                              * (2 ** streak)))
                        record["cooldown_until"] = route.cooldown_until
                else:
                    crash_streak[shard["route"]] = 0
                empty_ids = {task_id for task_id in
                             (result.get("empty_task_ids") or [])
                             if task_id in assigned_ids} \
                    if not binding_errors else set()
                for task in shard["tasks"]:
                    if task.status in DONE_STATUSES:
                        continue
                    task.status = "pending"
                    task.agent_id = None
                    if task.task_id in empty_ids:
                        if shard["route"] not in task.empty_routes:
                            task.empty_routes.append(shard["route"])
                        tried_egress = {name.split(":", 1)[0]
                                        for name in task.empty_routes}
                        all_egress = {r.egress_name for r in routes}
                        if tried_egress >= all_egress:
                            task.status = "unavailable"
                            task.last_error = "empty on every route"
                        else:
                            task.next_retry_at = clock()
                    elif status in ("captcha", "crash",
                                      "usage_limit"):
                        task.next_retry_at = clock()
                        if not task.last_error:
                            task.last_error = record.get("error") or status
                # Expiry is parent-owned: assigned tasks only, and
                # only when the kickoff deadline has really passed.
                now_dt = datetime.fromtimestamp(clock(), tz=timezone.utc)
                for task in shard["tasks"]:
                    if task.status in ("pending", "in_progress") \
                            and task.deadline is not None \
                            and task.deadline <= now_dt:
                        task.status = "late_unmerged"
                        task.agent_id = None
                        task.last_error = (
                            "expired inside thirty-minute kickoff buffer")
                        expired_ids.append(task.task_id)
                save_checkpoint()
        except Exception:
            # Never orphan launched siblings on a supervisor error.
            for _shard, _record, _handle in handles:
                if _handle is None:
                    continue
                poll = getattr(_handle, "poll", None)
                if callable(poll) and poll() is not None:
                    continue
                try:
                    _handle.terminate()
                except Exception:
                    pass
                try:
                    _handle.wait(timeout=5)
                except Exception:
                    try:
                        _handle.kill()
                    except Exception:
                        pass
            raise
        rounds += 1
        if max_rounds is not None and rounds >= max_rounds:
            pending = [t for t in tasks
                       if t.status in ("pending", "in_progress")]
            final_status = "max_rounds" if pending else "complete"
            break
    now = clock()
    cooling = [r.name for r in routes
               if not r.healthy or r.cooldown_until > now]
    pending = [t for t in tasks if t.status in ("pending", "in_progress")]
    save_checkpoint(final_status)
    return {"status": final_status, "census": census(tasks),
            "agents": [{key: value for key, value in record.items()
                        if key != "nonce"} for record in agents],
            "cooldown_routes": cooling,
            "cooldown_until": {r.name: r.cooldown_until for r in routes
                               if r.cooldown_until > now},
            "pending_task_ids": [t.task_id for t in pending],
            "pending_queries": [t.query for t in pending],
            "rejected_task_ids": sorted(set(rejected_ids)),
            "expired_task_ids": sorted(set(expired_ids))}


def run_backfill(tasks, routes, ask, merge, bucket_for, *,
                 load1=0.0, clock=time.time, sleep=time.sleep,
                 checkpoint=None, stage="analysis", max_rounds=None,
                 child_launcher=None, wait_until_epoch=None,
                 child_timeout_s=None):
    """Drive the queue until done, expired or out of healthy routes.

    ask(route_name, task) returns {"status": "answered", "answer": ...}
    or {"status": "captcha"|"error"|"empty", "error": "..."}.
    merge(task, answer) writes the parsed value into the bucket.
    bucket_for is kept for caller compatibility. It no longer proves
    consumption: merged tasks count consumed only after a real reader
    stamps them through stamp_consumed_by_reader.

    Captcha cools that route down and the task switches route. Error
    and empty retry with backoff. No query cap and no time budget: the
    loop ends when the queue is done, every remaining fixture is inside
    its kickoff buffer, or no route is healthy, and the census says
    which. max_rounds exists for tests and dry runs only. When
    child_launcher is supplied, each shard is a separate Python
    route-agent process supervised by supervise_route_agents; the
    legacy ask callable is not used and no parent browser exists.
    """
    if child_launcher is not None:
        return supervise_route_agents(
            tasks, routes, child_launcher, merge, bucket_for,
            load1=load1, clock=clock, sleep=sleep,
            checkpoint=checkpoint, stage=stage, max_rounds=max_rounds,
            wait_until_epoch=wait_until_epoch,
            child_timeout_s=child_timeout_s)
    route_by_name = {r.name: r for r in routes}
    rounds = 0
    dead_owner_ids = set()
    while True:
        now = clock()
        now_dt = datetime.fromtimestamp(now, tz=timezone.utc)
        live = []
        for task in tasks:
            if task.status in ("pending", "in_progress"):
                if task.deadline is not None and task.deadline <= now_dt:
                    task.status = "late_unmerged"
                else:
                    task.status = "pending"
                    live.append(task)
        if not live:
            break
        if dead_owner_ids:
            # The only asker was closed after a block and this path
            # cannot spawn a replacement. Pending work stays named
            # in the census instead of looping or reusing it.
            break
        shards = shard_queue(tasks, routes, load1, now)
        if not shards:
            waiting = [t.next_retry_at for t in live
                       if t.next_retry_at > now]
            cooling = [r.cooldown_until for r in routes
                       if r.healthy and r.cooldown_until > now]
            wake = min(waiting + cooling) if (waiting or cooling) else None
            if wake is None:
                break
            # Error backoff is seconds and always sleeps: the
            # queue retries in this run. Route cooldown waiting
            # (captcha or usage reset, possibly hours) is bounded
            # by the caller's named horizon; with no horizon the
            # pending work stays named in the census for a
            # different route agent instead of sleeping until a
            # reset hours away, or spinning when sleep is a stub.
            retry_wake = min(waiting) if waiting else None
            if retry_wake is not None and wake == retry_wake \
                    and wake - now <= BACKOFF_CAP_S:
                sleep(max(0.0, wake - now))
                continue
            if wait_until_epoch is None or wake > wait_until_epoch:
                break
            sleep(max(0.0, wake - now))
            continue
        merge_lock = threading.Lock()

        def run_shard(shard):
            route = route_by_name[shard["route"]]
            for task in shard["tasks"]:
                owner = getattr(ask, "__self__", None)
                if owner is not None and id(owner) in dead_owner_ids:
                    # Closed after a block. This path has no
                    # replacement agent, so it stops instead of
                    # reusing the closed browser. Pending work is
                    # named in the census for the child-agent path.
                    break
                if not route.available(clock()):
                    break
                task.status = "in_progress"
                task.attempts += 1
                task.routes_tried.append(route.name)
                try:
                    result = ask(route.name, task) or {}
                except Exception as exc:  # one bad query never kills the run
                    result = {"status": "error", "error": str(exc)}
                status = result.get("status")
                if is_usage_limit_answer(result):
                    status = "usage_limit"
                elif is_blocked_answer(result):
                    status = "captcha"
                if status == "answered":
                    route.answered_count += 1
                    task.answer_ref = result.get("answer_ref")
                    if late_merge_allowed(task, now_dt, stage):
                        with merge_lock:
                            task.answer = result.get("answer")
                            task.fetched_at = _iso(now_dt)
                            merge(task, result.get("answer"))
                            # Merged only until a real reader stamps
                            # consumption with its own readback.
                            task.status = "merged"
                    else:
                        task.status = "late_unmerged"
                    task.last_error = None
                elif status in ("captcha", "usage_limit"):
                    # A bound asker belongs to the blocked browser.
                    # Close and discard it; child-process mode is the
                    # live path and spawns a different agent.
                    owner = getattr(ask, "__self__", None)
                    if owner is not None:
                        close_asker(owner)
                        dead_owner_ids.add(id(owner))
                    cooldown_until = _sane_cooldown(
                        result.get("cooldown_until")
                        or usage_limit_reset_epoch(result, clock()),
                        clock())
                    for candidate in routes:
                        if candidate.egress_name == route.egress_name:
                            if status == "usage_limit":
                                candidate.usage_limit_count += 1
                            else:
                                candidate.captcha_count += 1
                            candidate.cooldown_until = max(
                                candidate.cooldown_until, cooldown_until)
                    task.status = "pending"
                    task.last_error = "%s on route %s" % (
                        status, route.name)
                    # Switch route next round. No backoff penalty on the
                    # task: the route was blocked, not the question.
                    task.next_retry_at = clock()
                elif status == "empty":
                    if route.name not in task.empty_routes:
                        task.empty_routes.append(route.name)
                    if set(task.empty_routes) >= set(route_by_name):
                        # Every healthy route answered empty. That is a
                        # completed unknown, not a cap: record it and
                        # stop asking the same question today.
                        task.status = "unavailable"
                        task.last_error = "empty on every route"
                    else:
                        task.status = "pending"
                        task.last_error = "empty on route %s" % route.name
                        task.next_retry_at = clock()
                else:
                    task.status = "pending"
                    task.last_error = str(result.get("error") or status)
                    task.next_retry_at = clock() + backoff_seconds(
                        task.attempts, task.task_id)
        if len(shards) > 1:
            # Shards are separate pages and agents. Run them at once.
            # The ask function must be safe to call from several
            # threads, one call per page at a time.
            with concurrent.futures.ThreadPoolExecutor(
                    max_workers=len(shards)) as pool:
                list(pool.map(run_shard, shards))
        else:
            run_shard(shards[0])
        if checkpoint is not None:
            checkpoint.save(tasks, routes)
        rounds += 1
        if max_rounds is not None and rounds >= max_rounds:
            break
    if checkpoint is not None:
        checkpoint.save(tasks, routes)
    return census(tasks)


def stage_plan():
    return [dict(row) for row in STAGE_PLAN]


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="AI Mode backfill queue planner and offline runner.")
    parser.add_argument("--gaps", required=True,
                        help="JSON list of gap dicts from the gap scan")
    parser.add_argument("--checkpoint",
                        help="checkpoint JSON path, resumed if present")
    parser.add_argument("--answers",
                        help="offline answers JSON keyed by task_id or "
                             "event_id|field, for dry runs and tests")
    parser.add_argument("--load1", type=float, default=0.0)
    parser.add_argument("--routes", default="cloud:2,vm:1",
                        help="comma list name:pages, e.g. cloud:4,vm:1,hp:2")
    args = parser.parse_args(argv)

    gaps = json.loads(Path(args.gaps).read_text(encoding="utf-8"))
    tasks = build_queue(gaps)
    routes = []
    for chunk in args.routes.split(","):
        name, _, pages = chunk.partition(":")
        routes.append(Route(name.strip(), pages=int(pages or 1)))
    checkpoint = Checkpoint(args.checkpoint) if args.checkpoint else None
    if checkpoint is not None:
        saved_tasks, saved_routes = checkpoint.load()
        done = {t.task_id: t for t in saved_tasks
                if t.status in ("answered", "merged", "consumed")}
        tasks = [done.get(t.task_id, t) for t in tasks]
        if saved_routes:
            routes = saved_routes
    now = time.time()
    plan = {"stage_plan": stage_plan(), "queue": len(tasks),
            "workers_now": worker_count(tasks, routes, args.load1, now),
            "shards": [{"route": s["route"],
                        "tasks": [t.task_id for t in s["tasks"]]}
                       for s in shard_queue(tasks, routes, args.load1, now)],
            "census": census(tasks)}
    if args.answers:
        answers = json.loads(Path(args.answers).read_text(encoding="utf-8"))
        buckets = {}

        def ask(route_name, task):
            key = task.task_id
            alt = "%s|%s" % (task.event_id, task.field)
            if key in answers or alt in answers:
                return {"status": "answered",
                        "answer": answers.get(key, answers.get(alt)),
                        "answer_ref": "offline:%s" % key}
            return {"status": "empty", "error": "no offline answer"}

        def merge(task, answer):
            node = buckets.setdefault(task.event_id, {})
            parts = task.field.split(".")
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = answer

        plan["run_census"] = run_backfill(
            tasks, routes, ask, merge,
            lambda task: buckets.get(task.event_id, {}),
            load1=args.load1, checkpoint=checkpoint, max_rounds=3)
        plan["buckets"] = buckets
    print(json.dumps(plan, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
