// Q68 decision (placeholder): Postgres-backed queue now (one transactional
// truth, SKIP LOCKED), Inngest only when a written trigger fires: queue
// depth sustained or multi-step workflow complexity (conversion fan-out,
// reconciliation). Upstash stays rate-limit and cache only, not a broker.
export const QUEUE_CONFIG = {
  lanes: ["critical", "normal", "bulk"],
  // At most this many higher-lane claims in a row while a lower lane
  // is due, then the oldest due lower-lane job claims next. Priority
  // must not starve bulk work forever.
  starvationCap: 5,
};
export const QUEUE_DECISION = {
  status: "placeholder-pending-approval",
  choice: "postgres-queue-now",
  inngestTrigger: "sustained queue depth or multi-step workflow complexity",
  lanes: QUEUE_CONFIG.lanes,
  starvationCap: QUEUE_CONFIG.starvationCap,
};
const LANE_RANK = { critical: 0, normal: 1, bulk: 2 };
//
// Q68 job queue. In-memory reference implementation with the contract a
// durable queue must keep: idempotency keys, bounded retries with
// exponential backoff, dead-letter after max attempts, visibility timeout.
// No external service; swap the store later, keep the contract and tests.

export class JobQueue {
  constructor({ maxAttempts = 3, baseBackoffMs = 1000, visibilityTimeoutMs = 30_000, starvationCap = QUEUE_CONFIG.starvationCap, now = () => Date.now() } = {}) {
    if (!Number.isInteger(maxAttempts) || maxAttempts < 1 || maxAttempts > 20) {
      throw new Error("maxAttempts must be an integer from 1 to 20");
    }
    if (!Number.isFinite(baseBackoffMs) || baseBackoffMs < 0) {
      throw new Error("baseBackoffMs must be a finite number, 0 or more");
    }
    if (!Number.isFinite(visibilityTimeoutMs) || visibilityTimeoutMs <= 0) {
      throw new Error("visibilityTimeoutMs must be a finite number above 0");
    }
    if (!Number.isInteger(starvationCap) || starvationCap < 1) {
      throw new Error("starvationCap must be a positive integer");
    }
    if (typeof now !== "function") throw new Error("now must be a function returning a finite time");
    this.maxAttempts = maxAttempts;
    this.baseBackoffMs = baseBackoffMs;
    this.visibilityTimeoutMs = visibilityTimeoutMs;
    this.now = now;
    this.jobs = new Map(); // id -> job
    this.byKey = new Map(); // idempotencyKey -> id
    this.starvationCap = starvationCap;
    this.higherLaneStreak = 0;
    this.seq = 0;
  }

  enqueue(type, payload, options = {}) {
    // Fail closed: a blank or non-string type, a falsy idempotency key
    // that skips dedupe, or a broken clock used to queue work that no
    // handler could run and no claim could ever reach.
    if (!options || typeof options !== "object" || Array.isArray(options)) {
      throw new Error("enqueue options must be an object");
    }
    const { idempotencyKey = null, runAt = null, lane = "normal" } = options;
    if (typeof type !== "string" || !type.trim()) throw new Error("job type required");
    if (idempotencyKey !== null && (typeof idempotencyKey !== "string" || !idempotencyKey.trim())) {
      throw new Error("idempotencyKey must be a non-empty string");
    }
    if (runAt !== null && !Number.isFinite(runAt)) throw new Error("runAt must be a finite time");
    if (!Object.hasOwn(LANE_RANK, lane)) throw new Error(`lane must be one of ${QUEUE_CONFIG.lanes.join(", ")}`);
    if (!Number.isFinite(this.now())) throw new Error("now must return a finite time");
    if (idempotencyKey && this.byKey.has(idempotencyKey)) {
      const existing = this.jobs.get(this.byKey.get(idempotencyKey));
      // A reused key for other work is a caller bug. Returning the first
      // job would silently drop the second piece of work.
      if (existing.type !== type) throw new Error("idempotency key already used for another job type");
      return { job: existing, duplicate: true };
    }
    const id = `job-${++this.seq}`;
    const job = {
      id, seq: this.seq, type, payload, idempotencyKey, lane,
      state: "pending", attempts: 0, claimedAt: null,
      runAt: runAt ?? this.now(), lastError: null, createdAt: this.now(),
    };
    this.jobs.set(id, job);
    if (idempotencyKey) this.byKey.set(idempotencyKey, id);
    return { job, duplicate: false };
  }

