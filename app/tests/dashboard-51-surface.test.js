// Dashboard 63 surface, render escaping and SportyBet links.
// Peter 1 Jan 2027: Featured 12 plus adopted 51 serve, every
// paid tier sees all 63, Free Trial revealed 3 odds only,
// Overnight Odogwu only, Feeling Lucky WhatsApp only. A booked
// row carries code plus exact load link. Every other row prints
// its reason with no code and no link.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  BOARD_51_DEFS, boardFromCodes, dashboard51Surface, dashboard63Surface,
  sanitizeBoardPayload,
  sportyBetLoadUrl, tierReadModel,
} from '../board-product/src/index.js';
import { boardForTier } from '../public-app/board-feed.mjs';

const board = () => boardFromCodes({
  date: '2026-12-28',
  codes: { steady_5: 'TEST14', overnight: 'TEST09', three_odds: 'TEST15' },
  slips: [
    { category: 'steady_5', display_name: '<img src=x onerror=alert(1)>', code: 'TEST14', legs: 5, combined_odds: 4.2, loadUrl: 'javascript:alert(1)' },
    { category: 'steady_2', display_name: 'Steady Pair', code: '', legs: 0 },
    { category: 'overnight', display_name: 'Overnight', code: 'TEST09', legs: 3, combined_odds: 3.1 },
    { category: 'three_odds', display_name: '3 odds', code: 'TEST15', legs: 3, combined_odds: 3.0 },
    { category: 'STATS_BEST', display_name: 'Stats Best 40', code: 'TEST10', legs: 40 },
    { category: 'TOP39_PRICE_ONLY', display_name: 'Top best 40 (price only)', code: 'TEST12', legs: 39 },
    { category: 'oracle_best_40', display_name: 'Oracle only Best 40', code: 'TEST04', legs: 40 },
    { category: 'xg_10', display_name: 'xG 10', code: 'TEST16', legs: 10 },
    { category: 'agreement_best_40', display_name: 'Oracle and GOAT Agreement 40', code: 'TEST17', legs: 40 },
    { category: 'nonsenior', display_name: 'NONSENIOR', code: 'TEST18', legs: 5 },
    { category: 'NONSENIOR', display_name: "Women's, youth & reserve", code: 'TEST19', legs: 5 },
  ],
});

test('surface holds exactly 51 rows in contract layer order', () => {
  const rows = dashboard51Surface(board(), { tier: 'odogwu' });
  assert.equal(rows.length, 51);
  assert.deepEqual(rows.map((r) => r.category),
    BOARD_51_DEFS.map((d) => d.category));
  assert.deepEqual(rows.map((r) => r.layer),
    BOARD_51_DEFS.map((d) => d.layer));
  assert.deepEqual(rows.map((r) => r.name),
    BOARD_51_DEFS.map((d) => d.name));
  const rows63 = dashboard63Surface(board(), { tier: 'jjc' });
  assert.equal(rows63.length, 63);
  assert.deepEqual(rows63.slice(12).map((r) => r.category),
    BOARD_51_DEFS.map((d) => d.category));
  assert.equal(rows63[11].category, 'signed_final_4');
  assert.equal(rows63[11].code, null);
  assert.equal(rows63[11].loadUrl, null);
  assert.equal(rows63[11].legs, 0);
});

test('booked row carries exact SportyBet link, forged link rebuilt', () => {
  const rows = dashboard51Surface(board(), { tier: 'jjc' });
  const steady = rows.find((r) => r.category === 'steady_5');
  assert.equal(steady.status, 'booked');
  assert.equal(steady.code, 'TEST14');
  assert.equal(steady.bookmaker, 'SportyBet');
  assert.equal(steady.loadUrl,
    'https://www.sportybet.com/ng/?shareCode=TEST14');
  assert.equal(sportyBetLoadUrl('TEST14'), steady.loadUrl);
  assert.equal(sportyBetLoadUrl('bad code!'), null);
  assert.equal(sportyBetLoadUrl(''), null);
  assert.equal(sportyBetLoadUrl(null), null);
});

