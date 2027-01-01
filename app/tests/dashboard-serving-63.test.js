// Dashboard serving layer: all 63 emitted rows serve, no strip
// unknown for contract rows. Peter 1 Jan 2027: every paid tier
// sees all 63, Free Trial revealed 3 odds slip only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import {
  BOARD_51_DEFS, FEATURED12_DEFS, boardFromCodes, collectBoardCodes,
  dashboard51Surface, scrubServedPayload,
  cleanServedRow, dashboard63Surface,
  sanitizeBoardPayload, signBundle, tierReadModel,
} from '../board-product/src/index.js';
import { boardForTier } from '../public-app/board-feed.mjs';

const codeFor = (i) => `T${String(i).padStart(5, '0')}`;
// Test-change-reason: main Signed Final 4 law, slot 12 is a
// lawful Featured row and Feeling Lucky is never a board row.
// Featured codes serve only with lawful legs and exact reload
// proof, so the fixture carries both, basket codes included.
const LEG_COUNTS = [1, 3, 3, 2, 4, 5, 4, 4, 4, 4, 12, 3];
const featuredLegs = (i) => Array.from(
  { length: LEG_COUNTS[i] }, (_, j) => ({
  fixture: `Home ${i}${j} v Away ${i}${j}`, market: 'Over',
  outcome: 'Yes', specifier: '1.5', bookie_odds: 1.9,
  event_id: `sr:match:${1000 + i * 100 + j}` }));
const featuredEntries = () => FEATURED12_DEFS.map(([key], i) => ({
  section: 'featured12', category: key, slot: i + 1,
  row_id: 'featured12_' + key, source_key: key,
  status: 'booked', code: codeFor(100 + i),
  booking_reload_exact: true,
  ...(key === 'singles_basket' ? {
    booking_codes: [codeFor(101), codeFor(201), codeFor(202)],
    subentries: [codeFor(101), codeFor(201), codeFor(202)]
      .map((code) => ({ code, booking_reload_exact: true,
        reload_code: code })),
  } : {}),
  legs: featuredLegs(i), combinedOdds: 4.5,
}));
const featuredReloads = () => featuredEntries().flatMap((e) => [
  { category: e.row_id, code: e.code, generation_id: 'gen-1',
    booking_reload_exact: true,
    legs: e.legs.map(({ bookie_odds, ...leg }) => leg) },
  ...(e.subentries ?? []).map((sub, j) => ({
    category: `${e.row_id}#${j}`, code: sub.code,
    generation_id: 'gen-1', booking_reload_exact: true,
    legs: [{ ...e.legs[j] }].map(
      ({ bookie_odds, ...leg }) => leg) })),
]);
const adoptedEntries = () => BOARD_51_DEFS.map((d, i) => ({
  section: 'adopted51', category: d.category, name: d.name,
  status: 'booked', code: codeFor(i), legs: 3, combinedOdds: 4.5,
}));
const codes63 = () => ({
  date: '2027-01-01', generation_id: 'gen-1',
  codes: [...featuredEntries(), ...adoptedEntries()],
  reload_records: featuredReloads(),
  slips: adoptedEntries(),
});

test('1 booked NONSENIOR and TOP39 survive every serving path', () => {
  const board = boardFromCodes(codes63());
  for (const cat of ['NONSENIOR', 'TOP39_PRICE_ONLY']) {
    const row = board.categories.find((r) => r.category === cat);
    assert.equal(row.status, 'booked', cat);
    assert.ok(row.code && row.loadUrl.includes(row.code), cat);
    assert.equal(row.layer, 'oracle-native', cat);
  }
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: adoptedEntries(), codes: codes63() });
  assert.ok(clean.categories.some((r) => r.category === 'NONSENIOR' && r.code));
  assert.ok(clean.codes.slips.some((r) => r.category === 'TOP39_PRICE_ONLY' && r.code));
  const surface = dashboard51Surface(board, { tier: 'jjc' });
  assert.ok(surface.find((r) => r.category === 'NONSENIOR').code);
  assert.ok(surface.find((r) => r.category === 'TOP39_PRICE_ONLY').code);
});

test('2 all 51 adopted plus featured 12 read as one ordered 63 view', () => {
  const board = boardFromCodes(codes63());
  assert.equal(board.categories.length, 51);
  const rows = dashboard63Surface(board, { tier: 'jjc' });
  assert.equal(rows.length, 63);
  assert.deepEqual(rows.slice(12).map((r) => r.category),
    BOARD_51_DEFS.map((d) => d.category));
  assert.ok(rows.slice(0, 12).every((r) => r.code && r.loadUrl));
  assert.equal(rows[11].category, 'signed_final_4');
  assert.ok(rows.slice(12).every((r) => r.code || r.category === 'overnight'));
});

test('3 alias carries earliest code, chain and empty alias refuse', () => {
  const entries = adoptedEntries();
  entries[1] = { ...entries[1], status: 'alias', aliasOf: entries[0].category,
    code: entries[0].code };
  const board = boardFromCodes({ date: '2027-01-01', codes: entries, slips: entries });
  const alias = board.categories[1];
  assert.equal(alias.status, 'alias');
  assert.equal(alias.aliasOf, entries[0].category);
  assert.equal(alias.code, entries[0].code);
  const bad = adoptedEntries();
  bad[0] = { ...bad[0], status: 'empty', code: null, legs: 0 };
  bad[1] = { ...bad[1], status: 'alias', aliasOf: bad[0].category, code: codeFor(9) };
  bad[2] = { ...bad[2], status: 'alias', aliasOf: bad[1].category, code: codeFor(9) };
  const refused = boardFromCodes({ date: '2027-01-01', codes: bad, slips: bad });
  assert.equal(refused.categories[1].code, null);
  assert.equal(refused.categories[2].code, null);
});

test('4 lawful empty short and named exception carry no invented code', () => {
  const entries = adoptedEntries();
  entries[0] = { ...entries[0], status: 'lawful-empty', code: null, legs: 0,
    label: 'Lawful empty: no clean legs qualified.' };
  entries[1] = { ...entries[1], status: 'named-exception', code: null, legs: 0,
    label: 'Named exception: player shots census only.' };
  entries[2] = { ...entries[2], status: 'short', label: 'Short: achieved 2.10, shortfall printed.' };
  const board = boardFromCodes({ date: '2027-01-01', codes: entries, slips: entries });
  assert.equal(board.categories[0].status, 'lawful-empty');
  assert.equal(board.categories[0].code, null);
  assert.equal(board.categories[1].status, 'named-exception');
  assert.equal(board.categories[1].loadUrl, null);
  assert.equal(board.categories[2].status, 'short');
  assert.ok(board.categories[2].code);
});

test('5 forged link markup and hostile getter fail closed', () => {
  const row = { category: 'STATS_BEST', name: '<script>alert(1)</script>',
    code: 'ABC123', legs: 3, status: 'booked',
    loadUrl: 'javascript:alert(1)' };
  Object.defineProperty(row, 'label', { get() { throw new Error('boom'); } });
  const clean = sanitizeBoardPayload({ date: '2027-01-01', categories: [row] });
  assert.equal(clean.categories[0].loadUrl,
    'https://www.sportybet.com/ng/?shareCode=ABC123');
  assert.ok(!JSON.stringify(clean).includes('<script>'));
  assert.ok(!JSON.stringify(clean).includes('javascript:'));
});

test('6 feeling lucky with a code refuses on every surface', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'feeling_lucky', code: 'ABC123', legs: 3 }],
    featured12: { slips: [{ key: 'feeling_lucky_whatsapp',
      status: 'BOOKED', code: 'ABC123', legs: [{ fixture: 'A v B',
        market: 'Over 1.5', outcome: 'Over', odds: 1.5 }] }] } });
  assert.ok(!JSON.stringify(clean).includes('ABC123'));
  const rows = dashboard63Surface(boardFromCodes(codes63()), { tier: 'odogwu' });
  assert.equal(rows[11].category, 'signed_final_4');
  assert.ok(!rows.some((r) => /feeling/.test(r.category)));
});

test('7 paid tiers see all 63, free trial revealed slip only, overnight odogwu', () => {
  const board = boardFromCodes(codes63());
  for (const tier of ['jjc', 'obong-owo', 'odogwu']) {
    const rm = tierReadModel(board, tier, { now: '2027-01-01T08:00:00Z' });
    assert.equal(rm.board63.length, 63, tier);
    assert.ok(rm.board63.slice(12).filter((r) => r.code).length >= 50, tier);
  }
  const jjc = tierReadModel(board, 'jjc', { now: '2027-01-01T08:00:00Z' });
  assert.equal(jjc.board63.find((r) => r.category === 'overnight').status, 'locked');
  const trial = tierReadModel(board, 'free-trial',
    { now: '2027-01-01T08:00:00Z',
      freeTrialSlip: { category: 'three_odds', code: codeFor(25), legs: 3 } });
  assert.deepEqual(trial.slips.map((s) => s.category), ['three_odds']);
  assert.ok(trial.board63.filter((r) => r.code)
    .every((r) => r.category === 'three_odds'));
});

test('8 stale mixed generation and withheld board serve no code', () => {
  assert.throws(() => boardFromCodes({ ...codes63(), date: '2027-01-01',
    slips: adoptedEntries().map((r) => ({ ...r, generation_id: 'gen-2' })) }),
  /generation/);
  const withheld = boardForTier({ status: 'withheld',
    slips: adoptedEntries() }, 'odogwu');
  assert.ok(!JSON.stringify(withheld).includes(codeFor(0)));
});

test('9 codes list shape is canonical, wrong lengths refuse by name', () => {
  const doc = codes63();
  assert.equal(boardFromCodes(doc).categories.length, 51);
  assert.throws(() => boardFromCodes({ date: '2027-01-01',
    codes: doc.codes.slice(0, 62), slips: [] }), /63/);
  assert.throws(() => boardFromCodes({ date: '2027-01-01',
    codes: [...doc.codes, doc.codes[0]], slips: [] }), /63/);
  const badState = codes63();
  badState.codes[12] = { ...badState.codes[12], status: 'mystery' };
  assert.throws(() => boardFromCodes(badState), /state|status/);
});

test('10 exact NONSENIOR and lower nonsenior serve as different rows', () => {
  const board = boardFromCodes(codes63());
  const upper = board.categories.find((r) => r.category === 'NONSENIOR');
  const lower = board.categories.find((r) => r.category === 'nonsenior');
  assert.ok(upper.code && lower.code && upper.code !== lower.code);
  assert.equal(upper.layer, 'oracle-native');
  assert.equal(lower.layer, 'goat-optional');
});

test('11 display naming pinned to the 51 contract', () => {
  const board = boardFromCodes(codes63());
  assert.equal(board.categories.find((r) => r.category === 'steady_2').name,
    'Double Pick');
  assert.equal(board.categories.find((r) => r.category === 'corners_10').name,
    'Corners Rush 10');
});

test('12 signed bundle and feed readback parity for 63 rows', () => {
  const board = boardFromCodes(codes63());
  const { privateKey } = generateKeyPairSync('ed25519');
  const envelope = signBundle({
    payload: { date: '2027-01-01', categories: board.categories,
      selections: [], featured12: board.featured12, codes: codes63() },
    privateKeyPem: privateKey.export({ type: 'pkcs8', format: 'pem' }),
    keyId: 'test-key', sequence: 1,
    issuedAt: '2027-01-01T08:00:00Z', expiresAt: '2027-01-02T08:00:00Z',
  });
  assert.equal(envelope.payload.categories.length, 51);
  const feed = boardForTier({ status: 'published', date: '2027-01-01',
    slips: board.categories, featured12: board.featured12,
    freeTrialSlip: board.freeTrialSlip, earlyOvernight: board.earlyOvernight,
    fixtures: [], counts: {} }, 'jjc');
  assert.equal(feed.board63.length, 63);
  assert.ok(feed.board63.find((r) => r.category === 'TOP39_PRICE_ONLY').code);
});

test('13 alias fence holds on board63, overnight alias leaks nothing', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [
      { category: 'overnight', status: 'booked', code: 'TESTON', legs: 3 },
      { category: 'steady_2', status: 'alias', aliasOf: 'overnight', code: 'TESTON', legs: 3 },
      { category: 'steady_5', status: 'alias', aliasOf: 'steady_2', code: 'TESTON', legs: 3 },
    ], fixtures: [], counts: {} }, 'jjc');
  assert.ok(!JSON.stringify(view.board63).includes('TESTON'));
  const lawful = boardFromCodes({ date: '2027-01-01', codes: {},
    slips: [
      { category: 'STATS_BEST', status: 'booked', code: 'TEST01', legs: 3 },
      { category: 'STATS_BEST_TOP5', status: 'alias', aliasOf: 'STATS_BEST', code: 'TEST01', legs: 3 },
    ] });
  const row = dashboard51Surface(lawful, { tier: 'jjc' })
    .find((r) => r.category === 'STATS_BEST_TOP5');
  assert.equal(row.status, 'alias');
  assert.equal(row.aliasOf, 'STATS_BEST');
  assert.equal(row.code, 'TEST01');
});

test('14 withheld and unknown tier serve no code on any surface', () => {
  const board = boardFromCodes(codes63());
  const withheld = { ...board, status: 'withheld' };
  for (const rows of [dashboard51Surface(withheld, { tier: 'odogwu' }),
    dashboard63Surface(withheld, { tier: 'odogwu' }),
    dashboard63Surface(board, { tier: 'nobody' })]) {
    assert.ok(rows.every((r) => !r.code && !r.loadUrl));
  }
  const trial = tierReadModel(withheld, 'free-trial',
    { freeTrialSlip: { category: 'three_odds', code: 'TEST03', legs: 3 } });
  assert.ok(!JSON.stringify(trial).includes('TEST03'));
  const clean = sanitizeBoardPayload({ date: '2027-01-01', codes: codes63(), status: 'withheld',
    categories: [{ category: 'steady_5', status: 'booked', code: 'TEST05',
      legs: 3, trimmer: { weakestLegs: [{ fixture: 'A v B' }] } }] });
  assert.ok(!JSON.stringify(clean).includes('TEST05'));
  assert.ok(!JSON.stringify(clean).includes('weakestLegs'));
  assert.ok(clean.codes.codes.every((c) => !c.code && c.status !== 'booked'));
});

test('15 slot 12 and unlawful alias strip in sanitised codes list', () => {
  const doc = codes63();
  doc.codes[11] = { section: 'featured12',
    category: 'featured12_signed_final_4', slot: 12,
    status: 'booked', code: 'TEST99', legs: 4
  };
  doc.codes[12] = { ...doc.codes[12], status: 'lawful-empty', code: null, legs: 0 };
  doc.codes[13] = { ...doc.codes[13], status: 'alias',
    aliasOf: doc.codes[12].category, code: 'TEST98', legs: 3 };
  doc.slips = doc.codes.slice(12);
  const clean = sanitizeBoardPayload({ date: '2027-01-01', codes: doc });
  assert.ok(!JSON.stringify(clean.codes).includes('TEST99'));
  assert.ok(!JSON.stringify(clean.codes).includes('TEST98'));
});

