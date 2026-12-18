import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { drillVerdict } from '../scripts/backup-drill.mjs';

const script = new URL('../scripts/backup-drill.mjs', import.meta.url).pathname;
const now = Date.parse('2026-12-18T06:00:00.000Z');
const clean = {
  drill: 'local-synthetic',
  ok: true,
  rows: 500,
  checksumMatch: true,
  sha256: 'a'.repeat(64),
  restoredToDisk: true,
  rtoMs: 3,
  drilledAt: new Date(now).toISOString(),
  tempDirCleaned: true,
  freshnessAlertFresh: false,
  freshnessAlertStale26h: true,
};

test('A31: clean drill evidence passes the verdict', () => {
  assert.deepEqual(drillVerdict(clean, now), { ok: true, problems: [] });
});

test('A31: printed evidence that contradicts ok cannot pass', () => {
  const bad = [
    { checksumMatch: false },
    { restoredToDisk: false },
    { tempDirCleaned: false },
    { freshnessAlertFresh: true },
    { freshnessAlertStale26h: false },
    { rows: 0 },
    { rows: '500' },
    { sha256: 'not-a-digest' },
    { rtoMs: -1 },
    { rtoMs: Number.NaN },
    { drill: 'real-r2' },
    { ok: false },
  ];
  for (const patch of bad) {
    const r = drillVerdict({ ...clean, ...patch }, now);
    assert.equal(r.ok, false, JSON.stringify(patch));
    assert.ok(r.problems.length > 0, JSON.stringify(patch));
  }
});

test('A31: missing, stale or future-dated evidence cannot pass', () => {
  for (const evidence of [undefined, null, 'ok', 42, []]) {
    assert.equal(drillVerdict(evidence, now).ok, false, String(evidence));
  }
  const stale = { ...clean, drilledAt: new Date(now - 2 * 3_600_000).toISOString() };
  assert.equal(drillVerdict(stale, now).ok, false);
  const future = { ...clean, drilledAt: new Date(now + 3_600_000).toISOString() };
  assert.equal(drillVerdict(future, now).ok, false);
  assert.equal(drillVerdict({ ...clean, drilledAt: 'not-a-date' }, now).ok, false);
});

test('A31: extra CLI arguments refuse instead of printing ok', () => {
  const bad = spawnSync(process.execPath, [script, '--bogus'], { encoding: 'utf8' });
  assert.equal(bad.status, 2, bad.stderr);
  assert.match(bad.stderr, /usage/);
  assert.doesNotMatch(bad.stdout, /"ok": true/);
});

test('A31: the real local drill still passes clean', () => {
  const r = spawnSync(process.execPath, [script], { encoding: 'utf8' });
  assert.equal(r.status, 0, r.stderr);
  const out = JSON.parse(r.stdout);
  assert.equal(out.ok, true);
  assert.deepEqual(out.problems, []);
  assert.equal(out.tempDirCleaned, true);
  assert.equal(out.freshnessAlertFresh, false);
  assert.equal(out.freshnessAlertStale26h, true);
});
