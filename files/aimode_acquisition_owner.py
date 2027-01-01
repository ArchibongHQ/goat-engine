"""Agent-agnostic owner job for daily AI Mode cloud shard acquisition.

Purpose: one saved job per board date and generation covers every fixture
and every field routed through the cloud shard path, expected goals first.
Any available OddxG agent can claim the job under a lease, heartbeat while
working, and drive it to completion before analysis begins. When an owner
stops, dies, or hits a usage limit, the next available agent takes over the
expired lease and resumes the same pending tasks. No agent product or model
name is baked into the state machine, so the same job works in the daily
pipeline now and in a launched service worker later.

Inputs are plain task records with exact fixture identity, field, side and
query. Outputs are claim results, paced batches, a census by field and
state, and an analysis gate that waits with named pending tasks until every
task is consumed, unavailable with a named reason, or expired with a named
reason. Answered is never counted as consumed.
"""

TERMINAL_STATES = frozenset({"consumed", "unavailable_named", "expired"})
STATES = frozenset(
    {
        "pending",
        "claimed",
        "answered",
        "accepted",
        "joined",
        "consumed",
        "unavailable_named",
        "expired",
    }
)
# Expected goals first, then the fields analysis needs most, then the rest.
FIELD_ORDER = {"xg": 0, "referee": 1, "injuries": 2, "stats": 3}
# Lawful state routes. A task reaches a terminal state only by being
# driven there: pending was never claimed or answered, so it can only
# close as unavailable or expired, never consumed. Terminal states
# have no outgoing route, so a consumed, unavailable or expired record
# cannot be resurrected or rewritten by a later caller.
ALLOWED_TRANSITIONS = {
    "pending": frozenset({"unavailable_named", "expired"}),
    "claimed": frozenset(
        {"answered", "pending", "consumed", "unavailable_named", "expired"}
    ),
    "answered": frozenset(
        {"accepted", "joined", "consumed", "pending",
         "unavailable_named", "expired"}
    ),
    "accepted": frozenset(
        {"joined", "consumed", "pending", "unavailable_named", "expired"}
    ),
    "joined": frozenset(
        {"consumed", "pending", "unavailable_named", "expired"}
    ),
    "consumed": frozenset(),
    "unavailable_named": frozenset(),
    "expired": frozenset(),
}
# Only a claimed task has no answer yet, so only claimed resets to
# pending on carry or takeover for a replacement owner to re-drive.
# Answered, accepted and joined mean verbatim evidence already
# reached the saved answers record: resetting them would re-query
# work already done and could strand it behind a later block.
RESET_STATES = frozenset({"claimed"})
KEPT_ANSWERED_STATES = frozenset({"answered", "accepted", "joined"})
# Census funnel stages in order. Affected is a milestone, not a state:
# a consumed answer that changed a selection. It never gates analysis,
# which must already have run for affected to be known.
FUNNEL_STAGES = ("answered", "accepted", "joined", "consumed",
                 "reader_consumed", "affected")