test('native, optional and Best 40 rows serve, codeless row prints reason', () => {
  const rows = dashboard51Surface(board(), { tier: 'odogwu' });
  const served = [
    ['STATS_BEST', 'TEST10', 'oracle-native'],
    ['TOP39_PRICE_ONLY', 'TEST12', 'oracle-native'],
    ['NONSENIOR', 'TEST19', 'oracle-native'],
    ['xg_10', 'TEST16', 'goat-optional'],
    ['nonsenior', 'TEST18', 'goat-optional'],
    ['oracle_best_40', 'TEST04', 'best-40'],
    ['agreement_best_40', 'TEST17', 'best-40'],
  ];
  for (const [category, code, layer] of served) {
    const row = rows.find((r) => r.category === category);
    assert.equal(row.code, code, category);
    assert.equal(row.loadUrl,
      `https://www.sportybet.com/ng/?shareCode=${code}`, category);
    assert.equal(row.bookmaker, 'SportyBet', category);
    assert.equal(row.layer, layer, category);
    assert.equal(row.status, 'booked', category);
  }
  const empty = rows.find((r) => r.category === 'steady_2');
  assert.equal(empty.name, 'Double Pick');
  assert.equal(empty.code, null);
  assert.equal(empty.loadUrl, null);
  assert.equal(empty.bookmaker, null);
  assert.ok(empty.label && empty.label.length > 10);
});

test('approved display name is bounded, markup never reaches surface', () => {
  const b = board();
  assert.equal(b.categories.find((c) => c.category === 'steady_5').name,
    'Steady 5');
  assert.ok(!JSON.stringify(b).includes('<img'));
  const out = sanitizeBoardPayload({
    date: '2026-12-28',
    categories: [
      { category: 'steady_5', display_name: 'x'.repeat(500), code: 'TEST14', legs: 5, status: 'booked', loadUrl: 'https://evil.example/?shareCode=TEST14' },
      { category: 'bold_10', display_name: 'Bold Ten', code: null, legs: 0, status: 'empty', loadUrl: 'https://www.sportybet.com/ng/?shareCode=TEST07' },
    ],
  });
  const steady = out.categories.find((c) => c.category === 'steady_5');
  assert.equal(steady.name, 'Steady 5');
  assert.equal(steady.loadUrl,
    'https://www.sportybet.com/ng/?shareCode=TEST14');
  const bold = out.categories.find((c) => c.category === 'bold_10');
  assert.equal(bold.name, 'Bold Ten');
  assert.equal(bold.loadUrl, null);
});

test('tier fencing holds: trial locked, overnight Odogwu only', () => {
  const b = board();
  const trial = tierReadModel(b, 'free-trial', { now: '2026-12-28T08:00:00Z' });
  assert.equal(trial.board51.length, 51);
  assert.equal(trial.board63.length, 63);
  assert.ok(trial.board63.every((r) => r.code === null && r.loadUrl === null));
  assert.ok(trial.board51.every((r) => r.code === null && r.loadUrl === null));
  assert.ok(!JSON.stringify(trial.board51).includes('TEST15'));
  const revealed = tierReadModel(b, 'free-trial', {
    now: '2026-12-28T08:00:00Z',
    freeTrialSlip: { category: 'three_odds', name: '3 odds', code: 'TEST15', legs: 3 },
  });
  const trialRow = revealed.board51.find((r) => r.category === 'three_odds');
  assert.equal(trialRow.code, 'TEST15');
  assert.equal(trialRow.loadUrl,
    'https://www.sportybet.com/ng/?shareCode=TEST15');
  assert.equal(revealed.slips[0].loadUrl, trialRow.loadUrl);
  assert.deepEqual(revealed.slips.map((x) => x.category), ['three_odds']);
  assert.deepEqual(revealed.board63.filter((r) => r.code).map((r) => r.category),
    ['three_odds']);
  const jjc = tierReadModel(b, 'jjc', { now: '2026-12-28T08:00:00Z' });
  assert.equal(jjc.board63.length, 63);
  for (const code of ['TEST10', 'TEST12', 'TEST19', 'TEST16', 'TEST18',
    'TEST04', 'TEST17']) {
    assert.ok(JSON.stringify(jjc.board63).includes(code), code);
  }
  assert.ok(!JSON.stringify(jjc.board51).includes('TEST09'));
  assert.ok(!JSON.stringify(jjc.board63).includes('TEST09'));
  assert.equal(jjc.board51.find((r) => r.category === 'overnight').status,
    'locked');
  const odogwu = tierReadModel(b, 'odogwu', { now: '2026-12-28T08:00:00Z' });
  assert.equal(odogwu.board63.length, 63);
  assert.equal(odogwu.board51.find((r) => r.category === 'overnight').code,
    'TEST09');
  assert.equal(odogwu.board63.find((r) => r.category === 'overnight').code,
    'TEST09');
  assert.equal(odogwu.slips.find((s) => s.category === 'steady_5').loadUrl,
    'https://www.sportybet.com/ng/?shareCode=TEST14');
});

