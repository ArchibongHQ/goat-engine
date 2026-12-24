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
import threading
import hashlib
import json
import math
import os
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

KICKOFF_BUFFER = timedelta(minutes=30)
LOAD_CEILING = 8.0          # Peter load cap for board work
LOAD_PER_WORKER = 0.5       # headroom each browser shard is assumed to use
ROUTE_COOLDOWN_S = 900.0    # a captcha route rests, then is retried
BACKOFF_BASE_S = 6.0        # Oracle pacing floor between queries
BACKOFF_CAP_S = 300.0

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


@dataclass
class GapTask:
    event_id: str
    field: str                 # dotted bucket field, e.g. "xg.home"
    query: str
    kickoff_utc: str = None
    market_count: int = 0
    severity: int = 1          # higher fills first inside one kickoff
    status: str = "pending"    # pending|in_progress|answered|merged|consumed|late_unmerged
    attempts: int = 0
    routes_tried: list = field(default_factory=list)
    empty_routes: list = field(default_factory=list)
    next_retry_at: float = 0.0
    answer_ref: str = None
    last_error: str = None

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
    answered_count: int = 0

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


class Checkpoint:
    """Resumable queue state on disk, written atomically.

    A crashed or restarted backfill reloads the checkpoint, keeps every
    answered, merged and consumed task done, returns in-progress tasks
    to pending with their attempt counts intact, and continues. Nothing
    already answered is asked again.
    """

    def __init__(self, path):
        self.path = Path(path)

    def save(self, tasks, routes):
        payload = {"tasks": [asdict(t) for t in tasks],
                   "routes": [asdict(r) for r in routes],
                   "saved_at": _iso(datetime.now(timezone.utc))}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def load(self):
        if not self.path.exists():
            return [], []
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        tasks = [GapTask(**row) for row in payload.get("tasks", [])]
        for task in tasks:
            if task.status == "in_progress":
                task.status = "pending"
        routes = [Route(**row) for row in payload.get("routes", [])]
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
              "unavailable": 0}
    for task in tasks:
        if task.status in ("pending", "in_progress"):
            counts["pending"] += 1
        elif task.status in counts:
            counts[task.status] += 1
    return counts


def run_backfill(tasks, routes, ask, merge, bucket_for, *,
                 load1=0.0, clock=time.time, sleep=time.sleep,
                 checkpoint=None, stage="analysis", max_rounds=None):
    """Drive the queue until done, expired or out of healthy routes.

    ask(route_name, task) returns {"status": "answered", "answer": ...}
    or {"status": "captcha"|"error"|"empty", "error": "..."}.
    merge(task, answer) writes the parsed value into the bucket.
    bucket_for(task) returns the fixture bucket dict so consumption can
    be read back. A task counts consumed only when its dotted field is
    present and non-null in the bucket after merge.

    Captcha cools that route down and the task switches route. Error
    and empty retry with backoff. No query cap and no time budget: the
    loop ends when the queue is done, every remaining fixture is inside
    its kickoff buffer, or no route is healthy, and the census says
    which. max_rounds exists for tests and dry runs only.
    """
    route_by_name = {r.name: r for r in routes}
    rounds = 0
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
        shards = shard_queue(tasks, routes, load1, now)
        if not shards:
            waiting = [t.next_retry_at for t in live
                       if t.next_retry_at > now]
            cooling = [r.cooldown_until for r in routes
                       if r.healthy and r.cooldown_until > now]
            wake = min(waiting + cooling) if (waiting or cooling) else None
            if wake is None:
                break
            sleep(max(0.0, wake - now))
            continue
        merge_lock = threading.Lock()

        def run_shard(shard):
            route = route_by_name[shard["route"]]
            for task in shard["tasks"]:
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
                if status == "answered":
                    route.answered_count += 1
                    task.answer_ref = result.get("answer_ref")
                    if late_merge_allowed(task, now_dt, stage):
                        with merge_lock:
                            merge(task, result.get("answer"))
                            task.status = "merged"
                            if _read_dotted(bucket_for(task),
                                            task.field) is not None:
                                task.status = "consumed"
                    else:
                        task.status = "late_unmerged"
                    task.last_error = None
                elif status == "captcha":
                    route.captcha_count += 1
                    route.cooldown_until = clock() + ROUTE_COOLDOWN_S
                    task.status = "pending"
                    task.last_error = "captcha on route %s" % route.name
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
