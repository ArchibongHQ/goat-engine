// Lane 4848: lane 4839 security blockers. A forged recorded
// link must not hide past a source cap, and boardFromCodes and
// board-feed must forward the slip own recordedLinks instead of
// dropping that evidence beside a canonical loadUrl.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { boardFromCodes, cleanServedRow } from '../board-product/src/index.js';
import { loadBoard } from '../public-app/board-feed.mjs';

const CANON = 'https://www.sportybet.com/ng/?shareCode=STEADY5';
const FORGED = 'javascript:alert(1)';

test('forged recorded link past eight canonical entries names mismatch', () => {
  const row = cleanServedRow(
    { code: 'STEADY5', loadUrl: CANON,
      recordedLinks: [...Array(8).fill(CANON), FORGED] },
    { category: 'steady_5' });
  assert.equal(row.linkStatus, 'rebuilt_mismatch');
  assert.equal(row.loadUrl, CANON);
  assert.ok(!JSON.stringify(row).includes('javascript'));
});

test('beyond-bound recorded sources name mismatch, never canonical', () => {
  const row = cleanServedRow(
    { code: 'STEADY5', loadUrl: CANON,
      recordedLinks: Array(2001).fill(CANON) },
    { category: 'steady_5' });
  assert.equal(row.linkStatus, 'rebuilt_mismatch');
});

test('boardFromCodes forwards slip recordedLinks', () => {
  const board = boardFromCodes({
    date: '2026-12-28',
    codes: { steady_5: 'STEADY5' },
    slips: [{ category: 'steady_5', code: 'STEADY5', loadUrl: CANON,
      recordedLinks: [FORGED], legs: 5 }],
  });
  const row = board.categories.find((c) => c.category === 'steady_5');
  assert.equal(row.linkStatus, 'rebuilt_mismatch');
  assert.equal(row.loadUrl, CANON);
  assert.ok(!JSON.stringify(board).includes('javascript'));
});

test('board-feed forwards slip recordedLinks', () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane4848-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date: '2026-12-28',
    codes: { steady_5: 'STEADY5' },
    slips: [{ category: 'steady_5', code: 'STEADY5', loadUrl: CANON,
      recordedLinks: [FORGED], legs: 5 }],
  }));
  writeFileSync(join(dir, 'verdicts.json'),
    JSON.stringify({ date: '2026-12-28', verdicts: [] }));
  const board = loadBoard({ dir, env: {} });
  const row = board.slips.find((c) => c.category === 'steady_5');
  assert.equal(row.linkStatus, 'rebuilt_mismatch');
  assert.equal(row.loadUrl, CANON);
  assert.ok(!JSON.stringify(board).includes('javascript'));
});
