// Lane 4922: lane 4915 security blocker. The board feed
// served paths share the one boundTimestamp helper, so a
// bidi override, newline, or huge generated time can never
// print verbatim in the user dashboard view.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { boardForTier, loadBoard }
  from '../public-app/board-feed.mjs';

const feed = (generatedAt) => boardForTier(
  { status: 'published', date: '2026-12-28', generatedAt,
    slips: [], fixtures: [] }, 'jjc');

test('boardForTier generated time refuses bidi and newline', () => {
  for (const generatedAt of [
    '2026-12-28T06:00:00Z\u202Eevil\nsecond line',
    '2026-12-28T06:00:00Z\ninjected',
    '2026-12-28T06:00:00Z\u202Eevil',
    'not a time',
    '2026-12-28 06:00:00Z',
  ]) {
    assert.equal(feed(generatedAt).generatedAt, null, generatedAt);
  }
});

test('boardForTier generated time refuses huge and non-text', () => {
  for (const generatedAt of ['y'.repeat(5000), 1798440000,
    { toString: () => '2026-12-28T06:00:00Z' }]) {
    assert.equal(feed(generatedAt).generatedAt, null);
  }
});

test('boardForTier honest ISO generated time kept', () => {
  assert.equal(feed('2026-12-28T06:00:00.123+00:00').generatedAt,
    '2026-12-28T06:00:00.123+00:00');
  assert.equal(feed('2026-12-28T06:00:00Z').generatedAt,
    '2026-12-28T06:00:00Z');
});

const load = (codes, verdicts) => {
  const dir = mkdtempSync(join(tmpdir(), 'lane4922-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify(codes));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify(verdicts));
  return loadBoard({ dir, env: {} });
};

test('buildBoard generated time refuses bidi, newline, huge', () => {
  for (const generated_at_utc of [
    '2026-12-28T06:00:00Z\u202Eevil\nsecond line',
    '2026-12-28T06:00:00Z\ninjected',
    'y'.repeat(5000),
  ]) {
    const board = load(
      { date: '2026-12-28', codes: {}, slips: [], generated_at_utc },
      { date: '2026-12-28', verdicts: [] });
    assert.equal(board.generatedAt, null, generated_at_utc.slice(0, 40));
    assert.equal(boardForTier(board, 'jjc').generatedAt, null);
  }
});

test('buildBoard honest ISO generated time kept', () => {
  const board = load(
    { date: '2026-12-28', codes: {}, slips: [],
      generated_at_utc: '2026-12-28T06:00:00+01:00' },
    { date: '2026-12-28', verdicts: [] });
  assert.equal(board.generatedAt, '2026-12-28T06:00:00+01:00');
  assert.equal(boardForTier(board, 'jjc').generatedAt,
    '2026-12-28T06:00:00+01:00');
});
