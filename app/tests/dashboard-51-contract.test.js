// Lane 4674: dashboard 51 name contract and unknown row naming.
// Unknown or not yet live category rows must be named with code
// stripped, never dropped silently by the sanitiser.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  BOARD_51_DEFS, BOARD_51_VERSION, boardFromCodes, sanitizeBoardPayload,
} from '../board-product/src/index.js';

test('contract holds exactly 51 unique rows in layer order 25, 13, 8, 5', () => {
  assert.equal(BOARD_51_VERSION, 'dashboard-51-v1');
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
    ['stats_best_40', 'oracle-native'],
    ['oracle_best_40', 'best-40'],
    ['double_pick', 'goat-core'],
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
