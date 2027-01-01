import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { loadBoard, boardForTier } from '../board-feed.mjs';
import { BOARD_51_DEFS } from '../../board-product/src/index.js';

const dir = mkdtempSync(join(tmpdir(), 'goat-board-'));
writeFileSync(join(dir, 'codes.json'), JSON.stringify({
  date: 'final-1710', generated_at_utc: '2026-12-15T16:37:31Z',
  codes: { 'Steady 2': 'RETNXD', 'Corners 10': '', '1000 odds': 'TEST10' },
  slips: [
    { category: 'steady_2', display_name: 'Steady 2', code: 'RETNXD', status: 'booked', legs: 2, combined_odds: 2.4, shortfall: null },
    { category: 'thousand_odds', display_name: '1000 odds', code: 'TEST10', status: 'booked', legs: 13, combined_odds: 1176.36, shortfall: null },
    { category: 'three_odds', display_name: '3 odds', code: 'TEST03', status: 'booked', legs: 3, combined_odds: 3.1, shortfall: null },
    { category: 'three_odds_enhanced', display_name: '3.0 Odds Enhanced', code: 'TEST33', status: 'booked', legs: 3, combined_odds: 3.2, shortfall: null },
  ],
}));
writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
  date: '2026-12-15',
  verdicts: [
    { eventId: 'sr:match:1', home: 'A', away: 'B', league: 'L', kickoff_wat: '2026-12-15 20:00:00+01:00', verdict: 'SELECTION', market: 'Over 1.5', outcome: 'Yes', odds: 1.8, c_hat: 70, lb_ev: 0.05, rationale: 'data backed' },
    { eventId: 'sr:match:2', home: 'C', away: 'D', league: 'L', verdict: 'NO_BET', no_bet_reason: 'thin data' },
  ],
}));

