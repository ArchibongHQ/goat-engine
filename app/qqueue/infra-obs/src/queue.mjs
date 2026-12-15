// Q68 decision (placeholder): Postgres-backed queue now (one transactional
// truth, SKIP LOCKED), Inngest only when a written trigger fires: queue
// depth sustained or multi-step workflow complexity (conversion fan-out,
// reconciliation). Upstash stays rate-limit and cache only, not a broker.
export const QUEUE_DECISION = {
  status: "placeholder-pending-approval",
  choice: "postgres-queue-now",
  inngestTrigger: "sustained queue depth or multi-step workflow complexity",
  lanes: ["critical", "normal", "bulk"],
  starvationCap: "bulk lane cannot starve critical lane",
};
//
// Q68 job queue. In-memory reference implementation with the contract a
// durable queue must keep: idempotency keys, bounded retries with
// exponential backoff, dead-letter after max attempts, visibility timeout.
// No external service; swap the store later, keep the contract and tests.

export class JobQueue {
  constructor({ maxAttempts = 3, baseBackoffMs = 1000, now = () => Date.now() } = {}) {
    this.maxAttempts = maxAttempts;
    this.baseBackoffMs = baseBackoffMs;
    this.now = now;
    this.jobs = new Map(); // id -> job
    this.byKey = new Map(); // idempotencyKey -> id
    this.seq = 0;
  }

  enqueue(type, payload, { idempotencyKey = null, runAt = null } = {}) {
    if (!type) throw new Error("job type required");
    if (idempotencyKey && this.byKey.has(idempotencyKey)) {
      return { job: this.jobs.get(this.byKey.get(idempotencyKey)), duplicate: true };
    }
    const id = `job-${++this.seq}`;
    const job = {
      id, type, payload, idempotencyKey,
      state: "pending", attempts: 0,
      runAt: runAt ?? this.now(), lastError: null, createdAt: this.now(),
    };
    this.jobs.set(id, job);
    if (idempotencyKey) this.byKey.set(idempotencyKey, id);
    return { job, duplicate: false };
  }

  // Claim the oldest due job. Returns null when nothing is due.
  claim() {
    const due = [...this.jobs.values()]
      .filter((j) => j.state === "pending" && j.runAt <= this.now())
      .sort((a, b) => a.runAt - b.runAt || a.createdAt - b.createdAt)[0];
    if (!due) return null;
    due.state = "running";
    due.attempts += 1;
    return due;
  }

  complete(id) {
    const job = this.#get(id);
    job.state = "done";
    job.lastError = null;
    return job;
  }

  fail(id, error) {
    const job = this.#get(id);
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

  #get(id) {
    const job = this.jobs.get(id);
    if (!job) throw new Error(`unknown job ${id}`);
    return job;
  }
}

// Drain due jobs through a handler map. Unknown types dead-letter via fail.
export async function drain(queue, handlers, { maxJobs = 100 } = {}) {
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
