// Test-change-reason: approved strategy categories replace the old board
// names. Exact names are asserted, never counts alone.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import {
  CATEGORIES_13, boardFromCodes, signBundle, tierReadModel, telegramParity,
} from '../board-product/src/index.js';

const APPROVED = ['Steady 2', 'Steady 5', 'Bold 10', 'Bold 20', 'Long 50', 'Long 100+',
  'Goal Rush', 'Corners 10', 'Halves 10', 'Value Picks', 'Banker Treble', 'Clean Sheet',
  'Lottery ticket'];
const SPECIALIST = ['Goal Rush', 'Corners 10', 'Halves 10', 'Value Picks', 'Banker Treble', 'Clean Sheet'];
// Test-change-reason: Peter's correction of 20 Dec 2026 makes the 3 odds slip code, shown one time only, the only Free Trial value, so 3 odds is no longer a retired category.
const RETIRED = ['100 odds', '1000 odds', '20,000 odds', 'Defensible 10', 'Match result 10'];
const NOW = '2026-12-17T08:00:00Z';

const input = (over = {}) => ({
  date: '2026-12-17', synthetic: true,
  codes: { 'Steady 2': 'TEST02', 'Corners 10': '', 'Lottery ticket': 'TEST40',
    'xG 10': 'TESTXG', NONSENIOR: 'TEST01', Overnight: 'TESTON',
    '3 odds': 'TEST03', '1000 odds': 'TEST10' },
  slips: [
    { category: 'steady_2', display_name: 'Steady 2', code: 'TEST02', legs: 2, combined_odds: 2.4 },
    { category: 'corners_10', display_name: 'Corners 10', code: '', legs: 0, combined_odds: null },
    { category: 'lottery_ticket', display_name: 'Lottery ticket', code: 'TEST40', legs: 40, combined_odds: 999.5 },
    { category: 'xg_10', display_name: 'xG 10', code: 'TESTXG', legs: 10, combined_odds: 9.9 },
    { category: 'nonsenior', display_name: 'NONSENIOR', code: 'TEST01', legs: 1, combined_odds: 1.8 },
    { category: 'overnight', display_name: 'Overnight', code: 'TESTON', legs: 3, combined_odds: 3.1 },
    { category: 'three_odds', display_name: '3 odds', code: 'TEST03', legs: 3, combined_odds: 3.2 },
    { category: 'thousand_odds', display_name: '1000 odds', code: 'TEST10', legs: 13, combined_odds: 1176.36 },
  ],
  ...over,
});
const board = () => boardFromCodes(input(), {
  selections: [{ fixtureId: 'f1', home: 'A', away: 'B', market: 'Over 1.5', pick: 'Over 1.5', odds: 1.4, confidence: 0.8, rationale: 'Both score.', labels: [] }],
});

test('exact approved 13 names in order, specialist six exact', () => {
  assert.deepEqual([...CATEGORIES_13], APPROVED);
  const b = board();
  assert.deepEqual(b.categories.map((c) => c.name), APPROVED);
  assert.deepEqual(b.categories.map((c) => c.category),
    ['steady_2', 'steady_5', 'bold_10', 'bold_20', 'long_50', 'long_100', 'goal_rush',
      'corners_10', 'halves_10', 'value_picks', 'banker_treble', 'clean_sheet', 'lottery_ticket']);
  for (const tier of ['obong-owo', 'odogwu']) {
    const rm = tierReadModel(b, tier, { now: NOW });
    assert.deepEqual(rm.specialist.categories.map((c) => c.name), SPECIALIST, tier);
  }
});

