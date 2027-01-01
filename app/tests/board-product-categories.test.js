// Peter 1 Jan 2027: all slips emit today and the dashboard
// serves all 63 rows, Featured 12 plus adopted 51. The core 13
// names keep Double Pick for steady_2 and Corners Rush 10 for
// corners_10. Exact names are asserted, never counts alone.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import {
  BOARD_51_DEFS, CATEGORIES_13, boardFromCodes, signBundle, tierReadModel,
  telegramParity,
} from '../board-product/src/index.js';

const APPROVED = ['Double Pick', 'Steady 5', 'Bold 10', 'Bold 20', 'Long 50', 'Long 100+',
  'Goal Rush', 'Corners Rush 10', 'Halves 10', 'Value Picks', 'Banker Treble', 'Clean Sheet',
  'Lottery ticket'];
const SPECIALIST = ['Goal Rush', 'Corners Rush 10', 'Halves 10', 'Value Picks', 'Banker Treble', 'Clean Sheet'];
// Test-change-reason: Peter 1 Jan 2027 serves every adopted row,
// so xg_10 and nonsenior are optional rows with codes, and the
// exact NONSENIOR row is a separate oracle-native row. Only the
// retired names below still strip.
const RETIRED = ['100 odds', '1000 odds', '20,000 odds', 'Defensible 10', 'Match result 10'];
const NOW = '2027-01-01T08:00:00Z';

const input = (over = {}) => ({
  date: '2027-01-01', synthetic: true,
  codes: { 'Steady 2': 'TEST02', 'Corners 10': '', 'Lottery ticket': 'TEST40',
    'xG 10': 'TESTXG', NONSENIOR: 'TESTNS', nonsenior: 'TEST01',
    Overnight: 'TESTON', '3 odds': 'TEST03', '1000 odds': 'TEST10' },
  slips: [
    { category: 'steady_2', display_name: 'Steady 2', code: 'TEST02', legs: 2, combined_odds: 2.4 },
    { category: 'corners_10', display_name: 'Corners 10', code: '', legs: 0, combined_odds: null },
    { category: 'lottery_ticket', display_name: 'Lottery ticket', code: 'TEST40', legs: 40, combined_odds: 999.5 },
    { category: 'xg_10', display_name: 'xG 10', code: 'TESTXG', legs: 10, combined_odds: 9.9 },
    { category: 'nonsenior', display_name: 'NONSENIOR', code: 'TEST01', legs: 1, combined_odds: 1.8 },
    { category: 'NONSENIOR', display_name: "Women's, youth & reserve", code: 'TESTNS', legs: 5, combined_odds: 4.1 },
    { category: 'overnight', display_name: 'Overnight', code: 'TESTON', legs: 3, combined_odds: 3.1 },
    { category: 'three_odds', display_name: '3 odds', code: 'TEST03', legs: 3, combined_odds: 3.2 },
    { category: 'thousand_odds', display_name: '1000 odds', code: 'TEST10', legs: 13, combined_odds: 1176.36 },
  ],
  ...over,
});
const board = () => boardFromCodes(input(), {
  selections: [{ fixtureId: 'f1', home: 'A', away: 'B', market: 'Over 1.5', pick: 'Over 1.5', odds: 1.4, confidence: 0.8, rationale: 'Both score.', labels: [] }],
});

test('core 13 names exact, board categories are the adopted 51 in order', () => {
  assert.deepEqual([...CATEGORIES_13], APPROVED);
  const b = board();
  assert.equal(b.categories.length, 51);
  assert.deepEqual(b.categories.map((c) => c.category),
    BOARD_51_DEFS.map((d) => d.category));
  assert.deepEqual(b.categories.map((c) => c.name),
    BOARD_51_DEFS.map((d) => d.name));
  assert.equal(b.categories.find((c) => c.category === 'steady_2').name,
    'Double Pick');
  assert.equal(b.categories.find((c) => c.category === 'corners_10').name,
    'Corners Rush 10');
  for (const tier of ['jjc', 'obong-owo', 'odogwu']) {
    const rm = tierReadModel(b, tier, { now: NOW });
    assert.equal(rm.board51.length, 51, tier);
    assert.equal(rm.board63.length, 63, tier);
    assert.deepEqual(rm.board63.slice(12).map((r) => r.category),
      BOARD_51_DEFS.map((d) => d.category), tier);
  }
  for (const tier of ['obong-owo', 'odogwu']) {
    const rm = tierReadModel(b, tier, { now: NOW });
    assert.deepEqual(rm.specialist.categories.map((c) => c.name), SPECIALIST, tier);
  }
});

