// Dashboard 63 contract: Featured 12 plus adopted 51 rows serve.
// Peter 1 Jan 2027: every adopted row serves with code, link and
// layer. Unknown rows outside the contract are named with code
// stripped, never dropped silently by the sanitiser.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  BOARD_51_DEFS, BOARD_51_VERSION, boardFromCodes, sanitizeBoardPayload,
} from '../board-product/src/index.js';
import { BOARD_CATEGORY_VERSION } from '../public-app/board-feed.mjs';

test('contract holds exactly 51 unique rows in layer order 25, 13, 8, 5', () => {
  assert.equal(BOARD_51_VERSION, 'dashboard-63-v1');
  assert.equal(BOARD_CATEGORY_VERSION, 'dashboard-63-v1');
  assert.equal(BOARD_51_DEFS.length, 51);
  assert.equal(new Set(BOARD_51_DEFS.map((d) => d.category)).size, 51);
  assert.equal(new Set(BOARD_51_DEFS.map((d) => d.name)).size, 51);
  const layers = BOARD_51_DEFS.map((d) => d.layer);
  assert.deepEqual(
    ['oracle-native', 'goat-core', 'goat-optional', 'best-40']
      .map((layer) => layers.filter((l) => l === layer).length),
    [25, 13, 8, 5]);
  assert.equal(BOARD_51_DEFS[0].name, 'Stats Best 40');
  assert.equal(BOARD_51_DEFS[50].name, 'Arbiter Best 40');
});

test('unknown rows are named with code stripped, duplicates deduped', () => {
  const out = sanitizeBoardPayload({
    date: '2026-12-28',
    categories: [
      { category: 'steady_5', name: 'Steady 5', code: 'AAA', legs: 5, status: 'booked' },
      { category: 'mystery_slip', name: 'Mystery Slip', code: 'SECRET1', legs: 9, status: 'booked' },
      { category: 'mystery_slip', name: 'Mystery Slip', code: 'SECRET2', legs: 9, status: 'booked' },
      { name: 'Nameless Wonder', code: 'SECRET3', legs: 2, status: 'booked' },
    ],
  });
  assert.deepEqual(out.categories.map((c) => c.category), ['steady_5']);
  assert.deepEqual(out.unknownRows.map((r) => r.name), ['Mystery Slip', 'Nameless Wonder']);
  assert.ok(out.unknownRows.every((r) => r.code === null && r.status === 'unknown-stripped'));
  assert.ok(!JSON.stringify(out).includes('SECRET'));
});

test('known 51 rows serve with code, link and layer', () => {
  const out = sanitizeBoardPayload({
    date: '2027-01-01',
    categories: [
      { category: 'stats_best_40', name: 'Stats Best 40', code: 'TEST10', legs: 40, status: 'booked' },
      { category: 'oracle_best_40', name: 'Oracle only Best 40', code: 'TEST40', legs: 40, status: 'booked' },
      { category: 'double_pick', name: 'Double Pick', code: 'TEST12', legs: 2, status: 'booked' },
    ],
  });
  assert.deepEqual(out.categories.map((c) => [c.category, c.name, c.code, c.loadUrl, c.layer]), [
    ['STATS_BEST', 'Stats Best 40', 'TEST10',
      'https://www.sportybet.com/ng/?shareCode=TEST10', 'oracle-native'],
    ['oracle_best_40', 'Oracle only Best 40', 'TEST40',
      'https://www.sportybet.com/ng/?shareCode=TEST40', 'best-40'],
    ['steady_2', 'Double Pick', 'TEST12',
      'https://www.sportybet.com/ng/?shareCode=TEST12', 'goat-core'],
  ]);
  assert.deepEqual(out.unknownRows, []);
  assert.deepEqual(out.shadowStripped, []);
});

