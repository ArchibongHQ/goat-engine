// Conversion spike, offline only (Promise 5, 18, 24; CP-01, CP-15,
// CP-22, CP-33, CP-36, CP-38). No live bookmaker call, no account, no
// code is ever minted here. Pair fixtures are synthetic and labelled
// synthetic: they prove the mapping and skip logic per direction, not
// that a real bookmaker route works. A route joins the proven count
// only after saved real codes replay against it, which stays gated on
// counsel and bookmaker terms. Proven wording is the honest state
// in PROVEN_WORDING below until then.
import { randomUUID } from 'node:crypto';
import { createMappingTable } from './mapping.js';
import { createAdapterRegistry, createLocalStubAdapter } from './adapter.js';
import { createConversionService, createQuotaLedger } from './service.js';

export const PROVEN_WORDING = 'SportyBet is the source. 6 conversion targets are built in local shape only: Bet9ja, 1xBet, BetKing, MSport, Betano and Premier Bet. Betway is listed, conversion to Betway is refused and no Betway link is offered. 0 live routes are proven';
export const SPIKE_TARGETS = Object.freeze(
  ['Bet9ja', '1xBet', 'BetKing', 'MSport', 'Betano', 'Premier Bet']);

// One fixture per direction. Each carries an exact market, an
// equivalent market, a market with no equivalent, and a market with no
// mapping at all, so converted and skipped reasons are both asserted.
const leg = (fixtureId, market, selection) => ({ fixtureId, market, selection });
export const PAIR_FIXTURES = Object.freeze(SPIKE_TARGETS.map((targetBookmaker) => Object.freeze({
  id: `synthetic-sportybet-to-${targetBookmaker.toLowerCase().replaceAll(' ', '-')}`,
  synthetic: true,
  sourceBookmaker: 'SportyBet',
  targetBookmaker,
  legs: Object.freeze([
    leg('synthetic-f1', '1x2', 'home'),
    leg('synthetic-f2', 'over-under-2.5', 'over'),
    leg('synthetic-f3', 'asian-handicap-0', 'home'),
    leg('synthetic-f4', 'corners-9.5', 'over'),
  ]),
  expect: Object.freeze({
    converted: 2,
    skipped: Object.freeze([
      Object.freeze({ fixtureId: 'synthetic-f3', flag: 'not-equivalent' }),
      Object.freeze({ fixtureId: 'synthetic-f4', flag: 'no-equivalent-market' }),
    ]),
  }),
})));

export function createSpikeService({ quota = 100 } = {}) {
  const entries = [];
  for (const targetBookmaker of SPIKE_TARGETS) {
    entries.push(
      { sourceBookmaker: 'SportyBet', targetBookmaker, sourceMarket: '1x2', targetMarket: '1x2', equivalence: 'exact', flags: [] },
      { sourceBookmaker: 'SportyBet', targetBookmaker, sourceMarket: 'over-under-2.5', targetMarket: 'total-goals-2.5', equivalence: 'equivalent', flags: ['market-name-differs'] },
      { sourceBookmaker: 'SportyBet', targetBookmaker, sourceMarket: 'asian-handicap-0', targetMarket: 'draw-no-bet', equivalence: 'none', flags: ['not-equivalent'] },
    );
  }
  const registry = createAdapterRegistry();
  for (const bookmaker of SPIKE_TARGETS) {
    registry.register(createLocalStubAdapter(
      { bookmaker, availableMarkets: ['1x2', 'total-goals-2.5'] }));
  }
  return createConversionService({
    mappingTable: createMappingTable({ version: 1, entries }),
    registry,
    quotaLedger: createQuotaLedger({ 'spike-replay': quota }),
    sleeper: async () => {},
    minDelayMs: 0,
  });
}

