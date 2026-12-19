// Fake transport only. No live bookmaker call, login or stake.
// The bridge prices a leg only from the odds in the reload reply,
// stamped with the time that reply was received. Caller odds, a
// caller capturedAt and a cache storedAt are never a capture.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createAdapterRegistry } from '../src/adapter.js';
import {
  createPriceBridgeAdapter, priceFromReloadedLeg,
  PRICE_BRIDGE_BOOKMAKERS,
} from '../src/price-bridge.js';

const RECEIPT = Date.parse('2026-12-19T16:30:00.000Z');
const RECEIPT_ISO = '2026-12-19T16:30:00.000Z';
const OLD = '2026-12-19T10:00:00.000Z';

const callerLegs = [
  { eventId: 'sr:match:1', market: '1X2', specifier: '', outcome: 'Home',
    marketId: 1, outcomeId: 1, odds: 9.99, capturedAt: OLD, storedAt: OLD,
    price: { odds: 9.99, capturedAt: OLD } },
  { eventId: 'sr:match:2', market: 'Total Goals', specifier: 'total=2.5',
    outcome: 'Over', marketId: 18, outcomeId: 12, odds: 8.88,
    storedAt: OLD },
];

const msportTransport = {
  async create() { return { data: { shareCode: 'AbC123xY' } }; },
  async load() {
    return { data: { bettableBetSlip: [
      { event: { eventId: 'sr:match:1' },
        market: { id: 1, description: '1X2', specifiers: '' },
        outcome: { id: 1, description: 'Home', odds: 1.85 } },
      { event: { eventId: 'sr:match:2' },
        market: { id: 18, description: 'Total Goals', specifiers: 'total=2.5' },
        outcome: { id: 12, description: 'Over', odds: null } },
    ] } };
  },
};

test('MSport create returns reloaded legs priced at receipt time', async () => {
  const a = createPriceBridgeAdapter('msport',
    { transport: msportTransport, now: () => RECEIPT });
  const r = await a.convertSlip(callerLegs);
  assert.equal(r.status, 'complete');
  assert.equal(r.code, 'AbC123xY');
  assert.equal(r.legs.length, 2);
  assert.deepEqual(r.legs[0].price, { odds: 1.85, capturedAt: RECEIPT_ISO });
  assert.equal(r.legs[0].odds, 1.85);
  // Null odds in the reload drop the price. Caller odds 8.88 and
  // the cache storedAt must not fill the gap.
  assert.equal(r.legs[1].price, null);
  assert.equal('odds' in r.legs[1], false);
  for (const leg of r.legs) {
    assert.equal('storedAt' in leg, false);
    assert.equal('capturedAt' in leg, false);
  }
  assert.equal(JSON.stringify(r).includes(OLD), false);
  assert.equal(JSON.stringify(r).includes('9.99'), false);
});

test('Bangbet shares the same stamp bridge, caller odds stay input only', async () => {
  let payload = null;
  const transport = {
    async create(book, path, body) {
      payload = body;
      return { result: 1, data: 'Bang1234' };
    },
    async load() {
      return { result: 1, data: { items: [
        { eventId: 'sr:match:1', marketId: 1, specifiers: '', outcomeId: 1,
          marketName: '1X2', outcomeName: 'Home', odds: 2.1 },
        { eventId: 'sr:match:2', marketId: 18, specifiers: 'total=2.5',
          outcomeId: 12, marketName: 'Total Goals', outcomeName: 'Over',
          odds: null },
      ] } };
    },
  };
  const a = createPriceBridgeAdapter('bangbet',
    { transport, now: () => RECEIPT });
  const r = await a.convertSlip(callerLegs);
  assert.equal(r.status, 'complete');
  assert.deepEqual(r.legs[0].price, { odds: 2.1, capturedAt: RECEIPT_ISO });
  assert.equal(r.legs[1].price, null);
  assert.ok(payload.items.every((i) => i.amount === 0));
});

test('load stamps each reply at its own receipt time', async () => {
  let t = RECEIPT;
  const a = createPriceBridgeAdapter('msport',
    { transport: msportTransport, now: () => t });
  const first = await a.loadSlip('AbC123xY');
  t = RECEIPT + 60_000;
  const second = await a.loadSlip('AbC123xY');
  assert.equal(first.legs[0].price.capturedAt, RECEIPT_ISO);
  assert.equal(second.legs[0].price.capturedAt,
    '2026-12-19T16:31:00.000Z');
});

test('registry gate allows MSport and Bangbet only', () => {
  assert.deepEqual([...PRICE_BRIDGE_BOOKMAKERS], ['MSport', 'Bangbet']);
  const reg = createAdapterRegistry();
  reg.register(createPriceBridgeAdapter('msport',
    { transport: msportTransport, now: () => RECEIPT }));
  reg.register(createPriceBridgeAdapter('bangbet',
    { transport: msportTransport, now: () => RECEIPT }));
  assert.deepEqual(reg.list(), ['MSport', 'Bangbet']);
  for (const bookmaker of ['Football.com', 'Betway', 'betPawa', 'BetKing']) {
    assert.throws(() => createAdapterRegistry().register({
      bookmaker, kind: 'phase1-logged-out', authMode: 'logged-out',
      convertLeg: async () => ({ ok: true, flags: [] }),
    }), /allowlist/);
  }
  assert.throws(() => createAdapterRegistry().register({
    bookmaker: 'MSport', kind: 'live', authMode: 'logged-out',
    convertLeg: async () => ({ ok: true, flags: [] }),
  }), /allowlist|local-stub/);
  assert.throws(() => createAdapterRegistry().register({
    bookmaker: 'MSport', kind: 'phase1-logged-out', authMode: 'logged-in',
    convertLeg: async () => ({ ok: true, flags: [] }),
  }), /logged-out/);
  assert.throws(() => createPriceBridgeAdapter('football',
    { transport: msportTransport }), /MSport and Bangbet only/);
});

test('storedAt, unstamped and invalid odds never become a price', () => {
  assert.equal(priceFromReloadedLeg(
    { odds: 1.85, storedAt: OLD,
      price: { odds: 1.85, capturedAt: RECEIPT_ISO } }), null);
  assert.equal(priceFromReloadedLeg({ odds: 1.85 }), null);
  assert.equal(priceFromReloadedLeg(
    { odds: null, price: { odds: null, capturedAt: RECEIPT_ISO } }), null);
  assert.equal(priceFromReloadedLeg(
    { odds: 1, price: { odds: 1, capturedAt: RECEIPT_ISO } }), null);
  assert.equal(priceFromReloadedLeg(
    { odds: 1.85, price: { odds: 9.99, capturedAt: RECEIPT_ISO } }), null);
  assert.deepEqual(priceFromReloadedLeg(
    { odds: 1.85, price: { odds: 1.85, capturedAt: RECEIPT_ISO } }),
    { odds: 1.85, capturedAt: RECEIPT_ISO });
});

test('convertLeg refuses without a slip, no transport call made', async () => {
  let calls = 0;
  const transport = {
    async create() { calls += 1; return {}; },
    async load() { calls += 1; return {}; },
  };
  const a = createPriceBridgeAdapter('msport', { transport });
  const r = await a.convertLeg({ fixtureId: 'f1', targetMarket: '1x2' });
  assert.equal(r.ok, false);
  assert.ok(r.flags.includes('slip-identity-required'));
  assert.equal(calls, 0);
});
