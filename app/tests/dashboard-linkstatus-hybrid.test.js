// Lane 4801: linkStatus hybrid extraction from DeepSeek PR 1151.
// The recorded link is compared against the rebuilt canonical
// SportyBet link and the outcome named, never echoed or trusted.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  cleanFeelingLucky, cleanServedRow, dashboard51Surface,
  sanitizeBoardPayload, tierReadModel,
} from '../board-product/src/index.js';
import { boardForTier, loadBoard } from '../public-app/board-feed.mjs';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const CANON = 'https://www.sportybet.com/ng/?shareCode=TEST14';

test('booked row with canonical recorded link reads canonical', () => {
  const row = cleanServedRow(
    { category: 'steady_5', code: 'TEST14', loadUrl: CANON },
    { category: 'steady_5', name: 'Steady 5' });
  assert.equal(row.loadUrl, CANON);
  assert.equal(row.linkStatus, 'canonical');
  const bare = cleanServedRow(
    { category: 'steady_5', code: 'TEST14' },
    { category: 'steady_5', name: 'Steady 5' });
  assert.equal(bare.linkStatus, 'canonical');
});

test('forged, off domain, script, extra query and different code links read rebuilt_mismatch, value absent', () => {
  for (const forged of [
    'javascript:alert(1)',
    'https://evil.example/ng/?shareCode=TEST14',
    `${CANON}&extra=1`,
    'https://www.sportybet.com/ng/?shareCode=TEST11',
  ]) {
    const row = cleanServedRow(
      { category: 'steady_5', code: 'TEST14', load_url: forged },
      { category: 'steady_5', name: 'Steady 5' });
    assert.equal(row.loadUrl, CANON);
    assert.equal(row.linkStatus, 'rebuilt_mismatch', forged);
    assert.equal(JSON.stringify(row).includes(forged), false, forged);
  }
});

test('codeless reads no_code, invalid code reads code_refused', () => {
  const empty = cleanServedRow(
    { category: 'steady_5', code: null, loadUrl: CANON },
    { category: 'steady_5', name: 'Steady 5' });
  assert.equal(empty.code, null);
  assert.equal(empty.loadUrl, null);
  assert.equal(empty.linkStatus, 'no_code');
  const bad = cleanServedRow(
    { category: 'steady_5', code: '<b>bad</b>', loadUrl: CANON },
    { category: 'steady_5', name: 'Steady 5' });
  assert.equal(bad.code, null);
  assert.equal(bad.loadUrl, null);
  assert.equal(bad.linkStatus, 'code_refused');
});

test('re-fencing keeps rebuilt_mismatch, forged canonical claim cannot hide it', () => {
  const once = cleanServedRow(
    { category: 'steady_5', code: 'TEST14', loadUrl: 'javascript:alert(1)' },
    { category: 'steady_5', name: 'Steady 5' });
  const twice = cleanServedRow(once,
    { category: 'steady_5', name: 'Steady 5' });
  assert.equal(twice.linkStatus, 'rebuilt_mismatch');
  const claimed = cleanServedRow(
    { category: 'steady_5', code: 'TEST14', linkStatus: 'canonical',
      loadUrl: 'https://evil.example/x' },
    { category: 'steady_5', name: 'Steady 5' });
  assert.equal(claimed.linkStatus, 'rebuilt_mismatch');
});

test('hostile recorded link getter fails closed, never throws', () => {
  const hostile = { category: 'steady_5', code: 'TEST14' };
  Object.defineProperty(hostile, 'loadUrl', {
    get() { throw new Error('boom'); },
  });
  const row = cleanServedRow(hostile,
    { category: 'steady_5', name: 'Steady 5' });
  assert.equal(row.loadUrl, CANON);
  assert.equal(row.linkStatus, 'canonical');
});

