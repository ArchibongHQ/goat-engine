// Dashboard consumer for the canonical expected-goals verdict label.
// The Python builder stamps xg_label on each verdict; the dashboard
// passes that exact sentence through its tier fence and renders it
// as escaped text. It never rebuilds provenance in JavaScript.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard, boardForTier } from '../board-feed.mjs';

const REAL = 'Expected goals data: basis real from Understat weight 1.00 measured.';
const GOOGLE = 'Expected goals data: basis Google AI Mode gapfill low confidence, weight 0.50, not measured.';

function boardWith(verdicts) {
  const dir = mkdtempSync(join(tmpdir(), 'goat-xg-label-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date: '2027-01-01', codes: { '3 odds': 'TEST03' },
    slips: [{ category: 'three_odds', display_name: '3 odds',
      code: 'TEST03', legs: 2, combined_odds: 3.1 }],
  }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
    date: '2027-01-01', verdicts,
  }));
  return loadBoard({ dir });
}

const selection = (extra = {}) => ({
  eventId: 'sr:match:1', home: 'Alpha', away: 'Beta', league: 'L',
  verdict: 'SELECTION', market: 'Over 1.5', outcome: 'Yes',
  odds: 1.8, c_hat: 70, lb_ev: 0.05, rationale: 'data backed',
  xg_kind: 'real', xg_source: 'understat', xg_label: REAL, ...extra,
});

test('paid dashboard fixture carries stamped label byte identical', () => {
  const paid = boardForTier(boardWith([selection()]), 'jjc');
  assert.equal(paid.fixtures[0].xgLabel, REAL);
});

test('free trial receives no fixture and no label', () => {
  const free = boardForTier(boardWith([selection()]), 'free-trial');
  assert.deepEqual(free.fixtures, []);
  assert.ok(!JSON.stringify(free).includes(REAL));
});

test('google label passes only as not measured', () => {
  const paid = boardForTier(boardWith([selection({
    xg_kind: 'google_ai', xg_source: 'google_ai', xg_label: GOOGLE,
  })]), 'jjc');
  assert.equal(paid.fixtures[0].xgLabel, GOOGLE);
});

test('forged markup or measured claim on google kind is dropped', () => {
  const markup = boardForTier(boardWith([selection({
    xg_label: '<script>alert(1)</script>',
  })]), 'jjc');
  assert.equal(markup.fixtures[0].xgLabel, null);
  const forged = boardForTier(boardWith([selection({
    xg_kind: 'google_ai', xg_source: 'google_ai', xg_label: REAL,
  })]), 'jjc');
  assert.equal(forged.fixtures[0].xgLabel, null);
});

test('no bet and absent stamp carry no invented label', () => {
  const paid = boardForTier(boardWith([
    selection({ eventId: 'sr:match:2', verdict: 'NO_BET',
      no_bet_reason: 'thin data' }),
    selection({ eventId: 'sr:match:3', xg_label: undefined }),
  ]), 'jjc');
  assert.equal(paid.fixtures[0].xgLabel, null);
  assert.equal(paid.fixtures[1].xgLabel, null);
});

test('pick card renders label through esc, never raw html', () => {
  const app = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.match(app, /f\.xgLabel\?' '\+esc\(f\.xgLabel\)/);
});

test('forged stamp against provenance is dropped, per-side legit passes', () => {
  const cases = [
    { xg_kind: 'banana', xg_source: 'evil' },
    { xg_kind: 'proxy_shots', xg_source: 'fotmob' },
    { xg_kind: 'copied', xg_source: 'fotmob' },
    { xg_kind: 'real', xg_source: 'unknown-source' },
    { xg_kind: 'real', xg_source: 'fotmob' },
    { xg_home_low_confidence: true },
  ];
  for (const extra of cases) {
    const paid = boardForTier(boardWith([selection(extra)]), 'jjc');
    assert.equal(paid.fixtures[0].xgLabel, null, JSON.stringify(extra));
  }
  const perSide = 'Expected goals data: home real from Understat weight 1.00 measured; away real from FotMob weight 1.00 measured.';
  const paid = boardForTier(boardWith([selection({
    xg_kind: undefined, xg_source: undefined,
    xg_home_kind: 'real', xg_home_source: 'understat',
    xg_away_kind: 'real', xg_away_source: 'fotmob',
    xg_label: perSide,
  })]), 'jjc');
  assert.equal(paid.fixtures[0].xgLabel, perSide);
});

test('hand-built fixture label without provenance is dropped', () => {
  const paid = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [], counts: { fixtures: 1, selections: 1, noBets: 0, bookedSlips: 0 },
    fixtures: [{ eventId: 'sr:match:9', home: 'A', away: 'B',
      decision: 'selection', pick: 'Over 1.5 Yes', xgLabel: REAL }] }, 'jjc');
  assert.equal(paid.fixtures[0].xgLabel, null);
});

test('per-side google source without kind keeps builder label', () => {
  const label = 'Expected goals data: home Google AI Mode gapfill low confidence, weight 0.50, not measured; away Not publicly available weight 0.00 not measured.';
  const paid = boardForTier(boardWith([selection({
    xg_kind: undefined, xg_source: undefined,
    xg_home_source: 'google_ai', xg_label: label })]), 'jjc');
  assert.equal(paid.fixtures[0].xgLabel, label);
});
test('provenance strings are allowlisted in served fixture', () => {
  const paid = boardForTier(boardWith([selection({
    xg_kind: '<img src=x onerror=alert(1)>',
    xg_source: 'javascript:alert(1)\nForged', xg_label: REAL })]), 'jjc');
  assert.equal(paid.fixtures[0].xgProvenance.xg_kind, null);
  assert.equal(paid.fixtures[0].xgProvenance.xg_source, null);
});
