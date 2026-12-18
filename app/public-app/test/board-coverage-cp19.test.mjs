import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { boardCoverage, loadBoard, boardForTier, runFolderUniverse } from '../board-feed.mjs';

const sel = (eventId) => ({ eventId, decision: 'selection', pick: 'Over 1.5 Yes',
  odds: 1.8, confidencePct: 70, lbEv: 0.05, rationale: 'data backed' });
const noBet = (eventId) => ({ eventId, decision: 'no_bet', rationale: 'thin data' });

test('CP-19 complete only when universe matches and every row is whole', () => {
  const r = boardCoverage([sel('sr:match:1'), noBet('sr:match:2')],
    ['sr:match:1', 'sr:match:2']);
  assert.equal(r.status, 'complete');
  assert.equal(r.complete, true);
  assert.deepEqual(r.counts, { expected: 2, accounted: 2, selections: 1, noBets: 1, problems: 0 });
});

test('CP-19 missing, extra and duplicate fixtures are named, never hidden', () => {
  const r = boardCoverage([sel('sr:match:1'), sel('sr:match:1'), noBet('sr:match:9')],
    ['sr:match:1', 'sr:match:2']);
  assert.equal(r.complete, false);
  assert.deepEqual(r.missingEventIds, ['sr:match:2']);
  assert.deepEqual(r.extraEventIds, ['sr:match:9']);
  assert.deepEqual(r.duplicateEventIds, ['sr:match:1']);
});

test('CP-19 hollow picks and reasonless no bets fail the audit', () => {
  const r = boardCoverage([
    { eventId: 'sr:match:1', decision: 'selection', pick: null, odds: 1,
      confidencePct: 140, lbEv: null, rationale: '' },
    { eventId: 'sr:match:2', decision: 'no_bet', rationale: null },
    { decision: 'maybe' },
  ], ['sr:match:1', 'sr:match:2']);
  assert.equal(r.complete, false);
  const issues = r.problems.map((p) => p.issue);
  for (const want of ['selection-missing-pick', 'selection-invalid-odds',
    'selection-invalid-confidence', 'selection-missing-value',
    'selection-missing-story', 'no-bet-missing-reason',
    'missing-event-id', 'unknown-decision']) {
    assert.ok(issues.includes(want), want);
  }
});

test('CP-19 no universe supplied means coverage is not proven', () => {
  const r = boardCoverage([sel('sr:match:1')]);
  assert.equal(r.status, 'universe-not-supplied');
  assert.equal(r.complete, false);
  assert.equal(r.universeSupplied, false);
});

test('CP-19 loadBoard wires coverage from the verdict universe', () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-board-cov-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({ date: '2026-12-18', slips: [], codes: {} }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
    date: '2026-12-18',
    fixture_universe_event_ids: ['sr:match:1', 'sr:match:2', 'sr:match:3'],
    verdicts: [
      { eventId: 'sr:match:1', home: 'A', away: 'B', verdict: 'SELECTION',
        market: 'Over 1.5', outcome: 'Yes', odds: 1.8, c_hat: 70, lb_ev: 0.05,
        rationale: 'data backed' },
      { eventId: 'sr:match:2', home: 'C', away: 'D', verdict: 'NO_BET',
        no_bet_reason: 'thin data' },
    ],
  }));
  const b = loadBoard({ dir });
  assert.equal(b.coverage.complete, false);
  assert.deepEqual(b.coverage.missingEventIds, ['sr:match:3']);
  assert.equal(boardForTier(b, 'free-trial').coverage.counts.expected, 3);
  assert.equal(boardForTier(b, 'jjc').dailyReport.coverage.complete, false);
});

// B30: the live board read universe-not-supplied with 158 accounted
// because verdicts.json had been rewritten without the universe key,
// while the run folder still held the batch assignments. The daily
// run folder must supply the universe to the audit.
function runFolder({ batches = null, early = null } = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'goat-board-b30-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({ date: '2026-12-18', slips: [], codes: {} }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
    date: '2026-12-18',
    verdicts: [
      { eventId: 'sr:match:1', home: 'A', away: 'B', verdict: 'SELECTION',
        market: 'Over 1.5', outcome: 'Yes', odds: 1.8, c_hat: 70, lb_ev: 0.05,
        rationale: 'data backed' },
      { eventId: 'sr:match:2', home: 'C', away: 'D', verdict: 'NO_BET',
        no_bet_reason: 'thin data' },
      { eventId: 'sr:match:3', home: 'E', away: 'F', verdict: 'NO_BET',
        no_bet_reason: 'kicked off' },
    ],
  }));
  if (batches) {
    mkdirSync(join(dir, 'analysis_batches'));
    batches.forEach((ids, i) => writeFileSync(
      join(dir, 'analysis_batches', `batch_${i + 1}.json`),
      JSON.stringify({ batch: i + 1, eventIds: ids })));
  }
  if (early) {
    writeFileSync(join(dir, 'early_verdicts.json'),
      JSON.stringify({ verdicts: early.map((eventId) => ({ eventId })) }));
  }
  return dir;
}

test('B30 run folder assignments supply the universe, complete at the floor', () => {
  const dir = runFolder({
    batches: [['sr:match:1'], ['sr:match:2'], [], [], [], []],
    early: ['sr:match:3'],
  });
  const b = loadBoard({ dir });
  assert.equal(b.coverage.status, 'complete');
  assert.equal(b.coverage.complete, true);
  assert.deepEqual(b.coverage.counts,
    { expected: 3, accounted: 3, selections: 1, noBets: 2, problems: 0 });
});

test('B30 absent assignments stay universe-not-supplied, never complete', () => {
  const b = loadBoard({ dir: runFolder() });
  assert.equal(b.coverage.status, 'universe-not-supplied');
  assert.equal(b.coverage.complete, false);
  assert.equal(b.coverage.counts.accounted, 3);
});

test('B30 partial assignments fail honest, never a partial complete', () => {
  const dir = runFolder({ batches: [['sr:match:1'], ['sr:match:2'], ['sr:match:3']] });
  const b = loadBoard({ dir });
  assert.equal(b.coverage.complete, false);
  assert.equal(b.coverage.status, 'incomplete');
  assert.ok(b.coverage.problems.some((p) => p.issue === 'universe-not-a-list'));
});

test('B30 empty universe never claims complete', () => {
  const r = boardCoverage([], []);
  assert.equal(r.complete, false);
  assert.ok(r.problems.some((p) => p.issue === 'universe-empty'));
  assert.equal(runFolderUniverse(runFolder({
    batches: [[], [], [], [], [], []], early: [],
  })), null);
});