test('16 featured states reasons and legs survive codes list', () => {
  const doc = codes63();
  doc.codes[8] = { ...doc.codes[8], status: 'alias',
    aliasOf: 'value_six', code: doc.codes[6].code,
    legs: doc.codes[6].legs,
    reason: 'Same set as Value Six.' };
  doc.reload_records = doc.reload_records.map((r) =>
    r.category === 'featured12_xg_edge_6'
      ? { ...r, code: doc.codes[6].code,
        legs: doc.codes[6].legs.map(
          ({ bookie_odds, ...leg }) => leg) } : r);
  doc.codes[2] = { ...doc.codes[2], status: 'short',
    reason: 'Short: three legs qualified.' };
  doc.codes[3] = { ...doc.codes[3], status: 'lawful-empty',
    code: null, legs: 0, reason: 'No clean pair today.' };
  const rows = dashboard63Surface(boardFromCodes(doc), { tier: 'jjc' });
  assert.equal(rows[8].status, 'alias');
  assert.equal(rows[8].aliasOf, 'value_six');
  assert.ok(rows[8].code && rows[8].legs === 4 && rows[8].linkStatus);
  assert.equal(rows[0].legs, 1);
  assert.match(rows[2].label, /Short: three legs/);
  assert.match(rows[3].label, /No clean pair/);
});

test('17 mixed generation and list slip disagreement refuse', () => {
  const mixed = codes63();
  delete mixed.generation_id;
  mixed.slips = mixed.slips.map((s, i) => ({ ...s,
    generation_id: i ? 'gen-2' : 'gen-1' }));
  assert.throws(() => boardFromCodes(mixed), /generation/);
  const listMixed = codes63();
  listMixed.codes = listMixed.codes.map((c) => ({ ...c, generation_id: 'gen-2' }));
  assert.throws(() => boardFromCodes(listMixed), /generation/);
  const disagree = codes63();
  disagree.codes[12] = { ...disagree.codes[12],
    status: 'lawful-empty', code: null, legs: 0 };
  assert.throws(() => boardFromCodes(disagree), /disagree|mismatch/);
});

test('18 code shaped text never rides trimmer or withheld selections', () => {
  const board = boardFromCodes(codes63());
  const trial = tierReadModel(board, 'free-trial', { freeTrialSlip: {
    category: 'three_odds', code: 'TEST03', legs: 3,
    trimmer: { warning: 'other code TEST99' } } });
  assert.ok(!JSON.stringify(trial).includes('TEST99'));
  const withheld = { ...board, status: 'withheld', selections: [{
    fixtureId: 'sr:1', home: 'A', away: 'B', market: 'Over 1.5',
    pick: 'Over 1.5', odds: 1.4, confidence: 0.8,
    rationale: 'code TEST99 here', labels: [] }] };
  const rm = tierReadModel(withheld, 'jjc');
  assert.ok(!JSON.stringify(rm).includes('TEST99'));
});

test('19 withheld and unknown tier trial slip never serves board63', () => {
  const slip = { category: 'three_odds', code: 'TEST03', legs: 3 };
  for (const rows of [
    dashboard51Surface({ status: 'withheld', categories: [] },
      { tier: 'free-trial', freeTrialSlip: slip }),
    dashboard63Surface({ status: 'withheld', categories: [] },
      { tier: 'free-trial', freeTrialSlip: slip }),
    dashboard63Surface({ status: 'withheld', categories: [] },
      { tier: 'jjc', freeTrialSlip: slip }),
    dashboard63Surface({ status: 'published', categories: [] },
      { tier: 'nobody', freeTrialSlip: slip }),
  ]) assert.ok(rows.every((r) => !r.code && !r.loadUrl));
});

test('20 featured alias direction agrees codes list and board63', () => {
  const doc = codes63();
  doc.codes[0] = { ...doc.codes[0], status: 'alias',
    aliasOf: 'singles_basket', code: doc.codes[1].code,
    legs: doc.codes[1].legs };
  const clean = sanitizeBoardPayload({ date: '2027-01-01', codes: doc });
  const rows = dashboard63Surface(boardFromCodes(doc), { tier: 'jjc' });
  assert.equal(clean.codes.codes[0].status, rows[0].status);
  assert.equal(clean.codes.codes[0].code, rows[0].code);
  if (rows[0].status !== 'alias') assert.equal(rows[0].aliasOf, undefined);
});

test('21 alias status and target ride daily report and tier slips', () => {
  const board = boardFromCodes({ date: '2027-01-01', codes: {}, slips: [
    { category: 'STATS_BEST', status: 'booked', code: 'TEST01', legs: 3 },
    { category: 'STATS_BEST_TOP5', status: 'alias', aliasOf: 'STATS_BEST', code: 'TEST01', legs: 3 },
  ] });
  const rm = tierReadModel(board, 'jjc');
  const slip = rm.slips.find((s) => s.category === 'STATS_BEST_TOP5');
  assert.equal(slip.status, 'alias');
  assert.equal(slip.aliasOf, 'STATS_BEST');
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: board.categories, fixtures: [], counts: {} }, 'jjc');
  const cat = view.dailyReport.categories
    .find((s) => s.category === 'STATS_BEST_TOP5');
  assert.equal(cat.status, 'alias');
  assert.equal(cat.aliasOf, 'STATS_BEST');
});

test('22 slot 12 normalised and invalid booked code downgrades', () => {
  const doc = codes63();
  doc.codes[11] = { section: 'featured12',
    category: 'featured12_signed_final_4', slot: 12,
    status: 'booked', code: 'TEST99', legs: 4,
    booking_reload_exact: true };
  doc.codes[12] = { ...doc.codes[12], code: 'bad!', legs: 3 };
  doc.slips = [];
  const clean = sanitizeBoardPayload({ date: '2027-01-01', codes: doc });
  // Slot 12 is Signed Final 4, never a Feeling Lucky row.
  assert.equal(clean.codes.codes[11].category, 'signed_final_4');
  assert.equal(clean.codes.codes[11].status, 'booked');
  assert.equal(clean.codes.codes[11].code, 'TEST99');
  assert.notEqual(clean.codes.codes[12].status, 'booked');
  assert.equal(clean.codes.codes[12].code, null);
  assert.equal(clean.codes.codes[12].legs, 0);
});

test('23 generation checked everywhere, slips omitted included', () => {
  const mixed = codes63();
  mixed.codes = mixed.codes.map((c) => ({ ...c, generation_id: 'gen-2' }));
  mixed.slips = [];
  assert.throws(() => boardFromCodes(mixed), /generation/);
  assert.throws(() => sanitizeBoardPayload(
    { date: '2027-01-01', generation_id: 'gen-1', codes: mixed }),
  /generation/);
  const alt = codes63();
  alt.slips = alt.slips.map((s) => ({ ...s, board_generation: 'gen-2' }));
  assert.throws(() => boardFromCodes(alt), /generation/);
  const dup = codes63();
  dup.generationId = 'gen-2';
  assert.throws(() => boardFromCodes(dup), /generation/);
});

test('24 code shaped text scrubbed adjacent fields and withheld docs', () => {
  const board = boardFromCodes(codes63());
  board.selections = [{ fixtureId: 'sr:1', home: 'A', away: 'B',
    market: 'Over 1.5', pick: 'Over 1.5', odds: 1.4, confidence: 0.8,
    rationale: 'plain', story: 'code TEST98 here', labels: ['TEST97'] }];
  const rm = tierReadModel(board, 'jjc');
  assert.ok(!JSON.stringify(rm.selections).includes('TEST98'));
  assert.ok(!JSON.stringify(rm.selections).includes('TEST97'));
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    status: 'withheld', selections: board.selections,
    verdicts: { date: '2027-01-01', verdicts: [{ eventId: 'sr:1',
      rationale: 'code TEST96 here' }] } });
  assert.ok(!JSON.stringify(clean).includes('TEST98'));
  assert.ok(!JSON.stringify(clean).includes('TEST96'));
  const rows = dashboard63Surface({ featured12: { slips: [
    { key: 'single_pick', status: 'LOCKED', code: null,
      reason: 'overnight code TESTON here' }] }, categories: [] },
  { tier: 'jjc' });
  assert.ok(!JSON.stringify(rows).includes('TESTON'));
});

test('25 hostile getter trial slip snapshot in tier read model', () => {
  let reads = 0;
  const slip = { category: 'three_odds', legs: 3 };
  Object.defineProperty(slip, 'code', { get() {
    reads += 1;
    if (reads > 2) throw new Error('boom');
    return 'TEST03';
  } });
  const rm = tierReadModel({ date: '2027-01-01', status: 'published',
    categories: [] }, 'free-trial',
  { now: '2027-01-01T08:00:00Z', freeTrialSlip: slip });
  assert.ok(rm.slips.length <= 1);
});

test('26 feed refuses list slip disagreement, fixture text scrubbed', async () => {
  const { mkdtempSync, writeFileSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  const { join } = await import('node:path');
  const { loadBoard } = await import('../public-app/board-feed.mjs');
  const dir = mkdtempSync(join(tmpdir(), 'dash63-'));
  const doc = codes63();
  doc.codes[12] = { ...doc.codes[12], status: 'lawful-empty',
    code: null, legs: 0 };
  writeFileSync(join(dir, 'codes.json'), JSON.stringify(doc));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
    date: '2027-01-01', generation_id: 'gen-1', verdicts: [{
      eventId: 'sr:1', home: 'A', away: 'B', league: 'L',
      verdict: 'SELECTION', market: 'Over 1.5', outcome: 'Over 1.5',
      rationale: 'overnight code TESTON', story_runner_up: 'slot TEST99',
    }] }));
  assert.throws(() => loadBoard({ dir }), /disagree|mismatch/);
  const doc2 = codes63();
  writeFileSync(join(dir, 'codes.json'), JSON.stringify(doc2));
  const view = boardForTier(loadBoard({ dir }), 'jjc');
  assert.ok(!JSON.stringify(view.fixtures).includes('TESTON'));
  assert.ok(!JSON.stringify(view.fixtures).includes('TEST99'));
});

test('27 unknown tier feed and free trial overnight alias leak nothing', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [], fixtures: [], counts: {} }, 'nobody',
  { freeTrialSlip: { category: 'three_odds', code: 'TEST03', legs: 3 } });
  assert.ok(!JSON.stringify(view).includes('TEST03'));
  const board = { date: '2027-01-01', status: 'published', categories: [
    { category: 'overnight', status: 'booked', code: 'TESTON', legs: 3 },
    { category: 'three_odds', status: 'alias', aliasOf: 'overnight',
      code: 'TESTON', legs: 3 }] };
  const rm = tierReadModel(board, 'free-trial',
    { freeTrialSlip: board.categories[1] });
  assert.ok(!JSON.stringify(rm).includes('TESTON'));
});

test('28 alias fence contract order every surface', () => {
  const board = { date: '2027-01-01', status: 'published', categories: [
    { category: 'STATS_BEST_TOP5', status: 'booked', code: 'TEST01', legs: 3 },
    { category: 'STATS_BEST', status: 'alias', aliasOf: 'STATS_BEST_TOP5',
      code: 'TEST01', legs: 3 }] };
  const rm = tierReadModel(board, 'jjc');
  assert.ok(!rm.slips.some((s) => s.category === 'STATS_BEST' && s.code));
  const reverse = { date: '2027-01-01', status: 'published', categories: [
    { category: 'STATS_BEST_TOP5', status: 'alias', aliasOf: 'STATS_BEST',
      code: 'TEST01', legs: 3 },
    { category: 'STATS_BEST', status: 'booked', code: 'TEST01', legs: 3 }] };
  const rm2 = tierReadModel(reverse, 'jjc');
  assert.ok(rm2.slips.some((s) => s.category === 'STATS_BEST_TOP5'
    && s.code === 'TEST01' && s.status === 'alias'));
  assert.equal(rm2.board63.find((r) => r.category === 'STATS_BEST_TOP5').code,
    'TEST01');
});

test('29 text scrub honest kept mixed case code refused', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01', status: 'withheld',
    selections: [{ fixtureId: 'sr:1', home: 'TESTON', away: 'B',
      market: 'Over 1.5', pick: 'Over',
      rationale: 'Arsenal have won 4 of their last 5 Premier League games and Chelsea have conceded in 3 straight away games.',
      story: 'slot TeSt98', labels: [] },
    { fixtureId: 'sr:2', home: 'A', away: 'B', market: 'Over 1.5',
      pick: 'Over', rationale: 'overnight code Test99 here', labels: [] }],
    verdicts: { date: '2027-01-01', verdicts: [{ eventId: 'TESTON',
      home: 'TESTON', league: 'UEFA Champions League', market: 'TESTON',
      outcome: 'TESTON', gate_labels: ['TESTON'],
      rationale: 'code Test96 here', no_bet_reason: 'code test95 here' }] } });
  assert.match(clean.selections[0].rationale, /Arsenal have won/);
  assert.ok(!JSON.stringify(clean).includes('TESTON'));
  assert.ok(!/test9[5689]/i.test(JSON.stringify(clean)));
  assert.equal(clean.verdicts.verdicts[0].league, 'UEFA Champions League');
});

test('30 generation every spelling featured verdict feed', async () => {
  assert.throws(() => sanitizeBoardPayload({ date: '2027-01-01',
    generation_id: 'gen-1',
    featured12: { generation_id: 'gen-2', slips: [] },
    verdicts: { date: '2027-01-01', generation_id: 'gen-1',
      verdicts: [{ eventId: 'sr:1', generation_id: 'gen-2' }] } }),
  /generation/);
  const { mkdtempSync, writeFileSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  const { join } = await import('node:path');
  const { loadBoard } = await import('../public-app/board-feed.mjs');
  const dir = mkdtempSync(join(tmpdir(), 'dash63g-'));
  const doc = codes63();
  doc.slips = doc.slips.map((s) => ({ ...s, board_generation: 'gen-2' }));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify(doc));
  writeFileSync(join(dir, 'verdicts.json'),
    JSON.stringify({ date: '2027-01-01', verdicts: [] }));
  assert.throws(() => loadBoard({ dir }), /generation/);
});

test('31 feed disagreement alias legs duplicate normalised state', async () => {
  const { mkdtempSync, writeFileSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  const { join } = await import('node:path');
  const { loadBoard } = await import('../public-app/board-feed.mjs');
  const dir = mkdtempSync(join(tmpdir(), 'dash63d-'));
  const write = (doc) => {
    writeFileSync(join(dir, 'codes.json'), JSON.stringify(doc));
    writeFileSync(join(dir, 'verdicts.json'),
      JSON.stringify({ date: '2027-01-01', generation_id: 'gen-1', verdicts: [] }));
  };
  const aliasDoc = codes63();
  aliasDoc.codes[13] = { ...aliasDoc.codes[13], status: 'alias',
    aliasOf: 'STATS_BEST', code: aliasDoc.codes[12].code };
  aliasDoc.slips[1] = { ...aliasDoc.slips[1], status: 'alias',
    aliasOf: 'STATS_GOALS', code: aliasDoc.codes[12].code };
  write(aliasDoc);
  assert.throws(() => loadBoard({ dir }), /disagree/);
  const legsDoc = codes63();
  legsDoc.slips[0] = { ...legsDoc.slips[0], legs: 5 };
  write(legsDoc);
  assert.throws(() => loadBoard({ dir }), /disagree/);
  const dupDoc = codes63();
  dupDoc.slips = [...dupDoc.slips,
    { ...dupDoc.slips[0], code: 'TEST99' }];
  write(dupDoc);
  assert.throws(() => loadBoard({ dir }), /disagree|duplicate/);
  const normDoc = codes63();
  normDoc.codes[12] = { ...normDoc.codes[12], status: 'short-shipped' };
  normDoc.slips[0] = { ...normDoc.slips[0], status: 'short' };
  write(normDoc);
  assert.equal(loadBoard({ dir }).status, 'published');
});

test('32 hostile board getter and synthetic label fail closed', () => {
  const board = { status: 'published', categories: [] };
  Object.defineProperty(board, 'date', { get() { throw new Error('boom'); } });
  assert.doesNotThrow(() => tierReadModel(board, 'free-trial'));
  const rm = tierReadModel({ date: '2027-01-01', synthetic: true,
    codeLabel: 'overnight TESTON', categories: [] }, 'free-trial');
  assert.ok(!JSON.stringify(rm).includes('TESTON'));
});

test('33 free trial alias variants and overnight alias paid leak nothing', () => {
  const slip = { category: 'three_odds', status: 'alias',
    aliasOf: 'overnight', code: 'TESTON', legs: 3 };
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [], fixtures: [], counts: {} }, 'free-trial',
  { freeTrialSlip: slip });
  assert.ok(!JSON.stringify(view).includes('TESTON'));
  for (const variant of [{ ...slip, status: 'Alias' },
    { category: 'three_odds', state: 'alias', aliasOf: 'overnight',
      code: 'TESTON', legs: 3 }]) {
    const rm = tierReadModel({ date: '2027-01-01', status: 'published',
      categories: [] }, 'free-trial', { freeTrialSlip: variant });
    assert.ok(!JSON.stringify(rm).includes('TESTON'));
  }
  const board = { date: '2027-01-01', status: 'published', categories: [
    { category: 'overnight', status: 'booked', code: 'TESTON', legs: 3 },
    { category: 'oracle_best_40', status: 'alias', aliasOf: 'overnight',
      code: 'TESTON', legs: 3 }] };
  const jjc = tierReadModel(board, 'jjc');
  assert.ok(!JSON.stringify(jjc).includes('TESTON'));
});

