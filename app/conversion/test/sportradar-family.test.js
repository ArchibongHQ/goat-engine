// Synthetic transport only. These tests prove the adapter logic and
// the 20 of 20 exact reload bar. They prove no live route: a route
// counts as proven only after the same check passes logged out on
// the real bookmaker, in each direction the route allows.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  createSportradarAdapter, msportPayload, footballPayload, footballCode,
  bangbetPayload, parseMsportLoad, parseFootballLoad, parseBangbetLoad,
} from '../src/sportradar-family.js';

const legs20 = Array.from({ length: 20 }, (_, i) => ({
  eventId: `sr:match:${2000 + i}`,
  market: i % 2 ? 'Total Goals' : '1X2',
  specifier: i % 2 ? 'total=2.5' : '',
  outcome: i % 2 ? 'Over' : 'Home',
  marketId: i % 2 ? 18 : 1, outcomeId: i % 2 ? 12 : 1,
}));

const msportBody = (legs) => ({
  bizCode: 10000,
  data: {
    bettableBetSlip: legs.map((l) => ({
      event: { eventId: l.eventId },
      market: { id: l.marketId, description: l.market, specifiers: l.specifier },
      outcome: { id: l.outcomeId, description: l.outcome },
    })),
  },
});

test('MSport payload and parser keep eventId identity exact', () => {
  assert.deepEqual(msportPayload([legs20[1]]), {
    selections: [{ eventId: 'sr:match:2001', marketId: 18, specifier: 'total=2.5', outcomeId: 12 }],
  });
  assert.deepEqual(parseMsportLoad(msportBody([legs20[1]])), [legs20[1]]);
  assert.throws(() => parseMsportLoad({ data: {} }), /bettableBetSlip/);
});

test('MSport create reloads 20 of 20 exact and hands over the code', async () => {
  const calls = [];
  const transport = {
    async create(book, path, payload) {
      calls.push([book, path, payload.selections.length]);
      return { bizCode: 10000, data: { shareCode: 'AbC123xY' } };
    },
    async load(book, path, code) {
      calls.push([book, path, code]);
      return msportBody(legs20);
    },
  };
  const r = await createSportradarAdapter('msport', { transport }).create(legs20);
  assert.equal(r.status, 'complete');
  assert.equal(r.code, 'AbC123xY');
  assert.equal(r.check.proven, true);
  assert.deepEqual(calls, [
    ['msport', '/api/ng/orders/real-sports/order/share', 20],
    ['msport', '/api/ng/orders/real-sports/order/share/AbC123xY', 'AbC123xY'],
  ]);
});

test('dropped legs are partial, extra or moved legs withhold the code', async () => {
  const mk = (legs) => ({
    async create() { return { data: { shareCode: 'AbC123xY' } }; },
    async load() { return msportBody(legs); },
  });
  const partial = await createSportradarAdapter('msport',
    { transport: mk(legs20.slice(6)) }).create(legs20);
  assert.equal(partial.status, 'partial');
  assert.equal(partial.check.dropped.length, 6);
  assert.equal(partial.check.dropped[0].eventId, 'sr:match:2000');
  assert.equal(partial.requiresConfirmation, true);
  const moved = legs20.map((l, i) => (i === 1 ? { ...l, specifier: 'total=3.5' } : l));
  const failed = await createSportradarAdapter('msport',
    { transport: mk(moved) }).create(legs20);
  assert.equal(failed.status, 'failed');
  assert.equal(failed.code, null);
});

test('Football.com load parses nested outcomes, create is refused', async () => {
  const body = {
    bizCode: 10000,
    data: {
      outcomes: legs20.map((l) => ({
        eventId: l.eventId,
        markets: [{
          id: l.marketId, description: l.market, specifier: l.specifier,
          outcomes: [{ id: l.outcomeId, description: l.outcome }],
        }],
      })),
    },
  };
  assert.deepEqual(parseFootballLoad(body), legs20);
  assert.throws(() => parseFootballLoad({ bizCode: 19000 }), /not a success/);
  const a = createSportradarAdapter('football', {
    transport: { async load() { return body; } },
  });
  assert.equal(a.canCreate, false);
  assert.deepEqual((await a.create(legs20)).flags,
    ['create-not-live-proven', 'live-20-of-20-reload-required']);
  const loaded = await a.load('AbC123xY');
  assert.equal(loaded.legs.length, 20);
});

// Bundle evidence only: these prove the payload and reply shape,
// not a live route. The adapter stays refused until a logged-out
// live create reloads 20 of 20 exact.
test('Football.com payload trims specifier, null for no line, code parser gates on bizCode', async () => {
  assert.deepEqual(footballPayload([legs20[0], legs20[1],
    { ...legs20[2], specifier: '  total=3.5  ' },
    { ...legs20[3], specifier: '   ' }]), {
    selections: [
      { eventId: 'sr:match:2000', marketId: 1, specifier: null, outcomeId: 1 },
      { eventId: 'sr:match:2001', marketId: 18, specifier: 'total=2.5', outcomeId: 12 },
      { eventId: 'sr:match:2002', marketId: 1, specifier: 'total=3.5', outcomeId: 1 },
      { eventId: 'sr:match:2003', marketId: 18, specifier: null, outcomeId: 12 },
    ],
  });
  assert.equal(footballCode({ bizCode: 10000, data: { shareCode: 'AbC123xY' } }), 'AbC123xY');
  assert.equal(footballCode({ bizCode: 19000, data: { shareCode: 'AbC123xY' } }), null);
  assert.equal(footballCode({ bizCode: 10000, data: {} }), null);
  assert.equal(footballCode(null), null);
  let createCalls = 0;
  const a = createSportradarAdapter('football', {
    transport: {
      async create() { createCalls += 1; return { bizCode: 10000, data: { shareCode: 'AbC123xY' } }; },
      async load() { throw new Error('load must not run for a refused create'); },
    },
  });
  const r = await a.create(legs20);
  assert.equal(r.status, 'refused');
  assert.equal(r.code, null);
  assert.equal(createCalls, 0);
});