test('boardFromCodes serves 51 in contract order, names unknown slips', () => {
  const board = boardFromCodes({
    date: '2027-01-01', synthetic: true,
    codes: { 'Steady 5': 'TEST14', 'Mystery Slip': 'SECRET1' },
    slips: [
      { category: 'steady_5', display_name: 'Steady 5', code: 'TEST14', legs: 5 },
      { category: 'agreement_best_40', display_name: 'Oracle and GOAT Agreement 40', code: 'TEST44', legs: 40 },
    ],
  });
  assert.equal(board.categories.length, 51);
  assert.deepEqual(board.categories.map((c) => c.category),
    BOARD_51_DEFS.map((d) => d.category));
  const steady = board.categories.find((c) => c.category === 'steady_5');
  assert.equal(steady.code, 'TEST14');
  assert.equal(steady.loadUrl, 'https://www.sportybet.com/ng/?shareCode=TEST14');
  assert.equal(steady.layer, 'goat-core');
  const agreement = board.categories.find((c) => c.category === 'agreement_best_40');
  assert.equal(agreement.code, 'TEST44');
  assert.equal(agreement.loadUrl, 'https://www.sportybet.com/ng/?shareCode=TEST44');
  assert.equal(agreement.layer, 'best-40');
  assert.deepEqual(board.unknownRows.map((r) => r.name), ['Mystery Slip']);
  assert.ok(board.unknownRows.every((r) => r.code === null));
  assert.deepEqual(board.shadowStripped, []);
  assert.ok(!JSON.stringify(board).includes('SECRET1'));
});

// Lane 4694: lane 4685 fresh review blockers. Canonical ids are
// engine keys, retired ids are aliases only, unknown naming is
// bounded, hostile shapes fail closed.
test('canonical ids are engine keys, retired ids alias only', () => {
  const ids = BOARD_51_DEFS.map((d) => d.category);
  for (const id of ['STATS_BEST', 'STATS_BEST_TOP5', 'LADDER_OVER15',
    'LADDER_OVER25', 'LADDER_WEH', 'STATS_TOP20', 'STATS_ODDS100',
    'MORNING_KO', 'EVENING_KO', 'TOP39_PRICE_ONLY',
    'steady_2', 'corners_10']) assert.ok(ids.includes(id), id);
  assert.ok(!ids.includes('double_pick'));
  assert.ok(!ids.includes('corners_rush_10'));
  assert.ok(!ids.includes('stats_best_40'));
  const byId = Object.fromEntries(BOARD_51_DEFS.map((d) => [d.category, d]));
  assert.equal(byId.steady_2.name, 'Double Pick');
  assert.equal(byId.corners_10.name, 'Corners Rush 10');
  assert.equal(byId.LADDER_OVER15.name, 'Ladder: Over 1.5 goals');
  assert.ok(byId.steady_2.aliases.includes('double_pick'));
  assert.ok(byId.corners_10.aliases.includes('corners_rush_10'));
  assert.ok(byId.STATS_BEST.aliases.includes('stats_best_40'));
});

test('engine keys and retired aliases serve on their contract row', () => {
  const out = sanitizeBoardPayload({
    date: '2027-01-01',
    categories: [
      { category: 'STATS_BEST', code: 'TEST10', legs: 40, status: 'booked' },
      { category: 'LADDER_OVER15', code: 'TEST21', legs: 5, status: 'booked' },
      { category: 'MORNING_KO', code: 'TEST22', legs: 5, status: 'booked' },
      { category: 'TOP39_PRICE_ONLY', code: 'TEST23', legs: 39, status: 'booked' },
      { category: 'double_pick', code: 'TEST12', legs: 2, status: 'booked' },
      { category: 'corners_rush_10', code: 'TEST13', legs: 10, status: 'booked' },
      { category: 'stats_best_40', code: 'TEST24', legs: 40, status: 'booked' },
    ],
  });
  assert.deepEqual(out.categories.map((c) => [c.category, c.name, c.code, c.loadUrl, c.layer]), [
    ['STATS_BEST', 'Stats Best 40', 'TEST10',
      'https://www.sportybet.com/ng/?shareCode=TEST10', 'oracle-native'],
    ['LADDER_OVER15', 'Ladder: Over 1.5 goals', 'TEST21',
      'https://www.sportybet.com/ng/?shareCode=TEST21', 'oracle-native'],
    ['MORNING_KO', 'Morning kickoffs', 'TEST22',
      'https://www.sportybet.com/ng/?shareCode=TEST22', 'oracle-native'],
    ['TOP39_PRICE_ONLY', 'Top best 40 (price only)', 'TEST23',
      'https://www.sportybet.com/ng/?shareCode=TEST23', 'oracle-native'],
    ['steady_2', 'Double Pick', 'TEST12',
      'https://www.sportybet.com/ng/?shareCode=TEST12', 'goat-core'],
    ['corners_10', 'Corners Rush 10', 'TEST13',
      'https://www.sportybet.com/ng/?shareCode=TEST13', 'goat-core'],
  ]);
  assert.deepEqual(out.unknownRows, []);
  assert.deepEqual(out.shadowStripped, []);
});