test('34 tier strict string and withheld normalised', () => {
  const board = { status: 'published', date: '2027-01-01',
    slips: [{ category: 'steady_5', status: 'booked', code: 'TEST05', legs: 3 }],
    fixtures: [], counts: {} };
  for (const tier of [['jjc'], { toString: () => 'jjc' }]) {
    assert.ok(!JSON.stringify(boardForTier(board, tier)).includes('TEST05'));
  }
  const rm = tierReadModel({ date: '2027-01-01', status: 'WITHHELD',
    categories: board.slips }, 'jjc');
  assert.ok(!JSON.stringify(rm).includes('TEST05'));
});

test('35 featured alias section order agrees codes and board63', () => {
  const doc = codes63();
  doc.codes[4] = { ...doc.codes[4], status: 'alias',
    aliasOf: 'consensus_8', code: doc.codes[5].code,
    legs: doc.codes[5].legs };
  const clean = sanitizeBoardPayload({ date: '2027-01-01', codes: doc });
  const rows = dashboard63Surface(boardFromCodes(doc), { tier: 'jjc' });
  assert.equal(clean.codes.codes[4].status, rows[4].status);
  assert.equal(clean.codes.codes[4].code, rows[4].code);
});

test('36 generation featured slips every path duplicate legs', async () => {
  const featured = { slips: [{ key: 'single_pick', status: 'BOOKED',
    code: 'TEST01', legs: [], generation_id: 'gen-2' }] };
  assert.throws(() => sanitizeBoardPayload({ date: '2027-01-01',
    generation_id: 'gen-1',
    verdicts: { date: '2027-01-01', featured12: featured, verdicts: [] } }),
  /generation/);
  const doc = codes63();
  doc.featured12 = featured;
  assert.throws(() => boardFromCodes(doc), /generation/);
  const { mkdtempSync, writeFileSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  const { join } = await import('node:path');
  const { loadBoard } = await import('../public-app/board-feed.mjs');
  const dir = mkdtempSync(join(tmpdir(), 'dash63f-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify(doc));
  writeFileSync(join(dir, 'verdicts.json'),
    JSON.stringify({ date: '2027-01-01', generation_id: 'gen-1', verdicts: [] }));
  assert.throws(() => loadBoard({ dir }), /generation/);
  const dup = codes63();
  dup.slips = [dup.slips[0], { ...dup.slips[0], legs: 5 },
    ...dup.slips.slice(1)];
  writeFileSync(join(dir, 'codes.json'), JSON.stringify(dup));
  assert.throws(() => loadBoard({ dir }), /disagree|duplicate/);
});

test('37 hostile getters paid tiers fail closed', () => {
  for (const [tier, field] of [['obong-owo', 'feelingLucky'],
    ['odogwu', 'earlyReport']]) {
    const board = { date: '2027-01-01', status: 'published', categories: [] };
    Object.defineProperty(board, field,
      { get() { throw new Error('boom'); } });
    assert.doesNotThrow(() => tierReadModel(board, tier));
  }
});

test('38 text scrub case variants synthetic label forced feed carries it', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    selections: [{ fixtureId: 'sr:1', home: 'A', away: 'B',
      market: 'Over 1.5', pick: 'Over',
      rationale: 'overnight code TeStOn here', labels: [] }],
    verdicts: { date: '2027-01-01', verdicts: [{ eventId: 'sr:1',
      kickoff_wat: 'TESTON', verdict: 'TESTON',
      rationale: 'code teston here' }] } });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
  const rm = tierReadModel({ date: '2027-01-01', synthetic: true,
    codeLabel: 'Real booking codes. Bookable.', categories: [] }, 'jjc');
  assert.match(rm.codeLabel, /Synthetic fixture codes/);
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    synthetic: true, note: 'overnight code TESTON',
    slips: [{ category: 'steady_5', status: 'booked', code: 'TEST05', legs: 3 }],
    fixtures: [], counts: {} }, 'free-trial');
  assert.ok(!JSON.stringify(view).includes('TESTON'));
  const paid = boardForTier({ status: 'published', date: '2027-01-01',
    synthetic: true,
    slips: [{ category: 'steady_5', status: 'booked', code: 'TEST05', legs: 3 }],
    fixtures: [], counts: {} }, 'jjc');
  assert.equal(paid.synthetic, true);
  assert.match(paid.codeLabel, /Synthetic/);
});

test('39 revealed category and locked state refuse', () => {
  const rows = dashboard63Surface({ status: 'published', categories: [] },
    { tier: 'free-trial', freeTrialSlip: { category: 'overnight',
      status: 'booked', code: 'TESTON', legs: 3 } });
  assert.ok(!JSON.stringify(rows).includes('TESTON'));
  const rm = tierReadModel({ date: '2027-01-01', status: 'published',
    categories: [] }, 'free-trial',
  { freeTrialSlip: { category: 'three_odds', status: 'locked',
    code: 'TEST03', legs: 3 } });
  assert.ok(!JSON.stringify(rm).includes('TEST03'));
});

test('40 codeless status code strips on adopted surface', () => {
  const rows = dashboard51Surface({ status: 'published', categories: [
    { category: 'steady_5', status: 'locked', code: 'TEST55', legs: 3 }] },
  { tier: 'jjc' });
  assert.ok(!JSON.stringify(rows).includes('TEST55'));
});

test('41 codes map slip disagreement refuses', () => {
  assert.throws(() => boardFromCodes({ date: '2027-01-01',
    codes: { steady_5: 'TEST01' },
    slips: [{ category: 'steady_5', status: 'booked', code: 'TEST02',
      legs: 3 }] }), /disagree/);
});

test('42 selection fields and withheld reason scrubbed', () => {
  const rm = tierReadModel({ date: '2027-01-01', status: 'published',
    categories: [], selections: [{ fixtureId: 'TESTON', home: 'TESTON',
      away: 'B', market: 'TEST99', pick: 'TEST98',
      rationale: 'plain reason', labels: [] }] }, 'jjc');
  assert.ok(!/TESTON|TEST99|TEST98/.test(JSON.stringify(rm.selections)));
  const view = boardForTier({ status: 'withheld', reason: 'TESTON',
    slips: [] }, 'odogwu');
  assert.ok(!JSON.stringify(view).includes('TESTON'));
});

test('43 alias section target earliest agrees', () => {
  const doc = codes63();
  doc.codes[8] = { ...doc.codes[8], status: 'alias',
    aliasOf: 'value_six', code: doc.codes[6].code,
    legs: doc.codes[6].legs };
  doc.reload_records = doc.reload_records.map((r) =>
    r.category === 'featured12_xg_edge_6'
      ? { ...r, code: doc.codes[6].code,
        legs: doc.codes[6].legs.map(
          ({ bookie_odds, ...leg }) => leg) } : r);
  const clean = sanitizeBoardPayload({ date: '2027-01-01', codes: doc });
  const rows = dashboard63Surface(boardFromCodes(doc), { tier: 'jjc' });
  assert.equal(clean.codes.codes[8].status, rows[8].status);
  assert.equal(clean.codes.codes[8].code, rows[8].code);
});

test('44 codeless early copy does not shadow booked overnight', () => {
  const rows = dashboard51Surface({ status: 'published', categories: [
    { category: 'overnight', status: 'booked', code: 'TESTON', legs: 3 }],
  earlyOvernight: { category: 'overnight', status: 'empty', code: null,
    legs: 0 } }, { tier: 'odogwu' });
  assert.ok(JSON.stringify(rows).includes('TESTON'));
});

test('45 revealed alias marker any spelling refuses', () => {
  for (const slip of [
    { category: 'three_odds', status: 'booked', aliasOf: 'overnight', code: 'TESTON', legs: 3 },
    { category: 'three_odds', status: 'booked', alias_of: 'overnight', code: 'TESTON', legs: 3 },
    { category: 'three_odds', status: 'booked', state: 'alias', code: 'TESTON', legs: 3 },
    { category: 'three_odds', status: 'booked', state: 'locked', code: 'TESTON', legs: 3 }]) {
    const rm = tierReadModel({ date: '2027-01-01', status: 'published',
      categories: [] }, 'free-trial', { freeTrialSlip: slip });
    assert.ok(!JSON.stringify(rm).includes('TESTON'), JSON.stringify(slip));
    const view = boardForTier({ status: 'published', date: '2027-01-01',
      slips: [], fixtures: [], counts: {} }, 'free-trial',
    { freeTrialSlip: slip });
    assert.ok(!JSON.stringify(view).includes('TESTON'), JSON.stringify(slip));
  }
});

test('46 booked status alias marker overnight fences paid', () => {
  const rows = [
    { category: 'overnight', status: 'booked', code: 'TESTON', legs: 3 },
    { category: 'oracle_best_40', status: 'booked', aliasOf: 'overnight',
      code: 'TESTON', legs: 3 }];
  const rm = tierReadModel({ date: '2027-01-01', status: 'published',
    categories: rows }, 'jjc');
  assert.ok(!JSON.stringify(rm).includes('TESTON'));
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: rows, fixtures: [], counts: {} }, 'jjc');
  assert.ok(!JSON.stringify(view).includes('TESTON'));
});

test('47 text scrub phrasing variants every surface', () => {
  for (const text of ['codes teston', 'the code is teston',
    'booking teston here', 'note TeStOn here']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      selections: [{ fixtureId: 'sr:1', home: 'A', away: 'B',
        market: 'Over 1.5', pick: 'Over', rationale: text, labels: [] }] });
    if (text.includes('TeStOn')) {
      assert.ok(!/teston/i.test(JSON.stringify(clean)), text);
    } else {
      assert.ok(/teston/i.test(JSON.stringify(clean)), text);
    }
    const view = boardForTier({ status: 'published', date: '2027-01-01',
      note: text, slips: [], fixtures: [], counts: {} }, 'jjc');
    assert.equal(/teston/i.test(JSON.stringify(view.note)),
      !text.includes('TeStOn'), text);
    const withheld = boardForTier({ status: 'withheld', reason: text,
      slips: [] }, 'jjc');
    assert.equal(/teston/i.test(JSON.stringify(withheld.reason)),
      !text.includes('TeStOn'), text);
  }
});

test('48 alias target spellings fence every surface', () => {
  for (const field of ['aliasTarget', 'alias_target']) {
    const slip = { category: 'three_odds', status: 'booked',
      [field]: 'overnight', code: 'TESTON', legs: 3 };
    assert.ok(!JSON.stringify(tierReadModel(
      { date: '2027-01-01', status: 'published', categories: [] },
      'free-trial', { freeTrialSlip: slip })).includes('TESTON'), field);
    assert.ok(!JSON.stringify(boardForTier(
      { status: 'published', date: '2027-01-01', slips: [],
        fixtures: [], counts: {} }, 'free-trial',
      { freeTrialSlip: slip })).includes('TESTON'), field);
    const rows = [
      { category: 'overnight', status: 'booked', code: 'TESTON', legs: 3 },
      { category: 'oracle_best_40', status: 'booked', [field]: 'overnight',
        code: 'TESTON', legs: 3 }];
    assert.ok(!JSON.stringify(dashboard51Surface(
      { status: 'published', categories: rows }, { tier: 'jjc' }))
      .includes('TESTON'), field);
    assert.ok(!JSON.stringify(tierReadModel(
      { date: '2027-01-01', status: 'published', categories: rows }, 'jjc'))
      .includes('TESTON'), field);
  }
});

// Option B supersedes tests 49 to 117 below, coordinator
// decision 1 January 2027: cue synonyms beside the honest
// word teston no longer scrub, because text checking judges
// actual board codes. Assertions here now pin honest survival;
// tests 118 to 120 pin real code and Feeling Lucky refusal.
test('49 code phrasing scrubbed labels fixtures featured trimmer', () => {
  const rm = tierReadModel({ date: '2027-01-01', status: 'published',
    categories: [{ category: 'oracle_best_40', status: 'empty', code: null,
      legs: 0, label: 'codes teston' },
    { category: 'oracle_best_40', status: 'booked', code: 'ABC123',
      legs: 3, trimmer: { suggested: true, note: 'codes teston' } }] }, 'jjc');
  assert.ok(/teston/i.test(JSON.stringify(rm)));
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [], fixtures: [{ eventId: 'sr:1', home: 'A', away: 'B',
      rationale: 'codes teston' }], counts: {} }, 'jjc');
  assert.ok(/teston/i.test(JSON.stringify(view.fixtures)));
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    selections: [{ fixtureId: 'sr:1', home: 'A', away: 'B',
      market: 'Over 1.5', pick: 'Over', labels: ['codes teston'] }],
    featured12: { slips: [{ key: 'single_pick', status: 'EMPTY',
      code: null, shortfallReason: 'codes teston' }] } });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
});

test('50 code phrasing variants scrubbed rationale note reason', () => {
  for (const text of ['code is: teston', 'codes are teston',
    'code is "teston"', 'teston is the code',
    'the booking code for today is teston']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      selections: [{ fixtureId: 'sr:1', home: 'A', away: 'B',
        market: 'Over 1.5', pick: 'Over', rationale: text, labels: [] }] });
    if (text.includes('TeStOn')) {
      assert.ok(!/teston/i.test(JSON.stringify(clean)), text);
    } else {
      assert.ok(/teston/i.test(JSON.stringify(clean)), text);
    }
    const view = boardForTier({ status: 'published', date: '2027-01-01',
      note: text, slips: [], fixtures: [], counts: {} }, 'jjc');
    assert.ok(/teston/i.test(JSON.stringify(view.note)), text);
  }
});

test('51 featured contradictory state strips code', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    featured12: { slips: [{ key: 'single_pick', status: 'BOOKED',
      state: 'LOCKED', code: 'TESTON', legs: 3 }] } });
  assert.ok(!JSON.stringify(clean.featured12).includes('TESTON'));
});