test('feed surface and daily report carry link beside code, fenced', () => {
  const feedBoard = {
    status: 'published', date: '2026-12-28', counts: { bookedSlips: 1 },
    slips: [
      { category: 'steady_5', name: '<b>Steady</b>', code: 'TEST14', legs: 5, combinedOdds: 4.2, status: 'booked', loadUrl: 'https://evil.example/x' },
      { category: 'overnight', name: 'Overnight', code: 'TEST09', legs: 3, combinedOdds: 3.1, status: 'booked' },
      { category: 'STATS_BEST', name: 'Stats Best 40', code: 'TEST10', legs: 40, status: 'booked' },
      { category: 'xg_10', name: 'xG 10', code: 'TEST16', legs: 10, status: 'booked' },
    ],
    earlyOvernight: { category: 'overnight', name: 'Overnight', code: 'TEST09', legs: 3, combinedOdds: 3.1, status: 'booked' },
    freeTrialSlip: { category: 'three_odds', name: '3 odds', code: 'TEST15', legs: 3, combinedOdds: 3.0, status: 'booked' },
    fixtures: [], unknownRows: [], shadowStripped: [], retiredStripped: [],
  };
  const jjc = boardForTier(feedBoard, 'jjc');
  assert.equal(jjc.board51.length, 51);
  assert.equal(jjc.board63.length, 63);
  assert.equal(jjc.board63.find((r) => r.category === 'STATS_BEST').code, 'TEST10');
  assert.equal(jjc.board63.find((r) => r.category === 'xg_10').code, 'TEST16');
  assert.ok(!JSON.stringify(jjc).includes('TEST09'));
  assert.ok(!JSON.stringify(jjc).includes('evil.example'));
  assert.ok(!JSON.stringify(jjc).includes('<b>Steady</b>'));
  const reportRow = jjc.dailyReport.categories
    .find((c) => c.category === 'steady_5');
  assert.equal(reportRow.bookmaker, 'SportyBet');
  assert.equal(reportRow.loadUrl,
    'https://www.sportybet.com/ng/?shareCode=TEST14');
  const unpub = boardForTier({ status: 'withheld',
    slips: [{ category: 'steady_5', code: 'TEST14' }] }, 'odogwu');
  assert.equal(unpub.board51.length, 51);
  assert.equal(unpub.board63.length, 63);
  assert.ok(unpub.board63.every((r) => r.code === null));
  assert.ok(!JSON.stringify(unpub).includes('TEST14'));
  const trial = boardForTier(feedBoard, 'free-trial');
  assert.equal(trial.board51.length, 51);
  assert.equal(trial.board63.length, 63);
  assert.ok(trial.board63.every((r) => r.code === null && r.loadUrl === null));
  assert.ok(!JSON.stringify(trial).includes('TEST15'));
  assert.ok(!JSON.stringify(trial).includes('TEST14'));
  assert.ok(!JSON.stringify(trial).includes('TEST10'));
});