test('unknown naming bounded, code in category or name not echoed', () => {
  const out = sanitizeBoardPayload({
    date: '2026-12-28',
    categories: [
      { category: 'TEST03', name: 'TEST03', code: 'TEST17', legs: 2, status: 'booked' },
      { category: 'evil', name: `<script>${'x'.repeat(5016)}</script>`, code: 'EVIL1', legs: 2, status: 'booked' },
      { category: 'a'.repeat(200), name: 'Long Id', code: 'LONG1', legs: 2, status: 'booked' },
    ],
  });
  const text = JSON.stringify(out.unknownRows);
  assert.ok(!text.includes('TEST03'));
  assert.ok(!text.includes('<script>'));
  assert.ok(!text.includes('a'.repeat(65)));
  assert.ok(out.unknownRows.every((r) => r.code === null
    && (r.category === null || r.category.length <= 64)
    && r.name.length <= 80));
});

test('hostile unknownRows shapes fail closed, never throw', () => {
  for (const hostile of [{}, 'nope', 42, [null, 7, 'x', { category: 9, name: [] }]]) {
    const out = sanitizeBoardPayload({
      date: '2026-12-28', categories: [], unknownRows: hostile,
      shadowStripped: hostile, retiredStripped: hostile,
    });
    assert.ok(Array.isArray(out.unknownRows));
    assert.ok(out.unknownRows.every((r) => r.code === null));
  }
  const proto = JSON.parse('{"date":"2026-12-28","categories":[{"category":"__proto__","name":"__proto__","code":"PWN1"}],"unknownRows":[]}');
  const out = sanitizeBoardPayload(proto);
  assert.equal({}.polluted, undefined);
  assert.ok(!JSON.stringify(out).includes('PWN1'));
});

test('singles basket numbered rows fold into one basket row', () => {
  const out = sanitizeBoardPayload({
    date: '2026-12-28',
    categories: [
      { category: 'singles_basket_01', name: 'Singles Basket', code: 'SB1', legs: 1, status: 'booked' },
      { category: 'singles_basket_02', name: 'Singles Basket', code: 'SB2', legs: 1, status: 'booked' },
    ],
  });
  assert.deepEqual(out.unknownRows, []);
  assert.equal(out.categories.length, 1);
  assert.equal(out.categories[0].category, 'singles_basket');
  assert.equal(out.categories[0].code, null);
  assert.ok(!JSON.stringify(out).includes('SB1'));
});

// Lane 4707: lane 4703 fresh review round 2 blockers. Code and
// link leakage through kept fields, hostile getters, Oracle
// NONSENIOR routing, length before norm, distinct unknown ids.
import { mergeUnknownRows } from '../board-product/src/index.js';

test('code shaped tokens anywhere in kept fields are not echoed', () => {
  const bad = ['ABC-1234', 'ABC_1234', 'A123456', 'TEST03',
    'Code TEST03 here', 'ABC 1234', '1234ABC', 'A1B' + '2C3',
    'https://www.sportybet.com/ng/?shareCode=TEST03',
    'sportybet shareCode TEST03', 'www.example.com/x',
    'onclick=evil()', 'javascript:evil()'];
  for (const value of bad) {
    const rows = mergeUnknownRows([], [
      { category: value, name: value, code: 'LEAK1' }]);
    const text = JSON.stringify(rows);
    assert.ok(!text.includes(value), value);
    assert.ok(!text.includes('TEST03'), value);
    assert.ok(rows.every((r) => r.code === null), value);
  }
});

test('honest unknown names and ids still named', () => {
  const rows = mergeUnknownRows([], [
    { category: 'mystery_slip', name: 'Mystery Slip' },
    { category: 'top_20_fans', name: 'Top 20 Fans' },
    { category: 'xg_fans_10', name: 'xG Fans 10' },
  ]);
  assert.deepEqual(rows.map((r) => r.name),
    ['Mystery Slip', 'Top 20 Fans', 'xG Fans 10']);
});