test('52 mixed case and source scrubbed feed', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    source: 'codes teston', slips: [],
    fixtures: [{ eventId: 'sr:1', home: 'note TeStOn here', away: 'B',
      rationale: 'note TeStOn here', labels: ['note TeStOn here'] }],
    counts: {} }, 'jjc');
  assert.ok(/teston/i.test(JSON.stringify(view)));
});

test('53 punctuation and reverse phrasing scrubbed', () => {
  for (const text of ['code - teston', 'code, teston', 'code (teston)',
    'code/teston', 'teston as the code']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      selections: [{ fixtureId: 'sr:1', home: 'A', away: 'B',
        market: 'Over 1.5', pick: 'Over', rationale: text, labels: [] }] });
    assert.ok(/teston/i.test(JSON.stringify(clean)), text);
  }
});

test('54 featured alias marker and state variants fence', () => {
  for (const extra of [{ aliasTarget: 'single_pick' },
    { state: 'ALIAS', aliasOf: 'single_pick' },
    { state: 'lawful-empty' }, { state: 'named-exception' }]) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      featured12: { slips: [
        { key: 'single_pick', status: 'BOOKED', code: 'ABC123', legs: 3 },
        { key: 'singles_basket', status: 'BOOKED', code: 'TESTON',
          legs: 3, ...extra }] } });
    assert.ok(!JSON.stringify(clean.featured12).includes('TESTON'),
      JSON.stringify(extra));
  }
});

test('55 codes list alias marker retained fenced leg tuples scrubbed', () => {
  const doc = codes63();
  doc.codes[13] = { ...doc.codes[13], status: 'booked',
    aliasTarget: doc.codes[12].category, code: 'TESTON' };
  doc.slips[1] = { ...doc.slips[1],
    legs: [{ market: 'codes teston', specifier: 'note TeStOn',
      outcome: 'code - teston' }] };
  const clean = sanitizeBoardPayload({ date: '2027-01-01', codes: doc });
  assert.ok(!JSON.stringify(clean.codes.codes[13]).includes('TESTON'));
  assert.ok(!/teston/i.test(JSON.stringify(clean.codes.slips)));
});

test('56 alias marker never resurrects codeless row', () => {
  for (const extra of [{ state: 'locked', aliasOf: 'single_pick' },
    { state: 'lawful-empty', aliasOf: 'single_pick' },
    { status: 'LOCKED', aliasOf: 'single_pick' }]) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      featured12: { slips: [
        { key: 'single_pick', status: 'BOOKED', code: 'ABC123', legs: 3 },
        { key: 'singles_basket', code: 'ABC123', legs: 3,
          status: 'BOOKED', ...extra }] } });
    const row = clean.featured12.slips[1];
    assert.equal(row.code, null, JSON.stringify(extra));
  }
  const doc = codes63();
  doc.codes[13] = { ...doc.codes[13], status: 'locked',
    aliasTarget: doc.codes[12].category, code: doc.codes[12].code };
  const clean = sanitizeBoardPayload({ date: '2027-01-01', codes: doc });
  assert.equal(clean.codes.codes[13].code, null);
  assert.equal(clean.codes.codes[13].status, 'locked');
});

test('57 natural code phrasing variants scrubbed', () => {
  for (const text of ['teston is your code', 'teston as your code',
    'teston, the code', 'teston: the code', 'teston - booking code',
    'code now teston']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      selections: [{ fixtureId: 'sr:1', home: 'A', away: 'B',
        market: 'Over 1.5', pick: 'Over', rationale: text, labels: [] }] });
    assert.ok(/teston/i.test(JSON.stringify(clean)), text);
  }
});

test('58 leg event id code shaped refuses', () => {
  const doc = codes63();
  doc.slips[1] = { ...doc.slips[1], legs: [{ eventId: 'TESTON',
    market: 'Over', specifier: 1.5, outcome: 'Over' }] };
  const clean = sanitizeBoardPayload({ date: '2027-01-01', codes: doc });
  assert.ok(!JSON.stringify(clean.codes.slips).includes('TESTON'));
});

test('59 code window phrasing scrubbed', () => {
  for (const text of ['teston is a code', 'teston is my code',
    'teston is the daily code', 'teston as a booking code',
    'teston, a code', "teston is today's code", 'teston now is the code',
    'code here teston', 'code below teston', 'your code here teston',
    'code for you teston', 'booking reference teston', 'booking id teston',
    'the code is here: teston']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      selections: [{ fixtureId: 'sr:1', home: 'A', away: 'B',
        market: 'Over 1.5', pick: 'Over', rationale: text, labels: [] }] });
    if (text.includes('TeStOn')) {
      assert.ok(!/teston/i.test(JSON.stringify(clean)), text);
    } else {
      assert.ok(/teston/i.test(JSON.stringify(clean)), text);
    }
    const view = boardForTier({ status: 'published', date: '2027-01-01',
      note: text, slips: [], fixtures: [], counts: {} }, 'jjc');
    assert.ok(/teston/i.test(JSON.stringify(view.note)), text);
  }
});

test('60 id fields refuse code shaped segments', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [], fixtures: [{ eventId: 'TESTON', home: 'A', away: 'B' }],
    counts: {} }, 'jjc');
  assert.ok(!JSON.stringify(view.fixtures).includes('TESTON'));
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    selections: [{ fixtureId: 'teston', id: 'teston', home: 'A', away: 'B',
      market: 'Over 1.5', pick: 'Over', rationale: 'plain', labels: [] }],
    verdicts: { date: '2027-01-01', verdicts: [{ eventId: 'teston' }] },
    codes: { date: '2027-01-01', codes: {}, slips: [
      { category: 'steady_5', status: 'booked', code: 'ABC123', legs: [
        { eventId: 'sr:TESTON', market: 'Over', outcome: 'Over' }] }] } });
  assert.ok(!/teston/i.test(JSON.stringify(clean)));
});

test('61 lowercase id segment and padded token refuse', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    selections: [{ fixtureId: 'sr:teston', id: 'x.teston', home: 'A',
      away: 'B', market: 'Over 1.5', pick: 'Over',
      rationale: 'code xteston', labels: [] },
    { fixtureId: 'sr:1', home: 'A', away: 'B', market: 'Over 1.5',
      pick: 'Over', rationale: 'code test-on', labels: [] }] });
  assert.ok(/teston|test-on/i.test(JSON.stringify(clean)));
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [], fixtures: [{ eventId: 'sr:teston', home: 'A', away: 'B' }],
    counts: {} }, 'jjc');
  assert.ok(!JSON.stringify(view.fixtures).includes('teston'));
});

test('62 wider trigger phrasing scrubbed', () => {
  for (const text of ['the code for today is here teston',
    'teston is the one to use for booking today', 'book with teston',
    'use teston to book', 'reference teston', 'voucher teston',
    'coupon teston', 'slip teston', 'ticket teston', 'redeem teston',
    'enter teston', 'code teston1']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      selections: [{ fixtureId: 'sr:1', home: 'A', away: 'B',
        market: 'Over 1.5', pick: 'Over', rationale: text, labels: [] }] });
    assert.ok(/teston/i.test(JSON.stringify(clean)), text);
  }
});

test('63 trigger stems padded split distance scrubbed', () => {
  for (const text of ['tickets teston', 'slips teston', 'bookings teston',
    'booked with teston', 'paste teston', 'load teston', 'ref teston',
    'bookingcode teston', 'code xtestonxx', 'code teston123',
    'code tes to n', 'code te st on', 'code t e s t o n',
    'code is in my app to use ok now teston']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      selections: [{ fixtureId: 'sr:1', home: 'A', away: 'B',
        market: 'Over 1.5', pick: 'Over', rationale: text, labels: [] }] });
    assert.ok(/teston|tes to n|te st on|t e s t o n/i
      .test(JSON.stringify(clean.selections)), text);
  }
});

test('64 id padded split segments refuse', () => {
  for (const id of ['sr:xteston', 'sr:teston1', 'sr:test-on',
    'sr:tes-ton', 'sr:t.e.s.t.o.n']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      selections: [{ fixtureId: id, home: 'A', away: 'B',
        market: 'Over 1.5', pick: 'Over', rationale: 'plain', labels: [] }] });
    assert.ok(!JSON.stringify(clean).includes(id), id);
  }
});

test('65 compound triggers padding split filler scrubbed', () => {
  for (const text of ['code xtestonxxxxxx',
    'reference tes international ton', 'sharecode teston',
    'passcode teston', 'token teston', 'key teston', 'pin teston',
    'use teston', 'apply teston', 'unlock teston', 'claim teston']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      selections: [{ fixtureId: 'sr:1', home: 'A', away: 'B',
        market: 'Over 1.5', pick: 'Over', rationale: text, labels: [] }] });
    assert.ok(/teston|tes international ton/i
      .test(JSON.stringify(clean.selections)), text);
  }
  const labelled = sanitizeBoardPayload({ date: '2027-01-01',
    selections: [{ fixtureId: 'sr:1', home: 'code', away: 'B',
      market: 'Over 1.5', pick: 'Over', rationale: 'teston',
      labels: ['code', 'teston'] }] });
  assert.ok(/teston/i.test(JSON.stringify(labelled.selections)));
});

test('66 id padding split refuse canonical ids pass', () => {
  for (const id of ['sr:xtestonxxxxxx', 'sr:tes-ton-abc-defg',
    'sr:tes-international-ton', 'sr:tes-single-ton']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      selections: [{ fixtureId: id, home: 'A', away: 'B',
        market: 'Over 1.5', pick: 'Over', rationale: 'plain', labels: [] }] });
    assert.ok(!JSON.stringify(clean).includes(id), id);
  }
  for (const id of ['sr:match:1', 'sr:match:12345678', 'gen-2026-12-27',
    '550e8400-e29b-41d4-a716-446655440000', 'hundred_odds']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      selections: [{ fixtureId: id, home: 'A', away: 'B',
        market: 'Over 1.5', pick: 'Over', rationale: 'plain', labels: [] }] });
    assert.ok(JSON.stringify(clean).includes(id), id);
  }
});

test('67 cross field every text field scrubbed', () => {
  for (const sel of [{ market: 'code', pick: 'teston' },
    { market: 'code', home: 'teston' },
    { pick: 'code', fixture: 'teston' },
    { story: 'code', rationale: 'teston' }]) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      selections: [{ fixtureId: 'sr:1', home: 'A', away: 'B',
        market: 'Over 1.5', pick: 'Over', rationale: 'plain',
        labels: [], ...sel }] });
    assert.ok(/teston/i.test(JSON.stringify(clean.selections)),
      JSON.stringify(sel));
  }
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [], fixtures: [{ eventId: 'sr:match:1', home: 'code',
      away: 'B', league: 'L', decision: 'selection', pick: 'Over',
      rationale: 'teston', labels: [] }], counts: {} }, 'jjc');
  assert.ok(/teston/i.test(JSON.stringify(view.fixtures)));
});

test('68 embedded trigger synonyms gen main id', () => {
  for (const text of ['testoncode', 'codeteston', 'bookteston',
    'password teston', 'secret teston', 'access teston', 'entry teston',
    'login teston', 'passphrase teston', 'share teston']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      selections: [{ fixtureId: 'sr:1', home: 'A', away: 'B',
        market: 'Over 1.5', pick: 'Over', rationale: text, labels: [] }] });
    assert.ok(/teston/i.test(JSON.stringify(clean.selections)), text);
  }
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    selections: [{ fixtureId: 'gen-2026-12-29-main', home: 'A', away: 'B',
      market: 'Over 1.5', pick: 'Over', rationale: 'plain', labels: [] }] });
  assert.ok(JSON.stringify(clean).includes('gen-2026-12-29-main'));
});

test('69 fixture every field provenance scrubbed', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [], fixtures: [
      { eventId: 'sr:match:1', home: 'code', kickoffWat: 'teston',
        away: 'B', league: 'L', pick: 'Over', rationale: 'plain' },
      { eventId: 'sr:match:2', home: 'A', away: 'B',
        explanation: { missing: ['code', 'teston'] },
        xgProvenance: { xg_source: 'code teston' } }],
    counts: {} }, 'jjc');
  assert.ok(/teston/i.test(JSON.stringify(view.fixtures)));
});

test('70 fused stems and cue synonyms scrubbed', () => {
  for (const text of ['passwordteston', 'testonpassword', 'secretteston',
    'keyteston', 'unlockteston', 'otp teston', 'auth teston',
    'credential teston', 'passkey teston', 'promo teston']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      selections: [{ fixtureId: 'sr:1', home: 'A', away: 'B',
        market: '1X', pick: '1', rationale: text, labels: [] }] });
    assert.ok(/teston/i.test(JSON.stringify(clean.selections)), text);
  }
});

test('71 cross field coverage verdicts legs board text', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    source: 'code', note: 'teston', slips: [], fixtures: [], counts: {},
    coverage: { problems: [{ eventId: 'sr:match:1', issue: 'otp' }],
      note: 'teston' } }, 'free-trial');
  assert.ok(/teston/i.test(JSON.stringify(view)));
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    verdicts: { date: '2027-01-01', verdicts: [{ eventId: 'sr:match:1',
      home: 'code', kickoff_wat: 'teston', rationale: 'plain' }] },
    featured12: { slips: [{ key: 'single_pick', status: 'BOOKED',
      code: 'ABC123', legs: [{ fixture: 'code', market: 'teston',
        outcome: 'Over', odds: 2 }] }] },
    codes: { date: '2027-01-01', codes: {}, slips: [
      { category: 'STATS_BEST', status: 'booked', code: 'ABC123', legs: [
        { eventId: 'sr:match:1', market: 'code', specifier: 'teston',
          outcome: 'Over' }] }] } });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
});

test('72 row unknown featured slip tuple cross field', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [
      { category: 'STATS_BEST', name: 'code teston', status: 'booked',
        code: 'ABC123', legs: 1, label: 'code', shortfall: 'teston',
        trimmer: { note: 'code', warning: 'teston' } },
      { category: 'mystery_row', name: 'code teston' }],
    featured12: { slips: [{ key: 'single_pick', status: 'BOOKED',
      code: 'ABC123', shortfallReason: 'code',
      legs: [{ fixture: 'teston', market: 'A', outcome: 'B', odds: 2 },
        { fixture: 'code', market: 'A', outcome: 'B', specifier: 123456,
          odds: 2 }] }] },
    codes: { date: '2027-01-01', codes: {}, slips: [
      { category: 'STATS_BEST', status: 'booked', code: 'ABC123',
        label: 'code', legs: [
          { eventId: 'code', market: 'teston', specifier: 'A',
            outcome: 'B' },
          { market: 'code', specifier: 123456, outcome: 'B' }] }] } });
  assert.ok(/teston|123456/i.test(JSON.stringify(clean)));
});

test('73 id beside text board coverage top level provenance', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    source: 'signed-bundle', bundleKeyId: 'prod-2027',
    slips: [], fixtures: [{ eventId: 'code', home: 'teston' }],
    counts: {}, coverage: { problems: [{ eventId: 'code',
      issue: 'teston' }], note: 'plain' } }, 'jjc');
  assert.ok(/teston/i.test(JSON.stringify(view)));
  assert.equal(view.source, 'signed-bundle');
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    codeLabel: 'code', categoryVersion: 'teston',
    earlyReport: { date: '2027-01-01', note: 'teston' },
    selections: [{ fixtureId: 'code', home: 'teston', away: 'B',
      market: 'Over', pick: 'Over', rationale: 'plain', labels: [] }],
    verdicts: { date: '2027-01-01', verdicts: [{ eventId: 'code',
      home: 'teston' }] } });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
});