// CP-33 replay: every pair fixture runs through the real conversion
// service and the converted count plus each skipped reason must match
// the fixture. A mismatch is reported per pair, never hidden.
export async function replayPairFixtures(service = createSpikeService()) {
  const pairs = [];
  for (const fixture of PAIR_FIXTURES) {
    const r = await service.convert({
      userId: 'spike-replay', idempotencyKey: fixture.id,
      sourceBookmaker: fixture.sourceBookmaker,
      targetBookmaker: fixture.targetBookmaker,
      authMode: 'logged-out', legs: fixture.legs,
    });
    const converted = r.legs.filter((l) => l.ok).length;
    const skipped = r.legs.filter((l) => !l.ok)
      .map((l) => ({ fixtureId: l.fixtureId, flags: l.flags }));
    const ok = converted === fixture.expect.converted
      && fixture.expect.skipped.every((s) => skipped.some(
        (x) => x.fixtureId === s.fixtureId && x.flags.includes(s.flag)))
      && r.code === null;
    pairs.push({ id: fixture.id, synthetic: true,
      direction: `${fixture.sourceBookmaker}->${fixture.targetBookmaker}`,
      status: r.status, converted, skipped, code: r.code, ok });
  }
  return { ok: pairs.every((p) => p.ok), pairs, liveCalls: false,
    provenWording: PROVEN_WORDING,
    label: 'Synthetic offline fixtures. They prove mapping and skip logic only. No live bookmaker route is proven by this replay.' };
}