test('optional and native rows serve on paid tiers, retired strips', () => {
  const b = board();
  for (const code of ['TESTXG', 'TEST01', 'TESTNS'])
    assert.ok(JSON.stringify(b).includes(code), `board carries ${code}`);
  assert.ok(!JSON.stringify(b).includes('TEST10'));
  assert.equal(b.freeTrialSlip.code, 'TEST03');
  assert.equal(b.categories.find((c) => c.category === 'three_odds').code,
    'TEST03');
  assert.deepEqual(b.shadowStripped, []);
  assert.deepEqual(b.retiredStripped.map((s) => s.name), ['1000 odds']);
  assert.ok(b.retiredStripped.every((s) => s.code === null
    && s.status === 'retired-stripped'));
  const free = tierReadModel(b, 'free-trial', { now: NOW });
  assert.equal(free.pick, null);
  assert.deepEqual(free.slips, []);
  assert.equal(free.board63.length, 63);
  assert.ok(free.board63.every((r) => r.code === null && r.loadUrl === null));
  assert.ok(!JSON.stringify(free).includes('TEST03'));
  for (const tier of ['jjc', 'obong-owo', 'odogwu']) {
    const rm = tierReadModel(b, tier, { now: NOW });
    const text = JSON.stringify(rm);
    for (const name of RETIRED) {
      assert.ok(![...rm.categories, ...rm.slips, ...rm.board51, ...rm.board63]
        .some((r) => r.name === name), `${tier} ${name}`);
    }
    const served = [
      ['xg_10', 'TESTXG', 'goat-optional'],
      ['nonsenior', 'TEST01', 'goat-optional'],
      ['NONSENIOR', 'TESTNS', 'oracle-native'],
    ];
    for (const [category, code, layer] of served) {
      for (const rows of [rm.board51, rm.board63]) {
        const row = rows.find((r) => r.category === category);
        assert.equal(row.code, code, `${tier} ${category}`);
        assert.equal(row.loadUrl,
          `https://www.sportybet.com/ng/?shareCode=${code}`,
          `${tier} ${category}`);
        assert.equal(row.layer, layer, `${tier} ${category}`);
      }
    }
    assert.ok(!text.includes('TEST10'), tier);
    if (tier === 'odogwu') assert.ok(text.includes('TESTON'), tier);
    else assert.ok(!text.includes('TESTON'), tier);
    assert.ok(rm.slips.some((x) => x.name === '3 odds' && x.code === 'TEST03'), tier);
  }
  const tg = telegramParity({ board: b, secretToken: 'local-secret' });
  const reply = tg.webhook({ headers: { 'x-telegram-bot-api-secret-token': 'local-secret' },
    update: { update_id: 1, message: { text: '/slips' } }, tier: 'odogwu', now: NOW }).reply;
  for (const bad of [...RETIRED, 'TEST10']) assert.ok(!reply.includes(bad), bad);
  assert.match(reply, /Double Pick: TEST02/);
  assert.match(reply, /xG 10: TESTXG/);
  assert.match(reply, /NONSENIOR: TEST01/);
  assert.match(reply, /Women's, youth & reserve: TESTNS/);
  assert.match(reply, /3 odds: TEST03/);
  const freeReply = tg.webhook({ headers: { 'x-telegram-bot-api-secret-token': 'local-secret' },
    update: { update_id: 2, message: { text: '/slips' } }, tier: 'free-trial', now: NOW }).reply;
  assert.ok(!freeReply.includes('TEST03'));
  assert.ok(!freeReply.includes('TESTXG'));
});

test('empty Corners Rush 10 stays an empty row, never padded or stripped', () => {
  const corners = board().categories.find((c) => c.category === 'corners_10');
  assert.deepEqual(
    { category: corners.category, name: corners.name, code: corners.code, legs: corners.legs, status: corners.status },
    { category: 'corners_10', name: 'Corners Rush 10', code: null, legs: 0, status: 'empty' });
  assert.match(corners.label, /empty.*never padded/i);
  const rm = tierReadModel(board(), 'obong-owo', { now: NOW });
  assert.equal(rm.categories.find((c) => c.category === 'corners_10').status, 'empty');
  assert.ok(!rm.slips.some((s) => s.category === 'corners_10'));
});

test('renamed thin slip matches by category id, display name shown, legs and odds kept', () => {
  const b = boardFromCodes({
    date: '2027-01-01', synthetic: true, codes: { 'Steady 2': '' },
    slips: [{ category: 'steady_2', display_name: 'Steady Pair', code: 'TEST02', legs: 2, combined_odds: 2.4 }],
  });
  assert.equal(b.categories.length, 51);
  assert.deepEqual(b.categories.map((c) => c.category),
    BOARD_51_DEFS.map((d) => d.category));
  const row = b.categories.find((c) => c.category === 'steady_2');
  assert.equal(row.name, 'Steady Pair');
  assert.equal(row.code, 'TEST02');
  assert.equal(row.loadUrl, 'https://www.sportybet.com/ng/?shareCode=TEST02');
  assert.equal(row.legs, 2);
  assert.equal(row.combinedOdds, 2.4);
});

test('old input without category id falls back to display name for contract rows only', () => {
  const b = boardFromCodes({
    date: '2027-01-01', synthetic: true,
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
  const overnightRow = b.categories.find((c) => c.category === 'overnight');
  assert.equal(overnightRow.code, 'TESTON');
  assert.equal(overnightRow.layer, 'goat-optional');
  assert.equal(b.earlyOvernight.name, 'Overnight');
  assert.equal(b.earlyOvernight.category, 'overnight');
  for (const tier of ['jjc', 'obong-owo']) {
    const rm = tierReadModel(b, tier, { now: NOW });
    assert.ok(!JSON.stringify(rm).includes('TESTON'), tier);
    for (const rows of [rm.board51, rm.board63]) {
      const overnight = rows.find((r) => r.category === 'overnight');
      assert.equal(overnight.status, 'locked', tier);
      assert.equal(overnight.code, null, tier);
      assert.equal(overnight.loadUrl, null, tier);
    }
  }
  const od = tierReadModel(b, 'odogwu', { now: NOW });
  assert.equal(od.earlyOvernight.code, 'TESTON');
  assert.ok(od.slips.some((s) => s.name === 'Overnight' && s.code === 'TESTON'));
  assert.equal(od.board63.find((r) => r.category === 'overnight').code, 'TESTON');
  const free = tierReadModel(b, 'free-trial', { now: NOW });
  assert.deepEqual(free.slips, []);
  assert.ok(!JSON.stringify(free).includes('TEST02'));
  assert.equal(free.board51.length, 51);
  assert.ok(free.board51.every((r) => r.code === null && r.loadUrl === null));
  assert.equal(free.board63.length, 63);
  assert.ok(free.board63.every((r) => r.code === null && r.loadUrl === null));
});

test('signing serves adopted rows, strips retired and unknown codes', () => {
  const dirty = board();
  dirty.categories.push(
    { category: 'nonsenior', name: 'NONSENIOR', code: 'TEST01', legs: 1, status: 'booked', label: 'Booked.' },
    { category: 'three_odds', name: '3 odds', code: 'TEST03', legs: 3, status: 'booked', label: 'Booked.' },
    { category: 'defensible_10', name: 'Defensible 10', code: 'TEST13', legs: 10, status: 'booked', label: 'Booked.' },
    { category: 'mystery_slip', name: 'Mystery Slip', code: 'SECRET', legs: 9, status: 'booked', label: 'Booked.' });
  const k = generateKeyPairSync('ed25519');
  const env = signBundle({ payload: dirty,
    privateKeyPem: k.privateKey.export({ type: 'pkcs8', format: 'pem' }),
    keyId: 'k1', sequence: 1, issuedAt: NOW, expiresAt: '2027-01-02T00:00:00Z' });
  assert.equal(env.payload.categories.length, 51);
  assert.deepEqual(env.payload.categories.map((c) => c.category),
    BOARD_51_DEFS.map((d) => d.category));
  for (const code of ['TESTXG', 'TEST01', 'TESTNS', 'TEST03'])
    assert.ok(JSON.stringify(env.payload).includes(code), code);
  assert.ok(!JSON.stringify(env.payload).includes('TEST13'));
  assert.ok(!JSON.stringify(env.payload).includes('SECRET'));
  assert.equal(env.payload.categories
    .find((c) => c.category === 'three_odds').code, 'TEST03');
  assert.equal(env.payload.freeTrialSlip.code, 'TEST03');
  assert.deepEqual(env.payload.shadowStripped, []);
  assert.deepEqual(env.payload.retiredStripped.map((s) => s.name).sort(),
    ['1000 odds', 'Defensible 10']);
  assert.deepEqual(env.payload.unknownRows.map((s) => s.name), ['Mystery Slip']);
});

test('tier model serves hand built optional rows, filters retired and unknown', () => {
  const dirty = board();
  dirty.categories.push(
    { category: 'xg_10', name: 'xG 10', code: 'TESTXG', legs: 10, status: 'booked', label: 'Booked.' },
    { category: 'defensible_10', name: 'Defensible 10', code: 'TEST13', legs: 10, status: 'booked', label: 'Booked.' },
    { category: 'mystery_slip', name: 'Mystery Slip', code: 'SECRET', legs: 9, status: 'booked', label: 'Booked.' });
  for (const tier of ['jjc', 'obong-owo', 'odogwu']) {
    const rm = tierReadModel(dirty, tier, { now: NOW });
    const text = JSON.stringify(rm);
    assert.ok(text.includes('TESTXG'), tier);
    assert.ok(!text.includes('TEST13') && !text.includes('SECRET'), tier);
    const xg = rm.board63.find((r) => r.category === 'xg_10');
    assert.equal(xg.code, 'TESTXG', tier);
    assert.equal(xg.loadUrl, 'https://www.sportybet.com/ng/?shareCode=TESTXG', tier);
    assert.equal(xg.layer, 'goat-optional', tier);
  }
});
