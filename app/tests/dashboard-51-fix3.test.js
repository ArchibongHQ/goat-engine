// Lane 4824: dashboard 51 fix3, closing lane 4820 review
// round 5 blockers. Obfuscated scheme in labels and identity
// fields, proxy array containers, honest Metadata text.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { sanitizeBoardPayload } from '../board-product/src/index.js';
import { boardForTier } from '../public-app/board-feed.mjs';

test('obfuscated scheme label never echoes', () => {
  const out = sanitizeBoardPayload({ date: '2026-12-28',
    codeLabel: 'java script:alert',
    categories: [{ category: 'steady_5', code: 'STEADY5',
      label: 'java script:alert', shortfall: 'java script:alert' }] });
  assert.equal(JSON.stringify(out).includes('java script:'), false);
});

test('scheme identity fields never echo', () => {
  const out = sanitizeBoardPayload({ date: '2026-12-28',
    selections: [{ fixtureId: 'javascript:alert', pick: 'Over 2.5' }],
    categories: [],
    codes: { date: '2026-12-28', codes: {}, slips: [
      { category: 'steady_5', code: 'STEADY5',
        legs: [{ eventId: 'javascript:alert', market: 'Goals' }] }] } });
  assert.equal(JSON.stringify(out).includes('javascript:'), false);
  const feed = boardForTier({ date: '2026-12-28', categories: [],
    fixtures: [{ eventId: 'javascript:alert', home: 'A', away: 'B' }] }, 'jjc');
  assert.equal(JSON.stringify(feed).includes('javascript:'), false);
});

test('proxy array containers sanitize without throwing', () => {
  const hostileIter = new Proxy([{ category: 'steady_5' }], {
    get(t, p, r) {
      if (p === Symbol.iterator) throw new Error('iter trap');
      return Reflect.get(t, p, r);
    } });
  const hostileSlice = new Proxy([{ fixtureId: 'ev1', pick: 'Over' }], {
    get(t, p, r) {
      if (p === 'slice') throw new Error('slice trap');
      return Reflect.get(t, p, r);
    } });
  const out = sanitizeBoardPayload({ date: '2026-12-28',
    categories: hostileIter, selections: hostileSlice });
  assert.ok(Array.isArray(out.categories));
  assert.ok(Array.isArray(out.selections));
});

test('honest Metadata rationale kept, scheme still refused', () => {
  const out = sanitizeBoardPayload({ date: '2026-12-28', categories: [],
    selections: [
      { fixtureId: 'ev1', pick: 'Over', rationale: 'Metadata: strong form.' },
      { fixtureId: 'ev2', pick: 'Over', rationale: 'java script:alert' }] });
  assert.equal(out.selections[0].rationale, 'Metadata: strong form.');
  assert.equal(JSON.stringify(out).includes('java script:'), false);
});
