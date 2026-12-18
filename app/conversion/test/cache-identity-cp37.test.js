import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createMappingTable } from '../src/mapping.js';
import { createAdapterRegistry, createLocalStubAdapter } from '../src/adapter.js';
import { createConversionService, createQuotaLedger } from '../src/service.js';
import { cacheKeyFor, createConversionCache } from '../src/ops.js';

const base = {
  code: 'ABC123', sourceBookmaker: 'sportybet-ng', targetBookmaker: 'bet9ja',
  legs: [{ fixtureId: 'f1', market: 'over-under', specifier: 'total=2.5', selection: 'over' }],
};

// CP-37: a cached conversion is only the same conversion when the
// code, route and every leg identity match. A reused code with
// different legs must never replay the first slip.
test('cache key separates leg identity under the same code and market set', () => {
  const key = cacheKeyFor(base);
  const variants = [
    [{ ...base.legs[0], fixtureId: 'f2' }],
    [{ ...base.legs[0], specifier: 'total=3.5' }],
    [{ ...base.legs[0], selection: 'under' }],
    [{ ...base.legs[0], outcome: 'under' }],
    [base.legs[0], base.legs[0]],
  ];
  for (const legs of variants) {
    assert.notEqual(cacheKeyFor({ ...base, legs }), key);
  }
  const two = [base.legs[0],
    { fixtureId: 'f2', market: '1x2', specifier: '', selection: 'home' }];
  assert.equal(
    cacheKeyFor({ ...base, legs: two }),
    cacheKeyFor({ ...base, legs: [...two].reverse() }));
});

test('cache key fields cannot collide through delimiter text', () => {
  const a = cacheKeyFor({ code: 'x::s', sourceBookmaker: 't',
    targetBookmaker: 'u', legs: base.legs });
  const b = cacheKeyFor({ code: 'x', sourceBookmaker: 's::t',
    targetBookmaker: 'u', legs: base.legs });
  assert.notEqual(a, b);
  const c = cacheKeyFor({ ...base, code: null, legs: [
    { fixtureId: 'f:1', market: 'm', selection: 's' }] });
  const d = cacheKeyFor({ ...base, code: null, legs: [
    { fixtureId: 'f', market: '1:m', selection: 's' }] });
  assert.notEqual(c, d);
});

test('cache refuses bad wiring and never stores a non-complete result', () => {
  for (const opts of [
    { ttlMs: 0 }, { ttlMs: -1 }, { ttlMs: Number.NaN },
    { maxEntries: 0 }, { maxEntries: -1 }, { maxEntries: 1.5 },
    { now: 'now' },
  ]) {
    assert.throws(() => createConversionCache(opts), /cache/);
  }
  const cache = createConversionCache({ now: () => 1000 });
  for (const value of [null, { status: 'failed' }, { status: 'partial' }]) {
    assert.equal(cache.set('k', value), false);
    assert.equal(cache.get('k'), null);
  }
  assert.equal(cache.set('k', { status: 'complete' }), true);
  assert.equal(cache.get('k').value.status, 'complete');
});

test('cache entry from a future clock reading is not served', () => {
  let t = 10_000;
  const cache = createConversionCache({ ttlMs: 1000, now: () => t });
  cache.set('k', { status: 'complete' });
  t = 0;
  assert.equal(cache.get('k'), null);
  assert.equal(cache.stats().size, 0);
});

test('same code with different legs books again instead of replaying', async () => {
  const table = createMappingTable({ version: 1, entries: [
    { sourceBookmaker: 'sportybet-ng', targetBookmaker: 'bet9ja',
      sourceMarket: '1x2', targetMarket: '1x2', equivalence: 'exact', flags: [] },
  ] });
  const registry = createAdapterRegistry();
  const stub = createLocalStubAdapter(
    { bookmaker: 'bet9ja', availableMarkets: ['1x2'] });
  let calls = 0;
  registry.register({ ...stub, convertLeg: async (leg) => {
    calls += 1; return stub.convertLeg(leg);
  } });
  const svc = createConversionService({
    mappingTable: table, registry,
    quotaLedger: createQuotaLedger({ 'user-1': 5 }),
    sleeper: async () => {}, minDelayMs: 0, now: () => 1_000_000,
  });
  const req = (fixtureId, key) => ({
    userId: 'user-1', idempotencyKey: key, code: 'ABC123',
    sourceBookmaker: 'sportybet-ng', targetBookmaker: 'bet9ja',
    authMode: 'logged-out',
    legs: [{ fixtureId, market: '1x2', selection: 'home' }],
  });
  const first = await svc.convert(req('f1', 'k1'));
  const second = await svc.convert(req('f2', 'k2'));
  assert.equal(first.legs[0].fixtureId, 'f1');
  assert.equal(second.cached, undefined);
  assert.equal(second.legs[0].fixtureId, 'f2');
  assert.equal(calls, 2);
});