// Test-change-reason: Peter's correction of 20 Dec 2026 makes the 3 odds slip code, shown one time only, the only Free Trial value, so the board carries that slip separately and paid tiers may copy it, while shadow and truly retired slips still never reach any tier or chat.
test('retired and shadow booked slips never reach any paid tier or chat', () => {
  const b = board();
  for (const code of ['TESTXG', 'TEST01', 'TEST10'])
    assert.ok(!JSON.stringify(b).includes(code), `board carries ${code}`);
  assert.equal(b.freeTrialSlip.code, 'TEST03');
  assert.ok(!b.categories.some((c) => c.name === '3 odds'));
  assert.deepEqual(b.shadowStripped.map((s) => s.name), ['xG 10', 'NONSENIOR']);
  assert.ok(b.shadowStripped.every((s) => s.code === null && s.status === 'shadow-stripped'));
  assert.deepEqual(b.retiredStripped.map((s) => s.name), ['1000 odds']);
  const free = tierReadModel(b, 'free-trial', { now: NOW });
  assert.equal(free.pick, null);
  assert.deepEqual(free.slips, []);
  assert.ok(!JSON.stringify(free).includes('TEST03'));
  for (const tier of ['jjc', 'obong-owo', 'odogwu']) {
    const rm = tierReadModel(b, tier, { now: NOW });
    const text = JSON.stringify(rm);
    // Test-change-reason: Peter 28 Dec 2026 51 dashboard order names
    // every contract row on the surface. Shadow names appear only as
    // stripped rows with no code; retired names stay absent.
    for (const name of RETIRED) {
      assert.ok(![...rm.categories, ...rm.slips, ...rm.board51]
        .some((r) => r.name === name), `${tier} ${name}`);
    }
    for (const name of ['xG 10', 'NONSENIOR']) {
      const row = rm.board51.find((r) => r.name === name);
      assert.ok(row && row.code === null && row.loadUrl === null, `${tier} ${name}`);
    }
    for (const code of ['TESTXG', 'TEST01', 'TEST10']) assert.ok(!text.includes(code), `${tier} ${code}`);
    assert.ok(rm.slips.some((x) => x.name === '3 odds' && x.code === 'TEST03'), tier);
  }
  const tg = telegramParity({ board: b, secretToken: 'local-secret' });
  const reply = tg.webhook({ headers: { 'x-telegram-bot-api-secret-token': 'local-secret' },
    update: { update_id: 1, message: { text: '/slips' } }, tier: 'odogwu', now: NOW }).reply;
  for (const bad of [...RETIRED, 'NONSENIOR', 'TEST01']) assert.ok(!reply.includes(bad), bad);
  assert.match(reply, /Steady 2: TEST02/);
  assert.match(reply, /3 odds: TEST03/);
  const freeReply = tg.webhook({ headers: { 'x-telegram-bot-api-secret-token': 'local-secret' },
    update: { update_id: 2, message: { text: '/slips' } }, tier: 'free-trial', now: NOW }).reply;
  assert.ok(!freeReply.includes('TEST03'));
});

test('empty Corners 10 stays an empty row, never padded or stripped', () => {
  const corners = board().categories.find((c) => c.name === 'Corners 10');
  assert.deepEqual(
    { category: corners.category, code: corners.code, legs: corners.legs, status: corners.status },
    { category: 'corners_10', code: null, legs: 0, status: 'empty' });
  assert.match(corners.label, /empty.*never padded/i);
  const rm = tierReadModel(board(), 'obong-owo', { now: NOW });
  assert.equal(rm.categories.find((c) => c.name === 'Corners 10').status, 'empty');
  assert.ok(!rm.slips.some((s) => s.name === 'Corners 10'));
});

test('renamed thin slip matches by category id, display name shown, legs and odds kept', () => {
  const b = boardFromCodes({
    date: '2026-12-17', synthetic: true, codes: { 'Steady 2': '' },
    slips: [{ category: 'steady_2', display_name: 'Steady Pair', code: 'TEST02', legs: 2, combined_odds: 2.4 }],
  });
  const row = b.categories[0];
  assert.equal(row.category, 'steady_2');
  assert.equal(row.name, 'Steady Pair');
  assert.equal(row.code, 'TEST02');
  assert.equal(row.legs, 2);
  assert.equal(row.combinedOdds, 2.4);
  assert.deepEqual(b.categories.slice(1).map((c) => c.name), APPROVED.slice(1));
});

