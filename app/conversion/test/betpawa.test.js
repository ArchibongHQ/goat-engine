// Synthetic transport only. These tests prove the adapter logic, the
// exact create payload, and the reload bar. Live proof (19 Dec 2026,
// logged out): 6H5TFRN loaded exact 2 of 2, manual 153EKJD loaded
// exact 20 of 20, create proven earlier with reload exact 2 of 2.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  createBetPawaAdapter, buildCreatePayload, parseLoadedLegs,
} from '../src/betpawa.js';
import { legIdentity, verifyReload } from '../src/betking-betway.js';

const legs20 = Array.from({ length: 20 }, (_, i) => ({
  fixtureId: String(39624900 + i),
  market: i % 2 ? 'Total Score Over/Under - FT' : 'Double Chance - FT',
  specifier: i % 2 ? '1.5' : '',
  outcome: i % 2 ? 'Over' : '12',
}));
const idOf = new Map(legs20.map((l, i) => [legIdentity(l), 1613756753 + i]));
const legOfId = new Map([...idOf].map(([k, v]) => [
  v, legs20.find((l) => legIdentity(l) === k),
]));
const resolver = async (leg) => idOf.get(legIdentity(leg)) ?? null;

function loadPayload(legs, originalCount = legs.length) {
  return {
    originalCount,
    items: legs.map((l) => ({
      eventInfo: { id: l.fixtureId },
      selections: [{
        market: { name: l.market, ...(l.specifier ? { specifier: { total: l.specifier } } : {}) },
        selectionInfo: { id: String(idOf.get(legIdentity(l)) ?? 1), name: l.outcome, handicap: l.specifier },
      }],
    })),
  };
}

function fakeTransport({ drop = 0, extra = false } = {}) {
  const calls = [];
  let stored = legs20;
  const transport = async (req) => {
    calls.push(req);
    if (req.method === 'POST') {
      stored = req.body.selections.selections.map((g) => legOfId.get(g.selections[0]));
      return { bookingNumber: '6H5TFRN' };
    }
    const legs = stored.slice(drop);
    const out = extra
      ? [...legs, { fixtureId: '1', market: '1X2 - FT', specifier: '', outcome: '2' }]
      : legs;
    return loadPayload(out, stored.length);
  };
  return { transport, calls };
}

test('create posts exact numeric payload, reloads 20 of 20, hands over code', async () => {
  const { transport, calls } = fakeTransport();
  const a = createBetPawaAdapter({ transport, resolveSelectionId: resolver });
  const r = await a.create(legs20);
  assert.equal(r.status, 'complete');
  assert.equal(r.code, '6H5TFRN');
  assert.equal(r.check.exact, 20);
  assert.equal(r.check.proven, true);
  const post = calls.find((c) => c.method === 'POST');
  assert.equal(post.path, '/api/sportsbook/v3/booking-number');
  assert.equal(post.headers['X-Pawa-Brand'], 'betpawa-nigeria');
  assert.deepEqual(post.body, buildCreatePayload(legs20.map((l) => idOf.get(legIdentity(l)))));
  assert.ok(post.body.selections.selections.every(
    (g) => g.type === 'SINGLE' && typeof g.selections[0] === 'number'));
  const get = calls.find((c) => c.method === 'GET');
  assert.equal(get.path, '/api/sportsbook/v3/booking-number/6H5TFRN');
  assert.equal(get.headers['X-Pawa-Brand'], 'betpawa-nigeria');
});

test('load returns exact legs and originalCount, specifier from the line', async () => {
  const { transport } = fakeTransport();
  const a = createBetPawaAdapter({ transport, resolveSelectionId: resolver });
  const r = await a.load('153ekjd');
  assert.equal(r.status, 'complete');
  assert.equal(r.code, '153EKJD');
  assert.equal(r.originalCount, 20);
  assert.equal(verifyReload(legs20, r.legs).proven, true);
  assert.equal(r.legs[1].specifier, '1.5');
});

test('partial reload names dropped legs and asks over 25 percent', async () => {
  const small = await createBetPawaAdapter({
    transport: fakeTransport({ drop: 2 }).transport, resolveSelectionId: resolver,
  }).create(legs20);
  assert.equal(small.status, 'partial');
  assert.equal(small.check.dropped.length, 2);
  assert.equal(small.requiresConfirmation, false);
  const big = await createBetPawaAdapter({
    transport: fakeTransport({ drop: 6 }).transport, resolveSelectionId: resolver,
  }).create(legs20);
  assert.equal(big.requiresConfirmation, true);
  assert.ok(big.flags.includes('confirm-over-25-percent-drop'));
  assert.equal(big.check.proven, false);
});

