// Promise 5, 18, 24 offline spike: pair fixtures, fan-out job, wall
// health. Synthetic only, no live bookmaker call, code always null.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { PAIR_FIXTURES, createSpikeService, replayPairFixtures,
  createFanOutJobs, wallHealth } from '../src/spike.js';
import { createConversionService, createQuotaLedger } from '../src/service.js';
import { createMappingTable } from '../src/mapping.js';
import { createAdapterRegistry, createLocalStubAdapter } from '../src/adapter.js';

test('pair fixtures replay: converted and skipped reasons match per direction', async () => {
  const report = await replayPairFixtures();
  assert.equal(report.ok, true, JSON.stringify(report.pairs));
  assert.equal(report.pairs.length, PAIR_FIXTURES.length);
  assert.equal(report.liveCalls, false);
  assert.match(report.provenWording, /SportyBet is the source/);
  assert.match(report.provenWording, /0 live routes are proven/);
  for (const pair of report.pairs) {
    assert.equal(pair.synthetic, true);
    assert.equal(pair.converted, 2);
    assert.equal(pair.skipped.length, 2);
    assert.equal(pair.code, null);
  }
});

test('fan-out job: one charge, progress, partial directions, owner fence, idempotent', async () => {
  const service = createSpikeService({ quota: 1 });
  const jobs = createFanOutJobs(service);
  const legs = [{ fixtureId: 'f1', market: '1x2', selection: 'home' },
    { fixtureId: 'f2', market: 'corners-9.5', selection: 'over' }];
  const started = jobs.start({ userId: 'spike-replay', idempotencyKey: 'job-1',
    sourceBookmaker: 'SportyBet', targetBookmakers: ['Bet9ja', 'BetKing', 'Bet9ja'], legs });
  assert.equal(started.quotaCharged, 1);
  assert.equal(started.progress.total, 2);
  const dup = jobs.start({ userId: 'spike-replay', idempotencyKey: 'job-1',
    sourceBookmaker: 'SportyBet', targetBookmakers: ['Bet9ja'], legs });
  assert.equal(dup.id, started.id);
  assert.equal(dup.duplicate, true);
  await new Promise((r) => setTimeout(r, 50));
  const done = jobs.get(started.id, 'spike-replay');
  assert.equal(done.status, 'partial');
  assert.deepEqual(done.progress, { done: 2, total: 2 });
  assert.ok(done.directions.every((d) => d.code === null && d.latencyMs >= 0));
  assert.equal(jobs.get(started.id, 'someone-else'), null);
  const broke = jobs.start({ userId: 'spike-replay', idempotencyKey: 'job-2',
    sourceBookmaker: 'SportyBet', targetBookmakers: ['Bet9ja'], legs });
  assert.equal(broke.status, 'quota-exhausted');
  assert.equal(broke.quotaCharged, 0);
});

test('fan-out job: a slow direction times out and is listed, others still land', async () => {
  const registry = createAdapterRegistry();
  registry.register({ bookmaker: 'SlowBet', kind: 'local-stub', authMode: 'logged-out',
    convertLeg: () => new Promise((r) => setTimeout(() => r({ ok: true, flags: [] }), 200)) });
  registry.register(createLocalStubAdapter({ bookmaker: 'FastBet', availableMarkets: ['1x2'] }));
  const service = createConversionService({
    mappingTable: createMappingTable({ version: 1, entries: ['SlowBet', 'FastBet'].map(
      (targetBookmaker) => ({ sourceBookmaker: 'SportyBet', targetBookmaker,
        sourceMarket: '1x2', targetMarket: '1x2', equivalence: 'exact', flags: [] })) }),
    registry, quotaLedger: createQuotaLedger({ u1: 5 }),
    sleeper: async () => {}, minDelayMs: 0 });
  const jobs = createFanOutJobs(service, { perTargetBudgetMs: 30 });
  const started = jobs.start({ userId: 'u1', idempotencyKey: 'job-slow',
    sourceBookmaker: 'SportyBet', targetBookmakers: ['SlowBet', 'FastBet'],
    legs: [{ fixtureId: 'f1', market: '1x2', selection: 'home' }] });
  await new Promise((r) => setTimeout(r, 120));
  const done = jobs.get(started.id, 'u1');
  assert.equal(done.directions.find((d) => d.targetBookmaker === 'SlowBet').flags[0], 'target-timeout');
  assert.equal(done.directions.find((d) => d.targetBookmaker === 'FastBet').status, 'complete');
  assert.equal(done.status, 'partial');
});

test('wall health: unknown without canary, stale when old, healthy only on fresh full canary', () => {
  const service = createSpikeService();
  const now = Date.parse('2026-12-17T21:00:00Z');
  const none = wallHealth(service, [], { now });
  assert.ok(none.directions.every((d) => d.health === 'unknown'));
  const wall = wallHealth(service, [
    { direction: 'SportyBet->Bet9ja', status: 'complete', at: '2026-12-17T20:30:00Z' },
    { direction: 'SportyBet->BetKing', status: 'partial', at: '2026-12-17T20:30:00Z' },
    { direction: 'SportyBet->MSport', status: 'failed', at: '2026-12-17T20:30:00Z' },
    { direction: 'SportyBet->Betano', status: 'complete', at: '2026-12-10T20:30:00Z' },
    { direction: 'SportyBet->1xBet', status: 'complete', at: 'not-a-date' },
  ], { now });
  const health = Object.fromEntries(wall.directions.map((d) => [d.direction, d.health]));
  assert.equal(health['SportyBet->Bet9ja'], 'healthy');
  assert.equal(health['SportyBet->BetKing'], 'degraded');
  assert.equal(health['SportyBet->MSport'], 'down');
  assert.equal(health['SportyBet->Betano'], 'stale');
  assert.equal(health['SportyBet->1xBet'], 'unknown');
  service.killSwitches.setAdapter('Bet9ja', true);
  const killed = wallHealth(service,
    [{ direction: 'SportyBet->Bet9ja', status: 'complete', at: '2026-12-17T20:30:00Z' }], { now });
  assert.equal(killed.directions.find((d) => d.direction === 'SportyBet->Bet9ja').health, 'down');
});
