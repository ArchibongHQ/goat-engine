// Lane 4958: lane 4954 security blocker. The remaining admin
// board runs text fields share shaped bounds, so a bidi
// override, newline, or huge run date, incident id, or cause
// can never print verbatim on the admin screens.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoardRunHistory } from '../admin-ui/board-runs.mjs';

const HOSTILE = [
  '\u202E2026-12-28\nevil',
  '2026-12-28\nevil',
  '2026-12-28\u202Eevil',
  'y'.repeat(5000),
  20261228,
];

function history({ codes, verdicts, withheld, folder = '2026-12-28' }) {
  const root = mkdtempSync(join(tmpdir(), 'lane4958-'));
  const dir = join(root, folder);
  mkdirSync(dir);
  if (codes) writeFileSync(join(dir, 'codes.json'),
    JSON.stringify(codes));
  if (verdicts) writeFileSync(join(dir, 'verdicts.json'),
    JSON.stringify(verdicts));
  if (withheld) writeFileSync(join(dir, 'withheld_2026-12-28.json'),
    JSON.stringify(withheld));
  return loadBoardRunHistory({ dir: root });
}

test('admin run date refuses bidi, newline, huge, non-text', () => {
  for (const date of HOSTILE) {
    const result = history({
      codes: { date, slips: [] },
      verdicts: { verdicts: [] },
    });
    assert.equal(result.runs[0].date, '2026-12-28',
      String(date).slice(0, 40));
  }
});

test('admin run date falls back codes invalid to verdicts honest', () => {
  const result = history({
    codes: { date: '\u202E2026-12-27\nevil', slips: [] },
    verdicts: { date: '2026-12-27', verdicts: [] },
  });
  assert.equal(result.runs[0].date, '2026-12-27');
});

test('admin run date honest kept, impossible date refused', () => {
  const honest = history({
    codes: { date: '2026-12-27', slips: [] },
  });
  assert.equal(honest.runs[0].date, '2026-12-27');
  const impossible = history({
    codes: { date: '2026-02-31', slips: [] },
  });
  assert.equal(impossible.runs[0].date, '2026-12-28');
});

test('admin incident id refuses bidi, newline, huge, non-text', () => {
  for (const run_id of HOSTILE) {
    const result = history({
      withheld: { status: 'withheld', run_id, failing_checks: [] },
    });
    assert.equal(result.incidents[0].id, 'withheld-2026-12-28',
      String(run_id).slice(0, 40));
  }
});

test('admin incident id honest kept', () => {
  const result = history({
    withheld: { status: 'withheld', run_id: '2026-12-28-main_1',
      failing_checks: [] },
  });
  assert.equal(result.incidents[0].id, '2026-12-28-main_1');
});

test('admin cause refuses bidi, newline, huge, format shapes', () => {
  const hostile = [...HOSTILE, 'check\u200Bname', 'check\uFE0Fname',
    'check\u2028name', 'check\u0007name'];
  for (const name of hostile) {
    const result = history({
      withheld: { status: 'withheld', run_id: 'withheld-run',
        failing_checks: [{ name }] },
    });
    assert.deepEqual(result.incidents[0].cause, [],
      String(name).slice(0, 40));
  }
});

test('admin cause honest kept beside hostile', () => {
  const result = history({
    withheld: { status: 'withheld', run_id: 'withheld-run',
      failing_checks: [{ name: 'an-dnb' },
        { name: '\u202Eevil\nsecond line' },
        'slip-build', { check: 'validator-exit' }] },
  });
  assert.deepEqual(result.incidents[0].cause,
    ['an-dnb', 'slip-build', 'validator-exit']);
});

test('admin hostile folder suffix never serves in run identity', () => {
  const result = history({
    folder: '2026-12-28-\u202Eevil',
    withheld: { status: 'withheld', failing_checks: [] },
  });
  assert.equal(result.runs[0].runId, '2026-12-28');
  assert.equal(result.runs[0].id, 'daily-run-2026-12-28');
  assert.equal(result.incidents[0].id, 'withheld-2026-12-28');
});
