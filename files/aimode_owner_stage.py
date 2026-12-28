"""Agent-agnostic acquisition owner that drives the real backfill stage.

Purpose: the cloud answer seam in google_ai_mode.py already accepts
prefetched answers and ingests them through the existing validator and
apply path, but nothing drove it on 28 December 2026: evidence files
zero, expected goals consumed 0 of 82. This module is the owner that
drives it. One saved job exists per board date in the daily run folder.
Any active agent claims the lease, drives paced batches of exact pack
queries through an injected shard runner, saves answers verbatim, and
stops or hands over cleanly. A replacement agent resumes the same job.

The backfill stage calls this owner when a shard runner is supplied,
feeds the returned answers into cloud_raw_text_ask unchanged, and then
reconciles each task against the real apply trace: a task is consumed
only when the existing validator and apply path marked the field
consumed on that fixture. Answered is never counted as consumed.

Inputs: a run folder, board date, the cloud query pack tiers, an agent
identity string, a runner callable taking a list of exact query strings
and returning a dict of exact query to raw answer text, and a clock.
Outputs: the saved job record, verbatim answers, a census per field and
an analysis gate. No agent product or model name is baked in.
"""

import json
import os
import tempfile
import time

SCHEMA_VERSION = 1

FIELD_ORDER = ("xg", "referee_injuries", "referee", "injuries", "stats",
               "rate_fields")
TIER_FIELDS = {
    "xg_all_fixtures": "xg",
    "referee_injuries_shared": "referee_injuries",
    "stats_gap_thin": "stats",
    "rate_fields": "rate_fields",
}
# backfill_fields labels the real apply path writes when a field landed.
APPLIED_FIELDS = {
    "xg": ("xg",),
    "referee_injuries": ("referee", "injuries"),
    "referee": ("referee",),
    "injuries": ("injuries",),
    "stats": ("stats",),
    "rate_fields": ("rate_fields", "corners",
                    "shots_on_target_for_against",
                    "shots_for_against",
                    "big_chances_for_against", "halves", "clean_sheets",
                    "btts_rate", "home_away_splits", "rest_congestion",
                    "lineups_availability"),
}
TERMINAL_STATES = frozenset({"consumed", "unavailable_named", "expired"})
STATES = frozenset({
    "pending", "claimed", "answered", "accepted", "joined", "consumed",
    "unavailable_named", "expired",
})
CENSUS_KEYS = ("queued", "answered", "accepted", "joined", "consumed",
               "unavailable", "expired", "pending")
ALLOWED_TRANSITIONS = {
    "pending": frozenset({"claimed"}),
    "claimed": frozenset({"answered", "pending", "unavailable_named",
                          "expired"}),
    "answered": frozenset({"accepted", "joined", "consumed", "pending",
                           "unavailable_named", "expired"}),
    "accepted": frozenset({"joined", "consumed", "pending",
                           "unavailable_named", "expired"}),
    "joined": frozenset({"consumed", "pending", "unavailable_named",
                         "expired"}),
    "consumed": frozenset(),
    "unavailable_named": frozenset(),
    "expired": frozenset(),
}
# An answer containing one of these notices is a blocked route, not data.
BLOCK_MARKERS = ("captcha", "usage limit", "usage_limit",
                 "unusual traffic", "too many requests")


class OwnerError(Exception):
    """Named refusal from the acquisition owner."""

    def __init__(self, code, detail=""):
        super().__init__("%s: %s" % (code, detail) if detail else code)
        self.code = code
        self.detail = detail


def _epoch(now):
    if callable(now):
        now = now()
    if hasattr(now, "timestamp"):
        return float(now.timestamp())
    return float(now)


def _is_block(text):
    if not isinstance(text, str):
        return False
    low = text.lower()
    return any(marker in low for marker in BLOCK_MARKERS)


def tasks_from_pack(pack):
    """One task per pack entry across every tier, expected goals first."""
    tiers = pack.get("tiers") if isinstance(pack, dict) else pack
    seen = set()
    tasks = []
    for tier in tiers or []:
        if not isinstance(tier, dict):
            continue
        tier_name = str(tier.get("tier") or "")
        field = TIER_FIELDS.get(tier_name, tier_name or "unknown")
        for index, entry in enumerate(tier.get("entries") or []):
            if not isinstance(entry, dict) or not entry.get("query"):
                continue
            event_id = str(entry.get("eventId") or entry.get("event_id") or "")
            if not event_id:
                raise OwnerError("task_missing_fixture_identity", tier_name)
            side = entry.get("side")
            task_id = "%s:%s:%s:%s" % (tier_name, event_id, side or "-", index)
            if task_id in seen:
                raise OwnerError("duplicate_task_identity", task_id)
            seen.add(task_id)
            tasks.append({
                "task_id": task_id,
                "event_id": event_id,
                "field": field,
                "tier": tier_name,
                "side": side,
                "team": entry.get("team"),
                "query": str(entry["query"]),
            })
    return tasks


