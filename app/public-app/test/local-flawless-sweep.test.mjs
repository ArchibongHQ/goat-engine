import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { SURFACES, validDate, validRunId, verifyArtefacts } from '../../../scripts/local-flawless-sweep.mjs';

const sha256 = (value) => createHash('sha256').update(value).digest('hex');

function makeValidRun() {
  const dir = mkdtempSync(join(tmpdir(), 'goat-sweep-test-'));
  const head = 'abc1234';
  const date = '2026-12-29';
  const runId = 'run-1';
  const surfaceNames = [];
  for (const name of SURFACES) {
    const rawFile = `raw-${name}.json`;
    const rawText = JSON.stringify({ real: name, head, date, runId });
    writeFileSync(join(dir, rawFile), rawText);
    const surface = {
      surface: name, kind: 'live-probe', head, date, runId, spend: false,
      checks: [{ name: `${name}-probe`, ok: true, detail: 'live' }],
      rawFiles: [{ file: rawFile, sha256: sha256(Buffer.from(rawText)), bytes: Buffer.byteLength(rawText) }],
      tests: { command: 'node --test', total: 1, pass: 1, fail: 0, skipped: 0, exitCode: 0, failedTests: [] },
      verdict: 'pass', reasons: [],
    };
    writeFileSync(join(dir, `surface-${name}.json`), JSON.stringify(surface, null, 2));
    surfaceNames.push(name);
  }
  writeFileSync(join(dir, 'summary.json'), JSON.stringify({
    head, date, runId, spend: false, surfaces: surfaceNames, overallReady: true,
  }, null, 2));
  return { dir, head, date, runId };
}

function cleanup(dir) { rmSync(dir, { recursive: true, force: true }); }

test('a complete live-probe run verifies and keeps spend false', () => {
  const { dir, head, date, runId } = makeValidRun();
  try {
    const result = verifyArtefacts(dir, { expectedHead: head, expectedDate: date, expectedRunId: runId });
    assert.equal(result.ok, true, result.reasons.join('; '));
    assert.equal(result.reasons.length, 0);
    assert.equal(result.surfaces.length, 5);
    assert.equal(JSON.parse(readFileSync(join(dir, 'summary.json'), 'utf8')).spend, false);
  } finally { cleanup(dir); }
});

test('removing one surface raw artefact refuses by name', () => {
  const { dir, head, date, runId } = makeValidRun();
  try {
    rmSync(join(dir, 'raw-dashboard.json'));
    const result = verifyArtefacts(dir, { expectedHead: head, expectedDate: date, expectedRunId: runId });
    assert.equal(result.ok, false);
    assert.ok(result.reasons.some((r) => r.includes('missing-artefact') && r.includes('raw-dashboard.json')), result.reasons.join('; '));
  } finally { cleanup(dir); }
});

test('corrupting one surface binding refuses by name', () => {
  const { dir, head, date, runId } = makeValidRun();
  try {
    const p = join(dir, 'surface-user-chats.json');
    const s = JSON.parse(readFileSync(p, 'utf8'));
    s.head = 'deadbeef';
    writeFileSync(p, JSON.stringify(s));
    const result = verifyArtefacts(dir, { expectedHead: head, expectedDate: date, expectedRunId: runId });
    assert.equal(result.ok, false);
    assert.ok(result.reasons.some((r) => r.startsWith('binding-mismatch-head:user-chats')), result.reasons.join('; '));
  } finally { cleanup(dir); }
});

test('a stale date refuses by name', () => {
  const { dir, head, date, runId } = makeValidRun();
  try {
    const p = join(dir, 'surface-frontend.json');
    const s = JSON.parse(readFileSync(p, 'utf8'));
    s.date = '2026-12-28';
    writeFileSync(p, JSON.stringify(s));
    const result = verifyArtefacts(dir, { expectedHead: head, expectedDate: date, expectedRunId: runId });
    assert.equal(result.ok, false);
    assert.ok(result.reasons.some((r) => r.startsWith('stale-date:frontend')), result.reasons.join('; '));
  } finally { cleanup(dir); }
});

test('wrong generation or run id refuses by name', () => {
  const { dir, head, date, runId } = makeValidRun();
  try {
    const p = join(dir, 'surface-backend.json');
    const s = JSON.parse(readFileSync(p, 'utf8'));
    s.runId = 'other-run';
    writeFileSync(p, JSON.stringify(s));
    const result = verifyArtefacts(dir, { expectedHead: head, expectedDate: date, expectedRunId: runId });
    assert.equal(result.ok, false);
    assert.ok(result.reasons.some((r) => r.startsWith('binding-mismatch-run:backend')), result.reasons.join('; '));
  } finally { cleanup(dir); }
});

