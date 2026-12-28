// Lane 4859: dashboard 51 security fix, closing lane 4852
// blockers. Hostile legs, codes, and date shapes on served
// paths must fail closed with bounded counts, never throw
// an unnamed trap error, and never serve an unbounded count.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { boardFromCodes, boundLegs, cleanServedRow,
  dashboard51Surface } from '../board-product/src/index.js';
import { boardForTier } from '../public-app/board-feed.mjs';

const lenThrow = () => new Proxy([1, 2, 3], {
  get(t, p, r) {
    if (p === 'length') throw new Error('length trap');
    return Reflect.get(t, p, r);
  } });

test('boundLegs length trap fails closed and count is capped', () => {
  assert.equal(boundLegs(lenThrow()), 0);
  assert.equal(boundLegs(new Array(1000000)), 2000);
  assert.equal(boundLegs(1e15), 2000);
  assert.equal(boundLegs([1, 2, 3]), 3);
  assert.equal(boundLegs(40), 40);
});

test('surface and clean row legs length trap serve booked row', () => {
  const rows = dashboard51Surface({ categories: [
    { category: 'steady_5', code: 'ABC123', legs: lenThrow() }] },
  { tier: 'jjc' });
  const steady = rows.find((r) => r.category === 'steady_5');
  assert.equal(rows.length, 51);
  assert.equal(steady.code, 'ABC123');
  assert.equal(steady.legs, 0);
  assert.equal(cleanServedRow(
    { category: 'steady_5', code: 'ABC123', legs: lenThrow() }).legs, 0);
});

test('boardForTier counts length trap reads zero', () => {
  const view = boardForTier({ status: 'published',
    date: '2026-12-28', slips: [], fixtures: [],
    counts: { fixtures: lenThrow() } }, 'jjc');
  assert.equal(view.counts.fixtures, 0);
});

test('boardFromCodes codes ownKeys trap fails closed', () => {
  const codes = new Proxy({ steady_5: 'ABC123' },
    { ownKeys() { throw new Error('ownKeys'); } });
  const board = boardFromCodes(
    { date: '2026-12-28', codes, slips: [] });
  assert.equal(Array.isArray(board.categories), true);
  assert.equal(board.date, '2026-12-28');
});

test('boardFromCodes date getter gives the named refusal', () => {
  const input = { codes: {} };
  Object.defineProperty(input, 'date',
    { get() { throw new Error('date trap'); } });
  assert.throws(() => boardFromCodes(input),
    /codesJson with date and codes required/);
});

test('boardFromCodes honest codes still book with link', () => {
  const board = boardFromCodes({ date: '2026-12-28',
    codes: { steady_5: 'ABC123' }, slips: [] });
  const steady = board.categories
    .find((r) => r.category === 'steady_5');
  assert.equal(steady.code, 'ABC123');
  assert.match(steady.loadUrl, /shareCode=ABC123/);
});