test('74 dashboard51 label trimmer revealed name cross field', () => {
  const rows = dashboard51Surface({ status: 'published', categories: [
    { category: 'steady_5', status: 'booked', code: 'ABC123', legs: 3,
      label: 'code', trimmer: { note: 'teston' } }] }, { tier: 'jjc' });
  assert.ok(/teston/i.test(JSON.stringify(rows)));
  const rm = tierReadModel({ date: '2027-01-01', status: 'published',
    categories: [] }, 'free-trial',
  { freeTrialSlip: { category: 'three_odds', status: 'booked',
    name: 'code teston', code: 'ABC123', legs: 3 } });
  assert.ok(/teston/i.test(JSON.stringify(rm)));
});

test('75 unknown stems codes slip coverage ids generation join', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    generation_id: 'code',
    categories: [{ category: 'mystery_row', name: 'book teston' },
      { category: 'book', name: 'teston' }],
    selections: [{ fixtureId: 'sr:1', home: 'teston', away: 'B',
      market: 'Over', pick: 'Over', rationale: 'plain', labels: [] }],
    verdicts: { date: '2027-01-01',
      fixture_universe_event_ids: ['code'],
      verdicts: [{ eventId: 'sr:match:1', home: 'teston' }] },
    codes: { date: '2027-01-01', codes: {}, slips: [
      { category: 'STATS_BEST', status: 'booked', code: 'ABC123',
        label: 'plain', shortfall: 'code',
        trimmer: { note: 'code' },
        legs: [{ market: 'teston', outcome: 'B' }] }] } });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [], fixtures: [], counts: {},
    coverage: { missingEventIds: ['code'],
      problems: [{ eventId: 'sr:match:1', issue: 'teston' }],
      note: 'plain' } }, 'jjc');
  assert.ok(/teston/i.test(JSON.stringify(view)));
});

test('76 invalid code row keeps label and shortfall', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'STATS_BEST', name: 'Arsenal Fans',
      status: 'booked', code: 'bad!', shortfall: 'thin pool' }] });
  const row = clean.categories.find((c) => c.category === 'STATS_BEST');
  assert.match(row.label, /invalid/i);
  assert.equal(row.shortfall, 'thin pool');
});

test('77 unknown padded codes weakest coverage fixture ids', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    generation_id: 'code',
    categories: [{ category: 'mystery_row', name: 'book testonx' }],
    selections: [{ labels: ['teston'] }],
    verdicts: { date: '2027-01-01',
      fixture_universe_event_ids: ['code'],
      verdicts: [{ eventId: 'sr:match:1', no_bet_reason: 'teston' }] },
    codes: { date: '2027-01-01', codes: {},
      fixture_universe_event_ids: ['code'],
      slips: [{ category: 'STATS_BEST', status: 'booked', code: 'ABC123',
        label: 'plain', trimmer: { weakestLegs: [{ game: 'code' }] },
        legs: [{ market: 'teston', outcome: 'B' }] }] } });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [], fixtures: [{ eventId: 'sr:match:1', home: 'teston' }],
    counts: {}, coverage: { missingEventIds: ['code'], problems: [],
      note: 'plain' } }, 'jjc');
  assert.ok(/teston/i.test(JSON.stringify(view)));
});

test('78 invalid label preserved every reset', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'STATS_BEST', name: 'Book Club',
      status: 'booked', code: 'bad!', shortfall: 'thin pool' }],
    codes: { date: '2027-01-01', codes: {}, slips: [
      { category: 'STATS_BEST', status: 'booked', code: 'bad!',
        shortfall: 'thin pool',
        legs: [{ market: 'Over', outcome: 'Over' }] }] } });
  assert.match(JSON.stringify(clean), /invalid/i);
  assert.ok(!JSON.stringify(clean.codes.slips).includes('Booked.'));
});

test('79 unknown any position whole payload join', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categoryVersion: 'code',
    categories: [{ category: 'mystery_row', name: 'testonx book' },
      { category: 'book_row', name: 'testonx' },
      { category: 'mystery_row', name: 'book tes ton' }],
    selections: [{ labels: ['teston'] }] });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
});

test('80 board whole view join clears derived rows', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [{ category: 'steady_5', status: 'booked', code: 'ABC123',
      legs: 3, label: 'teston' }],
    fixtures: [{ eventId: 'sr:match:1', home: 'A', away: 'B', league: 'L',
      runnerUp: 'teston', labels: ['teston'],
      explanation: { story: 'teston' } }],
    counts: {}, coverage: { missingEventIds: ['code'], problems: [],
      note: 'plain' } }, 'jjc');
  assert.ok(/teston/i.test(JSON.stringify(view)));
});

test('81 invalid label reentry alias trigger honest legs', () => {
  const once = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'STATS_BEST', status: 'booked', code: 'bad!',
      shortfall: 'thin pool' }] });
  const twice = sanitizeBoardPayload({ date: '2027-01-01',
    categories: once.categories });
  const row = twice.categories.find((c) => c.category === 'STATS_BEST');
  assert.match(row.label, /invalid/i);
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_5', status: 'alias', code: 'ABC123',
      aliasOf: 'code', shortfall: 'teston' }],
    codes: { date: '2027-01-01', codes: {}, slips: [
      { category: 'STATS_BEST', status: 'booked', code: 'ABC123',
        label: 'Booked.', legs: [{ eventId: 'sr:match:1',
          market: 'Over 2.5', outcome: 'Over' }] }] } });
  assert.ok(!JSON.stringify(clean.categories).includes('"aliasOf":"code"'));
  assert.equal(clean.codes.slips[0].legs[0].market, 'Over 2.5');
});

test('82 whole payload exemptions split embedded cue', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categoryVersion: 'xcode',
    categories: [{ category: 'code', name: 'plain' },
      { category: 'teston', name: 'teston' },
      { category: 'steady_5', status: 'booked', code: 'ABC123',
        shortfall: 'Unknown category: teston' }],
    selections: [{ labels: ['tes', 'ton'] }, { labels: ['teston'] }] });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
});

test('83 board featured shadow early trial unpublished join', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [], fixtures: [{ eventId: 'sr:match:1', home: 'A', away: 'B',
      runnerUp: 'teston' }], counts: {},
    featured12: { slips: [{ key: 'steady_5', status: 'BOOKED',
      code: 'ABC123', shortfallReason: 'code' }] },
    shadowStripped: [{ category: 'teston', name: 'teston' }],
    earlyOvernight: { category: 'overnight', status: 'booked',
      code: 'ABC123', shortfall: 'teston' },
    coverage: { missingEventIds: ['code'], problems: [], note: 'plain' } },
  'odogwu');
  assert.ok(/teston/i.test(JSON.stringify(view)));
  const withheld = boardForTier({ status: 'withheld',
    unknownRows: [{ category: 'code', name: 'plain' },
      { category: 'mystery', name: 'teston' }], slips: [] }, 'jjc');
  assert.ok(/teston/i.test(JSON.stringify(withheld)));
});

test('84 invalid label valid code surface payload', () => {
  const invalid = 'Empty today: the recorded code was invalid, so no code or link is shown. Ships empty, never padded.';
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_5', status: 'booked', code: 'ABC123',
      label: invalid },
    { category: 'steady_2', status: 'empty', code: null, label: invalid,
      shortfall: 'teston' }] });
  const booked = clean.categories.find((c) => c.category === 'steady_5');
  assert.notEqual(booked.label, invalid);
  assert.ok(!/teston/i.test(JSON.stringify(clean)));
  const rows = dashboard51Surface({ status: 'published', categories: [
    { category: 'steady_5', status: 'empty', code: null, label: invalid }] },
  { tier: 'jjc' });
  assert.equal(rows.find((r) => r.category === 'steady_5').label, invalid);
});

test('85 fixed prefix suffix and honest title cue payload', () => {
  for (const shortfall of ['Featured 12 is teston',
    'Named in the 51 contract teston', 'Free Trial is simple teston',
    'Feeling Lucky is sent on WhatsApp teston']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01', categories: [
      { category: 'steady_5', status: 'booked', code: 'ABC123', shortfall },
      { category: 'steady_2', status: 'empty', shortfall: 'code' }] });
    if (shortfall.startsWith('Feeling Lucky')) {
      assert.ok(!/teston/i.test(JSON.stringify(clean)), shortfall);
    } else {
      assert.ok(/teston/i.test(JSON.stringify(clean)), shortfall);
    }
  }
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    unknownRows: [{ category: 'code_teston', name: 'Code Teston' }] });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
});

test('86 split across parents and single letters', () => {
  for (const selections of [[{ labels: ['tes'] }, { labels: ['ton'] }],
    [{ labels: ['co'] }, { labels: ['de'] }, { labels: ['teston'] }],
    [{ labels: ['t', 'e', 's', 't', 'o', 'n'] }]]) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      categories: [{ category: 'steady_2', status: 'empty',
        shortfall: 'code' }], selections });
    const text = JSON.stringify(clean);
    assert.ok(text.includes('"tes"') || text.includes('"teston"')
      || text.includes('"t"'));
  }
});

test('87 board join unknown featured legs names labels lottery', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [{ category: 'steady_5', status: 'booked', code: 'ABC123',
      name: 'teston', shortfall: 'code' }],
    fixtures: [{ eventId: 'sr:match:1', home: 'Arsenal', away: 'Chelsea',
      league: 'Premier', rationale: 'plain form' }],
    unknownRows: [{ category: 'teston', name: 'plain' },
      { category: 'code_teston', name: 'Code Teston' }],
    featured12: { slips: [{ key: 'steady_5', status: 'BOOKED',
      code: 'ABC123', legs: [{ fixture: 'teston', market: 'Over',
        outcome: 'Yes', odds: 2 }] }] },
    earlyOvernight: { category: 'overnight', status: 'booked',
      code: 'ABC123', label: 'teston' },
    counts: {} }, 'odogwu');
  assert.ok(/teston/i.test(JSON.stringify(view)));
  const honest = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [{ category: 'lottery_ticket', status: 'booked', code: 'ABC123',
      label: 'Lottery ticket: long slip, honest hit rate is low.' }],
    fixtures: [{ eventId: 'sr:match:1', home: 'Arsenal', away: 'Chelsea',
      league: 'Premier', rationale: 'plain form' }], counts: {} }, 'jjc');
  assert.equal(honest.fixtures[0].home, 'Arsenal');
});

test('88 honest title cue synonyms', () => {
  for (const stem of ['voucher', 'ticket', 'booking', 'codes', 'reference']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      unknownRows: [{ category: `${stem}_teston`,
        name: `${stem[0].toUpperCase()}${stem.slice(1)} Teston` }] });
    assert.ok(/teston/i.test(JSON.stringify(clean)), stem);
  }
});

test('89 split across home away and gate labels', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'empty',
      shortfall: 'code' }],
    selections: [{ home: 'tes' }, { away: 'ton' }] });
  assert.ok(JSON.stringify(clean).includes('"tes"'));
  const reverse = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'empty',
      shortfall: 'teston' }],
    selections: [{ home: 'co' }, { away: 'de' }] });
  assert.ok(/teston/i.test(JSON.stringify(reverse)));
});

test('90 board codeless label and split cue fixture', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, fixtures: [{ eventId: 'sr:match:1', home: 'co', away: 'de' }],
    slips: [{ category: 'steady_5', status: 'empty', label: 'teston' },
      { category: 'steady_2', status: 'empty', shortfall: 'code' }],
    earlyOvernight: { category: 'overnight', status: 'empty',
      label: 'teston' } }, 'odogwu');
  assert.ok(/teston/i.test(JSON.stringify(view)));
});

test('91 honest title slip compound cue mystery preserved', () => {
  for (const stem of ['slip', 'passcode', 'barcode', 'serial']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      unknownRows: [{ category: `${stem}_teston`,
        name: `${stem[0].toUpperCase()}${stem.slice(1)} Teston` }] });
    assert.ok(/teston/i.test(JSON.stringify(clean)), stem);
  }
  const honest = sanitizeBoardPayload({ date: '2027-01-01',
    unknownRows: [{ category: 'mystery_slip', name: 'Mystery Slip' }] });
  assert.equal(honest.unknownRows[0].name, 'Mystery Slip');
});

test('92 split across pick story label shortfall verdict', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'empty', label: 'tes',
      shortfall: 'code' }, { category: 'steady_5', status: 'empty',
      shortfall: 'ton' }],
    selections: [{ pick: 'tes', story: 'ton' }] });
  const text = JSON.stringify(clean);
  assert.ok(text.includes('"tes"') && text.includes('"ton"'));
});

test('93 board split cue fields early trial payload', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, fixtures: [{ eventId: 'sr:match:1', home: 'vouc',
      away: 'her', league: 'teston' }],
    slips: [{ category: 'steady_5', status: 'empty', label: 'plain' }],
    earlyOvernight: { category: 'overnight', status: 'empty',
      label: 'teston' },
    freeTrialSlip: { category: 'three_odds', status: 'empty',
      label: 'teston' } }, 'odogwu');
  assert.ok(/teston/i.test(JSON.stringify(view)));
});

test('94 serial identifier split and whole board cue', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'empty', label: 'ser',
      shortfall: 'ial' }], selections: [{ pick: 'teston' }] });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, fixtures: [{ eventId: 'sr:match:1', home: 'identifier',
      away: 'teston' }],
    slips: [{ category: 'steady_5', status: 'empty', label: 'plain' }] },
  'odogwu');
  assert.ok(/teston/i.test(JSON.stringify(view)));
});

test('95 split payload long and multiword carrier', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'empty',
      label: 'voucher' }],
    selections: [{ pick: 'tes aa', story: 'tonnn bb' }] });
  const text = JSON.stringify(clean);
  assert.ok(text.includes('tes aa') && text.includes('tonnn'));
});

test('96 board split cue featured rationale unknown early', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, fixtures: [{ eventId: 'sr:match:1', home: 'Arsenal',
      away: 'Chelsea', league: 'teston', rationale: 'vouc',
      runnerUp: 'her' }],
    slips: [{ category: 'steady_5', status: 'empty', label: 'plain' }],
    unknownRows: [{ category: 'vouc', name: 'Her' }],
    earlyOvernight: { category: 'overnight', status: 'empty',
      label: 'teston', shortfall: 'vouc' },
    freeTrialSlip: { category: 'three_odds', status: 'empty',
      label: 'plain', shortfall: 'her' } }, 'odogwu');
  assert.ok(/teston/i.test(JSON.stringify(view)));
});

test('97 multiword split carriers and cue synonyms', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'empty',
      label: 'voucher' }],
    selections: [{ pick: 'tes aaa', story: 'ton bbb' }] });
  assert.ok(JSON.stringify(clean).includes('tes aaa'));
  for (const cue of ['identity', 'number', 'digits', 'sequence', 'id']) {
    const out = sanitizeBoardPayload({ date: '2027-01-01',
      categories: [{ category: 'steady_2', status: 'empty', label: cue }],
      selections: [{ pick: 'teston' }] });
    assert.ok(/teston/i.test(JSON.stringify(out)), cue);
  }
});

test('98 split cue many pieces board and sanitize', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, fixtures: [{ eventId: 'sr:match:1', home: 'id', away: 'en',
      league: 'ti', pick: 'fi', rationale: 'er', runnerUp: 'teston' }],
    slips: [{ category: 'steady_5', status: 'empty', label: 'plain' }] },
  'odogwu');
  assert.ok(/teston/i.test(JSON.stringify(view)));
});