test('hostile getters name a placeholder, never throw', () => {
  const evil = {};
  Object.defineProperty(evil, 'category', { get() { throw new Error('boom'); } });
  Object.defineProperty(evil, 'name', { get() { throw new Error('boom'); } });
  const rows = mergeUnknownRows([evil], [{ category: 'fine_row', name: 'Fine Row' }]);
  assert.equal(rows.length, 2);
  assert.ok(rows.every((r) => r.code === null));
  assert.equal(rows[1].name, 'Fine Row');
});

test('exact NONSENIOR and lowercase nonsenior serve as distinct rows', () => {
  const out = sanitizeBoardPayload({
    date: '2027-01-01',
    categories: [
      { category: 'NONSENIOR', name: "Women's, youth & reserve", code: 'TEST61', legs: 5, status: 'booked' },
      { category: 'nonsenior', name: 'NONSENIOR', code: 'TEST62', legs: 5, status: 'booked' },
    ],
  });
  assert.deepEqual(out.categories.map((c) => [c.category, c.layer, c.name, c.code, c.loadUrl]), [
    ['NONSENIOR', 'oracle-native', "Women's, youth & reserve", 'TEST61',
      'https://www.sportybet.com/ng/?shareCode=TEST61'],
    ['nonsenior', 'goat-optional', 'NONSENIOR', 'TEST62',
      'https://www.sportybet.com/ng/?shareCode=TEST62'],
  ]);
  assert.deepEqual(out.unknownRows, []);
  assert.deepEqual(out.shadowStripped, []);
  const board = boardFromCodes({
    date: '2027-01-01', synthetic: true,
    codes: { NONSENIOR: 'TEST63', nonsenior: 'TEST64' },
    slips: [
      { category: 'NONSENIOR', display_name: "Women's, youth & reserve", code: 'TEST63', legs: 5 },
      { category: 'nonsenior', display_name: 'NONSENIOR', code: 'TEST64', legs: 5 },
    ],
  });
  assert.equal(board.categories.length, 51);
  const upper = board.categories.find((c) => c.category === 'NONSENIOR');
  const lower = board.categories.find((c) => c.category === 'nonsenior');
  assert.equal(upper.code, 'TEST63');
  assert.equal(upper.layer, 'oracle-native');
  assert.equal(lower.code, 'TEST64');
  assert.equal(lower.layer, 'goat-optional');
  assert.deepEqual(board.unknownRows, []);
  assert.deepEqual(board.shadowStripped, []);
});

test('huge values bounded before norm, distinct unknown ids stay distinct', () => {
  const huge = 'z'.repeat(200000);
  const rows = mergeUnknownRows([], [
    { category: huge, name: huge },
    { category: 'my-slip', name: 'My Slip' },
    { category: 'my_slip', name: 'My Slip' },
    { category: 'myslip', name: 'My Slip' },
  ]);
  assert.equal(rows.length, 4);
  assert.ok(rows.every((r) => r.name.length <= 80
    && (r.category === null || r.category.length <= 64)));
});

// Lane 4720: lane 4717 fresh review round 3 blocker. Short code
// shaped tokens leaked through kept category and name fields.
test('short code shaped tokens in kept fields are not echoed', () => {
  const bad = ['A123', 'AB12', 'AB.12', 'ABC 12', 'code-AB12',
    'Code A123 here', 'abc_12', 'AB-12'];
  for (const value of bad) {
    const rows = mergeUnknownRows([], [
      { category: value, name: value, code: 'LEAK2' }]);
    const text = JSON.stringify(rows);
    assert.ok(!text.includes(value), value);
    assert.ok(rows.every((r) => r.code === null), value);
  }
});

// Lane 5901: lane 5897 security reaffirm blocker. A strict six
// code of uppercase letters only, or split into short uppercase
// pieces, echoed through kept category and name fields.
test('strict six uppercase and split codes in kept fields are not echoed', () => {
  const bad = ['ABCDEF', 'Code ABCDEF here', 'AB CD EF',
    'A B C 1 2 3', 'A1 B2 C3', 'A-B-C-1-2-3',
    'Code AB CD EF here', 'AB-CD-EF slip'];
  for (const value of bad) {
    const rows = mergeUnknownRows([], [
      { category: value, name: value, code: 'LEAK3' }]);
    const text = JSON.stringify(rows);
    assert.ok(!text.includes(value), value);
    assert.ok(!text.includes('ABCDEF'), value);
    assert.ok(rows.every((r) => r.code === null), value);
  }
});