def write_job_atomic(path, record):
    """Save the job through an exclusive temp inode plus replace."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".aimode-owner.",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(record, fh, indent=1, sort_keys=True)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class AcquisitionOwnerJob:
    """Saved owner state one agent drives at a time under a lease."""

    def __init__(self, board_date, generation, tasks, batch_size=6,
                 pace_seconds=60, lease_seconds=300):
        if not board_date or not generation:
            raise OwnerError("board_date_and_generation_required")
        if int(batch_size) < 1:
            raise OwnerError("batch_size_out_of_range")
        if float(pace_seconds) < 0 or float(lease_seconds) < 1:
            raise OwnerError("pace_or_lease_out_of_range")
        self.board_date = str(board_date)
        self.generation = str(generation)
        self.batch_size = int(batch_size)
        self.pace_seconds = float(pace_seconds)
        self.lease_seconds = float(lease_seconds)
        self.owner = None
        self.claimed_at = None
        self.heartbeat_at = None
        self.lease_expires_at = None
        self.next_allowed_at = None
        self.stop_reason = None
        self.tasks = {}
        self.add_tasks(tasks)

    def add_tasks(self, tasks):
        """Merge new pack tasks as pending; never reset an existing task."""
        for raw in tasks or []:
            task_id = raw.get("task_id")
            if not task_id:
                raise OwnerError("task_missing_identity")
            if task_id in self.tasks:
                continue
            if not raw.get("event_id") or not raw.get("field") \
                    or not raw.get("query"):
                raise OwnerError("task_incomplete", str(task_id))
            self.tasks[task_id] = {
                "task_id": task_id,
                "event_id": raw["event_id"],
                "field": raw["field"],
                "tier": raw.get("tier"),
                "side": raw.get("side"),
                "team": raw.get("team"),
                "query": raw["query"],
                "state": "pending",
                "attempts": 0,
                "last_owner": None,
                "reason": None,
            }

    def lease_live(self, now):
        return (self.owner is not None
                and self.lease_expires_at is not None
                and _epoch(now) < self.lease_expires_at)

    def claim(self, agent_id, now):
        if not agent_id:
            raise OwnerError("agent_identity_required")
        now_s = _epoch(now)
        if self.lease_live(now_s) and self.owner != agent_id:
            return {"claimed": False, "owner": self.owner,
                    "lease_expires_at": self.lease_expires_at,
                    "resumed": False}
        resumed = self.owner is not None and self.owner != agent_id
        if resumed:
            # The previous owner is gone. Anything it left claimed goes
            # back to pending so the replacement asks it again; nothing
            # already consumed or answered is lost.
            for task in self.tasks.values():
                if task["state"] == "claimed":
                    task["state"] = "pending"
                    task["reason"] = "owner_takeover_resume"
        self.owner = agent_id
        self.claimed_at = now_s
        self.heartbeat_at = now_s
        self.lease_expires_at = now_s + self.lease_seconds
        return {"claimed": True, "owner": agent_id,
                "lease_expires_at": self.lease_expires_at,
                "resumed": resumed}

    def _require_owner(self, agent_id, now):
        now_s = _epoch(now)
        if self.owner != agent_id:
            raise OwnerError("agent_does_not_hold_lease", str(agent_id))
        if now_s >= (self.lease_expires_at or 0):
            raise OwnerError("lease_expired", str(agent_id))

    def heartbeat(self, agent_id, now):
        self._require_owner(agent_id, now)
        now_s = _epoch(now)
        self.heartbeat_at = now_s
        self.lease_expires_at = now_s + self.lease_seconds
        return {"owner": agent_id,
                "lease_expires_at": self.lease_expires_at}

    def next_batch(self, agent_id, now):
        self._require_owner(agent_id, now)
        now_s = _epoch(now)
        if self.next_allowed_at is not None and now_s < self.next_allowed_at:
            return {"tasks": [], "next_allowed_at": self.next_allowed_at,
                    "waiting": "pace"}
        pending = [t for t in self.tasks.values()
                   if t["state"] == "pending"]
        order = {name: i for i, name in enumerate(FIELD_ORDER)}
        pending.sort(key=lambda t: (order.get(t["field"], len(order)),
                                    t["task_id"]))
        batch = pending[:self.batch_size]
        for task in batch:
            task["state"] = "claimed"
            task["attempts"] += 1
            task["last_owner"] = agent_id
            task["reason"] = None
        if batch:
            self.next_allowed_at = now_s + self.pace_seconds
            self.stop_reason = None
        return {"tasks": [dict(t) for t in batch],
                "next_allowed_at": self.next_allowed_at, "waiting": None}

    def record(self, agent_id, task_id, state, now, reason=None):
        self._require_owner(agent_id, now)
        if state not in STATES:
            raise OwnerError("unknown_state", str(state))
        task = self.tasks.get(task_id)
        if task is None:
            raise OwnerError("unknown_task", str(task_id))
        current = task["state"]
        if current not in ALLOWED_TRANSITIONS:
            raise OwnerError("unknown_saved_state", str(current))
        if state not in ALLOWED_TRANSITIONS[current]:
            raise OwnerError("illegal_state_transition",
                             "%s -> %s on %s" % (current, state, task_id))
        if state in ("unavailable_named", "expired") and not reason:
            raise OwnerError("named_reason_required", task_id)
        task["state"] = state
        task["reason"] = reason
        task["last_owner"] = agent_id
        return dict(task)

    def stop_shard(self, agent_id, reason, now):
        """A stopped shard returns its claimed tasks to pending by name."""
        self._require_owner(agent_id, now)
        if not reason:
            raise OwnerError("stop_reason_required")
        returned = []
        for task in self.tasks.values():
            if task["state"] == "claimed":
                task["state"] = "pending"
                task["reason"] = "shard_stopped:%s" % reason
                returned.append(task["task_id"])
        self.stop_reason = reason
        self.next_allowed_at = None
        return returned

    def reconcile_traces(self, agent_id, applied_events, now):
        """Advance answered tasks from the real apply result per fixture.

        Only the apply path's own backfill_fields marker on the event
        proves a field landed. An answer sitting in a cache is never
        consumed on trust, and a side task needs that side's xG block
        to carry the backfill source label.
        """
        self._require_owner(agent_id, now)
        applied = {}
        for event in applied_events or []:
            if not isinstance(event, dict):
                continue
            eid = str(event.get("eventId") or event.get("event_id") or "")
            applied[eid] = event
        moved = {"consumed": 0, "joined": 0, "accepted": 0}
        for task in self.tasks.values():
            if task["state"] not in ("answered", "accepted", "joined"):
                continue
            event = applied.get(str(task["event_id"]))
            if not event:
                continue
            marks = set(event.get("backfill_fields") or [])
            labels = APPLIED_FIELDS.get(task["field"], (task["field"],))
            landed = False
            if task["field"] == "xg":
                side = task.get("side")
                block = (event.get("xg") or {}).get(side) \
                    if isinstance(event.get("xg"), dict) and side else None
                if "xg" in marks and (
                        not side or (isinstance(block, dict)
                                     and block.get("xgf") is not None
                                     and block.get("src") == "backfill_xg")):
                    landed = True
            elif any(label in marks for label in labels):
                landed = True
            if landed:
                self.record(agent_id, task["task_id"], "consumed", now)
                moved["consumed"] += 1
        return moved

    def census(self):
        """Per field census with expected goals named on its own line."""
        by_field = {}

        def bucket(field):
            row = by_field.setdefault(field, dict(
                {key: 0 for key in CENSUS_KEYS},
                pending_tasks=[]))
            # Affected selections are stamped downstream by the
            # consumption census after slips exist; this owner never
            # invents a zero and never counts consumed as affected.
            row["affected"] = None
            row["affected_reason"] = "downstream_selection_not_computed"
            return row

        for task in self.tasks.values():
            state = task.get("state")
            if state not in STATES:
                raise OwnerError("unknown_saved_state", str(state))
            row = bucket(task["field"])
            row["queued"] += 1
            if state == "unavailable_named":
                row["unavailable"] += 1
            elif state in row:
                row[state] += 1
            if state not in TERMINAL_STATES:
                row["pending_tasks"].append({
                    "task_id": task["task_id"],
                    "event_id": task["event_id"],
                    "field": task["field"],
                    "side": task.get("side"),
                    "query": task.get("query"),
                    "state": state,
                    "attempts": task.get("attempts", 0),
                    "reason": task.get("reason"),
                })
        return {
            "board_date": self.board_date,
            "generation": self.generation,
            "queued": len(self.tasks),
            "by_field": {k: by_field[k] for k in sorted(by_field)},
            "xg": by_field.get("xg", dict(
                {key: 0 for key in CENSUS_KEYS}, pending_tasks=[])),
            "owner": self.owner,
            "lease_expires_at": self.lease_expires_at,
            "heartbeat_at": self.heartbeat_at,
            "stop_reason": self.stop_reason,
            "next_allowed_at": self.next_allowed_at,
        }

    def analysis_gate(self, now):
        """Ready only when every task is consumed, unavailable or expired."""
        pending = []
        for task in sorted(self.tasks.values(), key=lambda t: t["task_id"]):
            if task["state"] not in TERMINAL_STATES:
                pending.append({
                    "task_id": task["task_id"],
                    "event_id": task["event_id"],
                    "field": task["field"],
                    "side": task.get("side"),
                    "state": task["state"],
                    "reason": task.get("reason"),
                })
        by_field = {}
        for task in self.tasks.values():
            if task["state"] in TERMINAL_STATES:
                continue
            by_field[task["field"]] = by_field.get(task["field"], 0) + 1
        return {
            "state": "ready" if not pending else "wait",
            "pending_count": len(pending),
            "pending_tasks": pending,
            "pending_by_field": by_field,
            "owner": self.owner if self.lease_live(now) else None,
            "lease_expires_at": self.lease_expires_at,
            "census": self.census(),
        }

    def to_dict(self):
        return {
            "schema_version": SCHEMA_VERSION,
            "board_date": self.board_date,
            "generation": self.generation,
            "batch_size": self.batch_size,
            "pace_seconds": self.pace_seconds,
            "lease_seconds": self.lease_seconds,
            "owner": self.owner,
            "claimed_at": self.claimed_at,
            "heartbeat_at": self.heartbeat_at,
            "lease_expires_at": self.lease_expires_at,
            "next_allowed_at": self.next_allowed_at,
            "stop_reason": self.stop_reason,
            "tasks": [dict(t) for t in self.tasks.values()],
        }

    @classmethod
    def from_dict(cls, record):
        if not isinstance(record, dict):
            raise OwnerError("corrupt_job_record", "not an object")
        if record.get("schema_version") != SCHEMA_VERSION:
            raise OwnerError("unsupported_job_schema",
                             str(record.get("schema_version")))
        job = cls(record.get("board_date"), record.get("generation"),
                  record.get("tasks") or [],
                  batch_size=record.get("batch_size", 6),
                  pace_seconds=record.get("pace_seconds", 60),
                  lease_seconds=record.get("lease_seconds", 300))
        for saved in record.get("tasks") or []:
            task = job.tasks[saved["task_id"]]
            state = saved.get("state")
            if state not in STATES:
                raise OwnerError("unknown_saved_state", str(state))
            task["state"] = state
            task["attempts"] = int(saved.get("attempts", 0))
            task["last_owner"] = saved.get("last_owner")
            task["reason"] = saved.get("reason")
            if saved.get("tier"):
                task["tier"] = saved["tier"]
            if saved.get("team"):
                task["team"] = saved["team"]
        for key in ("owner", "claimed_at", "heartbeat_at",
                    "lease_expires_at", "next_allowed_at", "stop_reason"):
            setattr(job, key, record.get(key))
        if job.owner is not None and not isinstance(job.owner, str):
            raise OwnerError("corrupt_job_owner")
        return job


def default_job_path(run_dir, board_date):
    return os.path.join(str(run_dir),
                        "aimode_owner_job_%s.json" % board_date)


def load_or_create_job(path, board_date, generation, tasks,
                       batch_size=6, pace_seconds=60, lease_seconds=300):
    """Load the saved daily job or create it; merge any new pack tasks."""
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                job = AcquisitionOwnerJob.from_dict(json.load(fh))
        except OwnerError:
            raise
        except (OSError, ValueError) as exc:
            raise OwnerError("unreadable_job_record", str(exc))
        if job.board_date != str(board_date):
            raise OwnerError("job_board_date_mismatch",
                             "%s != %s" % (job.board_date, board_date))
        job.add_tasks(tasks)
        return job, True
    job = AcquisitionOwnerJob(board_date, generation, tasks,
                              batch_size=batch_size,
                              pace_seconds=pace_seconds,
                              lease_seconds=lease_seconds)
    return job, False


def run_owner(run_dir, board_date, generation, pack, agent_id, runner,
              now, batch_size=6, pace_seconds=60, lease_seconds=300,
              max_batches=None, job_path=None):
    """Claim or resume the daily job and drive paced shard batches.

    Returns verbatim answers keyed by exact query, the census and the
    analysis gate. A live lease held by another agent returns claimed
    false with the owner and gate named. A runner exception or block
    notice returns that batch to pending by name; work is saved after
    every batch so a replacement agent resumes the same job.
    """
    if runner is None:
        raise OwnerError("shard_runner_required")
    path = job_path or default_job_path(run_dir, board_date)
    tasks = tasks_from_pack(pack)
    job, existed = load_or_create_job(
        path, board_date, generation, tasks, batch_size=batch_size,
        pace_seconds=pace_seconds, lease_seconds=lease_seconds)
    clock = now if callable(now) else (lambda: now)
    start = _epoch(clock)
    claim = job.claim(agent_id, start)
    if not claim["claimed"]:
        write_job_atomic(path, job.to_dict())
        return {"claimed": False, "owner": claim["owner"],
                "lease_expires_at": claim["lease_expires_at"],
                "resumed": False, "answers": {}, "batches": 0,
                "queries_asked": 0, "job_path": path,
                "refused_unknown_queries": [],
                "census": job.census(), "gate": job.analysis_gate(start),
                "job": job, "existed": existed}
    answers = {}
    refused = []
    batches = 0
    asked = 0
    while max_batches is None or batches < max_batches:
        batch = job.next_batch(agent_id, clock())["tasks"]
        if not batch:
            break
        batches += 1
        queries = [t["query"] for t in batch]
        asked += len(queries)
        stop_reason = None
        try:
            returned = runner(list(queries))
        except Exception as exc:  # runner failure is a stopped shard
            returned = {}
            stop_reason = "runner_error:%s" % type(exc).__name__
        if not isinstance(returned, dict):
            returned = {}
            stop_reason = stop_reason or "runner_returned_non_mapping"
        asked_set = set(queries)
        for query in returned:
            if query not in asked_set:
                refused.append(str(query))
        answered_here = 0
        stop_batch = False
        for task in batch:
            text = returned.get(task["query"])
            if isinstance(text, str) and text.strip() and not _is_block(text):
                answers[task["query"]] = text  # verbatim, never edited
                job.record(agent_id, task["task_id"], "answered", clock())
                answered_here += 1
            else:
                reason = stop_reason
                if reason is None and isinstance(text, str) and _is_block(text):
                    reason = "route_blocked_or_usage_limit"
                    stop_batch = True
                elif reason is None and text is None:
                    reason = "shard_dropped_query"
                elif reason is None:
                    reason = "empty_answer"
                job.record(agent_id, task["task_id"], "pending", clock(),
                           reason=reason or "pending")
        job.heartbeat(agent_id, clock())
        write_job_atomic(path, job.to_dict())
        # A blocked shard or a batch where nothing was answered stops
        # this pass; the saved pending tasks wait for the next shard
        # or owning agent, so the owner never spins on the same batch.
        if stop_batch or stop_reason is not None or answered_here == 0:
            break
    if not (max_batches is not None and batches >= max_batches) \
            and job.next_allowed_at is not None \
            and job.next_allowed_at > _epoch(clock()) \
            and any(t["state"] == "pending" for t in job.tasks.values()):
        # The clock did not reach the pace window this call; the next
        # call or owning agent continues from the saved job.
        pass
    end = _epoch(clock)
    job.heartbeat(agent_id, end)
    write_job_atomic(path, job.to_dict())
    return {"claimed": True, "owner": agent_id,
            "lease_expires_at": job.lease_expires_at,
            "resumed": claim["resumed"], "answers": answers,
            "batches": batches, "queries_asked": asked,
            "job_path": path, "refused_unknown_queries": refused,
            "census": job.census(), "gate": job.analysis_gate(end),
            "job": job, "existed": existed}