test('app slip cards render escaped SportyBet link, reason when codeless', () => {
  const app = readFileSync(new URL('../public-app/app.js', import.meta.url), 'utf8');
  assert.ok(app.includes('Open on SportyBet'));
  assert.ok(app.includes('rel="noopener noreferrer"'));
  assert.ok(app.includes('sportyLink'));
  assert.ok(app.includes('esc(s.label'));
  assert.ok(app.includes('d.board51'));
  assert.ok(app.includes('b.board51'));
});

// Lane 4755: only a shape valid code counts as booked, on every
// path. A hostile non code strips to no code, no link, honest
// reason, and never rides verbatim to a consumer.
const BAD = '<img src=x onerror=alert(1)>';
const badBoard = () => ({ date: '2026-12-28', selections: [],
  categories: [
    { category: 'bold_10', code: BAD, legs: 10, status: 'booked' },
    { category: 'steady_5', code: 'TEST14', legs: 5, status: 'booked' },
  ],
  freeTrialSlip: { category: 'three_odds', code: BAD, legs: 3 },
  earlyOvernight: { category: 'overnight', code: BAD, legs: 3 } });

test('invalid code strips in surface, sanitize and tier slips', () => {
  const row = dashboard51Surface(badBoard(), { tier: 'jjc' })
    .find((r) => r.category === 'bold_10');
  assert.equal(row.code, null);
  assert.equal(row.loadUrl, null);
  assert.notEqual(row.status, 'booked');
  assert.match(row.label, /invalid/i);
  const clean = sanitizeBoardPayload(badBoard());
  const cat = clean.categories.find((r) => r.category === 'bold_10');
  assert.equal(cat.code, null);
  assert.equal(cat.loadUrl, null);
  assert.notEqual(cat.status, 'booked');
  assert.equal(clean.freeTrialSlip.code, null);
  assert.equal(clean.earlyOvernight.code, null);
  const rm = tierReadModel(badBoard(), 'odogwu',
    { now: '2026-12-28T08:00:00.000Z' });
  assert.ok(!JSON.stringify(rm).includes(BAD));
  assert.ok(rm.slips.every((s) => s.loadUrl));
  const trial = tierReadModel(badBoard(), 'free-trial',
    { now: '2026-12-28T08:00:00.000Z',
      freeTrialSlip: { category: 'three_odds', code: BAD, legs: 3 } });
  assert.ok(trial.slips.every((s) => !s.code && !s.loadUrl));
  assert.ok(!JSON.stringify(trial).includes(BAD));
});

test('invalid code strips in boardFromCodes and feed paths', () => {
  const built = boardFromCodes({ date: '2026-12-28',
    codes: { bold_10: BAD, steady_5: 'TEST14' },
    slips: [{ category: 'bold_10', code: BAD, legs: 10 }] });
  const cat = built.categories.find((r) => r.category === 'bold_10');
  assert.equal(cat.code, null);
  assert.equal(cat.loadUrl, null);
  assert.equal(cat.status, 'empty');
  const view = boardForTier({ status: 'published', date: '2026-12-28',
    slips: [{ category: 'bold_10', name: 'Bold 10', code: BAD, legs: 10, status: 'booked' },
      { category: 'steady_5', name: 'Steady 5', code: 'TEST14', legs: 5, status: 'booked' }],
    fixtures: [], counts: { fixtures: 0, selections: 0, noBets: 0, bookedSlips: 2 },
    freeTrialSlip: { category: 'three_odds', code: BAD, legs: 3 },
    earlyOvernight: { category: 'overnight', code: BAD, legs: 3 } },
  'odogwu');
  assert.ok(!JSON.stringify(view).includes(BAD));
  assert.ok(view.slips.filter((s) => s.code).every((s) => s.loadUrl));
  const reportCat = view.dailyReport.categories
    .find((r) => r.category === 'bold_10');
  assert.equal(reportCat.code, null);
  assert.equal(reportCat.loadUrl, null);
  const trial = boardForTier({ status: 'published', date: '2026-12-28',
    slips: [], fixtures: [], counts: {},
    freeTrialSlip: { category: 'three_odds', code: BAD, legs: 3 } },
  'free-trial', { freeTrialSlip: { category: 'three_odds', code: BAD, legs: 3 } });
  assert.ok(trial.slips.every((s) => !s.code && !s.loadUrl));
  assert.ok(!JSON.stringify(trial).includes(BAD));
});