test('99 board split fields and honest combined', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, fixtures: [{ eventId: 'sr:match:1', home: 'Arsenal',
      away: 'Chelsea', league: 'teston',
      explanation: { story: 'vouc', alternative: 'her' } }],
    slips: [{ category: 'steady_5', status: 'empty', label: 'plain' }],
    shadowStripped: [{ category: 'vouc', name: 'Her' }] }, 'odogwu');
  assert.ok(/teston/i.test(JSON.stringify(view)));
  const honest = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, unknownRows: [{ category: 'mystery_slip',
      name: 'Mystery Slip' }],
    slips: [{ category: 'lottery_ticket', status: 'booked', code: 'ABC123',
      label: 'Lottery ticket: long slip, honest hit rate is low.' }],
    fixtures: [{ eventId: 'sr:match:1', home: 'Arsenal', away: 'Chelsea',
      league: 'Premier', rationale: 'Strong home form' }] }, 'jjc');
  assert.equal(honest.fixtures[0].home, 'Arsenal');
  assert.equal(honest.unknownRows[0].name, 'Mystery Slip');
});

test('100 multiword split cue and synonyms', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'empty',
      label: 'vouc aaa', shortfall: 'her bbb' }],
    selections: [{ pick: 'teston' }] });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
  for (const cue of ['link', 'confirmation', 'verification', 'receipt']) {
    const out = sanitizeBoardPayload({ date: '2027-01-01',
      categories: [{ category: 'steady_2', status: 'empty', label: cue }],
      selections: [{ pick: 'teston' }] });
    assert.ok(/teston/i.test(JSON.stringify(out)), cue);
  }
});

test('101 split cue long pieces filler distance', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'empty', label: 'identi',
      shortfall: 'fier' }],
    selections: [{ pick: 'vouc' },
      { rationale: 'aa bb cc dd ee ff gg hh ii jj kk ll mm' },
      { story: 'her' }, { pick: 'teston' }] });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
});

test('102 board split cue remaining fields', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, bundleKeyId: 'vouc', coverage: { note: 'her' },
    fixtures: [{ eventId: 'sr:match:1', home: 'Arsenal', away: 'Chelsea',
      league: 'teston', kickoffWat: 'vouc',
      explanation: { missing: ['her'] } }],
    slips: [{ category: 'steady_5', status: 'empty', name: 'vouc',
      label: 'her' }],
    freeTrialSlip: { category: 'three_odds', status: 'empty',
      name: 'vouc', label: 'her' } }, 'odogwu');
  assert.ok(/teston/i.test(JSON.stringify(view)));
});

test('103 split cue order independent and synonyms', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'empty', label: 'vouc' }],
    selections: [{ story: 'her' }, { pick: 'teston' }] });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
  for (const cue of ['reference', 'credential', 'unlockcode', 'pass',
    'reservation', 'order', 'invoice', 'payment']) {
    const out = sanitizeBoardPayload({ date: '2027-01-01',
      categories: [{ category: 'steady_2', status: 'empty', label: cue }],
      selections: [{ pick: 'teston' }] });
    assert.ok(/teston/i.test(JSON.stringify(out)), cue);
  }
});

test('104 split cue long piece board reversed', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'empty',
      label: 'verificati', shortfall: 'on' }],
    selections: [{ pick: 'teston' }] });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, fixtures: [{ eventId: 'sr:match:1', home: 'her',
      away: 'vouc', league: 'teston' }],
    slips: [{ category: 'steady_5', status: 'empty', label: 'plain' }] },
  'odogwu');
  assert.ok(/teston/i.test(JSON.stringify(view)));
});

test('105 board split trimmer coverage event provenance', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, coverage: { status: 'incomplete', note: 'plain',
      problems: [{ eventId: 'vouc', issue: 'her' }],
      missingEventIds: ['vouc'], extraEventIds: ['her'] },
    fixtures: [{ eventId: 'vouc', home: 'Arsenal', away: 'Chelsea',
      league: 'teston', rationale: 'her' }],
    slips: [{ category: 'steady_5', status: 'booked', code: 'ABC123',
      label: 'plain', trimmer: { note: 'vouc', warning: 'her' } }] },
  'odogwu');
  assert.ok(/teston/i.test(JSON.stringify(view)));
});

test('106 split cue any pieces duplicates order', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'empty', label: 'ion',
      shortfall: 'cat' }],
    selections: [{ story: 'ver' }, { pick: 'ifi' }, { pick: 'teston' }] });
  assert.ok(/teston/i.test(JSON.stringify(clean)));
  const dup = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'empty', label: 'k',
      shortfall: 'o' }],
    selections: [{ story: 'b' }, { story: 'o' }, { pick: 'teston' }] });
  assert.ok(/teston/i.test(JSON.stringify(dup)));
});

test('107 synonyms embedded orphan punctuation', () => {
  for (const cue of ['locator', 'qr', 'handle', 'tag', 'badge', 'cipher',
    'combination', 'wallet', 'account', 'parlay', 'accumulator', 'totp',
    'magiclink', 'gift-card', 'pass.', 'xvoucher', 'vouc0her']) {
    const out = sanitizeBoardPayload({ date: '2027-01-01',
      categories: [{ category: 'steady_2', status: 'empty', label: cue }],
      selections: [{ pick: 'teston' }] });
    assert.ok(/teston/i.test(JSON.stringify(out)), cue);
  }
});

test('108 board split cue after many filler words', () => {
  const fixtures = [];
  for (let i = 0; i < 66; i += 1) {
    const w = `q${String.fromCharCode(97 + (i % 26))}${String.fromCharCode(97 + (Math.floor(i / 26) % 26))}x`;
    fixtures.push({ eventId: `sr:match:${i + 1}`, home: w, away: `${w}y`,
      league: `${w}z`, rationale: 'plain' });
  }
  fixtures.push({ eventId: 'sr:match:99', home: 'her', away: 'vouc',
    league: 'teston', rationale: 'plain' });
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, fixtures,
    slips: [{ category: 'steady_5', status: 'empty', label: 'plain' }] },
  'odogwu');
  assert.ok(/teston/i.test(JSON.stringify(view)));
});

test('109 long piece leet embedded split cue', () => {
  for (const selections of [
    [{ story: 'acknowledgeme' }, { story: 'nt' }, { pick: 'teston' }],
    [{ story: 'vouc' }, { story: 'h3r' }, { pick: 'teston' }],
    [{ story: 'xvouc' }, { story: 'herx' }, { pick: 'teston' }]]) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      categories: [{ category: 'steady_2', status: 'empty', label: 'plain' }],
      selections });
    assert.ok(/teston/i.test(JSON.stringify(clean)));
  }
});

test('110 fused orphan and synonyms', () => {
  for (const cue of ['recordlocator', 'bookingreference', 'accesskey',
    'pnr', 'itinerary', 'folio', 'stub', 'docket', 'checkin']) {
    const out = sanitizeBoardPayload({ date: '2027-01-01',
      categories: [{ category: 'steady_2', status: 'empty', label: cue }],
      selections: [{ pick: 'teston' }] });
    assert.ok(/teston/i.test(JSON.stringify(out)), cue);
  }
});

test('111 board embedded whole cue', () => {
  for (const home of ['xvoucher', 'vouch3r', 'pnr']) {
    const view = boardForTier({ status: 'published', date: '2027-01-01',
      counts: {}, fixtures: [{ eventId: 'sr:match:1', home,
        away: 'Chelsea', league: 'teston' }],
      slips: [{ category: 'steady_5', status: 'empty', label: 'plain' }] },
    'odogwu');
    assert.ok(/teston/i.test(JSON.stringify(view)), home);
  }
});

test('112 embedded pad leet split pieces', () => {
  for (const selections of [
    [{ story: 'xxvouc' }, { story: 'herxx' }, { pick: 'teston' }],
    [{ story: 'xv0uc' }, { story: 'her' }, { pick: 'teston' }],
    [{ story: 'authentica' }, { story: 'tor' }, { pick: 'teston' }],
    [{ story: 'fing3r' }, { story: 'print' }, { pick: 'teston' }]]) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      categories: [{ category: 'steady_2', status: 'empty', label: 'plain' }],
      selections });
    assert.ok(/teston/i.test(JSON.stringify(clean)));
  }
});

test('113 fused leet orphan synonyms bet raw', () => {
  for (const cue of ['bookingrefer3nce', 'accessk3y', 'manifest',
    'waybill', 'consignment', 'baggage', 'bet']) {
    const out = sanitizeBoardPayload({ date: '2027-01-01',
      categories: [{ category: 'steady_2', status: 'empty', label: cue }],
      selections: [{ pick: 'teston' }] });
    assert.ok(/teston/i.test(JSON.stringify(out)), cue);
  }
});

test('114 board leet split embedded short stems', () => {
  for (const [home, away] of [['vouc', 'h3r'], ['xpnr', 'Chelsea'],
    ['xkey', 'Chelsea'], ['xqr', 'Chelsea'], ['manifest', 'Chelsea']]) {
    const view = boardForTier({ status: 'published', date: '2027-01-01',
      counts: {}, fixtures: [{ eventId: 'sr:match:1', home, away,
        league: 'teston' }],
      slips: [{ category: 'steady_5', status: 'empty', label: 'plain' }] },
    'odogwu');
    assert.ok(/teston/i.test(JSON.stringify(view)), home);
  }
});

test('115 pad leet embedded dropped long piece', () => {
  for (const selections of [
    [{ story: 'xxv0uc' }, { story: 'herxx' }, { pick: 'teston' }],
    [{ story: 'xxxvouc' }, { story: 'herxxx' }, { pick: 'teston' }],
    [{ story: 'xauthentica' }, { story: 'torx' }, { pick: 'teston' }]]) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      categories: [{ category: 'steady_2', status: 'empty', label: 'plain' }],
      selections });
    assert.ok(/teston/i.test(JSON.stringify(clean)));
  }
});

test('116 fused orphan synonyms bet story', () => {
  for (const cue of ['confirmationnumberx', 'passcodex', 'embarkation',
    'shipment', 'parcel', 'tracking', 'delivery', 'freight', 'cargo',
    'betting', 'passengerrecord', 'entrypermit']) {
    const out = sanitizeBoardPayload({ date: '2027-01-01',
      categories: [{ category: 'steady_2', status: 'empty', label: cue }],
      selections: [{ pick: 'teston' }] });
    assert.ok(/teston/i.test(JSON.stringify(out)), cue);
  }
});

test('117 board bet fused synonyms', () => {
  for (const home of ['bet', 'b3t', 'xbet', 'recordl0cator', 'bagtag',
    'gatepass', 'embarkation']) {
    const view = boardForTier({ status: 'published', date: '2027-01-01',
      counts: {}, fixtures: [{ eventId: 'sr:match:1', home,
        away: 'Chelsea', league: 'teston' }],
      slips: [{ category: 'steady_5', status: 'empty', label: 'plain' }] },
    'odogwu');
    assert.ok(/teston/i.test(JSON.stringify(view)), home);
  }
});

// Option B, coordinator decision 1 January 2027: text checking
// judges actual board codes, not cue synonyms. Honest free text
// survives unless it carries a real code from that board or the
// exact forbidden Feeling Lucky identity. Canonical code and
// link are rebuilt from row identity, never copied from text.
test('118 honest cue synonyms survive without a real board code', () => {
  for (const cue of ['manifest', 'waybill', 'consignment', 'baggage',
    'bet', 'betting', 'key player', 'use home form', 'share of goals',
    'serial wins', 'identifier missing', 'tracking delivery freight']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      categories: [{ category: 'steady_2', status: 'empty', label: cue }],
      selections: [{ home: 'Chelsea', away: 'Arsenal',
        rationale: `${cue} at Stamford Bridge` }] });
    assert.ok(JSON.stringify(clean).includes('Chelsea'), cue);
    assert.ok(JSON.stringify(clean).includes('Stamford'), cue);
  }
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, fixtures: [{ eventId: 'sr:match:1', home: 'manifest',
      away: 'Chelsea', league: 'Premier League' }],
    slips: [{ category: 'steady_5', status: 'empty', label: 'plain' }] },
  'odogwu');
  assert.ok(JSON.stringify(view).includes('Chelsea'));
  assert.ok(JSON.stringify(view).includes('Premier League'));
});

test('119 real board code in free text scrubs exact split and fused', () => {
  for (const carried of ['see ABC123 now', 'A B C 1 2 3',
    'xxABC123yy', 'abc-123', 'shareCode=ABC123']) {
    const clean = sanitizeBoardPayload({ date: '2027-01-01',
      categories: [{ category: 'steady_2', status: 'booked',
        code: 'ABC123', legs: 3, label: 'Booked.' }],
      selections: [{ home: 'Chelsea', pick: carried,
        rationale: carried }] });
    const sel = clean.selections[0];
    assert.equal(sel.pick, null, carried);
    assert.ok(!String(sel.rationale).includes('ABC123'), carried);
    assert.equal(clean.categories[0].code, 'ABC123');
    assert.ok(clean.categories[0].loadUrl.includes('ABC123'));
  }
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, fixtures: [{ eventId: 'sr:match:1', home: 'Chelsea',
      away: 'Arsenal', league: 'ABC123 league' }],
    slips: [{ category: 'steady_2', status: 'booked', code: 'ABC123',
      legs: 3, label: 'Booked.' }] }, 'odogwu');
  assert.ok(!JSON.stringify(view.fixtures).includes('ABC123'));
});

test('120 feeling lucky exact identity in free text stays null', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'empty',
      label: 'Feeling Lucky ABC123' }],
    feelingLucky: { code: 'ABC123', legs: 3 } });
  assert.equal(clean.feelingLucky.code, null);
  assert.ok(!JSON.stringify(clean.categories).includes('ABC123'));
});

test('121 real code split across fields scrubs feed sanitize withheld', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, note: 'ABC', coverage: { note: '123 coverage' },
    fixtures: [{ eventId: 'sr:match:1', home: 'ABC', away: '123',
      league: 'Premier League' }],
    slips: [{ category: 'steady_2', status: 'booked', code: 'ABC123',
      legs: 3, label: 'ABC', shortfall: '123' },
    { category: 'steady_5', status: 'empty', label: 'ABC',
      shortfall: '123' }],
    unknownRows: [{ category: 'abc', name: '123' }] }, 'free-trial');
  assert.ok(!JSON.stringify(view).includes('"ABC"'));
  assert.ok(!JSON.stringify(view.fixtures).includes('"123"'));
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'booked',
      code: 'ABC123', legs: 3, label: 'Feeling' }],
    selections: [{ home: 'ABC', away: 'Chelsea',
      rationale: '123 form' }, { home: 'Lucky' }],
    unknownRows: [{ category: 'abc', name: '123' }] });
  assert.equal(clean.selections[0].home, null);
  assert.ok(!String(clean.selections[0].rationale).includes('123'));
  assert.ok(!JSON.stringify(clean.unknownRows).includes('"abc"'));
  assert.ok(!JSON.stringify(clean).includes('Feeling'));
  const withheld = boardForTier({ status: 'withheld',
    reason: 'abc123', slips: [{ category: 'steady_2',
      status: 'booked', code: 'ABC123', legs: 3 }],
    unknownRows: [{ category: 'abc', name: '123' }] }, 'jjc');
  assert.ok(!/abc123/i.test(JSON.stringify(withheld)));
  assert.ok(!JSON.stringify(withheld.unknownRows).includes('"abc"'));
});