test('honest names beside strict six shapes still named, contract resolves first', () => {
  const rows = mergeUnknownRows([], [
    { category: 'mystery', name: 'Mystery' },
    { category: 'top_20_fans', name: 'Top 20 Fans' },
    { category: 'goat_fans', name: 'GOAT Fans' },
    { category: 'ai_mode_fans', name: 'AI Mode Fans' },
    { category: 'double_pick', name: 'Double Pick' },
    { category: 'TEST39', name: 'Top best 40 (price only)' },
    { category: 'x_row', name: 'Oracle and GOAT Best 40' },
  ]);
  assert.deepEqual(rows.map((r) => [r.category, r.name]), [
    ['mystery', 'Mystery'],
    ['top_20_fans', 'Top 20 Fans'],
    ['goat_fans', 'GOAT Fans'],
    ['ai_mode_fans', 'AI Mode Fans'],
    ['steady_2', 'Double Pick'],
    ['TOP39_PRICE_ONLY', 'Top best 40 (price only)'],
    ['oracle_goat_best_40', 'Oracle and GOAT Best 40'],
  ]);
});

// Lane 5909: lane 5905 security reaffirm blocker. An exact
// strict six code embedded in a longer uppercase run echoed
// whole through kept fields, so padding a code by one
// character defeated the guard.
test('embedded strict six codes in kept fields are not echoed', () => {
  const bad = ['ABCDEF7', 'XABCDEF', 'ABCDEFx', 'xABCDEF',
    'ABCDEFG', 'ABC-DEF1', 'ABCD EFGH', 'Code ABCDEF7 here',
    'AB CDEFx', 'xABC DEF', 'ABCxDEF'];
  for (const value of bad) {
    const rows = mergeUnknownRows([], [
      { category: value, name: value, code: 'LEAK4' }]);
    const text = JSON.stringify(rows);
    assert.ok(!text.includes(value), value);
    assert.ok(!text.includes('ABCDEF'), value);
    assert.ok(rows.every((r) => r.code === null), value);
  }
});

test('honest names beside embedded shapes still named, contract resolves first', () => {
  const rows = mergeUnknownRows([], [
    { category: 'mystery', name: 'Mystery' },
    { category: 'top_20_fans', name: 'Top 20 Fans' },
    { category: 'goat_fans', name: 'GOAT Fans' },
    { category: 'ai_mode_fans', name: 'AI Mode Fans' },
    { category: 'u21_fans', name: 'U21 Fans' },
    { category: 'double_pick', name: 'Double Pick' },
    { category: 'NONSENIOR', name: 'NONSENIOR' },
    { category: 'x_row', name: 'Oracle and GOAT Best 40' },
  ]);
  assert.deepEqual(rows.map((r) => [r.category, r.name]), [
    ['mystery', 'Mystery'],
    ['top_20_fans', 'Top 20 Fans'],
    ['goat_fans', 'GOAT Fans'],
    ['ai_mode_fans', 'AI Mode Fans'],
    ['u21_fans', 'U21 Fans'],
    ['steady_2', 'Double Pick'],
    ['NONSENIOR', "Women's, youth & reserve"],
    ['oracle_goat_best_40', 'Oracle and GOAT Best 40'],
  ]);
});

// Lane 5914: lane 5910 fresh and lane 5911 security reaffirm
// blockers. Lowercase padding or filler between uppercase
// pieces split the run scan, so the exact code pieces printed
// back in kept fields however the filler was spelled.
test('filler split strict six codes in kept fields are not echoed', () => {
  const bad = ['ABC xDEF', 'ABCx DEF', 'A xBCDEF', 'ABCDE xF',
    'AB x CD EF', 'ABC x DEF', 'AB CD xEF', 'Fans ABC xDEF',
    'ABC and DEF', 'ABC Fans DEF', 'ABC xy DEF', 'AB x CDEF',
    'ABC x DE F', 'A B x C D E F', 'ABCxDE F', 'ABxCD EF',
    'AxB CxD ExF', '12x34 56'];
  for (const value of bad) {
    const rows = mergeUnknownRows([], [
      { category: value, name: value, code: 'LEAK5' }]);
    const text = JSON.stringify(rows);
    assert.ok(!text.includes(value), value);
    assert.ok(!text.includes('ABCDEF'), value);
    assert.ok(rows.every((r) => r.code === null), value);
  }
});

