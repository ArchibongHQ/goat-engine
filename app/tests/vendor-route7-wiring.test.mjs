// Vendor route 7 wiring audit, 17 Dec 2026. Each test names a helper
// that existed but was not wired, or wired in the wrong shape.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createMappingTable } from '../conversion/src/mapping.js';
import { createAdapterRegistry, createLocalStubAdapter } from '../conversion/src/adapter.js';
import { createConversionService, createQuotaLedger } from '../conversion/src/service.js';
import { flutterwaveSecondRail } from '../blocked-slice/index.mjs';
import { createPayments } from '../payments/payments.mjs';
import { createApp } from '../user-dashboard/server.mjs';
import * as P from '../liveproof-promises/promises.mjs';

function conversionService() {
  const mappingTable = createMappingTable({ version: 1, entries: [
    { sourceBookmaker: 'sportybet-ng', targetBookmaker: 'bet9ja', sourceMarket: '1x2', targetMarket: '1x2', equivalence: 'exact', flags: [] },
    { sourceBookmaker: 'sportybet-ng', targetBookmaker: 'betking', sourceMarket: '1x2', targetMarket: '1x2', equivalence: 'exact', flags: [] },
  ] });
  const registry = createAdapterRegistry();
  registry.register(createLocalStubAdapter({ bookmaker: 'bet9ja', availableMarkets: ['1x2'] }));
  registry.register(createLocalStubAdapter({ bookmaker: 'betking', availableMarkets: [] }));
  const ledger = createQuotaLedger({ u1: 5 });
  const svc = createConversionService({ mappingTable, registry, quotaLedger: ledger, sleeper: async () => {}, minDelayMs: 0 });
  return { svc, ledger };
}
const legs = [{ fixtureId: 'f1', market: '1x2', selection: 'home' }];

test('convertMulti fans out to every target, one quota charge, code never minted', async () => {
  const { svc, ledger } = conversionService();
  const r = await svc.convertMulti({ userId: 'u1', idempotencyKey: 'm1', sourceBookmaker: 'sportybet-ng',
    targetBookmakers: ['bet9ja', 'betking', 'bet9ja'], authMode: 'logged-out', legs });
  assert.equal(r.directions.length, 2, 'duplicate targets collapse');
  assert.equal(r.directions[0].targetBookmaker, 'bet9ja');
  assert.equal(r.directions[0].status, 'complete');
  assert.equal(r.directions[1].status, 'failed');
  assert.equal(r.status, 'partial');
  assert.equal(r.quotaCharged, 1);
  assert.equal(ledger.balance('u1'), 4, 'one charge for the whole fan-out');
  assert.equal(r.code, null);
  await assert.rejects(() => svc.convertMulti({ userId: 'u1', idempotencyKey: 'm2', sourceBookmaker: 'sportybet-ng',
    targetBookmakers: [], authMode: 'logged-out', legs }), /targetBookmakers/);
  assert.equal(ledger.balance('u1'), 4, 'invalid fan-out charges nothing');
});

test('bookmakerWall reads the real mapping table, registry and kill switches', () => {
  const { svc } = conversionService();
  const wall = svc.bookmakerWall();
  assert.equal(wall.directionCount, 2);
  const d = wall.directions.find((x) => x.direction === 'sportybet-ng->bet9ja');
  assert.equal(d.adapterRegistered, true);
  assert.equal(d.killSwitchOff, false);
  assert.match(d.health, /unknown/);
  svc.killSwitches.setAdapter('betking', true);
  assert.equal(svc.bookmakerWall().directions.find((x) => x.targetBookmaker === 'betking').killSwitchOff, true);
});

test('flutterwave secondRail matches the payments shape end to end', async () => {
  const calls = [];
  const rail = flutterwaveSecondRail({
    env: { FLUTTERWAVE_SECRET_KEY: 'FLWSECK_TEST-x', FLUTTERWAVE_WEBHOOK_HASH: 'hash-1' },
    fetchImpl: async (url, opts) => {
      calls.push(String(url));
      const data = String(url).includes('/payments')
        ? { link: 'https://checkout.example/x' }
        : { id: 7, amount: 200, currency: 'NGN', status: 'successful', tx_ref: calls.txRef };
      return { ok: true, json: async () => ({ status: 'success', data }) };
    },
  });
  let t = Date.UTC(2026, 11, 17, 7, 0, 0);
  const pay = createPayments({ now: () => t, secondRail: rail, pendingPollAfterMs: 0 });
  const co = await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'second-ngn', email: 'a@example.invalid' });
  assert.equal(co.ok, true, JSON.stringify(co));
  assert.equal(co.mode, 'test');
  assert.equal(co.hostedCheckoutUrl, 'https://checkout.example/x');
  calls.txRef = co.checkout.reference;
  t += 60e3;
  const poll = await pay.pollPending();
  assert.equal(poll.granted, 1, JSON.stringify(poll));
  assert.ok(calls.some((u) => u.includes('verify_by_reference') && u.includes(encodeURIComponent(co.checkout.reference))),
    `verify must look up by tx_ref, calls: ${calls.join(', ')}`);
  assert.equal(pay.snapshot('u1').tier, 'jjc');
});

test('dashboard live scores uses the injected search, sourced and labelled', async () => {
  const server = createApp({ env: {}, liveScoresSearch: async (q) => [
    { title: 'Match centre', url: 'https://example.com/m', snippet: `Arsenal 2-1 Chelsea (${q})`, fetchedAt: '2026-12-17T17:00:00Z' },
    { title: 'No source', snippet: 'Fake 9-9' },
  ] });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  try {
    const base = `http://127.0.0.1:${server.address().port}`;
    const hit = await (await fetch(`${base}/api/live-scores?q=Arsenal`)).json();
    assert.equal(hit.status, 'ai-search');
    assert.equal(hit.matches.length, 1);
    assert.match(hit.label, /not a licensed live feed/i);
    const noQuery = await (await fetch(`${base}/api/live-scores`)).json();
    assert.equal(noQuery.status, 'unavailable');
    assert.deepEqual(noQuery.matches, []);
  } finally { server.close(); }
  const bare = createApp({ env: {} });
  await new Promise((r) => bare.listen(0, '127.0.0.1', r));
  try {
    const r = await (await fetch(`http://127.0.0.1:${bare.address().port}/api/live-scores?q=Arsenal`)).json();
    assert.equal(r.status, 'unavailable', 'no injected search stays honest, never invented');
  } finally { bare.close(); }
});

test('stale labels: live scores, multi-convert, wall and second rail say what is true now', () => {
  assert.notEqual(P.deferred(7).status, 'deferred', 'live scores moved to AI search day one, not deferred');
  assert.equal(P.deferred(12).status, 'deferred');
  assert.equal(P.deferred(20).status, 'deferred');
  for (const n of [7, 18, 24]) assert.equal(P.PROMISES.find((p) => p.n === n).status, 'ready', `promise ${n}`);
  assert.match(P.PROMISES.find((p) => p.n === 7).blocker, /AI search/i);
  const c = P.checkoutShape({ tier: 'jjc', days: 1, ngn: 200 }, 'flutterwave-ngn');
  assert.equal(c.rail, 'flutterwave-ngn');
  assert.doesNotMatch(c.label, /name gate/i);
  assert.match(P.PROMISES.find((p) => p.n === 23).blocker, /Flutterwave/i);
});