// Lane 4771: allowlist rebuild. Hostile values in alias and
// neighbour fields, board level passthroughs, and Feeling Lucky
// must never ride verbatim to a consumer.
test('alias and neighbour fields strip in sanitize and tier', () => {
  const b = badBoard();
  b.categories[0].shareCode = BAD;
  b.categories[0].codes = [BAD];
  b.categories[0].load_url = BAD;
  b.categories[1].shareCode = BAD;
  b.categories[1].label = BAD;
  b.categories[1].legs = BAD;
  b.categories[1].combinedOdds = BAD;
  const clean = sanitizeBoardPayload(b);
  assert.ok(!JSON.stringify(clean).includes(BAD));
  const steady = clean.categories.find((r) => r.category === 'steady_5');
  // Oracle slips_meta: malformed leg count is no actual legs,
  // so the plain code refuses rather than serving empty.
  assert.equal(steady.code, null);
  assert.equal(steady.loadUrl, null);
  assert.equal(steady.legs, 0);
  assert.equal(steady.combinedOdds, null);
  assert.ok(!('shareCode' in steady) && !('codes' in steady)
    && !('load_url' in steady));
  const rm = tierReadModel(b, 'odogwu',
    { now: '2026-12-28T08:00:00.000Z' });
  assert.ok(!JSON.stringify(rm).includes(BAD));
  assert.ok(!JSON.stringify(rm.categories).includes('"shareCode":'));
});

test('sanitize fences top level slips and feeling lucky', () => {
  const b = badBoard();
  b.slips = [{ category: 'bold_10', code: BAD, shareCode: BAD },
    { category: 'steady_5', code: 'TEST14', legs: 5, label: BAD }];
  b.feelingLucky = { code: BAD, loadUrl: 'javascript:alert(1)', label: BAD };
  const clean = sanitizeBoardPayload(b);
  assert.ok(!JSON.stringify(clean).includes(BAD));
  assert.ok(!JSON.stringify(clean).includes('javascript:'));
  assert.equal(clean.feelingLucky.code, null);
  assert.equal(clean.feelingLucky.loadUrl, null);
  assert.equal(clean.slips.find((s) => s.category === 'steady_5').loadUrl,
    'https://www.sportybet.com/ng/?shareCode=TEST14');
});

