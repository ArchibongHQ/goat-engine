import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard, boardForTier, explainPick } from '../board-feed.mjs';

const dir = mkdtempSync(join(tmpdir(), 'goat-refill-'));
writeFileSync(join(dir, 'codes.json'), JSON.stringify({
  date: '2026-12-17',
  codes: { 'Steady 2': 'TEST02', Overnight: 'TESTON' },
  slips: [
    { category: 'steady_2', display_name: 'Steady 2', code: 'TEST02', legs: 2, combined_odds: 2.4 },
    { category: 'overnight', display_name: 'Overnight', code: 'TESTON', legs: 3, combined_odds: 3.1 },
  ],
}));
writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
  date: '2026-12-17',
  verdicts: [
    { eventId: 'sr:match:1', home: 'A', away: 'B', league: 'L', verdict: 'SELECTION', market: 'Over 1.5', outcome: 'Yes', odds: 1.8, c_hat: 70, lb_ev: 0.05, rationale: 'Both sides score often.', story_runner_up: 'Home win' },
    { eventId: 'sr:match:2', home: 'C', away: 'D', league: 'L', verdict: 'SELECTION', market: 'Home win', outcome: 'Yes', odds: 2.0 },
    { eventId: 'sr:match:3', home: 'E', away: 'F', league: 'L', verdict: 'NO_BET', no_bet_reason: 'Thin data.' },
  ],
}));
const board = loadBoard({ dir });

test('Promise 4: explanation uses bundle fields only, gaps labelled', () => {
  const [full, bare] = board.fixtures;
  assert.equal(full.explanation.probabilityPct, 70);
  assert.equal(full.explanation.lowerBoundEv, 0.05);
  assert.equal(full.explanation.story, 'Both sides score often.');
  assert.equal(full.explanation.alternative, 'Home win');
  assert.deepEqual(full.explanation.missing, []);
  // Bare pick: nothing invented, every absent field named.
  assert.equal(bare.explanation.probabilityPct, null);
  assert.equal(bare.explanation.lowerBoundEv, null);
  assert.equal(bare.explanation.story, null);
  assert.ok(bare.explanation.missing.includes('probability'));
  assert.ok(bare.explanation.missing.includes('lowerBoundEv'));
  assert.ok(bare.explanation.missing.includes('story'));
  assert.match(bare.explanation.note, /Not publicly available/);
  assert.equal(explainPick(null).probabilityPct, null);
});

test('Promise 13/14: tiered daily report, all 63 rows, overnight fenced', () => {
  const jjc = boardForTier(board, 'jjc');
  assert.equal(jjc.dailyReport.tier, 'jjc');
  assert.equal(jjc.board63.length, 63);
  assert.equal(jjc.board51.length, 51);
  // Daily report categories are the adopted rows minus Overnight,
  // which stays named locked on board51 and board63 for non-Odogwu.
  assert.equal(jjc.dailyReport.categories.length, 50);
  assert.ok(jjc.dailyReport.sections.includes('daily-board'));
  assert.ok(!JSON.stringify(jjc).includes('TESTON'));
  const jjcOvernight = jjc.board63.find((r) => r.category === 'overnight');
  assert.equal(jjcOvernight.status, 'locked');
  assert.equal(jjcOvernight.code, null);
  assert.equal(jjcOvernight.loadUrl, null);
  const odogwu = boardForTier(board, 'odogwu');
  assert.equal(odogwu.board63.length, 63);
  assert.ok(odogwu.dailyReport.sections.includes('early-report'));
  assert.ok(JSON.stringify(odogwu).includes('TESTON'));
  assert.equal(odogwu.board63.find((r) => r.category === 'overnight').code,
    'TESTON');
  const obong = boardForTier(board, 'obong-owo');
  assert.equal(obong.board63.length, 63);
  assert.ok(obong.dailyReport.sections.includes('specialist'));
  assert.ok(!obong.dailyReport.sections.includes('early-report'));
  assert.ok(!JSON.stringify(obong).includes('TESTON'));
});

// Test-change-reason: Peter's correction of 20 Dec 2026 makes the 3 odds slip code, shown one time only, the only Free Trial value.
// Lane742: assertion follows the B8 note wording. An unavailable
// day does not use the reveal and the next coded day is the one
// reveal day; the old not-used phrasing is gone from the surface.
test('Promise 22: free trial empty 3 odds day consumes nothing, no codes leak', () => {
  const trial = boardForTier(board, 'free-trial');
  assert.equal(trial.freeTrialPick, null);
  assert.equal(trial.freeTrialRevealState, 'empty-today');
  assert.match(trial.freeTrialNote, /does not use the reveal/);
  assert.match(trial.freeTrialNote, /next coded day is the one reveal day/);
  assert.equal(trial.dailyReport.access, 'preview');
  assert.equal(trial.dailyReport.categories.length, 14);
  assert.ok(trial.dailyReport.categories.every((c) => c.code === null && c.locked === true));
  assert.ok(!JSON.stringify(trial).includes('TEST02'));
  assert.ok(!JSON.stringify(trial).includes('TESTON'));
  assert.deepEqual(trial.fixtures, []);
});

test('Promise 14 UI: all categories rendered with copy buttons, escaped', () => {
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8') + readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.match(html, /data-copy/);
  assert.match(html, /Copy code/);
  assert.ok(!html.includes("filter(s=>s.code)"), 'empty categories must stay visible');
  assert.ok(!html.includes("clipboard.writeText('${s.code}')"), 'code must not interpolate into onclick');
  assert.match(html, /explanation/);
});