// Promise 18 as a job (CP-22, CP-36): one request fans out to many
// bookmakers, the caller polls progress, partial directions are
// visible while later ones still run, and one quota charge covers the
// whole attempt. A direction that times out or fails is listed with
// its failure class; it never hides the directions that worked.
//
// Queue hardening (CP-36): the backlog is bounded, so bulk work can
// never pile up without limit or hammer adapters in parallel. At most
// maxConcurrentJobs run at once, in FIFO order; at most maxQueuedJobs
// wait, and one user holds at most maxActivePerUser places. A full
// queue refuses before any quota moves and does not record the
// idempotency key, so the caller retries the same key after the drain.
// Quota charges when a job leaves the queue and the attempt starts,
// never while it waits, so cancelling a queued job costs nothing.
// Finished jobs expire after jobTtlMs and retention is capped; that
// window is also the idempotency window for a repeated key.
export function createFanOutJobs(service, {
  perTargetBudgetMs = 5000,
  maxConcurrentJobs = 2,
  maxQueuedJobs = 20,
  maxActivePerUser = 5,
  maxTargets = 20,
  maxLegs = 50,
  jobTtlMs = 30 * 60_000,
  maxRetainedJobs = 200,
  now = Date.now,
} = {}) {
  const limits = { maxConcurrentJobs, maxQueuedJobs, maxActivePerUser,
    maxTargets, maxLegs, maxRetainedJobs };
  for (const [name, value] of Object.entries(limits)) {
    if (!Number.isInteger(value) || value < 1) {
      throw new Error(`${name} must be a positive integer`);
    }
  }
  if (!Number.isFinite(perTargetBudgetMs) || perTargetBudgetMs < 0) {
    throw new Error('perTargetBudgetMs must be >= 0');
  }
  if (!Number.isFinite(jobTtlMs) || jobTtlMs < 1) {
    throw new Error('jobTtlMs must be positive');
  }
  const jobs = new Map(); // id -> job, insertion ordered
  const byKey = new Map(); // userId:idempotencyKey -> id
  const queue = []; // job ids waiting, FIFO
  let running = 0;

  const iso = (ms) => new Date(ms).toISOString();
  const finished = (job) => job.finishedAtMs !== null;

  function prune() {
    const t = now();
    for (const job of jobs.values()) {
      if (finished(job) && t - job.finishedAtMs > jobTtlMs) {
        jobs.delete(job.id);
        byKey.delete(job.key);
      }
    }
    // Retention cap evicts the oldest finished jobs first. Queued and
    // running jobs are never evicted from under their owner.
    for (const job of jobs.values()) {
      if (jobs.size <= maxRetainedJobs) break;
      if (!finished(job)) continue;
      jobs.delete(job.id);
      byKey.delete(job.key);
    }
  }

  function view(job, sinceDirection = 0) {
    const { request, key, finishedAtMs, ...rest } = job;
    const from = Math.min(Math.max(0, sinceDirection), job.directions.length);
    return structuredClone({
      ...rest,
      directions: job.directions.slice(from),
      nextDirection: job.directions.length,
      queuePosition: job.status === 'queued' ? queue.indexOf(job.id) + 1 : 0,
    });
  }

  async function run(job) {
    const { request } = job;
    // Kill switches and quota are read when the attempt starts, not
    // when it queued, so a switch flipped while waiting still holds.
    const allKilled = job.targets.every((t) => service.killSwitches.isOff(t));
    const charge = allKilled
      ? 'killed' : service.chargeAttempt(job.userId, request.idempotencyKey);
    job.quotaCharged = charge === 'charged' ? 1 : 0;
    if (charge === 'exhausted') {
      job.status = 'quota-exhausted';
      job.finishedAtMs = now();
      job.finishedAt = iso(job.finishedAtMs);
      return;
    }
    job.status = 'running';
    job.startedAt = iso(now());
    for (const targetBookmaker of job.targets) {
      const started = now();
      let timer = null;
      try {
        const attempt = service.attemptDirection({
          sourceBookmaker: request.sourceBookmaker, targetBookmaker,
          legs: request.legs });
        const direction = perTargetBudgetMs > 0
          ? await Promise.race([attempt, new Promise((resolve) => {
            timer = setTimeout(() => resolve({
              targetBookmaker, status: 'failed', code: null,
              legs: request.legs.map((l) => ({ ...l, ok: false, flags: ['target-timeout'] })),
              flags: ['target-timeout'] }), perTargetBudgetMs);
            timer.unref?.();
          })])
          : await attempt;
        job.directions.push({ ...direction, latencyMs: Math.max(0, now() - started) });
      } catch {
        // Failure class only. Raw adapter error text can carry upstream
        // detail the caller has no need to see.
        job.directions.push({ targetBookmaker, status: 'failed', code: null,
          legs: request.legs.map((l) => ({ ...l, ok: false, flags: ['adapter-error'] })),
          flags: ['adapter-error'], latencyMs: Math.max(0, now() - started) });
      } finally {
        if (timer) clearTimeout(timer);
      }
      job.progress = { done: job.directions.length, total: job.targets.length };
    }
    const complete = job.directions.filter((d) => d.status === 'complete').length;
    const anyOk = job.directions.some((d) => d.legs.some((l) => l.ok));
    job.status = complete === job.directions.length ? 'complete'
      : anyOk ? 'partial' : 'failed';
    job.finishedAtMs = now();
    job.finishedAt = iso(job.finishedAtMs);
  }

  function pump() {
    while (running < maxConcurrentJobs && queue.length) {
      const job = jobs.get(queue.shift());
      if (!job || job.status !== 'queued') continue;
      running += 1;
      run(job)
        .catch(() => { // run() handles direction faults; this is the last fence
          job.status = 'failed';
          job.finishedAtMs = now();
          job.finishedAt = iso(job.finishedAtMs);
        })
        .finally(() => { running -= 1; prune(); pump(); });
    }
  }

  return {
    // Returns the job at once: running, queued with its position, or a
    // queue-full refusal with no id and no charge. The same user and
    // idempotency key return the same job inside the retention window,
    // so a retry never charges or runs twice.
    start(request) {
      const { userId, idempotencyKey, sourceBookmaker, targetBookmakers, legs } = request ?? {};
      if ('credentials' in (request ?? {}) || 'password' in (request ?? {})
        || 'session' in (request ?? {})) {
        throw new Error('conversion requests must never carry credentials');
      }
      if (typeof userId !== 'string' || !userId.trim() || userId.length > 128) {
        throw new Error('userId must be a string of 1-128 characters');
      }
      if (typeof idempotencyKey !== 'string' || !idempotencyKey.trim()
        || idempotencyKey.length > 128) {
        throw new Error('idempotencyKey must be a string of 1-128 characters');
      }
      if (typeof sourceBookmaker !== 'string' || !sourceBookmaker.trim()) {
        throw new Error('sourceBookmaker required');
      }
      if (!Array.isArray(targetBookmakers) || !targetBookmakers.length
        || targetBookmakers.some((t) => typeof t !== 'string' || !t.trim())) {
        throw new Error('targetBookmakers must be a non-empty array of bookmaker names');
      }
      if (!Array.isArray(legs) || !legs.length) throw new Error('at least one leg required');
      const targets = [...new Set(targetBookmakers)];
      if (targets.length > maxTargets) {
        throw new Error(`at most ${maxTargets} target bookmakers per job`);
      }
      if (legs.length > maxLegs) throw new Error(`at most ${maxLegs} legs per job`);
      prune();
      const key = `${userId}:${idempotencyKey}`;
      if (byKey.has(key)) return { ...view(jobs.get(byKey.get(key))), duplicate: true };
      const activeForUser = [...jobs.values()].filter(
        (j) => j.userId === userId && !finished(j)).length;
      const refusal = activeForUser >= maxActivePerUser ? 'per-user-limit'
        : running >= maxConcurrentJobs && queue.length >= maxQueuedJobs ? 'queue-full'
        : null;
      if (refusal) {
        return { id: null, userId, status: 'queue-full', targets, directions: [],
          progress: { done: 0, total: targets.length }, quotaCharged: 0, code: null,
          flags: ['queue-full', refusal], queuePosition: 0,
          createdAt: iso(now()), startedAt: null, finishedAt: null };
      }
      const job = { id: randomUUID(), userId, status: 'queued',
        targets, directions: [], progress: { done: 0, total: targets.length },
        quotaCharged: 0, code: null, createdAt: iso(now()), startedAt: null,
        finishedAt: null, finishedAtMs: null, key,
        request: { sourceBookmaker, idempotencyKey, legs: structuredClone(legs) } };
      jobs.set(job.id, job);
      byKey.set(key, job.id);
      queue.push(job.id);
      pump(); // a free slot starts (and charges) at once, as before
      return view(job);
    },
    // Owner only: another user polling this id learns nothing. Pass
    // sinceDirection from the last poll to stream only new directions.
    get(jobId, userId, { sinceDirection = 0 } = {}) {
      prune();
      const job = jobs.get(jobId);
      if (!job || job.userId !== userId) return null;
      return view(job, Number.isInteger(sinceDirection) ? sinceDirection : 0);
    },
    // Owner only. A queued job cancels free, since quota charges at
    // attempt start. A running job is in flight and refuses honestly.
    cancel(jobId, userId) {
      prune();
      const job = jobs.get(jobId);
      if (!job || job.userId !== userId) return null;
      if (job.status === 'queued') {
        queue.splice(queue.indexOf(job.id), 1);
        job.status = 'cancelled';
        job.finishedAtMs = now();
        job.finishedAt = iso(job.finishedAtMs);
      }
      return view(job);
    },
    // Counts and limits only, no user ids, for the ops dashboard.
    stats() {
      prune();
      return { queued: queue.length, running, retained: jobs.size, limits: { ...limits } };
    },
  };
}