test('feeling lucky hard refuses code, link and legs everywhere', () => {
  const built = boardFromCodes(
    { date: '2026-12-28', codes: { steady_5: 'TEST14' }, slips: [] },
    { feelingLucky: { code: BAD, loadUrl: 'javascript:alert(1)', label: BAD, legs: 3 } });
  assert.ok(!JSON.stringify(built.feelingLucky).includes(BAD));
  assert.equal(built.feelingLucky.code, null);
  assert.equal(built.feelingLucky.loadUrl, null);
  assert.equal(built.feelingLucky.legs, 0);
  const mk = (feelingLucky) => tierReadModel(
    { ...badBoard(), feelingLucky }, 'odogwu',
    { now: '2026-12-28T08:00:00.000Z' }).feelingLucky;
  for (const forged of [
    { code: 'TEST08', legs: 3,
      loadUrl: 'https://evil.example/?shareCode=TEST08', label: BAD },
    { code: null, loadUrl: 'javascript:alert(1)', label: 'x', legs: 3 },
    { code: 'TEST08', legs: 3 },
  ]) {
    const row = mk(forged);
    assert.equal(row.code, null);
    assert.equal(row.loadUrl, null);
    assert.equal(row.bookmaker, null);
    assert.equal(row.legs, 0);
    assert.equal(row.status, 'whatsapp_only');
    assert.match(row.label, /WhatsApp/);
    assert.ok(!JSON.stringify(row).includes('TEST08'));
    assert.ok(!JSON.stringify(row).includes(BAD));
    assert.ok(!JSON.stringify(row).includes('evil.example'));
    assert.ok(!JSON.stringify(row).includes('javascript:'));
  }
  const clean = sanitizeBoardPayload({ date: '2027-01-01',
    categories: [{ category: 'feeling_lucky', code: 'TEST08', legs: 3 }],
    feelingLucky: { code: 'TEST08', legs: 3 } });
  assert.ok(!JSON.stringify(clean).includes('TEST08'));
  assert.equal(clean.feelingLucky.code, null);
  assert.equal(clean.feelingLucky.legs, 0);
});

test('feed fences raw categories published and unpublished', () => {
  const published = boardForTier({ status: 'published',
    date: '2026-12-28',
    categories: [{ category: 'bold_10', code: BAD, status: 'booked' }],
    slips: [{ category: 'steady_5', name: 'Steady 5', code: 'TEST14',
      legs: 5, status: 'booked' }],
    fixtures: [], counts: {} }, 'jjc');
  assert.ok(!JSON.stringify(published).includes(BAD));
  assert.ok(!('categories' in published)
    || published.categories.every((r) => r.code !== BAD));
  const withheld = boardForTier({ status: 'withheld',
    categories: [{ category: 'bold_10', code: BAD }],
    slips: [{ category: 'bold_10', code: BAD }] }, 'jjc');
  assert.ok(!JSON.stringify(withheld).includes(BAD));
  assert.deepEqual(withheld.slips, []);
});

test('feed cleanSlip bounds label legs odds and aliases', () => {
  const view = boardForTier({ status: 'published', date: '2026-12-28',
    slips: [{ category: 'steady_5', name: 'Steady 5', code: 'TEST14',
      legs: BAD, combinedOdds: BAD, label: BAD, shareCode: BAD,
      status: 'booked' },
    { category: 'bold_10', name: 'Bold 10', code: null, legs: 0,
      label: BAD, status: 'empty' }],
    fixtures: [], counts: {} }, 'jjc');
  assert.ok(!JSON.stringify(view).includes(BAD));
  const steady = view.slips.find((s) => s.category === 'steady_5');
  assert.equal(steady.code, null);
  assert.equal(steady.loadUrl, null);
  assert.equal(steady.legs, 0);
  const report = view.dailyReport.categories
    .find((r) => r.category === 'steady_5');
  assert.equal(report.legs, 0);
  assert.equal(report.combinedOdds, null);
  const trial = boardForTier({ status: 'published', date: '2026-12-28',
    slips: [], fixtures: [], counts: {} }, 'free-trial',
  { freeTrialSlip: { category: 'three_odds', code: 'TEST15', legs: BAD,
      combinedOdds: BAD, shareCode: BAD, label: BAD } });
  assert.ok(!JSON.stringify(trial).includes(BAD));
  assert.ok(trial.slips.every((s) => !s.code && !s.loadUrl));
  assert.equal(trial.dailyReport.categories[0].combinedOdds, null);
});

test('sanitize hostile code getter fails closed, never throws', () => {
  const row = { category: 'bold_10', legs: 10 };
  Object.defineProperty(row, 'code',
    { get() { throw new Error('boom'); }, enumerable: true });
  const clean = sanitizeBoardPayload(
    { date: '2026-12-28', categories: [row] });
  const cat = clean.categories.find((r) => r.category === 'bold_10');
  assert.equal(cat.code, null);
  assert.equal(cat.loadUrl, null);
});