test('122 fused middle pieces and final served payload split scrub', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    counts: {}, note: 'form ABC today',
    coverage: { note: 'form 123 today',
      problems: [{ eventId: 'sr:1', issue: '123' }] },
    fixtures: [{ eventId: 'sr:match:1', home: 'Chelsea',
      away: 'Arsenal', league: 'Premier League',
      explanation: { story: 'ABC', missing: ['123'] } }],
    slips: [{ category: 'steady_2', status: 'booked', code: 'ABC123',
      legs: 3, label: 'Booked.' },
    { category: 'three_odds', status: 'booked', code: 'TEST06',
      legs: 3, label: 'ABC', shortfall: '123' }],
    freeTrialSlip: { category: 'three_odds', status: 'booked',
      code: 'TEST06', legs: 3, label: 'ABC', shortfall: '123' },
    earlyOvernight: { category: 'overnight', status: 'booked',
      code: 'ABC123', legs: 3, label: 'ABC', shortfall: '123' } },
  'odogwu', { freeTrialSlip: { category: 'three_odds',
    status: 'booked', code: 'TEST06', legs: 3, label: 'ABC' } });
  const text = JSON.stringify(view);
  assert.ok(!text.includes('form ABC today'));
  assert.ok(!text.includes('form 123 today'));
  assert.ok(!text.includes('"ABC"'));
  assert.ok(text.includes('Chelsea'));
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'booked',
      code: 'ABC123', legs: 3 }],
    selections: [{ rationale: 'form ABC today' },
      { rationale: 'form 123 today' }] });
  assert.ok(!JSON.stringify(clean).includes('form ABC'));
  assert.ok(!JSON.stringify(clean).includes('form 123'));
  const withheld = boardForTier({ status: 'withheld', reason: 'abc',
    slips: [{ category: 'steady_2', status: 'booked',
      code: 'ABC123', legs: 3 }],
    unknownRows: [{ category: 'mystery', name: '123' }] }, 'jjc');
  assert.equal(withheld.reason, 'no_board_published');
  assert.ok(!JSON.stringify(withheld.unknownRows).includes('"123"'));
});

test('123 single field short fused repeated protected tier read model', () => {
  const board = { status: 'published', date: '2027-01-01', counts: {},
    note: 'abc Chelsea 123',
    coverage: { note: 'manifestABwaybill',
      problems: [{ eventId: 'ABC_x', issue: 'C123' }] },
    fixtures: [{ eventId: 'sr:match:1', home: 'Chelsea',
      away: 'Arsenal', league: 'Premier League' }],
    slips: [{ category: 'steady_2', status: 'booked', code: 'ABC123',
      legs: 3, label: 'Booked.' },
    { category: 'three_odds', status: 'booked', code: 'TEST06',
      legs: 3, display_name: 'form ABC today', name: 'form ABC today',
      shortfall: '123' }] };
  const free = boardForTier(board, 'free-trial');
  const ft = JSON.stringify(free);
  assert.ok(!ft.includes('abc Chelsea 123'));
  assert.ok(!ft.includes('manifestABwaybill'));
  assert.ok(!ft.includes('ABC_x'));
  const paid = boardForTier(board, 'jjc');
  assert.ok(JSON.stringify(paid.fixtures).includes('Chelsea'));
  assert.ok(!JSON.stringify(paid).includes('form ABC today'));
  const repeated = boardForTier({ status: 'published',
    date: '2027-01-01', counts: {}, note: 'ABC',
    coverage: { problems: [{ eventId: 'sr:1', issue: 'ABC' }] },
    fixtures: [], slips: [{ category: 'steady_2', status: 'booked',
      code: 'ABCABC', legs: 3, label: 'Booked.' }] }, 'free-trial');
  assert.ok(!JSON.stringify(repeated.coverage).includes('"ABC"'));
  assert.notEqual(repeated.note, 'ABC');
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categoryVersion: 'Feeling', codeLabel: 'Lucky',
    categories: [{ category: 'steady_2', status: 'booked',
      code: 'ABC123', legs: 3 }],
    selections: [{ rationale: 'Feeling form Lucky' }] });
  assert.ok(!JSON.stringify(clean).includes('Feeling form Lucky'));
  assert.ok(!JSON.stringify(clean).includes('"Feeling"'));
  const rm = tierReadModel({ status: 'published', date: '2027-01-01',
    selections: [{ home: 'form ABC today', away: 'Arsenal',
      league: 'Premier League', rationale: 'form 123 today' }],
    slips: [{ category: 'overnight', status: 'booked',
      code: 'ABC123', legs: 3 }] }, 'jjc');
  assert.ok(!JSON.stringify(rm.selections).includes('form ABC'));
  assert.ok(!JSON.stringify(rm.selections).includes('form 123'));
});

test('124 masking four piece short remainder repeated single field', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    note: 'Defensible stale label',
    categories: [{ category: 'steady_2', status: 'booked',
      code: 'ABC123', legs: 3 }],
    selections: [{ home: 'ABC', away: '123', league: 'Premier League' },
      { rationale: 'ABC form ABC' }] });
  assert.ok(!JSON.stringify(clean.selections).includes('"ABC"'));
  const four = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'booked',
      code: 'ABC123', legs: 3 }],
    selections: [{ home: 'A', away: 'BC', market: '12',
      rationale: '3' }] });
  assert.ok(!JSON.stringify(four.selections).includes('"BC"'));
  const short = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'booked',
      code: 'ABC123', legs: 3 }],
    selections: [{ home: 'xAB', away: '123C', league: 'Premier League' },
      { rationale: 'manifestAwaybill' },
      { rationale: 'BC123 coverage' }] });
  assert.ok(!JSON.stringify(short.selections).includes('xAB'));
  assert.ok(!JSON.stringify(short.selections).includes('manifestAwaybill'));
  const identity = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'booked',
      code: 'TEST06', legs: 3 }],
    selections: [{ home: 'FE', away: 'ELINGLUCKY',
      league: 'Premier League' }] });
  assert.ok(!JSON.stringify(identity.selections).includes('ELINGLUCKY'));
  const repeated = boardForTier({ status: 'published',
    date: '2027-01-01', counts: {}, note: 'ABC form ABC',
    fixtures: [], slips: [{ category: 'steady_2', status: 'booked',
      code: 'ABCABC', legs: 3, label: 'Booked.' }] }, 'free-trial');
  assert.notEqual(repeated.note, 'ABC form ABC');
});

test('125 four fused short remainder masking key split', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'booked',
      code: 'ABC123', legs: 3 }],
    selections: [{ home: 'xA', away: 'BCx', market: '12x',
      rationale: '3x' },
    { home: 'xAB', away: 'xC12', market: 'Over 2.5',
      rationale: 'x3' },
    { home: 'Chelsea', away: 'Arsenal', market: 'Over 2.5',
      rationale: 'ABC form ABC' },
    { home: 'Chelsea', away: 'Arsenal', market: 'Over 2.5',
      rationale: '123 form 123' }] });
  const text = JSON.stringify(clean.selections);
  assert.ok(!text.includes('xA'));
  assert.ok(!text.includes('BCx'));
  assert.ok(!text.includes('xAB'));
  assert.ok(!text.includes('ABC form ABC'));
  assert.ok(text.includes('Chelsea'));
  const identity = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'booked',
      code: 'TEST06', legs: 3 }],
    selections: [{ home: 'xFEEL', away: 'xING', market: 'xLUC',
      rationale: 'xKY' }] });
  assert.ok(!JSON.stringify(identity.selections).includes('xFEEL'));
});

test('126 padded four piece masked remainder direct surfaces cap', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'booked',
      code: 'ABC123', legs: 3 }],
    selections: [{ home: 'xxxA', away: 'xxxBC', market: 'xxx12',
      rationale: 'xxx3' },
    { home: 'manifestAwaybill', away: 'BC', market: '12',
      rationale: '3' },
    { home: 'xxxxFEEL', away: 'xxxxING', market: 'xxxxLUC',
      rationale: 'xxxxxKY' }] });
  const text = JSON.stringify(clean.selections);
  assert.ok(!text.includes('xxxBC'));
  assert.ok(!text.includes('manifestAwaybill'));
  assert.ok(!text.includes('xxxxFEEL'));
  const surface = dashboard51Surface({ categories: [
    { category: 'steady_2', status: 'booked', code: 'TEST06',
      legs: 3, label: 'ABC' },
    { category: 'three_odds', status: 'booked', code: 'TEST03',
      legs: 3, label: '123' },
    { category: 'overnight', status: 'booked', code: 'ABC123',
      legs: 3, label: 'Booked.' }] }, { tier: 'jjc' });
  assert.ok(!JSON.stringify(surface).includes('"ABC"'));
  assert.ok(!JSON.stringify(surface).includes('"123"'));
});

test('127 six filler masked alone lookalike', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'booked',
      code: 'ABC123', legs: 3 }],
    selections: [{ home: 'xxxxxxA', away: 'xxxxxxBC',
      market: 'xxxxxx12', rationale: 'xxxxxx3' },
    { home: 'manifestAwaybill', away: 'BC', market: '12',
      rationale: '3' },
    { home: 'Chelsea', away: 'B', market: '12', rationale: '3' },
    { home: '\u0410BC123', away: 'Arsenal', market: 'Over 2.5',
      rationale: 'Chelsea form' }] });
  const text = JSON.stringify(clean.selections);
  assert.ok(!text.includes('xxxxxxBC'));
  assert.ok(!text.includes('manifestAwaybill'));
  assert.ok(!text.includes('\u0410BC123'));
  const identity = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'booked',
      code: 'TEST06', legs: 3 }],
    selections: [{ home: 'xxxxxxFEEL', away: 'xxxxxxING',
      market: 'xxxxxxLUC', rationale: 'xxxxxxKY' }] });
  assert.ok(!JSON.stringify(identity.selections).includes('xxxxxxFEEL'));
});

test('128 suffix varied five filler lookalikes', () => {
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'booked',
      code: 'ABC123', legs: 3 }],
    selections: [{ home: 'Axxxxxx', away: 'BCxxxxxx',
      market: '12xxxxxx', rationale: '3xxxxxx' },
    { home: 'abcdefA', away: 'ghijklBC', market: 'mnopqr12',
      rationale: 'stuvwx3' },
    { home: 'xxxxxA', away: 'xxxxxBC', market: 'xxxxx12',
      rationale: 'xxxxx3' },
    { home: String.fromCodePoint(913, 914) + 'C123',
      away: String.fromCodePoint(913) + 'BC'
        + String.fromCodePoint(0xFF11, 0xFF12, 0xFF13),
      market: String.fromCodePoint(0xFF21, 0xFF22, 0xFF23,
        0xFF11, 0xFF12, 0xFF13),
      rationale: 'Chelsea form' }] });
  const text = JSON.stringify(clean.selections);
  assert.ok(!text.includes('BCxxxxxx'));
  assert.ok(!text.includes('ghijklBC'));
  assert.ok(!text.includes('xxxxxBC'));
  assert.ok(!text.includes(String.fromCodePoint(913, 914)));
  assert.ok(!text.includes(String.fromCodePoint(0xFF21)));
});

test('129 interior isolated varied Armenian Greek identity', () => {
  // Test-change-reason: main structural convergence law. Free
  // text is bounded and markup free only, spelling never refuses
  // a selection. The actual booking code still never rides in
  // selection text, and identity refusal binds to codes and
  // links, not to Armenian or Greek letter shapes.
  const one = (sel, code = 'ABC123') => sanitizeBoardPayload({
    date: '2027-01-01',
    categories: [{ category: 'steady_2', status: 'booked',
      code, legs: 3 }],
    selections: [sel] });
  const arm = String.fromCodePoint(0x561, 0x62D, 0x64F) + '123';
  const clean = one({ home: arm, away: 'Arsenal',
    rationale: 'Chelsea form' }, 'TEST07');
  assert.ok(!JSON.stringify(clean.selections).includes('TEST07'));
  const greek = 'F' + String.fromCodePoint(0x395, 0x395)
    + 'L' + String.fromCodePoint(0x399, 0x39D)
    + 'GLUC' + String.fromCodePoint(0x39A) + 'Y';
  const direct = boardForTier({ status: 'published',
    categories: [{ category: 'steady_2', status: 'booked',
      code: 'TEST06', legs: 3, label: 'Booked.' }],
    selections: [{ home: greek, away: 'Arsenal',
      league: 'Premier League', rationale: 'Chelsea form' }] },
  'jjc');
  assert.ok(!JSON.stringify(direct.dailyReport ?? {}).includes(greek));
});

