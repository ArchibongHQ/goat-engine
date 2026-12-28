// Lane 4806: dashboard 51 fix2, closing lane 4800 review
// round 4 blockers. A proxy has trap must not throw through
// the fence, and script scheme text must not echo verbatim
// in retained text fields.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  cleanSelection, dashboard51Surface, sanitizeBoardPayload,
} from '../board-product/src/index.js';
import { boardForTier } from '../public-app/board-feed.mjs';

const hostileHas = (target) => new Proxy(target, {
  has() { throw new Error('has trap'); },
});
const SCHEME = 'javascript:alert(1)';

test('proxy has trap on payload sanitizes without throwing', () => {
  const out = sanitizeBoardPayload(hostileHas({
    date: '2026-12-28',
    categories: [{ category: 'steady_5', code: 'STEADY5' }],
  }));
  assert.equal(JSON.stringify(out).includes('has trap'), false);
  assert.ok(Array.isArray(out.categories));
});

test('proxy has trap on selection cleans without throwing', () => {
  const out = cleanSelection(hostileHas({
    fixtureId: 'ev1', pick: 'Over 2.5', rationale: 'Strong home form.',
  }));
  assert.equal(JSON.stringify(out).includes('has trap'), false);
});

test('script scheme in selection pick and rationale never echoes', () => {
  const out = sanitizeBoardPayload({
    date: '2026-12-28',
    selections: [{ fixtureId: 'ev1', pick: SCHEME, rationale: SCHEME }],
    categories: [],
  });
  assert.equal(JSON.stringify(out).includes('javascript:'), false);
});

test('script scheme in verdict rationale and leg fields never echoes', () => {
  const out = sanitizeBoardPayload({
    date: '2026-12-28',
    verdicts: { date: '2026-12-28', verdicts: [{
      eventId: 'ev1', rationale: SCHEME, no_bet_reason: 'data:text/html,x',
    }] },
    codes: { date: '2026-12-28', codes: {}, slips: [{
      category: 'steady_5', code: 'STEADY5',
      legs: [{ eventId: 'ev1', market: SCHEME, specifier: SCHEME,
        outcome: 'vbscript:msgbox' }],
    }] },
    categories: [],
  });
  const text = JSON.stringify(out);
  assert.equal(text.includes('javascript:'), false);
  assert.equal(text.includes('data:text'), false);
  assert.equal(text.includes('vbscript:'), false);
});

test('obfuscated scheme spelling never echoes, honest text kept', () => {
  const out = cleanSelection({
    fixtureId: 'ev1', pick: 'java\tscript :alert(1)',
    rationale: 'Home side scored in nine straight matches.',
  });
  assert.equal(JSON.stringify(out).includes('script'), false);
  assert.equal(out.rationale, 'Home side scored in nine straight matches.');
});

test('script scheme in feed fixture rationale and coverage issue never echoes', () => {
  const view = boardForTier({
    date: '2026-12-28', status: 'published', slips: [],
    fixtures: [{ id: 'ev1', home: 'A', away: 'B', rationale: SCHEME }],
    coverage: { status: 'complete', counts: {},
      problems: [{ id: 'ev1', issue: SCHEME }] },
  }, 'jjc');
  assert.equal(JSON.stringify(view).includes('javascript:'), false);
});

test('valid code exact link and 51 rows hold after the fence', () => {
  const board = sanitizeBoardPayload({
    date: '2026-12-28',
    categories: [{ category: 'steady_5', code: 'STEADY5' }],
  });
  const surface = dashboard51Surface(board, 'jjc');
  assert.equal(surface.length, 51);
  const row = surface.find((r) => r.category === 'steady_5');
  assert.equal(row.loadUrl,
    'https://www.sportybet.com/ng/?shareCode=STEADY5');
});