// Lane 4785: lane 4778 fresh review round 3 blocker. Prebuilt
// derived containers and unknown top level fields rode verbatim
// through sanitizeBoardPayload into a signed bundle payload.
test('sanitize drops derived containers and unknown top level fields', () => {
  const clean = sanitizeBoardPayload({
    date: '2026-12-28', categoryVersion: 'approved-13-v1',
    categories: [{ category: 'steady_5', code: 'TEST14', legs: 5 }],
    board51: [{ category: 'bold_10', code: BAD, loadUrl: 'javascript:alert(1)' }],
    board63: [{ category: 'bold_10', code: BAD, loadUrl: 'javascript:alert(1)' }],
    dailyReport: { categories: [{ category: 'bold_10', code: BAD }] },
    specialist: { categories: [{ category: 'bold_10', code: BAD }] },
    fixtures: [{ name: BAD, code: BAD }], coverage: { note: BAD },
    freeTrialClaim: { code: BAD }, note: BAD, evil: BAD,
    selections: [{ fixtureId: 'sr:match:1', home: 'A', away: 'B',
      market: 'Over 1.5', pick: 'Over 1.5', odds: 1.4, confidence: 0.8,
      rationale: 'Both sides score often.', labels: [], code: BAD }],
    earlyReport: { date: '2026-12-28', note: BAD, code: BAD },
    codes: { date: '2026-12-28', codes: { steady_5: 'TEST14', bold_10: BAD },
      slips: [{ category: 'steady_5', code: 'TEST14', legs: 5 },
        { category: 'bold_10', code: BAD, legs: 10 }] },
    verdicts: { date: '2026-12-28', verdicts: [{ eventId: 'e1',
      home: 'A', away: 'B', verdict: 'SELECTION', market: 'Over 1.5',
      outcome: 'Over', odds: 1.4, rationale: 'Story.', note: BAD }] },
  });
  const text = JSON.stringify(clean);
  assert.ok(!text.includes('alert(1)'), text.slice(0, 400));
  assert.ok(!('board51' in clean));
  assert.ok(!('board63' in clean));
  assert.ok(!('dailyReport' in clean));
  assert.ok(!('specialist' in clean));
  assert.ok(!('fixtures' in clean) && !('coverage' in clean));
  assert.ok(!('freeTrialClaim' in clean) && !('evil' in clean));
  assert.equal(clean.categoryVersion, 'approved-13-v1');
  assert.equal(clean.categories[0].loadUrl,
    'https://www.sportybet.com/ng/?shareCode=TEST14');
  assert.equal(clean.selections[0].rationale, 'Both sides score often.');
  assert.equal(clean.codes.codes.steady_5, 'TEST14');
  assert.ok(!('bold_10' in clean.codes.codes));
  assert.equal(clean.verdicts.verdicts[0].eventId, 'e1');
});

test('feed fences fixtures coverage and claim on published board', () => {
  const view = boardForTier({ status: 'published', date: '2026-12-28',
    slips: [{ category: 'steady_5', name: 'Steady 5', code: 'TEST14',
      legs: 5, status: 'booked' }],
    fixtures: [{ eventId: 'e1', home: BAD, away: 'B', league: 'L',
      decision: 'selection', pick: 'Over 1.5', odds: 1.4,
      confidencePct: 80, rationale: BAD, code: BAD, loadUrl: BAD }],
    coverage: { status: 'complete', complete: true, note: BAD,
      counts: { expected: 1, accounted: 1, selections: 1, noBets: 0,
        problems: 0 } },
    freeTrialClaim: { category: 'three_odds', code: BAD, note: BAD },
    counts: { fixtures: 1, selections: 1, noBets: 0, bookedSlips: 1 } },
  'odogwu');
  assert.ok(!JSON.stringify(view).includes('alert(1)'));
  assert.equal(view.fixtures[0].eventId, 'e1');
  assert.equal(view.coverage.status, 'complete');
  assert.equal(view.freeTrialClaim, null);
});
