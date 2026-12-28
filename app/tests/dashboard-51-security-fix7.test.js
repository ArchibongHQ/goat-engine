// Lane 4975: lane 4972 security blocker. Admin cause text
// sliced at 160 UTF-16 code units could split an astral
// character and serve a lone high surrogate. The slice now
// counts whole code points, so no served cause is malformed.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoardRunHistory } from '../admin-ui/board-runs.mjs';

function causeOf(name) {
  const root = mkdtempSync(join(tmpdir(), 'lane4975-'));
  const dir = join(root, '2026-12-28');
  mkdirSync(dir);
  writeFileSync(join(dir, 'withheld_2026-12-28.json'),
    JSON.stringify({ status: 'withheld', run_id: 'withheld-run',
      failing_checks: [{ name }] }));
  return loadBoardRunHistory({ dir: root }).incidents[0].cause;
}

test('admin cause astral character crossing the bound stays whole', () => {
  const cause = causeOf(`${'a'.repeat(159)}\u{1F600}tail`);
  assert.deepEqual(cause, [`${'a'.repeat(159)}\u{1F600}`]);
  assert.equal([...cause[0]].length, 160);
  assert.equal(cause[0].isWellFormed(), true);
  assert.equal(JSON.stringify(cause).includes('\\ud83d'), false);
});

test('admin cause astral character past the bound drops whole', () => {
  const cause = causeOf(`${'a'.repeat(160)}\u{1F600}tail`);
  assert.deepEqual(cause, ['a'.repeat(160)]);
  assert.equal(cause[0].isWellFormed(), true);
});

test('admin cause honest emoji inside the bound kept', () => {
  assert.deepEqual(causeOf('check \u{1F600} failed'),
    ['check \u{1F600} failed']);
});

test('admin cause lone surrogate input still refused', () => {
  assert.deepEqual(causeOf('check\ud83dname'), []);
  assert.deepEqual(causeOf('check\ude00name'), []);
});
