import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createMappingTable } from '../src/mapping.js';
import { createAdapterRegistry, createLocalStubAdapter } from '../src/adapter.js';
import { createConversionService, createQuotaLedger } from '../src/service.js';
import { createConversionCache, createPairTelemetry, cacheKeyFor } from '../src/ops.js';

const table = () => createMappingTable({
  version: 1,
  entries: [
    { sourceBookmaker: 'sportybet-ng', targetBookmaker: 'bet9ja', sourceMarket: '1x2', targetMarket: '1x2', equivalence: 'exact', flags: [] },
    { sourceBookmaker: 'sportybet-ng', targetBookmaker: 'bet9ja', sourceMarket: 'over-under-2.5', targetMarket: 'total-goals-2.5', equivalence: 'equivalent', flags: [] },
  ],
});

function service({ quota = 5, now, onAlert } = {}) {
  const ledger = createQuotaLedger({ 'user-1': quota });
  const reg = createAdapterRegistry();
  const stub = createLocalStubAdapter({ bookmaker: 'bet9ja', availableMarkets: ['1x2', 'total-goals-2.5'] });
  let calls = 0;
  reg.register({ ...stub, convertLeg: async (leg) => { calls += 1; return stub.convertLeg(leg); } });
  const svc = createConversionService({
    mappingTable: table(), registry: reg, quotaLedger: ledger,
    sleeper: async () => {}, minDelayMs: 0, now, onAlert,
  });
  return { svc, ledger, calls: () => calls };
}

const req = (legs, key = 'attempt-1', extra = {}) => ({
  userId: 'user-1', idempotencyKey: key,
  sourceBookmaker: 'sportybet-ng', targetBookmaker: 'bet9ja',
  authMode: 'logged-out', legs, ...extra,
});
const legs = [
  { fixtureId: 'f1', market: '1x2', selection: 'home' },
  { fixtureId: 'f2', market: 'over-under-2.5', selection: 'over' },
];

// CP-37: same code twice inside 30 minutes books once, odds age shown.
test('cache key includes code, source, target and market set, order free', () => {
  const a = cacheKeyFor({ code: 'ABC123', sourceBookmaker: 's', targetBookmaker: 't', legs });
  const b = cacheKeyFor({ code: 'ABC123', sourceBookmaker: 's', targetBookmaker: 't', legs: [...legs].reverse() });
  assert.equal(a, b);
  assert.notEqual(a, cacheKeyFor({ code: 'XYZ999', sourceBookmaker: 's', targetBookmaker: 't', legs }));
  assert.notEqual(a, cacheKeyFor({ code: 'ABC123', sourceBookmaker: 's', targetBookmaker: 'other', legs }));
  assert.notEqual(a, cacheKeyFor({ code: 'ABC123', sourceBookmaker: 's', targetBookmaker: 't', legs: [legs[0]] }));
});

test('second convert inside TTL serves cache: books once, no quota, odds age shown', async () => {
  let t = 1_000_000;
  const { svc, ledger, calls } = service({ now: () => t });
  const first = await svc.convert(req(legs, 'k1', { code: 'ABC123' }));
  assert.equal(first.status, 'complete');
  assert.equal(first.cached, undefined);
  t += 5 * 60 * 1000;
  const second = await svc.convert(req(legs, 'k2', { code: 'ABC123' }));
  assert.equal(second.cached, true);
  assert.equal(second.oddsAgeMs, 5 * 60 * 1000);
  assert.equal(second.quotaCharged, 0);
  assert.ok(second.flags.includes('served-from-cache'));
  assert.equal(calls(), 2); // one booking pass of two legs, not two
  assert.equal(ledger.balance('user-1'), 4);
});

test('cache entry expires after 30 minutes and books again', async () => {
  let t = 1_000_000;
  const { svc, calls } = service({ now: () => t });
  await svc.convert(req(legs, 'k1', { code: 'ABC123' }));
  t += 30 * 60 * 1000 + 1;
  const again = await svc.convert(req(legs, 'k2', { code: 'ABC123' }));
  assert.equal(again.cached, undefined);
  assert.equal(again.quotaCharged, 1);
  assert.equal(calls(), 4);
});

