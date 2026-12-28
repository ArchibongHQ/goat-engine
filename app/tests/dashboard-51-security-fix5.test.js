// Lane 4946: lane 4942 security blocker. The admin board runs
// served path shares the one boundTimestamp helper, so a bidi
// override, newline, or huge generated, recorded, or fixed time
// can never print verbatim on the admin screens.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoardRunHistory } from '../admin-ui/board-runs.mjs';

const HOSTILE = [
  '2026-12-28T06:00:00Z\u202Eevil\nsecond line',
  '2026-12-28T06:00:00Z\ninjected',
  '2026-12-28T06:00:00Z\u202Eevil',
  'y'.repeat(5000),
  'not a time',
  1798440000,
];

function history({ codes, verdicts, withheld }) {
  const root = mkdtempSync(join(tmpdir(), 'lane4946-'));
  const folder = join(root, '2026-12-28');
  mkdirSync(folder);
  if (codes) writeFileSync(join(folder, 'codes.json'),
    JSON.stringify(codes));
  if (verdicts) writeFileSync(join(folder, 'verdicts.json'),
    JSON.stringify(verdicts));
  if (withheld) writeFileSync(join(folder, 'withheld_2026-12-28.json'),
    JSON.stringify(withheld));
  return loadBoardRunHistory({ dir: root });
}

test('admin generatedAt refuses bidi, newline, huge, non-text', () => {
  for (const generated_at_utc of HOSTILE) {
    const result = history({
      codes: { date: '2026-12-28', slips: [], generated_at_utc },
      verdicts: { date: '2026-12-28', verdicts: [] },
    });
    assert.equal(result.runs[0].generatedAt, null,
      String(generated_at_utc).slice(0, 40));
  }
});

test('admin generatedAt falls back codes invalid to verdicts honest', () => {
  const result = history({
    codes: { date: '2026-12-28', slips: [],
      generated_at_utc: '2026-12-28T06:00:00Z\u202Eevil\nsecond line' },
    verdicts: { date: '2026-12-28', verdicts: [],
      generated_at_utc: '2026-12-28T05:30:00.000Z' },
  });
  assert.equal(result.runs[0].generatedAt, '2026-12-28T05:30:00.000Z');
});

test('admin generatedAt honest ISO kept, codes wins', () => {
  const result = history({
    codes: { date: '2026-12-28', slips: [],
      generated_at_utc: '2026-12-28T06:00:00+01:00' },
    verdicts: { date: '2026-12-28', verdicts: [],
      generated_at_utc: '2026-12-28T05:30:00.000Z' },
  });
  assert.equal(result.runs[0].generatedAt, '2026-12-28T06:00:00+01:00');
});

test('admin recordedAt and fixedAt refuse bidi, newline, huge', () => {
  for (const stamp of HOSTILE) {
    const result = history({
      withheld: { date: '2026-12-28', run_id: 'withheld-run',
        status: 'fixed', fixed: true, failing_checks: [],
        timestamp_utc: stamp, fixed_at_utc: stamp },
    });
    assert.equal(result.incidents[0].recordedAt, null,
      String(stamp).slice(0, 40));
    assert.equal(result.incidents[0].fixedAt, null,
      String(stamp).slice(0, 40));
  }
});

test('admin recordedAt and fixedAt honest ISO kept', () => {
  const result = history({
    withheld: { date: '2026-12-28', run_id: 'withheld-run',
      status: 'fixed', fixed: true, failing_checks: [],
      timestamp_utc: '2026-12-28T05:30:00.000Z',
      fixed_at_utc: '2026-12-28T06:15:00+01:00' },
  });
  assert.equal(result.incidents[0].recordedAt,
    '2026-12-28T05:30:00.000Z');
  assert.equal(result.incidents[0].fixedAt,
    '2026-12-28T06:15:00+01:00');
});