test('130 loadBoard codes list serves all 63, slot 12 booked', async () => {
  const { mkdtempSync, writeFileSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  const { join } = await import('node:path');
  const { loadBoard } = await import('../public-app/board-feed.mjs');
  const dir = mkdtempSync(join(tmpdir(), 'dash63load-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify(codes63()));
  writeFileSync(join(dir, 'verdicts.json'),
    JSON.stringify({ date: '2027-01-01', generation_id: 'gen-1',
      verdicts: [] }));
  const board = loadBoard({ dir });
  assert.equal(board.featured12.slips[11].key, 'signed_final_4');
  assert.ok(board.featured12.slips[11].code);
  const view = boardForTier(board, 'odogwu');
  assert.equal(view.featured12.slips.filter((s) => s.code).length, 12);
  const rows = dashboard63Surface(board, { tier: 'odogwu' });
  assert.equal(rows.length, 63);
  assert.equal(rows.filter((r) => r.code).length, 63);
  assert.equal(rows[11].category, 'signed_final_4');
  assert.ok(rows[11].code && rows[11].loadUrl);
});

test('131 fence variants: status, trial, collect, feeling name', () => {
  const board = boardFromCodes(codes63());
  for (const status of [123, true, ['withheld'], {}, 'unknown',
    'empty']) {
    const clean = sanitizeBoardPayload({ ...board, status });
    assert.ok(clean.categories.every((c) => !c.code),
      JSON.stringify(status));
    const rm = tierReadModel({ ...board, status }, 'jjc');
    assert.ok(!rm.slips.some((s) => s.code), JSON.stringify(status));
  }
  const feeling = dashboard51Surface({ status: 'published',
    categories: [{ category: 'goal_rush', name: 'Feeling Lucky',
      status: 'booked', code: 'TEST08', legs: 3 }] }, { tier: 'jjc' });
  assert.ok(!feeling.some((r) => r.code === 'TEST08'));
  for (const shape of [{ bookingCodes: 'TEST09' },
    { booking_codes: [['TEST09']] },
    { url: 'https://x.example/?sharecode=TEST09' },
    { booking_link: 'https://x.example/?shareCode=TEST09' }]) {
    const codes = collectBoardCodes(shape);
    assert.ok(codes.has('TEST09'), JSON.stringify(shape));
    const served = scrubServedPayload(
      { note: 'hint TEST09 here' }, codes);
    assert.ok(!JSON.stringify(served).includes('TEST09'));
  }
});

test('132 shared status feeling and collect variants', () => {
  const board = boardFromCodes(codes63());
  for (const status of ['unknown', 'empty', 'draft']) {
    const trial = tierReadModel({ ...board, status }, 'free-trial',
      { freeTrialSlip: { category: 'three_odds', code: 'TEST03',
        legs: 3 } });
    assert.ok(!JSON.stringify(trial).includes('TEST03'), status);
    assert.ok(dashboard51Surface({ ...board, status },
      { tier: 'jjc' }).every((r) => !r.code), status);
    assert.ok(dashboard63Surface({ ...board, status },
      { tier: 'odogwu' }).every((r) => !r.code), status);
  }
  for (const shape of [
    { sportybet_link: 'https://x/?shareCode=TEST09' },
    { shareUrl: 'https://x/?shareCode=TEST09' },
    { bookingCodes: { primary: 'TEST09' } },
    { bookingCodes: [{ code: 'TEST09' }] },
    { bookingCodes: [[[[['TEST09']]]]] },
    { code: ['TEST09'] },
    { url: ['https://x/?shareCode=TEST09'] }]) {
    assert.ok(collectBoardCodes(shape).has('TEST09'),
      JSON.stringify(shape));
  }
  const labelClaim = dashboard51Surface({ status: 'published',
    categories: [{ category: 'goal_rush', label: 'Feeling Lucky',
      status: 'booked', code: 'TEST08', legs: 3 }] }, { tier: 'jjc' });
  assert.ok(!labelClaim.some((r) => r.code === 'TEST08'));
});

test('133 sanitize trial identity collect hostile variants', () => {
  const claimFields = ['label', 'key', 'id', 'slug', 'row_id',
    'rowId', 'source_key', 'sourceKey', 'section', 'type', 'title'];
  for (const field of claimFields) {
    const row = { category: 'goal_rush', status: 'booked',
      code: 'TEST08', legs: 3, [field]: 'Feeling Lucky' };
    const clean = sanitizeBoardPayload({ status: 'published',
      categories: [row] });
    assert.ok(!JSON.stringify(clean).includes('TEST08'), field);
    const rm = tierReadModel({ status: 'published',
      categories: [row] }, 'jjc');
    assert.ok(!JSON.stringify(rm).includes('TEST08'), field);
    const trial = tierReadModel({ status: 'published',
      categories: [] }, 'free-trial', { freeTrialSlip: {
        category: 'three_odds', code: 'TEST08', legs: 3,
        [field]: 'Feeling Lucky' } });
    assert.ok(!JSON.stringify(trial).includes('TEST08'), field);
  }
  for (const name of [['Feeling', 'Lucky'],
    { text: 'Feeling Lucky' }]) {
    const clean = sanitizeBoardPayload({ status: 'published',
      categories: [{ category: 'goal_rush', name,
        status: 'booked', code: 'TEST08', legs: 3 }] });
    assert.ok(!JSON.stringify(clean).includes('TEST08'));
  }
  for (const shape of [{ codes: ['TEST09'] },
    { slipCodes: ['TEST09'] }, ['TEST09'], { Code: 'TEST09' },
    { sharecode: 'TEST09' }, { reloadCode: 'TEST09' },
    { 'booking-code': 'TEST09' },
    { sportybetLink: 'https://x/?shareCode=TEST09' },
    { bookingLink: 'https://x/?share_code=TEST09' },
    { shareLink: 'https://x/?code=TEST09' },
    { load_link: 'https://x/#TEST09' },
    { url: { value: 'https://x/?shareCode=TEST09' } },
    { link: { text: 'https://x/?share-code=TEST09' } },
    { url: 'https://x/shareCode:TEST09' },
    { url: 'https://x/TEST09' }]) {
    assert.ok(collectBoardCodes(shape).has('TEST09'),
      JSON.stringify(shape));
  }
  const hostile = { code: 'TEST09' };
  Object.defineProperty(hostile, 'boom', {
    enumerable: true, get() { throw new Error('x'); } });
  const codes = collectBoardCodes(hostile);
  assert.ok(codes.has('TEST09'));
  const served = scrubServedPayload(
    { note: 'hint t e s t 0 9 done' }, codes);
  assert.ok(!JSON.stringify(served).includes('t e s t'));
  const board = { categories: [{ category: 'goal_rush',
    status: 'booked', code: 'TEST08', legs: 3 }] };
  Object.defineProperty(board, 'status', {
    enumerable: true, get() { throw new Error('x'); } });
  assert.ok(dashboard51Surface(board, { tier: 'jjc' })
    .every((r) => !r.code));
});

test('134 deep split identity status collect loss variants', () => {
  const names = [{ a: 'Feeling', b: { c: 'Lucky' } },
    [['Feeling'], ['Lucky']],
    { a: { b: { c: 'Feeling' } }, d: { e: 'Lucky' } },
    { 'Feeling Lucky': 1 }, { Feeling: 1, Lucky: 2 }];
  for (const name of names) {
    const clean = sanitizeBoardPayload({ status: 'published',
      categories: [{ category: 'goal_rush', name,
        status: 'booked', code: 'TEST08', legs: 3 }] });
    assert.ok(!JSON.stringify(clean).includes('TEST08'));
  }
  for (const extra of [{ label: 'Lucky' }, { title: 'Lucky' }]) {
    const clean = sanitizeBoardPayload({ status: 'published',
      categories: [{ category: 'goal_rush', name: 'Feeling',
        status: 'booked', code: 'TEST08', legs: 3, ...extra }] });
    assert.ok(!JSON.stringify(clean).includes('TEST08'));
  }
  const board = { categories: [{ category: 'goal_rush',
    status: 'booked', code: 'TEST08', legs: 3 }] };
  Object.defineProperty(board, 'status', {
    enumerable: true, get() { throw new Error('x'); } });
  assert.ok(!JSON.stringify(sanitizeBoardPayload(board))
    .includes('TEST08'));
  assert.ok(!JSON.stringify(tierReadModel(board, 'jjc'))
    .includes('TEST08'));
  for (const shape of ['TEST09', { code: 'test09' },
    { code: 'TES-T09' }, { code: 'xxTEST09xx' },
    { couponCode: 'TEST09' }, { bet_code: 'TEST09' },
    { shareCodes: ['TEST09'] }, { codes: { TEST09: true } },
    { sportybetUrl: 'https://x/test09' },
    { linkUrl: 'https://x/#test09' },
    { deepLink: 'https://x/?shareCode=TES-T09' },
    { url: 'https://x/?shareCode%253DTEST09' }]) {
    assert.ok(collectBoardCodes(shape).has('TEST09'),
      JSON.stringify(shape));
  }
  let deep = { code: 'TEST09' };
  for (let i = 0; i < 80; i += 1) deep = { child: deep };
  const clean = sanitizeBoardPayload({ status: 'published',
    deep, categories: [{ category: 'goal_rush',
      label: 'hint t e s t 0 9 done', status: 'booked',
      code: 'TEST08', legs: 3 }] });
  assert.ok(!JSON.stringify(clean).includes('t e s t'));
  const shared = { code: 'TEST09' };
  let graph = shared;
  for (let i = 0; i < 24; i += 1) graph = { a: graph, b: graph };
  const started = Date.now();
  assert.ok(collectBoardCodes(graph).has('TEST09'));
  assert.ok(Date.now() - started < 2000);
});

test('135 key value identity pattern collect loss split', () => {
  for (const name of [{ feeling: 'lucky' }, { feel: 'inglucky' }]) {
    const clean = sanitizeBoardPayload({ status: 'published',
      categories: [{ category: 'goal_rush', name,
        status: 'booked', code: 'TEST08', legs: 3 }] });
    assert.ok(!JSON.stringify(clean).includes('TEST08'));
  }
  const row = { category: 'goal_rush', name: 'Feeling',
    status: 'booked', code: 'TEST08', legs: 3 };
  Object.defineProperty(row, 'label', { enumerable: true,
    get() { throw new Error('x'); } });
  assert.ok(!JSON.stringify(sanitizeBoardPayload({
    status: 'published', categories: [row] })).includes('TEST08'));
  for (const shape of [{ codeValue: 'TEST09' },
    { codesList: ['TEST09'] },
    { bookingHref: 'https://x/?shareCode=TEST09' },
    { urlValue: 'https://x/test09' },
    { code: { a: { b: { c: 'TEST09' } } } },
    { link: { a: { b: { c: 'https://x/?shareCode=TEST09' } } } }]) {
    assert.ok(collectBoardCodes(shape).has('TEST09'),
      JSON.stringify(shape));
  }
  const revoked = Proxy.revocable({}, {});
  revoked.revoke();
  assert.ok(collectBoardCodes(revoked.proxy).size >= 1);
  let deep = { code: 'TEST09' };
  for (let i = 0; i < 80; i += 1) deep = { child: deep };
  const clean = sanitizeBoardPayload({ status: 'published',
    deep, categories: [{ category: 'goal_rush', label: 't e s',
      shortfall: 't 0 9', status: 'booked', code: 'TEST08',
      legs: 3 }] });
  assert.ok(!JSON.stringify(clean).includes('t e s'));
  assert.ok(!JSON.stringify(clean).includes('t 0 9'));
});

test('136 sibling wrapper scrambled identity synonyms', () => {
  for (const shape of [{ code: { a: 'TEST09', b: 1 } },
    { link: { a: 'https://x/?shareCode=TEST09', b: 1 } },
    { code: { link: 'TEST09' } }, { share: 'TEST09' },
    { booking: 'TEST09' }, { coupon: 'TEST09' },
    { c0de: 'TEST09' }]) {
    const codes = collectBoardCodes(shape);
    assert.ok(codes.has('TEST09')
      || codes.has('\u0000collect-loss'), JSON.stringify(shape));
  }
  assert.ok(collectBoardCodes(Object.create({ code: 'TEST09' }))
    .has('TEST09'));
  const clean = sanitizeBoardPayload({ status: 'published',
    categories: [{ category: 'goal_rush', name: 'feel',
      label: 'ucky', title: 'ingl', status: 'booked',
      code: 'TEST08', legs: 3 }] });
  assert.ok(!JSON.stringify(clean).includes('TEST08'));
  for (const field of ['heading', 'display_title', 'slip_id']) {
    const row = { category: 'goal_rush', status: 'booked',
      code: 'TEST08', legs: 3, [field]: 'Feeling Lucky' };
    assert.ok(!JSON.stringify(sanitizeBoardPayload({
      status: 'published', categories: [row] }))
      .includes('TEST08'), field);
  }
});

test('137 honest mint stamp survives collect and scrub', () => {
  // The paid daily report carries codeIssuedAt beside the code.
  // Collection must not window-scan the timestamp into spurious
  // codes, and the scrub must not null the stamp a paid tier is
  // entitled to see. A code-shaped stamp value still scrubs.
  const stamp = '2027-01-01T19:30:00.000Z';
  const row = { category: 'steady_2', status: 'booked',
    code: 'TEST32', legs: 2, codeIssuedAt: stamp,
    codeExpired: false };
  const codes = collectBoardCodes({ categories: [row] });
  assert.ok(codes.has('TEST32'));
  assert.ok(!codes.has('\u0000collect-loss'));
  for (const code of codes) {
    assert.ok(!stamp.replace(/[^A-Za-z0-9]/g, '')
      .toUpperCase().includes(code), code);
  }
  const served = scrubServedPayload(
    { categories: [{ ...row }] }, codes);
  assert.equal(served.categories[0].code, 'TEST32');
  assert.equal(served.categories[0].codeIssuedAt, stamp);
  const forged = scrubServedPayload({ categories: [{
    ...row, codeIssuedAt: 'TEST99' }] }, codes);
  assert.equal(forged.categories[0].codeIssuedAt, null);
});

test('138 feeling lucky basket subentry serves no code', () => {
  // Feeling Lucky is WhatsApp only. A basket subentry claiming
  // that identity must not print its code on any serving path,
  // while an honest sibling subentry keeps serving.
  const leg = (i) => ({ event_id: `e${i}`, market: 'Over/Under',
    specifier: 'total=2.5', outcome: 'Over' });
  const sub = (i, code, extra = {}) => ({
    subentry_id: `singles_basket:0${i}`, subentry_index: i,
    state: 'bookable', code, legs: [leg(i)], ...extra });
  const claim = { name: 'Feeling Lucky', category: 'feeling_lucky' };
  const row = cleanServedRow({ category: 'singles_basket',
    status: 'booked',
    subentries: [sub(1, 'TEST01', claim), sub(2, 'TEST02')] },
  { category: 'singles_basket', name: 'Singles Basket' });
  assert.deepEqual(row.subentries.map((x) => x.code),
    [null, 'TEST02']);
  assert.equal(row.subentries[0].loadUrl, null);
  assert.equal(row.subentries[0].state, 'named_exception');
  const doc = codes63();
  const basket = doc.codes.find((e) => e.category === 'singles_basket');
  const claimedCode = basket.subentries[0].code;
  basket.subentries[0] = { ...basket.subentries[0], ...claim };
  const rows = dashboard63Surface(boardFromCodes(doc),
    { tier: 'odogwu' });
  const served = rows.find((r) => r.category === 'singles_basket');
  assert.ok(!JSON.stringify(served).includes(claimedCode),
    JSON.stringify(served));
  assert.ok(served.code || served.subentries?.some((x) => x.code),
    'honest sibling still serves');
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    codes: doc });
  assert.ok(!JSON.stringify(clean).includes(claimedCode));
});

test('139 feeling lucky basket fallback serves no claimed code', () => {
  // Unproved honest siblings must not let the claiming first
  // subentry code survive as the basket parent through the
  // Featured cross-check fallback, and no live subentry at all
  // must serve no basket code.
  const claim = { name: 'Feeling Lucky', category: 'feeling_lucky' };
  const doc = codes63();
  const basket = doc.codes.find((e) => e.category === 'singles_basket');
  const claimedCode = basket.subentries[0].code;
  basket.subentries[0] = { ...basket.subentries[0], ...claim };
  doc.reload_records = doc.reload_records.filter((r) =>
    !r.category.startsWith('featured12_singles_basket#')
    || r.category === 'featured12_singles_basket#0');
  const rows = dashboard63Surface(boardFromCodes(doc),
    { tier: 'odogwu' });
  const served = rows.find((r) => r.category === 'singles_basket');
  assert.ok(!JSON.stringify(served).includes(claimedCode),
    JSON.stringify(served));
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    codes: doc });
  assert.ok(!JSON.stringify(clean).includes(claimedCode));
  const direct = sanitizeBoardPayload({ date: '2027-01-01',
    featured12: { generation_id: 'gen-1',
      slips: doc.codes.slice(0, 12),
      reload_records: doc.reload_records } });
  assert.ok(!JSON.stringify(direct.featured12)
    .includes(claimedCode), JSON.stringify(direct.featured12));
  const directSlip = { section: 'featured12',
    category: 'singles_basket', slot: 2,
    row_id: 'featured12_singles_basket',
    source_key: 'singles_basket', status: 'BOOKED',
    code: claimedCode, booking_reload_exact: true,
    booking_codes: basket.subentries.map((x) => x.code),
    subentries: basket.subentries, legs: basket.legs,
    combinedOdds: 4.5 };
  const direct2 = sanitizeBoardPayload({ date: '2027-01-01',
    featured12: { generation_id: 'gen-1', slips: [directSlip],
      reload_records: doc.reload_records } });
  assert.ok(!JSON.stringify(direct2.featured12)
    .includes(claimedCode), JSON.stringify(direct2.featured12));
  const none = codes63();
  const noneBasket = none.codes.find(
    (e) => e.category === 'singles_basket');
  const noneCodes = noneBasket.subentries.map((x) => x.code);
  noneBasket.subentries = noneBasket.subentries.map(
    (x) => ({ ...x, ...claim }));
  const noneRows = dashboard63Surface(boardFromCodes(none),
    { tier: 'odogwu' });
  const noneServed = noneRows.find(
    (r) => r.category === 'singles_basket');
  for (const code of noneCodes) {
    assert.ok(!JSON.stringify(noneServed).includes(code),
      JSON.stringify(noneServed));
  }
  assert.equal(noneServed.code, null);
});
