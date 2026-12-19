// Synthetic transport only. These tests prove the adapter logic and
// the 20 of 20 exact reload bar. They prove no live route: a route
// counts as proven only after the same check passes logged out on
// the real bookmaker, in each direction the route allows.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  createBetKingAdapter, createBetwayRoute, verifyReload,
} from '../src/betking-betway.js';

const legs20 = Array.from({ length: 20 }, (_, i) => ({
  fixtureId: `sr:match:${1000 + i}`,
  market: i % 2 ? 'Total Goals' : '1X2',
  specifier: i % 2 ? '2.5' : '',
  outcome: i % 2 ? 'Over' : 'Home',
}));

function fakeBetKing({ drop = 0, extra = false } = {}) {
  const store = new Map();
  return {
    async createCode(legs) { store.set('ABC123', legs); return 'abc123'; },
    async loadCode(code) {
      const legs = store.get(code) ?? legs20;
      const out = legs.slice(drop);
      return extra ? [...out, { fixtureId: 'sr:match:9', market: '1X2', specifier: '', outcome: 'Away' }] : out;
    },
  };
}

test('BetKing create reloads 20 of 20 exact and hands over the code', async () => {
  const a = createBetKingAdapter({ transport: fakeBetKing() });
  const r = await a.create(legs20);
  assert.equal(r.status, 'complete');
  assert.equal(r.code, 'ABC123');
  assert.equal(r.check.exact, 20);
  assert.equal(r.check.proven, true);
});

test('BetKing load direction returns exact legs', async () => {
  const a = createBetKingAdapter({ transport: fakeBetKing() });
  const r = await a.load('abc123');
  assert.equal(verifyReload(legs20, r.legs).proven, true);
});

test('dropped legs are named, partial, and ask over 25 percent', async () => {
  const small = await createBetKingAdapter({ transport: fakeBetKing({ drop: 2 }) }).create(legs20);
  assert.equal(small.status, 'partial');
  assert.equal(small.check.dropped.length, 2);
  assert.equal(small.requiresConfirmation, false);
  const big = await createBetKingAdapter({ transport: fakeBetKing({ drop: 6 }) }).create(legs20);
  assert.equal(big.requiresConfirmation, true);
  assert.equal(big.check.proven, false);
});

test('extra or specifier-moved legs withhold the code', async () => {
  const r = await createBetKingAdapter({ transport: fakeBetKing({ extra: true }) }).create(legs20);
  assert.equal(r.status, 'failed');
  assert.equal(r.code, null);
  const moved = legs20.map((l, i) => (i === 1 ? { ...l, specifier: '3.5' } : l));
  const check = verifyReload(legs20, moved);
  assert.equal(check.complete, false);
  assert.equal(check.dropped.length, 1);
  assert.equal(check.extra.length, 1);
});

test('credentials, stake, duplicates and bad codes are refused', async () => {
  const a = createBetKingAdapter({ transport: fakeBetKing() });
  await assert.rejects(() => a.create([{ ...legs20[0], stake: 100 }]), /credentials or a stake/);
  await assert.rejects(() => a.create([legs20[0], legs20[0]]), /duplicate/);
  await assert.rejects(() => a.load('nope'), /invalid BetKing/);
  assert.throws(() => createBetKingAdapter({ transport: { password: 'x' } }),
    /credentials or a stake/);
});

test('Betway create is refused, load works, link is honest', async () => {
  const transport = { async loadCode() { return legs20; } };
  const noTemplate = createBetwayRoute({ transport });
  assert.deepEqual((await noTemplate.create(legs20)).flags,
    ['create-requires-login', 'link-route-only']);
  assert.equal(noTemplate.linkFor({ code: 'BW79C06E6F' }).status, 'unavailable');
  const loaded = await noTemplate.load('bw79c06e6f');
  assert.equal(verifyReload(legs20, loaded.legs).proven, true);

  const route = createBetwayRoute({ transport,
    slipLinkTemplate: 'https://www.betway.com.ng/sport?selections={selections}' });
  const r = route.linkFor({ selectionIds: ['a1', 'b-2'] });
  assert.equal(r.status, 'link');
  assert.equal(r.code, null);
  assert.match(r.link, /selections=a1,b-2$/);
  assert.throws(() => createBetwayRoute({ transport,
    slipLinkTemplate: 'https://evil.example/?selections={selections}' }), /betway\.com\.ng/);
  await assert.rejects(() => route.load('ABC123'), /invalid Betway/);
});