test('51 surface names linkStatus on booked, empty, locked and benchmark rows', () => {
  const board = { categories: [
    { category: 'steady_5', code: 'TEST14', loadUrl: 'javascript:alert(1)', legs: 5 },
    { category: 'bold_10', code: null, legs: 0 },
    { category: 'long_50', code: 'bad code!', legs: 9 },
  ] };
  const rows = dashboard51Surface(board, { tier: 'jjc' });
  assert.equal(rows.length, 51);
  for (const row of rows) {
    assert.ok(['canonical', 'rebuilt_mismatch', 'no_code', 'code_refused']
      .includes(row.linkStatus), row.category);
  }
  const steady = rows.find((r) => r.category === 'steady_5');
  assert.equal(steady.linkStatus, 'rebuilt_mismatch');
  assert.equal(steady.loadUrl, CANON);
  assert.equal(rows.find((r) => r.category === 'bold_10').linkStatus, 'no_code');
  assert.equal(rows.find((r) => r.category === 'long_50').linkStatus, 'code_refused');
  assert.equal(rows.find((r) => r.category === 'TOP39_PRICE_ONLY').linkStatus, 'no_code');
  const trial = dashboard51Surface(board, { tier: 'free-trial' });
  assert.equal(trial.find((r) => r.category === 'steady_5').linkStatus, 'no_code');
});

test('sanitize, tier slips, trial reveal and Feeling Lucky carry linkStatus', () => {
  const clean = sanitizeBoardPayload({
    date: '2026-12-28',
    categories: [{ category: 'steady_5', code: 'TEST14',
      loadUrl: 'https://evil.example/x', legs: 5 }],
    feelingLucky: { code: 'TEST08', loadUrl: 'javascript:alert(1)' },
  });
  assert.equal(clean.categories[0].linkStatus, 'rebuilt_mismatch');
  // Feeling Lucky is WhatsApp only: code, link and legs strip, so
  // linkStatus reads no_code and the forged link never echoes.
  assert.equal(clean.feelingLucky.code, null);
  assert.equal(clean.feelingLucky.loadUrl, null);
  assert.equal(clean.feelingLucky.legs, 0);
  assert.equal(clean.feelingLucky.status, 'whatsapp_only');
  assert.equal(clean.feelingLucky.linkStatus, 'no_code');
  assert.ok(!JSON.stringify(clean.feelingLucky).includes('TEST08'));
  assert.ok(!JSON.stringify(clean.feelingLucky).includes('javascript:'));
  assert.equal(cleanFeelingLucky({ code: null }).linkStatus, 'no_code');
  assert.equal(cleanFeelingLucky({ code: 'TEST08',
    loadUrl: 'javascript:alert(1)', legs: 3 }).code, null);
  const rm = tierReadModel(clean, 'jjc', { now: '2026-12-28T08:00:00Z' });
  assert.equal(rm.slips[0].linkStatus, 'rebuilt_mismatch');
  assert.equal(rm.board51.find((r) => r.category === 'steady_5').linkStatus,
    'rebuilt_mismatch');
  const trialRm = tierReadModel(clean, 'free-trial', {
    now: '2026-12-28T08:00:00Z',
    freeTrialSlip: { category: 'three_odds', code: 'TEST15',
      loadUrl: 'javascript:alert(1)', legs: 3 },
  });
  assert.equal(trialRm.slips[0].linkStatus, 'rebuilt_mismatch');
  assert.equal(trialRm.slips[0].loadUrl,
    'https://www.sportybet.com/ng/?shareCode=TEST15');
});

test('feed loadBoard reads slip and codes map recorded links, daily report names status', () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane4801-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date: '2026-12-28',
    codes: { steady_5: 'TEST14', bold_10: 'TEST05' },
    loadUrls: { bold_10: 'https://evil.example/x' },
    slips: [
      { category: 'steady_5', code: 'TEST14', legs: 5,
        loadUrl: 'https://www.sportybet.com/ng/?shareCode=TEST14' },
      { category: 'bold_10', code: 'TEST05', legs: 10 },
    ],
  }));
  writeFileSync(join(dir, 'verdicts.json'),
    JSON.stringify({ date: '2026-12-28', verdicts: [] }));
  const board = loadBoard({ dir, env: {} });
  assert.equal(board.slips.find((s) => s.category === 'steady_5').linkStatus,
    'canonical');
  assert.equal(board.slips.find((s) => s.category === 'bold_10').linkStatus,
    'rebuilt_mismatch');
  const view = boardForTier(board, 'jjc');
  const report = view.dailyReport.categories;
  assert.equal(report.find((c) => c.category === 'steady_5').linkStatus,
    'canonical');
  assert.equal(report.find((c) => c.category === 'bold_10').linkStatus,
    'rebuilt_mismatch');
  assert.equal(view.feelingLucky.linkStatus, 'no_code');
  assert.equal(view.feelingLucky.code, null);
  assert.equal(view.feelingLucky.loadUrl, null);
});