test('failed conversion is never cached, a retry really retries', async () => {
  const { svc } = service();
  const bad = [{ fixtureId: 'f9', market: 'corners-9.5', selection: 'over' }];
  const first = await svc.convert(req(bad, 'k1', { code: 'BAD1' }));
  assert.equal(first.status, 'failed');
  const second = await svc.convert(req(bad, 'k2', { code: 'BAD1' }));
  assert.equal(second.cached, undefined);
  assert.equal(second.quotaCharged, 1);
});

test('cache unit: bounded size, expired entries evicted on read', () => {
  let t = 0;
  const cache = createConversionCache({ ttlMs: 1000, now: () => t, maxEntries: 2 });
  cache.set('a', { status: 'complete' });
  cache.set('b', { status: 'complete' });
  cache.set('c', { status: 'complete' });
  assert.equal(cache.get('a'), null); // oldest evicted at the bound
  t = 1001;
  assert.equal(cache.get('b'), null); // expired
  assert.deepEqual(cache.stats(), { hits: 0, misses: 2, size: 1 });
});

// CP-38: every conversion logs request id, pair, counts, skipped
// reasons, latency and failure class. Pair summary and break alert.
test('telemetry records pair, counts, skipped reasons, latency, failure class', async () => {
  const { svc } = service();
  const ok = await svc.convert(req(legs, 'k1', { code: 'OK1' }));
  assert.ok(ok.requestId);
  await svc.convert(req([{ fixtureId: 'f9', market: 'corners-9.5', selection: 'over' }], 'k2', { code: 'BAD1' }));
  const events = svc.telemetry.events();
  assert.equal(events.length, 2);
  assert.equal(events[0].pair, 'sportybet-ng->bet9ja');
  assert.equal(events[0].requestId, ok.requestId);
  assert.equal(events[0].legsTotal, 2);
  assert.equal(events[0].legsOk, 2);
  assert.deepEqual(events[0].skippedReasons, []);
  assert.equal(events[0].failureClass, 'none');
  assert.ok(Number.isFinite(events[0].latencyMs));
  assert.equal(events[1].failureClass, 'mapping');
  assert.ok(events[1].skippedReasons.length > 0);
  const [pair] = svc.telemetry.summary();
  assert.equal(pair.attempts, 2);
  assert.equal(pair.complete, 1);
  assert.equal(pair.failed, 1);
  assert.equal(pair.successRate, 0.5);
  assert.equal(pair.lastFailureClass, 'mapping');
});

test('route break alert fires once at the failure streak, resets on success', async () => {
  const alerts = [];
  const { svc } = service({ quota: 20, onAlert: (a) => alerts.push(a) });
  const bad = [{ fixtureId: 'f9', market: 'corners-9.5', selection: 'over' }];
  for (let i = 0; i < 4; i++) await svc.convert(req(bad, `bad-${i}`, { code: `BAD${i}` }));
  assert.equal(alerts.length, 1);
  assert.equal(alerts[0].pair, 'sportybet-ng->bet9ja');
  assert.equal(alerts[0].consecutiveFailures, 3);
  await svc.convert(req(legs, 'good-1', { code: 'OK1' }));
  for (let i = 0; i < 3; i++) await svc.convert(req(bad, `bad2-${i}`, { code: `BADX${i}` }));
  assert.equal(alerts.length, 2);
});

test('telemetry unit: cache hits counted apart from attempts', () => {
  const tel = createPairTelemetry({ now: () => 42 });
  tel.record({ requestId: 'r1', pair: 'a->b', status: 'complete', legsTotal: 1, legsOk: 1, skippedReasons: [], latencyMs: 10, failureClass: 'none', cached: true });
  const [pair] = tel.summary();
  assert.equal(pair.attempts, 0);
  assert.equal(pair.cachedHits, 1);
  assert.equal(pair.successRate, null);
});
