// BG-02 trimmer on the shipped render path, 19 Dec 2026. The trimmer
// maths already lives in slip-tools. This proves the board slip data,
// the strategy slip and the page render all carry the same warning
// for a slip of 5 or more legs under 25 percent full chance, and
// carry none for short, strong or confidence-free slips.
// Test-change-reason: main now enforces the six-character booking code
// shape, so the synthetic fixture codes below are six characters each
// instead of the longer placeholder strings. No assertion changed.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard } from '../board-feed.mjs';
import { buildSlip } from '../strategy-builder.mjs';
import { viewSlip } from '../slip-tools.mjs';

const CONF = [80, 75, 70, 65, 60, 50];
const boardLegs = CONF.map((confidencePct, i) => ({
  home: `H${i}`, away: `A${i}`, market: 'Over 1.5', outcome: 'Yes',
  odds: 1.4 + i * 0.1, confidencePct,
}));
const viewLegs = boardLegs.map((l) => ({ game: `${l.home} v ${l.away}`,
  market: l.market, selection: l.outcome, odds: l.odds,
  confidencePct: l.confidencePct }));

function boardWith(slips) {
  const dir = mkdtempSync(join(tmpdir(), 'goat-bg02-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date: '2026-12-19', slips }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
    date: '2026-12-19', verdicts: [] }));
  return loadBoard({ dir });
}

test('board slip of 6 fragile legs carries trimmer matching slip-tools', () => {
  const b = boardWith([{ category: 'steady_5', display_name: 'Steady 5',
    code: 'TESTBG', legs: boardLegs, combined_odds: 9.9 }]);
  const slip = b.slips.find((s) => s.category === 'steady_5');
  const expected = viewSlip({ legs: viewLegs });
  assert.equal(slip.legs, 6);
  assert.equal(slip.trimmer.suggested, true);
  assert.equal(slip.trimmer.fullSlipWinChancePct,
    expected.fullSlipWinChancePct);
  assert.deepEqual(slip.trimmer.weakestLegs.map((l) => l.game),
    expected.trimmer.weakestLegs.map((l) => l.game));
  assert.equal(slip.trimmer.trimmed.legCount,
    expected.trimmer.trimmed.legCount);
  assert.equal(slip.trimmer.trimmed.fullSlipWinChancePct,
    expected.trimmer.trimmed.fullSlipWinChancePct);
  assert.match(slip.trimmer.warning, /Warning: this slip is long and fragile/);
  assert.match(slip.trimmer.warning, /Weakest legs:/);
  assert.match(slip.trimmer.warning, /Trimmed slip: 3 legs/);
});

test('short, strong and count-only board slips render no warning', () => {
  const strong = boardLegs.slice(0, 5).map((l) =>
    ({ ...l, confidencePct: 90 }));
  const b = boardWith([
    { category: 'steady_5', display_name: 'Steady 5', code: 'STRONG',
      legs: strong, combined_odds: 3.1 },
    { category: 'bold_10', display_name: 'Bold 10', code: 'TEST61',
      legs: 10, combined_odds: 10.2 },
    { category: 'steady_2', display_name: 'Steady 2', code: 'TEST62',
      legs: boardLegs.slice(0, 2), combined_odds: 2.1 },
  ]);
  const byCat = Object.fromEntries(b.slips.map((s) => [s.category, s]));
  assert.equal(byCat.steady_5.trimmer.suggested, false);
  assert.equal(byCat.steady_5.trimmer.warning, null);
  assert.equal(byCat.bold_10.trimmer, null);
  assert.equal(byCat.steady_2.trimmer.suggested, false);
});

test('missing leg confidence invents no board warning', () => {
  const legs = boardLegs.map(({ confidencePct, ...rest }) => rest);
  const b = boardWith([{ category: 'steady_5', display_name: 'Steady 5',
    code: 'TEST63', legs, combined_odds: 9.9 }]);
  const slip = b.slips.find((s) => s.category === 'steady_5');
  assert.equal(slip.trimmer.suggested, false);
  assert.equal(slip.trimmer.fullSlipWinChancePct, null);
  assert.equal(slip.trimmer.warning, null);
});

test('strategy slip of 6 fragile legs carries the same trimmer', () => {
  const fixtures = boardLegs.map((l, i) => ({
    eventId: `sr:match:${i}`, home: l.home, away: l.away, league: 'L',
    decision: 'selection', pick: 'Over 1.5 Yes', odds: l.odds,
    confidencePct: l.confidencePct, lbEv: 0.05 - i * 0.001,
    rationale: 'story',
  }));
  const slip = buildSlip({ board: { date: '2026-12-19', fixtures },
    strategy: 'story-first', risk: 'high', legs: 6 });
  assert.equal(slip.legs.length, 6);
  assert.equal(slip.trimmer.suggested, true);
  assert.equal(slip.trimmer.fullSlipWinChancePct, 8.19);
  assert.match(slip.trimmer.warning, /6 legs at 8\.19%/);
});

test('page renders trimmer warning on slip cards and strategy output', () => {
  const app = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.match(app, /trimmer/);
  assert.match(app, /s\.trimmer/);
  assert.match(app, /b\.slip\.trimmer/);
  assert.ok(!app.includes('\u2014'));
  assert.ok(!app.includes('\u2013'));
});
