// Lane 4826: lane 4818 security blockers. Dual recorded link
// sources must not mask each other, a present non-string
// recorded link names rebuilt_mismatch, and the user dashboard
// fallback must check the link it serves instead of labelling
// every coded row canonical.
import test from 'node:test';
import assert from 'node:assert/strict';
import { boardFromCodes, cleanServedRow, linkStatusFor } from '../board-product/src/index.js';

const CANON = 'https://www.sportybet.com/ng/?shareCode=STEADY5';
const FORGED = 'javascript:alert(1)';

test('dual loadUrl and load_url sources both checked', () => {
  assert.equal(cleanServedRow(
    { code: 'STEADY5', loadUrl: CANON, load_url: FORGED },
    { category: 'steady_5' }).linkStatus, 'rebuilt_mismatch');
  assert.equal(cleanServedRow(
    { code: 'STEADY5', loadUrl: FORGED, load_url: CANON },
    { category: 'steady_5' }).linkStatus, 'rebuilt_mismatch');
  assert.equal(cleanServedRow(
    { code: 'STEADY5', loadUrl: CANON, load_url: CANON },
    { category: 'steady_5' }).linkStatus, 'canonical');
});

test('non-string recorded link names rebuilt_mismatch, never echoed', () => {
  for (const v of [123, true, {}, ['javascript:x']]) {
    const r = cleanServedRow({ code: 'STEADY5', loadUrl: v },
      { category: 'steady_5' });
    assert.equal(r.linkStatus, 'rebuilt_mismatch');
    assert.equal(r.loadUrl, CANON);
  }
  assert.equal(linkStatusFor('STEADY5', 123), 'rebuilt_mismatch');
  assert.equal(linkStatusFor('STEADY5', [CANON, FORGED]), 'rebuilt_mismatch');
  assert.equal(linkStatusFor('STEADY5', [CANON, CANON]), 'canonical');
  assert.equal(linkStatusFor('STEADY5', null), 'canonical');
  assert.equal(linkStatusFor('STEADY5', ''), 'canonical');
});

test('boardFromCodes slip and codes map sources both checked', () => {
  const board = boardFromCodes({
    date: '2026-12-28',
    codes: { steady_5: 'STEADY5' },
    loadUrls: { steady_5: FORGED },
    slips: [{ category: 'steady_5', code: 'STEADY5', loadUrl: CANON, legs: 5 }],
  });
  const row = board.categories.find((c) => c.category === 'steady_5');
  assert.equal(row.linkStatus, 'rebuilt_mismatch');
  assert.equal(row.loadUrl, CANON);
  assert.ok(!JSON.stringify(board).includes('javascript'));
});