// Promise 24 wall health (CP-15, CP-38). Health comes only from canary
// records with a time. No canary means unknown. An old canary means
// stale, not healthy. A kill switch means down. A registered local
// stub is never dressed up as live health.
export function wallHealth(service, canaryRecords = [],
  { now = Date.now(), staleAfterMs = 24 * 3600e3 } = {}) {
  const latest = new Map();
  for (const r of Array.isArray(canaryRecords) ? canaryRecords : []) {
    // A fake or unproven record never counts as a check. Only a
    // live record, or a legacy record with no source, can move
    // health off unknown.
    if (r?.source && r.source !== 'live') continue;
    const at = Date.parse(r?.at ?? '');
    if (!r?.direction || !Number.isFinite(at) || at > now + 60e3) continue;
    if (!latest.has(r.direction) || at > latest.get(r.direction).atMs) {
      latest.set(r.direction, { ...r, atMs: at });
    }
  }
  const wall = service.bookmakerWall();
  const directions = wall.directions.map((d) => {
    const canary = latest.get(d.direction) ?? null;
    let health = 'unknown';
    let reason = 'canary not run';
    if (d.killSwitchOff) { health = 'down'; reason = 'kill switch off'; }
    else if (!d.adapterRegistered) { health = 'unknown'; reason = 'no adapter registered'; }
    else if (canary) {
      const ageMs = now - canary.atMs;
      if (ageMs > staleAfterMs) { health = 'stale'; reason = 'last canary is old'; }
      else if (canary.status === 'complete') { health = 'healthy'; reason = 'last canary converted in full'; }
      else if (canary.status === 'partial') { health = 'degraded'; reason = 'last canary converted in part'; }
      else { health = 'down'; reason = 'last canary failed'; }
    }
    return { ...d, health, healthReason: reason,
      lastCanaryAt: canary ? new Date(canary.atMs).toISOString() : null };
  });
  const summary = {};
  for (const d of directions) summary[d.health] = (summary[d.health] ?? 0) + 1;
  return { directionCount: directions.length, directions, summary,
    provenWording: PROVEN_WORDING, liveCalls: false,
    label: 'Health is unknown until a canary runs against a live route. Local stubs prove no live health.' };
}
