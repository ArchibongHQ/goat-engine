// Conversion spike, offline only (Promise 5, 18, 24; CP-01, CP-15,
// CP-22, CP-33, CP-36, CP-38). No live bookmaker call, no account, no
// code is ever minted here. Pair fixtures are synthetic and labelled
// synthetic: they prove the mapping and skip logic per direction, not
// that a real bookmaker route works. A route joins the proven count
// only after saved real codes replay against it, which stays gated on
// counsel and bookmaker terms. Proven wording stays 8 bookies plus
// Betway by link until then.
import { randomUUID } from 'node:crypto';
import { createMappingTable } from './mapping.js';
import { createAdapterRegistry, createLocalStubAdapter } from './adapter.js';
import { createConversionService, createQuotaLedger } from './service.js';

export const PROVEN_WORDING = '8 bookies plus Betway by link';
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
export function createFanOutJobs(service, { perTargetBudgetMs = 5000 } = {}) {
  const jobs = new Map();
  const byKey = new Map();

  async function run(job, request) {
    job.status = 'running';
    for (const targetBookmaker of job.targets) {
      const started = Date.now();
      try {
        const attempt = service.attemptDirection({
          sourceBookmaker: request.sourceBookmaker, targetBookmaker,
          legs: request.legs });
        const direction = perTargetBudgetMs > 0
          ? await Promise.race([attempt, new Promise((resolve) => {
            const t = setTimeout(() => resolve({
              targetBookmaker, status: 'failed', code: null,
              legs: request.legs.map((l) => ({ ...l, ok: false, flags: ['target-timeout'] })),
              flags: ['target-timeout'] }), perTargetBudgetMs);
            t.unref?.();
          })])
          : await attempt;
        job.directions.push({ ...direction, latencyMs: Date.now() - started });
      } catch (e) {
        job.directions.push({ targetBookmaker, status: 'failed', code: null,
          legs: request.legs.map((l) => ({ ...l, ok: false, flags: ['adapter-error'] })),
          flags: ['adapter-error'], error: String(e?.message ?? e).slice(0, 200),
          latencyMs: Date.now() - started });
      }
      job.progress = { done: job.directions.length, total: job.targets.length };
    }
    const complete = job.directions.filter((d) => d.status === 'complete').length;
    const anyOk = job.directions.some((d) => d.legs.some((l) => l.ok));
    job.status = complete === job.directions.length ? 'complete'
      : anyOk ? 'partial' : 'failed';
    job.finishedAt = new Date().toISOString();
  }

  return {
    // Returns the job at once. The same user and idempotency key
    // return the same job, so a retry never charges or runs twice.
    start(request) {
      const { userId, idempotencyKey, targetBookmakers, legs } = request ?? {};
      if (!userId || !idempotencyKey) throw new Error('userId and idempotencyKey required');
      if (!Array.isArray(targetBookmakers) || !targetBookmakers.length
        || targetBookmakers.some((t) => typeof t !== 'string' || !t.trim())) {
        throw new Error('targetBookmakers must be a non-empty array of bookmaker names');
      }
      if (!Array.isArray(legs) || !legs.length) throw new Error('at least one leg required');
      const key = `${userId}:${idempotencyKey}`;
      if (byKey.has(key)) return { ...jobs.get(byKey.get(key)), duplicate: true };
      const targets = [...new Set(targetBookmakers)];
      const allKilled = targets.every((t) => service.killSwitches.isOff(t));
      const charge = allKilled ? 'killed' : service.chargeAttempt(userId, idempotencyKey);
      const job = { id: randomUUID(), userId, status: 'queued',
        targets, directions: [], progress: { done: 0, total: targets.length },
        quotaCharged: charge === 'charged' ? 1 : 0, code: null,
        createdAt: new Date().toISOString(), finishedAt: null };
      jobs.set(job.id, job);
      byKey.set(key, job.id);
      if (charge === 'exhausted') {
        job.status = 'quota-exhausted';
        job.finishedAt = job.createdAt;
        return { ...job };
      }
      job.done = run(job, request).then(() => ({ ...job }));
      return { ...job };
    },
    // Owner only: another user polling this id learns nothing.
    get(jobId, userId) {
      const job = jobs.get(jobId);
      if (!job || job.userId !== userId) return null;
      const { done, ...view } = job;
      return structuredClone(view);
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