class AcquisitionJob:
    """Saved acquisition state one owner drives at a time under a lease."""

    def __init__(
        self,
        board_date,
        generation_id,
        tasks,
        batch_size=6,
        pace_seconds=60,
        lease_seconds=300,
    ):
        if not board_date or not generation_id:
            raise ValueError("board_date and generation_id are required")
        if batch_size < 1 or pace_seconds < 0 or lease_seconds < 1:
            raise ValueError("batch_size, pace_seconds and lease_seconds out of range")
        self.board_date = board_date
        self.generation_id = generation_id
        # Earlier generations this job carried through, oldest first,
        # so early to main carry stays census visible.
        self.generation_history = []
        self.batch_size = batch_size
        self.pace_seconds = pace_seconds
        self.lease_seconds = lease_seconds
        self.owner = None
        self.lease_expires_at = None
        self.last_heartbeat_at = None
        self.next_allowed_at = None
        self.stop_reason = None
        # Cumulative cloud query spend for the efficiency measure.
        # Per call counts reset on takeover and carry, so the saved
        # job carries the totals queries per consumed task needs.
        self.queries_sent_total = 0
        self.batches_total = 0
        self.queries_sent_by_field = {}
        self.tasks = {}
        for raw in tasks:
            task_id = raw.get("task_id")
            if not task_id or task_id in self.tasks:
                raise ValueError("duplicate or missing task_id: %r" % (task_id,))
            if not raw.get("event_id") or not raw.get("field") or not raw.get("query"):
                raise ValueError("task needs event_id, field and query: %r" % (task_id,))
            self.tasks[task_id] = {
                "task_id": task_id,
                "event_id": raw["event_id"],
                "field": raw["field"],
                "side": raw.get("side"),
                "query": raw["query"],
                "state": "pending",
                "attempts": 0,
                "last_owner": None,
                "reason": None,
                "milestones": [],
            }

    def carry_to_generation(self, generation_id):
        """Carry this job into a later generation of the same board.

        Early pass work reaches the main pass in the same saved job:
        pending and terminal tasks keep state, attempts and funnel
        milestones, so consumed work is never redone and pending
        work is never lost. Answered, accepted and joined tasks
        also keep state: their verbatim answers already sit in the
        saved answers record, so carry never re-queries them and a
        consumed record can still close them. Only claimed tasks,
        which hold no answer yet, return to pending named
        generation_carry_resume. Same generation is a no-op.
        Returns the carry record naming reset and kept task ids.
        """
        if not generation_id:
            raise ValueError("generation_id is required")
        if generation_id == self.generation_id:
            return {"carried_from_generation": None,
                    "generation_id": generation_id,
                    "reset_task_ids": [],
                    "kept_answered_task_ids": []}
        reset = []
        kept = []
        for task in self.tasks.values():
            if task["state"] in RESET_STATES:
                task["state"] = "pending"
                task["reason"] = "generation_carry_resume"
                reset.append(task["task_id"])
            elif task["state"] in KEPT_ANSWERED_STATES:
                kept.append(task["task_id"])
        carried_from = self.generation_id
        self.generation_history.append(carried_from)
        self.generation_id = generation_id
        return {"carried_from_generation": carried_from,
                "generation_id": generation_id,
                "reset_task_ids": sorted(reset),
                "kept_answered_task_ids": sorted(kept)}

    def _lease_live(self, now):
        return self.owner is not None and now < self.lease_expires_at

    def claim(self, agent_id, now):
        """Claim or take over the lease. Any agent identity is accepted."""
        if not agent_id:
            raise ValueError("agent_id is required")
        if self._lease_live(now) and self.owner != agent_id:
            return {
                "claimed": False,
                "owner": self.owner,
                "lease_expires_at": self.lease_expires_at,
                "resumed": False,
            }
        resumed = self.owner is not None and self.owner != agent_id
        if resumed:
            # The previous owner is gone, so claimed tasks it left
            # behind resume as pending instead of staying stranded
            # where next_batch can never serve them. Answered,
            # accepted and joined tasks keep state: their verbatim
            # answers are already saved, so takeover never
            # re-queries them. Terminal records are untouched.
            for task in self.tasks.values():
                if task["state"] in RESET_STATES:
                    task["state"] = "pending"
                    task["reason"] = "owner_takeover_resume"
        self.owner = agent_id
        self.last_heartbeat_at = now
        self.lease_expires_at = now + self.lease_seconds
        return {
            "claimed": True,
            "owner": agent_id,
            "lease_expires_at": self.lease_expires_at,
            "resumed": resumed,
        }

    def _require_owner(self, agent_id, now):
        if self.owner != agent_id or not self._lease_live(now):
            raise ValueError("agent does not hold a live lease: %r" % (agent_id,))

    def heartbeat(self, agent_id, now):
        """Extend the lease while the owner is actively driving the job."""
        self._require_owner(agent_id, now)
        self.last_heartbeat_at = now
        self.lease_expires_at = now + self.lease_seconds
        return {"owner": agent_id, "lease_expires_at": self.lease_expires_at}

    def note_queries_sent(self, agent_id, field_counts, now, batches=0):
        """Record cloud queries actually sent, by field.

        Only the live lease holder records spend, counts are whole
        and never negative, and a refused record changes nothing.
        Evidence ingest is not cloud spend and never calls this.
        Returns the cumulative totals.
        """
        self._require_owner(agent_id, now)
        if not isinstance(field_counts, dict):
            raise ValueError("field_counts must be a dict")
        for field, count in field_counts.items():
            if not isinstance(field, str) or not field \
                    or isinstance(count, bool) \
                    or not isinstance(count, int) or count < 0:
                raise ValueError(
                    "query count for field %r out of range: %r"
                    % (field, count))
        if isinstance(batches, bool) or not isinstance(batches, int) \
                or batches < 0:
            raise ValueError("batches out of range: %r" % (batches,))
        for field, count in field_counts.items():
            self.queries_sent_by_field[field] = (
                self.queries_sent_by_field.get(field, 0) + count)
            self.queries_sent_total += count
        self.batches_total += batches
        return {"queries_sent_total": self.queries_sent_total,
                "batches_total": self.batches_total}

    def next_batch(self, agent_id, now, exclude_task_ids=None):
        """Return the next paced batch, expected goals first.

        Inputs: the lease holder, the clock, and optionally task
        ids to leave pending for this call. Evidence ingest names
        the tasks it already attempted in the same call, so a
        missing-evidence task at the front of the queue cannot be
        reclaimed batch after batch while later tasks holding
        verbatim evidence starve behind it. Excluded tasks keep
        their state, attempts and reason untouched. Live shard
        driving passes no exclusions and keeps its retry route.
        """
        self._require_owner(agent_id, now)
        if self.next_allowed_at is not None and now < self.next_allowed_at:
            return {"tasks": [], "next_allowed_at": self.next_allowed_at}
        excluded = set(exclude_task_ids or ())
        pending = [t for t in self.tasks.values()
                   if t["state"] == "pending"
                   and t["task_id"] not in excluded]
        # Stable sort keeps queue order inside one field.
        pending.sort(key=lambda t: FIELD_ORDER.get(t["field"], 9))
        batch = pending[: self.batch_size]
        for task in batch:
            task["state"] = "claimed"
            task["attempts"] += 1
            task["last_owner"] = agent_id
        if batch:
            self.next_allowed_at = now + self.pace_seconds
            self.stop_reason = None
        return {
            "tasks": [dict(t) for t in batch],
            "next_allowed_at": self.next_allowed_at,
        }

    def record(self, agent_id, task_id, state, now, reason=None):
        """Record one task result. Terminal states need a named reason
        unless the task was consumed."""
        self._require_owner(agent_id, now)
        if state not in STATES:
            raise ValueError("unknown state: %r" % (state,))
        task = self.tasks.get(task_id)
        if task is None:
            raise ValueError("unknown task_id: %r" % (task_id,))
        if task["state"] not in ALLOWED_TRANSITIONS:
            raise ValueError(
                "task %r holds unknown state %r"
                % (task_id, task["state"]))
        if state not in ALLOWED_TRANSITIONS[task["state"]]:
            raise ValueError(
                "task %r cannot move from %s to %s"
                % (task_id, task["state"], state))
        if state in ("unavailable_named", "expired") and not reason:
            raise ValueError("state %s needs a named reason" % state)
        task["state"] = state
        task["reason"] = reason
        task["last_owner"] = agent_id
        # Note the funnel milestone actually reached. A direct jump
        # answered to consumed notes only those two stages, so the
        # census never invents accepted or joined work.
        if state in FUNNEL_STAGES:
            milestones = task.setdefault("milestones", [])
            if state not in milestones:
                milestones.append(state)
        return dict(task)

    def note_milestone(self, agent_id, task_id, stage, now,
                       verified=False):
        """Record one funnel milestone from a validator or apply record.

        Accepted and joined may be backfilled after a task already
        moved past them, when the record proves they happened.
        Affected requires consumed, and expected-goals affected
        also requires reader_consumed first. Reader consumed
        requires verified same-generation verdict proof.
        Idempotent per stage.
        """
        self._require_owner(agent_id, now)
        if stage not in ("accepted", "joined", "reader_consumed",
                         "affected"):
            raise ValueError("unknown milestone stage: %r" % (stage,))
        task = self.tasks.get(task_id)
        if task is None:
            raise ValueError("unknown task_id: %r" % (task_id,))
        if stage == "reader_consumed" and not verified:
            raise ValueError(
                "reader_consumed milestone for task %r needs "
                "verified same-generation verdict proof"
                % (task_id,))
        if stage == "affected" and task.get("field") in (
                "xg", "expected_goals") and "reader_consumed" \
                not in (task.get("milestones") or []):
            raise ValueError(
                "affected milestone for expected-goals task %r "
                "needs reader_consumed proof first" % (task_id,))
        if stage in ("reader_consumed", "affected") \
                and task["state"] != "consumed":
            raise ValueError(
                "task %r in state %r cannot be %s, not consumed"
                % (task_id, task["state"], stage))
        if stage in ("accepted", "joined") and task["state"] in (
                "pending", "claimed", "unavailable_named", "expired"):
            raise ValueError(
                "task %r in state %r cannot be %s, not answered"
                % (task_id, task["state"], stage))
        milestones = task.setdefault("milestones", [])
        if stage not in milestones:
            milestones.append(stage)
        task["last_owner"] = agent_id
        return dict(task)

    def stop_shard(self, agent_id, reason, now):
        """Return claimed tasks to pending when a shard stops, for example
        on a usage limit, so no task disappears with the shard."""
        self._require_owner(agent_id, now)
        if not reason:
            raise ValueError("stop reason is required")
        for task in self.tasks.values():
            if task["state"] == "claimed":
                task["state"] = "pending"
        self.stop_reason = reason
        return self.census()

    def census(self):
        """Count tasks by state and field, expected goals named apart."""
        by_state = {state: 0 for state in sorted(STATES)}
        funnel = {stage: 0 for stage in FUNNEL_STAGES}
        by_field = {}
        for task in self.tasks.values():
            if task["state"] not in STATES:
                # A corrupt saved record refuses by name instead of
                # crashing the census or reading as a smaller job.
                raise ValueError(
                    "task %r holds unknown state %r"
                    % (task["task_id"], task["state"]))
            by_state[task["state"]] += 1
            field_counts = by_field.setdefault(
                task["field"],
                {"total": 0,
                 "funnel": {stage: 0 for stage in FUNNEL_STAGES}})
            field_counts["total"] += 1
            field_counts[task["state"]] = field_counts.get(task["state"], 0) + 1
            # Funnel counts milestones reached, not current state, so
            # a consumed task still shows accepted and joined truth.
            for stage in task.get("milestones") or []:
                if stage in funnel:
                    funnel[stage] += 1
                    field_counts["funnel"][stage] += 1
        return {
            "board_date": self.board_date,
            "generation_id": self.generation_id,
            "generation_history": list(self.generation_history),
            "carried_from_generation": (
                self.generation_history[-1]
                if self.generation_history else None),
            "total": len(self.tasks),
            "by_state": by_state,
            "funnel": funnel,
            "by_field": by_field,
            "xg": by_field.get(
                "xg",
                {"total": 0,
                 "funnel": {stage: 0 for stage in FUNNEL_STAGES}}),
            "owner": self.owner,
            "lease_expires_at": self.lease_expires_at,
            "stop_reason": self.stop_reason,
            "efficiency": self._efficiency(by_field, funnel),
        }

    def _efficiency(self, by_field, funnel):
        """Queries spent per consumed task, overall and by field.

        A ratio with a zero denominator is None, never a fake zero:
        no consumed task yet, or no recorded cloud spend, means the
        efficiency is unknown. Basis names that counters record
        from this head, older saved jobs load zero unbackfilled.
        """
        def ratio(queries, consumed):
            if not queries or not consumed:
                return None
            return queries / consumed

        fields = {}
        for field in sorted(set(by_field)
                            | set(self.queries_sent_by_field)):
            queries = self.queries_sent_by_field.get(field, 0)
            consumed = (by_field.get(field, {}).get("funnel", {})
                        .get("consumed", 0))
            fields[field] = {
                "queries_sent": queries,
                "consumed_tasks": consumed,
                "queries_per_consumed_task": ratio(queries, consumed),
            }
        consumed = funnel["consumed"]
        return {
            "basis": "recorded_from_this_head",
            "queries_sent_total": self.queries_sent_total,
            "batches_total": self.batches_total,
            "attempts_total": sum(
                t.get("attempts", 0) for t in self.tasks.values()),
            "consumed_tasks": consumed,
            "queries_per_consumed_task": ratio(
                self.queries_sent_total, consumed),
            "consumed_per_query": (
                consumed / self.queries_sent_total
                if self.queries_sent_total else None),
            "by_field": fields,
            "xg": fields.get("xg", {
                "queries_sent": 0, "consumed_tasks": 0,
                "queries_per_consumed_task": None}),
        }

    def analysis_gate(self, now):
        """Analysis waits until every task reaches a terminal state.
        The wait result names the pending tasks, owner and lease."""
        pending = [
            t["task_id"]
            for t in sorted(self.tasks.values(), key=lambda t: t["task_id"])
            if t["state"] not in TERMINAL_STATES
        ]
        return {
            "state": "ready" if not pending else "wait",
            "pending_task_ids": pending,
            "pending_by_field": {
                field: sum(
                    1
                    for t in self.tasks.values()
                    if t["field"] == field and t["state"] not in TERMINAL_STATES
                )
                for field in sorted({t["field"] for t in self.tasks.values()})
            },
            "owner": self.owner if self._lease_live(now) else None,
            "lease_expires_at": self.lease_expires_at,
            "census": self.census(),
        }