let server, base, token;
before(async () => {
  server = createApp({ env: {}, boardDir: dir });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());
const post = async (path, body, headers = {}) => {
  const r = await fetch(base + path, { method: 'POST', headers: { 'content-type': 'application/json', ...headers }, body: JSON.stringify(body) });
  return { status: r.status, body: await r.json() };
};

// Test-change-reason: owner order 16 Dec 2026 wires Feeling Lucky in app, tier-fenced.
test('loadBoard reads delivered run, empty slips disclosed', () => {
  const b = loadBoard({ dir });
  assert.equal(b.status, 'published');
  // Booked adopted rows: Double Pick, 3 odds and 3.0 Odds Enhanced.
  assert.deepEqual(b.counts, { fixtures: 2, selections: 1, noBets: 1, bookedSlips: 3 });
  assert.equal(b.slips.length, 51);
  assert.deepEqual(b.slips.map((s) => s.category),
    BOARD_51_DEFS.map((d) => d.category));
  assert.equal(b.board63.length, 63);
  assert.deepEqual(b.board63.slice(12).map((s) => s.category),
    BOARD_51_DEFS.map((d) => d.category));
  const corners = b.slips.find((s) => s.category === 'corners_10');
  assert.equal(corners.name, 'Corners Rush 10');
  assert.equal(corners.code, null);
  assert.deepEqual(b.retiredStripped.map((s) => s.name), ['1000 odds']);
  assert.ok(!JSON.stringify(b.slips).includes('TEST10'));
  assert.equal(b.feelingLucky.available, false);
  assert.equal(b.feelingLucky.code, null);
  assert.equal(b.feelingLucky.loadUrl, null);
  assert.deepEqual(b.feelingLucky.legs, []);
});

test('missing board is honest empty, never invented', () => {
  const b = loadBoard({ dir: join(dir, 'nope') });
  assert.equal(b.status, 'empty'); assert.equal(b.slips.length, 0);
});

// Test-change-reason: Peter's correction of 20 Dec 2026 makes the 3 odds slip code, shown one time only, the only Free Trial value.
test('anonymous free trial read gets no pick and no code', async () => {
  const b = await (await fetch(base + '/api/board')).json();
  assert.equal(b.access, 'summary');
  assert.equal(b.freeTrialPick, null);
  assert.deepEqual(b.slips, []);
  assert.equal(b.fixtures.length, 0);
  assert.ok(!JSON.stringify(b).includes('TEST03'));
  assert.ok(!JSON.stringify(b).includes('TEST33'));
});

// Test-change-reason: Peter's correction of 20 Dec 2026 makes the 3 odds slip code, shown one time only, the only Free Trial value.
test('board fence: revealed 3 odds code shows once, enhanced never substitutes', () => {
  const board = loadBoard({ dir });
  assert.equal(board.freeTrialSlip.code, 'TEST03');
  const unrevealed = boardForTier(board, 'free-trial');
  assert.deepEqual(unrevealed.slips, []);
  assert.ok(!JSON.stringify(unrevealed).includes('TEST03'));
  const revealed = boardForTier(board, 'free-trial',
    { freeTrialSlip: board.freeTrialSlip, freeTrialRevealState: 'revealed' });
  assert.deepEqual(revealed.slips.map((x) => x.code), ['TEST03']);
  assert.ok(!JSON.stringify(revealed).includes('RETNXD'));
  assert.ok(!JSON.stringify(revealed).includes('TEST33'));
  const again = boardForTier(board, 'free-trial',
    { freeTrialSlip: null, freeTrialRevealState: 'already-revealed' });
  assert.deepEqual(again.slips, []);
  assert.ok(!JSON.stringify(again).includes('TEST03'));
  const paid = boardForTier(board, 'jjc');
  assert.equal(paid.board63.length, 63);
  assert.ok(paid.slips.some((x) => x.category === 'three_odds' && x.code === 'TEST03'));
  // three_odds_enhanced is an adopted optional row and serves on
  // paid tiers. It still never substitutes for the Free Trial slip.
  const enhanced = paid.slips.find((x) => x.category === 'three_odds_enhanced');
  assert.equal(enhanced.code, 'TEST33');
  assert.equal(enhanced.loadUrl,
    'https://www.sportybet.com/ng/?shareCode=TEST33');
  assert.equal(paid.board63.find((x) => x.category === 'three_odds_enhanced').code,
    'TEST33');
});

test('entitled paid tier gets full board with SportyBet load link', async () => {
  const reg = await post('/api/auth/register', { email: 'board@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
  token = reg.body.token;
  const co = await post('/api/payments/checkout', { tier: 'odogwu', days: 1, provider: 'paystack' }, { authorization: `Bearer ${token}` });
  await post('/api/payments/simulate-success', { reference: co.body.checkout.reference });
  const b = await (await fetch(base + '/api/board', { headers: { authorization: `Bearer ${token}` } })).json();
  assert.equal(b.access, 'full');
  assert.equal(b.board63.length, 63);
  assert.equal(b.slips.length, 51);
  assert.equal(new Set(b.slips.map((s) => s.category)).size, 51);
  const steady = b.slips.find((s) => s.category === 'steady_2');
  assert.equal(steady.name, 'Double Pick');
  assert.equal(steady.code, 'RETNXD');
  assert.equal(steady.loadUrl, 'https://www.sportybet.com/ng/?shareCode=RETNXD');
  assert.equal(b.fixtures.length, 2);
  const slips = await (await fetch(base + '/api/board/slips', { headers: { authorization: `Bearer ${token}` } })).json();
  assert.equal(slips.slips.length, 51);
});

test('board page section served', async () => {
  const html = await (await fetch(base + '/board')).text();
  assert.ok(html.includes('Daily Board'));
  assert.ok(html.includes('loadDailyBoard'));
});

// Test-change-reason: Peter 1 Jan 2027 dashboard serves all 63 rows.
// Adopted 51 serve in BOARD_51 order, nonsenior included, retired
// rows stripped and reported, Overnight is Odogwu only.
test('board feed adopted 51 in order, retired stripped, tiers fenced', () => {
  const dir2 = mkdtempSync(join(tmpdir(), 'goat-board-cats-'));
  writeFileSync(join(dir2, 'codes.json'), JSON.stringify({
    date: '2026-12-17',
    codes: { 'Steady 2': 'TEST02', 'Corners 10': '', NONSENIOR: 'TEST01', '1000 odds': 'TEST10', Overnight: 'TESTON' },
    slips: [
      { category: 'steady_2', display_name: 'Steady Pair', code: 'TEST02', legs: 2, combined_odds: 2.4 },
      { category: 'corners_10', display_name: 'Corners 10', code: '', legs: 0, combined_odds: null },
      { category: 'nonsenior', display_name: 'NONSENIOR', code: 'TEST01', legs: 1, combined_odds: 1.8 },
      { category: 'thousand_odds', display_name: '1000 odds', code: 'TEST10', legs: 13, combined_odds: 1176.36 },
      { category: 'overnight', display_name: 'Overnight', code: 'TESTON', legs: 3, combined_odds: 3.1 },
    ],
  }));
  writeFileSync(join(dir2, 'verdicts.json'), JSON.stringify({ date: '2026-12-17', verdicts: [] }));
  const b = loadBoard({ dir: dir2 });
  assert.equal(b.slips.length, 51);
  assert.deepEqual(b.slips.map((s) => s.category),
    BOARD_51_DEFS.map((d) => d.category));
  assert.deepEqual(b.slips.map((s) => s.name),
    BOARD_51_DEFS.map((d) => (d.category === 'steady_2' ? 'Steady Pair' : d.name)));
  assert.equal(b.board63.length, 63);
  assert.deepEqual(b.board63.slice(12).map((s) => s.category),
    BOARD_51_DEFS.map((d) => d.category));
  const corners = b.slips.find((s) => s.category === 'corners_10');
  assert.equal(corners.name, 'Corners Rush 10');
  assert.equal(corners.status, 'empty');
  assert.deepEqual(b.shadowStripped, []);
  const nonsenior = b.slips.find((s) => s.category === 'nonsenior');
  assert.equal(nonsenior.code, 'TEST01');
  assert.equal(nonsenior.loadUrl,
    'https://www.sportybet.com/ng/?shareCode=TEST01');
  assert.equal(nonsenior.layer, 'goat-optional');
  assert.deepEqual(b.retiredStripped.map((s) => s.name), ['1000 odds']);
  assert.ok(!JSON.stringify(b.slips).includes('TEST10'));
  // Booked: Double Pick, Oracle NONSENIOR from the codes map,
  // optional nonsenior from the slip, and Overnight.
  assert.equal(b.counts.bookedSlips, 4);
  const trial = boardForTier(b, 'free-trial');
  assert.deepEqual(trial.slips, []);
  assert.equal(trial.board63.length, 63);
  assert.ok(trial.board63.every((r) => r.code === null && r.loadUrl === null));
  assert.ok(!JSON.stringify(trial).includes('TEST01'));
  const jjc = boardForTier(b, 'jjc');
  assert.equal(jjc.board63.length, 63);
  assert.equal(jjc.board63.find((s) => s.category === 'nonsenior').code, 'TEST01');
  assert.ok(!JSON.stringify(jjc).includes('TESTON'));
  const jjcOvernight = jjc.board63.find((s) => s.category === 'overnight');
  assert.equal(jjcOvernight.status, 'locked');
  assert.equal(jjcOvernight.code, null);
  const odogwu = boardForTier(b, 'odogwu');
  assert.equal(odogwu.board63.length, 63);
  assert.ok(odogwu.slips.some((s) => s.name === 'Overnight' && s.code === 'TESTON'));
  assert.equal(odogwu.board63.find((s) => s.category === 'overnight').code, 'TESTON');
});
