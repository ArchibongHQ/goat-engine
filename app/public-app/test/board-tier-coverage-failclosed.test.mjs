import { test } from 'node:test';
import assert from 'node:assert/strict';
import { boardCoverage, boardForTier } from '../board-feed.mjs';

const board = () => ({
  status: 'published', date: '2026-12-18', run: '2026-12-18',
  generatedAt: null, note: 'test board',
  slips: [{ category: 'steady_2', name: 'Steady 2', code: 'TEST40',
    legs: 2, combinedOdds: 2.1, status: 'booked' }],
  earlyOvernight: { category: 'overnight', name: 'Overnight', code: 'TEST40',
    legs: 2, combinedOdds: 2.1, status: 'booked' },
  fixtures: [{ eventId: 'sr:match:1', decision: 'selection', pick: 'Over 1.5 Yes',
    odds: 1.8, confidencePct: 70, lbEv: 0.05, rationale: 'data backed' }],
  counts: { fixtures: 1, selections: 1, noBets: 0, bookedSlips: 1 },
});

test('board tier: unknown tier never gets the full board or codes', () => {
  for (const tier of ['admin', 'ODOGWU', 'odogwu ', '', null, 42, {}]) {
    const b = boardForTier(board(), tier);
    assert.equal(b.access, 'summary', String(tier));
    assert.equal(b.tier, 'free-trial', String(tier));
    assert.deepEqual(b.slips, [], String(tier));
    assert.deepEqual(b.fixtures, [], String(tier));
    assert.equal(b.earlyOvernight, null, String(tier));
    assert.ok(!JSON.stringify(b.dailyReport).includes('TEST40'), String(tier));
  }
});

test('board tier: known paid tiers still get their board', () => {
  assert.equal(boardForTier(board(), 'jjc').access, 'full');
  assert.equal(boardForTier(board(), 'jjc').earlyOvernight, null);
  const top = boardForTier(board(), 'odogwu');
  assert.equal(top.access, 'full');
  assert.ok(top.slips.some((s) => s.category === 'overnight'));
});

test('board tier: malformed board fails closed, never throws open', () => {
  for (const bad of [null, undefined, 'published', 42]) {
    const b = boardForTier(bad, 'jjc');
    assert.equal(b.access, 'none', String(bad));
    assert.deepEqual(b.slips, [], String(bad));
    assert.deepEqual(b.fixtures, [], String(bad));
  }
  const hollow = boardForTier({ status: 'published' }, 'jjc');
  assert.deepEqual(hollow.slips, []);
  assert.deepEqual(hollow.fixtures, []);
  assert.equal(hollow.counts.fixtures, 0);
});

const sel = (eventId, extra = {}) => ({ eventId, decision: 'selection',
  pick: 'Over 1.5 Yes', odds: 1.8, confidencePct: 70, lbEv: 0.05,
  rationale: 'data backed', ...extra });

test('CP-19 coverage: bad container shapes cannot claim complete', () => {
  for (const [fixtures, universe] of [
    ['not-a-list', []], [null, []], [{}, []],
    [[sel('sr:match:1')], 'sr:match:1'],
    [[sel('sr:match:1')], { id: 'sr:match:1' }],
  ]) {
    const r = boardCoverage(fixtures, universe);
    assert.equal(r.complete, false, JSON.stringify(universe));
    assert.ok(r.counts.problems > 0, JSON.stringify(universe));
  }
});

test('CP-19 coverage: invalid universe ids are named, not filtered away', () => {
  const r = boardCoverage([sel('sr:match:1')],
    ['sr:match:1', '', '  ', 42, null, ' sr:match:2 ']);
  assert.equal(r.complete, false);
  assert.ok(r.problems.some((p) => p.issue === 'invalid-universe-id'));
});

test('CP-19 coverage: hollow text and infinite odds fail the audit', () => {
  const r = boardCoverage([
    sel('sr:match:1', { pick: '   ', rationale: '  ' }),
    sel('sr:match:2', { odds: Infinity }),
    { eventId: 'sr:match:3', decision: 'no_bet', rationale: ' ' },
  ], ['sr:match:1', 'sr:match:2', 'sr:match:3']);
  assert.equal(r.complete, false);
  const issues = r.problems.map((p) => p.issue);
  for (const want of ['selection-missing-pick', 'selection-missing-story',
    'selection-invalid-odds', 'no-bet-missing-reason']) {
    assert.ok(issues.includes(want), want);
  }
});

test('CP-19 coverage: long ids are not truncated into a false match', () => {
  const prefix = 'sr:match:'.padEnd(64, 'x');
  const a = `${prefix}a`;
  const b = `${prefix}b`;
  const r = boardCoverage([sel(a), sel(b)], [a, b]);
  assert.equal(r.complete, false);
  assert.deepEqual(r.duplicateEventIds, []);
  assert.deepEqual(r.missingEventIds, []);
  assert.ok(r.problems.some((p) => p.issue === 'event-id-too-long'));
});