test('Bangbet payload stakes nothing and load parses items', async () => {
  const payload = bangbetPayload(legs20, { device: 'dev-1' });
  assert.equal(payload.betType, 1);
  assert.equal(payload.device, 'dev-1');
  assert.ok(payload.items.every((i) => i.amount === 0));
  assert.equal(payload.items[1].specifiers, 'total=2.5');
  const body = {
    result: 1,
    data: {
      items: legs20.map((l) => ({
        eventId: l.eventId, marketId: l.marketId, specifiers: l.specifier,
        outcomeId: l.outcomeId, marketName: l.market, outcomeName: l.outcome,
      })),
    },
  };
  assert.deepEqual(parseBangbetLoad(body), legs20);
  const a = createSportradarAdapter('bangbet', {
    transport: {
      async create() { return { result: 1, data: 'Bang1234' }; },
      async load() { return body; },
    },
  });
  const r = await a.create(legs20);
  assert.equal(r.status, 'complete');
  assert.equal(r.check.proven, true);
});

test('credentials, stake, missing ids and unknown books are refused', async () => {
  const transport = {
    async create() { return { data: { shareCode: 'AbC123xY' } }; },
    async load() { return msportBody(legs20); },
  };
  const a = createSportradarAdapter('msport', { transport });
  await assert.rejects(() => a.create([{ ...legs20[0], stake: 100 }]), /credentials or a stake/);
  await assert.rejects(
    () => a.create([{ eventId: 'sr:match:1', market: '1X2', specifier: '', outcome: 'Home' }]),
    /marketId and outcomeId/);
  await assert.rejects(() => a.load('bad code!'), /invalid MSport/);
  assert.throws(() => createSportradarAdapter('bet9ja', { transport }), /capture required/);
  assert.throws(() => createSportradarAdapter('msport', { transport: { password: 'x' } }),
    /credentials or a stake/);
});

import { createFamilyTransport, createBet9jaTransport }
  from '../src/phase1-live-transport.js';
import { parseFootballLoad as parseFb } from '../src/sportradar-family.js';

test('Football desc shape and odds parse, identity excludes odds', () => {
  const legs = parseFb({ bizCode: 10000, data: { outcomes: [{
    eventId: 'sr:match:1',
    markets: [{ id: '1', desc: '1X2', outcomes: [{ id: '1', desc: 'Home', odds: 2 }] }],
  }] } });
  assert.deepEqual(legs, [{ eventId: 'sr:match:1', market: '1X2',
    specifier: '', outcome: 'Home', marketId: '1', outcomeId: '1', odds: 2 }]);
});

test('live transport sends captured headers, form load, stops on block', async () => {
  const seen = [];
  const ok = async (url, init) => { seen.push([url, init]);
    return { ok: true, status: 200, json: async () => ({ result: 1 }) }; };
  const t = createFamilyTransport({ fetchImpl: ok });
  await t.create('msport', '/api/ng/orders/real-sports/order/share', { selections: [] });
  assert.equal(seen[0][1].headers.operId, '2');
  await t.load('bangbet', '/api/bet/bookingV2', 'M4n9f9');
  assert.match(seen[1][1].headers['Content-Type'], /form-urlencoded/);
  assert.equal(String(seen[1][1].body), 'bookingCode=M4n9f9');
  // Transport allows the one bundle-evidence Football.com create
  // path with its captured headers. That proves no live route:
  // the adapter above still refuses create until 20 of 20 reload.
  await t.create('football', '/api/ng/orders/share',
    { selections: [{ eventId: 'sr:match:1', marketId: 1, specifier: null, outcomeId: 1 }] });
  assert.equal(seen[2][0], 'https://www.football.com/api/ng/orders/share');
  assert.equal(seen[2][1].method, 'POST');
  assert.equal(seen[2][1].headers.OperId, '8');
  assert.equal(seen[2][1].headers.Platform, 'wap');
  assert.equal(seen[2][1].headers.ClientId, 'wap');
  assert.equal(seen[2][1].headers['Content-Type'], 'application/json');
  assert.deepEqual(JSON.parse(seen[2][1].body),
    { selections: [{ eventId: 'sr:match:1', marketId: 1, specifier: null, outcomeId: 1 }] });
  await assert.rejects(() => t.create('football', '/x', {}), /no live create/);
  await assert.rejects(() => t.create('football', '/api/ng/orders/share/X', {}),
    /no live create/);
  const blocked = createFamilyTransport({ fetchImpl: async () => ({
    ok: false, status: 403, json: async () => ({}) }) });
  await assert.rejects(() => blocked.load('football', '/api/ng/orders/share/X', 'X'),
    /blocked HTTP 403; stop/);
  assert.throws(() => createBet9jaTransport(), /Akamai/);
});