test('a hand-made wiring check or fixture echo does not earn proof', () => {
  const { dir, head, date, runId } = makeValidRun();
  try {
    const p = join(dir, 'surface-god-mode.json');
    const s = JSON.parse(readFileSync(p, 'utf8'));
    s.kind = 'wiring-check';
    s.rawFiles = [];
    writeFileSync(p, JSON.stringify(s));
    const result = verifyArtefacts(dir, { expectedHead: head, expectedDate: date, expectedRunId: runId });
    assert.equal(result.ok, false);
    assert.ok(result.reasons.some((r) => r.startsWith('fabricated-or-wiring-check:god-mode')), result.reasons.join('; '));
    assert.ok(result.reasons.some((r) => r.startsWith('missing-raw-response:god-mode')), result.reasons.join('; '));
  } finally { cleanup(dir); }
});

test('a missing surface and spend true both refuse by name', () => {
  const { dir, head, date, runId } = makeValidRun();
  try {
    const p = join(dir, 'summary.json');
    const sum = JSON.parse(readFileSync(p, 'utf8'));
    sum.surfaces = sum.surfaces.filter((s) => s !== 'frontend');
    sum.spend = true;
    writeFileSync(p, JSON.stringify(sum));
    const result = verifyArtefacts(dir, { expectedHead: head, expectedDate: date, expectedRunId: runId });
    assert.equal(result.ok, false);
    assert.ok(result.reasons.includes('missing-surface:frontend'), result.reasons.join('; '));
    assert.ok(result.reasons.includes('spend-not-false'), result.reasons.join('; '));
  } finally { cleanup(dir); }
});

test('raw file traversal and symlink refuse by name', () => {
  const { dir, head, date, runId } = makeValidRun();
  try {
    const p = join(dir, 'surface-frontend.json');
    const s = JSON.parse(readFileSync(p, 'utf8'));
    s.rawFiles[0].file = '../outside.json';
    writeFileSync(p, JSON.stringify(s));
    let result = verifyArtefacts(dir, { expectedHead: head, expectedDate: date, expectedRunId: runId });
    assert.equal(result.ok, false);
    assert.ok(result.reasons.some((r) => r.includes('missing-artefact:../outside.json')), result.reasons.join('; '));
    s.rawFiles[0].file = 'linked.json';
    writeFileSync(p, JSON.stringify(s));
    symlinkSync(join(dir, 'raw-frontend.json'), join(dir, 'linked.json'));
    result = verifyArtefacts(dir, { expectedHead: head, expectedDate: date, expectedRunId: runId });
    assert.equal(result.ok, false);
  } finally { cleanup(dir); }
});

test('missing or inconsistent test counts refuse', () => {
  const { dir, head, date, runId } = makeValidRun();
  try {
    const p = join(dir, 'surface-backend.json');
    const s = JSON.parse(readFileSync(p, 'utf8'));
    s.tests = { total: 100, pass: 0, fail: 0, skipped: 0, exitCode: 0 };
    writeFileSync(p, JSON.stringify(s));
    const result = verifyArtefacts(dir, { expectedHead: head, expectedDate: date, expectedRunId: runId });
    assert.equal(result.ok, false);
    assert.ok(result.reasons.some((r) => r.startsWith('tests-missing-or-inconsistent')), result.reasons.join('; '));
  } finally { cleanup(dir); }
});

test('date and run id formats are strict', () => {
  assert.equal(validDate('2026-12-31'), true);
  assert.equal(validDate('../../x'), false);
  assert.equal(validRunId('run-1_A'), true);
  assert.equal(validRunId('../x'), false);
});

test('negative test counts refuse', () => {
  const { dir, head, date, runId } = makeValidRun();
  try {
    const p = join(dir, 'surface-backend.json');
    const s = JSON.parse(readFileSync(p, 'utf8'));
    s.tests = { total: 1, pass: -1, fail: 0, skipped: 2, exitCode: 0 };
    writeFileSync(p, JSON.stringify(s));
    const result = verifyArtefacts(dir, { expectedHead: head, expectedDate: date, expectedRunId: runId });
    assert.equal(result.ok, false);
  } finally { cleanup(dir); }
});