  // Claim the oldest due job. Returns null when nothing is due.
  // A running job past its visibility timeout means the worker died or
  // hung: the attempt it used still counts, and the job comes back for
  // another worker, or dead-letters when that was the last attempt.
  // Optional filter(job) scopes the claim, for example to one
  // account, so a caller never drains another caller's jobs.
  claim(filter = null) {
    if (filter !== null && typeof filter !== "function") {
      throw new Error("claim filter must be a function");
    }
    const now = this.now();
    if (!Number.isFinite(now)) throw new Error("now must return a finite time");
    for (const job of this.jobs.values()) {
      if (job.state !== "running" || job.claimedAt === null) continue;
      if (now - job.claimedAt < this.visibilityTimeoutMs) continue;
      job.claimedAt = null;
      job.lastError = "visibility timeout: worker did not finish";
      if (job.attempts >= this.maxAttempts) {
        job.state = "dead"; // dead-letter: needs a human, never silent drop
      } else {
        job.state = "pending";
        job.runAt = now;
      }
    }
    const byAge = (a, b) => a.runAt - b.runAt
      || a.createdAt - b.createdAt || a.seq - b.seq;
    const dueJobs = [...this.jobs.values()]
      .filter((j) => j.state === "pending" && j.runAt <= now
        && (filter === null || filter(j)))
      .sort((a, b) => LANE_RANK[a.lane] - LANE_RANK[b.lane] || byAge(a, b));
    if (!dueJobs.length) return null;
    let due = dueJobs[0];
    const lowestDueRank = Math.max(...dueJobs.map((j) => LANE_RANK[j.lane]));
    // Filtered claims never move the shared streak: one caller's
    // scoped drain must not consume or reset another caller's cap.
    if (filter === null && this.higherLaneStreak >= this.starvationCap && LANE_RANK[due.lane] < lowestDueRank) {
      // Starvation cap hit: oldest due job below the top lane next,
      // so every due lane progresses. Picking the lowest lane here
      // starved the middle lane forever under replenishment.
      due = dueJobs.filter((j) => LANE_RANK[j.lane] > LANE_RANK[dueJobs[0].lane])
        .sort(byAge)[0];
      this.higherLaneStreak = 0;
    } else if (filter === null && LANE_RANK[due.lane] < lowestDueRank) {
      this.higherLaneStreak += 1;
    } else if (filter === null) {
      this.higherLaneStreak = 0;
    }
    due.state = "running";
    due.attempts += 1;
    due.claimedAt = now;
    return due;
  }

  complete(id) {
    const job = this.#getRunning(id);
    job.state = "done";
    job.claimedAt = null;
    job.lastError = null;
    return job;
  }

  fail(id, error) {
    const job = this.#getRunning(id);
    job.claimedAt = null;
    job.lastError = String(error?.message ?? error);
    if (job.attempts >= this.maxAttempts) {
      job.state = "dead"; // dead-letter: needs a human, never silent drop
    } else {
      job.state = "pending";
      job.runAt = this.now() + this.baseBackoffMs * 2 ** (job.attempts - 1);
    }
    return job;
  }

  stats() {
    const counts = { pending: 0, running: 0, done: 0, dead: 0 };
    for (const j of this.jobs.values()) counts[j.state] += 1;
    return counts;
  }

  deadLetters() {
    return [...this.jobs.values()].filter((j) => j.state === "dead");
  }

  #getRunning(id) {
    const job = this.jobs.get(id);
    if (!job) throw new Error(`unknown job ${id}`);
    // Only the worker holding the claim may settle it. Settling a
    // pending, done or dead job would fake or resurrect work.
    if (job.state !== "running") throw new Error(`job ${id} is ${job.state}, not running`);
    return job;
  }
}

// Drain due jobs through a handler map. Unknown types dead-letter via fail.
export async function drain(queue, handlers, { maxJobs = 100 } = {}) {
  if (!Number.isInteger(maxJobs) || maxJobs < 1) throw new Error("maxJobs must be a positive integer");
  // Refuse a bad handler map up front. Looking it up inside the loop
  // burned a real attempt on every due job before dead-lettering it.
  if (!queue || typeof queue.claim !== "function" || typeof queue.complete !== "function"
      || typeof queue.fail !== "function" || typeof queue.stats !== "function") {
    throw new Error("queue must be a JobQueue");
  }
  if (!handlers || typeof handlers !== "object" || Array.isArray(handlers)) {
    throw new Error("handlers must be an object of handler functions");
  }
  for (const [type, handler] of Object.entries(handlers)) {
    if (typeof handler !== "function") throw new Error(`handler for ${type} must be a function`);
  }
  let processed = 0;
  while (processed < maxJobs) {
    const job = queue.claim();
    if (!job) break;
    processed += 1;
    try {
      const handler = handlers[job.type];
      if (!handler) throw new Error(`no handler for ${job.type}`);
      await handler(job.payload, job);
      queue.complete(job.id);
    } catch (err) {
      queue.fail(job.id, err);
    }
  }
  return { processed, stats: queue.stats() };
}