test('honest names beside filler shapes still named, contract resolves first', () => {
  const rows = mergeUnknownRows([], [
    { category: 'mystery', name: 'Mystery' },
    { category: 'top_20_fans', name: 'Top 20 Fans' },
    { category: 'xg_fans_10', name: 'xG Fans 10' },
    { category: 'goat_fans', name: 'GOAT Fans' },
    { category: 'ai_mode_fans', name: 'AI Mode Fans' },
    { category: 'u21_fans', name: 'U21 Fans' },
    { category: 'double_pick', name: 'Double Pick' },
    { category: 'NONSENIOR', name: 'NONSENIOR' },
    { category: 'x_row', name: 'Oracle and GOAT Best 40' },
  ]);
  assert.deepEqual(rows.map((r) => [r.category, r.name]), [
    ['mystery', 'Mystery'],
    ['top_20_fans', 'Top 20 Fans'],
    ['xg_fans_10', 'xG Fans 10'],
    ['goat_fans', 'GOAT Fans'],
    ['ai_mode_fans', 'AI Mode Fans'],
    ['u21_fans', 'U21 Fans'],
    ['steady_2', 'Double Pick'],
    ['NONSENIOR', "Women's, youth & reserve"],
    ['oracle_goat_best_40', 'Oracle and GOAT Best 40'],
  ]);
});

// Lane 5918: lane 5916 fresh and lane 5917 security reaffirm
// blockers. The total count judged one kept value at a time,
// so code pieces split across the category and name fields
// of one unknown row printed back in order.
test('cross field split strict six codes in unknown rows are not echoed', () => {
  const bad = [
    { category: 'ABC', name: 'DEF' },
    { category: 'AB', name: 'CDEF' },
    { category: 'ABCDE', name: 'F' },
    { category: 'A1B', name: 'C2D3' },
    { category: 'ABC', display_name: 'DEF' },
    { category: 'AB1', name: 'CD2' },
    { category: 'ABC', name: 'ABC' },
  ];
  for (const row of bad) {
    const rows = mergeUnknownRows([], [{ ...row, code: 'LEAK6' }]);
    const joined = rows.map((r) => `${r.category ?? ''}${r.name ?? ''}`)
      .join('').replace(/[^A-Z0-9]/g, '');
    assert.ok(!joined.includes('ABCDEF'), JSON.stringify(row));
    assert.ok(!joined.includes('A1BC2D3'), JSON.stringify(row));
    assert.ok(!joined.includes('AB1' + 'CD2'), JSON.stringify(row));
    assert.ok(!joined.includes('ABCABC'), JSON.stringify(row));
    assert.ok(rows.every((r) => r.code === null), JSON.stringify(row));
  }
});

test('honest rows beside cross field shapes still named, derived name counted once', () => {
  const rows = mergeUnknownRows([], [
    { category: 'mystery', name: 'Mystery' },
    { category: 'top_20_fans', name: 'Top 20 Fans' },
    { category: 'goat_fans', name: 'GOAT Fans' },
    { category: 'ai_mode_fans', name: 'AI Mode Fans' },
    { category: 'u21_fans', name: 'U21 Fans' },
    { category: 'AB', name: 'CDE' },
    { category: 'ABC' },
    { category: 'double_pick', name: 'Double Pick' },
    { category: 'NONSENIOR', name: 'NONSENIOR' },
    { category: 'x_row', name: 'Oracle and GOAT Best 40' },
  ]);
  assert.deepEqual(rows.map((r) => [r.category, r.name]), [
    ['mystery', 'Mystery'],
    ['top_20_fans', 'Top 20 Fans'],
    ['goat_fans', 'GOAT Fans'],
    ['ai_mode_fans', 'AI Mode Fans'],
    ['u21_fans', 'U21 Fans'],
    ['AB', 'CDE'],
    ['ABC', 'ABC'],
    ['steady_2', 'Double Pick'],
    ['NONSENIOR', "Women's, youth & reserve"],
    ['oracle_goat_best_40', 'Oracle and GOAT Best 40'],
  ]);
});

