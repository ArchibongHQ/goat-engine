// Lane 4674: dashboard 51 name contract and unknown row naming.
// Unknown or not yet live category rows must be named with code
// stripped, never dropped silently by the sanitiser.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  BOARD_51_DEFS, BOARD_51_VERSION, boardFromCodes, sanitizeBoardPayload,
} from '../board-product/src/index.js';

test('contract holds exactly 51 unique rows in layer order 25, 13, 8, 5', () => {
  assert.equal(BOARD_51_VERSION, 'dashboard-51-v2');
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

test('known 51 rows not yet live are named with layer, never dropped', () => {
  const out = sanitizeBoardPayload({
    date: '2026-12-28',
    categories: [
      { category: 'stats_best_40', name: 'Stats Best 40', code: 'ORACLE1', legs: 40, status: 'booked' },
      { category: 'oracle_best_40', name: 'Oracle only Best 40', code: 'BEST1', legs: 40, status: 'booked' },
      { category: 'double_pick', name: 'Double Pick', code: 'GOAT1', legs: 2, status: 'booked' },
    ],
  });
  assert.deepEqual(out.categories, []);
  assert.deepEqual(out.unknownRows.map((r) => [r.category, r.layer]), [
    ['STATS_BEST', 'oracle-native'],
    ['oracle_best_40', 'best-40'],
    ['steady_2', 'goat-core'],
  ]);
  assert.ok(!JSON.stringify(out).includes('ORACLE1'));
});

test('boardFromCodes names unknown slips and code keys', () => {
  const board = boardFromCodes({
    date: '2026-12-28', synthetic: true,
    codes: { 'Steady 5': 'AAA', 'Mystery Slip': 'SECRET1' },
    slips: [
      { category: 'steady_5', display_name: 'Steady 5', code: 'AAA', legs: 5 },
      { category: 'agreement_best_40', display_name: 'Oracle and GOAT Agreement 40', code: 'AGR1', legs: 3 },
    ],
  });
  assert.equal(board.categories.length, 13);
  assert.deepEqual(board.unknownRows.map((r) => r.name).sort(),
    ['Mystery Slip', 'Oracle and GOAT Agreement 40']);
  assert.ok(!JSON.stringify(board).includes('SECRET1'));
  assert.ok(!JSON.stringify(board).includes('AGR1'));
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

test('engine keys and retired aliases resolve to contract layer', () => {
  const out = sanitizeBoardPayload({
    date: '2026-12-28',
    categories: [
      { category: 'STATS_BEST', code: 'ORACLE1', legs: 40, status: 'booked' },
      { category: 'LADDER_OVER15', code: 'ORACLE2', legs: 5, status: 'booked' },
      { category: 'MORNING_KO', code: 'ORACLE3', legs: 5, status: 'booked' },
      { category: 'TOP39_PRICE_ONLY', code: 'ORACLE4', legs: 5, status: 'booked' },
      { category: 'double_pick', code: 'GOAT1', legs: 2, status: 'booked' },
      { category: 'corners_rush_10', code: 'GOAT2', legs: 10, status: 'booked' },
      { category: 'stats_best_40', code: 'ORACLE5', legs: 40, status: 'booked' },
    ],
  });
  assert.deepEqual(out.unknownRows.map((r) => [r.category, r.layer]), [
    ['STATS_BEST', 'oracle-native'],
    ['LADDER_OVER15', 'oracle-native'],
    ['MORNING_KO', 'oracle-native'],
    ['TOP39_PRICE_ONLY', 'oracle-native'],
    ['steady_2', 'goat-core'],
    ['corners_10', 'goat-core'],
  ]);
  assert.ok(!JSON.stringify(out).includes('ORACLE'));
  assert.ok(!JSON.stringify(out).includes('GOAT1'));
});

test('unknown naming bounded, code in category or name not echoed', () => {
  const out = sanitizeBoardPayload({
    date: '2026-12-28',
    categories: [
      { category: 'ABC1234', name: 'ABC1234', code: 'XYZ999', legs: 2, status: 'booked' },
      { category: 'evil', name: `<script>${'x'.repeat(5016)}</script>`, code: 'EVIL1', legs: 2, status: 'booked' },
      { category: 'a'.repeat(200), name: 'Long Id', code: 'LONG1', legs: 2, status: 'booked' },
    ],
  });
  const text = JSON.stringify(out.unknownRows);
  assert.ok(!text.includes('ABC1234'));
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

test('singles basket numbered rows stay separate named rows', () => {
  const out = sanitizeBoardPayload({
    date: '2026-12-28',
    categories: [
      { category: 'singles_basket_01', name: 'Singles Basket', code: 'SB1', legs: 1, status: 'booked' },
      { category: 'singles_basket_02', name: 'Singles Basket', code: 'SB2', legs: 1, status: 'booked' },
    ],
  });
  assert.deepEqual(out.unknownRows.map((r) => [r.category, r.layer]), [
    ['singles_basket_01', 'goat-core'],
    ['singles_basket_02', 'goat-core'],
  ]);
  assert.ok(!JSON.stringify(out).includes('SB1'));
});
