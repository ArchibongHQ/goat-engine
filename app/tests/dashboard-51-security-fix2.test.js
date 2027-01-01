// Lane 4877: lane 4872 security blockers. Date and generated
// time bounded in boardFromCodes, array and excess codes
// refused by name, odds capped on every served path.
import test from 'node:test';
import assert from 'node:assert/strict';
import { boardFromCodes, boundOdds, cleanServedRow,
  dashboard51Surface, tierReadModel } from '../board-product/src/index.js';

const board = (over = {}) => boardFromCodes(
  { date: '2026-12-28', codes: { steady_5: 'ABC123' }, slips: [], ...over });

test('markup, huge, and object dates refuse by name, never echo', () => {
  for (const date of ['<script>alert(1)</script>', 'x'.repeat(100000),
    { evil: 'ABC123' }, '28-12-2026', 20261228]) {
    assert.throws(() => board({ date }), /required/);
  }
});

test('generated time bounded, markup and object read null', () => {
  for (const generated_at_utc of ['<script>alert(1)</script>',
    'y'.repeat(100000), { evil: 1 }]) {
    const b = board({ generated_at_utc });
    assert.equal(b.generatedAt, null);
    assert.ok(!JSON.stringify(b).includes('<script>'));
  }
  assert.equal(board({ generated_at_utc: '2026-12-28T06:00:00Z' })
    .generatedAt, '2026-12-28T06:00:00Z');
});

test('tier freshness label never carries markup date', () => {
  assert.throws(() => board({ date: '<script>alert(1)</script>' }),
    /required/);
  const rm = tierReadModel(board(), 'jjc',
    { now: '2026-12-28T08:00:00Z' });
  assert.ok(!JSON.stringify(rm).includes('<script>'));
});

test('array codes wrong length refused naming 63, shape alone accepted', () => {
  assert.throws(() => board({ codes: ['ABC123'] }),
    /codes list must carry exactly 63 entries, got 1/);
});

test('excess codes keys refuse by name, never silently shrink', () => {
  const codes = {};
  for (let i = 0; i < 512; i++) codes['junk_' + i] = 'TEST18';
  codes.steady_5 = 'ABC123';
  assert.throws(() => board({ codes }), /too many codes/);
});

test('codes enumeration stops at the bound', () => {
  let enumerated = 0;
  const codes = new Proxy({}, {
    ownKeys() {
      enumerated += 1;
      return Array.from({ length: 100000 }, (_, i) => 'k' + i);
    },
    getOwnPropertyDescriptor: () => ({ enumerable: true,
      configurable: true }),
    get: () => 'ABC123',
  });
  assert.throws(() => board({ codes }), /too many codes/);
  assert.equal(enumerated, 1);
});

test('ownKeys trap still fails closed, slips serve', () => {
  const codes = new Proxy({ steady_5: 'ABC123' },
    { ownKeys() { throw new Error('ownKeys'); } });
  const b = board({ codes });
  assert.equal(b.date, '2026-12-28');
  assert.ok(Array.isArray(b.categories));
});

test('odds capped at the named bound on every path', () => {
  assert.equal(boundOdds(1e308), null);
  assert.equal(boundOdds(-5), null);
  assert.equal(boundOdds(0), null);
  assert.equal(boundOdds(4.2), 4.2);
  const row = cleanServedRow({ category: 'steady_5', code: 'ABC123',
    combinedOdds: 1e308 });
  assert.equal(row.combinedOdds, null);
  for (const combinedOdds of [1e308, -5, 0]) {
    const r = dashboard51Surface({ categories: [
      { category: 'steady_5', code: 'ABC123', combinedOdds }] },
      { tier: 'jjc' }).find((x) => x.category === 'steady_5');
    assert.equal(r.combinedOdds, null);
    assert.equal(r.code, 'ABC123');
  }
  const honest = dashboard51Surface({ categories: [
    { category: 'steady_5', code: 'ABC123', combinedOdds: 4.2 }] },
    { tier: 'jjc' }).find((x) => x.category === 'steady_5');
  assert.equal(honest.combinedOdds, 4.2);
});

test('honest board still books with rebuilt link', () => {
  const r = board().categories.find((x) => x.category === 'steady_5');
  assert.equal(r.code, 'ABC123');
  assert.match(r.loadUrl, /shareCode=ABC123/);
});