// Lane 5918: lane 5917 security second blocker. A numbered
// singles basket category was kept verbatim with no bound,
// so a six digit suffix printed whole and a long suffix
// printed a category far past the category bound.
test('numbered singles basket suffix is bounded, honest numbers keep', () => {
  const honest = mergeUnknownRows([], [
    { category: 'singles_basket_01', name: 'Singles Basket', code: 'SB1' },
    { category: 'singles_basket_02', name: 'Singles Basket', code: 'SB2' },
  ]);
  assert.deepEqual(honest.map((r) => [r.category, r.name, r.code]), [
    ['singles_basket_01', 'Singles Basket', null],
    ['singles_basket_02', 'Singles Basket', null],
  ]);
  for (const value of ['singles_basket_123456',
    'singles_basket_123456789012', `singles_basket_${'9'.repeat(200)}`]) {
    const rows = mergeUnknownRows([], [
      { category: value, name: 'Singles Basket', code: 'LEAK6' }]);
    assert.ok((rows[0]?.category?.length ?? 0) <= 64, value.slice(0, 40));
    assert.ok(!JSON.stringify(rows).includes('123456'), value.slice(0, 40));
    assert.equal(rows[0]?.category, 'singles_basket');
    assert.equal(rows[0]?.name, 'Singles Basket');
    assert.ok(rows.every((r) => r.code === null));
  }
});

// Lane 5924: lane 5919 fresh and lane 5920 security shapes.
// The repeated digit run discount was not limited to the
// honest title form, so a category digit run repeated anywhere
// in the name was removed from the cross field total and a
// strict six sequence printed in order across the two fields.
test('repeated digit run discount only for honest title form', () => {
  const bad = [
    { category: 'fans_12', name: 'ABxy 12' },
    { category: 'fans_2', name: 'ABCD 2' },
    { category: 'fans_1', name: 'ABCD 1' },
    { category: 'AB_2', name: 'Fans 20' },
    { category: 'ABcd_2', name: 'Wonder 20' },
    { category: 'abcd_20', name: 'Wonder 200' },
    { category: 'ab1_cd2', name: 'ABC 1 2' },
    { category: 'a1_b2_c3', name: 'DE 1 2 3' },
  ];
  for (const row of bad) {
    const rows = mergeUnknownRows([], [{ ...row, code: 'LEAK6' }]);
    const joined = rows.map((r) => `${r.category ?? ''}${r.name ?? ''}`)
      .join('').replace(/[^A-Z0-9]/g, '');
    assert.ok(joined.length < 6, `${JSON.stringify(row)} joined ${joined}`);
    assert.equal(rows[0]?.name, 'Unnamed category', JSON.stringify(row));
    assert.ok(rows.every((r) => r.code === null), JSON.stringify(row));
  }
});

test('honest title form rows beside digit repeat shapes still named', () => {
  const rows = mergeUnknownRows([], [
    { category: 'top_20_fans', name: 'Top 20 Fans' },
    { category: 'xg_fans_10', name: 'xG Fans 10' },
    { category: 'u21_fans', name: 'U21 Fans' },
    { category: 'fans_20', name: 'Fans 20' },
    { category: 'mystery', name: 'Mystery' },
    { category: 'goat_fans', name: 'GOAT Fans' },
    { category: 'ai_mode_fans', name: 'AI Mode Fans' },
    { category: 'singles_basket_01', name: 'Singles Basket' },
    { category: 'double_pick', name: 'Double Pick' },
    { category: 'NONSENIOR', name: 'NONSENIOR' },
  ]);
  assert.deepEqual(rows.map((r) => [r.category, r.name]), [
    ['top_20_fans', 'Top 20 Fans'],
    ['xg_fans_10', 'xG Fans 10'],
    ['u21_fans', 'U21 Fans'],
    ['fans_20', 'Fans 20'],
    ['mystery', 'Mystery'],
    ['goat_fans', 'GOAT Fans'],
    ['ai_mode_fans', 'AI Mode Fans'],
    ['singles_basket_01', 'Singles Basket'],
    ['steady_2', 'Double Pick'],
    ['NONSENIOR', "Women's, youth & reserve"],
  ]);
});