test('extra reload legs withhold the code', async () => {
  const r = await createBetPawaAdapter({
    transport: fakeTransport({ extra: true }).transport, resolveSelectionId: resolver,
  }).create(legs20);
  assert.equal(r.status, 'failed');
  assert.equal(r.code, null);
  assert.ok(r.flags.includes('code-withheld'));
});

test('1UP and 2UP legs are refused as a mapping decision, no POST', async () => {
  const { transport, calls } = fakeTransport();
  const a = createBetPawaAdapter({ transport, resolveSelectionId: resolver });
  for (const market of ['1X2 - 1UP', '2UP Early Payout']) {
    const r = await a.create([{ fixtureId: '9', market, specifier: '', outcome: '1' }]);
    assert.equal(r.status, 'refused');
    assert.equal(r.code, null);
    assert.ok(r.flags.includes('mapping-decision'));
    assert.ok(r.flags.includes('1up-2up-not-mapped'));
  }
  assert.equal(calls.length, 0);
});

test('unresolved exact leg fails before any POST, never fuzzy-matched', async () => {
  const { transport, calls } = fakeTransport();
  const a = createBetPawaAdapter({ transport, resolveSelectionId: async () => null });
  const r = await a.create(legs20.slice(0, 2));
  assert.equal(r.status, 'failed');
  assert.equal(r.code, null);
  assert.equal(r.unresolved.length, 2);
  assert.equal(calls.length, 0);
});

test('credentials, stake, bad codes and non-numeric ids are refused', async () => {
  const { transport } = fakeTransport();
  const a = createBetPawaAdapter({ transport, resolveSelectionId: resolver });
  await assert.rejects(() => a.create([{ ...legs20[0], stake: 100 }]), /credentials or a stake/);
  await assert.rejects(() => a.load('nope'), /invalid betPawa/);
  assert.throws(() => createBetPawaAdapter({ transport: { password: 'x' }, resolveSelectionId: resolver }),
    /transport function required|credentials/);
  assert.throws(() => createBetPawaAdapter({ transport }), /resolver required/);
  assert.throws(() => buildCreatePayload(['abc']), /positive integer/);
  assert.throws(() => buildCreatePayload([1.5]), /positive integer/);
  assert.deepEqual(buildCreatePayload(['1613756753']),
    { selections: { selections: [{ type: 'SINGLE', selections: [1613756753] }] } });
});

test('load with dropped legs is partial; empty slip fails loud', async () => {
  const partial = createBetPawaAdapter({
    transport: async () => loadPayload(legs20.slice(0, 18), 20),
    resolveSelectionId: resolver,
  });
  const r = await partial.load('153EKJD');
  assert.equal(r.status, 'partial');
  assert.equal(r.legs.length, 18);
  assert.ok(r.flags.includes('legs-dropped'));
  const empty = createBetPawaAdapter({
    transport: async () => ({ items: [], originalCount: 0 }),
    resolveSelectionId: resolver,
  });
  assert.equal((await empty.load('153EKJD')).status, 'failed');
});

test('parseLoadedLegs reads the live 6H5TFRN shape exact', () => {
  const { legs, originalCount } = parseLoadedLegs({
    originalCount: 2,
    items: [
      { eventInfo: { id: '39624900' }, selections: [{ market: { name: 'Double Chance - FT' }, selectionInfo: { id: '1613756753', name: '12', handicap: '' } }] },
      { eventInfo: { id: '39775392' }, selections: [{ market: { name: 'Total Score Over/Under - FT', specifier: { total: '1.5' } }, selectionInfo: { id: '1613918655', name: 'Over', handicap: '1.5' } }] },
    ],
  });
  assert.equal(originalCount, 2);
  assert.deepEqual(legs.map(({ selectionId, ...l }) => l), [
    { fixtureId: '39624900', market: 'Double Chance - FT', specifier: '', outcome: '12' },
    { fixtureId: '39775392', market: 'Total Score Over/Under - FT', specifier: '1.5', outcome: 'Over' },
  ]);
  assert.equal(legs[0].selectionId, '1613756753');
});
