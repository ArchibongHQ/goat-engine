import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard, boardForTier } from '../board-feed.mjs';
import { buildSlip } from '../strategy-builder.mjs';

// B21: dashboard half of Promise 14 and checklist line 77, proven
// against the shipped codes.json shape (18 Dec 2026 run): the adopted
// 51 categories serve paid inside all 63 emitted rows, labelled
// Lottery booked, NONSENIOR, nonsenior and xg_10 serve like the rest.
const CATS = [
  ['steady_2', 'Steady 2'], ['steady_5', 'Steady 5 (achieved 4.18 odds)'],
  ['bold_10', 'Bold 10'], ['bold_20', 'Bold 20'], ['long_50', 'Long 50'],
  ['long_100', 'Long 100+'], ['goal_rush', 'Goal Rush'],
  ['corners_10', 'Corners 10'], ['halves_10', 'Halves 10'],
  ['value_picks', 'Value Picks'], ['banker_treble', 'Banker Treble'],
  ['clean_sheet', 'Clean Sheet'], ['lottery_ticket', 'Lottery ticket'],
];
const dir = mkdtempSync(join(tmpdir(), 'goat-b21-'));
writeFileSync(join(dir, 'codes.json'), JSON.stringify({
  date: '2026-12-18',
  codes: Object.fromEntries(CATS.map(([id, name], i) => [name, `B21C${String(i).padStart(2, '0')}`])),
  slips: [
    ...CATS.map(([category, display_name], i) => ({
      category, display_name, code: `B21C${String(i).padStart(2, '0')}`, status: 'booked',
      legs: 3 + i, combined_odds: 2 + i,
      loadUrl: `https://www.sportybet.com/ng/?shareCode=B21C${String(i).padStart(2, '0')}`,
    })),
    { category: 'xg_10', display_name: 'xG 10', code: '', legs: 0 },
    { category: 'nonsenior', display_name: 'NONSENIOR', code: 'TEST21', legs: 1 },
  ],
}));
writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
  date: '2026-12-18',
  verdicts: [1, 2, 3, 4].map((n) => ({
    eventId: `sr:match:${n}`, home: `H${n}`, away: `A${n}`, league: 'L',
    verdict: 'SELECTION', market: 'Over 1.5', outcome: 'Yes',
    odds: 1.5 + n / 10, c_hat: 55 + n, lb_ev: 0.03,
    rationale: 'Story supports goals.',
  })),
}));
const board = loadBoard({ dir });

test('B21 paid dashboard: 51 categories in 63 rows, NONSENIOR and xg_10 serve', () => {
  const paid = boardForTier(board, 'obong-owo');
  // Adopted 51 serve paid; slips carry the 50 non-Overnight rows
  // (Overnight is Odogwu only) and board63 carries all 63 rows.
  assert.equal(paid.board51.length, 51);
  assert.equal(paid.board63.length, 63);
  assert.equal(paid.slips.length, 50);
  assert.equal(paid.dailyReport.categories.length, 50);
  const coded = paid.slips.filter((s) => s.code);
  assert.ok(coded.every((s) => s.bookmaker === 'SportyBet' && s.loadUrl.includes(s.code)));
  // The 13 shipped coded categories plus nonsenior now serve.
  assert.equal(coded.length, 14);
  const nonsenior = paid.slips.find((s) => s.category === 'nonsenior');
  assert.equal(nonsenior.name, 'NONSENIOR');
  assert.equal(nonsenior.code, 'TEST21');
  const xg = paid.slips.find((s) => s.category === 'xg_10');
  assert.ok(xg, 'xg_10 row serves');
  assert.equal(xg.code, null, 'empty xg_10 ships empty, never padded');
  assert.equal(paid.slips.find((s) => s.category === 'steady_2').name, 'Double Pick');
  assert.equal(paid.slips.find((s) => s.category === 'corners_10').name, 'Corners Rush 10');
  const lottery = paid.slips.find((s) => s.category === 'lottery_ticket');
  assert.equal(lottery.lottery, true);
  assert.match(lottery.label, /Lottery/);
});

test('B21 copy buttons: every coded card copies, lottery needs acknowledgement first', () => {
  // Test-change-reason: the CSP split (B26) moved page script from
  // index.html to app.js, so read both. Same assertions.
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8')
    + readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.match(html, /data-copy=/, 'copy button rendered per coded slip');
  assert.match(html, /Copy code/);
  // Harm by design (Q14): the Lottery code stays behind an explicit
  // acknowledgement tap, never one-tap copy like a clean slip.
  assert.match(html, /data-lottery-ack/, 'lottery acknowledgement gate present');
  assert.match(html, /I understand this is a lottery ticket/);
});

test('B21 user builder: builds from board picks only, no invented code', () => {
  const built = buildSlip({ board, strategy: 'story-first', risk: 'balanced', legs: 3 });
  assert.equal(built.legs.length, 3);
  assert.ok(built.combinedOdds > 1);
  assert.equal(built.code ?? null, null, 'builder never mints a bookmaker code');
  const short = buildSlip({ board, strategy: 'goals-rich', risk: 'low', legs: 10 });
  assert.ok(short.shortfall > 0, 'ships short, never padded');
});

// Test-change-reason: Peter's correction of 20 Dec 2026 adds the
// locked 3 odds row to the Free Trial report preview.
test('B21 free trial: category names locked, no code leaks', () => {
  const trial = boardForTier(board, 'free-trial');
  assert.equal(trial.dailyReport.categories.length, 14);
  assert.ok(trial.dailyReport.categories.every((c) => c.code === null && c.locked));
  assert.ok(!/B21C\d|B21NS/.test(JSON.stringify(trial)), 'free trial leaked a paid code');
});
