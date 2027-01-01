// Lane 4835: dashboard 51 fix4, closing lane 4833 review
// round 6 blocker. Proxy array traps on served paths outside
// sanitize must fail closed, never throw.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { boardFromCodes, dashboard51Surface } from '../board-product/src/index.js';
import { boardForTier } from '../public-app/board-feed.mjs';

const hostile = (arr, trap) => new Proxy(arr, {
  get(t, p, r) {
    if (p === trap) throw new Error(String(trap));
    return Reflect.get(t, p, r);
  } });

test('boardFromCodes proxy slips and selections fail closed', () => {
  const out = boardFromCodes(
    { date: '2026-12-28', codes: {},
      slips: hostile([{ category: 'steady_5', code: 'TEST14' }], Symbol.iterator) },
    { selections: hostile([{ fixtureId: 'ev1', pick: 'Over' }], 'slice') });
  assert.equal(out.categories.length, 51);
  assert.equal(out.slips.length, 51);
  assert.equal(out.selections.length, 1);
});

test('dashboard51Surface proxy categories fail closed', () => {
  const rows = dashboard51Surface({
    categories: hostile([{ category: 'steady_5', code: 'TEST14' }], Symbol.iterator),
    slips: hostile([], 'map'),
    unknownRows: hostile([{ category: 'x' }], Symbol.iterator) });
  assert.equal(rows.length, 51);
  const steady = rows.find((r) => r.category === 'steady_5');
  assert.equal(steady.code, 'TEST14');
  assert.match(steady.loadUrl, /shareCode=TEST14/);
});

test('published boardForTier proxy arrays fail closed', () => {
  const view = boardForTier({
    status: 'published', date: '2026-12-28',
    slips: hostile([{ category: 'steady_5', code: 'TEST14' }], 'map'),
    fixtures: hostile([{ eventId: 'ev1', home: 'A', away: 'B',
      labels: hostile(['form'], 'slice'),
      explanation: { missing: hostile(['xg'], 'slice') } }], 'slice'),
    coverage: { status: 'incomplete',
      missingEventIds: hostile(['ev2'], 'slice'),
      problems: hostile([{ eventId: 'ev1', issue: 'thin' }], 'slice') },
  }, 'jjc');
  assert.equal(view.status, 'published');
  assert.equal(view.fixtures.length, 1);
  assert.equal(view.coverage.problems.length, 1);
  assert.equal(view.board51.length, 51);
});