test('old input without category id falls back to display name for approved rows only', () => {
  const b = boardFromCodes({
    date: '2026-12-17', synthetic: true,
    codes: { 'Bold 10': 'TEST12', 'Defensible 10': 'TEST13' },
    slips: [{ display_name: 'Bold 10', code: 'TEST12', legs: 4, combined_odds: 10.2 }],
  });
  const bold = b.categories.find((c) => c.category === 'bold_10');
  assert.equal(bold.name, 'Bold 10');
  assert.equal(bold.code, 'TEST12');
  assert.equal(bold.legs, 4);
  assert.ok(!JSON.stringify(b).includes('TEST13'));
  assert.deepEqual(b.retiredStripped.map((s) => s.name), ['Defensible 10']);
});

test('Lottery ticket is labelled, Overnight is Odogwu only, Free Trial has no slips', () => {
  const b = board();
  const lottery = b.categories.find((c) => c.name === 'Lottery ticket');
  assert.match(lottery.label, /lottery.*low/i);
  assert.ok(!b.categories.some((c) => c.name === 'Overnight'));
  assert.equal(b.earlyOvernight.name, 'Overnight');
  assert.equal(b.earlyOvernight.category, 'overnight');
  for (const tier of ['jjc', 'obong-owo']) {
    const rm = tierReadModel(b, tier, { now: NOW });
    assert.ok(!JSON.stringify(rm).includes('TESTON'), tier);
    // Test-change-reason: Peter 28 Dec 2026 51 dashboard order names
    // the Overnight row locked for non-Odogwu tiers, code still fenced.
    const overnight = rm.board51.find((r) => r.category === 'overnight');
    assert.equal(overnight.status, 'locked', tier);
    assert.equal(overnight.code, null, tier);
  }
  const od = tierReadModel(b, 'odogwu', { now: NOW });
  assert.equal(od.earlyOvernight.code, 'TESTON');
  assert.ok(od.slips.some((s) => s.name === 'Overnight' && s.code === 'TESTON'));
  const free = tierReadModel(b, 'free-trial', { now: NOW });
  assert.deepEqual(free.slips, []);
  assert.ok(!JSON.stringify(free).includes('TEST02'));
  // Test-change-reason: Peter 28 Dec 2026 51 dashboard order names
  // every row locked on Free Trial, codes still fenced.
  assert.equal(free.board51.length, 51);
  assert.ok(free.board51.every((r) => r.code === null && r.loadUrl === null));
});

test('signing strips shadow and retired codes before the payload is signed', () => {
  const dirty = board();
  dirty.categories.push(
    { category: 'nonsenior', name: 'NONSENIOR', code: 'TEST01', legs: 1, status: 'booked', label: 'Booked.' },
    { category: 'three_odds', name: '3 odds', code: 'TEST03', legs: 3, status: 'booked', label: 'Booked.' });
  const k = generateKeyPairSync('ed25519');
  const env = signBundle({ payload: dirty,
    privateKeyPem: k.privateKey.export({ type: 'pkcs8', format: 'pem' }),
    keyId: 'k1', sequence: 1, issuedAt: NOW, expiresAt: '2026-12-18T00:00:00Z' });
  assert.deepEqual(env.payload.categories.map((c) => c.name), APPROVED);
  assert.ok(!JSON.stringify(env.payload).includes('TEST01'));
  // Test-change-reason: the 3 odds slip is carried separately for the one time Free Trial reveal, never as a board category.
  assert.ok(!env.payload.categories.some((c) => c.name === '3 odds'));
  assert.equal(env.payload.freeTrialSlip.code, 'TEST03');
  assert.deepEqual(env.payload.shadowStripped.map((s) => s.name), ['xG 10', 'NONSENIOR']);
});

test('tier model filters a hand built board with booked shadow and retired rows', () => {
  const dirty = board();
  dirty.categories.push(
    { category: 'xg_10', name: 'xG 10', code: 'TESTXG', legs: 10, status: 'booked', label: 'Booked.' },
    { category: 'defensible_10', name: 'Defensible 10', code: 'TEST13', legs: 10, status: 'booked', label: 'Booked.' });
  for (const tier of ['jjc', 'obong-owo', 'odogwu']) {
    const text = JSON.stringify(tierReadModel(dirty, tier, { now: NOW }));
    assert.ok(!text.includes('TESTXG') && !text.includes('TEST13'), tier);
  }
});
