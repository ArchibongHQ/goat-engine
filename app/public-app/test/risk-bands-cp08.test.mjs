// CP-08: daily slips carry a named risk band and odds band, so a
// reader can tell a Steady slip from a Long slip without guessing.
// Bands name the target shape only. No band is safe, and specialist
// slips say so instead of inventing an odds band.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard, boardForTier, riskBandFor } from '../board-feed.mjs';

function board() {
  const dir = mkdtempSync(join(tmpdir(), 'goat-risk-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date: '2026-12-18',
    codes: { 'Steady 2': 'TEST02', 'Long 100+': 'TEST99', Overnight: 'TESTON' },
    slips: [
      { category: 'steady_2', display_name: 'Steady 2', code: 'TEST02', legs: 2, combined_odds: 2.4 },
      { category: 'long_100', display_name: 'Long 100+', code: 'TEST99', legs: 14, combined_odds: 132.5 },
      { category: 'overnight', display_name: 'Overnight', code: 'TESTON', legs: 3, combined_odds: 3.1 },
    ],
  }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({ date: '2026-12-18', verdicts: [] }));
  return loadBoard({ dir });
}

test('every daily slip row names its risk band and odds band', () => {
  const b = board();
  assert.equal(b.slips.length, 13);
  for (const s of b.slips) {
    assert.ok(s.riskLevel, `${s.name} has a risk level`);
    assert.ok(s.riskLabel.includes('risk'), `${s.name} label names risk`);
    assert.ok(s.oddsBand, `${s.name} has an odds band`);
    assert.ok(!/safe/i.test(s.riskLabel), `${s.name} never claims safety`);
  }
  const by = Object.fromEntries(b.slips.map((s) => [s.category, s]));
  assert.equal(by.steady_2.riskLevel, 'lower');
  assert.equal(by.steady_5.riskLevel, 'lower');
  assert.equal(by.bold_10.riskLevel, 'mid');
  assert.equal(by.bold_20.riskLevel, 'mid');
  assert.equal(by.long_50.riskLevel, 'high');
  assert.equal(by.long_100.riskLevel, 'high');
  assert.equal(by.lottery_ticket.riskLevel, 'lottery');
  assert.equal(by.goal_rush.riskLevel, 'specialist');
  assert.match(by.steady_2.oddsBand, /2/);
  assert.match(by.long_100.oddsBand, /100/);
  assert.match(by.goal_rush.oddsBand, /specialist/i);
});

test('risk band is shape, not outcome: empty slips keep their band', () => {
  const b = board();
  const empty = b.slips.find((s) => s.category === 'corners_10');
  assert.equal(empty.code, null);
  assert.equal(empty.riskLevel, 'specialist');
  assert.match(b.riskNote, /can lose/i);
  assert.match(b.riskNote, /not a promise/i);
});

test('overnight early row is banded, unknown category is honest null', () => {
  const b = board();
  assert.equal(b.earlyOvernight.riskLevel, 'early');
  assert.equal(riskBandFor('nonsenior'), null);
  assert.equal(riskBandFor(''), null);
  assert.equal(riskBandFor(null), null);
});

test('daily report categories carry the band, preview leaks no code', () => {
  const b = board();
  const paid = boardForTier(b, 'jjc').dailyReport.categories;
  assert.equal(paid.find((c) => c.category === 'steady_2').riskLevel, 'lower');
  const preview = boardForTier(b, 'free-trial').dailyReport.categories;
  assert.equal(preview.find((c) => c.category === 'long_100').riskLevel, 'high');
  assert.ok(preview.every((c) => c.code === null && c.locked));
  assert.ok(!JSON.stringify(preview).includes('TEST02'));
});
